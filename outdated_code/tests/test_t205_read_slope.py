"""T205 (10-29) -- the drive's rate from the fit's slope, every fix and the probe, on the Llama-2 trace and on Llama-3 with another job
writing. Each runner is its base verbatim but the named lines (the rule's env with the slope and its preflight, the names, the reading);
the rule env prints all four banners and the slope banner needs its variable; the reader reads each base's bars and the overall bar; the
launcher waits for T204 and runs four sessions; the registration precedes every arm."""
import difflib
import os
import subprocess
import sys
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
sys.path.insert(0, os.path.join(REPO, "tests"))
import t205_analysis as T  # noqa: E402
import registration_order as RO  # noqa: E402

BASES = {"trace": "t204_no_probe", "shared3": "t201_one_rule_shared3"}
L, NOTE = "scripts/gated_t205_launch.sh", "docs/notes/t205_read_slope_2026-10-29.md"
ARMS = ([f"results/prefetch_ceiling/lm_{s}l{k}_mc.json" for s in ("v6", "w6") for k in "nza"]
        + [f"results/prefetch_ceiling/lm_{s}t{k}_s8b4.json" for s in ("x6", "y6") for k in "naz"])
ONE_RULE = ('ONE_RULE="RLKV_SCHED_CPU_BEYOND_GPU=1 RLKV_SCHED_READ_AFFINE=1 RLKV_SCHED_PROBE_S=15 RLKV_SCHED_PROBE_DUTY=100 RLKV_SCHED_PROBE_MAX_S=300 '
            'RLKV_SCHED_PROBE_LAST=1 RLKV_SCHED_READ_SLOPE=1 RLKV_SCHED_READ_AFFINE_N=24"   # T205')
BANNERS = ("SCHED CPU PART COUNTED BEYOND THE GPU PREFIX", "SCHED READ PRICED AS A FIXED COST PLUS BYTES", "SCHED PROBE PRICED FROM THE LAST READ",
           "SCHED READ RATE FROM THE FIT'S SLOPE n=24")


def _read(p):
    with open(os.path.join(REPO, p)) as fh:
        return fh.read()


def _body(text):
    lines = text.split("\n")
    return lines[next(i for i, l in enumerate(lines) if l.startswith("#   usage: scripts/")) + 1:]


class TheRunners(unittest.TestCase):
    def test_each_is_its_base_but_the_named_lines(self):
        named = ('case "$PHASE" in', "LOG=logs/t205_", 'mkdir "$LOCK"', ONE_RULE, "ONE_BANNERS=$(env $RULE_ENV $ONE_RULE", "ONE_N=0; for B in",
                 "SLOPE_OFF=$(env $RULE_ENV", 'say "  T205: the one rule', '[ "$ONE_N" = 4 ] && [ "${SLOPE_OFF:-0}" = 0 ] || PRE_OK=0', 'say "T205 the rate from',
                 "    nohup systemd-run --user --scope --quiet --unit=rlkv-t205-", "    *tz_*) say", "    *z_*) say",
                 ".venv/bin/python3 tools/t205_analysis.py --cell", 'echo "=== T205 COMPLETE')
        for cell, base in BASES.items():
            r = f"scripts/t205_read_slope_{cell}.sh"
            added = [l[2:] for l in difflib.ndiff(_body(_read(f"scripts/{base}.sh")), _body(_read(r))) if l.startswith("+ ")]
            hit = [next((i for i, n in enumerate(named) if l.startswith(n)), None) for l in added]
            self.assertNotIn(None, hit, (cell, [l for l, h in zip(added, hit) if h is None]))
            self.assertEqual(len(set(hit)), len(named) - 1, (cell, sorted(set(hit))))                  # one of the two verify lines per cell
            env = next(l for l in _read(r).split("\n") if l.startswith("ONE_RULE="))
            for k in ("RLKV_SCHED_READ_SLOPE=1", "RLKV_SCHED_READ_AFFINE_N=24", "RLKV_SCHED_PROBE_LAST=1", "RLKV_SCHED_READ_AFFINE=1"):
                self.assertIn(k, env)
            self.assertNotIn("RLKV_T201_T0MAX", _read(r))
            self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, r)]).returncode, 0)
            self.assertTrue(os.access(os.path.join(REPO, r), os.X_OK))
        self.assertIn("RLKV-READ tier=S", _read("scripts/t205_read_slope_trace.sh")); self.assertIn("RLKV-READ tier=S", _read("scripts/t205_read_slope_shared3.sh"))

    def test_the_rule_env_prints_every_banner_and_the_slope_needs_its_variable(self):
        py = os.path.join(REPO, ".venv_lmcache", "bin", "python3")
        if not os.path.exists(py):
            self.skipTest("no .venv_lmcache on this tree")
        env = dict(os.environ, PYTHONPATH=os.path.join(REPO, "lmcache_hook"), RLKV_SCHED_RULE="1", RLKV_SCHED_KEY="t205test", RLKV_SCHED_CPU_BEYOND_GPU="1",
                   RLKV_SCHED_READ_AFFINE="1", RLKV_SCHED_PROBE_S="15", RLKV_SCHED_PROBE_DUTY="100", RLKV_SCHED_PROBE_MAX_S="300", RLKV_SCHED_PROBE_LAST="1")
        on = subprocess.run([py, "-c", "pass"], env=dict(env, RLKV_SCHED_READ_SLOPE="1", RLKV_SCHED_READ_AFFINE_N="24"), capture_output=True, text=True, timeout=120)
        off = subprocess.run([py, "-c", "pass"], env=env, capture_output=True, text=True, timeout=120)
        for b in BANNERS:
            self.assertIn(b, on.stdout + on.stderr, b)
        self.assertNotIn("FIT'S SLOPE", off.stdout + off.stderr)
        for b in BANNERS[:3]:
            self.assertIn(b, off.stdout + off.stderr, b)


