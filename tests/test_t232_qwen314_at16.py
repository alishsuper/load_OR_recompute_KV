"""T232 (11-06) -- P2's design on Qwen3-8B. The runner is P2's (T228) verbatim but the named lines (a qwen3 phase on both GPUs, the Qwen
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
import t232_analysis as T  # noqa: E402
import registration_order as RO  # noqa: E402

R, L, NOTE = "scripts/t232_qwen314_at16.sh", "scripts/gated_t232_launch.sh", "docs/notes/t232_qwen314_at16_2026-11-06.md"
ARMS = ["results/prefetch_ceiling/lm_i6wz_s16b4.json".replace("w", "y")] + [f"results/prefetch_ceiling/lm_{s}y{k}_s16b4.json" for s in ("p6", "q6") for k in "naezpgcd"]
NAMED = ('case "$PHASE" in llama|qwen|llama3|qwen314) ;; *) echo "phase must be llama, qwen, llama3 or qwen314 (T232', 'LOG=logs/t232_qwen314_at16_', 'mkdir "$LOCK"', 'phase_qwen314() {', '[ -s "data/workload/hiloc4800/requests.jsonl" ]', 'case "$PHASE" in llama3) OFF_C=', 'say "T232 ', '    nohup systemd-run --user --scope --quiet --unit=rlkv-t232-', 'case "$PHASE" in llama) P=l; WL=hiloc4800L;;', '.venv/bin/python3 tools/t232_analysis.py', 'echo "=== T232 COMPLETE', "ENV_F=", '  case "$KIND" in', "    *f_s16b4) say", 'LIST="')


def _read(p):
    with open(os.path.join(REPO, p)) as fh:
        return fh.read()


def _body(text):
    lines = text.split("\n")
    return lines[next(i for i, l in enumerate(lines) if l.startswith("#   usage: ")) + 1:]


class T232(unittest.TestCase):
    def test_the_runner_is_p2s_but_the_named_lines(self):
        diff = list(difflib.ndiff(_body(_read("scripts/t228_e_at16.sh")), _body(_read(R))))
        added = [l[2:] for l in diff if l.startswith("+ ")]
        hit = [next((i for i, n in enumerate(NAMED) if l.startswith(n)), None) for l in added]
        self.assertNotIn(None, hit, [l for l, h in zip(added, hit) if h is None])
        self.assertEqual(sorted(set(hit)), list(range(len(NAMED))))
        self.assertEqual(len([l for l in diff if l.startswith("- ")]), len(added) - 3, "every named line replaces one of P2's, plus the new lines (the phase, ENV_F, the f check)")
        t = _read(R)
        self.assertIn('phase_qwen314() { MODEL=Qwen/Qwen3-14B;            TP=2; KV_BYTES=4294967296; LM_DISK_GB=200; }', t)
        self.assertIn("qwen314) P=y; WL=hiloc4800;;", t); self.assertIn('qwen314) OFF_C="${RLKV_T232_OFF_C:-RLKV_', t)
        self.assertEqual(t.count("_s16b4|4|stoch_a_w16|"), 9); self.assertIn("COTENANT_PH=250; COTENANT_MAX_GB=1500", t)
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, R)]).returncode, 0)
        self.assertTrue(os.access(os.path.join(REPO, R), os.X_OK))

    def test_the_reading(self):
        self.assertTrue(T.REGISTRATION.startswith("2026-11-06, before any arm ran"))
        self.assertEqual((T.LETTER, T.MODEL, T.STATE, T.PILOT, T.PREFIXES, T.KINDS, T.BAND), ("y", "Qwen3-14B", "s16b4", (("lm_i6", 4),), ("lm_p6", "lm_q6"), ("n", "a", "e", "z", "p", "g", "c", "d", "f"), 300))
        out = []
        v = T.report(("lm_zq", "lm_zr"), out=out.append)
        self.assertEqual(set(v.values()), {"PENDING"}); self.assertEqual(T.futility("lm_zq"), "PENDING")
        self.assertIn(T.pilot(out=lambda *_: None), (None, 4)); self.assertRegex(T.offc(4), r"^(NONE|RLKV_SCHED_OFFLINE_P_US=\d+ RLKV_SCHED_OFFLINE_RS_MBPS=\d+)$")
        self.assertEqual(T.offc(8), "NONE")   # 11-08: the pilot may have run (T232's did): the test survives its own run

    def test_the_launcher_and_the_registration(self):
        t = _read(L)
        self.assertIn("PRED=T231; PREDLOG=logs/t231_launch.log", t); self.assertIn("RUNNER=scripts/t232_qwen314_at16.sh", t)
        self.assertIn("logs/T232_HOLD", t); self.assertIn('RLKV_T155_CELLS="yz_s16b4" bash "$RUNNER" qwen314 i6 forward', t)
        self.assertIn('OFFC=$(.venv/bin/python3 tools/t232_analysis.py --offc 4', t); self.assertIn('export RLKV_T232_OFF_C="$OFFC"', t)
        self.assertIn("RLKV_T232_SESSIONS:-qwen314 p6 forward|qwen314 q6 reverse", t); self.assertIn('FUT=$(.venv/bin/python3 tools/t232_analysis.py --futility lm_p6', t)
        self.assertIn('[ "$FUT" = STOP ] && {', t); self.assertIn("=== T232 FINISHED", t); self.assertNotIn("T225_HOLD", t); self.assertNotIn("git merge", t)
        for a in ARMS:
            self.assertIn(os.path.basename(a)[:-5], t)
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, L)]).returncode, 0)
        self.assertIn('"scripts/gated_t232_launch.sh|logs/t232_launch.log|=== T232 FINISHED"', _read("tools/launcher_watchdog.sh"))
        n = _read(NOTE)
        for s in ('p6 (forward)', 'q6 (reverse)', 'i6', '160 KB', 'Qwen3-14B', 'futility', 'T232_HOLD', 'Fails if', 'identically'):
            self.assertIn(s, n, s)
        self.assertEqual(RO.banked_before(NOTE, ARMS), []); self.assertEqual(RO.banked_before(L, ARMS), [])


if __name__ == "__main__":
    unittest.main()
