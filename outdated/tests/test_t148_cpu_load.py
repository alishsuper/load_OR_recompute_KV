"""T148 (2026-10-08): the CPU-load term measured by the coin -- its runner, its launcher and its reader.

Pinned, and why:
  * the runner's machinery is T147's VERBATIM except the unit name (so T146's, with the one $VLLM_EXTRA token): the coin arm must be
    the same machine as every coin arm before it;
  * both cells run the coin env with a seed, the GPU prefix cache OFF and no disk tier, on the twins workload, so every hit is a
    CPU-tier hit and the coin's two sides are the two paths for the same hits;
  * the launcher waits on T147's FINISHED marker, merges the t148 branch there and refuses to start without the workload file;
  * the reader judges one in flight only, as registered (150 / 100 us per token, two valid sessions at least), and reports the
    anchor load, where the TTFT gap holds the queue.
"""
import os
import re
import subprocess
import sys
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
import t148_analysis as A  # noqa: E402

R, L, R147 = "scripts/t148_cpu_load.sh", "scripts/gated_t148_launch.sh", "scripts/t147_gpu_hit.sh"


def read(rel):
    with open(os.path.join(REPO, rel)) as fh:
        return fh.read()


def mach(text):
    a = text.index('Q=0\nsay "waiting for 5 quiet minutes (no engine)"\n')
    return text[a:text.index("\nphase_$PHASE\n", a)]


class TheRunner(unittest.TestCase):
    def test_the_machinery_is_t147s_verbatim_except_the_unit_name(self):
        self.assertEqual(mach(read(R)).replace("rlkv-t148-", "rlkv-t147-"), mach(read(R147)))

    def test_two_coin_cells_cpu_only_with_the_gpu_prefix_cache_off(self):
        t = read(R)
        self.assertIn('COIN_ENV="RLKV_SCHED_COIN=0.5 RLKV_SCHED_COIN_SEED=$SEED"', t)
        self.assertIn('ENV_ARMS="$TIMERS_ENV $MEASURE_ENV_L $RULE_ENV $COIN_ENV"', t)
        self.assertIn('LIST="${LMP}lc_s1b4|4|light_p8|--no-enable-prefix-caching|400 ${LMP}lc_s8b4|4|stoch_a|--no-enable-prefix-caching|1000"', t)
        self.assertIn('  lm_run "$1" 0 "$4"; }', t, "disk=0: no SSD tier, every hit is CPU-only")
        self.assertIn("WORKLOAD=$PWD/data/workload/hiloc4800LG/requests.jsonl", t)
        self.assertNotIn('"$TIMERS_ENV $MINRET_ENV"', t, "the coin arm lets LMCache retrieve; no never-load threshold on its arms")
        self.assertIn('grep -c "SCHED COIN MODE ACTIVE p_load=0.50 seed=$SEED "', t, "the preflight asks for the coin banner with this seed")

    def test_reverse_order_reverses_the_cells(self):
        t = read(R)
        a = t.index('LIST="${LMP}'); b = t.index('say "cell order', a)
        script = 'LMP=lm_x2; ORDER=reverse\n' + t[a:b] + 'for C in $LIST; do echo "${C%%|*}"; done\n'
        out = subprocess.run(["bash", "-c", script], capture_output=True, text=True).stdout.split()
        self.assertEqual(out, ["lm_x2lc_s8b4", "lm_x2lc_s1b4"])

    def test_the_scripts_parse(self):
        for rel in (R, L):
            self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, rel)]).returncode, 0, rel)


