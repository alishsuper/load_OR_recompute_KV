"""T184 (10-21) -- another job writing to the same SSD, on Llama-2. The runner is T178's verbatim but the named lines; the reader judges by
T167 / T177's two bars and reports T155b's d; the launcher waits for T182 and gates before two sessions; the registration precedes
every arm; the registration precedes every arm (the launcher checks the names are unused at launch)."""
import difflib
import os
import subprocess
import sys
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
sys.path.insert(0, os.path.join(REPO, "tests"))
import t184_analysis as T  # noqa: E402
import registration_order as RO  # noqa: E402

R, R178, L = "scripts/t184_llama2_cotenant.sh", "scripts/t178_llama3_cotenant.sh", "scripts/gated_t184_launch.sh"
NOTE = "docs/notes/t184_cotenant_llama2_2026-10-21.md"
ARMS = [f"results/prefetch_ceiling/lm_{s}l{k}_s8b4.json" for s in ("a0", "b0") for k in "nza"]


def _read(p):
    with open(os.path.join(REPO, p)) as fh:
        return fh.read()


def _body(text, usage):
    lines = text.split("\n")
    return lines[next(i for i, l in enumerate(lines) if l.startswith(usage)) + 1:]


class TheRunner(unittest.TestCase):
    def test_t178s_machinery_but_the_named_lines(self):
        ours = _body(_read(R), "#   usage: scripts/t184_llama2_cotenant.sh")
        theirs = _body(_read(R178), "#   usage: scripts/t178_llama3_cotenant.sh")
        added = [l[2:] for l in difflib.ndiff(theirs, ours) if l.startswith("+ ")]
        named = ("PHASE=${1:?llama}", 'case "$PHASE" in llama)', "LOG=logs/t184_cotenant_", 'mkdir "$LOCK"', "PREFILL_US_L=300", "phase_llama()",
                 '[ -s "data/workload/hiloc4800L/requests.jsonl" ]', 'say "T184 ', "    nohup systemd-run --user --scope --quiet --unit=rlkv-t184-",
                 'LIST="${LMP}ln_s8b4|4|stoch_a|hiloc4800L|1000|N', "    *la_*)", "    *lz_*)", "    *ln_*)", ".venv/bin/python3 tools/t184_analysis.py",
                 'echo "=== T184 COMPLETE')
        hit = [next((i for i, n in enumerate(named) if l.startswith(n)), None) for l in added]
        self.assertNotIn(None, hit, [l for l, h in zip(added, hit) if h is None]); self.assertEqual(sorted(set(hit)), list(range(len(named))), added)
        body = "\n".join(ours)
        self.assertIn("MODEL=$PWD/models/llama-2-7b-hf; TP=2; KV_BYTES=17179869184", body); self.assertNotIn("llama3", body); self.assertNotIn("T3L", body)
        for keep in ("FUSED COPY FIX NOT ACTIVE", "RLKV_FUSED_COPY_FIX=1", "LMCACHE_MIN_RETRIEVE_TOKENS=$K_TOKENS", "tools/arm_banked.sh", "COTENANT_PH=250",
                     "--max-model-len 8192", "stoch_a|hiloc4800L|1000|Z"):
            self.assertIn(keep, body, keep)
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, R)]).returncode, 0)


class TheReader(unittest.TestCase):
    def test_the_state_the_letters_the_bars_and_the_registration(self):
        self.assertEqual((T.STATE, T.LETTER, tuple(k for k, _ in T.ARMS), T.BAND), ("s8b4", "l", ("ln", "la", "lz"), 300.0))
        self.assertEqual(T.BESIDE, {"T168 (Qwen2.5)": (-1364, -1276), "T178 (Llama-3)": (-531, -543)})
        self.assertTrue(T.REGISTRATION.startswith("2026-10-21, before any arm ran"))
        out = []
        d1, d2, dd = T.report(["lm_zx", "lm_zy"], out=out.append)                        # prefixes no run banks: the PENDING path, before and after T184
        self.assertEqual((d1, d2, dd), ([None, None], [None, None], [None, None])); self.assertTrue(any("not banked" in l for l in out))
        self.assertTrue(any("VERDICT (1, Llama-2, another job on the SSD)" in l and l.endswith("PENDING") for l in out), out[-3:])


class TheRegistrationAndTheLauncher(unittest.TestCase):
    def test_after_t182_the_gate_then_two_sessions(self):
        t = _read(L)
        self.assertIn('until grep -qE "=== T182 (FINISHED|NOT RUN)" logs/t182_launch.log', t); self.assertIn("waiting for T182's FINISHED marker", t)
        self.assertLess(t.index("=== T182 (FINISHED|NOT RUN)"), t.index('tools/chain_gate.sh "$RUNNER"'))
        self.assertIn('for SESSION in "llama a0 forward" "llama b0 reverse"; do', t); self.assertIn('bash "$RUNNER" "$PHASE" "$SFX" "$ORDER"', t)
        self.assertIn("for W in hiloc4800L; do", t); self.assertIn("logs/T184_HOLD", t); self.assertIn("logs/T184_RESUME", t)
        for a in ARMS:
            self.assertIn(os.path.basename(a)[:-5], t)
        self.assertIn("tools/t184_analysis.py lm_a0 lm_b0", t); self.assertIn('echo "=== T184 FINISHED', t)
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, L)]).returncode, 0)
        n = _read(NOTE)
        for s in ("(the rule - the better) <= +300 ms in both sessions", "(the rule - the worse) < -300 ms in both sessions", "a0 (cells\nforward) and b0 (cells reverse)",
                  "T179 -> T181 -> T183 -> T180 -> T182, then\nT184", "T155b's d is reported beside", "Expectation, stated before the run"):
            self.assertIn(s, n, s)
        self.assertEqual(RO.banked_before(NOTE, ARMS), []); self.assertEqual(RO.banked_before(L, ARMS), [])


if __name__ == "__main__":
    unittest.main()
