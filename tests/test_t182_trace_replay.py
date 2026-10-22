"""T182 (10-20) -- the rule under the Mooncake conversation trace. The workload (T97's tool, Qwen2.5's tokenizer, the replay block); the client's trace arrivals;
the runner is T167's verbatim but the named lines (qwen only, the names, the trace workload, TIME_SCALE and its manifest check, the
open-loop client line, the cells, the reading); the reader's bars; the launcher waits for T181 and gates before two sessions; the
registration precedes every arm."""
import difflib
import json
import os
import random
import subprocess
import sys
import unittest
from types import SimpleNamespace

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)
sys.path.insert(0, os.path.join(REPO, "tools"))
sys.path.insert(0, os.path.join(REPO, "tests"))
import bench_client  # noqa: E402
import trace_workload as W  # noqa: E402
import t182_analysis as T  # noqa: E402
import registration_order as RO  # noqa: E402

R, R167, L = "scripts/t182_trace_replay.sh", "scripts/t167_rule_fixed.sh", "scripts/gated_t182_launch.sh"
NOTE = "docs/notes/t182_trace_replay_2026-10-20.md"
MAN = "data/workload/mcconv1500q/manifest.json"
ARMS = [f"results/prefetch_ceiling/lm_{s}q{k}_mc.json" for s in ("r9", "s9") for k in "nza"]


def _read(p):
    with open(os.path.join(REPO, p)) as fh:
        return fh.read()


def _body(text, usage):
    lines = text.split("\n")
    return lines[next(i for i, l in enumerate(lines) if l.startswith(usage)) + 1:]


class TheWorkload(unittest.TestCase):
    def test_the_built_manifest_passes_the_footprint_check_and_carries_the_replay(self):
        """T97's tool with Qwen2.5's tokenizer; the drive IS read: most session sources lie beyond the CPU tier (the T140 check)."""
        m = json.load(open(os.path.join(REPO, MAN)))
        self.assertEqual((m["n_requests"], m["window_start"], m["window_n"], m["max_tokens"], m["order"], m["output_tokens"]), (1500, 1000, 1500, 8000, "trace", 16))
        self.assertEqual(m["serving_model_tokenizer"], "Qwen/Qwen2.5-7B-Instruct"); self.assertEqual(m["over_window"], "drop")
        b = m["built"]
        self.assertLessEqual(b["max_input_tokens"], 8192 - 16); self.assertGreaterEqual(b["requests_with_session_reuse"], 300)
        self.assertEqual(b["cpu_tier_tokens_assumed"], 279620)                                   # 16 GB at 57,344 B per token
        self.assertLessEqual(b["sources_within_gpu_budget_share"] + b["sources_within_cpu_tier_share"], 0.5)   # >= half from the drive
        r = m["replay"]
        self.assertTrue(r["arrival_s_recorded"] and r["monotone_in_served_order"]); self.assertEqual(r["target_rate_per_s"], 1.0)
        self.assertEqual(r["time_scale"], 1.586); self.assertEqual(m["chunk_tokens"], 256)
        self.assertLessEqual(m["distinct_blocks_in_window"] * 512 * 57344 / 1e9, 380)             # fits the 400 GB disk tier
        self.assertEqual(W.verify("mcconv1500q")["sources_precede"], True)


class TheClientsTraceArrivals(unittest.TestCase):
    def test_trace_arrivals_are_the_requests_own_offsets_times_the_scale_and_poisson_is_unchanged(self):
        reqs = [{"arrival_s": 10.0}, {"arrival_s": 10.5}, {"arrival_s": 13.0}]
        self.assertEqual(bench_client.plan_arrivals(reqs, SimpleNamespace(arrivals="trace", time_scale=2.0, concurrency=0, burst=1, rate=1.0), random.Random(0)), [0.0, 1.0, 6.0])
        with self.assertRaises(SystemExit):
            bench_client.plan_arrivals(reqs, SimpleNamespace(arrivals="trace", time_scale=1.0, concurrency=4, burst=1, rate=1.0), random.Random(0))
        with self.assertRaises(SystemExit):
            bench_client.plan_arrivals([{"x": 1}], SimpleNamespace(arrivals="trace", time_scale=1.0, concurrency=0, burst=1, rate=1.0), random.Random(0))
        a = bench_client.plan_arrivals([{}] * 5, SimpleNamespace(arrivals="poisson", burst=1, rate=2.0, concurrency=0), random.Random(7))
        rng = random.Random(7); want = [0.0]
        for _ in range(4):
            want.append(want[-1] + rng.expovariate(2.0))
        self.assertEqual(a, want)                                                               # the default path is byte-for-byte the old one
        b = bench_client.plan_arrivals([{}] * 4, SimpleNamespace(burst=2, rate=2.0, concurrency=0), random.Random(1))
        self.assertEqual((b[0], b[1]), (0.0, 0.0)); self.assertEqual(b[2], b[3]); self.assertGreater(b[2], 0.0)
        p = bench_client.build_parser() if hasattr(bench_client, "build_parser") else None
        self.assertIn('p.add_argument("--arrivals", choices=("poisson", "trace")', _read("bench_client.py"))


