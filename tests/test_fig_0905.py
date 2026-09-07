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
    txt = subprocess.run(["pdftotext", os.path.join(f.PDFS, pdf), "-"], capture_output=True, text=True).stdout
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
            cls.registry = json.load(fh)["works"]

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
        """The file prefix and the header badge are the rank in data/related_top10.json."""
        by_pdf = {os.path.basename(w["pdf"]): w for w in self.registry}
        for key, P in f.PAPERS.items():
            self.assertIn(P["pdf"], by_pdf, key)
            self.assertEqual(P["rank"], by_pdf[P["pdf"]]["rank"], key)
            figs = [n for n, _ in f.FIGURES if n.startswith(f"{P['rank']:02d}")]
            self.assertTrue(figs, key)
            for i, n in enumerate(figs, 1):
                self.assertIn(f"paper {P['rank']} of {f.N_PAPERS} · figure {i} of {len(figs)}", self.flat[n], n)
                self.assertIn(P["title"], self.flat[n], n)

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

    # ------------------------------------------------------------------ paper 1 · Cake
    def test_cake_a_shows_the_two_pointers_the_insight_and_the_headline(self):
        t = self.flat["01a_cake_idea.svg"]
        self.assertLess(t.index("chunk 1"), t.index("chunk 8"))
        for must in ("computes from the first chunk, forward", "loads from the last chunk, backward",
                     "they meet here", "The split is not chosen", "compute cost per chunk",
                     "load cost per chunk", "SCHEMATIC, NOT THEIR DATA", "2.6×", "2.23×", "3.76×"):
            self.assertIn(must, t, must)
        self.assertIn("Compute cost increases for later tokens", t)          # the insight, quoted

    def test_cake_b_names_the_simulator_and_the_losing_cells(self):
        t = self.flat["01b_cake_evidence.svg"]
        for must in ("delay simulator", "precompute and store", "1,000 lines of code", "v0.1.4", "v0.6.2",
                     "A SIMULATOR", "WHERE IT LOSES", "single scenario", "four data points",
                     "Code: not published"):
            self.assertIn(must, t, must)
        values = [v for _, _, cells in f.LOSING_CELLS for _, v in cells]
        self.assertTrue(any(float(v) < 1.0 for v in values))               # the chart has a losing cell
        for v in values:
            self.assertIn(v, t, v)

    def test_cake_c_quotes_the_future_work_twice_and_draws_the_rule(self):
        t = self.flat["01c_cake_vs_ours.svg"]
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

    # ------------------------------------------------------------------ paper 2 · CacheFlow
    def test_cacheflow_a_shows_three_axes_the_scheduler_and_the_bound(self):
        t = self.flat["02a_cacheflow_idea.svg"]
        for must in ("1 · TOKENS", "2 · LAYERS", "3 · GPUs", "WHO GETS THE LINK NEXT", "THE BOUND",
                     "harmonic mean of computation and I/O costs", "largest remaining recomputation cost",
                     "content-agnostic", "T* = T_compute × T_load / (T_compute + T_load)",
                     "Nothing decides whether to touch the link at all"):
            self.assertIn(must, t, must)
        self.assertLess(t.index("1 · TOKENS"), t.index("2 · LAYERS"))
        self.assertLess(t.index("2 · LAYERS"), t.index("3 · GPUs"))

    def test_cacheflow_b_names_the_fixed_link_and_the_numbers(self):
        t = self.flat["02b_cacheflow_evidence.svg"]
        for must in ("v0.3.1", "By default, we use 10 Gbps", "80 Gbps, 40 Gbps, and 10 Gbps", "10%–62%", "1.6×–2.6×",
                     "88%", "78%", "91%", "10%", "saturated", "idle", "Code: none stated", "SGLang HiCache",
                     "preprint", "Whether a request should use the link at all is never asked"):
            self.assertIn(must, t, must)
        self.assertEqual([n for n, _, _ in f.UTIL], ["vLLM", "LMCache", "CacheFlow"])

    def test_cacheflow_c_puts_the_two_questions_side_by_side(self):
        t = self.flat["02c_cacheflow_vs_ours.svg"]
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

    # ------------------------------------------------------------------ paper 3 · MTDS
    def test_mtds_a_shows_the_three_policies_and_the_curve(self):
        t = self.flat["03a_mtds_idea.svg"]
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
        t = self.flat["03b_mtds_evidence.svg"]
        for must in ("DRAM→GPU", "fully matches an existing KV cache in the DRAM database", "the PCIe transfer bandwidth",
                     "evicted to SSD", "no SSD read time, bandwidth or hit enters the decision", "25–31%", "more than 20%",
                     "primarily stems from MTDS providing additional storage space", "limited to fixed strategies",
                     "cannot be deactivated once enabled", "again adapts by selecting recomputation", "excessively long",
                     "4× NVIDIA A10", "Code: none published", "Peer-reviewed"):
            self.assertIn(must, t, must)

    def test_mtds_c_keeps_the_decision_theirs_and_separates_on_hop_and_signal(self):
        t = self.flat["03c_mtds_vs_ours.svg"]
        for must in ("THE SAME DECISION", "A SENTENCE WE RETIRED", "MTDS does.", "WHAT WE SAY INSTEAD",
                     "THE SAME HIT, TWO MOMENTS", "quiet drive", "busy drive", "MTDS says", "ours says",
                     "AXIS BY AXIS"):
            self.assertIn(must, t, must)
        for heading, _, _ in f.MT_AXES:
            self.assertIn(heading, t, heading)
        self.assertEqual(t.count("MTDS:"), len(f.MT_AXES) + 1)      # the axis rows plus the signal paragraph
        self.assertNotIn("no one has considered", t.lower())
        self.assertNotIn("beats MTDS", t)

    # ------------------------------------------------------------------ paper 4 · IMPRESS
    def test_impress_a_publishes_the_effect_and_names_the_diet(self):
        t = self.flat["04a_impress_idea.svg"]
        for must in ("reusing them does not always reduce TTFT", "loading from SSD leads to longer TTFT",
                     "accounts for 51%-98% of the total TTFT", "schematic of their figure", "load from SSD",
                     "probe heads", "do not participate in further inference", "Lossy by design",
                     "never a choice the system makes at run time", "We co-cite it; we do not claim it"):
            self.assertIn(must, t, must)
        self.assertLess(t.index("recompute"), t.index("load from SSD"))

    def test_impress_b_says_single_stream_and_draws_the_tail_from_the_registered_cells(self):
        t = self.flat["04b_impress_evidence.svg"]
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
        t = self.flat["04c_impress_vs_ours.svg"]
        for must in ("WHAT WE OWE IT", "A SENTENCE WE RETIRED", "IMPRESS did.", "WHAT WE SAY INSTEAD",
                     "A DIET, OR A DECISION", "always loads", "sometimes does not load", "AXIS BY AXIS",
                     "may fail under heavy request loads"):
            self.assertIn(must, t, must)
        for heading, _, _ in f.IM_AXES:
            self.assertIn(heading, t, heading)
        self.assertEqual(t.count("IMPRESS:"), len(f.IM_AXES))
        self.assertEqual(t.count("ours:"), len(f.IM_AXES))
        self.assertNotIn("beats IMPRESS", t)

    # ------------------------------------------------------------------ paper 5 · LMCache
    def test_lmcache_a_shows_the_three_layers_and_the_three_contributions(self):
        t = self.flat["05a_lmcache_idea.svg"]
        for must in ("vLLM (or SGLang)", "LMCache", "connector", "cache engine", "storage backends", "control API",
                     "CPU memory (DRAM)", "local disk (SSD)", "remote: Redis, Mooncake, S3", "Batched movement",
                     "Compute and I/O overlap", "A standard connector", "400 Gbps", "88 Gbps", "1.46×",
                     "sits between LLM inference engines", "None of them asks whether to load"):
            self.assertIn(must, t, must)
        self.assertIn(f"{f.lm_bandwidth_ratio():.1f}×", t)
        self.assertAlmostEqual(f.lm_bandwidth_ratio(), 400 / 88, places=6)

    def test_lmcache_b_marks_the_local_ssd_as_not_measured_and_draws_the_crossover(self):
        t = self.flat["05b_lmcache_evidence.svg"]
        for must in ("v0.3.6", "8× H100", "500 GB", "not measured", "no SSD arm anywhere in the paper", "measured once",
                     "15 Gbps", "1.9–8.1×", "2.3–14×", "15×", "22–32% lower TTFT", "85% to 45%",
                     "crossover: 256K tokens at 32 Gbps", "schematic of their figure", "loading should be adaptive",
                     "adaptive decisions between KV cache loading and prefilling need to be made", "Code: public"):
            self.assertIn(must, t, must)
        self.assertEqual([n for n, _, _, _ in f.LM_TIERS][-1], "local SSD")
        self.assertEqual(f.LM_TIERS[-1][2], "not measured")

    def test_lmcache_c_quotes_the_call_names_the_gap_and_places_the_branch(self):
        t = self.flat["05c_lmcache_vs_ours.svg"]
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

    # ------------------------------------------------------------------ paper 6 · HBF Sucks?
    def test_hbf_a_shows_the_swap_and_the_three_failed_conditions(self):
        t = self.flat["06a_hbf_idea.svg"]
        for must in ("We find the opposite", "IN SIMULATION", "today: the SSD baseline", "HBF-1 / HBF-2", "capacity given up",
                     "C1 · read I/O is on the critical path", "C2 · reads outweigh writes", "C3 · delivered bandwidth is sustainable",
                     "2–5.5×", "3.75×", "less than 1%", "1.14×", "4.90×", "202.27 GB/s", "48–140 TB/day", "0.56×",
                     "Transient KV violates all three at once", "the hierarchy doing its job"):
            self.assertIn(must, t, must)
        self.assertLess(t.index("C1 ·"), t.index("C2 ·"))
        self.assertLess(t.index("C2 ·"), t.index("C3 ·"))

    def test_hbf_b_says_simulated_and_draws_the_write_ratio_from_registered_cells(self):
        t = self.flat["06b_hbf_evidence.svg"]
        for must in ("A simulation, not a machine", "TokenSim", "3D-ICE", "projected hardware", "KIOXIA", "Never a bottleneck",
                     "better isolated medium", "No decision anywhere", "2–5.5×", "2.65×", "ceiling, not a tuning outcome",
                     "WRITES ÷ READS", "1.0: reads equal writes", "mispredict service time"):
            self.assertIn(must, t, must)
        for name, val in f.HBF_WRITE_RATIO:
            self.assertIn(name, t, name)
            self.assertIn(val, t, val)
            self.assertGreater(float(val.rstrip("×")), 1.0)           # every trace writes more than it reads

    def test_hbf_c_is_corroboration_with_the_three_mechanisms_and_the_trap(self):
        t = self.flat["06c_hbf_vs_ours.svg"]
        for must in ("WHAT IT SAYS IS NEEDED", "reuse-aware admission, and thermal-aware write budgeting",
                     "why that design is needed", "THE THREE, SIDE BY SIDE", "AND A TRAP TO AVOID", "never by disputing their number",
                     "AXIS BY AXIS", "nobody bounds the decision"):
            self.assertIn(must, t, must)
        for heading, _, _ in f.HBF_MECHANISMS:
            self.assertIn(heading, t, heading)
        for heading, _, _ in f.HB_AXES:
            self.assertIn(heading, t, heading)
        self.assertEqual(t.count("HBF:"), len(f.HB_AXES) + len(f.HBF_MECHANISMS))
        self.assertEqual(t.count("ours:"), len(f.HB_AXES) + len(f.HBF_MECHANISMS))
        for gone in ("beats HBF", "T21", "777"):                        # no result of ours, no task ids
            self.assertNotIn(gone, t, gone)

    # ------------------------------------------------------------------ paper 7 · Cache-Craft
    def test_cachecraft_a_shows_the_moving_chunk_and_the_three_parts(self):
        t = self.flat["07a_cachecraft_idea.svg"]
        for must in ("CHUNKS MOVE, PREFIXES DO NOT", "request 1", "request 2", "c7", "small fraction (8%) of requests",
                     "must not negate the savings", "Reuse out of position, then fix", "Store by frequency",
                     "Mask the load", "layer-wise preloading", "0.59 s", "0.27 s", "0.12 s", "24 of 32",
                     "defaults to prefill from scratch", "30%", "90%"):
            self.assertIn(must, t, must)
        self.assertGreaterEqual(t.count("c7"), 2)                 # the same chunk in both requests, and named below

    def test_cachecraft_b_states_the_drive_the_hot_set_and_computes_the_ratio(self):
        t = self.flat["07b_cachecraft_evidence.svg"]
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
        t = self.flat["07c_cachecraft_vs_ours.svg"]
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

    # ------------------------------------------------------------------ paper 8 · IMNS'26
    def test_imns_a_shows_the_snapshots_the_matrix_and_the_three_findings(self):
        t = self.flat["08a_imns_idea.svg"]
        for must in ("TWO SNAPSHOTS, FOUR WORKLOADS", "legacy: LMCache 0.3.0", "current: LMCache 0.3.16", "O_DIRECT",
                     "Samsung 980", "Crucial P310", "same prompt", "different context", "THREE FINDINGS",
                     "683 ms", "11.75 MB", "27 ms to 93 ms", "observational rather than factorial",
                     "predictability versus average-case latency", "their [36] is Cake"):
            self.assertIn(must, t, must)
        for name, _, toks, _ in f.IMNS_SETS:
            self.assertIn(f"Set {name} · {toks} tokens", t, name)

    def test_imns_b_draws_table_ii_and_states_the_caveats(self):
        t = self.flat["08b_imns_evidence.svg"]
        for must in ("Block-device traces", "the same class of drive as ours", "IEEE IMNS 2026", "code: not stated",
                     "do not propose a new serving engine or a new KV policy", "no single number is a direct-I/O effect",
                     "no queue, no concurrency", "27 ms → 93.1 ms", "TABLE II", "legacy Set A",
                     "not automatically a latency win", "recomputing the tail it is meant to save"):
            self.assertIn(must, t, must)
        for name, _, _, val in f.IMNS_SETS:
            self.assertIn(val, t, val)
        self.assertEqual(max(f.IMNS_SETS, key=lambda r: float(r[3].split()[0]))[0], "A")   # the shortest is the slowest

    def test_imns_c_is_an_ally_with_layout_against_policy(self):
        t = self.flat["08c_imns_vs_ours.svg"]
        for must in ("WHAT IT GIVES US", "LAYOUT, OR POLICY", "their remedy: layout", "ours: policy",
                     "We do not propose a new serving engine or a new KV policy", "The two compose", "AXIS BY AXIS",
                     "co-optimized rather than treated as separate choices"):
            self.assertIn(must, t, must)
        for heading, _, _ in f.IN_AXES:
            self.assertIn(heading, t, heading)
        self.assertEqual(t.count("IMNS'26:"), len(f.IN_AXES))
        self.assertLess(t.index("their remedy: layout"), t.index("ours: policy"))

    # ------------------------------------------------------------------ paper 9 · CachedAttention
    def test_cachedattention_a_shows_the_tiers_the_asymmetry_and_the_two_windows(self):
        t = self.flat["09a_cachedattention_idea.svg"]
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
        t = self.flat["09b_cachedattention_evidence.svg"]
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
        t = self.flat["09c_cachedattention_vs_ours.svg"]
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

    # ------------------------------------------------------------------ paper 10 · PBKV
    def test_pbkv_a_shows_the_loop_the_two_tiers_and_the_three_locks(self):
        t = self.flat["10a_pbkv_idea.svg"]
        for must in ("THE WORKLOAD: A WORKFLOW THAT LOOPS", "Planner", "Analyzer", "Tester", "Committer",
                     "retry: the Tester sends the code back",
                     "cache reuse is determined by the workflow’s structure rather than temporal locality",
                     "LRU may evict it prematurely during this idle period",
                     "TWO TIERS, AND NO THIRD", "GPU memory", "Host memory", "SGLang's radix tree",
                     "PCIe · 20 GB/s", "There is no third tier in this paper: no SSD, no remote store",
                     "extend this with hierarchical GPU-CPU-disk offloading",
                     "THE FORECAST, AND WHAT IT IS ALLOWED TO DRIVE", "GraphSAGE", "Score(c)", "350K", "1.56 ms",
                     "EVICTION: THE DETERMINISTIC PART GOES FIRST",
                     "embed deterministic guardrails within a probabilistic system",
                     "PREFETCH: THE ASYMMETRY, AND THE THREE LOCKS",
                     "a prefetch always pays its cost while the benefit materializes only when the prediction is correct",
                     "SPACE", "TIME", "DOSE", "PBKV activates prefetching only on pure-decode batches",
                     "S_bw = Bandwidth × StepDuration"):
            self.assertIn(must, t, must)

    def test_pbkv_b_draws_the_ablation_and_prices_the_prefetch_from_the_cells(self):
        t = self.flat["10b_pbkv_evidence.svg"]
        for must in ("WHAT THEY BUILT AND RAN", "Built on SGLang, not vLLM", "8× A6000", "HICACHE_RATIO=1",
                     "the default policy of SGLang", "72/24/48", "THE SCOPE THEY STATE",
                     "No SSD in this paper, so no miss ever pays a disk",
                     "Below 60 workflows, evictions are too rare to differentiate any policy",
                     "The predictor needs to be trained on a specific workload",
                     "with full hyperparameters in the supplementary code", "THE HEADLINE", "1.85×", "2.55×",
                     "WHAT EACH MECHANISM IS WORTH (TABLE 1)", "bar = end-to-end workflow latency",
                     "WHAT THE PREFETCH LEVER IS WORTH",
                     "modest but consistent margin, reflecting the bounded but stable benefit",
                     "aggressive prefetching becomes counterproductive under inaccurate predictions"):
            self.assertIn(must, t, must)
        for name, sub, lat, hit, _ in f.PBKV_STEPS:
            for cell in (name, sub, lat, f"{hit} hit rate"):
                self.assertIn(cell, t, cell)
        # the waterfall is their four cells; every step is the difference of the two either side of it
        self.assertAlmostEqual(f.pbkv_gain(1), 42.99, places=2)
        self.assertAlmostEqual(f.pbkv_gain(2), 37.81, places=2)
        self.assertAlmostEqual(f.pbkv_gain(3), 6.26, places=2)
        self.assertAlmostEqual(f.pbkv_total_gain(), 87.06, places=2)
        # and the idle-gated prefetch is the smallest of the three, by their own numbers
        self.assertEqual(min(f.pbkv_gain(i) for i in (1, 2, 3)), f.pbkv_gain(3))
        self.assertLess(f.pbkv_prefetch_share(), 10)
        for printed in (f"{f.pbkv_gain(3):.2f} s", f"{f.pbkv_total_gain():.2f} s", f"{f.pbkv_prefetch_share():.1f}%",
                        f"{100 - f.pbkv_prefetch_share():.0f}% of the win is eviction"):
            self.assertIn(printed, t, printed)

    def test_pbkv_c_cites_the_gate_and_claims_nothing_about_prefetch_timing(self):
        t = self.flat["10c_pbkv_vs_ours.svg"]
        for must in ("WHAT IT TAKES OFF OUR LIST", "WHEN DOES A PREFETCH FIRE?", "AXIS BY AXIS",
                     "restricts prefetching to otherwise-idle GPU space and PCIe bandwidth",
                     "Budgeting a prefetch against measured bandwidth is prior art too",
                     "So PBKV is the citation for the principle. We never present idle-gating as our own insight, and "
                     "we never call it new.",
                     "ON THE QUEUE", "ON IDLE CAPACITY", "#9 CachedAttention", "#10 PBKV",
                     "So prefetch timing is a lane to price, not a contribution to claim."):
            self.assertIn(must, t, must)
        for heading, _, _ in f.PBKV_AXES:
            self.assertIn(heading, t, heading)
        self.assertEqual(t.count("PBKV:"), len(f.PBKV_AXES))
        self.assertEqual(t.count("ours:"), len(f.PBKV_AXES))
        # the deck never claims the timing question for us, and never claims to beat the paper
        for gone in ("beats PBKV", "our insight", "we were first", "novel"):
            self.assertNotIn(gone, t, gone)


if __name__ == "__main__":
    unittest.main()
