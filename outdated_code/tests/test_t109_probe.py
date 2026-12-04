"""T109 (2026-09-20): the BOUNDED PROBE and the SKIP-EXISTING PUT -- the two fixes T107 called for -- and the third Llama run.

T107 validated one-latch-per-engine and then showed why the write saving did not follow: the fetch rule took ONE sample (201 MB/s,
13 reads against the opening write burst), declined 215 of the next 216 priced hits and never measured again; and every declined
hit was recomputed, re-offered and written again (15,617 of 24,949 offers stored, 2,105 GB).

What is pinned here:
  * both fixes are OFF by default, and then the hook behaves exactly as every banked arm did;
  * the probe fires only when the rule would DECLINE and the held rate is at least the window old; at most once per wall-clock
    slot; a fresh rate or a cold start never probes;
  * the slot is WALL-CLOCK, so tensor-parallel ranks -- which do not talk -- probe the same hit;
  * a probe fetches a hit PRICED to lose, and the admission gate is still told it loses (the probe must not bias the latch);
  * on the REAL LocalDiskBackend a put whose key is already held is dropped, a new key still reaches LMCache's own submit,
    and the banners say which fixes are active;
  * the effect gate fails a probe arm that declines and never probes (T107 again), and an INERT probe;
  * the runner adds ONE fix per arm, its preflight demands the probe fire and T107's env NOT probe; the launcher is the proven one.
"""
import contextlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _here_or_outdated(*parts):          # 11-01: the work before T108 moved under outdated_code/, same paths below it
    p = os.path.join(REPO, *parts)
    return p if os.path.exists(p) else os.path.join(REPO, "outdated_code", *parts)
sys.path.insert(0, os.path.join(REPO, "tools"))
sys.path.insert(0, os.path.join(REPO, "tests"))
import effect_gate  # noqa: E402
import t109_analysis as t9  # noqa: E402
from test_gated_admission import BAN, GATED, G_, HIT, PY, WAIT, drive  # noqa: E402

PROBE = dict(WAIT, RLKV_LMCACHE_WAIT_PROBE_STALE_S="60")
AGE = ("import time as _t\n"
       "if _t.time() % G.WAIT_PROBE_S > G.WAIT_PROBE_S - 3 if G.WAIT_PROBE_S else False: _t.sleep(3.5)\n"      # never straddle a slot boundary
       "def age(): G._svc_last_sample = _t.monotonic() - 10 * max(G.WAIT_PROBE_S, 60)\n")


