"""The 11-09 folder (11-02, after the meeting): slides 14 and 20 as presented on 11-02 and their companion slides. Pinned here: the
presented tables are transcribed exactly; the breakdown tools read the arms named in the README and produce the fields the figures
use; the four figures build from a fresh breakdown into a temporary folder; every presented number appears on its slide."""
import glob
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
import _paths  # noqa: E402,F401 -- every tools/* subfolder on sys.path (12-04)
sys.path.append(os.path.join(REPO, "outdated_code", "tools"))   # 12-03: retired tools the tests still import
import decision_breakdown as DB  # noqa: E402
import wait_breakdown as WB  # noqa: E402
import fig_1109 as F  # noqa: E402
import t215_analysis as T215  # noqa: E402
import shared_breakdown as SB  # noqa: E402
import analyze_both_decisions_shared_host as T220  # noqa: E402
import t219_analysis as T219  # noqa: E402
import t222_analysis as T222  # noqa: E402
import t228_analysis as T228  # noqa: E402
import t229_analysis as T229  # noqa: E402
import t231_analysis as T231  # noqa: E402
import t232_analysis as T232  # noqa: E402
import t233_analysis as T233  # noqa: E402
import t234_analysis as T234  # noqa: E402
import analyze_both_decisions_llama31 as T235  # noqa: E402
import t237_analysis as T237  # noqa: E402
import attainment as ATT  # noqa: E402
import fig_1109_attainment as FA  # noqa: E402
import writer_slowdown as WS  # noqa: E402

PY = os.path.join(REPO, ".venv", "bin", "python3")
HAVE_ARMS = all(os.path.exists(os.path.join(REPO, "results", "prefetch_ceiling", f"{a}.json"))
                for a in ("lm_e6lz_s8b4", "lm_g9tz_s32b4", "lm_d2lo_s8b4", "lm_c0tp_s8b4"))
HAVE_LOGS = bool(glob.glob(os.path.join(REPO, "logs", "serve_lmcache_*.log")))   # 12-04: a fresh clone has no logs/


class ThePresentedTables(unittest.TestCase):
    def test_slide_13_and_16_of_the_presented_deck_are_transcribed(self):
        self.assertEqual([r[:2] for r in F.PRESENTED_14], [("Llama-3-8B", "busy, 8 requests"), ("Llama-3-8B", "overloaded, 32 requests"), ("Qwen2.5-7B", "busy"),
                                                             ("Qwen2.5-7B", "overloaded"), ("Llama-2-7B", "busy"), ("Llama-2-7B", "overloaded")])
        self.assertEqual(F.PRESENTED_14[5][2:], ("42.25", "42.60", "64.02")); self.assertEqual(F.PRESENTED_14[0][2:], ("7.29", "4.67", "4.62"))   # 11-06: Llama-3 first
        self.assertEqual(F.PRESENTED_20, (("Llama-3-8B", "4.57", "4.68", "4.07", "4.29"), ("Qwen2.5-7B", "3.72", "3.73", "3.69", "3.70"), ("Llama-2-7B", "10.93", "7.64", "8.44", "7.84")))
        self.assertEqual(DB.KB_PER_TOKEN_RANK, {"Llama-2-7B": 256, "Llama-3-8B": 64, "Qwen2.5-7B": 57})
        self.assertEqual(F.PRESENTED_16[2], ("Qwen2.5-7B", "Whole Run", "6.73", "5.41", "11.89")); self.assertEqual(F.PRESENTED_16[8], ("Llama-2-7B", "Whole Run", "7.71", "7.87", "26.6"))
        self.assertEqual(len(F.PRESENTED_16), 9); self.assertEqual(F.PHASES_16[1], ("250-499", "job writing"))   # the deck's slide 23, as presented
        self.assertEqual(WB.CELLS[0][1]["gated"], ["lm_m6lg_s8b4", "lm_n6lg_s8b4"])                      # T202's last-8 gate (7.69); the 7.84 shown on 11-02 was T193's (the user: "fix it")


@unittest.skipUnless(HAVE_ARMS, "the banked arms are not on this tree")
class TheDeckOrder(unittest.TestCase):
    """11-08 (the user): the earlier models' result slides are an appendix; the main part leads with the goal-1 models."""
    def test_every_figure_is_placed_once_and_the_appendix_follows_the_main_part(self):
        names = [n for n, _ in F.FIGURES]
        order = list(F.MAIN_ORDER) + list(F.APPENDIX_ORDER)
        self.assertEqual(len(order), len(set(order)), "a slide is placed once")
        for n in order:
            self.assertIn(n, names, n)
        for n in ("decision_2_L31", "decision_2_Q14", "02_the_models", "30_directions_and_plan"):
            self.assertIn(n, F.MAIN_ORDER)
        for n in ("14_ttft_vs_lmcache", "16_all_three_baselines_on_the_shared_drive", "20_decision_1_and_2_vs_lmcache", "decision_2_P", "decision_2_H"):
            self.assertIn(n, F.APPENDIX_ORDER)
        import tempfile
        tmp = tempfile.mkdtemp(); os.makedirs(os.path.join(tmp, "svg"))
        for n in ("02_the_models", "decision_2_P", "A0_appendix", "41_waferllm", "M8_the_plan", "01_the_questions"):
            open(os.path.join(tmp, "svg", n + ".svg"), "w").write("<svg/>")
        got = [os.path.basename(p)[:-4] for p in F.deck_order(tmp)]
        # 11-12: the Monday talk's slides lead, then the divider, then the earlier main part, the papers and the appendix; missing slides skipped
        self.assertEqual(got, ["01_the_questions", "M8_the_plan", "A0_appendix", "02_the_models", "41_waferllm", "decision_2_P"])


class TheSessionSlidesAreInTheDeck(unittest.TestCase):
    """11-10 (the user: "ok"): P.5 why sessions differ, P.6 the plan, P.7 how decision 1 / 2 change -- in the deck, after the writer slide."""
    def test_the_three_slides_are_registered_and_the_plan_names_the_pilot(self):
        import tempfile
        names = [n for n, _ in F.FIGURES]
        want = ["decision_2_P_5_why_sessions_differ", "decision_2_P_6_the_plan", "decision_2_P_7_how_d1_d2_change"]
        for n in want:
            self.assertIn(n, names)
        i = F.MAIN_ORDER.index("decision_2_P_4_the_drive_under_the_writer")
        self.assertEqual(list(F.MAIN_ORDER[i + 1:i + 4]), want)
        d = tempfile.mkdtemp(); fig = dict(F.FIGURES)
        fig[want[1]](os.path.join(d, "p6.svg")); fig[want[2]](os.path.join(d, "p7.svg"))
        p6 = open(os.path.join(d, "p6.svg")).read()
        self.assertIn("Making sessions agree", p6); self.assertIn("800 MB/s", p6); self.assertIn("0.56 s", p6)
        self.assertNotIn("for example", p6, "the footer describes the registered pilot, not an example")


