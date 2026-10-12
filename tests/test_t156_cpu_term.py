"""T156 (10-12) -- the CPU-load term under load, read after the wait: the runner (T149's machinery verbatim but for the listed
changes), the reader's arithmetic and verdict, the effect gate's check on the wait field, the registration."""
import os
import re
import subprocess
import sys
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
import sys as _sys  # noqa: E402
_sys.path.insert(0, os.path.join(REPO, "tests"))   # registration_order
sys.path.insert(0, os.path.join(REPO, "tools"))
import t156_analysis as Z  # noqa: E402

R, R149 = "scripts/t156_cpu_term_powered.sh", "scripts/t149_terms.sh"
NOTE = "docs/notes/t156_cpu_term_after_the_wait_2026-10-12.md"


def _read(p):
    return open(os.path.join(REPO, p)).read()


def _body(text, usage):
    lines = text.split("\n")
    return "\n".join(lines[next(i for i, l in enumerate(lines) if l.startswith(usage)) + 1:])


class TheRunner(unittest.TestCase):
    BACK = [  # t156 -> t149, the ONLY differences allowed below the usage line
        ('case "$TERM" in cpu) ;; *) echo "T156 runs the cpu term only"; exit 2;; esac',
         'case "$TERM" in gpu|cpu) ;; *) echo "term must be gpu or cpu"; exit 2;; esac'),
        ("t156_cpu_${SUFFIX}", "t149_terms_${SUFFIX}"), ("another t156 chain", "another t149 chain"),
        ("rlkv-t156-", "rlkv-t149-"), ("RLKV_T156_CELLS", "RLKV_T149_CELLS"),
        ('tools/t156_analysis.py "$LMP" --phase "$PHASE"', 'tools/t149_analysis.py "$LMP" --phase "$PHASE" --term "$TERM"'),
        ("tools/t156_analysis.py is written", "tools/t149_analysis.py is written"),
        ("=== T156 COMPLETE", "=== T149 COMPLETE"),
    ]

    def test_the_machinery_is_t149s_verbatim_but_the_listed_lines(self):
        ours = _body(_read(R), "#   usage: scripts/t156_cpu_term_powered.sh")
        theirs = _body(_read(R149), "#   usage: scripts/t149_terms.sh")
        for a, b in self.BACK:
            self.assertIn(a, ours, a); ours = ours.replace(a, b)
        o, t = ours.split("\n"), theirs.split("\n")
        self.assertEqual(len(o), len(t))
        diff = [(x, y) for x, y in zip(o, t) if x != y]
        self.assertEqual(len(diff), 2, [d[0][:90] for d in diff])
        self.assertTrue(diff[0][0].startswith('say "T156 the CPU-load term under load'), diff[0][0][:80])
        self.assertTrue(diff[1][0].startswith('LIST="'), diff[1][0][:80])

    def test_two_loaded_states_with_the_coin_at_half(self):
        lst = re.search(r'^LIST="([^"]+)"', _read(R), re.M).group(1).split()
        self.assertEqual([c.split("|")[0].split("_")[-1] for c in lst], ["s8b4", "s32b4"])
        self.assertEqual({c.split("|")[2] for c in lst}, {"stoch_a", "stoch_a_w32"})
        self.assertEqual({c.split("|")[4] for c in lst}, {"1000"})
        self.assertEqual({c.split("|")[6] for c in lst}, {"0.5"})

    def test_it_parses(self):
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, R)]).returncode, 0)