class Probe(unittest.TestCase):
    def test_off_by_default_an_aged_rate_changes_nothing(self):
        o = drive(WAIT, AGE + "rate(); age(); lose(5)\n")
        self.assertEqual((o["stats"]["wait_probe"], o["stats"]["wait_defer"], o["stats"]["wait_fetch"]), (0, 5, 0))
        self.assertEqual(o["stats"]["wait_probe_stale_s"], 0)

    def test_an_aged_rate_is_probed_once_and_the_slot_is_then_spent(self):
        o = drive(PROBE, AGE + "rate(); age(); lose(3)\n")
        self.assertEqual((o["stats"]["wait_probe"], o["stats"]["wait_fetch"], o["stats"]["wait_defer"]), (1, 1, 2),
                         "one possibly-losing load per window, not one per hit")
        self.assertGreaterEqual(o["stats"]["wait_rate_age_s"], 600)

    def test_a_fresh_rate_is_never_probed_and_a_cold_start_is_a_cold_fetch_not_a_probe(self):
        o = drive(PROBE, AGE + "rate(); lose(4)\n")
        self.assertEqual((o["stats"]["wait_probe"], o["stats"]["wait_defer"]), (0, 4))
        o = drive(PROBE, AGE + "lose(2)\n")                                     # no rate at all yet
        self.assertEqual(o["stats"]["wait_probe"], 0); self.assertEqual(o["stats"]["wait_cold_fetch"], 2)

    def test_a_hit_that_wins_is_not_a_probe(self):
        o = drive(PROBE, AGE + "rate(); age(); win(3)\n")
        self.assertEqual((o["stats"]["wait_probe"], o["stats"]["wait_fetch"]), (0, 3), "the probe acts only where the rule would decline")

    def test_the_next_slot_allows_the_next_probe(self):
        o = drive(PROBE, AGE + "rate(); age(); lose(2)\nG._probe_slot -= 1; age(); lose(2)\n")
        self.assertEqual((o["stats"]["wait_probe"], o["stats"]["wait_defer"]), (2, 2))

    def test_the_slot_is_wall_clock_so_ranks_that_do_not_talk_probe_the_same_hit(self):
        body = AGE + "rate(); age(); lose(1)\nout['slot'] = G._probe_slot; out['now'] = int(_t.time() // G.WAIT_PROBE_S)\n"
        a, b = drive(PROBE, body), drive(PROBE, body)                           # two processes: two ranks
        for o in (a, b):
            self.assertEqual(o["stats"]["wait_probe"], 1); self.assertEqual(o["slot"], o["now"], "the slot is floor(wall clock / window), nothing per-process")

    def test_the_gate_is_told_the_priced_sign_not_the_probes_fetch(self):
        o = drive(dict(GATED, RLKV_LMCACHE_WAIT_PROBE_STALE_S="60"), AGE + "rate(); age(); lose(1)\n")
        self.assertEqual(o["stats"]["wait_probe"], 1)
        self.assertEqual((o["stats"]["admit_gate_shadow"], o["stats"]["admit_gate_lose"]), (1, 1), "a probe fetches a hit priced to LOSE: the latch must still see a loss")

    def test_a_probes_read_refreshes_the_rate_and_the_rule_resumes(self):
        o = drive(PROBE, AGE + "rate(); age(); lose(1)\n"
                  "for _ in range(13): G._note_service(64 * 1024 * 1024, 0.02)\n"          # the probe's 13 reads come back at ~3.2 GB/s
                  "out['age_after'] = _t.monotonic() - G._svc_last_sample; out['mbps'] = G.stats['wait_svc_mbps']\n")
        self.assertLess(o["age_after"], 5.0); self.assertGreater(o["mbps"], 2000, "thirteen reads move a 0.9/0.1 EMA most of the way")


REAL = r'''
import json, os, sys, threading, shutil, tempfile
sys.path.insert(0, os.path.join(os.getcwd(), "lmcache_hook"))
for k, v in (("RLKV_LMCACHE_GATE_BYTES", str(256 * 1024 ** 2)), ("RLKV_LMCACHE_GATE_MODE", "wait"), ("RLKV_LMCACHE_PREFILL_US_PER_TOKEN", "300"),
             ("RLKV_LMCACHE_GATE_STATS_PERIOD_S", "0"), ("RLKV_LMCACHE_ADMIT_MIN_TOUCH", "2"), ("RLKV_LMCACHE_ADMIT_GATED", "1"),
             ("RLKV_LMCACHE_WAIT_PROBE_STALE_S", "60"), ("RLKV_LMCACHE_SKIP_EXISTING_PUT", os.environ.get("T109_SKIP", "1"))):
    os.environ[k] = v
_latch_dir = os.environ["RLKV_LMCACHE_ADMIT_GATE_LATCH_DIR"] = tempfile.mkdtemp(prefix="rlkv_t109_smoke_")
import logging; logging.disable(logging.CRITICAL)
from lmcache.v1.storage_backend.local_disk_backend import LocalDiskBackend
stored = []
class MO:
    tensor = 1
    def get_physical_size(self): return 64 * 1024 ** 2
    def ref_count_up(self): pass
LocalDiskBackend.submit_put_task = lambda self, key, mo, on_complete_callback=None: stored.append(key)
import rlkv_lmcache_gate as g
msgs = []; g._emit = lambda m: msgs.append(m)
assert g.install(), "install() returned False"
class Meta:
    def __init__(self, size): self.size = size; self.pinned = 0
    def pin(self): self.pinned += 1
    def unpin(self): self.pinned -= 1
b = object.__new__(LocalDiskBackend); b.dict = {}; b.disk_lock = threading.Lock(); b.keys_in_request = []
for i in range(24): b.dict[f"k{i}"] = Meta(64 * 1024 ** 2)
LocalDiskBackend.submit_put_task(b, "k0", MO())            # already on disk: a re-offer after a declined hit
LocalDiskBackend.submit_put_task(b, "new", MO())           # not on disk: the gate is open, so LMCache's own submit gets it
shutil.rmtree(_latch_dir, ignore_errors=True)
print(json.dumps({"stored": stored, "skipped": g.stats["put_skip_existing"], "banners": [m[:60] for m in msgs if m.startswith("RLKV: ")]}))
'''


