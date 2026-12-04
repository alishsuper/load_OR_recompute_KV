"""A treatment preflight that runs before its env is assigned checks nothing, and refuses the arm anyway.

2026-09-10 16:45. T68 defined RULE_ENV and POL_ENV forty lines BELOW the preflight call that reads them, so the
preflight ran with both EMPTY. It built a default tier -- the log says `mode=fixed cap_bytes=0` -- where the wait
policy branch cannot exist, reported "wait_policy_decisions never moved", and aborted the run. The machine then sat
idle. The check that exists to stop an arm running as something else was itself running as something else, and it
failed in the direction that costs a night rather than the direction that costs a wrong result.

Shell does not warn about this: "$UNSET" expands to the empty string and `--env ""` is a valid preflight call.
So the ordering has to be checked here, for every runner, mechanically.
"""
import os
import re
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(REPO, "scripts")


def _here_or_outdated(*parts):          # 11-01: the work before T108 moved under outdated_code/, same paths below it
    p = os.path.join(REPO, *parts)
    return p if os.path.exists(p) else os.path.join(REPO, "outdated_code", *parts)


def runners_with_a_preflight():
    out = []
    for name in sorted(os.listdir(SCRIPTS)):
        if not name.endswith(".sh"):
            continue
        path = os.path.join(SCRIPTS, name)
        body = open(path, errors="ignore").read()
        if "treatment_preflight.py" in body:
            out.append((name, body))
    return out


class PreflightOrdering(unittest.TestCase):
    def test_there_is_at_least_one_runner_to_check(self):
        self.assertTrue(runners_with_a_preflight(), "no runner calls the treatment preflight any more")

    def test_every_env_the_preflight_reads_is_assigned_before_it(self):
        for name, body in runners_with_a_preflight():
            with self.subTest(runner=name):
                lines = body.split("\n")
                # every --env "$VAR" the preflight is handed, and the line it is handed on
                reads = []
                for i, line in enumerate(lines):
                    # every variable inside the quoted string, not only a lone one: 09-23 (T118) a runner whose every
                    # preflight call reads TWO variables ("$MEASURE_ENV_L $TIMERS_ENV") matched nothing under the old
                    # pattern and was refused as "hands it no --env"; and T115's two-variable calls had gone UNCHECKED
                    # because its one lone-variable call satisfied the assertion. Now each variable in each call is read.
                    for m in re.finditer(r'--env\s+"([^"]*)"', line):
                        for var in re.findall(r"\$\{?(\w+)\}?", m.group(1)):
                            reads.append((var, i))
                    # the call may wrap: a continuation line carrying --env belongs to the call above it
                self.assertTrue(reads, f"{name} calls the preflight but hands it no --env \"$VAR\"")
                for var, at in reads:
                    assigned = [i for i, l in enumerate(lines) if re.match(rf"^\s*{var}=", l)]
                    self.assertTrue(assigned, f"{name}: --env \"${var}\" is never assigned anywhere")
                    self.assertLess(min(assigned), at,
                                    f"{name}: ${var} is assigned at line {min(assigned)+1} but the preflight reads "
                                    f"it at line {at+1} -- it would run with an EMPTY env and refuse the arm")

    def test_any_variable_the_env_string_interpolates_is_assigned_before_the_env(self):
        """POL_ENV="$BASE ..." is only as early as BASE is."""
        for name, body in runners_with_a_preflight():
            with self.subTest(runner=name):
                lines = body.split("\n")
                for i, line in enumerate(lines):
                    m = re.match(r'^\s*(\w*_ENV)="(.*)"\s*$', line)
                    if not m:
                        continue
                    for var in set(re.findall(r'\$\{?([A-Za-z_]\w*)\}?', m.group(2))):
                        if var in ("PWD", "HOME", "USER"):
                            continue
                        assigned = [j for j, l in enumerate(lines) if re.match(rf"^\s*{var}=", l)]
                        if not assigned:
                            continue          # may come from the environment or a case block; not this test's job
                        self.assertLess(min(assigned), i,
                                        f"{name}: {m.group(1)} on line {i+1} interpolates ${var}, assigned at line "
                                        f"{min(assigned)+1} -- it would expand to the empty string")


class T68Specifically(unittest.TestCase):
    """The runner that broke, checked by the property that broke."""

    BODY = open(_here_or_outdated("scripts", "t68_restricted_policy.sh"), errors="ignore").read()

    def test_pol_env_is_assigned_before_the_preflight_reads_it(self):
        lines = self.BODY.split("\n")
        pol = next(i for i, l in enumerate(lines) if l.startswith("POL_ENV="))
        pre = next(i for i, l in enumerate(lines) if "treatment_preflight.py" in l)
        self.assertLess(pol, pre, "POL_ENV is still assigned after the preflight that reads it")

    def test_the_env_actually_carries_the_wait_mode_the_policy_branch_lives_in(self):
        """The failure looked like an unreachable branch; the branch was fine and the env was empty."""
        self.assertRegex(self.BODY, r'(?m)^BASE="[^"]*RLKV_FETCH_GATE_MODE=wait')
        self.assertRegex(self.BODY, r'(?m)^POL_ENV="\$BASE .*RLKV_WAIT_POLICY=\$POLICY"')


if __name__ == "__main__":
    unittest.main()
