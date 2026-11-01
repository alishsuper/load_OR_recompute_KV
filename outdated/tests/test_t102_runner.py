"""T102 (2026-09-19): the two-phase runner, its analysis and its marker-time launcher.

The runner is T53/T76's shared machinery with two phases (Llama-2 TP2 2 x 200 GB, then Qwen2.5 TP1 1 x 400 GB) and ONE
gated env on both models. The launcher is the unusual part: the serving-path change cannot be committed while T96's
session is live (check 9 compares serving-path files across a pair, by the letter), so it waits for T96's terminal
marker, applies the worktree's patch to main, runs the patch's own tests, commits, gates (full suite + drive + GPU) and
only then starts the runner -- and on any failure it reverts the patch, writes a terminal marker and starts nothing."""
import os
import re
import subprocess
import sys
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
import t102_analysis as ta  # noqa: E402

RUNNER = open(os.path.join(REPO, "scripts", "t102_gated_admission.sh")).read()
CODE = "\n".join(l for l in RUNNER.splitlines() if not l.lstrip().startswith("#"))
LAUNCHER = open(os.path.join(REPO, "scripts", "gated_t102_launch.sh")).read()
LCODE = "\n".join(l for l in LAUNCHER.splitlines() if not l.lstrip().startswith("#"))


class Runner(unittest.TestCase):
    def test_it_parses_and_runs_two_arms_per_model_in_phase_order(self):
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, "scripts", "t102_gated_admission.sh")]).returncode, 0)
        seq = re.findall(r"^(phase_llama|phase_qwen|lm_run \$\{LMP\}(\w+))", CODE, re.M)
        order = [a if a.startswith("phase") else b for a, b in seq]
        self.assertEqual(order[-6:], ["phase_llama", "l_cpuonly", "l_gated", "phase_qwen", "q_disk", "q_gated"])

    def test_the_gated_env_is_the_same_on_both_models_but_for_the_measured_prefill_constant(self):
        l = re.search(r'^GATED_ENV_L="(.*)"$', CODE, re.M).group(1); q = re.search(r'^GATED_ENV_Q="(.*)"$', CODE, re.M).group(1)
        self.assertEqual(l.replace("$PREFILL_US_L", "X"), q.replace("$PREFILL_US_Q", "X"))
        for need in ("RLKV_LMCACHE_GATE_MODE=wait", "RLKV_LMCACHE_ADMIT_MIN_TOUCH=2", "RLKV_LMCACHE_ADMIT_GATED=1"):
            self.assertIn(need, l)

    def test_each_phase_sets_its_own_model_constants_and_no_store_all_llama_arm_runs(self):
        self.assertIn("phase_llama() { MODEL=$PWD/models/llama-2-7b-hf; TP=2; KV_BYTES=17179869184; LM_DISK_GB=200;", CODE)
        self.assertIn("phase_qwen()  { MODEL=Qwen/Qwen2.5-7B-Instruct;  TP=1; KV_BYTES=3758096384;  LM_DISK_GB=400;", CODE)
        self.assertNotRegex(CODE, r"lm_run \$\{LMP\}l_disk\b", "the minimal-write week: the store-all Llama arm is banked three times already")

    def test_the_preflight_demands_the_whole_gated_sequence_and_clean_controls(self):
        for env in ("GATED_ENV_L", "GATED_ENV_Q"):
            call = re.search(r'--env "\$%s" \\\n[^\n]*\\\n[^\n]*' % env, CODE).group(0)
            for c in ("admit_gate_shadow", "admit_gate_passthrough", "admit_gate_latched", "admit_declined", "admit_stored", "wait_defer", "wait_fetch"):
                self.assertIn(f"--expect {c}", call, f"{env}: {c}")
        self.assertIn('--expect admit_gate_shadow --name "controls (must NOT sample the gate)" >> $LOG 2>&1 && PRE_OK=0', CODE)

    def test_whether_the_gate_latched_is_a_result_not_a_verify_condition(self):
        verify = CODE.split("# ---")[0] if "# ---" in CODE else CODE
        block = CODE[CODE.index("WOK=1"):CODE.index('ARMS="')]
        self.assertIn("admit_gate_shadow", block); self.assertIn("LMCACHE GATED ADMISSION INERT", block)
        self.assertNotRegex(block, r'admit_gate_latched "\$L"\)" -(gt|eq)', "a latch is the finding on Llama and its absence the finding on Qwen")

    def test_markers_and_the_tested_analysis(self):
        self.assertIn('tools/t102_analysis.py "$LMP" --store-all-gb "$T76_DISK_WRITE_GB"', CODE)
        for m in ("=== T102 COMPLETE", "=== T102 FAILED", "=== T102 NOT RUN"):
            self.assertIn(m, CODE)
        self.assertIn("--unit=rlkv-t102-${ARM}", CODE)


