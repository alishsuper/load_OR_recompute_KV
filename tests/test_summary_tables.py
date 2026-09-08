"""The 'summary' magic word (tools/summary_tables.py). 09-04: table 1 carries a 'passes if / fails if' column and the
summary never says 'falsifier' (the user's word choice)."""
import os
import re
import sys
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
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
        self.assertGreater(len(self.live_p1()), 2, "the scan is discovering nothing; the filter is wrong")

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

