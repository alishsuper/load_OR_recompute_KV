"""The LMCache TTFT table that goes to the advisor.

A table shown to someone else is the one place a void arm does real damage, so these tests are mostly about what
must NOT appear in it: the pre-09-04 arms that served zero hits (PYTHONHASHSEED unset, risk 14), the two disk arms
whose engine died at request ~890, and the superseded w8 set. Each of those looks like a perfectly good row.
"""
import json
import os
import re
import subprocess
import sys
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
import lmcache_ttft_table as T  # noqa: E402

VENV = os.path.join(REPO, ".venv", "bin", "python3")
PYBIN = VENV if os.path.exists(VENV) else sys.executable


class WhatMustNotBeShown(unittest.TestCase):
    OUT = subprocess.run([PYBIN, os.path.join(REPO, "tools", "lmcache_ttft_table.py")],
                         cwd=REPO, capture_output=True, text=True, timeout=600).stdout

    def test_no_arm_with_zero_hit_tokens_appears_as_a_result(self):
        """Those arms measure an empty cache wearing a cache's name."""
        for arm in ("lm2_cpuonly", "lm2_disk", "lm3_cpuonly", "lm3_disk", "lm3_disk_gated"):
            self.assertEqual(T.hits(arm), 0, f"{arm} was supposed to be one of the hitless arms")
        for _, _, _, _, _, arms in T.SETS:
            for arm, _label in arms:
                h = T.hits(arm)
                self.assertTrue(h is None or h > 0, f"{arm} is in the table with {h} hit tokens")

    def test_the_arms_whose_engine_died_are_not_in_any_set(self):
        shown = {a for _, _, _, _, _, arms in T.SETS for a, _ in arms}
        self.assertNotIn("lm_c9_disk", shown)
        self.assertNotIn("lm_c10_disk", shown)

    def test_the_superseded_wait_rule_set_is_not_shown(self):
        shown = {a for _, _, _, _, _, arms in T.SETS for a, _ in arms}
        self.assertFalse(any(a.startswith("lm_w8") for a in shown), "the w8 set ran an earlier rule than w9")

    def test_every_exclusion_is_stated_in_the_output_with_a_reason(self):
        self.assertIn("Arms deliberately excluded", self.OUT)
        for frag in ("PYTHONHASHSEED", "eviction bug", "superseded"):
            self.assertIn(frag, self.OUT, f"the table does not say why {frag!r} arms are missing")


class TheNumbersAreTheBankedOnes(unittest.TestCase):
    """Cross-check against figures recorded independently by each experiment's own runner."""

    OUT = WhatMustNotBeShown.OUT

    def test_t46_reproduces_its_registered_deltas(self):
        self.assertIn("+4,946", self.OUT, "T46's t1 (the tier's cost) does not match the banked +4,946")
        self.assertIn("+1,095", self.OUT, "T46's t3 does not match the banked +1,095")

    def test_t44_reproduces_its_tier_cost(self):
        self.assertIn("+4,710", self.OUT)

    def test_t62_reproduces_its_admission_gain(self):
        self.assertIn("-3,793", self.OUT)

    def test_the_control_is_first_in_every_set_and_marked(self):
        self.assertEqual(self.OUT.count("this is the baseline"), len(T.SETS))


class TheDistributionIsReported(unittest.TestCase):
    OUT = WhatMustNotBeShown.OUT

    @staticmethod
    def _tables(out):
        """Every markdown table as (headers, [row dicts]) -- parsed by HEADER NAME, not by position.

        The first version of these tests read the quantiles by column index and broke the moment two columns were
        added, reporting 'p99 > max' when it was really reading device GB. A test that a layout change can make
        lie is worse than no test."""
        tables, hdr, rows = [], None, []
        for line in out.split("\n"):
            if not line.startswith("|"):
                if hdr:
                    tables.append((hdr, rows)); hdr, rows = None, []
                continue
            cells = [c.strip() for c in line.strip("|").split("|")]
            if hdr is None:
                hdr = cells
            elif set("".join(cells)) <= set("-: "):
                continue
            else:
                rows.append(dict(zip(hdr, cells)))
        if hdr:
            tables.append((hdr, rows))
        return tables

    def test_it_reports_the_tail_and_the_device_cost_not_just_the_mean(self):
        """On a tiered system the disk arms' damage is in the tail, and the write-side claim lives in GB."""
        for col in ("mean", "p50", "p90", "p95", "p99", "read GB", "wrote GB"):
            self.assertIn(f"| {col} |", self.OUT.replace("|---", "|"), f"the table has no {col} column")

    def test_it_says_which_arm_carries_which_of_our_two_mechanisms(self):
        """The user could not tell what 'before + our store admission' was. Each arm must state its config."""
        for col in ("fetch rule", "store admission"):
            self.assertIn(col, self.OUT, f"the table does not say, per arm, whether it ran the {col}")

    def test_quantiles_are_monotone_in_every_row(self):
        checked = 0
        for hdr, rows in self._tables(self.OUT):
            if "p90" not in hdr:
                continue
            for r in rows:
                def num(k):
                    return int(re.sub(r"[^0-9]", "", r[k])) if re.search(r"\d", r[k]) else None
                p50, p90, p95, p99 = (num("p50"), num("p90"), num("p95"), num("p99"))
                if None in (p50, p90, p95, p99):
                    continue
                self.assertLessEqual(p50, p90, r); self.assertLessEqual(p90, p95, r)
                self.assertLessEqual(p95, p99, r)
                checked += 1
        self.assertGreaterEqual(checked, 8, f"only {checked} rows were checked")

    def test_the_baseline_of_each_set_is_named_as_such(self):
        """T54's baseline is disk+wait rule; T62's is plain disk. Saying '+ our store admission' without saying
        what it is added TO is what made the first version of this table unreadable."""
        marked = [r for _h, rows in self._tables(self.OUT) for r in rows
                  if any("this is the baseline" in v for v in r.values())]
        self.assertEqual(len(marked), len(T.SETS), "not every set marks its baseline row")

    def test_the_truncated_control_is_flagged_where_it_is_used(self):
        """T62's control has 111 of 1,000 requests with no recorded TTFT; a reader must be told."""
        self.assertIn("111 of 1,000", self.OUT)
        d = json.load(open(os.path.join(REPO, "results", "prefetch_ceiling", "lm_a2_plain.json")))["results"]
        missing = [r for r in d if not r.get("error") and r.get("ttft") is None]
        self.assertEqual(len(missing), 111, "the flagged count no longer matches the arm")


if __name__ == "__main__":
    unittest.main()