class TheLauncher(unittest.TestCase):
    def test_it_waits_on_t147_merges_its_branch_and_runs_two_seeded_sessions(self):
        t = read(L)
        self.assertIn('until grep -q "=== T147 FINISHED" logs/t147_launch.log 2>/dev/null; do', t)
        self.assertIn("BRANCH=t148\n", t); self.assertIn("RUNNER=scripts/t148_cpu_load.sh", t)
        self.assertIn('for SESSION in "x1 161 forward" "x2 162 reverse"; do', t)
        self.assertIn('bash "$RUNNER" "$SFX" "$SEED" "$ORDER"; RC=$?', t)
        self.assertIn('[ -s data/workload/hiloc4800LG/requests.jsonl ] || stop', t)
        self.assertIn("tests.test_t148_cpu_load", t); self.assertIn("=== T148 FINISHED", t)
        self.assertLess(t.index("# THE MERGE"), t.index("tools/chain_gate.sh"))
        self.assertNotIn("GPU-hit", t); self.assertNotIn("lm_v1", t)


class TheReader(unittest.TestCase):
    def test_cpu_rows_keep_only_hits_with_a_cpu_part_and_no_ssd_part(self):
        r = {"dec": {"a": dict(beyond=6656, hC=26, hS=0, heads=True), "b": dict(beyond=6656, hC=26, hS=0, heads=False),
                     "c": dict(beyond=6656, hC=13, hS=13, heads=True), "d": dict(beyond=0, hC=0, hS=0, heads=True)},
             "feed": {"a": 0.3, "b": 1.8, "c": 1.0, "d": 1.0}}
        self.assertEqual(A.cpu_rows(r), [(True, 300.0, 6656), (False, 1800.0, 6656)])
        self.assertEqual(A.ssd_hits(r), 1)

    def test_the_saving_is_minus_d_over_tokens(self):
        rows = [(True, 300.0 + (i % 3), 6656) for i in range(20)] + [(False, 1800.0 + (i % 5), 6656) for i in range(20)]
        x = A.saving(rows)
        self.assertAlmostEqual(x[3], -1501.0, delta=2.0)
        self.assertAlmostEqual(x[0], 1000.0 * 1501.0 / 6656, delta=1.0, msg="about 225 us per token saved")
        self.assertLess(x[1], x[0]); self.assertLess(x[0], x[2])
        self.assertIsNone(A.saving(rows[:30]), "under 15 on a side: no estimate")

    def test_the_verdict_is_the_registrations(self):
        self.assertEqual(A.light_state((190.0, 170.0, 210.0, 0, 0, 0, 100, 100, 6656.0)), "confirms")
        self.assertEqual(A.light_state((60.0, 30.0, 90.0, 0, 0, 0, 100, 100, 6656.0)), "refutes")
        self.assertEqual(A.light_state((140.0, 120.0, 160.0, 0, 0, 0, 100, 100, 6656.0)), "open")
        self.assertTrue(A.verdict(["confirms", "confirms"]).startswith("CONFIRMS"))
        self.assertTrue(A.verdict(["refutes", "refutes"]).startswith("REFUTES"))
        self.assertTrue(A.verdict(["confirms", "refutes"]).startswith("INCONCLUSIVE"))
        self.assertTrue(A.verdict(["confirms"]).startswith("PENDING")); self.assertTrue(A.verdict(["confirms", None]).startswith("PENDING"))
        self.assertEqual((A.G_CONFIRM, A.G_REFUTE, A.MIN_SIDE, A.MIN_SESSIONS), (150.0, 100.0, 15, 2))

    def test_cells_and_the_prefix_cache_reading(self):
        self.assertEqual(A.cells("lm_x1"), [("lm_x1lc_s1b4", "c", "hiloc4800LG", "s1", 4), ("lm_x1lc_s8b4", "c", "hiloc4800LG", "s8", 4)])
        self.assertEqual(A.prefix_cache("enable_prefix_caching=False\nPrefix cache hit rate: 0.0%\n"), (False, 0.0))

    def test_the_registration_names_the_note_and_the_note_carries_the_bars(self):
        self.assertIn("docs/notes/t148_cpu_load_2026-10-08.md", A.REGISTRATION)
        note = re.sub(r"\s+", " ", read("docs/notes/t148_cpu_load_2026-10-08.md"))
        for s in ("wholly above **150 µs per token**", "wholly below **100**", "two at least", "enable_prefix_caching=False"):
            self.assertIn(s, note)


if __name__ == "__main__":
    unittest.main()
