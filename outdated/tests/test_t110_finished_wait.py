"""T110 (2026-09-21): THE WAIT MEASURED FROM FINISHED LOADS -- the estimator fix T108 called for -- run against the fixed threshold.

T108: LMCache's own min_retrieve_tokens=4096 beat our rule on Llama-2 by 2,248 +/- 122 ms. The rule priced bytes in flight, loaded
561 of 569 priced hits, and LMCache's own timing said those one-document loads took 2.0 s against 1.0 s to recompute. The wait a
load suffers (behind writes, behind the other rank, inside LMCache) is not in "bytes in flight".

What is pinned here:
  * the fix is OFF by default, and then the hook prices exactly as every banked arm did;
  * a finished load's wait is its wall time minus its own disk bytes / the service rate, never negative, kept as an EMA;
  * a load served from DRAM (no disk bytes) and overlapping loads are counted, never sampled;
  * the price is the LARGER of the two (finished-load wait, bytes in flight), so the fix can only add declines;
  * a hit declined on the finished-load wait is still probed when the rate is stale (T109), and the admission gate is told the
    PRICED sign;
  * on the REAL LMCacheEngine the whole load is timed, the engine's own return value passes through, an exception in the load
    still closes the sample, and the banners say ACTIVE / INERT;
  * the effect gate fails an arm whose finished-load counters never move, and an INERT banner; a never-load threshold arm is
    judged as never-load; the runner, the analysis and the launcher are pinned further down.
"""
import json
import os
import subprocess
import sys
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
sys.path.insert(0, os.path.join(REPO, "tests"))
from test_t102_gated_admission import GATED, PY, WAIT, drive  # noqa: E402
from test_t109_probe import AGE  # noqa: E402

FIN = dict(WAIT, RLKV_LMCACHE_WAIT_FINISHED="1")
LOAD = ("def load(wall, reads=1):\n"
        "    G._fin_begin()\n"
        "    for _ in range(reads): rate()\n"                                  # 64 MiB at ~1 GB/s inside the load
        "    G._fin_end(wall)\n")


class TheEstimator(unittest.TestCase):
    def test_off_by_default_a_slow_finished_load_changes_no_price(self):
        o = drive(WAIT, LOAD + "rate(); load(5.0); win(3)\n")
        self.assertEqual((o["stats"]["wait_fetch"], o["stats"]["wait_defer"], o["stats"]["wait_fin_priced"]), (3, 0, 0))
        self.assertEqual(o["stats"]["wait_fin_on"], 0)

    def test_a_slow_finished_load_makes_the_next_hit_lose(self):
        o = drive(FIN, LOAD + "rate(); load(5.0); win(3)\n")                    # 'win' = a 1 MiB hit on an idle tier: 77 ms to recompute
        s = o["stats"]
        self.assertEqual((s["wait_defer"], s["wait_fetch"], s["wait_fin_priced"], s["wait_fin_samples"]), (3, 0, 3, 1))
        self.assertAlmostEqual(s["wait_fin_wait_ms"], 5000 - 64, delta=3)       # wall - 64 MiB / (64 MiB / 0.064 s)
        self.assertEqual(s["wait_fin_last_wall_ms"], 5000)

    def test_a_load_that_took_only_its_transfer_time_has_no_wait_and_the_hit_still_loads(self):
        o = drive(FIN, LOAD + "rate(); load(0.064); load(0.010); win(3)\n")     # the second is faster than the rate says: clamp at zero
        s = o["stats"]
        self.assertEqual((s["wait_fetch"], s["wait_defer"], s["wait_fin_samples"]), (3, 0, 2))
        self.assertEqual(s["wait_fin_wait_ms"], 0)

    def test_the_wait_is_an_ema_like_the_rate(self):
        o = drive(FIN, LOAD + "rate(); load(1.064); load(0.064)\n")
        self.assertAlmostEqual(o["stats"]["wait_fin_wait_ms"], 900, delta=3)    # 0.9 x 1.0 s + 0.1 x 0

    def test_a_load_with_no_disk_bytes_is_not_a_sample_of_the_disk_wait(self):
        o = drive(FIN, LOAD + "rate(); load(3.0, reads=0); win(2)\n")
        s = o["stats"]
        self.assertEqual((s["wait_fin_samples"], s["wait_fin_no_disk"], s["wait_fetch"]), (0, 1, 2))

    def test_overlapping_loads_are_counted_and_not_sampled(self):
        o = drive(FIN, "rate(); G._fin_begin(); G._fin_begin(); rate(); G._fin_end(4.0); G._fin_end(4.0); win(2)\n")
        s = o["stats"]
        self.assertEqual((s["wait_fin_samples"], s["wait_fin_overlap"], s["wait_fetch"]), (0, 1, 2))

    def test_before_the_first_finished_load_the_price_is_bytes_in_flight(self):
        o = drive(FIN, "rate(); lose(2); win(2)\n")
        s = o["stats"]
        self.assertEqual((s["wait_defer"], s["wait_fetch"], s["wait_fin_priced"]), (2, 2, 0))

    def test_the_larger_price_decides_so_the_fix_can_only_add_declines(self):
        o = drive(FIN, LOAD + "rate(); load(0.064); lose(3)\n")                 # no measured wait, 8 GiB in flight: bytes in flight decide
        s = o["stats"]
        self.assertEqual((s["wait_defer"], s["wait_fin_priced"]), (3, 0))

    def test_a_hit_declined_on_the_finished_wait_is_still_probed_when_the_rate_is_stale(self):
        o = drive(dict(FIN, RLKV_LMCACHE_WAIT_PROBE_STALE_S="60"), AGE + LOAD + "rate(); load(5.0); age(); win(3)\n")
        s = o["stats"]
        self.assertEqual((s["wait_probe"], s["wait_fetch"], s["wait_defer"]), (1, 1, 2))

    def test_the_admission_gate_is_told_the_sign_priced_with_the_finished_wait(self):
        o = drive(dict(GATED, RLKV_LMCACHE_WAIT_FINISHED="1"), LOAD + "rate(); load(5.0); win(4)\n")
        self.assertEqual((o["stats"]["admit_gate_shadow"], o["stats"]["admit_gate_lose"]), (4, 4))


