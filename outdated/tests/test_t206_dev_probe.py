"""T206 (10-30) -- the probe keyed on the drive's own counters, every fix and the probe, on Llama-3 and on Llama-2 beside another job
writing. Each runner is its base verbatim but the named lines (the device, the rule's env with the device and without the priced interval,
its preflight, the names, the reading); the rule env prints the four banners and no priced-probe banner, and the device banner needs its
variable; the reader reads each base's bars and the overall bar; the launcher waits for T205 and runs four sessions on the user's word;
the registration precedes every arm."""
import difflib
import os
import subprocess
import sys
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
sys.path.insert(0, os.path.join(REPO, "tests"))
import t206_analysis as T  # noqa: E402
import registration_order as RO  # noqa: E402

BASES = {"shared3": "t205_read_slope_shared3", "sharedl": "t201_one_rule_sharedl"}
L, NOTE = "scripts/gated_t206_launch.sh", "docs/notes/t206_dev_probe_2026-10-30.md"
ARMS = ([f"results/prefetch_ceiling/lm_{s}t{k}_s8b4.json" for s in ("z6", "b7") for k in "naz"]
        + [f"results/prefetch_ceiling/lm_{s}l{k}_s8b4.json" for s in ("c7", "d7") for k in "nz"])
ONE_RULE = ('ONE_RULE="RLKV_SCHED_CPU_BEYOND_GPU=1 RLKV_SCHED_READ_AFFINE=1 RLKV_SCHED_PROBE_S=15 RLKV_SCHED_READ_SLOPE=1 RLKV_SCHED_READ_AFFINE_N=24 '
            'RLKV_SCHED_DEVICE=$TIER_DEV"   # T206')
BANNERS = ("SCHED CPU PART COUNTED BEYOND THE GPU PREFIX", "SCHED READ PRICED AS A FIXED COST PLUS BYTES", "SCHED READ RATE FROM THE FIT'S SLOPE n=24",
           "SCHED PROBE KEYED ON THE DEVICE dev=nvme1n1")
NAMED = ('case "$PHASE" in', "LOG=logs/t206_", 'mkdir "$LOCK"', "TIER_DEV=$(basename", ONE_RULE, "ONE_BANNERS=$(env $RULE_ENV $ONE_RULE", "ONE_N=0; for B in",
         "DEV_OFF=$(env $RULE_ENV", 'say "  T206: the one setting', '[ "$ONE_N" = 4 ] && [ "${DEV_OFF:-0}" = 0 ] && [ "${NOPRICED2:-0}" = 0 ] || PRE_OK=0',
         'say "T206 the probe keyed', "    nohup systemd-run --user --scope --quiet --unit=rlkv-t206-", ".venv/bin/python3 tools/t206_analysis.py --cell", 'echo "=== T206 COMPLETE')
EXTRA = {"shared3": ('    *tz_*) say',), "sharedl": ('    *lz_*) say', 'ENV_N="$TIMERS_ENV $MINRET_ENV $FIX_ENV"; ENV_Z="$TIMERS_ENV $MEASURE_ENV_L $RULE_ENV $PROBE_ENV $FIX_ENV $ONE_RULE"   # T206')}


def _read(p):
    with open(os.path.join(REPO, p)) as fh:
        return fh.read()


def _body(text):
    lines = text.split("\n")
    return lines[next(i for i, l in enumerate(lines) if l.startswith("#   usage: scripts/")) + 1:]


