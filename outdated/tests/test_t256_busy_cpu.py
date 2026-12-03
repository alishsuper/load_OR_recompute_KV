"""T256 (BC): a busy CPU in place of the busy SSD on Llama-3.1-8B -- T241's runner with the other job loading the CPU
(tools/cpu_cotenant.py through the co-tenant driver's writer variable, mode "phases") and writing nothing; seven arms n a h e x q j
(h = always load + preload, the CachedAttention-style policy in our engine); the reader's bars on decision 1 against the better fixed
policy. Registered 11-15: docs/notes/busy_cpu_2026-11-15.md. These tests must survive the task's own run."""
import json
import os
import random
import re
import signal
import subprocess
import sys
import time
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
import cpu_cotenant as C  # noqa: E402
import analyze_busy_cpu as B  # noqa: E402

RUNNER = os.path.join(REPO, "scripts", "t256_busy_cpu_llama31.sh")
LAUNCHER = os.path.join(REPO, "scripts", "gated_t256_launch.sh")
PARENT = os.path.join(REPO, "scripts", "t241_heavy_writer_llama31.sh")
NOTE = os.path.join(REPO, "docs", "notes", "busy_cpu_2026-11-15.md")
JOB = os.path.join(REPO, "tools", "cpu_cotenant.py")
PY = os.path.join(REPO, ".venv", "bin", "python3")


def _read(p):
    with open(p) as fh:
        return fh.read()


class TheCpuJob(unittest.TestCase):
    """Never at a real size here: one worker, 16 MB, at most 2 s."""

    def test_it_copies_takes_the_writers_arguments_and_ends(self):
        r = subprocess.run([PY, JOB, "--workers", "1", "--buf-mb", "16", "--secs", "1", "--dir", "/tmp/none", "--rate-mbps", "max",
                            "--max-gb", "430", "--parent-pid", str(os.getpid())], capture_output=True, text=True, timeout=30)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertRegex(r.stdout, r"(?m)^CPUJOB START t=\d+ workers=1 buf_mb=16$")
        self.assertRegex(r.stdout, r"(?m)^CPUJOB t=\d+ workers=1 gb_s=[1-9][0-9.]*$")
        self.assertRegex(r.stdout, r"(?m)^CPUJOB END t=\d+ workers=1 secs=\d+ gb=\d+$")
        self.assertFalse(os.path.exists("/tmp/none"))                      # it writes nothing

    def test_sigterm_ends_it_and_its_worker(self):
        p = subprocess.Popen([PY, JOB, "--workers", "1", "--buf-mb", "16", "--secs", "2"], stdout=subprocess.PIPE, text=True)
        self.assertIn("CPUJOB START", p.stdout.readline())
        kids = subprocess.run(["pgrep", "-P", str(p.pid)], capture_output=True, text=True).stdout.split()
        p.send_signal(signal.SIGTERM)
        out, _ = p.communicate(timeout=20)
        self.assertIn("CPUJOB END", out)
        time.sleep(0.3)
        for k in kids:
            self.assertFalse(os.path.exists(f"/proc/{k}"), k)                # no busy core is left behind

    def test_the_default_leaves_four_cpus(self):
        self.assertIn('default=max(1, (os.cpu_count() or 8) - 4)', _read(JOB))
        self.assertIn("PR_SET_PDEATHSIG", _read(JOB))

    def test_another_users_busy_process_is_named_and_system_accounts_are_not(self):
        snaps = [{10: (1001, "train", 0), 11: (1002, "idle", 0), 12: (110, "daemon", 0)},
                 {10: (1001, "train", 6000), 11: (1002, "idle", 100), 12: (110, "daemon", 6000), 13: (1001, "new", 9000)}]
        old = C._cpu_ticks
        C._cpu_ticks = lambda: snaps.pop(0)
        try:
            hot = C.foreign(60, 50, sleep=lambda s: None)
        finally:
            C._cpu_ticks = old
        self.assertEqual([(h[0], h[2]) for h in hot], [(10, "train")])       # 6,000 ticks in 60 s = 100 % of a CPU at 100 Hz
        self.assertGreater(hot[0][3], 50)


