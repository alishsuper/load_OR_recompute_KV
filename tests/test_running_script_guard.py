"""Never rewrite a script a shell is executing (2026-09-07 13:18 -> 14:09).

A commit rewrote scripts/t36_admission_attest.sh while it was running its first arm. bash reads a script incrementally
by byte offset, so the running shell lost its footing: the runner banked the control arm at 13:30, then died with no
marker and no second arm, and the chain waiter sat on a marker that would never come. The rule was already written down;
this test covers the mechanism that now enforces it -- tools/hooks/running_script_guard.sh, called from .git/hooks/pre-commit
on every staged .sh file.
"""
import os
import subprocess
import tempfile
import textwrap
import time
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GUARD = os.path.join(REPO, "tools", "hooks", "running_script_guard.sh")


def run(args, env=None):
    """09-09: these tests inherited the caller's environment, so committing with RLKV_ALLOW_RUNNING_EDIT=1 leaked the
    override into the pre-commit suite and the tests asserting the guard REFUSES a running script all failed -- the
    override had disabled the behaviour under test. A test of "does this guard refuse?" has to own its environment;
    the override is now cleared unless a case sets it deliberately."""
    e = dict(os.environ)
    e.pop("RLKV_ALLOW_RUNNING_EDIT", None)
    e.update(env or {})
    return subprocess.run(["bash", GUARD] + args, cwd=REPO, capture_output=True, text=True, timeout=120, env=e)


class Guard(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.script = os.path.join(self.d, "sleeper.sh")
        with open(self.script, "w") as fh:
            fh.write("#!/bin/bash\nsleep 120\n")
        os.chmod(self.script, 0o755)

    def tearDown(self):
        p = getattr(self, "proc", None)
        if p and p.poll() is None:
            p.kill(); p.wait(timeout=10)

    def start(self):
        self.proc = subprocess.Popen(["bash", self.script])
        for _ in range(100):                     # wait for the process to be visible in /proc
            time.sleep(0.05)
            if os.path.exists(f"/proc/{self.proc.pid}/cmdline"):
                return
        self.fail("the sleeper never appeared")

    # ------------------------------------------------------------------ behaviour
    def test_a_running_script_is_refused_and_named_with_its_pid(self):
        self.start()
        r = run([self.script])
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("RUNNING SCRIPT(S)", r.stdout)
        self.assertIn(str(self.proc.pid), r.stdout)

    def test_an_idle_script_passes(self):
        r = run([self.script])                    # never started
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(r.stdout.strip(), "")

    def test_the_override_allows_it_and_says_so(self):
        self.start()
        r = run([self.script], env={"RLKV_ALLOW_RUNNING_EDIT": "1"})
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("explicit say-so", r.stdout)

    def test_a_relative_path_matches_an_absolute_command_line(self):
        """The hook passes git's repo-relative paths; the runner's command line may be absolute or relative."""
        rel = os.path.relpath(self.script, REPO)
        self.start()
        r = run([rel])
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)

    def test_no_arguments_is_a_no_op(self):
        self.assertEqual(run([]).returncode, 0)

    def test_the_guard_does_not_match_its_own_arguments(self):
        """The 09-02 self-matching-literal lesson: naming a path must not make the guard see itself."""
        r = run([os.path.join(REPO, "scripts", "t30_wait_rule.sh")])
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_a_script_named_only_as_an_argument_is_not_running(self):
        """09-07 22:30: `bash tools/chain_next.sh LOG PAT scripts/x.sh arg` is executing chain_next -- x.sh is the name of
        what it will launch later. Matching every .sh in argv refused a legitimate commit. Only the executed script counts."""
        launched = os.path.join(self.d, "launched.sh")
        with open(launched, "w") as fh:
            fh.write("#!/bin/bash\nsleep 120\n")
        os.chmod(launched, 0o755)
        self.proc = subprocess.Popen(["bash", self.script, "some-log", "PATTERN", launched, "b1"])
        for _ in range(100):
            time.sleep(0.05)
            if os.path.exists(f"/proc/{self.proc.pid}/cmdline"):
                break
        self.assertEqual(run([launched]).returncode, 0, "named as an argument, not executed")
        self.assertEqual(run([self.script]).returncode, 1, "the script the shell is executing is still caught")

    def test_bash_dash_c_is_not_mistaken_for_a_script(self):
        self.proc = subprocess.Popen(["bash", "-c", f"sleep 120  # {self.script}"])
        for _ in range(100):
            time.sleep(0.05)
            if os.path.exists(f"/proc/{self.proc.pid}/cmdline"):
                break
        self.assertEqual(run([self.script]).returncode, 0, "a -c command mentioning the path is not executing it")


class HookWiring(unittest.TestCase):
    def test_pre_commit_runs_the_guard_on_staged_shell_scripts_before_the_suite(self):
        path = os.path.join(REPO, ".git", "hooks", "pre-commit")
        if not os.path.exists(path):
            self.skipTest("no pre-commit hook in this checkout")
        body = open(path).read()
        # 12-04: the hook finds its guards in tools/hooks/ (or flat tools/ on an older tree) through $G; either spelling runs the guard
        self.assertRegex(body, r'(tools/hooks/running_script_guard\.sh|"\$G/running_script_guard\.sh") \$staged')
        self.assertIn('git diff --cached --name-only --diff-filter=ACM | grep -E "\\.sh$"', body)
        self.assertIn("RLKV_ALLOW_RUNNING_EDIT=1", body)
        self.assertLess(body.index("running_script_guard.sh"), body.index("-m unittest $SEL"),
                        "the guard must run before the 5-minute suite, not after it")

    def test_the_guard_is_executable_and_documented(self):
        self.assertTrue(os.access(GUARD, os.X_OK))
        head = open(GUARD).read()[:2000]
        for k in ("REFUSE TO REWRITE A SCRIPT THAT IS CURRENTLY EXECUTING", "byte offset", "RLKV_ALLOW_RUNNING_EDIT"):
            self.assertIn(k, head, k)


class LauncherContract(unittest.TestCase):
    """Every merge-then-launch wrapper must refuse rather than start an engine on a dirty or broken tree (T37b's pattern,
    reused by T54 and T56). The serving-path merge is what check 9 forbids mid-chain, so the wrapper is the enforcement."""

    LAUNCHERS = ("t37b_launch.sh", "t54_launch.sh", "t56_launch.sh")

    def test_each_launcher_refuses_a_running_engine_dirty_paths_a_failed_merge_and_red_tests(self):
        for name in self.LAUNCHERS:
            path = os.path.join(REPO, "scripts", name)
            if not os.path.exists(path):
                continue
            b = open(path).read()
            self.assertIn('pgrep -f "${V}serve"', b, name)                      # split literal, never the bare name
            self.assertIn("git status --porcelain --", b, name)
            self.assertIn("git merge --abort", b, name)
            self.assertIn("ARM_FAILED", b, name)
            self.assertIn("-m unittest", b, name)
            self.assertIn("no engine started", b, name)
            self.assertIn("git merge-base --is-ancestor", b, name)             # a second run must not re-merge
            self.assertEqual(subprocess.run(["bash", "-n", path]).returncode, 0, name)
            for lit in ("vllm serve", "bench_client"):
                for line in b.splitlines():
                    if "pgrep" in line or "pkill" in line:
                        self.assertNotIn(lit, line, f"{name}: {line}")


if __name__ == "__main__":
    unittest.main()
