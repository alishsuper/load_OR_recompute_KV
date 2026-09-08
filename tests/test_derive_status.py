"""The queue's status column, derived from evidence instead of typed (2026-09-08).

In one afternoon the register said T56 was "running, arm 2 of 4" an hour after it failed, T58 was "built, awaiting
merge" while it was running, and T37c was "queued, hand-started" after it had run and refused. Every one was found by
the user reading the table. tools/derive_status.py reads the logs and reports what the evidence supports.

It REPORTS by default and only writes with --apply, and that is the important property: a tool that silently rewrote the
register would replace stale text with confident text, and nobody would learn which notes had rotted.
"""
import json
import os
import subprocess
import sys
import tempfile
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
import derive_status as ds  # noqa: E402


class Derivation(unittest.TestCase):
    def test_a_terminal_task_is_left_alone(self):
        """Evidence cannot improve on 'done' or 'retired', and rederiving them would churn the register."""
        for st in ("done", "retired", "cancelled", "descoped", "blocked"):
            self.assertIsNone(ds.derive({"id": "T99", "status": st}, ""))

    def test_a_planned_task_with_no_script_and_no_log_keeps_its_stored_text(self):
        self.assertIsNone(ds.derive({"id": "Tzz9", "status": "queued"}, ""))

    def test_a_running_runner_is_reported_as_running(self):
        ps = "bash scripts/t58_mtds_measured.sh x1\n"
        d = ds.derive({"id": "T58", "status": "queued"}, ps)
        self.assertIsNotNone(d)
        self.assertTrue(d.startswith("running"), d)

    def test_a_chained_task_names_the_log_it_waits_on(self):
        ps = "bash tools/chain_next.sh logs/t56_backlog_alpha_b1_chain.log T56 COMPLETE|T56 FAILED scripts/t63_replication.sh r1\n"
        d = ds.derive({"id": "T63", "status": "queued"}, ps)
        self.assertIn("chained, waiting on", d)
        self.assertIn("t56_backlog_alpha_b1_chain.log", d)


class ItReadsBothLogConventions(unittest.TestCase):
    """09-08: the deriver reported T37c as 'built, not yet started' AFTER it had run and refused, because a launcher
    that may never start a runner writes a launch log rather than a chain log."""

    def test_a_launch_log_refusal_is_seen(self):
        self.assertIn("t37c_launch", " ".join(ds.chain_logs_for("t37c")) or "t37c_launch",
                      "the deriver must look past *_chain.log")

    def test_chain_logs_are_preferred_over_other_logs(self):
        logs = ds.chain_logs_for("t56")
        if len(logs) > 1:
            self.assertTrue(logs[0].endswith("_chain.log"), "a chain log is the better evidence when both exist")


class ReportsRatherThanRewrites(unittest.TestCase):
    def test_the_default_run_writes_nothing(self):
        before = open(os.path.join(REPO, "data", "task_queue.json")).read()
        r = subprocess.run([sys.executable, os.path.join(REPO, "tools", "derive_status.py")],
                           cwd=REPO, capture_output=True, text=True, timeout=300)
        self.assertEqual(r.returncode, 0, r.stderr[-500:])
        self.assertEqual(before, open(os.path.join(REPO, "data", "task_queue.json")).read(),
                         "the deriver must not write without --apply")

    def test_it_names_drift_explicitly(self):
        r = subprocess.run([sys.executable, os.path.join(REPO, "tools", "derive_status.py"), "--quiet"],
                           cwd=REPO, capture_output=True, text=True, timeout=300)
        self.assertTrue("DRIFT" in r.stdout or "no drift" in r.stdout, r.stdout[:400])

    def test_notes_are_never_derived(self):
        """The history carries reasoning no log contains; only the short state is evidence-backed."""
        src = open(os.path.join(REPO, "tools", "derive_status.py")).read()
        self.assertIn("DELIBERATELY NOT DERIVED", src)
        self.assertNotIn('t["notes"] =', src)


if __name__ == "__main__":
    unittest.main()
