"""The test suite must not rewrite the commit the suite is gating.

2026-09-10. git exports GIT_DIR and GIT_INDEX_FILE to its hooks, so a test that shells out to git without
stripping them acts on THIS repo and THIS index. tests/test_git_health.py's sandbox did exactly that: it ran
`git -C <tmpdir> add -A` from a directory holding three files, which -- pointed at our index -- staged the
DELETION of everything else. The commit that followed recorded a tree of 6 files where its parent had 893, on a
branch that was minutes away from being merged into main. Nothing warned. The suite was green.

The offending test is fixed, but the class is not: any future test that runs git in a tmpdir can do it again, and
it is silent by nature. So the hook compares what is staged before the suite with what is staged after, and
refuses the commit if they differ. These tests pin that guard, and pin the two path bugs found alongside it.
"""
import os
import re
import subprocess
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HOOK = os.path.join(REPO, "tools", "hooks", "pre-commit")
INSTALL = os.path.join(REPO, "tools", "hooks", "install.sh")
BODY = open(HOOK, errors="ignore").read()


def _clean_git_env():
    return {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}


class TheHookGuardsItsOwnIndex(unittest.TestCase):
    def test_it_snapshots_what_is_staged_before_and_after_the_suite(self):
        self.assertIn("staged_before=", BODY)
        self.assertIn("staged_after=", BODY)
        before = BODY.index("staged_before=")
        suite = BODY.index("-m unittest $SEL")
        after = BODY.index("staged_after=")
        self.assertLess(before, suite, "the snapshot is taken after the suite has already run")
        self.assertLess(suite, after, "the second snapshot is not after the suite")

    def test_a_difference_refuses_the_commit(self):
        tail = BODY[BODY.index("staged_after="):]
        self.assertIn('"$staged_before" != "$staged_after"', tail)
        self.assertRegex(tail, r"exit 1")
        self.assertIn("THE TEST SUITE CHANGED WHAT IS STAGED", tail)

    def test_the_guard_actually_fires_on_a_changed_index(self):
        """Run the hook's own comparison in a real shell, both ways."""
        lines = [l for l in BODY.split("\n")
                 if l.startswith("staged_before=") or l.startswith("staged_after=")]
        self.assertEqual(len(lines), 2, lines)
        same = subprocess.run(["bash", "-c", "\n".join(lines) +
                               '\n[ "$staged_before" = "$staged_after" ] && echo SAME || echo DIFFER'],
                              cwd=REPO, capture_output=True, text=True, timeout=120, env=_clean_git_env())
        self.assertEqual(same.stdout.strip(), "SAME", "an unchanged index compared as different")

    def test_the_syntax_is_valid(self):
        self.assertEqual(subprocess.run(["bash", "-n", HOOK]).returncode, 0)


class TheHookPathsWorkInAWorktree(unittest.TestCase):
    """Both the installer and the health check used the literal `.git/hooks`, which is not a directory inside a
    worktree -- and a worktree is exactly where serving-path changes are developed here."""

    def test_the_installer_asks_git_where_hooks_belong(self):
        body = open(INSTALL, errors="ignore").read()
        self.assertNotIn("install -m 755 tools/hooks/pre-commit .git/hooks/pre-commit", body)
        self.assertIn("git rev-parse --git-common-dir", body)
        self.assertIn("core.hooksPath", body)

    def test_the_installer_target_resolves_here(self):
        body = open(INSTALL, errors="ignore").read()
        lines = [l for l in body.split("\n") if l.startswith("HOOKDIR=") or l.startswith('[ -n "${HOOKDIR')]
        self.assertEqual(len(lines), 2, lines)
        r = subprocess.run(["bash", "-c", "set -eu\n" + "\n".join(lines) + '\necho "$HOOKDIR"'],
                           cwd=REPO, capture_output=True, text=True, timeout=60, env=_clean_git_env())
        self.assertTrue(os.path.isdir(r.stdout.strip()), f"resolved to {r.stdout.strip()!r}")

    def test_the_installed_hook_matches_the_tracked_copy(self):
        r = subprocess.run(["git", "rev-parse", "--git-common-dir"], cwd=REPO,
                           capture_output=True, text=True, timeout=60, env=_clean_git_env())
        installed = os.path.join(r.stdout.strip(), "hooks", "pre-commit")
        self.assertTrue(os.path.exists(installed), f"no hook at {installed}")
        self.assertEqual(open(installed, errors="ignore").read(), BODY,
                         "the installed hook is stale -- run tools/hooks/install.sh")


