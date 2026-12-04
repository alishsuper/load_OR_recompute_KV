"""tools/guards/effect_gate.py (2026-09-06): verify-by-effect at minute five. Each failure class of the week has a case."""
import os
import sys
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _here_or_outdated(*parts):          # 11-01: the work before T108 moved under outdated_code/, same paths below it
    p = os.path.join(REPO, *parts)
    return p if os.path.exists(p) else os.path.join(REPO, "outdated_code", *parts)
sys.path.insert(0, os.path.join(REPO, "tools"))
import _paths  # noqa: E402,F401 -- every tools/* subfolder on sys.path (12-04)
import effect_gate  # noqa: E402

CFG_L = "INFO [api_utils.py:273] non-default args: {'model': '/home/x/models/llama-2-7b-hf'}\n"
CFG_Q = "INFO [api_utils.py:273] non-default args: {'model': 'Qwen/Qwen2.5-7B-Instruct'}\n"
WAIT_B = "RLKV: WAIT-VS-RECOMPUTE GATE ACTIVE (zero-constant)\nRLKV: CONGESTION-GATED FETCH ACTIVE (cap 268MB)\n"


def tier(**kv):
    base = dict(resident="20000/51200", stores=1000, store_failed=0, loads=500, evicted=0)
    base.update(kv)
    return "(EngineCore pid=1) RLKV-SSD tier=rlkv_fs " + " ".join(f"{k}={v}" for k, v in base.items()) + "\n"


class VllmArms(unittest.TestCase):
    def test_wait_arm_deciding_passes_and_never_fetch_on_llama_fails_at_1500(self):
        good = CFG_L + WAIT_B + tier(wait_decisions=800, wait_defer=400, wait_fetch=400, wait_prefill_us_per_token=300, wait_svc_mbps=900)
        self.assertEqual(effect_gate.judge("wait_x", good, 1500)[0], "PASS")
        never = CFG_L + WAIT_B + tier(wait_decisions=800, wait_defer=790, wait_fetch=10, wait_prefill_us_per_token=300, wait_svc_mbps=900)
        v, lines = effect_gate.judge("wait_x", never, 1500); self.assertEqual(v, "FAIL"); self.assertIn("deferral share", "\n".join(lines))
        self.assertEqual(effect_gate.judge("wait_x", never, 300)[0], "PASS", "the share is judged at 1500, not 300")

    def test_qwen_wait_arm_with_no_deferrals_is_fine(self):
        q = CFG_Q + WAIT_B + tier(wait_decisions=800, wait_defer=1, wait_fetch=799, wait_prefill_us_per_token=200, wait_svc_mbps=900)
        self.assertEqual(effect_gate.judge("wait_q", q, 1500)[0], "PASS")

    def test_wait_arm_that_never_decided_fails(self):
        v, lines = effect_gate.judge("wait_x", CFG_L + WAIT_B + tier(), 300)
        self.assertEqual(v, "FAIL"); self.assertIn("wait_decisions=0", "\n".join(lines))

    def test_hybrid_needs_reward_updates(self):
        b = "RLKV: TTFT-REWARD BANDIT ACTIVE\nRLKV: TTFT LEARNER FLOOR = WAIT RULE\n"
        self.assertEqual(effect_gate.judge("hybrid_x", CFG_L + b + tier(ttft_updates=0, wait_decisions=50), 300)[0], "FAIL")
        self.assertEqual(effect_gate.judge("hybrid_x", CFG_L + b + tier(ttft_updates=40, wait_decisions=50), 300)[0], "PASS")

    def test_fixed_gate_judged_at_1500_and_fetch_arm_must_load(self):
        f = "RLKV: CONGESTION-GATED FETCH ACTIVE (cap 268MB)\n"
        self.assertEqual(effect_gate.judge("gated_x", CFG_L + f + tier(fetch_gate_deferred=0), 300)[0], "PASS")
        self.assertEqual(effect_gate.judge("gated_x", CFG_L + f + tier(fetch_gate_deferred=0), 1500)[0], "FAIL")
        self.assertEqual(effect_gate.judge("belady_rec_x", CFG_L + tier(loads=0), 300)[0], "FAIL")
        self.assertEqual(effect_gate.judge("bypass_x", CFG_L + "read_bypass=1\n" + tier(loads=0), 300)[0], "PASS")

    def test_store_failures_and_enospc_fail(self):
        self.assertEqual(effect_gate.judge("k", CFG_L + tier(store_failed=12), 300)[0], "FAIL")
        self.assertEqual(effect_gate.judge("k", CFG_L + "OSError: [Errno 28] No space left on device\n" + tier(), 300)[0], "FAIL")