@unittest.skipUnless(os.path.exists(PY), "LMCache venv not present")
class OnTheRealClass(unittest.TestCase):
    def _run(self, skip):
        r = subprocess.run([PY, "-c", REAL], cwd=REPO, capture_output=True, text=True, timeout=180, env=dict(os.environ, T109_SKIP=skip))
        self.assertEqual(r.returncode, 0, r.stderr[-2000:])
        return json.loads(r.stdout.strip().splitlines()[-1])

    def test_a_put_for_a_key_already_on_disk_is_dropped_and_a_new_key_still_reaches_lmcache(self):
        out = self._run("1")
        self.assertEqual(out["stored"], ["new"]); self.assertEqual(out["skipped"], 1)
        joined = " | ".join(out["banners"])
        self.assertIn("LMCACHE WAIT RULE PROBE ACTIVE", joined); self.assertIn("LMCACHE SKIP-EXISTING PUT ACTIVE", joined)

    def test_with_the_flag_off_the_store_path_is_what_it_was(self):
        out = self._run("0")
        self.assertEqual(out["stored"], ["k0", "new"], "T107's behaviour: upstream skips only a put still in flight"); self.assertEqual(out["skipped"], 0)
        self.assertNotIn("SKIP-EXISTING", " | ".join(out["banners"]))


PROBE_BAN = "RLKV: LMCACHE WAIT RULE PROBE ACTIVE (T109 ...)\n"


def stats(**kv):
    base = dict(gate_calls=1500, wait_decisions=220, wait_defer=215, wait_fetch=5, wait_svc_mbps=201, admit_offers=9000, admit_declined=3000,
                admit_stored=6000, admit_gate_shadow=30, admit_gate_lose=30, admit_gate_latched=1, admit_gate_latched_at=30,
                admit_gate_shadow_after=185, admit_gate_lose_after=185, wait_probe=0, wait_probe_stale_s=60, wait_rate_age_s=1500, put_skip_existing=0)
    base.update(kv)
    return "(Worker_TP0 pid=10) [2026-09-20 18:40:00,000] LMCache WARNING: RLKV-LMCACHE gate stats: " + " ".join(f"{k}={v}" for k, v in base.items()) + "\n"


class EffectGate(unittest.TestCase):
    def test_a_probe_arm_that_declines_and_never_probes_is_t107_again(self):
        v, lines = effect_gate.judge("lm_g3l_probe", G_ + BAN + PROBE_BAN + HIT + stats(), 600, lmcache=True)
        self.assertEqual(v, "FAIL"); self.assertTrue(any("never re-measures" in l for l in lines), lines)

    def test_a_probe_arm_whose_probe_fires_passes_and_is_judged_only_once_it_declines(self):
        v, lines = effect_gate.judge("lm_g3l_probe", G_ + BAN + PROBE_BAN + HIT + stats(wait_probe=9, admit_gate_lose_after=40), 600, lmcache=True)
        self.assertEqual(v, "PASS", lines); self.assertTrue(any("the probe fires: wait_probe=9" in l for l in lines))
        v, lines = effect_gate.judge("lm_g3l_probe", G_ + BAN + PROBE_BAN + HIT + stats(wait_defer=3, wait_fetch=217, admit_gate_lose_after=2), 300, lmcache=True)
        self.assertEqual(v, "PASS", lines); self.assertTrue(any("probe armed" in l for l in lines))

    def test_an_inert_probe_fails_and_the_skip_counter_is_reported(self):
        inert = G_ + "RLKV: LMCACHE WAIT RULE PROBE INERT (RLKV_LMCACHE_WAIT_PROBE_STALE_S is set without GATE_MODE=wait)\n" + HIT
        self.assertEqual(effect_gate.judge("lm_x", inert, 300, lmcache=True)[0], "FAIL")
        _v, lines = effect_gate.judge("lm_g3l_probe_skip", G_ + BAN + PROBE_BAN + "RLKV: LMCACHE SKIP-EXISTING PUT ACTIVE (T109 ...)\n" + HIT
                                      + stats(wait_probe=9, put_skip_existing=4321, admit_gate_lose_after=40), 600, lmcache=True)
        self.assertTrue(any("4321 re-offered chunk(s) NOT written again" in l for l in lines), lines)

    def test_arms_without_the_banners_are_judged_as_before(self):
        v, lines = effect_gate.judge("lm_g2l_gated", G_ + BAN + HIT + stats(), 600, lmcache=True)
        self.assertFalse(any("probe" in l.lower() for l in lines), "T107's arm carries no probe banner: no probe check")