class TheReader(unittest.TestCase):
    def test_the_last_decision_line_of_a_request_gives_its_wait(self):
        text = ("(EngineCore pid=1) RLKV-DEC req=cmpl-rlkv000007-0-a L=1 class=coin_rec rule_us=1 would=all pr_load_ms=0 pr_rec_ms=1 admit_ms=900\n"
                "(EngineCore pid=1) RLKV-DEC req=cmpl-rlkv000007-0-a L=1 class=coin_rec rule_us=1 would=all pr_load_ms=0 pr_rec_ms=1 admit_ms=41000\n"
                "(EngineCore pid=1) RLKV-DEC req=cmpl-rlkv000008-0-b L=1 class=coin_load rule_us=1 would=all pr_load_ms=0 pr_rec_ms=1\n")
        self.assertEqual(Z.admits(text), {"rlkv000007": 41000})

    def test_after_subtracts_the_wait_and_drops_unknown_waits(self):
        r = {"dec": {"rlkv000001": {"heads": True, "beyond": 3328, "hC": 13, "hS": 0},
                     "rlkv000002": {"heads": False, "beyond": 3328, "hC": 13, "hS": 0},
                     "rlkv000003": {"heads": False, "beyond": 3328, "hC": 0, "hS": 13}},
             "feed": {"rlkv000001": 41.0, "rlkv000002": 42.5, "rlkv000003": 9.0}}
        rows, unknown = Z.rows_after(r, {"rlkv000001": 40000})
        self.assertEqual(rows, [(True, 1000.0, 3328)]); self.assertEqual(unknown, 1)

    def test_the_wait_noise_leaves_the_estimate(self):
        """The point of T156: a wait of 30-55 s, the same draw on both sides, drowns g in TTFT and not after it."""
        import random
        rnd = random.Random(156); rows_raw, rows_after = [], []
        for i in range(530):
            heads = i % 2 == 0; w = rnd.uniform(30000, 55000); svc = (900.0 if heads else 1700.0) + rnd.gauss(0, 150)
            rows_raw.append((heads, w + svc, 3328)); rows_after.append((heads, svc, 3328))
        g_raw, g_aft = Z.g_after(rows_raw), Z.g_after(rows_after)
        self.assertGreater(g_raw[2] - g_raw[1], 10 * (g_aft[2] - g_aft[1]))
        self.assertEqual(Z.sign_word(g_aft), "above0")
        self.assertAlmostEqual(g_aft[0], 800 / 3328 * 1000, delta=20)

    def test_the_verdict_needs_two_sessions_agreeing(self):
        self.assertEqual(Z.verdict(["above0", "above0"], "above0", "below0"), "CONFIRMS")
        self.assertEqual(Z.verdict(["below0", "below0"], "above0", "below0"), "REFUTES")
        self.assertEqual(Z.verdict(["above0", "open"], "above0", "below0"), "INCONCLUSIVE")
        self.assertTrue(Z.verdict(["above0", None], "above0", "below0").startswith("PENDING"))
        self.assertEqual(Z.bar_word((160, 151, 170, 1, 1)), "confirms"); self.assertEqual(Z.bar_word((50, 10, 99, 1, 1)), "refutes")

    def test_the_arms_are_t149s_cpu_cells_under_new_names(self):
        self.assertEqual([s for s, _ in Z.STATES], ["s8b4", "s32b4"])
        self.assertEqual(Z.X.arm_name("lm_k1", "llama", "cpu", "s32b4"), "lm_k1lc_s32b4")
        self.assertEqual(Z.X.workload_for("qwen", "cpu", "s8b4"), "hiloc4800QG")


class TheRegistration(unittest.TestCase):
    def test_the_note_carries_the_bars_before_any_arm(self):
        n = _read(NOTE)
        for s in ("wholly above 0", "wholly below 0", "150", "100", "admit_ms", "561", "562", "0.5"):
            self.assertIn(s, n, s)
        import registration_order as RO
        arms = [f"results/prefetch_ceiling/lm_k{k}{m}c_{s}.json" for k in (1, 2) for m in "lq" for s in ("s8b4", "s32b4")]
        self.assertEqual(RO.banked_before(NOTE, arms), [], "registered before any arm ran")



class TheGateReadsIt(unittest.TestCase):
    """Minute five: a coin arm whose decision lines read admit_ms=-1 has nothing to subtract -- T156 would run a night for T149's
    interval again."""

    def _verdict(self, waits):
        sys.path.insert(0, os.path.join(REPO, "tools"))
        import effect_gate as G
        dec = "".join(f"(EngineCore pid=1) RLKV-DEC req=cmpl-rlkv{i:06d}-0-x L=6767 gpu=0 hits=3328 hC=13 hS=0 p_us=300 rC_mbps=0 "
                      f"rS_mbps=0 waitS_ms=0 cut=3328 class={'coin_load' if i % 2 else 'coin_rec'} tie=0 t_load_ms=0 t_rec_ms=0 "
                      f"rtt_us=1 rule_us=1 would=cpu pr_load_ms=0 pr_rec_ms=998 admit_ms={w}\n" for i, w in enumerate(waits))
        text = ("RLKV: SCHED RULE ACTIVE\nRLKV: SCHED COIN MODE ACTIVE p_load=0.50\nLMCACHE MEASURE MODE ACTIVE\n" + dec
                + "RLKV-SCHED sched_decisions=400 sched_coin_load=200 sched_coin_rec=200 sched_p_us=300\n")
        _, lines = G._judge("lm_t156test_s32b4", text, 400, lmcache=True)
        return [l for l in lines if "carries the wait in line" in l]

    def test_waits_present_pass(self):
        got = self._verdict([40000 + i for i in range(400)])
        self.assertEqual(len(got), 1, got); self.assertIn("PASS", got[0])

    def test_waits_missing_fail(self):
        got = self._verdict([-1] * 400)
        self.assertEqual(len(got), 1, got); self.assertIn("FAIL", got[0])

    def test_lines_without_the_field_are_not_judged(self):
        sys.path.insert(0, os.path.join(REPO, "tools"))
        import effect_gate as G
        _, lines = G._judge("lm_old_s32b4", "RLKV: SCHED RULE ACTIVE\nRLKV: SCHED COIN MODE ACTIVE p_load=0.50\n", 400, lmcache=True)
        self.assertFalse([l for l in lines if "carries the wait in line" in l])



if __name__ == "__main__":
    unittest.main()