class LMCacheArms(unittest.TestCase):
    REQ = "(EngineCore pid=1) LMCache INFO: Reqid: cmpl-%d, Total tokens 6770, Inference Engine computed tokens: 0, LMCache hit tokens: %d, need to load: %d\n"
    def test_hitless_baseline_fails_and_hits_pass(self):
        G = "RLKV: LMCACHE EVICTION CRASH GUARD ACTIVE (LocalDiskBackend.remove swallows a missing file)\n"
        hitless = G + "".join(self.REQ % (i, 0, 0) for i in range(300))
        self.assertEqual(effect_gate.judge("lm_x", hitless, 300, lmcache=True)[0], "FAIL")
        hits = G + "".join(self.REQ % (i, 6000 if i % 5 == 0 else 0, 0) for i in range(300))
        self.assertEqual(effect_gate.judge("lm_x", hits, 300, lmcache=True)[0], "PASS")

    def test_hook_on_the_wrong_path_fails(self):
        hits = "RLKV: LMCACHE EVICTION CRASH GUARD ACTIVE (LocalDiskBackend.remove swallows a missing file)\n" + "".join(self.REQ % (i, 6000, 6000) for i in range(300))
        inert = hits + "RLKV: LMCACHE WAIT RULE ACTIVE\n(Worker_TP0 pid=2) RLKV-LMCACHE gate stats: gate_deferred=45 gate_served=9000 reads=9000 gate_calls=10000 wait_decisions=0 wait_svc_mbps=0\n"
        v, lines = effect_gate.judge("lm_x_wait", inert, 300, lmcache=True)
        self.assertEqual(v, "FAIL"); self.assertIn("wait_decisions=0", "\n".join(lines))
        live = hits + "RLKV: LMCACHE WAIT RULE ACTIVE\n(Worker_TP0 pid=2) RLKV-LMCACHE gate stats: gate_calls=10000 wait_decisions=900 wait_svc_mbps=700\n(EngineCore pid=1) RLKV-LMCACHE gate stats: gate_calls=0 wait_decisions=0 wait_svc_mbps=0 final=1\n"
        self.assertEqual(effect_gate.judge("lm_x_wait", live, 300, lmcache=True)[0], "PASS", "max across processes, not the scheduler's zero line")

    def test_a_cpu_only_arm_is_not_asked_for_disk_gate_calls(self):
        """10-09 01:52 (T148 x1, the CPU-load term by the coin): the congestion gate sits on LMCache's DISK path. With no disk
        tier configured ('local_disk': None) it has nothing to gate, so gate_calls stays 0 while the CPU reads run -- the keeper
        read that as "hook not acting" and raised an alert on an arm doing exactly what its name says (hit tokens 848,640,
        term_cpu_reads 1,664 by request 300). The expectation keys on the property: a disk tier present -> the hook must act."""
        G = "RLKV: LMCACHE EVICTION CRASH GUARD ACTIVE (LocalDiskBackend.remove swallows a missing file)\n"
        hits = G + "".join(self.REQ % (i, 6000, 6000) for i in range(300))
        banner = "RLKV: LMCACHE CONGESTION GATE ACTIVE (measure mode)\n"
        stats = "(Worker_TP0 pid=2) RLKV-LMCACHE gate stats: gate_calls=0 term_cpu_reads=1664\n"
        no_disk = "(EngineCore pid=1) LMCacheEngineConfig(..., 'local_disk': None, 'max_local_disk_size': 0, ...)\n"
        with_disk = "(EngineCore pid=1) LMCacheEngineConfig(..., 'local_disk': '/mnt/tier/lmcache_disk/', 'max_local_disk_size': 450, ...)\n"
        v, lines = effect_gate.judge("lm_x1lc_s1b4", hits + no_disk + banner + stats, 300, lmcache=True)
        self.assertEqual(v, "PASS", lines); self.assertIn("no disk tier ('local_disk': None)", "\n".join(lines))
        v, lines = effect_gate.judge("lm_x1lc_s1b4", hits + with_disk + banner + stats, 300, lmcache=True)
        self.assertEqual(v, "FAIL"); self.assertIn("gate_calls=0", "\n".join(lines))

    def test_a_cpu_only_arm_is_not_refused_at_its_end_for_an_unsampled_disk_load(self):
        """10-09 02:16 and 03:05 (T148 x1): both arms passed at 300 and were REFUSED at their end -- "wait_fin_samples=0: no finished
        load was ever sampled". The finished-load wait samples disk loads; with no disk tier ('local_disk': None) there is nothing
        to sample at any point of the arm, and every load came from the CPU tier as the design says. A disk tier present with no
        sample at the end stays a failure (T140's q6 cells)."""
        G = "RLKV: LMCACHE EVICTION CRASH GUARD ACTIVE (LocalDiskBackend.remove swallows a missing file)\n"
        hits = G + "".join(self.REQ % (i, 6000, 6000) for i in range(300))
        banners = "RLKV: TERM TIMERS ACTIVE\nRLKV: FINISHED-LOAD WAIT ACTIVE\n"
        stats = "(Worker_TP0 pid=2) RLKV-LMCACHE gate stats: wait_fin_samples=0 wait_fin_priced=0 wait_fin_wait_ms=0 term_load_cpu_only=106 term_cpu_reads=1664 term_lookup_calls=399\n"
        no_disk = "(EngineCore pid=1) LMCacheEngineConfig(..., 'local_disk': None, 'max_local_disk_size': 0, ...)\n"
        with_disk = "(EngineCore pid=1) LMCacheEngineConfig(..., 'local_disk': '/mnt/tier/lmcache_disk/', 'max_local_disk_size': 450, ...)\n"
        v, lines = effect_gate.judge("lm_x1lc_s1b4", hits + no_disk + banners + stats + self.SHUTDOWN, 541, lmcache=True)
        self.assertEqual(v, "PASS", lines); self.assertIn("no disk tier ('local_disk': None): the finished-load wait", "\n".join(lines))
        v, lines = effect_gate.judge("lm_x1lc_s1b4", hits + with_disk + banners + stats + self.SHUTDOWN, 541, lmcache=True)
        self.assertEqual(v, "FAIL"); self.assertIn("no finished load was ever sampled", "\n".join(lines))

    def test_fatal_engine_line_fails(self):
        hits = "RLKV: LMCACHE EVICTION CRASH GUARD ACTIVE (LocalDiskBackend.remove swallows a missing file)\n" + "".join(self.REQ % (i, 6000, 6000) for i in range(300)) + "(EngineCore pid=1) ERROR [core.py:1351] EngineCore encountered a fatal error.\n"
        self.assertEqual(effect_gate.judge("lm_x", hits, 300, lmcache=True)[0], "FAIL")

    SHUTDOWN = ("(APIServer pid=3) INFO [launcher.py:112] [shutdown] API server: shutdown triggered\n"
                "(APIServer pid=3) ERROR [async_llm.py:724] vllm.v1.engine.exceptions.EngineDeadError: EngineCore encountered an issue.\n")

    def test_the_teardowns_own_engine_dead_line_is_not_counted(self):
        """10-01, lm_z5lk_s8b4: T132's check on the FINISHED arm reads the log after the runner's SIGTERM; vLLM raises
        EngineDeadError in the API server while the engine is torn down. 1,000 requests OK, every in-run check PASS, refused."""
        hits = "RLKV: LMCACHE EVICTION CRASH GUARD ACTIVE (LocalDiskBackend.remove swallows a missing file)\n" + "".join(self.REQ % (i, 6000, 6000) for i in range(300))
        v, lines = effect_gate.judge("lm_x", hits + self.SHUTDOWN, 300, lmcache=True)
        self.assertEqual(v, "PASS", lines)
        self.assertIn("after the runner's shutdown began", "\n".join(lines))

    def test_a_real_death_before_the_shutdown_still_fails(self):
        hits = "RLKV: LMCACHE EVICTION CRASH GUARD ACTIVE (LocalDiskBackend.remove swallows a missing file)\n" + "".join(self.REQ % (i, 6000, 6000) for i in range(300))
        dead = hits + "(EngineCore pid=1) ERROR [core.py:1351] EngineCore encountered a fatal error.\n" + self.SHUTDOWN
        self.assertEqual(effect_gate.judge("lm_x", dead, 300, lmcache=True)[0], "FAIL")
        enospc = hits + "(Worker_TP0 pid=2) OSError: [Errno 28] No space left on device\n" + self.SHUTDOWN
        self.assertEqual(effect_gate.judge("lm_x", enospc, 300, lmcache=True)[0], "FAIL")


class NoDiskLoadYetIsNotABrokenReadPath(unittest.TestCase):
    """10-04 (user's go). T140's 1,062-token Qwen arms keep their first ~300 requests' KV inside the 16 GB CPU tier, so at the
    300-request check no load had read the SSD: wait_fin_samples=0, r_s=0 -- and the keeper alerted on six arms that PASSED at
    the end and banked. One such alert skipped T140's second session and refused T97 twice. Pinned:
      * a RUNNING arm whose level stamps say every load so far came from the CPU tier gets a NOTE, not a FAIL (nothing to sample);
      * the SAME reading after the runner's shutdown line is a FAIL (T140's 600-token arms never read the SSD: refused, as before);
      * a disk load WITH no sample or no rate fails at once (the 09-24 defect), running or ended;
      * without the term timers' level stamps the gate cannot tell, and fails as before."""
    G = "RLKV: LMCACHE EVICTION CRASH GUARD ACTIVE (x)\n"
    BANNERS = ("RLKV: TERM TIMERS ACTIVE\nRLKV: SCHED RULE ACTIVE -- x\nRLKV: LMCACHE MEASURE MODE ACTIVE (x)\n"
               "RLKV: LMCACHE WAIT RULE FINISHED-LOAD WAIT ACTIVE (T110 ...)\n")
    HITS = "".join("(EngineCore pid=1) LMCache INFO: Reqid: cmpl-%d, Total tokens 1062, LMCache hit tokens: 768, need to load: 768\n" % i
                   for i in range(120))
    SHUT = "(APIServer pid=1) INFO 10-04 02:46:50 [launcher.py:112] [shutdown] API server: shutdown triggered\n"

    def log(self, disk=0, mixed=0, cpu=143, fin=0, rs=0, timers=True, ended=False):
        banners = self.BANNERS if timers else self.BANNERS.replace("RLKV: TERM TIMERS ACTIVE\n", "")
        terms = (f"RLKV-TERMS term_lookup_calls=305 term_lookup_us=600000 term_lookup_us_max=5870 term_cpu_reads=183 "
                 f"term_load_disk={disk} term_load_cpu_only={cpu} term_load_mixed={mixed}\n") if timers else ""
        gate = f"(Worker_TP0 pid=1) RLKV-LMCACHE gate stats: gate_calls=500 wait_fin_on=1 wait_fin_samples={fin} wait_fin_wait_ms=0 wait_fin_priced=0\n"
        sched = (f"RLKV-SCHED sched_decisions=305 sched_recompute=162 sched_cut_cpu=0 sched_load_all=143 sched_tie=0 sched_split_missing=0 "
                 f"sched_p_us=431 sched_rule_us_max=2460 sched_rtt_us_max=5870 sched_r_s_mbps={rs} sched_r_c_mbps=0\n")
        return self.G + banners + self.HITS + terms + gate + sched + (self.SHUT if ended else "")

    def has(self, lines, kind, needle):
        return any(l.startswith(f"  {kind}  ") and needle in l for l in lines)

    def test_a_running_arm_with_cpu_only_loads_so_far_gets_notes_not_fails(self):
        v, lines = effect_gate.judge("lm_e1q11_s8b4", self.log(), 300, lmcache=True)
        self.assertEqual(v, "PASS", "\n".join(lines))
        self.assertTrue(self.has(lines, "NOTE", "whole loads are timed: wait_fin_samples=0"), lines)
        self.assertTrue(self.has(lines, "NOTE", "the workers measured a service rate for the rule: r_s=0"), lines)
        self.assertTrue(any("143 load(s), all from the CPU tier" in l and "judged at the end of the arm" in l for l in lines), lines)

    def test_the_same_reading_at_the_end_of_the_arm_is_still_a_fail(self):
        v, lines = effect_gate.judge("lm_e1q6_s8b4", self.log(ended=True), 1011, lmcache=True)
        self.assertEqual(v, "FAIL")
        self.assertTrue(self.has(lines, "FAIL", "prices bytes in flight under this name"), lines)
        self.assertTrue(self.has(lines, "FAIL", "cold-fetch escape"), lines)

    def test_a_disk_load_with_no_sample_or_no_rate_fails_at_once_while_running(self):
        for kw in (dict(disk=3), dict(mixed=2)):
            v, lines = effect_gate.judge("lm_x", self.log(**kw), 300, lmcache=True)
            self.assertEqual(v, "FAIL", kw)
            self.assertTrue(self.has(lines, "FAIL", "prices bytes in flight under this name"), lines)
            self.assertTrue(self.has(lines, "FAIL", "cold-fetch escape"), lines)

    def test_without_the_level_stamps_it_cannot_tell_and_fails_as_before(self):
        v, lines = effect_gate.judge("lm_x", self.log(timers=False), 300, lmcache=True)
        self.assertEqual(v, "FAIL"); self.assertTrue(self.has(lines, "FAIL", "prices bytes in flight under this name"), lines)

    def test_a_healthy_arm_is_unchanged_running_and_ended(self):
        for ended in (False, True):
            v, lines = effect_gate.judge("lm_x", self.log(disk=7, mixed=8, cpu=204, fin=15, rs=2700, ended=ended), 900, lmcache=True)
            self.assertEqual(v, "PASS", "\n".join(lines))
            self.assertTrue(self.has(lines, "PASS", "whole loads are timed: wait_fin_samples=15"), lines)
            self.assertTrue(self.has(lines, "PASS", "r_s=2700"), lines)

    def test_it_is_still_judged_only_from_300_requests(self):
        v, lines = effect_gate.judge("lm_x", self.log(), 100, lmcache=True)
        self.assertFalse(any("whole loads are timed" in l for l in lines), lines)


