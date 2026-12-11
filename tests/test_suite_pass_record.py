"""The launch gate does not run the full suite twice on the same code (2026-12-11, the user's decision).

The pre-commit hook runs the full suite for a serving-path commit and tools/guards/chain_gate.sh ran it again before the launch that
followed: an hour of idle GPU on code that had just passed. tools/guards/suite_pass_record.sh keeps a record of a pass under the git
TREE it ran on, in the common git dir; the gate reuses a young record for HEAD's tree and otherwise runs the suite as before.

Everything here drives the REAL gate, the REAL hook and the REAL helper in a sandbox repository with a fake interpreter that counts
its runs, so "the suite did not run" is a count and not a log line. The contract:
  * reuse on the identical tree, from the gate's own pass and from the hook's (also from a worktree, fast-forwarded into main);
  * no reuse on a different tree, a dirty tree, an old record, after a red or timed-out suite, or with the reuse switched off;
  * the one widening -- banked arm files ADDED under results/prefetch_ceiling/ and docs/notes/*.md -- allowed, logged in its own
    words, and denied for anything else and in strict mode;
  * a record is written only after a pass, never for a dirty tree, and never inside a work tree;
  * RLKV_GATE_SKIP_SUITE and RLKV_IN_GATE_SUITE keep their meaning: no run, no reuse, no record.
"""
import os
import re
import shutil
import subprocess
import tempfile
import time
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GATE = os.path.join(REPO, "tools", "guards", "chain_gate.sh")
HELPER = os.path.join(REPO, "tools", "guards", "suite_pass_record.sh")
HOOK = os.path.join(REPO, "tools", "hooks", "pre-commit")

FAKE_SUITE = """#!/bin/bash
# stands in for .venv/bin/python3 -m unittest ...: counts its runs and does what the control file says
echo run >> "{ctl}/suite_runs"
case "$(cat "{ctl}/suite_mode" 2>/dev/null)" in
  red)  echo "FAIL: test_x (tests.test_y.Z)"; echo "Ran 3 tests in 0.1s"; echo; echo "FAILED (failures=1)"; exit 1 ;;
  slow) sleep 10 ;;
  edit) echo "# changed under the suite" >> code.py; echo "Ran 3 tests in 0.1s"; echo; echo "OK" ;;
  *)    echo "Ran 3 tests in 0.1s"; echo; echo "OK (skipped=1)" ;;
esac
"""


def write(path, text, mode=None):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as fh:
        fh.write(text)
    if mode:
        os.chmod(path, mode)


