"""fig_0831 (the 08-31 group-meeting deck): every figure builds from data/*.csv and the result
files, is valid XML, keeps its text inside the canvas, carries the numbers NUMBERS.md quotes, and
obeys the deck's wording rules. Also: the meeting folder must be self-contained (svg + png for
every figure), which is the standing rule for every deck folder."""
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DECK = os.path.join(REPO, "slides", "08312026")
sys.path.insert(0, os.path.join(REPO, "tools"))
import _paths  # noqa: E402,F401 -- every tools/* subfolder on sys.path (12-04)
import fig_0831 as f  # noqa: E402

NS = "{http://www.w3.org/2000/svg}"


def _texts(path):
    root = ET.parse(path).getroot()
    return " | ".join((t.text or "") for t in root.iter(NS + "text"))


class FigTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not os.path.exists(os.path.join(REPO, "slides", "08282026", "svg", "04a_architecture.svg")):
            raise unittest.SkipTest("the 08-28 deck's svg (an input of fig_0831.py) is not on this tree: slides/ is gitignored, svg folders removed 11-23")
        cls.out = tempfile.mkdtemp()
        p = subprocess.run([sys.executable, os.path.join(REPO, "tools", "figures", "fig_0831.py"), cls.out],
                           capture_output=True, text=True)
        assert p.returncode == 0, p.stderr[-1200:]
        cls.path = {n: os.path.join(cls.out, "svg", n) for n, _ in f.FIGURES}
        cls.path.update({n: os.path.join(cls.out, "questions", "svg", n) for n, _ in f.QUESTIONS})
        cls.t = {n: _texts(pth) for n, pth in cls.path.items()}

    def test_every_figure_written_and_well_formed(self):
        for name, p in self.path.items():
            self.assertTrue(os.path.exists(p), name)
            ET.parse(p)                       # raises on malformed XML

    def test_slide_1_is_the_llama_2_distribution_and_every_number_comes_from_the_arms(self):
        """User, 08-30: slide 1 is the problem, on one model. A bar reporting −100 ms reads as
        "nothing happens here", which is the opposite of a motivation — the two arms cross, and the
        crossing is the argument. Nothing here is typed: the percentiles and the crossing are
        recomputed from the same two result files the figure plots."""
        t = self.t["01_fetch_cost.svg"]
        fetch, recomp = f._sorted_ttft(f.FETCH_ARM), f._sorted_ttft(f.RECOMPUTE_ARM)
        self.assertEqual((f.FETCH_ARM, f.RECOMPUTE_ARM), ("belady_rec_v9", "bypass_v9"))
        self.assertGreater(min(len(fetch), len(recomp)), 4700)
        xp = f._crossing(fetch, recomp)
        self.assertAlmostEqual(xp, 81, delta=1.5)
        self.assertIn(f"they cross at the {f._ordinal(xp)} percentile", t)
        # the crossing is about the CURVES; the takeaway is about REQUESTS, and they are different
        # numbers (81st percentile vs 6-in-10 paired). Saying "81% of requests" conflated them.
        self.assertNotIn(f"{xp:.0f}% of requests", t)
        sp = f._paired_split()
        self.assertEqual(sp["helped_in_10"], 6)
        self.assertIn(f"helps {sp['helped_in_10']} out of 10 requests", t)
        self.assertIn(f"hurts the other {10 - sp['helped_in_10']} — harder than it helps", t)
        self.assertGreater(sp["loss"], sp["gain"])      # which is what "harder than it helps" claims
        self.assertLess(sp["gap"], 0.105)               # and why the mean sees nothing (spoken)
        for p in (50, 95, 99):                       # the panel's six numbers
            self.assertIn(f"{f._pct(recomp, p):.1f} s", t, f"recompute p{p}")
            self.assertIn(f"{f._pct(fetch, p):.1f} s", t, f"fetch p{p}")
        # the direction of each comparison must follow the data, not a hand-typed word
        self.assertIn(f"fetching is {f._pct(recomp, 50) - f._pct(fetch, 50):,.1f} s faster", t)
        self.assertIn(f"fetching is {f._pct(fetch, 99) - f._pct(recomp, 99):,.1f} s slower", t)

    def test_b10_answers_why_those_requests_are_slow(self):
        """01b used to be the GQA/MHA drive scatter, which explained a comparison that is now B4
        (user, 08-30: "I really don't understand what is happening here"). It answers slide 1's own
        question instead: the tail is a set of bad moments, not a set of hard requests."""
        t = self.t["B10_slow_when.svg"]
        d = f._slow_run()
        self.assertGreater(d["n"], 4700)
        # "slow" must be slide 1's own line, or the two figures disagree about who is slow
        self.assertAlmostEqual(d["cut"], f._pct(f._sorted_ttft(f.FETCH_ARM),
                                                f._crossing(f._sorted_ttft(f.FETCH_ARM),
                                                            f._sorted_ttft(f.RECOMPUTE_ARM))))
        self.assertIn(f"above {d['cut']:.1f} s, where the two curves crossed", t)
        self.assertIn(f"{d['bursts']} separate bursts, the longest {d['longest']} requests", t)
        self.assertIn(f"{d['share']:.0%} of the time", t)
        self.assertIn(f"{d['after']:.0%} of the time", t)
        self.assertIn(f"{d['slow_fetched']:.1f} s", t)
        self.assertIn(f"{d['slow_recomputed']:.1f} s", t)
        self.assertIn(f"correlation across runs: {d['cor']:.2f}", t)
        # the finding itself: bursty, and it does not travel with the request
        self.assertGreater(d["after"], 2 * d["share"])
        self.assertLess(d["cor"], 0.5)
        self.assertLess(d["slow_recomputed"], d["slow_fetched"] / 1.5)
        self.assertIn("It is a property of the moment the drive is in.", t)

    def test_slide_1_says_the_mean_hides_it(self):
        """The reason this slide exists rather than a bar: the mean is a wash BECAUSE the two halves
        cancel, so a mean-only view of this pair says nothing is wrong."""
        t = self.t["01_fetch_cost.svg"]
        # the arithmetic under the headline is spoken now, not printed (user, 08-30)
        for gone in ("The gains and the losses", "When it helps", "Look only at that average"):
            self.assertNotIn(gone, t, gone)
        # the motivation is named and boxed (user, 08-30), and it is the last thing on the slide
        self.assertIn("OUR MOTIVATION FOR THIS WORK", t)
        self.assertTrue(t.strip().endswith("That is the decision we add."), t[-60:])
        # no sign convention, no ± , no t: the legend that made the sign readable left with B4
        for jargon in ("−100 ± 105", "t = −1.0", "± 105 ms"):
            self.assertNotIn(jargon, t, jargon)
        self.assertIn("it always fetches.", t)
        self.assertNotIn("Qwen", t)              # one model on this slide (user, 08-30)
        self.assertNotIn("Llama-3", t)
        self.assertNotIn("Sources:", t)          # no footer at all (user, 08-30) — B4 carries it

    def test_q9_reads_the_two_arms_own_pacing_numbers(self):
        """Q9 explains that slide 1's rate is an outcome, not a setting — so the rates and durations
        on it must come from the arms' own summaries, and it must not imply a fixed offered rate."""
        t = self.t["Q9_request_rate.svg"]
        for arm in (f.FETCH_ARM, f.RECOMPUTE_ARM):
            sm = f._summary(arm)
            self.assertEqual(sm["concurrency"], 8, arm)      # closed-loop is the claim
            self.assertIn(f"{sm['achieved_rate']:.2f} requests per second", t, arm)
            self.assertIn(f"{f._hm(sm['duration_s'])} for all 4,800", t, arm)
        for must in ("CLOSED-LOOP", "the server sets the pace", "OPEN-LOOP", "we set the pace",
                     "0.35, 0.40, 0.44 per second", "Nothing induces the tail on slide 1."):
            self.assertIn(must, t, must)

    def test_ordinal_does_not_say_81th(self):
        for n, want in ((1, "1st"), (2, "2nd"), (3, "3rd"), (4, "4th"), (11, "11th"),
                        (12, "12th"), (13, "13th"), (21, "21st"), (81, "81st"), (100, "100th")):
            self.assertEqual(f._ordinal(n), want)

    def test_backup_b4_keeps_all_three_models(self):
        """B4 is the answer to "is this just one model?" — the effect follows KV heads, and Llama-3
        is the control that rules out the family, so it must keep every bar and its footer."""
        t = self.t["B4_tier_value_full.svg"]
        for must in ("+1,434 ± 30 ms", "+1,496 ± 28 ms", "−100 ± 105 ms", "Llama-3-8B",
                     "8 KV heads", "three models", "bypass_l3", "Mechanism:", "bills the tail",
                     "seven conditions", "Verified by effect"):
            self.assertIn(must, t, must)
        self.assertIn("Three 7B-class models, two signs, one variable — KV heads.", t)

    def test_backup_b4_orders_the_bars_by_kv_heads(self):
        """The sign change must read as a geometry axis, not as a model list (HANDOFF 08-29 08:20)."""
        t = self.t["B4_tier_value_full.svg"]
        self.assertLess(t.index("Qwen2.5-7B"), t.index("Llama-3-8B"))
        self.assertLess(t.index("Llama-3-8B"), t.index("Llama-2-7B"))

    def test_slide_3_explains_the_fixed_gate(self):
        """Slides 3 and 4 are the gate's two steps, one figure each (user, 08-30). The "why 256 MB?"
        panel came off the slide the same day — it is a spoken answer now (OUTLINE §3), so the
        figure must not carry it and must not imply a derivation either."""
        t = self.t["03_fixed_gate.svg"]
        r = f._pair_line(f.NOGATE_ARM, f.FIXED_ARM)
        self.assertEqual((f.NOGATE_ARM, f.FIXED_ARM), ("belady_rec_g10", "gated_g10"))
        # the band is mean / p95 / p99, both arms side by side (user, 08-30)
        self.assertIn(f"{r['gain']:,.0f} ms faster  (± {r['se']:.0f}, t = {r['t']:.0f})", t)
        for lab, before, after, diff in f._worth_rows(r):
            self.assertIn(lab, t, lab)
            self.assertIn(diff, t, diff)
        self.assertIn(f"{r['before']:.2f} s", t)
        self.assertIn(f"{r['p95_before']:.1f} s", t)
        self.assertIn(f"{r['p99_after']:.1f} s", t)
        # the cap drawn as the bytes it is: 256 MiB is 32 Llama-2 blocks, 512 tokens
        nb = int(f.FIXED_CAP / (f.BLOCK_MIB * 1024 ** 2))
        self.assertEqual(nb, 32)
        self.assertIn(f"is {nb} of them — {nb * 16} tokens", t)
        for must in ("bytes in flight  >  limit", "MISS — recompute it", "HIT  — fetch it"):
            self.assertIn(must, t, must)
        # the constant's provenance is spoken, not printed — but it must not be dressed up either
        for gone in ("Set by hand", "sensitivity", "128 / 512 / 1,024", "WHY THAT NUMBER"):
            self.assertNotIn(gone, t, gone)
        # no source footer on either gate slide (user, 08-30) — README.md carries provenance
        for name in ("03_fixed_gate.svg", "B14_adaptive_gate.svg"):
            self.assertNotIn("4,800 requests, 8 workers", self.t[name], name)
            self.assertNotIn("same session", self.t[name], name)

    def test_backup_b14_explains_the_adaptive_rule(self):
        """Was slide 4 until 08-31 (user: not presenting it today, presenting it next time), so it
        keeps its whole slide in the appendix and every assertion that guarded it. It removes the
        constant, and must not pretend it removes every constant either — the 0.5 s wait budget is
        still a guess, said out loud rather than printed."""
        t = self.t["B14_adaptive_gate.svg"]
        r = f._pair_line(f.FIXED_PAIR_ARM, f.ADAPTIVE_ARM)
        self.assertEqual((f.FIXED_PAIR_ARM, f.ADAPTIVE_ARM), ("gated_g11", "adaptive_g11"))
        self.assertIn(f"{r['gain']:,.0f} ms faster per request", t)
        self.assertIn(f"± {r['se']:.0f} ms, t = {r['t']:.1f}", t)
        for lab, a_, c_ in (("mean", f"{r['before']:.2f}", f"{r['after']:.2f}"),
                            ("slowest 5%", f"{r['p95_before']:.1f}", f"{r['p95_after']:.1f}"),
                            ("slowest 1%", f"{r['p99_before']:.1f}", f"{r['p99_after']:.1f}")):
            self.assertIn(f"{a_} s  →  {c_} s", t, lab)
        # the rule, and the two ends of the drive it was measured on
        self.assertIn(f"in the last {f.WINDOW_S:g} s )  ×  {f.WAIT_BUDGET_S:g} s", t)
        self.assertNotIn("cap", t)      # "limit", one word across the deck (user, 08-30)
        self.assertIn(f"clipped to {f.CAP_LO_MIB} MiB … {f.CAP_HI_MIB // 1024} GiB", t)
        for rate in (0.85, 3.3):
            self.assertIn(f"limit {rate * 1000 * f.WAIT_BUDGET_S:,.0f} MB", t)
        # the remaining guess is spoken, not printed (user, 08-30) — OUTLINE §4 carries it
        for gone in ("One guess is left", "Thursday's discussion"):
            self.assertNotIn(gone, t, gone)

    def test_the_two_gate_steps_still_carry_the_whole_ladder(self):
        """The ladder is off the deck; its two steps are slide 3 and (since 08-31) B14, so between
        them they must still carry every number the ladder did (B6 keeps the whole thing)."""
        three, four = self.t["03_fixed_gate.svg"], self.t["B14_adaptive_gate.svg"]
        both = three + " | " + four
        for must in ("957", "241", "6.92", "5.96", "6.09", "5.85", "34.9", "18.5", "18.0"):
            self.assertIn(must, both, must)
        self.assertNotIn("03_gate_ladder.svg", [n for n, _ in f.FIGURES])
        for demoted in ("B11_gate_segments.svg", "B12_gate_vs_load.svg", "B13_learner.svg"):
            self.assertIn(demoted, [n for n, _ in f.FIGURES], demoted)

    def test_slide_4_is_the_future_work_proposal(self):
        """User, 08-31, twice. First: the adaptive rule is next meeting's slide, so slide 4 is future
        work — the four directions the user named. Then: "we shouldn't show any experiment results,
        just a concept ... it's more like a proposal." So the assertion that carries the instruction
        is the negative one — no measurement of any kind may appear on this figure."""
        t = self.t["04_future_work.svg"]
        names = [n for n, _ in f.FIGURES]
        self.assertIn("04_future_work.svg", names)
        self.assertIn("B14_adaptive_gate.svg", names)          # demoted, not deleted
        self.assertNotIn("04_adaptive_gate.svg", names)
        # a proposal, not a report: the card numbers 1-4 are the only digits allowed through
        self.assertIsNone(re.search(r"\d\d", t), t)
        for banned in ("±", " ms", "%", "t = ", "faster", "s.e."):
            self.assertNotIn(banned, t, banned)
        # three cards, not four (user, 08-31: "maybe just remove 4, three is enough for now")
        for title in ("Make the limit adapt", "Learn the decision", "Beyond one dataset"):
            self.assertIn(title, t, title)
        self.assertEqual(t.count("→"), 3)      # exactly one proposal line per card
        for gone in ("More systems to compare", "LMCache", "Mooncake", "FlexKV", "swap the store"):
            self.assertNotIn(gone, t, gone)
        # 3 — the corpus and the query set are the ones the workload builder actually uses
        builder = open(os.path.join(REPO, "rag_workload.py")).read()
        for src, shown in (("wikimedia/wikipedia", "Wikipedia articles"),
                           ("rajpurkar/squad", "SQuAD questions")):
            self.assertIn(src, builder, src)
            self.assertIn(shown, t, shown)

    def test_future_work_cards_guard_their_own_width(self):
        """Svg.check() only guards the canvas, so a line running past a card's corner would ship
        silently — the same failure the ported architecture column had before it got a guard."""
        s = f.Svg("t")
        with self.assertRaises(SystemExit):
            f._fw_card(s, 40, 100, 592, 216, 1, "t", ["x" * 200], [])
        with self.assertRaises(SystemExit):
            f._fw_card(s, 40, 100, 592, 216, 1, "T" * 100, [], [])

    def test_backup_b13_merges_the_headroom_and_the_learner(self):
        """Was slide 4; off the Monday deck (user, 08-30) but kept whole — it is the Thursday story
        and the answer if anyone asks whether a learner beats the rule."""
        t = self.t["B13_learner.svg"]
        for must in ("1,944 ms", "1,147 ms", "497 ms", "100%", "59%", "26%", "49–55%",     # the headroom (T9 ranges)
                     "congestion features alone 51%", "the hit's own features 18%",
                     "1 · What we tried", "2 · What we changed", "3 · What cannot lose",
                     "887 ± 68 ms", "nominal 0.5 s", "Margin 0 = the rule, exactly."):
            self.assertIn(must, t, must)
        # before the arm banks the slide carries the pre-registration; after, the verdict (08-30: banked, -853)
        self.assertTrue("Fail condition: below +300 ms at t > 3." in t or "fail condition" in t)
        self.assertIn("out of fold", t)
        self.assertIn("another session, for scale", t)   # the online bar is a different session

    def test_backup_b7_and_b8_keep_the_standalone_versions(self):
        self.assertIn("100% of the ceiling", self.t["B7_learnability.svg"])
        self.assertIn("reward = the request's own measured TTFT, for whichever arm was taken",
                      self.t["B8_controller.svg"])

    def test_the_controller_diagram_draws_the_rule_as_the_floor_and_the_measured_reward(self):
        t = self.t["B8_controller.svg"]
        for must in ("THE RULE decides — by default", "THE LEARNER may override — under guards",
                     "override", "the rule is the floor, by construction",
                     "reward = the request's own measured TTFT, for whichever arm was taken",
                     "FETCH", "RECOMPUTE", "the rule's own wait estimate: bytes ÷ rate"):
            self.assertIn(must, t, must)

    def test_backup_b1_carries_the_mechanism_numbers_and_the_pre_registration(self):
        t = self.t["B1_slow_state.svg"]
        for must in ("0.85 GB/s, flat, for 2 h 23 min", "await 265 ms", "3.9 GB/s",
                     "3.3 GB/s", "it sends this drive nothing", "+43 ± 15 ms"):
            self.assertIn(must, t, must)
        self.assertIn("Fail condition not met", t)

    def test_backup_b5_names_the_weights_and_the_nominal_price(self):
        t = self.t["B5_bandit.svg"]
        for must in ("+0.49", "−0.64", "+0.02", "bytes ÷ rate", "nominal 0.5 s", "52%", "24 MB/s"):
            self.assertIn(must, t, must)

    def test_backup_b3_reports_the_lmcache_set_in_the_right_direction(self):
        """delta_ms(control, treatment) is mean(treatment − control): a negative delta means the
        treatment is FASTER. The 08-28 set is −108 / −195 / −303, i.e. three improvements."""
        t = self.t["B3_lmcache.svg"]
        for must in ("108 ms faster on the mean", "a further 195 ms faster", "303 ms faster per request",
                     "the slowest 1% 2.7 s worse", "the tail comes back down"):
            self.assertIn(must, t, must)
        self.assertNotIn("−108", t)          # the raw signed delta would read as a cost on a slide
        self.assertIn("mean-TTFT improvement per request", t)

    def test_ported_figures_lose_their_stale_cross_references(self):
        """A reused figure is copied in under the new slide number; a pointer to the old deck's
        slide is a defect (meeting-folder rule)."""
        self.assertNotIn("slide 4b", self.t["02_architecture.svg"])
        self.assertIn("fetch from the SSD, or recompute", self.t["02_architecture.svg"])
        b2 = self.t["B2_methodology.svg"]
        self.assertIn("13 checks", b2)
        self.assertIn("check 9: substrate", b2)
        self.assertNotIn("8 checks", b2)
        self.assertNotIn("slide 8", b2)          # the old deck's numbering
        self.assertNotIn("384", b2)              # a test count that would go stale on the slide

    def test_slide_2_answers_what_a_token_is_instead_of_carrying_the_ask(self):
        """User, 08-30: the ask comes off the opening slide (it goes by PM), and the column it used
        holds Q2's answer instead — what a token is, and what one weighs."""
        t = self.t["02_architecture.svg"]
        for gone in ("MY ASK FROM THIS MEETING", "An A100 window in the week of 09-07",
                     "~1.5 days, exclusive GPU + local NVMe."):
            self.assertNotIn(gone, t, gone)
        # RAG is a badge, and the three chips above it are named as what they add up to (user)
        self.assertIn("RAG", t)
        self.assertNotIn("RAG: a question", t)
        self.assertIn("the input prompt:", t)
        self.assertIn("a question plus its 2 retrieved articles", t)
        for must in ("WHAT IS A TOKEN?", "it's a piece of text", "Each token leaves a key and a value in",
                     "Llama-2: 512 bytes × 32 layers × 32 KV heads", "= 512 KiB per token",
                     "one 6,762-token prompt: 25 KB text → 3.3 GiB KV", "Everything else spills down."):
            self.assertIn(must, t, must)
        # the split-token chips are the point of the panel: "Southeastern" is not one token
        for piece in ("Alabama", "state", "S", "out", "he", "astern"):
            self.assertIn(piece, t, piece)
        # the caption is one plain line — the chips already show the split (user, 08-30)
        for gone in ("about 4 characters", "a rarer one splits", "(purple)"):
            self.assertNotIn(gone, t, gone)

    def test_slide_2_token_weight_is_the_one_q2_derives(self):
        """Slide 1 and the Q2 explainer must not drift: both read GEOMETRY, so 512 KiB is derived
        from the model config the other test checks, never typed."""
        b = f._token_bytes("Llama-2-7B")
        self.assertEqual(b, 512 * 1024)
        self.assertIn(f"= {b // 1024} KiB per token", self.t["02_architecture.svg"])
        self.assertIn(f"{b / 1024:,.0f} KiB per token", self.t["Q2_token_weight.svg"])

    def test_slide_2_prompt_text_size_is_measured_from_the_workload(self):
        """User, 08-31: "do we input the size of the input prompt, in KB?" We never do — the client
        posts the string (bench_client.py:559) and everything downstream counts tokens, then
        16-token blocks; the only bytes in the system are KV bytes, derived from the geometry. The
        gap between what is sent and what it becomes is why the tiers exist, so the panel states
        both — and the KB half is measured from the workload the arms actually ran, never typed."""
        wl = os.path.join(REPO, "data", "workload", "hiloc4800L", "requests.jsonl")
        if not os.path.exists(wl):
            self.skipTest("data/workload is not tracked; nothing to measure against")
        n = total = 0
        with open(wl) as fh:
            for line in fh:
                total += len(json.loads(line)["prompt"].encode())
                n += 1
        self.assertEqual(n, 4800)
        self.assertEqual(round(total / n / 1024), f.PROMPT_TEXT_KB)
        # 25 KB in, 3.3 GiB of KV out: the two must appear on the same line or the contrast is lost
        for name in ("00_always_fetch.svg", "02_architecture.svg"):
            line = next(x for x in self.t[name].split(" | ") if "KB text" in x)
            self.assertIn(f"{f.PROMPT_TEXT_KB} KB text", line)
            self.assertIn("3.3 GiB KV", line)

    def test_slide_2_gpu_tier_is_stated_whole_like_the_tiers_below_it(self):
        """The ported figure labelled the GPU 16 GiB — one card's half under TP=2 — while DRAM and
        SSD are stated whole. 65,536 tokens × 512 KiB = 32 GiB, and the panel now says both, so the
        half would read as a contradiction on the slide."""
        t = self.t["02_architecture.svg"]
        gib = f._GPU_KV_TOKENS_GIB()
        self.assertEqual(gib, 32.0)
        self.assertIn("32 GiB", t)
        self.assertNotIn("16 GiB", t)
        self.assertIn(f"the GPU holds {f.GPU_KV_TOKENS:,} tokens of KV", t)

    def test_slide_2_names_the_two_choices_it_points_at(self):
        """User, 08-30: “a choice between these two” did not say which two."""
        t = self.t["02_architecture.svg"]
        self.assertNotIn("a choice between these two", t)
        self.assertIn("THE TWO CHOICES", t)
        # "every tier hit" did not say which tier — three boxes sit under "WHERE ITS KV LIVES", and
        # only one of them is gated: vLLM returns HIT from the CPU primary tier before our code runs.
        self.assertNotIn("tier hit", t)
        footer = next(x for x in t.split(" | ") if x.startswith("Every SSD hit is a choice"))
        self.assertIn("FETCH", footer)
        self.assertIn("RECOMPUTE", footer)
        self.assertIn("Which one is cheaper is what we measure.", footer)

    def test_figure_00_is_figure_02_with_the_idea_taken_out(self):
        """User, 08-30: show the machine as it works today, then the same machine with the decision
        in it, so the change is one visible difference rather than a new picture. The pair is only
        worth two slides if everything else is identical — so pin exactly what may differ."""
        a = set(x for x in self.t["00_always_fetch.svg"].split(" | ") if x.strip())
        c = set(x for x in self.t["02_architecture.svg"].split(" | ") if x.strip())
        self.assertEqual(a ^ c, {
            # the machine as it is today
            "How multi-tier KV caching works today",
            "A request needs its KV. If DRAM or the SSD still has it, it is always fetched — "
            "however busy the drive is.",
            "WHAT HAPPENS TODAY", "no decision to make", "every SSD hit is fetched",
            "happens only when", "neither still has it",
            "Every SSD hit is fetched, whatever the drive is doing. Nobody asks whether "
            "recomputing would have been faster.",
            # and the one thing we add
            "What we change",
            "A request needs its KV. Either we read it back from the SSD, or we compute it again.",
            "THE TWO CHOICES", "the CPU decides", "fetch from the SSD, or recompute",
            "Every SSD hit is a choice: FETCH the saved KV, or RECOMPUTE it on the GPU. Which one "
            "is cheaper is what we measure.",
        })
        # the token panel, the three tiers and every number are on both, untouched
        for shared in ("= 512 KiB per token", "the GPU cannot read the SSD — it reads from here",
                       "6× the DRAM — 9 of every 10 fetches come from here", "32 GiB", "400 GiB"):
            self.assertIn(shared, a & c, shared)

    def test_the_three_tiers_have_three_colours(self):
        """User, 08-30. DRAM and the SSD were both the same grey, which is the one thing the figure
        must not say: the whole talk is about how differently they behave. The SSD's red is not a
        new colour — it is the SSD's colour on slide 3 (the in-flight blocks) and slide 1 (always
        fetch), so the deck reads as one palette."""
        for name in ("00_always_fetch.svg", "02_architecture.svg"):
            body = open(self.path[name]).read()
            for y in ("360", "530"):      # the two tier rects, not figure 00's grey pill
                self.assertNotIn(f'y="{y}" width="560" height="100" rx="10" fill="#f3f4f6"',
                                 body, name)
            self.assertIn('fill="#e7f0fa" stroke="#2b6cb0"', body, name)      # GPU, blue
            self.assertIn('fill="#efeaf7" stroke="#6d5aa8"', body, name)      # DRAM, purple
            self.assertIn('fill="#fbecea" stroke="#b8432f"', body, name)      # SSD, red
            self.assertEqual(body.count('stroke="#6d5aa8" stroke-width="2.5"'), 1, name)
            self.assertEqual(body.count('stroke="#b8432f" stroke-width="2.5"'), 1, name)

    def test_slide_2_pill_names_the_choice(self):
        """User, 08-30: "THE DECISION · every SSD hit" named the spot but not the choice, and "hit"
        hid the granularity. The pill points at the two boxes the header and footer name."""
        t = self.t["02_architecture.svg"]
        self.assertNotIn("THE DECISION", t)
        self.assertNotIn("every SSD hit", t)
        # two lines: who decides, then what they decide. "DECIDE" alone, on a wire, read as though
        # the wire decided — and every box on this figure is storage (user, 08-30).
        self.assertIn("the CPU decides", t)
        self.assertIn("fetch from the SSD, or recompute", t)

    def test_slide_2_ssd_box_says_one_thing(self):
        """The decision rate (672,568 hits, ~140 a request) was a third line competing for the same
        glance and confused readers rather than sizing the problem (user, 08-30). It is spoken now,
        from OUTLINE.md; the counter it came from still lives on questions/Q1, tested there."""
        t = self.t["02_architecture.svg"]
        for gone in ("one decision per", "672,568", "per request"):
            self.assertNotIn(gone, t, gone)
        self.assertIn("672,568", self.t["Q1_fetch_path.svg"])

    def test_slide_2_ssd_box_says_why_the_ssd_is_the_tier_that_matters(self):
        """"last stop before recompute" restated the choice the pill and footer already make twice,
        and left "DRAM is 65 GiB — isn't most reuse from DRAM?" unanswered (user, 08-30). Both
        numbers derive: the ratio from the figure's own tier labels, the share from Q1's csv."""
        t = self.t["02_architecture.svg"]
        self.assertNotIn("last stop before recompute", t)
        share = f.num(next(r for r in f.rows("fetch_origin.csv")
                           if r["model"] == "Llama-2-7B")["ssd_share"])
        self.assertAlmostEqual(share, 0.9069, places=4)
        self.assertEqual(round(f.SSD_GIB / f.DRAM_GIB), 6)
        self.assertIn("6× the DRAM — 9 of every 10 fetches come from here", t)
        # the tier labels the ratio is computed from must still be the ones on the figure
        self.assertIn(f"{f.DRAM_GIB} GiB", t)
        self.assertIn(f"{f.SSD_GIB} GiB", t)

    def test_slide_2_says_it_in_words_the_room_uses(self):
        """User, 08-30: "this hop", "back up the links" and "block hit" are how the code thinks
        about it, not how anyone listening does. Nothing on the opening slide may need the
        vocabulary the slide is there to introduce."""
        t = self.t["02_architecture.svg"]
        for jargon in ("this hop", "back up the links", "block hit", "carry the KV",
                       "carry it back up", "first overflow when the GPU fills",
                       "16-token block", "passes through here"):
            self.assertNotIn(jargon, t, jargon)
        for plain in ("read the saved KV", "back onto the GPU", "fetch from the SSD, or recompute",
                      "read it back from the SSD",
                      "the GPU cannot read the SSD — it reads from here"):
            self.assertIn(plain, t, plain)

    def test_slide_2_width_guard_refuses_an_overlong_line(self):
        """The ask block once spilled its box because raw SVG never reaches Svg.check(). The port
        does its own fitting now, so the guard itself needs a test."""
        with self.assertRaises(SystemExit):
            f._text(80, 100, "x" * 200, 12, right=412)
        with self.assertRaises(SystemExit):
            f._text(1220, 150, "X" * 200, 15, left=760, anchor="end")
        with self.assertRaises(SystemExit):    # the pill's label is centred in a fixed-width rect
            f._text(900, 491, "x" * 60, 12, right=1004, left=796, anchor="middle")
        self.assertIn("fits", f._text(80, 100, "fits", 12, right=412))

    def test_q2_geometry_matches_the_models_we_actually_serve(self):
        """The explainer's layer/KV-head counts are read off the real configs, so the figure cannot
        drift from the models in models/. head_dim 128 is what makes a square exactly 512 bytes."""
        import json as _json
        for name, path in (("Llama-2-7B", "models/llama-2-7b-hf"),
                           ("Llama-3-8B", "models/llama-3-8b-hf")):
            with open(os.path.join(REPO, path, "config.json")) as fh:
                cfg = _json.load(fh)
            _, _, layers, kvh, _ = next(g for g in f.GEOMETRY if g[0] == name)
            self.assertEqual(layers, cfg["num_hidden_layers"], name)
            self.assertEqual(kvh, cfg.get("num_key_value_heads", cfg["num_attention_heads"]), name)
            hd = cfg.get("head_dim", cfg["hidden_size"] // cfg["num_attention_heads"])
            self.assertEqual(hd, 128, f"{name}: a square is 2 x 128 x 2 bytes")

    def test_q2_squares_are_really_to_scale(self):
        """'Drawn to the same scale' has to be true: one pitch for all three, so area is
        layers x KV heads is bytes. 1,024 / 112 is the deck's 9.1x."""
        areas = [layers * kvh for _, _, layers, kvh, _ in f.GEOMETRY]
        self.assertEqual(areas, [1024, 256, 112])
        self.assertAlmostEqual(areas[0] / areas[2], 9.1, places=1)
        self.assertIn("9.1×", self.t["Q2_token_weight.svg"])

    def test_q2_carries_the_weights_and_a_real_token_split(self):
        t = self.t["Q2_token_weight.svg"]
        for must in ("512 KiB per token", "128 KiB per token", "56 KiB per token",
                     "1,024 squares", "256 squares", "112 squares",
                     "512 bytes", "3.30 GiB", "0.36 GiB",
                     "Alabama", "astern",                      # the real Llama-2 tokenizer split
                     "The parameter count does not appear."):
            self.assertIn(must, t, must)
        self.assertEqual(len(f.TOKENS), 16)                    # exactly one vLLM block
        self.assertEqual(sum(1 for _, split in f.TOKENS if split), 4)   # "Southeastern" -> 4 pieces

    def test_q1_answers_where_a_fetch_comes_from(self):
        """The path has no SSD→GPU hop, and ~90% of blocks reaching the GPU came from the SSD."""
        t = self.t["Q1_fetch_path.svg"]
        for must in ("no direct", "SSD→GPU", "PCIe", "NVMe", "GPUDirect Storage",
                     "4,096 blocks", "8,320 blocks", "51,200 blocks",
                     "91%", "88%", "89%", "672,568", "came from the SSD"):
            self.assertIn(must, t, must)
        self.assertIn("Writes are not controlled: both arms store.", t)   # the honest caveat

    def test_q1_shares_are_computed_from_the_arms_not_retyped(self):
        """blocks_to_gpu in the csv must still match the arm's own kv_offload byte counter."""
        for r in f.rows("fetch_origin.csv"):
            sm = f._summary(r["arm"])
            self.assertIsNotNone(sm, r["arm"])
            b = [v for k, v in (sm.get("kv_offload") or {}).items() if "load_bytes_total" in k][0]
            blocks = b / (float(r["block_mib"]) * 1024 ** 2)
            self.assertAlmostEqual(blocks, float(r["blocks_to_gpu"]), delta=1.0, msg=r["arm"])
            self.assertAlmostEqual(float(r["ssd_loads"]) / blocks, float(r["ssd_share"]), places=3)
            self.assertGreater(float(r["ssd_share"]), 0.85, r["arm"])

    def test_q3_says_the_cap_is_bytes_in_flight_and_shows_it(self):
        t = self.t["Q3_gate_bytes.svg"]
        for must in ("It is not a number of requests, or of blocks, or a rate.",
                     "32 blocks", "128 blocks", "293 blocks", "512 tokens",
                     "268,435,456 bytes", "limit = 256 MiB",
                     "answer MISS  (recompute it)", "answer HIT   (fetch it)",
                     "clipped to 64 MiB … 2 GiB"):
            self.assertIn(must, t, must)

    def test_q3_block_arithmetic_is_right(self):
        """256 MiB is a different number of blocks on each model — the point of the panel."""
        self.assertEqual(f.FIXED_CAP, 256 * 1024 ** 2)
        got = [round(f.FIXED_CAP / (blk * 1024 ** 2)) for _, blk, _ in f.GATE_UNITS]
        self.assertEqual(got, [32, 128, 293])

    def test_q6_gives_each_machine_a_job_and_a_scarce_resource(self):
        t = self.t["Q6_who_does_what.svg"]
        for must in ("GPU  ·  2× RTX 3090", "CPU  ·  the host", "SSD  ·  one NVMe drive",
                     "IT HOLDS", "IT RUNS", "IT RUNS OUT OF",
                     "nothing. It computes nothing at all.",         # the SSD does no compute
                     "IF WE FETCH", "IF WE RECOMPUTE", "run the prefill again on the GPU",
                     "first token"):
            self.assertIn(must, t, must)
        self.assertIn("drawn the same length on purpose", t)   # the schematic must not imply a winner

    def test_q6_lanes_are_the_same_length(self):
        """The two timelines must not encode an answer: which one finishes first is the measurement."""
        fetch = sum(w for _, w, _ in f.FETCH_LANE)
        recompute = sum(w for _, w, _ in f.RECOMPUTE_LANE)
        self.assertEqual(fetch, recompute)

    def test_q8_explains_p99_on_the_runs_own_curve(self):
        t = self.t["Q8_p99.svg"]
        for must in ("THE WHOLE RUN, SORTED", "THE LAST 5%, MAGNIFIED", "p99",
                     "48th slowest", "45.6 s", "21.5 s", "Queueing.",
                     "it is measured, like the average", "35.2 s", "18.5 s"):
            self.assertIn(must, t, must)
        self.assertIn("noisier than a mean over 4,800", t)      # the honest caveat about ~48 samples

    def test_q8_curve_numbers_come_from_the_arms(self):
        """The p99 values printed on the figure are the arms' own, not the csv's rounded ones."""
        for arm, want in (("belady_rec_g10", 35.2), ("gated_g10", 18.5)):
            v = f._sorted_ttft(arm)
            self.assertEqual(len(v), 4800, arm)
            self.assertAlmostEqual(v[int(0.99 * len(v))], want, delta=0.1, msg=arm)

    def test_wording_rules(self):
        """Never 'beats PCR', never a TTFT win over PEEK, and 'fail condition' not 'falsifier'."""
        joined = " ".join(self.t.values())
        for banned in ("beats PCR", "beats PEEK", "faster than PEEK", "falsifier",
                       "state of the art", "SOTA"):
            self.assertNotIn(banned, joined, banned)
        # PEEK may appear only where the deck disclaims a win over it
        for chunk in joined.split("PEEK")[:-1]:
            self.assertTrue(chunk.rstrip().endswith("does not show: a TTFT win over"),
                            "PEEK named outside the disclaimer")

    def test_renderer_constraints(self):
        """ImageMagick ignores opacity, mis-renders stroke-dasharray, overprints tspan and drops
        marker-end. Nothing in the deck may rely on them."""
        for name, p in self.path.items():
            with open(p) as fh:
                body = fh.read()
            for banned in ("opacity=", "stroke-dasharray", "<tspan", "marker-end"):
                self.assertNotIn(banned, body, f"{name}: {banned}")

    def test_ladder_leaves_a_placeholder_while_an_arm_is_still_running(self):
        rs = f._ladder_rows()
        self.assertEqual(len(rs), 5)
        self.assertEqual(rs[0][0], "no gate (always fetch)")
        last = rs[-1]
        self.assertTrue(last[1] is None or isinstance(last[1], float))
        if last[1] is None:                    # the arm has not banked: the figures must say so
            self.assertIn("running", self.t["B6_gate_ladder_full.svg"])
            self.assertIn("Running tonight. Fail condition: below +300 ms at t > 3.",
                          self.t["B13_learner.svg"])

    def test_ladder_auto_fills_from_the_result_files_when_the_arm_banks(self):
        """The Sunday refresh must be `fig_0831.py && ./render.sh`, with no csv editing."""
        real_summary, real_delta = f._summary, f.delta_ms
        f._summary = lambda a: {"ttft_mean": 5.10, "ttft_p99": 15.5, "n_ok": 4800, "duration_s": 7000.0}
        f.delta_ms = lambda a, b: (612.0, 70.0, 8.7, 4800)
        try:
            rs = f._ladder_rows()
        finally:
            f._summary, f.delta_ms = real_summary, real_delta
        self.assertAlmostEqual(rs[-1][1], 5.10)
        self.assertAlmostEqual(rs[-1][4], 612.0)

    def test_slide_4_states_the_t20_verdict_the_moment_the_arm_banks(self):
        """Sunday's refresh must not leave 'running tonight' on a Monday slide. Pre-registered:
        a win is >= +300 ms over the rule at t > 3."""
        real_summary, real_delta = f._summary, f.delta_ms
        f._summary = lambda a: {"ttft_mean": 5.10, "ttft_p99": 15.5, "n_ok": 4800, "duration_s": 7000.0}
        try:
            f.delta_ms = lambda a, b: (612.0, 70.0, 8.7, 4800)
            self.assertEqual(f._t20_line(),
                             "Result: +612 ± 70 ms over the rule (t = +8.7) — fail condition not met.")
            f.delta_ms = lambda a, b: (90.0, 70.0, 1.3, 4800)
            self.assertEqual(f._t20_line(),
                             "Result: +90 ± 70 ms over the rule (t = +1.3) — fail condition met.")
            f.delta_ms = lambda a, b: (-400.0, 70.0, -5.7, 4800)
            self.assertIn("fail condition met", f._t20_line())
        finally:
            f._summary, f.delta_ms = real_summary, real_delta

    def test_no_figure_invents_a_number_that_is_not_in_the_data_files(self):
        """Slide 1 and slide 4 are plotted from the csvs, so a retyped number would diverge. B4 is
        the whole csv; the deck figure is the two models shown (user, 08-30) — checked separately so
        dropping a bar cannot quietly become dropping a number from a bar that is still drawn."""
        tv = {r["model"]: r for r in f.rows("tier_value_by_model.csv")}
        fmt = lambda r: f"{float(r['tier_value_ms']):+,.0f}".replace("-", "−").replace("+-", "−")
        for model, r in tv.items():
            self.assertIn(fmt(r), self.t["B4_tier_value_full.svg"], model)
        # slide 1 no longer plots the csv at all — it plots the two arms directly (user, 08-30)
        self.assertNotIn("Llama-3-8B", self.t["01_fetch_cost.svg"])

    def test_the_meeting_folder_is_self_contained(self):
        """Standing rule: the meeting folder holds every figure as svg AND png, plus render.sh and
        an index. The Q&A explainers live in their own subfolder, with the same rule."""
        for sub_dir, figs in (("", f.FIGURES), ("questions", f.QUESTIONS)):
            root = os.path.join(DECK, sub_dir) if sub_dir else DECK
            svgs = sorted(n[:-4] for n in os.listdir(os.path.join(root, "svg")) if n.endswith(".svg"))
            pngs = sorted(n[:-4] for n in os.listdir(os.path.join(root, "png")) if n.endswith(".png"))
            self.assertEqual(svgs, pngs, sub_dir or "deck")
            self.assertEqual(svgs, sorted(n[:-4] for n, _ in figs), sub_dir or "deck")
            self.assertTrue(os.path.exists(os.path.join(root, "README.md")), sub_dir or "deck")
        self.assertTrue(os.access(os.path.join(DECK, "render.sh"), os.X_OK))

    def test_no_question_figure_leaks_into_the_deck(self):
        """The deck is six slides; a Q&A explainer in svg/ would make png/ misread in slide order."""
        deck = [n for n, _ in f.FIGURES]
        self.assertFalse([n for n in deck if n.startswith("Q")], deck)
        # Q1-Q4, Q6-Q8 from the professor's 08-29 list (Q5 was never asked), plus Q9 from the
        # 08-30 slide review. Every one of them is mapped in questions/README.md.
        self.assertEqual(len(f.QUESTIONS), 8)
        readme = open(os.path.join(DECK, "questions", "README.md")).read()
        for name, _ in f.QUESTIONS:
            self.assertIn(name[:-4], readme, name)      # the index names figures without a suffix

    def test_q4_gets_the_tier_contract_right(self):
        """The SSD is written through, not filled by DRAM eviction — and only its eviction costs."""
        t = self.t["Q4_gpu_kv.svg"]
        for must in ("the same GPU KV blocks", "identical state", "different cost",
                     "evicts them LRU when the GPU needs space",
                     "cascaded to the SSD at the same time — write-through, not on eviction.",
                     "A DRAM eviction never causes a recompute.",
                     "must prefill it again", "no capacity and no eviction at all"):
            self.assertIn(must, t, must)

    def test_q7_shows_prefill_is_real_and_the_control_is_verified_by_effect(self):
        t = self.t["Q7_prefill.svg"]
        for must in ("FIRST TIME THIS PROMPT IS SEEN", "SEEN AGAIN, KV IS IN THE TIERS",
                     "The tier answers MISS.", "672,568 SSD loads", "0 SSD loads",
                     "Verified by effect, not by a flag.", "1,890 distinct prefixes"):
            self.assertIn(must, t, must)
        self.assertIn("It is not a model, an estimate or a replay.", t)

    def test_overflow_check_is_still_armed(self):
        s = f.Svg("x")
        s.text(1200, 100, "a string far too long to fit in the eighty pixels that remain on the right", 16)
        with self.assertRaises(ValueError):
            s.check()


if __name__ == "__main__":
    unittest.main()
