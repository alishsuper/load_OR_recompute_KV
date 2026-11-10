"""T142 (2026-10-05): the coin cells on Llama-3-8B, the model between the two -- its runner, launcher, workloads and reader.

Pinned, and why:
  * the runner's machinery is T118's VERBATIM except the unit name; everything else is T140's runner with the phase fixed to
    llama3 -- the model on this box, TP=2, the GPU's KV budget from the geometry rule (the same 65,536 tokens as the other
    two models), Llama's measure constants -- and eight cells: two long lengths cut in LLAMA-3 tokens x two loads x B 4/8;
  * the tier footprint is computed, not assumed: about half the hits come from CPU memory on this model, so the registered
    reading uses hits with SSD chunks and tabulates the rest;
  * the launcher waits on T97 sessions 3-4's marker, has no merge, and from the hold on is T140's launcher;
  * the reader's verdict is the registration's: loading faster at the anchor load in every cell, the per-token gap between
    Qwen's and Llama-2's, the gap moving toward zero under deep waiting; a flip is reported when it occurs.
"""
import json
import os
import re
import subprocess
import sys
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
import t142_analysis as T  # noqa: E402

R, L, R118, R140, L140 = ("scripts/t142_llama3_coin.sh", "scripts/gated_t142_launch.sh", "scripts/t118_sched_rule.sh",
                          "scripts/t140_qwen_short_sweep.sh", "scripts/gated_t140_launch.sh")
WL = (("s", "hiloc4800T3S"), ("l", "hiloc4800T3L"))


def read(rel):
    with open(os.path.join(REPO, rel)) as fh:
        return fh.read()


def cell_order(order):
    t = read(R)
    block = t[t.index('LIST=""\nfor LEN in'):t.index('ARMS=""\nfor C in $LIST')]
    script = f"LMP=lm_j1; ORDER={order}; TIMERS_ENV=; MEASURE_ENV_L=; RULE_ENV=; COIN_ENV=\nsay() {{ :; }}\n" \
             + block + '\nfor C in $LIST; do echo "$C"; done\n'
    r = subprocess.run(["bash", "-c", script], capture_output=True, text=True, timeout=30)
    return [l.split("|") for l in r.stdout.split()]


