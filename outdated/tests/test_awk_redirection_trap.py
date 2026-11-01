"""`printf FMT, expr > x` is a REDIRECTION in awk, not a comparison (2026-09-10).

FOUND BY A STRAY FILE. After T55's failed run, `git status` showed an untracked file named `0` containing
"3726.0". Its source was a verify line:

    SHARE=$(awk -v d="$DG" -v t="$TOT" 'BEGIN{printf "%.1f", t>0 ? 100*d/t : 0}')

awk parses that as `printf "%.1f", t` REDIRECTED to the file named by `0 ? ... : 0`, i.e. "0". So SHARE came
back EMPTY and the log read "DISAGREEMENT: 2470 of 3726 decisions = %".

WHY IT MATTERED MORE THAN A COSMETIC LOG LINE. The same line existed in T68's verify, where an empty SHARE
feeds a band check -- `awk -v s="$SHARE" 'BEGIN{exit !(s >= 20.0 && s <= 90.0)}'` -- and an empty string
compares as 0, which is outside 20-90. T68 would have FAILED its own verify on a perfectly healthy arm,
whatever the science said, and the cause would have looked like a scientific result.

The fix is parentheses. This test is here because the bug is invisible: the script parses, runs, exits 0, and
produces a wrong answer plus a file nobody looks for.
"""
import os
import re
import subprocess
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DIRS = ("scripts", "tools")
# printf's format, a comma, then anything up to a bare > that is not already inside parentheses
SUSPECT = re.compile(r"""printf\s+"[^"]*"\s*,\s*[^()\n]*?[A-Za-z_][A-Za-z0-9_]*\s*>[^=]""")


def shell_files():
    for d in DIRS:
        p = os.path.join(REPO, d)
        for n in sorted(os.listdir(p)):
            if n.endswith(".sh"):
                yield os.path.join(p, n)


class NoUnparenthesisedTernaryAfterPrintf(unittest.TestCase):
    def test_no_shell_script_redirects_a_printf_by_accident(self):
        bad = []
        for f in shell_files():
            for i, line in enumerate(open(f, encoding="utf-8", errors="ignore"), 1):
                if "awk" not in line and "BEGIN{" not in line:
                    continue
                if SUSPECT.search(line):
                    bad.append(f"{os.path.relpath(f, REPO)}:{i}: {line.strip()[:120]}")
        self.assertEqual(bad, [], "awk printf redirection trap -- wrap the ternary in parentheses:\n  "
                                  + "\n  ".join(bad))

    def test_the_trap_is_real_and_this_test_can_see_it(self):
        """A guard nobody has watched fail is a guard nobody knows works."""
        bad_line = '''SHARE=$(awk -v d=1 -v t=2 'BEGIN{printf "%.1f", t>0 ? 100*d/t : 0}')'''
        self.assertTrue(SUSPECT.search(bad_line), "the detector does not match the form that actually broke")
        good_line = '''SHARE=$(awk -v d=1 -v t=2 'BEGIN{printf "%.1f", (t>0 ? 100*d/t : 0)}')'''
        self.assertFalse(SUSPECT.search(good_line), "the detector flags the CORRECT form")

    def test_awk_really_behaves_this_way(self):
        """Not a style rule: demonstrate the redirection, so nobody 'simplifies' the parentheses away."""
        import tempfile
        d = tempfile.mkdtemp()
        out = subprocess.run(["awk", "-v", "d=2470", "-v", "t=3726",
                              'BEGIN{printf "%.1f", t>0 ? 100*d/t : 0}'],
                             cwd=d, capture_output=True, text=True, timeout=30)
        self.assertEqual(out.stdout, "", "awk printed to stdout; the redirection did not happen as described")
        self.assertTrue(os.path.exists(os.path.join(d, "0")),
                        "awk did not create a file named '0'; this platform parses it differently")
        good = subprocess.run(["awk", "-v", "d=2470", "-v", "t=3726",
                               'BEGIN{printf "%.1f", (t>0 ? 100*d/t : 0)}'],
                              cwd=d, capture_output=True, text=True, timeout=30)
        self.assertEqual(good.stdout, "66.3")


class TheTwoVerifiesThatBrokeAreFixed(unittest.TestCase):
    def test_t55_and_t68_compute_a_real_share(self):
        for name in ("t55_priced_admission.sh", "t68_restricted_policy.sh"):
            body = open(os.path.join(REPO, "scripts", name), encoding="utf-8").read()
            m = re.search(r"^\s*SHARE=\$\(awk.*$", body, re.M)
            self.assertIsNotNone(m, f"{name} has no SHARE computation")
            self.assertIn("(", m.group(0).split(",", 1)[1], f"{name}'s SHARE ternary is unparenthesised")


if __name__ == "__main__":
    unittest.main()