REAL = r'''
import json, os, sys, time
sys.path.insert(0, os.path.join(os.getcwd(), "lmcache_hook"))
for k, v in (("RLKV_LMCACHE_GATE_BYTES", str(256 * 1024 ** 2)), ("RLKV_LMCACHE_GATE_MODE", os.environ.get("T110_MODE", "wait")),
             ("RLKV_LMCACHE_PREFILL_US_PER_TOKEN", "300"), ("RLKV_LMCACHE_GATE_STATS_PERIOD_S", "0"),
             ("RLKV_LMCACHE_WAIT_FINISHED", os.environ.get("T110_FIN", "1"))):
    os.environ[k] = v
import logging; logging.disable(logging.CRITICAL)
from lmcache.v1.cache_engine import LMCacheEngine
import rlkv_lmcache_gate as g
def fake_retrieve(self, tokens, mask=None, **kwargs):                         # stands in for LMCache's own retrieve
    if kwargs.get("boom"): raise RuntimeError("boom")
    g._lock.acquire(); g._note_service(64 * 1024 ** 2, 0.064); g._lock.release()   # one disk read inside the load
    time.sleep(0.25)
    return ("mask", len(tokens), mask)
LMCacheEngine.retrieve = fake_retrieve
msgs = []; g._emit = lambda m: msgs.append(m)
assert g.install(), "install() returned False"
e = object.__new__(LMCacheEngine)
out = {"timed": bool(LMCacheEngine.__dict__.get("_rlkv_fin_timed", False)), "wrapped": LMCacheEngine.retrieve is not fake_retrieve}
out["ret"] = list(e.retrieve([1, 2, 3], mask="m"))
try:
    e.retrieve([1], boom=True)
except RuntimeError:
    out["raised"] = True
out["depth"] = g._fin["depth"]
out["stats"] = {k: v for k, v in g.stats.items() if k.startswith("wait_fin")}
out["banners"] = [m[:70] for m in msgs if m.startswith("RLKV: ")]
print(json.dumps(out))
'''


