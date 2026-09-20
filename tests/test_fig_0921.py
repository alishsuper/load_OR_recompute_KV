"""The Mon 2026-09-21 deck (tools/fig_0921.py): eight slides -- two technical novelties and the model that ties them together (user 09-20; RL is off the table;
the professors' token-size condition lives inside novelty 1, made adaptive), the model
the board asked for, and the answers to the professors' three points of 09-14.

Nothing on a slide is typed from memory: every measured number is registered with the register field or note it comes
from (and grepped there), every quotation is grepped in its PDF's text, a task that has not banked is drawn as
PENDING with its registered passes-if / fails-if and never as a number, and the wording rules that have cost us before
are pinned -- FairCache DOES price I/O (as a constant), the token-size rule is never claimed as ours, MTDS is never
"beaten" bare, and the admission MECHANISM is conceded as classical."""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
import xml.dom.minidom

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
import fig_0921 as f  # noqa: E402


def build():
    d = tempfile.mkdtemp()
    f.main(["fig_0921.py", d])
    out = {n: open(os.path.join(d, "svg", n), encoding="utf-8").read() for n in sorted(os.listdir(os.path.join(d, "svg")))}
    shutil.rmtree(d, ignore_errors=True)
    return out


SVG = build()
TEXT = {n: " ".join(re.findall(r">([^<]+)</text>", s)) for n, s in SVG.items()}


class Figures(unittest.TestCase):
    def test_eight_figures_in_slide_order_and_well_formed(self):
        self.assertEqual(list(SVG), [f.SLIDES[n][0] + ".svg" for n in sorted(f.SLIDES)])
        self.assertEqual(len(SVG), 8)
        for n, s in SVG.items():
            xml.dom.minidom.parseString(s)
            for banned in ("<tspan", "marker-end", "stroke-dasharray", "opacity"):
                self.assertNotIn(banned, s, f"{n}: {banned} breaks the renderer")

    def test_each_figure_says_which_slide_it_is(self):
        for i, n in enumerate(SVG, 1):
            self.assertIn(f"slide {i} of 8", TEXT[n])


class Facts(unittest.TestCase):
    def _source(self, file, locator):
        p = os.path.join(REPO, file)
        if locator == "text":
            return open(p, encoding="utf-8").read()
        d = json.load(open(p))
        m = re.match(r"(tasks|risks)\[(\w+)\]\.(\w+)", locator)
        coll, key, field = m.groups()
        rows = d[coll] if isinstance(d, dict) else d
        for r in rows:
            if str(r.get("id")) == key:
                return str(r.get(field, ""))
        self.fail(f"{locator} not found in {file}")

    def test_every_registered_fact_is_in_its_source(self):
        for printed, (needle, file, locator) in f.FACTS.items():
            self.assertIn(needle, self._source(file, locator), f"{printed!r}: {needle!r} is not in {file} {locator}")

    def test_fact_and_quote_refuse_what_is_not_registered(self):
        with self.assertRaises(KeyError):
            f.fact("+9,999 ± 1")
        with self.assertRaises(KeyError):
            f.quote("a sentence nobody wrote")

    def test_every_plus_minus_number_on_a_slide_is_registered(self):
        keys = set(f.FACTS)
        for n, t in TEXT.items():
            for m in re.findall(r"[+−-]?[\d,]+ ± \d+", t):
                self.assertTrue(any(m in k or k in m for k in keys), f"{n}: {m!r} is printed but not registered")


def pdf_text(path):
    r = subprocess.run(["pdftotext", path, "-"], capture_output=True, text=True, timeout=120)
    raw = " ".join(r.stdout.split())
    return raw, raw.replace("- ", "")


class Quotes(unittest.TestCase):
    def test_every_quotation_is_in_its_pdf(self):
        if not shutil.which("pdftotext"):
            self.skipTest("pdftotext not installed")
        checked = 0
        for pdf, quotes in f.QUOTES.items():
            p = os.path.join(REPO, pdf)
            if not os.path.exists(p):
                continue                      # reference_papers/ is gitignored: absent in a fresh clone or a worktree
            raw, joined = pdf_text(p)
            # LMCache's PDF typesets its name in small caps, which pdftotext renders as "LMC ACHE"; the quotes avoid it
            for q in quotes:
                checked += 1
                self.assertTrue(q in raw or q in joined, f"{os.path.basename(pdf)}: not found verbatim: {q!r}")
        if not checked:
            self.skipTest("no reference PDFs in this checkout")

    def test_every_quotation_mark_pair_on_a_slide_is_a_registered_quote_or_the_professors_words(self):
        allowed = {q for qs in f.QUOTES.values() for q in qs}
        for n, t in TEXT.items():
            if n.startswith("01_"):
                continue                      # slide 1 quotes the professors, as relayed; marked as such in the feedback note
            for q in re.findall(r"“([^”]{25,})”", t):          # TEXT joins a wrapped quotation's lines with spaces
                qn = " ".join(q.split())
                self.assertTrue(any(qn in a or a in qn for a in allowed), f"{n}: unregistered quotation {qn[:60]!r}")


