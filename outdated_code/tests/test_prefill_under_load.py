"""T113 (2026-09-22): the recompute term as a function of load, and the per-process CPU term.

Two pieces, both answering the professors' third question ("does the recompute time consider GPU load?") without touching the
serving path, because both halves were already being recorded:

  * `tools/prefill_under_load.py` divides vLLM's own prefill histogram by the tokens the engine's own per-request line says had to
    be prefilled. What is pinned here is the arithmetic that could quietly be wrong: which tokens count as prefilled when the GPU
    prefix cache and LMCache overlap, and that the tool refuses rather than guesses when an input is missing.
  * `rlkv_lmcache_gate._proc_cpu()` attaches this process's CPU seconds and RSS to the stats line, so the host-CPU term is
    attributed by ROLE (EngineCore vs Worker_TPn) with no sampler. It must never raise into a serving process.
"""
import os
import subprocess
import sys
import tempfile
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
sys.path.insert(0, os.path.join(REPO, "lmcache_hook"))
import prefill_under_load as pul  # noqa: E402

PROM = """vllm:request_prefill_time_seconds_bucket{le="1.0",model_name="m"} 0.0
vllm:request_prefill_time_seconds_bucket{le="2.0",model_name="m"} 800.0
vllm:request_prefill_time_seconds_bucket{le="+Inf",model_name="m"} 1000.0
vllm:request_prefill_time_seconds_sum{model_name="m"} 2000.0
vllm:request_prefill_time_seconds_count{model_name="m"} 1000.0
"""
LINE = ("(EngineCore pid=1) LMCache INFO: Reqid: x, Total tokens {t}, Inference Engine computed tokens: {c}, "
        "LMCache hit tokens: {h}, need to load: {n}\n")
DECLINED = ("(EngineCore pid=1) LMCache INFO: Reqid: x, Total tokens {t}, Inference Engine computed tokens: {c}, "
            "LMCache hit tokens: {h}, but need to load: 0 < min_retrieve 4096, skip retrieve\n")
OLD = ("(EngineCore pid=1) LMCache INFO: Reqid: x, Total tokens {t}, Inference Engine computed tokens: {c}, "
       "LMCache hit tokens: {h}\n")


class WhichTokensCountAsPrefilled(unittest.TestCase):
    """total - max(computed, hit). The trap: LMCache only supplies what the GPU did not already have, so adding the two
    double-counts, and using `hit` alone ignores the GPU's own prefix match entirely."""

    def parse(self, rows):
        with tempfile.TemporaryDirectory() as tmp:
            os.makedirs(os.path.join(tmp, "logs"))
            p = os.path.join(tmp, "logs", "serve_lmcache_x.log")
            with open(p, "w") as fh:
                for row in rows:
                    if len(row) == 3:            # a LOADED hit: the engine loads what it matched beyond the GPU's prefix
                        t, c, h = row; fh.write(LINE.format(t=t, c=c, h=h, n=max(h - c, 0)))
                    else:
                        t, c, h, kind = row
                        fh.write((DECLINED if kind == "declined" else OLD).format(t=t, c=c, h=h))
            old = pul.REPO
            try:
                pul.REPO = tmp
                return pul.prefilled_tokens("x")
            finally:
                pul.REPO = old

    def test_the_gpu_and_lmcache_hits_overlap_and_are_not_added(self):
        pre, hit, n, why = self.parse([(6771, 3376, 3328)])          # LMCache found less than the GPU already had
        self.assertIsNone(why)
        self.assertEqual(pre, 6771 - 3376, "the GPU's own match is what counts when it is the larger")
        self.assertEqual(n, 1)

    def test_lmcache_supplying_more_than_the_gpu_is_what_counts_then(self):
        pre, _, _, _ = self.parse([(6771, 1000, 3328)])
        self.assertEqual(pre, 6771 - 3328)

    def test_a_declined_hit_is_prefilled_not_subtracted(self):
        """09-23, T115's Llama read: LMCache MATCHED 3,328 tokens and DECLINED them (K=4096), so the GPU prefilled them; the old
        formula subtracted the match and p read ~1 us/token. The loaded count on the line is what the GPU did not do."""
        pre, hit, n, why = self.parse([(6772, 0, 3328, "declined")])
        self.assertEqual(pre, 6772, "declined = prefilled")
        self.assertEqual(hit, 3328, "the match is still reported as the hit")
        pre, _, _, _ = self.parse([(6772, 0, 3328)])                 # the same hit, loaded
        self.assertEqual(pre, 6772 - 3328)

    def test_an_older_line_without_the_loaded_count_still_parses_by_the_overlap_rule(self):
        pre, _, n, _ = self.parse([(6771, 1000, 3328, "old")])
        self.assertEqual((pre, n), (6771 - 3328, 1))

    def test_the_mean_is_per_request_never_the_sum(self):
        pre, _, n, _ = self.parse([(6771, 0, 3328), (6771, 0, 3328), (6771, 0, 3328)])
        self.assertEqual((pre, n), (6771 - 3328, 3), "three identical requests: the mean, not three times it")

    def test_a_full_hit_still_leaves_at_least_one_token(self):
        pre, _, _, _ = self.parse([(6771, 6771, 6771)])
        self.assertEqual(pre, 1, "never zero: the tool divides by this")

    def test_it_refuses_rather_than_guesses_when_the_log_is_absent(self):
        with tempfile.TemporaryDirectory() as tmp:
            old = pul.REPO
            try:
                pul.REPO = tmp
                pre, hit, n, why = pul.prefilled_tokens("nothing")
            finally:
                pul.REPO = old
        self.assertIsNone(pre); self.assertIn("no serve log", why)