class T193OutcomeGate(unittest.TestCase):
    """T193 (10-24): with the outcome gate's banner, started preloads that reached their admission must have been recorded (done or
    not); before three such admissions it is a note; a recorded gate passes whatever it refused."""
    BASE = ("RLKV: SCHED RULE ACTIVE\nRLKV: PREFETCH AT ARRIVAL ACTIVE\nRLKV: PREFETCH LEVERS ACTIVE -- x\n"
            "RLKV: PREFETCH FULL RATE ACTIVE -- x\nRLKV: PREFETCH WHOLE HIT ACTIVE -- x\n"
            "RLKV: PREFETCH OUTCOME GATE ACTIVE target=0.80 window=20 explore=1/8 -- x\n"
            "RLKV-PF-STATS pf_on=1 pf_sent=200 pf_lookups=200 pf_fit_checked=180 pf_promoted_keys=900 pf_full_samples=30 pf_full_mbps=2900 "
            "pf_unpinned_at_admission={un} pf_stale={st} pf_outcome_on=1 pf_outcome_done={dn} pf_outcome_late={lt} pf_skip_outcome=40 "
            "pf_outcome_explore=6\n")

    def _gate_line(self, un, st, dn, lt):
        _, lines = effect_gate.judge("lm_d2lo_s8b4", self.BASE.format(un=un, st=st, dn=dn, lt=lt), 300, lmcache=True)
        hits = [l for l in lines if "the outcome gate" in l]
        self.assertEqual(len(hits), 1, lines)
        return hits[0].strip()

    def test_recorded_outcomes_pass(self):
        line = self._gate_line(10, 12, 9, 13)
        self.assertTrue(line.startswith("PASS"), line); self.assertIn("9 done, 13 not done, 40 refused, 6 explored", line)

    def test_admissions_with_nothing_recorded_fail(self):
        self.assertTrue(self._gate_line(10, 12, 0, 0).startswith("FAIL"))

    def test_before_three_admissions_a_note(self):
        self.assertTrue(self._gate_line(1, 1, 0, 0).startswith("NOTE"))


class T212CpuRoom(unittest.TestCase):
    """T212 (11-01): with the CPU-room banner the counters must be present; a run whose store path never waited passes (nothing refused
    is the design); a refusal with no wait recorded fails; without the banner nothing is judged."""
    BASE = T193OutcomeGate.BASE.format(un=10, st=12, dn=9, lt=13)
    ROOM = "RLKV: PREFETCH CPU ROOM ACTIVE hold_s=30 -- x\n"

    def run_it(self, banner=True, counters=True, s=0, k=0):
        text = self.BASE + (self.ROOM if banner else "")
        if counters:
            text += f"RLKV-PF-STATS pf_cpu_room_on=1 pf_cpu_stalls={s} pf_cpu_stall_ts=0 pf_skip_cpu_room={k}\n"
        _, lines = effect_gate.judge("lm_x7lc_s16b4", text, 300, lmcache=True)
        return [l.strip() for l in lines if "CPU tier's room" in l or "CPU-room" in l]

    def test_a_run_with_no_wait_passes(self):
        hits = self.run_it()
        self.assertEqual(len(hits), 1, hits); self.assertTrue(hits[0].startswith("PASS"), hits); self.assertIn("0 store-path wait(s)", hits[0])

    def test_waits_and_refusals_pass(self):
        hits = self.run_it(s=57, k=23)
        self.assertTrue(hits[0].startswith("PASS"), hits); self.assertIn("57 store-path wait(s) for room counted, 23 preload(s) refused", hits[0])

    def test_refusals_without_a_wait_fail(self):
        hits = self.run_it(s=0, k=5)
        self.assertTrue(hits[0].startswith("FAIL"), hits); self.assertIn("refusals with no wait recorded", hits[0])

    def test_missing_counters_fail_and_no_banner_judges_nothing(self):
        hits = self.run_it(counters=False)
        self.assertEqual(len(hits), 1, hits); self.assertTrue(hits[0].startswith("FAIL"), hits)
        self.assertEqual(self.run_it(banner=False), [])


class T224DriveGate(unittest.TestCase):
    """T224 (11-04): with the drive-gate banner the counters must be present; a run whose drive never got busy passes; a refusal with no
    look at the drive fails; without the banner nothing is judged."""
    BASE = T193OutcomeGate.BASE.format(un=10, st=12, dn=9, lt=13)
    GATE = "RLKV: PREFETCH DRIVE GATE ACTIVE limit_ms=500 -- x\n"

    def run_it(self, banner=True, counters=True, looks=40, skips=0, drops=0):
        text = self.BASE + (self.GATE if banner else "")
        if counters:
            text += f"RLKV-PF-STATS pf_drive_on=1 pf_drive_checks={looks} pf_skip_drive={skips} pf_drop_drive={drops} pf_drive_ws_ms=120\n"
        _, lines = effect_gate.judge("lm_x3td_s32b4", text, 300, lmcache=True)
        return [l.strip() for l in lines if "drive gate" in l]

    def test_a_quiet_drive_passes(self):
        hits = self.run_it()
        self.assertEqual(len(hits), 1, hits); self.assertTrue(hits[0].startswith("PASS"), hits); self.assertIn("40 look(s) at the drive", hits[0])

    def test_refusals_and_drops_pass(self):
        hits = self.run_it(skips=120, drops=7)
        self.assertTrue(hits[0].startswith("PASS"), hits); self.assertIn("120 preload(s) refused, 7 dropped at dequeue", hits[0])

    def test_refusals_without_a_look_fail(self):
        hits = self.run_it(looks=0, skips=3)
        self.assertTrue(hits[0].startswith("FAIL"), hits); self.assertIn("refusals with no look recorded", hits[0])

    def test_missing_counters_fail_and_no_banner_judges_nothing(self):
        hits = self.run_it(counters=False)
        self.assertEqual(len(hits), 1, hits); self.assertTrue(hits[0].startswith("FAIL"), hits)
        self.assertEqual(self.run_it(banner=False), [])

