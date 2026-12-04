"""tools/analysis/arm_verdict.py: an arm is VOID on its own logs -- ENOSPC, store failures, an unfilled tier, a rule that
never ran, a fetch arm that never read the device. Born 2026-09-03 from a night in which every existing check passed.
(scripts/arm_health.sh + tests/test_arm_health.py are the older disk-floor/stall guard; different tool.)"""
import os
import subprocess
import sys
import tempfile
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
import _paths  # noqa: E402,F401 -- every tools/* subfolder on sys.path (12-04)
import arm_verdict  # noqa: E402

HITLINES = "".join("(EngineCore pid=1) LMCache INFO: Reqid: cmpl-%d, Total tokens 6770, Inference Engine computed tokens: 0, LMCache hit tokens: 6000, need to load: 6000\n" % i for i in range(5))   # 09-04: an LMCache arm must have served hits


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
        v, lines = arm_verdict.judge("lm3_disk", HITLINES + "LMCache INFO: Creating LMCacheEngine\n", device={"bytes_read": 0, "bytes_written": 1495 * 10**9}, lmcache=True)
        self.assertEqual(v, "PASS"); self.assertIn("finding, not a fault", "\n".join(lines))

    def test_cli_exit_codes(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "serve.log"); open(p, "w").write(FIXED_BANNER + tier_line(fetch_gate_deferred=3))
            tool = os.path.join(REPO, "tools", "analysis", "arm_verdict.py")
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
        v, lines = arm_verdict.judge("lm4_disk_adaptive", HITLINES + self.ADAPT + self._stats(), lmcache=True)
        self.assertEqual(v, "PASS", lines)
        v, lines = arm_verdict.judge("lm4_disk_adaptive", HITLINES + self.ADAPT + self._stats(gate_fallbacks=3000), lmcache=True)
        self.assertEqual(v, "VOID"); self.assertIn("estimator", "\n".join(lines))
        v, lines = arm_verdict.judge("lm4_disk_adaptive", HITLINES + self.ADAPT + self._stats(gate_cap_min=300 * MB, gate_cap_max=300 * MB), lmcache=True)
        self.assertEqual(v, "VOID"); self.assertIn("cap moved", "\n".join(lines))

    def test_fixed_lmcache_gate_must_act_and_report(self):
        v, lines = arm_verdict.judge("lm4_disk_gated", HITLINES + self.FIXED + self._stats(gate_mode="fixed", gate_deferred=0), lmcache=True)
        self.assertEqual(v, "VOID"); self.assertIn("gate acted", "\n".join(lines))
        v, lines = arm_verdict.judge("lm4_disk_gated", HITLINES + self.FIXED, lmcache=True)
        self.assertEqual(v, "PASS"); self.assertIn("no 'RLKV-LMCACHE gate stats:' line", "\n".join(lines))   # fixed gate: a NOTE, the effect is in TTFT
        v, lines = arm_verdict.judge("lm4_disk_adaptive", HITLINES + self.ADAPT, lmcache=True)
        self.assertEqual(v, "VOID"); self.assertIn("cannot be verified", "\n".join(lines))                    # the rule: its cap must be visible
        v, _ = arm_verdict.judge("lm4_disk_gated", HITLINES + self.FIXED + self._stats(gate_mode="fixed"), lmcache=True)
        self.assertEqual(v, "PASS")

    def test_ungated_lmcache_arm_needs_no_gate_lines(self):
        v, _ = arm_verdict.judge("lm4_disk", HITLINES + "LMCache INFO: Creating LMCacheEngine\n", lmcache=True)
        self.assertEqual(v, "PASS")


WAIT_BANNER = ("RLKV: WAIT-VS-RECOMPUTE GATE ACTIVE (zero-constant: defer iff (in-flight load bytes + this request's bytes) / "
               "measured load rate > this request's prompt tokens x measured prefill s/token; cold start = fetch; 16 tokens/block)\n")


