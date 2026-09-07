"""The task queue's two user rules (2026-09-02), as tests rather than habits.

  17:35  table 2 is ordered P1, then P2, then P3 (parallel exceptions only with the user's confirmation)
  17:40  a task inherits at least the highest priority of the risks it addresses: a P1 risk => a P1 task
"""
import json
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
Q = json.loads((REPO / "data" / "task_queue.json").read_text())
R = json.loads((REPO / "data" / "risk_register.json").read_text())
RANK = {"P1": 0, "P2": 1, "P3": 2}
RISK_PRI = {r["id"]: r["priority"] for r in R["risks"]}
# 09-07: a CANCELLED task (T51, the deck for the cancelled 09-11 meeting) is not live work -- it keeps its
# record and its retired id but no `order`, so the ordering rules below must not reach for one.
LIVE = [t for t in Q["tasks"] if t["status"] != "done" and not t.get("cancelled")]
CANCELLED = [t for t in Q["tasks"] if t.get("cancelled")]


def risk_ids(task):
    return [str(r).split(" ")[0] for r in task["risks"]]


class RiskInheritance(unittest.TestCase):
    def test_every_live_task_names_only_registered_risks(self):
        for t in LIVE:
            for r in risk_ids(t):
                self.assertIn(r, RISK_PRI, f"{t['id']} cites risk {r}, not in data/risk_register.json")

    def test_a_task_is_at_least_as_urgent_as_its_most_urgent_risk(self):
        for t in LIVE:
            pris = [RISK_PRI[r] for r in risk_ids(t) if RISK_PRI.get(r) in RANK]
            if not pris:
                continue
            need = min(RANK[p] for p in pris)
            self.assertLessEqual(RANK[t["priority"]], need,
                                 f"{t['id']} is {t['priority']} but addresses a {['P1','P2','P3'][need]} risk {risk_ids(t)}")


class Ordering(unittest.TestCase):
    def test_table_2_is_sorted_by_priority_then_order(self):
        # a CONFIRMED parallel exception may sit above higher-priority tasks (user rule 17:35); a pending one may not
        rows = sorted((t for t in LIVE if "confirmed" not in t.get("parallel_exception", "")), key=lambda t: t["order"])
        ranks = [RANK[t["priority"]] for t in rows]
        self.assertEqual(ranks, sorted(ranks), "a lower-priority task sits above a higher one: "
                         + ", ".join(f"{t['id']}:{t['priority']}" for t in rows))

    def test_orders_are_unique_and_dense(self):
        orders = sorted(t["order"] for t in LIVE)
        self.assertEqual(orders, list(range(1, len(LIVE) + 1)), orders)

    def test_a_parallel_exception_is_marked_confirmed_or_pending(self):
        for t in LIVE:
            if "parallel_exception" in t:
                self.assertRegex(t["parallel_exception"], r"confirmed \d{4}-\d{2}-\d{2}|pending your confirmation", t["id"])


class Hygiene(unittest.TestCase):
    def test_a_cancelled_task_is_out_of_the_ordering_and_says_why(self):
        for t in CANCELLED:
            self.assertNotIn("order", t, f"{t['id']} is cancelled but still holds a table position")
            self.assertRegex(t["cancelled"], r"20[0-9]{2}-[0-9]{2}-[0-9]{2}", t["id"])

    def test_blocked_tasks_say_why(self):
        for t in LIVE:
            if t["status"] == "blocked":
                self.assertTrue(t.get("blocked_by_short"), f"{t['id']} is blocked without blocked_by_short")

    def test_done_tasks_carry_a_result(self):
        for t in Q["tasks"]:
            if t["status"] == "done":
                self.assertTrue(t.get("result"), f"{t['id']} is done without a result")


if __name__ == "__main__":
    unittest.main()


class Pins(unittest.TestCase):
    def test_t15_is_the_last_p2_task_until_the_user_reports_approval(self):
        """User, 2026-09-02 17:45: 'T15 might be only done next week, keep it as a last task of P2
        before I tell you that I got an approval.'"""
        p2 = sorted((t for t in LIVE if t["priority"] == "P2"), key=lambda t: t["order"])
        t15 = next(t for t in Q["tasks"] if t["id"] == "T15")
        if t15["status"] != "done" and "pin" in t15:
            self.assertEqual(p2[-1]["id"], "T15", [t["id"] for t in p2])
            self.assertEqual(t15["status"], "blocked")
