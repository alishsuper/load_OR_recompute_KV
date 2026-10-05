"""tools/fig_1009.py -- the RESULTS deck for the Fri 2026-10-09 meeting.

WHAT IS PINNED, and why:
  * every number on a NEW slide appears in one of the banked notes that slide cites (SOURCES) -- a measurement cannot reach a
    slide without a source (the 09-30 proposal deck carried none; this one carries many, so the guard is the other way round);
  * the reused slides (the question, the model, propositions 1-3) are the 09-30 figures under THIS deck's header;
  * the chart colours are the ones the dataviz validator passed (ordinal load ramp; categorical slots 1-3, all pairs);
  * the last slide claims direct evidence for propositions 1 and 2 only; proposition 3 has a first, exploratory measurement
    and the slide that shows it says which states are unresolved (10-05: the deck grew from 11 to 15 slides on the user's go --
    the coin result, three workloads, the production traces, what one load costs the others);
  * the renderer's dialect and the self-contained meeting folder, as for every deck.
"""
import os
import re
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
import fig_1009 as f  # noqa: E402

NS = "{http://www.w3.org/2000/svg}"
AXIS_TICKS = {"0", "100", "200", "300", "400", "500", "1x", "2x", "5x", "10x", "20x",
              "-1,000", "-2,000", "-3,000", "-4,000", "-5,000", "-500", "1,000", "2,000", "3,000", "25", "50", "75"}


def _texts(path):
    return [(t.text or "") for t in ET.parse(path).getroot().iter(NS + "text")]


def _flat(path):
    return re.sub(r"\s+", " ", " ".join(_texts(path))).strip()


def _source_text(rel):
    with open(os.path.join(REPO, rel)) as fh:
        return fh.read().replace(",", "")