class TheRunners(unittest.TestCase):
    def test_each_is_its_base_but_the_named_lines(self):
        for cell, base in BASES.items():
            r = f"scripts/t206_dev_probe_{cell}.sh"; named = NAMED + EXTRA[cell]
            added = [l[2:] for l in difflib.ndiff(_body(_read(f"scripts/{base}.sh")), _body(_read(r))) if l.startswith("+ ")]
            hit = [next((i for i, n in enumerate(named) if l.startswith(n)), None) for l in added]
            self.assertNotIn(None, hit, (cell, [l for l, h in zip(added, hit) if h is None]))
            self.assertEqual(sorted(set(hit)), list(range(len(named))), (cell, sorted(set(hit))))
            text = _read(r)
            env = next(l for l in text.split("\n") if l.startswith("ONE_RULE="))
            for k in ("RLKV_SCHED_DEVICE=$TIER_DEV", "RLKV_SCHED_READ_SLOPE=1", "RLKV_SCHED_PROBE_S=15"):
                self.assertIn(k, env)
            for k in ("RLKV_SCHED_PROBE_DUTY", "RLKV_SCHED_PROBE_MAX_S", "RLKV_SCHED_PROBE_LAST", "RLKV_T201_T0MAX"):
                self.assertNotIn(k, env)
            self.assertLess(text.index("TIER_DEV=$(basename"), text.index('ONE_RULE="'))                     # the device is known before the env uses it
            self.assertIn("RLKV-DEV dev=", text)
            self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, r)]).returncode, 0)
            self.assertTrue(os.access(os.path.join(REPO, r), os.X_OK))
        z = next(l for l in _read("scripts/t206_dev_probe_sharedl.sh").split("\n") if "; ENV_Z=" in l)     # the base keeps ENV_N and ENV_Z on one line
        self.assertNotIn("$PRICED_ENV", z); self.assertNotIn("$LAST_ENV", z)                                # the priced interval retired from the rule arm

    def test_the_rule_env_prints_the_four_banners_no_priced_one_and_the_device_banner_needs_its_variable(self):
        py = os.path.join(REPO, ".venv_lmcache", "bin", "python3")
        if not os.path.exists(py):
            self.skipTest("no .venv_lmcache on this tree")
        env = dict(os.environ, PYTHONPATH=os.path.join(REPO, "lmcache_hook"), RLKV_SCHED_RULE="1", RLKV_SCHED_KEY="t206test", RLKV_SCHED_CPU_BEYOND_GPU="1",
                   RLKV_SCHED_READ_AFFINE="1", RLKV_SCHED_PROBE_S="15", RLKV_SCHED_READ_SLOPE="1", RLKV_SCHED_READ_AFFINE_N="24")
        on = subprocess.run([py, "-c", "pass"], env=dict(env, RLKV_SCHED_DEVICE="nvme1n1"), capture_output=True, text=True, timeout=120)
        off = subprocess.run([py, "-c", "pass"], env=env, capture_output=True, text=True, timeout=120)
        txt = on.stdout + on.stderr
        for b in BANNERS:
            self.assertIn(b, txt, b)
        self.assertNotIn("SCHED PROBE PRICED", txt); self.assertNotIn("KEYED ON THE DEVICE", off.stdout + off.stderr)


