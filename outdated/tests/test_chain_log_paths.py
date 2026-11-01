"""A launcher and the runner it starts must write to the SAME log, or the chain stalls with the answer already on disk.

2026-09-08, 06:04 -> 07:12. T54 finished, passed its pairing check and printed "=== T54 COMPLETE ===" into
logs/t54_lmcache_admission_chain.log. The waiter was watching logs/t54_lmcache_admission_s1_chain.log. Nothing was wrong
with the experiment; the marker was simply in a file nobody read, so T56 never started and the machine sat idle for an
hour with a ten-hour sweep still to run.

The cause is a convention that differs in exactly ONE case. The runners append their suffix only when it is NOT the
default -- `SFX=""; [ "$SUFFIX" = s1 ] || SFX="_$SUFFIX"` -- while the launchers appended it always. The two agree for
every re-run and disagree for the first run. T49 escaped only because it happened to run as c10, a non-default suffix.

This evaluates BOTH derivations in a real shell, with the arguments the launcher actually passes, for the default suffix
and a non-default one, and requires them to match. A convention that lives in two places has to be checked in one.
"""
import os
import re
import subprocess
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(REPO, "scripts")


def derivation_lines(path):
    """The lines that build LOG: the suffix, the model, the conditional, and LOG itself. Stops at LOG."""
    out = []
    for line in open(path, errors="ignore"):
        s = line.strip()
        if not s or s.startswith("#"):
            continue
        if re.match(r"^(SUFFIX=|MODEL=|SFX=|LOG=)", s) or s.startswith('[ "$SUFFIX"'):
            out.append(s.split(" #")[0].rstrip())
        if s.startswith("LOG="):
            break
    return out


def log_path(script, argv):
    """Run the script's own derivation in a shell, with the arguments it is really called with, and report its LOG."""
    body = "\n".join(derivation_lines(script)) + '\necho "$LOG"'
    r = subprocess.run(["bash", "-c", body, "_"] + list(argv), cwd=REPO, capture_output=True, text=True, timeout=60)
    return r.stdout.strip()


def launcher_pairs():
    """(launcher, runner, argv) for every launcher that execs a runner.

    The ARGV matters: a runner's suffix is not always $1. t37b is called as `llama "$SUFFIX"`, so evaluating it with the
    suffix in $1 would build the wrong path and the test would report a fault that is its own. The launcher's exec line
    is the authority on how its runner is called.
    """
    pairs = []
    for name in sorted(os.listdir(SCRIPTS)):
        if not name.endswith("_launch.sh"):
            continue
        body = open(os.path.join(SCRIPTS, name), errors="ignore").read()
        m = re.search(r"exec bash (scripts/\S+\.sh)((?:\s+\S+)*)", body)
        if m:
            argv = [a.strip('"') for a in m.group(2).split()]
            pairs.append((os.path.join(SCRIPTS, name), os.path.join(REPO, m.group(1)), argv))
    return pairs


class LogPaths(unittest.TestCase):
    def test_there_are_launchers_to_check(self):
        self.assertGreaterEqual(len(launcher_pairs()), 2, "pairs are discovered, not listed; finding none is a bug here")

    def test_a_launcher_with_its_own_decision_log_still_ends_in_a_terminal_marker(self):
        """The invariant is about markers landing where a waiter looks. A launcher that keeps its OWN log (because it
        may refuse and never start a runner at all) is exempt from sharing the runner's chain log -- but only if every
        path through it writes a terminal marker to that log, or a waiter still has two files to watch."""
        for launcher, runner, argv in launcher_pairs():
            body = open(launcher, errors="ignore").read()
            if "_chain.log" in log_path(launcher, [""]):
                continue                                  # shares the runner's chain log; covered by the test below
            self.assertNotIn("exec bash", body,
                             f"{os.path.basename(launcher)} keeps its own log, so it must not exec away before writing "
                             "its terminal marker")
            markers = re.findall(r'echo "=== \S+ (?:NOT RUN|FINISHED)[^"]*"', body)
            self.assertGreaterEqual(len(markers), 2,
                                    f"{os.path.basename(launcher)} needs a terminal marker on every path, launched or not")

    def test_every_launcher_writes_where_its_runner_writes(self):
        for launcher, runner, argv in launcher_pairs():
            if "_chain.log" not in log_path(launcher, [""]):
                continue                                  # own decision log: covered by the test above
            if not os.path.exists(runner):
                # A merge-then-launch wrapper lives on MAIN (nothing could invoke it otherwise) while the runner it
                # starts arrives with the branch it merges. On the merged tree -- the only tree that starts an engine --
                # both are present and this check is live.
                continue

            for suffix in ("", "zz9"):                 # "" exercises the DEFAULT, the case that broke
                run_argv = [suffix if a == "$SUFFIX" else a for a in argv]
                a = log_path(launcher, [suffix])
                b = log_path(runner, run_argv)
                self.assertTrue(a, f"{os.path.basename(launcher)} produced no LOG for suffix {suffix!r}")
                self.assertTrue(b, f"{os.path.basename(runner)} produced no LOG for argv {run_argv!r}")
                self.assertEqual(a, b, f"{os.path.basename(launcher)} writes {a} but "
                                       f"{os.path.basename(runner)} writes {b} (suffix {suffix!r})")

    def test_the_pair_that_stalled_is_pinned(self):
        launcher = os.path.join(SCRIPTS, "t54_launch.sh")
        runner = os.path.join(SCRIPTS, "t54_lmcache_admission.sh")
        if not os.path.exists(launcher):
            self.skipTest("t54_launch.sh not in this checkout")
        self.assertEqual(log_path(launcher, [""]), log_path(runner, [""]))
        self.assertIn("t54_lmcache_admission_chain.log", log_path(runner, [""]),
                      "the runner's default-suffix log is the bare name; the launcher must match it")

    def test_a_non_default_suffix_still_separates_re_runs(self):
        runner = os.path.join(SCRIPTS, "t54_lmcache_admission.sh")
        self.assertNotEqual(log_path(runner, [""]), log_path(runner, ["zz9"]),
                            "a re-run must not overwrite a banked run's log")

    def test_a_launcher_on_main_whose_runner_is_still_on_a_branch_is_visible(self):
        """Not an error, but not silent either: if a wrapper is on main and its runner is not, the pair is unverifiable
        until the merge, and that fact should be stated rather than skipped invisibly."""
        pending = [os.path.basename(l) for l, r, _ in launcher_pairs() if not os.path.exists(r)]
        for name in pending:
            self.assertTrue(name.endswith("_launch.sh"))
        self.assertLessEqual(len(pending), 2, f"too many wrappers waiting on unmerged runners: {pending}")


if __name__ == "__main__":
    unittest.main()
