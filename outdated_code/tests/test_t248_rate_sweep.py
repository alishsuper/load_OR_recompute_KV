"""T248 (11-13): the offered-rate sweep. The runner is T241's outside the named lines (open loop, four arms, a rate argument); the
launcher runs three unused sessions behind a NEW T246 marker and holds itself; the reader counts every offered request."""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
def _here_or_outdated(*parts):          # 11-24: the retired tasks' runners moved under outdated_code/, same paths below it
    p = os.path.join(REPO, *parts)
    return p if os.path.exists(p) else os.path.join(REPO, "outdated_code", *parts)
sys.path.insert(0, os.path.join(REPO, "tools")); sys.path.insert(0, os.path.join(REPO, "tests"))
import t248_analysis as S  # noqa: E402
from test_analyze_heavy_writer_llama31 import LOG, SERVE  # noqa: E402


def _read(*p):
    with open(_here_or_outdated(*p)) as fh:
        return fh.read()


RUN, T241, LAUNCH = _read("scripts", "t248_rate_sweep_llama31.sh"), _read("scripts", "t241_heavy_writer_llama31.sh"), _read("scripts", "gated_t248_launch.sh")
SESS = "llama31 h3 forward 0.35|llama31 i3 reverse 0.50|llama31 j3 forward 0.65"


class TheRunner(unittest.TestCase):
    def test_it_is_t241s_outside_the_named_lines(self):
        def same(t):
            t = t[t.index("export TIER_DIR="):]
            return [x for x in t.split("\n") if not re.search(r"t24[18]|T24[18]|LIST=|--rate |requests per arm: 1000", x)]
        self.assertEqual(same(RUN), same(T241), "the runner departs from T241's outside the named lines")
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, "scripts", "t248_rate_sweep_llama31.sh")]).returncode, 0)

    def test_the_load_is_open_loop_at_the_registered_rate(self):
        self.assertIn("--arrivals poisson --rate $RATE --burst 1 --timeout 1800 --label lmcache --limit $LM_REQS", RUN)
        self.assertNotIn("--concurrency", RUN.split("--arrivals poisson", 1)[1].split("\n", 1)[0])
        self.assertIn('RATE=${4:-}; case "$RATE" in 0.35|0.50|0.65) ;;', RUN)
        client = _read("bench_client.py")
        self.assertIn('choices=("poisson", "trace")', client); self.assertIn("if args.concurrency:", client)      # no cap -> the open-loop path
        for rate in ("", "0.40"):
            r = subprocess.run(["bash", os.path.join(REPO, "scripts", "t248_rate_sweep_llama31.sh"), "llama31", "zz", "forward", rate], capture_output=True, text=True)
            self.assertEqual(r.returncode, 2, rate); self.assertIn("rate must be", r.stdout)

    def test_four_arms_and_t241s_writer(self):
        line = RUN.split('LIST="', 1)[1].split("\n", 1)[0]
        self.assertEqual(re.findall(r"\|1000\|([A-Z])", line.split("   #")[0]), list("NAXJ"))
        self.assertIn("COTENANT_PH=250; COTENANT_MAX_GB=430; COTENANT_FOOT_GB=100", RUN); self.assertRegex(RUN, r"(?m)^COTENANT_RATE=max; COTENANT_MODE=fixed ")
        self.assertNotIn("T248", T241)


class TheLauncher(unittest.TestCase):
    def test_it_waits_for_a_new_t246_marker_and_holds_itself(self):
        self.assertIn("PRED=T246; PREDLOG=logs/t246_launch.log; N0=$(grep -cE", LAUNCH); self.assertIn('-gt "${N0:-0}" ]; do sleep 60; done', LAUNCH)
        self.assertIn("[ -f logs/T248_GO ] || touch logs/T248_HOLD", LAUNCH); self.assertIn("while [ -f logs/T248_HOLD ]; do", LAUNCH)
        self.assertIn("RUNNER=scripts/t248_rate_sweep_llama31.sh", LAUNCH); self.assertIn("=== T248 FINISHED", LAUNCH)
        self.assertIn('bash "$RUNNER" "$PHASE" "$SFX" "$ORDER" "$RATE"; RC=$?', LAUNCH)
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, "scripts", "gated_t248_launch.sh")]).returncode, 0)
        self.assertNotIn("gated_t248_launch.sh", _read("tools", "launcher_watchdog.sh"))

    def test_three_unused_sessions_one_a_rate(self):
        self.assertEqual(LAUNCH.count("${RLKV_T248_SESSIONS:-" + SESS + "}"), 2)
        self.assertEqual(S.SESSIONS, (("lm_h3", 0.35), ("lm_i3", 0.50), ("lm_j3", 0.65)))
        self.assertIn("echo lm_h3v${K}_s16b4 lm_i3v${K}_s16b4 lm_j3v${K}_s16b4", LAUNCH)
        for other in os.listdir(os.path.join(REPO, "scripts")):
            if other.startswith("gated_") and other != "gated_t248_launch.sh":
                self.assertNotRegex(_read("scripts", other), r"lm_h3v|lm_i3v|lm_j3v|llama31 h3 |llama31 i3 |llama31 j3 ", f"{other} reserves a session name")
        if not os.path.exists(os.path.join(REPO, "logs", "t248_launch.log")):
            for a in ("lm_h3vn", "lm_i3vx", "lm_j3vj"):
                self.assertFalse(os.path.exists(os.path.join(REPO, "results", "prefetch_ceiling", f"{a}_s16b4.json")), "the session name is taken")

    def test_the_chain_order(self):
        """11-13 (the user: "maybe swap with estimate sessions"): Mistral -> the rate sweep -> the clock writer -> the estimate sessions."""
        self.assertIn("PRED=T248; PREDLOG=logs/t248_launch.log", _read("scripts", "gated_t242b_launch.sh"))
        self.assertIn("PRED=T242; PREDLOG=logs/t242_launch.log;", _read("scripts", "gated_t247_launch.sh"))


