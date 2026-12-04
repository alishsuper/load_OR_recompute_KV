"""svg2pptx: every deck figure becomes one 16:9 slide of native, editable shapes — every SVG text is
one text box with the same string, size, weight, colour and alignment at the same place; every
rect/polygon/polyline/circle is one shape; dashed runs and line+arrowhead pairs are merged into single
connectors; the unsupported dialect is refused; the notes carry the figure's title."""
import os
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
import _paths  # noqa: E402,F401 -- every tools/* subfolder on sys.path (12-04)
import svg2pptx as c  # noqa: E402
from pptx import Presentation  # noqa: E402
from pptx.util import Emu  # noqa: E402

DECK = os.path.join(REPO, "slides", "paper_survey")
NS = "{http://www.w3.org/2000/svg}"
SVG_DIR = os.path.join(DECK, "svg")      # slides/ is gitignored, and since 11-23 the deck folders keep no svg: the fixtures may be absent
SVGS = sorted(os.path.join(SVG_DIR, n) for n in os.listdir(SVG_DIR) if n.endswith(".svg")) if os.path.isdir(SVG_DIR) else []


def _px(emu):
    return emu / c.PX


@unittest.skipUnless(SVGS, "the paper-survey svgs (slides/paper_survey/svg) are not on this tree")
class ConvertTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp()
        cls.out = os.path.join(cls.tmp, "deck.pptx")
        c.build(cls.out, SVGS)
        cls.prs = Presentation(cls.out)

    def test_one_slide_per_svg_on_a_16_9_canvas(self):
        self.assertEqual(len(self.prs.slides), len(SVGS))
        self.assertGreater(len(SVGS), 0)
        self.assertEqual((self.prs.slide_width, self.prs.slide_height), (Emu(1280 * c.PX), Emu(720 * c.PX)))
        for svg, slide in zip(SVGS, self.prs.slides):
            self.assertIn(os.path.basename(svg), slide.notes_slide.notes_text_frame.text)

    def test_every_svg_text_is_one_text_box_with_the_same_string_size_weight_colour_and_place(self):
        for svg, slide in zip(SVGS, self.prs.slides):
            texts = [el for el in ET.parse(svg).getroot() if el.tag == NS + "text"]
            boxes = [sh for sh in slide.shapes if sh.has_text_frame and sh.shape_type == 17]
            self.assertEqual(len(boxes), len(texts), svg)
            for el, sh in zip(texts, boxes):
                run = sh.text_frame.paragraphs[0].runs[0]
                self.assertEqual(run.text, el.text or "", svg)
                size = float(el.get("font-size", 16))
                self.assertAlmostEqual(run.font.size.pt, size * 0.75, places=1)
                self.assertEqual(bool(run.font.bold), el.get("font-weight") == "bold")
                self.assertEqual(str(run.font.color.rgb).lower(), el.get("fill", "#000000").lstrip("#").lower())
                x, y = float(el.get("x")), float(el.get("y"))
                anchor = el.get("text-anchor", "start")
                left, top, w = _px(sh.left), _px(sh.top), _px(sh.width)
                edge = {"start": left, "middle": left + w / 2, "end": left + w}[anchor]
                self.assertAlmostEqual(edge, x, delta=0.6, msg=f"{svg}: {el.text!r}")
                self.assertAlmostEqual(top + size * c.ASCENT, y, delta=0.6, msg=f"{svg}: {el.text!r}")
                self.assertFalse(sh.text_frame.word_wrap)
                self.assertEqual(sh.text_frame.margin_left, 0)

    def test_letter_spaced_labels_keep_their_spacing(self):
        svg = SVGS[0]
        slide = self.prs.slides[0]
        spaced = [el for el in ET.parse(svg).getroot() if el.tag == NS + "text" and el.get("letter-spacing")]
        self.assertTrue(spaced)
        for el in spaced:
            sh = next(s for s in slide.shapes if s.has_text_frame and s.text_frame.text == el.text)
            rpr = sh.text_frame.paragraphs[0].runs[0].font._element
            self.assertEqual(rpr.get("spc"), str(int(round(float(el.get("letter-spacing")) * 75))))

    def test_boxes_and_shapes_are_native_and_unshadowed(self):
        for svg, slide in zip(SVGS, self.prs.slides):
            root = ET.parse(svg).getroot()
            rects = [el for el in root if el.tag == NS + "rect"][1:]        # minus the canvas
            shapes = [sh for sh in slide.shapes if sh.shape_type == 1]        # AUTO_SHAPE
            circles = [el for el in root if el.tag == NS + "circle"]
            self.assertEqual(len(shapes), len(rects) + len(circles), svg)
            for sh in slide.shapes:
                if sh.shape_type in (1, 5):                                   # auto shape, freeform
                    self.assertTrue(sh._element.xpath(".//a:effectLst"), f"{svg}: shadow not disabled")
                    self.assertFalse(sh._element.xpath("./p:style"), f"{svg}: theme style left on")

    def test_dashed_runs_and_arrowheads_become_single_connectors(self):
        title, ops = c.parse(SVGS[0])                     # 01a has two dashed markers and two arrows
        merged = c.merge(ops)
        dashed = [d for k, d in merged if k == "line" and d.get("dashed")]
        arrows = [d for k, d in merged if k == "line" and d.get("arrow")]
        self.assertEqual(len(dashed), 2)
        self.assertEqual(len(arrows), 2)
        self.assertLess(len(merged), len(ops) - 10)       # the dashed segments collapsed
        slide = self.prs.slides[0]
        self.assertEqual(sum(1 for sh in slide.shapes if sh._element.xpath(".//a:tailEnd")), 2)
        self.assertEqual(sum(1 for sh in slide.shapes if sh._element.xpath(".//a:prstDash")), 2)
        # an arrow's connector reaches the head's tip, so the arrow ends where the svg's did
        for d in arrows:
            self.assertTrue(any(abs(d["x2"] - p[0]) < 1e-6 and abs(d["y2"] - p[1]) < 1e-6
                                for k, dd in ops if k == "polygon" for p in dd["pts"]))

    def test_the_arrow_heuristic_does_not_eat_a_diamond(self):
        ops = [("line", dict(x1=0, y1=0, x2=100, y2=0, stroke="#000000", sw=2)),
               ("polygon", dict(pts=[(150, -50), (200, 0), (150, 50), (100, 0)], fill="#000000"))]
        merged = c.merge(ops)
        self.assertEqual([k for k, _ in merged], ["line", "polygon"])

    def test_an_unsupported_element_is_refused(self):
        p = os.path.join(self.tmp, "bad.svg")
        with open(p, "w") as fh:
            fh.write('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1280 720"><g><rect x="1" y="1" '
                     'width="2" height="2" fill="#000000"/></g></svg>')
        with self.assertRaises(SystemExit):
            c.parse(p)

    def test_cli_writes_the_file(self):
        out = os.path.join(self.tmp, "one.pptx")
        r = subprocess.run([sys.executable, os.path.join(REPO, "tools", "figures", "svg2pptx.py"), out, SVGS[0]],
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr[-800:])
        self.assertTrue(os.path.exists(out))


if __name__ == "__main__":
    unittest.main()
