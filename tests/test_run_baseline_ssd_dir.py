"""run_baseline.sh RLKV_SSD_DIR: the tier can be moved to another filesystem per arm.

Added 08-27 when the OS drive (Kingston SFYRD2000G) was found throttling at 76/79 C composite
under the tier's ~10 TB/arm churn. The dangerous part is the cold-start `rm -rf` of the tier
directory, so the override is guarded: absolute, below a mount, never a root."""
import os
import re
import subprocess
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RB = os.path.join(REPO, "run_baseline.sh")
BODY = open(RB).read()


class SsdDirTest(unittest.TestCase):
    def test_default_is_the_project_tier_dir(self):
        self.assertIn('SSD_DIR="${RLKV_SSD_DIR:-$PROJ/data/ssd_tier}"', BODY)

    def test_every_tier_json_uses_the_variable(self):
        """All three tier specs (bounded rlkv_fs, stock fs, STOCK_TIER) must follow the override
        or an arm could clear one directory and write to another."""
        self.assertEqual(BODY.count('\\"root_dir\\":\\"$SSD_DIR\\"'), 3)
        self.assertNotIn('root_dir\\":\\"$PROJ/data/ssd_tier', BODY)

    def test_cold_start_clears_the_overridden_dir_with_a_guard(self):
        self.assertIn('rm -rf "${SSD_DIR:?}"/*', BODY)
        self.assertRegex(BODY, r'case "\$SSD_DIR" in /\*/\*\) ;; \*\) echo "REFUSING')

    def test_guard_rejects_roots_and_relative_paths(self):
        """Exercise the guard itself, not just its text: extract the case line and run it."""
        m = re.search(r'^case "\$SSD_DIR" in .*$', BODY, re.M)
        self.assertIsNotNone(m)
        for bad in ("/", "/mnt", "data/ssd_tier", ""):
            rc = subprocess.run(["bash", "-c", f'SSD_DIR="{bad}"; {m.group(0)}; echo ok'],
                                capture_output=True, text=True).returncode
            self.assertEqual(rc, 1, f"guard accepted {bad!r}")
        for good in ("/mnt/tier/ssd_tier", "/home/x/RL_KV/data/ssd_tier"):
            p = subprocess.run(["bash", "-c", f'SSD_DIR="{good}"; {m.group(0)}; echo ok'],
                               capture_output=True, text=True)
            self.assertEqual(p.stdout.strip(), "ok", f"guard rejected {good!r}")

    def test_syntax(self):
        self.assertEqual(subprocess.run(["bash", "-n", RB]).returncode, 0)


if __name__ == "__main__":
    unittest.main()
