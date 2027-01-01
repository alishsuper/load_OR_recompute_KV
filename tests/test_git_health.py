"""tools/guards/git_health.sh and tools/hooks/precommit_fast.sh (2026-09-10, at the user's request).

"Can we create some guard for git issues, so in the future we resolve them earlier?"

Every check in git_health.sh exists because that thing actually went wrong, silently, in this project:
a hook that lived only in .git/hooks so a fresh clone had none; a worktree under /tmp that a reboot would
erase while git still believed in it; a provenance flag that has stamped True on every arm this week and
therefore cannot fail; and three commits in one morning refused after a ~400-second suite for invariants
that cost half a second.

The guard is READ-ONLY on purpose. A tool that rewrites git state unattended is a worse problem than any
it solves, and one test here pins that.
"""
import os
import re
import shutil
import subprocess
import tempfile
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
H = os.path.join(REPO, "tools", "guards", "git_health.sh")
F = os.path.join(REPO, "tools", "hooks", "precommit_fast.sh")
HOOK = os.path.join(REPO, "tools", "hooks", "pre-commit")



def _clean_git_env():
    """The environment for git commands that must act on a SCRATCH repo, not on ours.

    2026-09-10: this suite is run by the pre-commit hook, and git exports GIT_DIR, GIT_INDEX_FILE and friends to
    its hooks. A `git -C <tmpdir> commit` inherits them and quietly operates on the REPO BEING COMMITTED instead
    of the sandbox -- so these tests passed when run by hand and failed only from inside the hook, which is the
    one context where a failure blocks work. Strip every GIT_* variable; -C and the explicit -c settings then
    fully determine where the command acts.
    """
    return {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}


def run(script, cwd=REPO, args=()):
    # env is scrubbed of GIT_* for the same reason the sandbox's git calls are: this suite runs from inside the
    # pre-commit hook, where git exports GIT_DIR and GIT_INDEX_FILE. git_health.sh asks git which repo it is in,
    # so an inherited GIT_DIR makes it report on the repo being COMMITTED while the test believes it is looking
    # at a sandbox -- and the sandbox tests then pass or fail for reasons that have nothing to do with them.
    # cwd alone must decide which repo a check reads.
    p = subprocess.run(["bash", script, *args], cwd=cwd, capture_output=True, text=True, timeout=300,
                       env=_clean_git_env())
    return p.returncode, p.stdout + p.stderr


class ItIsReadOnly(unittest.TestCase):
    def test_it_never_mutates_git_state(self):
        """A guard that 'fixes' git unattended is worse than the problems it finds."""
        body = open(H, encoding="utf-8").read()
        code = re.sub(r"(?m)^\s*#.*$", "", body)
        code = re.sub(r'"[^"]*"', '""', code)          # the prose inside messages is not a command
        # `git stash list` and `git worktree list` are READS; only the mutating forms are dangerous here.
        for danger in ("git reset", "git checkout", "git clean", "rm -rf", "git commit", "git add",
                       "git stash push", "git stash save", "git stash pop", "git stash apply",
                       "worktree prune", "worktree remove"):
            self.assertNotIn(danger, code, f"git_health.sh runs {danger!r}; it must only REPORT")

    def test_the_repo_is_healthy_right_now(self):
        rc, out = run(H)
        self.assertIn(rc, (0, 2), "git_health reports problems in the live repo:\n" + out)
        self.assertIn("VERDICT", out)



class ItCatchesWhatActuallyWentWrong(unittest.TestCase):
    def _sandbox(self):
        d = tempfile.mkdtemp()
        env = _clean_git_env()
        subprocess.run(["git", "init", "-q", "-b", "main", d], check=True, env=env)
        os.makedirs(os.path.join(d, "tools", "hooks"))
        os.makedirs(os.path.join(d, "tools", "guards"))   # 12-04: tools/ in subfolders
        shutil.copy(H, os.path.join(d, "tools", "guards", "git_health.sh"))
        shutil.copy(HOOK, os.path.join(d, "tools", "hooks", "pre-commit"))
        open(os.path.join(d, "seed"), "w").write("x")
        subprocess.run(["git", "-C", d, "add", "-A"], check=True, env=env)
        subprocess.run(["git", "-C", d, "-c", "user.email=t@t", "-c", "user.name=t",
                        "commit", "-qm", "seed"], check=True, env=env)
        return d

    def test_a_missing_hook_is_a_failure_not_a_warning(self):
        """It was untracked for months: a fresh clone had no guard at all and nothing said so."""
        d = self._sandbox()
        try:
            rc, out = run(os.path.join(d, "tools", "guards", "git_health.sh"), cwd=d)
            self.assertEqual(rc, 1, out)
            self.assertIn("pre-commit hook is NOT installed", out)
        finally:
            shutil.rmtree(d, ignore_errors=True)

    def test_a_stale_index_lock_is_caught(self):
        """A stale lock makes every later commit fail with a message that does not name the cause."""
        d = self._sandbox()
        try:
            open(os.path.join(d, ".git", "index.lock"), "w").close()
            rc, out = run(os.path.join(d, "tools", "guards", "git_health.sh"), cwd=d)
            self.assertEqual(rc, 1, out)
            self.assertIn("stale lock", out)
        finally:
            shutil.rmtree(d, ignore_errors=True)

    def test_a_detached_head_is_caught(self):
        """Commits made there are unreachable the moment you check anything else out."""
        d = self._sandbox()
        try:
            sha = subprocess.run(["git", "-C", d, "rev-parse", "HEAD"],
                                 capture_output=True, text=True, env=_clean_git_env()).stdout.strip()
            subprocess.run(["git", "-C", d, "checkout", "-q", "--detach", sha], check=True, env=_clean_git_env())
            rc, out = run(os.path.join(d, "tools", "guards", "git_health.sh"), cwd=d)
            self.assertEqual(rc, 1, out)
            self.assertIn("DETACHED HEAD", out)
        finally:
            shutil.rmtree(d, ignore_errors=True)

    def test_main_is_not_counted_as_its_own_side_worktree(self):
        """It reported '6 of 5', which is how a counter says it is counting the wrong set."""
        rc, out = run(H)
        m = re.search(r"(\d+) of (\d+) side worktrees", out)
        if m:
            self.assertLessEqual(int(m.group(1)), int(m.group(2)),
                                 f"more merged side worktrees than side worktrees: {m.group(0)}")

    def test_it_reports_the_provenance_flag_that_cannot_fail(self):
        """git_dirty has stamped True on every arm this week; a flag that never varies records nothing."""
        rc, out = run(H)
        self.assertRegex(out, r"git_dirty will stamp (TRUE|FALSE)",
                         "the guard says nothing about the flag every arm carries")


