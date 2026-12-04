"""fig_1on1: the figures must be built from the result files, be valid XML, keep every text
inside the canvas, and carry the numbers the brief quotes."""
import os
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
import _paths  # noqa: E402,F401 -- every tools/* subfolder on sys.path (12-04)
import fig_1on1 as f  # noqa: E402


def _texts(path):
    root = ET.parse(path).getroot()
    return " | ".join((t.text or "") for t in root.iter("{http://www.w3.org/2000/svg}text"))


class FigTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.out = tempfile.mkdtemp()
        p = subprocess.run([sys.executable, os.path.join(REPO, "tools", "figures", "fig_1on1.py"), cls.out],
                           capture_output=True, text=True)
        assert p.returncode == 0, p.stderr[-800:]

    def test_all_three_written_and_well_formed(self):
        for n in ("tier_value_by_model.svg", "tier_value_by_model_full.svg", "gate_vs_load.svg", "gate_vs_load_full.svg", "lookup_wait.svg", "lookup_wait_full.svg", "gate_results.svg"):
            p = os.path.join(self.out, n)
            self.assertTrue(os.path.exists(p), n)
            ET.parse(p)  # raises on malformed XML

    def test_tier_figure_carries_the_banked_numbers(self):
        t = _texts(os.path.join(self.out, "tier_value_by_model.svg"))
        self.assertIn("+1,434", t)       # Qwen 1x
        self.assertIn("−4,008", t)       # Llama boot A
        full = _texts(os.path.join(self.out, "tier_value_by_model_full.svg"))
        self.assertIn("−1,426", full)    # Llama boot C 2x PCIe: appendix only

    def test_deck_tier_figure_has_four_rows_and_the_full_one_has_them_all(self):
        """08-28: the deck shows one Qwen bar and the Llama CPU-power series; every pair stays in the appendix."""
        deck = _texts(os.path.join(self.out, "tier_value_by_model.svg"))
        full = _texts(os.path.join(self.out, "tier_value_by_model_full.svg"))
        self.assertEqual(deck.count(" ms  t="), 4)
        self.assertEqual(full.count(" ms  t="), len(f.TIER_PAIRS))
        self.assertIn("appendix A3", deck)
        self.assertIn("slow SSD · 14.5 s/lookup", deck)   # the Llama rows are labelled by the SSD state (ledger 08-28 12:35), not the CPU
        self.assertNotIn("CPU", deck)
        self.assertIn("catalogue pairs", deck)          # the −375 row fails the age-gap check; only the −100 row is gate-clean
        self.assertIn("Always fetch vs always recompute", deck)
        self.assertIn("run 2: SSD reads off", deck)   # the two arms are named on the slide
        self.assertNotIn("2× disk dose", deck)
        self.assertIn("2× disk dose", full)

    def test_gate_figure_carries_both_banked_points(self):
        t = _texts(os.path.join(self.out, "gate_vs_load.svg"))
        self.assertIn("−164", t)
        self.assertIn("+1,753", t)
        self.assertIn("+1,753", _texts(os.path.join(self.out, "gate_vs_load_full.svg")))

    def test_lookup_figure_has_both_models(self):
        t = _texts(os.path.join(self.out, "lookup_wait.svg"))
        self.assertIn("Qwen (GQA)", t)
        self.assertIn("s per lookup", t)

    def test_labels_name_boots_not_substrates(self):
        """08-27 review: 'substrate 7 / 8a / 8b' is lab jargon; the figures say boot A/B/C."""
        for n in ("tier_value_by_model.svg", "lookup_wait.svg"):
            t = _texts(os.path.join(self.out, n))
            self.assertNotIn("substrate", t, n)
            self.assertNotIn("8b", t, n)
        self.assertIn("boot A", _texts(os.path.join(self.out, "tier_value_by_model.svg")))
        self.assertIn("boot B", _texts(os.path.join(self.out, "lookup_wait_full.svg")))

    def test_tier_figure_names_the_architectures(self):
        t = _texts(os.path.join(self.out, "tier_value_by_model.svg"))
        self.assertIn("GQA", t); self.assertIn("MHA", t)

    def test_lookup_figure_pairs_the_same_boot(self):
        full = _texts(os.path.join(self.out, "lookup_wait_full.svg"))
        self.assertIn("Qwen (GQA) · boot B", full)
        self.assertIn("Llama (MHA) · boot B", full)
        deck = _texts(os.path.join(self.out, "lookup_wait.svg"))   # deck: no boot letter, the state is named instead (08-28)
        self.assertNotIn("boot B", deck)
        self.assertIn("slow SSD state", deck)   # ledger 08-28 12:35: the state is the drive's, not the CPU's
        self.assertIn(" | Qwen (GQA) | ", deck); self.assertIn(" | Llama (MHA) | ", deck)
        self.assertRegex(deck, r"Llama waits \d\.\d× longer per lookup")

    def test_deck_lookup_figure_is_the_short_one_and_the_full_one_keeps_the_evidence(self):
        """08-28 review: slide 7 carried four experiments; the deck version keeps the two same-boot
        bars and four one-line facts, the appendix (A4) keeps the stall panel and the five-candidate table."""
        deck = _texts(os.path.join(self.out, "lookup_wait.svg"))
        full = _texts(os.path.join(self.out, "lookup_wait_full.svg"))
        self.assertEqual(deck.count("s per lookup"), 2)
        self.assertEqual(full.count("s per lookup"), len(f.LOOKUP_BARS))
        for must in ("Why does fetching hurt on Llama?", "What we ruled out", "1.58\u00d7", "slide 4b",
                     "SSD\u2019s service time", "121\u2013163 ms per I/O", "slow SSD state"):   # ledger 08-28 12:35: the locus is the drive's service latency
            self.assertIn(must, deck)
        for gone in ("Five single-factor mechanisms", "GPU fully stalled", "boot C", "42.8", "Each candidate was tested", "CPU work", "Not the disk"):
            self.assertNotIn(gone, deck)
        for must in ("Five single-factor mechanisms eliminated", "GPU fully stalled", "boot C", "TRIM is under test"):
            self.assertIn(must, full)
        self.assertNotIn("were eliminated", full)      # the 08-27 "TRIM and the drive were eliminated" verdict is withdrawn

    def test_full_gate_figure_shows_achieved_rates_and_the_crossing_band(self):
        t = _texts(os.path.join(self.out, "gate_vs_load_full.svg"))
        self.assertIn("achieved 0.344 / 0.344", t)
        self.assertIn("achieved 0.393 / 0.393", t)
        self.assertIn("zero crossing lies in this band", t)
        self.assertIn("78.52 → 10.96", t)        # p99 at 0.40, always fetch -> gated

    def test_gate_results_figure_is_the_same_state_series_and_the_lmcache_set(self):
        """08-28 slide 9 (user: option b): always fetch / never fetch / gated under the pinned CPU
        profile on one boot (belady_rec_v9 / bypass_v9 / gated_g9), the 06:08 LMCache set as three
        cards, the Qwen gate cost in the band; the old slide (11.09 s dagger bar, scope strip) is A6."""
        t = _texts(os.path.join(self.out, "gate_results.svg"))
        for must in ("Does the gate beat the simple choices?", "always fetch", "never fetch", "with the gate",
                     "7.02 s", "6.92 s", "6.42 s", "0.5 s per request", "44 s → 25 s", "7.9 vs 8.1 s per lookup",
                     "mean 108 ms better", "a further 195 ms better", "303 ms better per request",
                     "costs 128 ms", "LMCache"):
            self.assertIn(must, t)
        for gone in ("11.09", "†", "SCOPE", "18 h", "provisional"):   # the 7 h caveat is said aloud, not printed (user, 08-28)
            self.assertNotIn(gone, t)

    def test_deck_gate_figure_is_the_short_one(self):
        """08-28 review: slide 8 asks the question in the headline, explains the experiment in two
        lines, shows ms values only, one card per rate and an outcome band; t-values, achieved rates,
        the crossing band and the table are the appendix (A5)."""
        t = _texts(os.path.join(self.out, "gate_vs_load.svg"))
        for must in ("Does the gate help?", "Our stack", "not LMCache", "two runs: always fetch vs with the gate", "−164 ms", "+1,753 ms",
                     "0.35 req/s · quiet", "0.40 req/s · busy", "gate costs 164 ms per request · p99 6 → 7 s",
                     "gate saves 1,753 ms per request · p99 79 → 11 s", "Median TTFT unchanged"):
            self.assertIn(must, t)
        for gone in ("achieved 0.344", "zero crossing", "t=+7.5", "Pre-registered", "PAIRING PASS"):
            self.assertNotIn(gone, t)

    def test_fills_are_preblended_not_translucent(self):
        """ImageMagick ignores opacity; a translucent fill must be baked into the colour."""
        self.assertEqual(f._blend("#000000", 0.5), "#808080")
        self.assertEqual(f._blend("#2e8b57", 1.0), "#2e8b57")
        for n in ("tier_value_by_model.svg", "gate_vs_load.svg", "gate_vs_load_full.svg", "lookup_wait.svg", "lookup_wait_full.svg", "gate_results.svg"):
            body = open(os.path.join(self.out, n)).read()
            self.assertNotIn("opacity=", body, n)
            self.assertNotIn("stroke-dasharray", body, n)

    def test_overflow_check_rejects_a_string_past_the_canvas(self):
        s = f.Svg("x")
        s.text(1200, 100, "a string far too long to fit in the eighty pixels that remain on the right", 16)
        with self.assertRaises(ValueError):
            s.check()

    def test_missing_arm_is_skipped_not_fatal(self):
        """The v9 pair and the 0.44 point do not exist yet; the figures must still build."""
        self.assertIsNone(f.delta_ms("no_such_arm_a", "no_such_arm_b"))


if __name__ == "__main__":
    unittest.main()