def read(*parts):
    with open(_here_or_outdated(*parts), encoding="utf-8") as fh:
        return fh.read()


def code(text):
    return "\n".join(l for l in text.splitlines() if not l.lstrip().startswith("#"))


T107, T109 = read("scripts", "t107_gated_llama_pair.sh"), read("scripts", "t109_gated_probe_llama.sh")
C107, C109 = code(T107), code(T109)
LAUNCHER = read("scripts", "gated_t109_launch.sh"); LCODE = code(LAUNCHER)


class Runner(unittest.TestCase):
    def test_it_parses_and_adds_one_fix_per_arm_control_first(self):
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, "scripts", "t109_gated_probe_llama.sh")]).returncode, 0)
        seq = re.findall(r"^(phase_llama|phase_qwen|lm_run \$\{LMP\}(\w+))", C109, re.M)
        self.assertEqual([a if a.startswith("phase") else b for a, b in seq][-4:], ["phase_llama", "l_cpuonly", "l_probe", "l_probe_skip"])
        self.assertIn('PROBE_ENV_L="$GATED_ENV_L RLKV_LMCACHE_WAIT_PROBE_STALE_S=$PROBE_S"', C109)
        self.assertIn('PROBE_SKIP_ENV_L="$PROBE_ENV_L RLKV_LMCACHE_SKIP_EXISTING_PUT=1"', C109)
        self.assertRegex(C109, r"(?m)^PROBE_S=60\b")
        self.assertEqual(re.search(r'(?m)^GATED_ENV_L=".*"$', C107).group(0), re.search(r'(?m)^GATED_ENV_L=".*"$', C109).group(0), "T107's env, byte for byte, plus the fix")

    def test_the_machinery_is_t107s_verbatim(self):
        def machinery(c):
            return c[c.index("hard_teardown() {"):c.index("\nphase_llama\nlm_run")].replace("rlkv-t107-", "rlkv-tNNN-").replace("rlkv-t109-", "rlkv-tNNN-")
        self.assertEqual(machinery(C107), machinery(C109))

    def test_the_preflight_demands_the_probe_and_that_t107s_env_does_not_probe(self):
        for env in ("PROBE_ENV_L", "PROBE_SKIP_ENV_L"):
            call = re.search(r'--env "\$%s" \\\n[^\n]*\\\n[^\n]*\\\n[^\n]*' % env, C109).group(0)
            for c in ("admit_gate_latched", "admit_gate_published", "wait_probe"):
                self.assertIn(f"--expect {c}", call, f"{env}: {c}")
        self.assertIn("--expect put_skip_existing_on", C109)
        self.assertIn('''--env "$GATED_ENV_L" \\\n  --expect wait_probe --name "T107's env (must NOT probe: the probe is the only difference)" >> $LOG 2>&1 && PRE_OK=0''', C109)

    def test_the_two_treatment_arms_are_one_fix_apart_and_the_analysis_is_the_tested_one(self):
        self.assertIn("the probe-only arm carries the skip banner", C109); self.assertIn("the skip arm lacks its banner", C109)
        self.assertIn('tools/t109_analysis.py "$LMP" --store-all-gb "$T76_DISK_WRITE_GB"', C109)
        for m in ("=== T109 COMPLETE", "=== T109 FAILED", "=== T109 NOT RUN"):
            self.assertIn(m, C109)
        self.assertNotIn("=== T107", C109); self.assertNotIn("=== T108", C109)
        self.assertIn("--unit=rlkv-t109-${ARM}", C109)

    def test_the_header_states_the_expected_floor_before_the_run(self):
        for need in ("about 1,000 GB", "INCONCLUSIVE-on-writes", "One fix is added at a time", "one possibly-losing load a minute"):
            self.assertIn(need.replace("about 1,000 GB", "~1,000 GB"), T109, need)

    def test_no_engine_or_client_literal(self):
        for body in (LAUNCHER, T109):
            self.assertNotIn("vllm serve", body.replace(".venv_lmcache/bin/vllm $SERVE_CMD", "")); self.assertNotIn("bench_client", body)


