"""The Mon 2026-09-14 meeting deck (tools/fig_0914.py, slides/09142026): thirteen figures, one per slide.

Three things are pinned here. (1) PROVENANCE: every mean and p99 in a result table is read out of the banked
arm file in results/prefetch_ceiling/ at build time, and every paired delta is registered in FACTS with the
register field it comes from, which this test greps. (2) THE PENDING CELLS: arms that have not banked yet
(T86-T90) appear as their registered pass/fail band, never as a number. (3) THE WORDING RULES from
docs/meeting_0914/HANDOUT.md sec 2 -- each one has cost this project a wrong sentence before.
"""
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
import fig_0914 as f  # noqa: E402

NS = "{http://www.w3.org/2000/svg}"
DECK = os.path.join(REPO, "slides", "09142026")
HANDOUT = os.path.join(REPO, "docs", "meeting_0914", "HANDOUT.md")


def _texts(path):
    """All of a figure's text as one whitespace-collapsed string: a phrase wrapped over two lines on the
    figure is still one phrase here, so the wording rules below can be asserted as sentences."""
    root = ET.parse(path).getroot()
    return re.sub(r"\s+", " ", " ".join((t.text or "") for t in root.iter(NS + "text")))


def _field(file, path):
    """'tasks[T76].result' in data/task_queue.json; 'claims.C11.claim'; 'risks[16].risk'."""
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


PM = re.compile(r"[+−-]?\d{1,3}(?:,\d{3})*(?:\.\d+)? ± \d{1,3}(?:,\d{3})*")   # '+3,373 ± 105'
THOUSANDS = re.compile(r"[+−-]?\d{1,3}(?:,\d{3})+")                            # '10,995'
SECONDS = re.compile(r"\d+\.\d{1,2} s\b")                                      # '11.33 s'


class FigTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.out = tempfile.mkdtemp()
        p = subprocess.run([sys.executable, os.path.join(REPO, "tools", "fig_0914.py"), cls.out],
                           capture_output=True, text=True)
        assert p.returncode == 0, p.stdout[-2000:] + p.stderr[-2000:]
        cls.path = {n: os.path.join(cls.out, "svg", n) for n, _ in f.FIGURES}
        cls.t = {n: _texts(pth) for n, pth in cls.path.items()}
        cls.all = " ".join(cls.t.values())

    def fig(self, n):
        return self.t[f.SLIDES[n][0] + ".svg"]

    # ------------------------------------------------------------------ the deck's shape
    def test_thirteen_figures_one_per_slide_in_slide_order(self):
        names = [n for n, _ in f.FIGURES]
        self.assertEqual(len(names), 13)
        self.assertEqual(names, sorted(names))          # render.sh globs svg/*.svg: name order IS slide order
        self.assertEqual(names, [f.SLIDES[n][0] + ".svg" for n in range(1, 14)])
        for n in names:
            self.assertRegex(n, r"^\d\d_[a-z_]+\.svg$")

    def test_every_figure_written_and_well_formed(self):
        for name, p in self.path.items():
            self.assertTrue(os.path.exists(p), name)
            ET.parse(p)

    def test_renderer_constraints(self):
        for name, p in self.path.items():
            with open(p) as fh:
                body = fh.read()
            for banned in ("opacity=", "stroke-dasharray", "<tspan", "marker-end"):
                self.assertNotIn(banned, body, f"{name}: {banned}")

    def test_each_figure_says_which_slide_it_is(self):
        for n in range(1, 14):
            t = self.fig(n)
            self.assertIn(f"slide {n} of 13", t)
            self.assertIn(f.SLIDES[n][1].upper(), t)
            self.assertIn("Monday 09-14 meeting", t)

    def test_the_meeting_folder_is_self_contained(self):
        """Memory rule: a meeting folder holds ALL its figures as svg + png + editable pptx, numbered in
        slide order, with render.sh, deck.pptx and an index. It never points at an older folder."""
        want = sorted(n[:-4] for n, _ in f.FIGURES)
        for sub, ext in (("svg", ".svg"), ("png", ".png"), ("pptx", ".pptx")):
            got = sorted(n[: -len(ext)] for n in os.listdir(os.path.join(DECK, sub)) if n.endswith(ext))
            self.assertEqual(got, want, sub)
        for doc in ("README.md", "OUTLINE.md"):
            self.assertTrue(os.path.exists(os.path.join(DECK, doc)), doc)
        self.assertTrue(os.access(os.path.join(DECK, "render.sh"), os.X_OK))
        self.assertTrue(os.path.exists(os.path.join(DECK, "deck.pptx")))
        with open(os.path.join(DECK, "render.sh")) as fh:
            self.assertIn("fig_0914", fh.read())
        with open(os.path.join(DECK, "README.md")) as fh:
            readme = fh.read()
        for name, _ in f.FIGURES:
            self.assertIn(name[:-4], readme, name)
        self.assertNotIn("report_0908", readme)             # never point at an older folder

    # ------------------------------------------------------------------ provenance
    def test_every_registered_fact_is_in_its_source_field(self):
        for printed, (src, file, path) in f.FACTS.items():
            self.assertIn(src, str(_field(file, path)), f"{printed!r}: {src!r} not in {file} {path}")

    def test_every_measured_number_on_a_figure_is_registered_or_read_from_an_arm(self):
        keys = set(f.FACTS) | f.derived()
        bare = {k.lstrip("+") for k in keys}
        for name, txt in self.t.items():
            rest = txt
            for m in PM.findall(txt):
                self.assertIn(m, keys, f"{name}: unregistered {m!r}")
                rest = rest.replace(m, " ")
            for m in SECONDS.findall(rest):
                self.assertIn(m, keys, f"{name}: unregistered {m!r}")
                rest = rest.replace(m, " ")
            for m in THOUSANDS.findall(rest):
                self.assertIn(m.lstrip("+"), bare, f"{name}: unregistered {m!r}")

    def test_fact_refuses_what_is_not_registered(self):
        with self.assertRaises(KeyError):
            f.fact("9,999")
        self.assertEqual(f.fact("+3,373 ± 105"), "+3,373 ± 105")

    def test_table_cells_are_read_from_the_banked_arm_file(self):
        """No result number in a table is typed: ms() reads summary.ttft_* out of the arm that produced it."""
        with open(os.path.join(REPO, "data", "task_queue.json")) as fh:
            tasks = {t["id"] for t in json.load(fh)["tasks"]}
        for key, (arm, task) in f.ARMS.items():
            path = os.path.join(REPO, "results", "prefetch_ceiling", arm + ".json")
            self.assertTrue(os.path.exists(path), f"{key}: {arm}")
            with open(path) as fh:
                summ = json.load(fh)["summary"]
            self.assertEqual(f.ms(key), f"{summ['ttft_mean'] * 1000:,.0f}")
            self.assertEqual(f.ms(key, "ttft_p99"), f"{summ['ttft_p99'] * 1000:,.0f}")
            self.assertIn(task, tasks, key)
        # and the headline arms really are on their slides
        self.assertIn(f.ms("l_both"), self.fig(10))
        self.assertIn(f.ms("l_native"), self.fig(10))
        self.assertIn(f.ms("q_disk"), self.fig(11))

    def test_both_result_tables_show_the_tail_beside_the_mean(self):
        """HANDOUT sec 2: where a table shows a mean, show the p99 beside it and let the reader see the trade."""
        for n in (10, 11):
            self.assertIn("P99 MS", self.fig(n))
            self.assertIn("MEAN MS", self.fig(n))
        self.assertIn("11.33 s", self.fig(12))              # MTDS-measured's better tail on our own tier
        self.assertIn("18.50 s", self.fig(12))

    # ------------------------------------------------------------------ the pending cells
    def test_unbanked_arms_are_shown_as_a_registered_band_not_as_a_number(self):
        c = self.fig(12)
        for task, word in (("T86", "RUNNING"), ("T87", "BUILT, QUEUED"), ("T88", "BUILT, QUEUED")):
            self.assertIn(task, c)
            self.assertIn(word, c)
        self.assertIn("It passes if", c)
        self.assertIn("It fails if", c)
        self.assertIn("registered before the arm ran", c)
        d = self.fig(13)
        self.assertIn("RUNS TONIGHT", d)                     # T89
        self.assertIn("ONLY IF T89 OPENS IT", d)             # T90 is conditional
        self.assertNotIn("falsifier", self.all.lower())      # the user's word is "fails if"

    # ------------------------------------------------------------------ the wording rules (HANDOUT sec 2)
    def test_mtds_is_two_cells_and_never_beaten_bare(self):
        self.assertNotIn("beats MTDS", self.all)
        self.assertIn("+54 ± 30", self.fig(10))              # on LMCache it TIES ours
        self.assertIn("+925 ± 56", self.fig(12))             # on our own tier it loses
        self.assertIn("Their decision rule, not their system", self.fig(6))
        self.assertIn("0 of 575", self.fig(10))              # the nominal form never declines

    def test_parity_always_names_its_anchor(self):
        a = self.fig(10)
        self.assertIn("cpu-only", a)
        self.assertIn("Native vLLM is still ahead", a)
        self.assertIn("+350 ± 62", a)
        self.assertNotIn("the tier is free", self.all)       # never in absolute terms

    def test_every_qwen_result_carries_the_page_cache_caveat(self):
        b = self.fig(11)
        self.assertIn("page-cache resident", b)
        self.assertIn("0 GB of reads", b)
        self.assertIn("host RAM", b)

    def test_the_admission_mechanism_is_conceded_and_the_asymmetry_claimed(self):
        for n in (4, 7):
            self.assertIn("Flashield", self.fig(n))
        self.assertIn("We do NOT claim the mechanism", self.fig(7))
        self.assertIn("80.4%", self.fig(7))
        self.assertIn("92.2%", self.fig(7))

    def test_the_workloads_are_named_as_our_generator_not_as_production(self):
        c = self.fig(12)
        self.assertIn("Three synthetic reuse structures from our own generator", c)
        self.assertIn("Production traces remain future work", c)

    def test_the_learner_slide_is_a_bound_not_a_verdict_on_rl(self):
        for n in (8, 13):
            self.assertNotIn("RL failed", self.fig(n))
        d = self.fig(13)
        self.assertIn("The room exists", d)
        self.assertIn("reaches it", d)
        self.assertIn("cannot keep it", d)
        self.assertIn("+1,230", d)                            # its own inversions DID beat the rule
        self.assertIn("2,795", d)                             # against a measured ceiling
        self.assertIn("replaceable", self.fig(8))             # proposals 1 and 2 carry the result

    def test_no_ttft_win_is_claimed_over_peek(self):
        self.assertNotIn("PEEK", self.all)

    def test_the_deck_matches_the_handout_it_was_built_from(self):
        with open(HANDOUT) as fh:
            handout = fh.read()
        self.assertIn("Thirteen slides", handout)
        for n in range(1, 14):
            self.assertIn(f"| {n} |", handout)                # the slide is in the handout's table


if __name__ == "__main__":
    unittest.main()