class T239CurrentRateAndThroughputRule(unittest.TestCase):
    """T239 (11-10): under the current-rate banner the worker's drive reads must have reached the window; under the throughput rule's
    banner its counters must be present and disk hits offered must have been weighed; without the banners nothing is judged."""
    BASE = T193OutcomeGate.BASE.format(un=10, st=12, dn=9, lt=13)
    NOW = "RLKV: SCHED CURRENT RATE ACTIVE window_s=20 stale_s=60 min_reads=2 probe_budget_ms=150 -- x\n"
    RR = "RLKV: PREFETCH RATE RULE ACTIVE window_s=20 stale_s=60 min_reads=2 batch=4 -- x\n"

    def now(self, banner=True, counters=True, heard=180, probes=9, chunks=17):
        text = self.BASE + (self.NOW if banner else "")
        if counters:
            text += f"RLKV-SCHED sched_rate_now=1 sched_now_reads={heard} sched_probe={probes} sched_probe_chunks={chunks}\n"
        _, lines = effect_gate.judge("lm_t8vx_s16b4", text, 300, lmcache=True)
        return [l.strip() for l in lines if "current rate" in l]

    def test_reads_heard_pass_and_report_the_probes_chunks(self):
        hits = self.now()
        self.assertEqual(len(hits), 1, hits); self.assertTrue(hits[0].startswith("PASS"), hits)
        self.assertIn("180 drive read(s) heard, 9 probe(s) reading 17 chunk(s)", hits[0])

    def test_no_read_heard_or_no_counters_fail_and_no_banner_judges_nothing(self):
        self.assertTrue(self.now(heard=0)[0].startswith("FAIL"))
        hits = self.now(counters=False)
        self.assertEqual(len(hits), 1, hits); self.assertTrue(hits[0].startswith("FAIL"), hits)
        self.assertEqual(self.now(banner=False), [])

    def rr(self, banner=True, counters=True, checks=400, started=250, disk=5200):
        text = self.BASE + (self.RR if banner else "")
        if counters:
            text += (f"RLKV-PF-STATS pf_disk_keys={disk} pf_rr_on=1 pf_rr_reads=900 pf_rr_checks={checks} pf_rr_no_rate=2 pf_rr_skip_pay=120 pf_rr_skip_fit=20 "
                     f"pf_rr_skip_headroom=8 pf_rr_started={started} pf_rr_abandon=3 pf_rr_abandon_keys=11 pf_rr_d_mbps=1400 pf_rr_k_pct=52 pf_rr_k_samples=240\n")
        _, lines = effect_gate.judge("lm_t8vr_s16b4", text, 300, lmcache=True)
        return [l.strip() for l in lines if "throughput rule" in l]

    def test_weighed_hits_pass_with_the_reasons(self):
        hits = self.rr()
        self.assertEqual(len(hits), 1, hits); self.assertTrue(hits[0].startswith("PASS"), hits)
        self.assertIn("400 hit(s) weighed, 250 started, refused 120 (does not pay) / 20 (does not fit) / 8 (headroom) / 2 (no rate), 3 abandoned", hits[0])

    def test_disk_hits_never_weighed_or_no_counters_fail_and_no_banner_judges_nothing(self):
        hits = self.rr(checks=0, started=0)
        self.assertTrue(hits[0].startswith("FAIL"), hits); self.assertIn("none weighed", hits[0])
        self.assertTrue(self.rr(counters=False)[0].startswith("FAIL"))
        self.assertEqual(self.rr(banner=False), [])


class T215OfflineEstimate(unittest.TestCase):
    """T215 (11-02): with the offline-estimate banner every decision must be priced from the banner's constants (the counter equals the
    decisions, every line carries the banner's p_us and the off=1 suffix); a line at the live terms fails; without the banner nothing is judged."""
    BANNER = "RLKV: SCHED RULE ACTIVE\nRLKV: LMCACHE MEASURE MODE ACTIVE\nRLKV: SCHED OFFLINE ESTIMATE ACTIVE p_us=282 rS_mbps=2530 wS_ms=0 t0_ms=60 rC_mbps=0 -- x\n"
    DEC = ("RLKV-DEC req=rlkv{i} L=5000 gpu=0 hits=4370 hC=0 hS=18 p_us={p} rC_mbps=0 rS_mbps=2530 waitS_ms=0 cut=4370 class=all tie=0 "
           "t_load_ms=512 t_rec_ms=0 rtt_us=500 rule_us=100{off} admit_ms=1200\n")

    def run_it(self, banner=True, od=3, ps=(282, 282, 282), offs=(True, True, True)):
        text = ("RLKV: SCHED RULE ACTIVE\nRLKV: LMCACHE MEASURE MODE ACTIVE\n" if not banner else self.BANNER)
        text += f"RLKV-SCHED sched_decisions=3 sched_offline_on=1 sched_offline_decisions={od} sched_split_missing=0 sched_p_us=282 sched_r_s_mbps=2530 sched_r_c_mbps=0\n"
        for i, (p, off) in enumerate(zip(ps, offs)):
            text += self.DEC.format(i=i, p=p, off=" off=1 mp_us=280 mrS_mbps=2500 mwaitS_ms=1300 mt0S_ms=190" if off else "")
        _, lines = effect_gate.judge("lm_e8le_s8b4", text, 300, lmcache=True)
        return [l.strip() for l in lines if "offline estimate" in l]

    def test_every_decision_from_the_constants_passes(self):
        hits = self.run_it()
        self.assertEqual(len(hits), 1, hits); self.assertTrue(hits[0].startswith("PASS"), hits); self.assertIn("3 of 3 decisions, p_us 282 on 3 of 3 lines, 3 with", hits[0])

    def test_a_decision_at_the_live_terms_fails(self):
        hits = self.run_it(ps=(282, 290, 282))
        self.assertTrue(hits[0].startswith("FAIL"), hits); self.assertIn("priced from the live terms", hits[0])
        self.assertTrue(self.run_it(od=2)[0].startswith("FAIL")); self.assertTrue(self.run_it(offs=(True, False, True))[0].startswith("FAIL"))

    def test_no_banner_judges_nothing(self):
        self.assertEqual(self.run_it(banner=False), [])


class T192ProbePricedFromTheLastRead(NoDiskLoadYetIsNotABrokenReadPath):
    """T192 (10-24): with the banner, the interval must have been priced from a last disk read once two probes have gone out; before
    two probes it is a note; without the banner nothing is judged (T191's arms)."""
    PROBE = ("RLKV: SCHED PROBE ACTIVE probe_s=15 -- x\nRLKV: SCHED PROBE PRICED duty=100 max_s=300 -- x\n")
    LAST = "RLKV: SCHED PROBE PRICED FROM THE LAST READ -- x\n"

    def run_it(self, banner=True, probes=5, last=12):
        text = self.log() + self.PROBE + (self.LAST if banner else "") + (
            f"RLKV-SCHED sched_probe={probes} sched_probe_held=3 sched_probe_iv_s=300 sched_probe_last={last} sched_probe_last_mbps=39\n")
        return effect_gate.judge("lm_a2lz_s8b4", text, 300, lmcache=True)

    def test_used_after_two_probes_passes(self):
        v, lines = self.run_it()
        self.assertEqual(v, "PASS", "\n".join(lines))
        self.assertTrue(self.has(lines, "PASS", "the probe is priced from the last read: 12 pricing(s) used it after 5 probe(s)"), lines)

    def test_never_used_after_two_probes_fails(self):
        v, lines = self.run_it(last=0)
        self.assertEqual(v, "FAIL"); self.assertTrue(self.has(lines, "FAIL", "the probe is priced from the last read: 0 pricing(s)"), lines)

    def test_before_two_probes_a_note_and_without_the_banner_nothing(self):
        v, lines = self.run_it(probes=1, last=0)
        self.assertEqual(v, "PASS", "\n".join(lines)); self.assertTrue(self.has(lines, "NOTE", "judged once two have gone out"), lines)
        v, lines = self.run_it(banner=False, last=0)
        self.assertEqual(v, "PASS", "\n".join(lines)); self.assertFalse(any("from the last read" in l for l in lines), lines)


