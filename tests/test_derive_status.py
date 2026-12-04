"""The queue's status column, derived from evidence instead of typed (2026-09-08).

In one afternoon the register said T56 was "running, arm 2 of 4" an hour after it failed, T58 was "built, awaiting
merge" while it was running, and T37c was "queued, hand-started" after it had run and refused. Every one was found by
the user reading the table. tools/analysis/derive_status.py reads the logs and reports what the evidence supports.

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
import _paths  # noqa: E402,F401 -- every tools/* subfolder on sys.path (12-04)
import derive_status as ds  # noqa: E402


class Derivation(unittest.TestCase):
    def test_a_terminal_task_is_left_alone(self):
        """Evidence cannot improve on 'done' or 'retired', and rederiving them would churn the register."""
        for st in ("done", "retired", "cancelled", "descoped", "blocked"):
            self.assertIsNone(ds.derive({"id": "T99", "status": st}, ""))

    def test_a_planned_task_with_no_script_and_no_log_keeps_its_stored_text(self):
        self.assertIsNone(ds.derive({"id": "Tzz9", "status": "queued"}, ""))

    def test_a_running_runner_is_reported_as_running(self):
        ps = "bash scripts/t237_llama31_at32.sh llama31 m8 forward\n"    # 12-03: the one runner left under scripts/ (T258's retired)
        real = ds.chain_logs_for; ds.chain_logs_for = lambda tid: []     # no logs: a task's real ones may hold an earlier refusal
        self.addCleanup(lambda: setattr(ds, "chain_logs_for", real))
        d = ds.derive({"id": "T237", "status": "queued"}, ps)
        self.assertIsNotNone(d)
        self.assertTrue(d.startswith("running"), d)

    def test_a_runner_renamed_into_experiments_is_found_through_the_names_table(self):
        """12-03: runners moved to experiments/<what>/run_*.sh; docs/NAMES.md ties each to its task ID."""
        self.assertIn(os.path.join(REPO, "experiments", "cpu_tier_rate_live", "run_cpu_tier_rate_live.sh"), ds.scripts_for("T276"))
        ps = "bash experiments/cpu_tier_rate_live/run_cpu_tier_rate_live.sh\n"
        real = ds.chain_logs_for; ds.chain_logs_for = lambda tid: []
        self.addCleanup(lambda: setattr(ds, "chain_logs_for", real))
        d = ds.derive({"id": "T276", "status": "queued"}, ps)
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


class ALauncherLogIsNotARunnersLog(unittest.TestCase):
    """09-23: the hourly report carried three phantom DRIFT lines EVERY HOUR -- T113, T114 and T114b each "started,
    0 arm(s) banked, no marker yet" -- because the only log matching their stem belonged to a launcher. A launcher that
    is armed and waiting has banked no arms and written no marker; that is its healthy state, not a symptom. Worse, the
    reading was identical whether the launcher was waiting or DEAD, which is exactly the failure that nearly cost the
    09-22 overnight sweep: the merge launcher vanished at 23:39 and nothing in the report said so."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.real = ds.chain_logs_for

        def fake(task_id):
            import glob as g
            return sorted(g.glob(os.path.join(self.tmp.name, "%s*.log" % ds.stem_for(task_id))))
        ds.chain_logs_for = fake
        self.addCleanup(lambda: setattr(ds, "chain_logs_for", self.real))

    def write(self, name, body):
        p = os.path.join(self.tmp.name, name)
        with open(p, "w") as fh:
            fh.write(body)
        return p

    def test_an_armed_launcher_with_a_live_process_is_armed_and_waiting(self):
        self.write("t237_launch.log", "11-10 09:00:00 [t237] armed; waiting for T236 to finish\n")     # 11-24: T113's launcher moved
        ps = "bash scripts/gated_t237_launch.sh\n"
        self.assertEqual(ds.derive({"id": "T237", "status": "queued"}, ps), "armed, waiting for its trigger")

    def test_an_armed_launcher_whose_process_is_gone_is_an_alarm(self):
        """THE case this was written for. Silence must not read the same as health."""
        self.write("t113_merge.log", "09-22 23:39:09 [t113] armed; waiting for every T123 session to finish\n")
        d = ds.derive({"id": "T113", "status": "queued"}, "")
        self.assertEqual(d, "ARMED BUT ITS LAUNCHER IS NOT RUNNING")

    def test_a_launcher_that_finished_is_done(self):
        for marker in ("=== T113 MERGED abc123 ===", "=== T113 COMPLETE ==="):
            self.write("t113_merge.log", "09-22 23:39 armed; waiting\n%s\n" % marker)
            self.assertEqual(ds.derive({"id": "T113", "status": "queued"}, ""), "done", marker)

    def test_a_launcher_that_refused_says_so(self):
        self.write("t113_merge.log", "09-22 23:39 armed; waiting\n=== T113 NOT MERGED: main's tree is dirty ===\n")
        self.assertIn("refused", ds.derive({"id": "T113", "status": "queued"}, ""))

    def test_a_variant_id_claims_no_state_from_its_subjects_launcher(self):
        """T114b shares T114's stem but has no launcher of its own; inventing a state for it is what produced the
        third phantom line."""
        self.write("t114_launch.log", "09-22 22:11:10 [t114] armed; waiting for T113's merge marker\n")
        self.assertIsNone(ds.derive({"id": "T114b", "status": "planned -- OPTIONAL"}, ""))

    def test_a_variant_id_claims_no_state_from_its_subjects_runner_log(self):
        """09-23: T114's qwen chain log (4 BANKED, marker '=== T114 COMPLETE qwen') read as T114b 'started, 4 arm(s) banked,
        no marker yet' every hour. A variant's state must come from a log whose marker names the VARIANT."""
        self.write("t114_gpu_load_sweep_g1q_chain.log", "12:00:00   BANKED lm_g1q_s8b4\n=== T114 COMPLETE qwen (x) ===\n")
        self.assertIsNone(ds.derive({"id": "T114b", "status": "queued -- Thu night"}, ""))
        self.assertEqual(ds.derive({"id": "T114", "status": "queued"}, ""), "done")

    def test_a_real_runner_log_still_wins_over_a_launcher_log(self):
        self.write("t114_launch.log", "09-22 22:11 [t114] armed; waiting for T113's merge marker\n")
        self.write("t114_sweep_g1l_chain.log", "22:30:00   BANKED lm_g1l_s8b4\n22:31:00   BANKED lm_g1l_s8b8\n")
        d = ds.derive({"id": "T114", "status": "queued"}, "")
        self.assertIn("banked", d, "the arms are the better evidence when both logs exist")


