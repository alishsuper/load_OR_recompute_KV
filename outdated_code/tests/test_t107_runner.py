"""T107 (2026-09-20): T102's Llama pair, re-run with one latch per engine -- the runner, the launcher, the analysis option.

The runner is scripts/t102_gated_admission.sh with the Qwen phase removed: the SAME gated env, the same machinery, a
control in the same session. What is pinned: that it IS the same (a re-run that quietly differs measures something
else), that its preflight proves the T102b hook is the one loaded, that the launcher banks T102's loose arm file before
anything else (an untracked result stamps the next arm dirty -- T96's PAIRING WARN), applies the patch only if it applies
cleanly, and starts nothing on any failure; and that the analysis can take the Llama pair from the re-run's prefix
without pooling it with the defective arm."""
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
sys.path.insert(0, os.path.join(REPO, "tools"))
import t102_analysis as ta  # noqa: E402


def read(*parts):
    with open(os.path.join(REPO, *parts), encoding="utf-8") as fh:
        return fh.read()


def code(text):
    return "\n".join(l for l in text.splitlines() if not l.lstrip().startswith("#"))


T102 = read("scripts", "t102_gated_admission.sh"); T107 = read("scripts", "t107_gated_llama_pair.sh")
C102, C107 = code(T102), code(T107)
LAUNCHER = read("scripts", "gated_t107_launch.sh"); LCODE = code(LAUNCHER)


class Runner(unittest.TestCase):
    def test_it_parses_and_runs_the_llama_pair_only_control_first(self):
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, "scripts", "t107_gated_llama_pair.sh")]).returncode, 0)
        seq = re.findall(r"^(phase_llama|phase_qwen|lm_run \$\{LMP\}(\w+))", C107, re.M)
        self.assertEqual([a if a.startswith("phase") else b for a, b in seq][-3:], ["phase_llama", "l_cpuonly", "l_gated"])
        self.assertNotRegex(C107, r"^phase_qwen\s*$", "TP=1 has one rank: nothing to re-run")
        self.assertNotRegex(C107, r"lm_run \$\{LMP\}q_")
        self.assertIn('ARMS="${LMP}l_cpuonly ${LMP}l_gated"', C107)

    def test_the_gated_env_and_the_constants_are_t102s_byte_for_byte(self):
        for pat in (r'^GATED_ENV_L=".*"$', r"^PREFILL_US_L=\d+", r"^LM_CPU_GB=.*$", r"^T76_DISK_WRITE_GB=\d+", r"^phase_llama\(\) \{.*$", r'^CTRL_ENV="".*$'):
            a, b = re.search(pat, C102, re.M), re.search(pat, C107, re.M)
            self.assertTrue(a and b, pat); self.assertEqual(a.group(0), b.group(0), pat)

    def test_the_machinery_is_t102s_verbatim(self):
        def machinery(c):
            return c[c.index("hard_teardown() {"):c.index("\nphase_llama\nlm_run")].replace("rlkv-t102-", "rlkv-tNNN-").replace("rlkv-t107-", "rlkv-tNNN-")
        self.assertEqual(machinery(C102), machinery(C107), "lm_arm / lm_run / teardown / effect gate / ENOSPC guard must not drift in a re-run")
        self.assertIn("--unit=rlkv-t107-${ARM}", C107)

    def test_the_preflight_proves_the_t102b_hook_is_loaded_and_the_control_carries_nothing(self):
        call = re.search(r'--env "\$GATED_ENV_L" \\\n[^\n]*\\\n[^\n]*\\\n[^\n]*', C107).group(0)
        for c in ("admit_gate_shadow", "admit_gate_passthrough", "admit_gate_latched", "admit_declined", "admit_stored", "admit_gate_published"):
            self.assertIn(f"--expect {c}", call, c)
        self.assertIn('--expect admit_gate_shadow --name "controls (must NOT sample the gate)" >> $LOG 2>&1 && PRE_OK=0', C107)
        self.assertNotIn("GATED_ENV_Q\" \\", C107, "no Qwen probe in a Llama-only runner")

    def test_its_own_names_markers_and_the_analysis_with_the_re_run_prefix(self):
        self.assertIn("SUFFIX=${1:-g2}", C107)
        self.assertIn("LOG=logs/t107_gated_llama_pair${SFX}_chain.log", C107)
        for m in ("=== T107 COMPLETE", "=== T107 FAILED", "=== T107 NOT RUN"):
            self.assertIn(m, C107)
        self.assertNotIn("=== T102", C107, "a T102 marker here would wake T102's waiters")
        self.assertIn('tools/t102_analysis.py lm_g1 --llama-lmp "$LMP" --store-all-gb "$T76_DISK_WRITE_GB"', C107)
        self.assertIn("rank_latches", C107)

    def test_the_header_states_the_expected_miss_before_the_run(self):
        self.assertIn("the write bar is expected", T107); self.assertIn("INCONCLUSIVE-on-writes", T107)
        self.assertIn("KNOWN LIMIT, NOT FIXED HERE", T107)

    def test_no_engine_or_client_literal(self):
        for body in (LAUNCHER, T107):
            self.assertNotIn("vllm serve", body.replace(".venv_lmcache/bin/vllm $SERVE_CMD", "")); self.assertNotIn("bench_client", body)


