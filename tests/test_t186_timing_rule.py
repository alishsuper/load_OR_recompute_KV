"""T186 (10-21) -- the rule with the timing choice, on three models. The runner is T185's verbatim but the named lines; the reader judges
by two bars (the timed preload never hurts; one rule, the right timing on each model); the launcher waits for T185 and gates
before six sessions; the registration precedes every arm; the registration precedes every arm (the launcher checks the names are unused at launch)."""
import difflib
import os
import subprocess
import sys
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
sys.path.insert(0, os.path.join(REPO, "tests"))
import t186_analysis as T  # noqa: E402
import registration_order as RO  # noqa: E402

R, R185, L = "scripts/t186_timing_rule.sh", "scripts/t185_preload_rule.sh", "scripts/gated_t186_launch.sh"
NOTE = "docs/notes/t186_timing_rule_2026-10-21.md"
ARMS = [f"results/prefetch_ceiling/lm_{s}{p}{k}_s8b4.json" for s, p in (("g0", "l"), ("h0", "l"), ("i0", "t"), ("j0", "t"), ("k0", "q"), ("l0", "q")) for k in "zpv"]


def _read(p):
    with open(os.path.join(REPO, p)) as fh:
        return fh.read()


def _body(text, usage):
    lines = text.split("\n")
    return lines[next(i for i, l in enumerate(lines) if l.startswith(usage)) + 1:]


class TheRunner(unittest.TestCase):
    def test_t185s_machinery_but_the_named_lines(self):
        ours = _body(_read(R), "#   usage: scripts/t186_timing_rule.sh")
        theirs = _body(_read(R185), "#   usage: scripts/t185_preload_rule.sh")
        added = [l[2:] for l in difflib.ndiff(theirs, ours) if l.startswith("+ ")]
        named = ("PHASE=${1:?llama|llama3|qwen}", 'case "$PHASE" in llama|llama3|qwen)', "LOG=logs/t186_timing_", 'mkdir "$LOCK"', 'V3_ENV="RLKV_PREFETCH_AT_ARRIVAL=1',
                 "V3B=$(env $RULE_ENV $V3_ENV", "LEV_BANNER=$(echo", 'say "  T186: levers banner', '[ "${LEV_BANNER:-0}" -ge 1 ]', 'say "T186 ',
                 "    nohup systemd-run --user --scope --quiet --unit=rlkv-t186-", 'if [ "$PHASE" = qwen ]; then P=q; elif', 'LIST="${LMP}${P}z_s8b4|4|stoch_a|Z',
                 "    V) run_cell", "    *v_*) say \"    RULE + TIMED PRELOAD", ".venv/bin/python3 tools/t186_analysis.py", 'echo "=== T186 COMPLETE')
        hit = [next((i for i, n in enumerate(named) if l.startswith(n)), None) for l in added]
        self.assertNotIn(None, hit, [l for l, h in zip(added, hit) if h is None]); self.assertEqual(sorted(set(hit)), list(range(len(named))), added)
        body = "\n".join(ours)
        self.assertNotIn("n_s8b4|", body); self.assertNotIn("a_s8b4|", body); self.assertIn("stoch_a|V", body)
        self.assertIn("RLKV_PREFETCH_RATE=realized RLKV_PREFETCH_REAL_MIN=4 RLKV_PREFETCH_REAL_BOOT=0.5", body)
        for keep in ("FUSED COPY FIX NOT ACTIVE", "RLKV_FUSED_COPY_FIX=1", "tools/arm_banked.sh", "--max-model-len 8192", "phase_llama()", "phase_llama3()", "phase_qwen()",
                     '"$RULE_ENV_P $PREFETCH_ENV"', '"$RULE_ENV_P $V3_ENV"'):
            self.assertIn(keep, body, keep)
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, R)]).returncode, 0)


class TheReader(unittest.TestCase):
    def test_the_state_the_letters_the_bars_and_the_registration(self):
        self.assertEqual((T.STATE, T.LETTER, tuple(k for k, _ in T.KINDS), T.BAND, T.SHARE_LOW, T.SHARE_HIGH),
                         ("s8b4", {"llama": "l", "llama3": "t", "qwen": "q"}, ("z", "p", "v"), 300.0, 0.25, 0.60))
        self.assertTrue(T.REGISTRATION.startswith("2026-10-21, before any arm ran"))
        out = []
        d1, shares = T.report(["lm_zx", "lm_zy"], "llama", out=out.append)              # prefixes no run banks: the PENDING path, before and after T186
        self.assertEqual((d1, shares), ([None, None], [None, None])); self.assertTrue(any("not banked" in l for l in out))
        self.assertTrue(any(l.startswith("VERDICT (1, llama)") and l.endswith("PENDING") for l in out), out[-2:])
        self.assertEqual(T.three_models({"llama": ["lm_zx", "lm_zy"], "llama3": ["lm_zv", "lm_zw"]}, out=out.append), "PENDING")
        c = T.counters("x pf_fit_checked=427 y pf_skip_no_fit=33 pf_skip_late=27 pf_skip_no_rate=0 pf_trimmed=65")
        self.assertAlmostEqual(c["share"], 1 - 60 / 427, places=6)


class TheRegistrationAndTheLauncher(unittest.TestCase):
    def test_after_t185_the_gate_then_six_sessions(self):
        t = _read(L)
        self.assertIn('until grep -qE "=== T185 (FINISHED|NOT RUN)" logs/t185_launch.log', t); self.assertIn("waiting for T185's FINISHED marker", t)
        self.assertLess(t.index("=== T185 (FINISHED|NOT RUN)"), t.index('tools/chain_gate.sh "$RUNNER"'))
        self.assertIn('for SESSION in "llama g0 forward" "llama h0 reverse" "llama3 i0 forward" "llama3 j0 reverse" "qwen k0 forward" "qwen l0 reverse"; do', t)
        self.assertIn('bash "$RUNNER" "$PHASE" "$SFX" "$ORDER"', t); self.assertIn("for W in hiloc4800L hiloc4800T3L hiloc4800; do", t)
        self.assertIn("logs/T186_HOLD", t); self.assertIn("logs/T186_RESUME", t)
        for a in ARMS:
            self.assertIn(os.path.basename(a)[:-5], t)
        self.assertIn("tools/t186_analysis.py --three-models lm_g0 lm_h0 lm_i0 lm_j0 lm_k0 lm_l0", t); self.assertIn('echo "=== T186 FINISHED', t)
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, L)]).returncode, 0)
        n = _read(NOTE)
        for s in ("TTFT(v) - min(TTFT(z), TTFT(p)) <= +300 ms in both sessions", "below 0.25 on Llama-2", "above 0.60 on Llama-3",
                  "Llama-2 g0 (cells forward) and h0 (reverse); Llama-3 i0 and j0; Qwen2.5 k0 and l0", "after T185's FINISHED marker", "Expectation, stated before the run"):
            self.assertIn(s, n, s)
        self.assertEqual(RO.banked_before(NOTE, ARMS), []); self.assertEqual(RO.banked_before(L, ARMS), [])


if __name__ == "__main__":
    unittest.main()
