"""The Mon 2026-09-21 deck (tools/fig_0921.py): seven slides answering the professors' three points of 09-14.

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
    def test_seven_figures_in_slide_order_and_well_formed(self):
        self.assertEqual(list(SVG), [f.SLIDES[n][0] + ".svg" for n in sorted(f.SLIDES)])
        self.assertEqual(len(SVG), 7)
        for n, s in SVG.items():
            xml.dom.minidom.parseString(s)
            for banned in ("<tspan", "marker-end", "stroke-dasharray", "opacity"):
                self.assertNotIn(banned, s, f"{n}: {banned} breaks the renderer")

    def test_each_figure_says_which_slide_it_is(self):
        for i, n in enumerate(SVG, 1):
            self.assertIn(f"slide {i} of 7", TEXT[n])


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
    def test_a_task_that_has_not_banked_shows_its_registration_and_no_result(self):
        for tid, name in (("T102", "05_one_config_both_models.svg"), ("T96", "06_qwen_beyond_page_cache.svg")):
            if f.banked(tid):
                self.assertNotIn("PENDING", TEXT[name], f"{tid} is done but the slide still says PENDING")
            else:
                self.assertIn("PASSES IF", TEXT[name]); self.assertIn("FAILS IF", TEXT[name]); self.assertIn("PENDING", TEXT[name])

    def test_fails_if_never_falsifier(self):
        for n, t in TEXT.items():
            self.assertNotIn("falsif", t.lower(), n)


class Wording(unittest.TestCase):
    def test_faircache_prices_io_as_a_constant_and_is_never_said_to_ignore_it(self):
        t = TEXT["02_faircache_vs_ours.svg"]
        self.assertIn("a constant, profiled once offline", t)
        self.assertIn("always loads it", t)
        for wrong in ("ignores I/O", "does not consider I/O", "no I/O"):
            self.assertNotIn(wrong, t)
        self.assertIn("complementary", t)

    def test_the_token_size_rule_is_credited_and_kept_as_rung_zero(self):
        t3, t4 = TEXT["03_token_size_rule.svg"], TEXT["04_the_ladder.svg"]
        self.assertIn("LMCache", t3); self.assertIn("MTDS", t3); self.assertIn("CANCELS", t3)
        self.assertIn("0 of 575", t3); self.assertIn("rung 0", t4)
        self.assertIn("LMCache setting, MTDS, py-kvcache", t4)

    def test_the_0920_sweep_is_on_the_slides_lmcache_ships_the_knob_and_py_kvcache_is_named(self):
        """T100: 'LMCache ships no rule' and 'nobody declines an SSD hit on a device signal' are retired sentences."""
        t1, t3, t4 = TEXT["01_what_you_asked.svg"], TEXT["03_token_size_rule.svg"], TEXT["04_the_ladder.svg"]
        self.assertIn("min_retrieve_tokens", t1); self.assertIn("off by default", t1); self.assertIn("py-kvcache", t1)
        self.assertIn("py-kvcache", t3); self.assertIn("calibrated offline", t3)
        self.assertIn("Nothing is measured or fitted while serving.", t3)
        self.assertIn("names the measured version as future work", t3)
        self.assertIn("Dynamo", t4); self.assertIn("HiCache", t4); self.assertIn("measured while serving", t4)
        everything = " ".join(TEXT.values())
        for retired in ("ships no rule", "never declines a hit", "nobody declines", "no one declines"):
            self.assertNotIn(retired, everything)

    def test_the_short_hit_regime_is_a_fitted_number_and_the_professors_direction_is_credited(self):
        t3 = TEXT["03_token_size_rule.svg"]
        for need in ("+0.80 ms", "+0.19 ms", "at most 11 tokens", "56.3%", "50.1%", "+1,078 ms", "+270 ms", "the way you expected"):
            self.assertIn(need, t3, need)
        self.assertNotIn("PENDING", t3)

    def test_mtds_is_never_beaten_bare_and_the_admission_mechanism_is_conceded(self):
        everything = " ".join(TEXT.values())
        self.assertNotRegex(everything, r"beats? MTDS")
        self.assertIn("tied our rule", TEXT["03_token_size_rule.svg"])
        self.assertIn("mechanism classical", TEXT["04_the_ladder.svg"])

    def test_parity_names_its_anchor_and_the_learners_are_parked_not_failed(self):
        t4 = TEXT["04_the_ladder.svg"]
        self.assertIn("parity with no-disk", t4)
        self.assertIn("Parked for now", t4); self.assertNotIn("RL failed", t4)

    def test_t96_is_drawn_from_registered_numbers_with_its_validity_and_its_warning(self):
        if not f.banked("T96"):
            self.skipTest("T96 not banked")
        t6 = TEXT["06_qwen_beyond_page_cache.svg"]
        for need in ("6,051 ms", "3,706 ms", "3,728 ms", "−2,340 ± 56", "−2,388 ± 60", "+19 ± 11", "0 of 627", "120.2 GB", "82%", "19.7 GB"):
            self.assertIn(need, t6, need)
        self.assertIn("not significant", t6)
        self.assertIn("untracked result files", t6, "the pairing WARN is reported on the slide, not hidden")

    def test_the_ask_is_a_replicate_not_a_replacement(self):
        t7 = TEXT["07_what_the_next_step_needs.svg"]
        self.assertIn("SECOND SUBSTRATE", t7); self.assertIn("562 TB", t7); self.assertIn("A100", t7)


if __name__ == "__main__":
    unittest.main()