class TheReaderTheLauncherTheNote(unittest.TestCase):
    def test_the_bars_and_the_overall_verdict(self):
        self.assertTrue(T.REGISTRATION.startswith("2026-10-30, before any arm ran"))
        self.assertEqual(T.CELLS, {"shared3": ("lm_z6", "lm_b7"), "sharedl": ("lm_c7", "lm_d7")}); self.assertEqual(T.PRIMARY, {"shared3": ("1", "2", "3"), "sharedl": ("1", "2")})
        ok = {"shared3": {"1": "CONFIRMS", "2": "CONFIRMS", "3": "CONFIRMS"}, "sharedl": {"1": "CONFIRMS", "2": "CONFIRMS"}}
        self.assertEqual(T.overall(ok), "CONFIRMS")
        bad = {k: dict(v) for k, v in ok.items()}; bad["shared3"]["1"] = "REFUTES"                   # the quiet half IS the bar this time
        self.assertEqual(T.overall(bad), "REFUTES")
        half = {k: dict(v) for k, v in ok.items()}; half["sharedl"]["1"] = "INCONCLUSIVE"
        self.assertEqual(T.overall(half), "INCONCLUSIVE")
        out = []
        v = T.cell("sharedl", ["lm_zq", "lm_zr"], out=out.append)
        self.assertEqual(v, {"1": "PENDING", "2": "PENDING"}); self.assertIsNone(T.counters("lm_zqlz_s8b4"))

    def test_sharedl_is_judged_with_t206s_banner_and_t192_is_restored(self):
        """10-31: T192's reader requires T192's priced-probe banners, which T206's rule arm retired by design; T206 swaps in its own
        banner for the call and puts T192's back, whatever happens."""
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            os.makedirs(os.path.join(d, "logs"))
            with open(os.path.join(d, "logs", "serve_lmcache_lm_q1lz_s8b4.log"), "w") as fh:
                fh.write("RLKV: SCHED PROBE KEYED ON THE DEVICE dev=nvme1n1 busy>=0.80 quiet<=0.60 period=1s\n")
            self.assertTrue(T.device_banner("lm_q1lz_s8b4", d)); self.assertFalse(T.device_banner("lm_q2lz_s8b4", d))
        before = T.T192.last_banner
        seen = []
        real = T.T192.report
        try:
            T.T192.report = lambda p, r, o: (seen.append(T.T192.last_banner), ([None, None], [None, None]))[1]
            T.cell("sharedl", ["lm_zq", "lm_zr"], out=lambda *_: None)
        finally:
            T.T192.report = real
        self.assertIs(seen[0], T.device_banner); self.assertIs(T.T192.last_banner, before)

    def test_the_counters_are_read(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            os.makedirs(os.path.join(d, "logs"))
            with open(os.path.join(d, "logs", "serve_lmcache_lm_z6tz_s8b4.log"), "w") as fh:
                fh.write("(EngineCore pid=1) RLKV-DEV dev=nvme1n1 util=0.13 busy=0\n(EngineCore pid=1) RLKV-DEV dev=nvme1n1 util=0.99 busy=1\n"
                         "(EngineCore pid=1) RLKV-SCHED sched_probe=4 sched_dev_samples=120 sched_dev_busy_samples=40 sched_dev_transitions=2 sched_probe_dev_held=9 sched_probe_dev_trig=1\n"
                         "(APIServer pid=2) RLKV-SCHED sched_probe=0 sched_dev_samples=0 sched_dev_busy_samples=0 sched_dev_transitions=0 sched_probe_dev_held=0 sched_probe_dev_trig=0\n")   # 10-31: another process's zeros come last
            c = T.counters("lm_z6tz_s8b4", d)
        self.assertEqual(c["dev_lines"], 2); self.assertEqual(c["counters"]["sched_probe_dev_held"], 9); self.assertEqual(c["counters"]["sched_probe"], 4)
        self.assertIsNone(c["recovery_s"])                                                             # no co-tenant log: no recovery reading

    def test_the_launcher_and_the_registration(self):
        t = _read(L)
        self.assertIn('until grep -qE "=== T205 (FINISHED|NOT RUN)" logs/t205_launch.log', t)
        self.assertLess(t.index("=== T205 (FINISHED|NOT RUN)"), t.index('tools/chain_gate.sh "$RUNNER"')); self.assertNotIn("git merge", t)
        self.assertIn('for SESSION in "shared3 llama3 z6 forward" "shared3 llama3 b7 reverse" "sharedl llama c7 forward" "sharedl llama d7 reverse"; do', t)
        self.assertIn("RUNNER=scripts/t206_dev_probe_shared3.sh", t); self.assertIn("RUNNER=scripts/t206_dev_probe_$CELL.sh", t)
        self.assertIn("logs/T206_HOLD", t); self.assertIn("logs/T206_RESUME", t); self.assertNotIn("T205_HOLD", t)
        for k in ("RLKV_SCHED_DEVICE", '"RLKV-DEV dev="', '"KEYED ON THE DEVICE"', 'grep -q "nvme1n1" /proc/diskstats'):
            self.assertIn(k, t)
        for a in ARMS:
            self.assertIn(os.path.basename(a)[:-5], t)
        self.assertIn("tools/t206_analysis.py --all", t); self.assertIn('echo "=== T206 FINISHED', t)
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, L)]).returncode, 0)
        n = _read(NOTE)
        for s in ("RLKV_SCHED_DEVICE", "+251 / +93 s", "+30 / +37 s", "z6 (forward) and b7 (reverse)", "c7 (forward) and d7 (reverse)",
                  "Expectation, stated before the run", "can we launch it tonight", "only if shared3 (1) CONFIRMS", "RLKV-DEV", "98-102 %"):
            self.assertIn(s, n, s)
        self.assertEqual(RO.banked_before(NOTE, ARMS), []); self.assertEqual(RO.banked_before(L, ARMS), [])


if __name__ == "__main__":
    unittest.main()
