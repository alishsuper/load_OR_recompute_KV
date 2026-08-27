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
        """Both RLKV tier specs (bounded rlkv_fs, capacity-less fs) must follow the override or an
        arm could clear one directory and write to another. The STOCK_TIER spec has no tier at
        all since 08-28 (it filled the OS disk)."""
        self.assertEqual(BODY.count('\\"root_dir\\":\\"$SSD_DIR\\"'), 2)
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


class StockTierTest(unittest.TestCase):
    def test_stock_spec_gets_no_unbounded_fs_tier(self):
        """08-28 04:01: the stock arm wrote the OS disk at 42 GB/min through vLLM's capacity-less
        'fs' tier and was stopped 14 min before the root filesystem filled. GPU+DRAM only."""
        body = open(RB).read()
        i = body.index('STOCK_TIER:-0')
        block = body[i:i + 900]
        self.assertIn('"spec_name\\":\\"TieringOffloadingSpec\\"', block)
        self.assertNotIn("secondary_tiers", block.split("else")[0], "stock spec must not get an fs tier")
        self.assertEqual(body.count('\\"type\\":\\"fs\\"'), 1, "the only stock-fs reference is the bounded-SSD_BYTES-unset branch")


if __name__ == "__main__":
    unittest.main()