def _cot(workers=44, starts=2, gb=300.0, t0=1000, secs=100, extra=""):
    out = ["20:00:00 DRIVER START phase_reqs=250 max_gb_per_start=1000000 rate_mbps=max mode=phases feed=f dir=d"]
    for n in range(starts):
        a = t0 + n * 300
        out += [f"20:0{n}:00 COTENANT ON at feed {250 + 500 * n} (writer pid 1)", f"CPUJOB START t={a} workers={workers} buf_mb=256"]
        out += [f"CPUJOB t={a + i} workers={workers} gb_s={gb}" for i in range(1, secs + 1)]
        out += [f"CPUJOB END t={a + secs} workers={workers} secs={secs} gb=9", f"20:0{n}:59 COTENANT OFF at feed {500 + 500 * n}"]
    return "\n".join(out + ["20:09:00 DRIVER END"]) + "\n" + extra


def _csv(t0=1000, busy=93, idle=12, starts=2, secs=100, until=None):
    rows = ["t,busy_pct"]
    for t in range(t0 - 100, until or (t0 + 300 * starts + 100), 5):
        on = any(t0 + n * 300 <= t <= t0 + n * 300 + secs for n in range(starts))
        rows.append(f"{t},{busy if on else idle}")
    return "\n".join(rows) + "\n"


class TheEffect(unittest.TestCase):
    def test_the_registered_load_passes(self):
        c = B.cpu_job(_cot(), _csv(), 44)
        self.assertEqual(c["bad"], [])
        self.assertEqual((c["starts"], c["workers_min"], c["wrote"]), (2, 44, False))
        self.assertGreater(c["util_busy"], 85); self.assertLess(c["util_quiet"], 30)

    def test_a_cpu_that_was_not_loaded_is_not_read(self):
        self.assertTrue(any("CPU utilisation" in b for b in B.cpu_job(_cot(), _csv(busy=60), 44)["bad"]))
        self.assertTrue(any("CPU sample" in b for b in B.cpu_job(_cot(), "t,busy_pct\n", 44)["bad"]))      # no sampler file: not assumed

    def test_fewer_workers_one_start_or_no_copies_are_said(self):
        self.assertTrue(any("workers" in b for b in B.cpu_job(_cot(workers=20), _csv(), 44)["bad"]))
        self.assertTrue(any("started 1 time" in b for b in B.cpu_job(_cot(starts=1), _csv(starts=1), 44)["bad"]))
        self.assertTrue(any("copies above zero" in b for b in B.cpu_job(_cot(gb=0.0), _csv(), 44)["bad"]))
        self.assertTrue(any("no line of the CPU job" in b for b in B.cpu_job("20:00:00 COTENANT ON at feed 250\n20:01:00 COTENANT ON at feed 750\n", _csv(), 44)["bad"]))

    def test_a_writer_that_wrote_or_a_job_that_stopped_by_itself_is_said(self):
        self.assertTrue(any("wrote to the SSD" in b for b in B.cpu_job(_cot(extra="W 19067305984 2273 0 0\n"), _csv(), 44)["bad"]))
        self.assertTrue(any("wrote to the SSD" in b for b in B.cpu_job(_cot(extra="DONE 429991657472 1 0 ''\n"), _csv(), 44)["bad"]))
        self.assertTrue(any("by itself" in b for b in B.cpu_job(_cot(extra="20:01:30 WRITER STOPPED BY ITSELF at feed 300 after 9 s (its cap)\n"), _csv(), 44)["bad"]))

    def test_live_it_passes_while_the_job_is_off_and_judges_it_while_on(self):
        self.assertEqual(B.cpu_job("20:00:00 DRIVER START\n", "t,busy_pct\n", 44, live=True)["bad"], [])            # not started yet
        self.assertEqual(B.cpu_job(_cot(), _csv(), 44, live=True)["bad"], [])                                     # both phases over
        on = _cot(starts=1).split("CPUJOB END")[0]                                                                # the first phase still running
        self.assertEqual(B.cpu_job(on, _csv(starts=1, until=1100), 44, live=True)["bad"], [])
        self.assertTrue(any("CPU utilisation" in b for b in B.cpu_job(on, _csv(starts=1, busy=40, until=1100), 44, live=True)["bad"]))
        self.assertTrue(any("workers" in b for b in B.cpu_job(on.replace("workers=44 gb_s", "workers=3 gb_s"), _csv(starts=1, until=1100), 44, live=True)["bad"]))

    def test_the_busy_requests_are_the_registered_index_ranges(self):
        self.assertEqual([B.busy(i) for i in (0, 249, 250, 499, 500, 749, 750, 999)], [False, False, True, True, False, False, True, True])


