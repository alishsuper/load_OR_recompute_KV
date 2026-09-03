"""tools/arm_verdict.py: an arm is VOID on its own logs -- ENOSPC, store failures, an unfilled tier, a rule that
never ran, a fetch arm that never read the device. Born 2026-09-03 from a night in which every existing check passed.
(scripts/arm_health.sh + tests/test_arm_health.py are the older disk-floor/stall guard; different tool.)"""
import os
import subprocess
import sys
import tempfile
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
import arm_verdict  # noqa: E402

MB = 1024 ** 2
FIXED_BANNER = "RLKV: CONGESTION-GATED FETCH ACTIVE (cap 268MB in-flight load bytes; over cap -> recompute)\n"
ADAPT_BANNER = "RLKV: ADAPTIVE FETCH GATE ACTIVE (cap = measured load rate x 0.50s wait budget over a 2.0s window, clipped to 67..2147MB; fallback 268MB until loads complete; hold last rate across empty windows: ON)\n"


def tier_line(**kv):
    base = dict(resident="51200/51200", pinned=10, stores=1000, store_failed=0, loads=500, evicted=0, evict_bytes=0,
                evict_short=0, unlink_failed=0, resident_peak=51200, sync_misses=10, sync_hits=500)
    base.update(kv)
    return "(EngineCore pid=1) RLKV-SSD tier=rlkv_fs " + " ".join(f"{k}={v}" for k, v in base.items()) + "\n"


def caps(*vals):
    return "".join("(EngineCore pid=1) RLKV-SSD tier=rlkv_fs resident=1/1 fetch_gate_cap_bytes=%d\n" % c for c in vals)


class Verdicts(unittest.TestCase):
    def test_healthy_fixed_gate_arm_passes(self):
        v, lines = arm_verdict.judge("gated_x", FIXED_BANNER + tier_line(fetch_gate_deferred=2031),
                                     results={"results": [{"ttft": 1.0}] * 10}, device={"bytes_read": 5 * 10**9, "bytes_written": 10**9})
        self.assertEqual(v, "PASS", lines)

    def test_enospc_and_store_failures_void_the_arm(self):
        text = FIXED_BANNER + "ERROR [thread_pool.py:169] Job 33 block I/O failed: [Errno 28] No space left on device: '/mnt/tier/x'\n" \
            + tier_line(resident="3509/51200", resident_peak=3509, store_failed=1766686, loads=74848, fetch_gate_deferred=5)
        v, lines = arm_verdict.judge("belady_rec_x", text)
        self.assertEqual(v, "VOID")
        joined = "\n".join(lines)
        for k in ("enospc: 1 out-of-space error line", "store_failed=1766686", "tier fill", "7%"):
            self.assertIn(k, joined, k)

    def test_unfilled_tier_alone_voids(self):
        v, lines = arm_verdict.judge("belady_rec_x", tier_line(resident="20000/51200", resident_peak=20000))
        self.assertEqual(v, "VOID"); self.assertIn("tier fill", "\n".join(lines))

    def test_adaptive_arm_with_new_counters_passes_under_5pct_fallbacks_and_fails_over(self):
        good = ADAPT_BANNER + caps(300 * MB, 400 * MB) + tier_line(
            fetch_gate_cap_updates=1000, fetch_gate_fallbacks=10, fetch_gate_rate_held=300,
            fetch_gate_cap_min=67108864, fetch_gate_cap_max=600 * MB, fetch_gate_cap_bytes=400 * MB)
        v, lines = arm_verdict.judge("gated_adaptive_x", good)
        self.assertEqual(v, "PASS", lines); self.assertIn("1.0%", "\n".join(lines))
        bad = good.replace("fetch_gate_fallbacks=10", "fetch_gate_fallbacks=600")
        v, lines = arm_verdict.judge("gated_adaptive_x", bad)
        self.assertEqual(v, "VOID"); self.assertIn("37.5%", "\n".join(lines))

    def test_old_adaptive_arm_is_judged_by_its_cap_samples(self):
        samples = [268435456] * 59 + [400 * MB] * 41     # 59% at exactly 256 MB = the rule was the constant
        text = ADAPT_BANNER + caps(*samples) + tier_line(
            fetch_gate_cap_updates=169856, fetch_gate_cap_min=67108864, fetch_gate_cap_max=1769996288, fetch_gate_cap_bytes=268435456)
        v, lines = arm_verdict.judge("adaptive_c3", text)
        self.assertEqual(v, "VOID"); self.assertIn("59%", "\n".join(lines))

    def test_adaptive_cap_that_never_moved_voids(self):
        text = ADAPT_BANNER + tier_line(fetch_gate_cap_updates=10, fetch_gate_fallbacks=0, fetch_gate_cap_min=256 * MB,
                                        fetch_gate_cap_max=256 * MB, fetch_gate_cap_bytes=256 * MB)
        v, lines = arm_verdict.judge("gated_adaptive_x", text)
        self.assertEqual(v, "VOID"); self.assertIn("cap moved", "\n".join(lines))

    def test_bypass_arm_must_not_load_and_fetch_arm_must_read_the_device(self):
        v, _ = arm_verdict.judge("bypass_x", tier_line(loads=0), device={"bytes_read": 0, "bytes_written": 10**9})
        self.assertEqual(v, "PASS")
        v, lines = arm_verdict.judge("bypass_x", tier_line(loads=5))
        self.assertEqual(v, "VOID"); self.assertIn("bypass arm: loads=5", "\n".join(lines))
        v, lines = arm_verdict.judge("belady_rec_x", tier_line(), device={"bytes_read": 0, "bytes_written": 10**9})
        self.assertEqual(v, "VOID"); self.assertIn("must read the device", "\n".join(lines))

    def test_lmcache_arm_zero_reads_is_a_note_not_a_fault(self):
        v, lines = arm_verdict.judge("lm3_disk", "LMCache INFO: Creating LMCacheEngine\n", device={"bytes_read": 0, "bytes_written": 1495 * 10**9}, lmcache=True)
        self.assertEqual(v, "PASS"); self.assertIn("finding, not a fault", "\n".join(lines))

    def test_cli_exit_codes(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "serve.log"); open(p, "w").write(FIXED_BANNER + tier_line(fetch_gate_deferred=3))
            tool = os.path.join(REPO, "tools", "arm_verdict.py")
            rc = subprocess.run([sys.executable, tool, "gated_x", "--serve", p], capture_output=True, text=True)
            self.assertEqual(rc.returncode, 0, rc.stdout); self.assertIn("ARM VERDICT gated_x: PASS", rc.stdout)
            open(p, "w").write(FIXED_BANNER + tier_line(store_failed=9, fetch_gate_deferred=3))
            rc = subprocess.run([sys.executable, tool, "gated_x", "--serve", p], capture_output=True, text=True)
            self.assertEqual(rc.returncode, 2); self.assertIn("VOID", rc.stdout)
            rc = subprocess.run([sys.executable, tool, "nope", "--serve", os.path.join(d, "missing.log")], capture_output=True, text=True)
            self.assertEqual(rc.returncode, 3)


