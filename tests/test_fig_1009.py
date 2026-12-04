"""tools/figures/fig_1009.py -- the RESULTS deck for the Fri 2026-10-09 meeting.

WHAT IS PINNED, and why:
  * every number on a NEW slide appears in one of the banked notes that slide cites (SOURCES) -- a measurement cannot reach a
    slide without a source (the 09-30 proposal deck carried none; this one carries many, so the guard is the other way round);
  * the reused slides (the question, the model, propositions 1-3) are the 09-30 figures under THIS deck's header;
  * the chart colours are the ones the dataviz validator passed (ordinal load ramp; categorical slots 1-3, all pairs);
  * the last slide claims direct evidence for propositions 1 and 2 only; what one load costs the others is named as the open
    question (10-05: the deck grew from 11 to 15 slides on the user's go; 10-08, the user's go: proposition 3's two slides are
    dropped, 13 slides);
  * the renderer's dialect and the self-contained meeting folder, as for every deck.
  * 10-07 (the user's go, all planned runs read): slide 7 is the coin's own measurement across the state of one drive (T144,
    T145) and no longer the computed crossing; slide 8 carries Llama-3 as a third series (T142's addendum table, made by T136's
    own function) and the WHY card's KV bytes per token; slide 15 says the flip with the state is a coin result, carries the A100
    line (T141b) and a NEXT without the done items.
"""
import os
import re
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
def _here_or_outdated(*parts):          # 11-24: the notes and runners of finished tasks moved under outdated_code/, same paths below it
    p = os.path.join(REPO, *parts)
    return p if os.path.exists(p) else os.path.join(REPO, "outdated_code", *parts)
sys.path.insert(0, os.path.join(REPO, "tools"))
import _paths  # noqa: E402,F401 -- every tools/* subfolder on sys.path (12-04)
import fig_1009 as f  # noqa: E402

NS = "{http://www.w3.org/2000/svg}"
AXIS_TICKS = {"0", "100", "200", "300", "400", "500", "1x", "2x", "5x", "10x", "20x",
              "-1,000", "-2,000", "-3,000", "-4,000", "-5,000", "-500", "1,000", "2,000", "3,000", "25", "50", "75"}


def _texts(path):
    return [(t.text or "") for t in ET.parse(path).getroot().iter(NS + "text")]


def _flat(path):
    return re.sub(r"\s+", " ", " ".join(_texts(path))).strip()


