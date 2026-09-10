"""Every arm must actually INSTALL the measurements its rule divides by (2026-09-10).

THE FAILURE THIS EXISTS FOR. T55's priced admitter prices a store with `P(reuse) x (recompute - read) > write`,
where recompute comes from a scheduler-side prefill recorder. That recorder installs only for a FETCH-GATE mode
-- and T55 deliberately carries none, because its whole point is to price the store decision with the fetch rule
absent. So the recorder stayed inert, the prefill EMA stayed None, and 3,726 of 3,726 decisions took the
cold-start branch: the arm admitted everything by default and called it a price. The effect gate caught it at
1,500 requests, which is 25 minutes and 354 GB of writes after it was already knowable.

WHY THE UNIT TESTS MISSED IT. tests/test_t55_priced_admission.py sets `_wait_prefill_s_per_token = 300e-6` on the
fixture. It handed the engine the very measurement production never supplies, so it tested the arithmetic of the
price and not the plumbing that feeds it. A test that injects the input cannot discover that nothing produces it.

This is the same shape as T62 on 09-09 -- removing the wait rule removed the LMCache hook that implements
admission -- and T58 before that. Three treatments silently disarmed by depending on a DIFFERENT treatment's
switch, so the contract is pinned here for every runner at once rather than remembered per arm.
"""
import os
import re
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EXT = os.path.join(REPO, "rlkv_engine_ext.py")


def installs_prefill(env):
    """Mirror of _install_prefill_cost_hooks' guard, read FROM the source so it cannot drift silently."""
    src = open(EXT, encoding="utf-8").read()
    blk = src.split("def _install_prefill_cost_hooks", 1)[1].split("return", 1)[0]
    modes = re.search(r'not in \(([^)]*)\)', blk)
    assert modes, "the install guard's mode tuple could not be read"
    allowed = {m.strip().strip('"\'') for m in modes.group(1).split(",") if m.strip()}
    ok = env.get("RLKV_FETCH_GATE_MODE") in allowed
    for var in re.findall(r'os\.environ\.get\("(RLKV_[A-Z_]+)", ""\)', blk):
        if str(env.get(var, "")).strip() in ("1", "true", "True"):
            ok = True
    return ok


def arm_envs(script, names):
    """Parse an arm's env, expanding ONE level of shell indirection.

    Runners factor the shared part out ("RULE_ENV=\"$BASE ...\""), so a parser that does not expand $BASE reads
    T68's arms as carrying no gate mode at all -- which is a bug in the test, not in the runner, and it looked
    exactly like the real defect it was written to find.
    """
    body = open(os.path.join(REPO, "scripts", script), encoding="utf-8").read()
    simple = dict(re.findall(r'^([A-Z][A-Z0-9_]*)="([^"$]*)"', body, re.M))
    out = {}
    for n in names:
        m = re.search(rf'^{n}="([^"]*)"', body, re.M)
        if not m:
            continue
        raw = m.group(1)
        for var, val in simple.items():
            raw = raw.replace(f"${var}", val)
        out[n] = dict(kv.split("=", 1) for kv in raw.split() if "=" in kv)
    return out


class EveryArmInstallsWhatItDividesBy(unittest.TestCase):
    def test_t55_both_arms_install_the_prefill_recorder(self):
        """The priced arm divides by it; the control must carry the same hook or the pair differs by two things."""
        envs = arm_envs("t55_priced_admission.sh", ("COUNT_ENV", "PRICED_ENV"))
        self.assertEqual(len(envs), 2, envs)
        for name, env in envs.items():
            self.assertTrue(installs_prefill(env),
                            f"T55 {name} does NOT install the prefill recorder, so the price divides by None "
                            f"and every decision is a cold start: {env}")

    def test_t55_arms_carry_the_hook_identically(self):
        """Installing it on the treatment alone wraps scheduler calls on one arm and not the other."""
        envs = arm_envs("t55_priced_admission.sh", ("COUNT_ENV", "PRICED_ENV"))
        c, p = envs["COUNT_ENV"], envs["PRICED_ENV"]
        self.assertEqual(c.get("RLKV_MEASURE_PREFILL"), p.get("RLKV_MEASURE_PREFILL"),
                         "the measurement hook is not carried identically by both arms")

    def test_t68_both_arms_install_it_too(self):
        envs = arm_envs("t68_restricted_policy.sh", ("RULE_ENV", "POL_ENV"))
        self.assertEqual(len(envs), 2, envs)
        for name, env in envs.items():
            self.assertTrue(installs_prefill(env),
                            f"T68 {name} does not install the prefill recorder: {env}")

    def test_an_ordinary_arm_still_does_not_install_it(self):
        """REGRESSION GUARD: this must stay OFF by default, or every baseline arm changes."""
        self.assertFalse(installs_prefill({}))
        self.assertFalse(installs_prefill({"RLKV_STORE_ADMIT_SEEN": "2"}))

    def test_the_inert_switch_is_stamped(self):
        """A variable that changes which hooks load is a treatment variable, whatever it is called."""
        prov = open(os.path.join(REPO, "tools", "provenance.py"), encoding="utf-8").read()
        self.assertIn("RLKV_MEASURE_PREFILL", prov,
                      "the measurement switch is unstamped, so two arms differing in it read as an A/A")


class TheFixtureMustNotHandTheEngineItsInput(unittest.TestCase):
    def test_the_unit_fixture_is_marked_as_injecting_the_measurement(self):
        """Keep the lesson attached to the thing that caused it, so the next fixture author sees it."""
        p = os.path.join(REPO, "tests", "test_t55_priced_admission.py")
        body = open(p, encoding="utf-8").read()
        self.assertIn("_wait_prefill_s_per_token", body)
        self.assertIn("INJECTS", body,
                      "the fixture sets the prefill EMA by hand; it must say so, because that is exactly why "
                      "the 09-10 cold-start failure reached an engine")


if __name__ == "__main__":
    unittest.main()
