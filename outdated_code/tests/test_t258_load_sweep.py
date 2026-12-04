"""T258 (LS): a load sweep on one SSD, Llama-3.1-8B on the Crucial -- T241's runner with 0, 1, 2 or 3 other jobs (T241's writer,
one driver each) and four arms a level (n a x s); the reader's outcome on decision 1 against the better fixed policy at each level.
Registered 11-16: docs/notes/t258_load_sweep_2026-11-16.md. These tests must survive the task's own run."""
import json
import os
import subprocess
import sys
import tempfile
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
import t258_analysis as L  # noqa: E402

RUNNER = os.path.join(REPO, "scripts", "t258_load_sweep_llama31.sh")
LAUNCHER = os.path.join(REPO, "scripts", "gated_t258_launch.sh")
PARENT = os.path.join(REPO, "scripts", "t241_heavy_writer_llama31.sh")
NOTE = os.path.join(REPO, "docs", "notes", "t258_load_sweep_2026-11-16.md")


def _read(p):
    with open(p) as fh:
        return fh.read()


class TheRunner(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.code, cls.base = _read(RUNNER), _read(PARENT)

    def test_it_is_t241s_runner_with_the_named_changes_only(self):
        mine = set(self.code.splitlines())
        base = self.base.splitlines()
        head = 0                                      # T241's leading comment block describes T241; T258's header replaces it
        while head < len(base) and (base[head].startswith("#") or not base[head].strip()):
            head += 1
        gone = [l for l in base[head:] if l.strip() and l not in mine]
        named = ("PHASE=", 'case "$PHASE" in', "LOG=logs/t241", 'mkdir "$LOCK"', 'EV_PID=""; CT_PID=""', "trap 'restore_profile", "T241 the heavy",
                 "local NEED=", '[ "${FREE_NOW:-0}" -ge "$NEED" ]', 'rm -f "results/prefetch_ceiling/${ARM}.json.partial.json"', "--unit=rlkv-t241",
                 "co-tenant driver", "tools/cotenant_phases.sh", "CT_PID", "CT_ON", "CT_FULL", "co-tenant: $CT_ON", "T238: writer starts",
                 "did not run as registered", "verify by effect (T238", "LIST=", "analyze_heavy_writer_llama31.py", "T241 COMPLETE")
        for l in gone:
            self.assertTrue(any(w in l for w in named), "a line of T241's runner was dropped without a name: " + l[:140])
        self.assertLess(len(gone), 30)

    def test_the_setting_is_t241s(self):
        for l in ("COTENANT_PH=250; COTENANT_MAX_GB=430; COTENANT_FOOT_GB=100", "COTENANT_RATE=max; COTENANT_MODE=fixed", "LM_CPU_GB=4; LM_REQS=1000",
                  'NOW_ENV="RLKV_SCHED_RATE_NOW=1 RLKV_SCHED_PROBE_BUDGET_MS=150"', 'ENV_S="$ENV_Z $NOW_ENV $F2_ENV $RR_ENV"',
                  "phase_llama31() { MODEL=unsloth/Llama-3.1-8B-Instruct; TP=2; KV_BYTES=4294967296; LM_DISK_GB=200; }",
                  '[ "$(tools/tier_ident.sh /mnt/tier/ssd_tier 2>/dev/null | sed -n \'s/^TIER_DRIVE=//p\')" = crucial ]'):
            self.assertIn(l, self.code)

    def test_four_arms_and_the_level(self):
        self.assertIn('LIST="${LMP}${P}n_s16b4|4|stoch_a_w16|${WL}|1000|N ${LMP}${P}a_s16b4|4|stoch_a_w16|${WL}|1000|A '
                      '${LMP}${P}x_s16b4|4|stoch_a_w16|${WL}|1000|X ${LMP}${P}s_s16b4|4|stoch_a_w16|${WL}|1000|S"', self.code)
        self.assertIn('case "$COTENANT_N" in 0|1|2|3) ;;', self.code)
        for args, rc, msg in ((["llama31", "zz", "forward"], 2, "level must be 0, 1, 2 or 3"), (["llama31", "zz", "forward", "4"], 2, "level must be"),
                              (["qwen", "zz", "forward", "1"], 2, "phase must be llama31")):
            r = subprocess.run(["bash", RUNNER] + args, capture_output=True, text=True, cwd=tempfile.gettempdir())
            self.assertEqual(r.returncode, rc, r.stdout + r.stderr); self.assertIn(msg, r.stdout)

    def test_one_driver_per_job_with_its_own_directory_and_log(self):
        self.assertIn('for K_ in $(seq 1 "$COTENANT_N"); do', self.code)
        self.assertIn('if [ "$K_" = 1 ]; then CLOG="$PWD/logs/cotenant_${ARM}.log"; CDIR="$TIER_DIR/cotenant"; else CLOG="$PWD/logs/cotenant_${ARM}_${K_}.log"; '
                      'CDIR="$TIER_DIR/cotenant_${K_}"; fi', self.code)
        self.assertIn('bash tools/cotenant_phases.sh "$PWD/logs/ttft_feed_${ARM}.jsonl" "$CLOG" "$CDIR" $COTENANT_PH $COTENANT_MAX_GB $COTENANT_RATE $COTENANT_MODE &', self.code)
        self.assertIn('for P_ in $CT_PIDS; do kill -TERM "$P_" 2>/dev/null; done; for P_ in $CT_PIDS; do wait "$P_" 2>/dev/null; done', self.code)
        self.assertIn("for P_ in $CT_PIDS; do kill -TERM", self.code.split("trap '", 1)[1].split("\n", 1)[0])      # every way out stops every driver
        self.assertEqual(subprocess.run(["bash", "-c", 'n=0; for K_ in $(seq 1 0); do n=$((n+1)); done; echo $n'], capture_output=True, text=True).stdout.strip(), "0")

    def test_every_writer_is_checked_and_level_0_has_none(self):
        self.assertIn('if [ "${CT_ON:-0}" -ne 2 ] || [ "${CT_FULL:-0}" -ne 2 ]; then say "  $ARM: co-tenant $K_ did not run as registered -- not banked"; '
                      'touch "logs/.effect_fail_${ARM}"; fi', self.code)
        self.assertIn('if [ "$COTENANT_N" = 0 ]; then say "  co-tenant: level 0 -- no other job on the SSD (the writer checks do not apply)"; fi', self.code)

    def test_the_space_need_follows_the_level_and_a_misfit_is_not_retried(self):
        self.assertIn("local NEED=$((TP * LM_DISK_GB + 50 + COTENANT_FOOT_GB * COTENANT_N))", self.code)
        self.assertIn('touch "logs/.t258_nospace_${ARM}"; return 1; }', self.code)
        self.assertIn('[ -f "logs/.t258_nospace_$1" ] && { say "$1 NOT RUN: it does not fit on the SSD at level $COTENANT_N (T258 (3)) -- not retried"', self.code)
        need = lambda lv: 2 * 200 + 50 + 100 * lv  # noqa: E731
        self.assertEqual([need(lv) for lv in range(4)], [450, 550, 650, 750])

    def test_the_reference_stays_in_its_directory(self):
        ref = self.code.split("t258_ref() {", 1)[1].split("\nlm_arm()", 1)[0]
        self.assertIn('case "$R_" in /mnt/tier/ssd_tier/ref) ;; *) return 1;; esac', ref)
        self.assertIn("count=1024 oflag=direct", ref)
        self.assertNotIn("rm -rf", ref)

    def test_no_engine_or_client_literal_and_unit_name(self):
        self.assertIn("--unit=rlkv-t258-${ARM}", self.code)
        self.assertNotIn("bench_client", self.code)
        self.assertNotIn("t241_heavy_writer_${SUFFIX}", self.code)
        self.assertIn('.venv/bin/python3 tools/t258_analysis.py "$LMP"', self.code)
        self.assertTrue(self.code.rstrip().endswith('echo "=== T258 COMPLETE $PHASE $SUFFIX level=$COTENANT_N tier=${LM_CPU_GB}GB ($ARMS) ===" >> $LOG'))


class TheLauncher(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.code = _read(LAUNCHER)

    def test_it_follows_t260_and_holds_for_the_users_word(self):
        self.assertIn("PRED=T261; PREDLOG=logs/t261_launch.log", self.code)   # the user, 11-16: after 6b, before 8 and 9
        self.assertIn('until [ "$(marks)" -ge 1 ]; do sleep 60; done', self.code)
        self.assertIn("[ -f logs/T258_GO ] || touch logs/T258_HOLD", self.code)
        self.assertIn('[ -f logs/T258_GO ] || stop "logs/T258_GO is absent', self.code)
        self.assertIn('tools/chain_gate.sh "$RUNNER"', self.code)
        self.assertIn("re-running each alone", self.code)
        self.assertTrue(self.code.rstrip().endswith("exit $RC_ALL"))
        for w in ("T256", "t256", "T255_GO", "T252_GO", "T252_HOLD", "T260_GO", "T260_HOLD", "t252_launch"):
            self.assertNotIn(w, self.code)

    def test_the_marker_count_treats_a_missing_log_as_zero(self):
        fn = [l for l in self.code.splitlines() if l.startswith("marks() {")][0]
        d = tempfile.mkdtemp(prefix="t258_marks_")
        run = lambda: subprocess.run(["bash", "-c", f'PRED=T261; PREDLOG={d}/t261_launch.log; {fn}\nmarks'], capture_output=True, text=True).stdout.strip()  # noqa: E731
        self.assertEqual(run(), "0")
        with open(os.path.join(d, "t261_launch.log"), "w") as fh:
            fh.write("=== T261 NOT RUN: x ===\n=== T261 FINISHED (worst runner exit 0) ===\n")
        self.assertEqual(run(), "2")

    def test_four_level_blocks_and_unused_names(self):
        self.assertIn("SESSIONS_STR=${RLKV_T258_SESSIONS:-llama31 ls0 forward 0|llama31 ls1 forward 1|llama31 ls2 forward 2|llama31 ls3 forward 3}", self.code)
        self.assertIn('bash "$RUNNER" "$S_PHASE" "$SFX" "$S_ORDER" "$S_LEVEL"; RC=$?', self.code)
        self.assertEqual([p for _, p in L.LEVELS], ["lm_ls0", "lm_ls1", "lm_ls2", "lm_ls3"])
        if not os.path.exists(os.path.join(REPO, "logs", "t258_launch.log")):            # before the run: every name is unused
            for _, p in L.LEVELS:
                for k in L.KINDS:
                    self.assertFalse(os.path.exists(os.path.join(REPO, "results", "prefetch_ceiling", f"{p}v{k}_s16b4.json")), (p, k))

    def test_not_in_the_watchdogs_list_and_nothing_waits_for_it(self):
        wd = _read(os.path.join(REPO, "tools", "launcher_watchdog.sh"))
        self.assertNotIn("gated_t258_launch.sh", wd)
        for d in ("scripts", "tools"):
            for f in os.listdir(os.path.join(REPO, d)):
                p = os.path.join(REPO, d, f)
                if os.path.isfile(p) and f.endswith((".sh", ".py")) and f not in ("gated_t258_launch.sh", "t258_load_sweep_llama31.sh", "t258_analysis.py"):
                    self.assertNotIn("t258_launch.log", _read(p), f)
                    self.assertNotIn("T258 FINISHED", _read(p), f)


def _arm_files(root, prefix, level, k, means, serve_extra="", writers=True, bad_bytes=False):
    """A fake banked arm: result file, serve log with the kind's banners, the level's writer logs."""
    arm = L.arm_name(prefix, k)
    os.makedirs(os.path.join(root, "results", "prefetch_ceiling"), exist_ok=True); os.makedirs(os.path.join(root, "logs"), exist_ok=True)
    res = [{"index": i, "ttft": means(i)} for i in range(1000)]
    with open(os.path.join(root, "results", "prefetch_ceiling", f"{arm}.json"), "w") as fh:
        json.dump({"summary": {}, "results": res}, fh)
    want, _ = L.BANNERS[k]
    serve = "\n".join(want)
    if k in L.MIN_RETRIEVE:
        serve += "\n{'min_retrieve_tokens': %d}" % L.MIN_RETRIEVE[k]
    if k == "s":
        serve += "\npf_pinned_bytes=1073741824"
    with open(os.path.join(root, "logs", f"serve_lmcache_{arm}.log"), "w") as fh:
        fh.write(serve + serve_extra + "\n")
    if writers:
        for p in L.writer_logs(arm, level, root):
            gb = 300 if bad_bytes else 430
            with open(p, "w") as fh:
                fh.write("10:00:00 COTENANT ON at feed 250 (writer pid 1)\nDONE %d 1 0 ''\n10:05:00 WRITER STOPPED BY ITSELF at feed 400 after 300 s\n"
                         "10:05:00 COTENANT OFF at feed 400\n10:20:00 COTENANT ON at feed 750 (writer pid 2)\nDONE %d 1 0 ''\n"
                         "10:25:00 WRITER STOPPED BY ITSELF at feed 900 after 300 s\n10:25:00 COTENANT OFF at feed 900\n10:30:00 DRIVER END\n" % (gb * 10 ** 9, gb * 10 ** 9))
    return arm


class TheReader(unittest.TestCase):
    def _world(self, x_at, bad_bytes_at=None):
        d = tempfile.mkdtemp(prefix="t258_reader_")
        for level, prefix in L.LEVELS:
            base = {"n": 18.0, "a": 13.0 + 6.0 * level}
            base["x"] = x_at(level, base)
            base["s"] = base["x"] - 0.2
            for k in L.KINDS:
                v = base[k]
                _arm_files(d, prefix, level, k, lambda i, v=v: v + (0.5 if i % 2 else -0.5), bad_bytes=(bad_bytes_at == level))
        return d

    def _read_all(self, root):
        return L.reading({lv: L.session(p, lv, root) for lv, p in L.LEVELS})

    def test_tracks_the_lower_with_a_crossover(self):
        r = self._read_all(self._world(lambda lv, b: min(b["n"], b["a"]) - 0.3))
        self.assertEqual(r["outcome"], "TRACKS THE LOWER", r["not_read"])
        self.assertEqual(r["crossover"], 1)                       # a 13 < n 18 at L0; a 19 > n 18 from L1
        self.assertEqual([r["levels"][lv]["better"] for lv, _ in L.LEVELS], ["a", "n", "n", "n"])

    def test_does_not_track_names_the_level(self):
        r = self._read_all(self._world(lambda lv, b: min(b["n"], b["a"]) + (2.0 if lv == 2 else -0.3)))
        self.assertEqual(r["outcome"], "DOES NOT TRACK")
        self.assertEqual(sorted(r["behind"]), [2])

    def test_a_writer_short_of_its_bytes_is_not_read(self):
        r = self._read_all(self._world(lambda lv, b: min(b["n"], b["a"]) - 0.3, bad_bytes_at=3))
        self.assertEqual(r["outcome"], "NOT READ")
        self.assertTrue(any("lm_ls3" in nr and "writer" in nr for nr in r["not_read"]), r["not_read"])

    def test_level_0_has_no_writer_and_every_request_is_quiet(self):
        d = tempfile.mkdtemp(prefix="t258_l0_")
        for k in L.KINDS:
            _arm_files(d, "lm_ls0", 0, k, lambda i: 10.0)
        s = L.session("lm_ls0", 0, d)
        self.assertEqual(sorted(s), sorted(L.KINDS))
        self.assertTrue(all(not v["bad"] for v in s.values()), [v["bad"] for v in s.values()])
        self.assertTrue(all(v["writing"] is None and v["quiet"] == 10.0 for v in s.values()))
        self.assertEqual(L.writer_logs("lm_ls0vn_s16b4", 0, d), [])

    def test_missing_arms_read_running(self):
        d = tempfile.mkdtemp(prefix="t258_part_")
        _arm_files(d, "lm_ls0", 0, "n", lambda i: 10.0)
        self.assertEqual(self._read_all(d)["outcome"], "RUNNING")

    def test_the_rate_variant_without_pinned_bytes_is_not_read(self):
        d = tempfile.mkdtemp(prefix="t258_pin_")
        arm = _arm_files(d, "lm_ls1", 1, "s", lambda i: 10.0)
        p = os.path.join(d, "logs", f"serve_lmcache_{arm}.log")
        _write = _read(p).replace("pf_pinned_bytes=1073741824", "pf_pinned_bytes=0")
        with open(p, "w") as fh:
            fh.write(_write)
        self.assertTrue(any("pinned" in b for b in L.session("lm_ls1", 1, d)["s"]["bad"]))

    def test_the_writer_logs_follow_the_runners_names(self):
        self.assertEqual([os.path.basename(p) for p in L.writer_logs("lm_ls3vx_s16b4", 3, "/r")],
                         ["cotenant_lm_ls3vx_s16b4.log", "cotenant_lm_ls3vx_s16b4_2.log", "cotenant_lm_ls3vx_s16b4_3.log"])


class TheRegistrationAndTheQueue(unittest.TestCase):
    def test_the_registration_names_the_outcomes_and_the_cost(self):
        note = _read(NOTE)
        for w in ("TRACKS THE LOWER", "DOES NOT TRACK", "CROSSOVER", "NOT READ", "about 20.6 TB", "about 14 h", "lm_ls0", "lm_ls3",
                  "one session", "177 %", "step 10 must be queued"):
            self.assertIn(w, note)
        for w in ("TRACKS THE LOWER", "DOES NOT TRACK", "CROSSOVER", "NOT READ", "one session"):
            self.assertIn(w, L.__doc__)

    def test_the_queue_row(self):
        q = json.loads(_read(os.path.join(REPO, "data", "task_queue.json")))
        rows = q["tasks"] if isinstance(q, dict) else q
        row = next(r for r in rows if r["id"] == "T258")
        self.assertLessEqual(len(row["status"]), 60)
        self.assertRegex(row["status"], r"^(held|next|running|done)")            # must survive its own run
        self.assertIn("scripts/t258_load_sweep_llama31.sh", row["runner"])
        self.assertIn("TRACKS THE LOWER", row["passes_if"])
        self.assertIn("DOES NOT TRACK", row["fails_if"])
        if not str(row["status"]).startswith(("done", "held")):                 # 11-16 ~09:20: after 6b, before 8 and 9; ~21:40: held for the new SSD, T255 first
            for later in ("T255", "T252"):
                t = next(r for r in rows if r["id"] == later)
                if not str(t["status"]).startswith("done"):
                    self.assertLess(row["order"], t["order"], later)
            t = next(r for r in rows if r["id"] == "T260")
            if not str(t["status"]).startswith("done"):
                self.assertLess(t["order"], row["order"])


if __name__ == "__main__":
    unittest.main()
