"""T70's runner and its analysis, checked against the ways this run can quietly ruin itself.

Three of them are specific and have all happened before on this project:

  1. A GUARD CALIBRATED AT ONE OPERATING POINT, APPLIED AT ANOTHER. On 09-04 the bypass arm's lookup delay (3.70 s
     against a fetching arm's 1.54) tripped a relative guard and aborted a healthy arm. T70 raises the engine's
     batch cap from 4 to 8, which doubles the tier's concurrent reads and so roughly doubles the async lookup
     delay BY DESIGN. A fixed 10 s/lookup absolute guard would abort the heavy level for being heavy. The runner
     must derive the limit from the level.
  2. A CONTROL THAT CARRIES THE TREATMENT. The always-fetch control must have no gate mode at all; if it inherits
     one, every level is an A/A and the sweep measures nothing.
  3. A REGISTRATION THAT LIVES IN TWO PLACES. The runner's header states the pass bar and so does the analysis
     tool; if they drift, the log says one thing and the verdict another.

And the analysis itself is driven END TO END on banked-shaped arms it writes and removes, rather than by
re-implementing its arithmetic here -- a hand-rolled check of a pipeline raised three false alarms in one night
on 09-09.
"""
import json
import os
import re
import shutil
import subprocess
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ARMS_UTEST = [f"t70_{k}_utestc{c}q" for c in (8, 32) for k in ("keep", "wait")]
RUNNER = os.path.join(REPO, "scripts", "t70_qwen_concurrency.sh")
TOOL = os.path.join(REPO, "tools", "t70_boundary.py")
PC = os.path.join(REPO, "results", "prefetch_ceiling")
VENV = os.path.join(REPO, ".venv", "bin", "python3")
PY = VENV if os.path.exists(VENV) else "python3"


def _bank(arm, ttfts):
    os.makedirs(PC, exist_ok=True)
    with open(os.path.join(PC, f"{arm}.json"), "w") as fh:
        json.dump({"results": [{"index": i, "ttft": t} for i, t in enumerate(ttfts)]}, fh)


def _waits(arm, vals):
    with open(os.path.join(REPO, "logs", f"gate_v2_waits_{arm}.txt"), "w") as fh:
        for i, v in enumerate(vals):
            fh.write(f"{600 * (i + 1)} {v}\n")


def _serve(arm, defer, fetch):
    with open(os.path.join(REPO, "logs", f"serve_standard_lru_{arm}.log"), "w") as fh:
        fh.write(f"WAIT-VS-RECOMPUTE GATE ACTIVE\nRLKV-SSD tier= wait_defer={defer} wait_fetch={fetch}\n")