class ThePlanTablesStayOnThePage(unittest.TestCase):
    """11-10 (the user): slide 30.1 "getting bigger" -- 17 rows ran through the footer. The row height follows the row count."""
    def test_the_last_row_ends_above_the_footer_for_any_count(self):
        for n in (1, 5, 13, 14, 17, 20, 25):
            h = F.row_h_30(n)
            self.assertLessEqual(160 + (n - 1) * h + (h - 14), 676, n)
        self.assertEqual(F.row_h_30(5), 38); self.assertEqual(F.row_h_30(17), 30)

    def test_the_done_slide_renders_every_finished_task_above_the_footer(self):
        import re, tempfile
        out = os.path.join(tempfile.mkdtemp(), "30_1.svg"); F.fig_30_1(out)
        svg = open(out).read()
        ys = [float(y) for y in re.findall(r'<text[^>]* y="([0-9.]+)"', svg)]
        body = [y for y in ys if y < 690]
        self.assertTrue(body and max(body) <= 676, f"a table row reaches the footer: {max(body)}")
        n = len([r for r in F._rows_30() if r[6]])
        self.assertIn(f"{sum(1 for r in F._rows_30() if r[5].lower().startswith('done'))} task(s) done", svg); self.assertGreaterEqual(n, 17)


class ThePilotSlide(unittest.TestCase):
    """11-10 (the user: "build the pilot results slide now"): decision_2_P.8 fills as T238's arms bank; its footer follows the verdict."""
    def test_the_footer_follows_the_reading(self):
        ses = {k: {"whole": 17.0} for k in "nzpgdf"}
        self.assertIn("1 of 12 arms banked", F.pilot_takeaway({"sessions": [{"n": {}}, {}], "bad": []}))
        self.assertIn("not read", F.pilot_takeaway({"sessions": [ses, {}], "bad": ["x"]}))
        g = {k: 0.1 for k in "nzpgdf"}
        self.assertIn("every arm within 0.10 s", F.pilot_takeaway({"sessions": [ses, ses], "verdict": "CONFIRMS", "gaps": g}))
        self.assertIn("plain preload: 2.00 s apart", F.pilot_takeaway({"sessions": [ses, ses], "verdict": "REFUTES", "gaps": {**g, "p": 2.0}}))
        self.assertIn("widest gap is 0.40 s (drive gate)", F.pilot_takeaway({"sessions": [ses, ses], "verdict": "INCONCLUSIVE", "gaps": {**g, "d": 0.4}}))

    def test_it_is_in_the_deck_after_p7_and_renders_once_an_arm_is_banked(self):
        import tempfile
        i = F.MAIN_ORDER.index("decision_2_P_7_how_d1_d2_change")
        self.assertEqual(F.MAIN_ORDER[i + 1], "decision_2_P_8_the_fixed_writer_pilot")
        out = os.path.join(tempfile.mkdtemp(), "p8.svg")
        if dict(F.FIGURES)["decision_2_P_8_the_fixed_writer_pilot"](out) is False:
            self.skipTest("no T238 arm on this tree")
        svg = open(out).read()
        self.assertIn("GAP BEFORE", svg); self.assertIn("1.36 / 4.26", svg); self.assertIn("Bar 2", svg)


class TheRateNowSlide(unittest.TestCase):
    """11-11: decision_2_P.9 carries T239 (decision 1 at the drive's current rate); its footer follows the reader's bars."""
    def test_the_footer_follows_the_reading(self):
        ses = {k: {"whole": 15.0} for k in "nzxjkr"}
        base = {"sessions": [ses, ses], "resumes": {"x": [3, 7], "z": [55, 21]}, "costs": [-0.45, -0.07], "bar_a": "INCONCLUSIVE", "bar_b": "CONFIRMS",
                "verdict": "INCONCLUSIVE"}
        self.assertIn("2 of 12 arms banked", F.rate_now_takeaway({"sessions": [{"n": {}, "z": {}}, {}], "bad": []}))
        self.assertIn("not read", F.rate_now_takeaway({"sessions": [ses, {}], "bad": ["x"]}))
        t = F.rate_now_takeaway(base)
        self.assertIn("after 3 / 7 decisions (control 55 / 21)", t); self.assertIn("Not every arm agrees", t); self.assertLessEqual(len(t), 150)
        self.assertIn("Every arm agrees", F.rate_now_takeaway({**base, "bar_a": "CONFIRMS", "verdict": "CONFIRMS"}))
        self.assertIn("did not stop the sticking", F.rate_now_takeaway({**base, "bar_a": "REFUTES", "verdict": "REFUTES", "resumes": {"x": [None, 40], "z": [55, 21]}}))
        self.assertIn("costs more than it returns", F.rate_now_takeaway({**base, "bar_b": "REFUTES", "verdict": "REFUTES"}))

    def test_it_follows_the_pilot_slide_and_renders_once_an_arm_is_banked(self):
        import tempfile
        i = F.MAIN_ORDER.index("decision_2_P_8_the_fixed_writer_pilot")
        self.assertEqual(F.MAIN_ORDER[i + 1], "decision_2_P_9_decision_1_at_the_current_rate")
        out = os.path.join(tempfile.mkdtemp(), "p9.svg")
        if dict(F.FIGURES)["decision_2_P_9_decision_1_at_the_current_rate"](out) is False:
            self.skipTest("no T239 arm on this tree")
        svg = open(out).read()
        self.assertIn("LOADING RESUMED AFTER", svg); self.assertIn("Bar A", svg)


