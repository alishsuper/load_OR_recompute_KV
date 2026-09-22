"""T123 (2026-09-22): the GPU-load pilot -- four of the five terms against offered load, CPU tier only, no new serving code.

Pinned here:
  * the runner's arm machinery is T108's VERBATIM except the two knobs it exists to turn (`--max-num-seqs $MNS`,
    `--concurrency $CONC`), its unit name, and the one added /metrics scrape before teardown -- nothing else may drift;
  * the arms carry NO env of ours and no disk: LMCache's CPU tier as shipped is the only level below the GPU;
  * the analysis prints the registration before any number, parses Prometheus histograms (bucket quantiles are upper bounds),
    and judges the three predictions -- saying NOT MEASURABLE where a level served no loads, which on Llama-2 at 16 GB is the
    expected state and was said before the run.
"""
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
import t123_analysis as ta  # noqa: E402

R = "scripts/t123_gpu_load_pilot.sh"


def _read(rel):
    with open(os.path.join(REPO, rel)) as fh:
        return fh.read()


class TheRunner(unittest.TestCase):
    def test_the_machinery_is_t108s_verbatim_except_the_two_knobs_and_the_metrics_scrape(self):
        def mach(text, end):
            a = text.index('Q=0\nsay "waiting for 5 quiet minutes (no engine)"\n'); return text[a:text.index(end, a)]
        ours = mach(_read(R), "\nphase_$PHASE\nfor CONC in $CONCS; do")
        theirs = mach(_read("scripts/t108_length_threshold.sh"), "\nphase_llama\nlm_run ${LMP}l_cpuonly")
        scrape = [l for l in ours.splitlines() if "/metrics" in l]
        self.assertEqual(len(scrape), 1, "exactly one added line scrapes /metrics")
        self.assertIn('"logs/metrics_${ARM}.prom"', scrape[0])
        ours = "\n".join(l for l in ours.splitlines() if "/metrics" not in l) + "\n"
        ours = ours.replace("--max-num-seqs $MNS ", "--max-num-seqs 4 ").replace("--concurrency $CONC ", "--concurrency 8 ").replace("rlkv-t123-", "rlkv-t108-")
        self.assertEqual(ours.rstrip("\n"), theirs.rstrip("\n"))

    def test_the_scrape_happens_before_the_engine_is_torn_down(self):
        t = _read(R)
        self.assertLess(t.index('curl -s --max-time 30 "http://localhost:$LM_PORT/metrics"'), t.index("kill -TERM $SRV"))

    def test_the_arms_carry_no_env_of_ours_and_no_disk(self):
        t = _read(R)
        body = t[t.index("phase_$PHASE"):]
        self.assertIn('lm_run ${LMP}_c${CONC} 0 "$CTRL_ENV"', body, "disk flag 0: the CPU tier is the only level below the GPU")
        self.assertIn('CTRL_ENV=""', t)
        self.assertNotIn("RLKV_LMCACHE_", body)
        self.assertNotIn("LMCACHE_MIN_RETRIEVE_TOKENS", body)

    def test_the_two_knobs_are_arguments_and_are_validated(self):
        t = _read(R)
        self.assertIn("PHASE=${1:?llama|qwen}; MNS=${2:?max-num-seqs}", t)
        self.assertIn('case "$PHASE" in llama|qwen) ;; *)', t)
        self.assertIn('[[ "$MNS" =~ ^[0-9]+$ ]]', t)
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, R)]).returncode, 0)
        r = subprocess.run(["bash", os.path.join(REPO, R), "mistral", "4"], capture_output=True, text=True, cwd=REPO)
        self.assertNotEqual(r.returncode, 0); self.assertIn("llama or qwen", r.stdout + r.stderr)

    def test_the_default_suffix_names_model_and_batch_so_sessions_never_collide(self):
        self.assertIn('SUFFIX=${3:-p1${PHASE:0:1}m$MNS}', _read(R))

    def test_it_names_no_engine_or_client_in_full(self):
        t = _read(R)
        for word in ("vllm" + " serve", "bench_" + "client"):
            self.assertNotIn(word, t, "a pattern kill would match this file")

    def test_the_registration_is_in_the_header(self):
        t = _read(R)
        for s in ("PRE-REGISTERED", "(a) mean TTFT rises more than linearly", "(b) the CPU-memory load time", "(c) it stays under its recompute"):
            self.assertIn(s, t)


PROM = """# HELP vllm:request_queue_time_seconds Histogram
vllm:request_queue_time_seconds_bucket{le="0.1",model_name="m"} 10.0
vllm:request_queue_time_seconds_bucket{le="1.0",model_name="m"} 90.0
vllm:request_queue_time_seconds_bucket{le="10.0",model_name="m"} 100.0
vllm:request_queue_time_seconds_bucket{le="+Inf",model_name="m"} 100.0
vllm:request_queue_time_seconds_sum{model_name="m"} 60.0
vllm:request_queue_time_seconds_count{model_name="m"} 100.0
vllm:request_prefill_time_seconds_bucket{le="+Inf",model_name="m"} 0.0
vllm:request_prefill_time_seconds_count{model_name="m"} 0.0
vllm:request_prefill_time_seconds_sum{model_name="m"} 0.0
"""


