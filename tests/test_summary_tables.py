"""The 'summary' magic word (tools/analysis/summary_tables.py). 09-04: table 1 carries a 'passes if / fails if' column and the
summary never says 'falsifier' (the user's word choice)."""
import os
import re
import sys
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
import _paths  # noqa: E402,F401 -- every tools/* subfolder on sys.path (12-04)
os.chdir(REPO)
import summary_tables  # noqa: E402
import json  # noqa: E402



class Columns(unittest.TestCase):
    """09-07 23:45: an absolute-value bar (|fixed minus adaptive| <= 100 ms) and a conditional probability (P(reuse | k))
    put a bare pipe inside a cell. Markdown counts it as a column delimiter, so six rows rendered with the wrong number
    of columns and their text appeared under the wrong headings. Every cell is escaped now."""

    def setUp(self):
        self.text = summary_tables.main(150)

    def test_every_row_has_its_header_column_count(self):
        header = None
        for line in self.text.splitlines():
            if not line.startswith("|"):
                header = None
                continue
            n = line.replace("\\|", "").count("|")
            if header is None:
                header = n
                continue
            if "---" in line:
                continue
            self.assertEqual(n, header, f"column count {n} against header {header}: {line[:120]}")

    def test_a_pipe_inside_a_cell_is_escaped(self):
        self.assertEqual(summary_tables.cut("P(reuse | k) rises", 100), "P(reuse \\| k) rises")
        self.assertEqual(summary_tables.cut("|V| <= 100 ms", 100), "\\|V\\| <= 100 ms")

    def test_the_real_data_still_contains_the_cells_that_broke_it(self):
        """A regression guard that fails if someone 'fixes' this by editing the data instead of the renderer."""
        q = json.load(open("data/task_queue.json"))
        raw = json.dumps(q)
        self.assertIn("P(reuse | k)", raw, "T55's status is where the conditional-probability pipe lives")
        self.assertIn("\\|", self.text, "the rendered summary escapes at least one pipe")

class Tables(unittest.TestCase):
    def setUp(self):
        self.text = summary_tables.main(150)

    def test_five_tables(self):
        for h in ("### 1. Key experiments", "### 2. Task queue", "### 3. Claims register", "### 4. Risk register", "### 5. The ten closest works"):
            self.assertIn(h, self.text, h)

    def test_table_one_has_the_pass_fail_column_for_every_banked_task(self):
        t1 = self.text[self.text.index("### 1."):self.text.index("### 2.")]
        self.assertIn("| task | passes if / fails if | result |", t1)
        rows = [l for l in t1.splitlines() if l.startswith("| T")]
        self.assertGreater(len(rows), 5)
        for r in rows:
            self.assertIn("passes if ", r, r[:60]); self.assertIn("/ fails if ", r, r[:60])
            self.assertNotIn("passes if ? ", r, "a banked task without a pass condition: " + r[:40])

    def test_every_live_p1_task_has_pass_and_fail_conditions(self):
        q = json.load(open("data/task_queue.json"))
        for t in q["tasks"]:
            if t.get("priority") == "P1" and t.get("status") != "done":
                self.assertTrue(t.get("passes_if"), t["id"]); self.assertTrue(t.get("fails_if"), t["id"])

    def test_a_cancelled_task_appears_in_neither_table(self):
        """USER 09-07: the 09-11 professors' meeting is off, so T51 (its deck) is cancelled -- 'remove T51
        from table 2'. A cancelled task keeps its record and its retired id in the file but must not render
        as live work in table 2 nor as a banked result in table 1."""
        q = json.load(open("data/task_queue.json"))
        cancelled = [t for t in q["tasks"] if t.get("cancelled")]
        self.assertTrue(cancelled, "T51 is the first cancelled task; keep the record, not the row")
        t1 = self.text[self.text.index("### 1."):self.text.index("### 2.")]
        t2 = self.text[self.text.index("### 2."):self.text.index("### 3.")]
        for t in cancelled:
            self.assertNotIn(f"| {t['id']} |", t2, f"{t['id']} is cancelled and must not be in table 2")
            self.assertNotIn(f"| {t['id']} ", t1, f"{t['id']} is cancelled and must not be in table 1")
            self.assertNotIn("order", t, f"{t['id']} keeps an order and would come back on a re-sort")


    def test_a_retired_or_descoped_task_leaves_the_queue(self):
        """09-08: the filter knew only 'done' and CANCELLED, so T45 (retired, its trigger never met) and T47llama
        (descoped) kept occupying rows that implied they would run."""
        t2 = self.text[self.text.index("### 2."):self.text.index("### 3.")]
        q = json.load(open("data/task_queue.json"))
        for t in q["tasks"]:
            st = str(t.get("status", "")).strip().lower()
            if st.startswith(("retired", "descoped", "cancelled", "superseded")) or t.get("priority") == "retired":
                self.assertNotIn(f"| {t['id']} |", t2, f"{t['id']} is not live work and must not hold a queue row")

    def test_a_retired_task_keeps_its_reason_in_the_register(self):
        """Retired, not deleted: the record of a question closed without spending the machine hours on it."""
        q = json.load(open("data/task_queue.json"))
        t45 = [t for t in q["tasks"] if t["id"] == "T45"]
        if not t45:
            self.skipTest("T45 not in this checkout")
        self.assertEqual(str(t45[0]["status"]).strip().lower(), "retired")
        notes = str(t45[0].get("notes") or "")
        for k in ("T24", "trigger never fired", "T38"):
            self.assertIn(k, notes, f"the reason must survive the status/notes split: {k}")

    def test_a_cancelled_task_records_why_and_when(self):
        q = json.load(open("data/task_queue.json"))
        for t in q["tasks"]:
            if t.get("cancelled"):
                self.assertRegex(t["cancelled"], r"20[0-9]{2}-[0-9]{2}-[0-9]{2}", t["id"])
                self.assertIn("cancel", (t["cancelled"] + t["status"]).lower(), t["id"])

    def test_cancelled_ids_are_retired_not_reused(self):
        q = json.load(open("data/task_queue.json"))
        ids = [t["id"] for t in q["tasks"]]
        self.assertEqual(len(ids), len(set(ids)), "a task id is reused; ids are append-only")

    def test_plain_words(self):
        self.assertNotIn("falsifier", self.text.lower())
        self.assertEqual(summary_tables.plain("FALSIFIER TRIPPED for x; the falsifier"), "FAIL CONDITION MET for x; the fail condition")