class Launcher(unittest.TestCase):
    def test_it_parses_is_not_named_like_a_runner_and_keeps_the_proven_order(self):
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, "scripts", "gated_t109_launch.sh")]).returncode, 0)
        self.assertIsNone(re.match(r"t[0-9]", "gated_t109_launch.sh"))
        idx = [LCODE.index(x) for x in ("=== T108 (COMPLETE|FAILED|NOT RUN)", 'pgrep -f "${V}serve"', "logs/DRIVE_HOLD", "LOOSE=$(", "DIRT=$(",
                                        "git apply --index --check", 'git apply --index "$PATCH"', "tests.test_t109_probe", "tests.test_provenance_covers_tier",
                                        'git commit -q -F "$MSG"', "tools/chain_gate.sh scripts/t109_gated_probe_llama.sh", "bash scripts/t109_gated_probe_llama.sh")]
        self.assertEqual(idx, sorted(idx))

    def test_it_stops_at_an_alert_or_a_hold_reverses_on_failure_and_overrides_nothing(self):
        self.assertIn("[ -e logs/ARM_ALERT ]", LCODE); self.assertIn("[ -e logs/DRIVE_HOLD ]", LCODE); self.assertIn("git apply -R --index", LCODE)
        self.assertIn(r"lm_k1[a-z_]*\.json", LCODE, "the loose step banks T108's arm files only")
        self.assertIn("lmcache_hook", re.search(r'git -C "\$WT" add -A ([^>]*)', LCODE).group(1), "the hook IS in this patch")
        for banned in ("RLKV_ALLOW_MIDRUN_COMMIT", "RLKV_ALLOW_RUNNING_EDIT", "reset --hard", "DRIVE_ALLOW", "--no-verify"):
            self.assertNotIn(banned, LCODE, banned)


def _arm(d, name, base, n=60):
    json.dump({"results": [{"index": i, "ttft": base + 0.001 * (i % 7), "error": None} for i in range(n)]},
              open(os.path.join(d, "results", "prefetch_ceiling", f"{name}.json"), "w"))


class Analysis(unittest.TestCase):
    def test_it_prints_the_registration_then_each_arm_against_t102s_bars_with_the_probes_effect(self):
        d = tempfile.mkdtemp(); cwd = os.getcwd()
        try:
            os.makedirs(os.path.join(d, "results", "prefetch_ceiling")); os.makedirs(os.path.join(d, "logs"))
            _arm(d, "lm_g3l_cpuonly", 7.60); _arm(d, "lm_g3l_probe", 7.70); _arm(d, "lm_g3l_probe_skip", 7.64)
            for arm, wrote, kv in (("lm_g3l_probe", 9.8e11, dict(wait_probe=12, admit_gate_lose_after=20)), ("lm_g3l_probe_skip", 6.1e11, dict(wait_probe=11, admit_gate_lose_after=15, put_skip_existing=5000))):
                open(os.path.join(d, "logs", f"serve_lmcache_{arm}.log"), "w").write(stats(**kv) + stats(**kv).replace("Worker_TP0 pid=10", "Worker_TP1 pid=11"))
                json.dump({"bytes_read": 7e11, "bytes_written": wrote}, open(os.path.join(d, "logs", f"device_reads_{arm}.json"), "w"))
            os.chdir(d); buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                t9.main(["lm_g3"])
            out = buf.getvalue()
        finally:
            os.chdir(cwd); shutil.rmtree(d, ignore_errors=True)
        self.assertLess(out.index("Registered per arm"), out.index("mean ttft"), "the registration before any number")
        self.assertIn("probes fired 12", out); self.assertIn("declined 20 of 185 priced hits (11%; T107: 185 of 185)", out)
        self.assertIn("re-offers not re-written 5,000", out); self.assertIn("44% of store-all", out); self.assertIn("27% of store-all", out)
        self.assertRegex(out, r"VERDICT: probe INCONCLUSIVE, probe \+ skip-existing PASS")


if __name__ == "__main__":
    unittest.main()
