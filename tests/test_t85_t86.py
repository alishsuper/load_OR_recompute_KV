"""T85 (the ladder on two other reuse structures) and T86 (the load axis on LMCache), with their launchers (2026-09-11).

Both are T81's machinery with a different arm list. Pins: T85's six arms in workload order with the workload switched
before each triple, its envs and preflight, its registration and the Llama-tokenised workloads it needs; T86's level
loop with the engine batch and client concurrency parametrised, admission-only proved reachable without the rule, the
inert-cap check at every level, and its three-outcome registration; the markers a chain waits on; every guard T81 has.
"""
import json
import os
import re
import subprocess
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
R85 = os.path.join(REPO, "scripts", "t85_workloads.sh"); B85 = open(R85, errors="ignore").read()
R86 = os.path.join(REPO, "scripts", "t86_load.sh"); B86 = open(R86, errors="ignore").read()
SIB = open(os.path.join(REPO, "scripts", "t81_stock_anchor.sh"), errors="ignore").read()
GUARDS = ["tools/cool_down.sh auto 1200", "hw_etiquette.py", "tools/reap_shm.sh", "tools/device_reads.sh begin", "tools/effect_gate.py",
          "tools/arm_verdict.py", "--lmcache", "tools/arm_banked.sh", "hard_teardown", "Application startup complete", "PYTHONHASHSEED=0",
          "tier_ident.sh", 'LMV" = "0.5.4"', "MemorySwapMax=0", "check_mem_budget.py"]


def resolve(body, var, names):
    assigns = [l for l in body.split("\n") if re.match(r"^(%s)=" % "|".join(names), l)]
    r = subprocess.run(["bash", "-c", "\n".join(assigns) + f'\necho "${var}"'], cwd=REPO, capture_output=True, text=True, timeout=60)
    return r.stdout.strip()


class Hygiene(unittest.TestCase):
    def test_syntax_executable_and_no_self_matching_literal(self):
        for p, b in ((R85, B85), (R86, B86)):
            self.assertEqual(subprocess.run(["bash", "-n", p]).returncode, 0); self.assertTrue(os.access(p, os.X_OK))
            self.assertNotRegex(b, r"vllm serve"); self.assertNotRegex(b, r"bench_client\.py"); self.assertIn("V='vllm '", b)

    def test_own_logs_locks_and_scopes(self):
        self.assertIn("logs/t85_workloads${SFX}_chain.log", B85); self.assertIn("--unit=rlkv-t85-", B85)
        self.assertIn("logs/t86_load${SFX}_chain.log", B86); self.assertIn("--unit=rlkv-t86-", B86)
        for b in (B85, B86):
            code = "\n".join(l for l in b.split("\n") if not l.lstrip().startswith("#"))
            self.assertNotIn("t81_stock_anchor", code); self.assertNotIn("rlkv-t81-", code)

    def test_every_guard_t81_has_is_in_both(self):
        for name, b in (("T85", B85), ("T86", B86)):
            self.assertEqual([g for g in GUARDS if g in SIB and g not in b], [], name)


class T85(unittest.TestCase):
    def test_six_arms_in_workload_order_with_the_workload_switched_before_each_triple(self):
        lines = [l for l in B85.split("\n") if l.startswith("lm_run ") or l.startswith("WORKLOAD=$W")]
        self.assertEqual(lines[0], "WORKLOAD=$WZ"); self.assertEqual(lines[4], "WORKLOAD=$WR")
        runs = re.findall(r"^lm_run\s+\$\{LMP\}(\w+)_(\S+)\s+(\d)\s+\"\$(\w+)\"", B85, re.M)
        self.assertEqual([(w, a, d, e) for w, a, d, e in runs],
                         [("z", "cpuonly", "0", "CTRL_ENV"), ("z", "disk", "1", "CTRL_ENV"), ("z", "both", "1", "BOTH_ENV"),
                          ("r", "cpuonly", "0", "CTRL_ENV"), ("r", "disk", "1", "CTRL_ENV"), ("r", "both", "1", "BOTH_ENV")])
        self.assertIn("zipf4800L/requests.jsonl", B85); self.assertIn("lorep4800L/requests.jsonl", B85)
        self.assertNotIn("hiloc4800L/requests.jsonl", B85); self.assertNotIn("lm_run ${LMP}_stock", B85)

    def test_the_workloads_exist_are_llama_tokenised_and_have_lower_reuse_than_hiloc(self):
        h = json.load(open(os.path.join(REPO, "data", "workload", "hiloc4800L", "manifest.json")))
        for w in ("zipf4800L", "lorep4800L"):
            m = json.load(open(os.path.join(REPO, "data", "workload", w, "manifest.json")))
            self.assertIn("llama-2-7b", m["serving_model_tokenizer"], w)
            self.assertEqual(m["n_requests"], 4800); self.assertLess(m["measured_kv_reuse_ratio"], h["measured_kv_reuse_ratio"], w)
            self.assertLess(abs(m["measured_mean_input_tokens"] - h["measured_mean_input_tokens"]), 50, "same prompt length")

    def test_envs_preflight_and_verify(self):
        self.assertIn("RLKV_LMCACHE_ADMIT_MIN_TOUCH=2", resolve(B85, "BOTH_ENV", ("PREFILL_US", "CTRL_ENV", "WAIT_ENV", "BOTH_ENV")))
        self.assertEqual(resolve(B85, "CTRL_ENV", ("CTRL_ENV",)), "")
        pre = B85[B85.index("PRE_OK=1"):B85.index('if [ "$PRE_OK" != 1 ]')]
        self.assertIn('--env "$BOTH_ENV"', pre); self.assertEqual(pre.count("&& PRE_OK=0"), 2)
        ver = B85[B85.index("verify_workloads() {"):B85.index("verify_workloads\n")]
        self.assertIn("for W in z r", ver); self.assertIn("which must be a control", ver); self.assertIn("it is not a policy", ver)

    def test_registration_reads_t76_from_its_banked_arms_and_prints_before_numbers(self):
        a = B85[B85.index("<<'PY2'"):]
        self.assertIn('rows("lm_s1_cpuonly"), rows("lm_s1_disk"), rows("lm_s1_both")', a)
        self.assertIn("abs(t4) <= 300", a); self.assertIn("t4 > 500", a)
        self.assertLess(a.index("registered:"), a.index("for w, tag in"))

    def test_markers(self):
        for m in ("=== T85 COMPLETE ($ARMS) ===", "=== T85 FAILED:", "=== T85 NOT RUN:", "ARM_FAILED t85_workloads"):
            self.assertIn(m, B85, m)
        self.assertNotIn("=== T81", B85)


