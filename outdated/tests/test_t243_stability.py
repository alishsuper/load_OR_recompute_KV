"""T243 (11-12): the stability tests' runner, launcher and reader -- T241's runner with three switches that are off by default (SSD
conditioning, CPU pinning, the arms and their order), a launcher that runs a list of one-arm sessions each with its own switches after one
gate, and a reader that sets each test arm beside the same arm of T241's sessions."""
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
import analyze_session_stability as T  # noqa: E402

RUN = open(os.path.join(REPO, "scripts", "t243_stability_llama31.sh")).read()
LAUNCH = open(os.path.join(REPO, "scripts", "gated_t243_launch.sh")).read()
T241 = open(os.path.join(REPO, "scripts", "t241_heavy_writer_llama31.sh")).read()


class TheRunner(unittest.TestCase):
    def test_the_switches_are_off_by_default(self):
        self.assertIn("COND=${RLKV_T243_COND:-0}; IDLE_S=${RLKV_T243_IDLE_S:-120}; PIN=${RLKV_T243_PIN:-0}; KINDS_ON=${RLKV_T243_KINDS:-x}", RUN)
        self.assertIn('if [ "$PIN" = 1 ]; then TS_E="taskset -c $PIN_ENGINE"; TS_C="taskset -c $PIN_CLIENT"; TS_W="taskset -c $PIN_COTENANT"; else TS_E=""; TS_C=""; TS_W=""; fi', RUN)
        self.assertIn('if [ "$COND" = 1 ]; then', RUN); self.assertIn("sudo -n /usr/sbin/fstrim -v /mnt/tier", RUN)

    def test_the_three_core_sets_are_disjoint_whole_cores(self):
        def cpus(spec):
            out = set()
            for part in spec.split(","):
                lo, _, hi = part.partition("-"); out |= set(range(int(lo), int(hi or lo) + 1))
            return out
        sets = [cpus(re.search(rf'{n}="([\d,\-]+)"', RUN).group(1)) for n in ("PIN_ENGINE", "PIN_CLIENT", "PIN_COTENANT")]
        self.assertEqual([len(s) for s in sets], [24, 8, 8])
        for i, a in enumerate(sets):
            self.assertEqual({c % 24 for c in a if c < 24}, {c - 24 for c in a if c >= 24}, "both threads of every core")
            for b in sets[i + 1:]:
                self.assertFalse(a & b)

    def test_the_writer_and_the_arms_envs_are_t241s(self):
        for line in ("COTENANT_PH=250; COTENANT_MAX_GB=430; COTENANT_FOOT_GB=100", 'ENV_X="$ENV_Z $NOW_ENV";', 'ENV_Q="$ENV_X $PREFETCH_ENV";', 'ENV_J="$ENV_Z $G2_ENV $DRIVE_ENV $NOW_ENV"'):
            self.assertIn(line, RUN); self.assertIn(line, T241)
        self.assertRegex(RUN, r"(?m)^COTENANT_RATE=max; COTENANT_MODE=fixed ")

        def same(t):
            t = t[t.index("export TIER_DIR="):]
            for ts in ("$TS_E ", "$TS_W ", "$TS_C "):
                t = t.replace(ts, "")                                             # the pinning prefixes, empty unless the switch is on
            t = re.sub(r'  if \[ "\$COND" = 1 \]; then\n.*?\n  fi\n', "", t, flags=re.S)   # the conditioning block
            return [x for x in t.split("\n") if not re.search(r"t24[13]|T24[13]|PIN_|KINDS_ON|shuffle", x)]
        self.assertEqual(same(RUN), same(T241), "the runner departs from T241's outside the named lines")
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, "scripts", "t243_stability_llama31.sh")]).returncode, 0)

    def _order(self, kinds, order):
        lines = RUN.split("\n"); i = next(k for k, l in enumerate(lines) if l.startswith('LIST="')); j = next(k for k, l in enumerate(lines) if l.startswith('say "cell order'))
        script = 'LMP=lm_zz; P=v; WL=w; say() { :; }\n' + "\n".join(lines[i:j]) + '\necho $LIST | tr " " "\\n" | cut -d"|" -f6 | tr -d "\\n"\n'
        r = subprocess.run(["bash", "-c", script], capture_output=True, text=True, env=dict(os.environ, KINDS_ON=kinds, ORDER=order))
        return r.stdout.strip()

    def test_the_arms_asked_for_in_the_order_asked_for(self):
        self.assertEqual(self._order("x", "forward"), "X"); self.assertEqual(self._order("naxqj", "forward"), "NAXQJ")
        self.assertEqual(self._order("xqj", "reverse"), "JQX")
        a, b, c = self._order("naxqj", "shuffle:7"), self._order("naxqj", "shuffle:7"), self._order("naxqj", "shuffle:8")
        self.assertEqual(a, b, "a seed gives one order"); self.assertEqual(sorted(a), sorted("NAXQJ")); self.assertNotEqual((a, c), ("NAXQJ", "NAXQJ"))

    def test_t241s_runner_is_unchanged(self):
        self.assertNotIn("T243", T241); self.assertNotIn("taskset", T241)


