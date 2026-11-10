"""T139 (2026-10-03): the rule on the multi-turn conversation workload -- its runner, its launcher, its workload.

Pinned, and why:
  * the runner is T118's Llama half on another workload: the machinery, the arm environments, the preflight, the cells and the
    per-family checks are T118's VERBATIM (names swapped); what differs is the workload, the fixed phase and the reader's band;
  * the workload is past BOTH budgets by construction: more tokens pass between a conversation's turns than the GPU's KV holds
    (65,536), and more NEW tokens than the CPU tier holds per rank (~65,500), so the previous turn is on the SSD -- the regime
    every other result lives in. And the fixed threshold K=4096 splits its hits (both sides populated in the first 300
    requests, where the effect gate first judges the K arm);
  * the launcher waits on T137's FINISHED marker, merges nothing, and from the hold on is T137's launcher.
"""
import json
import os
import re
import subprocess
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
R, L, R118, L137 = "scripts/t139_conv_rule.sh", "scripts/gated_t139_launch.sh", "scripts/t118_sched_rule.sh", "scripts/gated_t137_launch.sh"
MAN = os.path.join(REPO, "data", "workload", "sgchat1200", "manifest.json")
REQ = os.path.join(REPO, "data", "workload", "sgchat1200", "requests.jsonl")
GPU_KV_TOKENS = 65536                    # --kv-cache-memory-bytes 17179869184 at 0.25 MiB per token per GPU
CPU_TIER_TOKENS = 65536                  # LMCACHE_MAX_LOCAL_CPU_SIZE=16 GB per rank at 0.244 MiB per token per rank


def read(rel):
    with open(os.path.join(REPO, rel)) as fh:
        return fh.read()


def norm(t):
    return (t.replace("rlkv-t139-", "rlkv-t118-").replace("RLKV_T139_CELLS", "RLKV_T118_CELLS"))


class TheRunner(unittest.TestCase):
    def test_the_machinery_is_t118s_verbatim_except_the_unit_name(self):
        def mach(text):
            a = text.index('Q=0\nsay "waiting for 5 quiet minutes (no engine)"\n'); return text[a:text.index("\nphase_$PHASE\n#", a)]
        self.assertEqual(norm(mach(read(R))), mach(read(R118)))

    def test_the_environments_and_the_preflight_are_t118s_except_the_workload(self):
        def block(text):
            return text[text.index("PORT=8070\n"):text.index('say "treatment preflight PASSED"')]
        ours = block(read(R)).replace("data/workload/sgchat1200/requests.jsonl; }", "data/workload/hiloc4800L/requests.jsonl; }")
        ours = "\n".join(l for l in ours.split("\n") if "sgchat1200/requests.jsonl is missing" not in l)
        self.assertEqual(ours, block(read(R118)))

    def test_the_cells_and_the_checks_are_t118s(self):
        def tail(text):
            return text[text.index("\nphase_$PHASE\n#"):text.index('say "analysis (the registration')]
        self.assertEqual(norm(tail(read(R))), tail(read(R118)))

    def test_the_phase_is_llama_the_workload_is_the_conversations_and_it_is_checked_first(self):
        t = read(R)
        self.assertIn("PHASE=llama; SUFFIX=${1:?", t)
        self.assertIn("WORKLOAD=$PWD/data/workload/sgchat1200/requests.jsonl; }", t)
        self.assertLess(t.index("sgchat1200/requests.jsonl is missing"), t.index('say "waiting for 5 quiet minutes'))
        self.assertIn("LM_REQS=1000", t)

    def test_the_reader_uses_the_gates_band(self):
        self.assertIn('tools/t118_analysis.py "$LMP" --phase "$PHASE" --p-floor 100', read(R))

    def test_the_registration_is_in_the_header(self):
        h = read(R)[:3500].lower()
        for w in ("pre-registered", "passes if", "fails if", "reported, not assumed", "100-700"):
            self.assertIn(w, h, w)

    def test_the_client_line_actually_runs(self):
        t = read(R)
        start = t.rindex("\n", 0, t.index("RLKV_SSD_DIR=$LM_DISK_DIR RLKV_SCHED_FILE")) + 1
        end = t.index("\n", t.index('--out "$PWD/results', start))
        block = t[start:end].replace('.venv/bin/python3 "${B}ient.py"', "true")
        script = ("set -u\nLM_DISK_DIR=/tmp; PWD=/tmp; SCHED=x; ARM=a; MNS=4; TP=1; CONC_CAP=64; B=x; WORKLOAD=w; LM_PORT=1; MODEL=m; LM_REQS=1\n"
                  "EXTRA='RLKV_SCHED_RULE=1 RLKV_LMCACHE_GATE_MODE=measure'\n" + block + "\n")
        r = subprocess.run(["bash", "-c", script], capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr[-400:])

    def test_it_parses_and_names_no_engine_or_client_in_full(self):
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, R)]).returncode, 0)
        for word in ("vllm" + " serve", "bench_" + "client"):
            self.assertNotIn(word, read(R))


