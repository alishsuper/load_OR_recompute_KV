"""tools/figures/fig_1019.py -- the slides to ADD to the user's deck for the next meeting (target Mon 2026-10-19; user 10-09: "just create
those ones that needs to be added (or updated) to existing one").

WHAT IS PINNED, and why:
  * every number on a slide appears in one of the banked notes that slide cites (SOURCES) -- a measurement cannot reach a slide
    without a source (the rule since the 10-09 deck);
  * the slides are numbered as additions ("slide n of 3 to add"), not as a deck of their own: the user keeps adding to the
    existing deck;
  * the state names are the deck's (idle, light, busy load, overloaded; 10-08: never "deep waiting" on a slide);
  * slide 1 says what Prof. Du asked for (10-09): the wait before admission, read per request, against the hit's own load;
  * slide 2 answers "how to count the searching time": per request, milliseconds, where it is paid;
  * slide 3 is the design of the prefetch during the wait and carries the four cards (when, what moves, the budget, the feedback)
    and the pilot; it claims no result (the pilot is not run at the time of writing).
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
sys.path.append(os.path.join(REPO, "outdated_code", "tools"))   # 12-03: retired tools the tests still import
import fig_1019 as f  # noqa: E402

NS = "{http://www.w3.org/2000/svg}"
NUMBER = re.compile(r"(?<![A-Za-z_])-?\d[\d,]*(?:\.\d+)?")     # not the digits of a task id (T146) or a percentile (P90)
AXIS_TICKS = {"0", "100", "200", "300", "400", "500", "1x", "2x", "5x", "10x", "20x",                 # the reused 10-09 charts' axes
              "-1,000", "-2,000", "-3,000", "-4,000", "-5,000", "-500", "1,000", "2,000", "3,000", "25", "50", "75",
              "10", "10,000"}                                                            # slide 20's log axis (10 to 10,000 MB/s)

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
        f.main(["fig_1019.py", cls.tmp.name])
        cls.path = {n[:-4]: os.path.join(cls.tmp.name, "svg", n) for n, _ in f.FIGURES}
        cls.flat = {k: _flat(p) for k, p in cls.path.items()}
        cls.tmp9 = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.tmp9.cleanup)
        f.F9.main(["fig_1009.py", cls.tmp9.name])                      # the 10-09 deck, for the reused figures' text
        cls.flat9 = {n[:-4]: _flat(os.path.join(cls.tmp9.name, "svg", n)) for n, _ in f.F9.FIGURES}

    def test_every_change_since_saturday_is_highlighted(self):
        """10-25 11:40 (the user): "all the experiments results that completed yesterday and from today, please highlight with different
        color"; 10-28 (the user, the read-through): "if you change anything from Saturday, please highlight yellow (wording or numbers or
        figures)". Every text a slide did not carry at 876efae (data/deck_baseline_1024.json) sits on the band -- all of a new slide's --
        every banded slide carries the legend, a slide with no change carries neither, and the banked rows keep their row bands."""
        self.assertTrue(f.HIGHLIGHT_NEW); self.assertGreater(len(f.SINCE_SAT), 40)
        band = f'fill="{f.NEW_FILL}"'
        rows = {25: 3, 2: 2, 27: 8, 39: 6, 47: 3}                # the banked rows' bands (10-25 to 10-28), at least
        banded, plain = [], []
        for n, stem in ((k, f.SLIDES[k][0]) for k in f.SLIDES):
            svg = open(self.path[stem]).read()
            base = f.SINCE_SAT.get(f._stem(self.path[stem]))
            texts = [m.group(6) for m in map(f._TEXT_PART.match, svg.split("\n")) if m]
            texts = [t for t in texts if t not in (f.NEW_LEGEND, f.GREEN_LEGEND) and not t.startswith(f.MEETING)]
            changed = texts if base is None else [t for t in texts if f._norm(t) not in set(base)]
            if f._stem(self.path[stem]) in f.NO_HIGHLIGHT:                       # 10-30 (the user): slides 5, 6 and 17 carry no band
                self.assertNotIn(band, svg, stem); self.assertNotIn(f.NEW_LEGEND, self.flat[stem], stem); continue
            legend = f.NEW_LEGEND in self.flat[stem]
            if changed or n in rows:
                banded.append(n)
                green = svg.count(f'fill="{f.GREEN_FILL}"') - (f.GREEN_LEGEND in self.flat[stem])   # 10-31 (the user): the day's fills banded green
                self.assertTrue(legend, stem); self.assertGreaterEqual(svg.count(band) - 1 + green, max(len(changed), rows.get(n, 0)), stem)
            else:
                plain.append(n)
                self.assertFalse(legend, stem); self.assertNotIn(band, svg, stem)
        self.assertIn(26, banded); self.assertIn(47, banded); self.assertIn(29, banded)          # slide 17 reworded, slide 19 new, the closing slide
        self.assertEqual(f.NO_HIGHLIGHT, {"decision_1_in_steps", "decision_2_in_steps", "part_2"}); self.assertNotIn(48, banded); self.assertNotIn(49, banded)
        self.assertNotIn(38, banded); self.assertEqual(f._stem(f.SLIDES[38][0] + ".svg"), "part_2")              # 10-30 (the user): "remove the yellow highlight from slide 17"
        self.assertIn(6, plain); self.assertIn(31, plain)                                       # the appendix's untouched slides and slide 11 carry none
        self.assertEqual(set(f.NEW_TASKS) & {r[-1] for r in f.RULE_ROWS}, {"T189", "T190", "T194"})
        self.assertIn("T204", f.NEW_TASKS)                                                      # 10-29 06:32: banked (slide 12's footnote)

    def test_the_band_marks_only_what_saturday_lacked(self):
        """mark_changes on a drawing of its own: a line Saturday carried stays plain, a new one is banded, and on a slide Saturday did not
        have every line is."""
        from fig_1on1 import Svg
        old = f.SINCE_SAT
        try:
            f.SINCE_SAT = {"x_slide": ["Title", "same line"]}
            s = Svg("t"); s.text(40, 50, "Title", 30, weight="bold"); s.text(40, 80, "same line", 12); s.text(40, 100, "a new line", 12)
            self.assertEqual(f.mark_changes(s, "/tmp/07_x_slide.svg"), 1)
            body = "\n".join(s.parts)
            self.assertLess(body.index(f'fill="{f.NEW_FILL}"'), body.index(">a new line<"))        # the band is drawn under the text
            self.assertIn(f.NEW_LEGEND, body)                                                      # and the legend added
            s = Svg("t"); s.text(40, 50, "Another title", 30, weight="bold"); s.text(40, 80, "same line", 12)
            self.assertEqual(f.mark_changes(s, "/tmp/A09_y_slide.svg"), 2)                          # a new slide: every line
        finally:
            f.SINCE_SAT = old
        self.assertEqual(f._stem("/x/17_the_window_measured.svg"), "the_window_measured"); self.assertEqual(f._stem("A01_prefetch.svg"), "prefetch")
        self.assertEqual(f._norm("measured on slide 17; slides 11, 12 and A3; slide 8 to 11"), "measured on slide #; slides #, # and #; slide # to #")
        self.assertEqual(f._norm("slide 12's footnote"), "slide #'s footnote"); self.assertEqual(f._norm("0.61 s on 12 of them"), "0.61 s on 12 of them")
        self.assertAlmostEqual(f._width("count, no adaptive rule (its code gained an empty slot for one on 10-14, a release candidate", 11) / 1.07, 446.4, delta=1)

    def test_the_read_through_no_task_ids_on_the_main_slides_and_no_hide_or_window(self):
        """10-29 (the read-through, after T204 banked -- nothing runs): the main slides carry no task id (10-22, the user; the running
        tasks' exception has lapsed), and no slide says the wait "hides" a load or names a "window" (10-23 / 10-27, the user: "done during
        the wait"); the model's "hidden size" is the one use left."""
        import re as _re
        for n in f.MAIN:
            flat = self.flat[f.SLIDES[n][0]]
            if n == 29:                                                              # the closing queue names its tasks (10-22, the user's exception)
                for r in f.QUEUE_COMING:
                    flat = flat.replace(r[0], "")
            self.assertIsNone(_re.search(r"\bT\d{3}\b", flat), f.SLIDES[n][0])
        for n, (stem, _) in f.SLIDES.items():
            self.assertIsNone(_re.search(r"\b(hide|hides|hid|hiding|window)\b|\bhidden\b(?! size)", self.flat[stem], _re.I), stem)
        self.assertIn(f"(slide {f.POS[47]})", self.flat[f.SLIDES[35][0]].replace("\n", " ") + self.flat[f.SLIDES[38][0]])   # parts 2: the gain slide named
        self.assertIn("loses with it at longer waits", self.flat[f.SLIDES[39][0]])             # 11-01 (the user): the takeaway; the evening: T211's loss at longer waits

    def test_the_gain_follows_the_wait_slide_is_t196s_two_run_means(self):
        """10-26 11:57 (the user: "All three"): T196's slide after the wait used -- Llama-3 at up to 8 (T185), 16 and 32 offered, every cell
        the note's two-run mean, the four registered verdicts CONFIRMS."""
        flat, note = self.flat[f.SLIDES[47][0]], _source_text(f.T196R)
        self.assertEqual(f.POS[47], "21"); self.assertEqual(f.MAIN[-2:], [47, 29])   # 10-29: 19 -> 21 (the two pseudocode slides)
        for load, _sub, w, ship, z, pv, g, o, go, verdict in f.GAIN_ROWS:
            for v in (load, w, z, pv, g, verdict):
                self.assertIn(v, flat, v)
            for v in [x for x in (w, z, pv, g, o, go, ship) if x not in ("--", "n/a")]:                   # 11-01: T211's Llama-2 rows are empty until they bank
                self.assertIn(f"**{v}**", note + _source_text(f.T185R) + _source_text(f.T199R) + _source_text(f.T208R) + _source_text(f.T209R) + _source_text(f.T211R) + _source_text(f.T212R) + _source_text(f.T210R) + _source_text(f.T213R), (load, v))   # 10-31: T208, T209; 11-01: T211; 11-02: T212
        self.assertEqual(f.GAIN_ROWS[2][:9], ("up to 32", "Llama-3-8B", "23.26", "26.26", "25.08", "21.91", "3.16", "22.01", "3.07"))   # 10-27 03:29: T199; 11-01 (the user): the one up-to-32 row
        self.assertEqual(len(f.GAIN_ROWS), 6); self.assertEqual([r[3] for r in f.GAIN_ROWS], ["4.57", "12.09", "26.26", "29.54", "--", "64.50"])   # 11-02: T212's row   # 11-01: LMCache as shipped beside; T211's Llama-2 rows
        self.assertEqual([r[1] for r in f.GAIN_ROWS], ["Llama-3-8B"] * 3 + ["Llama-2-7B", "Llama-2 + room", "Llama-2-7B"]); self.assertIn("two models", flat)   # 11-02: T212
        n199 = _source_text(f.T199R)
        for sv in ("25635 24521 -> **25078** ms", "21877 21952 -> **21915** ms", "21983 22040 -> **22012** ms", "23.79 22.74 -> **23.26** s",
                   "**VERDICT (1 the timing choice takes the gain: w - z < -300 ms in both): CONFIRMS**",
                   "**VERDICT (2 as much as the plain preload given the same room: w - p <= +300 ms in both): CONFIRMS**",
                   "w - z **-3.65** / **-2.48** s; w - p **+0.11** / **+0.09** s"):
            self.assertIn(sv, n199, sv)
        self.assertIn("it took 3.07 of its 3.16 s at up to 32", flat); self.assertIn("a quarter of that room took 1.58 of 2.56 s", flat); self.assertNotIn("T199", flat)
        for sv in ("11742 11237 -> **11490** ms = **11.49** s", "24038 24505 -> **24272** ms = **24.27** s", "-2240 / -2883 -> **-2562** ms = **2.56** s",
                   "-1287 / -1868 -> **-1578** ms = **1.58** s", "**VERDICT: CONFIRMS**", "**73-77 %**", "RLKV_PREFETCH_PIN_FRAC=0.25"):
            self.assertIn(sv, note, sv)
        for tid in ("T185", "T193", "T196"):
            self.assertNotIn(tid, flat, tid)                                               # no task ids on a main slide
        self.assertIn("The gain follows the wait", flat)

    def test_no_result_before_its_slide(self):
        """10-23 (the user): "we talk about the experiments results only after we show them on our slide" -- the preface, slides 1-5 and the
        three part-intro slides state the theory and point at the slides that test it; no measured TTFT, delta, share or verdict appears there."""
        numbers = re.compile(r"\d[\d,.]*\s*(?:s|ms) a request|\b\d{1,3}(?:\.\d+)? %|[+\u2212-]\d[\d,.]* / [+\u2212-]?\d|\d[\d.]*-\d[\d.]* (?:s|ms)\b")
        verdicts = re.compile(r"Measured:|CONFIRMS|REFUTES|INCONCLUSIVE")
        early = list(f.PREFACE) + f.MAIN[len(f.PREFACE):len(f.PREFACE) + 7] + [36, 38]                      # 0a-0c, 1-7 (the pseudocode slides 5, 6 since 10-29), the two part intros
        for n in early:
            flat = self.flat[f.SLIDES[n][0]]
            self.assertIsNone(numbers.search(flat), (n, numbers.search(flat) and numbers.search(flat).group(0)))
            if n != 43:                                                                                     # slide 5 names the three verdicts as the judging rule
                self.assertIsNone(verdicts.search(flat), (n, verdicts.search(flat) and verdicts.search(flat).group(0)))
        for n, bad in ((31, ("ties the better policy on each model", "holds at two loads")),                 # slide 11 before slide 12's result
                       (1, ("78 %", "0.77 s", "484-518", "0.12-0.41", "was optimistic"))):                  # slide 17 before slides 18 / 20 / A1
            for sv in bad:
                self.assertNotIn(sv, self.flat[f.SLIDES[n][0]], (n, sv))

    def test_every_slide_is_drawn_in_order_as_an_addition_to_the_users_deck(self):
        self.assertEqual(sorted(f.SLIDES), [i for i in range(1, 50) if i != 37])          # 10-29: 48, 49, the two decisions as pseudocode          # 10-26: 47, the gain follows the wait (T196)          # 10-23 (the user): 37, the part-2 intro, retired when parts 1 and 2 merged
        self.assertEqual(f.N_MAIN + f.N_APP, len(f.SLIDES))                            # 10-19: main 1-8 and the appendix A1-A23
        self.assertEqual([n for n, _ in f.FIGURES], sorted(n for n, _ in f.FIGURES))
        self.assertEqual([f.ID_OF_STEM[n[:-4]] for n, _ in f.FIGURES], f.ORDER)       # name order is display order (render.sh globs)
        for n, (stem, _) in f.SLIDES.items():
            self.assertTrue(stem.startswith(f"0{f.POS[n]}_" if n in f.PREFACE else f"{int(f.POS[n]):02d}_" if n in f.MAIN else f"A{int(f.POS[n][1:]):02d}_"), stem)  # byte order = display order
            (self.assertNotIn if n in f.MAIN else self.assertIn)(re.sub(r"\s+", " ", f.header_line(n)), self.flat[stem], stem)   # 10-22 (the user): no header on the main slides
            self.assertNotIn("deep waiting", self.flat[stem], stem)
            self.assertNotIn("backlog", self.flat[stem], stem)
            self.assertNotIn("scheduling", self.flat[stem], stem)

    def test_every_source_exists_and_every_number_on_a_slide_is_in_its_sources(self):
        for stem in f.NEW:
            self.assertTrue(f.SOURCES[stem], stem)
            for rel in f.SOURCES[stem]:
                self.assertTrue(os.path.exists(_here_or_outdated(rel)), rel)
            sources = " ".join(_source_text(r) for r in f.SOURCES[stem])
            header = re.sub(r"\s+", " ", f.header_line(f.ID_OF_STEM[stem]))         # the place and the updated date
            for text in _texts(self.path[stem]):
                text = re.sub(r"\s+", " ", text).replace(header, "")          # the header is drawn with double spaces
                for tok in NUMBER.findall(text):
                    if tok in AXIS_TICKS or tok + "x" in AXIS_TICKS and text.strip().endswith("x"):
                        continue
                    bare = tok.replace(",", "").lstrip("-")
                    self.assertTrue(bare in sources, f"{stem}: {tok!r} in {text!r} is in none of {f.SOURCES[stem]}")

    def test_the_waiting_queue_slide_is_the_notes_reading(self):
        """results/notes/waiting_time_reading_2026-10-20.md (its 10-23 addendum): one number per cell, pooled, in ms."""
        flat, note, note3 = self.flat[f.SLIDES[1][0]], _source_text(f.WAIT), _source_text(f.WAIT3)
        self.assertIn("request_queue_time_seconds", note); self.assertIn("request_queue_time_seconds", note3)
        # 10-23 (the user: "mean p90 and max, that's all ... one more separate table ... don't include any range"): two tables,
        # every cell's three numbers on the slide and in the note's addendum; no range anywhere in a cell
        for model, kv, narms in f.WAIT_MODELS:
            self.assertIn(model, flat); self.assertIn(kv, flat); self.assertIn(narms, flat)
            for mean, p90, mx in f.WAIT_MS[model]:
                self.assertIn(mean + " / " + p90, flat, (model, mean)); self.assertIn("max " + mx, flat, (model, mx))
                for v in (mean, p90, mx):
                    self.assertIn(v.replace(",", ""), note3, (model, v)); self.assertNotRegex(v, r"\d-\d")
            for (mean, p90, mx), sh in zip(f.TTFT_MS[model], f.WAIT_SHARE[model]):   # 10-23: the TTFT's mean and the wait's share of it
                self.assertIn(mean, flat, (model, mean)); self.assertIn("the wait is " + sh + " of it", flat, (model, sh))
                for v in (mean, p90, mx, sh):
                    self.assertIn(v.replace(",", ""), note3, (model, v)); self.assertNotRegex(v, r"\d-\d")
        for v in ("73 %", "96 %", "79 %", "97 %", "78 %"):
            self.assertIn(v, note3, v)
        self.assertIn("the upper edge of the highest non-empty bucket", flat)
        self.assertIn("busy load", flat); self.assertIn("overloaded", flat)
        self.assertIn("A load started at arrival", flat)
        self.assertIn("Measure, not guess, at both", flat)
        self.assertIn("Two decision points: at arrival, then at admission", flat)         # 10-21 (the user): "two decision points now, right?"
        for name, _t, _c in f.WAIT_NEXT:                                          # 10-21: the direction, three cards
            self.assertIn(name, flat, name)
        self.assertIn("Two tables in milliseconds per request, one number per cell", flat); self.assertNotIn("484-518", flat)   # 10-23 (the user): two tables, one number per cell; slide 18's numbers wait for slide 18

    def test_the_searching_time_slide_answers_how_it_is_counted(self):
        """Prof. Du, 10-09: "how to count the searching time". The answer: per request, at admission, the lookup round trip
        plus our pricing; milliseconds against seconds; paid inside the wait under load."""
        flat, note, note3 = self.flat[f.SLIDES[2][0]], _source_text(f.SEARCH), _source_text(f.SEARCH3)
        self.assertIn("rtt_us", note); self.assertIn("rtt_us", note3)
        # 10-20 19:45 (the user: "searching time is done only for llama-2.7?"): three model blocks, each value its note's
        for model, gpus, rows in f.SEARCH_BLOCKS:
            self.assertIn(model, flat)
            src = note3                                                             # the 10-20 note carries all three models' rows
            for st_, _sub, lm, _lp, _lx, pm, _pp, _px, both, alone in rows:
                self.assertIn(st_, flat); self.assertIn(lm, flat); self.assertIn(pm, flat); self.assertIn(both, flat)
                for v in (lm, pm, both) + ((alone,) if alone != "--" else ()):
                    self.assertIn(v, src, (model, st_, v))
        self.assertIn("LMCACHE ALONE", flat)
        self.assertEqual([r[-1] for r in f.SEARCH_ROWS], ["0.62-0.69", "1.09-1.24", "1.17-1.18"])
        self.assertEqual([r[-1] for r in f.SEARCH_Q_ROWS], ["0.67", "0.81", "0.79"])   # 10-25: T188 qwen m0
        self.assertEqual([r[-1] for r in f.SEARCH_L3_ROWS], ["0.67", "1.14", "1.17-1.23"])   # 10-25 09:28: T188 llama3 m0
        self.assertIn("What it is", flat); self.assertIn("How big, on every model", flat); self.assertIn("Against the terms", flat); self.assertIn("Where it is paid", flat)
        self.assertIn("milliseconds per request against seconds per hit", flat)
        self.assertIn("proposition 2", flat)

    def test_the_third_choice_slide_is_the_design_with_what_it_gave(self):
        """10-21 (the user): back in the main deck as slide 8 -- the design of the third choice, what it gave on three models, what runs next."""
        flat = self.flat[f.SLIDES[3][0]]
        for card in ("When", "What moves, where", "The budget", "The feedback"):
            self.assertIn(card, flat)
        for step in ("arrival", "waiting queue", "admission", "prefill"):
            self.assertIn(step, flat)
        self.assertIn("into CPU memory", flat); self.assertIn("the GPU holds nothing early", flat)
        self.assertIn("WHAT IT GAVE, MEASURED", flat); self.assertIn(f"THE INPUTS BEHIND SLIDE {f.POS[26]}", flat); self.assertIn("THE THIRD CHOICE", flat)   # 10-23: slide 17's inputs here
        for claim in ("CONFIRMS", "REFUTES", "confirmed", "the pilot shows", "the pilot found"):
            self.assertNotIn(claim, flat)
        for sv in ("the preloads crowd each other", "T181 +0.21 / +0.12 s", "0.77 s a request saved", "appendix A1 of A23"):
            self.assertIn(sv, flat, sv)

    def test_the_roofline_slide_carries_a_value_in_every_measured_cell_and_never_the_word_reported(self):
        """10-09 11:35 (the user): every cell a value; 'reported' is out. 10-10 20:00: T149's two Llama-2 sessions fill every cell of
        the two measured rows (results/notes/t149_result_2026-10-10.md)."""
        flat = self.flat[f.SLIDES[4][0]]
        # 10-13: T149's three INCONCLUSIVE cells (the CPU load busy / overloaded, the GPU hit overloaded) carry T156 / T158's values
        # 10-14: the busy GPU hit, negative on raw TTFT, carries T159's after-the-wait value (results/notes/t159_result_2026-10-14.md)
        # 10-14 (the user): busy and overloaded run the same batch of 4, so the CPU-load and GPU-hit cells are ONE cell across the two
        # loads, mean [95 % interval] over four sessions (no per-request timer, so no P90); a fifth column, B = 8, reads T160 until it banks
        # 10-15 20:00: the CPU-load row is timed per request on the fixed copy (mean / P90; x floor, max) at every column; the
        # GPU hit stays one mean [95 %] cell across busy and overloaded (the user: "keep gpu hit as mean [95%]")
        for sv in ("22.77 / 22.79", "1.2x · max 26.22", "22.75 / 22.80", "22.58 / 22.62", "22.58 / 22.63", "22.63 / 22.72",
                   "1.2x · max 26.47", "\u2264 6.68", "saves 253-254", "saves 232-254",
                   "22 [18, 26], both loads", "saves 251-256, four sessions", "222 / 230", "688 / 1,510", "8.0x · max 2,186", "692 / 1,528", "702 / 1,521", "5.84 / 9.38",
                   "5.85 / 9.00", "QWEN2.5, ONE GPU", "15 [12, 19] busy and overloaded", "batch of 8",
                   "CPU load 5.93 / 6.07, max 9.01,", "overloaded 5.95 / 6.07, max 9.08;", "1.4x its floor of 4.26",
                   "up to 32 offered, B = 8", "up to 8 offered, B = 4", "up to 32 offered, B = 4", "no per-request clock, so no P90",
                   "saves 208-246 us per token against recomputing"):
            self.assertIn(sv, flat, sv)
        # 10-16 21:36: busy, overloaded and B = 8 SSD cells on the fixed copy, the page cache evicted; idle and light stay T149's
        t166 = _source_text(f.T166R)
        for row in ("**688 / 1510 max 2186** (534)", "**692 / 1528 max 2296** (534)", "**702 / 1521 max 2257** (532)"):
            self.assertIn(row, t166, row)
        self.assertEqual(f.SSD_TIMED[2:], ((688, 1510, 2186), (692, 1528, 2296))); self.assertEqual(f.B8_CELLS["ssd"], (702, 1521, 2257))
        # 10-18 03:51: idle and light on our copy too -- the note's pooled values, rounded as the cells are
        t173 = _source_text(f.T173R)
        for row in ("**230.5 / 404.1 max 509.0** (190)", "**332.3 / 510.1 max 662.5** (190)", "idle 231 / 404 2.7x its floor of 85.9 max 509",
                    "light 332 / 510 3.9x max 663"):
            self.assertIn(row, t173, row)
        self.assertEqual(f.SSD_TIMED[:2], ((231, 404, 509), (332, 510, 663)))
        self.assertIn("idle and light on ours;", flat); self.assertNotIn("on LMCache's copy", flat)
        self.assertIn("231 to 332 us per token from idle to light", flat); self.assertIn("from 2.7x its floor with the drive idle", flat)
        # 10-18 06:55: the Qwen2.5 card's SSD line on our copy, long hits at B = 4, both sessions
        for row in ("| busy (up to 8 offered) | 20.9 / 23.2 max 35.1 (282) | 21.0 / 23.7 max 32.9 (279) | **21.0 / 23.4 max 35.1** (561) |",
                    "| overloaded (up to 32 offered) | 21.3 / 25.2 max 36.5 (282) | 21.0 / 23.9 max 31.6 (279) | **21.2 / 24.1 max 36.5** (561) |",
                    "SSD load 21.0 / 23.4 max 35.1 overloaded 21.2 / 24.1 max 36.5; 2.2x its floor of 9.4"):
            self.assertIn(row, t173, row)
        for sv in ("SSD load 21.0 / 23.4, max 35.1,", "overloaded 21.2 / 24.1, max 36.5;", "2.2x its floor of 9.4", f"Qwen2.5's SSD line: long hits, ours; its full table: slide {f.POS[30]}; Llama-3's: slide {f.POS[32]}."):
            self.assertIn(sv, flat, sv)
        self.assertNotIn("SSD load 18 / 21", flat); self.assertNotIn("Qwen2.5's SSD line: LMCache's copy", flat)
        self.assertIn("busy, overloaded and B = 8 on ours", flat); self.assertIn("to 8.0x at the busy load, its P90 to 17.6x", flat)
        self.assertNotIn("0.79-0.82", flat); self.assertNotIn("T166 re-times it", flat)
        t164 = _source_text(f.T164R)
        for row in ("| idle (one in flight 15 s apart) | **22.77 / 22.79 max 26.22** (79) |", "| a batch of 8 (up to 32 offered B = 8) | **22.63 / 22.72 max 26.47** (264) |",
                    "| busy (up to 8 offered B = 4) | **5.93 / 6.07 max 9.01** (322) |", "| overloaded (up to 32 offered B = 4) | **5.95 / 6.07 max 9.08** (324) |"):
            self.assertIn(row, t164, row)
        # 10-14 21:30: T160's Llama-2 CPU part banked -- recompute, the CPU load and the decision fill the batch-of-8 column; the SSD
        # load and the GPU hit read T160 until their parts bank (results/notes/t160_result_2026-10-14.md)
        for sv in ("339 / 351", "2.4x · max 362", "4.77 / 6.14", "max 9.80",
                   "6.4-6.7 requests ran on average (3.5-3.8 at B = 4)", "2.4x at B = 8", "84 [77, 90]", "saves 254-255",
                   "batch of 8: recompute", "309 / 323, 1.6x its floor,",
                   "CPU load 5.94 / 6.07,", "decision 3.36 / 4.67 ms,", "GPU hit 50 [43, 57]"):
            self.assertIn(sv, flat, sv)
        self.assertEqual([k for k, v in f.B8_CELLS.items() if v is None], [], "10-15: T160 banked every part")
        self.assertNotIn("B = 8, running", flat)
        for sv in ("702 / 1,521", "8.2x · max 2,257"):          # 10-16: T166 re-timed T160's B = 8 SSD cell (691 / 1,473) on the fixed copy
            self.assertIn(sv, flat, sv)
        self.assertNotIn("691 / 1,473", flat)
        t160 = _source_text(f.T160R)
        for row in ("| n8 | +230 [+214 +246] us | 278 / 254 | 338 | 108 |", "| o8 | +231 [+215 +246] us | 271 / 261 | 339 | 109 |",
                    "recompute 339 / 351 us per token max 362", "the CPU load 108 [97 119] us per token", "decision 4.77 / 6.14 ms max 9.80",
                    "| n8 | +254 [+245 +263] us | 270 / 230 | 338 | 84 |", "| o8 | +255 [+246 +265] us | 270 / 230 | 339 | 84 |",
                    "the GPU hit 84 [77 90] us per cached token",
                    "| n8 | +261 [+248 +275] us | 339 / 314 | 308 | 47 |", "| o8 | +259 [+246 +273] us | 335 / 318 | 310 | 51 |",
                    "recompute 309 / 323 us per token max 335", "49 [39 58] us per token",
                    "| n8 | +261 [+251 +271] us | 270 / 230 | 308 | 47 |", "| o8 | +257 [+247 +267] us | 270 / 230 | 310 | 53 |",
                    "the GPU hit 50 [43 57] us per cached token",
                    "| n8 | 688 / 1471 max 2117 (n = 294) | 640 / 1346 max 2095 (n = 295) | +49 [-32 +129] |",
                    "the SSD load 691 / 1473 us per token max 2117", "**VERDICT SSD load: REFUTES**"):
            self.assertIn(row, t160, row)
        for old in ("reported", "not run", "T149 (Sun)", "-105 / -7", "-166 / -157", "109-145", "472-582", "-433 / -387", "wide",
                    "INCONCLUSIVE by the registered bar", "-58 / -54", "-58 / -51", "saves 326-330", "Negative:",
                    "6.44 / 10.27", "5.97 / 9.23", "4.11 / 5.98", "4.31 / 6.38", "worst 26.39", "23-31", "10-22", "21-26",
                    "17-18 busy", "12-13 overloaded", "saves 251 (T159)", "21 [13, 30]", "108 [97, 119]", "CPU load 2-4 idle", "22 [17, 27] busy and overloaded", "49 [39, 58]"):
            self.assertNotIn(old, flat.replace("updated 10-22", ""), old)              # the header's date is not an old range
        self.assertEqual(len(f.GPU_CELLS), 2, "idle and light; busy and overloaded are one merged GPU-hit cell")
        self.assertEqual(len(f.CPU_TIMED), 4); self.assertEqual(f.B8_CELLS["cpu"], (22.63, 22.72, 26.47))
        pool = _source_text(f.POOL14)
        for v in ("**21 [13 30]**", "**22 [18 26]**", "**22 [17 27]**", "**15 [12 19]**"):
            self.assertIn(v, pool, v)
        # 10-14: the decision busy / overloaded from T146's rule arms, both loads in the same sessions (the five-terms tool's T146 groups)
        for sv in ("decision 4.22 / 6.30 ms", "overloaded 4.36 / 6.47 ms", "2.82 ms idle and 5.84 ms loaded, worst 26.76",
                   "the rule arms, both loads in the same four sessions"):
            self.assertIn(sv, flat, sv)
        self.assertEqual(f.DEC_CELLS[:2], f.F9.FIVE_DEC[:2], "idle and light are the 10-09 deck's")
        dec = _source_text(f.DEC14)
        for row in ("**5.84 / 9.38 max 25.63** (n = 2258;", "**5.85 / 9.00 max 26.76** (n = 2260;", "**4.22 / 6.30 max 23.50**",
                    "**4.36 / 6.47 max 30.09**", "lm_m1l_s8b4", "lm_c1l_s32b4"):
            self.assertIn(row, dec, row)
        self.assertFalse([m for m, _ in f.CPU_CELLS + f.GPU_CELLS + (f.CPU_MERGED, f.GPU_MERGED) if m.startswith("-")], "10-14: no cell reads negative")
        t159 = _source_text(f.T159R)
        for row in ("| a9 | +251 [+243 +259] us | 270 / 230 | +214 [+146 +283] |", "| b9 | +251 [+244 +259] us | 270 / 230 | +211 [+143 +280] |",
                    "| a9 | +243 [+236 +249] us | 270 / 230 | +207 [+145 +268] |", "| b9 | +242 [+235 +249] us | 270 / 230 | +203 [+141 +265] |",
                    "Llama-2 21 and 21 us per cached token (a9 b9); Qwen2.5 17 and 18."):
            self.assertIn(row, t159, row)
        # 10-13: T156 (the CPU load busy / overloaded) and T158 (the GPU hit overloaded) replace T149's three INCONCLUSIVE cells; 10-14: T159
        self.assertEqual(f.SOURCES[f.SLIDES[4][0]], [f.F9.ROOF, f.F9.FIVE, f.F9.T147R, f.F9.T148R, f.T149R, f.T156R, f.T158R, f.T159R, f.DEC14, f.POOL14, f.T160REG, f.T160R, f.T164R, f.T166R, f.T173R])
        self.assertNotIn("wide", " ".join(m for _, m in f.CPU_CELLS + f.GPU_CELLS), "no cell is left INCONCLUSIVE")
        t149 = _source_text(f.T149R)
        for row in ("| idle | +253 [+253 +253] | +254 [+254 +254] |", "| busy | +134 [-36 +305] | +164 [-2 +330] |", "| 472 / 582 |", "| -387 / -433 |",
                    "| idle | +224 [+224 +224] | +224 [+224 +224] |", "| 99 / 78 |", "| 34 / 34 |", "What stands after both models"):
            self.assertIn(row, t149, row)
        self.assertEqual(f.CPU_CELLS[0][0], "3-5"); self.assertEqual(f.GPU_CELLS[0][0], "\u2264 6.68")

    def test_the_experiment_slides_index_both_propositions_and_reuse_the_10_09_figures_under_this_header(self):
        """10-09 12:30 (the user): the important experiments of propositions 1 and 2 join the additions. Slide 5 indexes them;
        6-10 are the 10-09 appendix figures (data, text and sources unchanged) under this deck's header; 11 is T146."""
        flat = self.flat[f.SLIDES[5][0]]
        for sv in ("PROPOSITION 1", "PROPOSITION 2", "T130, T125", "T144, T145, T136", "T136, T137, T142, T143", "T118, T131, T133", "T133, T139, T97", "T146",
                   f"slide {f.POS[6]}", f"slide {f.POS[7]}", f"slide {f.POS[8]}", f"slide {f.POS[9]}", f"slide {f.POS[10]}",
                   f"slides {f.POS[11]}, {f.POS[25]}", f"slides {f.POS[22]}, {f.POS[27]}", "T146, T167", "T155, T168",
                   f"(T165, T169; slide {f.POS[26]})", "Found:"):        # 10-17 (the user, the deck pass): the correct-copy re-runs indexed
            self.assertIn(sv, flat, sv)
        self.assertEqual(f.REUSED, {6: "10_the_price_follows_the_batch", 7: "11_the_paths_cross", 8: "12_a_coin_per_hit",
                                    9: "13_deciding_pays_where_the_gap_is", 10: "14_the_rule_on_three_workloads"})
        for n, stem9 in f.REUSED.items():
            stem = f.SLIDES[n][0]
            self.assertEqual(f.SOURCES[stem], f.F9.SOURCES[stem9], stem)
            self.assertNotIn("Friday 10-09", self.flat[stem]); self.assertNotIn("APPENDIX", self.flat[stem])
            (self.assertNotIn if n in f.MAIN else self.assertIn)(re.sub(r"\s+", " ", f.header_line(n)), self.flat[stem])
            ours = re.sub(r"(?:10-26|11-02) meeting · (?:slide \d+ of \d+|appendix A\d+ of A\d+) · updated \d\d-\d\d|PROPOSITION \d, [A-Z ]+", "", self.flat[stem])
            theirs = re.sub(r"Friday 10-09 meeting · slide \d+ of \d+|APPENDIX · PROPOSITION \d: [A-Z ]+", "", self.flat9[stem9])
            self.assertEqual(ours.split(), theirs.split(), f"{stem}: the figure is the 10-09 one, header aside")
        self.assertEqual(f.F9.shead.__name__, "shead", "the 10-09 module's header function is restored after each reuse")

    def test_the_never_load_slide_is_the_t146_notes_four_sessions(self):
        flat, note = self.flat[f.SLIDES[11][0]], _source_text(f.T146R)
        for model, load, vals, verdict in f.T146_ROWS:
            self.assertIn(model, flat); self.assertIn(load, flat); self.assertIn(verdict, flat)
            for v in vals:
                self.assertIn(v, flat); self.assertIn(v.replace(",", "").replace("-", "−") if v.startswith("-") else v, note, v)
        self.assertIn("INCONCLUSIVE", flat); self.assertIn("CONFIRMS", flat); self.assertNotIn("anchor", flat)
        self.assertIn("| anchor load | +6 | +28 | +13 | −16 |", note); self.assertIn("| deep waiting | −51 | −253 | **+445** | −342 |", note)
        self.assertIn("| anchor load | −3055 | −3054 | −3085 | −3062 |", note)

    def test_the_model_slide_carries_the_line_as_a_window_and_nothing_measured(self):
        """10-09 16:30 (the user): "add the waiting line as a window to the model slide". The 09-30/10-09 model slide redrawn: both
        paths pay the wait in line; a load started at arrival pays only what sticks out; the third assumption becomes the window
        rule; a fifth says the wait is read live. Still schematic: no measured number."""
        flat = self.flat[f.SLIDES[12][0]]
        for sv in ("in line before admission: W_q", "both paths pay it; it cancels in the choice", "decision 1, at arrival: start the read?",
                   "T_SSD seen(cut) = max(0, T_SSD(cut) \u2212 W_q)", "W_q = 0 at light load", "T_GPU = (HBM read + attention) \u00b7 n_GPU",
                   "W_q: the wait in line before admission", "the tier's state on the load path; a load can run during the wait, measured on slide"):
            self.assertIn(sv, flat, sv)
        for a_ in f.MODEL_ASSUMPTIONS:
            self.assertIn(f._resolve(a_), flat)                                   # 10-21: the third assumption names slide 10
        self.assertEqual(len(f.MODEL_ASSUMPTIONS), 5)
        self.assertNotIn("so the two paths add rather than overlap", flat, "the third assumption is the window rule now")
        self.assertNotIn("Measured since", flat, "10-17 (the user): slide 12 stays pure modelling")
        self.assertNotIn("t_block", flat, "T_GPU is the 10-09 form")
        body = re.sub(r"slide \d+|[Dd]ecision \d", "", flat.replace(re.sub(r"\s+", " ", f.header_line(12)), ""))   # 10-21: slide references and the two decisions' numbers are the only numbers
        self.assertEqual([t for t in (x.rstrip(",") for x in NUMBER.findall(body)) if t not in AXIS_TICKS], [], "a schematic slide: no measured number")
        self.assertIn("an upper bound, since waiting reads share the drive", flat)  # 10-23: the measurement is named, its result is on slide 18

    def test_the_states_hit_and_hops_are_the_per_request_notes(self):
        """The hit's SSD load per state and the CPU-to-GPU hop are the per-request note's numbers (10-08/10-09)."""
        perreq, t148 = _source_text(f.PERREQ), _source_text(f.T148R)
        for v in ("2.14", "4.36", "4.44"):
            self.assertIn(v, perreq, v)
        self.assertIn("6656", perreq)
        self.assertIn("= 0.047 s for the whole hit's CPU load", t148)
        search = _source_text(f.SEARCH)
        for row in f.SEARCH_ROWS:                                             # the table carries the note's own two-decimal values
            for v in row[2:]:
                for end in v.split("-"):
                    self.assertTrue(end == "--" or end in search, (row[0], v))

    def test_the_gpu_hit_slide_carries_both_loads_from_t158_and_t159(self):
        """10-14: slide 23 carries T159's busy sessions beside T158's overloaded ones, every row the notes' values; the GPU-hit cost
        column is the price minus the saving (Llama-2 272 busy / 277 overloaded, Qwen2.5 260)."""
        flat = self.flat[f.SLIDES[23][0]]
        notes = _source_text(f.T158R) + _source_text(f.T159R)
        self.assertEqual(len(f.T158_ROWS), 8)
        self.assertEqual(sorted({r[1] for r in f.T158_ROWS}), ["busy", "overloaded"])
        price = {("Llama-2", "busy"): 272, ("Llama-2", "overloaded"): 277, ("Qwen2.5", "busy"): 260, ("Qwen2.5", "overloaded"): 260}
        for sess, load, g, n, tc, raw in f.T158_ROWS:
            model, tag = sess.split(", ")
            self.assertEqual(load, "busy" if tag[1] == "9" else "overloaded", sess)
            self.assertIn(f"| {tag} | {g.replace(',', '')} us | {n} | {raw.replace(',', '')} |", notes, sess)
            self.assertEqual(int(tc), price[(model, load)] - int(g.split()[0]), sess)
            for v in (sess, g, raw):
                self.assertIn(v, flat, v)
        self.assertIn("CONFIRMS on Llama-2 and Qwen2.5, busy and overloaded, eight sessions", flat)
        self.assertNotIn("A GPU-cache hit stays cheap under overload", flat, "the title names both loads since 10-14")

    @unittest.skipUnless(os.path.exists(os.path.join(REPO, "logs", "serve_lmcache_lm_k1lc_s8b4.log")), "banked logs not on this tree")
    def test_the_merged_cells_are_the_pooled_tools_reading(self):
        """10-14: each merged cell is tools/slide4_pooled_cells.py on the banked arms (T156; T159 busy, T158 overloaded)."""
        import slide4_pooled_cells as PC
        self.assertEqual(PC.cell(PC.cpu_rows("llama"))[0] + ", both loads", f.CPU_MERGED[0])
        self.assertEqual(PC.cell(PC.gpu_rows("llama"))[0] + ", both loads", f.GPU_MERGED[0])
        self.assertEqual(PC.cell(PC.cpu_rows("qwen"))[0], "22 [17, 27]")
        self.assertEqual(PC.cell(PC.gpu_rows("qwen"))[0], "15 [12, 19]")

    @unittest.skipUnless(os.path.exists(os.path.join(REPO, "logs", "serve_lmcache_lm_z1lg_s0b4.log")), "banked logs not on this tree")
    def test_the_one_in_flight_cells_from_t149(self):
        """10-14: idle and light pooled over T149's two sessions; Llama-2's GPU hit reads negative there, so the slide keeps <= 6.68."""
        import slide4_pooled_cells as PC
        self.assertEqual(PC.cell(PC.one_in_flight_rows("qwen", "gpu", "s0b4"))[0], "34 [34, 34]")
        self.assertLess(PC.pooled([(r[4], r[5]) for r in PC.one_in_flight_rows("llama", "gpu", "s0b4")])[0], 0)
        self.assertEqual([r[0] for r in PC.one_in_flight_rows("llama", "gpu", "s1b4")], ["lm_z1lg_s1b4", "lm_z2lg_s1b4"])
        self.assertEqual(PC._n(-0.4), "0")

    def test_the_pooled_interval_is_the_mean_of_four_with_their_errors(self):
        import slide4_pooled_cells as PC
        m, lo, hi = PC.pooled([(10.0, 2.0), (20.0, 2.0), (30.0, 2.0), (40.0, 2.0)])
        self.assertEqual(m, 25.0)
        self.assertAlmostEqual(hi - m, 1.96 * (16.0 ** 0.5) / 4)

    def test_slide_24_is_the_copy_probe_and_the_answer_check(self):
        """10-15 (the user: "New slide + footnote"): T161 step a's copy table and T162's answer table, each row its note's values;
        slide 4's footnote points to it; T163's end-to-end check reads its status until it banks."""
        flat = self.flat[f.SLIDES[24][0]]
        probe, answer = _source_text(f.T161AR), _source_text(f.T162R)
        for lay, gbps, ver in f.T161A_ROWS:
            self.assertIn(lay, flat); self.assertIn(gbps, flat)
            self.assertIn(gbps, probe, gbps)
        for (lay, gbps, ver) in f.T161A_ROWS[:3]:
            self.assertIn(ver.split(":")[0].split(",")[0].strip(), probe.replace(",", ""), ver)      # 10-23: "10 of 10: CORRECT" -- the count is the note's, the word the verdict
        for m, theirs, ours, ctrl in f.T162_ROWS:
            self.assertIn(theirs, flat); self.assertIn(ours, flat); self.assertIn(ctrl, flat)
        fixed = _source_text(f.T163R)
        self.assertIn("| Qwen2.5 | median 32 of 32; exact 11 of 16 |", fixed); self.assertIn("| Llama-2 | median 32 of 32; exact 16 of 16 |", fixed)
        self.assertEqual(f.T163_STATUS, "CORRECT on both models")
        self.assertIn("| Qwen2.5 | **0**; exact 0 of 16", answer); self.assertIn("| Llama-2 | **0**; exact 0 of 16", answer)
        self.assertIn("32; exact 13 of 16", answer); self.assertIn("32; exact 16 of 16", answer)
        self.assertIn("BROKEN on both models", flat)
        self.assertIn("The answer check with it: " + f.T163_STATUS, flat)
        self.assertIn("CPU load: per request.", self.flat[f.SLIDES[4][0]])

    def test_slide_25_is_the_three_arms_mean_ttft_on_three_models(self):
        """10-16 T167, 10-20 T177; 10-20 22:15 (the user): absolute mean TTFT per arm, one value (the mean of two runs), no earlier-runs
        column; the overloaded rows are T183's: Llama-2's measured (banked 10-21 16:21, two sessions), Qwen2.5's a placeholder until it banks."""
        flat, res = self.flat[f.SLIDES[25][0]], _source_text(f.T177R) + _source_text(f.T183R) + _source_text(f.T182R) + _source_text(f.T189R) + _source_text(f.T190R) + _source_text(f.T194R)
        for model, load, nl, rule, shipped, verdict, task in f.RULE_ROWS:
            for v in (model, load, nl, rule, shipped, verdict):
                self.assertIn(v, flat, v)
            if nl != "--":
                for v in (nl, rule, shipped):
                    if "(" not in v:                                                                  # 10-24: T189 ran never-load and the rule only; its always-load cell is T183's
                        self.assertIn(f"**{v}**", res, (model, load, v))                             # seconds, in the note's table
            else:
                self.assertIn(task, ("T183", "T182", "T190")); self.assertIn(task, verdict)      # 10-21: T182's and T190's trace rows
        self.assertEqual([r[1] for r in f.RULE_ROWS], ["busy", "overloaded", "overloaded, 2nd", "trace replay"] + ["busy", "overloaded", "trace replay"] * 2)     # 10-21: a trace row per model; 10-24: T189's re-run row
        self.assertIn("NEVER-LOAD", flat); self.assertIn("THE RULE", flat); self.assertIn("ALWAYS-LOAD", flat); self.assertIn("seconds", flat); self.assertIn("MEAN TIME TO FIRST TOKEN, SECONDS", flat); self.assertIn("the rule compared to LMCache as shipped", flat); self.assertIn("LMCache as shipped", flat.split("VERDICT")[0].split("NEVER-LOAD", 1)[1])
        self.assertNotIn("RUN 1", flat); self.assertNotIn("EARLIER RUNS", flat); self.assertNotIn("RULE - POLICY", flat)
        self.assertIn("the mean of two independent runs", flat); self.assertIn("agree within 2.5 %", res); 
        self.assertIn("in every row and beats the other", flat); self.assertIn("0.65 to 21.4 s", flat)   # 10-25 21:55: T194's fixed rule ties on Llama-2 under the trace
        self.assertNotIn("every row but one", flat); self.assertIn("the fixed rule (0.47 s behind before the fix)", flat); self.assertIn("counted past the GPU's prefix", flat)
        for sv in ("2703 2699 -> **2701** ms = **2.70** s", "2830 2926 -> **2878** ms = **2.88** s", "3526 3538 -> **3532** ms = **3.53** s", "**VERDICT: CONFIRMS**"):
            self.assertIn(sv, _source_text(f.T194R), sv)
        for sv in ("42.58", "42.81", "64.02", "INCONCLUSIVE: ties never-load in one run of two, beats always-load", "+437 / +24 ms against +300", "re-run with a 1 % bar +299 / +387 ms, CONFIRMS", "42.25", "42.60",
                   "38.09", "21.14", "21.10", "3.68", "2.54", "2.52"):                           # 10-21 20:36: T183's Qwen2.5 half; 10-22 04:49: T182's trace row
            self.assertIn(sv, flat, sv)                                                        # 10-21 16:21: T183's Llama-2 half, read as registered
        self.assertIn("**+437**", _source_text(f.T183R)); self.assertIn("INCONCLUSIVE", _source_text(f.T183R))
        for s_ in ("**+30 ms**", "**-3042 ms**"):
            self.assertIn(s_, _source_text(f.T167R))
        self.assertIn(f"T167 re-runs busy on three models: slide {f.POS[25]}", self.flat[f.SLIDES[11][0]])

    def test_slide_26_is_the_window_measured_on_three_models_one_column_each(self):
        """10-21 (the user): one column per model, each cell the mean of the two sessions, measured quantities only; each value in its
        note's "Two-session means for slide 8" section; the verdicts in words."""
        flat, flat_a1 = self.flat[f.SLIDES[26][0]], self.flat[f.SLIDES[3][0]]
        notes = [_source_text(n) for n in (f.T165R, f.T169R, f.T179R)]
        for cols, where in ((f.W8_COLS, flat), (f.W8_APPX_COLS, flat_a1)):          # 10-21: models as rows, the quantities as columns
            for _x, _r, name, unit in cols:
                self.assertIn(name, where); self.assertIn(unit, where)
        for model, sub in f.W8_MODELS:
            self.assertIn(model, flat); self.assertIn(sub, flat)
        self.assertEqual(sorted(f.W8_MAIN + f.W8_APPX), list(range(len(f.W8_ROWS))))
        for k, (what, how, *vals) in enumerate(f.W8_ROWS):
            where = flat if k in f.W8_MAIN else flat_a1                             # 10-23 (the user, "ok"): the inputs moved to appendix A1
            for v, res in zip(vals, notes):
                self.assertIn(v, where, (what, v)); self.assertIn("Two-session means for slide 8", res)
                self.assertIn(f"**{v.replace(',', '')}", res, (what, v))
        self.assertIn(f"THE INPUTS BEHIND SLIDE {f.POS[26]}", flat_a1); self.assertIn("appendix A1", flat)
        self.assertEqual([r[2] for r in f.W8_ROWS][2:4], ["22 %", "44 %"]); self.assertEqual([r[4] for r in f.W8_ROWS][5:], ["4.80", "4.03"])
        self.assertNotIn("+360", flat); self.assertNotIn("A5", flat.replace("A5_", "")); self.assertNotIn("K9", flat)
        self.assertIn("a fifth to three quarters, set by the KV per token: REFUTES on Llama-2, INCONCLUSIVE on Qwen2.5 and Llama-3", flat)
        self.assertIn("The formula max(0, T_SSD - W_q) was optimistic on all three (REFUTES on Llama-2 and Qwen2.5, INCONCLUSIVE on Llama-3)", flat)
        self.assertIn("lower on all three models (measured; no bar was registered on it)", flat)   # 10-23 (the user): the TTFT gain, measured, never a bar

    def test_slide_27_is_t168_and_t178_as_two_run_means(self):
        """10-21 (the user): one row per policy, each cell the mean of the two runs in SECONDS, read from the notes' "Two-run means for
        slide 6" sections, which carry the per-session values and the ms beside each mean; the verdicts with the mean differences."""
        flat = self.flat[f.SLIDES[27][0]]
        for runs, ms_rows, sec_rows, note in ((f.T168_RUNS, f.T168_MEAN_MS, f.T168_MEAN, f.T168R), (f.T195_RUNS, f.T195_MEAN_MS, f.T195_MEAN, f.T195R),   # 10-26: Llama-3 is T195's
                                        (f.T192_RUNS, f.T192_MEAN_MS, f.T192_MEAN, f.T192R)):                     # 10-22: Llama-2 measured; 10-25: T192's
            res = _source_text(note)
            self.assertTrue(any(f"Two-run means for slide {k}" in res for k in (6, 13, 14)), note)
            for (arm, *ms), (arm2, *secs) in zip(ms_rows, sec_rows):
                self.assertEqual(arm, arm2)                                                    # 10-23 (the user): the policies are columns now
                a, b = [r for r in runs if r[1] == arm]                                   # the two sessions' values beside the mean
                for pa, pb, m, sv in zip(a[2:], b[2:], ms, secs):
                    self.assertIn(sv, flat, sv)
                    self.assertIn(f"{pa.replace(',', '')} {pb.replace(',', '')} -> **{m.replace(',', '')}** ms = **{sv}** s", res)
                    mi = int(m.replace(",", ""))
                    self.assertEqual(mi, int((int(pa.replace(",", "")) + int(pb.replace(",", ""))) / 2 + 0.5))
                    cs = (mi + 5) // 10; self.assertEqual(sv, f"{cs // 100}.{cs % 100:02d}")
            self.assertIn("**VERDICT: CONFIRMS**", res)
        self.assertIn(f.T168_VERDICT, flat); self.assertIn(f.T195_VERDICT, flat); self.assertIn(f.T192_VERDICT, flat)
        self.assertNotIn(f.T178_VERDICT, flat)                                                 # 10-26: T178's line is history (its note)
        self.assertIn("**VERDICT (1 the rule follows the drive back: quiet half within +300 ms of always-load): REFUTES**", _source_text(f.T195R))
        self.assertNotIn(f.T184_VERDICT, flat)                                                 # 10-25: T184's 15 s probe is history (the footnote)
        self.assertIn("+251 / +64 -> **+158** ms = **0.16** s", _source_text(f.T192R))
        for tid in ("T184", "T191", "T192"):
            self.assertNotIn(tid, flat, tid)                                                   # 10-25: no task ids on a main slide (banked)
        self.assertIn("Llama-2's always-load: the first runs'", flat); self.assertIn("prices a read as a fixed cost plus bytes", flat)                               # Llama-2's always-load is T184's
        for sv in ("NEVER-LOAD", "THE RULE", "ALWAYS-LOAD", "LMCache, loading off", "LMCache as shipped", "PHASE OF THE RUN", "the verdict (registered) is on the whole run"):
            self.assertIn(sv, flat, sv)                                                      # 10-23: slide 12's shape
        for phase, _i in f.SHARED_PHASES:
            self.assertIn(phase, flat, phase)
        for v in f.SHARED_READINGS.values():
            self.assertIn(v, flat, v)
        self.assertIn("-> **+1497** ms = **+1.50** s", _source_text(f.T184R)); self.assertIn("**VERDICT: REFUTES**", _source_text(f.T184R))
        self.assertIn("-> **-1320** ms = **-1.32** s", _source_text(f.T168R)); self.assertIn("-> **-537** ms = **-0.54** s", _source_text(f.T178R))
        for sess in ("o5", "o6", "i9", "j9", "c3", "d3", "a0", "b0", "a2", "b2", "run 1", "run 2"):
            self.assertNotIn(sess, flat.replace("one GPU", ""), sess)                       # no per-run data on the slide
        self.assertIn("Mean TTFT per request, seconds", flat); self.assertIn("39 MB/s", flat)          # 10-23: the unit in the subtitle
        self.assertIn("agree within " + f.T168_AGREE, flat); self.assertIn("250-499 and 750-999", flat)
        self.assertNotIn("runs Thu 10-22", flat); self.assertIn("two GPUs", flat); self.assertNotIn("T184", flat); self.assertNotIn("--", flat.replace("-- ", ""))   # 10-22: measured
        self.assertIn("Where the rule pays for measuring", flat); self.assertIn("128 MB", flat); 
        self.assertIn(f"T168 re-runs the design: slide {f.POS[27]}", self.flat[f.SLIDES[22][0]])

    def test_the_order_the_dates_and_the_new_this_week_tag(self):
        """10-17 (the user): "Reorder and mark them" -- 24 after 4, 25 after 11, 26 after 12 and 13, 27 after 22, each marked NEW THIS
        WEEK; "every slide should contain information when it was updated" -- the header carries the date its text last changed,
        and the stored fingerprint fails this test when a slide's text changes without its date being moved."""
        o = f.ORDER
        self.assertEqual(sorted(o), sorted(f.SLIDES))
        # 10-19 (the user: "apply the split"): the main story in eight, the detail in the appendix, the closing slide closing the main part
        # 10-19 19:00 (the user: "slide 1 doesn't really benefit to our novelty" -> "move it to the appendix"): the copy fix is A1, provenance
        # 10-20 18:30 (the user: "please add them as slide 2 and 3"): the five terms on Qwen2.5 and Llama-3 follow Llama-2's; main is nine
        # 10-20 19:35 (the user: "waiting queue shouldn't be in appendix"): it is slide 7, before the window slides; main is ten
        # 10-21 (the user): the third choice (3) and the model (12) back in the main deck as 8 and 9; main is twelve, the appendix twenty
        self.assertEqual(f.MAIN, [41, 42, 46, 40, 35, 33, 12, 48, 49, 43, 36, 44, 4, 30, 32, 31, 25, 2, 27, 38, 1, 26, 39, 47, 29]);   # 10-26: 47 (T196)
        self.assertEqual(f.APPENDIX[:3], [3, 28, 34]); self.assertEqual(len(f.APPENDIX), 23)   # 10-23 (the user): slide 19 (28) to the appendix, as A2
        self.assertEqual(f.APPENDIX[-2:], [24, 45])                                       # 10-20 (the user): the copy-fix slide last; 10-22: A22 after it for review
        self.assertEqual((f.POS[40], f.POS[35], f.POS[33], f.POS[12], f.POS[48], f.POS[49], f.POS[43], f.POS[36], f.POS[44], f.POS[4], f.POS[30], f.POS[32], f.POS[31], f.POS[25], f.POS[2], f.POS[27], f.POS[38], f.POS[1], f.POS[26], f.POS[39], f.POS[29], f.POS[3], f.POS[28], f.POS[24]),
                         ("1", "2", "3", "4", "5", "6", "7", "8", "9", "10", "11", "12", "13", "14", "15", "16", "17", "18", "19", "20", "22", "A1", "A2", "A22"))   # 10-29: the two pseudocode slides are 5 and 6; the closing slide is 22
        self.assertEqual((f.SLIDES[1][0], f.SLIDES[30][0], f.SLIDES[32][0], f.SLIDES[31][0], f.SLIDES[2][0], f.SLIDES[43][0]), ("18_the_waiting_queue", "11_qwen", "12_llama3", "13_three_models", "15_searching_time", "07_experiment_setup"))   # 10-29: +2
        self.assertIn("appendix A4 of A23", self.flat[f.SLIDES[5][0]]); self.assertIn("appendix A3 of A23", self.flat[f.SLIDES[34][0]]); self.assertIn("appendix A2 of A23", self.flat[f.SLIDES[28][0]]);    # 10-21 (the user): the searching time is main slide 6, the model slide 9
        for n, (stem, _) in f.SLIDES.items():
            date, fp = f.UPDATED[n]
            self.assertRegex(date, r"^(10-(0[89]|1\d|2\d|3[01])|11-0\d)$", n)
            (self.assertNotIn if f.ID_OF_STEM[stem] in f.MAIN else self.assertIn)(f"updated {date}", self.flat[stem], stem)   # 10-22 (the user): no date on the main slides
            self.assertEqual(f.fingerprint(self.flat[stem], n), fp,
                             f"{stem}: its text changed -- move UPDATED[{n}] to today and store the new fingerprint")
            self.assertEqual("NEW THIS WEEK" in self.flat[stem], n in f.THIS_WEEK and n not in f.MAIN, stem)   # 10-22 (the user): the tag only in the appendix
        self.assertEqual(f.THIS_WEEK, (2, 3, 12, 25, 26, 27, 28, 29, 30, 31, 32, 33, 34, 35, 36, 38, 39, 40, 41, 42, 43, 44, 45, 46))    # 10-21: + where and when the rule decides (33) and its words (34)

    def test_slide_28_is_t171_t172_read_offline(self):
        """10-21 (the user): one row per model, the mean of the two sessions, each value in its note's "Two-session means for slide 9"
        section beside the per-session values; the verdicts as registered."""
        flat, res, l3 = self.flat[f.SLIDES[28][0]], _source_text(f.T17XR), _source_text(f.T179R)
        for rows in (f.T172_MEAN, f.T171_MEAN):
            for model, *vals in rows:
                self.assertIn(model, flat)
                src = l3 if model.startswith("Llama-3") else res
                self.assertIn("Two-session means for slide 9", src)
                for v in vals:
                    self.assertIn(v, flat, v); self.assertIn(f"**{v}**", src, (model, v))
        for sess, *_ in f.T172_SPLIT + f.T171_ROWS:                                   # the per-session rows stay in the notes
            self.assertNotIn(sess, flat.replace("one session", ""), sess)
        for v in ("59.3", "843.6", "61.9", "848.1", "6.1", "20.7", "484 ms", "518 ms"):
            self.assertIn(v.replace(",", ""), res, v)
        for v in ("403: **7.5** 96.6", "112: **82.4** 108.1", "**50 ms**", "**32 ms**"):
            self.assertIn(v, l3, v)
        self.assertIn("OPEN on Llama-2 (501 ms; both sessions above the bar), CLOSED on Qwen2.5 (4 ms) and on Llama-3 (41 ms)", flat)
        self.assertIn("REFUTES on Llama-2 and Qwen2.5", flat); self.assertIn("INCONCLUSIVE on Llama-3 (93 and 43 %)", flat)
        self.assertIn("**GATE (registered: UB >= 300 ms in both sessions): OPEN on Llama-2**", res); self.assertIn("CLOSED on Llama-3", l3)
        self.assertIn("no gain on Llama-2", flat)

    def test_slide_a3_carries_llama3s_five_terms_every_cell_measured(self):
        """10-20 03:46: T176 complete (28 arms) -- Llama-3's five terms at every column (results/notes/t176_result_2026-10-19.md)."""
        flat = self.flat[f.SLIDES[32][0]]
           # its cross-references renumbered (10-21, 10-22)
        for sv in ("151.1", "112.2 + 38.9", "21.5", "4.87", "0.07 + 6.4", "213.3 / 220.0", "1.4x · max 223.0", "68.1 / 148.7", "3.2x · max 199.9",
                   "71.9 / 152.1", "3.3x · max 194.8", "6.72 / 6.75", "1.4x · max 10.20", "\u2264 6.47", "saves 241-242", "5 [0, 10], both loads",
                   "saves 250-260, four arms", "72 [66, 78]", "saves 247-260", "6.04 / 9.04", "max 21.68", "3 to 7x cheaper", "2.2x at B = 8"):
            self.assertIn(sv, flat, sv)
        self.assertNotIn("not measured", flat); self.assertNotIn("reported", flat)

    def test_slide_29_closes_with_decided_runs_and_no_question(self):
        """10-17 (the user: "2. yes"): the closing slide. 10-19 (the user): no questions for the professors -- the next runs are decided
        and queued; the one ask is hardware. Only "use the waiting queue to preload" is attributed to Prof. Du; the defer is ours;
        SGLang's timeout is its source's constants; the pilot's five arms; the A100 pod's missing disk is the note's."""
        flat = self.flat[f.SLIDES[29][0]]
        self.assertNotIn("?", flat)                                          # no question for the professors
        self.assertIn("Your suggestion: preload in the waiting queue. Our extension:", flat)   # 10-24: the card trimmed to fit with T187
        self.assertEqual(flat.count("Your suggestion"), 1)
        self.assertIn("SGLang defers on a fixed timeout; ours reads the drive", flat)
        hc = _source_text(f.HICACHE)
        for v in ("base: float = 2.0", "per_ki_token: float = 0.1", "num_tokens / 1024"):
            self.assertIn(v, hc, v)
        self.assertIn("The defer: " + f.T170_STATUS, flat)
        for gone in ("7.67", "REFUTES both bars", "preload + measured defer (ours)"):     # 10-22 (the user): the T181 table left; A1 carries it
            self.assertNotIn(gone, flat, gone)
        self.assertIn("so the defer is closed", flat); self.assertNotIn("RESULTS COMING", flat)   # 10-30: the queue is empty, its table gone, the cards taller
        self.assertIn(f"slide {f.POS[26]}; appendix A2 and A1", self.flat[f.SLIDES[1][0]]); self.assertIn("T181 +0.21 / +0.12 s", self.flat[f.SLIDES[3][0]])
        self.assertIn("the A100 pod has no local disk", flat); self.assertIn("no local disk", _source_text(f.A100N))
        self.assertIn("its pilot ran", flat); self.assertIn("hardware beyond this box", flat)
        for t in f.CLOSE_CARDS[2][1]:
            self.assertFalse(t.endswith("?"), t)

    def test_slide_4_1_is_qwens_five_terms_from_its_note(self):
        """10-18 (the user: "add one figure for qwen showing all these five terms. let's call it 4.1"): every cell is its note's;
        the SSD load at one in flight and at B = 8 read "not measured" until T174 measured them (10-18)."""
        flat, note = self.flat[f.SLIDES[30][0]], _source_text(f.Q41)
        for row in ("**218.9 / 222.0 max 233.0** (182)", "**219.1 / 222.0 max 232.0** (182)", "**259.7 / 306.0 max 359.0** (5995)",
                    "**260.4 / 309.0 max 350.0** (5989)", "**1.79 / 2.12 max 2.53** (182)", "**1.78 / 2.08 max 2.31** (182)",
                    "**3.36 / 4.67 max 10.62** (1308)"):
            self.assertIn(row, note, row)
        for sv in ("219 / 222", "260 / 306", "260 / 309", "309 / 323", "21.0 / 23.4", "2.2x · max 35.1", "21.2 / 24.1", "2.3x · max 36.5",
                   "5.95 / 5.97", "1.4x · max 9.25", "5.94 / 6.07", "34", "saves 224", "15 [12, 19], both loads",
                   "saves 242-248, four sessions", "50 [43, 57]", "1.79 / 2.12", "4.22 / 6.30", "4.36 / 6.47", "3.36 / 4.67",
                   "max 10.62", "0.06 + 9.8", "on a quiet drive the rule loads every hit"):
            self.assertIn(sv, flat, sv)
        self.assertEqual(flat.count("not measured"), 0)                     # 10-18 20:37: T174 filled idle, light and B = 8
        self.assertEqual([i for i, v in enumerate(f.Q_SSD) if v is None], [])
        for row in ("**20.6 / 21.3 max 24.8 (157)**", "**20.5 / 21.1 max 24.0 (157)**"):
            self.assertIn(row, _source_text(f.T174R), row)
        self.assertIn("20.6 / 21.3", flat); self.assertIn("2.2x · max 24.8", flat); self.assertIn("20.5 / 21.1", flat)
        self.assertIn("**21.0 / 23.4 max 40.7 (544)**", _source_text(f.T174R)); self.assertIn("2.2x · max 40.7", flat)

    def test_slide_4_3_is_the_three_models_from_t175s_note(self):
        """10-18 23:14 (the user: "add the three-models slide after T175"): every cell of the three rows is T175's note's table; the
        verdict word; the GPU-count point is drawn from Llama-2 against Llama-3, never from Qwen2.5 alone."""
        flat, note = self.flat[f.SLIDES[31][0]], _source_text(f.T175R) + _source_text(f.T180R)    # 10-21 23:34: T180's row from its own note
        for row in f.M3_ROWS:
            for v in (row[0], row[2], row[3][0], row[3][1], row[4][0], row[4][1], row[5][0], row[5][1], row[6]):
                self.assertIn(v, flat, v); self.assertIn(v.replace(",", ""), note, v)
            self.assertIn(row[3][2].split(",")[0], note, row[3][2])                        # "10.2x, coin 0.1": the floor multiple is the note's
            self.assertIn(row[4][2], note, row[4][2]); self.assertIn(row[4][2], flat)      # 10-23: recompute's max and floor multiple, from the note
        self.assertEqual(len(f.M3_ROWS), 3); self.assertIn("recompute still wins there by 1.5-2.6 s", flat); self.assertNotIn("+2,619", flat)                                                   # 10-22 (the user): T180's row left; its finding is in the card and the footnote
        self.assertIn("**VERDICT: CONFIRMS**", note); self.assertIn("**VERDICT: REFUTES.**", note); self.assertIn("Llama-3 CONFIRMS, both sessions; Qwen2.5 measured, no bar", flat)   # 10-23: a verdict on every row
        self.assertIn("the drive is no quieter", flat)
        self.assertIn("Llama-2 and Llama-3 share the two GPUs", flat); self.assertIn("not a GPU-count effect", flat)

    def test_the_two_decisions_slide_is_the_two_lanes_with_the_data_arrows_and_its_words_are_the_appendix(self):
        """10-21 (the user): the 10-09 'where and when the decision is taken' slide with the new decision point: two lanes, the data
        feeding each decision drawn from where it is measured; the words are A2."""
        flat, words = self.flat[f.SLIDES[33][0]], self.flat[f.SLIDES[34][0]]
        for sv in ("vLLM SCHEDULER", "GPU WORKERS", "arrival", "waiting queue", "next in line", "GPU prefix match", "lookup", "joins the running queue",
                   "first token", "preload, during the wait", "check the cache", "load the chosen part", "recompute + prefill", "THE WAITING QUEUE: length, drain rate", "give the expected wait of a new request", "the hit's keys to check", "the expected wait", "p, the price per token",
                   "the record: chunks per tier, drive rate, preloads queued", "the record: the hit's split,", "the tiers' rates, the wait", "decision 1 and the wait: the preload", "decision 2 and the cache: the workers' record, the load", "a step with nothing to decide",
                   "THE RUNNING QUEUE: the batch", "price per token p", "tokens already on the GPU", "yes: start", "the cut: the tokens to load",
                   "decision 1, at arrival:", "start the hit's load now?", "decision 2, at admission:", "load what is left, or recompute?", "the finished-load wait",
                   "the preloads", "ON THE SCHEDULER'S LANE", "ON THE GPU WORKERS' LANE", f"its cost: slide {f.POS[2]}", "The words: slide A3", "stale after 60 s"):
            self.assertIn(sv, flat, sv)
        for name, _t, _c in f.TWO_CARDS:
            self.assertNotIn(name, flat, name)                                                 # the words stay on A2
        self.assertIn("one rule, two moments", flat.lower())
        self.assertIn("appendix A3 of A23", words); 
        for sv in (f.DEC1[0], f.DEC2[0], "DECISION 1, AT ARRIVAL", "DECISION 2, AT ADMISSION", "0.77 s a request", "T185 banked", "T186 banked", f"slide {f.POS[25]}"):
            self.assertIn(sv, words, sv)
        for name, _t, _c in f.TWO_CARDS:
            self.assertIn(name, words, name)

    def test_what_is_new_is_three_parts_in_prose_before_the_closing_slide(self):
        """10-21 (the user): one slide that lists the novelty and the experiments that show it works; three parts, no table. 10-23: two parts."""
        flat = self.flat[f.SLIDES[35][0]]
        self.assertEqual(len(f.NEW_PARTS), 2)
        for claim, _e, _c in f.NEW_PARTS:
            self.assertIn(claim, flat, claim)
        for sv in (f"slides {f.POS[31]}, {f.POS[25]}", f"slide {f.POS[2]}", f"slide {f.POS[27]}", f"slide {f.POS[26]}", f"slide {f.POS[39]}", "The results come with those slides, not before"):
            self.assertIn(sv, flat, sv)
        for sv in ("2.6 to 21.4", "2.7 to 6.3 ms", "0.77 s a request", "0.61 s a request", "17.5 s", "slide A1"):   # 10-23 (the user): theory here
            self.assertNotIn(sv, flat, sv)
        self.assertNotIn("WHAT IS NEW |", flat); 
        for n, (k, ids) in f.PART_FOLLOWS.items():                                               # 10-21 18:15: one slide per part, before its experiments
            part = self.flat[f.SLIDES[n][0]]
            self.assertIn(f.PART_TITLES[k], part); self.assertIn(f.NEW_PARTS[k][0], part)
            self.assertEqual([f.POS[i] for i in ids], [str(int(f.POS[n]) + 1 + j) for j in range(len(ids))], n)   # its experiments follow it directly
            for i in ids:
                self.assertIn(f"{f.POS[i]} {f.SLIDES[i][1]}", part)                                  # the slides that follow, one row (the flat text folds spaces)
            self.assertIn("THE SLIDES THAT FOLLOW", part)
        self.assertEqual(f.MAIN[:10], [41, 42, 46, 40, 35, 33, 12, 48, 49, 43])   # 10-29: the two pseudocode slides after the model                                           # the problem, the novelty, the flow, the model (the user, 10-22)
        p1 = self.flat[f.SLIDES[36][0]]                                                      # 10-22 (the user): the decision follows the measured state, not the model
        for sv in ("THE STATE, AND WHAT THE RULE CHOOSES", "load costs more than recompute", "load costs about what recompute costs", "near tie",
                   "a heavy KV per token, or a slow or crowded drive", "a light KV per token on a quiet drive", "The model is never an input", f"slides {f.POS[4]} to {f.POS[31]}; the change: slide {f.POS[27]}"):                 # 10-22 (the user): no raw numbers here
            self.assertIn(sv, p1, sv)
        self.assertNotIn("WHAT IT CHOSE, BY MODEL", p1)

    def test_the_wait_used_slide_holds_t185_and_t186s_cells_until_they_bank(self):
        """10-22 (the user): where T185's and T186's results will go -- a slide after the window measured, placeholders now."""
        flat = self.flat[f.SLIDES[39][0]]
        for sv in ("RULE", "+ PRELOAD", "+ TIMING", "decision 2 alone", "decision 1, every hit, no check", "decision 1, gated",   # 10-30 (the user): slide 21's columns; 11-01: the decisions' numbers
                   "VERDICTS (REGISTERED)", "What the plain preload tests", "What the timing choice tests",   # 10-29: no task ids
                   "Why it is one rule", "0.77 s a request", "Re-priced at the rate a promotion completes", "above 0.60 on Llama-3",
                   "the timing choice before its gate +0.32 to +1.40 s", "end to end +0.05/-0.04 s vs the preload", "The gate counts the last 20",
                   "1.00/1.00 of its preloads finish (2) CONFIRMS", "gated (CPU room 0.5): -0.53/-0.42 s vs the rule, 0.96/0.95", "Qwen2.5 3.77, Llama-3 busy 4.77 s"):   # 10-31: T207, T208
            self.assertIn(sv, flat, sv)
        for gone in ("+ FULL RATE", "PRELOADED", "end to end / gated", "where it fits", "timing / full rate", "THE CHOICE"):   # 10-30: the timing columns folded into one
            self.assertNotIn(gone, flat, gone)
        for sv in ("RULE", "decision 2 alone", "+ PRELOAD", "decision 1, every hit, no check", "+ TIMING", "decision 1, gated"):   # 10-30 (the user): "let's make two slides consistent"
            self.assertIn(sv, self.flat[f.SLIDES[47][0]], sv)
        self.assertEqual([len(r) for r in f.WAIT_USED_ROWS], [9] * 5); self.assertEqual([r[2] for r in f.WAIT_USED_ROWS], ["10.93", "3.72", "4.57", "14.14", "2.38"])   # 11-01: as shipped
        self.assertEqual([r[0] for r in f.WAIT_USED_ROWS], ["Llama-2-7B", "Qwen2.5-7B", "Llama-3-8B", "Llama-3-8B", "Llama-3-8B"])   # 10-26: T197's row (another job on the SSD), T198's (the trace)
        self.assertEqual(f.WAIT_USED_ROWS[4][1:6], ("the Mooncake trace", "2.38", "2.40", "2.35", "2.39"))
        n198 = _source_text(f.T198R)
        for sv in ("2411 2392 -> **2402** ms", "2355 2343 -> **2349** ms", "2411 2366 -> **2389** ms", "**2.40** s", "**2.35** s", "**2.39** s",
                   "**VERDICT (1 the timing choice never hurts under the trace: o - z <= +300 ms in both): CONFIRMS**",
                   "**VERDICT (2 the wait hides a load under the trace's arrivals: p - z < -300 ms in both): REFUTES**",
                   "o - z **-0.00** / **-0.03**", "p - z **-0.06** /\n**-0.05**", "the wait **1.2** s", "refused **52** / **34** of **133** / **134**"):
            self.assertIn(sv, n198, sv)
        for sv in ("the Mooncake trace", "(2) REFUTES, as expected: the wait is 1.2 s", "a short wait leaves little time to load in"):
            self.assertIn(sv, flat, sv)
        self.assertEqual(f.WAIT_USED_ROWS[3][1:6], ("another job on the SSD", "14.14", "6.59", "5.74", "6.30"))
        n197 = _source_text(f.T197R)
        for sv in ("6714 6461 -> **6588** ms = **6.59** s", "5787 5694 -> **5741** ms = **5.74** s", "6211 6396 -> **6304** ms = **6.30** s",
                   "**VERDICT (1 the choice does not preload into a saturated drive: writer on o - z <= +300 ms in both): CONFIRMS**",
                   "**VERDICT (2 ... and preloads on the quiet drive: quiet o - z < -300 ms in both): INCONCLUSIVE**",
                   "writer on o - z **-0.01** / **-0.05**", "quiet o - z **-1.00** / **-0.08**", "p - z writer on **+0.03** / **-0.13** quiet **-1.88** / **-1.40**"):
            self.assertIn(sv, n197, sv)
        for sv in ("another job on the SSD", "(1) CONFIRMS", "(2) INCONCLUSIVE; gated on the last 8: -0.90/-0.68 s, CONFIRMS", "-1.88/-1.40 s quiet", "it takes the quiet-drive gain in both runs"):
            self.assertIn(sv, flat, sv)
        self.assertEqual(f.WAIT_USED_ROWS[0][2:6], ("10.93", "7.64", "8.44", "7.84"))     # 10-25 14:03: T193's gated mean; 10-30: its own column
        n193 = _source_text(f.T193R)
        for sv in ("7658 8023 -> **7841** ms = **7.84** s", "-51 / +302 -> **+126** ms = **+0.13** s", "**VERDICT (1 the gated choice never hurts: o - z <= +300 ms in both): INCONCLUSIVE**",
                   "**VERDICT (2 a started preload finishes: done at admission >= 0.80 in both): CONFIRMS**", "73 of 90 = **0.81**", "84 of 104 = **0.81**"):
            self.assertIn(sv, n193, sv)
        self.assertIn(f.WAIT_USED_ROWS[0][8], flat); self.assertIn("the timing choice keeps the gain, avoids the loss here, loses with it at longer waits", flat); self.assertIn("**VERDICT (3 the protection kept", _source_text(f.T202R))     # 10-23 15:55: T186's Llama-2 half (REFUTES, as expected); 10-24: T187's
        self.assertEqual(f.WAIT_USED_ROWS[1][2:6], ("3.72", "3.73", "3.69", "3.70"))   # 10-31: T207's gated mean         # 10-23 05:20 / 19:50: T185's and T186's Qwen2.5 halves (a tie, as expected); T187 not run
        self.assertEqual(f.WAIT_USED_ROWS[2][2:6], ("4.57", "4.68", "4.07", "4.29"))   # 10-31: the gated mean at up to 8 over the clean runs (T208 n7, T209 p7)
        for sv in ("**3.70**", "**3.77**"):
            self.assertIn(sv, _source_text(f.T207R), sv)                                    # 10-31: the cell and its own rule arms, from T207's note
        for sv in ("**9.92**", "**1.86**"):
            self.assertIn(sv, _source_text(f.T208R), sv)                                    # 10-31: slide 21's up-to-16 cells, from T208's note
        for sv in ("**4.29**", "**0.48**", "**4.77**", "**CONFIRMS**"):
            self.assertIn(sv, _source_text(f.T209R), sv)                                    # 10-31: the up-to-8 cells over the clean pairs, from T209's note     # 10-23 00:20 / 15:55: T185's and T186's Llama-3 halves; 10-24: T187's
        for sv in ("**8.99** s", "**4.05** s", "**+1.38**", "**0.37**", "**0.97**", "**0.34**", "**0.99**"):                 # 10-24 13:19: T187's note
            self.assertIn(sv, _source_text(f.T187R), sv)
        self.assertIn("3723 3732 -> **3728** ms = **3.73** s", _source_text(f.T185R)); self.assertIn("**VERDICT: REFUTES**", _source_text(f.T185R))
        self.assertIn("REFUTES, as expected: -0.04/-0.04 s vs the rule", flat)
        note = _source_text(f.T185R)
        for sv in ("4741 4618 -> **4680** ms = **4.68** s", "4079 4063 -> **4071** ms = **4.07** s", "**VERDICT: CONFIRMS**"):
            self.assertIn(sv, note, sv)
        self.assertIn("CONFIRMS both: -0.66/-0.56 s vs the rule", flat); self.assertIn("97 % and 100 %", flat)
        self.assertIn("845.9 against 595.6 us per hit token, appendix A2", flat)   # 10-23: slide 19's one number kept in the main deck
        self.assertEqual(f.PART_FOLLOWS[38][1], [1, 26, 39, 47]); self.assertEqual(f.PART_FOLLOWS[36][1], [44, 4, 30, 32, 31, 25, 2, 27])

    def test_decision_1_names_each_value_once(self):
        """10-31 (the user: "a lot of values which are not clear and sometimes not consistent between lines" -> "apply both"): the
        queue wait is W_q, the bytes queued on the drive B_q (no second "ahead"), the deadline named, the fixed values in one row with
        the runs' own window."""
        flat = self.flat[f.SLIDES[48][0]]
        for sv in ("W_q = (requests ahead of req + 1)", "T_read = W_S + (B_q + bytes(chunks)) / R_pre", "if T_read > 0.8 x W_q", "deadline = arrival + W_q",
                   "the bytes of the preloads already queued on the drive", "fixed values", "counted the last 20", "one test in 8 requests"):
            self.assertIn(sv, flat, sv)
        for gone in ("W_S, ahead", "due at arrival", "x wait", "(ahead +"):
            self.assertNotIn(gone, flat, gone)

    def test_the_problem_slide_opens_the_deck_with_what_current_systems_fix(self):
        """10-22 (the user): slide 1 = the problem with current works (LMCache, Mooncake, MTDS, HiCache ...), slide 2 = what is new."""
        flat = self.flat[f.SLIDES[40][0]]
        for name, _t, _c in f.PROBLEMS:
            self.assertIn(name, flat, name)
        for sv in ("should be adaptive", "256K tokens", "no adaptive rule", "Mooncake", "MTDS", "None reads the drive's state at the hit", "Mooncake, and LMCache by default, leave", "opt-in eager prefetch", "with no check that it finishes",
                   "TempoKV (Samsung, Sep 2026)", "and always loads", "None decides whether the read pays at all", "in simulation only", "an empty slot for one on 10-14",
                   "which of the two is faster is not fixed in time", "never re-read the drive while they run", "Today's systems decide it once",
                   "best_effort", "PEEK and SAE-Cache", "WHAT IS MISSING", "Slide 2 names the two parts", "slide 3 shows where and when", "slide 4 the model"):
            self.assertIn(sv, flat, sv)
        for banned in ("beats Mooncake", "first to consider GPU load", "beats PCR", "ships no rule"):
            self.assertNotIn(banned, flat, banned)

    def test_the_closing_slides_queue_lists_only_the_tasks_still_to_bank_with_the_slide_each_fills(self):
        """10-22 (the user): slide 19's queue current -- banked tasks leave it, T185 / T186 point at the wait-used slide."""
        tasks = [r[0] for r in f.QUEUE_COMING]
        self.assertEqual(tasks, [])                                                 # 10-30 00:31: T205 banked (slide 12's footnote and takeaway); nothing queued
        self.assertIn("probe read cannot inflate", self.flat[f.SLIDES[29][0]]); self.assertNotIn("RESULTS COMING", self.flat[f.SLIDES[29][0]])   # 10-30: no queue, no table
        self.assertIn("with the rate from a line over whole loads, 0.11 s, within it", self.flat[f.SLIDES[25][0]]); self.assertIn("**+107** [+50 +163]", _source_text(f.T205R))
        self.assertNotIn("used where another job shares the drive", self.flat[f.SLIDES[35][0]] + self.flat[f.SLIDES[36][0]])
        # was ["T205"]                                                              # 10-29 (the user): "ok, register t205" -- slide 12's footnote on a trace CONFIRMS
        # was []                                                                    # 10-29 06:32: T204 banked, CONFIRMS both (slide 12's footnote); nothing queued
        # (the footnote's "without the probe settings ... 0.14 s" until T205 banked 10-30)
        self.assertIn("**+222** [+154 +290]", _source_text(f.T204R))
        # was ["T204"]                                                              # 10-28 23:00: T203 banked (slide 14 keeps T195's, as registered)
        self.assertIn("(2)\nREFUTES (+736 / +714 ms", _source_text(f.T195R)); self.assertIn("**VERDICT (2 no cost while the job writes", _source_text(f.T203R))
        # was ["T203", "T204"]                                                      # 10-28 16:26: T202 banked, CONFIRMS (slide 18)
        # was ["T202", "T203", "T204"]                                              # 10-28 08:49: T201 banked, REFUTES (slide 12's footnote)
        self.assertIn("0.38 s behind never-load, past its bar", self.flat[f.SLIDES[25][0]]); self.assertIn("**+375** [+289 +460]", _source_text(f.T201R))
        # was ["T201", "T202", "T203", "T204"]                                      # 10-28 08:35: T204 registered (the user: "yes, register it after T203"), slide 12
        # (T204 at POS[25], slide 12, until it banked 10-29 06:32)
        # was ["T201", "T202", "T203"]                                              # 10-27 16:40: T203 registered (the user: "yes, register it after T202"), slide 14
        # (T203 at POS[27], slide 14, until it banked 10-28 23:00)
        # was ["T201", "T202"]                                                      # 10-27 09:57: T200 banked (slide 14 keeps T195's, as registered)
        self.assertIn("(1) REFUTES (+554 / +606 ms", _source_text(f.T195R)); self.assertIn("**VERDICT (1 the rule follows the drive back", _source_text(f.T200R))
        # was ["T200", "T201", "T202"]                                              # 10-27 03:29: T199 banked (slide 19)
        # was ["T199", "T200", "T201", "T202"]                                      # 10-26 23:50: T202 registered (the user: "ok"), slide 18
        self.assertNotIn("T202", tasks)                                                      # banked 10-28 16:26 (slide 18)
        # was ["T199", "T200", "T201"]                                              # 10-26 23:01: T198 banked (slide 18)
        # was ["T198", "T199", "T200", "T201"]                                      # 10-26 17:15: T197 banked (slide 18)
        # was ["T197", "T198", "T199", "T200", "T201"]                              # 10-26 14:00: T199-T201 registered (the user: "Add all three")
        self.assertNotIn("T201", tasks)                                                      # banked 10-28 08:49 (slide 12's footnote)
        # was ["T196", "T197", "T198"]                                              # 10-26 04:45: T195 banked (slide 14)
        # was ["T195", "T196", "T197", "T198"]                                      # 10-26 00:56: T194 banked; T196-T198 registered (the user: "All three")
        # was ["T194", "T195"]                                                      # 10-25 14:03: T193 banked (slide 18); T194 / T195 registered
        # was ["T193"]                                                              # 10-25 09:28: T188 banked (slide 13)
        # was ["T188", "T193"]                                                      # 10-25 06:19: T192 banked (slide 14)
        # was ["T192", "T188", "T193"]                           # 10-25 02:06: T190 banked; T192 running, T188 and T193 queued
        self.assertNotIn("T190", tasks)
        self.assertNotIn("T194", tasks)                                                      # banked 10-25 21:55 (slide 12)
        self.assertNotIn("T197", tasks)                                                      # banked 10-26 17:15 (slide 18)
        self.assertNotIn("T198", tasks)                                                      # banked 10-26 23:01 (slide 18)
        self.assertNotIn("T196", tasks)                                                      # banked 10-26 11:57
        self.assertNotIn("T195", tasks)                                                      # banked 10-26 04:45 (slide 14)
        self.assertNotIn("T193", tasks)
        self.assertNotIn("T192", tasks)                                                      # 10-25 06:19: banked (slide 14)
        self.assertNotIn("T180", tasks); self.assertNotIn("T184", tasks); self.assertNotIn("T185", tasks); self.assertNotIn("T189", tasks)   # banked
        by = {r[0]: r for r in f.QUEUE_COMING}
        self.assertNotIn("T187", tasks)
        self.assertNotIn("T188", tasks)                                             # banked 10-25 09:28
        self.assertNotIn("T191", tasks); self.assertIn("priced from the held average, 0.86 s", self.flat[f.SLIDES[27][0]])   # 10-25: no task id
        self.assertIn("**0.86 s**", _source_text(f.T191R)); self.assertIn("REFUTES", _source_text(f.T191R))
        flat = self.flat[f.SLIDES[29][0]]
        self.assertNotIn("Wed 10-21", flat); self.assertNotIn("ENDS ABOUT", flat)   # 10-30: the queue is empty and its table gone

    def test_the_two_preface_slides_explain_the_words_and_keep_every_other_number(self):
        """10-22 (the user): the words for people who never heard of them, as two slides before the results -- 0a a request's life, the
        prefill as a picture, the TTFT; 0b the KV cache, where it lives, a hit as a picture; numbered 0a / 0b so no other slide moves."""
        a, b = self.flat[f.SLIDES[41][0]], self.flat[f.SLIDES[42][0]]
        self.assertEqual(f.MAIN[:3], [41, 42, 46]); self.assertEqual((f.POS[41], f.POS[42], f.POS[46], f.POS[40], f.POS[29]), ("0a", "0b", "0c", "1", "22"))   # 10-29: the closing slide is 22
        self.assertTrue(f.SLIDES[41][0].startswith("00a_"), f.SLIDES[41][0]); self.assertTrue(f.SLIDES[42][0].startswith("00b_"), f.SLIDES[42][0])
        self.assertNotIn("before the results", a); self.assertNotIn("before the results", b)
        for sv in ("the prompt arrives", "waits in the queue", "PREFILL", "DECODE", "the answer is done", "TIME TO FIRST TOKEN (TTFT)", "= the wait + the prefill",
                   "THE PREFILL, AS A PICTURE", "PREFILL: one pass on the GPU", "OUT: the KV cache, one slab per token", "the first token", "WHAT IT COSTS",
                   "(SCHEMATIC)", "The bars are schematic", "DECODE, FOR CONTRAST", "the last step"):
            self.assertIn(sv, a, sv)
        for sv in ("THE KV CACHE", "keys and values", "512 KB per token", "GPU memory", "CPU memory", "SSD", "A HIT, AS A PICTURE", "seen before", "new: never read before",
                   "LOAD", "RECOMPUTE", "prefill the new tokens only", "prefill the whole prompt again", "first token", "costs the copy", "costs GPU time",
                   "slide 1 states the problem, slide 2 what we add"):
            self.assertIn(sv, b, sv)
        for flat in (a, b):
            self.assertNotIn("?", flat); self.assertNotIn("TBT", flat); self.assertNotIn("TIME BETWEEN TOKENS", flat)   # 10-22 (the user): "drop it, we don't need it"


    def test_the_experiment_setup_slide_sits_before_part_1(self):
        """10-22 (the user): the 10-09 deck's setup slide, brought to today's state, right before the results: hardware, software,
        models, workload, and how a result is judged."""
        flat = self.flat[f.SLIDES[43][0]]
        self.assertEqual(f.MAIN[9:11], [43, 36]); self.assertEqual(f.POS[43], "7"); self.assertEqual(f.POS[36], "8")   # 10-29: after the two pseudocode slides
        for sv in ("HARDWARE", "SOFTWARE", "MODELS", "WORKLOAD", "HOW A RESULT IS JUDGED", "two RTX 3090 GPUs", "Crucial P5 Plus", "vLLM 0.27.1 with LMCache 0.5.4",
                   "never-load", "always-load", "512 KB", "128 KB", "57 KB", "3,328 and 6,656 tokens", "15 s apart", "8 s apart", "up to 32", "1,000 requests per arm",
                   "1,500 requests", "another job writing to the SSD", "two sessions, forward and reverse order", "registered before the run", "page cache is kept evicted"):
            self.assertIn(sv, flat, sv)
        self.assertNotIn("?", flat); self.assertNotIn("T1", flat.replace("TTFT", ""))                     # no task ids, no question


    def test_the_floors_slide_sits_before_the_roofline_and_matches_its_first_column(self):
        """10-22 (the user): the 10-09 deck's floors table, brought to three models, right before the roofline slide; its Llama-2 floors
        are the roofline slide's first column, its Llama-3 and Qwen2.5 floors theirs."""
        flat = self.flat[f.SLIDES[44][0]]
        self.assertEqual(f.MAIN[11:13], [44, 4]); self.assertEqual(f.POS[44], "9"); self.assertEqual(f.POS[4], "10")   # 10-29: after the two pseudocode slides
        for sv in ("HOW IT IS COMPUTED", "144", "105.0 + 38.9", "85.9", "19.5", "6.68", "0.28 + 6.4", "151.1", "21.5", "4.87", "6.47", "196.0", "9.4", "4.26", "0.06 + 9.8",
                   "14.70 GFLOP", "524,288 B", "6.11 GB/s", "13.47 GB/s", "936 GB/s", "131,072 B", "57,344 B", "no formula", "Ceilings measured on this box"):
            self.assertIn(sv, flat, sv)
        self.assertEqual((f.L3_FLOOR["rec"], f.L3_FLOOR["ssd"], f.L3_FLOOR["cpu"]), (151.1, 21.5, 4.87)); self.assertEqual((f.Q_FLOOR["rec"], f.Q_FLOOR["ssd"], f.Q_FLOOR["cpu"]), (196.0, 9.4, 4.26))
        self.assertNotIn("?", flat); self.assertNotIn("T1", flat.replace("TFLOPS", ""))


    def test_a22_draws_the_two_decisions_priced(self):
        """10-22 (the user): the 10-09 deck's slide 10 (the three sums, the smallest taken) for both decisions, in the appendix for review."""
        flat = self.flat[f.SLIDES[45][0]]
        self.assertEqual(f.POS[45], "A23"); self.assertTrue(f.SLIDES[45][0].startswith("A23_"))
        for sv in ("appendix A23 of A23", "DECISION 2, AT ADMISSION", "TTFT(cut) = t_dec + T_GPU + T_CPU(cut) + T_SSD(cut) + T_rec(cut)", "load nothing (cut = 0)",
                   "load the CPU part (cut = n_C)", "load all cached (cut = n_C + n_S)", "smallest now: chosen", "DECISION 1, AT ARRIVAL", "the expected wait", "queued ahead",
                   "this hit's read at the measured rate", "yes: in CPU memory at admission", "no: decision 2 prices the whole hit", "T185", "T186"):
            self.assertIn(sv, flat, sv)
        self.assertEqual([n for n, _ in f.TERM_COLORS], ["t_dec", "T_GPU", "T_CPU(cut)", "T_SSD(cut)", "T_rec(cut)"])
        self.assertEqual([m.split(":")[0] for _, _, m in f.CUT_BARS], ["", "smallest if nothing was started at arrival", "", "smallest now"])
        self.assertLess(sum(f.CUT_BARS[1][1]), min(sum(f.CUT_BARS[0][1]), sum(f.CUT_BARS[2][1])))   # without a preload the CPU-part cut is the smallest
        self.assertLess(sum(f.CUT_BARS[3][1]), sum(f.CUT_BARS[1][1]))                              # with the read started at arrival, loading all is (T_SSD seen)
        for sv in ("T_SSD seen: what the wait left on the drive", "its read started at arrival", "627 us per hit token, 494 are left", "9 of 21", "25 of 93"):
            self.assertIn(sv, flat, sv)


    def test_slide_0c_explains_the_waiting_queue(self):
        """10-23 (the user): the third preface slide -- what the waiting queue is, how long the wait is, and why it is a window."""
        flat = self.flat[f.SLIDES[46][0]]
        self.assertTrue(f.SLIDES[46][0].startswith("00c_"), f.SLIDES[46][0]); self.assertNotIn("before the results", flat)
        for sv in ("THE WAITING QUEUE, in arrival order", "next in line", "THE GPU: the batch, B = 4", "admission: a slot frees", "the queue's length over its drain rate",
                   "HOW LONG THE WAIT IS, BY LOAD", "idle and light: no wait", "busy load: seconds", "overloaded: most of the TTFT", "SHOULD A CACHED PREFIX BE LOADED WHILE ITS REQUEST WAITS?",
                   "yes: the read fits the wait", "no: the wait is short, or the drive is crowded", "done before admission", "not done by admission", f"measured on slide {f.POS[26]}",
                   f"measured on slide {f.POS[1]}", f"slide {f.POS[26]}", f"slide {f.POS[33]}"):
            self.assertIn(sv, flat, sv)
        self.assertEqual(flat.count("?"), 1); self.assertNotIn("T1", flat.replace("TTFT", ""))      # the one question mark is the question itself
        for a_result in ("4.66", "39.8", "65-67", "a fifth of a Llama-2"):                                # 10-23 (the user): no experiment results on the preface
            self.assertNotIn(a_result, flat, a_result)


if __name__ == "__main__":
    unittest.main()