LOOSE_SED = r"""sed -n 's/^?? \(results\/prefetch_ceiling\/lm_g1[a-z_]*\.json\)$/\1/p'"""


class Launcher(unittest.TestCase):
    def test_it_parses_and_is_not_named_like_a_runner(self):
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, "scripts", "gated_t107_launch.sh")]).returncode, 0)
        self.assertIsNone(re.match(r"t[0-9]", "gated_t107_launch.sh"))

    def test_order_marker_quiet_holds_loose_files_check_apply_tests_commit_gate_run(self):
        idx = [LCODE.index(x) for x in ("=== T102 (COMPLETE|FAILED|NOT RUN)", 'pgrep -f "${V}serve"', "logs/DRIVE_HOLD", "LOOSE=$(", "DIRT=$(",
                                        "git apply --index --check", 'git apply --index "$PATCH"', "tests.test_t102b_shared_latch",
                                        'git commit -q -F "$MSG"', "tools/chain_gate.sh scripts/t107_gated_llama_pair.sh",
                                        "bash scripts/t107_gated_llama_pair.sh")]
        self.assertEqual(idx, sorted(idx))
        self.assertIn("tests.test_t107_runner", LCODE)

    def test_a_failure_reverses_the_patch_alerts_and_starts_nothing(self):
        self.assertIn("git apply -R --index", LCODE); self.assertIn("logs/ARM_ALERT", LCODE)
        self.assertGreaterEqual(len(re.findall(r'echo "=== T107 (?:NOT RUN|FINISHED)[^"]*"', LAUNCHER)), 2)
        for banned in ("RLKV_ALLOW_MIDRUN_COMMIT", "RLKV_ALLOW_RUNNING_EDIT", "reset --hard", "DRIVE_ALLOW", "--no-verify"):
            self.assertNotIn(banned, LCODE, banned)

    def test_an_alert_or_a_drive_hold_stops_it_before_the_tree_is_touched(self):
        i_hold = LCODE.index("logs/DRIVE_HOLD"); i_alert = LCODE.index("[ -e logs/ARM_ALERT ]"); i_first_git_write = LCODE.index("git add")
        self.assertLess(i_alert, i_first_git_write); self.assertLess(i_hold, i_first_git_write)

    def test_the_patch_is_not_pinned_to_mains_head_because_main_moves_between_arms(self):
        self.assertNotIn('rev-parse HEAD)" = "$(git -C "$WT" rev-parse HEAD)"', LCODE)
        self.assertIn("git apply --index --check", LCODE)

    def test_only_the_finished_sessions_arm_files_are_banked_by_the_loose_step(self):
        self.assertIn(LOOSE_SED, LCODE)
        d = tempfile.mkdtemp()
        try:
            env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
            run = lambda *a: subprocess.run(a, cwd=d, capture_output=True, text=True, env=env)
            run("git", "init", "-q"); os.makedirs(os.path.join(d, "results", "prefetch_ceiling")); os.makedirs(os.path.join(d, "results", "notes"))
            for f in ("results/prefetch_ceiling/lm_g1l_cpuonly.json", "results/notes/old.md"):      # tracked, as on main: porcelain then lists files, not dirs
                open(os.path.join(d, f), "w").write("{}")
            run("git", "add", "-A"); run("git", "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "base")
            for f in ("results/prefetch_ceiling/lm_g1q_gated.json", "results/prefetch_ceiling/lm_g1q_gated.json.partial.json",
                      "results/prefetch_ceiling/lm_zz_other.json", "results/notes/x.md", "stray.py"):
                open(os.path.join(d, f), "w").write("{}")
            out = run("bash", "-c", "git status --porcelain | " + LOOSE_SED).stdout.split()
            self.assertEqual(out, ["results/prefetch_ceiling/lm_g1q_gated.json"], "not the partial, not another set's arm, not a note, not a stray")
        finally:
            shutil.rmtree(d, ignore_errors=True)


def _arm(d, name, base, n=60):
    rows = [{"index": i, "ttft": base + 0.001 * (i % 7), "error": None} for i in range(n)]
    json.dump({"results": rows}, open(os.path.join(d, "results", "prefetch_ceiling", f"{name}.json"), "w"))


STAT = ("(%s pid=%d) [2026-09-20 17:0%d:00,000] LMCache WARNING: RLKV-LMCACHE gate stats: wait_decisions=300 wait_defer=200 wait_fetch=100 "
        "wait_svc_mbps=850 admit_offers=20000 admit_declined=9000 admit_stored=11000 admit_gate_shadow=81 admit_gate_lose=30 admit_gate_latched=%d "
        "admit_gate_latched_at=%d admit_gate_passthrough=4000 admit_gate_shadow_after=200 admit_gate_lose_after=%d\n")


class AnalysisOption(unittest.TestCase):
    def _run(self, tp0_latched, argv=("lm_g1", "--llama-lmp", "lm_g2")):
        d = tempfile.mkdtemp(); cwd = os.getcwd()
        try:
            os.makedirs(os.path.join(d, "results", "prefetch_ceiling")); os.makedirs(os.path.join(d, "logs"))
            _arm(d, "lm_g2l_cpuonly", 7.60); _arm(d, "lm_g2l_gated", 7.65); _arm(d, "lm_g1q_disk", 3.70); _arm(d, "lm_g1q_gated", 3.71)
            _arm(d, "lm_g1l_cpuonly", 7.63); _arm(d, "lm_g1l_gated", 8.31)            # the defective pair: present, never read
            open(os.path.join(d, "logs", "serve_lmcache_lm_g2l_gated.log"), "w").write(
                STAT % ("Worker_TP1", 11, 1, 1, 81, 4) + STAT % ("Worker_TP0", 10, 2, tp0_latched, 81 if tp0_latched else 0, 4))
            open(os.path.join(d, "logs", "serve_lmcache_lm_g1l_gated.log"), "w").write(
                STAT % ("Worker_TP1", 11, 1, 1, 81, 183) + STAT % ("Worker_TP0", 10, 2, 0, 0, 0))   # 09-20 as it happened
            open(os.path.join(d, "logs", "serve_lmcache_lm_g1q_gated.log"), "w").write(
                "(EngineCore pid=9) RLKV-LMCACHE gate stats: admit_offers=9000 admit_stored=9000 admit_gate_shadow=600 admit_gate_lose=0 admit_gate_latched=0\n")
            json.dump({"bytes_read": 7e11, "bytes_written": 6.2e11}, open(os.path.join(d, "logs", "device_reads_lm_g2l_gated.json"), "w"))
            os.chdir(d); buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                ta.main(list(argv))
            return buf.getvalue()
        finally:
            os.chdir(cwd); shutil.rmtree(d, ignore_errors=True)

    def test_the_llama_half_comes_from_the_re_run_and_says_so(self):
        out = self._run(tp0_latched=1)
        self.assertIn("LLAMA HALF FROM THE RE-RUN lm_g2", out); self.assertIn("not pooled", out)
        self.assertIn("lm_g2l_gated", out); self.assertNotIn("lm_g1l_gated  ", out)
        self.assertRegex(out, r"tL llama cpu-only -> GATED\s+\+50 "); self.assertIn("LLAMA PASS", out); self.assertIn("QWEN  PASS", out)

    def test_a_rank_split_in_the_re_run_is_still_caught(self):
        out = self._run(tp0_latched=0)
        self.assertIn("RANKS DISAGREE", out); self.assertIn("LLAMA INCONCLUSIVE", out)

    def test_without_the_option_the_original_pair_is_read_and_its_rank_split_is_reported(self):
        out = self._run(tp0_latched=1, argv=("lm_g1",))
        self.assertNotIn("RE-RUN", out); self.assertIn("lm_g1l_gated", out)
        self.assertIn("RANKS DISAGREE", out); self.assertIn("LLAMA INCONCLUSIVE", out); self.assertIn("SOME tensor-parallel ranks", out)
        self.assertIn("STILL declines", out, "183 of 200 lost after the latch is not 'admission's own footprint'")


if __name__ == "__main__":
    unittest.main()