class Sandbox(unittest.TestCase):
    """A repository of its own with the real gate, hook and helper; the host check, df/du and the interpreter are stand-ins."""

    def setUp(self):
        self.top = tempfile.mkdtemp(prefix="suite_pass_")
        self.addCleanup(shutil.rmtree, self.top, True)
        self.d = os.path.join(self.top, "repo")
        self.ctl = os.path.join(self.top, "ctl")
        self.bin = os.path.join(self.top, "bin")
        os.makedirs(self.ctl)
        # every RLKV_* and GIT_* is dropped: this suite may itself run inside the gate (RLKV_IN_GATE_SUITE=1) or inside the hook (GIT_DIR)
        self.env = {k: v for k, v in os.environ.items() if not k.startswith(("GIT_", "RLKV_"))}
        self.env.update(PATH=self.bin + os.pathsep + self.env["PATH"], RLKV_GATE_SKIP_DRIVE="1", RLKV_GATE_SKIP_GPU="1",
                        GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t", GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t",
                        GIT_CONFIG_GLOBAL="/dev/null", GIT_CONFIG_SYSTEM="/dev/null")
        write(os.path.join(self.bin, "df"), "#!/bin/bash\necho Avail\necho 900G\n", 0o755)
        write(os.path.join(self.bin, "du"), "#!/bin/bash\nprintf '0G\\t%s\\n' \"${!#}\"\n", 0o755)
        self.git("init", "-q", "-b", "main", self.d, cwd=self.top)
        for rel, src in (("tools/guards/chain_gate.sh", GATE), ("tools/guards/suite_pass_record.sh", HELPER), ("tools/hooks/pre-commit", HOOK)):
            os.makedirs(os.path.dirname(os.path.join(self.d, rel)), exist_ok=True)
            shutil.copy(src, os.path.join(self.d, rel))
        for stub in ("tools/run/post_reboot_check.sh", "tools/hooks/running_script_guard.sh", "tools/hooks/mid_run_commit_guard.sh", "tools/hooks/large_file_guard.sh"):
            write(os.path.join(self.d, stub), "#!/bin/bash\nexit 0\n", 0o755)
        write(os.path.join(self.d, "runner.sh"), "#!/bin/bash\n# NO SSD WRITER: a stand-in\n")
        write(os.path.join(self.d, "code.py"), "x = 1\n")
        write(os.path.join(self.d, "results", "prefetch_ceiling", "lm_old_s8b4.json"), "{}\n")
        write(os.path.join(self.d, "docs", "notes", "registration.md"), "Status: DRAFT\n")
        write(os.path.join(self.d, ".gitignore"), ".venv/\nlogs/\n")
        self.seed(self.d)
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "start")
        shutil.copy(HOOK, os.path.join(self.d, ".git", "hooks", "pre-commit"))
        os.chmod(os.path.join(self.d, ".git", "hooks", "pre-commit"), 0o755)
        self.mode("green")

    # ------------------------------------------------------------------------------------------------ helpers
    def seed(self, tree):
        """What git does not track and every work tree needs: the interpreter and logs/."""
        write(os.path.join(tree, ".venv", "bin", "python3"), FAKE_SUITE.format(ctl=self.ctl), 0o755)
        os.makedirs(os.path.join(tree, "logs"), exist_ok=True)

    def git(self, *args, cwd=None, check=True, env=None):
        r = subprocess.run(["git", *args], cwd=cwd or self.d, env=env or self.env, capture_output=True, text=True, timeout=120)
        if check and r.returncode != 0:
            self.fail(f"git {' '.join(args)}: {r.stdout}{r.stderr}")
        return r

    def mode(self, m):
        write(os.path.join(self.ctl, "suite_mode"), m)

    def runs(self):
        p = os.path.join(self.ctl, "suite_runs")
        return len(open(p).read().split()) if os.path.exists(p) else 0

    def gate(self, cwd=None, **extra):
        """Run the real gate; returns (rc, what it logged in THIS run, how many times the suite ran in this run)."""
        cwd = cwd or self.d
        log = os.path.join(cwd, "logs", "chain_gate.log")
        before_log = os.path.getsize(log) if os.path.exists(log) else 0
        before_runs = self.runs()
        r = subprocess.run(["bash", "tools/guards/chain_gate.sh", "runner.sh"], cwd=cwd, env=dict(self.env, **extra), capture_output=True, text=True, timeout=120)
        said = open(log).read()[before_log:] if os.path.exists(log) else ""
        return r.returncode, said + r.stderr, self.runs() - before_runs

    def tree(self, cwd=None):
        return self.git("rev-parse", "HEAD^{tree}", cwd=cwd).stdout.strip()

    def records_dir(self):
        return os.path.join(self.d, ".git", "rlkv_suite_pass")

    def records(self):
        return sorted(os.listdir(self.records_dir())) if os.path.isdir(self.records_dir()) else []

    def commit(self, files, message="a commit", cwd=None, **extra):
        """Write files ({path: text, or None to delete}), stage them and commit through the installed hook (no pathspecs)."""
        cwd = cwd or self.d
        for rel, text in files.items():
            if text is None:
                self.git("rm", "-q", rel, cwd=cwd)
            else:
                write(os.path.join(cwd, rel), text)
                self.git("add", rel, cwd=cwd)
        return self.git("commit", "-q", "-m", message, cwd=cwd, check=False, env=dict(self.env, **extra))

    def passed_once(self):
        rc, said, n = self.gate()
        self.assertEqual((rc, n), (0, 1), said)
        self.assertEqual(self.records(), [self.tree()], said)
        return said


