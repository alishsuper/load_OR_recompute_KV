"""T180 (10-19) -- Llama-2 with few loads sharing the drive. The runner is T166's verbatim but the named lines (the coin at 0.1 and its
banner, one cell, the names); the reader applies T142's measure through T175's code and reproduces T166's comparison values; the
launcher waits for T179 and gates before two sessions; the registration precedes the arms."""
import difflib
import os
import subprocess
import sys
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
sys.path.insert(0, os.path.join(REPO, "tests"))
import t180_analysis as T  # noqa: E402
import registration_order as RO  # noqa: E402

R, R166, L = "scripts/t180_few_loads.sh", "scripts/t166_ssd_fixed.sh", "scripts/gated_t180_launch.sh"
NOTE = "docs/notes/t180_few_loads_2026-10-19.md"
ARMS = ["results/prefetch_ceiling/lm_n9l_s8b4.json", "results/prefetch_ceiling/lm_o9l_s8b4.json"]


def _read(p):
    with open(os.path.join(REPO, p)) as fh:
        return fh.read()


def _body(text, usage):
    lines = text.split("\n")
    return lines[next(i for i, l in enumerate(lines) if l.startswith(usage)) + 1:]


class TheRunner(unittest.TestCase):
    def test_t166s_machinery_but_the_named_lines(self):
        ours = _body(_read(R), "#   usage: scripts/t180_few_loads.sh")
        theirs = _body(_read(R166), "#   usage: scripts/t166_ssd_fixed.sh")
        added = [l[2:] for l in difflib.ndiff(theirs, ours) if l.startswith("+ ")]
        named = ("LOG=logs/t180_few_", 'COIN_ENV="RLKV_SCHED_COIN=0.1 RLKV_SCHED_COIN_SEED=$SEED"', 'SCHED_BANNER=$(echo "$BANNERS" | grep -c "SCHED RULE ACTIVE"); COIN_BANNER=',
                 'say "T180 ', "    nohup systemd-run --user --scope --quiet --unit=rlkv-t180-", 'LIST="${LMP}l_s8b4|4|stoch_a|hiloc4800L|1000"',
                 '  say "    COIN: sched banner', ".venv/bin/python3 tools/t180_analysis.py", 'echo "=== T180 COMPLETE')
        self.assertEqual(sorted(next(i for i, n in enumerate(named) if l.startswith(n)) for l in added), list(range(len(named))), added)
        body = "\n".join(ours)
        self.assertEqual(body.count("p_load=0.10"), 2); self.assertNotIn("p_load=0.50", body); self.assertNotIn("RLKV_SCHED_COIN=0.5", body)
        for keep in ("pagecache_evictor.py", "EVICTOR NOT EVICTING", "FUSED COPY FIX NOT ACTIVE", "RLKV_SCHED_RULE=1"):
            self.assertIn(keep, body, keep)
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, R)]).returncode, 0)


class TheReader(unittest.TestCase):
    def test_the_comparison_arms_and_the_registration(self):
        self.assertEqual(T.T166, (("lm_c5l_s8b4", "hiloc4800L"), ("lm_d5l_s8b4", "hiloc4800L")))
        self.assertTrue(T.REGISTRATION.startswith("2026-10-19, before any arm ran"))

    @unittest.skipUnless(os.path.exists(os.path.join(REPO, "logs", "serve_lmcache_lm_c5l_s8b4.log")), "T166's logs not on this tree")
    def test_t166s_arms_read_as_at_t175s_registration(self):
        d = T.T.measure("lm_c5l_s8b4", "hiloc4800L")
        self.assertEqual((round(d["d"]), round(d["lo"]), round(d["hi"])), (1029, 294, 1764))
        self.assertEqual(T.T.word([d, T.T.measure("lm_d5l_s8b4", "hiloc4800L")]), "REFUTES")   # at 0.5, recompute faster in both


class TheRegistrationAndTheLauncher(unittest.TestCase):
    def test_after_t179_the_gate_then_two_sessions(self):
        t = _read(L)
        self.assertIn('until grep -qE "=== T183 (FINISHED|NOT RUN)" logs/t183_launch.log', t)   # 10-20 reorder
        self.assertLess(t.index("=== T183 (FINISHED|NOT RUN)"), t.index('tools/chain_gate.sh "$RUNNER"'))
        self.assertIn('for SESSION in "n9 671 forward" "o9 672 reverse"; do', t); self.assertIn('bash "$RUNNER" "$SFX" "$SEED" "$ORDER"', t)
        self.assertIn("for A in lm_n9l_s8b4 lm_o9l_s8b4; do", t); self.assertIn("tools/t180_analysis.py lm_n9 lm_o9", t)
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, L)]).returncode, 0)
        n = _read(NOTE)
        for s in ("the coin at P(load) = 0.1 per hit", "n9 (seed 671", "o9 (672", "d +1,029 and +1,785", "+130 to +175 ms", "wholly below zero in both sessions"):
            self.assertIn(s, n, s)
        self.assertEqual(RO.banked_before(NOTE, ARMS), []); self.assertEqual(RO.banked_before(L, ARMS), [])


if __name__ == "__main__":
    unittest.main()