@unittest.skipUnless(os.path.exists(PY), "LMCache venv not present")
class OnTheRealEngineClass(unittest.TestCase):
    def _run(self, fin="1", mode="wait"):
        r = subprocess.run([PY, "-c", REAL], cwd=REPO, capture_output=True, text=True, timeout=240, env=dict(os.environ, T110_FIN=fin, T110_MODE=mode))
        self.assertEqual(r.returncode, 0, r.stderr[-2000:])
        return json.loads(r.stdout.strip().splitlines()[-1])

    def test_the_whole_load_is_timed_and_lmcaches_own_return_value_passes_through(self):
        out = self._run()
        self.assertTrue(out["timed"] and out["wrapped"])
        self.assertEqual(out["ret"], ["mask", 3, "m"])
        s = out["stats"]
        self.assertEqual(s["wait_fin_samples"], 1)
        self.assertGreaterEqual(s["wait_fin_last_wall_ms"], 250); self.assertGreaterEqual(s["wait_fin_wait_ms"], 150)
        self.assertIn("FINISHED-LOAD WAIT ACTIVE", " | ".join(out["banners"]))

    def test_a_load_that_raises_still_closes_its_sample(self):
        out = self._run()
        self.assertTrue(out.get("raised")); self.assertEqual(out["depth"], 0)
        self.assertEqual(out["stats"]["wait_fin_no_disk"], 1)

    def test_with_the_flag_off_the_engine_class_is_untouched(self):
        out = self._run(fin="0")
        self.assertFalse(out["timed"]); self.assertFalse(out["wrapped"])
        self.assertEqual(out["stats"]["wait_fin_samples"], 0)
        self.assertNotIn("FINISHED-LOAD", " | ".join(out["banners"]))

    def test_the_flag_without_the_wait_rule_says_inert(self):
        out = self._run(mode="fixed")
        self.assertFalse(out["timed"])
        self.assertIn("FINISHED-LOAD WAIT INERT", " | ".join(out["banners"]))


    def test_lmcache_still_has_the_method_we_time_with_the_signature_we_forward(self):
        """Contract: the hook wraps LMCacheEngine.retrieve(self, tokens, mask=None, **kwargs) and forwards *args/**kwargs."""
        code = ("import logging; logging.disable(logging.CRITICAL); import inspect, json\n"
                "from lmcache.v1.cache_engine import LMCacheEngine\n"
                "print(json.dumps(list(inspect.signature(LMCacheEngine.retrieve).parameters)))\n")
        r = subprocess.run([PY, "-c", code], cwd=REPO, capture_output=True, text=True, timeout=240,
                           env={k: v for k, v in os.environ.items() if k != "PYTHONPATH"})
        self.assertEqual(r.returncode, 0, r.stderr[-1500:])
        self.assertEqual(json.loads(r.stdout.strip().splitlines()[-1])[:3], ["self", "tokens", "mask"])


import effect_gate  # noqa: E402
import t110_analysis as t10  # noqa: E402

G_ = "RLKV: LMCACHE EVICTION CRASH GUARD ACTIVE (LocalDiskBackend.remove swallows a missing file)\n"
WB = "RLKV: LMCACHE CONGESTION GATE ACTIVE (cap 268 MB)\nRLKV: LMCACHE WAIT RULE ACTIVE (decline ...)\nRLKV: LMCACHE WAIT RULE PROBE ACTIVE (T109 ...)\n"
FB = "RLKV: LMCACHE WAIT RULE FINISHED-LOAD WAIT ACTIVE (T110 ...)\n"
HITS = "".join("(EngineCore pid=1) LMCache INFO: Reqid: cmpl-%d, Total tokens 6770, Inference Engine computed tokens: 0, LMCache hit tokens: 3328, need to load: 3328\n" % i for i in range(300))
SKIPS = "".join("(EngineCore pid=1) LMCache INFO: Reqid: cmpl-%d, Total tokens 6770, LMCache hit tokens: 3328, but need to load: 3328 < min_retrieve 8192, skip retrieve\n" % i for i in range(300))
CTX = "(APIServer pid=1) non-default args: {'max_model_len': 8192, 'tensor_parallel_size': 2}\n"


def st_line(**kv):
    base = dict(gate_calls=500, wait_decisions=300, wait_defer=250, wait_fetch=50, wait_svc_mbps=2400, wait_probe=4, wait_probe_stale_s=60,
                wait_rate_age_s=3, wait_fin_on=1, wait_fin_samples=60, wait_fin_wait_ms=1700, wait_fin_priced=240, wait_fin_overlap=0, wait_fin_no_disk=9)
    base.update(kv)
    return "(Worker_TP0 pid=1) RLKV-LMCACHE gate stats: " + " ".join(f"{k}={v}" for k, v in base.items()) + "\n"


