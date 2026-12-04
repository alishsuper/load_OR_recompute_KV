"""T183 (10-20) -- the overloaded cells on Llama-2 and Qwen2.5. The runner is T167's verbatim but the named lines (names, the description,
the s32b4 cells, the reading); the reader's bars are T177's at the overloaded load; the launcher waits for T181 and gates before four
sessions; the registration precedes every arm; the 10-20 reorder (T179 -> T181 -> T183 -> T180 -> T182) is in the launchers."""
import difflib
import os
import subprocess
import sys
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
sys.path.insert(0, os.path.join(REPO, "tests"))
import t183_analysis as T  # noqa: E402
import registration_order as RO  # noqa: E402

R, R167, L = "scripts/t183_overloaded.sh", "scripts/t167_rule_fixed.sh", "scripts/gated_t183_launch.sh"
NOTE = "docs/notes/t183_overloaded_two_models_2026-10-20.md"
ARMS = [f"results/prefetch_ceiling/lm_{s}{p}{k}_s32b4.json" for s, p in (("d9", "l"), ("l9", "l"), ("t9", "q"), ("z9", "q")) for k in "nza"]


def _read(p):
    with open(os.path.join(REPO, p)) as fh:
        return fh.read()


def _body(text, usage):
    lines = text.split("\n")
    return lines[next(i for i, l in enumerate(lines) if l.startswith(usage)) + 1:]


class TheRunner(unittest.TestCase):
    def test_t167s_machinery_but_the_named_lines(self):
        ours = _body(_read(R), "#   usage: scripts/t183_overloaded.sh")
        theirs = _body(_read(R167), "#   usage: scripts/t167_rule_fixed.sh")
        added = [l[2:] for l in difflib.ndiff(theirs, ours) if l.startswith("+ ")]
        named = ("LOG=logs/t183_overloaded_", 'mkdir "$LOCK"', 'say "T183 ', "    nohup systemd-run --user --scope --quiet --unit=rlkv-t183-",
                 'LIST="${LMP}${P}n_s32b4|4|stoch_a_w32|N', ".venv/bin/python3 tools/t183_analysis.py", 'echo "=== T183 COMPLETE')
        hit = [next((i for i, n in enumerate(named) if l.startswith(n)), None) for l in added]
        self.assertNotIn(None, hit, [l for l, h in zip(added, hit) if h is None]); self.assertEqual(sorted(set(hit)), list(range(len(named))), added)
        body = "\n".join(ours)
        self.assertNotIn("_s8b4|", body); self.assertIn("stoch_a_w32|Z", body); self.assertIn("--max-model-len 8192", body)
        for keep in ("FUSED COPY FIX NOT ACTIVE", "RLKV_FUSED_COPY_FIX=1", "LMCACHE_MIN_RETRIEVE_TOKENS=$K_TOKENS", "tools/arm_banked.sh", "phase_llama()", "phase_qwen()"):
            self.assertIn(keep, body, keep)
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, R)]).returncode, 0)


class TheReader(unittest.TestCase):
    def test_the_state_the_letters_the_bars_and_the_registration(self):
        self.assertEqual((T.STATE, T.LETTER, T.BUSY_BETTER, T.BAND), ("s32b4", {"llama": "l", "qwen": "q"}, {"llama": "never-load", "qwen": "as shipped"}, 300.0))
        self.assertTrue(T.REGISTRATION.startswith("2026-10-20, before any arm ran"))
        out = []
        d1, d2, bs = T.report(["lm_zx", "lm_zy"], "llama", out=out.append)              # prefixes no run banks: the PENDING path, before and after T183
        self.assertEqual((d1, d2, bs), ([None, None], [None, None], [None, None])); self.assertIn("not banked", out[2])
        self.assertEqual(T.T7.verdict([100, 200], lambda d: d <= 300, lambda d: d > 300), "CONFIRMS")


class TheRegistrationTheLauncherAndTheReorder(unittest.TestCase):
    def test_after_t181_the_gate_then_four_sessions(self):
        t = _read(L)
        self.assertIn('until grep -qE "=== T181 (FINISHED|NOT RUN)" logs/t181_launch.log', t)
        self.assertLess(t.index("=== T181 (FINISHED|NOT RUN)"), t.index('tools/chain_gate.sh "$RUNNER"'))
        self.assertIn('for SESSION in "llama d9 forward" "llama l9 reverse" "qwen t9 forward" "qwen z9 reverse"; do', t)
        self.assertIn('bash "$RUNNER" "$PHASE" "$SFX" "$ORDER"', t); self.assertIn("for W in hiloc4800L hiloc4800; do", t)
        for a in ARMS:
            self.assertIn(os.path.basename(a)[:-5], t)
        self.assertIn("tools/t183_analysis.py --phase llama lm_d9 lm_l9", t); self.assertIn("tools/t183_analysis.py --phase qwen lm_t9 lm_z9", t)
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, L)]).returncode, 0)
        n = _read(NOTE)
        for s in ("(the rule - the better) <= +300 ms in both sessions", "(the rule - the worse) < -300 ms in both sessions", "d9 (cells forward) and l9 (reverse)",
                  "t9 (forward) and z9 (reverse)", "T179 -> T181 -> T183 -> T180 -> T182", "about 15 TB"):
            self.assertIn(s, n, s)
        self.assertEqual(RO.banked_before(NOTE, ARMS), []); self.assertEqual(RO.banked_before(L, ARMS), [])

    def test_the_reorder_chains_t179_t181_t183_t180_t182(self):
        """10-20 (the user: "check the priority of them ... reorder if needed"): the defer pilot first, then the overloaded cells, then
        the few-loads cell and the trace replay; each launcher waits on its new predecessor's marker."""
        chain = {"gated_t181_launch.sh": "T179", "gated_t183_launch.sh": "T181", "gated_t180_launch.sh": "T183", "gated_t182_launch.sh": "T180"}
        for name, pred in chain.items():
            t = _read("scripts/" + name)
            self.assertIn(f'until grep -qE "=== {pred} (FINISHED|NOT RUN)" logs/{pred.lower()}_launch.log', t, name)
            self.assertIn(f"waiting for {pred}'s FINISHED marker", t, name)


if __name__ == "__main__":
    unittest.main()
