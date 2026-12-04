"""T263 (2026-11-16): one run whose load changes -- tools/cotenant_schedule.sh, scripts/t263_dynamic_llama31.sh,
scripts/gated_t263_launch.sh, tools/analyze_changing_load_pilot.py, the queue row and the registration.

Pinned: the driver follows the schedule on a growing feed with stand-in jobs (4 writer starts in phases 1 3 6 8, 3 CPU-job starts in
phases 2 5 8, a job that spans a boundary is not restarted, everything stops with the driver) and refuses a bad schedule; the runner
runs seven arms of 2,000 requests in the registered order with the registered switches and schedule under T263's own names; the
launcher is held on logs/T263_GO, follows a NEW T255 marker and starts nothing after itself; the reader's conditions, its own block
errors over 2,000 requests, the other-job check and the two bars. Must survive its own run: no absence of its own files is pinned."""
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
import analyze_changing_load_pilot as R  # noqa: E402


def read(p):
    with open(os.path.join(REPO, p)) as fh:
        return fh.read()


class TheDriver(unittest.TestCase):
    def test_it_follows_the_schedule_and_stops_with_its_jobs(self):
        d = tempfile.mkdtemp(prefix="t263_drv_"); fake = os.path.join(d, "fake"); feed = os.path.join(d, "feed"); log = os.path.join(d, "log")
        with open(fake, "w") as fh:
            fh.write("#!/bin/bash\nexec sleep 300\n")
        os.chmod(fake, 0o755); open(feed, "w").close()
        env = dict(os.environ, RLKV_COTENANT_WRITER=fake, RLKV_COTENANT_CPUJOB=fake)
        p = subprocess.Popen(["bash", os.path.join(REPO, "tools", "cotenant_schedule.sh"), feed, log, os.path.join(d, "w"), "q,s,c,b,q,c,s,q,b,q", "2", "430", "4"], env=env)
        try:
            for _ in range(21):
                with open(feed, "a") as fh:
                    fh.write("x\n")
                time.sleep(1.25)
        finally:
            p.terminate(); p.wait(timeout=20)
        t = open(log).read()
        self.assertEqual([int(k) for k in re.findall(r"SSD ON at feed \d+ phase (\d+)", t)], [1, 3, 6, 8])
        self.assertEqual([int(k) for k in re.findall(r"CPU ON at feed \d+ phase (\d+)", t)], [2, 5, 8])
        self.assertEqual(len(re.findall(r"SSD OFF", t)), 4); self.assertEqual(len(re.findall(r"CPU OFF", t)), 3)
        self.assertIn("DRIVER END", t); self.assertNotIn("DIED", t)
        self.assertEqual(subprocess.run(["pgrep", "-f", fake], capture_output=True, text=True).stdout.strip(), "", "a job outlived the driver")

    def test_a_bad_schedule_or_directory_is_refused(self):
        run = lambda *a: subprocess.run(["bash", os.path.join(REPO, "tools", "cotenant_schedule.sh"), *a], capture_output=True, text=True)  # noqa: E731
        self.assertEqual(run("/tmp/f", "/tmp/l", "/tmp/t263x", "q,z").returncode, 2)
        self.assertEqual(run("/tmp/f", "/tmp/l", "/etc/t263x", "q,s").returncode, 2)
        self.assertEqual(run("/tmp/f", "/tmp/l", "/tmp/t263x", "q,s", "0").returncode, 2)


class TheRunner(unittest.TestCase):
    s = read("scripts/t263_dynamic_llama31.sh")

    def test_seven_arms_of_2000_in_order(self):
        cells = re.search(r'^LIST="(.*?)"', self.s, re.M).group(1).split()
        self.assertEqual([c.split("|")[0] for c in cells], ["${LMP}${P}%s_s16b4" % k for k in "shxqean"])
        self.assertTrue(all(c.split("|")[4] == "2000" for c in cells))

    def test_the_schedule_and_the_driver(self):
        self.assertIn('COTENANT_SCHEDULE="q,s,c,b,q,c,s,q,b,q"', self.s)
        self.assertIn("COTENANT_PH=200; COTENANT_MAX_GB=430; COTENANT_FOOT_GB=100", self.s)
        self.assertIn('bash tools/cotenant_schedule.sh "$PWD/logs/ttft_feed_${ARM}.jsonl" "$PWD/logs/cotenant_${ARM}.log" "$TIER_DIR/cotenant" "$COTENANT_SCHEDULE" $COTENANT_PH $COTENANT_MAX_GB $CPU_WORKERS &', self.s)
        self.assertNotIn("bash tools/cotenant_phases.sh", self.s)
        self.assertIn("unset RLKV_COTENANT_WRITER RLKV_COTENANT_CPUJOB", self.s)
        self.assertIn('tools/analyze_changing_load_pilot.py --effect "$ARM"', self.s); self.assertIn('tools/analyze_changing_load_pilot.py --effect-live "$ARM"', self.s)

    def test_the_switches(self):
        self.assertIn('ENV_S="$ENV_S $FAST_ENV $DEVQ_ENV RLKV_PREFETCH_RR_DEVQ=1"; ENV_Q="$ENV_Q $FAST_ENV $DEVQ_ENV"', self.s)
        self.assertIn('case $K in N|A) WANT="0 0";; H|E) WANT="1 0";; X|Q|S) WANT="1 1";; esac', self.s)
        code = [l for l in self.s.splitlines() if not l.lstrip().startswith("#")]
        self.assertEqual(sum(l.count("RLKV_PREFETCH_RR_DEVQ=1") for l in code), 1)

    def test_own_names(self):
        for w in ("LOG=logs/t263_dynamic_${SUFFIX}${PHASE}_chain.log", "--unit=rlkv-t263-${ARM}", "logs/T263_HOLD", "=== T263 COMPLETE"):
            self.assertIn(w, self.s)
        self.assertNotIn("logs/T261_HOLD", self.s)