class WaitRuleVerdicts(unittest.TestCase):
    """T30 (09-04): the zero-constant rule may never defer (idle tier); it must have DECIDED from measurements."""
    def test_wait_arm_that_never_defers_passes_when_it_measured(self):
        text = FIXED_BANNER + WAIT_BANNER + tier_line(fetch_gate_deferred=0, wait_decisions=4800, wait_cold_fetch=3, wait_defer=0, wait_fetch=4800,
                                                       wait_prefill_us_per_token=310, wait_svc_mbps=1450, wait_last_wait_ms=40, wait_last_recompute_ms=600)
        v, lines = arm_verdict.judge("wait_w4q", text, results={"results": [{"ttft": 1.0}] * 10}, device={"bytes_read": 5 * 10**9, "bytes_written": 10**9})
        self.assertEqual(v, "PASS", lines)
        self.assertIn("deferrals MAY be 0", "\n".join(lines))

    def test_wait_arm_without_a_prefill_estimate_is_void(self):
        text = FIXED_BANNER + WAIT_BANNER + tier_line(wait_decisions=4800, wait_cold_fetch=4800, wait_fetch=4800, wait_svc_mbps=1450)
        v, lines = arm_verdict.judge("wait_w4q", text, results={"results": [{"ttft": 1.0}] * 10}, device={"bytes_read": 5 * 10**9, "bytes_written": 10**9})
        self.assertEqual(v, "VOID")
        j = "\n".join(lines); self.assertIn("measured prefill: MISSING", j); self.assertIn("cold-start fetches: 4800 of 4800", j)

    def test_wait_arm_that_never_decided_is_void(self):
        text = FIXED_BANNER + WAIT_BANNER + tier_line()
        v, lines = arm_verdict.judge("wait_w4q", text, results={"results": [{"ttft": 1.0}] * 10}, device={"bytes_read": 5 * 10**9, "bytes_written": 10**9})
        self.assertEqual(v, "VOID"); self.assertIn("wait_decisions=0", "\n".join(lines))

    def test_fixed_gate_rule_does_not_apply_to_a_wait_arm(self):
        # the fixed banner prints in wait mode too (RLKV_FETCH_GATE_BYTES > 0); 'fixed gate acted' must not void a never-deferring wait arm
        text = FIXED_BANNER + WAIT_BANNER + tier_line(fetch_gate_deferred=0, wait_decisions=100, wait_cold_fetch=1, wait_fetch=100,
                                                       wait_prefill_us_per_token=300, wait_svc_mbps=900)
        v, lines = arm_verdict.judge("wait_w4l", text, results={"results": [{"ttft": 1.0}] * 10}, device={"bytes_read": 5 * 10**9, "bytes_written": 10**9})
        self.assertEqual(v, "PASS", lines); self.assertNotIn("fixed gate acted", "\n".join(lines))



LM_REQ = "(EngineCore pid=1) LMCache INFO: Reqid: cmpl-%d, Total tokens 6770, Inference Engine computed tokens: 0, LMCache hit tokens: %d, need to load: %d\n"


def lm_log(hits, seed_warning=False, n=20):
    body = "".join(LM_REQ % (i, h, h) for i, h in enumerate(hits))
    if seed_warning:
        body = "(Worker_TP0 pid=2) LMCache WARNING: Using builtin hash without PYTHONHASHSEED set. For production environments you MUST set PYTHONHASHSEED\n" + body
    body += "RLKV: LMCACHE CONGESTION GATE ACTIVE (cap 268 MB)\n" + "RLKV-LMCACHE gate stats: gate_deferred=12 gate_served=300 reads=300 read_bytes=1000 gate_mode=fixed final=1\n"
    return body


class LMCacheHitInvariant(unittest.TestCase):
    """09-04: an LMCache arm that served no hit tokens is VOID (the PYTHONHASHSEED finding)."""
    def test_hitless_lmcache_arm_is_void(self):
        v, lines = arm_verdict.judge("lm_l5_disk", lm_log([0] * 20), lmcache=True, results={"results": [{"ttft": 1.0}] * 10})
        self.assertEqual(v, "VOID"); self.assertIn("0 of 20 requests hit", "\n".join(lines))

    def test_seed_warning_is_void_even_with_hits(self):
        v, lines = arm_verdict.judge("lm_l6_disk", lm_log([0, 6000, 6000], seed_warning=True), lmcache=True, results={"results": [{"ttft": 1.0}] * 10})
        self.assertEqual(v, "VOID"); self.assertIn("PYTHONHASHSEED", "\n".join(lines))

    def test_lmcache_arm_with_hits_passes_the_invariant(self):
        v, lines = arm_verdict.judge("lm_l6_disk_gated", lm_log([0] * 5 + [6000] * 15), lmcache=True, results={"results": [{"ttft": 1.0}] * 10})
        self.assertNotIn("lmcache hits: 0", "\n".join(lines)); self.assertIn("15 of 20 requests hit", "\n".join(lines))


