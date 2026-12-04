"""Do not change the serving path while an arm is running (2026-09-09).

check_pairing FAILs a pair whose two arms were banked on commits differing in any serving-path file -- by the letter,
even for an inert change. On 09-08 commit 3faf4bd changed bounded_fs_tier.py between T56's arms, and on 09-09 that
was one of four reasons its alpha-0 verdict had to be voided, discovered only after a full 2.5-hour arm had run.
The arms were fine and the commit was fine; making them in that order was not.

The guard has to stay in sync with the list check_pairing actually enforces, so one of these tests reads both.
"""
import os
import subprocess
import sys
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GUARD = os.path.join(REPO, "tools", "hooks", "mid_run_commit_guard.sh")
sys.path.insert(0, os.path.join(REPO, "tools"))
import _paths  # noqa: E402,F401 -- every tools/* subfolder on sys.path (12-04)
import check_pairing  # noqa: E402


def run(files, engine_alive=False, runner_alive=False):
    """Drive the guard with pgrep stubbed, so nothing has to actually be running.

    The stub answers per PATTERN, because the two states the guard distinguishes -- an engine mid-arm, and a runner
    sitting in the cool-down GAP between arms with no engine at all -- differ only in which pgrep matches.
    """
    import tempfile
    d = tempfile.mkdtemp()
    with open(os.path.join(d, "pgrep"), "w") as fh:
        fh.write("#!/bin/bash\n"
                 "case \"$*\" in\n"
                 f"  *serv*) exit {0 if engine_alive else 1} ;;\n"
                 f"  *scripts*) exit {0 if runner_alive else 1} ;;\n"
                 "  *) exit 1 ;;\n"
                 "esac\n")
    os.chmod(os.path.join(d, "pgrep"), 0o755)
    env = dict(os.environ, PATH=d + os.pathsep + os.environ["PATH"])
    p = subprocess.run(["bash", GUARD] + files, capture_output=True, text=True, env=env, cwd=REPO)
    return p.returncode, p.stdout + p.stderr


class WhileAnEngineIsRunning(unittest.TestCase):
    def test_a_serving_path_commit_is_refused(self):
        rc, out = run(["bounded_fs_tier.py"], engine_alive=True)
        self.assertEqual(rc, 1, out)
        self.assertIn("refused", out)
        self.assertIn("bounded_fs_tier.py", out)

    def test_the_refusal_names_the_run_it_would_have_voided(self):
        _, out = run(["rlkv_engine_ext.py"], engine_alive=True)
        self.assertIn("T56", out, "the refusal should cite the run this actually cost us")
        self.assertIn("side branch", out, "and say what to do instead")

    def test_a_directory_prefix_counts(self):
        rc, _ = run(["lmcache_hook/rlkv_lmcache_gate.py"], engine_alive=True)
        self.assertEqual(rc, 1)

    def test_a_non_serving_commit_is_allowed_but_noted(self):
        rc, out = run(["tools/analysis/summary_tables.py", "data/task_queue.json"], engine_alive=True)
        self.assertEqual(rc, 0, out)
        self.assertIn("NOTE", out.upper())


class InTheGapBetweenTwoArms(unittest.TestCase):
    """The window that "is an engine alive" misses entirely.

    A multi-arm session spends ~20 minutes in cool-down between arms with NO engine running. A serving-path commit
    made there gives arm N and arm N+1 different shas exactly as surely as one made mid-arm. Found 09-09 while
    scheduling the t54 merge -- which touches lmcache_hook/ -- into precisely that gap during T58 x3. Nothing would
    have stopped it, and x3 would have been voided the way 3faf4bd voided T56."""

    def test_a_serving_path_commit_is_refused_with_no_engine_but_a_live_runner(self):
        rc, out = run(["lmcache_hook/rlkv_lmcache_gate.py"], engine_alive=False, runner_alive=True)
        self.assertEqual(rc, 1, out)
        self.assertIn("between arms", out, "the refusal must name the window, or it reads as a false positive")

    def test_it_says_the_cool_down_gap_is_not_safe(self):
        _, out = run(["bounded_fs_tier.py"], engine_alive=False, runner_alive=True)
        self.assertIn("COOL-DOWN GAP", out)
        self.assertIn("completion marker", out, "and say what to actually wait for")

    def test_a_non_serving_commit_still_passes_in_the_gap(self):
        rc, out = run(["data/task_queue.json"], engine_alive=False, runner_alive=True)
        self.assertEqual(rc, 0, out)


class WithNoEngineRunning(unittest.TestCase):
    def test_a_serving_path_commit_is_allowed(self):
        """No engine AND no runner: the session is over and the serving path is free to change."""
        rc, out = run(["bounded_fs_tier.py"])
        self.assertEqual(rc, 0, out)

    def test_nothing_is_printed_to_get_in_the_way(self):
        _, out = run(["tools/x.py"])
        self.assertEqual(out.strip(), "")


class TheListStaysInSyncWithTheChecker(unittest.TestCase):
    def test_the_guard_covers_every_path_check_pairing_enforces(self):
        """A guard that protects fewer files than the checker rejects is a guard that lets the void through."""
        src = open(GUARD).read()
        for prefix in check_pairing.SERVING_PATH_PREFIXES:
            self.assertIn(prefix, src,
                          f"{prefix} is a serving path to check_pairing but the commit guard does not know it")


class TheHookCallsIt(unittest.TestCase):
    def test_pre_commit_invokes_the_guard_on_all_staged_files(self):
        hook = os.path.join(REPO, ".git", "hooks", "pre-commit")
        if not os.path.exists(hook):
            self.skipTest("no hook installed")
        src = open(hook).read()
        self.assertIn("mid_run_commit_guard.sh", src)
        self.assertIn("RLKV_ALLOW_MIDRUN_COMMIT", src, "there must be a documented override")
        self.assertIn("--diff-filter=ACM", src)


if __name__ == "__main__":
    unittest.main()