# ============================================================================================================ the gate
class TheGateReusesAPassOnTheIdenticalTree(Sandbox):
    def test_the_first_launch_runs_the_suite_and_records_its_pass_outside_the_work_tree(self):
        said = self.passed_once()
        self.assertIn("no recorded pass to reuse", said); self.assertIn("running the full suite before launching runner.sh", said)
        self.assertIn(f"pass recorded for tree {self.tree()[:12]}", said); self.assertIn("GATE PASSED", said)
        rec = open(os.path.join(self.records_dir(), self.tree())).read()
        for line in (f"tree={self.tree()}", "where=gate", f"toplevel={os.path.realpath(self.d)}", "ran=Ran 3 tests in 0.1s", "last=OK (skipped=1)"):
            self.assertIn(line + "\n", rec)
        self.assertLessEqual(abs(int(re.search(r"^time=(\d+)$", rec, re.M).group(1)) - time.time()), 60)
        self.assertEqual(self.git("status", "--porcelain", "-uall").stdout, "")                  # recording dirtied nothing
        common = self.git("rev-parse", "--git-common-dir").stdout.strip()
        self.assertEqual(os.path.realpath(os.path.join(self.d, common, "rlkv_suite_pass")), os.path.realpath(self.records_dir()))
        self.assertEqual(self.git("ls-files", "--others", "--exclude-standard").stdout, "")

    def test_the_second_launch_on_the_same_tree_does_not_run_it_and_says_what_it_reuses(self):
        self.passed_once()
        rc, said, n = self.gate()
        self.assertEqual((rc, n), (0, 0), said)
        line = next(ln for ln in said.splitlines() if "suite NOT run again before launching runner.sh" in ln)
        for part in ("the full suite already passed on exactly this code", f"tree {self.tree()[:12]} passed ", " in the gate (", os.path.realpath(self.d), "Ran 3 tests in 0.1s", "OK (skipped=1)"):
            self.assertIn(part, line)
        self.assertNotIn("data/notes-only", line)
        self.assertNotIn("running the full suite", said); self.assertIn("GATE PASSED", said)
        self.assertEqual(self.records(), [self.tree()])

    def test_a_commit_of_the_same_tree_under_another_sha_reuses_it(self):
        """The key is the tree, not the commit: an amended message or a fast-forward carries the same code."""
        self.passed_once()
        self.git("commit", "-q", "--allow-empty", "-m", "the same tree again")
        self.assertEqual(self.gate()[2], 0)