class EffectGate(unittest.TestCase):
    def test_an_arm_that_samples_finished_loads_passes_and_says_what_it_measured(self):
        v, lines = effect_gate.judge("lm_f1l_fin", G_ + WB + FB + HITS + st_line(), 300, lmcache=True)
        self.assertEqual(v, "PASS", "\n".join(lines)); self.assertIn("wait_fin_samples=60", "\n".join(lines)); self.assertIn("1700 ms", "\n".join(lines))

    def test_an_arm_that_never_times_a_load_is_t108s_rule_under_a_new_name(self):
        v, lines = effect_gate.judge("lm_f1l_fin", G_ + WB + FB + HITS + st_line(wait_fin_samples=0, wait_fin_priced=0, wait_fin_wait_ms=0), 300, lmcache=True)
        self.assertEqual(v, "FAIL"); self.assertIn("prices bytes in flight under this name", "\n".join(lines))

    def test_it_is_judged_from_300_requests_not_before(self):
        v, _ = effect_gate.judge("lm_f1l_fin", G_ + WB + FB + HITS + st_line(wait_fin_samples=0), 100, lmcache=True)
        self.assertEqual(v, "PASS")

    def test_the_inert_banner_fails_the_arm(self):
        inert = G_ + WB + "RLKV: LMCACHE WAIT RULE FINISHED-LOAD WAIT INERT (needs ...)\n" + HITS + st_line(wait_fin_samples=0)
        self.assertEqual(effect_gate.judge("lm_x", inert, 300, lmcache=True)[0], "FAIL")

    def test_the_check_is_keyed_on_the_banner_so_t108s_and_t109s_arms_are_untouched(self):
        v, lines = effect_gate.judge("lm_k1l_wait", G_ + WB + HITS + st_line(wait_fin_on=0, wait_fin_samples=0, wait_fin_priced=0), 900, lmcache=True)
        self.assertEqual(v, "PASS", "\n".join(lines)); self.assertNotIn("finished-load", "\n".join(lines))

    def test_a_threshold_at_the_context_length_is_judged_as_never_load(self):
        never = G_ + CTX + "LMCache INFO: Creating LMCacheEngine with config: {'chunk_size': 256, 'min_retrieve_tokens': 8192}\n" + SKIPS
        v, lines = effect_gate.judge("lm_f1l_never", never, 300, lmcache=True)
        self.assertEqual(v, "PASS", "\n".join(lines)); self.assertIn("NEVER-LOAD arm", "\n".join(lines))
        v, lines = effect_gate.judge("lm_f1l_never", never + HITS, 300, lmcache=True)
        self.assertEqual(v, "FAIL"); self.assertIn("it LOADED", "\n".join(lines))

    def test_a_threshold_below_the_context_is_still_judged_as_t108_judged_it(self):
        k = G_ + CTX + "LMCache INFO: Creating LMCacheEngine with config: {'chunk_size': 256, 'min_retrieve_tokens': 4096}\n" + SKIPS.replace("8192", "4096")
        self.assertEqual(effect_gate.judge("lm_f1l_minret", k, 300, lmcache=True)[0], "FAIL", "K=4096 that skips every hit is never-fetch under a new name")
        self.assertEqual(effect_gate.judge("lm_f1l_minret", k + HITS, 300, lmcache=True)[0], "PASS")


