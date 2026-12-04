"""Chain v16 must wait on artefacts, not on process names, and must not trust the handover.

09-01 was the fifth self-match in this project: a wait loop whose pgrep pattern appeared in its own
command line matched itself and waited 30 minutes after the work had finished. A chain is exactly
where that bug is most expensive, so these tests pin the shape rather than the behaviour.
"""
import re
import subprocess
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
CH = (REPO / "scripts" / "chain_v16.sh").read_text()
CODE = "\n".join(l for l in CH.splitlines() if not l.lstrip().startswith("#"))


class TestChainV16(unittest.TestCase):
    def test_syntax(self):
        subprocess.run(["bash", "-n", str(REPO / "scripts" / "chain_v16.sh")], check=True)

    def test_waits_on_log_markers_never_on_a_runner_process_name(self):
        self.assertIn("wait_marker", CODE)
        for step in ("t27_nogate_rule_crucial", "t26_cost_learner_crucial", "t21_admission_pair"):
            self.assertNotRegex(CODE, rf"pgrep[^\n]*{step}",
                                f"waits on the {step} process name — self-match risk")

    def test_every_pgrep_is_bracketed_or_anchored(self):
        """Two safe forms: a bracketed literal (vll[m]) or a ^-anchored argv prefix. The chain's own
        command line is `bash scripts/chain_v16.sh`, so `^bash scripts/t27_...` cannot match it."""
        for m in re.findall(r"pgrep[^\n]*", CODE):
            safe = "vll[m] serv[e]" in m or re.search(r'pgrep -f "\^', m) or re.search(r"pgrep -f '\^", m)
            self.assertTrue(safe, f"pgrep is neither bracketed nor anchored: {m}")

    def test_each_step_clears_the_tier_before_starting(self):
        self.assertIn("clear_tier || return 1", CODE)
        self.assertIn("rm -rf /mnt/tier/ssd_tier", CODE)

    def test_clear_tier_refuses_the_wrong_drive(self):
        """It used to pin the literal `= /dev/nvme1n1`. That is the guard's MECHANISM, and the 09-08 reboot showed
        the mechanism was wrong: kernel nvme names swap across boots, so after it /dev/nvme1n1 is the Kingston and
        this step would have cleared nothing (or, with the names the other way, the wrong disk). The INTENT -- only
        ever rm -rf the Crucial's tier -- is what belongs in a test."""
        self.assertIn("tools/tier_ident.sh /mnt/tier/ssd_tier", CODE)
        self.assertRegex(CODE, r"TIER_DRIVE=//p'\)\" = crucial")
        self.assertNotIn("= /dev/nvme1n1", CODE)

    def test_clear_tier_waits_for_any_engine_to_leave(self):
        self.assertRegex(CODE, r"while pgrep -f 'vll\[m\] serv\[e\]'[^\n]*do sleep")

    def test_a_hold_marker_stops_the_chain(self):
        self.assertIn("logs/CHAIN_HOLD", CODE)

    def test_waiting_has_a_timeout_so_it_cannot_hang_forever(self):
        self.assertIn("TIMEOUT", CODE)
        self.assertRegex(CODE, r"n -gt \d+")

    def test_t30_is_not_in_the_chain(self):
        self.assertNotIn("t30", CODE.lower())

    def test_the_steps_are_the_crucial_runners_in_order(self):
        i21 = CODE.index("t21_admission_pair_chain.log")
        i27 = CODE.index("scripts/t27_nogate_rule_crucial.sh")
        i26 = CODE.index("scripts/t26_cost_learner_crucial.sh")
        self.assertLess(i21, i27)
        self.assertLess(i27, i26)

    def test_it_clears_a_stale_lock_but_only_when_nothing_owns_it(self):
        """09-02: a hand-stopped runner left its lock; the relaunch would have exited 0 as a
        'duplicate', which looks exactly like success. Clearing must check for a live owner."""
        self.assertIn("clear_stale_lock", CODE)
        self.assertIn('clear_stale_lock "$sh" || return 1', CODE)
        # the guard: a lock whose owner is alive must NOT be removed
        self.assertIn('pgrep -f "^bash $sh"', CODE)
        self.assertIn("not touching its lock", CODE)
        # and the removal must be rmdir of a .lock, never a blanket rm -rf
        self.assertIn('rmdir "$lock"', CODE)
        self.assertNotIn("rm -rf logs/.", CODE)

    def test_it_is_single_instance(self):
        self.assertIn('mkdir "$LOCK"', CODE)


if __name__ == "__main__":
    unittest.main()