class TheLauncher(unittest.TestCase):
    def test_it_waits_on_t137s_finished_marker_and_merges_nothing(self):
        t = read(L)
        self.assertIn('until grep -q "=== T137 FINISHED" logs/t137_launch.log', t)
        self.assertIn('grep -qE "=== T137 NOT RUN" logs/t137_launch.log', t)
        self.assertIn("RUNNER=scripts/t139_conv_rule.sh", t)
        for word in ("git merge", "git reset", "BRANCH=", "commit -q -F"):
            self.assertNotIn(word, t, word)

    def test_from_the_hold_to_the_gate_it_is_t137s_launcher(self):
        cut = lambda x: x[x.index("HELD=0"):x.index('say "gate passed')]
        ours = cut(read(L))
        for a, b in (("T139_HOLD", "T137_HOLD"), ("before T139 starts", "before T137 starts"), ("T139 is NOT started", "T137 is NOT started"),
                     ("t139 the rule on the conversation workload (v1)", "t137 qwen coin sweep (d1 seed 136, d2 seed 137)"),
                     ("=== T139 NOT RUN", "=== T137 NOT RUN"), ("ARM_ALERT.handled_t139_", "ARM_ALERT.handled_t137_"), ("[t139]", "[t137]")):
            ours = ours.replace(a, b)
        self.assertEqual(ours, cut(read(L137)))

    def test_one_session_then_the_finished_marker(self):
        t = read(L)
        self.assertIn("for SFX in v1; do", t); self.assertIn('bash "$RUNNER" "$SFX"', t)
        self.assertLess(t.index('bash "$RUNNER"'), t.index("=== T139 FINISHED"))

    def test_it_parses_is_not_named_like_a_runner_and_names_no_engine(self):
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, L)]).returncode, 0)
        self.assertIsNone(re.match(r"t[0-9]", os.path.basename(L)))
        for word in ("vllm" + " serve", "bench_" + "client"):
            self.assertNotIn(word, read(L))


class TheSecondSessionsLauncher(unittest.TestCase):
    """10-03 13:30: session 2 (suffix v2) chained behind session 1 -- the standing order against an idle GPU while the next
    task waits on a decision. The same launcher with the marker, the suffix and the names swapped; nothing else."""
    L2 = "scripts/gated_t139b_launch.sh"

    def test_it_waits_on_session_ones_marker_and_runs_v2(self):
        t = read(self.L2)
        self.assertIn('until grep -q "=== T139 FINISHED" logs/t139_launch.log', t)
        self.assertIn("for SFX in v2; do", t); self.assertIn('bash "$RUNNER" "$SFX"', t)
        self.assertIn("=== T139 SESSION 2 FINISHED", t); self.assertIn("RUNNER=scripts/t139_conv_rule.sh", t)
        for word in ("git merge", "git reset", "BRANCH="):
            self.assertNotIn(word, t, word)

    def test_from_the_hold_to_the_gate_it_is_session_ones_launcher(self):
        cut = lambda x: x[x.index("HELD=0"):x.index('say "gate passed')]
        ours = cut(read(self.L2))
        for a, b in (("T139B_HOLD", "T139_HOLD"), ("before T139 session 2 starts", "before T139 starts"),
                     ("T139 session 2 is NOT started", "T139 is NOT started"),
                     ("t139 the rule on the conversation workload, session 2 (v2)", "t139 the rule on the conversation workload (v1)"),
                     ("=== T139 SESSION 2 NOT RUN", "=== T139 NOT RUN"), ("ARM_ALERT.handled_t139b_", "ARM_ALERT.handled_t139_"), ("[t139b]", "[t139]")):
            ours = ours.replace(a, b)
        self.assertEqual(ours, cut(read(L)))

    def test_it_parses_is_not_named_like_a_runner_and_names_no_engine(self):
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, self.L2)]).returncode, 0)
        self.assertIsNone(re.match(r"t[0-9]", os.path.basename(self.L2)))
        for word in ("vllm" + " serve", "bench_" + "client"):
            self.assertNotIn(word, read(self.L2))


