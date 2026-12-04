"""Every env var the tier READS must be STAMPED. Enforced, not remembered.

This defect has now happened three times, each time silently turning a real treatment into an
invisible one:

  08-29  the gate-MODE variables were unstamped -> the adaptive pair read as an A/A.
  09-01  RLKV_SSD_DIR was unstamped -> a Kingston arm and a Crucial arm carried identical
         provenance, and check_pairing could not see a cross-substrate pair at all.
  09-02  T21's RLKV_STORE_ADMIT_* were unstamped -> the pairing gate asked "is this an A/A pair?"
         of a pair whose treatment arm declined 7,348 store jobs and wrote 51% fewer bytes.

The arms were fine each time -- verify-by-effect (banners, counters) caught what provenance missed.
But a variable the tier reads and the stamp omits is a treatment the pairing gate is blind to, and
"remember to add it" has now failed three times. This test is the invariant.
"""
import re
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent

# Deliberately unstamped, each with a reason. Adding to this set is a decision, not a shortcut.
EXEMPT: set = set()   # (none today — every tier variable is stamped)
#            ^ a set, not `{}`: an empty brace literal is a DICT, which silently breaks the
#              set-difference below and makes this whole invariant vacuous.


# 09-08, the FOURTH incident and the first on the OTHER serving path: this scanner read bounded_fs_tier.py alone, so
# lmcache_hook/rlkv_lmcache_gate.py -- a second serving path with 13 RLKV variables -- was never inside the guarantee.
# T54's treatment (RLKV_LMCACHE_ADMIT_MIN_TOUCH) declined 11,934 of 16,354 store offers and check_pairing still asked
# "configs identical -- is this an A/A pair?". Every file that READS a treatment variable belongs in this list.
SERVING_PATHS = ("outdated_code/bounded_fs_tier.py", "lmcache_hook/rlkv_lmcache_gate.py")   # 11-01: the old tier moved under outdated_code/


def tier_vars():
    found = set()
    for rel in SERVING_PATHS:
        path = REPO / rel
        if path.exists():
            found |= set(re.findall(r'os\.environ(?:\.get\(|\[)"(RLKV_[A-Z_0-9]+)"', path.read_text()))
    return found


def stamped_vars():
    src = (REPO / "tools" / "run" / "provenance.py").read_text()
    block = src[src.index("keys = ("):src.index("+ tuple(extra_env)")]
    return set(re.findall(r'"(RLKV_[A-Z_0-9]+)"', block))


class TestProvenanceCoversTier(unittest.TestCase):
    def test_every_tier_variable_is_stamped(self):
        missing = tier_vars() - stamped_vars() - EXEMPT
        self.assertEqual(missing, set(),
                         "unstamped tier variables — the pairing gate cannot see these as "
                         "treatments, so a pair differing in one reads as an A/A: "
                         f"{sorted(missing)}")


    def test_both_serving_paths_are_scanned_not_just_the_tier(self):
        """The scanner must reach every file that reads a treatment variable, or the invariant is only half true."""
        for rel in SERVING_PATHS:
            self.assertTrue((REPO / rel).exists(), f"{rel} is named as a serving path but is not in this checkout")
        hook = set(re.findall(r'os\.environ(?:\.get\(|\[)"(RLKV_[A-Z_0-9]+)"',
                              (REPO / "lmcache_hook" / "rlkv_lmcache_gate.py").read_text()))
        self.assertGreaterEqual(len(hook), 10, "the hook's variables should be discovered, not assumed")
        self.assertTrue(hook <= tier_vars(), "the scanner missed variables the hook reads")

    def test_the_fourth_incident_variable_is_stamped(self):
        """T54, 09-08: admission declined 11,934 store offers and the pair still read as an A/A."""
        self.assertIn("RLKV_LMCACHE_ADMIT_MIN_TOUCH", stamped_vars())

    def test_the_three_variables_that_caused_the_three_incidents(self):
        s = stamped_vars()
        for v in ("RLKV_FETCH_GATE_MODE",      # 08-29
                  "RLKV_SSD_DIR",               # 09-01
                  "RLKV_STORE_ADMIT_SEEN"):     # 09-02
            self.assertIn(v, s, f"{v} must stay stamped — it caused an incident")

    def test_sync_lookup_is_stamped(self):
        """It switches the entire lookup protocol; two arms differing in it are not a pair."""
        self.assertIn("RLKV_SYNC_LOOKUP", stamped_vars())

    def test_exemptions_are_explicit(self):
        """An exemption is a decision. If this set grows, the reason must be written beside it."""
        self.assertEqual(EXEMPT, set(), "EXEMPT changed — document the reason in this file")

    def test_the_scanner_actually_finds_variables(self):
        """Guard against the regex silently matching nothing and the test passing vacuously."""
        self.assertGreaterEqual(len(tier_vars()), 5)
        self.assertIn("RLKV_STORE_ADMIT_SEEN", tier_vars())


if __name__ == "__main__":
    unittest.main()