class ThePreloadRuleSlide(unittest.TestCase):
    """11-11: decision_2_P.10 carries T240 (the plain preload against the throughput rule); its footer follows the reader's bars."""
    def test_the_footer_follows_the_reading(self):
        ses = {k: {"whole": 14.0} for k in "xqrs"}
        base = {"sessions": [ses, ses], "win": [-1.05, -0.68], "keep": [0.09, -0.10], "bar_1": "CONFIRMS", "bar_2": "CONFIRMS", "verdict": "CONFIRMS"}
        self.assertIn("3 of 8 arms banked", F.preload_rule_takeaway({"sessions": [{"x": {}, "q": {}, "r": {}}, {}], "bad": []}))
        self.assertIn("not read", F.preload_rule_takeaway({"sessions": [ses, {}], "bad": ["x"]}))
        t = F.preload_rule_takeaway(base)
        self.assertIn("gains 1.05 / 0.68 s", t); self.assertIn("matches it (+0.09 / -0.10 s)", t); self.assertIn("Sessions agree", t); self.assertLessEqual(len(t), 150)
        self.assertIn("Not every bar", F.preload_rule_takeaway({**base, "verdict": "INCONCLUSIVE"}))
        self.assertIn("no longer wins", F.preload_rule_takeaway({**base, "bar_1": "REFUTES", "verdict": "REFUTES"}))
        self.assertIn("stays behind", F.preload_rule_takeaway({**base, "bar_2": "REFUTES", "verdict": "REFUTES"}))

    def test_it_follows_p9_and_renders_once_an_arm_is_banked(self):
        import tempfile
        i = F.MAIN_ORDER.index("decision_2_P_9_decision_1_at_the_current_rate")
        self.assertEqual(F.MAIN_ORDER[i + 1], "decision_2_P_10_plain_preload_vs_the_rule")
        out = os.path.join(tempfile.mkdtemp(), "p10.svg")
        if dict(F.FIGURES)["decision_2_P_10_plain_preload_vs_the_rule"](out) is False:
            self.skipTest("no T240 arm on this tree")
        svg = open(out).read()
        self.assertIn("HITS IN MEMORY", svg); self.assertIn("Bar 2", svg)


class TheHeavyWriterSlide(unittest.TestCase):
    """11-11 (the user: "for every run we should keep a slide with the results"): decision_2_P.11 carries T241 and fills as its sessions bank."""
    def test_the_footer_follows_the_reading(self):
        d = lambda jq, jx: {"jq": {"pool": jq}, "jx": {"pool": jx}}  # noqa: E731
        t = F.heavy_writer_takeaway({"diffs": d((-0.56, 0.66), (-0.57, 0.33)), "outcome": "RUNNING", "sessions_read": ["lm_i5"]})
        self.assertIn("1 of 3 sessions", t); self.assertIn("ahead of decision 1 alone (-0.57 s)", t); self.assertIn("not yet beyond the noise", t)
        three = ["lm_g5", "lm_h5", "lm_i5"]
        self.assertIn("beats decision 1 alone (-0.60 s) and the plain preload (-0.50 s)",
                      F.heavy_writer_takeaway({"diffs": d((-0.5, 0.2), (-0.6, 0.2)), "outcome": "REPLICATES", "sessions_read": three}))
        self.assertIn("ties the plain preload", F.heavy_writer_takeaway({"diffs": d((-0.1, 0.4), (-0.6, 0.2)), "outcome": "AHEAD OF DECISION 1 ONLY", "sessions_read": three}))
        self.assertIn("did not replicate", F.heavy_writer_takeaway({"diffs": d((0.1, 0.4), (0.2, 0.2)), "outcome": "DOES NOT REPLICATE", "sessions_read": three}))
        self.assertIn("Running", F.heavy_writer_takeaway({"diffs": d(None, None), "outcome": "RUNNING", "sessions_read": []}))

    @unittest.skipUnless(HAVE_LOGS, "the run logs are not in git (logs/; the release has the published table's)")
    def test_it_follows_the_t240_slide_and_renders_when_the_arms_are_on_the_tree(self):
        import tempfile
        i = F.MAIN_ORDER.index("decision_2_P_10_plain_preload_vs_the_rule")
        self.assertEqual(F.MAIN_ORDER[i + 1], "decision_2_P_11_heavy_writer_fixed_work")
        out = os.path.join(tempfile.mkdtemp(), "p11.svg")
        if dict(F.FIGURES)["decision_2_P_11_heavy_writer_fixed_work"](out) is False:
            self.skipTest("no T241 arm on this tree")
        svg = open(out).read()
        for needle in ("DRIVE BUSY", "Full system - plain preload", "pooled", "Registered before sessions 2 and 3", "Engine s, writing: full - plain preload"):
            self.assertIn(needle, svg)


class TheHeavyWriterSlideOnQwen3(unittest.TestCase):
    """11-12 (T244): the same table for Qwen3-8B, with its own sessions, bars and outcome; it appears with the run's first banked arm."""
    def test_the_footer_follows_t244s_reading(self):
        d = lambda jq, jx, xn=(-1.5, 0.4), n=3: {"jq": {"pool": jq, "per": dict.fromkeys(range(n))}, "jx": {"pool": jx, "per": dict.fromkeys(range(n))}, "xn": {"pool": xn}}  # noqa: E731
        T = F.heavy_writer_qwen3_takeaway
        three = ["lm_a3", "lm_b3", "lm_e3"]
        self.assertIn("carries to Qwen3-8B", T({"diffs": d((-0.9, 0.3), (-0.5, 0.2)), "outcome": "CARRIES OVER", "sessions_read": three}))
        self.assertIn("ties the plain preload (-0.10 s)", T({"diffs": d((-0.1, 0.3), (-0.5, 0.2)), "outcome": "AHEAD OF DECISION 1 ONLY", "sessions_read": three}))
        self.assertIn("behind always-recompute (+0.80 s)", T({"diffs": d((-0.1, 0.3), (-0.5, 0.2), xn=(0.8, 0.3)), "outcome": "DECISION 1 DOES NOT CARRY", "sessions_read": three}))
        self.assertIn("does not carry", T({"diffs": d((0.1, 0.3), (0.4, 0.2)), "outcome": "DOES NOT CARRY", "sessions_read": three}))
        self.assertIn("not settled", T({"diffs": d((-0.1, 0.3), (-0.2, 0.2)), "outcome": "INCONCLUSIVE", "sessions_read": three}))
        self.assertIn("Running, 1 of 3 sessions", T({"diffs": d((-0.4, 0.6), (-0.3, 0.4), n=1), "outcome": "RUNNING", "sessions_read": ["lm_a3"]}))
        self.assertIn("not banked yet", T({"diffs": d(None, None, n=0), "outcome": "RUNNING", "sessions_read": ["lm_a3"]}))

    @unittest.skipUnless(HAVE_LOGS, "the run logs are not in git (logs/; the release has the published table's)")
    def test_it_follows_t241s_slide_and_is_skipped_until_its_first_arm(self):
        import tempfile
        i = F.MAIN_ORDER.index("decision_2_P_11_heavy_writer_fixed_work")
        self.assertEqual(F.MAIN_ORDER[i + 1], "decision_2_P_12_heavy_writer_qwen3")
        out = os.path.join(tempfile.mkdtemp(), "p12.svg")
        if dict(F.FIGURES)["decision_2_P_12_heavy_writer_qwen3"](out) is False:
            self.skipTest("no T244 arm on this tree")
        svg = open(out).read()
        for needle in ("Qwen3-8B", "DRIVE BUSY", "Registered before the run", "Outcome:"):
            self.assertIn(needle, svg)