class TheLauncher(unittest.TestCase):
    s = read("scripts/gated_t263_launch.sh")

    def test_held_after_a_new_t255_marker(self):
        self.assertIn("[ -f logs/T263_GO ] || touch logs/T263_HOLD", self.s)
        self.assertIn("PRED=T255; PREDLOG=logs/t255_launch.log", self.s)
        self.assertIn('until [ "$(marks)" -gt "$N0" ]; do sleep 60; done', self.s)
        self.assertIn("SESSION=${RLKV_T263_SESSION:-llama31 d1 forward}", self.s)
        self.assertIn("for K in s h x q e a n; do echo lm_${SFX}v${K}_s16b4; done", self.s)

    def test_it_starts_nothing_after_itself(self):
        tail = self.s[self.s.index('say "the reading: tools/analyze_changing_load_pilot.py"'):]
        self.assertNotRegex(tail, r"bash scripts/|touch logs/T2\d\d_GO|rm -f logs/T2\d\d_HOLD")


class TheReader(unittest.TestCase):
    def test_conditions_by_request_index(self):
        self.assertEqual([R.cond_of(i) for i in (0, 199, 200, 450, 700, 999, 1000, 1300, 1500, 1700, 1999, 2500)],
                         ["q", "q", "s", "c", "b", "q", "c", "s", "q", "b", "q", "q"])
        self.assertEqual((R.PH, R.NREQ, len(R.SCHEDULE)), (200, 2000, 10))

    def test_block_errors_reach_the_second_thousand(self):
        a = {i: 2.0 + (1.0 if i >= 1000 else 0.0) for i in range(2000)}; b = {i: 2.0 for i in range(2000)}
        m, se = R.paired(a, b)
        self.assertAlmostEqual(m, 0.5); self.assertGreater(se, 0.0)
        self.assertAlmostEqual(R.paired(a, b, lambda i: i >= 1000)[0], 1.0)

    def _log(self, w=(1, 3, 6, 8), c=(2, 5, 8), gb=(300, 300, 300, 300), died=False):
        t = "DRIVER START\n" + "".join(f"SSD ON at feed {k * 200} phase {k}\n" for k in w) + "".join(f"CPU ON at feed {k * 200} phase {k}\n" for k in c)
        t += "".join(f"DONE {int(g * 1e9)} 0 0 ''\n" for g in gb) + "CPUJOB START t=1000 workers=44 buf_mb=256\nCPUJOB END t=1100 workers=44 secs=100 gb=1\n"
        return t + ("CPU JOB DIED at feed 5 phase 2\n" if died else "") + "DRIVER END\n"

    def test_the_other_job_check(self):
        csv = "t,busy_pct\n" + "".join(f"{t},{99 if 1000 <= t <= 1100 else 9}\n" for t in range(900, 1200, 5))
        self.assertEqual(R.other_jobs(self._log(), csv)["bad"], [])
        self.assertTrue(R.other_jobs(self._log(w=(1, 3, 6)), csv)["bad"])
        self.assertTrue(R.other_jobs(self._log(c=(2, 5)), csv)["bad"])
        self.assertTrue(R.other_jobs(self._log(gb=(300, 300, 300, 10)), csv)["bad"])
        self.assertTrue(R.other_jobs(self._log(died=True), csv)["bad"])
        self.assertTrue(R.other_jobs(self._log(), csv.replace(",99", ",40"))["bad"])
        self.assertEqual(R.other_jobs("DRIVER START\nSSD ON at feed 200 phase 1\n", csv, live=True)["bad"], [], "mid-run: only a dead job or an idle CPU fails")

    def test_the_registered_switches_and_arms(self):
        self.assertEqual(R.KINDS, ("s", "h", "x", "q", "e", "a", "n"))
        self.assertEqual(R.WANT["s"], (1, 1, 1)); self.assertEqual(R.WANT["q"], (1, 1, 0)); self.assertEqual(R.WANT["h"], (1, 0, 0)); self.assertEqual(R.WANT["a"], (0, 0, 0))


class TheQueueAndTheRegistration(unittest.TestCase):
    def test_the_queue_row(self):
        row = [t for t in json.loads(read("data/task_queue.json"))["tasks"] if t["id"] == "T263"]
        self.assertEqual(len(row), 1)
        self.assertLessEqual(len(row[0]["status"]), 60); self.assertRegex(row[0]["status"], r"^(held|next|running|done)")
        self.assertIn("gated_t263_launch.sh", row[0]["runner"])

    def test_the_registration(self):
        s = read("docs/notes/changing_load_pilot_2026-11-16.md")
        for w in ("D1", "D2", "FOLLOWS", "BEHIND", "HOLDS", "LOSES", "NOT READ", "q s c b q c s q b q", "2,000"):
            self.assertIn(w, s)


if __name__ == "__main__":
    unittest.main()