class TheThirdSessionsLauncher(unittest.TestCase):
    """10-03 16:55 (the user's go): session 3 (v3) behind session 2, the same way."""
    L3 = "scripts/gated_t139c_launch.sh"

    def test_it_waits_on_session_twos_marker_and_runs_v3(self):
        t = read(self.L3)
        self.assertIn('until grep -q "=== T139 SESSION 2 FINISHED" logs/t139b_launch.log', t)
        self.assertIn("for SFX in v3; do", t); self.assertIn("=== T139 SESSION 3 FINISHED", t)
        self.assertIn("RUNNER=scripts/t139_conv_rule.sh", t)

    def test_from_the_hold_to_the_gate_it_is_session_twos_launcher(self):
        cut = lambda x: x[x.index("HELD=0"):x.index('say "gate passed')]
        ours = cut(read(self.L3))
        for a, b in (("T139C_HOLD", "T139B_HOLD"), ("session 3", "session 2"), ("SESSION 3", "SESSION 2"),
                     ("handled_t139c_", "handled_t139b_"), ("[t139c]", "[t139b]"), ("(v3)", "(v2)")):
            ours = ours.replace(a, b)
        self.assertEqual(ours, cut(read("scripts/gated_t139b_launch.sh")))

    def test_it_parses_is_not_named_like_a_runner_and_names_no_engine(self):
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, self.L3)]).returncode, 0)
        self.assertIsNone(re.match(r"t[0-9]", os.path.basename(self.L3)))
        for word in ("vllm" + " serve", "bench_" + "client"):
            self.assertNotIn(word, read(self.L3))


class TheWorkload(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with open(MAN) as fh:
            cls.m = json.load(fh)

    def test_the_previous_turn_has_left_the_gpu_and_the_cpu_tier_by_construction(self):
        m = self.m
        self.assertEqual(m["active_conversations"], 150)
        self.assertGreater(m["tokens_between_turns_min"], 2 * GPU_KV_TOKENS)
        self.assertGreater(m["new_tokens_between_turns_min"], CPU_TIER_TOKENS)

    def test_what_one_arm_serves(self):
        f = self.m["first_1000"]
        self.assertEqual(f["n"], 1000)
        self.assertLessEqual(f["max_input_tokens"], 8000)             # Llama-2's window is 8,192; 16 tokens of output
        self.assertGreater(f["hit_share"], 0.6)
        self.assertGreater(f["hits_below_4096"], 100); self.assertGreater(f["hits_at_or_above_4096"], 100)
        self.assertGreater(f["hit_tokens_p90"], 4096); self.assertLess(f["hit_tokens_p10"], 1024)
        self.assertEqual(self.m["source_dataset"], "RyokoAI/ShareGPT52K (cc0-1.0)")
        self.assertEqual(self.m["serving_model_tokenizer"], "models/llama-2-7b-hf")

    @unittest.skipUnless(os.path.exists(REQ), "the requests file is gitignored; present only where it was built")
    def test_the_built_file_verifies_and_k_splits_the_first_300(self):
        import sys
        sys.path.insert(0, os.path.join(REPO, "tools"))
        import conv_workload as C
        v = C.verify("sgchat1200")
        self.assertTrue(v["prefix_extends"]); self.assertTrue(v["turns_in_order"]); self.assertEqual(v["reuse_distances"], [150])
        self.assertEqual(v["n"], self.m["n_requests"])


if __name__ == "__main__":
    unittest.main()