class TheGateRunsTheSuiteInEveryOtherCase(Sandbox):
    def test_a_different_tree(self):
        self.passed_once()
        self.assertEqual(self.commit({"code.py": "x = 2\n"}).returncode, 0)
        rc, said, n = self.gate()
        self.assertEqual((rc, n), (0, 1), said); self.assertIn("no recorded pass to reuse", said)
        self.assertEqual(len(self.records()), 2)

    def test_a_dirty_tree_neither_reuses_nor_records(self):
        self.passed_once()
        for name, dirty in (("a modified tracked file", lambda: write(os.path.join(self.d, "code.py"), "x = 3\n")),
                            ("a staged change", lambda: self.git("add", "code.py")),
                            ("an untracked file outside results/", lambda: (self.git("reset", "-q", "--hard"), write(os.path.join(self.d, "stray.py"), "y = 1\n")))):
            dirty()
            rc, said, n = self.gate()
            self.assertEqual((rc, n), (0, 1), name + said)
            self.assertIn("no recorded pass to reuse: the tree is dirty", said, name); self.assertIn("pass NOT recorded", said, name)
            self.assertEqual(self.records(), [self.tree()], name)                                  # only the clean pass from before

    def test_a_tree_that_moves_under_the_suite_is_not_recorded(self):
        self.mode("edit")
        rc, said, n = self.gate()
        self.assertEqual((rc, n), (0, 1), said); self.assertIn("pass NOT recorded", said); self.assertEqual(self.records(), [])

    def test_an_old_record(self):
        self.passed_once()
        rec = os.path.join(self.records_dir(), self.tree())
        body = open(rec).read()
        for name, t in (("25 h old", time.time() - 25 * 3600), ("from the future", time.time() + 3600)):
            write(rec, re.sub(r"^time=\d+$", f"time={int(t)}", body, flags=re.M))
            rc, said, n = self.gate()
            self.assertEqual((rc, n), (0, 1), name + said)
        write(rec, re.sub(r"^time=\d+$", f"time={int(time.time() - 23 * 3600)}", body, flags=re.M))
        self.assertEqual(self.gate()[2], 0, "23 h is young enough")
        self.assertEqual(self.gate(RLKV_GATE_SUITE_REUSE_MAX_AGE_S="3600")[2], 1)

    def test_a_record_that_is_not_whole(self):
        self.passed_once()
        rec = os.path.join(self.records_dir(), self.tree())
        body = open(rec).read()
        for name, text in (("empty", ""), ("no time", re.sub(r"^time=.*\n", "", body, flags=re.M)), ("another tree's", body.replace(self.tree(), "0" * 40))):
            write(rec, text)
            self.assertEqual(self.gate()[2], 1, name)

    def test_a_red_suite_refuses_and_records_nothing(self):
        self.mode("red")
        rc, said, n = self.gate()
        self.assertEqual((rc, n), (1, 1), said); self.assertIn("the test suite is RED", said); self.assertNotIn("GATE PASSED", said)
        self.assertEqual(self.records(), [])
        self.assertTrue(open(os.path.join(self.d, "logs", "ARM_ALERT")).read().startswith("CHAIN_SUITE_RED"))
        rc, said, n = self.gate()                                                                # and the next launch runs it again
        self.assertEqual((rc, n), (1, 1), said)

    def test_a_timed_out_suite_refuses_and_records_nothing(self):
        self.mode("slow")
        rc, said, n = self.gate(RLKV_GATE_SUITE_TIMEOUT="1")
        self.assertEqual((rc, n), (1, 1), said); self.assertIn("TIMED OUT after 1s", said); self.assertEqual(self.records(), [])

    def test_the_reuse_can_be_switched_off(self):
        self.passed_once()
        rc, said, n = self.gate(RLKV_GATE_SUITE_REUSE="0")
        self.assertEqual((rc, n), (0, 1), said); self.assertIn("reuse is off", said)

    def test_without_the_helper_the_gate_is_the_gate_it_was(self):
        self.passed_once()
        os.chmod(os.path.join(self.d, "tools", "guards", "suite_pass_record.sh"), 0o644)         # a mode change is a dirty tree too
        rc, said, n = self.gate()
        self.assertEqual((rc, n), (0, 1), said); self.assertNotIn("NOT run again", said)
        self.git("rm", "-q", "-f", "tools/guards/suite_pass_record.sh"); self.git("commit", "-q", "-m", "no helper")
        rc, said, n = self.gate()
        self.assertEqual((rc, n), (0, 1), said); self.assertIn("suite green: Ran 3 tests", said); self.assertIn("GATE PASSED", said)

    def test_the_skip_switches_keep_their_meaning(self):
        """RLKV_GATE_SKIP_SUITE (a hand dry run) and RLKV_IN_GATE_SUITE (the recursion guard): no run, no reuse line, no record."""
        for var in ("RLKV_GATE_SKIP_SUITE", "RLKV_IN_GATE_SUITE"):
            rc, said, n = self.gate(**{var: "1"})
            self.assertEqual((rc, n), (0, 0), var + said); self.assertIn("GATE PASSED", said)
            for never in ("NOT run again", "no recorded pass", "pass recorded", "running the full suite"):
                self.assertNotIn(never, said, var)
            self.assertEqual(self.records(), [], var)

    def test_the_other_checks_still_run_when_the_suite_is_reused(self):
        self.passed_once()
        write(os.path.join(self.d, "tools", "run", "post_reboot_check.sh"), "#!/bin/bash\necho 'Xid 79'\nexit 1\n", 0o755)
        self.git("update-index", "--assume-unchanged", "tools/run/post_reboot_check.sh")         # the stand-in changes, the tree stays clean
        rc, said, n = self.gate()
        self.assertEqual((rc, n), (1, 0), said); self.assertIn("REFUSE: host check failed", said); self.assertNotIn("GATE PASSED", said)


