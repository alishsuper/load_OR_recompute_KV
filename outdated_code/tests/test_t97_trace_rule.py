"""T97 (2026-10-03): the rule on a production-shaped trace -- its runner, its launcher, its workload.

Pinned, and why:
  * the runner is T118's Llama half on another workload: the machinery, the arm environments, the preflight, the cells and the
    per-family checks are T118's VERBATIM (names swapped); what differs is the workload, the fixed phase and the reader's band;
  * the workload is the Mooncake conversation trace's reuse structure with our text, in the SPREAD order: a conversation's
    earlier turn has left both the GPU's KV (65,536 tokens) and the CPU tier (~65,500 new tokens per rank) before it is
    reused, the hot system prompt is exempt, nothing was forced; its hits split around K=4096 and the first 300 requests carry
    both sides (where the effect gate first judges the K arm); nothing is truncated and the half of the trace that does not fit
    the 8k window is counted, not hidden;
  * the launcher waits on T140B's FINISHED marker (the sweep's second session, q11 cells only), merges nothing, runs two
    sessions, and from the hold on is T139's launcher.
"""
import json
import os
import re
import subprocess
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
R, L, R118, L139 = "scripts/t97_trace_rule.sh", "scripts/gated_t97_launch.sh", "scripts/t118_sched_rule.sh", "scripts/gated_t139_launch.sh"
MAN = os.path.join(REPO, "data", "workload", "mcconv1000s", "manifest.json")
REQ = os.path.join(REPO, "data", "workload", "mcconv1000s", "requests.jsonl")
GPU_KV_TOKENS = 65536                    # --kv-cache-memory-bytes 17179869184 at 0.25 MiB per token per GPU
CPU_TIER_TOKENS = 65536                  # LMCACHE_MAX_LOCAL_CPU_SIZE=16 GB per rank at 0.244 MiB per token per rank


def read(rel):
    with open(os.path.join(REPO, rel)) as fh:
        return fh.read()


def norm(t):
    return (t.replace("rlkv-t97-", "rlkv-t118-").replace("RLKV_T97_CELLS", "RLKV_T118_CELLS"))


