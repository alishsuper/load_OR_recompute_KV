"""fig_0903 (the 09-03 internal-meeting deck: LMCache explained, then our proposal): every figure
builds, is valid XML, keeps its text inside the canvas, obeys the renderer and wording rules,
prints only quotations that are registered AND verified in the PDF text, carries no measurement of
ours on the ten deck figures, and the meeting folder is self-contained (svg + png for every figure,
README, OUTLINE, render.sh) — the standing rule for every deck folder."""
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DECK = os.path.join(REPO, "slides", "09032026")
sys.path.insert(0, os.path.join(REPO, "tools"))
import _paths  # noqa: E402,F401 -- every tools/* subfolder on sys.path (12-04)
import fig_0903 as f  # noqa: E402

NS = "{http://www.w3.org/2000/svg}"
DECK_FIGS = [n for n, _ in f.FIGURES if not n.startswith("B")]
BACKUPS = [n for n, _ in f.FIGURES if n.startswith("B")]


def _texts(path, sep=" | "):
    root = ET.parse(path).getroot()
    return sep.join((t.text or "") for t in root.iter(NS + "text"))


def _norm(s):
    return re.sub(r"\s+", " ", s).strip()


class FigTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.out = tempfile.mkdtemp()
        p = subprocess.run([sys.executable, os.path.join(REPO, "tools", "figures", "fig_0903.py"), cls.out],
                           capture_output=True, text=True)
        assert p.returncode == 0, p.stderr[-1500:]
        cls.path = {n: os.path.join(cls.out, "svg", n) for n, _ in f.FIGURES}
        cls.t = {n: _texts(pth) for n, pth in cls.path.items()}
        cls.flat = {n: _norm(_texts(pth, " ")) for n, pth in cls.path.items()}

    # ------------------------------------------------------------------ the folder and the files
    def test_every_figure_written_and_well_formed(self):
        for name, p in self.path.items():
            self.assertTrue(os.path.exists(p), name)
            ET.parse(p)

    def test_renderer_constraints(self):
        """ImageMagick ignores opacity, mis-renders stroke-dasharray, overprints tspan and drops
        marker-end. Nothing in the deck may rely on them."""
        for name, p in self.path.items():
            with open(p) as fh:
                body = fh.read()
            for banned in ("opacity=", "stroke-dasharray", "<tspan", "marker-end"):
                self.assertNotIn(banned, body, f"{name}: {banned}")

    @unittest.skipUnless(os.path.isdir(os.path.join(DECK, "png")), "the meeting decks are not in git (slides/)")
    def test_the_meeting_folder_is_self_contained(self):
        """Standing rule: the folder holds every figure as svg AND png, plus render.sh and an
        index — nothing points at an older folder."""
        pngs = sorted(n[:-4] for n in os.listdir(os.path.join(DECK, "png")) if n.endswith(".png"))
        if os.path.isdir(os.path.join(DECK, "svg")):              # 11-23 (the user): deck folders hold png + pptx only
            svgs = sorted(n[:-4] for n in os.listdir(os.path.join(DECK, "svg")) if n.endswith(".svg"))
            self.assertEqual(svgs, pngs)
        self.assertEqual(pngs, sorted(n[:-4] for n, _ in f.FIGURES))
        for doc in ("README.md", "OUTLINE.md"):
            self.assertTrue(os.path.exists(os.path.join(DECK, doc)), doc)
        self.assertTrue(os.access(os.path.join(DECK, "render.sh"), os.X_OK))
        with open(os.path.join(DECK, "README.md")) as fh:
            readme = fh.read()
        for name, _ in f.FIGURES:
            self.assertIn(name[:-4], readme, name)

    def test_deck_is_ten_figures_in_slide_order_then_backups(self):
        self.assertEqual(len(DECK_FIGS), 10)
        self.assertEqual(DECK_FIGS, sorted(DECK_FIGS))
        self.assertEqual([n[:2] for n in DECK_FIGS], [f"{i:02d}" for i in range(1, 11)])
        self.assertEqual(BACKUPS, ["B1_lmcache_measured.svg"])

    # ------------------------------------------------------------------ the guards are armed
    def test_fit_refuses_a_line_that_does_not_fit_its_column(self):
        s = f.Svg("x")
        with self.assertRaises(ValueError):
            f.fit(s, 100, 100, "a line that is far too long for the column it was given", 14, right=180)
        with self.assertRaises(ValueError):
            f.fit(s, 100, 100, "too wide to the left", 14, left=90, anchor="end")
        f.fit(s, 100, 100, "fits", 14, right=180)             # and a fitting line is placed

    def test_canvas_overflow_check_is_still_armed(self):
        s = f.Svg("x")
        s.text(1200, 100, "a string far too long to fit in the eighty pixels that remain on the right", 16)
        with self.assertRaises(ValueError):
            s.check()

    def test_q_refuses_an_unregistered_quotation(self):
        with self.assertRaises(SystemExit):
            f.q("a sentence nobody verified in any PDF")
        self.assertTrue(f.q("up to 15× improvement in throughput").startswith("“"))

    # ------------------------------------------------------------------ quotations
    def test_every_printed_quotation_is_registered(self):
        """Curly double quotes are reserved for verified paper quotations; anything between them
        must be a registered quotation, whole (never trimmed, never paraphrased inside quotes)."""
        registered = {_norm(f.quote_text(qq)) for quotes in f.QUOTES.values() for qq in quotes}
        found = 0
        for name, flat in self.flat.items():
            for span in re.findall(r"“([^”]+)”", flat):
                found += 1
                self.assertIn(_norm(span), registered, f"{name}: unregistered quotation {span!r}")
        self.assertGreater(found, 20)      # the deck quotes the paper a lot; the check must be live

    @unittest.skipUnless(shutil.which("pdftotext") and os.path.isdir(f.PDFS),
                         "needs pdftotext and the gitignored reference_papers/top10 shelf")
    def test_every_registered_quotation_is_in_the_pdf(self):
        """memory: quotes-verified-at-source — a summariser once fabricated a Cake quote. Every
        fragment is grepped, whitespace-normalised, in pdftotext output of the paper it cites."""
        for pdf, quotes in f.QUOTES.items():
            path = os.path.join(f.PDFS, pdf)
            self.assertTrue(os.path.exists(path), pdf)
            txt = subprocess.run(["pdftotext", path, "-"], capture_output=True, text=True).stdout
            txt = _norm(txt).replace("LMC ACHE", "LMCACHE")
            for qq in quotes:
                for fragment in qq:
                    self.assertIn(_norm(fragment), txt, f"{pdf}: {fragment!r}")

    # ------------------------------------------------------------------ wording rules
    def test_wording_rules(self):
        """Never 'beats PCR', never a TTFT win, never 'SOTA'; and the two deprioritised comparison
        targets (PCR, PEEK — professors, 09-02) are not named anywhere on this deck."""
        joined = " ".join(self.flat.values())
        for banned in ("beats PCR", "beats PEEK", "faster than PEEK", "falsifier", "state of the art",
                       "SOTA", "TTFT win"):
            self.assertNotIn(banned, joined, banned)
        for target in ("PCR", "PEEK"):
            self.assertIsNone(re.search(rf"\b{target}\b", joined), target)

    def test_the_ten_deck_figures_carry_no_measurement_of_ours(self):
        """A proposal, not a report (the 08-31 rule): the deck shows the paper's numbers, our box's
        geometry and the works' published facts — no result of ours, no ±, no t-value, no result
        file. What we measured lives on B1 only."""
        for name in DECK_FIGS:
            t = self.flat[name]
            for gone in ("±", "t = ", "results/prefetch_ceiling", "ms faster", "ms slower"):
                self.assertNotIn(gone, t, f"{name}: {gone}")
        b1 = self.flat["B1_lmcache_measured.svg"]
        self.assertIn("results/prefetch_ceiling", b1)
        self.assertIn("computed, not retyped", b1)

    # ------------------------------------------------------------------ figure by figure
    def test_slide_1_numbers_are_derived_from_the_geometry(self):
        t = self.flat["01_why_reuse_kv.svg"]
        self.assertIn(f"{f.token_kib('Llama-2-7B')} KiB per token on Llama-2-7B", t)
        self.assertEqual(f.token_kib("Llama-2-7B"), 512)
        self.assertIn(f"about {f.prompts_on_gpu():.0f} of these prompts", t)
        self.assertIn(f"{f.prompt_kv_gib():.1f} GiB of KV", t)
        for name, _, _, kvh, _ in f.GEOMETRY:
            self.assertIn(f"{kvh} KV heads · {f.token_kib(name)} KiB", t, name)
        self.assertIn("schematic, not measured", t)      # the bars claim nothing
        self.assertIn("first token", t)

    def test_slide_2_names_the_layer_and_the_tiers(self):
        t = self.flat["02_what_is_lmcache.svg"]
        for must in ("connector", "cache engine", "storage backends", "control API",
                     "CPU memory (DRAM)", "local disk (SSD)", "remote", "vLLM (or SGLang)",
                     "Context caching", "Prefill–decode disaggregation", "github.com/LMCache/LMCache"):
            self.assertIn(must, t, must)
        self.assertIn(f"{f._GPU_KV_TOKENS_GIB():.0f} GiB on our box", t)

    def test_slide_3_walks_the_seven_connector_functions_in_six_steps(self):
        t = self.flat["03_request_path.svg"]
        for fn in f.CONNECTOR_FNS:
            self.assertIn(fn, t, fn)
        self.assertEqual(len(f.CONNECTOR_FNS), 7)
        titles = [title for _, _, title, _ in f.STEPS]
        self.assertEqual(len(titles), 6)
        pos = [t.index(x) for x in titles]
        self.assertEqual(pos, sorted(pos))               # told in order
        for must in ("EngineCore process", "256-token chunks", "ask me again", "prefill runs here",
                     "TTFT is decided at step 4"):
            self.assertIn(must, t, must)

    def test_slide_4_carries_the_three_contributions_and_table_5(self):
        t = self.flat["04_what_makes_it_fast.svg"]
        for must in ("BATCHED DATA MOVEMENT", "COMPUTE AND I/O OVERLAP", "A STANDARD CONNECTOR",
                     "400 Gbps", "88 Gbps", "4.5×", "1.46×", "256-token chunk", "16 tokens of one layer"):
            self.assertIn(must, t, must)
        self.assertIn("Whether to load is not one of the three.", t)

    def test_slide_5_marks_the_ssd_as_not_measured(self):
        t = self.flat["05_what_it_reports.svg"]
        for must in ("not measured", "no SSD arm anywhere in the paper", "15 Gbps", "500 GB",
                     "8× H100", "1.9–8.1×", "2.3–14×", "up to 15×", "measured once"):
            self.assertIn(must, t, must)
        # the honest counter-lesson is on the slide, not buried
        self.assertIn("22–32% lower TTFT compared to full prefill", t)
        self.assertIn("85% to 45%", t)

    def test_slide_6_carries_both_calls_for_the_rule_and_says_it_is_a_schematic(self):
        t = self.flat["06_crossover.svg"]
        self.assertIn("adaptive decisions between KV cache loading and prefilling need to be made", t)
        self.assertIn("KV cache loading should be adaptive", t)
        self.assertIn("crossover: 256K tokens at 32 Gbps", t)
        self.assertIn("Schematic of their figure", t)
        self.assertIn("not their data points", t)
        self.assertIn("v0.5.5rc3 (checked 2026-09-02)", t)     # memory: lmcache-novelty-check-0902
        self.assertIn("Returns None if the LMCache decides", t)  # the defer lever, in their words
        for lab in ("32 Gbps", "64 Gbps", "128 Gbps", "prefill on B200"):
            self.assertIn(lab, t, lab)

    def test_slide_7_says_where_the_decision_sits_and_the_three_versions(self):
        t = self.flat["07_our_idea.svg"]
        for must in ("get_num_new_matched_tokens", "report the HIT", "report a MISS, for now",
                     "the KV stays on disk, untouched", "fixed", "adaptive", "learned",
                     "bytes already in flight", "A DRAM hit is never in question"):
            self.assertIn(must, t, must)
        self.assertLess(t.index("fixed"), t.index("adaptive"))
        self.assertLess(t.index("adaptive"), t.index("learned"))

    def test_slide_8_has_the_three_closest_works_in_rank_order(self):
        """data/related_top10.json ranks Cake, MTDS, IMPRESS as 1–3; the slide keeps that order."""
        t = self.flat["08_existing_works.svg"]
        self.assertLess(t.index("Cake"), t.index("MTDS"))
        self.assertLess(t.index("MTDS"), t.index("IMPRESS"))
        self.assertEqual(t.count("WHERE IT STOPS"), 3)
        self.assertEqual(t.count("code: not"), 3)         # none of the three ships code
        for must in ("adaptively fall back", "No Load", "does not always reduce TTFT"):
            self.assertIn(must, t, must)

    def test_slide_9_matrix_has_a_row_per_work_and_ours_last(self):
        t = self.flat["09_differently.svg"]
        rows = [w for w, _ in f.MATRIX]
        self.assertEqual(rows[-1], "ours (proposed)")
        pos = [t.index(w) for w in rows]
        self.assertEqual(pos, sorted(pos))
        self.assertEqual(len(f.MATRIX_COLS), 5)
        for w, cells in f.MATRIX:
            self.assertEqual(len(cells), 5, w)
        self.assertIn("clairvoyant gate", t)

    def test_slide_10_is_five_steps_with_the_learner_conditional(self):
        t = self.flat["10_plan.svg"]
        self.assertEqual(len(f.PLAN), 5)
        for title, _, _ in f.PLAN:
            self.assertIn(title, t, title)
        self.assertIn("kept only if it beats the rule alone", t)    # advisor goal 7: hybrid must win
        self.assertIn("SGLang", t)                                    # goal 5: only if it helps

    def test_backup_b1_reports_the_lmcache_set_in_the_right_direction(self):
        """Computed, not retyped: the printed deltas are the result files' own, and their signs
        are what the cards say (disk faster on the mean, the rule faster again, gated beats none)."""
        c, d, g = f.LM_ARMS
        d1, d2, d3 = f.delta_ms(c, d), f.delta_ms(d, g), f.delta_ms(c, g)
        self.assertTrue(all(x is not None for x in (d1, d2, d3)))
        t = self.flat["B1_lmcache_measured.svg"]
        self.assertIn(f"{-d1[0]:.0f} ms faster on the mean (t = {-d1[2]:.1f})", t)
        self.assertIn(f"a further {-d2[0]:.0f} ms faster (t = {-d2[2]:.1f})", t)
        self.assertIn(f"{-d3[0]:.0f} ms faster per request (t = {-d3[2]:.1f})", t)
        for x in (d1, d2, d3):
            self.assertLess(x[0], 0)                       # "faster" is true of each
        sc, sd = f._summary(c), f._summary(d)
        self.assertGreater(sd["ttft_p99"], sc["ttft_p99"])  # "the slowest 1% worse" is true
        self.assertIn("LMCache 0.5.3", t)                 # the version measured, not the one installed


if __name__ == "__main__":
    unittest.main()
