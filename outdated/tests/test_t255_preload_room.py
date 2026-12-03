"""T255 (PR): more CPU memory for preloads on Llama-3.1-8B -- x and j at 4 GB of CPU tier a rank, then x and j at 8 GB a rank, in
T241's heavy-writer setting. The runner is T241's with the arm list and a per-arm CPU tier; the launcher follows a NEW marker of the
busy-CPU run (T256), holds without the user's word and starts nothing else; the reader's bar is a difference of differences. Registered 11-15:
docs/notes/t255_preload_room_2026-11-15.md. These tests must survive the task's own run (no status, count or file pinned that the
run changes)."""
import json
import os
import random
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
import analyze_preload_cpu_room as R  # noqa: E402

RUNNER = os.path.join(REPO, "scripts", "t255_preload_room_llama31.sh")
LAUNCHER = os.path.join(REPO, "scripts", "gated_t255_launch.sh")
PARENT = os.path.join(REPO, "scripts", "t241_heavy_writer_llama31.sh")
NOTE = os.path.join(REPO, "docs", "notes", "t255_preload_room_2026-11-15.md")


def _read(p):
    with open(p) as fh:
        return fh.read()


class TheRunner(unittest.TestCase):
    def setUp(self):
        self.t = _read(RUNNER)

    def test_it_is_t241s_outside_the_named_lines(self):
        mine = set(self.t.split("\n"))
        theirs = [l for l in _read(PARENT).split("\n") if l.strip() and not l.startswith("#")]
        gone = [l for l in theirs if l not in mine and l.replace("t241", "t255").replace("T241", "T255") not in mine]
        self.assertLess(len(gone), 16, gone[:5])                      # the usage, the names, the arm list, the cell reader, the end lines
        for keep in ("COTENANT_PH=250; COTENANT_MAX_GB=430; COTENANT_FOOT_GB=100", "COTENANT_RATE=max; COTENANT_MODE=fixed",
                     "phase_llama31() { MODEL=unsloth/Llama-3.1-8B-Instruct; TP=2; KV_BYTES=4294967296; LM_DISK_GB=200; }",
                     "LM_CPU_GB=4; LM_REQS=1000; LM_MEM_MAX=120G;", 'tools/cool_down.sh auto 1200 "$LOG"', "--max-model-len 8192",
                     "export TIER_DIR=/mnt/tier/ssd_tier; LM_DISK_DIR=/mnt/tier/lmcache_disk",
                     'ENV_J="$ENV_Z $G2_ENV $DRIVE_ENV $NOW_ENV"', 'ENV_X="$ENV_Z $NOW_ENV"'):
            self.assertIn(keep, self.t)

    def test_seven_arms_in_the_registered_order_with_their_tiers(self):   # amended 11-15 before the start: the rate variant's four first, q at 4 GB only
        line = next(l for l in self.t.split("\n") if l.startswith('LIST="'))
        cells = line.split('"')[1].split(" ")
        self.assertEqual([c.split("|")[0] for c in cells],
                         ["${LMP}${P}x_s16b4", "${LMP}${P}s_s16b4", "${LMP8}${P}x_s16b4", "${LMP8}${P}s_s16b4", "${LMP}${P}q_s16b4", "${LMP}${P}j_s16b4", "${LMP8}${P}j_s16b4"])
        self.assertEqual([(c.split("|")[5], c.split("|")[6]) for c in cells], [("X", "4"), ("S", "4"), ("X", "8"), ("S", "8"), ("Q", "4"), ("J", "4"), ("J", "8")])
        self.assertIn('Q) E="$ENV_Q";;', self.t); self.assertIn('ENV_Q="$ENV_X $PREFETCH_ENV"', self.t)
        self.assertIn('S) E="$ENV_S";;', self.t)                                                              # the dispatch T242's runner has
        self.assertIn('ENV_S="$ENV_Z $NOW_ENV $F2_ENV $RR_ENV"', self.t)
        self.assertTrue(all(c.split("|")[1:5] == ["4", "stoch_a_w16", "${WL}", "1000"] for c in cells))

    def test_the_cpu_tier_is_per_arm_and_only_4_or_8(self):
        self.assertIn("IFS='|' read -r ARM MB LD WL NREQ KIND CPUGB <<< \"$C\"", self.t)
        self.assertIn('case "$CPUGB" in 4|8) LM_CPU_GB=$CPUGB;;', self.t)
        self.assertIn("LMCACHE_MAX_LOCAL_CPU_SIZE=$LM_CPU_GB VLLM_USE_FLASHINFER_SAMPLER=0", self.t)       # the engine takes the arm's size
        self.assertIn('tools/check_mem_budget.py --cpu-gb "$LM_CPU_GB" --tp "$TP"', self.t)                # and the memory check asks for it
        i, j = self.t.index('case "$CPUGB" in 4|8) LM_CPU_GB=$CPUGB;;'), self.t.index('run_cell "$ARM" "$MB" "$LD" "$WL" "$E" "$NREQ" "$KIND"')
        self.assertLess(i, j)                                                                               # set before the cell runs

    def test_the_pinned_share_stays_half_and_the_preflight_asks_for_both_caps(self):
        self.assertIn('G2_ENV="${G_ENV/RLKV_PREFETCH_PIN_FRAC=0.25/RLKV_PREFETCH_PIN_FRAC=0.5}"', self.t)
        self.assertIn("for SZ in 4 8; do", self.t)
        self.assertIn('grep -c "pinned at most $((SZ / 2)).0 GB of the $SZ GB tier"', self.t)
        self.assertEqual(self.t.count('grep -c "pinned at most $((SZ / 2)).0 GB of the $SZ GB tier"'), 2)    # arm j's banner and arm s's (the rate variant)
        self.assertIn("PIN_S=$(env $RULE_ENV $NOW_ENV $F2_ENV $RR_ENV", self.t)
        hook = _read(os.path.join(REPO, "lmcache_hook", "rlkv_prefetch.py"))
        self.assertIn("pinned at most %.1f GB of the %.0f GB tier", hook)                                   # the banner the preflight and the reader ask for
        self.assertIn("return int((TIER_GB if tier_gb is None else tier_gb) * 1024 ** 3 * (PIN_FRAC if frac is None else frac))", hook)

    def test_two_suffixes_that_differ_and_llama31_only(self):
        self.assertIn('case "$PHASE" in llama31) ;;', self.t)
        self.assertIn('[ "$SUFFIX" != "$SUFFIX8" ] ||', self.t)
        self.assertIn("LMP=lm_$SUFFIX; LMP8=lm_$SUFFIX8", self.t)

    def test_the_unit_the_logs_and_the_reader_are_its_own(self):
        self.assertIn("--unit=rlkv-t255-${ARM}", self.t)
        self.assertNotIn("rlkv-t241-", self.t)
        self.assertIn("LOG=logs/t255_preload_room_${SUFFIX}${PHASE}_chain.log", self.t)
        self.assertIn('tools/analyze_preload_cpu_room.py "$LMP" "$LMP8"', self.t)
        self.assertIn("=== T255 COMPLETE", self.t)

    def test_bash_parses_both_scripts(self):
        for f in (RUNNER, LAUNCHER):
            self.assertEqual(subprocess.run(["bash", "-n", f], capture_output=True).returncode, 0, f)


