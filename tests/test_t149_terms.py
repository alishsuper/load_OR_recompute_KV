"""T149 -- the CPU-load and GPU-hit terms at every state, both models (10-09). Pins:
  * the runner's machinery is T147's VERBATIM except the unit name; outside it: both phases, both terms, four states, the per-cell
    workload and share, the coin env joined per cell for the cpu term only;
  * the twin coin in the workload generator: a seeded share, the miss preface, the twin_hit field;
  * the reader: hit against miss twins in one arm, the saving per cached token, the per-state verdict;
  * the launcher waits on T92's marker, merges t149, runs eight sessions and reads each (phase, term) over both."""
import json
import os
import re
import subprocess
import sys
import tempfile
import types
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
import t149_analysis as X  # noqa: E402
import ctx_workloads as W  # noqa: E402

R, R147, L = "scripts/t149_terms.sh", "scripts/t147_gpu_hit.sh", "scripts/gated_t149_launch.sh"


def _read(p):
    with open(os.path.join(REPO, p)) as fh:
        return fh.read()


def _machinery(text):
    """The block from temps() to the end of lm_run: the engine, the client, the gates, the bank."""
    a = text.index("temps() {"); b = text.index("phase_$PHASE")
    return text[a:b]


class TheRunner(unittest.TestCase):
    def test_the_machinery_is_t147s_verbatim_except_the_unit_name(self):
        ours, theirs = _machinery(_read(R)), _machinery(_read(R147))
        self.assertEqual(ours.replace("rlkv-t149-", "rlkv-t147-"), theirs)
        self.assertEqual(ours.count("rlkv-t149-"), 1)

    def test_both_phases_both_terms_four_states_and_the_per_cell_workload_and_share(self):
        t = _read(R)
        self.assertIn('PHASE=${1:?llama|qwen}; TERM=${2:?gpu|cpu}; SUFFIX=${3:?suffix, e.g. z1}; SEED=${4:?coin seed, e.g. 181}; ORDER=${5:-forward}', t)
        for s in ("light_p15", "light_p8", "stoch_a", "stoch_a_w32"):
            self.assertIn(f"|{s}|", t)
        self.assertIn("_s0b4|4|light_p15|$PCF|400|$WA|0.5", t); self.assertIn("_s1b4|4|light_p8|$PCF|400|$WA|0.5", t)
        self.assertIn("_s8b4|4|stoch_a|$PCF|1000|$WB|0.1", t); self.assertIn("_s32b4|4|stoch_a_w32|$PCF|1000|$WB|0.1", t)
        self.assertIn('if [ "$TERM" = gpu ]; then ENV_ARMS="$TIMERS_ENV $MINRET_ENV"; PCF=--enable-prefix-caching; WA=$WLH50; WB=$WLH10', t)
        self.assertIn('else ENV_ARMS="$TIMERS_ENV $MEASURE_ENV_P $RULE_ENV $COIN_ENV"; PCF=--no-enable-prefix-caching; WA=$WLG; WB=$WLG; fi', t)
        self.assertIn('[ "$TERM" = cpu ] && E="$E RLKV_SCHED_COIN=$SHARE"', t, "the coin's share joins the env for cpu arms only")
        self.assertIn("WLG=hiloc4800LG; WLH50=hiloc4800LGh50; WLH10=hiloc4800LGh10", t); self.assertIn("WLG=hiloc4800QG; WLH50=hiloc4800QGh50; WLH10=hiloc4800QGh10", t)
        self.assertIn('lm_run "$1" 0 "$E"', t, "disk stays OFF in every arm")
        self.assertIn('tools/t149_analysis.py "$LMP" --phase "$PHASE" --term "$TERM"', t)
        self.assertIn('=== T149 COMPLETE $PHASE $TERM $SUFFIX seed=$SEED', t)

    def test_reverse_order_reverses_the_cells(self):
        self.assertIn('[ "$ORDER" = reverse ] && LIST=$(echo $LIST | tr \' \' \'\\n\' | tac | tr \'\\n\' \' \')', _read(R))

    def test_the_scripts_parse(self):
        for p in (R, L):
            self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, p)], capture_output=True).returncode, 0, p)