class TheRunner(unittest.TestCase):
    def test_the_machinery_is_t118s_verbatim_except_the_unit_name(self):
        def mach(text):
            a = text.index('Q=0\nsay "waiting for 5 quiet minutes (no engine)"\n'); return text[a:text.index("\nphase_$PHASE\n", a)]
        self.assertEqual(mach(read(R)).replace("rlkv-t142-", "rlkv-t118-"), mach(read(R118)))

    def test_the_eight_cells_are_two_long_lengths_two_loads_two_batches(self):
        cells = cell_order("forward")
        want = {(f"lm_j1{lab}_s{ld}b{b}", str(b), sched, wl) for lab, wl in WL
                for ld, sched in (("8", "stoch_a"), ("32", "stoch_a_w32")) for b in (4, 8)}
        self.assertEqual(len(cells), 8); self.assertEqual({tuple(c) for c in cells}, want)
        self.assertEqual(cell_order("reverse"), list(reversed(cells)))

    def test_the_phase_is_llama3_with_the_geometry_rules_kv_budget(self):
        t = read(R)
        self.assertIn("PHASE=llama3; SUFFIX=${1:?", t)
        self.assertIn("phase_llama3() { MODEL=$PWD/models/llama-3-8b-hf; TP=2; KV_BYTES=4294967296; LM_DISK_GB=200; }", t)
        self.assertIn("\nphase_$PHASE\n", t)
        self.assertLess(t.index("phase_llama3() {"), t.index("\nphase_$PHASE\n"))
        self.assertIn('[ -f models/llama-3-8b-hf/config.json ] || { say "ABORT: models/llama-3-8b-hf is not on this box"; exit 1; }', t)
        import tier_geometry as tg
        g = tg.geometry({"num_hidden_layers": 32, "num_attention_heads": 32, "num_key_value_heads": 8, "hidden_size": 4096}, tp=2)
        self.assertEqual(g["KV_CACHE_BYTES"], 4294967296)

    def test_every_arm_prices_measures_and_flips_with_llamas_constants(self):
        t = read(R)
        self.assertIn('ENV_ARMS="$TIMERS_ENV $MEASURE_ENV_L $RULE_ENV $COIN_ENV"', t)
        self.assertEqual(t.count('--env "$MEASURE_ENV_L $TIMERS_ENV"'), 2)
        self.assertNotIn("MEASURE_ENV_Q $", t.replace('MEASURE_ENV_Q="', ""))
        self.assertIn('COIN_BANNER=$(echo "$BANNERS" | grep -c "SCHED COIN MODE ACTIVE p_load=0.50 seed=$SEED ")', t)

    def test_everything_outside_the_named_changes_is_t140s_runner(self):
        def body(text):
            return text[text.index("LMP=lm_$SUFFIX"):]
        ours = body(read(R))
        for a, b in (("t142_llama3_coin", "t140_qwen_short_sweep"), ("another t142 chain", "another t140 chain"),
                     ('phase_llama3() { MODEL=$PWD/models/llama-3-8b-hf; TP=2; KV_BYTES=4294967296; LM_DISK_GB=200; }   # T142: 4 GiB per GPU = 65,536 tokens (tools/tier_geometry.py)\n'
                      '[ -f models/llama-3-8b-hf/config.json ] || { say "ABORT: models/llama-3-8b-hf is not on this box"; exit 1; }\n', ""),
                     ("for S in stoch_a stoch_a_w32; do", "for S in stoch_a stoch_a_w16 stoch_a_w32; do"),
                     ("for W in hiloc4800T3S hiloc4800T3L; do", "for W in hiloc4800Q600 hiloc4800Q1100; do"),
                     ("(tools/ctx_workloads.py --tokenizer models/llama-3-8b-hf derives T3S / T3L)", "(tools/ctx_workloads.py --tokenizer derives Q600 / Q1100)"),
                     ('--env "$MEASURE_ENV_L $TIMERS_ENV"', '--env "$MEASURE_ENV_Q $TIMERS_ENV"'),
                     ('say "T142 llama-3 coin cells | seed=$SEED order=$ORDER | cells: length x load x B (8);', 'say "T140 qwen short-hit coin sweep | seed=$SEED order=$ORDER | cells: length x load x B (12, three loads);'),
                     ("rlkv-t142-", "rlkv-t140-"), ("RLKV_T142_CELLS", "RLKV_T140_CELLS"),
                     ("for LEN in s:hiloc4800T3S l:hiloc4800T3L; do", "for LEN in q6:hiloc4800Q600 q11:hiloc4800Q1100; do"),
                     ("  for LD in 8:stoch_a 32:stoch_a_w32; do", "  for LD in 8:stoch_a 16:stoch_a_w16 32:stoch_a_w32; do"),
                     ('ENV_ARMS="$TIMERS_ENV $MEASURE_ENV_L $RULE_ENV $COIN_ENV"', 'ENV_ARMS="$TIMERS_ENV $MEASURE_ENV_Q $RULE_ENV $COIN_ENV"')):
            ours = ours.replace(a, b)
        theirs = body(read(R140))
        cut = lambda x: x[:x.index(".venv/bin/python3 tools/t1")]          # the reader call and the marker differ by design
        self.assertEqual(cut(ours), cut(theirs))
        self.assertIn('tools/t142_analysis.py "$LMP" >> $LOG', read(R)); self.assertIn("=== T142 COMPLETE $SUFFIX seed=$SEED", read(R))

    def test_the_registration_and_the_footprint_are_in_the_header(self):
        h = read(R)[:3600].lower()
        for w in ("pre-registered", "predictions", "tier footprint", "131,072", "57,344", "524,288", "hits with ssd chunks", "0.8 gb/s"):
            self.assertIn(w, h, w)

    def test_it_parses_and_names_no_engine_or_client_in_full(self):
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, R)]).returncode, 0)
        for word in ("vllm" + " serve", "bench_" + "client"):
            self.assertNotIn(word, read(R))


class TheLauncher(unittest.TestCase):
    def test_it_waits_on_t97_sessions_three_and_fours_marker_and_merges_nothing(self):
        t = read(L)
        self.assertIn('until grep -q "=== T97 SESSIONS 3-4 FINISHED" logs/t97b_launch.log', t)
        self.assertIn('grep -qE "=== T97 SESSIONS 3-4 NOT RUN" logs/t97b_launch.log', t)
        self.assertIn("RUNNER=scripts/t142_llama3_coin.sh", t)
        for word in ("git merge", "git reset", "BRANCH=", "commit -q -F"):
            self.assertNotIn(word, t, word)

    def test_from_the_hold_to_the_gate_it_is_t140s_launcher(self):
        cut = lambda x: x[x.index("HELD=0"):x.index('say "gate passed')]
        ours = cut(read(L))
        for a, b in (("T142_HOLD", "T140_HOLD"), ("before T142 starts", "before T140 starts"), ("T142 is NOT started", "T140 is NOT started"),
                     ("t142 llama-3 coin cells (j1 seed 143, j2 seed 144)", "t140 qwen short-hit coin sweep (e1 seed 136, e2 seed 137)"),
                     ("=== T142 NOT RUN", "=== T140 NOT RUN"), ("ARM_ALERT.handled_t142_", "ARM_ALERT.handled_t140_"), ("[t142]", "[t140]")):
            ours = ours.replace(a, b)
        self.assertEqual(ours, cut(read(L140)))

    def test_two_sessions_new_seeds_reversed_then_the_reader(self):
        t = read(L)
        self.assertIn('for SESSION in "j1 143 forward" "j2 144 reverse"; do', t)
        self.assertIn('bash "$RUNNER" "$SFX" "$SEED" "$ORDER"', t)
        self.assertIn("tools/t142_analysis.py lm_j1 lm_j2", t)
        self.assertLess(t.index('bash "$RUNNER"'), t.index("=== T142 FINISHED"))

    def test_it_parses_is_not_named_like_a_runner_and_names_no_engine(self):
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, L)]).returncode, 0)
        self.assertIsNone(re.match(r"t[0-9]", os.path.basename(L)))
        for word in ("vllm" + " serve", "bench_" + "client"):
            self.assertNotIn(word, read(L))