class TheLauncher(unittest.TestCase):
    def setUp(self):
        self.t = _read(LAUNCHER)
        self.code = "\n".join(l for l in self.t.split("\n") if not l.startswith("#"))

    def test_it_follows_a_new_marker_of_the_busy_cpu_run(self):
        """The user, 11-15: "just make it the task 7, and task 6 will be busy CPU task" -- T256 is its predecessor, not T254 or T247."""
        self.assertIn("PRED=T256; PREDLOG=logs/t256_launch.log", self.code)
        self.assertIn('until [ "$(marks)" -ge 1 ]; do sleep 60; done', self.code)   # 11-16: started by hand after T261; T256's marker is there
        self.assertIsNone(re.search(r"t(?!255|256)\d+_launch\.log", self.code))

    def test_a_missing_predecessor_log_counts_as_zero_markers(self):
        fn = next(l for l in self.code.split("\n") if l.startswith("marks() {"))
        d = tempfile.mkdtemp(prefix="t255_marks_"); self.addCleanup(shutil.rmtree, d, True)
        run = lambda: subprocess.run(["bash", "-c", f'PRED=T256; PREDLOG={d}/t256_launch.log; {fn}\nmarks'], capture_output=True, text=True).stdout.strip()  # noqa: E731
        self.assertEqual(run(), "0")
        with open(os.path.join(d, "t256_launch.log"), "w") as fh:
            fh.write("x\n=== T256 NOT RUN: a gate ===\ny\n=== T256 FINISHED (worst runner exit 0) ===\n")
        self.assertEqual(run(), "2")

    def test_it_holds_unless_the_go_file_exists(self):
        self.assertIn("[ -f logs/T255_GO ] || touch logs/T255_HOLD", self.code)
        self.assertIn('[ -f logs/T255_GO ] || stop "logs/T255_GO is absent', self.code)

    def test_it_ends_without_releasing_or_starting_any_other_task(self):
        for f in re.findall(r"logs/(T\d+_[A-Z]+)", self.code):
            self.assertTrue(f.startswith("T255_"), f)                    # T247 stays held: its files are not touched
        self.assertEqual(sorted(set(re.findall(r"scripts/[a-z0-9_]+\.sh", self.code))), ["scripts/t255_preload_room_llama31.sh"])
        self.assertNotIn("launcher_watchdog", self.code)
        self.assertNotIn("exec ", self.code)
        self.assertTrue(self.code.rstrip().endswith("exit $RC_ALL"))
        for d in ("scripts", "tools"):                                   # and nothing waits for its marker
            for f in os.listdir(os.path.join(REPO, d)):
                p = os.path.join(REPO, d, f)
                if os.path.isfile(p) and f.endswith((".sh", ".py")) and f not in ("gated_t255_launch.sh", "t255_preload_room_llama31.sh", "analyze_preload_cpu_room.py",
                                                                        "gated_t263_launch.sh"):   # 11-16: T263 follows it (the user)
                    self.assertNotIn("t255_launch.log", _read(p), f)
                    self.assertNotIn("T255 FINISHED", _read(p), f)

    def test_the_gate_the_responder_and_the_crucial(self):
        self.assertEqual(self.code.count('tools/chain_gate.sh "$RUNNER"'), 2)
        self.assertIn('grep -q "^CHAIN_SUITE_RED" logs/ARM_ALERT', self.code)
        self.assertIn("= crucial ] || stop", self.code)
        self.assertIn('[ "$DIRT" = "0" ] || stop', self.code)

    def test_one_session_and_names_that_are_free_or_its_own(self):
        self.assertIn("SESSION=${RLKV_T255_SESSION:-llama31 t1 t2 forward}", self.code)
        self.assertEqual((R.P4, R.P8), ("lm_t1", "lm_t2"))
        chain = os.path.join(REPO, "logs", "t255_preload_room_t1llama31_chain.log")
        for f in os.listdir(os.path.join(REPO, "results", "prefetch_ceiling")):   # survives its own run: a file with these names is this run's
            if f.startswith((R.P4, R.P8)) and f.endswith("_s16b4.json"):
                self.assertTrue(os.path.exists(chain) and f[:-5] in _read(chain), f)

    def test_no_auto_start_list_names_it(self):
        self.assertNotEqual(os.path.basename(LAUNCHER), "t255_launch.sh")
        self.assertNotIn("t255", _read(os.path.join(REPO, "tools", "launcher_watchdog.sh")).lower())