class TheDataAndNotesAllowance(Sandbox):
    """The one widening: the record's tree and HEAD's differ only by arm files ADDED where the keeper banks them and by docs/notes/*.md."""

    def bank(self, name="lm_new_s8b4"):
        return self.commit({f"results/prefetch_ceiling/{name}.json": "{}\n"}, f"arm file(s) banked: {name}")

    def test_banked_arm_files_and_an_edited_note_reuse_the_pass_and_the_line_says_so(self):
        self.passed_once(); passed = self.tree()
        self.bank("lm_a_s8b4"); self.bank("lm_b_s8b4")
        self.commit({"docs/notes/registration.md": "Status: BINDING\n", "docs/notes/a_result.md": "a result\n"}, "the registration is binding")
        rc, said, n = self.gate()
        self.assertEqual((rc, n), (0, 0), said)
        line = next(ln for ln in said.splitlines() if "suite NOT run again" in ln)
        self.assertIn("reused across 3 data/notes-only commits: ", line)
        for part in (f"tree {passed[:12]} passed ", " in the gate (", "results/prefetch_ceiling/lm_a_s8b4.json", "results/prefetch_ceiling/lm_b_s8b4.json", "docs/notes/registration.md",
                     "docs/notes/a_result.md", "(4 path(s)", f"HEAD's tree {self.tree()[:12]}", "RLKV_GATE_SUITE_REUSE_STRICT=1"):
            self.assertIn(part, line)
        self.assertNotIn("exactly this code", line)                                              # never worded as the identical case
        self.assertEqual(self.records(), [passed], "a widened reuse writes no record of its own: the 24 h count from the real pass")

    def test_strict_mode_is_the_identical_tree_only(self):
        self.passed_once(); self.bank()
        rc, said, n = self.gate(RLKV_GATE_SUITE_REUSE_STRICT="1")
        self.assertEqual((rc, n), (0, 1), said); self.assertIn("no recorded pass to reuse: strict", said)
        self.assertEqual(self.gate(RLKV_GATE_SUITE_REUSE_STRICT="1")[2], 0, "its own pass is then reused, as the identical tree")

    def test_anything_else_in_the_difference_denies_it(self):
        cases = {
            "code beside an arm file": {"results/prefetch_ceiling/lm_n_s8b4.json": "{}\n", "code.py": "x = 5\n"},
            "a banked arm file MODIFIED": {"results/prefetch_ceiling/lm_old_s8b4.json": '{"edited": 1}\n'},
            "a banked arm file DELETED": {"results/prefetch_ceiling/lm_old_s8b4.json": None},
            "a note DELETED": {"docs/notes/registration.md": None},
            "a result elsewhere under results/": {"results/other/lm_n_s8b4.json": "{}\n"},
            "a file that is not json where the arms are banked": {"results/prefetch_ceiling/notes.txt": "x\n"},
            "a document that is not a note": {"docs/NAMES.md": "names\n"},
            "a folder under docs/notes": {"docs/notes/deep/n.md": "x\n"},
            "a test": {"tests/test_new.py": "pass\n"},
            "the runner": {"runner.sh": "#!/bin/bash\n# NO SSD WRITER: changed\n"},
        }
        self.passed_once(); start = self.git("rev-parse", "HEAD").stdout.strip()
        for name, files in cases.items():
            self.git("reset", "-q", "--hard", start)
            self.assertEqual(self.commit(files, name).returncode, 0, name)
            rc, said, n = self.gate(RLKV_GATE_SUITE_REUSE_MAX_AGE_S="86400")
            self.assertEqual((rc, n), (0, 1), name + said)
            self.assertIn("nor one that differs from it only in banked arm files and notes", said, name)
            os.remove(os.path.join(self.records_dir(), self.tree()))                             # each case against the first pass alone

    def test_an_old_record_is_not_widened_either(self):
        self.passed_once(); rec = os.path.join(self.records_dir(), self.tree())
        write(rec, re.sub(r"^time=\d+$", f"time={int(time.time() - 25 * 3600)}", open(rec).read(), flags=re.M))
        self.bank()
        self.assertEqual(self.gate()[2], 1)

    def test_result_files_not_committed_yet_count_as_data_and_strict_mode_refuses_them(self):
        self.passed_once()
        write(os.path.join(self.d, "results", "prefetch_ceiling", "lm_loose_s8b4.json"), "{}\n")
        rc, said, n = self.gate(RLKV_GATE_SUITE_REUSE_STRICT="1")
        self.assertEqual((rc, n), (0, 1), said); self.assertIn("strict: 1 untracked file(s) under results/", said)
        rc, said, n = self.gate()
        self.assertEqual((rc, n), (0, 0), said); self.assertIn("1 result file(s) not committed yet", said)