class Analysis(unittest.TestCase):
    def test_a_tie_on_llama_and_silence_on_qwen_is_the_registered_pass(self):
        v, msg = t10.verdict_a(+120.0, +1.1, +14.0, +1.2)
        self.assertEqual(v, "PASS"); self.assertIn("ties", msg); self.assertIn("+1,625", msg)
        self.assertIn("BEATS", t10.verdict_a(-420.0, -4.0, -5.0, -0.4)[1])

    def test_the_fixed_threshold_still_winning_is_a_fail_and_so_is_a_cost_on_qwen(self):
        self.assertEqual(t10.verdict_a(+900.0, +8.0, +10.0, +0.9)[0], "FAIL")
        v, msg = t10.verdict_a(+50.0, +0.5, +240.0, +6.0)
        self.assertEqual(v, "FAIL"); self.assertIn("costs where reads win", msg)

    def test_over_the_band_without_significance_is_inconclusive_with_the_half_named(self):
        v, msg = t10.verdict_a(+380.0, +1.9, +20.0, +1.0)
        self.assertEqual(v, "INCONCLUSIVE"); self.assertIn("Llama-2", msg)
        v, msg = t10.verdict_a(+100.0, +1.0, -160.0, -4.0)                      # faster on Qwen than as shipped: outside the band, not a fail
        self.assertEqual(v, "INCONCLUSIVE"); self.assertIn("Qwen", msg)

    def test_an_arm_that_never_priced_with_a_finished_load_is_invalid_whatever_its_ttft(self):
        ok, why = t10.valid(st_line(wait_fin_priced=0), st_line())
        self.assertFalse(ok); self.assertIn("no hit was ever priced", why)
        self.assertEqual(t10.verdict_a(-500.0, -5.0, 0.0, 0.0, ok, why)[0], "INVALID")
        self.assertFalse(t10.valid(st_line(), st_line(wait_fin_samples=0))[0])
        self.assertTrue(t10.valid(st_line(), st_line(wait_fin_priced=0))[0], "Qwen is EXPECTED to price nothing with a wait of zero")

    def test_a_counter_is_the_maximum_over_ranks(self):
        self.assertEqual(t10.counter(st_line(wait_defer=7) + st_line(wait_defer=250) + st_line(wait_defer=9), "wait_defer"), 250)
        self.assertEqual(t10.counter("", "wait_defer"), 0)


def _read(rel):
    with open(os.path.join(REPO, rel)) as fh:
        return fh.read()


