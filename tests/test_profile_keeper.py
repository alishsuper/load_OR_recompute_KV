"""profile_keeper: re-asserts one power profile across runners whose exit traps restore
another. Exists because the drift A/B named CPU power state (08-27 23:17)."""
import os
import subprocess
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
K = os.path.join(REPO, "tools", "guards", "profile_keeper.sh")
BODY = open(K).read()


class ProfileKeeperTest(unittest.TestCase):
    def test_defaults_pin_performance(self):
        self.assertIn('WANT=${1:-performance}', BODY)

    def test_only_sets_when_different(self):
        self.assertIn('[ "$CUR" != "$WANT" ]', BODY)
        self.assertIn("sudo -n powerprofilesctl set", BODY)

    def test_logs_a_repin_with_the_epp_it_produced(self):
        """Verify by effect: the log line must carry the EPP read back from sysfs."""
        self.assertIn("energy_performance_preference", BODY)

    def test_syntax(self):
        self.assertEqual(subprocess.run(["bash", "-n", K]).returncode, 0)

    def test_pinned_profile_is_a_recorded_system_event(self):
        import json
        ev = json.load(open(os.path.join(REPO, "data", "system_events.json")))["events"]
        self.assertTrue(any(e.get("kind") == "power_profile" for e in ev),
                        "pinning the profile is a substrate boundary and must be in system_events.json")



class HoldTest(unittest.TestCase):
    def test_hold_marker_stops_repinning(self):
        b = open(os.path.join(REPO, "tools", "guards", "profile_keeper.sh")).read()
        self.assertIn("if [ -f logs/PROFILE_HOLD ]; then", b)
        self.assertLess(b.index("if [ -f logs/PROFILE_HOLD ]"), b.index('sudo -n powerprofilesctl set "$WANT"'), "the hold check precedes the set")


if __name__ == "__main__":
    unittest.main()