def _arm(whole, busy_extra, seed, bad=(), share=(97.0, 96.0)):
    rng = random.Random(seed)
    by = {i: whole + (busy_extra if B.busy(i) else 0.0) + rng.gauss(0, 0.4) for i in range(1000)}
    dec = {"quiet": {"loaded_share": share[0]}, "busy": {"loaded_share": share[1]}}
    return {"arm": f"a{seed}", "by": by, "bad": list(bad), "whole": sum(by.values()) / 1000, "dec": dec, "pre": None, "cpu": {},
            "busy": sum(t for i, t in by.items() if B.busy(i)) / 500, "quiet": sum(t for i, t in by.items() if not B.busy(i)) / 500}


def _session(x=(5.0, 1.0), n=(8.0, 1.0), a=(5.1, 1.2), share=(97.0, 96.0), bad=None, drop=()):
    s = {"n": _arm(*n, 1), "a": _arm(*a, 2), "h": _arm(4.9, 1.0, 3), "e": _arm(5.2, 1.2, 4), "x": _arm(*x, 5, share=share), "q": _arm(4.9, 1.0, 6), "j": _arm(4.9, 1.0, 7), "s": _arm(4.9, 1.0, 8)}
    for k in (bad or ()):
        s[k]["bad"] = ["a check failed"]
    for k in drop:
        del s[k]
    return s


class TheReading(unittest.TestCase):
    def test_holds_when_decision_1_is_level_with_the_better_fixed_policy(self):
        r = B.reading(_session())
        self.assertEqual(r["outcome"], "DECISION 1 HOLDS")
        self.assertEqual(r["best"], {"whole": "a", "busy": "a"})

    def test_adapts_when_its_loaded_share_moves_by_twenty_points(self):
        self.assertEqual(B.reading(_session(share=(97.0, 60.0)))["outcome"], "DECISION 1 ADAPTS")
        self.assertEqual(B.reading(_session(share=(97.0, 80.0)))["outcome"], "DECISION 1 HOLDS")

    def test_loses_when_it_is_behind_on_the_busy_requests_alone(self):
        r = B.reading(_session(x=(5.0, 2.5)))                    # level on the quiet requests, 1.3 s behind always load on the busy ones
        self.assertEqual(r["outcome"], "DECISION 1 LOSES")

    def test_a_moved_share_does_not_turn_a_loss_into_adapts(self):
        self.assertEqual(B.reading(_session(x=(6.5, 1.0), share=(97.0, 20.0)))["outcome"], "DECISION 1 LOSES")

    def test_not_read_when_a_bar_arm_failed_a_check_and_read_when_only_a_described_arm_did(self):
        self.assertEqual(B.reading(_session(bad=("a",)))["outcome"], "NOT READ")
        r = B.reading(_session(bad=("h", "j")))
        self.assertEqual(r["outcome"], "DECISION 1 HOLDS")
        self.assertNotIn("xh", r["pairs"]); self.assertNotIn("jq", r["pairs"]); self.assertIn("qx", r["pairs"])
        self.assertEqual(len(r["not_read"]), 2)

    def test_running_until_all_eight_arms_are_there(self):
        self.assertEqual(B.reading(_session(drop=("j",)))["outcome"], "RUNNING")
        self.assertEqual(B.reading(_session(drop=("s",)))["outcome"], "RUNNING")                       # the eighth arm, amended 11-15
        self.assertEqual(B.KINDS, ("n", "a", "h", "e", "x", "q", "j", "s"))            # s: amended 11-15 before the start

    def test_the_new_arm_is_named_as_the_policy_not_their_system(self):
        self.assertEqual(B.NAMES["h"], "always load + preload (CachedAttention-style)")
        for p in (("x", "h"), ("q", "h"), ("j", "h")):
            self.assertIn(p, B.PAIRS)

    def test_the_json_drops_the_per_request_lists(self):
        s = _session(); d = json.loads(json.dumps(B.to_json(s, B.reading(s))))
        self.assertNotIn("by", d["arms"]["x"]); self.assertIn("outcome", d)

    def test_decision_lines_are_read_per_phase(self):
        line = ("(EngineCore pid=1) RLKV-DEC req=cmpl-rlkv%06d-0-ab L=6765 gpu=0 hits=3328 hC=0 hS=13 p_us=%d rC_mbps=0 rS_mbps=%d waitS_ms=65 cut=3328 "
                "class=%s tie=0 t_load_ms=%d t_rec_ms=0 rtt_us=1 rule_us=1 pf=1 admit_ms=1\n")
        t = line % (10, 250, 2500, "all", 150) + line % (300, 400, 900, "recompute", 0) + line % (301, 400, 900, "all", 600)
        d = B.decisions(t)
        self.assertEqual((d["quiet"]["hits"], d["quiet"]["loaded"], d["quiet"]["rs_mbps"]), (1, 1, 2500))
        self.assertEqual((d["busy"]["hits"], d["busy"]["loaded"], d["busy"]["recomputed"], d["busy"]["loaded_share"]), (2, 1, 1, 50.0))
        self.assertEqual(d["busy"]["p_us"], 400)