class T70Runner(unittest.TestCase):
    body = open(RUNNER, errors="ignore").read()

    def test_the_absolute_wait_guard_scales_with_the_engines_batch_cap(self):
        """LV_ABS must be derived from the level, and the derivation must give 10 at batch 4 and 20 at batch 8."""
        self.assertIn("LV_ABS", self.body, "the runner has no derived absolute limit")
        self.assertNotIn("ABS_LIMIT=10", self.body, "a fixed 10 s/lookup limit would abort the heavy level")
        m = re.search(r"LV_ABS=\$\((awk[^\n]*)\)", self.body)
        self.assertTrue(m, "could not find the LV_ABS derivation")
        for seqs, want in ((4, "10"), (8, "20"), (16, "40")):
            r = subprocess.run(["bash", "-c", f'LV_SEQS={seqs}; echo $({m.group(1)})'],
                               cwd=REPO, capture_output=True, text=True, timeout=30)
            self.assertEqual(r.stdout.strip(), want, f"batch {seqs} derived {r.stdout.strip()}, want {want}")

    def test_the_guard_uses_the_derived_limit_and_not_a_constant(self):
        """The abort comparison must read LV_ABS -- deriving it and then not using it is the same bug."""
        line = [l for l in self.body.split("\n") if "SLOW STATE" in l and "awk" not in l]
        self.assertTrue(any("$LV_ABS" in l for l in line), "the SLOW STATE message does not print the derived limit")
        cmp_lines = [l for l in self.body.split("\n") if 'BEGIN{exit !(w > l)}' in l]
        self.assertTrue(cmp_lines, "no absolute-limit comparison found")
        for l in cmp_lines:
            self.assertIn('-v l="$LV_ABS"', l, f"the absolute guard does not use the derived limit: {l.strip()}")

    def test_the_control_carries_no_gate_mode(self):
        """KEEP_ENV must be empty: an always-fetch control that inherits a mode makes every level an A/A."""
        m = re.search(r'^KEEP_ENV=(.*)$', self.body, re.M)
        self.assertTrue(m, "no KEEP_ENV")
        self.assertEqual(m.group(1).split("#")[0].strip(), '""', "the always-fetch control must carry no env")
        w = re.search(r'^WAIT_ENV="([^"]*)"', self.body, re.M)
        self.assertIn("RLKV_FETCH_GATE_MODE=wait", w.group(1))

    def test_the_preflight_requires_the_control_to_MISS_the_rule(self):
        """The second preflight call must invert its result: a counter that moves for both arms identifies nothing."""
        self.assertRegex(self.body, r'treatment_preflight\.py --env "\$KEEP_ENV"[^\n]*\n[^\n]*&& PRE_OK=0',
                         "the control's preflight does not fail the run when the control CAN reach the rule")

    def test_every_arm_runs_the_full_workload(self):
        """The truncation check (09-10) shows V changing sign between 1,800 and 4,800 on Qwen. No short arms."""
        self.assertIn("hiloc4800/requests.jsonl", self.body)
        self.assertNotIn("--limit", self.body)

    def test_levels_parse_to_the_registered_pairs_and_unique_arm_names(self):
        script = """
        LEVELS="8:4 32:8"; SUFFIX=s1; M=q
        for LV in $LEVELS; do
          LV_CONC=${LV%%:*}; LV_SEQS=${LV##*:}
          echo "$LV_CONC $LV_SEQS t70_keep_${SUFFIX}c${LV_CONC}${M} t70_wait_${SUFFIX}c${LV_CONC}${M}"
        done"""
        r = subprocess.run(["bash", "-c", script], cwd=REPO, capture_output=True, text=True, timeout=30)
        got = [l.split() for l in r.stdout.strip().split("\n")]
        self.assertEqual(got, [["8", "4", "t70_keep_s1c8q", "t70_wait_s1c8q"],
                               ["32", "8", "t70_keep_s1c32q", "t70_wait_s1c32q"]])
        self.assertEqual(len({a for row in got for a in row[2:]}), 4, "arm names collide across levels")

    def test_the_pass_bar_is_the_same_number_in_the_runner_and_the_tool(self):
        self.assertIn("V_L > +100 ms with t > 3", self.body)
        tool = open(TOOL, errors="ignore").read()
        self.assertIn("PASS_MS, PASS_T = 100.0, 3.0", tool)

    def test_it_refuses_llama(self):
        r = subprocess.run(["bash", RUNNER, "llama"], cwd=REPO, capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 2)
        self.assertIn("Qwen", r.stderr)