class TheRunner(unittest.TestCase):
    def test_the_machinery_is_t118s_verbatim_except_the_unit_name(self):
        def mach(text):
            a = text.index('Q=0\nsay "waiting for 5 quiet minutes (no engine)"\n'); return text[a:text.index("\nphase_$PHASE\n#", a)]
        self.assertEqual(norm(mach(read(R))), mach(read(R118)))

    def test_the_environments_and_the_preflight_are_t118s_except_the_workload(self):
        def block(text):
            return text[text.index("PORT=8070\n"):text.index('say "treatment preflight PASSED"')]
        ours = block(read(R)).replace("data/workload/mcconv1000s/requests.jsonl; }", "data/workload/hiloc4800L/requests.jsonl; }")
        ours = "\n".join(l for l in ours.split("\n") if "mcconv1000s/requests.jsonl is missing" not in l)
        self.assertEqual(ours, block(read(R118)))

    def test_the_cells_and_the_checks_are_t118s(self):
        def tail(text):
            return text[text.index("\nphase_$PHASE\n#"):text.index('say "analysis (the registration')]
        self.assertEqual(norm(tail(read(R))), tail(read(R118)))

    def test_the_phase_is_llama_the_workload_is_the_trace_and_it_is_checked_first(self):
        t = read(R)
        self.assertIn("PHASE=llama; SUFFIX=${1:?", t)
        self.assertIn("WORKLOAD=$PWD/data/workload/mcconv1000s/requests.jsonl; }", t)
        self.assertLess(t.index("mcconv1000s/requests.jsonl is missing"), t.index('say "waiting for 5 quiet minutes'))
        self.assertIn("LM_REQS=1000", t)
        self.assertIn("=== T97 COMPLETE $SUFFIX", t)
        self.assertNotIn("t139", t.lower().replace("t139's launcher", ""))

    def test_the_reader_uses_the_gates_band(self):
        self.assertIn('tools/t118_analysis.py "$LMP" --phase "$PHASE" --p-floor 100 --p-ceil 1000', read(R))

    def test_the_registration_is_in_the_header(self):
        h = read(R)[:4400].lower()
        for w in ("pre-registered", "passes if", "fails if", "reported, not assumed", "100-1,000", "a changed registered bar", "system prompt", "no 8k-window model serves", "past the"):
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
    def test_it_waits_on_t140bs_finished_marker_and_merges_nothing(self):
        t = read(L)
        self.assertIn('until grep -q "=== T140B FINISHED" logs/t140b_launch.log', t)
        self.assertIn('grep -qE "=== T140B NOT RUN" logs/t140b_launch.log', t)
        self.assertIn("RUNNER=scripts/t97_trace_rule.sh", t)
        for word in ("git merge", "git reset", "BRANCH=", "commit -q -F"):
            self.assertNotIn(word, t, word)

    def test_from_the_hold_to_the_gate_it_is_t139s_launcher(self):
        cut = lambda x: x[x.index("HELD=0"):x.index('say "gate passed')]
        ours = cut(read(L))
        for a, b in (("T97_HOLD", "T139_HOLD"), ("before T97 starts", "before T139 starts"), ("T97 is NOT started", "T139 is NOT started"),
                     ("t97 the rule on the production-shaped trace (p1, p2)", "t139 the rule on the conversation workload (v1)"),
                     ("=== T97 NOT RUN", "=== T139 NOT RUN"), ("ARM_ALERT.handled_t97_", "ARM_ALERT.handled_t139_"), ("[t97]", "[t139]")):
            ours = ours.replace(a, b)
        self.assertEqual(ours, cut(read(L139)))

    def test_two_sessions_then_the_finished_marker(self):
        t = read(L)
        self.assertIn("for SFX in p1 p2; do", t); self.assertIn('bash "$RUNNER" "$SFX"', t)
        self.assertLess(t.index('bash "$RUNNER"'), t.index("=== T97 FINISHED"))
        self.assertIn("ARM_ALERT appeared before $SFX -- stopping", t)

    def test_it_parses_is_not_named_like_a_runner_and_names_no_engine(self):
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, L)]).returncode, 0)
        self.assertIsNone(re.match(r"t[0-9]", os.path.basename(L)))
        for word in ("vllm" + " serve", "bench_" + "client"):
            self.assertNotIn(word, read(L))


class TheLaterSessionsLauncher(unittest.TestCase):
    """10-04: sessions 3 and 4 (p3, p4) chained behind p1 + p2 -- the standing order against an idle GPU while T141 waits on
    the user's word. The same launcher with the marker, the suffixes and the names swapped; nothing else."""
    L2 = "scripts/gated_t97b_launch.sh"

    def test_it_waits_on_the_first_launchers_marker_and_runs_p3_p4(self):
        t = read(self.L2)
        self.assertIn('until grep -q "=== T97 FINISHED" logs/t97_launch.log', t)
        self.assertIn('grep -qE "=== T97 NOT RUN" logs/t97_launch.log', t)
        self.assertIn("for SFX in p3 p4; do", t); self.assertIn('bash "$RUNNER" "$SFX"', t)
        self.assertIn("=== T97 SESSIONS 3-4 FINISHED", t); self.assertIn("RUNNER=scripts/t97_trace_rule.sh", t)
        self.assertNotIn('=== T97 FINISHED (worst', t, "its own marker must not read as the first launcher's")
        for word in ("git merge", "git reset", "BRANCH=", "commit -q -F"):
            self.assertNotIn(word, t, word)

    def test_from_the_hold_to_the_gate_it_is_the_first_launcher(self):
        cut = lambda x: x[x.index("HELD=0"):x.index('say "gate passed')]
        ours = cut(read(self.L2))
        for a, b in (("T97B_HOLD", "T97_HOLD"), ("before T97 sessions 3-4 start", "before T97 starts"),
                     ("T97 sessions 3-4 are NOT started", "T97 is NOT started"),
                     ("t97 the rule on the production-shaped trace, sessions 3-4 (p3, p4)", "t97 the rule on the production-shaped trace (p1, p2)"),
                     ("=== T97 SESSIONS 3-4 NOT RUN", "=== T97 NOT RUN"), ("ARM_ALERT.handled_t97b_", "ARM_ALERT.handled_t97_"), ("[t97b]", "[t97]")):
            ours = ours.replace(a, b)
        self.assertEqual(ours, cut(read(L)))

    def test_it_parses_is_not_named_like_a_runner_and_names_no_engine(self):
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, self.L2)]).returncode, 0)
        self.assertIsNone(re.match(r"t[0-9]", os.path.basename(self.L2)))
        for word in ("vllm" + " serve", "bench_" + "client"):
            self.assertNotIn(word, read(self.L2))


