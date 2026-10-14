"""T160 (10-14) -- the terms at a batch of eight, slide 4's new column. The CPU/GPU runner is T159's verbatim but the listed lines
and the twin-hit check; the SSD runner is T144's verbatim but the listed lines; the twin-hit floor separates "twins hit" from
"twins missed" on the banked B = 4 counters; the reader replays T156 / T158 / T144's banked arms to their notes' numbers; the
registration precedes every arm; the launcher runs the ten sessions with the SSD part last."""
import difflib
import os
import subprocess
import sys
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
sys.path.insert(0, os.path.join(REPO, "tests"))
import t156_analysis as K   # noqa: E402
import t158_analysis as Z   # noqa: E402
import t160_analysis as T   # noqa: E402
import t160_twin_hits as W  # noqa: E402
import registration_order as RO  # noqa: E402

R, R159 = "scripts/t160_batch8_terms.sh", "scripts/t159_gpu_term_busy.sh"
S, S144 = "scripts/t160_ssd_batch8.sh", "scripts/t144_llama2_light_coin.sh"
L, NOTE = "scripts/gated_t160_launch.sh", "docs/notes/t160_batch_of_eight_2026-10-14.md"
ARMS = [f"results/prefetch_ceiling/lm_{s}{c}_s32b8.json" for s in ("n8", "o8") for c in ("lc", "lg", "qc", "qg", "l")] \
    + [f"results/prefetch_ceiling/lm_{s}l_s32b4.json" for s in ("n8", "o8")]


def _read(p):
    with open(os.path.join(REPO, p)) as fh:
        return fh.read()


def _body(text, usage):
    lines = text.split("\n")
    return lines[next(i for i, l in enumerate(lines) if l.startswith(usage)) + 1:]


def _changes(ours, theirs):
    """(lines only in ours, lines only in theirs) after aligning the two bodies."""
    d = list(difflib.ndiff(theirs, ours))
    return [l[2:] for l in d if l.startswith("+ ")], [l[2:] for l in d if l.startswith("- ")]


class TheRunners(unittest.TestCase):
    def test_the_cpu_gpu_runner_is_t159s_verbatim_but_the_cell_the_names_the_reading_and_the_twin_check(self):
        ours = _body(_read(R), "#   usage: scripts/t160_batch8_terms.sh")
        theirs = _body(_read(R159), "#   usage: scripts/t159_gpu_term_busy.sh")
        added, removed = _changes(ours, theirs)
        self.assertEqual(len(removed), 10, removed)          # each of T159's named lines, replaced one for one or by two
        self.assertIn('LIST="${LMP}${P}${T}_s32b8|8|stoch_a_w32|$PCF|1000|$WA|0.5"', added)
        self.assertIn('case "$TERM" in cpu|gpu) ;; *) echo "T160 runs the cpu or the gpu term"; exit 2;; esac', added)
        twin = [l for l in added if "t160_twin_hits.py" in l]
        self.assertEqual(len(twin), 2, twin)                  # at each milestone, and on the finished arm
        self.assertTrue(any("--states s32b8" in l for l in added)); self.assertTrue(any("--state s32b8" in l for l in added))
        for l in added:                                       # nothing else moves: every added line is a named change
            self.assertTrue(any(k in l for k in ("t160", "T160", "s32b8", "twin", "TWIN", "cpu|gpu", "fi", "if [")), l)

    def test_the_ssd_runner_is_t144s_verbatim_but_the_cells_and_the_names(self):
        ours = _body(_read(S), "#   usage: scripts/t160_ssd_batch8.sh")
        theirs = _body(_read(S144), "#   usage: scripts/t144_llama2_light_coin.sh")
        added, removed = _changes(ours, theirs)
        self.assertIn('LIST="${LMP}l_s32b8|8|stoch_a_w32|hiloc4800L|1000"', added)
        self.assertIn('[ "${RLKV_T160_SSD_CONTROL:-0}" = 1 ] && LIST="$LIST ${LMP}l_s32b4|4|stoch_a_w32|hiloc4800L|1000"', added)
        self.assertEqual(len(removed), 15, removed)
        for l in removed:                                     # what left is T144's names, light cells and reading -- never machinery
            self.assertTrue(any(k in l for k in ("t144", "T144", "light", "LIST=", "anchor", "400", "arm <sfx>", "hiloc4800S")), l)
        s = "\n".join(ours)
        for keep in ("pagecache_evictor.py", "EVICTOR NOT EVICTING", "RLKV_SCHED_COIN=0.5", "lm_run \"$1\" 1 \"$5\""):
            self.assertIn(keep, s, keep)

    def test_every_script_parses(self):
        for p in (R, S, L):
            self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, p)]).returncode, 0, p)


class TheTwinCheck(unittest.TestCase):
    def _prom(self, hits, queries):
        return (f'vllm:prefix_cache_queries_total{{engine="0",model_name="m"}} {queries}\n'
                f'vllm:prefix_cache_hits_total{{engine="0",model_name="m"}} {hits}\n')

    def test_the_floor_is_ninety_percent_of_the_designed_share(self):
        self.assertAlmostEqual(W.DESIGNED, 1822861 / 6773021, places=3)
        self.assertAlmostEqual(W.DESIGNED, 1821204 / 6764224, places=3)
        self.assertEqual(W.FLOOR, 0.242)

    def test_b4s_counters_pass_and_missing_twins_fail(self):
        self.assertEqual(W.check(self._prom(1.917824e6, 6.773021e6))[0], "PASS")     # lm_b9lg_s8b4
        self.assertEqual(W.check(self._prom(1.899776e6, 6.764224e6))[0], "PASS")     # lm_a7qg_s32b4
        self.assertEqual(W.check(self._prom(0.07e6, 6.77e6))[0], "FAIL")             # every twin missed: ~0.01
        self.assertEqual(W.check("no counters here")[0], "NONE")

    @unittest.skipUnless(os.path.exists(os.path.join(REPO, "logs", "metrics_lm_a9lg_s8b4.prom")), "banked metrics not on this tree")
    def test_the_banked_b4_arms_pass(self):
        for arm in ("lm_a9lg_s8b4", "lm_b9qg_s8b4", "lm_a7lg_s32b4", "lm_a8qg_s32b4"):
            self.assertEqual(W.main([os.path.join(REPO, "logs", f"metrics_{arm}.prom")]), 0, arm)


