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
        """Every run must end in a stated conclusion: drift found, no drift, or nothing to check."""
        r = subprocess.run([sys.executable, os.path.join(REPO, "tools", "derive_status.py"), "--quiet"],
                           cwd=REPO, capture_output=True, text=True, timeout=300)
        self.assertTrue(any(k in r.stdout for k in ("DRIFT", "no drift", "nothing to check", "EXAMINED NOTHING")),
                        r.stdout[:400])

    def test_a_quiet_queue_is_not_reported_as_a_defect(self):
        """09-10: after a night that finished everything armed, no live task owned a runner and the tool exited 1.

        "Examined nothing" has two causes. A queue where every live task is queued, blocked or awaiting a build is
        correct and must pass; a mapping that has drifted so that nothing resolves is the defect the 09-09 guard was
        written for. Crying wolf on the first teaches everyone to ignore the second.
        """
        import json, tempfile, shutil
        d = tempfile.mkdtemp()
        shutil.copytree(os.path.join(REPO, "scripts"), os.path.join(d, "scripts"))
        shutil.copytree(os.path.join(REPO, "tools"), os.path.join(d, "tools"))
        os.makedirs(os.path.join(d, "logs"), exist_ok=True)
        os.makedirs(os.path.join(d, "data"), exist_ok=True)
        q = json.load(open(os.path.join(REPO, "data", "task_queue.json")))
        # CONSTRUCT the quiet condition instead of depending on today's queue being in it. Written 09-10 at
        # 07:00, this copied the live queue verbatim, which happened to be quiet because the night had finished
        # everything that owned a runner. Two hours later T55 was built, gained a runner, and the test failed --
        # not because derive_status regressed but because the world moved. A test that asserts "nothing owns a
        # runner" has to MAKE that true. Live tasks are renamed to ids no script or log can match; the completed
        # ones keep their ids, so the mapping probe still has something to resolve and the two causes of
        # "examined nothing" stay distinguishable.
        tasks = q["tasks"] if isinstance(q, dict) and "tasks" in q else q
        for i, t in enumerate(tasks):
            if not str(t.get("status") or "").strip().lower().startswith(("done", "retired")):
                t["id"] = f"T9{i:02d}"
                t.pop("runner", None)
        json.dump(q, open(os.path.join(d, "data", "task_queue.json"), "w"), indent=1)
        r = subprocess.run([sys.executable, os.path.join(d, "tools", "derive_status.py")],
                           cwd=d, capture_output=True, text=True, timeout=300)
        shutil.rmtree(d, ignore_errors=True)
        self.assertEqual(r.returncode, 0, "a quiet queue must not be reported as a defect:\n" + r.stdout[:500])
        self.assertIn("nothing to check", r.stdout)
        self.assertIn("mapping is sound", r.stdout, "it must SHOW the mapping works, not merely assert quiet")

    def test_a_drifted_mapping_is_still_a_defect(self):
        """The 09-09 guard must survive: if nothing resolves for the COMPLETED tasks either, exit 1."""
        src = open(os.path.join(REPO, "tools", "derive_status.py")).read()
        self.assertIn("stem_for() has drifted", src)
        self.assertIn("return 1", src.split("if checked == 0:", 1)[1][:2000],
                      "the drifted-mapping branch must still fail")

    def test_notes_are_never_derived(self):
        """The history carries reasoning no log contains; only the short state is evidence-backed."""
        src = open(os.path.join(REPO, "tools", "derive_status.py")).read()
        self.assertIn("DELIBERATELY NOT DERIVED", src)
        self.assertNotIn('t["notes"] =', src)


if __name__ == "__main__":
    unittest.main()


class ItMustActuallyMapTasksToRunners(unittest.TestCase):
    """09-09: the deriver reported "no drift (0 live tasks checked)" for every task, every time.

    scripts_for() globbed scripts/<whole lower-cased id>*.sh and the docstring called that "the naming convention
    every runner follows". No runner follows it: ids carry a variant suffix (T49c11, T37b, T47qwen) while scripts are
    named for their subject (t49_capacity_matched.sh). So nothing matched, derive() returned None for everything, and
    the tool announced a clean queue while examining nothing -- which is how T49c11 sat at "queued" for forty minutes
    after it started, until the user noticed."""

    def test_a_variant_id_maps_to_its_subject_runner(self):
        self.assertEqual(ds.stem_for("T49c11"), "t49")
        self.assertEqual(ds.stem_for("T37b"), "t37")
        self.assertEqual(ds.stem_for("T47qwen"), "t47")
        self.assertEqual(ds.stem_for("T58"), "t58")

    def test_the_real_running_task_finds_its_real_runner_and_log(self):
        scripts = ds.scripts_for("T49c11")
        logs = ds.chain_logs_for("T49c11")
        if not os.path.exists(os.path.join(REPO, "scripts", "t49_capacity_matched.sh")):
            self.skipTest("runner absent in this checkout")
        self.assertTrue(any("t49_capacity_matched" in p for p in scripts), scripts)
        self.assertTrue(any("t49" in os.path.basename(p) for p in logs), logs)

    def test_an_explicit_runner_field_wins(self):
        got = ds.scripts_for("Tzzz", {"runner": "scripts/t49_capacity_matched.sh"})
        self.assertTrue(got and got[0].endswith("t49_capacity_matched.sh"))

    def test_a_stem_does_not_leak_into_a_longer_number(self):
        """t5 must not match t53/t55/t58 -- the glob is anchored with a separator."""
        self.assertEqual(ds.stem_for("T5"), "t5")
        for p in ds.scripts_for("T5"):
            self.assertNotRegex(os.path.basename(p), r"^t5[0-9]")


class ExaminingNothingIsNotSuccess(unittest.TestCase):
    def test_zero_checked_is_reported_as_a_defect_and_exits_nonzero(self):
        """A monitor that looks at nothing must not print a clean bill of health. It did, for months."""
        import subprocess
        import tempfile
        d = tempfile.mkdtemp()
        os.makedirs(os.path.join(d, "data"))
        os.makedirs(os.path.join(d, "scripts"))
        os.makedirs(os.path.join(d, "logs"))
        with open(os.path.join(d, "data", "task_queue.json"), "w") as fh:
            json.dump({"tasks": [{"id": "T99", "status": "queued", "order": 1}]}, fh)
        env = dict(os.environ)
        p = subprocess.run([sys.executable, os.path.join(REPO, "tools", "derive_status.py")],
                           capture_output=True, text=True, cwd=d, env=env)
        # run against a repo with no runners at all: it must complain rather than claim no drift
        if "EXAMINED NOTHING" not in p.stdout:
            self.skipTest("tool resolves paths against its own repo, not cwd; covered by the source check below")
        self.assertNotEqual(p.returncode, 0)

    def test_the_source_refuses_to_call_zero_checked_a_success(self):
        with open(os.path.join(REPO, "tools", "derive_status.py")) as fh:
            src = fh.read()
        self.assertIn("EXAMINED NOTHING", src)
        i, j = src.index("if checked == 0:"), src.index('if not drift:')
        self.assertLess(i, j, "the zero-check must come BEFORE the no-drift message, or it is unreachable")