class TheLauncher(unittest.TestCase):
    def test_one_gate_then_a_list_of_sessions_each_with_its_switches(self):
        self.assertIn('RLKV_T243_COND=$4 RLKV_T243_PIN=$5 RLKV_T243_KINDS=$KINDS bash "$RUNNER" "$PHASE" "$SFX" "$ORDER"', LAUNCH)
        self.assertIn('[ -n "${RLKV_T243_SESSIONS:-}" ] || stop', LAUNCH); self.assertIn("a session needs five fields", LAUNCH)
        self.assertEqual(LAUNCH.count("tools/chain_gate.sh"), 2)                    # the gate and its one re-run, before the session loop
        self.assertLess(LAUNCH.rindex("tools/chain_gate.sh"), LAUNCH.index("RLKV_T243_COND=$4"))
        self.assertIn("[ -f logs/T243_GO ] || touch logs/T243_HOLD", LAUNCH); self.assertIn("=== T243 FINISHED", LAUNCH)
        self.assertIn("the session name is taken", LAUNCH); self.assertNotIn("T241_HOLD", LAUNCH)
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, "scripts", "gated_t243_launch.sh")]).returncode, 0)


CSV = "t,gpu,temp_c,util_pct,mem_util_pct,power_w,clock_gr_mhz,clock_mem_mhz,pstate,mem_used_mib,fan_pct,others_cpu_pct,others_top,foreign_gpu_mib\n"


class TheReader(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(); self.addCleanup(shutil.rmtree, self.root)
        os.makedirs(os.path.join(self.root, "logs"))

    def test_gpu_statistics_cover_the_arms_working_samples(self):
        rows = "".join(f"{1000 + 10 * i},0,83,{100 if i < 40 else 0},10,{250 + i},{1700 + 5 * (i % 4)},9501,P2,12000,80,0,-,0\n" for i in range(60))
        open(os.path.join(self.root, "logs", "gpu_state.csv"), "w").write(CSV + rows)
        orig = T.H.window; T.H.window = lambda arm, root: (1000, 1590); self.addCleanup(setattr, T.H, "window", orig)
        g = T.gpu_stats("lm_zzvx_s16b4", self.root)["0"]
        self.assertEqual(g["n"], 40); self.assertEqual(g["clock_min"], 1700); self.assertAlmostEqual(g["clock_mean"], 1707.5); self.assertAlmostEqual(g["power"], 269.5)
        T.H.window = lambda arm, root: None
        self.assertIsNone(T.gpu_stats("lm_zzvx_s16b4", self.root))

    def test_the_switches_come_from_the_sessions_chain_log(self):
        open(os.path.join(self.root, "logs", "t243_stability_a3llama31_chain.log"), "w").write(
            "08:10:00   T243 switches for lm_a3vx_s16b4: cond=1 pin=0 (engine not pinned) | GPU power limit W: 250.00 250.00 \n")
        self.assertEqual(T.switches("lm_a3", self.root), {"lm_a3vx_s16b4": (1, 0, [250.0, 250.0])}); self.assertEqual(T.switches("lm_i5", self.root), {})

    def test_a_test_arm_is_set_against_the_references_range(self):
        def fake(prefix, kind, root):
            v = {"lm_i5": (15.55, [252, 378]), "lm_g5": (15.80, [260, 400]), "lm_h5": (15.30, [270, 390]), "lm_a3": (15.10, [262, 280]), "lm_b3": (16.20, [250, 380])}.get(prefix)
            return None if v is None else {"prefix": prefix, "arm": f"{prefix}vx_s16b4", "bad": [], "ttft": v[0], "engine": 1.7, "secs": v[1], "ratio": v[1][1] / v[1][0], "gpu": None, "switches": None}
        orig = T.row; T.row = fake; self.addCleanup(setattr, T, "row", orig)
        r = T.reading(["lm_a3", "lm_b3", "lm_zz"])
        self.assertEqual(r["ttft_range"], (15.30, 15.80)); self.assertEqual(len(r["ref"]), 3); self.assertEqual(len(r["tests"]), 2)
        a, b = r["tests"]
        self.assertEqual((a["ttft_vs_ref"], a["starts_even"]), ("faster", True)); self.assertEqual((b["ttft_vs_ref"], b["starts_even"]), ("slower", False))
        self.assertEqual((T.REF, T.STARTS_WITHIN), (("lm_i5", "lm_g5", "lm_h5"), 1.15))


if __name__ == "__main__":
    unittest.main()