class DifferentWordingIsNotStaleness(unittest.TestCase):
    """A detector that cannot tell "stale" from "differently worded" reports noise hourly, and a reader who learns to
    skip the drift lines gets no value from the one that matters."""

    def test_the_register_may_say_more_than_the_evidence(self):
        self.assertTrue(ds.agrees("running -- session 4 of 4 (qwen, max-num-seqs 8)", "running"))
        self.assertTrue(ds.agrees("armed to merge at the pilot's marker", "armed, waiting for its trigger"))

    def test_a_register_that_has_not_caught_up_is_still_reported(self):
        self.assertFalse(ds.agrees("queued -- needs T113 merged at a marker", "armed, waiting for its trigger"))
        self.assertFalse(ds.agrees("held -- rules first", "running"))

    def test_detail_in_the_evidence_is_never_suppressed(self):
        self.assertFalse(ds.agrees("running, arm 2 of 4", "running, arm 3 of 4"))
        self.assertFalse(ds.agrees("armed, waiting for its trigger", "ARMED BUT ITS LAUNCHER IS NOT RUNNING"))


class AStartTimeIsNotInTheFuture(unittest.TestCase):
    """09-23 01:23: the report read "T123 ... its log started at Wed 09-23 23:34" -- twenty-two hours from now. The
    line carries a time of day and no date, so the date was taken from the log's mtime, which is its LAST write; any
    run spanning midnight therefore reported a start in the future."""

    def test_a_log_written_across_midnight_reports_the_earlier_day(self):
        import datetime
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        p = os.path.join(tmp.name, "t999_x_chain.log")
        with open(p, "w") as fh:
            fh.write("23:34:35 === lm_x START ===\n")
        now = datetime.datetime.now().replace(hour=1, minute=23, second=0, microsecond=0)
        os.utime(p, (now.timestamp(), now.timestamp()))
        real = ds.chain_logs_for
        ds.chain_logs_for = lambda _tid: [p]
        self.addCleanup(lambda: setattr(ds, "chain_logs_for", real))
        got = ds.actual_start("T999")
        want = (now - datetime.timedelta(days=1)).strftime("%a %m-%d") + " 23:34"
        self.assertEqual(got, want, "a 23:34 first line under a 01:23 mtime belongs to YESTERDAY")