class T194CpuPartBeyondTheGpuPrefix(NoDiskLoadYetIsNotABrokenReadPath):
    """T194 (10-25): with the banner, every decision line must carry the adjusted counts, and every line whose GPU prefix covers a chunk
    of a counted hit must show them moved; before 20 decision lines it is a note; without the banner nothing is judged."""
    BANNER = "RLKV: SCHED CPU PART COUNTED BEYOND THE GPU PREFIX -- x\n"

    def dec(self, i, gpu, hc, hs, adj=None):
        tail = "" if adj is None else f" hCb={adj[0]} hSb={adj[1]}"
        return (f"RLKV-DEC req=r{i} L=5000 gpu={gpu} hits=5120 hC={hc} hS={hs} p_us=391 rC_mbps=0 rS_mbps=900 waitS_ms=0 cut=0 "
                f"class=recompute tie=0 t_load_ms=0 t_rec_ms=1800 rtt_us=3000 rule_us=1500{tail} admit_ms=900\n")

    def run_it(self, lines, banner=True):
        text = self.log() + (self.BANNER if banner else "") + "".join(lines) + "RLKV-SCHED sched_beyond_gpu_cpu_chunks=40\n"
        return effect_gate.judge("lm_t3lz_mc", text, 300, lmcache=True)

    def test_moved_counts_pass(self):
        lines = [self.dec(i, 512, 2, 18, (0, 18)) for i in range(20)] + [self.dec(20 + i, 0, 2, 18, (2, 18)) for i in range(5)]
        v, out = self.run_it(lines)
        self.assertEqual(v, "PASS", "\n".join(out))
        self.assertTrue(self.has(out, "PASS", "25 of 25 decision lines carry hCb / hSb; 20 of 20 with a GPU-covered chunk moved"), out)

    def test_with_t195s_fixed_cost_on_the_line_too(self):
        """10-27 (T201, every fix on): the line carries t0S_ms between hSb and admit_ms; the check must still read the adjusted counts."""
        lines = [self.dec(i, 512, 2, 18, (0, 18)).replace(" admit_ms=", " t0S_ms=57 admit_ms=") for i in range(20)]
        lines += [self.dec(20 + i, 0, 2, 18, (2, 18)).replace(" admit_ms=", " t0S_ms=0 admit_ms=") for i in range(5)]
        v, out = self.run_it(lines)
        self.assertEqual(v, "PASS", "\n".join(out))
        self.assertTrue(self.has(out, "PASS", "25 of 25 decision lines carry hCb / hSb; 20 of 20 with a GPU-covered chunk moved"), out)

    def test_unmoved_counts_fail(self):
        v, out = self.run_it([self.dec(i, 512, 2, 18, (2, 18)) for i in range(25)])
        self.assertEqual(v, "FAIL"); self.assertTrue(self.has(out, "FAIL", "0 of 25 with a GPU-covered chunk moved"), out)

    def test_missing_adjusted_counts_fail(self):
        v, out = self.run_it([self.dec(i, 512, 2, 18) for i in range(25)])
        self.assertEqual(v, "FAIL"); self.assertTrue(self.has(out, "FAIL", "0 of 25 decision lines carry hCb / hSb"), out)

    def test_early_a_note_and_without_the_banner_nothing(self):
        v, out = self.run_it([self.dec(i, 512, 2, 18, (0, 18)) for i in range(5)])
        self.assertEqual(v, "PASS", "\n".join(out)); self.assertTrue(self.has(out, "NOTE", "judged from 20"), out)
        v, out = self.run_it([self.dec(i, 512, 2, 18) for i in range(25)], banner=False)
        self.assertEqual(v, "PASS", "\n".join(out)); self.assertFalse(any("beyond the GPU prefix" in l for l in out), out)


class T195ReadAsAFixedCostPlusBytes(NoDiskLoadYetIsNotABrokenReadPath):
    """T195 (10-25): with the banner, once 20 whole-hit loads have read the disk the worker must have accepted a fit and the decision
    lines must carry a t0 > 0; before 20 it is a note; without the banner nothing is judged."""
    BANNER = "RLKV: SCHED READ PRICED AS A FIXED COST PLUS BYTES t0_max=0.2 -- x\n"

    def dec(self, i, cls, t0, hs=13):
        return (f"RLKV-DEC req=r{i} L=5000 gpu=0 hits=3328 hC=0 hS={hs} p_us=262 rC_mbps=0 rS_mbps=1500 waitS_ms=0 cut=3328 class={cls} tie=0 "
                f"t_load_ms=150 t_rec_ms=870 rtt_us=3000 rule_us=1500 t0S_ms={t0} admit_ms=900\n")

    def run_it(self, n_all, t0, fits, banner=True, rejects=4, hs=13):
        text = (self.log() + (self.BANNER if banner else "") + "".join(self.dec(i, "all", t0, hs) for i in range(n_all))
                + f"RLKV-SCHED sched_read_fits={fits} sched_read_fit_rejects={rejects} sched_read_t0_us={t0 * 1000}\n")
        return effect_gate.judge("lm_c3tz_s8b4", text, 300, lmcache=True)

    def test_a_fitted_fixed_cost_passes(self):
        v, out = self.run_it(25, 61, 30)
        self.assertEqual(v, "PASS", "\n".join(out))
        self.assertTrue(self.has(out, "PASS", "30 accepted fit(s), 4 rejected; t0 on the decision lines up to 61 ms after 25 whole-hit load(s) from the disk"), out)

    def test_no_fit_after_twenty_loads_fails(self):
        v, out = self.run_it(25, 0, 0, rejects=0)
        self.assertEqual(v, "FAIL"); self.assertTrue(self.has(out, "FAIL", "0 accepted fit(s)"), out)

    def test_a_fit_that_ran_and_was_rejected_passes_and_cpu_loads_do_not_count(self):
        v, out = self.run_it(25, 0, 0, rejects=9)                                       # 10-26 (T201): the fit RAN on a narrow span
        self.assertEqual(v, "PASS", "\n".join(out))
        v, out = self.run_it(25, 0, 0, rejects=0, hs=0)                                 # Qwen2.5-like: whole loads from CPU memory only
        self.assertEqual(v, "PASS", "\n".join(out)); self.assertTrue(self.has(out, "NOTE", "0 whole-hit load(s) from the disk so far"), out)

    def test_early_a_note_and_without_the_banner_nothing(self):
        v, out = self.run_it(5, 0, 0)
        self.assertEqual(v, "PASS", "\n".join(out)); self.assertTrue(self.has(out, "NOTE", "judged from 20"), out)
        v, out = self.run_it(25, 0, 0, banner=False)
        self.assertEqual(v, "PASS", "\n".join(out)); self.assertFalse(any("fixed cost plus bytes" in l for l in out), out)



class T275NoDriveReadYetOnATraceThatStartsOnTheCpuTier(NoDiskLoadYetIsNotABrokenReadPath):
    """12-03 (T275 tt2 s, the Mooncake tool-agent trace): by 300 requests the full system had made 3 loads, all from the CPU tier --
    the trace's reuse is hot prompts kept on the GPU / in CPU memory, and a session's own history returns far later -- so decision 1
    had heard no drive read, no preload had moved a chunk and no preload rate was measured. The gate already NOTED the two timing
    checks for that reason (the 10-04 rule) but FAILED these three and killed a healthy arm. Pinned: the three follow the same rule --
    a NOTE while the arm runs and no load has read the SSD, a FAIL at the end, a FAIL at once once a disk load exists."""
    EXTRA = ("RLKV: SCHED CURRENT RATE ACTIVE window_s=20 stale_s=60 min_reads=2 probe_budget_ms=150 -- x\n"
             "RLKV: PREFETCH AT ARRIVAL ACTIVE (x)\nRLKV: PREFETCH FULL RATE ACTIVE (x)\n"
             "RLKV-SCHED sched_rate_now=1 sched_now_reads=0 sched_probe=0 sched_probe_chunks=0\n"
             "RLKV-PF-STATS pf_sent=40 pf_promoted_keys=0 pf_no_room=0 pf_stale=0 pf_admit_cpu_only=3 pf_full_samples=0 pf_full_mbps=0\n")
    THREE = ("decision 1's current rate", "the workers promoted disk chunks into the CPU tier", "the full promotion rate is measured")

    def kinds(self, **kw):
        _, lines = effect_gate.judge("lm_tt2vs_s16b4", self.log(**kw) + self.EXTRA, 300, lmcache=True)
        return {c: [l.split()[0] for l in lines if c in l] for c in self.THREE}, lines

    def test_running_with_no_ssd_load_yet_the_three_are_notes_judged_at_the_end(self):
        k, lines = self.kinds()
        for c in self.THREE:
            self.assertEqual(k[c], ["NOTE"], (c, lines))
        self.assertTrue(all(any(c in l and "judged at the end of the arm" in l for l in lines) for c in self.THREE), lines)

    def test_the_same_reading_at_the_end_is_still_a_fail(self):
        k, lines = self.kinds(ended=True)
        for c in self.THREE:
            self.assertEqual(k[c], ["FAIL"], (c, lines))

    def test_a_disk_load_makes_them_fail_at_once_while_running(self):
        k, lines = self.kinds(disk=3)
        for c in self.THREE[:2]:
            self.assertEqual(k[c], ["FAIL"], (c, lines))
        # 12-03 20:53: the promotion rate needs a completed promotion first; while running, the promotions check carries the FAIL
        self.assertEqual(k[self.THREE[2]], ["NOTE"], lines)