class LMCacheStatsAggregation(unittest.TestCase):
    """09-05: every process prints its own gate-stats line; the scheduler's final line is all zeros -- take the max per counter."""
    def test_max_across_lines_not_the_last_line(self):
        text = (HITLINES + FIXED_BANNER.replace("CONGESTION-GATED FETCH", "LMCACHE CONGESTION GATE")
                + "(Worker_TP0 pid=2) RLKV-LMCACHE gate stats: gate_deferred=19 gate_served=4000 reads=4004 read_bytes=99 gate_mode=fixed gate_calls=4480\n"
                + "(EngineCore pid=1) RLKV-LMCACHE gate stats: gate_deferred=0 gate_served=0 reads=0 read_bytes=0 gate_mode=fixed gate_calls=0 final=1\n")
        v, lines = arm_verdict.judge("lm_l7_disk_gated", text, lmcache=True, results={"results": [{"ttft": 1.0}] * 10})
        self.assertNotIn("gate_deferred=0", "\n".join(lines)); self.assertIn("gate_deferred=19", "\n".join(lines))

    def test_lmcache_arm_with_device_reads_is_not_called_page_cache_served(self):
        # 09-06 audit (risk 9): the 'every disk hit served from the page cache' note was printed for every LMCache arm, reads or not;
        # T44 l7's disk arms read 1.3-1.4 TB from the device. The note must follow the bytes.
        v, lines = arm_verdict.judge("lm_l7_disk", HITLINES + "LMCache INFO: Creating LMCacheEngine\n", device={"bytes_read": 1387 * 10**9, "bytes_written": 1495 * 10**9}, lmcache=True)
        dev = [l for l in lines if "device:" in l]
        self.assertEqual(len(dev), 1, lines)
        self.assertIn("1387.0 GB", dev[0]); self.assertIn("device-served", dev[0]); self.assertNotIn("every disk hit served from the page cache", dev[0])
        v, lines = arm_verdict.judge("lm3_disk", HITLINES + "LMCache INFO: Creating LMCacheEngine\n", device={"bytes_read": 0, "bytes_written": 1495 * 10**9}, lmcache=True)
        dev = [l for l in lines if "device:" in l]
        self.assertIn("no disk traffic", dev[0]); self.assertIn("check hit tokens", dev[0])



class InertGateCap(unittest.TestCase):
    """An LMCache arm may need the HOOK without wanting a rule (T62, 2026-09-09).

    sitecustomize.py installs the LMCache hook only when RLKV_LMCACHE_GATE_BYTES is set. T62 prices store admission
    ALONE -- a wait or fetch rule acting in either arm would answer a different question -- so it sets a cap of 1 TB
    on a 916 GB tier: unreachable by construction, present only so the hook loads. gate_deferred=0 is then the
    DESIGNED outcome, and the generic "the gate must have acted" check voided a perfectly good 42-minute arm
    (lm_a2_plain, 689/1000 hits, 11,041 hook calls, zero errors) along with every arm T62 could ever produce.

    This mirrors the T46 branch above, which already accepts that the wait rule may legitimately decline nothing and
    judges it on having DECIDED. An inert-capped arm is judged on whether the hook RAN.
    """

    FIXED = ("RLKV: LMCACHE CONGESTION GATE ACTIVE (cap 268 MB in-flight disk reads; over cap -> contains() "
             "reports MISS and the engine recomputes)\n")
    INERT = 1_000_000_000_000

    def _stats(self, **kv):
        base = dict(gate_deferred=0, gate_served=0, reads=0, read_bytes=0, gate_mode="fixed",
                    gate_cap_bytes=self.INERT, gate_cap_min=self.INERT, gate_cap_max=self.INERT,
                    gate_cap_updates=0, gate_fallbacks=0, gate_rate_held=0, gate_calls=11041)
        base.update(kv)
        return "RLKV-LMCACHE gate stats: " + " ".join(f"{k}={v}" for k, v in base.items()) + "\n"

    def test_inert_cap_with_the_hook_running_passes(self):
        v, lines = arm_verdict.judge("lm_a2_plain", HITLINES + self.FIXED + self._stats(), lmcache=True)
        self.assertEqual(v, "PASS", "\n".join(lines))
        self.assertIn("hook ran under an inert cap", "\n".join(lines))

    def test_inert_cap_with_no_hook_calls_still_voids(self):
        """The failure this arm CAN have: the hook never installed, which is how T62's first launch died at 22:07."""
        v, lines = arm_verdict.judge("lm_a2_plain", HITLINES + self.FIXED + self._stats(gate_calls=0), lmcache=True)
        self.assertEqual(v, "VOID", "\n".join(lines))
        self.assertIn("the hook never installed", "\n".join(lines))

    def test_a_cap_that_can_bind_must_still_defer(self):
        """The exemption is for caps that CANNOT bind. A real 300 MB gate that deferred nothing is still void."""
        v, lines = arm_verdict.judge("lm4_disk_gated", HITLINES + self.FIXED + self._stats(gate_cap_bytes=300 * MB),
                                     lmcache=True)
        self.assertEqual(v, "VOID", "\n".join(lines))
        self.assertIn("gate acted: gate_deferred=0", "\n".join(lines))

    def test_the_threshold_sits_above_the_tier(self):
        """A cap only counts as inert if it exceeds the drive; 916 GB of tier must not be waved through."""
        self.assertGreater(arm_verdict.INERT_GATE_CAP_BYTES, 916 * 1000 ** 3)
        v, _ = arm_verdict.judge("lm4_disk_gated", HITLINES + self.FIXED + self._stats(gate_cap_bytes=900 * 1000 ** 3),
                                 lmcache=True)
        self.assertEqual(v, "VOID")