class TheWorkload(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with open(MAN) as fh:
            cls.m = json.load(fh)

    def test_the_reused_turn_has_left_the_gpu_and_the_cpu_tier_by_construction(self):
        m, b = self.m, self.m["built"]
        self.assertEqual(m["order"], "spread"); self.assertEqual(m["spread_forced"], 0)
        self.assertGreaterEqual(b["tokens_between_request_and_source_min"], 2 * GPU_KV_TOKENS)
        self.assertGreaterEqual(b["new_tokens_between_request_and_source_min"], CPU_TIER_TOKENS)
        self.assertEqual(b["sources_within_gpu_budget_share"], 0.0)

    def test_what_one_arm_serves(self):
        m, b = self.m, self.m["built"]
        self.assertEqual(b["n"], 1000)
        self.assertLessEqual(b["max_input_tokens"], 7900)            # Llama-2's window is 8,192; 16 tokens of output
        self.assertEqual(b["requests_truncated"], 0); self.assertEqual(m["over_window"], "drop")
        self.assertGreater(m["requests_over_the_window_left_out"], 500, "half the trace does not fit an 8k window -- said, not hidden")
        self.assertGreater(b["requests_with_session_reuse"], 150)
        self.assertGreater(b["requests_with_hot_prefix_only_hit"], 700, "8 hits in 10 are the system prompt: GPU-resident in any engine")
        self.assertGreater(b["session_hits_below_4096"], 50); self.assertGreater(b["session_hits_at_or_above_4096"], 50)
        self.assertGreater(b["session_hit_tokens_p90"], 4096); self.assertLessEqual(b["session_hit_tokens_p10"], 1024)
        self.assertEqual(m["source_dataset"], "kvcache-ai/Mooncake FAST25-release/traces (Apache-2.0)")
        self.assertEqual(m["source_trace"], "conversation_trace.jsonl")
        self.assertEqual(m["serving_model_tokenizer"].rstrip("/").split("/")[-1], "llama-2-7b-hf")
        self.assertEqual(m["scale"], 1.0); self.assertEqual(m["block_tokens"], 512)

    def test_k_splits_the_session_hits_in_the_first_300(self):
        f = self.m["first_300"]
        self.assertGreaterEqual(f["session_hits_below_4096"], 5); self.assertGreaterEqual(f["session_hits_at_or_above_4096"], 5)

    @unittest.skipUnless(os.path.exists(REQ), "the requests file is gitignored; present only where it was built")
    def test_the_built_file_verifies(self):
        import sys
        sys.path.insert(0, os.path.join(REPO, "tools"))
        import trace_workload as T
        v = T.verify("mcconv1000s")
        self.assertTrue(v["sources_precede"]); self.assertEqual(v["n"], self.m["n_requests"])
        self.assertEqual(v["requests_with_a_source"], self.m["built"]["requests_with_a_hit"])


if __name__ == "__main__":
    unittest.main()
