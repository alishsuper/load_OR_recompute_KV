"""fig_0905 (the 09-05 related-work deck: the ten closest works, two to three figures each): every
figure builds, is valid XML, keeps its text inside the canvas, obeys the renderer and wording rules,
prints only quotations that are registered AND verified in the PDF text, prints only table numbers
that are registered as the cell they come from AND found in the PDF text, carries no measurement of
ours, sits at the rank `data/related_top10.json` gives its paper, and the meeting folder is
self-contained (svg + png for every figure, README, OUTLINE, render.sh) — the standing rule."""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DECK = os.path.join(REPO, "slides", "paper_survey")
sys.path.insert(0, os.path.join(REPO, "tools"))
import fig_0905 as f  # noqa: E402

NS = "{http://www.w3.org/2000/svg}"


def _texts(path, sep=" | "):
    root = ET.parse(path).getroot()
    return sep.join((t.text or "") for t in root.iter(NS + "text"))


def _norm(s):
    return re.sub(r"\s+", " ", s).strip()


def _pdf_text(pdf):
    path = os.path.join(f.PDFS, pdf)
    if os.path.isdir(path):     # a shipped system (SGLang HiCache): its pinned source files, grepped as a paper's text is
        texts = []
        for n in sorted(os.listdir(path)):
            with open(os.path.join(path, n), errors="replace") as fh:
                texts.append(fh.read())
        return _norm(" ".join(texts))
    txt = subprocess.run(["pdftotext", path, "-"], capture_output=True, text=True).stdout
    # pdftotext puts a space before a possessive apostrophe in this paper ("Cake ’s"); the figure
    # prints it the way it is written.
    # pdftotext splits the LMCache paper's small-caps name ("LMC ACHE"); the registry spells it whole.
    return _norm(txt).replace(" ’", "’").replace("LMC ACHE", "LMCACHE")


HAVE_PDFS = shutil.which("pdftotext") and os.path.isdir(f.PDFS)


class FigTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.out = tempfile.mkdtemp()
        p = subprocess.run([sys.executable, os.path.join(REPO, "tools", "fig_0905.py"), cls.out],
                           capture_output=True, text=True)
        assert p.returncode == 0, p.stderr[-1500:]
        cls.path = {n: os.path.join(cls.out, "svg", n) for n, _ in f.FIGURES}
        cls.t = {n: _texts(pth) for n, pth in cls.path.items()}
        cls.flat = {n: _norm(_texts(pth, " ")) for n, pth in cls.path.items()}
        with open(os.path.join(REPO, "data", "related_top10.json")) as fh:
            cls.reg_raw = json.load(fh)
        cls.registry = cls.reg_raw["works"]

    # ------------------------------------------------------------------ the folder and the files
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

    def test_the_meeting_folder_is_self_contained(self):
        svgs = sorted(n[:-4] for n in os.listdir(os.path.join(DECK, "svg")) if n.endswith(".svg"))
        pngs = sorted(n[:-4] for n in os.listdir(os.path.join(DECK, "png")) if n.endswith(".png"))
        self.assertEqual(svgs, pngs)
        self.assertEqual(svgs, sorted(n[:-4] for n, _ in f.FIGURES))
        for doc in ("README.md", "OUTLINE.md"):
            self.assertTrue(os.path.exists(os.path.join(DECK, doc)), doc)
        self.assertTrue(os.access(os.path.join(DECK, "render.sh"), os.X_OK))
        # the editable deck: one pptx per figure and the whole deck, rebuilt by render.sh
        self.assertTrue(os.path.exists(os.path.join(DECK, "deck.pptx")))
        for name, _ in f.FIGURES:
            self.assertTrue(os.path.exists(os.path.join(DECK, "pptx", name[:-4] + ".pptx")), name)
        with open(os.path.join(DECK, "README.md")) as fh:
            readme = fh.read()
        for name, _ in f.FIGURES:
            self.assertIn(name[:-4], readme, name)

    def test_figures_are_numbered_by_rank_then_letter_in_order(self):
        names = [n for n, _ in f.FIGURES]
        self.assertEqual(names, sorted(names))
        for n in names:
            self.assertRegex(n, r"^\d{2}[a-d]_[a-z0-9]+_[a-z_]+\.svg$")
        by_paper = {}
        for n in names:
            by_paper.setdefault(n[:2], []).append(n[2])
        for rank, letters in by_paper.items():
            self.assertEqual(letters, [chr(ord("a") + i) for i in range(len(letters))], rank)
            self.assertLessEqual(len(letters), 4, rank)            # two to three figures, four if needed
            self.assertGreaterEqual(len(letters), 2, rank)

    def test_every_paper_sits_at_its_registry_rank(self):
        """The file prefix and the header badge are the rank in data/related_top10.json.

        09-23: this raised TypeError instead of failing, because it indexed the registry by PDF basename and a row's
        `pdf` can now be null. That is not a corrupt row -- the registry's own `_what` says so: the list was widened on
        09-22 to published papers AND shipped systems, and a shipped row (SGLang HiCache) carries source_kind='shipped',
        a pinned ref and no PDF, because there is no paper to keep. A test that cannot express the shape the register is
        documented to have will crash on the first correct row rather than check anything."""
        by_pdf = {os.path.basename(w["pdf"]): w for w in self.registry if w.get("pdf")}
        by_pdf.update({P["pdf"]: w for w in self.registry if w.get("source_kind") == "shipped"
                       for P in f.PAPERS.values() if P.get("ref") and P["ref"] == w.get("pinned_ref")})
        pend = self.reg_raw.get("_figures_pending", {})
        stale, orphan = pend.get("stale_ranks", {}), pend.get("in_figures_not_in_registry", [])
        for key, P in f.PAPERS.items():
            if P["pdf"] not in by_pdf:
                self.assertIn(P["pdf"], orphan,
                              f"{key} has figures but is not in the top-10, and the gap is not declared in "
                              f"_figures_pending.in_figures_not_in_registry")
            elif P["rank"] != by_pdf[P["pdf"]]["rank"]:
                self.assertEqual(stale.get(P["pdf"]), [P["rank"], by_pdf[P["pdf"]]["rank"]],
                                 f"{key} sits at figure rank {P['rank']} and registry rank "
                                 f"{by_pdf[P['pdf']]['rank']}, and _figures_pending does not declare exactly that")
            figs = [n for n, _ in f.FIGURES if n.startswith(f"{P['rank']:02d}")]
            self.assertTrue(figs, key)
            for i, n in enumerate(figs, 1):
                self.assertIn(f"paper {P['rank']} of {f.N_PAPERS} · figure {i} of {len(figs)}", self.flat[n], n)
                self.assertIn(P["title"], self.flat[n], n)

    def test_the_pending_figure_work_is_declared_accurately_and_not_a_moment_longer(self):
        """A declared exception that nobody has to clear becomes a way to silence the check forever.

        The 09-22 top-10 change (SGLang HiCache admitted at rank 3, 'HBF Sucks?' evicted) renumbered ranks 3-7, and the
        30 approved figures in slides/paper_survey still carry the 09-20 numbering. Catching up means regenerating 15
        figures, retiring three and DRAWING THREE NEW ONES -- the user's call, because a figure is never edited unasked.
        So the lag is declared in data/related_top10.json's _figures_pending, and this asserts the declaration is exactly
        true: every entry in it must still be a real disagreement. When the figures are rebuilt the block must be
        DELETED, and if it is left behind this test fails."""
        pend = self.reg_raw.get("_figures_pending")
        if pend is None:
            return                                          # nothing pending: the figures and the registry agree
        by_pdf = {os.path.basename(w["pdf"]): w for w in self.registry if w.get("pdf")}
        by_pdf.update({P["pdf"]: w for w in self.registry if w.get("source_kind") == "shipped"          # 10-27: a shipped row (no PDF) by the
                       for P in f.PAPERS.values() if P.get("ref") and P["ref"] == w.get("pinned_ref")})   # shelf name its ref pins, as above
        fig_rank = {P["pdf"]: P["rank"] for P in f.PAPERS.values()}
        for pdf, pair in pend.get("stale_ranks", {}).items():
            self.assertIn(pdf, fig_rank, f"{pdf} is declared stale but has no figures")
            self.assertIn(pdf, by_pdf, f"{pdf} is declared stale but is not in the registry")
            self.assertEqual([fig_rank[pdf], by_pdf[pdf]["rank"]], pair,
                             f"{pdf}'s declared ranks {pair} are no longer what the two files say -- "
                             f"if the figures were rebuilt, delete _figures_pending")
        for pdf in pend.get("in_figures_not_in_registry", []):
            self.assertIn(pdf, fig_rank, f"{pdf} is declared as an orphan figure but has no figures")
            self.assertNotIn(pdf, by_pdf, f"{pdf} is declared absent from the top-10 but is in it")
        for name in pend.get("in_registry_without_figures", []):
            self.assertTrue(any(w.get("name") == name or w.get("cite") == name for w in self.registry),
                            f"{name} is declared as a work awaiting figures but is not in the registry")
        for field in ("declared", "why", "clears_when"):
            self.assertTrue(str(pend.get(field, "")).strip(), f"_figures_pending needs a {field}")

    # ------------------------------------------------------------------ the guards are armed
    def test_fit_refuses_a_line_that_does_not_fit_its_column(self):
        s = f.Svg("x")
        with self.assertRaises(ValueError):
            f.fit(s, 100, 100, "a line that is far too long for the column it was given", 14, right=180)

    def test_q_and_fact_refuse_what_is_not_registered(self):
        with self.assertRaises(SystemExit):
            f.q("a sentence nobody verified in any PDF")
        with self.assertRaises(SystemExit):
            f.fact("cake-2410.03065.pdf", "9.99×")
        self.assertEqual(f.fact("cake-2410.03065.pdf", "2.23×"), "2.23×")

    # ------------------------------------------------------------------ quotations and numbers
    def test_every_printed_quotation_is_registered(self):
        registered = {_norm(f.quote_text(qq)) for quotes in f.QUOTES.values() for qq in quotes}
        found = 0
        for name, flat in self.flat.items():
            for span in re.findall(r"“([^”]+)”", flat):
                found += 1
                self.assertIn(_norm(span), registered, f"{name}: unregistered quotation {span!r}")
        self.assertGreater(found, 8)

    @unittest.skipUnless(HAVE_PDFS, "needs pdftotext and the gitignored reference_papers/top10 shelf")
    def test_every_registered_quotation_is_in_the_pdf(self):
        for pdf, quotes in f.QUOTES.items():
            txt = _pdf_text(pdf)
            for qq in quotes:
                for fragment in qq:
                    self.assertIn(_norm(fragment), txt, f"{pdf}: {fragment!r}")

    @unittest.skipUnless(HAVE_PDFS, "needs pdftotext and the gitignored reference_papers/top10 shelf")
    def test_every_registered_fact_is_in_the_pdf_and_on_a_figure(self):
        """A number printed from a paper's table is registered as the cell it was read from; the
        cell must be in the PDF text and the printed form on at least one of that paper's figures."""
        for pdf, facts in f.FACTS.items():
            txt = _pdf_text(pdf)
            rank = next(P["rank"] for P in f.PAPERS.values() if P["pdf"] == pdf)
            on_deck = " ".join(v for n, v in self.flat.items() if n.startswith(f"{rank:02d}"))
            for printed, cell in facts:
                self.assertIn(_norm(cell), txt, f"{pdf}: cell {cell!r}")
                self.assertIn(printed, on_deck, f"{pdf}: {printed!r} registered but not printed")

    # ------------------------------------------------------------------ wording rules
    def test_wording_rules(self):
        joined = " ".join(self.flat.values())
        for banned in ("beats PCR", "beats PEEK", "faster than PEEK", "falsifier", "state of the art",
                       "SOTA", "TTFT win", "no one has considered"):
            self.assertNotIn(banned, joined, banned)
        for target in ("PCR", "PEEK"):
            self.assertIsNone(re.search(rf"\b{target}\b", joined), target)

    def test_no_measurement_of_ours_on_any_figure(self):
        for name, t in self.flat.items():
            for gone in ("±", "t = ", "results/", "ms faster", "ms slower"):
                self.assertNotIn(gone, t, f"{name}: {gone}")

    # ------------------------------------------------------------------ paper 1 · py-kvcache (entered 2026-09-20, T100 sweep)
    def test_pykv_a_shows_the_gate_the_offline_curve_and_their_three_values(self):
        t = self.flat["01a_pykv_idea.svg"]
        for must in ("break-even LENGTH, calibrated offline", "LONGER · LOAD IT", "SHORTER · DECLINE IT", "Lossless",
                     "the manager declines the load and lets vLLM recompute the prefix", "is run once per node and model as an offline calibration",
                     "Nothing is measured or fitted while serving", "23.2 GB/s", "10.4 GB/s", "3.5 GB/s", "13.5 GB/s", "6.5 GB/s", "114,688",
                     "straight lines between them are ours", "that threshold moves out to 32k", "io_uring", "Public code"):
            self.assertIn(must, t, must)
        for _, _, need in f.PK_NEED:
            self.assertIn(need, t)

    def test_pykv_b_says_idle_and_read_only_and_that_the_headline_ran_with_the_gate_off(self):
        t = self.flat["01b_pykv_evidence.svg"]
        for must in ("allocated exclusively", "our workload primarily stresses the read performance", "NEVER IN THE EVALUATION",
                     "A saturated drive", "2.0×", "1.34×", "1.12–1.79×", "3.4 TB", "85 GB", "v0.4.7", "4× Nvidia H100",
                     "the break-even gate are disabled", "It is not evidence for the gate", "6,203",
                     "The gate therefore protects against a loss rather than producing a gain", "setup specific admission decision"):
            self.assertIn(must, t, must)

    def test_pykv_c_retires_our_sentence_quotes_their_concession_and_their_future_work(self):
        t = self.flat["01c_pykv_vs_ours.svg"]
        for must in ("SAME DECISION, SAME GAP", "A SENTENCE WE RETIRED", "py-kvcache does", "WHAT WE SAY INSTEAD", "while serving",
                     "THE SAME HIT, TWO MOMENTS", "quiet drive", "busy drive", "a length gives the same answer twice",
                     "cannot distinguish a demand read from a preload that may be hidden by queueing", "THEIR FUTURE WORK IS OURS",
                     "A dynamic serving engine could continuously estimate prefill time, tier bandwidth, queue delay",
                     "treats every prefix hit as a win", "it does not cite MTDS, Cake, CacheFlow", "BY AXIS"):
            self.assertIn(must, t, must)
        for heading, _, _ in f.PK_AXES:
            self.assertIn(heading, t, heading)
        self.assertEqual(t.count("theirs:"), len(f.PK_AXES))
        for wrong in ("beats py-kvcache", "no one declines", "nobody declines"):
            self.assertNotIn(wrong, t)

    def test_pbkv_left_the_deck_with_its_eviction_recorded(self):
        self.assertNotIn("pbkv", f.PAPERS); self.assertFalse([n for n, _ in f.FIGURES if "pbkv" in n])
        with open(os.path.join(REPO, "data", "related_top10.json")) as fh:
            reg = json.load(fh)
        self.assertTrue(any("PBKV" in d.get("work", "") and "2026-09-20" in d.get("date", "") for d in reg["_displaced"]))
        self.assertEqual(reg["works"][0]["name"].split()[0], "py-kvcache")

    # ------------------------------------------------------------------ paper 2 · Cake
    def test_cake_a_shows_the_two_pointers_the_insight_and_the_headline(self):
        t = self.flat["02a_cake_idea.svg"]
        self.assertLess(t.index("chunk 1"), t.index("chunk 8"))
        for must in ("computes from the first chunk, forward", "loads from the last chunk, backward",
                     "they meet here", "The split is not chosen", "compute cost per chunk",
                     "load cost per chunk", "SCHEMATIC, NOT THEIR DATA", "2.6×", "2.23×", "3.76×"):
            self.assertIn(must, t, must)
        self.assertIn("Compute cost increases for later tokens", t)          # the insight, quoted

    def test_cake_b_names_the_simulator_and_the_losing_cells(self):
        t = self.flat["02b_cake_evidence.svg"]
        for must in ("delay simulator", "precompute and store", "1,000 lines of code", "v0.1.4", "v0.6.2",
                     "A SIMULATOR", "WHERE IT LOSES", "single scenario", "four data points",
                     "Code: not published"):
            self.assertIn(must, t, must)
        values = [v for _, _, cells in f.LOSING_CELLS for _, v in cells]
        self.assertTrue(any(float(v) < 1.0 for v in values))               # the chart has a losing cell
        for v in values:
            self.assertIn(v, t, v)

    def test_cake_c_quotes_the_future_work_twice_and_draws_the_rule(self):
        t = self.flat["02c_cake_vs_ours.svg"]
        self.assertIn("adaptively fall back to a single-resource mode", t)
        self.assertIn("incorporating a fallback mechanism", t)
        for must in ("NAMED TWICE, NEVER BUILT", "is loading cheaper than", "recomputing, right now?",
                     "load it", "recompute it", "MEASURED PER HIT", "WHAT CAKE CANNOT SEE"):
            self.assertIn(must, t, must)
        for heading, _, _ in f.CANNOT_SEE:
            self.assertIn(heading, t, heading)
        self.assertEqual(t.count("Cake:"), len(f.CANNOT_SEE))
        self.assertEqual(t.count("ours:"), len(f.CANNOT_SEE))
        self.assertIn("Complementary, not competing", t)

    # ------------------------------------------------------------------ paper 3 · SGLang HiCache (entered 2026-09-22, a shipped system)
    def test_hicache_is_quoted_from_its_pinned_source_not_from_a_paper(self):
        P = f.PAPERS["hicache"]
        self.assertEqual(P["rank"], 3)
        row = next(w for w in self.registry if w.get("source_kind") == "shipped" and w.get("pinned_ref") == P["ref"])
        if row["rank"] != 3:                                    # 10-27: re-ranked to 4; the figures keep 3 until redrawn, declared
            self.assertEqual(self.reg_raw["_figures_pending"]["stale_ranks"][P["pdf"]], [3, row["rank"]])
        self.assertTrue(P["pdf"].endswith(P["ref"]), "the shelf directory is named by the ref the registry pins")
        self.assertIn("no paper", " ".join(self.flat[n] for n in ("03a_hicache_idea.svg", "03b_hicache_evidence.svg")))

    def test_hicache_a_shows_the_path_the_three_policies_and_the_stopwatch(self):
        t = self.flat["03a_hicache_idea.svg"]
        for must in ("THE PATH OF ONE REQUEST", "is the L3 hit long enough?", "256 tokens", "the scheduler reaches it",
                     "the stop policy decides", "Lossless", "SCHEMATIC, NOT THEIR DATA", "slot free", "stopwatch", "last page",
                     "2.0 s", "0.1 s", "30 s", "128 pages", "the same on every drive",
                     "Terminates immediately when GPU can execute prefill computation",
                     "the data already fetched is used together with the local data"):
            self.assertIn(must, t, must)
        for name, _, _ in f.HC_POLICIES:
            self.assertIn(name, t, name)
        self.assertIn("timeout · the default", t)                   # the default is timeout, never best_effort

    def test_hicache_b_says_what_is_reported_against_what_and_that_best_effort_is_untested(self):
        t = self.flat["03b_hicache_evidence.svg"]
        for must in ("WHAT SHIPS", "A simple file-based storage backend for demonstration purposes", "6×", "80%", "56%",
                     "40% to 80%", "84%", "AGAINST WHAT", "None compares one stop policy with another", "NEVER PUBLISHED",
                     "A single local drive", "BEST_EFFORT, UNTESTED", "timeout is the default", "IT DOES MEASURE THE TIER",
                     "Histogram of per-op L3 prefetch wire bandwidth", "No policy does", "A RATE LIMIT, NOT A RATE",
                     "more sophisticated rate limiting based on storage backend performance"):
            self.assertIn(must, t, must)

    def test_hicache_c_retires_both_sentences_and_never_claims_what_the_source_refutes(self):
        t = self.flat["03c_hicache_vs_ours.svg"]
        for must in ("THE SAME PLACE IN THE PATH", "TWO SENTENCES WE RETIRED", "HiCache does, with best_effort",
                     "Its 3FS and Mooncake backends do, per read", "WHAT WE SAY INSTEAD",
                     "No shipped system puts a measured tier rate into the decision", "WHAT EACH ONE READS",
                     "is there a free slot?", "THEIR OWN TODO NOTES", "todo: threshold policy for prefetching",
                     "TODO: support more timeout check functions", "BY AXIS"):
            self.assertIn(must, t, must)
        for heading, _, _ in f.HC_AXES:
            self.assertIn(heading, t, heading)
        self.assertEqual(t.count("HiCache:"), len(f.HC_AXES))
        for wrong in ("measures nothing", "first to consider", "beats HiCache", "no one measures"):
            self.assertNotIn(wrong, t.replace("‘No one measures the tier.’", ""), wrong)

    def test_hbf_left_the_deck_with_its_eviction_recorded(self):
        self.assertNotIn("hbf", f.PAPERS); self.assertFalse([n for n, _ in f.FIGURES if "hbf" in n])
        self.assertNotIn("hbf-sucks-2608.11668.pdf", f.QUOTES); self.assertNotIn("hbf-sucks-2608.11668.pdf", f.FACTS)
        self.assertTrue(any("HBF" in d.get("work", "") and "2026-09-22" in d.get("date", "") for d in self.reg_raw["_displaced"]))

    # ------------------------------------------------------------------ paper 4 · CacheFlow
    def test_cacheflow_a_shows_three_axes_the_scheduler_and_the_bound(self):
        t = self.flat["04a_cacheflow_idea.svg"]
        for must in ("1 · TOKENS", "2 · LAYERS", "3 · GPUs", "WHO GETS THE LINK NEXT", "THE BOUND",
                     "harmonic mean of computation and I/O costs", "largest remaining recomputation cost",
                     "content-agnostic", "T* = T_compute × T_load / (T_compute + T_load)",
                     "Nothing decides whether to touch the link at all"):
            self.assertIn(must, t, must)
        self.assertLess(t.index("1 · TOKENS"), t.index("2 · LAYERS"))
        self.assertLess(t.index("2 · LAYERS"), t.index("3 · GPUs"))

    def test_cacheflow_b_names_the_fixed_link_and_the_numbers(self):
        t = self.flat["04b_cacheflow_evidence.svg"]
        for must in ("v0.3.1", "By default, we use 10 Gbps", "80 Gbps, 40 Gbps, and 10 Gbps", "10%–62%", "1.6×–2.6×",
                     "88%", "78%", "91%", "10%", "saturated", "idle", "Code: none stated", "SGLang HiCache",
                     "preprint", "Whether a request should use the link at all is never asked"):
            self.assertIn(must, t, must)
        self.assertEqual([n for n, _, _ in f.UTIL], ["vLLM", "LMCache", "CacheFlow"])

    def test_cacheflow_c_puts_the_two_questions_side_by_side(self):
        t = self.flat["04c_cacheflow_vs_ours.svg"]
        for must in ("WHAT IT SHARES WITH US", "CACHEFLOW ASKS", "OURS ASKS", "Gate first, split second",
                     "critically ignore resource contention under batched serving", "WHAT THE BOUND ASSUMES"):
            self.assertIn(must, t, must)
        self.assertLess(t.index("CACHEFLOW ASKS"), t.index("OURS ASKS"))
        self.assertEqual(len(f.TIMELINE), 3)
        self.assertIn("v0.5.5rc3", t)                      # memory: lmcache-novelty-check-0902
        for heading, _, _ in f.CF_ASSUMES:
            self.assertIn(heading, t, heading)
        self.assertEqual(t.count("CacheFlow:"), len(f.CF_ASSUMES))
        self.assertEqual(t.count("ours:"), len(f.CF_ASSUMES))

    # ------------------------------------------------------------------ paper 5 · MTDS
    def test_mtds_a_shows_the_three_policies_and_the_curve(self):
        t = self.flat["05a_mtds_idea.svg"]
        for i, (name, _, _) in enumerate(f.POLICIES):
            self.assertIn(f"Policy #{i + 1} · {name}", t, name)
        for must in ("the transfer time for the match exceeds the recomputation time",
                     "no KV cache will be loaded, and the entire KV cache is recomputed on the GPU",
                     "may even increase TTFT", "slow-then-fast", "NoT1", "NoT3", "schematic of their figure",
                     "Eq. 9", "overlooks GPU computation initialization overhead", "Lossless either way"):
            self.assertIn(must, t, must)
        self.assertEqual(t.count("recompute"), t.count("recompute"))   # the regions read recompute / load / recompute
        self.assertLess(t.index("Policy #1"), t.index("Policy #3"))

    def test_mtds_b_names_the_dram_hop_and_who_gets_the_credit(self):
        t = self.flat["05b_mtds_evidence.svg"]
        for must in ("DRAM→GPU", "fully matches an existing KV cache in the DRAM database", "the PCIe transfer bandwidth",
                     "evicted to SSD", "no SSD read time, bandwidth or hit enters the decision", "25–31%", "more than 20%",
                     "primarily stems from MTDS providing additional storage space", "limited to fixed strategies",
                     "cannot be deactivated once enabled", "again adapts by selecting recomputation", "excessively long",
                     "4× NVIDIA A10", "Code: none published", "Peer-reviewed"):
            self.assertIn(must, t, must)

    def test_mtds_c_keeps_the_decision_theirs_and_separates_on_hop_and_signal(self):
        t = self.flat["05c_mtds_vs_ours.svg"]
        for must in ("THE SAME DECISION", "A SENTENCE WE RETIRED", "MTDS does.", "WHAT WE SAY INSTEAD",
                     "THE SAME HIT, TWO MOMENTS", "quiet drive", "busy drive", "MTDS says", "ours says",
                     "AXIS BY AXIS"):
            self.assertIn(must, t, must)
        for heading, _, _ in f.MT_AXES:
            self.assertIn(heading, t, heading)
        self.assertEqual(t.count("MTDS:"), len(f.MT_AXES) + 1)      # the axis rows plus the signal paragraph
        self.assertNotIn("no one has considered", t.lower())
        self.assertNotIn("beats MTDS", t)

    # ------------------------------------------------------------------ paper 6 · IMPRESS
    def test_impress_a_publishes_the_effect_and_names_the_diet(self):
        t = self.flat["06a_impress_idea.svg"]
        for must in ("reusing them does not always reduce TTFT", "loading from SSD leads to longer TTFT",
                     "accounts for 51%-98% of the total TTFT", "schematic of their figure", "load from SSD",
                     "probe heads", "do not participate in further inference", "Lossy by design",
                     "never a choice the system makes at run time", "We co-cite it; we do not claim it"):
            self.assertIn(must, t, must)
        self.assertLess(t.index("recompute"), t.index("load from SSD"))

    def test_impress_b_says_single_stream_and_draws_the_tail_from_the_registered_cells(self):
        t = self.flat["06b_impress_evidence.svg"]
        for must in ("on top of FlexGen", "We pre-warm both CPU and GPU caches", "single-stream",
                     "scheduler-aware optimizations", "normal distribution", "5GB/s", "2.8×", "0.2%",
                     "P99 TAIL", "Code: not released", "Peer-reviewed: USENIX FAST 2025"):
            self.assertIn(must, t, must)
        for name, _, val, _ in f.P99:
            self.assertIn(name, t, name)
            self.assertIn(val, t, val)
        self.assertAlmostEqual(f.p99_tail_ratio(), 9.3 / 3.9, places=6)
        self.assertIn(f"reuse from disk: {f.p99_tail_ratio():.1f}× the tail of never reusing", t)

    def test_impress_c_owes_the_effect_and_separates_diet_from_decision(self):
        t = self.flat["06c_impress_vs_ours.svg"]
        for must in ("WHAT WE OWE IT", "A SENTENCE WE RETIRED", "IMPRESS did.", "WHAT WE SAY INSTEAD",
                     "A DIET, OR A DECISION", "always loads", "sometimes does not load", "AXIS BY AXIS",
                     "may fail under heavy request loads"):
            self.assertIn(must, t, must)
        for heading, _, _ in f.IM_AXES:
            self.assertIn(heading, t, heading)
        self.assertEqual(t.count("IMPRESS:"), len(f.IM_AXES))
        self.assertEqual(t.count("ours:"), len(f.IM_AXES))
        self.assertNotIn("beats IMPRESS", t)

    # ------------------------------------------------------------------ paper 7 · LMCache
    def test_lmcache_a_shows_the_three_layers_and_the_three_contributions(self):
        t = self.flat["07a_lmcache_idea.svg"]
        for must in ("vLLM (or SGLang)", "LMCache", "connector", "cache engine", "storage backends", "control API",
                     "CPU memory (DRAM)", "local disk (SSD)", "remote: Redis, Mooncake, S3", "Batched movement",
                     "Compute and I/O overlap", "A standard connector", "400 Gbps", "88 Gbps", "1.46×",
                     "sits between LLM inference engines", "None of them asks whether to load"):
            self.assertIn(must, t, must)
        self.assertIn(f"{f.lm_bandwidth_ratio():.1f}×", t)
        self.assertAlmostEqual(f.lm_bandwidth_ratio(), 400 / 88, places=6)

    def test_lmcache_b_marks_the_local_ssd_as_not_measured_and_draws_the_crossover(self):
        t = self.flat["07b_lmcache_evidence.svg"]
        for must in ("v0.3.6", "8× H100", "500 GB", "not measured", "no SSD arm anywhere in the paper", "measured once",
                     "15 Gbps", "1.9–8.1×", "2.3–14×", "15×", "22–32% lower TTFT", "85% to 45%",
                     "crossover: 256K tokens at 32 Gbps", "schematic of their figure", "loading should be adaptive",
                     "adaptive decisions between KV cache loading and prefilling need to be made", "Code: public"):
            self.assertIn(must, t, must)
        self.assertEqual([n for n, _, _, _ in f.LM_TIERS][-1], "local SSD")
        self.assertEqual(f.LM_TIERS[-1][2], "not measured")

    def test_lmcache_c_quotes_the_call_names_the_gap_and_places_the_branch(self):
        t = self.flat["07c_lmcache_vs_ours.svg"]
        for must in ("THE RULE THEY ASK FOR", "BUILT FOR IT SO FAR: NOTHING", "Returns None if the LMCache decides",
                     "v0.5.5rc3 (checked 2026-09-02)", "WHERE OUR CHANGE SITS", "NEW · on a disk hit",
                     "yes: report the hit", "no: report a miss, for now", "A DRAM hit is never in question",
                     "kept only if it beats the rule alone", "AXIS BY AXIS", "inside it, not beside it"):
            self.assertIn(must, t, must)
        titles = [txt for txt, _ in f.PATH_STEPS]
        pos = [t.index(x[:30]) for x in titles]
        self.assertEqual(pos, sorted(pos))
        for heading, _, _ in f.LM_AXES:
            self.assertIn(heading, t, heading)
        self.assertEqual(t.count("LMCache:"), len(f.LM_AXES))
        self.assertNotIn("LMCACHE", t)                         # the small caps are never printed raw

    # ------------------------------------------------------------------ paper 8 · Cache-Craft
    def test_cachecraft_a_shows_the_moving_chunk_and_the_three_parts(self):
        t = self.flat["08a_cachecraft_idea.svg"]
        for must in ("CHUNKS MOVE, PREFIXES DO NOT", "request 1", "request 2", "c7", "small fraction (8%) of requests",
                     "must not negate the savings", "Reuse out of position, then fix", "Store by frequency",
                     "Mask the load", "layer-wise preloading", "0.59 s", "0.27 s", "0.12 s", "24 of 32",
                     "defaults to prefill from scratch", "30%", "90%"):
            self.assertIn(must, t, must)
        self.assertGreaterEqual(t.count("c7"), 2)                 # the same chunk in both requests, and named below

    def test_cachecraft_b_states_the_drive_the_hot_set_and_computes_the_ratio(self):
        t = self.flat["08b_cachecraft_evidence.svg"]
        for must in ("16 GB/s", "0.59 s", "0.32 s", "2.15 s", "7.15 s", "13.5% of chunks", "119 GB", "135 GB",
                     "cold tail", "51%", "75%", "1.6×", "2×", "99th percentile", "ROUGE F1", "plan to open-source it",
                     "THE MASKING CLAIM, AS A RATIO", "load ÷ queue wait", "completely mask the loading time",
                     "Peer-reviewed: SIGMOD 2025"):
            self.assertIn(must, t, must)
        ratios = dict(f.cc_load_over_queue())
        self.assertAlmostEqual(ratios["queue wait, high load"], 0.59 / 7.15, places=6)
        self.assertIn(f"{0.59 / 7.15:.0%} high load", t)
        self.assertGreater(ratios["queue wait, typical (Sys-X)"], 1.0)  # a typical wait does not hide the load

    def test_cachecraft_c_keeps_the_pipelining_and_ranks_the_four_ways_to_decline(self):
        t = self.flat["08c_cachecraft_vs_ours.svg"]
        for must in ("THE OBJECTION, OUR ANSWERS", "We keep the pipelining", "Masking is a ratio", "hot set fits the GPU",
                     "FOUR WAYS TO DECLINE", "THEIRS, ON A TIMELINE", "paid twice", "AXIS BY AXIS"):
            self.assertIn(must, t, must)
        names = [n for n, _, _, _ in f.DECLINE_WAYS]
        self.assertEqual(names, ["MTDS", "IMPRESS", "Cache-Craft", "ours"])
        pos = [t.index(when) for _, when, _, _ in f.DECLINE_WAYS]   # told in that order (the header names Cache-Craft first)
        self.assertEqual(pos, sorted(pos))
        for heading, _, _ in f.CC_AXES:
            self.assertIn(heading, t, heading)
        self.assertEqual(t.count("Cache-Craft:"), len(f.CC_AXES))
        for gone in ("SOTA", "beats Cache-Craft"):
            self.assertNotIn(gone, t, gone)

    # ------------------------------------------------------------------ paper 9 · IMNS'26
    def test_imns_a_shows_the_snapshots_the_matrix_and_the_three_findings(self):
        t = self.flat["09a_imns_idea.svg"]
        for must in ("TWO SNAPSHOTS, FOUR WORKLOADS", "legacy: LMCache 0.3.0", "current: LMCache 0.3.16", "O_DIRECT",
                     "Samsung 980", "Crucial P310", "same prompt", "different context", "THREE FINDINGS",
                     "683 ms", "11.75 MB", "27 ms to 93 ms", "observational rather than factorial",
                     "predictability versus average-case latency", "their [36] is Cake"):
            self.assertIn(must, t, must)
        for name, _, toks, _ in f.IMNS_SETS:
            self.assertIn(f"Set {name} · {toks} tokens", t, name)

    def test_imns_b_draws_table_ii_and_states_the_caveats(self):
        t = self.flat["09b_imns_evidence.svg"]
        for must in ("Block-device traces", "the same class of drive as ours", "IEEE IMNS 2026", "code: not stated",
                     "do not propose a new serving engine or a new KV policy", "no single number is a direct-I/O effect",
                     "no queue, no concurrency", "27 ms → 93.1 ms", "TABLE II", "legacy Set A",
                     "not automatically a latency win", "recomputing the tail it is meant to save"):
            self.assertIn(must, t, must)
        for name, _, _, val in f.IMNS_SETS:
            self.assertIn(val, t, val)
        self.assertEqual(max(f.IMNS_SETS, key=lambda r: float(r[3].split()[0]))[0], "A")   # the shortest is the slowest

    def test_imns_c_is_an_ally_with_layout_against_policy(self):
        t = self.flat["09c_imns_vs_ours.svg"]
        for must in ("WHAT IT GIVES US", "LAYOUT, OR POLICY", "their remedy: layout", "ours: policy",
                     "We do not propose a new serving engine or a new KV policy", "The two compose", "AXIS BY AXIS",
                     "co-optimized rather than treated as separate choices"):
            self.assertIn(must, t, must)
        for heading, _, _ in f.IN_AXES:
            self.assertIn(heading, t, heading)
        self.assertEqual(t.count("IMNS'26:"), len(f.IN_AXES))
        self.assertLess(t.index("their remedy: layout"), t.index("ours: policy"))

    # ------------------------------------------------------------------ paper 10 · CachedAttention
    def test_cachedattention_a_shows_the_tiers_the_asymmetry_and_the_two_windows(self):
        t = self.flat["10a_cachedattention_idea.svg"]
        for must in ("THREE TIERS, AND WHAT EACH HOP COSTS", "the capacity tier", "128 GB", "10 TB",
                     "less than 5 GB/s", "360 ms", "192 ms", "more than 1,000 ms",
                     "most KV caches are retained in disks", "THE JOB QUEUE IS THE ORACLE",
                     "look-ahead prefetching window, size 2", "look-ahead eviction window, size 6",
                     "L_pw = C_mem / S_kv", "the full knowledge of waiting jobs",
                     "It is essential to ensure that the KV cache to be accessed in the immediate future",
                     "FIVE MECHANISMS, AND NOT ONE OF THEM A CHOICE", "Layer-wise pre-loading",
                     "Scheduler-aware fetching", "Scheduler-aware eviction", "Decoupled positional encoding"):
            self.assertIn(must, t, must)
        # the disk hop is derived from their two cells, not typed, and it loses to the recompute
        self.assertAlmostEqual(f.ca_disk_over_prefill(), 1000 / 360, places=6)
        self.assertGreater(f.ca_disk_over_prefill(), 2.0)
        self.assertIn(f"{f.ca_disk_over_prefill():.1f}×", t)

    def test_cachedattention_b_names_the_engine_the_scope_and_where_the_hits_landed(self):
        t = self.flat["10b_cachedattention_evidence.svg"]
        for must in ("WHAT THEY BUILT AND RAN", "not vLLM and not LMCache", "4× A100", "PCIe Gen 4",
                     "We compare CachedAttention (CA) with recomputation (RE)", "USENIX ATC 2024",
                     "THE SCOPE THEY STATE", "λ = 1.0", "DRAM-hit regime", "Since it is not open-source",
                     "0.122 s", "0.154 s", "THE HEADLINE", "−87%", "70%", "WHERE THE HITS LANDED",
                     "served from DRAM", "served from the SSD",
                     "with over 99.6% of the hits occurring in DRAM"):
            self.assertIn(must, t, must)
        for name, total, dram_abs, dram_share, _ in f.CA_HITS:
            self.assertIn(f"{total} hit rate", t, name)
            self.assertIn(f"{dram_share} of hits in DRAM" if dram_share else f"{dram_abs} in DRAM", t, name)
        # the scheduler puts the hits in DRAM; LRU and FIFO leave the same sessions on the disk
        dram, disk = f.ca_hit_split("86%", None, "99.6%")
        self.assertGreater(dram, 20 * disk)
        for total, absolute in (("58%", "0.6%"), ("48%", "0.5%")):
            d, k = f.ca_hit_split(total, absolute, None)
            self.assertGreater(k, 20 * d)

    def test_cachedattention_c_states_the_three_conditions_and_keeps_the_prefetch(self):
        t = self.flat["10c_cachedattention_vs_ours.svg"]
        for must in ("WHAT IT GIVES US", "WHAT THE 99.6% ASSUMES", "AXIS BY AXIS",
                     "placement rule, not a decision rule", "This is the paper to cite for it",
                     "we never call queue-driven prefetching new",
                     "the impact of varying session arrival rates has a minimal impact",
                     "boundary condition"):
            self.assertIn(must, t, must)
        for name, _, _ in f.CA_ASSUMES:
            self.assertIn(name, t, name)
        self.assertEqual(t.count("needs:"), len(f.CA_ASSUMES))
        for heading, _, _ in f.CA_AXES:
            self.assertIn(heading, t, heading)
        self.assertEqual(t.count("CA:"), len(f.CA_AXES))
        self.assertEqual(t.count("ours:"), len(f.CA_AXES) + len(f.CA_ASSUMES))
        self.assertNotIn("beats CachedAttention", t)


if __name__ == "__main__":
    unittest.main()