class TheReaderTheLauncherTheNote(unittest.TestCase):
    def test_the_bars_and_the_overall_verdict(self):
        self.assertTrue(T.REGISTRATION.startswith("2026-10-29, before any arm ran"))
        self.assertEqual(T.CELLS, {"trace": ("lm_v6", "lm_w6"), "shared3": ("lm_x6", "lm_y6")}); self.assertEqual(T.PRIMARY, {"trace": ("1", "2"), "shared3": ("2", "3")})
        ok = {"trace": {"1": "CONFIRMS", "2": "CONFIRMS"}, "shared3": {"1": "REFUTES", "2": "CONFIRMS", "3": "CONFIRMS"}}
        self.assertEqual(T.overall(ok), "CONFIRMS")                                            # shared3 (1) is reported, not part of the bar
        bad = {k: dict(v) for k, v in ok.items()}; bad["shared3"]["2"] = "REFUTES"
        self.assertEqual(T.overall(bad), "REFUTES")
        half = {k: dict(v) for k, v in ok.items()}; half["trace"]["1"] = "INCONCLUSIVE"
        self.assertEqual(T.overall(half), "INCONCLUSIVE")
        pend = {k: dict(v) for k, v in ok.items()}; pend["trace"]["2"] = "PENDING"
        self.assertEqual(T.overall(pend), "PENDING")
        out = []
        v = T.cell("trace", ["lm_zq", "lm_zr"], out=out.append)
        self.assertEqual(v, {"1": "PENDING", "2": "PENDING"}); self.assertIsNone(T.reads("lm_zqlz_mc"))

    def test_the_read_lines_are_summarised(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            os.makedirs(os.path.join(d, "logs"))
            with open(os.path.join(d, "logs", "serve_lmcache_lm_v6lz_mc.log"), "w") as fh:
                fh.write("(Worker_TP0 pid=1) RLKV-READ tier=S bytes=64000000 ms=205 keys=1 r_mbps=312 t0_ms=50 held_mbps=1500\n"
                         "(Worker_TP0 pid=1) RLKV-READ tier=S bytes=256000000 ms=180 keys=4 r_mbps=1969 t0_ms=50 held_mbps=1600\n"
                         "(Worker_TP0 pid=1) RLKV-READ tier=C bytes=64000000 ms=5 keys=1 r_mbps=12800 t0_ms=0 held_mbps=12800\n"
                         "(Worker_TP0 pid=1) RLKV-SCHED sched_rule_on=1 sched_r_s_mbps=1600 sched_read_fits=3 sched_read_fit_rejects=1 sched_read_t0_us=50000 "
                         "sched_read_slope_held=2 sched_read_slope_mbps=1600 sched_read_slope_drops=1\n")
            r = T.reads("lm_v6lz_mc", d)
        self.assertEqual(r["one_chunk"][0], 1); self.assertEqual(r["one_chunk"][1], 205); self.assertAlmostEqual(r["one_chunk"][2], 64000000 / 205 / 1e3)
        self.assertEqual(r["whole"][0], 1); self.assertEqual(r["held_mbps_med"], 1550)
        self.assertEqual(r["counters"]["sched_read_slope_drops"], 1); self.assertEqual(r["counters"]["sched_r_s_mbps"], 1600)

    def test_the_launcher_and_the_registration(self):
        t = _read(L)
        self.assertIn('until grep -qE "=== T204 (FINISHED|NOT RUN)" logs/t204_launch.log', t)
        self.assertLess(t.index("=== T204 (FINISHED|NOT RUN)"), t.index('tools/chain_gate.sh "$RUNNER"')); self.assertNotIn("git merge", t)
        self.assertIn('for SESSION in "trace llama v6 forward" "trace llama w6 reverse" "shared3 llama3 x6 forward" "shared3 llama3 y6 reverse"; do', t)
        self.assertIn("RUNNER=scripts/t205_read_slope_trace.sh", t); self.assertIn("RUNNER=scripts/t205_read_slope_$CELL.sh", t)
        self.assertIn("logs/T205_HOLD", t); self.assertIn("logs/T205_RESUME", t); self.assertNotIn("T204_HOLD", t)
        for k in ("RLKV_SCHED_READ_SLOPE", "RLKV_SCHED_READ_AFFINE_N", '"RLKV-READ tier="'):
            self.assertIn(k, t)
        for a in ARMS:
            self.assertIn(os.path.basename(a)[:-5], t)
        self.assertIn("tools/t205_analysis.py --all", t); self.assertIn('echo "=== T205 FINISHED', t)
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, L)]).returncode, 0)
        n = _read(NOTE)
        for s in ("RLKV_SCHED_READ_SLOPE=1", "RLKV_SCHED_READ_AFFINE_N=24", "whole loads only", "3x", "+375 / +388", "+222 / +65", "v6 (forward) and w6 (reverse)",
                  "x6 (forward) and y6 (reverse)", "Expectation, stated before the run", "ok, register t205", "only if (1) CONFIRMS", "RLKV-READ"):
            self.assertIn(s, n, s)
        self.assertEqual(RO.banked_before(NOTE, ARMS), []); self.assertEqual(RO.banked_before(L, ARMS), [])


if __name__ == "__main__":
    unittest.main()
