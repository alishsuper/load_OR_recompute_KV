"""T222 (11-04) -- H: P at up to 32. The runner is T221's verbatim but the named lines; the pilot gate and the full run's bars; the launcher
waits for T221, runs the two-tier pilot, reads the gate, then the full sessions; the registration precedes every arm."""
import difflib
import os
import subprocess
import sys
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
sys.path.insert(0, os.path.join(REPO, "tests"))
import t222_analysis as T  # noqa: E402
import registration_order as RO  # noqa: E402

R, L, NOTE = "scripts/t222_shared_up32.sh", "scripts/gated_t222_launch.sh", "docs/notes/t222_shared_up32_2026-11-04.md"
ARMS = [f"results/prefetch_ceiling/lm_{s}t{k}_s32b4.json" for s in ("k7", "m7") for k in "zp"] + \
       [f"results/prefetch_ceiling/lm_{s}t{k}_s32b4.json" for s in ("x3", "y3") for k in "naezpgc"]
NAMED = ('case "$PHASE" in llama|qwen|llama3) ;; *) echo "phase must be llama, qwen or llama3 (T222', "LOG=logs/t222_shared_up32_", 'mkdir "$LOCK"',
         "LM_CPU_GB=${RLKV_T222_CPU_GB:-4}; LM_REQS=1000;", 'case "$LM_CPU_GB" in 4|8) ;;', 'say "T222 ', "    nohup systemd-run --user --scope --quiet --unit=rlkv-t222-",
         'LIST="', "    *e_s32b4) say", "    *p_s32b4) say", "    *g_s32b4) say", "    *c_s32b4) say", ".venv/bin/python3 tools/t222_analysis.py", 'echo "=== T222 COMPLETE')


def _read(p):
    with open(os.path.join(REPO, p)) as fh:
        return fh.read()


def _body(text):
    lines = text.split("\n")
    return lines[next(i for i, l in enumerate(lines) if l.startswith("#   usage: ")) + 1:]


class T222(unittest.TestCase):
    def test_the_runner_is_t221s_but_the_named_lines(self):
        diff = list(difflib.ndiff(_body(_read("scripts/t221_shared_room.sh")), _body(_read(R))))
        added = [l[2:] for l in diff if l.startswith("+ ")]
        hit = [next((i for i, n in enumerate(NAMED) if l.startswith(n)), None) for l in added]
        self.assertNotIn(None, hit, [l for l, h in zip(added, hit) if h is None])
        self.assertEqual(sorted(set(hit)), list(range(len(NAMED))))
        self.assertEqual(len([l for l in diff if l.startswith("- ")]), len(added) - 1, "one line is new (the tier check); the rest replace one each")
        t = _read(R)
        self.assertEqual(t.count("_s32b4|4|stoch_a_w32|"), 7); self.assertNotIn("s16b4", t)
        self.assertIn("COTENANT_PH=250; COTENANT_MAX_GB=1500", t); self.assertIn('ENV_C="$ENV_G $ROOM_ENV"', t)
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, R)]).returncode, 0)
        self.assertTrue(os.access(os.path.join(REPO, R), os.X_OK))
        self.assertIn('case "$LM_CPU_GB" in 4|8) ;; *) echo "RLKV_T222_CPU_GB must be 4 or 8 (T222)"; exit 2;; esac', t)   # never run the runner in a test

    def test_the_reading(self):
        self.assertTrue(T.REGISTRATION.startswith("2026-11-04, before any arm ran"))
        self.assertEqual((T.STATE, T.PILOT, T.PREFIXES, T.KINDS, T.QUIET_GAIN, T.BAND),
                         ("s32b4", (("lm_k7", 4), ("lm_m7", 8)), ("lm_x3", "lm_y3"), ("n", "a", "e", "z", "p", "g", "c"), 600, 300))
        out = []
        v = T.report(("lm_zq", "lm_zr"), out=out.append)
        self.assertEqual(set(v.values()), {"PENDING"}); self.assertEqual(sorted(v), ["d1_beats_baselines", "gated_best", "preload_hurts_writing", "room_best"])

    def test_the_pilot_gate(self):
        """The gate on P's pilot (T220 s8, up to 16, 4 GB) standing in for k7: the writing condition holds (+3,049), the quiet gain does
        not (-338 > -600) -- the gate must close, which is why H exists."""
        if not os.path.exists(os.path.join(REPO, "results", "prefetch_ceiling", "lm_s8tp_s16b4.json")):
            return
        import t177_analysis as T7
        orig = T7.arm
        try:
            T7.arm = lambda p, k, st, root, l: orig("lm_s8" if p == "lm_k7" else p, k, "s16b4" if p == "lm_k7" else st, root, l)
            out = []
            self.assertIsNone(T.pilot(out=out.append))
            self.assertTrue(any("fails" in l and "+3,049" in l for l in out), out)
        finally:
            T7.arm = orig

    def test_the_launcher_and_the_registration(self):
        t = _read(L)
        self.assertIn("PRED=T221; PREDLOG=logs/t221_launch.log", t); self.assertIn('until grep -qE "=== $PRED (FINISHED|NOT RUN)" "$PREDLOG"', t)
        self.assertIn("RUNNER=scripts/t222_shared_up32.sh", t); self.assertIn('PILOT_CELLS="tz_s32b4 tp_s32b4"', t)
        self.assertIn('run_session k7 forward 4 "$PILOT_CELLS" && run_session m7 reverse 8 "$PILOT_CELLS"', t)
        self.assertIn("TIER=$(.venv/bin/python3 tools/t222_analysis.py --pilot", t); self.assertIn('run_session x3 forward "$TIER" && run_session y3 reverse "$TIER"', t)
        self.assertIn("the pilot gate closed", t); self.assertIn("logs/T222_HOLD", t); self.assertNotIn("git merge", t)
        for a in ARMS:
            self.assertIn(os.path.basename(a)[:-5], t)
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, L)]).returncode, 0)
        self.assertIn('"scripts/gated_t222_launch.sh|logs/t222_launch.log|=== T222 FINISHED"', _read("tools/launcher_watchdog.sh"))
        n = _read(NOTE)
        for s in ("k7", "m7", "x3 (forward)", "y3 (reverse)", "+300", "-600", "0.15 s", "Fails if", "8 GB"):
            self.assertIn(s, n, s)
        self.assertEqual(RO.banked_before(NOTE, ARMS), []); self.assertEqual(RO.banked_before(L, ARMS), [])


if __name__ == "__main__":
    unittest.main()