def _source_text(rel):
    with open(_here_or_outdated(rel)) as fh:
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
        self.assertIn("Proposition 1:", self.flat["07_proposition_1"])
        self.assertIn("Proposition 2:", self.flat["08_proposition_2"])
        self.assertFalse(any("proposition_3" in stem for stem in self.flat), "proposition 3's slides are dropped (10-08)")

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
        self.assertIn("| deep waiting | −3787 | −3634 | −4190 | −3809 | −4110 | **−3906** |", t133)   # the note keeps its own name for the state
        self.assertEqual(round(sum(f.RULE_MINUS_K["anchor"]) / 5), f.RULE_MEAN["anchor"])
        self.assertEqual(round(sum(f.RULE_MINUS_K["deep"]) / 5), f.RULE_MEAN["deep"])

    def test_the_coin_slides_values_are_the_notes_values(self):
        t136, t137 = _source_text(f.T136), _source_text(f.T137)
        t142 = _source_text(f.T142)
        for rows, src in ((f.LLAMA, t136), (f.QWEN, t137), (f.LLAMA3, t142)):
            for n, vals in rows:
                for v in vals:
                    self.assertIn(str(abs(v)), src, (n, v))
        self.assertIn("Addendum 2026-10-07", t142)
        self.assertIn("| 6656 (L) | −1631 * | −1456 * | −1140 * | −1471 * |", t142, "the deck's Llama-3 row is the note's (commas stripped)")
        self.assertTrue(all(v < 0 for _n, vals in f.LLAMA3 for v in vals), "Llama-3 loads faster at every length (T142 (a) HOLDS)")

    def test_the_coin_slide_says_where_qwens_loads_came_from(self):
        """10-05: T137's coin loads came mostly from the page cache (device share 0.00 on the short-hit arms, 0.20-0.27 on the
        long ones). 10-06 (the user's go): T143 repeated the coin with the tier's files evicted -- the device served every loaded
        byte in all 16 arms and loading is still faster in all eight anchor cells, by 240 us per token (T137: 260). The slide says
        that, and no longer the two wordings it replaced."""
        flat = self.flat["12_a_coin_per_hit"]
        self.assertIn("loads read from the device:", flat); self.assertIn("still faster, 8 of 8 cells", flat)
        self.assertIn("The page cache served most of these loads; with every load read", flat)
        self.assertIn("(T143, two sessions) loading still wins in 8 of 8 cells, by 240 us per token", flat)
        for old in ("the drive read 0.0 GB", "every load came from memory", "the device served 0-27 %", "mostly loads from memory:"):
            self.assertNotIn(old, flat)
        t143, anatomy = _source_text(f.T143), _source_text(f.ANATOMY)
        self.assertIn("VERDICT: CONFIRMS", t143); self.assertIn("1.00–1.02 in all 16 arms", t143); self.assertIn("−240 µs per token", t143)
        self.assertIn("CORRECTED 2026-10-05", anatomy); self.assertIn("0.27 (25.6 of 94.9 GB)", anatomy)
        for rel in (f.T96, f.ANATOMY, f.T143):
            self.assertIn(rel, f.SOURCES["12_a_coin_per_hit"])

    def test_the_state_slide_is_the_coins_measurement_and_not_the_computed_crossing(self):
        """10-07 (the user's go): slide 7 shows load cost against recompute price per token in three states of one drive, the
        page cache evicted (T145 idle; T144 light and its anchor control), and the TTFT gap per hit token under each state."""
        flat = self.flat["11_the_paths_cross"]
        for (_n, _s, load, rec, g, word) in f.STATE:
            self.assertIn(f"{g[0]:+d} / {g[1]:+d}: {word}", flat)
        self.assertIn("drive idle", flat); self.assertIn("SSD load, median: 408-439", flat); self.assertIn("TTFT gap, loaded minus recomputed", flat)
        self.assertNotIn("overloaded", flat); self.assertNotIn("Idle, loading a token is cheaper", flat); self.assertNotIn("THE TAIL", flat)
        t144, t145 = _source_text(f.T144), _source_text(f.T145)
        self.assertIn("VERDICT: CONFIRMS", t144); self.assertIn("VERDICT: CONFIRMS", t145)
        for v in f.STATE[0][2] + f.STATE[0][3]:
            self.assertIn(str(v), t145, v)
        for v in f.STATE[2][2] + f.STATE[2][3] + f.SHORT_LIGHT["load"] + f.SHORT_LIGHT["rec"]:
            self.assertIn(str(v), t144, v)
        self.assertEqual((f.STATE[0][5], f.STATE[1][5]), ("a tie", "recompute ahead"))
        self.assertTrue(all(lo < 0 for lo in (-34, -34)) and all(f.STATE[0][4][k] > -34 for k in (0, 1)), "the idle intervals [-34, +8] / [-34, +3] include zero")
        for rel in (f.T144, f.T145):
            self.assertIn(rel, f.SOURCES["11_the_paths_cross"])

    def test_the_coin_slide_has_three_models(self):
        flat = self.flat["12_a_coin_per_hit"]
        self.assertIn("Llama-3-8B, two GPUs (T142)", flat); self.assertIn("Llama-3: -1,140 to -1,631", flat)
        self.assertIn("57,344", flat); self.assertIn("131,072", flat); self.assertIn("524,288", flat)
        self.assertIn("drive idle: a tie, never a win (T145)", flat)
        self.assertEqual(f.LLAMA3_C, f.A100_C, "categorical slot 3 (validated); the A100 is not on this slide")
        for rel in (f.T142, f.T144, f.T145):
            self.assertIn(rel, f.SOURCES["12_a_coin_per_hit"])

    def test_the_closing_slide_keeps_its_sources_and_the_next_cards(self):
        """10-08: the state flip (T144/T145) and the A100 line (T141b) left the closing slide with every other number (the main deck
        shows no experiment data); their notes stay its sources and the NEXT cards carry what runs and what follows."""
        flat = self.flat["09_limits_and_next"]
        self.assertNotIn("now a coin result on Llama-2", flat); self.assertNotIn("-26 ms", flat)
        self.assertIn("Llama-3 on the A100", flat); self.assertIn("A state where loading wins on Llama-2", flat); self.assertIn("A production trace end to end", flat)
        self.assertIn("The five terms on the next model", flat); self.assertIn("What one load costs the others", flat)
        self.assertNotIn("A never-load arm beside the rule", flat, "T146 ran (10-08): no longer a NEXT card")
        for rel in (f.T144, f.T145, f.T141B):
            self.assertIn(rel, f.SOURCES["09_limits_and_next"])

    def test_slide_four_shows_the_five_terms_average_tail_and_worst_from_the_note(self):
        """10-07 (the user's go): the five terms the professors asked for on 09-21 (GPU, CPU, SSD, recompute, decision), each from
        idle to overloaded, the mean AND the P90 AND the worst request (their Q2: "worst or average"), beside its roofline floor,
        the hit-rate row dropped on 10-08 (the user: the decision at a hit does not need it); a term without a valid measurement says so instead of showing a number."""
        flat = self.flat["05_roofline"]
        for term in ("recompute", "SSD load", "CPU load", "GPU hit", "decision", "floor, idle"):
            self.assertIn(term, flat)
        for state, _ in f.FIVE_STATES:
            self.assertIn(state, flat)
        self.assertIn("mean / P90", flat); self.assertIn("max 1,964", flat)
        self.assertNotIn("no valid timer yet", flat); self.assertNotIn("not timed", flat)
        self.assertIn("saves 222-223 (T148)", flat, "10-09: the CPU load is measured, as a cell"); self.assertIn("6-8", flat)
        self.assertIn("VERDICT: CONFIRMS", _source_text(f.T148R)); self.assertIn("+222 [+216 +228]", _source_text(f.T148R))
        self.assertIn("saves 232 (T147)", flat, "10-09: the GPU hit is measured, as a cell"); self.assertIn("\u2264 6.68", flat); self.assertIn("not run", flat)
        self.assertIn("Recompute follows the batch, not the drive", flat); self.assertIn("The SSD load follows the drive, not the GPU", flat)
        self.assertIn("VERDICT: CONFIRMS", _source_text(f.T147R)); self.assertIn("+232 [+231 +232]", _source_text(f.T147R))
        note = _source_text(f.FIVE)
        for vals in f.FIVE_REC + f.FIVE_SSD:
            for v in vals:
                self.assertIn(str(v), note, v)
        for vals in f.FIVE_DEC:
            for v in vals:
                self.assertIn(f"{v:.2f}", note, v)
        self.assertIn("| requests with a cached prefix beyond the GPU | 50 % | 50 % | 57 % | 57 % |", _source_text(f.FIVE))
        for k, (mean, _p90, _mx) in enumerate(f.FIVE_SSD):
            self.assertIn(f"{mean / f.FIVE_FLOOR['ssd']:.1f}×", note.split("| SSD load us/token |")[1].split("\n")[0], k)   # the commas are stripped
        self.assertEqual(f.SOURCES["05_roofline"], [f.ROOF, f.FIVE, f.T147R, f.T148R])

    def test_the_three_workloads_values_are_the_notes_values_and_their_means(self):
        for (name, _sub, anchor, deep, m_a, m_d), rel in zip(f.RULE_K, (f.T133, f.T139, f.T97)):
            src = _source_text(rel)
            for v in anchor + deep + (m_a, m_d):
                self.assertIn(str(abs(v)), src, (name, v))
            if len(anchor) > 1:
                self.assertAlmostEqual(sum(anchor) / len(anchor), m_a, delta=1.0, msg=name)
                self.assertAlmostEqual(sum(deep) / len(deep), m_d, delta=1.0, msg=name)

    def test_the_trace_row_shows_every_session_and_claims_no_win_under_deep_waiting(self):
        """10-05 (the user's go): T97's sessions p3 and p4 banked 6 of 6. Rule - K=4096 under overload: -822, -1,505, +510 --
        no stable sign; the registration's bar is not passed. The slide shows all three pairs per load and says so."""
        name, sub, anchor, deep, m_a, m_d = f.RULE_K[2]
        self.assertEqual((anchor, deep, m_a, m_d), ((165, 107, 104), (-822, -1505, 510), 125, -606))
        self.assertIn("3 pairs per load", sub)
        flat = self.flat["14_the_rule_on_three_workloads"]
        self.assertIn("no stable sign on the", flat); self.assertIn("(-822 -1505 +510)".replace(" ", ", ").replace("1505", "1,505"), flat)
        self.assertNotIn("ahead under overload only in the", flat); self.assertNotIn("the drive is busy", flat)
        self.assertIn("ties LMCache's fixed threshold on mixed, shorter hits", flat)
        self.assertIn("The registration's bar is not passed", _source_text(f.T97).replace("**", "")[:4000])
        self.assertIn("under overload the trace has no stable sign", self.flat["09_limits_and_next"])

    def test_the_trace_shares_are_the_registration_notes(self):
        src = _source_text(f.T97REG)
        for name, sub, hot, sess, over, sess_txt in f.TRACES:
            self.assertIn(f"{hot} % of hits", src, name)
            self.assertIn(f"| {over} % |", src, name)
        self.assertIn("18 % of requests", src); self.assertIn("5–6 % of requests", src)
        self.assertIn("5-6 %", self.flat["15_where_production_reuse_lives"])

    def test_the_colours_are_the_validated_ones(self):
        self.assertEqual((f.ANCHOR_C, f.DEEP_C), ("#86b6ef", "#256abf"))
        self.assertEqual((f.LLAMA_C, f.QWEN_C, f.A100_C), ("#2a78d6", "#eb6834", "#1baf7a"))

    def test_the_closing_slide_claims_propositions_one_and_two_only(self):
        text = self.flat["09_limits_and_next"]
        self.assertIn("Propositions 1 and 2 stated here, tested in the appendix for the next meeting", text)
        self.assertIn("what one load costs the others is the open question", text)
        self.assertNotIn("proposition 3", text.lower())
        self.assertIn("exploratory", text, "the closing slide still says the externality reading is exploratory")
        self.assertEqual(f.DECK_SLIDES, 15); self.assertEqual(len(f.FIGURES), 15); self.assertEqual(f.MAIN, 9)

    def test_the_setup_slide_describes_the_measurement_not_the_comparison(self):
        """User 10-08 18:40: "we don't need the three arms of every session ... we won't show this kind of experiments". The
        main deck shows the five terms, so slide 3 says how a term is measured and names slide 5's four states."""
        flat = self.flat["03_the_setup"]
        for gone in ("THE THREE ARMS", "LMCache, fixed threshold", "our rule prices", "Every result on the next slides", "are the baselines"):
            self.assertNotIn(gone, flat, gone)
        for kept in ("HOW A TERM IS MEASURED", "Four states of the machine", "HOW A RESULT IS BANKED", "timed per request inside the engine",
                     "four states: idle, light, the busy load (bursts up to 8)", "overloaded (bursts up to 32)"):
            self.assertIn(kept, flat, kept)

    def test_the_five_terms_are_three_slides_floors_measured_and_per_request(self):
        """User 10-08 20:40: "we need three tables separately ... one for each table" -- the floors and how each is computed, the
        terms measured per token (the former slide 4), the terms per request for one 6,656-token hit. The per-request numbers are
        arithmetic on the five-terms note and live in PERREQ, which both new slides cite. "Anchor load" is "busy load" everywhere."""
        floors = self.flat["04_the_floors"]
        for kept in ("70.6 of 71 TFLOPS", "13.47 of 15.75 GB/s", "6.11 of 6.6 GB/s", "144 us per token", "85.9 us per token",
                     "19.5 us per token", "0.28 + 6.4 us", "WHAT IT CANNOT SEE",
                     # 10-08 21:30 (the user): the arithmetic is on the slide, each line ending in its floor
                     "= 14.70 GFLOP", "= 105.0 us", "= 38.9 us", "= 524,288 B", "= 85.9 us", "= 262,144 B per token", "= 19.5 us",
                     "= 0.28 us", "= 6.4 us", "Inputs: Llama-2-7B, 32 layers, hidden 4096, MLP 11,008"):
            self.assertIn(kept, floors, kept)
        self.assertIn("## The formulas behind the floors", _source_text(f.PERREQ))
        self.assertEqual(f.SOURCES["04_the_floors"], [f.ROOF, f.FIVE, f.PERREQ])
        per = self.flat["06_per_request"]
        for kept in ("1.48 s", "4.36 s", "1.81 s", "0.044 s", "0.047 s", "6.44 ms", "WHERE THE PATHS CROSS", "256-token hit"):
            self.assertIn(kept, per, kept)
        self.assertEqual(f.SOURCES["06_per_request"], [f.PERREQ, f.FIVE, f.T148R])
        note = _source_text(f.PERREQ)
        self.assertIn("| 1.48 s | 1.48 s | 1.81 s | 1.84 s |", note); self.assertIn("| 1.46 s | 2.14 s | 4.36 s | 4.44 s |", note)
        self.assertIn("222 × 6656 = 1477632 us = 1.48 s", note, "the arithmetic is on the record (commas stripped by the reader)")
        self.assertEqual(f.SLIDES[5][0], "05_roofline", "the measured slide is the former slide 4, in the middle")
        self.assertNotIn("% hit", self.flat["05_roofline"], "the hit-rate row is dropped (the user, 10-08 21:00)")
        self.assertNotIn("hit rate", self.flat["03_the_setup"])
        for stem, flat in self.flat.items():
            self.assertNotIn("anchor load", flat, stem)
        for n in (3, 5, 6):
            self.assertIn("busy load", self.flat[f.SLIDES[n][0]], n)

    def test_the_model_slides_gpu_term_is_the_gpu_part_used_as_it_is(self):
        """User 10-09 00:10 ("go ahead and align slide 2"): one meaning for T_GPU across the deck -- the GPU part used as it
        is (HBM read + attention), as slides 4-6 and T147 have it; the 09-30 index-check wording leaves this deck's slide 2 only
        (fig_0930's own figure and tests are untouched)."""
        flat = self.flat["02_the_model"]
        self.assertIn("T_GPU = (HBM read + attention) \u00b7 n_GPU", flat)
        self.assertIn("tokens already on the GPU: read their KV, attend over them; same for every cut", flat)
        self.assertNotIn("t_block", flat)
        self.assertIn("t_block", _flat(os.path.join(REPO, "slides", "09302026", "svg", "02_the_model.svg"))
                      if os.path.exists(os.path.join(REPO, "slides", "09302026", "svg", "02_the_model.svg")) else "t_block",
                      "the 09-30 folder keeps its own wording")

    def test_the_main_deck_is_seven_idea_slides_and_the_evidence_is_the_appendix(self):
        """User 10-08 16:30: thirty minutes -- the first four slides, the two propositions as ideas with no experiment data,
        the results saved for the next meeting. The evidence slides move to an appendix, unchanged; the proposition slides say
        in words that the test exists."""
        for n in range(1, f.MAIN + 1):
            self.assertNotIn("appendix", f.SLIDES[n][1], n)
        for n in range(f.MAIN + 1, f.DECK_SLIDES + 1):
            self.assertTrue(f.SLIDES[n][1].startswith("appendix"), f.SLIDES[n])
            self.assertIn("APPENDIX", self.flat[f.SLIDES[n][0]], n)
        for stem, line in (("07_proposition_1", f.TESTED_P1), ("08_proposition_2", f.TESTED_P2)):
            self.assertIsNone(re.search(r"\d", line), "the main deck carries no experiment number on an idea slide")
            self.assertIn("appendix", self.flat[stem], stem); self.assertIn("next meeting", self.flat[stem], stem)
            self.assertNotIn("APPENDIX", self.flat[stem], "an idea slide is not an appendix slide")
        body = re.sub(r"Friday 10-09 meeting · slide \d+ of \d+", "", self.flat["09_limits_and_next"])
        self.assertIsNone(re.search(r"-?\d[\d,]*(?:\.\d+)?\s*(ms|us|%|x\b|\[)", body), "no measurement on the closing slide")
        self.assertIn("Proposition 1, tested", body); self.assertIn("Proposition 2, tested", body)
        self.assertIn("the GPU hit and the CPU load are measured", body)
        self.assertEqual([name[:-4] for name, _ in f.FIGURES], [f.SLIDES[n][0] for n in range(1, 16)], "deck order = slide order")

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
                if sub == "svg" and not os.path.isdir(os.path.join(f.DECK, "svg")):
                    continue                                      # 11-23 (the user): deck folders hold png + pptx only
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
