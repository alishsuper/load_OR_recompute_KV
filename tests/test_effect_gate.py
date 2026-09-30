"""tools/effect_gate.py (2026-09-06): verify-by-effect at minute five. Each failure class of the week has a case."""
import os
import sys
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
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


if __name__ == "__main__":
    unittest.main()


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


class RunnersCarryTheGate(unittest.TestCase):
    """Every runner that starts an engine calls the effect gate at 300/1500 requests and never retries an effect failure."""
    VLLM = ["t30_wait_rule", "t24_hybrid", "t36_admission_attest", "t41_mtds_rule", "t47_gate_vs_wait", "t34b_qwen_quad", "t34a_crucial_rerun", "t29_cap_sweep"]
    LMC = ["t46_lmcache_wait", "t44_lmcache_rule", "t34a_crucial_rerun"]

    def test_vllm_runners(self):
        for n in self.VLLM:
            b = open(os.path.join(REPO, "scripts", n + ".sh")).read()
            self.assertIn('tools/effect_gate.py "$ARM" --at "$E"', b, n)
            # 09-07: the list repeats past 1,500 (see tests/test_lmcache_runner_effect_gate.py::VllmTierRunnersRepeatToo)
            self.assertIn('for E in 300 1500 $(seq 2100 600 4800); do', b, n)
            self.assertIn('touch "$ABORT" "logs/.effect_fail_${ARM}"; pkill -TERM -f "${B}ient.py"; break 2; fi', b, n)
            self.assertIn('[ -f "logs/.effect_fail_${ARM}" ] && { say "$ARM EFFECT GATE FAILED -- not retried"', b, n)
            self.assertIn('"$ABORT" "logs/.effect_fail_${ARM}"; : > "$WAITS"', b, n)

    def test_lmcache_runners_gate_and_capacity(self):
        for n in self.LMC:
            b = open(os.path.join(REPO, "scripts", n + ".sh")).read()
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