class TheRow(unittest.TestCase):
    def build(self, tmp, arm, with_prom=True, with_log=True):
        os.makedirs(os.path.join(tmp, "logs"), exist_ok=True)
        os.makedirs(os.path.join(tmp, "results", "prefetch_ceiling"), exist_ok=True)
        if with_prom:
            with open(os.path.join(tmp, "logs", f"metrics_{arm}.prom"), "w") as fh:
                fh.write(PROM)
        if with_log:
            with open(os.path.join(tmp, "logs", f"serve_lmcache_{arm}.log"), "w") as fh:
                for _ in range(10):
                    fh.write(LINE.format(t=6771, c=0, h=771, n=771))   # 6,000 tokens prefilled each

    def run_row(self, tmp, arm, c_us=300.0):
        old = pul.REPO
        try:
            pul.REPO = tmp
            return pul.row(arm, c_us)
        finally:
            pul.REPO = old

    def test_p_experienced_is_prefill_time_over_tokens_prefilled(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.build(tmp, "a")
            r = self.run_row(tmp, "a")
        self.assertEqual(r["prefilled_tokens"], 6000)
        self.assertAlmostEqual(r["prefill_mean_s"], 2.0)               # 2000 s over 1000 requests
        self.assertAlmostEqual(r["p_exp_us"], 1e6 * 2.0 / 6000, places=3)
        self.assertAlmostEqual(r["over_constant"], (1e6 * 2.0 / 6000) / 300.0, places=4)

    def test_no_metrics_snapshot_is_said_plainly_not_silently_skipped(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.build(tmp, "b", with_prom=False)
            r = self.run_row(tmp, "b")
        self.assertNotIn("p_exp_us", r)
        self.assertIn("no /metrics snapshot", r["note"])

    def test_metrics_without_the_engines_own_line_reports_why(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.build(tmp, "c", with_log=False)
            r = self.run_row(tmp, "c")
        self.assertNotIn("p_exp_us", r)
        self.assertIn("no serve log", r["note"])

    def test_the_cli_runs_and_names_what_it_measured(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.build(tmp, "lm_x_c1")
            env = {**os.environ, "PYTHONPATH": os.path.join(REPO, "tools")}
            code = (f"import sys; sys.path.insert(0, {os.path.join(REPO, 'tools')!r});"
                    f"import prefill_under_load as p; p.REPO = {tmp!r}; sys.exit(p.main(['lm_x_c1']))")
            r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=120, env=env)
        self.assertEqual(r.returncode, 0, r.stderr[-800:])
        self.assertIn("p_exp", r.stdout)
        self.assertIn("EXPERIENCED", r.stdout, "the header must say what the number is, not just print it")


class TheProcessCpuTerm(unittest.TestCase):
    def test_it_reports_cpu_seconds_and_rss_for_this_process(self):
        import rlkv_lmcache_gate as G
        d = G._proc_cpu()
        self.assertIn("proc_cpu_s", d); self.assertIn("proc_rss_mb", d)
        self.assertGreaterEqual(d["proc_cpu_s"], 0.0)
        self.assertGreater(d["proc_rss_mb"], 0)

    def test_it_reaches_the_stats_line_so_every_arm_carries_it(self):
        import rlkv_lmcache_gate as G
        self.assertIn("proc_cpu_s=", G.stats_line())

    def test_it_never_raises_into_a_serving_process(self):
        """Patch the builtin the reader uses: a container without /proc, or a kernel that renames a field, must cost the
        fields and nothing else."""
        import builtins
        import rlkv_lmcache_gate as G
        real = builtins.open

        def boom(path, *a, **k):
            if str(path).startswith("/proc/self"):
                raise OSError("procfs gone")
            return real(path, *a, **k)
        try:
            builtins.open = boom
            self.assertEqual(G._proc_cpu(), {}, "a missing procfs entry leaves the fields out, it does not raise")
            self.assertIn("RLKV-LMCACHE gate stats:", G.stats_line())
        finally:
            builtins.open = real


if __name__ == "__main__":
    unittest.main()