class TheReaders(unittest.TestCase):
    def test_t156s_default_states_are_unchanged_and_s32b8_is_known(self):
        self.assertEqual(K.STATES, (("s8b4", "busy"), ("s32b4", "overloaded")))
        self.assertEqual(K.KNOWN["s32b8"], "batch of 8")
        self.assertEqual(Z.STATE, "s32b4"); self.assertEqual(Z.STATE_NAMES["s32b8"], "batch of 8")

    def test_the_verdict_words(self):
        self.assertEqual(T.price_word(300.0, 275.0), "up"); self.assertEqual(T.price_word(285.0, 275.0), "flat")
        self.assertTrue(T.price_verdict(["up", "up"]).startswith("CONFIRMS"))
        self.assertTrue(T.price_verdict(["flat", "flat"]).startswith("REFUTES"))
        self.assertEqual(T.price_verdict(["up", "flat"]), "INCONCLUSIVE"); self.assertEqual(T.price_verdict(["up"]), "PENDING")
        self.assertEqual(T.ssd_word((50, 10, 90)), "up"); self.assertEqual(T.ssd_word((-5, -40, 30)), "flat")
        self.assertTrue(T.ssd_verdict(["up", "up"]).startswith("CONFIRMS"))
        self.assertTrue(T.ssd_verdict(["flat", "down"]).startswith("REFUTES"))
        self.assertEqual(T.ssd_verdict(["up", "flat"]), "INCONCLUSIVE")
        self.assertEqual(T.REF_B4["llama"], ("lm_k1lc_s32b4", "lm_k2lc_s32b4"))

    @unittest.skipUnless(os.path.exists(os.path.join(REPO, "logs", "serve_lmcache_lm_k1lc_s32b4.log")), "banked logs not on this tree")
    def test_the_reader_replays_t156_t158_and_t144s_banked_arms_to_their_notes(self):
        """T160's reader on the B = 4 arms its parts were copied from: T156's overloaded CPU cells (+253 / +264, implied 22 / 10),
        T158's GPU cells (+251 / +256), T144's anchor SSD cells (mean 655, the device 1.00)."""
        old = T.STATE
        try:
            T.STATE = "s32b4"
            c = [T.cpu_part(p, "llama") for p in ("lm_k1", "lm_k2")]
            self.assertEqual([round(x["g"][0]) for x in c], [253, 264])
            self.assertEqual([round(x["price"] - x["g"][0]) for x in c], [22, 10])
            g = [T.gpu_part(p, "llama") for p in ("lm_a7", "lm_a8")]
            self.assertEqual([x["bad"] for x in g], [[], []])
            self.assertEqual([round(x["g"][0]) for x in g], [251, 256])
        finally:
            T.STATE = old
        for arm in ("lm_m1l_s8b4", "lm_m2l_s8b4"):
            a = T.ssd_arm(arm)
            self.assertEqual(a["bad"], [], arm)
            self.assertEqual(round(T.summary(a["ssd"])[0]), 655, arm)


class TheRegistrationAndTheLauncher(unittest.TestCase):
    def test_the_note_fixes_every_bar_before_any_arm(self):
        n = _read(NOTE)
        for s in ("wholly above 0", "wholly below 0", "1.05", "0.242", "601", "602", "s32b8", "logs/T160_SSD_CONTROL",
                  "lm_k1lc_s32b4", "655", "667", "80 %"):
            self.assertIn(s, n, s)
        self.assertEqual(RO.banked_before(NOTE, ARMS), [])

    def test_the_launcher_runs_ten_sessions_with_the_ssd_part_last(self):
        t = _read(L)
        sessions = ["llama cpu n8 601 forward", "llama cpu o8 602 reverse", "llama gpu n8 601 forward", "llama gpu o8 602 reverse",
                    "qwen cpu n8 601 forward", "qwen cpu o8 602 reverse", "qwen gpu n8 601 forward", "qwen gpu o8 602 reverse",
                    "llama ssd n8 601 forward", "llama ssd o8 602 reverse"]
        at = [t.index(s) for s in sessions]
        self.assertEqual(at, sorted(at))
        self.assertIn("RLKV_T160_SSD_CONTROL=$CTRL", t); self.assertIn("[ -f logs/T160_SSD_CONTROL ] && CTRL=1", t)
        self.assertIn('tools/t160_analysis.py lm_n8 lm_o8 --phase "$PHASE"', t)
        self.assertIn("logs/T160_HOLD", t); self.assertIn("=== T160 FINISHED", t); self.assertNotIn("t159", t.lower())
        for a in ARMS:                                       # every arm name is checked unused before the gate
            self.assertIn(os.path.basename(a)[:-5], t)
        self.assertEqual(RO.banked_before(L, ARMS), [])


if __name__ == "__main__":
    unittest.main()