class QueueIsInRunOrder(unittest.TestCase):
    """User, 09-08: a queue you read to find out what happens next should be in that order, not in a hand-kept one."""

    def rows(self):
        text = summary_tables.main(150)
        t2 = text[text.index("### 2."):text.index("### 3.")]
        return [l for l in t2.splitlines() if l.startswith("| T")]

    def test_dated_tasks_come_out_in_chronological_order(self):
        seen = []
        for line in self.rows():
            cells = [c.strip() for c in line.split("|")]
            start = cells[5] if len(cells) > 5 else ""
            md = re.search(r"\b(\d{2})-(\d{2})\b", start)
            hm = re.search(r"~?\b(\d{1,2}):(\d{2})\b", start)
            if md:
                seen.append((int(md.group(1)), int(md.group(2)),
                             int(hm.group(1)) * 60 + int(hm.group(2)) if hm else 0))
        self.assertEqual(seen, sorted(seen), f"queue is not in run order: {seen}")

    def test_the_first_date_in_start_is_the_one_that_decides_the_row(self):
        """The contract a START cell must honour: LEAD with the next action. T66 opened "Stage A DONE Tue 09-08" while
        its next action was Thursday, and sorted two days early -- the row's text disagreed with its position."""
        w = summary_tables._sort_key_for_test
        self.assertEqual(w({"start": "Wed 09-09 ~03:45, all three arms"})[1:4], (9, 9, 225))
        self.assertEqual(w({"start": "Wed 09-09 daytime (build); arms Thu 09-10 ~19:00"})[1:4], (9, 9, 0),
                         "a bare leading date means that day, not a time borrowed from a later clause")
        self.assertLess(w({"start": "Thu 09-10 ~13:00 for stage B. Stage A banked Tue 09-08"})[1:4],
                        w({"start": "Fri 09-11 ~19:00"})[1:4])
        self.assertEqual(w({"start": "after the professor report", "order": 3})[0], 9,
                         "a task with no date is not in the sequence yet")

    def test_undated_tasks_sort_last(self):
        rows = self.rows()
        dated = [i for i, l in enumerate(rows) if re.search(r"\b\d{2}-\d{2}\b", l.split("|")[5] if len(l.split("|")) > 5 else "")]
        undated = [i for i, l in enumerate(rows) if i not in dated]
        if dated and undated:
            self.assertGreater(min(undated), max(dated), "a blocked or conditional task is not part of the sequence yet")