class T70Analysis(unittest.TestCase):
    """Drive tools/t70_boundary.py itself, on arms shaped exactly like banked ones."""

    SUFFIX = "utest"
    # a class-scope comprehension cannot see class-level names, so this list is built at module scope
    ARMS = ARMS_UTEST

    def tearDown(self):
        for arm in self.ARMS:
            for p in (os.path.join(PC, f"{arm}.json"),
                      os.path.join(REPO, "logs", f"gate_v2_waits_{arm}.txt"),
                      os.path.join(REPO, "logs", f"serve_standard_lru_{arm}.log")):
                if os.path.exists(p):
                    os.remove(p)

    def run_tool(self):
        r = subprocess.run([PY, TOOL, "--suffix", self.SUFFIX, "--model", "q", "--levels", "8:4 32:8"],
                           cwd=REPO, capture_output=True, text=True, timeout=180)
        return r.stdout

    def build(self, light_gain_ms, heavy_gain_ms, heavy_is_heavier=True):
        """A pair per level: the control at a base TTFT, the treatment faster by <gain>."""
        n = 400
        for conc, gain in ((8, light_gain_ms), (32, heavy_gain_ms)):
            base = 1.0 if conc == 8 else (3.0 if heavy_is_heavier else 1.0)
            # both arms carry their own per-request jitter: a noiseless paired difference has no SE and no t,
            # which is not a thing a real arm can produce and not a thing the verdict should be tested on.
            keep = [base + 0.001 * ((i * 37) % 11) for i in range(n)]
            wait = [keep[i] - gain / 1000.0 + 0.001 * ((i * 23) % 7) - 0.003 for i in range(n)]
            _bank(f"t70_keep_{self.SUFFIX}c{conc}q", keep)
            _bank(f"t70_wait_{self.SUFFIX}c{conc}q", wait)
            lk = 1.0 if conc == 8 else (2.5 if heavy_is_heavier else 1.0)
            _waits(f"t70_keep_{self.SUFFIX}c{conc}q", [lk, lk])
            _waits(f"t70_wait_{self.SUFFIX}c{conc}q", [lk, lk])
            _serve(f"t70_wait_{self.SUFFIX}c{conc}q", 200 if conc == 32 else 5, 800)

    def test_a_rule_that_pays_only_at_the_heavy_level_reads_as_a_boundary(self):
        self.build(light_gain_ms=0.0, heavy_gain_ms=400.0)
        out = self.run_tool()
        self.assertIn("VERDICT: PASS", out)
        self.assertIn("the rule pays at concurrency 32", out)
        self.assertIn("MANIPULATION CHECK", out)
        self.assertIn("the heavier level IS heavier", out)

    def test_a_tie_at_every_level_reads_as_the_registered_null_not_a_pass(self):
        self.build(light_gain_ms=0.0, heavy_gain_ms=0.0)
        out = self.run_tool()
        self.assertIn("VERDICT: REGISTERED NULL", out)
        self.assertNotIn("VERDICT: PASS", out)

    def test_a_rule_that_loses_everywhere_meets_the_registered_fail(self):
        self.build(light_gain_ms=-400.0, heavy_gain_ms=-400.0)
        out = self.run_tool()
        self.assertIn("FAIL CONDITION MET", out)

    def test_a_tie_at_a_level_that_was_not_heavier_is_inconclusive(self):
        """The whole sweep is worthless if the heavy level was not heavy; that must not read as a null result."""
        self.build(light_gain_ms=0.0, heavy_gain_ms=0.0, heavy_is_heavier=False)
        out = self.run_tool()
        self.assertIn("THE LOAD DID NOT RISE", out)
        self.assertIn("VERDICT: INCONCLUSIVE", out)

    def test_the_registration_is_printed_before_any_number(self):
        self.build(light_gain_ms=0.0, heavy_gain_ms=400.0)
        out = self.run_tool()
        reg = out.index("PASSES if")
        first_v = out.index("V = always-fetch minus wait")
        self.assertLess(reg, first_v, "a number appears before the registration it is judged against")

    def test_the_deferral_share_is_reported_and_never_gates_the_verdict(self):
        """On Qwen an idle tier legitimately defers ~0%; the share is evidence for the mechanism, not a bar."""
        self.build(light_gain_ms=0.0, heavy_gain_ms=400.0)
        out = self.run_tool()
        self.assertIn("deferral share", out)
        self.assertIn("reported, not gated", out)
        self.assertIn("VERDICT: PASS", out)


if __name__ == "__main__":
    unittest.main()
