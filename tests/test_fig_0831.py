"""fig_0831 (the 08-31 group-meeting deck): every figure builds from data/*.csv and the result
files, is valid XML, keeps its text inside the canvas, carries the numbers NUMBERS.md quotes, and
obeys the deck's wording rules. Also: the meeting folder must be self-contained (svg + png for
every figure), which is the standing rule for every deck folder."""
import os
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DECK = os.path.join(REPO, "slides", "08312026")
sys.path.insert(0, os.path.join(REPO, "tools"))
import fig_0831 as f  # noqa: E402

NS = "{http://www.w3.org/2000/svg}"


def _texts(path):
    root = ET.parse(path).getroot()
    return " | ".join((t.text or "") for t in root.iter(NS + "text"))


class FigTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.out = tempfile.mkdtemp()
        p = subprocess.run([sys.executable, os.path.join(REPO, "tools", "fig_0831.py"), cls.out],
                           capture_output=True, text=True)
        assert p.returncode == 0, p.stderr[-1200:]
        cls.path = {n: os.path.join(cls.out, "svg", n) for n, _ in f.FIGURES}
        cls.path.update({n: os.path.join(cls.out, "questions", "svg", n) for n, _ in f.QUESTIONS})
        cls.t = {n: _texts(pth) for n, pth in cls.path.items()}

    def test_every_figure_written_and_well_formed(self):
        for name, p in self.path.items():
            self.assertTrue(os.path.exists(p), name)
            ET.parse(p)                       # raises on malformed XML

    def test_slide_2_carries_the_three_banked_tier_values(self):
        t = self.t["02_tier_value.svg"]
        for must in ("+1,434 ± 30 ms", "+1,496 ± 28 ms", "−100 ± 105 ms",
                     "Qwen2.5-7B", "Llama-3-8B", "Llama-2-7B", "GQA", "MHA",
                     "4 KV heads", "8 KV heads", "32 KV heads"):
            self.assertIn(must, t, must)
        self.assertIn("t = +48", t)
        self.assertIn("t = −1", t)            # U+2212, not a hyphen

    def test_slide_2_orders_the_bars_by_kv_heads(self):
        """The sign change must read as a geometry axis, not as a model list (HANDOFF 08-29 08:20)."""
        t = self.t["02_tier_value.svg"]
        self.assertLess(t.index("Qwen2.5-7B"), t.index("Llama-3-8B"))
        self.assertLess(t.index("Llama-3-8B"), t.index("Llama-2-7B"))
        self.assertIn("Three 7B-class models, two signs, one variable — KV heads.", t)

    def test_slide_3_is_the_three_hand_written_steps_only(self):
        """Cut deck (user, 08-29): the ladder shows no gate → fixed → adaptive. The bandit is told
        once, on slide 4, where its story lives — not twice."""
        t = self.t["03_gate_ladder.svg"]
        for must in ("+957 ± 96 ms", "+241 ± 68 ms", "no gate", "fixed gate 256 MB", "adaptive rule",
                     "6.92 s", "5.96 s", "5.85 s", "34.9 s", "18.5 s", "18.0 s"):
            self.assertIn(must, t, must)
        for gone in ("−887", "fetch-delay bandit", "TTFT-reward learner", "6.84 s"):
            self.assertNotIn(gone, t, gone)
        self.assertIn("paired difference against the step above", t)

    def test_slide_3_carries_the_phase_breakdown_that_motivates_the_learner(self):
        """The segment inset is folded into slide 3 so it is not a slide of its own."""
        t = self.t["03_gate_ladder.svg"]
        for must in ("−270 ms", "+278 ms", "+340 ms", "the tier is still filling",
                     "AND WHERE THE MEASURED RULE STILL LOSES", "next slide"):
            self.assertIn(must, t, must)

    def test_backup_b6_keeps_the_whole_ladder_including_the_learners(self):
        t = self.t["B6_gate_ladder_full.svg"]
        for must in ("−887 ± 68 ms", "fetch-delay bandit", "TTFT-reward learner", "6.84 s", "14.3 s"):
            self.assertIn(must, t, must)

    def test_slide_3_scopes_the_controller_results_to_llama_2(self):
        """HANDOFF wording rule: the controller results are Llama-2 (MHA) results, scoped so."""
        t = self.t["03_gate_ladder.svg"]
        self.assertIn("Llama-2-7B (MHA)", t)
        self.assertIn("saturation remedy, not a universal one", t)

    def test_slide_3b_shows_the_fill_phase_loss_next_to_the_steady_state_wins(self):
        t = self.t["03b_gate_segments.svg"]
        for must in ("−270 ms", "+278 ms", "+340 ms", "the tier is still filling"):
            self.assertIn(must, t, must)

    def test_slide_4_merges_the_headroom_and_the_learner(self):
        """Cut deck: one slide answers 'is it learnable' and 'what did the learner do'."""
        t = self.t["04_learner.svg"]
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
        self.assertNotIn("slide 4b", self.t["01_architecture.svg"])
        self.assertIn("THE DECISION · every SSD hit", self.t["01_architecture.svg"])
        b2 = self.t["B2_methodology.svg"]
        self.assertIn("13 checks", b2)
        self.assertIn("check 9: substrate", b2)
        self.assertNotIn("8 checks", b2)
        self.assertNotIn("slide 8", b2)          # the old deck's numbering
        self.assertNotIn("384", b2)              # a test count that would go stale on the slide

    def test_slide_1_carries_the_ask(self):
        """Cut deck: the ask is said on the opening slide as well as the last one, so an overrun
        cannot swallow it."""
        t = self.t["01_architecture.svg"]
        for must in ("MY ASK FROM THIS MEETING", "An A100 window in the week of 09-07",
                     "~1.5 days, exclusive GPU + local NVMe."):
            self.assertIn(must, t, must)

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
                     "268,435,456 bytes", "cap = 256 MiB",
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
                          self.t["04_learner.svg"])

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
        """Slide 2 and slide 4 are plotted from the csvs, so a retyped number would diverge."""
        tv = {r["model"]: r for r in f.rows("tier_value_by_model.csv")}
        t = self.t["02_tier_value.svg"]
        for model, r in tv.items():
            self.assertIn(f"{float(r['tier_value_ms']):+,.0f}".replace("-", "−").replace("+-", "−"),
                          t.replace("−", "−"), model)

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
        """The deck is five slides; a Q&A explainer in svg/ would make png/ misread in slide order."""
        deck = [n for n, _ in f.FIGURES]
        self.assertFalse([n for n in deck if n.startswith("Q")], deck)
        self.assertEqual(len(f.QUESTIONS), 7)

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