class TheReadableTables(unittest.TestCase):
    """USER 10-12: table 1 grouped by result; table 3 flagged for the paper; table 4 with a mitigation column."""

    def setUp(self):
        self.text = summary_tables.main(150)

    def test_every_done_task_has_an_outcome_from_the_vocabulary(self):
        oc = json.load(open(os.path.join(REPO, "data", "task_outcomes.json")))
        q = json.load(open(os.path.join(REPO, "data", "task_queue.json")))
        done = [t["id"] for t in q["tasks"] if str(t.get("status", "")).strip().lower().startswith("done") and t.get("result") and not t.get("cancelled")]
        self.assertEqual(sorted(i for i in done if i not in oc["outcomes"]), [], "a done task without an outcome: add it to data/task_outcomes.json")
        self.assertTrue(set(oc["outcomes"].values()) <= set(oc["order"]))
        self.assertNotIn("1h. Unclassified", self.text)

    def test_table_one_groups_render_in_their_order_and_hold_every_done_task_once(self):
        t1 = self.text[self.text.index("### 1."):self.text.index("### 2.")]
        heads = [l for l in t1.splitlines() if l.startswith("#### ")]
        self.assertEqual([h.split(".")[0][-2:] for h in heads], sorted(h.split(".")[0][-2:] for h in heads))
        ids = [l.split()[1] for l in t1.splitlines() if l.startswith("| T")]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertIn("#### 1a. Passed its registered bar", t1)

    def test_every_risk_carries_a_mitigation_and_the_column_renders(self):
        r = json.load(open(os.path.join(REPO, "data", "risk_register.json")))["risks"]
        self.assertEqual([x["id"] for x in r if not str(x.get("mitigation", "")).strip()], [])
        t4 = self.text[self.text.index("### 4."):self.text.index("### 5.")]
        self.assertIn("| id | pri | risk | state | mitigation |", t4)
        self.assertNotIn("(none written)", t4)

    def test_table_three_flags_the_paper(self):
        t3 = self.text[self.text.index("### 3."):self.text.index("### 4.")]
        self.assertIn("| rank | in paper | nov | id |", t3)
        self.assertIn("YES (core)", t3); self.assertIn("no (withdrawn)", t3)


class CurrentGaps(unittest.TestCase):
    """USER 10-12: an in-paper claim's gap is its CURRENT state -- open gaps, each mitigation naming the queue task that carries it
    ("for each mitigation ... create some tasks for them now"), then what is closed; the dated history is kept, not deleted."""

    C = json.load(open(os.path.join(REPO, "data", "claims_context.json")))["claims"]
    Q = {t["id"]: t for t in json.load(open(os.path.join(REPO, "data", "task_queue.json")))["tasks"]}

    def test_every_in_paper_claim_carries_a_current_gap(self):
        """10-12 (T157): a gap closed by wording and citation reads "CLOSED IN TEXT (" and names the text that closes it; an
        OPEN gap still names the queue task that carries its mitigation."""
        for cid, v in self.C.items():
            if v.get("in_paper") in ("core", "support"):
                gap = v.get("gap", "")
                self.assertTrue(gap.startswith(("OPEN (", "CLOSED IN TEXT (", "CLOSED (")), cid)   # 10-13: CLOSED by experiments
                if gap.startswith("OPEN ("):
                    self.assertIn("mitigation (T", gap, cid)
                elif gap.startswith("CLOSED IN TEXT ("):
                    self.assertRegex(gap, r"docs/paper/\S+\.md", cid)
                else:                                                   # 10-13: CLOSED by experiments names the tasks
                    self.assertRegex(gap, r"\bT1[0-9]{2}\b", cid)

    def test_every_mitigation_names_a_queued_task_for_that_claim(self):
        for cid, v in self.C.items():
            for tid in re.findall(r"mitigation \((T[0-9]+)", v.get("gap", "")):
                self.assertIn(tid, self.Q, f"{cid}'s gap names {tid}, which is not in the queue")
                self.assertIn(cid, self.Q[tid].get("claims", []), f"{tid} carries {cid}'s mitigation but does not list {cid}")
                self.assertNotIn("cancel", str(self.Q[tid].get("status", "")).lower(), tid)

    def test_the_old_entries_moved_to_history(self):
        self.assertIn("p is still a constant", self.C["C10"].get("gap_history", ""))

    def test_the_gap_column_shows_the_lead_of_each_gap(self):
        """The cell was cut at 70 characters, which showed only "OPEN (10-12): (1) it TIES the best fixed policy on each m";
        160 carries the gap's first finding."""
        text = summary_tables.main(150)
        self.assertIn("the tie is broken where the drive's state changes", text)   # 10-13: C10's gap leads with what closed it
        self.assertIn("CLOSED IN TEXT (10-12, T157)", text)            # 10-12: the five supporting gaps T157 closed in text


if __name__ == "__main__":
    unittest.main()

