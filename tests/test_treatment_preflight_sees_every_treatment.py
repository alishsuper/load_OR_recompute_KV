"""The preflight must be able to SEE every treatment, or its FAIL means nothing (2026-09-10).

tools/treatment_preflight.py exists to answer one question before an engine starts: with THIS arm's
environment, does the treatment's own counter move? It was written 09-09 after T58's measured arm ran twice
across two nights without ever executing its decision rule.

But its `build()` hand-populates a tier attribute by attribute, so every treatment added after it was written
is invisible to it -- and an invisible treatment reports a FAIL. On 09-10 it told me T68 was broken an hour
before it was due to run; the arm was fine and the fixture was three treatments out of date. A false FAIL
from a preflight is as expensive as a false pass: one wastes a night, the other wastes the trust that makes
the tool worth running.

This is the fourth fixture to drift behind __init__ -- _times_loads, stage B's counters, the learned
admitter, and now the wait policy and the priced admitter. Each was found by a different accident. This test
is the one that finds the next one on purpose.
"""
import json
import os
import subprocess
import sys
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOOL = os.path.join(REPO, "tools", "treatment_preflight.py")
PY = os.path.join(REPO, ".venv", "bin", "python3")
POLICY = os.path.join(REPO, "results", "sim", "t68_policy_llama.json")
MB = 1024 ** 2

# (label, env, the counter written ONLY inside that treatment's branch)
TREATMENTS = [
    ("wait rule (T30)",
     f"RLKV_FETCH_GATE_BYTES={256*MB} RLKV_FETCH_GATE_MODE=wait", "wait_decisions"),
    ("MTDS measured (T58)",
     f"RLKV_FETCH_GATE_BYTES={256*MB} RLKV_FETCH_GATE_MODE=mtds RLKV_MTDS_BW_MODE=measured", "mtds_bw_mbps"),
    ("restricted policy (T68)",
     f"RLKV_FETCH_GATE_BYTES={256*MB} RLKV_FETCH_GATE_MODE=wait RLKV_WAIT_POLICY={POLICY}",
     "wait_policy_decisions"),
    # T79: the same policy with its cut points derived in-run. Its INVERSION cannot move here -- six identical
    # margins tie, ties rank high, and a margin equal to its whole window follows the rule by design -- so the
    # counter that proves the branch is wired is the warm-up one, and the effect gate proves inversion live.
    ("live-quantile policy (T79)",
     f"RLKV_FETCH_GATE_BYTES={256*MB} RLKV_FETCH_GATE_MODE=wait RLKV_WAIT_POLICY_LIVE=3",
     "wait_policy_warmup"),
    # T80: the rule-anchored causal bandit. Like T79 its inversion cannot move in six tied decisions; the branch is
    # proved wired by the warm-up counter, and the effect gate proves rewards (300) and exploration (1,500) live.
    # T89: the forced-deferral dose. Its counter moves only when the rule wanted to FETCH and the coin came up, so the
    # probe's six decisions must include a fetch -- they do (an empty queue prices every one of them as a fetch).
    ("forced deferral dose (T89)",
     f"RLKV_FETCH_GATE_BYTES={256*MB} RLKV_FETCH_GATE_MODE=wait RLKV_WAIT_FORCE_DEFER_FRAC=0.9",
     "wait_forced_defer"),
    ("online policy (T80)",
     f"RLKV_FETCH_GATE_BYTES={256*MB} RLKV_FETCH_GATE_MODE=wait RLKV_WAIT_POLICY_ONLINE=1 "
     f"RLKV_TTFT_FEED=/tmp/rlkv_preflight_feed_t80.jsonl",
     "wait_policy_warmup"),
]


def run(env, expect, name):
    p = subprocess.run([PY, TOOL, "--env", env, "--expect", expect, "--name", name],
                       cwd=REPO, capture_output=True, text=True, timeout=300)
    return p.returncode, p.stdout + p.stderr


class ThePreflightSeesEveryTreatment(unittest.TestCase):
    def test_each_treatment_moves_its_own_counter(self):
        missing = []
        for label, env, counter in TREATMENTS:
            if "T68" in label and not os.path.exists(POLICY):
                continue                                   # stage 1 has not been run in this tree
            rc, out = run(env, counter, label.replace(" ", "_"))
            if rc != 0:
                missing.append(f"{label}: {counter} did not move\n{out}")
        self.assertEqual(missing, [],
                         "the preflight cannot see these treatments, so its FAIL for them is meaningless:\n"
                         + "\n".join(missing))

    def test_an_arm_without_the_treatment_does_NOT_move_it(self):
        """The other half: a counter that moves for everything proves nothing."""
        rc, out = run(f"RLKV_FETCH_GATE_BYTES={256*MB} RLKV_FETCH_GATE_MODE=wait",
                      "wait_policy_decisions", "control")
        self.assertEqual(rc, 1, "the plain wait rule moved the POLICY's counter:\n" + out)


class TheFixtureMustNotDriftAgain(unittest.TestCase):
    def test_build_handles_every_treatment_key_the_config_produces(self):
        """gate_config_from_env is the contract; build() is the fixture. When a key appears in one and not the
        other, a treatment becomes invisible -- which is exactly how this broke four times."""
        sys.path.insert(0, REPO)
        from bounded_fs_tier import gate_config_from_env
        cfg = gate_config_from_env({})
        body = open(TOOL, encoding="utf-8").read()
        build = body.split("def build(", 1)[1].split("\ndef ", 1)[0]
        # keys that name a TREATMENT rather than a tuning default: those that a runner sets to switch behaviour
        treatment_keys = [k for k in cfg
                          if k in ("mode", "cap_bytes", "adaptive", "wait_floor", "mtds_bw_bps", "mtds_bw_mode",
                                   "wait_backlog_alpha", "wait_flip_frac", "wait_flip_seed", "wait_log",
                                   "wait_policy", "admit_price", "tokens_per_block")]
        unseen = [k for k in treatment_keys if f'"{k}"' not in build]
        self.assertEqual(unseen, [],
                         f"treatment keys the preflight's fixture ignores, so an arm carrying them looks inert "
                         f"to it: {unseen}")


if __name__ == "__main__":
    unittest.main()


class TheProbeReachesEveryModeTheHookServes(unittest.TestCase):
    """09-24: the hook's cap sites served ("wait", "mtds", "measure") while the probe's reachable set said ("wait", "mtds"), so
    a measure arm's preflight reported a false FAIL. The probe's tuple must be the union of the hook's served modes."""

    def test_the_probes_reachable_modes_are_the_hooks(self):
        import re
        hook = open(os.path.join(REPO, "lmcache_hook", "rlkv_lmcache_gate.py")).read()
        probe = open(os.path.join(REPO, "tools", "treatment_preflight.py")).read()
        served = set()
        # the cap sites, the decide sites and the sampler all spell their tuple starting with "wait"; other variables
        # (MTDS_BW_MODE's nominal/measured, the cap kinds fixed/adaptive) are not this set
        for m in re.finditer(r'\bMODE (?:not )?in \(("wait"[^)]*)\)', hook):
            served |= set(re.findall(r'"(\w+)"', m.group(1)))
        m = re.search(r'reachable = G\.CAP_BYTES > 0 and G\.MODE in \(([^)]*)\)', probe)
        self.assertIsNotNone(m, "the probe's reachable line moved")
        reach = set(re.findall(r'"(\w+)"', m.group(1)))
        self.assertEqual(reach, served, f"the probe reaches {sorted(reach)}, the hook serves {sorted(served)}")

