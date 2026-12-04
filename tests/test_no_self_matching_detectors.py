"""A detector must not match a command that merely NAMES what it hunts (2026-09-09 audit).

Three guards failed this way and the audit found five more sites. The shape is always the same: pgrep or pkill with
a bare literal like 'vllm serve'. Every health check on this machine contains that string in its own command line,
so:

  * in a pgrep it invents a phantom engine. chain_watchdog counted one, reset its idle counter, and missed an hour
    of idle GPU on 09-09 -- it was blind for exactly as long as someone was looking at the box.
  * in a pkill it SIGKILLs a stranger. mem_guard's kill path was `pkill -9 -f 'vllm serve'`; when it fired under
    memory pressure it would have killed any shell, mine or another user's, that happened to name an engine.

The remedy is one bracketed character: 'vll[m] serv[e]' matches the real process (whose argv contains "vllm serve")
and never a command that talks about it. This test is the reason the next one gets caught at commit time rather
than by a user noticing something did not happen.
"""
import glob
import os
import re
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# the process names a detector may hunt for, and the bracketed form each must use
DANGEROUS = ("vllm serve", "bench_client.py", "VLLM::EngineCore", "VLLM::Worker")
DETECTOR = re.compile(r"\b(pgrep|pkill)\b[^|;&]*?['\"]([^'\"]+)['\"]")


def shell_files():
    return sorted(glob.glob(os.path.join(REPO, "scripts", "*.sh"))
                  + glob.glob(os.path.join(REPO, "tools", "*.sh"))
                  + glob.glob(os.path.join(REPO, "experiments", "*", "*.sh")))   # 12-03: the runners and launchers moved there


class NoBareLiteralInAnyDetector(unittest.TestCase):
    def test_no_pgrep_or_pkill_uses_an_unbracketed_process_literal(self):
        offenders = []
        for path in shell_files():
            with open(path, errors="ignore") as fh:
                for i, line in enumerate(fh, 1):
                    if line.lstrip().startswith("#"):
                        continue
                    for _verb, pat in DETECTOR.findall(line):
                        for bad in DANGEROUS:
                            if bad in pat:          # the literal appears with no bracket breaking it
                                offenders.append(f"{os.path.basename(path)}:{i}  {pat}")
        self.assertEqual(offenders, [], "these match any command that merely names the process; bracket one "
                                        "character (vll[m] serv[e]):\n  " + "\n  ".join(offenders))

    def test_the_bracketed_form_still_matches_a_real_argv(self):
        """Bracketing must not break detection: the regex has to match a genuine engine command line."""
        for pat, argv in (("vll[m] serv[e]", "/usr/bin/python3 .venv/bin/vllm serve /models/llama"),
                          ("bench_clien[t].py", ".venv/bin/python3 bench_client.py --requests x.jsonl")):
            self.assertRegex(argv, pat)

    def test_the_bracketed_form_does_not_match_a_command_that_names_it(self):
        """...and must not match the bracketed pattern as it appears inside another command."""
        for pat in ("vll[m] serv[e]", "bench_clien[t].py"):
            self.assertNotRegex(f"bash -c pgrep -f '{pat}'", pat)


class TheGuardsThatAlreadyBitUs(unittest.TestCase):
    """Named individually so a rewrite cannot quietly drop one."""

    def test_the_killers_are_bracketed(self):
        for name in ("scripts/mem_guard.sh", "scripts/lmcache_probe.sh"):
            p = os.path.join(REPO, name)
            if not os.path.exists(p):
                continue
            with open(p, errors="ignore") as fh:
                src = fh.read()
            for line in src.splitlines():
                if "pkill" in line and not line.lstrip().startswith("#"):
                    self.assertNotIn("'vllm serve'", line, f"{name} would SIGKILL a stranger: {line.strip()[:70]}")
                    self.assertNotIn("'bench_client.py'", line, f"{name}: {line.strip()[:70]}")

    def test_the_idle_detectors_are_bracketed(self):
        for name in ("scripts/chain_watchdog.sh", "scripts/arm_health.sh", "tools/guards/trim_keeper.sh",
                     "tools/host_canary.sh"):
            p = os.path.join(REPO, name)
            if not os.path.exists(p):
                continue
            with open(p, errors="ignore") as fh:
                for line in fh:
                    if "pgrep" in line and not line.lstrip().startswith("#"):
                        self.assertNotIn("'vllm serve'", line, f"{name}: phantom engine: {line.strip()[:70]}")
                        self.assertNotIn('"vllm serve"', line, f"{name}: phantom engine: {line.strip()[:70]}")


if __name__ == "__main__":
    unittest.main()