class RunnerAndLauncher(unittest.TestCase):
    R, L = "scripts/t110_finished_wait.sh", "scripts/gated_t110_launch.sh"

    def test_the_machinery_is_t108s_verbatim(self):
        def mach(text, end):
            a = text.index('Q=0\nsay "waiting for 5 quiet minutes (no engine)"\n'); return text[a:text.index(end, a)]
        ours = mach(_read(self.R), '\nif [ "$T110_MODE" = A ]; then\n  phase_llama')
        theirs = mach(_read("scripts/t108_length_threshold.sh"), "\nphase_llama\nlm_run ${LMP}l_cpuonly")
        self.assertEqual(ours.replace("rlkv-t110-", "rlkv-t108-").rstrip("\n"), theirs.rstrip("\n"))

    def test_the_corrected_arm_is_t108s_rule_env_plus_the_probe_plus_the_one_new_flag(self):
        t = _read(self.R)
        self.assertIn('FIN_ENV_L="$WAIT_ENV_L RLKV_LMCACHE_WAIT_PROBE_STALE_S=$PROBE_S RLKV_LMCACHE_WAIT_FINISHED=1"', t)
        self.assertIn('FIN_ENV_Q="$WAIT_ENV_Q RLKV_LMCACHE_WAIT_PROBE_STALE_S=$PROBE_S RLKV_LMCACHE_WAIT_FINISHED=1"', t)
        t108 = _read("scripts/t108_length_threshold.sh")
        line = [x for x in t108.splitlines() if x.startswith("WAIT_ENV_L=")][0].split("#")[0].strip()
        self.assertIn(line, t, "the Llama rule env is T108's, byte for byte")
        self.assertIn("PREFILL_US_Q=240", t); self.assertIn("PROBE_S=60", t)

    def test_control_first_in_each_pair_and_mode_b_carries_no_code_of_ours(self):
        t = _read(self.R)
        order = [t.index(x) for x in ('lm_run ${LMP}l_minret    1 "$MINRET_ENV"\n  lm_run ${LMP}l_fin', 'lm_run ${LMP}q_disk      1 "$CTRL_ENV"\n  lm_run ${LMP}q_fin')]
        self.assertEqual(order, sorted(order))
        b = t[t.index("else\n  phase_llama"):t.index("# ---------------------------------------------------------------- verify-by-effect")]
        self.assertIn('lm_run ${LMP}l_never     1 "$NEVER_ENV"', b); self.assertNotIn("RLKV_", b); self.assertNotIn("FIN_ENV", b)
        self.assertIn('NEVER_ENV="LMCACHE_MIN_RETRIEVE_TOKENS=$NEVER_TOKENS"', t); self.assertIn("NEVER_TOKENS=8192", t); self.assertIn("--max-model-len 8192", t)

    def test_the_preflight_demands_the_new_counters_and_that_t108s_env_lacks_them(self):
        t = _read(self.R)
        pre = t[t.index("PRE_OK=1"):t.index('say "treatment preflight:')]
        for c in ("wait_probe", "wait_fin_samples", "wait_fin_priced"):
            self.assertIn(f"--expect {c}", pre)
        self.assertRegex(pre, r'--env "\$WAIT_ENV_L" \\\n\s+--expect wait_fin_samples[^\n]*>> \$LOG 2>&1 && PRE_OK=0')
        self.assertLess(t.index('FIN_ENV_Q="'), t.index("PRE_OK=1"), "the envs are defined before the preflight reads them")

    def test_neither_script_names_an_engine_or_a_client_in_full(self):
        for rel in (self.R, self.L):
            t = _read(rel)
            for word in ("vllm" + " serve", "bench_" + "client"):
                self.assertNotIn(word, t, f"{rel}: a pattern kill would match this file")

    def test_the_launcher_waits_for_t109_proves_the_patch_and_is_not_named_like_a_runner(self):
        t = _read(self.L)
        self.assertIn('until grep -qE "=== T109 (COMPLETE|FAILED|NOT RUN)" "$PREV"', t)
        self.assertIn("PREV=$MAIN/logs/t109_gated_probe_llama_chain.log", t)
        for m in ("tests.test_t110_finished_wait", "tests.test_provenance_covers_tier", "tests.test_lmcache_hook_real", "tests.test_effect_gate"):
            self.assertIn(m, t)
        for stop in ("logs/ARM_ALERT", "logs/DRIVE_HOLD", "logs/T110_HOLD"):
            self.assertIn(f"[ -e {stop} ] && stop", t)
        self.assertIn("revert; stop", t); self.assertIn("tools/chain_gate.sh scripts/t110_finished_wait.sh", t)
        self.assertNotRegex(os.path.basename(self.L), r"^t[0-9]")

    def _mode(self, chain_log, force=False):
        import tempfile
        t = _read(self.L)
        block = t[t.index("# 0. the mode"):t.index('say "mode $MODE')]
        with tempfile.TemporaryDirectory() as d:
            os.makedirs(os.path.join(d, "logs"))
            with open(os.path.join(d, "prev.log"), "w") as fh:
                fh.write(chain_log)
            if force:
                open(os.path.join(d, "logs", "T110_FORCE_B"), "w").close()
            r = subprocess.run(["bash", "-c", f'PREV=prev.log\n{block}\necho "MODE=$MODE"'], cwd=d, capture_output=True, text=True, timeout=30)
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout.strip().splitlines()[-1]

    def test_mode_a_needs_the_probe_arm_to_have_passed_every_gate_it_reached(self):
        good = "EFFECT GATE lm_g3l_probe at 300 requests: PASS\nEFFECT GATE lm_g3l_probe at 600 requests: PASS\nARM VERDICT lm_g3l_probe: PASS\n"
        self.assertEqual(self._mode(good), "MODE=A")
        self.assertEqual(self._mode(good, force=True), "MODE=B")
        self.assertEqual(self._mode(good + "03:01:00   EFFECT GATE FAILED on lm_g3l_probe at 600 requests -- ending the arm (no retry)\n"), "MODE=B")
        self.assertEqual(self._mode(good.replace("at 600 requests: PASS", "at 600 requests: FAIL")), "MODE=B")
        self.assertEqual(self._mode("EFFECT GATE lm_g3l_probe at 300 requests: PASS\nARM VERDICT lm_g3l_probe: VOID\n"), "MODE=B")
        self.assertEqual(self._mode("EFFECT GATE lm_g3l_cpuonly at 300 requests: PASS\nARM VERDICT lm_g3l_cpuonly: PASS\n"), "MODE=B", "another arm's gates are not the probe's")
        self.assertEqual(self._mode(""), "MODE=B")


if __name__ == "__main__":
    unittest.main()
