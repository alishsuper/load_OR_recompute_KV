"""T37b (2026-09-06): the randomised-counterfactual runner -- T30's machinery verbatim, one flipped wait arm, a pre-registered bound."""
import os
import re
import subprocess
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
S = "t37b_counterfactual.sh"
B = open(os.path.join(REPO, "scripts", S)).read()
T30 = open(os.path.join(REPO, "scripts", "t30_wait_rule.sh")).read()
CODE = "\n".join(l for l in B.splitlines() if not l.lstrip().startswith("#"))


def block(text, start):
    i = text.index(start)
    return text[i:text.index("\n}\n", i)]


class Machinery(unittest.TestCase):
    def test_run_arm_and_guards_are_t30_verbatim(self):
        for fn in ("run_arm() {", "run_guarded() {"):
            self.assertEqual(block(B, fn), block(T30, fn), fn)

    def test_usage_llama_only_and_labels(self):
        self.assertIn('MODEL=${1:?usage: t37b_counterfactual.sh llama [SUFFIX]}; SUFFIX=${2:-w7}', B)
        # 09-10: the guard became OPT-IN so T61 can run the Qwen arm under its own registration. The default
        # must not move: a bare 'qwen' still exits 2, which is what the chain did at 02:59 and must keep doing.
        self.assertIn('[ "$MODEL" = llama ] || [ "${RLKV_T61:-0}" = 1 ] ||', B)
        self.assertIn('T37b is registered for llama only', B)
        self.assertIn('scripts/t61_launch.sh', B, "the refusal must name what to run instead")
        self.assertIn("LOG=logs/t37b_counterfactual_${MODEL}_chain.log", B); self.assertIn("LOCK=logs/.t37b_counterfactual${SFX}.lock", B)
        self.assertNotIn("t30_wait_rule", CODE); self.assertNotIn("$KEEP", CODE); self.assertNotIn("$WAIT\"", CODE)

    def test_the_one_arm_is_the_wait_rule_with_the_seeded_flip_and_the_decision_log(self):
        self.assertIn("FLIP=flip_${SUFFIX}${M}; DECLOG=$PWD/logs/wait_decisions_${FLIP}.jsonl", B)
        env = re.search(r'^FLIP_ENV="([^"]*)"', B, re.M).group(1)
        for k in ("RLKV_FETCH_GATE_MODE=wait", "RLKV_WAIT_FLIP_FRAC=${FLIP_FRAC:-0.20}", "RLKV_WAIT_FLIP_SEED=43", "RLKV_WAIT_DECISION_LOG=$DECLOG",
                  # 09-07 (w7 was INVALID with 0 joinable rows): the client stamps X-Request-Id = rlkv<index> only when
                  # the TTFT feed is set, and the bound joins the decision log to the client rows on that id.
                  "RLKV_TTFT_FEED=$PWD/logs/ttft_feed_$FLIP.jsonl"):
            self.assertIn(k, env, k)
        self.assertIn('rm -f "$DECLOG"; run_guarded "$FLIP" first none "$FLIP_ENV"', B)
        self.assertEqual(CODE.count("run_guarded \"$"), 1, "exactly one arm")

    def test_effect_gate_present_and_no_retry(self):
        body = block(B, "run_arm() {")
        for k in ("tools/effect_gate.py", 'logs/.effect_fail_${ARM}', "for E in 300 1500 $(seq 2100 600 4800); do"):
            self.assertIn(k, body, k)
        self.assertIn("EFFECT GATE FAILED -- not retried", B)

    def test_no_self_matching_literals(self):
        for lit in ("vllm serve", "bench_client"):
            for line in CODE.splitlines():
                if "pgrep" in line or "pkill" in line:
                    self.assertNotIn(lit, line, line)


class VerifyAndRegistration(unittest.TestCase):
    def test_verify_by_effect_names_both_banners_and_the_flips(self):
        body = block(B, "verify_flip() {")
        for k in ("WAIT-VS-RECOMPUTE GATE ACTIVE", "RANDOMISED COUNTERFACTUAL ACTIVE", "wait_flipped", '"flipped":true', "WOK=1"):
            self.assertIn(k, body, k)
        self.assertIn('[ "${NFLIP:-0}" -gt 0 ]', body)

    def test_analysis_is_the_registered_tool_and_the_markers(self):
        for k in ('tools/lane4_counterfactual.py "$DECLOG" "results/prefetch_ceiling/$FLIP.json" --json "results/prefetch_ceiling/lane4_${FLIP}.json"',
                  "=== T37b COMPLETE (lane-4 counterfactual $MODEL: $FLIP;", "=== T37b INVALID ($MODEL)", "=== T37b FAILED ($MODEL)",
                  "ARM_FAILED t37b_counterfactual_$MODEL", "tools/arm_verdict.py \"$FLIP\""):
            self.assertIn(k, B, k)
        self.assertLess(B.index("PRE-REGISTERED 2026-09-06 19:40"), B.index('run_guarded "$FLIP"'))
        for k in ("flip fraction 0.20", "RLKV_WAIT_FLIP_SEED=43", "H = sum_b (n_b/N) max(0, gain_b)", "PASSES if VALID and H <= p95(H_null) and H_adj <= 100 ms",
                  "FAILS  if VALID and H > p95(H_null) and H_adj > 300 ms", "AMENDED 2026-09-06 23:05, before the arm ran", "MEDIAN prompt length"):
            self.assertIn(k, B, k)

    def test_syntax(self):
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, "scripts", S)]).returncode, 0)


if __name__ == "__main__":
    unittest.main()
