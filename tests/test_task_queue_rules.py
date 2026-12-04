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
import _paths  # noqa: E402,F401 -- every tools/* subfolder on sys.path (12-04)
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

    def test_every_non_terminal_task_carries_an_order(self):
        """09-23: T118b was registered without `order`, and is_live() -- which requires one -- silently dropped it from
        table 2 AND from every test in this class, for four hours. A row that is neither done nor ordered is a row nobody
        can see; refuse it at registration."""
        import summary_tables
        missing = [t["id"] for t in Q["tasks"] if not summary_tables.is_retired_or_done(t) and "order" not in t]
        self.assertEqual(missing, [], f"non-terminal rows without an order are invisible to the table: {missing}")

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


class OneGpuMeansOneTaskAtATime(unittest.TestCase):
    """User, 09-09: "some of the tasks will be running at the same time, is it normal?"

    Mostly it was not normal, it was three different representation defects. T55 claimed Wed 16:00 -> Fri 01:00 and
    so appeared to occupy the GPU for 33 hours and collide with five tasks; its actual GPU work is a six-hour block
    of Qwen arms, with an off-engine build long before it. T62 overlapped T49c11 by design -- its arms run inside
    that session -- but nothing in the table could say so. And T61 and T37c both genuinely claimed Thu 09:00.

    There is one GPU. Two tasks that both need it must not overlap unless one declares it shares the other's
    session, and a task whose ETA spans time it is not running should say so in notes instead of in the ETA."""

    DATED = re.compile(r"\w{3} (\d{2})-(\d{2}) (\d{2}):(\d{2})")

    def _mins(self, v):
        """Minutes since the year's start on the REAL calendar. 09-30: the old month*31 arithmetic read Sep 30 -> Oct 1 as two
        days (T95's 8.9 h window reported as 32.9 h)."""
        m = self.DATED.match(str(v) or "")
        if not m:
            return None
        import datetime
        day = datetime.date(2026, int(m.group(1)), int(m.group(2))).timetuple().tm_yday
        return day * 1440 + int(m.group(3)) * 60 + int(m.group(4))

    def test_the_window_arithmetic_crosses_a_month_boundary(self):
        self.assertEqual(self._mins("Thu 10-01 01:00") - self._mins("Wed 09-30 16:05"), 8 * 60 + 55)

    def _windows(self):
        out = []
        for t in LIVE:
            s, e = self._mins(t.get("start")), self._mins(t.get("eta_end"))
            if s is None or e is None:
                continue
            out.append((t["id"], s, e, float(t.get("machine_hours") or 0), t.get("shares_session_with")))
        return out

    def test_no_two_gpu_tasks_overlap(self):
        w = self._windows()
        clashes = []
        for i, (a, s, e, mh, sh) in enumerate(w):
            for b, s2, e2, mh2, sh2 in w[i + 1:]:
                if mh <= 0 or mh2 <= 0:
                    continue                     # one of them is desk work; they may share a window
                if s < e2 and s2 < e and sh != b and sh2 != a:
                    clashes.append(f"{a} x {b}")
        self.assertEqual(clashes, [], f"two tasks need the one GPU at once: {clashes}")

    def test_a_declared_shared_session_names_a_real_task(self):
        ids = {t["id"] for t in Q["tasks"]}
        for t in LIVE:
            if t.get("shares_session_with"):
                self.assertIn(t["shares_session_with"], ids,
                              f"{t['id']} shares a session with {t['shares_session_with']}, which does not exist")

    def test_a_gpu_task_window_is_not_wildly_longer_than_its_machine_hours(self):
        """A window far longer than the work is how T55 came to look like a 33-hour occupation. Some slack is normal
        (cool-downs, retries); an order of magnitude means the row is describing a gap."""
        for t in LIVE:
            mh = float(t.get("machine_hours") or 0)
            if mh <= 0:
                continue
            s, e = self._mins(t.get("start")), self._mins(t.get("eta_end"))
            if s is None or e is None:
                continue
            self.assertLessEqual((e - s) / 60.0, max(4.0, mh * 3),
                                 f"{t['id']} spans {(e - s) / 60:.1f} h for {mh} GPU-hours -- if that includes time "
                                 f"it is not running, put the gap in notes, not in the ETA")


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