class TheRunner(unittest.TestCase):
    def test_t167s_machinery_but_the_named_lines(self):
        ours = _body(_read(R), "#   usage: scripts/t182_trace_replay.sh")
        theirs = _body(_read(R167), "#   usage: scripts/t167_rule_fixed.sh")
        added = [l[2:] for l in difflib.ndiff(theirs, ours) if l.startswith("+ ")]
        named = ("PHASE=${1:?qwen}", 'case "$PHASE" in qwen)', "LOG=logs/t182_trace_", 'mkdir "$LOCK"', "LM_CPU_GB=16; LM_REQS=1500", "TIME_SCALE=1.586",
                 '[ "$(.venv/bin/python3 -c \'import json; print(json.load(open("data/workload/mcconv1500q/manifest.json"))', "phase_qwen()",
                 'say "T182 ', 'say "  disk=1 (LM_DISK_GB=400, one rank)', "    nohup systemd-run --user --scope --quiet --unit=rlkv-t182-",
                 '    --base http://localhost:$LM_PORT --model "$MODEL" --arrivals trace --time-scale $TIME_SCALE', 'LIST="${LMP}${P}n_mc|4|trace|N',
                 ".venv/bin/python3 tools/t182_analysis.py", 'echo "=== T182 COMPLETE')
        hit = [next((i for i, n in enumerate(named) if l.startswith(n)), None) for l in added]
        self.assertNotIn(None, hit, [l for l, h in zip(added, hit) if h is None]); self.assertEqual(sorted(set(hit)), list(range(len(named))), added)
        body = "\n".join(ours)
        self.assertNotIn("--concurrency $CONC_CAP --label", body)                 # open loop: the trace is the load
        self.assertNotIn("phase_llama", body); self.assertIn("--max-model-len 8192", body)
        for keep in ("FUSED COPY FIX NOT ACTIVE", "RLKV_FUSED_COPY_FIX=1", "LMCACHE_MIN_RETRIEVE_TOKENS=$K_TOKENS", "tools/arm_banked.sh"):
            self.assertIn(keep, body, keep)
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, R)]).returncode, 0)


class TheReader(unittest.TestCase):
    def test_the_arms_the_bars_and_the_registration(self):
        self.assertEqual([k for k, _ in T.KINDS], ["n", "z", "a"]); self.assertEqual((T.STATE, T.LETTER, T.NEED, T.BAND), ("mc", "q", 1350, 300.0))
        self.assertTrue(T.REGISTRATION.startswith("2026-10-20, before any arm ran"))
        self.assertEqual(T.arm("lm_zx", "z")["bad"], ["not banked"])                     # a prefix no run banks: the PENDING path, before and after T182
        self.assertEqual(T.T7.verdict([-400, -350], lambda d: d < -300, lambda d: d >= -300), "CONFIRMS")
        self.assertEqual(T.T7.verdict([100, 200], lambda d: d <= 300, lambda d: d > 300), "CONFIRMS")


class TheRegistrationAndTheLauncher(unittest.TestCase):
    def test_after_t181_the_gate_then_two_sessions_of_three_arms(self):
        t = _read(L)
        self.assertIn('until grep -qE "=== T180 (FINISHED|NOT RUN)" logs/t180_launch.log', t)   # 10-20 reorder
        self.assertLess(t.index("=== T180 (FINISHED|NOT RUN)"), t.index('tools/chain_gate.sh "$RUNNER"'))
        self.assertIn('for SESSION in "qwen r9 forward" "qwen s9 reverse"; do', t); self.assertIn('bash "$RUNNER" "$PHASE" "$SFX" "$ORDER"', t)
        self.assertIn("for W in mcconv1500q; do", t)
        for a in ARMS:
            self.assertIn(os.path.basename(a)[:-5], t)
        self.assertIn("tools/t182_analysis.py lm_r9 lm_s9", t)
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, L)]).returncode, 0)
        n = _read(NOTE)
        for s in ("T97", "the trace's offsets x 1.586", "(the rule - the better) <= +300 ms in both sessions", "(the rule - the worse) < -300 ms in both sessions",
                  "r9 (cells forward) and s9 (reverse)", "NOT a comparison with Mooncake", "about 1.3 TB in all"):
            self.assertIn(s, n, s)
        self.assertEqual(RO.banked_before(NOTE, ARMS), []); self.assertEqual(RO.banked_before(L, ARMS), [])


if __name__ == "__main__":
    unittest.main()