class TheLauncher(unittest.TestCase):
    def test_it_waits_on_t92_merges_t149_runs_eight_sessions_and_reads_each_pair(self):
        t = _read(L)
        self.assertIn('until grep -q "=== T92 FINISHED" logs/t92_launch.log', t)
        self.assertIn("BRANCH=t149\n", t); self.assertIn("tests.test_t149_terms", t)
        for s in ('"llama gpu z1 181 forward"', '"qwen cpu z1 181 forward"', '"llama gpu z2 182 reverse"', '"qwen cpu z2 182 reverse"'):
            self.assertIn(s, t)
        self.assertEqual(t.count(' z1 181 forward"'), 4); self.assertEqual(t.count(' z2 182 reverse"'), 4)
        self.assertIn('bash "$RUNNER" "$PHASE" "$TERM" "$SFX" "$SEED" "$ORDER"', t)
        self.assertIn('tools/t149_analysis.py lm_z1 lm_z2 --phase "$PHASE" --term "$TERM"', t)
        for w in ("hiloc4800LGh50", "hiloc4800LGh10", "hiloc4800QG", "hiloc4800QGh50", "hiloc4800QGh10"):
            self.assertIn(f"{w}", t)
        self.assertIn("logs/T149_HOLD", t); self.assertNotIn("logs/T148_HOLD", t)


class TheTwinCoin(unittest.TestCase):
    def test_the_coin_is_seeded_and_hits_the_share(self):
        f = W.hit_flags(500, 0.1, 149)
        self.assertEqual(f, W.hit_flags(500, 0.1, 149)); self.assertNotEqual(f, W.hit_flags(500, 0.1, 150))
        self.assertTrue(0.06 <= sum(f) / 500 <= 0.14, sum(f))
        self.assertEqual(W.hit_flags(10, 1.0, 0), [True] * 10)

    def test_a_miss_twin_carries_the_preface_and_the_rows_say_which_is_which(self):
        with tempfile.TemporaryDirectory() as d:
            base = os.path.join(d, "b"); os.makedirs(base)
            with open(os.path.join(base, "requests.jsonl"), "w") as fh:
                for i in range(12):
                    fh.write(json.dumps({"prompt": f"Document {i} text here.\nQuestion: q{i}\nAnswer:", "query": f"q{i}",
                                         "prefix_key": f"k{i}", "doc_ids": [i]}) + "\n")
            json.dump({"serving_model_tokenizer": "stub"}, open(os.path.join(base, "manifest.json"), "w"))
            stub = types.ModuleType("transformers")
            class Tok:
                def __call__(self, text, add_special_tokens=True):
                    return {"input_ids": [0] + text.split()}
            stub.AutoTokenizer = types.SimpleNamespace(from_pretrained=lambda *_a, **_k: Tok())
            saved = sys.modules.get("transformers"); sys.modules["transformers"] = stub
            try:
                m = W.gpu_twins("tw", pairs=6, out_root=d, base_root=d, tokenizer_path="stub", base="b", hit_share=0.5, seed=3)
            finally:
                if saved is not None:
                    sys.modules["transformers"] = saved
                else:
                    del sys.modules["transformers"]
            rows = [json.loads(l) for l in open(os.path.join(d, "tw", "requests.jsonl"))]
            tw = [r for r in rows if "gpu_twin_of" in r]
            self.assertEqual(len(rows), 12); self.assertEqual(len(tw), 6)
            self.assertEqual(sum(r["twin_hit"] for r in tw), m["n_hit_twins"]); self.assertEqual(m["n_miss_twins"], 6 - m["n_hit_twins"])
            for r in tw:
                self.assertEqual(r["prompt"].startswith(W.MISS_PREFACE), not r["twin_hit"])
                self.assertIn("Question: q", r["prompt"])
            self.assertEqual(m["derived_from"], "b"); self.assertEqual(m["twin_hit_share"], 0.5); self.assertEqual(m["twin_coin_seed"], 3)


