"""The 09-08 preliminary-report deck (tools/fig_0908.py, slides/report_0908): nine figures, three per novelty; every
measured number on a figure is registered with the register field it comes from, and the meeting folder is self-contained."""
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
import fig_0908 as f  # noqa: E402

NS = "{http://www.w3.org/2000/svg}"
DECK = os.path.join(REPO, "slides", "report_0908")


def _texts(path, sep=" | "):
    root = ET.parse(path).getroot()
    return sep.join((t.text or "") for t in root.iter(NS + "text"))


def _field(file, path):
    """'tasks[T30].result' in data/task_queue.json; 'claims.C10.delta'; 'risks[16].risk'."""
    with open(os.path.join(REPO, file)) as fh:
        doc = json.load(fh)
    m = re.match(r"tasks\[(\w+)\]\.(\w+)", path)
    if m:
        return next(t for t in doc["tasks"] if t["id"] == m.group(1))[m.group(2)]
    m = re.match(r"risks\[(\d+)\]\.(\w+)", path)
    if m:
        return next(r for r in doc["risks"] if str(r["id"]) == m.group(1))[m.group(2)]
    m = re.match(r"claims\.(\w+)\.(\w+)", path)
    return doc["claims"][m.group(1)][m.group(2)]


PM = re.compile(r"[+−-]?\d{1,3}(?:,\d{3})*(?:\.\d+)? ± \d{1,3}(?:,\d{3})*")   # a value with its error, e.g. '+2,818 ± 96' (no trailing comma)
THOUSANDS = re.compile(r"[+−-]?\d{1,3}(?:,\d{3})+")           # a thousands-formatted number, e.g. '8,497'


class FigTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.out = tempfile.mkdtemp()
        p = subprocess.run([sys.executable, os.path.join(REPO, "tools", "fig_0908.py"), cls.out], capture_output=True, text=True)
        assert p.returncode == 0, p.stdout[-1500:] + p.stderr[-1500:]
        cls.path = {n: os.path.join(cls.out, "svg", n) for n, _ in f.FIGURES}
        cls.t = {n: _texts(pth) for n, pth in cls.path.items()}

    # ------------------------------------------------------------------ files and dialect
    def test_nine_figures_three_per_novelty_in_order_plus_discussion(self):
        names = [n for n, _ in f.FIGURES]
        self.assertEqual(len(names), 10); self.assertEqual(names, sorted(names))
        for n in names:
            self.assertRegex(n, r"^0[1234][abc]_[a-z]+_[a-z]+\.svg$")
        for k in ("01", "02", "03"):
            self.assertEqual([n[2] for n in names if n.startswith(k)], ["a", "b", "c"])
        self.assertEqual([n for n in names if n.startswith("04")], ["04a_discussion_preemption.svg"])   # the advisor's question, 09-06

    def test_every_figure_written_and_well_formed(self):
        for name, p in self.path.items():
            self.assertTrue(os.path.exists(p), name); ET.parse(p)

    def test_renderer_constraints(self):
        for name, p in self.path.items():
            with open(p) as fh:
                body = fh.read()
            for banned in ("opacity=", "stroke-dasharray", "<tspan", "marker-end"):
                self.assertNotIn(banned, body, f"{name}: {banned}")

    def test_each_figure_names_its_novelty_kind_and_a_takeaway(self):
        for name, txt in self.t.items():
            n, letter = int(name[1]), name[2]
            if n <= 3:
                self.assertIn(f"novelty {n} of 3", txt, name); self.assertIn(f"figure {letter}: {f.KINDS[letter]}", txt, name)
            else:
                self.assertIn("discussion figure", txt, name); self.assertIn("preemption", txt.lower(), name)

    def test_the_meeting_folder_is_self_contained(self):
        svgs = sorted(n[:-4] for n in os.listdir(os.path.join(DECK, "svg")) if n.endswith(".svg"))
        pngs = sorted(n[:-4] for n in os.listdir(os.path.join(DECK, "png")) if n.endswith(".png"))
        self.assertEqual(svgs, pngs); self.assertEqual(svgs, sorted(n[:-4] for n, _ in f.FIGURES))
        for doc in ("README.md", "OUTLINE.md"):
            self.assertTrue(os.path.exists(os.path.join(DECK, doc)), doc)
        self.assertTrue(os.access(os.path.join(DECK, "render.sh"), os.X_OK))
        self.assertTrue(os.path.exists(os.path.join(DECK, "deck.pptx")))
        for name, _ in f.FIGURES:
            self.assertTrue(os.path.exists(os.path.join(DECK, "pptx", name[:-4] + ".pptx")), name)
        with open(os.path.join(DECK, "README.md")) as fh:
            readme = fh.read()
        for name, _ in f.FIGURES:
            self.assertIn(name[:-4], readme, name)
        with open(os.path.join(DECK, "render.sh")) as fh:
            self.assertIn("fig_0908", fh.read())

    # ------------------------------------------------------------------ the facts
    def test_every_registered_fact_is_in_its_source_field(self):
        for printed, (src, file, path) in f.FACTS.items():
            self.assertIn(src, str(_field(file, path)), f"{printed!r}: {src!r} not in {file} {path}")

    def test_every_measured_number_on_a_figure_is_a_registered_fact(self):
        keys = set(f.FACTS)
        for name, txt in self.t.items():
            rest = txt
            for m in PM.findall(txt):
                self.assertIn(m, keys, f"{name}: unregistered {m!r}")
                rest = rest.replace(m, " ")
            for m in THOUSANDS.findall(rest):
                self.assertIn(m.lstrip("+"), keys | {k.lstrip("+") for k in keys}, f"{name}: unregistered {m!r}")

    def test_fact_refuses_what_is_not_registered(self):
        with self.assertRaises(KeyError):
            f.fact("9,999")
        self.assertEqual(f.fact("8,497"), "8,497")

    def test_unbanked_results_are_shown_as_pending_not_as_numbers(self):
        c3 = self.t["03c_bound_solution.svg"]
        self.assertIn("runs Monday", c3); self.assertIn("H_adj ≤ 100 ms", c3); self.assertIn("H_adj > 300 ms", c3); self.assertIn("permutation null", c3)
        c1 = self.t["01c_decision_solution.svg"]
        self.assertIn("T47", c1); self.assertIn("−23 ± 11", c1); self.assertIn("T41", c1)   # the Qwen final-rule number landed 09-07 04:34


if __name__ == "__main__":
    unittest.main()
