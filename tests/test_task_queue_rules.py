"""The task queue's two user rules (2026-09-02), as tests rather than habits.

  17:35  table 2 is ordered P1, then P2, then P3 (parallel exceptions only with the user's confirmation)
  17:40  a task inherits at least the highest priority of the risks it addresses: a P1 risk => a P1 task
"""
import json
import re
import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
Q = json.loads((REPO / "data" / "task_queue.json").read_text())
R = json.loads((REPO / "data" / "risk_register.json").read_text())
RANK = {"P1": 0, "P2": 1, "P3": 2}
RISK_PRI = {r["id"]: r["priority"] for r in R["risks"]}
# 09-07: a CANCELLED task (T51, the deck for the cancelled 09-11 meeting) is not live work -- it keeps its
# record and its retired id but no `order`, so the ordering rules below must not reach for one.
# 09-08: this filter is no longer written twice. It knew only "done" and `cancelled`, so a RETIRED task (T45, T63)
# and a DESCOPED one (T47llama) stayed in the tests' idea of the queue after the table had dropped them -- and the
# rules below died on RANK["retired"] instead of checking anything. The table's own definition is imported.
sys.path.insert(0, str(REPO / "tools"))
import summary_tables  # noqa: E402

LIVE = [t for t in Q["tasks"] if summary_tables.is_live(t)]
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
    def test_order_agrees_with_the_order_the_table_renders(self):
        """SUPERSEDED the priority-then-order rule (user, 09-08: "can you sort table 2?"). Table 2 is sorted by WHEN
        EACH TASK RUNS now, so `order` is only the tie-break between two tasks in the same slot. It must not fight the
        sort: renumbering it to agree means the tie-break can never reorder rows against their dates."""
        rendered = [t["id"] for t in sorted(LIVE, key=summary_tables._run_order_key)]
        by_order = [t["id"] for t in sorted(LIVE, key=lambda t: t["order"])]
        self.assertEqual(by_order, rendered, "`order` disagrees with the run order the table renders")

    def test_orders_are_unique_and_dense(self):
        orders = sorted(t["order"] for t in LIVE)
        self.assertEqual(orders, list(range(1, len(LIVE) + 1)), orders)

    def test_a_parallel_exception_is_marked_confirmed_or_pending(self):
        for t in LIVE:
            if "parallel_exception" in t:
                self.assertRegex(t["parallel_exception"], r"confirmed \d{4}-\d{2}-\d{2}|pending your confirmation", t["id"])


class ScheduleFieldsAreReadable(unittest.TestCase):
    """User, 09-09: "why does start use 09-09 format but eta uses day of the week? It's very difficult to read."

    They were both free prose, and each also carried the REASONING for its own date, so no renderer could format
    them consistently -- one column got parsed and reformatted, the other got printed raw, and the table read as two
    different calendars. A schedule field that argues its case cannot live in a column; the argument belongs in
    notes."""

    FORM = re.compile(r"^(Mon|Tue|Wed|Thu|Fri|Sat|Sun) \d{2}-\d{2} \d{2}:\d{2}$")

    def test_every_live_start_is_one_format(self):
        for t in LIVE:
            self.assertRegex(t["start"], self.FORM,
                             f"{t['id']} start is not 'Ddd MM-DD HH:MM' -- put the reasoning in notes")

    def test_every_live_eta_is_that_format_or_an_explicit_TBD(self):
        for t in LIVE:
            eta = str(t.get("eta_end", ""))
            self.assertTrue(self.FORM.match(eta) or eta == "TBD",
                            f"{t['id']} eta_end is {eta!r} -- use the same format as start, or exactly 'TBD'")

    def test_start_and_eta_use_the_SAME_format(self):
        """The actual complaint: one column dated 09-09 while the other said Wed."""
        for t in LIVE:
            if t.get("eta_end") == "TBD":
                continue
            self.assertEqual(bool(self.FORM.match(t["start"])), bool(self.FORM.match(t["eta_end"])), t["id"])

    def test_an_eta_is_not_before_its_start(self):
        order = {d: i for i, d in enumerate(("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"))}

        def key(v):
            d, md, hm = v.split()
            mo, day = md.split("-")
            h, mi = hm.split(":")
            return (int(mo), int(day), int(h), int(mi), order[d])
        for t in LIVE:
            if t.get("eta_end") == "TBD":
                continue
            self.assertLessEqual(key(t["start"]), key(t["eta_end"]),
                                 f"{t['id']} finishes before it starts")


class Hygiene(unittest.TestCase):
    def test_a_cancelled_task_is_out_of_the_ordering_and_says_why(self):
        for t in CANCELLED:
            self.assertNotIn("order", t, f"{t['id']} is cancelled but still holds a table position")
            self.assertRegex(t["cancelled"], r"20[0-9]{2}-[0-9]{2}-[0-9]{2}", t["id"])

    def test_a_retired_task_is_out_of_the_ordering_too(self):
        """A task that will not run must not hold a table position -- the rule already applied to CANCELLED, and three
        retired/descoped tasks kept theirs (T45, T63, T47llama), which is what made the orders non-dense."""
        for t in Q["tasks"]:
            if summary_tables.is_retired_or_done(t) and str(t.get("status", "")).lower().startswith(
                    ("cancelled", "descoped", "retired", "superseded", "withdrawn")):
                self.assertNotIn("order", t, f"{t['id']} is {t['status']!r} but still holds a table position")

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