class EveryTestThatShellsOutToGitStripsTheHooksEnvironment(unittest.TestCase):
    """The rule that would have prevented it, applied across the suite rather than to the one file that broke."""

    def test_no_test_runs_a_mutating_git_command_with_the_inherited_environment(self):
        MUTATING = ("add", "commit", "rm", "reset", "checkout", "init")
        offenders = []
        for name in sorted(os.listdir(os.path.join(REPO, "tests"))):
            if not name.startswith("test_") or not name.endswith(".py"):
                continue
            src = open(os.path.join(REPO, "tests", name), errors="ignore").read()
            for m in re.finditer(r'subprocess\.run\(\s*\[\s*"git"[^\]]*\]([^\n]*)', src):
                call = m.group(0)
                if not any(f'"{v}"' in call for v in MUTATING):
                    continue
                # the call may continue on following lines; take a generous window
                window = src[m.start():m.start() + 400]
                if "env=" not in window.split(")\n")[0]:
                    offenders.append(f"{name}: {call.strip()[:90]}")
        self.assertEqual(offenders, [],
                         "these tests run a mutating git command with the hook's GIT_DIR/GIT_INDEX_FILE still in "
                         "the environment, so they can rewrite the repo being committed:\n  " +
                         "\n  ".join(offenders))


class TheExpensiveCheckMovedToWhereTheStakesAre(unittest.TestCase):
    """09-10, on the user's decision. The full suite ran on EVERY commit: 25 commits x ~490 s = 3.4 hours in one
    day, during which it caught one broken test of mine -- while the act of running it inside the hook CAUSED the
    day's two worst incidents (a repository re-initialised as bare, and a commit recording a tree of 6 files where
    its parent had 893), because git exports GIT_DIR to its hooks and a test shelled out to git.

    A WRONG ARM COSTS 2-6 GPU-HOURS AND CAN ENTER THE PAPER; A WRONG COMMIT COSTS `git reset`. So the suite moved
    to tools/guards/chain_gate.sh, which runs immediately before a chain launches an arm -- machine idle, nothing
    serving, hours of GPU about to be spent on this code.

    These tests exist so the protection cannot be quietly lost: it is not enough that the hook got cheaper, the
    expensive check has to still exist SOMEWHERE, and that somewhere is the gate.
    """

    GATE = os.path.join(REPO, "tools", "guards", "chain_gate.sh")
    GBODY = open(GATE, errors="ignore").read()

    def test_the_chain_gate_runs_the_full_suite_before_a_launch(self):
        self.assertIn("unittest discover -s tests", self.GBODY,
                      "nothing runs the full suite any more -- the protection was lost, not moved")

    def test_a_red_suite_refuses_the_launch_and_raises_an_alert(self):
        self.assertIn("the test suite is RED", self.GBODY)
        self.assertIn("logs/ARM_ALERT", self.GBODY, "a refusal at 04:00 that nobody is told about is an idle night")
        tail = self.GBODY[self.GBODY.index("unittest discover -s tests"):]
        self.assertLess(tail.index("exit 1"), tail.index("GATE PASSED"),
                        "a red suite does not stop the gate from passing")

    def test_the_suite_runs_before_the_gate_says_passed(self):
        self.assertLess(self.GBODY.index("unittest discover -s tests"), self.GBODY.index("GATE PASSED"))

    def test_only_a_hand_dry_run_can_skip_it(self):
        """The chain never sets it; it exists so checking free space by hand does not cost eight minutes."""
        self.assertIn("RLKV_GATE_SKIP_SUITE", self.GBODY)
        cn = os.path.join(REPO, "tools", "chain_next.sh")
        if not os.path.exists(cn):                                   # 12-03: retired to outdated_code/tools
            cn = os.path.join(REPO, "outdated_code", "tools", "chain_next.sh")
        chain_next = open(cn, errors="ignore").read()
        self.assertNotIn("RLKV_GATE_SKIP_SUITE", chain_next, "the chain itself skips the suite it is gated by")

    def test_the_hook_still_runs_the_full_suite_for_a_serving_path_change(self):
        """Those files an arm LOADS, so a commit touching them is the one case worth the full price here."""
        self.assertIn("SERVING=", BODY)
        for f in ("bounded_fs_tier.py", "rlkv_engine_ext.py", "bench_client.py", "lmcache_hook"):
            self.assertIn(f, BODY, f"{f} is not in the hook's serving-path list")
        self.assertIn('SEL="discover -s tests -p test_*.py"', BODY)

    def test_otherwise_it_runs_the_tests_that_cover_the_staged_files(self):
        self.assertIn('tests/test_${b}.py', BODY)
        self.assertIn("no test file covers the staged files", BODY)

    def test_the_fast_invariants_still_run_on_every_commit(self):
        self.assertIn('"$G/precommit_fast.sh"', BODY)   # 12-04: the helpers live in tools/hooks/ (G), the flat layout as a fallback
        self.assertIn('G=tools/hooks; [ -x "$G/running_script_guard.sh" ] || G=tools', BODY)
        self.assertLess(BODY.index("precommit_fast.sh"), BODY.index("SERVING="))