class TheFastGateComesFirst(unittest.TestCase):
    def test_the_hook_runs_the_fast_invariants_before_the_full_suite(self):
        body = open(HOOK, encoding="utf-8").read()
        self.assertIn("precommit_fast.sh", body, "the hook does not run the fast invariants at all")
        self.assertLess(body.index("precommit_fast.sh"), body.index("-m unittest $SEL"),
                        "the fast gate must precede the ~400-second suite, or it saves nothing")

    def test_it_passes_on_the_live_tree_and_is_actually_fast(self):
        import time
        t0 = time.perf_counter()
        rc, out = run(F)
        dt = time.perf_counter() - t0
        self.assertEqual(rc, 0, out)
        self.assertLess(dt, 30.0, f"the fast gate took {dt:.1f}s; it exists to be cheap")

    def test_the_tools_index_is_one_of_them(self):
        """01-01: twice (11-23, 12-31) a new tool without its row in tools/README.md was found only by the launch gate's full
        suite, about 85 minutes in. The quick checks run the index test, so the commit that adds such a tool is refused at once."""
        body = open(F, encoding="utf-8").read()
        mods = [m.strip('"\'') for m in re.findall(r"^tests\.\S+", body, re.M)]
        self.assertIn("tests.test_tools_index", mods)

    def test_it_only_selects_modules_that_exist(self):
        """A typo'd module name would make unittest error and refuse every commit."""
        body = open(F, encoding="utf-8").read()
        mods = [m.strip('"\'') for m in re.findall(r"^tests\.\S+", body, re.M)]
        self.assertTrue(mods, "no fast modules listed")
        for m in mods:
            path = os.path.join(REPO, "tests", m.split(".", 1)[1] + ".py")
            if not os.path.exists(path):
                self.fail(f"{m} is listed but {path} does not exist "
                          f"(the script skips missing files, but the list should not rot)")


if __name__ == "__main__":
    unittest.main()


class TheHookCheckWorksInAWorktree(unittest.TestCase):
    """09-10: git_health reported "pre-commit hook is NOT installed" inside every worktree.

    In a worktree `.git` is a FILE pointing at the common dir, so the literal path `.git/hooks/pre-commit` does
    not exist -- while the hook itself was installed and running (it refused a commit minutes earlier). A guard
    whose own FAIL is wrong is worse than no guard: it teaches you to skim past its output. Worktrees are exactly
    where serving-path changes are developed here, so this was the one place the check had to be right.
    """

    BODY = open(os.path.join(REPO, "tools", "guards", "git_health.sh"), errors="ignore").read()

    def test_it_asks_git_for_the_hook_directory_rather_than_assuming(self):
        self.assertNotIn("[ ! -x .git/hooks/pre-commit ]", self.BODY,
                         "the literal path is back; it does not exist in a worktree")
        self.assertIn("git rev-parse --git-common-dir", self.BODY)

    def test_it_honours_core_hookspath(self):
        self.assertIn("core.hooksPath", self.BODY,
                      "a repo that sets core.hooksPath would be reported as having no hook")

    def test_the_derivation_resolves_here_and_finds_the_installed_hook(self):
        """Run the runner's own derivation in a real shell, in THIS checkout, whatever kind it is."""
        script = [l for l in self.BODY.split("\n")
                  if l.startswith("HOOKDIR=") or l.startswith('[ -n "$HOOKDIR" ]')]
        self.assertEqual(len(script), 2, f"the derivation changed shape: {script}")
        r = subprocess.run(["bash", "-c", "\n".join(script) + '\necho "$HOOKDIR"'],
                           cwd=REPO, capture_output=True, text=True, timeout=60)
        hookdir = r.stdout.strip()
        self.assertTrue(hookdir, "the derivation produced no directory")
        self.assertTrue(os.path.isdir(hookdir), f"{hookdir} is not a directory")
        self.assertTrue(os.access(os.path.join(hookdir, "pre-commit"), os.X_OK),
                        f"no executable pre-commit under {hookdir}")
