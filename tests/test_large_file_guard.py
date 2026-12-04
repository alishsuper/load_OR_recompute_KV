"""No huge file goes into git (2026-09-09, user's call: block at 50 MB, warn from 10).

This repo has never been pushed, and one reason is two archived serve logs of 365 MB and 98 MB -- the larger holding
1,769,376 repetitions of the same "Errno 28" line. GitHub warns at 50 MB and refuses at 100, so those files made the
remote unreachable, and removing them now needs a history rewrite nobody has approved. A file committed once is in
history for good, so the only cheap fix is to never add the next one.

Size and KIND are separate concerns and are handled separately: serve and chain logs are excluded by path in
.gitignore at any size, because their size is incidental to their not belonging in git. This guard is about size
alone and catches kinds no path rule anticipated.
"""
import os
import subprocess
import tempfile
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GUARD = os.path.join(REPO, "tools", "hooks", "large_file_guard.sh")


def make(mb):
    fh = tempfile.NamedTemporaryFile(delete=False, suffix=".bin")
    fh.write(b"\0" * (mb * 1048576 + 4096))
    fh.close()
    return fh.name


def run(paths, env=None):
    e = dict(os.environ)
    e.update(env or {})
    p = subprocess.run(["bash", GUARD] + paths, capture_output=True, text=True, env=e, cwd=REPO)
    return p.returncode, p.stdout + p.stderr


class TheSizeLimit(unittest.TestCase):
    def test_a_file_over_50mb_is_refused(self):
        f = make(51)
        self.addCleanup(os.unlink, f)
        rc, out = run([f])
        self.assertEqual(rc, 1, out)
        self.assertIn("refused", out)

    def test_the_refusal_explains_why_history_is_the_problem(self):
        f = make(51)
        self.addCleanup(os.unlink, f)
        _, out = run([f])
        self.assertIn("history", out, "the cost is permanence, not disk space -- say so")
        self.assertIn("gitignore", out, "and say what to do instead")

    def test_a_file_between_10_and_50mb_warns_but_passes(self):
        f = make(12)
        self.addCleanup(os.unlink, f)
        rc, out = run([f])
        self.assertEqual(rc, 0, out)
        self.assertIn("note:", out)

    def test_a_small_file_is_silent(self):
        f = make(0)
        self.addCleanup(os.unlink, f)
        rc, out = run([f])
        self.assertEqual(rc, 0)
        self.assertEqual(out.strip(), "")

    def test_the_limit_is_overridable_for_the_rare_case(self):
        f = make(51)
        self.addCleanup(os.unlink, f)
        rc, _ = run([f], {"RLKV_MAX_FILE_MB": "200"})
        self.assertEqual(rc, 0)

    def test_a_missing_path_does_not_break_the_commit(self):
        rc, _ = run([os.path.join(REPO, "no", "such", "file")])
        self.assertEqual(rc, 0, "a deleted-but-staged path must not wedge every commit")


class TheHookAndTheIgnoreRules(unittest.TestCase):
    def test_the_hook_calls_the_guard(self):
        with open(os.path.join(REPO, "tools", "hooks", "pre-commit")) as fh:
            src = fh.read()
        self.assertIn("large_file_guard.sh", src)

    def test_serve_and_chain_logs_are_excluded_by_path_at_any_size(self):
        """Kind, not size: a 2 MB serve log does not belong in git either."""
        with open(os.path.join(REPO, ".gitignore")) as fh:
            ig = fh.read()
        self.assertIn("results/**/serve_*.log", ig)
        self.assertIn("results/**/*_chain*.log", ig)

    def test_no_oversized_file_is_currently_tracked(self):
        """The three that were tracked are untracked as of 09-09; they remain on disk as evidence."""
        out = subprocess.run(["git", "ls-files", "-z"], cwd=REPO, capture_output=True).stdout
        big = []
        for name in out.split(b"\0"):
            if not name:
                continue
            p = os.path.join(REPO, name.decode())
            try:
                if os.path.getsize(p) >= 50 * 1048576:
                    big.append(name.decode())
            except OSError:
                pass
        self.assertEqual(big, [], f"tracked files at or over 50 MB: {big}")


if __name__ == "__main__":
    unittest.main()
