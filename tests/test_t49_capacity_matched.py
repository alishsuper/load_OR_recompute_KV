"""T49 (2026-09-06): the capacity-matched LMCache set -- T46's runner with LMCache's disk budget at 200 GB per rank (2 x 200 = our tier's 400 GB), a pre-registered t1 floor."""
import os
import re
import subprocess
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
S = "t49_capacity_matched.sh"
B = open(os.path.join(REPO, "scripts", S)).read()
T44 = open(os.path.join(REPO, "scripts", "t44_lmcache_rule.sh")).read()
CODE = "\n".join(l for l in B.splitlines() if not l.lstrip().startswith("#"))


class Arms(unittest.TestCase):
    def test_three_arms_in_order_and_the_rule_env(self):
        idx = [B.index(k) for k in ('lm_run ${LMP}_cpuonly       0 ""', 'lm_run ${LMP}_disk          1 ""',
                                    'lm_run ${LMP}_disk_wait     1 "RLKV_LMCACHE_GATE_BYTES=268435456 RLKV_LMCACHE_GATE_MODE=wait RLKV_LMCACHE_PREFILL_US_PER_TOKEN=300"')]
        self.assertEqual(idx, sorted(idx)); self.assertIn("SUFFIX=${1:-c9}", B); self.assertIn("LM_CPU_GB=16; LM_DISK_GB=200; LM_REQS=1000;", B); self.assertNotIn("LM_DISK_GB=400", B); self.assertIn("LMP=lm_$SUFFIX", B)
        self.assertNotIn("disk_gated", CODE); self.assertNotIn("disk_adaptive", CODE); self.assertNotIn("T44", CODE); self.assertNotIn("T46", CODE)

    def test_lm_arm_machinery_is_t44_verbatim_with_the_seed_and_cap(self):
        for fn in ("lm_arm() {", "lm_run() {"):
            i, j = T44.index(fn), B.index(fn)
            self.assertEqual(T44[i:T44.index("\n}\n", i)].splitlines(), B[j:B.index("\n}\n", j)].splitlines(), fn)
        self.assertIn("PYTHONHASHSEED=0 LMCACHE_LOCAL_CPU=True", B); self.assertIn("LMCACHE_MAX_LOCAL_DISK_SIZE=$LM_DISK_GB", B)

    def test_own_log_lock_and_markers(self):
        for k in ("LOG=logs/t49_capacity_matched${SFX}_chain.log", "logs/.t49_capacity_matched", "=== T49 COMPLETE (${LMP}_cpuonly/${LMP}_disk/${LMP}_disk_wait; capacity-matched 2 x 200 GB) ===", "=== T49 FAILED", "ARM_FAILED t49_capacity_matched"):
            self.assertIn(k, B, k)
        self.assertNotIn("t44_lmcache_rule_chain.log", CODE); self.assertNotIn("t46_lmcache_wait_chain.log", CODE)
        self.assertNotRegex(B, r"vllm serve"); self.assertNotRegex(B, r"bench_client")
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, "scripts", S)]).returncode, 0)


class VerifyAndRegistration(unittest.TestCase):
    def test_verify_reads_the_wait_rule_counters_across_lines(self):
        i = B.index("verify_wait() {"); body = B[i:B.index("\n}\n", i)]
        for k in ("LMCACHE WAIT RULE ACTIVE", "wait_decisions", "wait_svc_mbps", "WOK=1", "declines MAY be 0"):
            self.assertIn(k, body, k)
        self.assertIn('wstat() { grep -oE "$1=[0-9]+" "$2" 2>/dev/null | cut -d= -f2 | sort -n | tail -1; }', B)
        self.assertIn('[ "$WOK" = 1 ]', B); self.assertIn('tools/arm_verdict.py "$A" --lmcache', B)

    def test_registration_and_verdict_logic(self):
        for k in ("PRE-REGISTERED 2026-09-06 21:20", "t1 > +1,000", "footprint artefact", "t2 < -2,000", "HEADLINE", "INCONCLUSIVE", "FAIL CONDITION MET", "NEED = 2 x LM_DISK_GB + 50 = 450 GB"):
            self.assertIn(k, B, k)
        py = B[B.index("<<'PY'\n") + 6:B.index("\nPY\n")]
        py = py.replace('sys.path.insert(0, "tools"); import check_pairing as cp', 'class cp:\n    lookup_wait = staticmethod(lambda p: 1.0)')
        py = py.replace("def dev(a):", "def dev(a): return 'dev'\ndef _unused(a):")
        py = py.replace("LMP=sys.argv[1]", "LMP='x'")
        py = py.replace('def rows(a): return {r["index"]: r["ttft"] for r in json.load(open(f"results/prefetch_ceiling/{a}.json"))["results"] if not r.get("error") and r.get("ttft") is not None}', "def rows(a): return ROWS[a]")
        import io, contextlib
        def run(disk_delta, wait_delta):
            base = {i: 7.0 + 0.001 * (i % 7) for i in range(300)}
            g = {"ROWS": {"x_cpuonly": base, "x_disk": {i: v + disk_delta + 0.0002 * (i % 3) for i, v in base.items()}, "x_disk_wait": {i: v + wait_delta + 0.0003 * (i % 5) for i, v in base.items()}}}
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                exec(py, g)
            return out.getvalue()
        self.assertIn("VERDICT: PASS", run(4.7, -0.8)); self.assertIn("INCONCLUSIVE", run(4.7, 0.1)); self.assertIn("FAIL CONDITION MET", run(4.7, 1.0)); self.assertIn("footprint", run(0.4, -0.2)); self.assertIn("FAIL CONDITION MET", run(4.7, 4.5))


if __name__ == "__main__":
    unittest.main()
