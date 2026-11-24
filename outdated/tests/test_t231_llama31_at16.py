"""T231 (11-06) -- P2's design on Qwen3-8B. The runner is P2's (T228) verbatim but the named lines (a qwen3 phase on both GPUs, the Qwen
workload, the estimate's constants from the pilot); the reader (letter w, the pilot that fits the constants, the futility rule, the bars);
the launcher waits for P2 and the user's hold, runs the pilot, fits, then f5 / j5 with the futility check between; the registration
precedes every arm."""
import difflib
import os
import subprocess
import sys
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
sys.path.insert(0, os.path.join(REPO, "tests"))
import t231_analysis as T  # noqa: E402
import registration_order as RO  # noqa: E402

R, L, NOTE = "scripts/t231_llama31_at16.sh", "scripts/gated_t231_launch.sh", "docs/notes/t231_llama31_at16_2026-11-06.md"
ARMS = [f"results/prefetch_ceiling/lm_{s}v{k}_s16b4.json" for s in ("g6", "h6") for k in "naezpgcd"]
NAMED = ('case "$PHASE" in llama|qwen|llama3|llama31) ;; *) echo "phase must be llama, qwen, llama3 or llama31 (T231', 'LOG=logs/t231_llama31_at16_', 'mkdir "$LOCK"', 'phase_llama31() {', '[ -s "data/workload/hiloc4800T3L/requests.jsonl" ]', 'case "$PHASE" in llama3) OFF_C=', 'say "T231 ', '    nohup systemd-run --user --scope --quiet --unit=rlkv-t231-', 'case "$PHASE" in llama) P=l; WL=hiloc4800L;;', '.venv/bin/python3 tools/t231_analysis.py', 'echo "=== T231 COMPLETE')


def _read(p):
    with open(os.path.join(REPO, p)) as fh:
        return fh.read()


def _body(text):
    lines = text.split("\n")
    return lines[next(i for i, l in enumerate(lines) if l.startswith("#   usage: ")) + 1:]


class T231(unittest.TestCase):
    def test_the_runner_is_p2s_but_the_named_lines(self):
        diff = list(difflib.ndiff(_body(_read("scripts/t228_e_at16.sh")), _body(_read(R))))
        added = [l[2:] for l in diff if l.startswith("+ ")]
        hit = [next((i for i, n in enumerate(NAMED) if l.startswith(n)), None) for l in added]
        self.assertNotIn(None, hit, [l for l, h in zip(added, hit) if h is None])
        self.assertEqual(sorted(set(hit)), list(range(len(NAMED))))
        self.assertEqual(len([l for l in diff if l.startswith("- ")]), len(added) - 1, "every named line replaces one of P2's, plus the new phase line")
        t = _read(R)
        self.assertIn('phase_llama31() { MODEL=unsloth/Llama-3.1-8B-Instruct; TP=2; KV_BYTES=4294967296; LM_DISK_GB=200; }', t)
        self.assertIn("llama31) P=v; WL=hiloc4800T3L;;", t); self.assertIn('llama31) OFF_C="RLKV_SCHED_OFFLINE_P_US=', t)
        self.assertEqual(t.count("_s16b4|4|stoch_a_w16|"), 8); self.assertIn("COTENANT_PH=250; COTENANT_MAX_GB=1500", t)
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, R)]).returncode, 0)
        self.assertTrue(os.access(os.path.join(REPO, R), os.X_OK))

    def test_the_reading(self):
        self.assertTrue(T.REGISTRATION.startswith("2026-11-06, before any arm ran"))
        self.assertEqual((T.LETTER, T.MODEL, T.STATE, T.PILOT, T.PREFIXES, T.KINDS, T.BAND), ("v", "Llama-3.1-8B", "s16b4", (), ("lm_g6", "lm_h6"), ("n", "a", "e", "z", "p", "g", "c", "d"), 300))
        out = []
        v = T.report(("lm_zq", "lm_zr"), out=out.append)
        self.assertEqual(set(v.values()), {"PENDING"}); self.assertEqual(T.futility("lm_zq"), "PENDING")
        self.assertIsNone(T.pilot(out=lambda *_: None)); self.assertEqual(T.offc(4), "NONE"); self.assertEqual(T.offc(8), "NONE")

    def test_the_launcher_and_the_registration(self):
        t = _read(L)
        self.assertIn("PRED=T230; PREDLOG=logs/t230_launch.log", t); self.assertIn("RUNNER=scripts/t231_llama31_at16.sh", t)
        self.assertIn("logs/T231_HOLD", t);         self.assertNotIn("--offc", t)   # no pilot: Llama-3's constants
        self.assertIn("RLKV_T231_SESSIONS:-llama31 g6 forward|llama31 h6 reverse", t); self.assertIn('FUT=$(.venv/bin/python3 tools/t231_analysis.py --futility lm_g6', t)
        self.assertIn('[ "$FUT" = STOP ] && {', t); self.assertIn("=== T231 FINISHED", t); self.assertNotIn("T225_HOLD", t); self.assertNotIn("git merge", t)
        for a in ARMS:
            self.assertIn(os.path.basename(a)[:-5], t)
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, L)]).returncode, 0)
        self.assertIn('"scripts/gated_t231_launch.sh|logs/t231_launch.log|=== T231 FINISHED"', _read("tools/launcher_watchdog.sh"))
        n = _read(NOTE)
        for s in ('g6 (forward)', 'h6 (reverse)', '128 KB', 'Llama-3.1-8B', 'futility', 'T231_HOLD', 'Fails if', 'same ids'):
            self.assertIn(s, n, s)
        self.assertEqual(RO.banked_before(NOTE, ARMS), []); self.assertEqual(RO.banked_before(L, ARMS), [])


if __name__ == "__main__":
    unittest.main()