class TheRunner(unittest.TestCase):
    def setUp(self):
        self.t = _read(RUNNER)

    def test_it_is_t241s_outside_the_named_lines(self):
        mine = set(self.t.split("\n"))
        theirs = [l for l in _read(PARENT).split("\n") if l.strip() and not l.startswith("#")]
        gone = [l for l in theirs if l not in mine and l.replace("t241", "t256").replace("T241", "T256") not in mine]
        self.assertLess(len(gone), 30, gone[:5])
        for keep in ("phase_llama31() { MODEL=unsloth/Llama-3.1-8B-Instruct; TP=2; KV_BYTES=4294967296; LM_DISK_GB=200; }",
                     "LM_CPU_GB=4; LM_REQS=1000; LM_MEM_MAX=120G;", 'tools/cool_down.sh auto 1200 "$LOG"', "--max-model-len 8192",
                     "export TIER_DIR=/mnt/tier/ssd_tier; LM_DISK_DIR=/mnt/tier/lmcache_disk", "= crucial ] ||"):
            self.assertIn(keep, self.t)

    def test_the_other_job_is_the_cpu_job_by_request_count_and_writes_nothing(self):
        self.assertIn("COTENANT_RATE=max; COTENANT_MODE=phases", self.t)
        self.assertIn("COTENANT_PH=250;", self.t)
        self.assertIn('CPU_WORKERS=$(( $(nproc) - 4 )); CPU_BUF_MB=256', self.t)
        self.assertIn('export RLKV_COTENANT_WRITER=".venv/bin/python3 tools/cpu_cotenant.py --workers $CPU_WORKERS --buf-mb $CPU_BUF_MB"', self.t)
        self.assertNotIn("cotenant_probe.py writer", "\n".join(l for l in self.t.split("\n") if not l.lstrip().startswith("#")))
        drv = _read(os.path.join(REPO, "tools", "cotenant_phases.sh"))
        self.assertIn('WRITER=${RLKV_COTENANT_WRITER:-".venv/bin/python3 tools/cotenant_probe.py writer"}', drv)   # the variable the runner sets
        self.assertIn('elif [ "$ON" = 0 ] && [ -n "$WPID" ]; then', drv)                                             # phases mode stops it at the OFF mark

    def test_seven_arms_in_the_registered_order(self):
        line = next(l for l in self.t.split("\n") if l.startswith('LIST="'))
        cells = line.split('"')[1].split(" ")
        self.assertEqual([c.split("|")[0][-7:] for c in cells], [k + "_s16b4" for k in "nahexqjs"])   # s last: the amendment of 11-15
        self.assertEqual([c.split("|")[5] for c in cells], ["N", "A", "H", "E", "X", "Q", "J", "S"])
        self.assertIn('S) E="$ENV_S";;', self.t)
        self.assertIn('ENV_S="$ENV_Z $NOW_ENV $F2_ENV $RR_ENV"', self.t)                                # T242's arm s, unchanged
        self.assertEqual(B.S_BANNERS[0][-1], "PREFETCH RATE RULE ACTIVE")
        for p in (("s", "x"), ("s", "q"), ("s", "j")):
            self.assertIn(p, B.PAIRS)
        self.assertIn('H) E="$ENV_H";;', self.t)

    def test_always_load_plus_preload_is_t179s_arm_with_the_pinned_share_of_q_and_j(self):
        self.assertIn('LOAD_ALL_ENV="RLKV_SCHED_COIN=1.0 RLKV_SCHED_COIN_SEED=165"', self.t)
        self.assertIn('ENV_H="$TIMERS_ENV $MEASURE_ENV_L $RULE_ENV $LOAD_ALL_ENV $FIX_ENV $PREFETCH_ENV"', self.t)
        self.assertIn('PREFETCH_ENV="RLKV_PREFETCH_AT_ARRIVAL=1 RLKV_PREFETCH_PIN_FRAC=0.5 RLKV_PREFETCH_TTL_S=120 RLKV_PREFETCH_MIN_AHEAD=1"', self.t)
        for v in ("$PROBE_ENV", "$NOW_ENV", "$DRIVE_ENV", "$G2_ENV", "$OFF_ENV"):                 # no decision-1 pricing, no gate
            self.assertNotIn(v, self.t.split('ENV_H="')[1].split('"')[0])
        self.assertIn('grep -c "SCHED COIN MODE ACTIVE p_load=1.00"', self.t)
        self.assertIn('[ "${H_COIN:-0}" -ge 1 ] && [ "${H_PF:-0}" -ge 1 ] && [ "${H_PIN:-0}" -ge 1 ] && [ "${H_BAD:-0}" = 0 ] ||', self.t)

    def test_the_estimate_carries_the_crucials_constants_for_this_model(self):
        self.assertIn('llama31) OFF_C="RLKV_SCHED_OFFLINE_P_US=243 RLKV_SCHED_OFFLINE_RS_MBPS=2198";;', self.t)
        self.assertEqual((B.P_US, B.RS_MBPS), (243, 2198))

    def test_the_effect_is_verified_in_the_run_and_at_its_end_and_the_writer_check_is_gone(self):
        self.assertIn('tools/analyze_busy_cpu.py --effect-live "$ARM" --workers "$CPU_WORKERS"', self.t)
        self.assertIn('tools/analyze_busy_cpu.py --effect "$ARM" --workers "$CPU_WORKERS" >> $LOG 2>&1 || { say "  $ARM: the CPU was not loaded as registered -- not banked"; touch "logs/.effect_fail_${ARM}"; }', self.t)
        self.assertIn('echo "t,busy_pct" > "logs/cpu_busy_${ARM}.csv"', self.t)
        code = "\n".join(l for l in self.t.split("\n") if not l.lstrip().startswith("#"))
        self.assertNotIn("CT_FULL", code); self.assertNotIn("want 2), starts that reached", code)

    def test_another_users_work_stops_the_session_before_the_arm(self):
        self.assertIn("tools/cpu_cotenant.py foreign --secs 60 --pct 50", self.t)
        i = self.t.index("tools/cpu_cotenant.py foreign --secs 60 --pct 50"); j = self.t.index("nohup systemd-run")
        self.assertLess(i, j)                                                           # before the engine
        self.assertIn('touch logs/T256_HOLD "logs/.effect_fail_${ARM}"', self.t)
        self.assertIn('[ -f logs/T256_HOLD ] && { say "logs/T256_HOLD is set -- $ARM and the cells after it are not started"; break; }', self.t)

    def test_the_sampler_dies_with_the_runner_and_the_names_are_its_own(self):
        self.assertIn('[ -n "$CS_PID" ] && kill "$CS_PID" 2>/dev/null; rmdir "$LOCK"', self.t)
        self.assertIn("--unit=rlkv-t256-${ARM}", self.t)
        self.assertIn("LOG=logs/t256_busy_cpu_${SUFFIX}${PHASE}_chain.log", self.t)
        self.assertIn("=== T256 COMPLETE", self.t)

    def test_bash_parses_both_scripts(self):
        for f in (RUNNER, LAUNCHER):
            self.assertEqual(subprocess.run(["bash", "-n", f], capture_output=True).returncode, 0, f)