class TheReading(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(); self.addCleanup(shutil.rmtree, self.root)
        os.makedirs(os.path.join(self.root, "results", "prefetch_ceiling")); os.makedirs(os.path.join(self.root, "logs"))

    def _arm(self, prefix, k, fast, slow, n_slow, failed=0):
        name = S.TH.A.arm_name(prefix, k)
        res = [{"index": i, "ttft": (slow if i < n_slow else fast), "error": None} for i in range(1000 - failed)]
        res += [{"index": 1000 - failed + i, "ttft": None, "error": "timeout"} for i in range(failed)]
        with open(os.path.join(self.root, "results", "prefetch_ceiling", f"{name}.json"), "w") as fh:
            json.dump({"summary": {"duration_s": 1500.0}, "results": res}, fh)
        with open(os.path.join(self.root, "logs", f"cotenant_{name}.log"), "w") as fh:
            fh.write(LOG.format(t1="10:12:30", gb2=430000000000))
        with open(os.path.join(self.root, "logs", f"serve_lmcache_{name}.log"), "w") as fh:
            fh.write(SERVE[k])

    def _sweep(self, x_slow_high=200, j_slow=200):
        for p, rate in S.SESSIONS:
            hi = rate == 0.65
            self._arm(p, "n", 3.0, 30.0, 700 if hi else 100, failed=40 if hi else 0); self._arm(p, "a", 2.0, 60.0, 500 if hi else 150)
            self._arm(p, "x", 2.5, 30.0, x_slow_high if hi else 100); self._arm(p, "j", 2.2, 30.0, j_slow if hi else 100)
        return S.reading(root=self.root)

    def test_every_offered_request_counts(self):
        r = self._sweep(); n = r["sessions"][0.65]["n"]
        self.assertEqual((n["offered"], n["answered"]), (1000, 960)); self.assertAlmostEqual(n["att"][6], 100.0 * (960 - 700) / 1000)   # the 40 failures miss
        self.assertEqual(r["sessions"][0.35]["x"]["att"], {2: 90.0, 4: 90.0, 6: 90.0})

    def test_each_outcome(self):
        o = self._sweep()["outcome"]
        self.assertTrue(o[0].startswith("AHEAD AT THE HIGH RATE (6x attainment at 0.65: x - n +54.0, x - a +30.0")); self.assertTrue(o[1].startswith("LIGHT LOAD")); self.assertTrue(o[2].startswith("PRELOAD NOT BEHIND"))
        self.assertTrue(self._sweep(x_slow_high=450)["outcome"][0].startswith("NOT AHEAD"))
        self.assertTrue(self._sweep(j_slow=300)["outcome"][2].startswith("PRELOAD BEHIND"))
        os.remove(os.path.join(self.root, "results", "prefetch_ceiling", "lm_j3vx_s16b4.json"))
        o = S.reading(root=self.root)["outcome"]; self.assertEqual((o[0], o[2]), ("A: NOT READABLE", "C: NOT READABLE"))

    def test_an_arm_that_did_not_run_as_registered_is_not_read(self):
        self._sweep()
        with open(os.path.join(self.root, "logs", "cotenant_lm_j3vx_s16b4.log"), "w") as fh:
            fh.write("nothing")
        r = S.reading(root=self.root); self.assertTrue(r["sessions"][0.65]["x"]["bad"]); self.assertEqual(r["outcome"][0], "A: NOT READABLE")

    def test_the_registration_is_in_the_docstring_and_the_note(self):
        note = _read("docs", "notes", "t248_rate_sweep_2026-11-13.md")
        for w in ("AHEAD AT THE HIGH RATE", "NOT AHEAD", "LIGHT LOAD LEVEL", "PRELOAD NOT BEHIND", "NOT READABLE", "R = 1.65 s", "0.35, 0.50, 0.65"):
            self.assertIn(w, S.__doc__)
        for w in ("What this run is not", "Risks named before the run", "SlackServe", "0.35, 0.50, 0.65"):
            self.assertIn(w, note)
        self.assertEqual((S.A_POINTS, S.B_SECONDS, S.C_POINTS, S.D_ANSWERED, S.R_S, S.MS), (10.0, 3.0, -5.0, 950, 1.65, (2, 4, 6)))


if __name__ == "__main__":
    unittest.main()