class EveryP1IsScheduled(unittest.TestCase):
    """User rule, 09-08: "can we just all the tasks with p1 always put in schedule?"

    A P1 with no date is a P1 nobody runs. It cost us Tuesday night: T57 stage 2 was cancelled, its slot emptied, and
    nothing moved into it until the gap was noticed by eye. The queue is the plan of record, so the plan has to be IN it.
    """

    DATED = re.compile(r"\b(Mon|Tue|Wed|Thu|Fri|Sat|Sun)\b|\b\d{2}-\d{2}\b")

    def live_p1(self):
        q = json.load(open("data/task_queue.json"))
        out = []
        for t in q["tasks"]:
            if t.get("priority") != "P1":
                continue
            st = str(t.get("status") or "").strip().lower()
            if st.startswith(("done", "cancelled", "descoped", "retired", "superseded")) or t.get("priority") == "retired":
                continue
            out.append(t)
        return out

    def test_every_live_p1_has_a_dated_start(self):
        bad = [t["id"] for t in self.live_p1() if not self.DATED.search(str(t.get("start") or ""))]
        self.assertEqual(bad, [], f"P1 tasks with no date in START -- they will not be run: {bad}")

    def test_every_live_p1_has_an_eta(self):
        bad = [t["id"] for t in self.live_p1() if not str(t.get("eta_end") or "").strip()]
        self.assertEqual(bad, [], f"P1 tasks with no ETA: {bad}")

    def test_there_are_live_p1_tasks_to_check(self):
        # 10-11: a sanity bound on the scan, not a rule -- with T149 done and the four parked rows retired, two live P1 rows
        # (T150, T99) remain; the bound asks only that the filter finds something.
        # 10-13: every P1 task done (T158 the last) is a legitimate state -- then the scan must find nothing BECAUSE all are done.
        p1 = [t for t in json.load(open(os.path.join(REPO, "data", "task_queue.json")))["tasks"] if t.get("priority") == "P1"]
        if not self.live_p1():
            self.assertTrue(p1 and all(summary_tables.is_retired_or_done(t) for t in p1), "no live P1 found, yet some P1 is not done")
        else:
            self.assertGreaterEqual(len(self.live_p1()), 1)

class StatusIsAStateNotADiary(unittest.TestCase):
    """09-08: the status column had become append-only -- T66's cell carried a full experiment result, T65's carried
    another task's outcome. One column was doing two jobs, current state and history. Status is now a short STATE and
    the history lives in `notes`."""

    MAX = 60

    def tasks(self):
        return json.load(open("data/task_queue.json"))["tasks"]

    def test_every_status_is_short_enough_to_read_in_a_table(self):
        long = [(t["id"], len(str(t.get("status") or ""))) for t in self.tasks()
                if len(str(t.get("status") or "")) > self.MAX]
        self.assertEqual(long, [], f"statuses that are diaries, not states: {long}")

    def test_the_history_was_moved_and_not_deleted(self):
        """A split that loses the reasoning is worse than the diary it replaced."""
        for t in self.tasks():
            if str(t.get("status") or "").strip().lower() in ("queued", "built, awaiting merge") and t.get("order", 0) < 90:
                pass  # a freshly queued task legitimately has little history
        rich = [t for t in self.tasks() if len(str(t.get("notes") or "")) > 300]
        self.assertGreater(len(rich), 3, "the long histories should have landed in notes, not vanished")

    def test_terminal_states_are_recognised_whatever_their_case(self):
        import summary_tables
        text = summary_tables.main(150)
        t2 = text[text.index("### 2."):text.index("### 3.")]
        for t in self.tasks():
            if str(t.get("status") or "").strip().lower().startswith(("retired", "cancelled", "descoped")):
                self.assertNotIn(f"| {t['id']} |", t2,
                                 f"{t['id']} is terminal but still in the queue -- the filter is case-sensitive again")


class DoneMeansTheSameThingInBothTables(unittest.TestCase):
    """09-10: table 1 matched status == "done" exactly while is_live() uses startswith("done"), so a task marked
    "done -- registered FAIL: ..." dropped out of BOTH tables and three of the day's results were missing from the
    summary the user asked for. A task is in exactly one table, never neither."""

    def test_every_task_with_a_result_is_in_exactly_one_table(self):
        q = json.load(open(os.path.join(REPO, "data", "task_queue.json")))
        out = summary_tables.main(400)
        t1 = out.split("### 2.")[0]; t2 = out.split("### 2.")[1].split("### 3.")[0]
        for t in q["tasks"]:
            if t.get("cancelled") or t.get("priority") == "retired":
                continue
            st = str(t.get("status", "")).strip().lower()
            in1 = f"| {t['id']} " in t1; in2 = f"| {t['id']} |" in t2
            if st.startswith("done") and t.get("result"):
                self.assertTrue(in1 and not in2, f"{t['id']} ({st[:40]!r}) should be in table 1 only: t1={in1} t2={in2}")
            elif summary_tables.is_live(t):
                self.assertTrue(in2 and not in1, f"{t['id']} ({st[:40]!r}) should be in table 2 only: t1={in1} t2={in2}")
