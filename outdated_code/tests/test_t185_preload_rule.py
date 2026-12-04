"""T185 (10-21) -- the preload as the rule's choice, on Llama-3 and Qwen2.5. The runner is T177's verbatim but the named lines; the reader
judges by two bars (the preload against the rule beside it; against the better fixed policy); the launcher waits for T184 and gates
before four sessions; the registration precedes every arm; the registration precedes every arm (the launcher checks the names are unused at launch)."""
import difflib
import os
import subprocess
import sys
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
sys.path.insert(0, os.path.join(REPO, "tests"))
import t185_analysis as T  # noqa: E402
import registration_order as RO  # noqa: E402

R, R177, L = "scripts/t185_preload_rule.sh", "scripts/t177_llama3_rule.sh", "scripts/gated_t185_launch.sh"
NOTE = "docs/notes/t185_preload_rule_2026-10-21.md"
ARMS = [f"results/prefetch_ceiling/lm_{s}{p}{k}_s8b4.json" for s, p in (("c0", "t"), ("d0", "t"), ("e0", "q"), ("f0", "q")) for k in "nzap"]


def _read(p):
    with open(os.path.join(REPO, p)) as fh:
        return fh.read()


def _body(text, usage):
    lines = text.split("\n")
    return lines[next(i for i, l in enumerate(lines) if l.startswith(usage)) + 1:]


class TheRunner(unittest.TestCase):
    def test_t177s_machinery_but_the_named_lines(self):
        ours = _body(_read(R), "#   usage: scripts/t185_preload_rule.sh")
        theirs = _body(_read(R177), "#   usage: scripts/t177_llama3_rule.sh")
        added = [l[2:] for l in difflib.ndiff(theirs, ours) if l.startswith("+ ")]
        named = ("PHASE=${1:?llama3|qwen}", 'case "$PHASE" in llama3|qwen)', "LOG=logs/t185_preload_", 'mkdir "$LOCK"', 'PREFETCH_ENV="RLKV_PREFETCH_AT_ARRIVAL=1',
                 "PF_BANNER=$(env $RULE_ENV $PREFETCH_ENV", "NOPF=$(env $RULE_ENV", "INERT=$(env $PREFETCH_ENV", 'say "  T185: prefetch banner',
                 '[ "${PF_BANNER:-0}" -ge 1 ]', 'say "T185 ', "    nohup systemd-run --user --scope --quiet --unit=rlkv-t185-",
                 'if [ "$PHASE" = qwen ]; then P=q; else P=t; fi', 'LIST="${LMP}${P}n_s8b4|4|stoch_a|N', '    P) run_cell', '    *p_*) say "    RULE + PRELOAD',
                 ".venv/bin/python3 tools/t185_analysis.py", 'echo "=== T185 COMPLETE')
        hit = [next((i for i, n in enumerate(named) if l.startswith(n)), None) for l in added]
        self.assertNotIn(None, hit, [l for l, h in zip(added, hit) if h is None]); self.assertEqual(sorted(set(hit)), list(range(len(named))), added)
        body = "\n".join(ours)
        self.assertNotIn("s32b4|", body); self.assertIn("stoch_a|P", body); self.assertIn("phase_qwen()", body); self.assertIn("phase_llama3()", body)
        for keep in ("FUSED COPY FIX NOT ACTIVE", "RLKV_FUSED_COPY_FIX=1", "LMCACHE_MIN_RETRIEVE_TOKENS=$K_TOKENS", "tools/arm_banked.sh", "--max-model-len 8192",
                     'RULE_ENV_P="$TIMERS_ENV $MEASURE_ENV_Q $RULE_ENV $FIX_ENV"', '"$RULE_ENV_P $PREFETCH_ENV"'):
            self.assertIn(keep, body, keep)
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, R)]).returncode, 0)


class TheReader(unittest.TestCase):
    def test_the_state_the_letters_the_bars_and_the_registration(self):
        self.assertEqual((T.STATE, T.LETTER, tuple(k for k, _ in T.KINDS), T.BAND), ("s8b4", {"llama3": "t", "qwen": "q"}, ("n", "z", "a", "p"), 300.0))
        self.assertTrue(T.REGISTRATION.startswith("2026-10-21, before any arm ran"))
        out = []
        d1, d2 = T.report(["lm_zx", "lm_zy"], "llama3", out=out.append)                 # prefixes no run banks: the PENDING path, before and after T185
        self.assertEqual((d1, d2), ([None, None], [None, None])); self.assertTrue(any("not banked" in l for l in out))
        self.assertTrue(any(l.startswith("VERDICT (1, llama3)") and l.endswith("PENDING") for l in out), out[-2:])
        self.assertEqual(T.T7.verdict([-400, -350], lambda d: d < -300, lambda d: d >= -300), "CONFIRMS")
        self.assertEqual(T.T7.verdict([-400, -100], lambda d: d < -300, lambda d: d >= -300), "INCONCLUSIVE")


class TheRegistrationAndTheLauncher(unittest.TestCase):
    def test_after_t184_the_gate_then_four_sessions(self):
        t = _read(L)
        self.assertIn('until grep -qE "=== T184 (FINISHED|NOT RUN)" logs/t184_launch.log', t); self.assertIn("waiting for T184's FINISHED marker", t)
        self.assertLess(t.index("=== T184 (FINISHED|NOT RUN)"), t.index('tools/chain_gate.sh "$RUNNER"'))
        self.assertIn('for SESSION in "llama3 c0 forward" "llama3 d0 reverse" "qwen e0 forward" "qwen f0 reverse"; do', t)
        self.assertIn('bash "$RUNNER" "$PHASE" "$SFX" "$ORDER"', t); self.assertIn("for W in hiloc4800T3L hiloc4800; do", t)
        self.assertIn("logs/T185_HOLD", t); self.assertIn("logs/T185_RESUME", t)
        for a in ARMS:
            self.assertIn(os.path.basename(a)[:-5], t)
        self.assertIn("tools/t185_analysis.py --phase llama3 lm_c0 lm_d0", t); self.assertIn("tools/t185_analysis.py --phase qwen lm_e0 lm_f0", t)
        self.assertIn('echo "=== T185 FINISHED', t)
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, L)]).returncode, 0)
        n = _read(NOTE)
        for s in ("TTFT(p) - TTFT(z) < -300 ms in both sessions", "TTFT(p) - min(TTFT(n), TTFT(a)) < -300 ms in both", "Llama-3 c0 (cells forward) and d0 (reverse)",
                  "Qwen2.5 e0 (forward) and f0 (reverse)", "after T184's FINISHED marker", "Expectation, stated before the run"):
            self.assertIn(s, n, s)
        self.assertEqual(RO.banked_before(NOTE, ARMS), []); self.assertEqual(RO.banked_before(L, ARMS), [])


if __name__ == "__main__":
    unittest.main()