class T276CpuTierRateLive(NoDiskLoadYetIsNotABrokenReadPath):
    """12-03 (step 21): under "SCHED CPU LIVE ACTIVE" the H2D timer must be installed, loads timed and decision 1 must price with the
    measured rate (rC > 0); before any load at all it is a NOTE while running (the 10-04 rule); a timer without the banner fails."""
    LIVE = "RLKV: SCHED CPU LIVE ACTIVE -- x (T276)\n"
    TIMER = "RLKV H2D TIMER ACTIVE: VLLMPagedMemGPUConnectorV2.batched_to_gpu timed (T276)\n"
    H2D = "(Worker_TP0 pid=1) RLKV-H2D bytes=218103808 chunks=13 launch_ms=3.10 sync_ms=19.40 gbps=9.70\n"
    DEC = "(EngineCore pid=1) RLKV-DEC req=cmpl-1 L=6761 gpu=0 hits=3328 hC=13 hS=0 p_us=273 rC_mbps={rc} rS_mbps=2198 cut=3328 class=cpu\n"

    def lines_for(self, live=True, timer=True, h2d=3, rc=9700, **kw):
        text = self.log(**kw) + (self.LIVE if live else "") + (self.TIMER if timer else "") + self.H2D * h2d + self.DEC.format(rc=rc) * 3
        _, lines = effect_gate.judge("lm_cl1vu_s16b4", text, 300, lmcache=True)
        return [l for l in lines if "CPU tier's rate" in l or "prices the CPU part" in l]

    def test_timed_loads_and_priced_decisions_pass(self):
        ls = self.lines_for()
        self.assertEqual(len(ls), 3, ls); self.assertTrue(all(l.strip().startswith("PASS") for l in ls), ls)

    def test_no_load_yet_while_running_is_a_note(self):
        ls = self.lines_for(h2d=0, rc=0, cpu=0)
        self.assertTrue(any(l.strip().startswith("NOTE") and "judged at the end of the arm" in l for l in ls), ls)
        self.assertFalse(any(l.strip().startswith("FAIL") for l in ls), ls)

    def test_loads_without_timing_or_without_priced_decisions_fail(self):
        self.assertTrue(any(l.strip().startswith("FAIL") and "none was timed" in l for l in self.lines_for(h2d=0, rc=0)))
        self.assertTrue(any(l.strip().startswith("FAIL") and "no decision used the rate" in l for l in self.lines_for(rc=0)))
        self.assertTrue(any(l.strip().startswith("FAIL") and "absent" in l for l in self.lines_for(timer=False)))

    def test_the_same_no_load_reading_at_the_end_fails(self):
        ls = self.lines_for(h2d=0, rc=0, cpu=0, ended=True)
        self.assertTrue(any(l.strip().startswith("FAIL") for l in ls), ls)

    def test_a_timer_without_the_banner_is_a_control_acting(self):
        ls = self.lines_for(live=False)
        self.assertTrue(any(l.strip().startswith("FAIL") and "control's name" in l for l in ls), ls)
        self.assertEqual(self.lines_for(live=False, timer=False, h2d=0), [])


class T275NoPreloadStartedYetIsNotABrokenPrefetch(T275NoDriveReadYetOnATraceThatStartsOnTheCpuTier):
    """12-03 20:53 (T275 tt1 s, the effect keeper): seconds after the runner's gate PASSED, the keeper's check came after the first
    SSD load -- so the pending rule turned 'promoted chunks = 0' and 'promotion rate = 0' into FAILs, although decision 2 had weighed
    one hit and refused it for 'no rate' (no drive read yet): no preload could have run. Pinned: under the throughput rule, while the
    arm runs and no preload has STARTED, both are NOTEs judged at the end; an arm that ENDED with none started, or a started preload
    that moved nothing, still FAILS."""
    RR = "RLKV: PREFETCH RATE RULE ACTIVE window_s=20 stale_s=60 min_reads=2 batch=4 -- x\n"

    def kinds2(self, started=0, **kw):
        text = self.log(**kw) + self.EXTRA + self.RR + f"RLKV-PF-STATS pf_rr_checks=1 pf_rr_started={started} pf_rr_no_rate=1\n"
        _, lines = effect_gate.judge("lm_tt1vs_s16b4", text, 300, lmcache=True)
        two = self.THREE[1:]
        return {c: [l.split()[0] for l in lines if c in l] for c in two}, lines

    def test_a_disk_load_but_no_preload_started_yet_is_a_note_while_running(self):
        k, lines = self.kinds2(disk=3)
        for c, v in k.items():
            self.assertEqual(v, ["NOTE"], (c, lines))

    def test_none_started_by_the_end_still_fails(self):
        k, lines = self.kinds2(disk=3, ended=True)
        for c, v in k.items():
            self.assertEqual(v, ["FAIL"], (c, lines))

    def test_a_started_preload_that_moved_nothing_fails_at_once(self):
        k, lines = self.kinds2(disk=3, started=5)
        self.assertEqual(k["the workers promoted disk chunks into the CPU tier"], ["FAIL"], lines)


class T277KeptDecline(NoDiskLoadYetIsNotABrokenReadPath):
    """T277 (12-04): with the keep-decline banner, no request whose last decision was recompute may be loaded (a GPU-0 Retrieved with
    N > 0); a request re-decided to load is not counted; the kept / re-looked counts are noted; without the banner nothing is judged."""
    BANNER = "RLKV: SCHED KEEP DECLINE ACTIVE -- x\n"
    RET = ("(Worker_TP0 pid=1) [2026-12-04 10:00:00,000] LMCache INFO: [req_id=cmpl-rlkv%06d-0-x] Retrieved %d out of %d required tokens "
           "(from 1 total tokens). size: 1 gb, cost 1.0 ms\n")

    def dec(self, i, cls):
        return (f"RLKV-DEC req=cmpl-rlkv{i:06d}-0-x L=5000 gpu=0 hits=5120 hC=0 hS=20 p_us=391 rC_mbps=0 rS_mbps=900 waitS_ms=0 cut=0 "
                f"class={cls} tie=0 t_load_ms=0 t_rec_ms=1800 rtt_us=3000 rule_us=1500 admit_ms=900\n")

    def run_it(self, lines, banner=True):
        text = self.log() + (self.BANNER if banner else "") + "".join(lines) + "RLKV-SCHED sched_decline_kept=3 sched_decline_relooked=1\n"
        return effect_gate.judge("lm_tf1vb_s16b4", text, 300, lmcache=True)

    def test_no_declined_request_loaded_passes(self):
        v, out = self.run_it([self.dec(1, "recompute"), self.dec(2, "all"), self.RET % (2, 5120, 5120)])
        self.assertTrue(self.has(out, "PASS", "a declined request stays declined: 0 of 1 declined request(s) loaded anyway"), out)
        self.assertTrue(self.has(out, "NOTE", "kept declines: 3 repeat ask(s) answered from the lookup cache and kept declined, 1 looked up afresh"), out)

    def test_a_declined_request_loaded_fails(self):
        v, out = self.run_it([self.dec(318, "recompute"), self.RET % (318, 20480, 20480)])
        self.assertTrue(self.has(out, "FAIL", "a declined request stays declined: 1 of 1 declined request(s) loaded anyway (000318)"), out)

    def test_a_request_re_decided_to_load_is_not_counted(self):
        v, out = self.run_it([self.dec(7, "recompute"), self.dec(7, "all"), self.RET % (7, 5120, 5120)])
        self.assertTrue(self.has(out, "PASS", "a declined request stays declined: 0 of 0 declined request(s) loaded anyway"), out)

    def test_without_the_banner_nothing_is_judged(self):
        v, out = self.run_it([self.dec(318, "recompute"), self.RET % (318, 20480, 20480)], banner=False)
        self.assertFalse(any("stays declined" in l for l in out), out)

if __name__ == "__main__":
    unittest.main()


class T206ProbeKeyedOnTheDevice(NoDiskLoadYetIsNotABrokenReadPath):
    """T206 (10-30): under the banner the device sampler must be alive -- RLKV-DEV lines and samples > 0 -- else the arm is T205's with a
    device name /proc/diskstats does not list; the probes withheld / sent on quiet are reported, never judged."""
    BANNER = "RLKV: SCHED PROBE KEYED ON THE DEVICE dev=nvme1n1 busy>=0.80 quiet<=0.60 period=1s -- x (T206)\n"

    def run_it(self, dev_lines, samples, banner=True, busy=0, held=0, trig=0):
        text = (self.log() + (self.BANNER if banner else "") + "".join(f"RLKV-DEV dev=nvme1n1 util=0.1{i} busy=0\n" for i in range(dev_lines))
                + f"RLKV-SCHED sched_dev_samples={samples} sched_dev_busy_samples={busy} sched_dev_transitions=0 sched_probe_dev_held={held} sched_probe_dev_trig={trig}\n")
        return effect_gate.judge("lm_z6tz_s8b4", text, 300, lmcache=True)

    def test_a_live_sampler_passes_and_reports_the_probes(self):
        v, out = self.run_it(3, 300, busy=120, held=7, trig=2)
        self.assertEqual(v, "PASS", "\n".join(out))
        self.assertTrue(self.has(out, "PASS", "the device sampler is alive: 3 RLKV-DEV line(s), 300 sample(s), busy on 120"), out)
        self.assertTrue(self.has(out, "NOTE", "7 probe(s) withheld while busy, 2 sent on the device going quiet"), out)

    def test_a_silent_sampler_fails(self):
        v, out = self.run_it(0, 0)
        self.assertEqual(v, "FAIL"); self.assertTrue(self.has(out, "FAIL", "0 RLKV-DEV line(s), 0 sample(s)"), out)
        v, out = self.run_it(2, 0)                                                      # lines without samples: a device not listed
        self.assertEqual(v, "FAIL")

    def test_without_the_banner_nothing_is_checked(self):
        v, out = self.run_it(0, 0, banner=False)
        self.assertEqual(v, "PASS", "\n".join(out)); self.assertFalse(self.has(out, "FAIL", "device sampler"), out)