class Analysis(unittest.TestCase):
    def test_qwen(self):
        self.assertEqual(ta.qwen_verdict(+20, False)[0], "PASS")
        self.assertEqual(ta.qwen_verdict(-60, False)[0], "PASS")
        self.assertEqual(ta.qwen_verdict(+20, True)[0], "FAIL", "latching where reads win is the failure this arm exists to rule out")
        self.assertEqual(ta.qwen_verdict(+1033, False)[0], "FAIL")
        self.assertEqual(ta.qwen_verdict(+180, False)[0], "INCONCLUSIVE")

    def test_llama(self):
        self.assertEqual(ta.llama_verdict(+20, True, 640, 2232)[0], "PASS")
        self.assertEqual(ta.llama_verdict(+20, False, 2300, 2232)[0], "FAIL", "never latching on Llama is store-all under a treatment's name")
        self.assertEqual(ta.llama_verdict(+900, True, 640, 2232)[0], "FAIL")
        v, d = ta.llama_verdict(+120, True, 900, 2232)
        self.assertEqual(v, "INCONCLUSIVE"); self.assertIn("warm-up", d)
        v, d = ta.llama_verdict(+420, True, 600, 2232)
        self.assertEqual(v, "INCONCLUSIVE"); self.assertIn("parity", d)

    def test_overall(self):
        self.assertTrue(ta.overall("PASS", "PASS").startswith("PASS"))
        self.assertTrue(ta.overall("PASS", "FAIL").startswith("FAIL"))
        self.assertTrue(ta.overall("PASS", "INCONCLUSIVE").startswith("INCONCLUSIVE"))

    def test_counters_take_the_maximum_across_processes(self):
        text = "stats: admit_offers=10 admit_gate_latched=0\nstats: admit_offers=25 admit_gate_latched=1 admit_gate_latched_at=41\n"
        c = ta.counters(text)
        self.assertEqual((c["admit_offers"], c["admit_gate_latched"], c["admit_gate_latched_at"]), (25, 1, 41))
        self.assertEqual(ta.counters("")["admit_offers"], 0)


class Launcher(unittest.TestCase):
    def test_it_parses_and_is_not_named_like_a_runner(self):
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, "scripts", "gated_t102_launch.sh")]).returncode, 0)
        # tools/mid_run_commit_guard.sh reads `bash scripts/t[0-9]...sh` as a live multi-arm RUNNER. A launcher that matched
        # would refuse its own commit at the marker -- the one moment no runner is alive.
        self.assertIsNone(re.match(r"t[0-9]", "gated_t102_launch.sh"))

    def test_it_waits_for_t96s_terminal_marker_and_a_quiet_box_before_touching_main(self):
        self.assertIn("=== T96 (COMPLETE|FAILED|NOT RUN)", LCODE)
        i_wait = LCODE.index("=== T96 (COMPLETE|FAILED|NOT RUN)"); i_apply = LCODE.index("git apply --index")
        self.assertLess(i_wait, i_apply)
        self.assertIn("pgrep -f \"${V}serve\"", LCODE[:i_apply]); self.assertIn("bash scripts/t[0-9]", LCODE[:i_apply])

    def test_a_failed_patch_is_reverted_and_nothing_starts(self):
        self.assertIn("git apply -R --index", LCODE)
        self.assertGreaterEqual(len(re.findall(r'echo "=== T102 (?:NOT RUN|FINISHED)[^"]*"', LAUNCHER)), 2)
        self.assertIn("logs/ARM_ALERT", LCODE)
        i_tests = LCODE.index("tests.test_t102_gated_admission"); i_commit = LCODE.index("git commit"); i_gate = LCODE.index("tools/chain_gate.sh"); i_run = LCODE.index("bash scripts/t102_gated_admission.sh")
        self.assertLess(i_tests, i_commit); self.assertLess(i_commit, i_gate); self.assertLess(i_gate, i_run)
        self.assertNotIn("RLKV_ALLOW_MIDRUN_COMMIT", LCODE, "no override: at the marker no session is live, so the guard passes on its own")
        self.assertNotIn("reset --hard", LCODE)

    def test_untracked_banked_results_are_not_dirt(self):
        """09-20 01:16: the first launch aborted on T96's own untracked result files and the machine idled for eleven hours."""
        self.assertIn("git status --porcelain | grep -v '^?? results/'", LCODE)
        self.assertNotRegex(LCODE, r'\[ -z "\$\(git status --porcelain\)" \]', "a bare porcelain check reads banked arms as dirt")
        d = __import__("tempfile").mkdtemp()
        try:
            run = lambda *a: subprocess.run(a, cwd=d, capture_output=True, text=True, env={k: v for k, v in os.environ.items() if not k.startswith("GIT_")})
            run("git", "init", "-q"); os.makedirs(os.path.join(d, "results", "prefetch_ceiling"))
            open(os.path.join(d, "results", "prefetch_ceiling", "lm_x.json"), "w").write("{}")
            clean = run("bash", "-c", "DIRT=$(git status --porcelain | grep -v '^?? results/' || true); [ -z \"$DIRT\" ] && echo CLEAN || echo DIRTY").stdout.strip()
            self.assertEqual(clean, "CLEAN", "an untracked banked arm must not stop a launch")
            open(os.path.join(d, "stray.py"), "w").write("x = 1\n")
            dirty = run("bash", "-c", "DIRT=$(git status --porcelain | grep -v '^?? results/' || true); [ -z \"$DIRT\" ] && echo CLEAN || echo DIRTY").stdout.strip()
            self.assertEqual(dirty, "DIRTY", "anything else untracked still must")
        finally:
            __import__("shutil").rmtree(d, ignore_errors=True)

    def test_no_engine_or_client_literal(self):
        for body in (LAUNCHER, RUNNER):
            self.assertNotIn("vllm serve", body.replace(".venv_lmcache/bin/vllm $SERVE_CMD", "")); self.assertNotIn("bench_client", body)


if __name__ == "__main__":
    unittest.main()