class TheLauncher(unittest.TestCase):
    def setUp(self):
        self.t = _read(LAUNCHER)
        self.code = "\n".join(l for l in self.t.split("\n") if not l.startswith("#"))

    def test_it_follows_a_new_t254_marker_and_holds_without_the_word(self):
        self.assertIn("PRED=T254; PREDLOG=logs/t254_launch.log", self.code)
        self.assertIn('until [ "$(marks)" -gt "$N0" ]; do sleep 60; done', self.code)
        self.assertIn("[ -f logs/T256_GO ] || touch logs/T256_HOLD", self.code)
        self.assertIn('[ -f logs/T256_GO ] || stop "logs/T256_GO is absent', self.code)

    def test_it_ends_without_releasing_or_starting_any_other_task(self):
        for f in re.findall(r"logs/(T\d+_[A-Z]+)", self.code):
            self.assertTrue(f.startswith("T256_"), f)
        self.assertEqual(sorted(set(re.findall(r"scripts/[a-z0-9_]+\.sh", self.code))), ["scripts/t256_busy_cpu_llama31.sh"])
        self.assertNotIn("launcher_watchdog", self.code)
        self.assertNotIn("exec ", self.code)
        self.assertTrue(self.code.rstrip().endswith("exit $RC_ALL"))
        for d in ("scripts", "tools"):                 # only T255's launcher (the user: T255 is the task after this one) waits for its marker
            for f in os.listdir(os.path.join(REPO, d)):
                p = os.path.join(REPO, d, f)
                if os.path.isfile(p) and f.endswith((".sh", ".py")) and f not in ("gated_t256_launch.sh", "t256_busy_cpu_llama31.sh", "analyze_busy_cpu.py", "gated_t255_launch.sh"):
                    self.assertNotIn("t256_launch.log", _read(p), f)

    def test_the_gate_the_responder_the_crucial_and_the_names(self):
        self.assertEqual(self.code.count('tools/chain_gate.sh "$RUNNER"'), 2)
        self.assertIn("= crucial ] || stop", self.code)
        self.assertIn("SESSION=${RLKV_T256_SESSION:-llama31 b1 forward}", self.code)
        self.assertIn("for K in n a h e x q j; do echo lm_${SFX}v${K}_s16b4; done", self.code)
        self.assertEqual(B.SESSION, "lm_b1")
        chain = os.path.join(REPO, "logs", "t256_busy_cpu_b1llama31_chain.log")
        for f in os.listdir(os.path.join(REPO, "results", "prefetch_ceiling")):   # survives its own run
            if f.startswith(B.SESSION + "v") and f.endswith("_s16b4.json"):
                self.assertTrue(os.path.exists(chain) and f[:-5] in _read(chain), f)

    def test_no_auto_start_list_names_it(self):
        self.assertNotEqual(os.path.basename(LAUNCHER), "t256_launch.sh")
        self.assertNotIn("t256", _read(os.path.join(REPO, "tools", "launcher_watchdog.sh")).lower())