class TheReader(unittest.TestCase):
    def test_hit_against_miss_twins_in_one_arm_gives_the_saving_per_cached_token(self):
        twins = {X.rid(2 * i + 1): (6750, i % 2 == 0) for i in range(40)}
        feed = {X.rid(2 * i + 1): (0.9 if i % 2 == 0 else 1.7) + 0.001 * (i % 5) for i in range(40)}
        hit, miss, shared = X.twin_sides(feed, twins)
        self.assertEqual((len(hit), len(miss), shared), (20, 20, 6750))
        g = X.saving_g(hit, miss, shared)
        self.assertAlmostEqual(g[0], 1000.0 * 800 / 6750, delta=2.0, msg="d ~800 ms over 6,750 tokens ~ 118.5 us per cached token")
        self.assertEqual((g[6], g[7]), (20, 20))
        self.assertIsNone(X.saving_g(hit[:5], miss, shared), "under MIN_SIDE a side")
        self.assertEqual(X.state_word(g), "open")
        self.assertEqual(X.state_word((232, 231, 233, 0, 0, 0, 1, 1)), "confirms"); self.assertEqual(X.state_word((50, 40, 60, 0, 0, 0, 1, 1)), "refutes")

    def test_a_cpu_cell_hands_the_coin_reader_the_runners_cell_tuple(self):
        """10-09 23:35: session z1's CPU-term reading crashed -- cpu_cell passed a bare arm name to t136_analysis.read_arm, which
        takes the cell (arm, length label, workload, load, B). On an empty root the cell reads 'not banked' instead of raising."""
        import tempfile
        with tempfile.TemporaryDirectory() as root:
            for state, _name in X.STATES:
                arm, r, bad, x = X.cpu_cell("lm_z1", "llama", state, root)
                self.assertEqual((arm, r, bad, x), (f"lm_z1lc_{state}", None, ["not banked"], None))
        src = open(os.path.join(REPO, "tools", "t149_analysis.py")).read()
        body = src[src.index("def cpu_cell("):src.index("def session_report(")]
        self.assertIn('A.read_arm((arm, "c", workload_for(phase, "cpu", state), state, 4), root)', body)

    def test_the_verdict_needs_two_valid_sessions_per_state(self):
        self.assertTrue(X.verdict(["confirms"], "gpu", "busy").startswith("PENDING"))
        self.assertTrue(X.verdict(["confirms", None], "gpu", "busy").startswith("PENDING"))
        self.assertTrue(X.verdict(["confirms", "confirms"], "gpu", "busy").startswith("CONFIRMS"))
        self.assertTrue(X.verdict(["refutes", "refutes"], "cpu", "idle").startswith("REFUTES"))
        self.assertEqual(X.verdict(["confirms", "open"], "cpu", "light"), "INCONCLUSIVE")

    def test_arm_names_and_workloads_follow_phase_term_and_state(self):
        self.assertEqual(X.arm_name("lm_z1", "llama", "gpu", "s8b4"), "lm_z1lg_s8b4")
        self.assertEqual(X.arm_name("lm_z2", "qwen", "cpu", "s0b4"), "lm_z2qc_s0b4")
        self.assertEqual(X.workload_for("llama", "gpu", "s1b4"), "hiloc4800LGh50"); self.assertEqual(X.workload_for("llama", "gpu", "s32b4"), "hiloc4800LGh10")
        self.assertEqual(X.workload_for("qwen", "cpu", "s8b4"), "hiloc4800QG"); self.assertEqual(X.workload_for("qwen", "gpu", "s0b4"), "hiloc4800QGh50")

    def test_the_manifests_on_the_tree_carry_the_twin_coin(self):
        for w, share in (("hiloc4800LGh50", 0.5), ("hiloc4800LGh10", 0.1), ("hiloc4800QG", 1.0), ("hiloc4800QGh50", 0.5), ("hiloc4800QGh10", 0.1)):
            p = os.path.join(REPO, "data", "workload", w, "manifest.json")
            self.assertTrue(os.path.exists(p), w)
            m = json.load(open(p))
            self.assertEqual(m["twin_hit_share"], share, w); self.assertEqual(m["pairs"], 500); self.assertEqual(m["n_requests"], 1000)
            self.assertEqual(m["n_hit_twins"] + m["n_miss_twins"], 500)


if __name__ == "__main__":
    unittest.main()