class ThePreloadPaysSlide(unittest.TestCase):
    """11-11: the appendix slide behind slide 02's chances -- per plain-preload arm, the share of preloads that paid."""
    def test_the_footer_and_the_placement(self):
        import tempfile
        rows = [{"model": "Llama-2-7B", "setting": "no other job, up to 16", "paid": 0.18}, {"model": "Llama-3-8B", "setting": "no other job, up to 32", "paid": 0.96},
                {"model": "Qwen3-14B", "setting": "earlier heavy writer", "paid": 0.65}, {"model": "Llama-3.1-8B", "setting": "paced writer (T240)", "paid": 0.88}]
        self.assertEqual(F.preload_pays_takeaway(rows), "A preload pays 96% of the time on a free drive, 65-88% beside a writer, 18% on Llama-2: a gate matters only where it often does not.")
        name = "decision_2_X3_when_a_preload_pays"
        self.assertIn(name, F.APPENDIX_ORDER); self.assertNotIn(name, F.MAIN_ORDER)
        out = os.path.join(tempfile.mkdtemp(), "x3.svg")
        if dict(F.FIGURES)[name](out) is False:
            self.skipTest("the plain-preload arms' logs are not on this tree")
        self.assertIn("TEST STARTS", open(out).read())


class TheStabilitySlide(unittest.TestCase):
    """11-12: the stability tests (T243) get their slide from the first banked test arm on; none before."""
    def test_the_footer_the_placement_and_no_slide_without_a_test_arm(self):
        import tempfile
        name = "decision_2_X4_what_makes_sessions_differ"
        self.assertIn(name, F.APPENDIX_ORDER); self.assertNotIn(name, F.MAIN_ORDER)
        self.assertEqual(F.stability_takeaway({"tests": []}), "No test arm banked yet.")
        t = F.stability_takeaway({"tests": [{"bad": [], "starts_even": True, "ttft_vs_ref": "inside"}, {"bad": [], "starts_even": False, "ttft_vs_ref": "slower"}]})
        self.assertIn("2 test arms: 1 inside the three sessions' TTFT range; the other job's two starts within 15 % in 1.", t)
        d = tempfile.mkdtemp(); os.makedirs(os.path.join(d, "logs"))
        self.assertEqual(F.stability_prefixes(d), [])
        open(os.path.join(d, "logs", "t243_stability_a3llama31_chain.log"), "w").close()
        self.assertEqual(F.stability_prefixes(d), ["lm_a3"])
        out = os.path.join(d, "x4.svg")
        if dict(F.FIGURES)[name](out) is False:
            self.assertFalse(os.path.exists(out)); return
        self.assertIn("OTHER JOB", open(out).read())


