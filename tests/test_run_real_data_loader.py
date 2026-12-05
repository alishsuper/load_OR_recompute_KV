"""T278 (2026-12-05): a real data loader as the CPU co-tenant -- experiments/real_data_loader/run_real_data_loader.sh, its launcher,
tools/cotenants/data_loader_cotenant.py, the schedule-aware effect check (tools/analysis/analyze_changing_load_pilot.py) and the reader
tools/analysis/analyze_real_data_loader.py; registration docs/notes/real_data_loader_2026-12-05.md.

Pinned: the runner is its donor (run_changing_load_three_models.sh) line for line except the named changes; the schedule has no
SSD phase and the writer command is `false`; the data loader is the CPU job and both effect checks pass the schedule; four arms s e a n;
T278's names; the launcher holds on T278_GO, waits for any other experiment launcher, refuses on ARM_ALERT / DRIVE_HOLD; the effect
check derives its expected starts from a schedule (slide 56's unchanged); the data loader prints the lines the readers parse."""
import io
import os
import re
import subprocess
import sys
import tempfile
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
import _paths  # noqa: E402,F401 -- every tools/* subfolder on sys.path
import analyze_changing_load_pilot as P  # noqa: E402
import analyze_busy_cpu as B  # noqa: E402
import analyze_real_data_loader as RD  # noqa: E402
import data_loader_cotenant as DL  # noqa: E402

D = os.path.join(REPO, "experiments", "real_data_loader")
RUN = open(os.path.join(D, "run_real_data_loader.sh")).read()
LAUNCH = open(os.path.join(D, "launch_real_data_loader.sh")).read()
RUNNER_PATH = os.path.join(D, "run_real_data_loader.sh")
DONOR = open(os.path.join(REPO, "experiments", "ttft_under_changing_load", "run_changing_load_three_models.sh")).read()
NOTE = os.path.join(REPO, "docs", "notes", "real_data_loader_2026-12-05.md")


def code(text):
    return [l for l in text.splitlines() if l.strip() and not l.lstrip().startswith("#")]


class TheRunnerIsItsDonorButForTheNamedChanges(unittest.TestCase):
    def test_it_parses(self):
        for f in ("run_real_data_loader.sh", "launch_real_data_loader.sh"):
            self.assertEqual(subprocess.run(["bash", "-n", os.path.join(D, f)]).returncode, 0, f)

    def test_every_other_donor_line_is_kept(self):
        mine = set(code(RUN))
        missing = [l for l in code(DONOR) if l not in mine]
        changed = ("case \"$PHASE\" in llama31|qwen3|mistral)", "LOG=logs/t262_dynamic_", "mkdir \"$LOCK\"", "COTENANT_PH=200;", "COTENANT_SCHEDULE=",
                   "[ \"$COTENANT_PH\" = 200 ]", "CPU_SELF=", "echo \"$CPU_SELF\"", "|| { say \"ABORT: the treatment preflight FAILED -- the CPU job",
                   "say \"  T256: the CPU job's selftest", "say \"T262 one run whose load changes", "say \"OTHER USER'S WORK",
                   "touch logs/T262_HOLD", "bash tools/cotenants/cotenant_schedule.sh", "--effect-live \"$ARM\"", "--effect \"$ARM\"",
                   "for K in N A H E X Q S; do", "say \"T260/T261/T267 preflight PASSED", "LIST=", "[ -f logs/T262_HOLD ]",
                   "tools/analysis/analyze_changing_load.py --session", "echo \"=== T262 COMPLETE")
        unexplained = [l for l in missing if not any(c in l for c in changed)]
        self.assertEqual(unexplained, [], "lines of the donor changed without being named here")

    def test_no_ssd_phase_and_the_writer_cannot_start(self):
        self.assertIn('COTENANT_SCHEDULE="q,c,q,c,q,c,q,c,q,c"', RUN)
        self.assertIn("COTENANT_FOOT_GB=0", RUN)
        self.assertIn('RLKV_COTENANT_CPUJOB="$CPUJOB_CMD --workers $CPU_WORKERS" RLKV_COTENANT_WRITER=false', RUN)
        self.assertIn('CPUJOB_CMD=".venv/bin/python3 tools/cotenants/data_loader_cotenant.py"', RUN)
        self.assertIn('! echo "$COTENANT_SCHEDULE" | grep -q "[sb]"', RUN)

    def test_both_effect_checks_carry_the_schedule(self):
        self.assertEqual(RUN.count('--schedule "$COTENANT_SCHEDULE"'), 2)

    def test_four_arms_s_e_a_n(self):
        lst = [l for l in code(RUN) if l.startswith("LIST=")][0]
        self.assertEqual(re.findall(r"\$\{P\}([a-z])_s16b4\|4\|stoch_a_w16\|\$\{WL\}\|2000\|([A-Z])", lst), [("s", "S"), ("e", "E"), ("a", "A"), ("n", "N")])
        self.assertIn("for K in N A E S; do", RUN)

    def test_t278_names(self):
        self.assertIn("LOG=logs/t278_real_loader_${SUFFIX}${PHASE}_chain.log", RUN)
        self.assertIn("[ -f logs/T278_HOLD ]", RUN)
        self.assertNotIn("[ -f logs/T262_HOLD ]", RUN)
        self.assertIn("tools/analysis/analyze_real_data_loader.py --session", RUN)
        self.assertIn("=== T278 COMPLETE", RUN)
        self.assertIn('[ -f logs/DRIVE_HOLD ] && { say "logs/DRIVE_HOLD is set', RUN)


