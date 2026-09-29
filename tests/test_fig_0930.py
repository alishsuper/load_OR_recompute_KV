"""tools/fig_0930.py -- the figures for the Wed 2026-09-30 meeting (moved from 10-02 on 09-24): the proposal deck, T119.

A figure is numbered by its place in the eight-slide plan of 09-29 (the question = 01, where and when = 02, the model = 03), so a
file name, its header counter and the plan agree (user 09-29: "wait how about slide 2?" and "wait how about slide 1?").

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
  * the question (01) puts THEIR starting point on screen first -- LMCache's fixed token length, drawn as one mark on a length
    axis with no value -- then the two paths, each named by what its time depends on, and asks whether one fixed length is right
    at every state; the takeaway is the outline's section 0 as corrected 09-27 (length is an input, the state the other).
  * the model (03) draws both paths as the stages they spend time in, prints the three equations, and states the four
    assumptions in words, including that the price per token is read only from requests large enough to price (the
    estimator defect found in T131); token length and GPU load are named on the recompute path, the tier's state on the load.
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


def _scrub(text):
    """Remove the only digits a schematic may carry: the meeting date and the slide counter."""
    return re.sub(r"slide \d+ of \d+", "", text.replace("09-30", ""))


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
        with open(cls.path["02_where_and_when.svg"]) as fh:
            cls.body = fh.read()

    # ------------------------------------------------------------------ the dialect
    def test_every_figure_is_well_formed_and_written(self):
        for name, p in self.path.items():
            self.assertTrue(os.path.exists(p), name)
            ET.parse(p)

    def test_renderer_constraints(self):
        for name, p in self.path.items():
            with open(p) as fh:
                body = fh.read()
            for banned in ("opacity=", "stroke-dasharray", "<tspan", "marker-end"):
                self.assertNotIn(banned, body, f"{name}: {banned}")

    def test_figures_are_numbered_in_slide_order(self):
        names = [n for n, _ in f.FIGURES]
        self.assertEqual(names, sorted(names))
        for n in names:
            self.assertRegex(n, r"^\d{2}_[a-z_]+\.svg$")

    def test_a_figure_is_numbered_by_its_place_in_the_plan(self):
        """File prefix, header counter and plan agree: where and when is slide 2, the model slide 3, of eight."""
        self.assertEqual(f.DECK_SLIDES, 8)
        self.assertEqual(f.SLIDES[1][0], "01_the_question")
        self.assertEqual(f.SLIDES[2][0], "02_where_and_when")
        self.assertEqual(f.SLIDES[3][0], "03_the_model")
        for n, (stem, _) in f.SLIDES.items():
            self.assertTrue(stem.startswith(f"{n:02d}_"), stem)
            self.assertIn(f"slide {n} of {f.DECK_SLIDES}", self.flat[stem + ".svg"], stem)

    # ------------------------------------------------------------------ what the figure must and must not say
    def test_no_measured_number_is_on_the_figure(self):
        """The header's date and slide counter are the only digits allowed. A millisecond, a byte or a percent would make
        this a result slide, and every result slide needs a banked source."""
        for name, flat in self.flat.items():
            text = _scrub(flat)
            # the two code LOCATIONS are names, not measurements, and another test requires them ("v1" has a digit)
            for loc in (f.TODAY_WHERE, f.PROPOSED_WHERE, "vllm_v1_adapter.py"):
                text = text.replace(loc, "")
            self.assertIsNone(re.search(r"\d", text), f"{name}: a digit survived on a schematic: " + text[:200])
            for unit in (" ms", "GB/s", "MB/s", "%", "×"):
                self.assertNotIn(unit, flat, f"{name}: {unit}")

    def test_the_forbidden_words_are_absent(self):
        for name, flat in self.flat.items():
            text = flat.lower()
            self.assertNotIn("scheduling", text, name)
            self.assertNotIn("backlog", text, name)
            self.assertIsNone(re.search(r"\bqueues?\b", text), f"{name}: say 'waiting reads', never 'queue'")
            self.assertIn("waiting reads", text, name)

    def test_the_required_sentence_is_printed(self):
        self.assertIn(f.REQUIRED_SENTENCE, self.flat["02_where_and_when.svg"])
        self.assertEqual(f.REQUIRED_SENTENCE, "reads the scheduler's state, reorders nothing")

    def test_both_decision_points_are_named_where_the_code_puts_them(self):
        text = self.flat["02_where_and_when.svg"]
        self.assertIn("LocalDiskBackend.batched_contains", text)
        self.assertIn("min_retrieve_tokens", text)
        self.assertIn("vllm_v1_adapter.py", text)
        self.assertIn("TODAY", text)
        self.assertIn("PROPOSED", text)

    def test_all_five_terms_are_on_the_figure(self):
        text = self.flat["02_where_and_when.svg"]
        for term in ("W", "t_dec", "T_GPU", "T_CPU", "T_SSD", "T_rec"):
            self.assertRegex(text, r"\b%s\b" % re.escape(term), term)

    def test_the_two_lanes_and_the_stage_order_are_drawn(self):
        """WHEN is the horizontal position and WHERE is the lane; the stages must appear in the order a request meets them."""
        text = self.flat["02_where_and_when.svg"]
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
        text = self.flat["02_where_and_when.svg"]
        self.assertEqual(text.count("SCHEDULER"), 2)
        self.assertEqual(text.count("TP WORKER"), 2)
        self.assertEqual(text.count("ANOTHER WORKER"), 2)
        self.assertLess(text.find("TODAY"), text.find("PROPOSED"))

    def test_what_each_decision_can_see_is_on_the_figure(self):
        text = self.flat["02_where_and_when.svg"]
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

    # ------------------------------------------------------------------ 01: the question
    def test_the_question_is_the_title_and_their_starting_point_is_on_screen(self):
        text = self.flat["01_the_question.svg"]
        self.assertIn("When is it faster to recompute a cached prefix than to load it?", text)
        self.assertIn("THE STARTING POINT: TOKEN LENGTH", text)
        self.assertIn("LMCache's setting: below a fixed number of tokens", text)
        self.assertIn("one fixed length", text)
        self.assertIn("A function of the prompt's length alone, set before serving.", text)
        self.assertIn("Is one fixed length right at every state of the engine?", text)

    def test_each_path_is_named_by_what_its_time_depends_on(self):
        text = self.flat["01_the_question.svg"]
        self.assertLess(text.index("Load it"), text.index("Recompute it"))
        self.assertIn("its time: the tier's waiting reads, then the bytes at the tier's rate", text)
        self.assertIn("its time: the prefix's length, priced under the GPU's current batch", text)
        self.assertIn("first token", text)

    def test_the_takeaway_keeps_length_as_an_input_not_the_decision(self):
        """Outline section 0 as corrected 09-27 on the user's reading: the length is an input of the decision, beside the state."""
        self.assertIn("The answer depends on the prefix's length and on the state of the GPU and the tier at the moment of the hit.",
                      self.flat["01_the_question.svg"])

    # ------------------------------------------------------------------ 03: the model
    def test_the_model_prints_its_three_equations(self):
        text = self.flat["03_the_model.svg"]
        for piece in ("T_load(cut) = W_C + bytes_C / R_C + W_S + bytes_S / R_S",
                      "T_rec(cut) = p(B, G) \u00b7 (L \u2212 tokens loaded)",
                      "first token = t_dec + T_load(cut) + T_rec(cut)",
                      "a tie loads less"):
            self.assertIn(piece, text)

    def test_the_prompt_is_split_by_where_its_parts_sit_and_the_cut_is_drawn(self):
        text = self.flat["03_the_model.svg"]
        order = [text.index(x) for x in ("already on the GPU", "cached in CPU memory", "cached on the drive", "not cached")]
        self.assertEqual(order, sorted(order), "the prompt's parts are drawn in prefix order")
        for piece in ("the cut", "LOAD this part", "RECOMPUTE this part", "used as it is"):
            self.assertIn(piece, text)

    def test_the_professors_two_variables_sit_on_the_recompute_path(self):
        text = self.flat["03_the_model.svg"]
        self.assertIn("The recompute path: token length and GPU load", text)
        self.assertIn("The load path: the tier's state", text)
        self.assertIn("costs t_dec", text)
        load = [text.index(x) for x in ("waiting reads on the tier", "move the bytes at the tier's rate", "into GPU memory")]
        self.assertEqual(load, sorted(load), "the load path's stages are drawn in the order they happen")

    def test_the_four_assumptions_are_stated_in_words(self):
        text = self.flat["03_the_model.svg"]
        self.assertIn("WHAT THE MODEL ASSUMES", text)
        for piece in ("from the loads that just finished", "a recent average, not the worst case",
                      "read only from requests large enough to price", "so the two paths add rather than overlap",
                      "once per engine, on the scheduler side"):
            self.assertIn(piece, text)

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
