"""tools/fig_1009.py -- the RESULTS deck for the Fri 2026-10-09 meeting.

WHAT IS PINNED, and why:
  * every number on a NEW slide appears in one of the banked notes that slide cites (SOURCES) -- a measurement cannot reach a
    slide without a source (the 09-30 proposal deck carried none; this one carries many, so the guard is the other way round);
  * the reused slides (the question, the model, propositions 1-3) are the 09-30 figures under THIS deck's header;
  * the chart colours are the ones the dataviz validator passed (ordinal load ramp; categorical slots 1-3, all pairs);
  * slide 11 never claims evidence for proposition 3 -- this deck has none;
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
              "-1,000", "-2,000", "-3,000", "-4,000"}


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
        self.assertIn("Proposition 2:", self.flat["08_proposition_2"])
        self.assertIn("Proposition 3, open", self.flat["10_proposition_3"])

    def test_every_number_on_a_new_slide_is_in_its_sources(self):
        for stem in f.NEW:
            sources = " ".join(_source_text(r) for r in f.SOURCES[stem])
            header = f"Friday 10-09 meeting · slide {int(stem[:2])} of {f.DECK_SLIDES}"
            for text in _texts(self.path[stem]):
                text = text.replace(header, "")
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
        self.assertEqual(round(sum(f.RULE_MINUS_K["anchor"]) / 4), f.RULE_MEAN["anchor"])
        self.assertEqual(round(sum(f.RULE_MINUS_K["deep"]) / 4), f.RULE_MEAN["deep"])

    def test_the_colours_are_the_validated_ones(self):
        self.assertEqual((f.ANCHOR_C, f.DEEP_C), ("#86b6ef", "#256abf"))
        self.assertEqual((f.LLAMA_C, f.QWEN_C, f.A100_C), ("#2a78d6", "#eb6834", "#1baf7a"))

    def test_no_evidence_is_claimed_for_proposition_three(self):
        text = self.flat["11_limits_and_next"]
        self.assertIn("Propositions 1 and 2 have evidence", text)
        self.assertNotIn("three propositions each have evidence", text)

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