class TheAnalysis(unittest.TestCase):
    def test_prometheus_histograms_give_a_mean_and_bucket_quantiles(self):
        h = ta.parse_prom_histograms(PROM)
        self.assertIn("queue", h); self.assertNotIn("prefill", h, "a histogram with count 0 is not a measurement")
        q = h["queue"]
        self.assertAlmostEqual(q["sum"] / q["count"], 0.6)
        self.assertAlmostEqual(ta.hist_quantile(q, 0.5), 0.1 + (40 / 80) * 0.9)     # the median falls inside (0.1, 1.0]
        self.assertAlmostEqual(ta.hist_quantile(q, 0.95), 1.0 + (5 / 10) * 9.0)
        self.assertAlmostEqual(ta.hist_quantile(q, 1.0), 10.0, msg="at +Inf the last finite edge is the bound")

    def _rows(self, means, loads_by_conc):
        rows = []
        for c in (1, 4, 8, 16):
            s = {"ttft_mean": means[c] / 1000, "ttft_p50": means[c] / 1000, "ttft_p95": means[c] / 1000, "ttft_p99": means[c] / 1000, "n_ok": 1000}
            loads = {3328: {"bytes": 1e8, "ms": loads_by_conc.get(c, [])}} if c in loads_by_conc else {}
            rows.append({"arm": f"x_c{c}", "conc": c, "summary": s, "loads": loads, "hists": None})
        return rows

    def test_the_three_predictions_are_judged_and_say_not_measurable_without_loads(self):
        rows = self._rows({1: 3000, 4: 3200, 8: 3600, 16: 5000}, {})            # convex: slope 4->8 = 100/unit, 8->16 = 175/unit
        v = dict((l, (ver, det)) for l, ver, det in ta.predictions(rows, "llama"))
        self.assertEqual(v["a"][0], "MET")
        self.assertEqual(v["b"][0], "NOT MEASURABLE"); self.assertIn("Llama-2", v["b"][1])
        self.assertEqual(v["c"][0], "NOT MEASURABLE")

    def test_qwen_loads_judge_b_and_c(self):
        loads = {1: [20.0] * 30, 16: [50.0] * 30}                                # 2.5x: (b) met; 50 ms vs 799 ms recompute: (c) met
        rows = self._rows({1: 3000, 4: 3100, 8: 3200, 16: 3300}, loads)          # linear: (a) not met
        v = dict((l, (ver, det)) for l, ver, det in ta.predictions(rows, "qwen"))
        self.assertEqual((v["a"][0], v["b"][0], v["c"][0]), ("NOT MET", "MET", "MET"))
        loads[16] = [900.0] * 30                                                 # a load slower than recompute at one level
        v = dict((l, (ver, det)) for l, ver, det in ta.predictions(self._rows({1: 3000, 4: 3100, 8: 3200, 16: 3300}, loads), "qwen"))
        self.assertEqual(v["c"][0], "NOT MET")

    def test_the_anchor_is_judged_at_max_num_seqs_4_only(self):
        rows = self._rows({1: 1, 4: 1, 8: 1, 16: 1}, {})
        self.assertIn("n/a", ta.anchor_check(rows, "llama", 8))
        rows[2]["summary"]["ttft_mean"] = json.load(open(os.path.join(REPO, "results", "prefetch_ceiling", ta.ANCHOR["llama"] + ".json")))["summary"]["ttft_mean"] + 0.1
        self.assertIn("VALID", ta.anchor_check(rows, "llama", 4)); self.assertNotIn("INVALID", ta.anchor_check(rows, "llama", 4))
        rows[2]["summary"]["ttft_mean"] += 0.5
        self.assertIn("INVALID", ta.anchor_check(rows, "llama", 4))

    def test_the_registration_prints_before_any_number(self):
        import io, contextlib
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            ta.main(["lm_nothing_here", "--phase", "llama", "--mns", "4"])
        out = buf.getvalue()
        self.assertLess(out.index("REGISTERED PREDICTIONS"), out.index("conc  n_ok"))
        self.assertIn("not banked", out); self.assertIn("levels banked: 0 of 4", out)

    def test_the_analysis_names_no_engine_or_client_in_full(self):
        t = _read("tools/t123_analysis.py")
        for word in ("vllm" + " serve", "bench_" + "client"):
            self.assertNotIn(word, t)


if __name__ == "__main__":
    unittest.main()


class TheLauncher(unittest.TestCase):
    L = "scripts/gated_t123_launch.sh"

    def test_it_parses_and_is_not_named_like_a_runner(self):
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, self.L)]).returncode, 0)
        self.assertIsNone(re.match(r"t[0-9]", os.path.basename(self.L)))

    def test_order_marker_quiet_holds_clean_tree_loose_files_gate_then_four_sessions_4s_first(self):
        t = _read(self.L); t = t[t.index('say "armed;'):]                     # the code, not the header that names the same files
        idx = [t.index(x) for x in ("=== T110 (COMPLETE|FAILED|NOT RUN)", 'pgrep -f "${V}serve"', "logs/T123_HOLD", "logs/ARM_ALERT", "logs/DRIVE_HOLD",
                                    "DIRT=$(", "LOOSE=$(", 'tools/chain_gate.sh "$RUNNER"', 'for S in "llama 4" "qwen 4" "llama 8" "qwen 8"')]
        self.assertEqual(idx, sorted(idx))
        self.assertIn('RUNNER=scripts/t123_gpu_load_pilot.sh', _read(self.L))

    def test_it_names_no_engine_or_client_in_full(self):
        t = _read(self.L)
        for word in ("vllm" + " serve", "bench_" + "client"):
            self.assertNotIn(word, t)
