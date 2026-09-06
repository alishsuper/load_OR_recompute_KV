"""T43 (2026-09-03): the warming inversion on the Crucial -- T34a's machinery verbatim, client-side warming policies, watched warm arms."""
import os
import subprocess
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
S = "t43_warming_inversion.sh"
B = open(os.path.join(REPO, "scripts", S)).read()
A = open(os.path.join(REPO, "scripts", "t34a_crucial_rerun.sh")).read()
CODE = "\n".join(l for l in B.splitlines() if not l.lstrip().startswith("#"))


class Arms(unittest.TestCase):
    def test_arms_policies_and_order(self):
        for k in ("NONE=warm_none_$SUFFIX; QT=warm_qthresh_$SUFFIX; TR=warm_trough_$SUFFIX; CL=warm_clair_$SUFFIX",
                  'WARM_COMMON="RLKV_WARM_ONLINE=1 RLKV_WARM_LEAD=12 RLKV_WARM_PRIORITY=-1"', 'QT_ENV="$WARM_COMMON RLKV_WARM_POLICY=qthresh:1"',
                  'TR_ENV="$WARM_COMMON RLKV_WARM_POLICY=trough"', 'CL_ENV="$WARM_COMMON RLKV_WARM_POLICY=clairv2:$PWD/data/sched/stoch_a.json"',
                  'RLKV_WARM_SIDECAR="$PWD/logs/warm_${ARM}.json"', "RLKV_SCHED_FILE=$PWD/data/sched/stoch_a.json", "SUFFIX=${1:-w4}"):
            self.assertIn(k, B, k)
        idx = [B.index(k) for k in ('run_guarded "$NONE" first none "$NONE_ENV"', 'run_watched "$QT" second "$NONE" "$QT_ENV"',
                                    'run_watched "$TR" second "$NONE" "$TR_ENV"', '[ "${T43_CLAIRVOYANT:-1}" = 1 ] && { run_watched "$CL"')]
        self.assertEqual(idx, sorted(idx))
        for k in ("RLKV_WARM_INDICES", "lm3_", "lm_run ", "belady_rec", "R6OK"):
            self.assertNotIn(k, CODE, k)

    def test_warm_arms_are_watched_not_guarded(self):
        i = B.index("run_watched() {"); body = B[i:B.index("\n}\n", i)]
        self.assertIn("local G=0", body); self.assertNotIn("aborted by the guard", body)
        i = B.index("run_guarded() {"); self.assertIn('local G=1; [ "$TRY" = 3 ]', B[i:B.index("\n}\n", i)])


class Machinery(unittest.TestCase):
    def test_run_arm_is_t34a_verbatim_plus_sidecar_and_verdict(self):
        import re as _re
        # 09-06 18:40: T43 carries the effect gate (T48) verbatim from T34a; only the sidecar env and the verdict line differ.
        def strip(t):
            t = t.replace('; .venv/bin/python3 tools/arm_verdict.py "$ARM" >> $LOG 2>&1 || say "  ARM VERDICT VOID for $ARM -- the analysis will refuse the set"', "")
            return t.replace(' RLKV_WARM_SIDECAR="$PWD/logs/warm_${ARM}.json"', "")
        i, j = A.index("run_arm() {"), B.index("run_arm() {")
        self.assertEqual(strip(A[i:A.index("\n}\n", i)]), strip(B[j:B.index("\n}\n", j)]))

    def test_no_self_matching_literals(self):
        self.assertNotRegex(B, r"vllm serve"); self.assertNotRegex(B, r"bench_client")


class Registration(unittest.TestCase):
    def test_verify_by_effect_and_analysis(self):
        for k in ("verify_warm() {", "fired warms=${N:-0} (must be 0)", "warm policy: ", "WARMOK=0", "tools/effect_gate.py", 'logs/.effect_fail_${ARM}',
                  "EFFECT GATE FAILED -- not retried", '[ "$WARMOK" = 1 ] && [ "$VERD" = 1 ]',
                  "S1 none -> trough", "S2 qthresh -> trough (THE INVERSION if <0)", "S2 HOLDS: the inversion replicates on the Crucial", "S1 FALSIFIED",
                  "Kingston (Aug): none 8,328 / qthresh:1 7,137 / clairvoyant 6,576 / trough 5,448 ms",
                  'check_pairing.py "results/prefetch_ceiling/$QT.json" "results/prefetch_ceiling/$TR.json"',
                  "=== T43 COMPLETE (warming: $ARMS) ===", "=== T43 FAILED", "ARM_FAILED t43_warming_inversion", "LOG=logs/t43_warming_inversion_chain.log", "PORT=8069"):
            self.assertIn(k, B, k)
        self.assertLess(B.index("PRE-REGISTERED 2026-09-03 19:40"), B.index('run_guarded "$NONE"'))

    def test_syntax(self):
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, "scripts", S)]).returncode, 0)


class ClairvoyantOn(unittest.TestCase):
    def test_the_oracle_arm_runs_by_default_and_can_be_switched_off(self):
        B = open(os.path.join(REPO, "scripts", "t43_warming_inversion.sh")).read()
        self.assertIn('${T43_CLAIRVOYANT:-1}', B, "user 09-04: the inversion needs the clairvoyant arm on the Crucial")
        self.assertNotIn('${T43_CLAIRVOYANT:-0}', B)

    def test_policy_is_attested_by_the_sidecar_not_a_log_banner(self):
        # 09-06 17:00: the closing verify grepped logs/<arm>.out for a 'warm policy:' banner the client never wrote there and
        # failed a valid four-arm set (all verdicts PASS, 135/95/138 fired warms). The attestation is the sidecar's policy field.
        import json, re as _re, subprocess, tempfile, os
        self.assertNotIn("grep -oE 'warm policy:", B)
        m = _re.search(r'P=\$\(python3 -c "(.*?)" "logs/warm_\$\{A\}\.json"', B)
        self.assertIsNotNone(m, "the verify must read the policy from the sidecar")
        rows = [{"i": 3, "fired": 1, "done": 1, "ok": True, "obs": {}, "policy": "clairv2"}] * 3
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as f:
            json.dump(rows, f)
        try:
            out = subprocess.run(["python3", "-c", m.group(1), f.name], capture_output=True, text=True, timeout=30)
            self.assertEqual(out.stdout.strip(), "clairv2", out.stderr)
            json.dump([], open(f.name, "w"))
            out = subprocess.run(["python3", "-c", m.group(1), f.name], capture_output=True, text=True, timeout=30)
            self.assertEqual(out.stdout.strip(), "", "an empty sidecar must yield an empty policy (-> MISSING)")
        finally:
            os.unlink(f.name)