class TheWorkloads(unittest.TestCase):
    def test_both_are_cut_in_llama3_tokens_inside_the_window(self):
        for wl, lo, hi in (("hiloc4800T3S", 3300, 3400), ("hiloc4800T3L", 6700, 6800)):
            with open(os.path.join(REPO, "data", "workload", wl, "manifest.json")) as fh:
                m = json.load(fh)
            self.assertEqual(m["derived_from"], "hiloc4800L"); self.assertEqual(m["n_requests"], 4800)
            self.assertTrue(lo <= m["measured_mean_input_tokens"] <= hi, (wl, m["measured_mean_input_tokens"]))
            self.assertIn("llama-3-8b-hf", json.dumps(m))


class TheReader(unittest.TestCase):
    def d(self, d, half, hit=3328):
        return {"d": d, "lo": d - half, "hi": d + half, "g": 1000.0 * d / hit, "nh": 40, "nt": 40, "hit": hit}

    def per(self, anchor, deep, half=80):
        out = {}
        for lab, _ in T.LENGTHS:
            for b in T.BATCHES:
                out[(lab, b, "s8")] = self.d(anchor, half); out[(lab, b, "s32")] = self.d(deep, half)
        return out

    def test_the_registrations_arithmetic_and_its_cells(self):
        self.assertEqual({m: round(T.predicted_load_us(m)) for m in T.KV_BYTES}, {"Qwen2.5-7B": 72, "Llama-3-8B": 164, "Llama-2-7B": 655})
        self.assertEqual((T.QWEN_G, T.LLAMA2_G), (-258.0, 260.0))
        self.assertEqual([c[0] for c in T.cells("lm_j1")][:2], ["lm_j1s_s8b4", "lm_j1s_s8b8"]); self.assertEqual(len(T.cells("lm_j1")), 8)

    def test_qwens_constant_is_the_mean_of_t137s_four_long_cells(self):
        self.assertAlmostEqual(1000.0 * (-1645 - 1991 - 2540 - 2026) / 4 / 7936, T.QWEN_G, delta=1.0)
        self.assertAlmostEqual((238 + 282) / 2, T.LLAMA2_G, delta=0.5)

    def test_the_predicted_shape_confirms(self):
        f = T.session_findings(self.per(-600, -150))
        self.assertTrue(f["a"] and f["b"]); self.assertEqual(f["c"], 4); self.assertEqual(f["flips"], [])
        self.assertTrue(T.verdict([f, f])[0].startswith("CONFIRMS"))

    def test_a_flip_is_reported(self):
        f = T.session_findings(self.per(-600, +300))
        self.assertEqual(len(f["flips"]), 4)
        self.assertIn("FLIPS under deep waiting", "\n".join(T.verdict([f, f])[1]))

    def test_an_anchor_gap_outside_the_two_models_refutes_the_ordering(self):
        f = T.session_findings(self.per(-1200, -1100))                 # -360 us/token: faster than on Qwen
        self.assertFalse(f["b"]); self.assertTrue(T.verdict([f, f])[0].startswith("REFUTES"))
        g = T.session_findings(self.per(+1000, +1100))                 # +300 us/token: slower than on Llama-2
        self.assertTrue(T.verdict([g, g])[0].startswith("REFUTES"))

    def test_a_tie_at_the_anchor_or_one_session_is_inconclusive(self):
        f = T.session_findings(self.per(-40, +20))                      # the interval includes zero: (a) does not hold
        self.assertFalse(f["a"]); self.assertEqual(T.verdict([f, f])[0], "INCONCLUSIVE")
        ok = T.session_findings(self.per(-600, -150))
        self.assertEqual(T.verdict([ok, f])[0], "INCONCLUSIVE")
        self.assertEqual(T.verdict([])[0], "INCONCLUSIVE")

    def test_cpu_only_hits_never_enter_the_ssd_difference_and_a_thin_side_gives_none(self):
        r = {"dec": {"a": {"heads": True, "beyond": 3328, "hS": 5}, "b": {"heads": False, "beyond": 3328, "hS": 0},
                     "c": {"heads": True, "beyond": 0, "hS": 0}}, "feed": {"a": 1.0, "b": 2.0, "c": 3.0}}
        ssd, cpu = T.split(r)
        self.assertEqual(ssd, [(True, 1000.0, 3328)]); self.assertEqual(cpu, [(False, 2000.0, 3328)])
        self.assertIsNone(T.diff(ssd))


if __name__ == "__main__":
    unittest.main()