# ============================================================================================================ the hook
class TheHookRecordsAFullSuitePass(Sandbox):
    def test_a_full_suite_commit_records_the_tree_it_commits_and_the_gate_reuses_it(self):
        r = self.commit({"code.py": "x = 2\n"}, RLKV_FULL_SUITE="1")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr); self.assertEqual(self.runs(), 1)
        self.assertIn(f"full-suite pass recorded for tree {self.tree()[:12]}", r.stdout + r.stderr)
        self.assertEqual(self.records(), [self.tree()])
        self.assertIn("where=hook\n", open(os.path.join(self.records_dir(), self.tree())).read())
        rc, said, n = self.gate()
        self.assertEqual((rc, n), (0, 0), said); self.assertIn(" in the hook (", said)

    def test_a_red_suite_refuses_the_commit_and_records_nothing(self):
        self.mode("red"); head = self.git("rev-parse", "HEAD").stdout
        r = self.commit({"code.py": "x = 2\n"}, RLKV_FULL_SUITE="1")
        self.assertNotEqual(r.returncode, 0); self.assertIn("tests red", r.stdout + r.stderr)
        self.assertEqual(self.git("rev-parse", "HEAD").stdout, head); self.assertEqual(self.records(), [])

    def test_a_commit_that_does_not_run_the_full_suite_records_nothing(self):
        r = self.commit({"code.py": "x = 2\n"})
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr); self.assertEqual(self.records(), [])
        self.assertEqual(self.gate()[2], 1)

    def test_a_working_tree_that_is_not_what_is_committed_records_nothing(self):
        """The suite runs on the working tree; a record for the committed tree would then vouch for files the suite never saw."""
        for name, extra in (("an unstaged edit of a tracked file", lambda: write(os.path.join(self.d, "runner.sh"), "#!/bin/bash\n# NO SSD WRITER: edited\n")),
                            ("an untracked module", lambda: (self.git("checkout", "-q", "runner.sh"), write(os.path.join(self.d, "helper_module.py"), "z = 1\n")))):
            extra()
            r = self.commit({"code.py": f"# {name}\n"}, name, RLKV_FULL_SUITE="1")
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertIn("full-suite pass NOT recorded", r.stdout + r.stderr, name); self.assertEqual(self.records(), [], name)

    def test_a_commit_made_in_a_worktree_and_fast_forwarded_into_main_is_found_from_main(self):
        wt = os.path.join(self.d, ".claude", "worktrees", "side")
        write(os.path.join(self.d, ".git", "info", "exclude"), ".claude/\n")
        self.git("worktree", "add", "-q", "-b", "side", wt)
        self.seed(wt)
        r = self.commit({"code.py": "x = 7\n"}, "a serving-path change", cwd=wt, RLKV_FULL_SUITE="1")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(self.records(), [self.tree(cwd=wt)], "the record is in the common git dir, not in the worktree's")
        self.assertFalse(os.path.exists(os.path.join(wt, "rlkv_suite_pass")))
        self.assertEqual(self.git("status", "--porcelain", "-uall", cwd=wt).stdout, "")
        self.git("merge", "-q", "--ff-only", "side")
        rc, said, n = self.gate()
        self.assertEqual((rc, n), (0, 0), said)
        self.assertIn(" in the hook (" + os.path.realpath(wt), said)                             # the line says it ran elsewhere

    def test_a_worktree_commit_merged_into_a_main_that_banked_arms_meanwhile_is_the_widened_case(self):
        wt = os.path.join(self.d, ".claude", "worktrees", "side")
        write(os.path.join(self.d, ".git", "info", "exclude"), ".claude/\n")
        self.git("worktree", "add", "-q", "-b", "side", wt)
        self.seed(wt)
        self.assertEqual(self.commit({"code.py": "x = 7\n"}, "a serving-path change", cwd=wt, RLKV_FULL_SUITE="1").returncode, 0)
        self.assertEqual(self.commit({"results/prefetch_ceiling/lm_m_s8b4.json": "{}\n"}, "arm file(s) banked: lm_m_s8b4").returncode, 0)
        self.git("merge", "-q", "--no-ff", "-m", "Merge the side branch", "side")
        rc, said, n = self.gate()
        self.assertEqual((rc, n), (0, 0), said)
        self.assertIn("data/notes-only commits: results/prefetch_ceiling/lm_m_s8b4.json", said)
        rc, said, n = self.gate(RLKV_GATE_SUITE_REUSE_STRICT="1")
        self.assertEqual((rc, n), (0, 1), said)