class T86(unittest.TestCase):
    def test_levels_and_the_flags_they_drive(self):
        self.assertIn('LEVELS="16:8 32:8"', B86)
        self.assertEqual(B86.count("--max-num-seqs ${LV_SEQS:-4}"), 2, "both engine launches take the level's batch")
        self.assertIn("--concurrency ${LV_CONC:-8}", B86); self.assertNotIn("--concurrency 8 ", B86)
        loop = B86[B86.index("for LV in $LEVELS; do"):]
        self.assertIn("LV_CONC=${LV%%:*}; LV_SEQS=${LV##*:}", loop)
        self.assertLess(loop.index('lm_run ${LMP}c${LV_CONC}_admit   1 "$ADMIT_ENV"'), loop.index('lm_run ${LMP}c${LV_CONC}_both    1 "$BOTH_ENV"'))

    def test_admission_alone_is_the_inert_cap_and_the_preflight_proves_it(self):
        admit = resolve(B86, "ADMIT_ENV", ("PREFILL_US", "INERT_GATE", "CTRL_ENV", "WAIT_ENV", "BOTH_ENV", "ADMIT_ENV"))
        self.assertIn("RLKV_LMCACHE_GATE_BYTES=1000000000000", admit); self.assertIn("ADMIT_MIN_TOUCH=2", admit); self.assertNotIn("GATE_MODE=wait", admit)
        pre = B86[B86.index("PRE_OK=1"):B86.index('if [ "$PRE_OK" != 1 ]')]
        self.assertIn('--env "$ADMIT_ENV"', pre); self.assertIn("(must NOT decide)", pre); self.assertEqual(pre.count("&& PRE_OK=0"), 1)
        ver = B86[B86.index("verify_load() {"):B86.index("verify_load\n")]
        self.assertIn("inert-cap check", ver); self.assertIn("carries the WAIT RULE", ver)

    def test_registration_three_outcomes_before_any_number(self):
        a = B86[B86.index("<<'PY2'"):]
        for s in ("t8 < -200", "REGISTERED NULL", "t8 > +200", "decline share", 'rows("lm_s1_admit"), rows("lm_s1_both")'):
            self.assertIn(s, a, s)
        self.assertLess(a.index("registered:"), a.index("for lv in LEVELS"))

    def test_markers(self):
        for m in ("=== T86 COMPLETE ($ARMS) ===", "=== T86 FAILED:", "=== T86 NOT RUN:", "ARM_FAILED t86_load"):
            self.assertIn(m, B86, m)
        self.assertNotIn("=== T81", B86)


class Launchers(unittest.TestCase):
    def test_both_launchers(self):
        for tid, runner, arg, marker in (("t85", "t85_workloads", "w1", "=== T85 NOT RUN"), ("t86", "t86_load", "l1", "=== T86 NOT RUN")):
            p = os.path.join(REPO, "scripts", f"{tid}_launch.sh"); b = open(p, errors="ignore").read()
            self.assertEqual(subprocess.run(["bash", "-n", p]).returncode, 0); self.assertTrue(os.access(p, os.X_OK))
            self.assertNotRegex(b, r"vllm serve"); self.assertIn("V='vllm '", b); self.assertNotIn("git merge", b)
            self.assertIn(f"SUFFIX={arg}", b); self.assertIn(f"LOG=logs/{runner}${{SFX}}_chain.log", b)
            self.assertIn(f"exec bash scripts/{runner}.sh {arg}", b); self.assertIn(marker, b)
            self.assertLess(b.index("an engine is still alive"), b.index("exec bash"))


if __name__ == "__main__":
    unittest.main()