class TheRegistration(unittest.TestCase):
    def test_the_note_says_what_is_expected_before_the_run(self):
        t = _read(NOTE)
        for s in ("DECISION 1 HOLDS", "DECISION 1 ADAPTS", "DECISION 1 LOSES", "NOT READ", "250-499", "750-999", "lm_b1", "44", "256 MB",
                  "always load + preload", "CachedAttention-style", "not their system", "priced as nearly free", "could not be calibrated", "one session"):
            self.assertIn(s, t)

    def test_the_queue_row(self):
        q = json.loads(_read(os.path.join(REPO, "data", "task_queue.json")))
        rows = q["tasks"] if isinstance(q, dict) else q
        row = next(r for r in rows if r["id"] == "T256")
        self.assertLessEqual(len(row["status"]), 60)
        self.assertRegex(row["status"], r"^(held|next|running|done)")            # must survive its own run
        self.assertIn("scripts/t256_busy_cpu_llama31.sh", row["runner"])
        self.assertIn("DECISION 1 HOLDS", row["passes_if"])
        t255 = next(r for r in rows if r["id"] == "T255")
        if not str(t255["status"]).startswith("done") and not str(row["status"]).startswith("done"):
            self.assertLess(row["order"], t255["order"])                         # the user, 11-15: T256 is task 6, T255 task 7


if __name__ == "__main__":
    unittest.main()