# ============================================================================================================ the text
class TheOrderInTheTwoScripts(unittest.TestCase):
    G = open(GATE).read()
    H = open(HOOK).read()

    def test_the_gate_asks_for_a_record_before_the_suite_and_writes_one_only_after_green(self):
        find, suite, green, rec = (self.G.index('"$PASS_REC" find'), self.G.index("-m unittest discover -s tests"), self.G.index('say "suite green:'), self.G.index('"$PASS_REC" write'))
        self.assertLess(find, suite); self.assertLess(suite, green); self.assertLess(green, rec); self.assertLess(rec, self.G.index("GATE PASSED"))
        between = self.G[suite:rec]
        self.assertEqual(between.count("exit 1"), 2, "the timed-out and the red suite both leave before the record")
        self.assertEqual(self.G.count('"$PASS_REC" write'), 1)
        self.assertIn('[ "${RLKV_GATE_SKIP_SUITE:-0}" != 1 ] && [ "${RLKV_IN_GATE_SUITE:-0}" != 1 ]', self.G[:find])

    def test_the_hook_writes_its_record_after_the_suite_and_after_its_index_guard(self):
        suite, guard, rec = self.H.index("-m unittest $SEL"), self.H.index('"$staged_before" != "$staged_after"'), self.H.index('"$PASS_REC" write')
        self.assertLess(suite, guard); self.assertLess(guard, rec)
        self.assertEqual(self.H.count('"$PASS_REC" write'), 1)
        self.assertIn('[ "$NEEDFULL" = 1 ] &&', self.H[guard:rec])                                # only the full suite is ever recorded
        self.assertLess(self.H.index("index-key"), suite)                                        # the key is taken before the suite runs

    def test_the_helper_is_executable_tracked_and_its_records_are_in_the_common_git_dir(self):
        self.assertTrue(os.access(HELPER, os.X_OK))
        self.assertEqual(subprocess.run(["bash", "-n", HELPER]).returncode, 0)
        env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        where = subprocess.run(["bash", HELPER, "dir"], cwd=REPO, env=env, capture_output=True, text=True, timeout=60).stdout.strip()
        common = subprocess.run(["git", "rev-parse", "--git-common-dir"], cwd=REPO, env=env, capture_output=True, text=True, timeout=60).stdout.strip()
        self.assertEqual(os.path.realpath(where), os.path.realpath(os.path.join(REPO, common, "rlkv_suite_pass")))
        top = subprocess.run(["git", "rev-parse", "--show-toplevel"], cwd=REPO, env=env, capture_output=True, text=True, timeout=60).stdout.strip()
        inside = os.path.relpath(os.path.realpath(where), os.path.realpath(top))
        self.assertTrue(inside.startswith((".git" + os.sep, "..")), f"{where} is inside the work tree")

    def test_no_launcher_or_runner_switches_the_suite_or_the_strictness_for_itself(self):
        """The switches are for a person at a prompt; a launcher that set one would decide its own gate."""
        offenders = []
        for base in ("experiments", "scripts"):
            for root, _, names in os.walk(os.path.join(REPO, base)):
                for n in names:
                    if n.endswith(".sh"):
                        with open(os.path.join(root, n), errors="ignore") as fh:
                            body = fh.read()
                        if re.search(r"RLKV_GATE_SUITE_REUSE\w*=|RLKV_GATE_SUITE_REUSE_MAX_AGE_S", body):
                            offenders.append(os.path.relpath(os.path.join(root, n), REPO))
        self.assertEqual(offenders, [])


if __name__ == "__main__":
    unittest.main()
