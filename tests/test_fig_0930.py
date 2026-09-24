"""tools/fig_0930.py -- the figures for the Wed 2026-09-30 meeting (moved from 10-02 on 09-24); T116 (where and when) first.

WHAT IS PINNED, and why each rule exists:
  * NO MEASURED NUMBER on the figure (registration T116). The professors asked WHERE and WHEN; a number would turn a schematic
    into a claim that then needs a banked source. The only digits allowed are the meeting date and the slide counter.
  * "waiting reads", never "queue" or "backlog", and the word "scheduling" never used of our rule (user 09-20: the 09-14 pitch
    was matched to FairCache -- a fairness scheduler, the wrong decision -- the moment it was called scheduling).
  * the sentence "reads the scheduler's state, reorders nothing" is ON the figure, because that sentence is what separates our
    decision from a scheduler's.
  * both decision points are named where the code puts them: LocalDiskBackend.batched_contains today, the min_retrieve_tokens
    line in vllm_v1_adapter.py proposed.
  * the DIFFERENCE is drawn, not only said (user 09-23, second look at the first drawing: "not very easy to understand what
    is the difference between what is today and what is proposed"): two panels on one x-grid, each with the same lanes; the
    decision is a diamond, repeated in every worker today and drawn once on the scheduler's lane proposed; what each side
    can SEE is named on the figure; the who / sees / priced strip carries the same three facts in words.
  * the renderer's dialect (no <tspan>, no marker-end, no stroke-dasharray, no opacity), learned 08-27.
  * the meeting folder is self-contained: svg + png + editable pptx per figure, README naming each, render.sh, deck.pptx.
"""
import os
import re
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
import fig_0930 as f  # noqa: E402

NS = "{http://www.w3.org/2000/svg}"
DECK = f.DECK


def _flat(path):
    root = ET.parse(path).getroot()
    return re.sub(r"\s+", " ", " ".join((t.text or "") for t in root.iter(NS + "text"))).strip()


class FigTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.tmp.cleanup)
        f.main(["fig_0930.py", cls.tmp.name])
        cls.path = {n: os.path.join(cls.tmp.name, "svg", n) for n, _ in f.FIGURES}
        cls.flat = {n: _flat(p) for n, p in cls.path.items()}
        with open(cls.path["01_where_and_when.svg"]) as fh:
            cls.body = fh.read()

    # ------------------------------------------------------------------ the dialect
    def test_every_figure_is_well_formed_and_written(self):
        for name, p in self.path.items():
            self.assertTrue(os.path.exists(p), name)
            ET.parse(p)

    def test_renderer_constraints(self):
        for banned in ("opacity=", "stroke-dasharray", "<tspan", "marker-end"):
            self.assertNotIn(banned, self.body, banned)

    def test_figures_are_numbered_in_slide_order(self):
        names = [n for n, _ in f.FIGURES]
        self.assertEqual(names, sorted(names))
        for n in names:
            self.assertRegex(n, r"^\d{2}_[a-z_]+\.svg$")

    # ------------------------------------------------------------------ what the figure must and must not say
    def test_no_measured_number_is_on_the_figure(self):
        """The header's date and slide counter are the only digits allowed. A millisecond, a byte or a percent would make
        this a result slide, and every result slide needs a banked source."""
        text = self.flat["01_where_and_when.svg"]
        text = text.replace("09-30", "").replace(f"slide 1 of {len(f.SLIDES)}", "")
        # the two code LOCATIONS are names, not measurements, and another test requires them to be present ("v1" has a digit)
        for loc in (f.TODAY_WHERE, f.PROPOSED_WHERE, "vllm_v1_adapter.py"):
            text = text.replace(loc, "")
        self.assertIsNone(re.search(r"\d", text), "a digit survived on a figure registered as schematic: " + text[:200])
        for unit in (" ms", "GB/s", "MB/s", "%", "×"):
            self.assertNotIn(unit, self.flat["01_where_and_when.svg"], unit)

    def test_the_forbidden_words_are_absent(self):
        text = self.flat["01_where_and_when.svg"].lower()
        self.assertNotIn("scheduling", text)
        self.assertNotIn("backlog", text)
        self.assertIsNone(re.search(r"\bqueues?\b", text), "say 'waiting reads', never 'queue'")
        self.assertIn("waiting reads", text)

    def test_the_required_sentence_is_printed(self):
        self.assertIn(f.REQUIRED_SENTENCE, self.flat["01_where_and_when.svg"])
        self.assertEqual(f.REQUIRED_SENTENCE, "reads the scheduler's state, reorders nothing")

    def test_both_decision_points_are_named_where_the_code_puts_them(self):
        text = self.flat["01_where_and_when.svg"]
        self.assertIn("LocalDiskBackend.batched_contains", text)
        self.assertIn("min_retrieve_tokens", text)
        self.assertIn("vllm_v1_adapter.py", text)
        self.assertIn("TODAY", text)
        self.assertIn("PROPOSED", text)

    def test_all_five_terms_are_on_the_figure(self):
        text = self.flat["01_where_and_when.svg"]
        for term in ("W", "t_dec", "T_GPU", "T_CPU", "T_SSD", "T_rec"):
            self.assertRegex(text, r"\b%s\b" % re.escape(term), term)

    def test_the_two_lanes_and_the_stage_order_are_drawn(self):
        """WHEN is the horizontal position and WHERE is the lane; the stages must appear in the order a request meets them."""
        text = self.flat["01_where_and_when.svg"]
        self.assertIn("SCHEDULER", text)
        self.assertIn("TP WORKER", text)
        order = ["arrival", "waiting reads", "taken", "GPU prefix match", "lookup", "blocks allocated", "first token"]
        cursor = 0                       # each stage must appear AFTER the previous one, wherever the word also occurs earlier
        for w in order:
            p = text.find(w, cursor)
            self.assertGreaterEqual(p, 0, f"{w!r} does not follow the stage before it in the text stream")
            cursor = p + len(w)


    # ------------------------------------------------------------------ the difference is DRAWN (user 09-23, second look)
    def test_both_sides_are_drawn_on_their_own_lanes_today_first(self):
        """The first drawing put the two markers in ONE column, one lane apart, and the user could not tell the sides
        apart. Each side now has its own panel with the same three lanes and the same columns, TODAY above PROPOSED."""
        text = self.flat["01_where_and_when.svg"]
        self.assertEqual(text.count("SCHEDULER"), 2)
        self.assertEqual(text.count("TP WORKER"), 2)
        self.assertEqual(text.count("ANOTHER WORKER"), 2)
        self.assertLess(text.find("TODAY"), text.find("PROPOSED"))

    def test_what_each_decision_can_see_is_on_the_figure(self):
        text = self.flat["01_where_and_when.svg"]
        self.assertIn("its own drive", text)
        for src in ("the drive's answer", "the free blocks", "the waiting reads"):
            self.assertIn(src, text)
        self.assertIn("with a constant", text)
        self.assertIn("from the GPU's real state", text)
        for row in f.STRIP:
            for cell in row:
                self.assertIn(cell, text)

    def test_the_decision_is_a_diamond_repeated_today_and_drawn_once_proposed(self):
        """Arrowheads are three-point polygons; the decision is the only four-point one. Legend + two today (a worker and
        another worker) + one proposed = four, with the colours that say which side each belongs to."""
        polys = re.findall(r'<polygon points="([^"]+)" fill="([^"]+)"/>', self.body)
        diamonds = [fill for pts, fill in polys if len(pts.split()) == 4]
        self.assertEqual(len(diamonds), 4, diamonds)
        self.assertEqual(diamonds.count(f.RED), 2, "today's decision is repeated in every worker")
        self.assertEqual(diamonds.count(f.GREEN), 1, "the proposed decision is taken once")

    # ------------------------------------------------------------------ the guards are armed
    def test_fit_refuses_a_line_that_does_not_fit_its_column(self):
        from fig_0903 import fit
        from fig_1on1 import Svg
        s = Svg("x")
        with self.assertRaises(ValueError):
            fit(s, 100, 100, "a line that is far too long for the column it was given", 14, right=180)

    # ------------------------------------------------------------------ the folder is self-contained
    @unittest.skipUnless(os.path.isdir(DECK), "slides/ is gitignored; the folder exists only where it was rendered")
    def test_the_meeting_folder_is_self_contained(self):
        for name, _ in f.FIGURES:
            stem = name[:-4]
            for sub, ext in (("svg", ".svg"), ("png", ".png"), ("pptx", ".pptx")):
                self.assertTrue(os.path.exists(os.path.join(DECK, sub, stem + ext)), f"{sub}/{stem}{ext}")
        self.assertTrue(os.access(os.path.join(DECK, "render.sh"), os.X_OK))
        self.assertTrue(os.path.exists(os.path.join(DECK, "deck.pptx")))
        with open(os.path.join(DECK, "README.md")) as fh:
            readme = fh.read()
        for name, _ in f.FIGURES:
            self.assertIn(name[:-4], readme, name)
        with open(os.path.join(DECK, "render.sh")) as fh:
            self.assertIn("fig_0930", fh.read(), "render.sh must name this module, not the one it was copied from")


if __name__ == "__main__":
    unittest.main()