class Pending(unittest.TestCase):
    def test_a_task_that_has_not_banked_shows_its_bars_in_plain_words_and_no_result(self):
        for tid, name in (("T108", "04_novelty1_adaptive_token_threshold.svg"), ("T107", "05_novelty2_gated_admission.svg")):
            if f.banked(tid):
                self.assertNotIn("PENDING", TEXT[name], f"{tid} is done but the slide still says PENDING")
            else:
                for need in ("PENDING", "no number until it banks", "Passes if", "ails if"):
                    self.assertIn(need, TEXT[name], f"{tid}: {need}")

    def test_t96_is_banked_and_its_slide_is_not_pending(self):
        self.assertTrue(f.banked("T96")); self.assertNotIn("PENDING", TEXT["07_qwen_beyond_page_cache.svg"])

    def test_fails_if_never_falsifier(self):
        for n, t in TEXT.items():
            self.assertNotIn("falsif", t.lower(), n)


class Wording(unittest.TestCase):
    def test_faircache_prices_io_as_a_constant_and_is_never_said_to_ignore_it(self):
        t = TEXT["06_faircache_vs_ours.svg"]
        self.assertIn("a constant, profiled once offline", t)
        self.assertIn("always loads it", t)
        for wrong in ("ignores I/O", "does not consider I/O", "no I/O"):
            self.assertNotIn(wrong, t)
        self.assertIn("complementary", t)

    def test_the_token_size_rule_is_credited_as_the_baseline_of_novelty_one(self):
        t4 = TEXT["04_novelty1_adaptive_token_threshold.svg"]
        for need in ("LMCache", "MTDS", "py-kvcache", "CANCELS", "0 of 575", "with R frozen", "Novelty 1", "your token-size condition",
                     "h > h* = Q / ( R · p − k )", "and never when R · p ≤ k", "Worked from the formula, not measured", "2,700", "8,000"):
            self.assertIn(need, " ".join(t4.replace("&gt;", ">").replace("&lt;", "<").split()), need)      # TEXT is the raw SVG: < and > are escaped
        self.assertIn("your condition made ADAPTIVE", TEXT["01_what_you_asked.svg"])

    def test_the_token_size_condition_is_never_claimed_as_ours(self):
        """User 09-20: 'i'm not sure if it's really a novelty after mtds and py-kvcache' -- it is not; the ADAPTIVE threshold is."""
        everything = " ".join(TEXT.values())
        for wrong in (r"\bour token-size condition", r"we propose a token-size", r"token-size rule is new", r"[Nn]ovelty 3"):
            self.assertNotRegex(everything, wrong)                                  # \b: "your token-size condition" is the credit, not a claim
        self.assertIn("The token-size condition exists, with the threshold FIXED before serving", TEXT["02_two_novelties.svg"])

    def test_the_0920_sweep_is_on_the_slides_lmcache_ships_the_knob_and_py_kvcache_is_named(self):
        """T100: 'LMCache ships no rule' and 'nobody declines an SSD hit on a device signal' are retired sentences."""
        t1, t3, t4 = TEXT["01_what_you_asked.svg"], TEXT["04_novelty1_adaptive_token_threshold.svg"], TEXT["02_two_novelties.svg"]
        self.assertIn("min_retrieve_tokens", t1); self.assertIn("off by default", t1); self.assertIn("py-kvcache", t1)
        self.assertIn("py-kvcache", t3); self.assertIn("calibrated offline", t3)
        self.assertIn("Nothing is measured or fitted while serving.", t3)
        self.assertIn("names the measured version as future work", t3)
        self.assertIn("Dynamo", t4); self.assertIn("HiCache", t4); self.assertIn("four incumbents name that as future work", t4)
        everything = " ".join(TEXT.values())
        for retired in ("ships no rule", "never declines a hit", "nobody declines", "no one declines"):
            self.assertNotIn(retired, everything)

    def test_the_short_hit_regime_is_a_fitted_number_and_the_professors_direction_is_credited(self):
        t3 = TEXT["04_novelty1_adaptive_token_threshold.svg"]
        for need in ("+0.80 ms", "+0.19 ms", "at most 11 tokens", "56.3%", "50.1%", "+1,078 ms", "+270 ms", "the direction you expected"):
            self.assertIn(need, t3, need)

    def test_mtds_is_never_beaten_bare_and_the_admission_mechanism_is_conceded(self):
        everything = " ".join(TEXT.values())
        self.assertNotRegex(everything, r"beats? MTDS")
        self.assertIn("tied our rule", TEXT["04_novelty1_adaptive_token_threshold.svg"])
        self.assertIn("the mechanism is classical", TEXT["05_novelty2_gated_admission.svg"])

    def test_two_novelties_each_with_idea_new_because_shown_and_to_prove_and_the_open_problems_are_not_claimed(self):
        """User 09-20: technical novelties, not measurements; focus on 1 and 2; the probe and the externality are future work."""
        t = TEXT["02_two_novelties.svg"]
        for lab in ("THE IDEA", "NEW BECAUSE", "SHOWN SO FAR", "TO PROVE"):
            self.assertEqual(t.count(lab), 2, lab)
        for need in ("adaptive token threshold", "decided once per engine", "parity with no disk tier", "slide 4", "slide 5", "not a measurement",
                     "OPEN, AND NOT CLAIMED", "bounded probe", "Both are future work", "A learned policy is out of scope", "alternates light and heavy phases"):
            self.assertIn(need, t, need)
        everything = " ".join(TEXT.values()).lower()
        for gone in ("reinforcement", "bandit", "three live learners", "rl failed"):
            self.assertNotIn(gone, everything, gone)

    def test_novelty_two_reports_both_halves_as_registered_and_names_the_defect(self):
        t = TEXT["05_novelty2_gated_admission.svg"]
        for need in ("+14 ± 11", "0 of 627 lost", "PASS", "+680 ± 50", "FAIL, on a defect", "ONE OF TWO GPU WORKERS", "183 of 183", "1 of 255",
                     "one-way latch", "2,677 GB"):
            self.assertIn(need, t, need)

    def test_t107_is_reported_as_registered_with_the_write_saving_it_did_not_show(self):
        """T107 (09-20): the latch fix works; the drive was NOT spared. The slide must say both, and why."""
        if not f.banked("T107"):
            self.skipTest("T107 not banked")
        t = TEXT["05_novelty2_gated_admission.svg"]
        for need in ("THE FIX WORKS", "+368 ± 18", "REGISTERED VERDICT: INCONCLUSIVE", "THE DRIVE WAS NOT SPARED", "2,105 GB", "201 MB/s", "215 of 216",
                     "15,617 of 24,949", "4,680 of 16,588", "offers its blocks AGAIN", "THE WRITES ARE NOT SAVED YET"):
            self.assertIn(need, t, need)
        self.assertNotIn("saves the drive", " ".join(TEXT.values()), "not shown under the gate on Llama-2")
        self.assertIn("re-run saved none", TEXT["02_two_novelties.svg"])

    def test_t96_is_drawn_from_registered_numbers_with_its_validity_and_its_warning(self):
        if not f.banked("T96"):
            self.skipTest("T96 not banked")
        t6 = TEXT["07_qwen_beyond_page_cache.svg"]
        for need in ("6,051 ms", "3,706 ms", "3,728 ms", "−2,340 ± 56", "−2,388 ± 60", "+19 ± 11", "0 of 627", "120.2 GB", "82%", "19.7 GB"):
            self.assertIn(need, t6, need)
        self.assertIn("not significant", t6)
        self.assertIn("untracked result files", t6, "the pairing WARN is reported on the slide, not hidden")

    def test_the_model_slide_answers_the_board_in_its_own_letters(self):
        """Board of 09-14 (slides/09142026/S__20324355.jpg): B, L, S, G; 'is there any formal model? assumptions, trade-offs';
        'which part of prompt becomes a prefix?'; 'where is the directory? checking time'."""
        t = TEXT["03_the_model.svg"]
        for need in ("batch size", "length of prefill", "tokens per step", "GPU memory for KV", "B = 4", "6,770", "2,048", "65,536",
                     "A CACHE HIT IS A REDUCTION OF L", "L − h → 0", "L → ∞", "PROPOSITION 1", "t_set + (Q + h·k) / R", "CANCELS",
                     "h* = (k/R − p) / a", "ASSUMPTIONS", "TRADE-OFFS", "ONE PER ENGINE", "bounded probe", "256 tokens", "hash chained",
                     "all in DRAM", "5.6 µs", "13.6 µs", "77 ms", "§3"):
            self.assertIn(need, t, need)
        self.assertIn("formal model", TEXT["01_what_you_asked.svg"]); self.assertIn("slide 3", TEXT["01_what_you_asked.svg"])

    def test_the_tiers_rate_is_r_because_the_boards_b_is_batch_size(self):
        t3 = " ".join(TEXT["04_novelty1_adaptive_token_threshold.svg"].replace("&lt;", "<").split())      # TEXT is read from the raw SVG: "<" is escaped there
        self.assertIn("( Q + h · k ) / R", t3); self.assertIn("k / R < p", t3)
        for old in ("L · b", "b / B", "B = the rate"):
            self.assertNotIn(old, t3, "the professors read B as batch size")

    def test_the_ask_is_a_replicate_not_a_replacement(self):
        t7 = TEXT["08_what_the_next_step_needs.svg"]
        self.assertIn("SECOND SUBSTRATE", t7); self.assertIn("562 TB", t7); self.assertIn("A100", t7)


if __name__ == "__main__":
    unittest.main()