def judge_with_declog(arm, text, n, rows=None):
    """Run effect_gate.judge in a temp cwd holding logs/wait_decisions_<arm>.jsonl (T37b's joinability check reads it)."""
    import shutil, tempfile
    d = tempfile.mkdtemp(); cwd = os.getcwd()
    try:
        os.chdir(d); os.makedirs("logs")
        if rows is not None:
            open(f"logs/wait_decisions_{arm}.jsonl", "w").write(rows)
        return effect_gate.judge(arm, text, n)
    finally:
        os.chdir(cwd); shutil.rmtree(d, ignore_errors=True)


JOINABLE = '{"req_id":"cmpl-rlkv000012-0-abc","flipped":true,"sticky":true,"margin":-1.0}\n' * 40
HASHES = '{"req_id":"cmpl-b3a55c65a148fb7c-0-95910e6e","flipped":true,"sticky":true,"margin":-1.0}\n' * 40
_FLAT = __import__("re").compile(r"tools/(?:analysis|cotenants|drive|figures|guards|hooks|run)/")   # 12-04: tools/ in subfolders; archived runners keep the flat paths


def _flat(s):
    return _FLAT.sub("tools/", s)




class RunnersCarryTheGate(unittest.TestCase):
    """Every runner that starts an engine calls the effect gate at 300/1500 requests and never retries an effect failure."""
    VLLM = ["t30_wait_rule", "t24_hybrid", "t36_admission_attest", "t41_mtds_rule", "t47_gate_vs_wait", "t34b_qwen_quad", "t34a_crucial_rerun", "t29_cap_sweep"]
    LMC = ["t46_lmcache_wait", "t44_lmcache_rule", "t34a_crucial_rerun"]

    def test_vllm_runners(self):
        for n in self.VLLM:
            b = _flat(open(_here_or_outdated("scripts", n + ".sh")).read())
            self.assertIn('tools/effect_gate.py "$ARM" --at "$E"', b, n)
            # 09-07: the list repeats past 1,500 (see tests/test_lmcache_runner_effect_gate.py::VllmTierRunnersRepeatToo)
            self.assertIn('for E in 300 1500 $(seq 2100 600 4800); do', b, n)
            self.assertIn('touch "$ABORT" "logs/.effect_fail_${ARM}"; pkill -TERM -f "${B}ient.py"; break 2; fi', b, n)
            self.assertIn('[ -f "logs/.effect_fail_${ARM}" ] && { say "$ARM EFFECT GATE FAILED -- not retried"', b, n)
            self.assertIn('"$ABORT" "logs/.effect_fail_${ARM}"; : > "$WAITS"', b, n)

    def test_lmcache_runners_gate_and_capacity(self):
        for n in self.LMC:
            b = _flat(open(_here_or_outdated("scripts", n + ".sh")).read())
            # 09-07: the gate REPEATS at every 300-request boundary (T49 c9 died at 892, between the old single check
            # and the arm's end); tests/test_lmcache_runner_effect_gate.py pins the arithmetic.
            self.assertIn('tools/effect_gate.py "$ARM" --at "$EDONE"', b, n); self.assertIn('EFFECT GATE FAILED -- not retried', b, n)
            self.assertIn("NEED=$((2 * LM_DISK_GB + 50))", b, n); self.assertIn("LMCACHE_MAX_LOCAL_DISK_SIZE=$LM_DISK_GB", b, n)
            self.assertNotIn("LMCACHE_MAX_LOCAL_DISK_SIZE=800", b, n)

    def test_a_swept_alpha_arm_must_prove_the_coefficient_reached_the_engine(self):
        """T56: the sweep's whole meaning is that each arm ran a different coefficient. Checking that at the END of a
        ten-hour session is too late; the arm name carries the value, so the gate checks it at request 300."""
        banner = "RLKV: WAIT RULE BACKLOG ALPHA = 0.50 (T56: the GPU-queue term is scaled)\n"
        base = tier(wait_decisions=400, wait_defer=200, wait_fetch=200, wait_prefill_us_per_token=300, wait_svc_mbps=900)
        good = CFG_L + WAIT_B + banner + base
        self.assertEqual(effect_gate.judge("wait_a05_b1l", good, 300)[0], "PASS")
        v, lines = effect_gate.judge("wait_a05_b1l", CFG_L + WAIT_B + base, 300)
        self.assertEqual(v, "FAIL"); self.assertIn("BACKLOG ALPHA = 0.50", "\n".join(lines))
        v, _ = effect_gate.judge("wait_a00_b1l", good, 300)
        self.assertEqual(v, "FAIL", "the wrong coefficient is as bad as none")
        self.assertEqual(effect_gate.judge("wait_a10_b1l", CFG_L + WAIT_B + base, 300)[0], "PASS")
        v, lines = effect_gate.judge("wait_a10_b1l", good, 300)
        self.assertEqual(v, "FAIL"); self.assertIn("shipped default prints none", "\n".join(lines))

    def test_an_arm_without_an_alpha_in_its_name_is_not_checked_for_one(self):
        base = tier(wait_decisions=400, wait_defer=200, wait_fetch=200, wait_prefill_us_per_token=300, wait_svc_mbps=900)
        v, lines = effect_gate.judge("wait_w6l", CFG_L + WAIT_B + base, 300)
        self.assertEqual(v, "PASS"); self.assertNotIn("BACKLOG ALPHA", "\n".join(lines))

    def test_an_alpha_zero_arm_must_defer_nearly_always_instead_of_sitting_in_the_band(self):
        """09-08: the 5-95% band aborted T56's alpha-0 arm at 98% deferral -- which is what alpha 0 IS. The band catches
        a rule that COLLAPSED silently; here the collapse was the treatment, and the arm that would have tested whether
        never-fetch wins live was discarded. The check is now keyed to what the arm is for."""
        base = tier(wait_decisions=1000, wait_defer=980, wait_fetch=20, wait_prefill_us_per_token=300, wait_svc_mbps=900)
        banner = "RLKV: WAIT RULE BACKLOG ALPHA = 0.00 (T56: the GPU-queue term is scaled)\n"
        self.assertEqual(effect_gate.judge("wait_a00_b1l", CFG_L + WAIT_B + banner + base, 1500)[0], "PASS",
                         "98% deferral is the alpha-0 treatment working, not a defect")
        mid = tier(wait_decisions=1000, wait_defer=500, wait_fetch=500, wait_prefill_us_per_token=300, wait_svc_mbps=900)
        v, lines = effect_gate.judge("wait_a00_b1l", CFG_L + WAIT_B + banner + mid, 1500)
        self.assertEqual(v, "FAIL", "a middling share means the coefficient never took effect")
        self.assertIn("defers nearly always", "\n".join(lines))

    def test_a_normal_wait_arm_still_has_the_original_band(self):
        base = tier(wait_decisions=1000, wait_defer=980, wait_fetch=20, wait_prefill_us_per_token=300, wait_svc_mbps=900)
        v, lines = effect_gate.judge("wait_w6l", CFG_L + WAIT_B + base, 1500)
        self.assertEqual(v, "FAIL", "an ordinary wait arm at 98% HAS collapsed and must still fail")
        self.assertIn("5%..95%", "\n".join(lines))

    def test_an_lmcache_arm_without_the_eviction_guard_fails_at_the_first_milestone(self):
        """T49 c9 and c10 both crashed at request ~892 with the guard absent and every check silent, because each hook
        check is conditional on the hook's own banner. The guard is unconditional, so its absence is a defect."""
        hits = "".join(LMCacheArms.REQ % (i, 6000, 6000) for i in range(300))
        guarded = "RLKV: LMCACHE EVICTION CRASH GUARD ACTIVE (...)\n" + hits
        self.assertEqual(effect_gate.judge("lm_x_disk", guarded, 300, lmcache=True)[0], "PASS")
        v, lines = effect_gate.judge("lm_x_disk", hits, 300, lmcache=True)
        self.assertEqual(v, "FAIL")
        self.assertIn("eviction crash guard", "\n".join(lines))

    def test_the_guard_is_required_of_an_UNGATED_baseline_too(self):
        """The baseline carries no gate banner at all -- it is the arm with nothing else to check, and the only arm
        that has ever crashed. A check that only runs when the hook is present would miss it exactly as before."""
        hits = "".join(LMCacheArms.REQ % (i, 6000, 6000) for i in range(300))
        v, lines = effect_gate.judge("lm_c10_disk", hits, 300, lmcache=True)
        self.assertEqual(v, "FAIL", "an ungated LMCache arm with no guard must not pass")

    def test_a_vllm_tier_arm_is_not_asked_for_an_lmcache_guard(self):
        base = tier(wait_decisions=400, wait_defer=200, wait_fetch=200, wait_prefill_us_per_token=300, wait_svc_mbps=900)
        v, lines = effect_gate.judge("wait_w6l", CFG_L + WAIT_B + base, 300)
        self.assertEqual(v, "PASS")
        self.assertNotIn("crash guard", "\n".join(lines))

    def test_flip_arm_needs_a_joinable_decision_log(self):
        """09-07, T37b w7: 2,700 decisions and 521 flips that nothing could join -- every req_id a vLLM hash, because
        bench_client stamps X-Request-Id = rlkv<index> only when RLKV_TTFT_FEED is set. The bound had no input and the
        arm was INVALID after 2 hours; the gate must catch it at the first milestone."""
        fb = "RLKV: WAIT RULE RANDOMISED COUNTERFACTUAL ACTIVE (T37b: 20% of priced sticky decisions flipped at random, seed 43)\n"
        text = CFG_L + WAIT_B + fb + tier(wait_decisions=300, wait_defer=150, wait_fetch=150, wait_prefill_us_per_token=300, wait_svc_mbps=900, wait_flipped=60)
        v, lines = judge_with_declog("flip_x", text, 300, JOINABLE)
        self.assertEqual(v, "PASS", "\n".join(lines)); self.assertIn("decision log joinable: 40", "\n".join(lines))
        v, lines = judge_with_declog("flip_x", text, 300, HASHES)
        self.assertEqual(v, "FAIL"); self.assertIn("RLKV_TTFT_FEED", "\n".join(lines))
        v, lines = judge_with_declog("flip_x", text, 300, None)
        self.assertEqual(v, "FAIL"); self.assertIn("decision log missing", "\n".join(lines))

    def test_flip_arm_must_flip_and_near_its_share(self):
        # T37b: the counterfactual switch is a treatment; an inert switch (wait_flipped=0) is a bad arm at minute five
        fb = "RLKV: WAIT RULE RANDOMISED COUNTERFACTUAL ACTIVE (T37b: 10% of priced sticky decisions flipped at random, seed 43)\n"
        good = CFG_L + WAIT_B + fb + tier(wait_decisions=800, wait_defer=400, wait_fetch=400, wait_prefill_us_per_token=300, wait_svc_mbps=900, wait_flipped=80)
        self.assertEqual(judge_with_declog("flip_w7l", good, 1500, JOINABLE)[0], "PASS")
        inert = CFG_L + WAIT_B + fb + tier(wait_decisions=150, wait_defer=75, wait_fetch=75, wait_prefill_us_per_token=300, wait_svc_mbps=900)
        v, lines = judge_with_declog("flip_w7l", inert, 300, JOINABLE); self.assertEqual(v, "FAIL"); self.assertIn("wait_flipped=0", "\n".join(lines))
        skew = CFG_L + WAIT_B + fb + tier(wait_decisions=800, wait_defer=400, wait_fetch=400, wait_prefill_us_per_token=300, wait_svc_mbps=900, wait_flipped=400)
        v, lines = judge_with_declog("flip_w7l", skew, 1500, JOINABLE); self.assertEqual(v, "FAIL"); self.assertIn("flip share", "\n".join(lines))
        self.assertEqual(judge_with_declog("flip_w7l", skew, 300, JOINABLE)[0], "PASS", "the share is judged at 1500")