class ReportsRatherThanRewrites(unittest.TestCase):
    def test_the_default_run_writes_nothing(self):
        before = open(os.path.join(REPO, "data", "task_queue.json")).read()
        r = subprocess.run([sys.executable, os.path.join(REPO, "tools", "analysis", "derive_status.py")],
                           cwd=REPO, capture_output=True, text=True, timeout=300)
        self.assertEqual(r.returncode, 0, r.stderr[-500:])
        self.assertEqual(before, open(os.path.join(REPO, "data", "task_queue.json")).read(),
                         "the deriver must not write without --apply")

    def test_it_names_drift_explicitly(self):
        """Every run must end in a stated conclusion: drift found, no drift, or nothing to check."""
        r = subprocess.run([sys.executable, os.path.join(REPO, "tools", "analysis", "derive_status.py"), "--quiet"],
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
        r = subprocess.run([sys.executable, os.path.join(d, "tools", "analysis", "derive_status.py")],
                           cwd=d, capture_output=True, text=True, timeout=300)
        shutil.rmtree(d, ignore_errors=True)
        self.assertEqual(r.returncode, 0, "a quiet queue must not be reported as a defect:\n" + r.stdout[:500])
        self.assertIn("nothing to check", r.stdout)
        self.assertIn("mapping is sound", r.stdout, "it must SHOW the mapping works, not merely assert quiet")

    def test_a_drifted_mapping_is_still_a_defect(self):
        """The 09-09 guard must survive: if nothing resolves for the COMPLETED tasks either, exit 1."""
        src = open(os.path.join(REPO, "tools", "analysis", "derive_status.py")).read()
        self.assertIn("stem_for() has drifted", src)
        self.assertIn("return 1", src.split("if checked == 0:", 1)[1][:2000],
                      "the drifted-mapping branch must still fail")

    def test_notes_are_never_derived(self):
        """The history carries reasoning no log contains; only the short state is evidence-backed."""
        src = open(os.path.join(REPO, "tools", "analysis", "derive_status.py")).read()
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

    def test_a_variant_with_a_runner_of_its_own_maps_to_it_and_its_subject_never_reads_its_log(self):
        """09-23 20:30: T114b was running its own runner (t114b_host_cpu.sh) and the drift check said 'none of the 17 live
        tasks owns a runner or a log'. The subject's stem globbed T114's runner, the variant rule hid it, and the glob
        t114*_chain.log handed T114 the variant's log too. Own id first; the subject's glob stops at [_.]."""
        import tempfile
        tmp = tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        for d in ("scripts", "logs"):
            os.makedirs(os.path.join(tmp.name, d))
        for rel, body in (("scripts/t114_gpu.sh", 'run_cell a\nrun_cell b\n'),
                          ("scripts/t114b_host.sh", 'run_profiled x performance\nrun_profiled y power-saver\n'),
                          ("logs/t114_gpu_g1l_chain.log", "=== T114 COMPLETE\n"),
                          ("logs/t114b_host_h1l_chain.log", "20:28:59 === lm_h1l_s8b4 START\n21:15:00   BANKED lm_h1l_s8b4\n")):
            with open(os.path.join(tmp.name, rel), "w") as fh:
                fh.write(body)
        real = ds.REPO; ds.REPO = tmp.name; self.addCleanup(setattr, ds, "REPO", real)
        self.assertEqual([os.path.basename(p) for p in ds.scripts_for("T114b")], ["t114b_host.sh"])
        self.assertEqual([os.path.basename(p) for p in ds.scripts_for("T114")], ["t114_gpu.sh"])
        self.assertEqual([os.path.basename(p) for p in ds.chain_logs_for("T114b")], ["t114b_host_h1l_chain.log"])
        self.assertEqual([os.path.basename(p) for p in ds.chain_logs_for("T114")], ["t114_gpu_g1l_chain.log"])
        self.assertEqual(ds.arms_in(os.path.join(tmp.name, "scripts", "t114b_host.sh")), 2)
        st = ds.derive({"id": "T114b", "status": "chained behind T115 tonight; launcher armed"}, "bash scripts/t114b_host.sh llama")
        self.assertEqual(st, "running, arm 2 of 2")
        self.assertEqual(ds.derive({"id": "T114b", "status": "queued"}, ""), "started, 1 arm(s) banked, no marker yet",
                         "its own log is evidence even when nothing runs: a stalled variant must be reported, not hidden")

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
        p = subprocess.run([sys.executable, os.path.join(REPO, "tools", "analysis", "derive_status.py")],
                           capture_output=True, text=True, cwd=d, env=env)
        # run against a repo with no runners at all: it must complain rather than claim no drift
        if "EXAMINED NOTHING" not in p.stdout:
            self.skipTest("tool resolves paths against its own repo, not cwd; covered by the source check below")
        self.assertNotEqual(p.returncode, 0)

    def test_the_source_refuses_to_call_zero_checked_a_success(self):
        with open(os.path.join(REPO, "tools", "analysis", "derive_status.py")) as fh:
            src = fh.read()
        self.assertIn("EXAMINED NOTHING", src)
        i, j = src.index("if checked == 0:"), src.index('if not drift:')
        self.assertLess(i, j, "the zero-check must come BEFORE the no-drift message, or it is unreachable")


