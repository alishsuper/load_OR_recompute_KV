"""The Mon 2026-09-14 meeting deck (tools/fig_0914.py, slides/09142026): thirteen figures, one per slide.

Three things are pinned here. (1) PROVENANCE: every mean and p99 in a result table is read out of the banked
arm file in results/prefetch_ceiling/ at build time, and every paired delta is registered in FACTS with the
register field it comes from, which this test greps. (2) NOTHING PENDING: as of the final handout
(09-13 18:50) every arm on the deck is banked, so no figure may still say running, queued or tonight. (3) THE WORDING RULES from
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
    """'tasks[T76].result' in data/task_queue.json; 'claims.C11.claim'; 'risks[16].risk'; or a banked note's whole text
    (results/notes/*.md, path 'text') for the device counters that only the note carries."""
    with open(os.path.join(REPO, file)) as fh:
        if file.endswith(".md"):
            return fh.read()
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
        cls.path = {n: os.path.join(cls.out, "svg", n) for n, _ in f.FIGURES + f.EXTRA}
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
        want = sorted(n[:-4] for n, _ in f.FIGURES + f.EXTRA)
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
        for name, _ in f.FIGURES + f.EXTRA:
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

    # ------------------------------------------------------------------ nothing pending (final handout, 09-13)
    def test_every_cell_is_banked_and_nothing_still_reads_as_pending(self):
        # the 09-12 status words (slide 2's "what is queued ahead" is about the device, not about an arm)
        for word in ("PENDING", "RUNNING", "BUILT, QUEUED", "TONIGHT", "tonight", "Running now", "ONLY IF T89", "T86, today"):
            self.assertNotIn(word, self.all, word)
        self.assertNotIn("falsifier", self.all.lower())      # the user's word is "fails if"
        c = self.fig(12)
        for task in ("T86", "T87", "T88"):
            self.assertIn(task, c)
        self.assertIn("NULL, AS REGISTERED", c)               # T86 is a registered null, and says so
        self.assertIn("+30 and +62 ms", c)
        self.assertIn("−1,671 ± 45", c)
        self.assertIn(f.ms("l_c32_both"), f.derived())       # the load arms are readable, even where only contrasts are shown

    def test_the_load_rows_carry_the_engine_batch_caveat(self):
        """T86/T87 raise max-num-seqs 4 -> 8, so their absolute TTFT must never sit beside the 8:4 ladders."""
        c = self.fig(12)
        self.assertIn("max-num-seqs 4 → 8", c)
        self.assertIn("compare within a load level only", c)
        for n in (10, 11):                                    # the ladders never print a load-row TTFT
            for key in ("l_c16_admit", "l_c16_both", "l_c32_admit", "l_c32_both", "q_c32_cpu", "q_c32_disk", "q_c32_both"):
                self.assertNotIn(f.ms(key), self.fig(n), key)

    def test_the_llama_headline_is_quoted_as_three_sessions(self):
        for n in (10, 12):
            for cell in ("+20 ± 63", "−291 ± 61", "−44 ± 62"):
                self.assertIn(cell, self.fig(n), (n, cell))
        self.assertIn("two of three", self.fig(10))
        self.assertIn("+626 ± 21", self.fig(11))              # the native gap replicated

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
        self.assertIn("20 GB from the device for 3.6 M hit tokens", b)   # T87: still resident at 4x the load
        self.assertIn("Still page-cache resident", self.fig(12))
        self.assertNotIn("finally touch the device", self.all)           # the 09-12 guess T87 disproved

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

    def test_the_learner_slides_tell_the_final_rl_story(self):
        """HANDOUT sec 10 (09-13): the room near the rule is real, the footprint is controllable, no learner yet keeps
        the room; the rule and admission carry the result. Never "RL failed", never "RL works"."""
        for n in (8, 13):
            t = self.fig(n)
            self.assertNotIn("RL failed", t.replace("Never say RL failed", ""))
            self.assertNotIn("RL works", t.replace("never say RL works", ""))
        d = self.fig(13)
        self.assertIn("The room near the rule is real, the footprint is controllable, no learner yet keeps the room", d)
        self.assertIn("the rule and admission carry the result", d)
        self.assertIn("constrained contextual bandit", d)
        # TABLE E: the convex price curve, all six points
        for price in ("1.12 s", "1.00 s", "1.88 s", "4.5 s", "4.3 s", "4.35 s"):
            self.assertIn(price, d)
        self.assertIn("straight line; it was wrong", d)        # the registered prediction, recorded
        # TABLE D: the three live learners, V and the footprint beside each
        for v in ("−511 ± 59", "−695 ± 60", "−274 ± 60"):
            self.assertIn(v, d)
        for cell in ("−1,063 ms", "−1,481 ms", "−233 ms", "+1,230 ms each", "+3.7 points"):
            self.assertIn(cell, d)
        self.assertNotIn("4.4 s per excess deferral", self.fig(8))   # the 09-12 constant; it is a curve now
        e = self.fig(8)
        self.assertIn("about 1 s each near the rule and 4.4 s each beyond twenty points", e)
        self.assertIn("THE FOOTPRINT IS CONTROLLABLE", e)
        self.assertIn("proposals 1 and 2 carry the result", e)
        self.assertIn("feasible region measured", e)

    def test_slide_two_draws_one_request_and_its_two_choices(self):
        """User 09-13: the old slide 2 read as two scenarios and hid the other requests' prefills. It must show ONE
        request R with two labelled choices, an SSD and a GPU lane in each, and requests 1-3 in both."""
        t = self.fig(2)
        self.assertIn("CHOICE A · FETCH R'S CACHED KV FROM THE SSD", t)
        self.assertIn("CHOICE B · RECOMPUTE: R SKIPS THE SSD", t)
        self.assertEqual(t.count("R's first token"), 2)
        self.assertEqual(t.count("GPU · others"), 2)             # the other requests' prefills are drawn in both
        self.assertEqual(t.count("req 1 load"), 2)               # and their loads are the same in both choices
        self.assertIn("R waits here", t)
        self.assertIn("empty the drive's queue and choice A wins instead", t)
        self.assertNotIn("no queue to wait in", t)                # the recompute still shares the GPU

    def test_the_architecture_figure_is_the_stock_system_with_nothing_of_ours(self):
        """User 09-13: 'show them how gpu, cpu, ssd, vllm and lmcache are integrated together, but without our
        novelties'. B1 sits outside the thirteen numbered slides, so their order is untouched."""
        self.assertEqual([n for n, _ in f.EXTRA], ["B1_architecture.svg", "B2_architecture_with_rules.svg"])
        self.assertGreater("B1_architecture.svg", max(n for n, _ in f.FIGURES))   # render.sh puts it last
        t = self.t["B1_architecture.svg"]
        for part in ("GPU workers", "LMCache CPU backend", "Linux page cache", "LMCache disk backend",
                     "LMCache connector", "vLLM: API server and scheduler", "RTX 3090", "Threadripper", "Crucial P5"):
            self.assertIn(part, t)
        for n in ("1", "2", "3", "4"):                                             # the numbered store and load paths
            self.assertIn(f" {n} ", f" {t} ")
        self.assertIn("16 GB per GPU worker", t)                                  # LMCACHE_MAX_LOCAL_CPU_SIZE is per worker
        self.assertIn("2 × 16 GB pinned and 2 × 200 GB", t)
        self.assertIn("half of every layer's weights", t)                          # tensor parallel, not half the layers
        self.assertNotIn("half of the model's layers", t)
        for novelty in ("our rule", "admission", "switch", "hook", "proposal", "decline", "gate", "learner", "fetch rule"):
            self.assertNotIn(novelty, t.lower(), novelty)
        self.assertIsNone(re.search(r"\bRL\b", t))
        with open(os.path.join(REPO, "scripts", "t76_lmcache_ladder.sh")) as fh:   # the numbers on it are the launch's
            launch = fh.read()
        for setting in ("LM_CPU_GB=16", "LM_DISK_GB=200", "TP=2", "--max-num-seqs 4", "LMCacheConnectorV1", "PYTHONHASHSEED=0"):
            self.assertIn(setting, launch)

    def test_the_rules_figure_names_the_methods_the_hook_really_wraps(self):
        """User 09-13: 'based on b1 architecture, show where exactly we inject the wait rule and admission rule'. The
        method names on B2 must be the ones lmcache_hook/rlkv_lmcache_gate.py assigns, and the LMCache version of the
        wait rule must be stated with its limit (no GPU-backlog term), which slide 6's rule does have."""
        t = self.t["B2_architecture_with_rules.svg"]
        with open(os.path.join(REPO, "lmcache_hook", "rlkv_lmcache_gate.py")) as fh:
            hook = fh.read()
        self.assertIn("LocalDiskBackend.batched_contains = batched_contains", hook)
        self.assertIn("LocalDiskBackend.submit_put_task = submit_put_task", hook)
        self.assertIn("LocalDiskBackend.batched_async_contains = batched_async_contains", hook)
        self.assertIn("LocalDiskBackend.batched_contains", t)
        self.assertIn("(and its async twin)", t)
        self.assertIn("LocalDiskBackend.submit_put_task", t)
        self.assertIn("no GPU-backlog term", t)
        self.assertIn("a prefill cost measured earlier on this GPU pair", t)
        self.assertIn("report 0 chunks on disk", t)
        self.assertIn("write the chunk on its second", t)
        self.assertIn("neither rule touches it", t)                              # the CPU backend is not gated
        self.assertIn("Baseline arms get neither rule", t)
        self.assertIn("disk-eviction crash", t)                                   # the guard every arm carries
        with open(os.path.join(REPO, "lmcache_hook", "sitecustomize.py")) as fh:
            site = fh.read()
        self.assertIn("install_crash_guard()", site)
        self.assertIn('RLKV_LMCACHE_GATE_BYTES', site)
        # B2 repeats B1's parts, so the audience recognises the same system
        for part in ("GPU workers, one per GPU", "LMCache CPU backend", "Linux page cache", "LMCache disk backend"):
            self.assertIn(part, t)
            self.assertIn(part, self.t["B1_architecture.svg"])

    def test_no_ttft_win_is_claimed_over_peek(self):
        self.assertNotIn("PEEK", self.all)

    def test_the_deck_matches_the_handout_it_was_built_from(self):
        with open(HANDOUT) as fh:
            handout = fh.read()
        self.assertIn("Thirteen slides", handout)
        self.assertIn("nothing pending", handout)             # the deck is built from the final revision
        for n in range(1, 14):
            self.assertIn(f"| {n} |", handout)                # the slide is in the handout's table


if __name__ == "__main__":
    unittest.main()