class Deck(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.tmp.cleanup)
        f.main(["fig_1009.py", cls.tmp.name])
        cls.path = {n[:-4]: os.path.join(cls.tmp.name, "svg", n) for n, _ in f.FIGURES}
        cls.flat = {k: _flat(p) for k, p in cls.path.items()}

    def test_every_slide_of_the_plan_is_drawn_in_order_under_this_decks_header(self):
        self.assertEqual(sorted(f.SLIDES), list(range(1, f.DECK_SLIDES + 1)))
        self.assertEqual([n for n, _ in f.FIGURES], sorted(n for n, _ in f.FIGURES))
        for n, (stem, _) in f.SLIDES.items():
            self.assertTrue(stem.startswith(f"{n:02d}_"), stem)
            self.assertIn(f"Friday 10-09 meeting · slide {n} of {f.DECK_SLIDES}", self.flat[stem], stem)
            self.assertNotIn("Wednesday 09-30", self.flat[stem], stem)

    def test_the_propositions_return(self):
        """User 09-30: "yes, we must present them"."""
        self.assertIn("Proposition 1:", self.flat["05_proposition_1"])
        self.assertIn("Proposition 2:", self.flat["09_proposition_2"])
        self.assertIn("Proposition 3, open", self.flat["13_proposition_3"])

    def test_every_number_on_a_new_slide_is_in_its_sources(self):
        for stem in f.NEW:
            sources = " ".join(_source_text(r) for r in f.SOURCES[stem])
            header = f"Friday 10-09 meeting · slide {int(stem[:2])} of {f.DECK_SLIDES}"
            for text in _texts(self.path[stem]):
                text = re.sub(r"\s+", " ", text).replace(header, "")          # the header is drawn with double spaces
                for tok in re.findall(r"-?\d[\d,]*(?:\.\d+)?x?", text):
                    if tok in AXIS_TICKS:
                        continue
                    bare = tok.rstrip("x").replace(",", "").lstrip("-")
                    self.assertTrue(bare in sources, f"{stem}: {tok!r} in {text!r} is in none of {f.SOURCES[stem]}")

    def test_the_registered_values_are_the_notes_values(self):
        roof = _source_text(f.ROOF)
        for key, v in f.FLOOR.items():
            self.assertIn(f"{v:.1f}", roof, key)
        for key, (a, b) in f.SSD_LOAD.items():
            self.assertIn(f"{a}-{b}", roof, key)
        t130 = _source_text(f.T130)
        for name, sessions in f.BATCH.items():
            if "A100" not in name:
                for a, b in sessions:
                    self.assertIn(f"{a} -> {b}", t130, name)
        t125 = _source_text(f.T125)
        self.assertIn("| 115 |", t125); self.assertIn("| 142 |", t125); self.assertIn("| 113 |", t125)
        t131 = _source_text(f.T131)
        self.assertIn("-498 / -799 / -589 / -587 (mean -618)", t131)
        self.assertIn("-3787 / -3634 / -4190 /", t131); self.assertIn("-3809 (mean -3855)", t131)
        self.assertEqual(f.RULE_MINUS_K["anchor"][:4], (-498, -799, -589, -587))
        t133 = _source_text(f.T133)
        self.assertIn("| anchor | −498 | −799 | −589 | −587 | −629 | **−620** |", t133)          # five sessions (10-05)
        self.assertIn("| deep waiting | −3787 | −3634 | −4190 | −3809 | −4110 | **−3906** |", t133)
        self.assertEqual(round(sum(f.RULE_MINUS_K["anchor"]) / 5), f.RULE_MEAN["anchor"])
        self.assertEqual(round(sum(f.RULE_MINUS_K["deep"]) / 5), f.RULE_MEAN["deep"])

    def test_the_coin_slides_values_are_the_notes_values(self):
        t136, t137 = _source_text(f.T136), _source_text(f.T137)
        for rows, src in ((f.LLAMA, t136), (f.QWEN, t137)):
            for n, vals in rows:
                for v in vals:
                    self.assertIn(str(abs(v)), src, (n, v))

    def test_the_coin_slide_says_where_qwens_loads_came_from(self):
        """10-05 (the user's go), corrected the same evening: in T137 the device served 0.00 of the SSD bytes the coin loaded on the
        short-hit arms and 0.20-0.27 on the long ones -- the page cache served MOST of Qwen's loads, not all (the first wording said
        "the drive read 0.0 GB" for every arm); that the SSD tier wins on the device is T96's result (the cache bounded)."""
        flat = self.flat["08_a_coin_per_hit"]
        self.assertIn("mostly loads from memory:", flat); self.assertIn("the device served 0-27 %", flat)
        self.assertNotIn("the drive read 0.0 GB", flat); self.assertNotIn("every load came from memory", flat)
        self.assertIn("the page cache served most of these loads", flat)
        self.assertIn("with the cache bounded the SSD tier still wins by 2,340 ms".replace("wins by", "wins, by"), flat)
        anatomy = _source_text(f.ANATOMY)
        self.assertIn("-2340 +/- 56", _source_text(f.T96)); self.assertIn("CORRECTED 2026-10-05", anatomy)
        for share in ("0.00 (0.0 of 4.5 GB)", "0.20 (14.9 of 75.2 GB)", "0.27 (25.6 of 94.9 GB)", "0.81 (484.2 of 595.9 GB)"):
            self.assertIn(share, anatomy)
        self.assertNotIn("no load touched the drive", anatomy); self.assertNotIn("three fifths", anatomy.split("## The table")[1])
        self.assertIn(f.T96, f.SOURCES["08_a_coin_per_hit"]); self.assertIn(f.ANATOMY, f.SOURCES["08_a_coin_per_hit"])

    def test_the_three_workloads_values_are_the_notes_values_and_their_means(self):
        for (name, _sub, anchor, deep, m_a, m_d), rel in zip(f.RULE_K, (f.T133, f.T139, f.T97)):
            src = _source_text(rel)
            for v in anchor + deep + (m_a, m_d):
                self.assertIn(str(abs(v)), src, (name, v))
            if len(anchor) > 1:
                self.assertAlmostEqual(sum(anchor) / len(anchor), m_a, delta=1.0, msg=name)
                self.assertAlmostEqual(sum(deep) / len(deep), m_d, delta=1.0, msg=name)

    def test_the_trace_row_shows_every_session_and_claims_no_win_under_deep_waiting(self):
        """10-05 (the user's go): T97's sessions p3 and p4 banked 6 of 6. Rule - K=4096 under deep waiting: -822, -1,505, +510 --
        no stable sign; the registration's bar is not passed. The slide shows all three pairs per load and says so."""
        name, sub, anchor, deep, m_a, m_d = f.RULE_K[2]
        self.assertEqual((anchor, deep, m_a, m_d), ((165, 107, 104), (-822, -1505, 510), 125, -606))
        self.assertIn("3 pairs per load", sub)
        flat = self.flat["11_the_rule_on_three_workloads"]
        self.assertIn("no stable sign on the", flat); self.assertIn("(-822 -1505 +510)".replace(" ", ", ").replace("1505", "1,505"), flat)
        self.assertNotIn("ahead under deep waiting only in the", flat); self.assertNotIn("the drive is busy", flat)
        self.assertIn("ties LMCache's fixed threshold on mixed, shorter hits", flat)
        self.assertIn("The registration's bar is not passed", _source_text(f.T97).replace("**", "")[:4000])
        self.assertIn("under deep waiting the trace has no stable sign", self.flat["15_limits_and_next"])

    def test_the_externality_slide_shows_the_notes_values_and_does_not_overclaim(self):
        src = _source_text(f.RUNG2)
        for name, llama, qwen in f.EXT:
            for v in llama + qwen:
                self.assertIn(str(abs(v)), src, (name, v))
        flat = self.flat["14_what_one_load_costs_the_others"]
        self.assertIn("exploratory", flat)
        self.assertIn("not yet resolved under deep waiting", flat, "Llama's deep-waiting intervals include zero: the slide says so")
        self.assertTrue(all(lo < 0 < hi for n, (_, lo, hi), _q in f.EXT if n.startswith("deep")))

    def test_the_trace_shares_are_the_registration_notes(self):
        src = _source_text(f.T97REG)
        for name, sub, hot, sess, over, sess_txt in f.TRACES:
            self.assertIn(f"{hot} % of hits", src, name)
            self.assertIn(f"| {over} % |", src, name)
        self.assertIn("18 % of requests", src); self.assertIn("5–6 % of requests", src)
        self.assertIn("5-6 %", self.flat["12_where_production_reuse_lives"])

    def test_the_colours_are_the_validated_ones(self):
        self.assertEqual((f.ANCHOR_C, f.DEEP_C), ("#86b6ef", "#256abf"))
        self.assertEqual((f.LLAMA_C, f.QWEN_C, f.A100_C), ("#2a78d6", "#eb6834", "#1baf7a"))

    def test_proposition_three_is_claimed_as_a_first_measurement_only(self):
        text = self.flat["15_limits_and_next"]
        self.assertIn("Propositions 1 and 2 have direct evidence", text)
        self.assertIn("proposition 3 has its first measurement", text)
        self.assertNotIn("three propositions each have evidence", text)
        self.assertIn("exploratory", text)

    def test_the_forbidden_words_are_absent_from_the_new_slides(self):
        for stem in f.NEW:
            low = self.flat[stem].lower()
            self.assertNotIn("scheduling", low, stem)
            self.assertNotIn("backlog", low, stem)
            self.assertIsNone(re.search(r"\bqueues?\b", low.replace("waiting queue", "").replace("running queue", "")), stem)

    def test_renderer_constraints(self):
        for stem, p in self.path.items():
            with open(p) as fh:
                body = fh.read()
            for banned in ("opacity=", "stroke-dasharray", "<tspan", "marker-end"):
                self.assertNotIn(banned, body, f"{stem}: {banned}")
            for rect in re.findall(r"<rect [^>]*>", body):
                self.assertNotIn('fill="none"', rect, stem)

    @unittest.skipUnless(os.path.isdir(f.DECK), "slides/ is gitignored; the folder exists only where it was rendered")
    def test_the_meeting_folder_is_self_contained(self):
        for name, _ in f.FIGURES:
            stem = name[:-4]
            for sub, ext in (("svg", ".svg"), ("png", ".png"), ("pptx", ".pptx")):
                self.assertTrue(os.path.exists(os.path.join(f.DECK, sub, stem + ext)), f"{sub}/{stem}{ext}")
        self.assertTrue(os.access(os.path.join(f.DECK, "render.sh"), os.X_OK))
        self.assertTrue(os.path.exists(os.path.join(f.DECK, "deck.pptx")))
        with open(os.path.join(f.DECK, "README.md")) as fh:
            readme = fh.read()
        for name, _ in f.FIGURES:
            self.assertIn(name[:-4], readme, name)
        with open(os.path.join(f.DECK, "render.sh")) as fh:
            self.assertIn("fig_1009", fh.read())


if __name__ == "__main__":
    unittest.main()
