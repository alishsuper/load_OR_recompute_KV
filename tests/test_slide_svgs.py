"""
Lint every hand-authored figure in the 08-28 meeting folder.

The renderer is ImageMagick `convert` (slides/08282026/render.sh). Two SVG features silently
misrender there -- <tspan> overprints its parent line and marker-end arrowheads are dropped --
so every figure must avoid them. A string that runs past the 1280-px canvas is clipped without
warning, so a per-character width estimate (0.50 em, calibrated against a rendered footnote that
measures 0.44) is applied to every hand-written figure here.
"""
from __future__ import annotations

import re
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SVG_DIR = ROOT / "slides" / "08282026" / "svg"
SVG_NS = "{http://www.w3.org/2000/svg}"
CANVAS_W, CANVAS_H = 1280, 720
EM = 0.50  # fig_1on1 uses 0.55; the 02_dataset footnote (142 chars at 16 px) measures 0.44 em/char in the rendered PNG, so 0.55 false-alarms on long mixed-text lines


def _texts(root):
    for el in root.iter(f"{SVG_NS}text"):
        s = "".join(el.itertext())
        if not s.strip():
            continue
        yield (
            float(el.get("x", "0")),
            float(el.get("y", "0")),
            el.get("text-anchor", "start"),
            float(el.get("font-size", "14")),
            s,
        )


class SlideSvgLint(unittest.TestCase):
    def setUp(self):
        self.files = sorted(SVG_DIR.glob("*.svg"))
        self.assertTrue(self.files, f"no figures under {SVG_DIR}")

    def test_well_formed_and_1280x720(self):
        for f in self.files:
            root = ET.parse(f).getroot()
            self.assertEqual(root.get("viewBox"), f"0 0 {CANVAS_W} {CANVAS_H}", f.name)

    def test_no_renderer_hostile_features(self):
        for f in self.files:
            src = f.read_text()
            self.assertNotIn("<tspan", src, f"{f.name}: <tspan> overprints under convert")
            self.assertNotIn("marker-end", src, f"{f.name}: marker-end arrowheads are dropped")

    def test_no_text_past_the_canvas(self):
        for f in self.files:
            root = ET.parse(f).getroot()
            for x, y, anchor, size, s in _texts(root):
                w = EM * size * len(s)
                left, right = {
                    "start": (x, x + w),
                    "end": (x - w, x),
                    "middle": (x - w / 2, x + w / 2),
                }[anchor]
                self.assertGreaterEqual(left, 0, f"{f.name}: {s!r} runs off the left edge")
                self.assertLessEqual(right, CANVAS_W, f"{f.name}: {s!r} runs off the right edge (~{right:.0f})")
                self.assertLessEqual(y, CANVAS_H, f"{f.name}: {s!r} sits below the canvas")

    def test_rag_comparison_is_general_terms_only(self):
        src = (SVG_DIR / "03b_rag_vs_ours.svg").read_text()
        for needle in ("knowledge tree", "PGDSF", "2404.12457", "no public code", "recompute", "lossless"):
            self.assertIn(needle, src, needle)
        # general terms only: no result numbers (ms, t-values), no "beats", no TTFT win
        self.assertNotRegex(src, re.compile(r"\d[\d,]*\s*ms\b"))
        self.assertNotRegex(src, re.compile(r"\bt\s*=\s*[+\-\u2212]?\d"))
        self.assertNotRegex(src, re.compile(r"\bbeats\b", re.I))


if __name__ == "__main__":
    unittest.main()