def _serve(tier, pinned_peak=None, extra=""):
    return (f"config {{'max_local_cpu_size': {float(tier)}, 'x': 1}}\n"
            + (f"PREFETCH AT ARRIVAL ACTIVE -- pinned at most {tier / 2:.1f} GB of the {tier} GB tier, released\n" if pinned_peak is not None else "")
            + (f"stats pf_pinned_bytes={pinned_peak} pf_no_room=3\n" if pinned_peak is not None else "") + extra)


class TheChecks(unittest.TestCase):
    def test_the_cap_is_half_the_tier(self):
        self.assertEqual(R.cap_bytes(4), 2 << 30)
        self.assertEqual(R.cap_bytes(8), 4 << 30)

    def test_the_pinned_peak_is_above_zero_and_at_most_the_cap(self):
        self.assertIsNone(R.pinned_bad(1 << 30, 2 << 30))
        self.assertIsNone(R.pinned_bad(4 << 30, 4 << 30))
        for peak in (None, 0, (4 << 30) + 1):
            self.assertIsNotNone(R.pinned_bad(peak, 4 << 30))

    def test_an_arm_at_the_wrong_tier_is_not_read(self):
        self.assertEqual(R.tier_bad(_serve(8), 8, "x"), [])
        self.assertEqual(R.tier_bad(_serve(8, 3 << 30), 8, "j"), [])
        self.assertTrue(any("CPU tier [4.0] GB" in b for b in R.tier_bad(_serve(4), 8, "x")))
        self.assertTrue(R.tier_bad("", 4, "x"))                                    # no size in the log: not assumed
        bad = R.tier_bad(_serve(4, 3 << 30), 4, "j")                                # 3 GB pinned on a 2 GB cap
        self.assertTrue(any("pinned at most" in b and "registered" in b for b in bad), bad)
        self.assertTrue(any("missing" in b for b in R.tier_bad(_serve(8, 3 << 30).replace("pinned at most 4.0 GB of the 8 GB tier", ""), 8, "j")))

    def test_a_preload_cut_short_is_counted_with_what_its_request_did(self):
        t = ("(Worker_TP0 pid=1) RLKV-PF-W req=cmpl-rlkv000010-0-aa disk_keys=13 promoted=13 pinned=13 bytes=218103808 ms=100 pinned_total_gb=0.2\n"
             "(Worker_TP1 pid=2) RLKV-PF-W req=cmpl-rlkv000010-0-aa disk_keys=13 promoted=13 pinned=13 bytes=218103808 ms=100 pinned_total_gb=0.2\n"
             "(Worker_TP0 pid=1) RLKV-PF-W req=cmpl-rlkv000011-0-bb disk_keys=13 promoted=5 pinned=5 bytes=83886080 ms=40 pinned_total_gb=2.0\n"
             "(Worker_TP0 pid=1) RLKV-PF-W req=cmpl-rlkv000012-0-cc disk_keys=26 promoted=0 pinned=0 bytes=0 ms=0 pinned_total_gb=2.0\n"
             "(Worker_TP0 pid=1) RLKV-PF-W req=cmpl-rlkv000013-0-dd disk_keys=0 promoted=0 pinned=0 bytes=0 ms=0 pinned_total_gb=2.0\n"
             "(EngineCore pid=3) RLKV-DEC req=cmpl-rlkv000011-0-bb L=6770 gpu=0 hits=3328 hC=5 hS=8 p_us=276 rC_mbps=0 rS_mbps=900 waitS_ms=65 cut=3328 class=all tie=0 t_load_ms=400 rtt_us=1 rule_us=1 pf=1 admit_ms=1\n"
             "(EngineCore pid=3) RLKV-DEC req=cmpl-rlkv000012-0-cc L=6770 gpu=0 hits=6656 hC=0 hS=26 p_us=276 rC_mbps=0 rS_mbps=11 waitS_ms=1200 cut=0 class=recompute tie=0 t_load_ms=53000 rtt_us=1 rule_us=1 pf=1 admit_ms=1\n"
             "stats pf_no_room=2 pf_pinned_bytes=2147483648\n")
        c = R.cut_short(t)
        self.assertEqual((c["preloads"], c["completed"], c["cut_short"], c["chunks_left"]), (3, 1, 2, 34))
        self.assertEqual(c["did"], {"loaded from the SSD": 1, "recomputed": 1, "all in CPU memory": 0, "no decision line": 0})
        self.assertEqual(c["ssd_load_ms"], 400)                                    # a recompute's priced load is not a cost that was paid
        self.assertEqual((c["no_room"], c["pinned_peak"]), (2, 2147483648))


