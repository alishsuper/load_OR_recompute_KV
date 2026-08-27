"""drift_ab: the pre-registered decision logic, and the runner's safety invariants."""
import json
import os
import subprocess
import sys
import tempfile
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
import drift_ab_report as r  # noqa: E402


def _arm(d, name, wait_s, lookups=600, loads=800, load_bytes=8e11, load_time=70.0):
    p = os.path.join(d, f"{name}.json")
    m = 'model_name="/x/llama"'
    kvo = {f'vllm:kv_offload_lookup_async_delay_seconds_sum{{{m}}}': wait_s * lookups,
           f'vllm:kv_offload_lookup_async_delay_seconds_count{{{m}}}': lookups,
           f'vllm:kv_offload_load_size_count{{{m}}}': loads,
           f'vllm:kv_offload_load_bytes_total{{{m}}}': load_bytes,
           f'vllm:kv_offload_load_time_total{{{m}}}': load_time}
    json.dump({"summary": {"n_ok": 1000, "duration_s": 2000, "ttft_mean": 7.0, "kv_offload": kvo},
               "results": []}, open(p, "w"))
    return p


class ReportTest(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()

    def test_stats_recover_wait_per_lookup(self):
        x = r.arm_stats(_arm(self.d, "a", 8.6))
        self.assertAlmostEqual(x["wait_per_lookup_s"], 8.6)
        self.assertEqual(x["lookups"], 600)

    def test_power_saver_raising_the_wait_names_cpu_power(self):
        a, b = r.arm_stats(_arm(self.d, "a", 8.6)), r.arm_stats(_arm(self.d, "b", 14.0))
        line, tag = r.verdict(a, b, None)
        self.assertEqual(tag, "NAMED")
        self.assertIn("CPU POWER NAMED", line)

    def test_trim_lowering_the_wait_names_drive_state(self):
        a, c = r.arm_stats(_arm(self.d, "a", 14.0)), r.arm_stats(_arm(self.d, "c", 8.6))
        line, tag = r.verdict(a, None, c)
        self.assertEqual(tag, "NAMED")
        self.assertIn("DRIVE STATE NAMED", line)

    def test_neither_moving_eliminates_both(self):
        a = r.arm_stats(_arm(self.d, "a", 9.0))
        b = r.arm_stats(_arm(self.d, "b", 9.5))
        c = r.arm_stats(_arm(self.d, "c", 8.7))
        line, tag = r.verdict(a, b, c)
        self.assertEqual(tag, "OPEN")
        self.assertEqual(line.count("ELIMINATED"), 2)

    def test_other_drive_lowering_the_wait_names_the_drive(self):
        a, d = r.arm_stats(_arm(self.d, "a", 14.0)), r.arm_stats(_arm(self.d, "d", 8.6))
        line, tag = r.verdict(a, None, None, d)
        self.assertEqual(tag, "NAMED")
        self.assertIn("DRIVE NAMED", line)

    def test_too_few_lookups_is_void_not_a_verdict(self):
        a = r.arm_stats(_arm(self.d, "a", 8.6, lookups=50))
        _, tag = r.verdict(a, None, None)
        self.assertEqual(tag, "VOID")


class RunnerInvariantsTest(unittest.TestCase):
    body = open(os.path.join(REPO, "scripts", "drift_ab.sh")).read()

    def test_profile_is_restored_on_any_exit(self):
        self.assertRegex(self.body, r"trap 'restore_profile")

    def test_b_is_verified_by_effect_not_by_command_success(self):
        """Trap #7: check that EPP reads 'power', not that the set command returned 0."""
        self.assertIn('[ "$(epp)" = "power" ]', self.body)

    def test_c_requires_fstrim_to_report(self):
        self.assertRegex(self.body, r'T=\$\(sudo -n /usr/sbin/fstrim -v /')

    def test_config_is_belady_rec_v4_verbatim_plus_limit(self):
        ref = open(os.path.join(REPO, "scripts", "belady_v4_pair.sh")).read()
        for k in ("SSD_BYTES=429496729600", "DRAM_BYTES=69793218560",
                  "KV_CACHE_BYTES=17179869184", "RLKV_SCHED_POLICY=priority",
                  "CONCURRENCY=8 MAX_NUM_SEQS=4 TENSOR_PARALLEL=2"):
            self.assertIn(k, ref)
            self.assertIn(k, self.body)
        self.assertIn("RLKV_LIMIT=1000", self.body)

    def test_each_arm_records_the_drive_throttle_clock_before_and_after(self):
        """HCTM T1/T2 total time is the drive's own record of throttling; the delta across
        an arm is the readout no banked arm carried."""
        self.assertIn("Thermal Management T1 Total Time", self.body)
        self.assertIn("thermal_before:", self.body)
        self.assertIn("thermal_after:", self.body)

    def test_d_runs_only_on_a_real_mount_and_is_verified_by_df(self):
        """D must not silently land on the OS drive: gated on mountpoint, checked with df."""
        self.assertIn("mountpoint -q /mnt/tier", self.body)
        self.assertIn("run_arm drift_d /mnt/tier/ssd_tier", self.body)
        self.assertIn('${TIER_DIR:+RLKV_SSD_DIR="$TIER_DIR"}', self.body)
        self.assertIn("df --output=source /mnt/tier/ssd_tier", self.body)

    def test_never_launches_while_an_engine_is_up(self):
        self.assertIn('while pgrep -f "${V}serve"', self.body)
        self.assertIn("Q -lt 30", self.body, "5-minute quiet window against stock_tier's race")

    def test_syntax(self):
        for s in ("scripts/drift_ab.sh", "tools/reap_engine.sh"):
            rc = subprocess.run(["bash", "-n", os.path.join(REPO, s)]).returncode
            self.assertEqual(rc, 0, s)

    def test_reaper_ends_the_client_before_the_engine(self):
        """08-26: a runner wrote COMPLETE for an arm that never banked because the engine
        died first and the client kept the partial 'alive'. Client goes first."""
        body = open(os.path.join(REPO, "tools", "reap_engine.sh")).read()
        self.assertLess(body.index('ient.py"'), body.index("serve\""))
        self.assertNotIn("pkill -f bench_client", body, "bare pattern would match the caller")


if __name__ == "__main__":
    unittest.main()
