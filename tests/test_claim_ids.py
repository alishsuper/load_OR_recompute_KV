"""T35 (2026-09-02): claim ids C1-C9 must mean one thing everywhere.

Before: WRITEUP's Part C sections were labelled C1..C6, so 'C4' was both 'Three measurement traps' (a
section) and 'Capture is not TTFT' (a claim). After: section labels are dotted (B.3, C.4); the claims
register is the contributions list in WRITEUP sec. 1 and data/claims_context.json; claim_pairs.json
keys are named.
"""
import json
import re
import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
W = (REPO / "docs" / "paper" / "WRITEUP.md").read_text()
CTX = json.loads((REPO / "data" / "claims_context.json").read_text())["claims"]
Q = json.loads((REPO / "data" / "task_queue.json").read_text())
PAIRS = json.loads((REPO / "data" / "claim_pairs.json").read_text())
IDS = {f"C{i}" for i in range(1, 13)}   # 09-06: C12 = the PCR reproduction (was C5; C5 is now the LMCache baseline)


class WriteupDefinesTheRegister(unittest.TestCase):
    def test_each_claim_id_is_defined_exactly_once_in_the_contributions_list(self):
        for cid in sorted(IDS):
            self.assertEqual(len(re.findall(rf"^\s*- \*\*{cid} — ", W, re.M)), 1, cid)

    def test_no_heading_uses_a_bare_part_letter_label(self):
        bad = re.findall(r"^#+ [ABC][0-9]+\. .*$", W, re.M)
        self.assertEqual(bad, [], "a bare 'C4.' heading collides with claim C4; use 'C.4'")

    def test_dotted_section_labels_exist_for_parts_b_and_c(self):
        self.assertTrue(re.search(r"^## B\.1 ", W, re.M)); self.assertTrue(re.search(r"^## C\.1 ", W, re.M))

    def test_every_parenthesised_claim_annotation_is_a_registered_id(self):
        for m in re.findall(r"\((?:claim )?(C[0-9]+)\)", W):
            self.assertIn(m, IDS, m)


class PaperOrder(unittest.TestCase):
    """USER 2026-09-07: table 3 is ordered by weight in the PAPER, not by novelty, and the withdrawn
    claims sit at the bottom. Both orders are kept, so a claim must carry both ranks and the sort the
    renderer applies must actually put the withdrawn ones last (C7 is novelty-rank 2: sorting by the
    wrong key silently promotes a retraction to the third row of the register)."""

    def test_every_claim_carries_both_ranks(self):
        for cid, v in CTX.items():
            self.assertIn("paper_rank", v, cid); self.assertIn("novelty_rank", v, cid)

    def test_paper_ranks_are_a_permutation_of_1_to_n(self):
        ranks = sorted(v["paper_rank"] for v in CTX.values())
        self.assertEqual(ranks, list(range(1, len(CTX) + 1)))

    def test_withdrawn_claims_occupy_the_bottom_ranks(self):
        withdrawn = {c for c, v in CTX.items() if v.get("status_code") == "WITHDRAWN"}
        self.assertTrue(withdrawn, "the register must keep its retractions")
        bottom = {c for c, v in CTX.items() if v["paper_rank"] > len(CTX) - len(withdrawn)}
        self.assertEqual(withdrawn, bottom)

    def test_the_two_contributions_lead(self):
        lead = {c for c, v in CTX.items() if v["paper_rank"] <= 2}
        self.assertEqual(lead, {"C10", "C11"})

    def test_the_renderer_sorts_by_paper_rank_with_withdrawn_last(self):
        sys.path.insert(0, str(REPO / "tools"))
        import summary_tables
        text = summary_tables.main()
        table3 = text.split("### 3.")[1].split("### 4.")[0]      # ids appear in table 2's claim column too
        order = [m.group(1) for m in re.finditer(r"^\| [0-9]+ \| [0-9]+ \| (C[0-9]+) \|", table3, re.M)]
        self.assertEqual(len(order), len(CTX), order)
        self.assertEqual(order[:2], ["C10", "C11"])
        self.assertEqual(order[-1], "C8")
        withdrawn = [c for c, v in CTX.items() if v.get("status_code") == "WITHDRAWN"]
        self.assertEqual(set(order[-len(withdrawn):]), set(withdrawn))


class RegistersAgree(unittest.TestCase):
    def test_claims_context_ids_are_exactly_c1_to_c12(self):
        self.assertEqual(set(CTX), IDS)

    def test_task_queue_cites_only_registered_ids(self):
        for t in Q["tasks"]:
            for c in t["claims"]:
                self.assertIn(c, IDS, f"{t['id']} cites {c}")

    def test_claim_pairs_keys_are_named_not_ids(self):
        for k in PAIRS["claims"]:
            self.assertIsNone(re.match(r"^C[0-9]", k), k)


if __name__ == "__main__":
    unittest.main()
