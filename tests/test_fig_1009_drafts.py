"""tools/fig_1009_drafts.py -- DRAFT slides for the 10-09 results deck (10-05), for the user's check.

Pinned, and why:
  * a draft never writes into the deck's own svg/ and never shares a file name with a deck slide -- the deck's figures change
    only on the user's go (09-27);
  * every number a draft shows is in one of the notes it cites, as for the deck's new slides;
  * the two model colours are the deck's validated categorical slots; the header says DRAFT;
  * the renderer's dialect (no tspan, no marker-end, no stroke-dasharray).
"""
import os
import re
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
import fig_1009 as deck  # noqa: E402
import fig_1009_drafts as d  # noqa: E402

NS = "{http://www.w3.org/2000/svg}"
AXIS_TICKS = {"0", "+1,000", "+2,000", "+3,000", "-1,000", "-2,000", "-3,000", "768", "1,536", "3,328", "6,656", "7,936",
              "-500", "+500", "-4,000", "-5,000", "25", "50", "75", "100"}


def _texts(path):
    return [(t.text or "") for t in ET.parse(path).getroot().iter(NS + "text")]


def _source_text(rel):
    with open(os.path.join(REPO, rel)) as fh:
        return fh.read().replace(",", "")


class Drafts(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.tmp.cleanup)
        d.main(["fig_1009_drafts.py", cls.tmp.name])
        cls.path = {n[:-4]: os.path.join(cls.tmp.name, n) for n, _ in d.FIGURES}

    def test_a_draft_is_kept_apart_from_the_deck(self):
        self.assertIn(os.path.join("slides", "10092026", "drafts", "svg"), d.OUT)
        deck_names = {n for n, _ in deck.FIGURES}
        for n, _ in d.FIGURES:
            self.assertNotIn(n, deck_names)
            self.assertTrue(n.startswith("d"), n)
        for stem, p in self.path.items():
            flat = " ".join(_texts(p))
            self.assertIn("DRAFT for review", flat, stem)
            self.assertNotIn(" slide ", flat.split("DRAFT")[0], stem)

    def test_every_number_on_a_draft_is_in_its_sources(self):
        for stem, p in self.path.items():
            sources = " ".join(_source_text(r) for r in d.SOURCES[stem])
            for text in _texts(p):
                for name in ("Friday 10-09 meeting", "T136", "T137", "B = 4, 8", "Llama-2-7B", "Qwen2.5-7B", "RTX 3090s", "RTX 3090",
                             "Llama-2", "Qwen2.5", "Proposition 1", "Proposition 2", "Proposition 3", "K=4096", "B=4", "B=8",
                             "8 offered", "32 offered", "P95", "95 %", "8k window"):   # names and labels, not measurements
                    text = text.replace(name, "")
                for tok in re.findall(r"[-+]?\d[\d,]*(?:\.\d+)?", text):
                    if tok in AXIS_TICKS:
                        continue
                    bare = tok.replace(",", "").lstrip("+-")
                    self.assertTrue(bare in sources, f"{stem}: {tok!r} in {text!r} is in none of {d.SOURCES[stem]}")

    def test_the_plotted_values_are_the_notes_values(self):
        t136, t137 = _source_text(d.T136), _source_text(d.T137)
        for rows, src in ((d.LLAMA, t136), (d.QWEN, t137)):
            for n, vals in rows:
                for v in vals:
                    self.assertIn(str(abs(v)), src, (n, v))

    def test_the_three_workloads_values_are_the_notes_values_and_their_means(self):
        t133, t139, t97 = _source_text(d.T133), _source_text(d.T139), _source_text(d.T97)
        for (name, _sub, anchor, deep, m_a, m_d), src in zip(d.RULE_K, (t133, t139, t97)):
            for v in anchor + deep + (m_a, m_d):
                self.assertIn(str(abs(v)), src, (name, v))
            if len(anchor) > 1:
                self.assertAlmostEqual(sum(anchor) / len(anchor), m_a, delta=1.0, msg=name)
                self.assertAlmostEqual(sum(deep) / len(deep), m_d, delta=1.0, msg=name)

    def test_the_externality_values_are_the_notes_values_and_the_caption_does_not_overclaim(self):
        src = _source_text(d.RUNG2)
        for name, llama, qwen in d.EXT:
            for v in llama + qwen:
                self.assertIn(str(abs(v)), src, (name, v))
        flat = " ".join(_texts(self.path["d3_what_one_load_costs_the_others"]))
        self.assertIn("exploratory", flat)
        self.assertIn("not yet resolved under deep waiting", flat, "Llama's deep-waiting intervals include zero: the slide says so")
        llama_deep = [l for n, l, _ in d.EXT if n.startswith("deep")]
        self.assertTrue(all(lo < 0 < hi for _, lo, hi in llama_deep))

    def test_the_trace_shares_are_the_registration_notes(self):
        src = _source_text(d.T97REG)
        for name, sub, hot, sess, over, sess_txt in d.TRACES:
            self.assertIn(f"{hot} % of hits", src, name)
            self.assertIn(f"| {over} % |", src, name)
            self.assertIn(sub.split()[0].replace(",", ""), src, name)
        self.assertIn("18 % of requests", src); self.assertIn("5–6 % of requests", src)
        flat = " ".join(_texts(self.path["d4_where_production_reuse_lives"]))
        self.assertIn("5-6 %", flat, "the tool-agent trace's session share is a range in the note, and on the slide")

    def test_the_model_colours_are_the_decks_validated_slots(self):
        self.assertEqual((d.LLAMA_C, d.QWEN_C), (deck.LLAMA_C, deck.QWEN_C))
        svg = open(self.path["d1_a_coin_per_hit"]).read()
        self.assertIn(deck.LLAMA_C, svg); self.assertIn(deck.QWEN_C, svg)

    def test_the_renderers_dialect(self):
        for p in self.path.values():
            svg = open(p).read()
            for bad in ("<tspan", "marker-end", "stroke-dasharray"):
                self.assertNotIn(bad, svg, bad)


if __name__ == "__main__":
    unittest.main()