def _arm(mean, seed, bad=()):
    rng = random.Random(seed)
    return {"arm": f"arm{seed}", "by": {i: mean + rng.gauss(0, 0.5) for i in range(1000)}, "bad": list(bad), "whole": mean}


def _arms(x4=15.7, j4=15.2, x8=15.6, j8=15.1, bad=None, s4=None, s8=None, q4=None):
    a = {"x4": _arm(x4, 1), "j4": _arm(j4, 2), "x8": _arm(x8, 3), "j8": _arm(j8, 4)}
    if s4 is not None:
        a["s4"] = _arm(s4, 5)
    if s8 is not None:
        a["s8"] = _arm(s8, 6)
    if q4 is not None:
        a["q4"] = _arm(q4, 7)
    for k in (bad or ()):
        a[k]["bad"] = ["a check failed"]
    return a


class TheReading(unittest.TestCase):
    def test_more_room_helps_when_decision_2_adds_more_at_8(self):
        r = R.reading(_arms(j8=13.6))                       # (13.6 - 15.6) - (15.2 - 15.7) = -1.5
        self.assertEqual(r["outcome"], "MORE ROOM HELPS")
        self.assertAlmostEqual(r["G"][0], -1.5, delta=0.15)

    def test_more_room_hurts_when_it_adds_less(self):
        self.assertEqual(R.reading(_arms(j8=16.6))["outcome"], "MORE ROOM HURTS")

    def test_inside_the_noise_is_no_measurable_difference(self):
        self.assertEqual(R.reading(_arms())["outcome"], "NO MEASURABLE DIFFERENCE")

    def test_a_larger_tier_that_helps_both_alike_is_not_credited_to_decision_2(self):
        r = R.reading(_arms(x8=13.7, j8=13.2))              # both a full 2 s faster at 8 GB: G is 0
        self.assertEqual(r["outcome"], "NO MEASURABLE DIFFERENCE")
        self.assertLess(r["pairs"]["x8-x4"][0], -1.5)

    def test_an_arm_that_failed_a_check_is_not_read(self):
        r = R.reading(_arms(j8=13.6, bad=("x8",)))
        self.assertEqual(r["outcome"], "NOT READ")
        self.assertIsNone(r["G"])
        self.assertNotIn("j8-x8", r["pairs"])
        self.assertIn("j4-x4", r["pairs"])

    def test_running_until_all_four_arms_are_there(self):
        a = _arms(); del a["j8"]
        r = R.reading(a)
        self.assertEqual(r["outcome"], "RUNNING")
        self.assertIsNone(r["G"])

    def test_the_rate_variant_is_read_by_itself_as_soon_as_its_four_arms_are_in(self):
        a = _arms(s4=15.0, s8=13.4); del a["j4"]; del a["j8"]           # the run's order: x4 s4 x8 s8 first
        r = R.reading(a)
        self.assertEqual(r["outcome_s"], "MORE ROOM HELPS")              # (13.4 - 15.6) - (15.0 - 15.7) = -1.5
        self.assertAlmostEqual(r["G_s"][0], -1.5, delta=0.15)
        self.assertEqual(r["outcome"], "RUNNING")                        # arm j's reading waits for its own arms
        self.assertIn("s4-x4", r["pairs"]); self.assertNotIn("s4-j4", r["pairs"])

    def test_each_rule_has_its_own_outcome_and_the_two_are_described_side_by_side(self):
        r = R.reading(_arms(s4=15.0, s8=14.9))
        self.assertEqual((r["outcome"], r["outcome_s"]), ("NO MEASURABLE DIFFERENCE", "NO MEASURABLE DIFFERENCE"))
        self.assertIn("s4-j4", r["pairs"]); self.assertIn("s8-j8", r["pairs"])
        r = R.reading(_arms(s4=15.0, s8=14.9, bad=("s8",)))
        self.assertEqual((r["outcome"], r["outcome_s"]), ("NO MEASURABLE DIFFERENCE", "NOT READ"))

    def test_the_plain_preload_at_4_gb_is_described_and_enters_no_outcome(self):
        base = R.reading(_arms(s4=15.0, s8=14.9)); r = R.reading(_arms(s4=15.0, s8=14.9, q4=16.1))
        self.assertEqual((r["outcome"], r["outcome_s"]), (base["outcome"], base["outcome_s"]))
        for k in ("q4-x4", "s4-q4", "j4-q4"):
            self.assertIn(k, r["pairs"])
        self.assertGreater(r["pairs"]["q4-x4"][0], 0)

    def test_arm_s_is_the_throughput_rule_without_a_wait_based_gate(self):
        want, never = R.S_BANNERS
        self.assertIn("PREFETCH RATE RULE ACTIVE", want)
        self.assertEqual(set(never), {"PREFETCH DRIVE GATE ACTIVE", "PREFETCH OUTCOME GATE ACTIVE"})
        self.assertEqual(R.KINDS, ("x", "s", "q", "j"))
        self.assertEqual(list(R.NAMES), ["x4", "s4", "x8", "s8", "q4", "j4", "j8"])              # the run's order; no q at 8 GB
        hook = _read(os.path.join(REPO, "lmcache_hook", "rlkv_prefetch.py"))
        for n in R.RR:
            self.assertIn('"%s"' % n, hook)                              # the counters the reader prints exist in the hook

    def test_the_json_carries_the_reading(self):
        a = _arms()
        for v in a.values():
            v.update({"phases": {}, "writer": {"secs": [450, 450]}, "pre": {}})
        d = json.loads(json.dumps(R.to_json(a, R.reading(a))))
        self.assertEqual(sorted(d["arms"]), ["j4", "j8", "x4", "x8"])
        self.assertIn(d["outcome"], ("MORE ROOM HELPS", "MORE ROOM HURTS", "NO MEASURABLE DIFFERENCE"))


class TheRegistration(unittest.TestCase):
    def test_the_note_says_what_is_expected_before_the_run(self):
        t = _read(NOTE)
        for s in ("NO MEASURABLE DIFFERENCE", "MORE ROOM HELPS", "MORE ROOM HURTS", "NOT READ", "G = (j8 - x8) - (j4 - x4)",
                  "lm_t1", "lm_t2", "430 GB", "pf_no_room", "one session", "Amendment before the start", "G_s = (s8 - x8) - (s4 - x4)",
                  "yeah do it for step 7", "x4 s4 x8 s8 q4 j4 j8", "T253", "lm_t1vq", "less sessions"):
            self.assertIn(s, t)

    def test_the_queue_row(self):
        q = json.loads(_read(os.path.join(REPO, "data", "task_queue.json")))
        rows = q["tasks"] if isinstance(q, dict) else q
        row = next(r for r in rows if r["id"] == "T255")
        self.assertLessEqual(len(row["status"]), 60)
        self.assertRegex(row["status"], r"^(held|next|running|done)")            # must survive its own run
        self.assertIn("scripts/t255_preload_room_llama31.sh", row["runner"])
        self.assertIn("MORE ROOM HELPS", row["passes_if"])


if __name__ == "__main__":
    unittest.main()