class GpuPrefixCacheArms(unittest.TestCase):
    """T147 (10-08): vLLM's own GPU prefix cache is the treatment, keyed on vLLM's config line (enable_prefix_caching=True /
    False), never on the arm's name. By 300 requests an ON arm must have served some prefix tokens (vLLM's own hit rate above 0)
    and an OFF arm must report 0.0 %. Both arms run LMCache at its never-load bound (T146's arm), so the never-load checks apply."""
    G = "RLKV: LMCACHE EVICTION CRASH GUARD ACTIVE (LocalDiskBackend.remove swallows a missing file)\n"
    NEVER = "'min_retrieve_tokens': 8192\nmax_model_len=8192\n"
    SKIP = "(EngineCore pid=1) LMCache hit tokens: 6656, but need to load: 6656 < min_retrieve 8192\n"

    def body(self, on, rate):
        hits = "".join(LMCacheArms.REQ % (i, 6656 if i % 2 else 0, 0) for i in range(300))
        cfg = f"enable_prefix_caching={'True' if on else 'False'}\n"
        rates = "".join(f"Prefix cache hit rate: {r}%\n" for r in (0.0, rate))
        return self.G + self.NEVER + cfg + hits + self.SKIP * 150 + rates

    def test_an_on_arm_must_hit_and_an_off_arm_must_not(self):
        self.assertEqual(effect_gate.judge("lm_v1lg1_s1b4", self.body(True, 48.7), 300, lmcache=True)[0], "PASS")
        self.assertEqual(effect_gate.judge("lm_v1lg0_s1b4", self.body(False, 0.0), 300, lmcache=True)[0], "PASS")
        v, lines = effect_gate.judge("lm_v1lg1_s1b4", self.body(True, 0.0), 300, lmcache=True)
        self.assertEqual(v, "FAIL"); self.assertIn("the cache served nothing", "\n".join(lines))
        v, lines = effect_gate.judge("lm_v1lg0_s1b4", self.body(False, 3.3), 300, lmcache=True)
        self.assertEqual(v, "FAIL"); self.assertIn("must report 0.0%", "\n".join(lines))

    def test_the_check_keys_on_vllms_config_line_not_the_name(self):
        text = self.body(True, 48.7).replace("enable_prefix_caching=True\n", "")
        lines = "\n".join(effect_gate.judge("lm_v1lg1_s1b4", text, 300, lmcache=True)[1])
        self.assertNotIn("GPU prefix cache", lines, "no config line, no check -- an arm is what vLLM says it is, not what it is named")

    def test_not_judged_before_300(self):
        lines = "\n".join(effect_gate.judge("lm_v1lg0_s1b4", self.body(False, 3.3), 200, lmcache=True)[1])
        self.assertNotIn("GPU prefix cache", lines)


class TimeoutModeDefer(unittest.TestCase):
    """10-21 (T181 q9's lt arm, ended by the gate at 300 requests with 0 deferred of 159 consulted, 117 past the timeout): SGLang's
    fixed timeout seldom defers at B = 4 -- most waits already exceed it at admission. The gate judges the timeout mode by
    'resolved an admission' (deferred, or past the timeout at admission); the measured mode still by 'deferred'."""
    BASE = ("RLKV: SCHED RULE ACTIVE\nRLKV: PREFETCH AT ARRIVAL ACTIVE\nRLKV: PREFETCH DEFER ACTIVE mode={mode} -- x\n"
            "RLKV-DEFER-STATS df_on=1 df_checked=159 df_deferred_reqs={dr} df_defer_steps={dr} df_end_none=42 df_end_ready=0 df_end_bar=0 "
            "df_end_cap=0 df_end_timeout={to} df_end_no_estimate=0 df_end_no_record=0 df_defer_ms_sum=0 df_defer_ms_max=0 df_errors=0\n")

    def _defer_line(self, mode, dr, to):
        _, lines = effect_gate.judge("lm_x9lt_s8b4", self.BASE.format(mode=mode, dr=dr, to=to), 300, lmcache=True)
        hits = [l for l in lines if "resolved admissions" in l or "the defer deferred" in l]
        self.assertEqual(len(hits), 1, lines)
        return hits[0].strip()

    def test_the_timeout_mode_passes_with_no_deferral_when_admissions_were_past_the_timeout(self):
        line = self._defer_line("timeout", 0, 117)
        self.assertTrue(line.startswith("PASS"), line); self.assertIn("past the timeout at admission 117", line)

    def test_the_timeout_mode_fails_when_nothing_was_resolved(self):
        self.assertTrue(self._defer_line("timeout", 0, 0).startswith("FAIL"))

    def test_the_measured_mode_still_requires_a_deferral(self):
        self.assertTrue(self._defer_line("measured", 0, 117).startswith("FAIL"))
        self.assertTrue(self._defer_line("measured", 3, 0).startswith("PASS"))