class TheMondayDraft(unittest.TestCase):
    """11-11 (the user: "you can prepare the monday slides"): four new slides and a draft order of nine; nothing leaves the deck."""
    def test_the_draft_order_names_slides_that_exist_and_the_new_ones_render(self):
        import tempfile
        names = dict(F.FIGURES)
        self.assertEqual(len(F.MONDAY_ORDER), 11); self.assertEqual(len(set(F.MONDAY_ORDER)), 11)
        # 11-12 (the user): the main slides carry the current version only, by drive condition -- the overview and goal 1 by condition are in,
        # the old-against-new decision 1 slide (T239) is not (the full deck keeps it)
        self.assertNotIn("decision_2_P_9_decision_1_at_the_current_rate", F.MONDAY_ORDER); self.assertIn("decision_2_P_9_decision_1_at_the_current_rate", F.MAIN_ORDER)
        self.assertEqual(F.MONDAY_ORDER[2:5], ("M4_results_by_drive_condition", "M3_goal_2_across_settings", "M5_goal_1_by_drive_condition"))
        self.assertEqual([(r[0], r[2]) for r in F.COND_ROWS], [(c, m) for c in ("Quiet drive", "Paced writer", "Heavy writer") for m in ("Llama-3.1-8B", "Qwen3-8B")])
        for _, _, _, arms, _ in F.COND_ROWS:
            self.assertFalse(set(arms) - set("naexqj"), "a main-slide row names an arm of an earlier version")       # z (the earlier decision 1) never
        # 11-13 (T245): the estimate is a column of the overview and a cell of goal 2's heavy-writer rows, from the add-on's one session a model
        for r in F.COND_ROWS:
            if r[0] != "Paced writer":
                self.assertEqual(r[3]["e"], (("lm_c3",), "v") if r[2] == "Llama-3.1-8B" else (("lm_d3",), "w"))
        c = F.hw_estimate_cell("lm_c3", "v")
        if c is not None:
            self.assertEqual(c[3], 1); self.assertEqual(c[2], int(c[0] < 0))
            self.assertEqual([r[2]["e"] for r in F.goal2_rows("main") if r[0] == "Llama-3.1-8B"], [c])
        self.assertIsNone(F.hw_estimate_cell("lm_no_such_session", "v"))
        self.assertIsNone(F.cond_means({}, "x", "all")); self.assertIsNone(F.cond_diff({"x": ((), "v")}, "j", "x", "all"))
        d5 = tempfile.mkdtemp()
        for n5, needle in (("M4_results_by_drive_condition", "FULL SYSTEM"), ("M4_results_by_drive_condition", "ESTIMATE"), ("M5_goal_1_by_drive_condition", "FULL SYSTEM - DECISION 1")):
            o5 = os.path.join(d5, n5 + ".svg")
            if names[n5](o5) is not False:
                self.assertIn(needle, open(o5).read(), n5)
        for n in F.MONDAY_ORDER:
            self.assertIn(n, names, n)
        d = tempfile.mkdtemp()
        for n, needle in (("M2_what_changed", "prices the drive at its current rate"), ("M7_where_each_claim_stands", "One model so far"), ("M8_the_plan", "THE QUESTION IT ANSWERS")):
            self.assertIn(n, F.APPENDIX_ORDER)                                  # in the full deck they sit in the appendix until the user cuts the order
            out = os.path.join(d, n + ".svg"); names[n](out)
            self.assertIn(needle, open(out).read(), n)
        out = os.path.join(d, "m3.svg")
        if names["M3_goal_2_across_settings"](out) is not False:
            svg = open(out).read()
            self.assertIn("VS ALWAYS-RECOMPUTE", svg)
            # 11-12 (the user: "how about other model such as qwen?"): one row a model for the earlier sessions, and Qwen3-8B's own fixed-work row
            # 11-12 (the user): the main slide keeps the heavy writer with fixed work and the current decision 1, one row a model;
            # the earlier writer (by model) and the paced writer (by decision-1 version) are an appendix slide
            main, app = [r[0] for r in F.goal2_rows("main")], [r[0] for r in F.goal2_rows("appendix")]
            self.assertTrue(set(main) <= {"Llama-3.1-8B", "Qwen3-8B"}, main); self.assertIn("beside a heavy job", svg)
            self.assertTrue(all(n.startswith(("Earlier writer, earlier decision 1: ", "Paced writer, ")) for n in app), app)
            self.assertEqual(F.goal2_rows("all"), F.goal2_rows("appendix") + F.goal2_rows("main"))
            self.assertIn("decision_2_X5_goal_2_earlier_settings", F.APPENDIX_ORDER); self.assertNotIn("decision_2_X5_goal_2_earlier_settings", F.MONDAY_ORDER)
            out5 = os.path.join(d, "x5.svg")
            if names["decision_2_X5_goal_2_earlier_settings"](out5) is not False:
                svg5 = open(out5).read()
                self.assertIn("by model and decision-1 version", svg5); self.assertIn("Qwen3-14B", svg5); self.assertIn("current decision 1", svg5)

    def test_goal_2s_footer_counts_the_session_comparisons(self):
        rows = [("a", 10, {"n": (-1.46, 0.26, 10, 10), "a": (-22.2, 2.1, 8, 8), "e": (-17.2, 1.8, 8, 8)}), ("b", 4, {"n": (-3.4, 0.3, 4, 4), "a": None, "e": None})]
        self.assertEqual(F.goal2_takeaway(rows), "Decision 1 is faster than the baseline in 30 of 30 session-comparisons across 2 settings: goal 2 holds.")
        rows[1][2]["n"] = (-3.4, 0.3, 3, 4)
        self.assertIn("29 of 30", F.goal2_takeaway(rows)); self.assertIn("exceptions", F.goal2_takeaway(rows))
        self.assertEqual(F.goal2_takeaway([]), "No session on this tree.")
        self.assertEqual(set(F.M_STATUS), {"Solid", "One model so far", "Open"}); self.assertEqual(len(F.M_PLAN), 5)


class TheEarlierSessionsSlides(unittest.TestCase):
    """11-11 (the user: "yes please"): two appendix slides -- the ten old-writer sessions pooled, and why Qwen3 ties (the sticking)."""
    def test_they_are_in_the_appendix_and_render_when_the_arms_are_on_the_tree(self):
        import tempfile
        for name, needle in (("decision_2_X1_earlier_sessions_pooled", "FASTER IN"), ("decision_2_X2_why_qwen3_ties", "RECOMPUTED AFTER")):
            self.assertIn(name, F.APPENDIX_ORDER); self.assertNotIn(name, F.MAIN_ORDER)
            out = os.path.join(tempfile.mkdtemp(), "x.svg")
            if dict(F.FIGURES)[name](out) is False:
                self.skipTest("the old-writer arms are not on this tree")
            self.assertIn(needle, open(out).read())


class Slide30IsInRunOrder(unittest.TestCase):
    """11-07 (the user): slide 30 lists the running task first, then the queued ones in the order the chain will run them."""
    def test_the_rows_follow_the_queue(self):
        import re, tempfile
        out = os.path.join(tempfile.mkdtemp(), "30.svg"); F.fig_30(out)
        svg = open(out).read()
        letters = {l: tid for l, tid, *_ in F.PRIORITY_30 if tid}
        texts = [re.sub(r"<[^>]+>", "", t).replace(" ", "").replace("&#160;", "") for t in re.findall(r"<text[^>]*>.*?</text>", svg, re.S)]
        tids = [letters[t] for t in texts if t in letters]                                 # 11-08: the rows name a task by its letter only
        order = F._queue_order(); st = F._queue_status()
        if not tids:                                                                       # 11-10: Q14* done, H31 held by the user -- an empty plan is real
            live = [tid for tid, s in st.items() if s.lower().startswith(("running", "armed", "paused")) and tid in letters.values()]
            self.assertEqual(live, [], "slide 30 names no task, but the queue has one running or queued")
            self.assertIn("Running now: none", svg); return
        running = [t for t in tids if st.get(t, "").lower().startswith("running")]
        self.assertEqual(tids[:len(running)], running, "the running task(s) come first")
        queued = [order.get(t, (999, ""))[0] for t in tids[len(running):]]
        self.assertEqual(queued, sorted(queued), f"queued tasks in the queue's order: {tids}")