class TheLauncher(unittest.TestCase):
    def test_held_on_the_users_word_and_after_any_other_launcher(self):
        self.assertIn("[ -f logs/T278_GO ] || touch logs/T278_HOLD", LAUNCH)
        self.assertIn("RUNNER=experiments/real_data_loader/run_real_data_loader.sh", LAUNCH)
        self.assertIn("launch_cpu_tier_rate_liv[e]", LAUNCH)
        self.assertIn("launch_mooncake_traces_fi[x]", LAUNCH)
        self.assertIn("llama31 dl1 forward|llama31 dl2 reverse", LAUNCH)

    def test_it_refuses_on_an_alert_or_a_drive_hold(self):
        self.assertIn('[ -f logs/ARM_ALERT ]  && stop', LAUNCH)
        self.assertIn('[ -f logs/DRIVE_HOLD ] && stop', LAUNCH)
        self.assertIn('if [ -f logs/DRIVE_HOLD ]; then say "DRIVE_HOLD appeared before $SFX', LAUNCH)
        self.assertIn('! grep -qE \'^COTENANT_SCHEDULE="[^"]*[sb][^"]*"\' "$RUNNER"', LAUNCH)

    def test_the_schedule_check_reads_the_value_not_the_comment(self):
        """12-05 19:13: the first check grepped the whole line; its comment ("busy", "phases") refused the clean schedule. Run the
        launcher's own check against the real runner (must pass) and against a schedule with an SSD phase (must refuse)."""
        import re, subprocess, tempfile
        line = next(l for l in LAUNCH.splitlines() if "COTENANT_SCHEDULE=" in l and l.lstrip().startswith("!"))
        check = line.split("||")[0].strip()
        def refused(runner_text):
            with tempfile.NamedTemporaryFile("w", suffix=".sh", delete=False) as fh:
                fh.write(runner_text); path = fh.name
            ok = subprocess.run(["bash", "-c", check.replace('"$RUNNER"', '"%s"' % path)]).returncode == 0
            os.unlink(path)
            return not ok
        self.assertFalse(refused(open(RUNNER_PATH).read()), "the real runner's clean schedule is refused")
        self.assertTrue(refused('COTENANT_SCHEDULE="q,s,c,b"   # quiet\n'), "a schedule with SSD phases passes the check")
        self.assertFalse(refused('COTENANT_SCHEDULE="q,c,q,c"   # no SSD-busy phase\n'))

    def test_no_step21_leftovers(self):
        for s in ("T276_GO", "T276_HOLD", "CPU LIVE ACTIVE", "H2D TIMER ACTIVE", "analyze_cpu_tier_rate_live"):
            self.assertNotIn(s, LAUNCH, s)

    def test_the_registration_exists_and_names_the_bars(self):
        t = open(NOTE).read()
        for s in ("q c q c q c q c q c", "LEADS", "FOLLOWS", "BEHIND", "fails if", "lm_dl1", "lm_dl2", "The SSD-busy phases are left out of this run"):
            self.assertIn(s, t, s)