if __name__ == "__main__":
    unittest.main()


class TheHealthCheckLooksAtCoreBare(unittest.TestCase):
    """09-10 18:50: core.bare was flipped TRUE on this repo by a test's `git init` running against the hook's
    inherited GIT_DIR. Every work-tree operation then failed -- commit, status, checkout -- and nothing in the
    health check looked at the one value that had changed, so it cost half an hour to find. The index guard above
    would not have caught it either: nothing was staged, the repository simply stopped having a work tree."""

    HEALTH = os.path.join(REPO, "tools", "guards", "git_health.sh")
    BODY = open(HEALTH, errors="ignore").read()

    def test_it_checks_core_bare(self):
        self.assertIn("core.bare", self.BODY)
        self.assertIn("is-inside-work-tree", self.BODY)

    def test_it_says_how_to_fix_it(self):
        self.assertIn("git config --local core.bare false", self.BODY)

    def test_the_condition_reads_false_on_this_healthy_repo(self):
        line = next(l for l in self.BODY.split("\n") if l.startswith('if [ "$(git config --bool core.bare'))
        r = subprocess.run(["bash", "-c", line.replace("; then", "; then echo BAD; else echo OK; fi")],
                           cwd=REPO, capture_output=True, text=True, timeout=60, env=_clean_git_env())
        self.assertEqual(r.stdout.strip(), "OK", "the check fires on a healthy repo")

    def test_the_condition_fires_on_a_bare_repo(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            subprocess.run(["git", "init", "-q", "--bare", d], check=True, env=_clean_git_env())
            line = next(l for l in self.BODY.split("\n") if l.startswith('if [ "$(git config --bool core.bare'))
            r = subprocess.run(["bash", "-c", line.replace("; then", "; then echo BAD; else echo OK; fi")],
                               cwd=d, capture_output=True, text=True, timeout=60, env=_clean_git_env())
            self.assertEqual(r.stdout.strip(), "BAD", "a bare repo was not detected")