class MeasureModeArms(unittest.TestCase):
    """T117 (09-24): the live smoke's sixth pass banked VOID on "gate_deferred=0 (must be > 0)" -- in measure mode the worker's
    gate declines nothing by design, the scheduler decides. Such an arm is judged on the RLKV-SCHED counters instead."""
    MEASURE = ("RLKV: LMCACHE CONGESTION GATE ACTIVE (cap 268 MB)\n"
               "RLKV: LMCACHE MEASURE MODE ACTIVE (T117: every measurement wrap of the wait rule is installed -- and NOTHING is declined here)\n"
               "(Worker_TP0 pid=2) RLKV-LMCACHE gate stats: gate_deferred=0 gate_served=3000 reads=3224 read_bytes=99 gate_mode=measure gate_calls=3200 wait_fin_samples=180\n")

    def sched(self, **kv):
        base = dict(sched_rule_on=1, sched_decisions=556, sched_recompute=539, sched_cut_cpu=8, sched_load_all=9, sched_tie=51,
                    sched_r_s_mbps=2164, sched_r_c_mbps=0, sched_p_us=267)
        base.update(kv)
        return "(EngineCore pid=1) RLKV-SCHED " + " ".join(f"{k}={v}" for k, v in base.items()) + "\n"

    def test_a_deciding_measure_arm_passes_without_worker_declines(self):
        v, lines = arm_verdict.judge("lm_zslz_s8b4", HITLINES + self.MEASURE + self.sched(), None, None, lmcache=True)
        self.assertEqual(v, "PASS", "\n".join(lines))
        self.assertTrue(any("scheduler-side rule decided: sched_decisions=556" in l for l in lines), lines)
        self.assertFalse(any("gate acted: gate_deferred=0 (must be > 0)" in l for l in lines), lines)

    def test_a_measure_arm_whose_rule_never_decided_is_void(self):
        v, lines = arm_verdict.judge("x", HITLINES + self.MEASURE + self.sched(sched_decisions=0), None, None, lmcache=True)
        self.assertEqual(v, "VOID"); self.assertTrue(any("sched_decisions=0" in l for l in lines), lines)

    def test_a_cpu_only_measure_arm_with_no_disk_tier_passes_without_disk_timers(self):
        """10-09 03:12 (T148 x1): both arms read VOID at their bank step on r_s=0 r_c=0 and wait_fin_samples=0 -- the disk timer and
        the finished-load samples read DISK loads, and the box had no disk tier ('local_disk': None): every hit came from the CPU
        tier by design (106 of 106 at one in flight). Keyed on the property; a disk tier present keeps the checks."""
        no_disk = "(EngineCore pid=1) LMCacheEngineConfig(..., 'local_disk': None, 'max_local_disk_size': 0, ...)\n"
        measure0 = self.MEASURE.replace("wait_fin_samples=180", "wait_fin_samples=0")
        v, lines = arm_verdict.judge("lm_x1lc_s1b4", HITLINES + no_disk + measure0 + self.sched(sched_r_s_mbps=0, sched_r_c_mbps=0, term_load_cpu_only=106),
                                     None, None, lmcache=True)
        self.assertEqual(v, "PASS", "\n".join(lines)); self.assertTrue(any("no disk tier ('local_disk': None)" in l for l in lines), lines)
        with_disk = no_disk.replace("'local_disk': None", "'local_disk': '/mnt/tier/lmcache_disk/'")
        v, lines = arm_verdict.judge("x", HITLINES + with_disk + measure0 + self.sched(sched_r_s_mbps=0, sched_r_c_mbps=0), None, None, lmcache=True)
        self.assertEqual(v, "VOID"); self.assertTrue(any("cold-fetch escape" in l for l in lines), lines)

    def test_a_measure_arm_without_a_measured_rate_is_void(self):
        v, lines = arm_verdict.judge("x", HITLINES + self.MEASURE + self.sched(sched_r_s_mbps=0, sched_r_c_mbps=0), None, None, lmcache=True)
        self.assertEqual(v, "VOID"); self.assertTrue(any("cold-fetch escape" in l for l in lines), lines)