class TheEffectCheckTakesASchedule(unittest.TestCase):
    def test_slide_56_unchanged(self):
        self.assertEqual(P.starts(), ([1, 3, 6, 8], [2, 5, 8]))
        self.assertEqual(P.starts(P.SCHEDULE), ([1, 3, 6, 8], [2, 5, 8]))

    def test_the_data_loader_schedule(self):
        self.assertEqual(P.starts(tuple("qcqcqcqcqc")), ([], [1, 3, 5, 7, 9]))

    def test_a_log_that_follows_it_passes(self):
        cot = "".join(f"CPU ON at feed {200 * k} phase {k} (job pid 1, 44 workers)\nCPUJOB START t={1000 * k} workers=44 buf_mb=0 kind=data_loader\n"
                      f"CPUJOB END t={1000 * k + 600} workers=44 secs=600 gb=1 tokens=5\nCPU OFF at feed {200 * k + 200} phase {k + 1}\n"
                      for k in (1, 3, 5, 7, 9)) + "DRIVER END\n"
        csv = "t,util\n" + "".join(f"{1000 * k + s},95.0\n" for k in (1, 3, 5, 7, 9) for s in range(20, 590, 10))
        self.assertEqual(P.other_jobs(cot, csv, schedule=tuple("qcqcqcqcqc"))["bad"], [])
        self.assertTrue(P.other_jobs(cot, csv)["bad"])                     # read against slide 56's schedule, it fails

    def test_a_writer_start_fails_it(self):
        cot = "SSD ON at feed 200 phase 1 (writer pid 2, up to 10000 GB)\nDRIVER END\n"
        self.assertTrue(any("writer starts" in b for b in P.other_jobs(cot, "", schedule=tuple("qcqcqcqcqc"))["bad"]))

    def test_cond_of_follows_the_schedule(self):
        self.assertEqual(P.cond_of(250), "s")
        self.assertEqual(P.cond_of(250, tuple("qcqcqcqcqc")), "c")


class TheDataLoader(unittest.TestCase):
    def test_it_finds_a_tokenizer_by_model_id(self):
        with tempfile.TemporaryDirectory() as d:
            snap = os.path.join(d, "models--org--Model-1", "snapshots", "abc")
            os.makedirs(snap); open(os.path.join(snap, "tokenizer.json"), "w").write("{}")
            self.assertEqual(DL.find_tokenizer("org/Model-1", cache=d), os.path.join(snap, "tokenizer.json"))
            self.assertIsNone(DL.find_tokenizer("org/Other", cache=d))

    def test_its_lines_are_the_ones_the_readers_parse(self):
        tok = DL.find_tokenizer()
        if not tok or not os.path.exists(DL.CORPUS):
            self.skipTest("Llama-3.1's tokenizer or the corpus is not on this machine")
        buf = io.StringIO()
        DL.run(1, tok, DL.CORPUS, secs=2, out=buf)
        out = buf.getvalue()
        self.assertTrue(B._START.search(out), out)
        self.assertTrue(B._JOB.search(out), out)
        self.assertTrue(B._END.search(out), out)
        self.assertRegex(out, r"CPUJOB START t=\d+ workers=1 buf_mb=0 kind=data_loader")
        self.assertTrue(re.findall(r"CPUJOB START t=(\d+).*?CPUJOB END t=(\d+)", out, re.S))       # the effect check's spans
        self.assertRegex(out, r"CPUJOB t=\d+ workers=1 gb_s=[0-9.]+ tok_s=[1-9]")

    def test_it_refuses_without_a_corpus(self):
        self.assertEqual(DL.main(["--corpus", "/nonexistent/corpus.jsonl", "--tokenizer", __file__]), 2)


class TheReader(unittest.TestCase):
    def test_the_verdicts(self):
        self.assertEqual(RD.verdict((-1.0, 0.2)), "LEADS")
        self.assertEqual(RD.verdict((-0.3, 0.2)), "FOLLOWS")
        self.assertEqual(RD.verdict((0.5, 0.2)), "BEHIND")
        self.assertEqual(RD.verdict(None), "NOT READ")

    def test_no_session_is_running(self):
        with tempfile.TemporaryDirectory() as d:
            os.makedirs(os.path.join(d, "results", "prefetch_ceiling")); os.makedirs(os.path.join(d, "logs"))
            r = RD.reading(root=d)
            self.assertEqual(r["verdict"], {"whole": "RUNNING", "q": "RUNNING", "c": "RUNNING"})
            self.assertEqual(r["schedule"], "qcqcqcqcqc")


if __name__ == "__main__":
    unittest.main()
