"""The 09-08 preliminary-report deck (tools/fig_0908.py, slides/report_0908): a one-page summary plus three figures per
novelty; every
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
    def test_thirteen_figures_one_novelty_page_each_then_the_backup(self):
        names = [n for n, _ in f.FIGURES]
        self.assertEqual(len(names), 13); self.assertEqual(names, sorted(names))
        for n in names:
            self.assertRegex(n, r"^0[01234][abc]_[a-z]+_[a-z]+\.svg$")
        for k in ("00", "01", "02", "03"):
            self.assertEqual([n[2] for n in names if n.startswith(k)], ["a", "b", "c"])
        self.assertEqual([n for n in names if n.startswith("04")], ["04a_discussion_preemption.svg"])   # the advisor's question, 09-06
        # USER 09-07: one page PER technical novelty, replacing the single summary page. render.sh globs
        # svg/*.svg, so slide order is name order and the three novelty pages lead the deck.
        self.assertEqual(names[:3], ["00a_novelty_one.svg", "00b_novelty_two.svg", "00c_novelty_three.svg"])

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
            if n == 0:                                   # one page per technical novelty
                k = "abc".index(letter) + 1
                self.assertIn(f"technical novelty {k} of 3", txt, name)
                self.assertIn(f"Novelty {k} —", txt, name)
            elif n <= 3:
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

    NOV = ("00a_novelty_one.svg", "00b_novelty_two.svg", "00c_novelty_three.svg")

    def test_every_novelty_page_argues_a_technical_novelty_and_says_what_would_prove_it(self):
        """USER 09-07: each novelty must stand as a TECHNICAL novelty, with the work that would prove it."""
        for name in self.NOV:
            t = self.t[name]
            for section in ("THE TECHNICAL NOVELTY, IN ONE SENTENCE", "WHAT ALREADY EXISTS",
                            "WHY OURS IS TECHNICALLY DIFFERENT", "WHAT WE ALREADY HAVE", "WHAT WOULD PROVE IT"):
                self.assertIn(section, t, f"{name}: {section}")
            # every step of the proof carries the state of that work, so nothing reads as already done
            self.assertTrue(any(s in t for s in ("IN PROGRESS", "QUEUED", "NOT BUILT", "NOT STARTED")), name)

    def test_each_novelty_page_names_the_prior_art_it_must_beat(self):
        """The novelty sentence only survives if the closest prior work is named on the same page."""
        self.assertIn("MTDS", self.t["00a_novelty_one.svg"])                       # declines a hit, nominally
        self.assertIn("Flashield", self.t["00b_novelty_two.svg"])                  # reuse admission is theirs
        self.assertIn("KVP", self.t["00c_novelty_three.svg"])                      # the one RL paper for KV caches

    def test_novelty_one_keeps_the_head_to_head_that_makes_it_technical(self):
        t = self.t["00a_novelty_one.svg"]
        self.assertIn("1,500", t)                                                  # T41's registered bar
        self.assertIn("+2,818 ± 96", t); self.assertIn("−23 ± 11", t)

    def test_novelty_two_says_which_tier_and_never_claims_the_mechanism(self):
        """User 09-07: 'it's not clear saving block where? gpu or ssd?' -- and C11.delta: never claim the mechanism."""
        t = self.t["00b_novelty_two.svg"]
        self.assertIn("SSD write against recompute", t)
        self.assertIn("leaving GPU and DRAM down to the", t)                       # where the block comes from
        self.assertIn("Not claimed: reuse counting", t)
        self.assertIn("+227 ± 58", t)

    def test_novelty_three_is_a_proposal_with_its_prior_art_conceded(self):
        """User 09-07: 'we hope rl can still help, make this one more like a proposal' + 'first for multi-tier'."""
        t = self.t["00c_novelty_three.svg"]
        self.assertIn("Proposed, not yet proven", t)
        self.assertIn("No multi-tier KV cache has a LEARNED", t)
        self.assertIn("calls multi-tier its own future work", t)                   # KVP is GPU-only: the claim holds
        self.assertIn("what we aim for", t)
        self.assertIn("H_adj > 300 ms", t)

    def test_the_admission_threshold_matches_the_arm_that_produced_the_number(self):
        """The LIVE arm is RLKV_STORE_ADMIT_SEEN=2 (scripts/t36_admission_attest.sh, 'T21 verbatim'): a SECOND
        sighting, not a third. The touch->=3 numbers are the simulator's variant and must be labelled as such."""
        with open(os.path.join(REPO, "scripts", "t36_admission_attest.sh")) as fh:
            self.assertIn("RLKV_STORE_ADMIT_SEEN=2", fh.read())
        for name in self.NOV + ("02b_admission_problem.svg", "02c_admission_solution.svg"):
            self.assertNotIn("3rd sighting", self.t[name], name)
            self.assertNotIn("third sighting", self.t[name], name)
        self.assertIn("SECOND sighting", self.t["02c_admission_solution.svg"])
        self.assertIn("simulator", self.t["02b_admission_problem.svg"].lower())

    def test_no_wall_clock_dates_on_the_novelty_pages(self):
        """User 09-07: 'don't need to say the exact dates when it happens, just say it's in progress'."""
        for name in self.NOV:
            t = self.t[name].lower()
            for stamp in ("tonight", "this afternoon", "monday", "tuesday", "mon ", "tue "):
                self.assertNotIn(stamp, t, f"{name}: {stamp}")

    def test_unbanked_results_are_shown_as_pending_not_as_numbers(self):
        c3 = self.t["03c_bound_solution.svg"]
        self.assertIn("runs Monday", c3); self.assertIn("H_adj ≤ 100 ms", c3); self.assertIn("H_adj > 300 ms", c3); self.assertIn("permutation null", c3)
        c1 = self.t["01c_decision_solution.svg"]
        self.assertIn("T47", c1); self.assertIn("−23 ± 11", c1); self.assertIn("T41", c1)   # the Qwen final-rule number landed 09-07 04:34


if __name__ == "__main__":
    unittest.main()
