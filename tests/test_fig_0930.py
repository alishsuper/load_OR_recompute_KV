"""tools/figures/fig_0930.py -- the figures for the Wed 2026-09-30 meeting (moved from 10-02 on 09-24): the proposal deck, T119.

A figure is numbered by its place in the eight-slide deck (the question, the model, proposition 1, proposition 2, where and when,
where it sits, how we will test it, the open problem and the ask -- reordered 09-29: "go ahead, reorder the slides"), so a file name, its header counter and the plan
agree (user 09-29: "wait how about slide 2?", "wait how about slide 1?", "let's work on the remaining slides").

WHAT IS PINNED, and why each rule exists:
  * NO MEASURED NUMBER on the figure (registration T116). The professors asked WHERE and WHEN; a number would turn a schematic
    into a claim that then needs a banked source. The only digits allowed are the meeting date and the slide counter.
  * "waiting reads", never "queue" or "backlog", and the word "scheduling" never used of our rule (user 09-20: the 09-14 pitch
    was matched to FairCache -- a fairness scheduler, the wrong decision -- the moment it was called scheduling).
  * the sentence "reads the scheduler's state, reorders nothing" is ON the figure, because that sentence is what separates our
    decision from a scheduler's.
  * where and when (02) defines every block in one short line (user 09-29) and draws the decision's two inputs where the code
    gets them (the batch; the tier's state, with the workers' answer); it shows the PROPOSED design only (user 09-29: "slide 2 contains too much information ... just focus on
    the proposed architecture"; the today-vs-proposed panels of 09-23 were removed): one decision, a diamond on the scheduler's
    lane right after the lookup, its three inputs drawn as arrows and named in three cards, a components inset (the
    architecture view other papers use; the code location was removed 09-29), and the scheduler and the GPU workers defined (user 09-29:
    "can you also clearly define scheduler in the slide 2?").
  * the renderer's dialect (no <tspan>, no marker-end, no stroke-dasharray, no opacity), learned 08-27.
  * the question (01) puts THEIR starting point on screen first -- LMCache's fixed token length, drawn as one mark on a length
    axis with no value -- then the two paths, each named by what its time depends on, and asks whether one fixed length is right
    at every state; the takeaway is the outline's section 0 as corrected 09-27 (length is an input, the state the other).
  * the decision (03) adds the five terms for one cut, states the choice on its own line, draws the three sums as stacked bars
    (schematic widths), and argues why three candidates are enough (user 09-29: "go ahead, add the decision slide").
  * the model (02) draws both paths as the stages they spend time in, prints the three equations, and states the four
    assumptions in words, including that the price per token is read only from requests large enough to price (the
    estimator defect found in T131); token length and GPU load are named on the recompute path, the tier's state on the load.
  * propositions 1 and 2 (04, 05) are derived ON the slide from the model of 03 and drawn as schematic plots with no value on
    either axis; the faster-GPU curve of 05 is labelled a prediction, and 07 tests it.
  * where it sits (06) states each system by what its decision is a function of -- cells taken from the reference notes -- credits
    Mooncake with the structure, and never says "first"; FairCache and BatchLLM sit upstream, in one box.
  * how we will test it (07) gives every proposition a confirm AND a refute cell: a plan, no results.
  * proposition 3 (09), revised 09-29 with the ask removed: a worked timeline (A gains a little, B, C, D each lose a lot), today's
    rule beside the engine's (a delay on BOTH paths), and why the engine's rule is open.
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
import _paths  # noqa: E402,F401 -- every tools/* subfolder on sys.path (12-04)
import fig_0930 as f  # noqa: E402

NS = "{http://www.w3.org/2000/svg}"
DECK = f.DECK


def _scrub(text):
    """Remove the only digits a schematic may carry: the meeting date, the slide counter, a proposition's name and the A100's."""
    text = re.sub(r"slide \d+ of \d+", "", text.replace("09-30", ""))
    text = re.sub(r"(?i)proposition \d", "", text)
    return text.replace("A100", "")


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
        with open(cls.path["03_where_and_when.svg"]) as fh:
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
            # svg2pptx parses every fill as a colour: an unfilled outline broke the deck build on 09-29
            for rect in re.findall(r"<rect [^>]*>", body):
                self.assertNotIn('fill="none"', rect, f"{name}: an unfilled rect")

    def test_figures_are_numbered_in_slide_order(self):
        names = [n for n, _ in f.FIGURES]
        self.assertEqual(names, sorted(names))
        for n in names:
            self.assertRegex(n, r"^\d{2}_[a-z_]+\.svg$")

    def test_a_figure_is_numbered_by_its_place_in_the_plan(self):
        """File prefix, header counter and plan agree, in the order of 09-29."""
        self.assertEqual(f.DECK_SLIDES, 9)
        self.assertEqual(sorted(f.SLIDES), list(range(1, f.DECK_SLIDES + 1)), "every slide of the plan is drawn")
        self.assertEqual(f.SLIDES[1][0], "01_the_question")
        # the order of 09-29 (user: "go ahead, reorder the slides"): the model and the propositions before where and when
        self.assertEqual([f.SLIDES[n][0] for n in sorted(f.SLIDES)],
                         ["01_the_question", "02_the_model", "03_where_and_when", "04_the_decision",
                          "05_break_even_moves", "06_deciding_has_a_price", "07_where_it_sits", "08_how_we_test_it",
                          "09_the_engines_optimum"])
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
            for loc in (f.PROPOSED_WHERE, "vllm_v1_adapter.py"):
                text = text.replace(loc, "")
            self.assertIsNone(re.search(r"\d", text), f"{name}: a digit survived on a schematic: " + text[:200])
            for unit in (" ms", "GB/s", "MB/s", "%", "×"):
                self.assertNotIn(unit, flat, f"{name}: {unit}")

    def test_the_tier_is_called_the_ssd_on_every_slide(self):
        """User 09-29: "why drive not ssd?" -- the formulas say T_SSD and the professors say SSD; "drive" never appears."""
        for name, flat in self.flat.items():
            self.assertIsNone(re.search(r"\bdrive\b", flat), name)

    def test_slide_three_shows_the_recompute(self):
        """User 09-29: "we don't show any recompute in slide 3 only load" -- the cut splits the work: load before it,
        recompute after it."""
        text = self.flat["03_where_and_when.svg"]
        for piece in ("load the chosen part", "recompute + prefill", "the cut",
                      "copies the cut's tokens from CPU memory or the SSD", "computes KV for every token after the cut"):
            self.assertIn(piece, text)

    def test_workers_are_called_gpu_workers_on_every_slide(self):
        """User 09-29: "rename TP workers to GPU workers" -- "TP" needs explaining; the slides never say it."""
        for name, flat in self.flat.items():
            self.assertIsNone(re.search(r"\bTP\b", flat), name)

    def test_the_forbidden_words_are_absent(self):
        for name, flat in self.flat.items():
            text = flat.lower()
            self.assertNotIn("scheduling", text, name)
            self.assertNotIn("backlog", text, name)
            # "queue" only in vLLM's own two names, as the professors' board uses them (user 09-29); the tier has waiting reads
            bare = text.replace("waiting queue", "").replace("running queue", "")
            self.assertIsNone(re.search(r"\bqueues?\b", bare), f"{name}: say 'waiting reads', never 'queue'")
            self.assertIn("waiting reads", text, name)

    def test_the_required_sentence_is_printed(self):
        self.assertIn(f.REQUIRED_SENTENCE, self.flat["03_where_and_when.svg"])
        self.assertEqual(f.REQUIRED_SENTENCE, "reads the scheduler's state, reorders nothing")

    def test_the_two_lanes_and_the_stage_order_are_drawn(self):
        """WHEN is the horizontal position and WHERE is the lane; the stages must appear in the order a request meets them."""
        text = self.flat["03_where_and_when.svg"]
        self.assertIn("SCHEDULER", text)
        self.assertIn("GPU WORKERS", text)
        order = ["arrival", "waiting queue", "next in line", "GPU prefix match", "lookup", "joins the running queue", "first token"]
        cursor = 0                       # each stage must appear AFTER the previous one, wherever the word also occurs earlier
        for w in order:
            p = text.find(w, cursor)
            self.assertGreaterEqual(p, 0, f"{w!r} does not follow the stage before it in the text stream")
            cursor = p + len(w)


    # ------------------------------------------------------------------ 02: the proposed design only
    def test_only_the_proposed_design_is_drawn(self):
        text = self.flat["03_where_and_when.svg"]
        for gone in ("TODAY", "PROPOSED", "LocalDiskBackend", "ANOTHER WORKER"):
            self.assertNotIn(gone, text, "slide 2 no longer compares with today (user 09-29)")
        # the code location was taken off the slide (user 09-29: "where in the code not needed on the slide 2")
        self.assertNotIn("WHERE IN THE CODE", text)
        self.assertNotIn("min_retrieve_tokens", text)
        self.assertIn("THE COMPONENTS", text)
        # user 09-29: "answer it" read as the answer to the user's request; the workers "check the cache"
        self.assertNotIn("answer it", text)
        self.assertIsNone(re.search(r"\banswers?\b", text))
        self.assertIn("check the cache", text)
        for piece in (f.ARCH_SCHED + f.ARCH_WORKER + (f.ARCH_TIERS,)):
            self.assertIn(piece, text)

    def test_the_decision_is_one_diamond_on_the_scheduler_lane(self):
        """Arrowheads are three-point polygons; a diamond has four. The legend's and the decision's: two, both green."""
        polys = re.findall(r'<polygon points="([^"]+)" fill="([^"]+)"/>', self.body)
        diamonds = [fill for pts, fill in polys if len(pts.split()) == 4]
        self.assertEqual(diamonds, [f.GREEN] * 3, diamonds)        # the legend's, the lane's, the components inset's

    def test_its_three_inputs_come_from_where_the_code_gets_them(self):
        """rlkv_sched_rule.py: the price per token from the scheduler's own steps (the batch); the tier's wait and rates measured
        by the workers on finished loads and published with their answer. The scheduler's waiting box is the REQUEST waiting
        for a batch -- it was mislabelled "waiting reads" and drawn as an input until 09-29."""
        text = self.flat["03_where_and_when.svg"]
        # the batch is the running queue, scheduler state feeding the decision -- not an arrow out of "next in line" (09-29)
        for piece in f.RUNNING_QUEUE_BOX:
            self.assertIn(piece, text)
        self.assertNotIn("the batch, which sets the price per token", text)
        self.assertIn("tokens already on the GPU", text)      # the GPU prefix match's arrow (user 09-29: "add the arrow back")
        self.assertIn("the tier's state", text)
        self.assertNotIn("waiting reads", [name for _, _, name, _ in f.SCHED])
        self.assertIn("tier's waiting reads, from the loads that just finished", text)

    def test_every_block_is_defined(self):
        """User 09-29: "i think for slide 2 i need a definition for each block. just shortly"."""
        text = self.flat["03_where_and_when.svg"]
        drawn = [name for _, _, name, _ in f.SCHED] + ["decides", "check the cache", "load the chosen part", "recompute + prefill"]
        defined = [n for n, _ in f.BLOCK_DEFS_SCHED + f.BLOCK_DEFS_WORK if n]
        self.assertEqual(sorted(drawn), sorted(defined))
        for name, what in f.BLOCK_DEFS_SCHED + f.BLOCK_DEFS_WORK:
            self.assertIn(what, text, name)

    def test_the_scheduler_and_the_workers_are_defined(self):
        """User 09-29: "can you also clearly define scheduler in the slide 2?" -- now inside the components inset: the scheduler
        is on the CPU, one per engine, and the decision runs there; a worker drives one GPU; the tiers are shared."""
        text = self.flat["03_where_and_when.svg"]
        self.assertIn("vLLM scheduler: CPU, one per engine", text)
        self.assertIn("each step it picks the batch and gives it GPU memory; the decision runs here", text)
        self.assertIn("engine: one running copy of vLLM, this scheduler plus its GPU workers", text)   # user 09-29
        self.assertIn("GPU worker: one per GPU", text)              # general, not our two-GPU setup (user 09-29)
        self.assertIn("\u2026", text)
        for setup in ("Llama", "Qwen", "A100", "3090", "TP=2", "two GPUs"):
            self.assertNotIn(setup, text, "slide 2 is general, not our experiment")
        self.assertIn("shared by every worker", text)
        polys = re.findall(r'<polygon points="([^"]+)" fill="([^"]+)"/>', self.body)
        self.assertEqual(sum(1 for pts, _ in polys if len(pts.split()) == 4), 3, "legend, the lane's decision, the inset's")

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
        self.assertEqual(f.WORK_TITLE, "Load or Recompute? A Per-Hit Rule from Measured Tier State")
        self.assertIn(f.WORK_TITLE, text)
        self.assertIn("THE STARTING POINT: TOKEN LENGTH", text)
        self.assertIn("LMCache's setting: below a fixed number of tokens", text)
        self.assertIn("one fixed length", text)
        self.assertIn("A function of the cached length alone, set before serving.", text)
        self.assertIn("Is one fixed length right at every state of the engine?", text)

    def test_n_means_the_whole_prompt_and_l_keeps_the_boards_meaning(self):
        """User 09-29: "fix the L definition on slide 1" -- L is the prompt's length, as the model slide defines it."""
        self.assertIn("start of an N-token prompt", self.flat["01_the_question.svg"])
        self.assertNotIn("L tokens, already stored", self.flat["01_the_question.svg"])
        self.assertIn("N: prompt tokens", self.flat["02_the_model.svg"])
        # L keeps the professors' meaning (user 09-29: "rename it to N and keep their L")
        self.assertIn("L: one request's prefill tokens per step (zero: no cap)", self.flat["02_the_model.svg"])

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
    def test_the_model_defines_the_five_terms_and_nothing_else(self):
        """User 09-29: "in this slide we should just five term definitions, ttft can be shown later" -- the sum and the choice
        live on the decision slide."""
        text = self.flat["02_the_model.svg"]
        for piece in ("T_CPU(cut) = W_C + bytes_C(cut) / R_C if cut > zero; zero otherwise",
                      "T_SSD(cut) = W_S + bytes_S(cut) / R_S if cut > n_C; zero otherwise",
                      "T_rec(cut) = p(B, G) \u00b7 (N \u2212 n_GPU \u2212 cut)", "n_GPU: those already on the GPU",
                      " ".join(f.CUT_DEF),
                      "T_GPU = t_block \u00b7 blocks checked", "t_dec = t_lookup + t_price",   # user 09-29: formulas for both
                      "t_block: time to check one block, up to the first miss; same for every cut",
                      "round trip to LMCache's index, plus pricing the three cuts; never zero",
                      "G: total GPU memory allocated for inference", "S: number of tokens per step", "B: batch size", "N: prompt tokens",
                      "wait in line + transfer time", "n_C, n_S:"):
            self.assertIn(piece, text)
        self.assertNotIn("TTFT(cut) =", text)
        self.assertIn("B: batch size, the running queue's length (as on your board)", text)
        self.assertNotIn("c_g", text)                    # renamed t_block (user 09-29)

    # ------------------------------------------------------------------ 03: the decision
    def test_the_decision_adds_the_five_terms_and_states_the_choice(self):
        text = self.flat["04_the_decision.svg"]
        self.assertIn("TTFT(cut) = t_dec + T_GPU + T_CPU(cut) + T_SSD(cut) + T_rec(cut)", text.replace(" decide", "")
                      .replace(" match the GPU part", "").replace(" load from CPU memory", "").replace(" load from the SSD", "")
                      .replace(" recompute the rest", ""))
        for term, what, _ in f.TTFT_TERMS:
            self.assertIn(f"{term} {what}", text)
        self.assertIn("chosen cut = the one of { load nothing, load the CPU part, load all cached } with the smallest TTFT(cut)", text)
        self.assertIn("TTFT: time to the first output token, from when the scheduler takes the request.", text)
        self.assertIn("T_load = T_CPU + T_SSD", text)

    def test_the_decision_draws_three_sums_and_marks_the_smallest(self):
        text = self.flat["04_the_decision.svg"]
        self.assertEqual([n for n, _ in f.DECISION_BARS], ["load nothing", "load the CPU part", "load all cached"])
        widths = [sum(w for _, w in segs) for _, segs in f.DECISION_BARS]
        self.assertEqual(len(set(widths)), 3, "one bar is plainly the smallest")
        self.assertIn("smallest: chosen", text)
        self.assertIn("Nothing is loaded or recomputed until the choice is made.", text)
        self.assertIn(" ".join(f.DECISION_CAPTION), text)          # reworded 09-29

    def test_the_decision_shows_when_deciding_costs_too_much(self):
        """User 09-29: "maybe add some graphical explanation of it without mentioning any proposition?" -- the same t_dec
        loses beside a small gap and pays beside a big one; the picture names no proposition."""
        text = self.flat["04_the_decision.svg"]
        self.assertIn("WHEN THE DECISION ITSELF COSTS TOO MUCH", text)
        for title, rows, verdict, _ in f.DEC_COST_GROUPS:
            self.assertIn(title, text)
            self.assertIn(verdict, text)
            fixed, decide = [sum(w for _, w in segs) for _, segs in rows]
            self.assertNotEqual(fixed < decide, verdict == "the same decision pays")
        self.assertNotIn("roposition", text)

    def test_the_decision_argues_why_three_candidates_are_enough(self):
        text = self.flat["04_the_decision.svg"]
        self.assertIn("WHY THREE CANDIDATES ARE ENOUGH", text)
        for piece in ("the tier's wait is paid", "a straight line in the tokens taken from that",
                      "taking part of a tier is never better than taking all", "the true best cut.",
                      "HOW IT IS COMPUTED", "The arithmetic is part of t_dec.", "the cut that loads fewer tokens wins"):
            self.assertIn(piece, text)

    def test_the_prompt_is_split_by_where_its_parts_sit_and_the_cut_is_drawn(self):
        text = self.flat["02_the_model.svg"]
        order = [text.index(x) for x in ("already on the GPU", "cached in CPU memory", "cached on the SSD", "not cached")]
        self.assertEqual(order, sorted(order), "the prompt's parts are drawn in prefix order")
        self.assertIn("cut: how many cached tokens to load, counted after the GPU part", text)

    def test_each_row_shows_its_cut_value(self):
        """User 09-29: "which case is cut = 0? can you show it?" -- a cut column beside the row names."""
        text = self.flat["02_the_model.svg"]
        self.assertEqual(f.CUT_VALUES, ("zero", "n_C", "n_C + n_S"))
        for (name, _), v in zip(f.CUT_ROWS, f.CUT_VALUES):
            self.assertIn(f"{name} {v}", text)

    def test_all_three_cuts_are_drawn_so_the_cpu_part_can_be_recomputed(self):
        """User 09-29: one example cut read as "cached in CPU memory is always loaded"; each choice is now its own row, and in
        the first the CPU part is recomputed. The GPU part is used as it is in every row."""
        text = self.flat["02_the_model.svg"]
        self.assertIn("load nothing zero used as it is recompute recompute recompute", text)
        self.assertIn("load the CPU part n_C used as it is load recompute recompute", text)
        self.assertIn("load all cached n_C + n_S used as it is load load recompute", text)
        self.assertEqual([r[1][0] for r in f.CUT_ROWS], ["used as it is"] * 3)

    def test_the_professors_two_variables_sit_on_the_recompute_path(self):
        text = self.flat["02_the_model.svg"]
        self.assertIn("The recompute path: token length and GPU load", text)
        self.assertIn("The load path: the tier's state", text)
        self.assertIn("costs t_dec", text)
        load = [text.index(x) for x in ("waiting reads on the tier", "move the bytes at the tier's rate", "into GPU memory")]
        self.assertEqual(load, sorted(load), "the load path's stages are drawn in the order they happen")

    def test_the_four_assumptions_are_stated_in_words(self):
        text = self.flat["02_the_model.svg"]
        self.assertIn("WHAT THE MODEL ASSUMES", text)
        for piece in ("from the loads that just finished", "a recent average, not the worst case",
                      "read only from requests large enough to price", "so the two paths add rather than overlap",
                      "once per engine, on the scheduler side"):
            self.assertIn(piece, text)

    # ------------------------------------------------------------------ 04, 05: the two propositions
    def test_proposition_one_derives_the_break_even_length_on_the_slide(self):
        text = self.flat["05_break_even_moves.svg"]
        self.assertIn("W_S + b \u00b7 n_S / R_S", text)
        self.assertIn("p(B, G) \u00b7 n_S", text)
        self.assertIn("n_S* = W_S / ( p(B, G) \u2212 b / R_S )", text)
        for piece in ("n_S* rises: load fewer hits", "n_S* falls: load more hits", "n_S* rises: recompute more hits",
                      "A fixed token length is this rule with the state frozen."):
            self.assertIn(piece, text)

    def test_the_break_even_is_on_the_cached_length(self):
        """User 09-30: "so N is not cached length?" -- the uncached rest is recomputed either way and cancels, so the threshold is
        on the cached length (n_S), never the prompt's; slide 1's axis says the same of LMCache's setting."""
        p1 = self.flat["05_break_even_moves.svg"]
        self.assertIn("the uncached rest is recomputed", p1)
        self.assertIn("cached length n_S", p1)
        self.assertNotIn("N*", p1.replace("n_S*", ""))
        self.assertIn("cached length", self.flat["01_the_question.svg"])
        self.assertNotIn("prompt length", self.flat["01_the_question.svg"])

    def test_proposition_one_marks_three_break_even_points_and_no_value(self):
        text = self.flat["05_break_even_moves.svg"]
        for name in ("GPU busy", "this state", "tier busy"):
            self.assertIn(name, text)
        self.assertIn("cached length n_S", text)

    def test_proposition_two_states_its_condition_and_labels_the_prediction(self):
        text = self.flat["06_deciding_has_a_price.svg"]
        self.assertIn("E | T_load \u2212 T_rec | > t_dec", text)
        self.assertIn("the gap, a faster GPU (prediction)", text)
        for piece in ("the cheapest rule is right", "deciding pays"):
            self.assertIn(piece, text)

    def test_proposition_two_answers_whether_to_check_at_all(self):
        """The professor to the group, 09-29: "The major decision is whether a checking be done or not. How to make such a
        decision." -- the first level: skip the check when even the best case loses (proposition 1's N* at the best case)."""
        text = self.flat["06_deciding_has_a_price.svg"]
        self.assertIn("Proposition 2: whether to check and decide at all", text)
        self.assertIn("FIRST: WHETHER TO CHECK AT ALL", text)
        self.assertIn(" ".join(f.CHECK_OR_NOT), text)
        # before the lookup the cached length is unknown: the test bounds it by the prompt's N tokens (09-30)
        self.assertIn("even all N tokens", text)

    # ------------------------------------------------------------------ 06: where it sits
    def test_every_system_is_stated_by_what_its_decision_is_a_function_of(self):
        text = self.flat["07_where_it_sits.svg"]
        for row in f.RELATED_ROWS:
            self.assertEqual(len(row), len(f.RELATED_COLS), row[0])
            for cell in row:
                self.assertIn(cell, text, row[0])
        self.assertEqual([r[0] for r in f.RELATED_ROWS][-1], "ours", "ours is the last row, set apart")

    def test_mooncake_is_credited_and_nobody_is_called_first(self):
        text = self.flat["07_where_it_sits.svg"]
        self.assertIn("The structure, the fastest of the path times, is Mooncake's.", text)
        self.assertIsNone(re.search(r"\bfirst\b", text.lower()), "never 'first' on the related-work slide")

    def test_faircache_and_batchllm_sit_upstream(self):
        text = self.flat["07_where_it_sits.svg"]
        self.assertIn("UPSTREAM OF THIS DECISION", text)
        self.assertIn("FairCache chooses which tenant runs next", text)
        self.assertIn("BatchLLM chooses which requests run together", text)
        self.assertIn("neither chooses between loading and recomputing a hit", text)

    # ------------------------------------------------------------------ 07: the plan
    def test_every_proposition_has_an_experiment_a_confirm_and_a_refute(self):
        text = self.flat["08_how_we_test_it.svg"]
        names = [r[0] for r in f.PLAN_ROWS]
        self.assertEqual(names, ["Proposition 1", "Proposition 2", "The price per token", "Proposition 3"])
        for name, sub, exp, yes, no in f.PLAN_ROWS:
            self.assertTrue(exp and yes and no, name)
            for ln in exp + yes + no:
                self.assertIn(ln, text, name)
        self.assertIn("A plan, not results", text)
        self.assertIn("token length and GPU load", text)

    def test_the_faster_gpu_prediction_of_slide_five_is_tested(self):
        self.assertIn("heavier load on the faster GPU", self.flat["08_how_we_test_it.svg"])

    # ------------------------------------------------------------------ 09: proposition 3 (revised 09-29, no ask)
    def test_proposition_three_shows_one_request_gaining_and_three_losing(self):
        """User 09-29: "remove what we ask for and just make this proposition slide clear as possible"."""
        text = self.flat["09_the_engines_optimum.svg"]
        self.assertIn("Proposition 3, open: the fastest path for one request can slow down the others", text)
        for piece in ("if A loads", "if A recomputes", "A's first token", "A gains this", "B, C and D each start this much later",
                      "A's best choice is to recompute. For the engine, loading was better"):
            self.assertIn(piece, text)

    def test_proposition_three_sets_the_two_rules_side_by_side(self):
        text = self.flat["09_the_engines_optimum.svg"]
        for title, lines, formula, _ in f.P3_RULES:
            self.assertIn(title, text)
            self.assertIn(formula.replace("  ", " "), text)
        self.assertIn("D_GPU(cut): the delay a recompute adds", text)
        self.assertIn("D_tier(cut): the delay a load adds", text)

    def test_proposition_three_says_why_it_is_open_and_asks_nothing(self):
        text = self.flat["09_the_engines_optimum.svg"]
        self.assertIn("WHY IT IS OPEN", text)
        for line in f.P3_OPEN:
            self.assertIn(line, text)
        for gone in ("WHAT WE ASK FOR", "A drive beside", "WHERE THIS FITS"):
            self.assertNotIn(gone, text)

    # ------------------------------------------------------------------ the folder is self-contained
    @unittest.skipUnless(os.path.isdir(DECK), "slides/ is gitignored; the folder exists only where it was rendered")
    def test_the_meeting_folder_is_self_contained(self):
        for name, _ in f.FIGURES:
            stem = name[:-4]
            for sub, ext in (("svg", ".svg"), ("png", ".png"), ("pptx", ".pptx")):
                if sub == "svg" and not os.path.isdir(os.path.join(DECK, "svg")):
                    continue                                      # 11-23 (the user): deck folders hold png + pptx only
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