class LMCacheGateVerdicts(unittest.TestCase):
    FIXED = "RLKV: LMCACHE CONGESTION GATE ACTIVE (cap 268 MB in-flight disk reads; over cap -> contains() reports MISS and the engine recomputes)\n"
    ADAPT = "RLKV: LMCACHE ADAPTIVE GATE ACTIVE (cap = measured disk-read rate x 0.50s wait budget over a 2.0s window, clipped to 67..2147MB; fallback 268MB until reads complete; hold last rate across empty windows: ON)\n"

    def _stats(self, **kv):
        base = dict(gate_deferred=120, gate_served=900, reads=1000, read_bytes=10**11, gate_mode="adaptive", gate_cap_bytes=300 * MB,
                    gate_cap_min=67108864, gate_cap_max=600 * MB, gate_cap_updates=5000, gate_fallbacks=20, gate_rate_held=800, gate_calls=6000)
        base.update(kv)
        return "RLKV-LMCACHE gate stats: " + " ".join(f"{k}={v}" for k, v in base.items()) + "\n"

    def test_adaptive_lmcache_arm_passes_and_fails_on_the_estimator(self):
        v, lines = arm_verdict.judge("lm4_disk_adaptive", self.ADAPT + self._stats(), lmcache=True)
        self.assertEqual(v, "PASS", lines)
        v, lines = arm_verdict.judge("lm4_disk_adaptive", self.ADAPT + self._stats(gate_fallbacks=3000), lmcache=True)
        self.assertEqual(v, "VOID"); self.assertIn("estimator", "\n".join(lines))
        v, lines = arm_verdict.judge("lm4_disk_adaptive", self.ADAPT + self._stats(gate_cap_min=300 * MB, gate_cap_max=300 * MB), lmcache=True)
        self.assertEqual(v, "VOID"); self.assertIn("cap moved", "\n".join(lines))

    def test_fixed_lmcache_gate_must_act_and_report(self):
        v, lines = arm_verdict.judge("lm4_disk_gated", self.FIXED + self._stats(gate_mode="fixed", gate_deferred=0), lmcache=True)
        self.assertEqual(v, "VOID"); self.assertIn("gate acted", "\n".join(lines))
        v, lines = arm_verdict.judge("lm4_disk_gated", self.FIXED, lmcache=True)
        self.assertEqual(v, "PASS"); self.assertIn("no 'RLKV-LMCACHE gate stats:' line", "\n".join(lines))   # fixed gate: a NOTE, the effect is in TTFT
        v, lines = arm_verdict.judge("lm4_disk_adaptive", self.ADAPT, lmcache=True)
        self.assertEqual(v, "VOID"); self.assertIn("cannot be verified", "\n".join(lines))                    # the rule: its cap must be visible
        v, _ = arm_verdict.judge("lm4_disk_gated", self.FIXED + self._stats(gate_mode="fixed"), lmcache=True)
        self.assertEqual(v, "PASS")

    def test_ungated_lmcache_arm_needs_no_gate_lines(self):
        v, _ = arm_verdict.judge("lm4_disk", "LMCache INFO: Creating LMCacheEngine\n", lmcache=True)
        self.assertEqual(v, "PASS")