@unittest.skipUnless(HAVE_LOGS, "the run logs are not in git (logs/; the release has the published table's)")
class TheFolderBuildsFromAFreshBreakdown(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp()
        os.makedirs(os.path.join(cls.tmp, "data"))
        DB.report(out=lambda *_: None, json_path=os.path.join(cls.tmp, "data", "breakdown14.json"))
        WB.report(out=lambda *_: None, json_path=os.path.join(cls.tmp, "data", "breakdown20.json"))
        T215.dump(os.path.join(cls.tmp, "data", "t215.json"))                                       # decision_1_G (11-03): the cells fill as T215 banks
        T220.dump(os.path.join(cls.tmp, "data", "t220.json"))                                       # decision_2_P (11-04): the shared host
        T219.dump(os.path.join(cls.tmp, "data", "t219.json"))                                       # 16_2 (11-04): the three baselines on the shared drive
        T222.dump(os.path.join(cls.tmp, "data", "t222.json"))                                       # decision_2_H (11-05): the shared host at up to 32
        T228.dump(os.path.join(cls.tmp, "data", "t228.json"))                                       # decision_2_P (11-06): P2, the shared host at up to 16
        for mod, name in ((T231, "t231.json"), (T232, "t232.json"), (T229, "t229.json"), (T233, "t233.json"), (T235, "t235.json"), (T234, "t234.json"), (T237, "t237.json")):           # the per-model data; a slide is written only once its task has started (11-07)
            mod.dump(os.path.join(cls.tmp, "data", name))
        json.dump(ATT.cells(cache_dir=os.path.join(ATT.DECK, "data")), open(os.path.join(cls.tmp, "data", "attainment.json"), "w"))   # 16_3, decision_2_P_1 (11-05)
        WS.dump(os.path.join(cls.tmp, "data", "writer_slowdown.json"))                             # decision_2_P.4 (11-09): the drive under the writer
        SB.report(out=lambda *_: None, json_path=os.path.join(cls.tmp, "data", "shared.json"))      # 16_1 (11-03): the shared drive by phase
        WB.report(out=lambda *_: None, json_path=os.path.join(cls.tmp, "data", "loads.json"), cells=WB.CELLS_17, what="Llama-3-8B")   # 17_1 (11-03): the three loads
        F.DECK = cls.tmp; FA.DECK = cls.tmp                                                         # the attainment slides read their own DECK
        F.main(["fig_1109.py", cls.tmp])

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_the_breakdown_carries_what_the_figures_read(self):
        d14 = json.load(open(os.path.join(self.tmp, "data", "breakdown14.json")))
        self.assertEqual(sorted(d14), sorted(F.KEYS_14))                                           # 11-06: the slide orders its rows (Llama-3 first)
        for key, rows in d14.items():
            self.assertEqual(len(rows), 2, key)
            for r in rows:
                for f in ("n_hit", "classes", "p_us", "rS_mbps", "wS_ms_p50", "t_load_ms", "t_rec_ms", "mean", "oracle", "load_better_share"):
                    self.assertIn(f, r, (key, f))
                self.assertGreaterEqual(r["n_hit"], 500); self.assertLess(abs(r["mean"]["rule"] - r["oracle"]), 600)
        llama2 = d14["Llama-2-7B | busy (up to 8)"]
        self.assertTrue(all(r["classes"]["recompute"] >= 500 for r in llama2)); self.assertTrue(all(r["wS_ms_p50"] > 1000 for r in llama2))
        d20 = json.load(open(os.path.join(self.tmp, "data", "breakdown20.json")))
        for model in ("Llama-2-7B", "Qwen2.5-7B", "Llama-3-8B"):
            for k in ("ship", "rule", "preload", "gated"):
                self.assertIsNotNone(d20[model][k]["wait_s"], (model, k))
            self.assertIn("preload_by_class", d20[model]); self.assertIn("gated_by_class", d20[model])

    def test_every_presented_number_is_on_its_slide(self):
        svg14 = open(os.path.join(self.tmp, "svg", "14_ttft_vs_lmcache.svg")).read()
        for row in F.PRESENTED_14:
            for v in row[2:]:
                self.assertIn(f">{v}<", svg14, v)
        svg20 = open(os.path.join(self.tmp, "svg", "20_decision_1_and_2_vs_lmcache.svg")).read()
        for row in F.PRESENTED_20:
            for k, v in zip(F.ARMS_20, row[1:]):
                v = F.CORRECTED_20.get((row[0], k), v)
                self.assertIn(f">{v}<", svg20, v)
            self.assertIn("queue wait", svg20)
        self.assertIn("read 7.84 on 11-02", svg20); self.assertIn(F.NEW_FILL, svg20)                  # the corrected cell, highlighted, the old value named
        svg17 = open(os.path.join(self.tmp, "svg", "17_the_preload_on_llama3.svg")).read()
        self.assertEqual(F.PRESENTED_17[2], ("up to 32", "23.26", "25.08", "23.26", "21.91", "22.01")); self.assertEqual(F.CORRECTED_17, {("up to 32", 0): "26.26", ("up to 32", 1): "25.08"})
        for v in ("26.26", "25.08", "21.91", "22.01", "12.09", "11.49", "9.75", "9.92", "4.57", "4.68", "4.07", "4.29"):
            self.assertIn(f">{v}<", svg17, v)
        self.assertIn("read 25.08 / 23.26", svg17); self.assertIn(F.NEW_FILL, svg17)
        self.assertEqual(sorted(os.listdir(os.path.join(self.tmp, "svg"))), sorted(n + ".svg" for n, _ in F.FIGURES if n not in F.SKIPPED_NOT_STARTED))
        self.assertTrue(all(n.startswith(("decision_2_", "16_4_")) for n in F.SKIPPED_NOT_STARTED), F.SKIPPED_NOT_STARTED)   # only per-task slides are ever skipped

    def test_slide_17_1_reproduces_slide_17s_cells(self):
        d = json.load(open(os.path.join(self.tmp, "data", "loads.json")))
        for load, _, *vals in F.PRESENTED_17:
            for j, (k, v) in enumerate(zip(F.ARMS_20, vals)):
                v = F.CORRECTED_17.get((load, j), v)
                self.assertAlmostEqual(float(v), d[load][k]["ttft_ms"] / 1e3, delta=0.011, msg=(load, k, v))   # the arms behind slide 17, two-run means
            self.assertGreater(d[load]["preload"]["pf"]["pf_admit_cpu_only"], 100)                             # preloads reached admission whole
        svg = open(os.path.join(self.tmp, "svg", "17_1_where_the_time_goes_as_the_wait_grows.svg")).read()
        self.assertIn("Llama-3-8B, up to 32", svg)

    def test_slide_16_1_reproduces_the_presented_whole_run_cells(self):
        d = json.load(open(os.path.join(self.tmp, "data", "shared.json")))
        for model, _, never, rule_, ship in [r for r in F.PRESENTED_16 if r[1] == "Whole Run"]:
            w = d[model]["phases"]["whole"]
            for v, got in ((never, w["never"]), (rule_, w["rule"]), (ship, w["ship"])):
                self.assertAlmostEqual(float(v), got / 1e3, delta=0.05, msg=(model, v, got))       # the breakdown's two-run means are the presented cells (within 50 ms: the joins differ by a few requests)
            self.assertGreater(d[model]["phases"]["writing"]["wS_ms_p50"], d[model]["phases"]["quiet"]["wS_ms_p50"])       # the writer is seen: W_S rises (Llama-2's own stores keep its quiet W_S near 1 s)
        # the 11-02 table (fig_16) is retired from the deck (11-07): its presented numbers stay in PRESENTED_16 and the breakdown above reproduces them

    def test_decision_1_g_reads_t215(self):
        svg = open(os.path.join(self.tmp, "svg", "decision_1_G.svg")).read()
        self.assertIn("after Mooncake", svg); self.assertIn("WHAT IT CANNOT SEE", svg)
        d = json.load(open(os.path.join(self.tmp, "data", "t215.json")))
        self.assertEqual(sorted(d), sorted(f"{m} | {st}" for m, st in F.ROWS_G))
        for c in d.values():
            self.assertEqual(len(c["runs"]), 2); self.assertIn(c["bar"], (1, 2))
            if c["n_runs"] == 2:
                self.assertIn(c["verdict"], ("CONFIRMS", "REFUTES", "INCONCLUSIVE"))

    def test_decision_2_p_reads_t228(self):
        """11-06: P2's two-session table replaces P's one-session table; P and P' are the footnote / the third card."""
        svg = open(os.path.join(self.tmp, "svg", "decision_2_P.svg")).read()
        for t in ("MINUS DECISION 1 / MINUS PRELOAD", "STORE WAITS", "PROMOTED", "Always-recompute", "Always-load", "The estimate", "Decision 1 + preload",
                  "Decision 1 + decision 2", "+ decision 2, room check", "+ decision 2, drive gate", "16.93", "P2"):
            self.assertIn(t, svg, t)
        c = json.load(open(os.path.join(self.tmp, "data", "t228.json")))
        if c["n_runs"]:
            r = [x for x in c["runs"] if x][0]
            self.assertIn(f">{r['ttft_s']['z']['whole']:.2f}<" if c["n_runs"] == 1 else "Up to 16: the best decision-2 version", svg)
        elif c.get("partial", {}).get("lm_a4", {}).get("n") is not None:
            self.assertIn(f">{c['partial']['lm_a4']['n']:.2f}<", svg)
        self.assertIn(("P", "T220", "Shared host", "Does decision 1 + 2 beat all 5 other arms when the SSD is shared and DRAM is small?", "decision_2_P", ""), F.PRIORITY_30)
        self.assertIn(("decision_2_H", F.fig_decision_2_H), F.FIGURES)                                 # 11-05: one goal-1 slide per setting
        self.assertIn(">decision_2_H<", open(os.path.join(self.tmp, "svg", "30_1_done.svg")).read())      # 11-05 21:57: H done -> slide 30_1

    def test_the_every_arm_slide_carries_each_tasks_whole_run_means(self):
        """11-09 (the user): one slide, rows the models, columns the baselines and the decisions, the whole run only -- each cell the mean of the
        task's completed sessions, recomputed here from the task's own data; the fastest arm of each row green; placed after the repeat table."""
        svg = open(os.path.join(self.tmp, "svg", "decision_2_P_3_every_arm.svg")).read()
        for _, name, _ in F.EVERY_ARM_COLS:
            self.assertIn(f">{name}<", svg, name)
        mark = lambda v: f'fill="{F.GREEN}" font-weight="bold">{v}<'  # noqa: E731
        rows = F.every_arm_rows()
        for name, sub, _, vals, nr, cnt in rows:
            self.assertIn(f">{name}<", svg); self.assertIn(f">{sub}<", svg)
            for k, v in vals.items():
                self.assertIn(f">{v:.2f}<", svg, (sub, k))
            if nr:
                self.assertIn(mark(f"{min(vals.values()):.2f}"), svg, sub)
        runs = [(r, F.D2_ARMS.get(key, "naezpgcd")) for js, key in (("t231.json", "decision_2_L31"), ("t235.json", "decision_2_E2_L31"))
                for r in json.load(open(os.path.join(self.tmp, "data", js)))["runs"] if r]
        llama31 = [r for r in rows if r[0] == "Llama-3.1-8B" and r[2] is None]
        if runs:                                                                                     # 11-09 (the user): L31 and E2L share one row
            self.assertEqual(len(llama31), 1); row = llama31[0]
            for k in "naezpgcdf":
                rs = [r for r, L in runs if k in L]
                self.assertAlmostEqual(row[3][k], sum(r["ttft_s"][k]["whole"] for r in rs) / len(rs), places=9); self.assertEqual(row[5][k], len(rs), k)
                if len(rs) < len(runs):
                    self.assertIn(f">{len(rs)} of {len(runs)} sessions<", svg, k)
        i = F.MAIN_ORDER.index("decision_2_P_2_models"); self.assertEqual(F.MAIN_ORDER[i + 1], "decision_2_P_3_every_arm")
        self.assertIn(("decision_2_P_3_every_arm", F.fig_decision_2_every_arm), F.FIGURES)

    def test_slide_02s_takeaway_comes_from_the_results_by_group(self):
        """11-10 (the user): the takeaway names where goal 1 is confirmed and how many groups confirm goal 2, from the results."""
        g1 = {"Llama-3.1-8B": ["CONFIRMS: drive gate (L31)"], "Llama-3-8B": ["INCONCLUSIVE (P2)"], "Qwen3-8B": ["INCONCLUSIVE (Q3)"], "Qwen3-14B": ["REFUTES (Q14)"]}
        g2 = {"Llama-3.1-8B": ["CONFIRMS (L31)"], "Qwen3-8B": ["CONFIRMS (Q3)"], "Qwen2.5-7B": ["CONFIRMS (B)"], "Llama-2-7B": ["REFUTES / REFUTES (L)"]}
        self.assertEqual(F.takeaway_02(g1, g2), "By group: goal 1 confirmed only in Llama-3 geometry (Llama-3.1-8B); goal 2 in 3 of the 4 groups run, all but full MHA (Llama-2-7B).")
        self.assertEqual(F.takeaway_02({}, {}), "By group: goal 1 not confirmed in any group yet; goal 2 in 0 of the 0 groups run.")
        svg = open(os.path.join(self.tmp, "svg", "02_the_models.svg")).read()
        self.assertNotIn("Goal 1 needs a hit worth hiding", svg)
        self.assertIn("By group:", svg)

    def test_slide_02_leads_each_goal_cell_with_the_chance_from_the_logs(self):
        """11-11 (the user: "update the slide 02 with giving the chances for those models"): each goal cell starts with the chance re-read
        from every session's logs, the last registered result beneath it; every model that ran carries a number in its chance."""
        svg = open(os.path.join(self.tmp, "svg", "02_the_models.svg")).read()
        for text in ("high chance: fastest arm in", "middle chance, best odds: 35 % of", "low chance to win, high to tie:", "low chance: ties recompute",
                     "re-read from every session's logs on 11-11"):
            self.assertIn(text, svg, text)
        self.assertNotIn("Grey: the chance said before the run", svg)
        by = {m[0]: m for m in F.MODELS_02}
        for name in ("Llama-3.1-8B", "Llama-3-8B", "Qwen3-8B", "Qwen3-14B", "Qwen2.5-7B", "Llama-2-7B"):
            for cell in (by[name][7], by[name][8]):
                self.assertRegex(cell, r"^(low|middle|high) chance", name); self.assertRegex(cell, r"\d", name)

    def test_slide_02_groups_every_model_once(self):
        """11-09 (the user): slide 02 groups the models by similarity -- every model of the table in exactly one group, each group named on the slide."""
        names = [m[0] for m in F.MODELS_02]; grouped = [n for _, g in F.MODEL_GROUPS_02 for n in g]
        self.assertEqual(sorted(grouped), sorted(names)); self.assertEqual(len(grouped), len(set(grouped)))
        svg = open(os.path.join(self.tmp, "svg", "02_the_models.svg")).read()
        for title, g in F.MODEL_GROUPS_02:
            self.assertIn(title.split(" -- ")[0], svg, title)
            for n in g:
                self.assertIn(f">{n}<", svg, n)

    def test_the_writer_slide_carries_each_models_rates(self):
        """11-09 (the user): the writer slowdown on a slide -- each model's quiet and writing rates, the slowdown and the gates' waits from
        tools/analysis/writer_slowdown.py, placed right after the every-arm slide."""
        d = json.load(open(os.path.join(self.tmp, "data", "writer_slowdown.json")))["rows"]
        path = os.path.join(self.tmp, "svg", "decision_2_P_4_the_drive_under_the_writer.svg")
        if not d:
            self.assertFalse(os.path.exists(path)); return
        svg = open(path).read()
        for r in d:
            self.assertIn(f">{r['model']}<", svg)
            if r["slowdown"]:
                self.assertIn(f">{r['slowdown']:.0f}x slower<", svg); self.assertIn(f">{r['quiet_mbps']:,.0f}<", svg)
        i = F.MAIN_ORDER.index("decision_2_P_3_every_arm"); self.assertEqual(F.MAIN_ORDER[i + 1], "decision_2_P_4_the_drive_under_the_writer")

    def test_slide_16_2_reads_t219(self):
        svg = open(os.path.join(self.tmp, "svg", "16_all_three_baselines_on_the_shared_drive.svg")).read()
        for t in ("ALWAYS RECOMPUTE", "ALWAYS LOAD", "THE ESTIMATE", "DECISION 1", "D1 MINUS BEST", "Llama-3-8B", "Qwen2.5-7B", "Llama-2-7B"):   # 11-05: Llama-2 rows (L)
            self.assertIn(t, svg, t)
        d = json.load(open(os.path.join(self.tmp, "data", "t219.json")))
        self.assertEqual(sorted(d), ["Llama-2-7B", "Llama-3-8B", "Qwen2.5-7B"])                   # 11-05: Llama-2 via T223 (L), PENDING until it banks
        self.assertIn(d["Llama-2-7B"]["verdict"], ("PENDING", "TIES THE BEST", "CONFIRMS", "INCONCLUSIVE", "REFUTES") + tuple(f"{x} / {y}" for x in ("CONFIRMS", "INCONCLUSIVE", "REFUTES") for y in ("CONFIRMS", "INCONCLUSIVE", "REFUTES")))
        c = d["Llama-3-8B"]
        if c["n_runs"] == 2:                                   # banked 11-04 13:52: the verdict and the whole-run cells as reported
            self.assertEqual(c["verdict"], "CONFIRMS")
            z = sum(r["ttft_s"]["z"]["whole"] for r in c["runs"]) / 2
            self.assertAlmostEqual(z, 6.38, delta=0.01); self.assertIn(">6.38<", svg)
        self.assertIn(("B", "T219", "Shared SSD, 3 baselines", "Does decision 1 beat always-recompute, always-load and the estimate on a shared SSD?", "16", ""), F.PRIORITY_30)

    def test_the_best_of_each_row_is_green(self):
        """The user, 11-04: "on every slide can you point out which numbers is the best among all baselines and runs?" -- every table slide
        carries the legend, and on the presented tables the lowest cell of each row is green and bold (ties all marked)."""
        mark = lambda v: f'fill="{F.GREEN}" font-weight="bold">{v}<'  # noqa: E731
        for name in ("14_ttft_vs_lmcache", "16_1_what_the_rule_did_on_the_shared_drive", "16_all_three_baselines_on_the_shared_drive",
                     "17_the_preload_on_llama3", "17_1_where_the_time_goes_as_the_wait_grows", "20_decision_1_and_2_vs_lmcache", "20_1_where_the_time_goes",
                     "decision_1_G", "decision_2_P"):
            svg = open(os.path.join(self.tmp, "svg", name + ".svg")).read()
            self.assertIn(">green: the lowest", svg, name)
        svg = open(os.path.join(self.tmp, "svg", "14_ttft_vs_lmcache.svg")).read()
        for row in F.PRESENTED_14:
            best = min(row[2:], key=float)
            self.assertIn(mark(best), svg, row)
            for v in row[2:]:
                if float(v) > float(best):
                    self.assertNotIn(mark(v), svg, (row, v))
        svg = open(os.path.join(self.tmp, "svg", "20_decision_1_and_2_vs_lmcache.svg")).read()
        for model, *vals in F.PRESENTED_20:
            now = [F.CORRECTED_20.get((model, k), v) for v, k in zip(vals, F.ARMS_20)]
            self.assertIn(mark(min(now, key=float)), svg, model)
        svg = open(os.path.join(self.tmp, "svg", "17_the_preload_on_llama3.svg")).read()
        for load, _, *vals in F.PRESENTED_17:
            now = [F.CORRECTED_17.get((load, j), v) for j, v in enumerate(vals)]
            self.assertIn(mark(min(now, key=float)), svg, load)


if __name__ == "__main__":
    unittest.main()
