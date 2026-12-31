"""T294 (2027-01-01): the sweep over how busy the SSD is -- experiments/ssd_level_sweep/run_ssd_level_sweep.sh, its launcher, the
reader tools/analysis/analyze_ssd_level_sweep.py and the registration.

Pinned: the runner is its donor (the client-count sweep's runner, T290) but for the named changes; the number of clients is fixed
at 16; the fourth word is the reading job's threads, exported to the other-job driver and refused if the environment says
otherwise; four arms a level in the order s e a n, each with the donor's environment; the launcher has no default sessions, holds
on T294_GO, wants the registration BINDING and passes the level; the schedule check refuses a reading job at another number of
threads; the reader's words (L1 to L4, the crossing) on made-up sessions in a temporary root. Nothing here reads a file a run
creates, and the made-up sessions live in a temporary root."""
import io
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from unittest import mock

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools", "analysis"))
import analyze_ssd_level_sweep as M  # noqa: E402


def read(*p):
    with open(os.path.join(REPO, *p)) as fh:
        return fh.read()


D = os.path.join(REPO, "experiments", "ssd_level_sweep")
RUNNER_PATH = os.path.join(D, "run_ssd_level_sweep.sh")
LAUNCH_PATH = os.path.join(D, "launch_ssd_level_sweep.sh")
RUN = read("experiments", "ssd_level_sweep", "run_ssd_level_sweep.sh")
LAUNCH = read("experiments", "ssd_level_sweep", "launch_ssd_level_sweep.sh")
DONOR = read("experiments", "client_count_sweep", "run_client_count_sweep.sh")
LDONOR = read("experiments", "client_count_sweep", "launch_client_count_sweep.sh")
NOTE = read("docs", "notes", "ssd_level_sweep_2027-01-01.md")
HEAD, BODY = RUN.split("\nPHASE=${1:?llama31}", 1)


def code(text):
    return [l for l in text.splitlines() if l.strip() and not l.lstrip().startswith("#")]


class TheRunnerIsItsDonorButForTheNamedChanges(unittest.TestCase):
    def test_both_parse(self):
        for f in ("run_ssd_level_sweep.sh", "launch_ssd_level_sweep.sh"):
            self.assertEqual(subprocess.run(["bash", "-n", os.path.join(D, f)]).returncode, 0, f)
            self.assertTrue(os.access(os.path.join(D, f), os.X_OK), f)

    def test_every_other_donor_line_is_kept(self):
        mine = set(code(RUN))
        missing = [l for l in code(DONOR) if l not in mine]
        changed = ("PHASE=${1:?llama31}; SUFFIX=", 'case "$LEVEL" in 4|8|16|32) ;;', 'case "$PHASE" in llama31) ;;', "LOG=logs/t290_client_sweep_",
                   'mkdir "$LOCK"', '[ "${RLKV_COTENANT_READ_THREADS:-128}" = 128 ]', "export RLKV_COTENANT_SSD_JOB=reads",
                   '[ "$OFF_C" = "RLKV_SCHED_OFFLINE_P_US=243', 'say "T290 the sweep over the number of clients',
                   'say "PREFLIGHT FAILED for $ARM', "say \"OTHER USER'S WORK", "touch logs/T290_HOLD", 'say "$1 ABORTING: could not free the GPUs',
                   "for K in N A E X S; do", 'say "  T290: arm $K -- cpu-live banner', 'say "T260/T261/T267/T290 preflight PASSED', "LIST=",
                   "[ -f logs/T290_HOLD ]", "for ARM in $ARMS; do SL=logs/serve_lmcache_${ARM}.log   # T290-6", 'say "  T290 $ARM: declared',
                   "tools/analysis/analyze_client_count_sweep.py", 'echo "=== T290 STOPPED', 'echo "=== T290 COMPLETE')
        unexplained = [l for l in missing if not any(c in l for c in changed)]
        self.assertEqual(unexplained, [], "lines of the donor changed without being named here")
        self.assertLessEqual(len(missing), 25, "the runner is a copy with named changes, not a rewrite")

    def test_the_header_names_each_change(self):
        for k in range(1, 5):
            self.assertIn(f"(T294-{k})", HEAD, f"the header does not name change T294-{k}")
            self.assertIn(f"T294-{k}", BODY, f"change T294-{k} is not marked where it is made")
        self.assertIn("# ---- T290's header:", HEAD)
        self.assertIn("HOLD file logs/T290_HOLD; the reader", HEAD, "the donor's header is quoted unchanged")

    def test_the_setting_is_the_donors(self):
        c = "\n".join(code(RUN))
        self.assertIn('llama31) OFF_C="RLKV_SCHED_OFFLINE_P_US=243 RLKV_SCHED_OFFLINE_RS_MBPS=2733"; DEVQ_RS=2733;;', c)
        self.assertIn('[ "$OFF_C" = "RLKV_SCHED_OFFLINE_P_US=243 RLKV_SCHED_OFFLINE_RS_MBPS=2733" ] && [ "$DEVQ_RS" = 2733 ] && [ "$DEVQ_LAT" = 5 ] || {', c)
        self.assertIn('COTENANT_SCHEDULE="q,s,c,b,q,c,s,q,b,q"', c)
        self.assertIn("= t500 ] || { say \"ABORT: /mnt/tier is not the T500", c)


class TheClientsAreFixedAndTheSsdLevelIsTheFourthWord(unittest.TestCase):
    def test_sixteen_clients(self):
        self.assertIn("\nLEVEL=16   # T294-1", RUN)
        self.assertNotIn("LEVEL=${4", RUN)
        self.assertIn('TAG="s${LEVEL}b4"; SW="stoch_a_w${LEVEL}"', RUN)
        self.assertIn('echo "peak=$LEVEL slots=$MNS sched=$SCHED" > "logs/.offered_load_${ARM}"', RUN)

    def test_the_fourth_word_is_the_reading_jobs_threads(self):
        self.assertIn("THREADS=${4:?the SSD level, the threads of the reading job: 4 8 16 32 48 64 80 96 112 128}", RUN)
        self.assertIn('case "$THREADS" in 4|8|16|32|48|64|80|96|112|128) ;; *) echo "the SSD level must be', RUN)
        self.assertEqual(M.ALLOWED, (4, 8, 16, 32, 48, 64, 80, 96, 112, 128))

    def test_other_values_and_a_fifth_word_are_refused_before_anything_is_touched(self):
        # each refusal is the runner's OWN line (its exit code and its words), not a later failure that happens to be non-zero
        for words, rc, out, err in ((["0"], 2, "the SSD level must be", ""), (["24"], 2, "the SSD level must be", ""),
                                    (["129"], 2, "the SSD level must be", ""), (["256"], 2, "the SSD level must be", ""),
                                    (["sixty"], 2, "the SSD level must be", ""), (["64", "16"], 2, "four arguments", ""),
                                    ([""], 1, "", "the SSD level, the threads of the reading job"),
                                    ([], 1, "", "the SSD level, the threads of the reading job")):
            cwd = tempfile.mkdtemp()
            r = subprocess.run(["bash", RUNNER_PATH, "llama31", "zx1", "forward"] + words, capture_output=True, text=True, cwd=cwd, timeout=30)
            self.assertEqual(r.returncode, rc, (words, r.stdout, r.stderr))
            self.assertIn(out, r.stdout, words)
            self.assertIn(err, r.stderr, words)
            self.assertNotIn("command not found", r.stderr, words)
            self.assertEqual(os.listdir(cwd), [], f"a refused level wrote something: {words}")

    def test_the_first_lines_run_and_set_every_name_the_rest_uses(self):
        # 01-01: the first launch ended in one second. The fourth word's message carried an apostrophe and parentheses inside
        # ${4:?...}; bash read on to the next apostrophe, 25 lines below, as ONE word -- `bash -n` passes, and the lines that
        # check the level, name the log and the lock and define say() never ran. So the lines are RUN here, with every level.
        first, _ = RUN.split('\nmkdir "$LOCK" 2>/dev/null', 1)
        self.assertEqual(first.count("\n") - HEAD.count("\n"), 8, "the lines before the lock are the eight this test knows")
        probe = first + '\necho "$PHASE|$SUFFIX|$ORDER|$THREADS|$LEVEL|$LMP|$LOG|$LOCK"\n'
        for t in M.ALLOWED:
            cwd = tempfile.mkdtemp()
            sfx = "sl%03d" % t
            r = subprocess.run(["bash", "-c", probe, "probe", "llama31", sfx, "reverse", str(t)], capture_output=True, text=True, cwd=cwd, timeout=30)
            self.assertEqual((r.returncode, r.stderr), (0, ""), t)
            self.assertEqual(r.stdout.strip(), f"llama31|{sfx}|reverse|{t}|16|lm_{sfx}|logs/t294_ssd_level_sweep_{sfx}llama31_chain.log|"
                                               f"logs/.t294_ssd_level_sweep_{sfx}llama31.lock", t)
            self.assertEqual(os.listdir(cwd), [], t)

    def test_the_whole_runner_reaches_its_lock_line_with_a_good_level(self):
        # the FILE itself, not a copy of its first lines: in a directory without logs/ the first thing a good level meets is the
        # lock it cannot make -- with the lock's full name, so LOCK was set by the lines above it and nothing below it ran
        for t in (16, 64, 128):
            cwd = tempfile.mkdtemp()
            r = subprocess.run(["bash", RUNNER_PATH, "llama31", "zx1", "forward", str(t)], capture_output=True, text=True, cwd=cwd, timeout=30)
            self.assertEqual((r.returncode, r.stdout.strip(), r.stderr), (1, "another t294 chain holds logs/.t294_ssd_level_sweep_zx1llama31.lock", ""), t)
            self.assertEqual(os.listdir(cwd), [], t)

    def test_no_quote_or_bracket_inside_a_words_own_message(self):
        # the cause, pinned as text: inside ${N:?message} an apostrophe opens a quoted string and a parenthesis is read by the shell
        for name, text in (("runner", RUN), ("launcher", LAUNCH)):
            for n, line in enumerate(text.split("\n"), 1):
                if line.lstrip().startswith("#"):
                    continue
                for m in re.finditer(r"\$\{[0-9#@*]:[?=+-]([^}]*)\}", line):
                    self.assertIsNone(re.search(r"['\"`()]", m.group(1)), f"{name} line {n}: {m.group(0)}")
        # and by effect: the file up to and including the line of the four words is a whole script of its own
        upto = HEAD + "\nPHASE=${1:?llama31}" + BODY.split("\n", 1)[0] + "\n"
        self.assertEqual(subprocess.run(["bash", "-n"], input=upto, capture_output=True, text=True).returncode, 0)

    def test_the_level_is_exported_and_another_one_in_the_environment_is_refused(self):
        c = "\n".join(code(RUN))
        self.assertIn('[ "${RLKV_COTENANT_SSD_JOB:-reads}" = reads ] && [ "${RLKV_COTENANT_READ_THREADS:-$THREADS}" = "$THREADS" ] || {', c)
        self.assertIn("export RLKV_COTENANT_SSD_JOB=reads RLKV_COTENANT_READ_THREADS=$THREADS", c)
        self.assertNotIn("READ_THREADS:-128", c)
        lines = RUN.splitlines()
        exp = next(i for i, l in enumerate(lines) if l.startswith("export RLKV_COTENANT_SSD_JOB=reads RLKV_COTENANT_READ_THREADS=$THREADS"))
        first_cell = next(i for i, l in enumerate(lines) if l.startswith("for C in $LIST; do"))
        self.assertLess(exp, first_cell, "the level is in the environment before the first arm")

    def test_the_driver_takes_the_threads_from_the_environment(self):
        drv = read("tools", "cotenants", "cotenant_schedule.sh")
        self.assertIn("RTH=${RLKV_COTENANT_READ_THREADS:-128}", drv)
        self.assertIn("tools/cotenants/read_cotenant.py --threads $RTH", drv)

    def test_the_schedule_check_refuses_another_number_of_threads(self):
        """The check the runner calls at every check point and at the end reads the level from the environment."""
        cot = "DRIVER START pid=1 schedule=q,s,c,b,q,c,s,q,b,q ssd_job=reads read_threads=64\n"
        keep = {k: os.environ.get(k) for k in ("RLKV_COTENANT_SSD_JOB", "RLKV_COTENANT_READ_THREADS")}
        try:
            os.environ["RLKV_COTENANT_SSD_JOB"] = "reads"
            with M.threads_env(64):
                self.assertEqual(M.R.ssd_job_bad(cot), [])
            with M.threads_env(96):
                self.assertEqual(M.R.ssd_job_bad(cot), ["the reading job ran 64 threads, the session's level is 96"])
            os.environ.pop("RLKV_COTENANT_READ_THREADS", None)
            self.assertEqual(M.R.ssd_job_bad(cot), ["the reading job ran 64 threads, the session's level is 128"])
        finally:
            for k, v in keep.items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v
        self.assertIn('tools/analysis/analyze_changing_load_pilot.py --effect-live "$ARM" >> $LOG 2>&1 || { say "  THE OTHER JOBS DO NOT FOLLOW THE SCHEDULE on $ARM', RUN)
        self.assertIn('tools/analysis/analyze_changing_load_pilot.py --effect "$ARM" >> $LOG 2>&1 || { say "  $ARM: the other jobs did not follow the schedule -- not banked"', RUN)

    def test_the_reading_jobs_lowest_rate_follows_the_level(self):
        """01-01, measured without the GPU: beside the CPU job the reading job reads 4,424 MB/s at 128 threads, 4,141 at 64, 3,509 at
        32, 3,248 at 16, 3,505 at 8 and 2,605 at 4, and a run is about a tenth lower. The schedule check's 3,000 MB/s a start was set
        for 128 threads and would have refused the arms of a session at 32 threads or fewer. The runner exports the level's floor, the
        check reads it, and the reader sets the same number while it checks an arm."""
        line = next(l for l in RUN.splitlines() if l.startswith('case "$THREADS" in 128) READ_MIN='))
        floors = {}
        for levels, v in re.findall(r"([0-9|]+)\) READ_MIN=(\d+);;", line):
            for t in levels.split("|"):
                floors[int(t)] = int(v)
        self.assertEqual(floors, M.READ_FLOOR, "the runner's floors and the reader's are one table")
        self.assertEqual(sorted(floors), sorted(M.ALLOWED), "every level the runner takes has a floor")
        self.assertEqual((floors[128], floors[64], floors[32], floors[16], floors[4]), (3000, 2800, 2200, 2200, 1700))
        measured = {128: 4424, 64: 4141, 32: 3509, 16: 3248, 8: 3505, 4: 2605}
        for t, rate in measured.items():
            self.assertLessEqual(floors[t], 0.68 * rate + 1, t); self.assertGreaterEqual(floors[t], 0.60 * rate, t)
        self.assertEqual([floors[t] for t in sorted(floors)], sorted(floors.values()), "a floor never falls with more threads")
        lines = RUN.splitlines(); i = lines.index(line)
        self.assertEqual(lines[i + 1], "export RLKV_COTENANT_READ_MIN_MBPS=$READ_MIN")
        self.assertLess(RUN.index("export RLKV_COTENANT_READ_MIN_MBPS=$READ_MIN"), RUN.index("read_cotenant.py --preflight"))
        self.assertIn("(at least $READ_MIN MB/s a start)", RUN)
        self.assertIn("""grep -q '^READ_MIN_ENV = "RLKV_COTENANT_READ_MIN_MBPS"' tools/analysis/analyze_changing_load_pilot.py""", LAUNCH)
        self.assertIn("""grep -q '^export RLKV_COTENANT_READ_MIN_MBPS=$READ_MIN$' "$RUNNER" """.strip(), LAUNCH)

    def test_the_schedule_check_reads_the_sessions_floor(self):
        R = M.R
        log = lambda mbps, threads: (f"12:00:00 DRIVER START pid=1 schedule=q,s ssd_job=reads read_threads={threads}\n"  # noqa: E731
                                     "12:05:00 SSD ON at feed 200 phase 1 (writer pid 7, up to 10000 GB)\n"
                                     f"DONE {mbps * 340 * 10**6} 0 0 ''\n12:10:40 SSD OFF at feed 400 phase 2 after 340 s\n")
        names = ("RLKV_COTENANT_SSD_JOB", "RLKV_COTENANT_READ_THREADS", "RLKV_COTENANT_READ_MIN_MBPS")
        keep = {k: os.environ.pop(k, None) for k in names}
        try:
            self.assertEqual((R.READ_MIN_MBPS, R.READ_MIN_ENV, R.read_floor()), (3000.0, "RLKV_COTENANT_READ_MIN_MBPS", 3000.0), "unset: as before")
            for v, want in (("2200", 2200.0), ("2800.5", 2800.5), ("", 3000.0), ("0", 3000.0), ("-5", 3000.0), ("low", 3000.0)):
                os.environ["RLKV_COTENANT_READ_MIN_MBPS"] = v
                self.assertEqual(R.read_floor(), want, v)
            os.environ.pop("RLKV_COTENANT_READ_MIN_MBPS")
            os.environ["RLKV_COTENANT_SSD_JOB"] = "reads"
            # a session at 128 threads (every run before the sweep): nothing changes
            self.assertEqual(R.ssd_job_bad(log(3100, 128)), [])
            self.assertEqual(R.ssd_job_bad(log(2900, 128)), ["the reading job read 2900 MB/s in a start, registered at least 3000"])
            # a session at 32 threads: 2,900 MB/s a start is the job at its strength; 2,100 is not
            with M.threads_env(32):
                self.assertEqual((os.environ["RLKV_COTENANT_READ_THREADS"], os.environ["RLKV_COTENANT_READ_MIN_MBPS"]), ("32", "2200"))
                self.assertEqual(R.ssd_job_bad(log(2900, 32)), [])
                self.assertEqual(R.ssd_job_bad(log(2100, 32)), ["the reading job read 2100 MB/s in a start, registered at least 2200"])
            self.assertNotIn("RLKV_COTENANT_READ_MIN_MBPS", os.environ, "restored after the check")
            self.assertNotIn("RLKV_COTENANT_READ_THREADS", os.environ)
            with M.threads_env(128):
                self.assertEqual(os.environ["RLKV_COTENANT_READ_MIN_MBPS"], "3000")
        finally:
            for k in names:
                os.environ.pop(k, None)
                if keep[k] is not None:
                    os.environ[k] = keep[k]


class TheArms(unittest.TestCase):
    def test_four_arms_in_the_registered_order(self):
        m = re.search(r'^LIST="([^"]+)"', RUN, re.M)
        cells = m.group(1).split(" ")
        self.assertEqual([c.split("|")[-1] for c in cells], ["S", "E", "A", "N"])
        names = [c.split("|")[0].replace("${LMP}${P}", "lm_zx1v").replace("${TAG}", "s16b4") for c in cells]
        self.assertEqual(names, [f"lm_zx1v{k}_s16b4" for k in "sean"])
        self.assertEqual(names, [M.arm_name("lm_zx1", k) for k in M.KINDS])
        for c in cells:
            arm, b, sw, wl, n, kind = c.split("|")
            self.assertEqual((b, sw, wl, n), ("4", "${SW}", "${WL}", "2000"), c)
        self.assertEqual(len(re.findall(r"^LIST=", RUN, re.M)), 1, "one arm list: the runner takes no arm selection")

    def test_each_arms_environment_is_the_donors(self):
        c, d = "\n".join(code(RUN)), "\n".join(code(DONOR))
        for line in ('ENV_N="$TIMERS_ENV $MINRET_ENV $FIX_ENV"; ENV_A="$TIMERS_ENV $FIX_ENV"', 'ENV_E="$TIMERS_ENV $MEASURE_ENV_L $RULE_ENV $FIX_ENV $OFF_ENV"',
                     'ENV_S="$ENV_Z $NOW_ENV $F2_ENV $RR_ENV"', 'ENV_S="$ENV_S $FAST_ENV $DEVQ_ENV RLKV_PREFETCH_RR_DEVQ=1"',
                     'NP_ENV="RLKV_SCHED_DEVQ_NOPROBE=1"; ENV_S="$ENV_S $NP_ENV"'):
            self.assertIn(line, c); self.assertIn(line, d)
        for k in "NAES":
            self.assertRegex(c, r'case "\$KIND" in[^\n]*\b%s\) E="\$ENV_%s"' % (k, k), k)

    def test_the_checks_before_the_session_cover_the_four_arms(self):
        self.assertIn("for K in N A E S; do   # T294-3", RUN)
        self.assertNotIn("for K in N A E X S; do", "\n".join(code(RUN)))
        self.assertIn('case $K in N|A) WANT="0 0";; E) WANT="1 0";; X|S) WANT="1 1";; esac', RUN)

    def test_its_own_names(self):
        c = "\n".join(code(RUN))
        self.assertIn("LOG=logs/t294_ssd_level_sweep_${SUFFIX}${PHASE}_chain.log; LOCK=logs/.t294_ssd_level_sweep_${SUFFIX}${PHASE}.lock", c)
        self.assertIn("[ -f logs/T294_HOLD ]", c)
        self.assertIn('tools/analysis/analyze_ssd_level_sweep.py --session "$LMP"', c)
        self.assertIn("=== T294 COMPLETE $PHASE $SUFFIX the reading job at $THREADS threads", c)
        self.assertIn("=== T294 STOPPED $PHASE $SUFFIX", c)
        self.assertIn("(MUST be ssd_job=reads read_threads=$THREADS)", c)
        for old in ("T290_HOLD", "t290_client_sweep", "analyze_client_count_sweep.py", "T290_REFUSED_START", "T290_OTHER_USER", "T290_GPUS_NOT_FREE"):
            self.assertNotIn(old, c)
        self.assertIn("logs/DRIVE_HOLD", c); self.assertIn("logs/GPU_HOLD", c); self.assertIn("logs/ARM_ALERT", c)


class TheLauncher(unittest.TestCase):
    def test_no_default_sessions(self):
        env = {k: v for k, v in os.environ.items() if k != "RLKV_T294_SESSIONS"}
        r = subprocess.run(["bash", LAUNCH_PATH], capture_output=True, text=True, env=env, timeout=30)
        self.assertEqual(r.returncode, 2); self.assertIn("REFUSED: RLKV_T294_SESSIONS names the sessions", r.stdout)
        lines = LAUNCH.splitlines()
        refuse = next(i for i, l in enumerate(lines) if l.startswith('[ -n "${RLKV_T294_SESSIONS:-}" ] || {'))
        first_write = min(i for i, l in enumerate(lines) if not l.startswith("#") and ("touch logs/" in l or l.startswith('say "armed')))
        self.assertLess(refuse, first_write, "the refusal comes before the hold file and the first log line")
        self.assertNotIn("RLKV_T294_SESSIONS:-llama31", LAUNCH)

    def test_held_until_the_users_word(self):
        self.assertIn("[ -f logs/T294_GO ] || touch logs/T294_HOLD", LAUNCH)
        self.assertIn('[ -f logs/T294_GO ] || stop "logs/T294_GO is absent', LAUNCH)
        self.assertNotIn("T290_GO", LAUNCH)
        self.assertNotRegex(LAUNCH, r"touch logs/T294_GO|> *logs/T294_GO")

    def test_a_session_carries_its_level_in_its_fourth_word_and_in_its_name(self):
        self.assertIn('case "$S_THREADS" in 4|8|16|32|48|64|80|96|112|128) ;;', LAUNCH)
        self.assertIn("""case "$SFX" in "$(printf 'sl%03d' "$S_THREADS")"|"$(printf 'sl%03d' "$S_THREADS")"[a-z]) ;;""", LAUNCH)
        self.assertIn("for A in $(for K in $ARMS_STR; do echo lm_${SFX}v${K}_s16b4; done); do", LAUNCH)
        self.assertIn('ARMS_STR="s e a n"', LAUNCH)
        self.assertIn('bash "$RUNNER" "$S_PHASE" "$SFX" "$S_ORDER" "$S_THREADS"; RC=$?', LAUNCH)
        self.assertIn("RUNNER=experiments/ssd_level_sweep/run_ssd_level_sweep.sh", LAUNCH)
        for t in M.GRID:
            self.assertEqual(M.level_of(M.SESSIONS[t][0]), t)
            self.assertEqual(M.SESSIONS[t][0], "lm_sl%03d" % t)

    def test_the_registration_must_be_binding_and_the_code_on_the_tree(self):
        self.assertIn("NOTE=docs/notes/ssd_level_sweep_2027-01-01.md", LAUNCH)
        self.assertIn("""grep -q '^\\*\\*Status: BINDING' "$NOTE" || stop""", LAUNCH)
        self.assertIn('grep -q "lm_sl064" "$NOTE"', LAUNCH)
        for s in ("export RLKV_COTENANT_SSD_JOB=reads RLKV_COTENANT_READ_THREADS=$THREADS", "RTH=${RLKV_COTENANT_READ_THREADS:-128}",
                  "the reading job ran {m.group(2)} threads, the session", "analyze_ssd_level_sweep"):
            self.assertIn(s, LAUNCH)
        self.assertIn("the reading job ran {m.group(2)} threads, the session's level is {th}", read("tools", "analysis", "analyze_changing_load_pilot.py"))

    def test_the_house_checks_are_kept(self):
        for s in ("others() {", "while others; do sleep 60; done", '[ -f logs/ARM_ALERT ]  && stop', '[ -f logs/DRIVE_HOLD ] && stop',
                  '= t500 ] || stop "/mnt/tier is not the T500', "main's tree is dirty", 'tools/guards/chain_gate.sh "$RUNNER"',
                  'grep -q "^CHAIN_SUITE_RED" logs/ARM_ALERT', "if [ -f logs/DRIVE_HOLD ]; then say", "if [ -f logs/ARM_ALERT ]; then say",
                  "if [ -f logs/GPU_HOLD ]; then say", "if [ -f logs/T294_HOLD ]; then say", 'if [ "$RC" != 0 ]; then RC_ALL=$RC;',
                  "def few_wait_by_design(", "Co-Authored-By: Claude Fable 5.2 <noreply@anthropic.com>"):
            self.assertIn(s, LAUNCH)
        kept = [l for l in code(LDONOR) if l in set(code(LAUNCH))]
        self.assertGreaterEqual(len(kept), 60, "the launcher keeps its donor's checks line for line where no name changes")

    def test_no_process_literal_that_matches_itself(self):
        self.assertIn("V='vllm '", LAUNCH)
        self.assertIn("launch_ssd_level_swee[p]", LAUNCH)
        self.assertNotIn("launch_ssd_level_sweep.sh'", LAUNCH)

    def test_the_watchdog_does_not_know_it(self):
        self.assertNotIn("ssd_level_sweep", read("tools", "guards", "launcher_watchdog.sh"))


# ---------------------------------------------------------------- the reader, on made-up sessions in a temporary root
BASE = {"q": 10.0, "s": 21.0, "c": 22.0, "b": 39.0}
NEVER = {"q": 6.5, "s": 0.0, "c": 7.3, "b": 0.7}
HEAVY = {"a": {"q": 1.2, "s": 50.0, "c": 1.7, "b": -2.9}, "e": {"q": 1.1, "s": 45.0, "c": 2.1, "b": -2.6}, "n": NEVER, "s": None}
LIGHT = {"a": {"q": 1.2, "s": -4.0, "c": 1.7, "b": -2.9}, "e": {"q": 1.1, "s": -3.5, "c": 2.1, "b": -2.6}, "n": NEVER, "s": {"s": -4.2}}
NEAR = {"a": {"q": 1.2, "s": -1.0, "c": 1.7, "b": -2.9}, "e": {"q": 1.1, "s": -0.8, "c": 2.1, "b": -2.6}, "n": NEVER, "s": None}


def ttft(i, shift=None, wobble=0.05):
    c = M.R.cond_of(i)
    return BASE[c] + (shift or {}).get(c, 0.0) + wobble * ((i * 7919) % 11 - 5) / 5.0


def dec_e(mbps, p_us=300, every=4):
    """The offline estimate's lines: it decides from constants (2,733 MB/s, 243 us) and logs what it measured."""
    return "".join(f"(EngineCore pid=1) RLKV-DEC req=cmpl-rlkv{i:06d}-0-ab L=6761 gpu=0 hits=3328 hC=0 hS=13 p_us=243 rC_mbps=0 rS_mbps=2733 waitS_ms=0 "
                   f"cut=3328 class=all tie=0 off=1 mp_us={p_us} mrS_mbps={mbps if M.R.cond_of(i) in 'sb' else 2733} mwaitS_ms=300 admit_ms=900\n"
                   for i in range(0, 2000, every))


def dec_s(cls_busy, mbps, p_us=300, every=4):
    """Ours: in the phases with the reading job it makes cls_busy and holds mbps; elsewhere it loads at the quiet rate."""
    out = []
    for i in range(0, 2000, every):
        busy = M.R.cond_of(i) in "sb"
        out.append(f"(EngineCore pid=1) RLKV-DEC req=cmpl-rlkv{i:06d}-0-ab L=6761 gpu=0 hits=3328 hC=0 hS=13 p_us={p_us} rC_mbps=0 "
                   f"rS_mbps={mbps if busy else 2733} waitS_ms=100 cut=3328 class={cls_busy if busy else 'all'} tie=0 devq={0 if busy else 1} pf=1 admit_ms=900\n")
    return "".join(out)


def bank(root, prefix, k, shift=None, serve="", n=2000, threads=None):
    name = M.arm_name(prefix, k)
    os.makedirs(os.path.join(root, "results", "prefetch_ceiling"), exist_ok=True); os.makedirs(os.path.join(root, "logs"), exist_ok=True)
    with open(os.path.join(root, "results", "prefetch_ceiling", name + ".json"), "w") as fh:
        json.dump({"results": [{"index": i, "ttft": ttft(i, shift)} for i in range(n)]}, fh)
    with open(os.path.join(root, "logs", f"serve_lmcache_{name}.log"), "w") as fh:
        fh.write(serve)
    if threads is not None:
        with open(os.path.join(root, "logs", f"cotenant_{name}.log"), "w") as fh:
            fh.write(f"DRIVER START pid=1 schedule=q,s,c,b,q,c,s,q,b,q ssd_job=reads read_threads={threads}\n")
    return name


def world(root, prefix, shifts, s_class="recompute", s_mbps=66, e_mbps=114, kinds="sean", threads=64):
    for k in kinds:
        serve = dec_s(s_class, s_mbps) if k == "s" else dec_e(e_mbps) if k == "e" else ""
        bank(root, prefix, k, shifts[k], serve, threads=threads)


def reading(root, threads=64, prefix="lm_zx1", bad=None):
    with mock.patch.object(M.C, "checks", side_effect=lambda k, *a: list((bad or {}).get(k, []))):
        return M.reading(threads, prefix, root)


class TheReader(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp()

    def test_a_heavy_level_reads_as_the_12_25_session_did(self):
        world(self.root, "lm_zx1", HEAVY)
        r = reading(self.root)
        self.assertEqual((r["l1"], r["l2"], r["l3"], r["l4"]), ("RECOMPUTING PAYS", "FOLLOWS", "AGREES", "FOLLOWS"))
        self.assertEqual((r["best_l2"], r["best_l4"]), ("n", "n"))
        self.assertAlmostEqual(r["pairs"]["an"]["s"][0], 50.0, places=1)
        self.assertEqual(r["loaded_share"], 0.0)
        e = r["arms"]["e"]["ssd"]["s"]
        self.assertEqual((e["n"], e["mbps"], e["p_us"]), (100, 114, 300)); self.assertAlmostEqual(e["break_even"], 65536 / 300)
        self.assertEqual(r["arms"]["s"]["ssd"]["s"]["mbps"], 66)
        self.assertEqual(r["arms"]["s"]["ssd"]["q"]["loaded"], 1.0)
        self.assertEqual(r["arms"]["a"]["threads"], 64)

    def test_a_light_level_where_ours_loads(self):
        world(self.root, "lm_zx1", LIGHT, s_class="all", s_mbps=380, e_mbps=400)
        r = reading(self.root)
        self.assertEqual((r["l1"], r["l2"], r["l3"], r["l4"]), ("LOADING PAYS", "FOLLOWS", "AGREES", "FOLLOWS"))
        self.assertEqual(r["best_l2"], "a"); self.assertEqual(r["loaded_share"], 1.0)

    def test_a_light_level_where_ours_keeps_recomputing_fails_l2_and_l3(self):
        world(self.root, "lm_zx1", {**LIGHT, "s": None}, s_class="recompute", s_mbps=66, e_mbps=400)
        r = reading(self.root)
        self.assertEqual((r["l1"], r["l2"], r["l3"]), ("LOADING PAYS", "BEHIND", "DISAGREES"))

    def test_inside_the_bar_either_choice_agrees(self):
        for cls in ("all", "recompute"):
            root = tempfile.mkdtemp(); world(root, "lm_zx1", NEAR, s_class=cls)
            r = reading(root)
            self.assertEqual((r["l1"], r["l3"]), ("LEVEL", "AGREES"), cls)
            self.assertEqual(r["words"]["an"]["s"], "LEVEL")

    def test_the_bar_is_the_client_count_sweeps(self):
        self.assertEqual(M.C.FLOOR["base"]["s"], 2.20); self.assertEqual(M.C.FLOOR["ours"]["s"], 0.40)
        self.assertEqual(M.C.verdict((-2.1, 0.1), "a", "n", "s"), "LEVEL"); self.assertEqual(M.C.verdict((-2.3, 0.1), "a", "n", "s"), "AHEAD")
        self.assertEqual(M.C.verdict((0.5, 0.1), "s", "n", "s"), "BEHIND"); self.assertEqual(M.C.verdict((0.5, 0.1), "s", "a", "s"), "LEVEL")
        self.assertIn("| a pair with always load or the offline estimate | 0.80 | 0.20 | 2.20 | 0.30 | 2.20 |", NOTE)
        self.assertIn("| ours against never load | 0.25 | 0.10 | 0.40 | 0.30 | 1.30 |", NOTE)

    def test_running_and_not_read(self):
        world(self.root, "lm_zx1", HEAVY, kinds="se")
        r = reading(self.root)
        self.assertEqual((r["l1"], r["l2"], r["l3"], r["l4"]), ("RUNNING",) * 4); self.assertEqual(r["have"], ["s", "e"])
        root2 = tempfile.mkdtemp(); world(root2, "lm_zx1", HEAVY)
        r = reading(root2, bad={"a": ["the reading job ran 128 threads, the session's level is 64"]})
        self.assertEqual((r["l1"], r["l2"], r["l3"], r["l4"]), ("NOT READ",) * 4)
        self.assertEqual(r["not_read"], ["lm_zx1va_s16b4: the reading job ran 128 threads, the session's level is 64"])
        r = reading(root2, bad={"e": ["its switches"]})
        self.assertEqual((r["l1"], r["l2"], r["l3"], r["l4"]), ("RECOMPUTING PAYS", "NOT READ", "AGREES", "NOT READ"))

    def test_an_arm_is_checked_against_its_sessions_level(self):
        world(self.root, "lm_zx1", HEAVY)
        seen = []
        with mock.patch.object(M.C, "checks", side_effect=lambda *a: seen.append(os.environ.get("RLKV_COTENANT_READ_THREADS")) or []):
            keep = os.environ.get("RLKV_COTENANT_READ_THREADS")
            M.reading(96, "lm_zx1", self.root)
            self.assertEqual(os.environ.get("RLKV_COTENANT_READ_THREADS"), keep, "the environment is restored")
        self.assertEqual(seen, ["96"] * 4)
        with mock.patch.object(M.C, "checks", return_value=[]) as c:
            M.arm("lm_zx1", "a", 96, self.root)
        self.assertEqual(c.call_args.args[:2] + (c.call_args.args[3],), ("a", "lm_zx1va_s16b4", 16))

    def test_the_first_decision_of_a_request_counts(self):
        two = dec_s("all", 400) + dec_s("recompute", 66)
        d = M.first_decisions(two)
        self.assertEqual(len(d), 500); self.assertEqual(d[200]["class"], "all"); self.assertEqual(d[200]["rS_mbps"], 400); self.assertEqual(d[200]["hS"], 13)
        self.assertEqual(M.first_decisions(""), {})

    def test_only_hits_with_a_part_on_the_ssd_are_counted(self):
        dec = M.first_decisions(dec_s("recompute", 66).replace("hC=0 hS=13", "hC=13 hS=0"))
        self.assertEqual(M.ssd_view(dec, measured=False)["s"], {"n": 0, "loaded": None, "mbps": None, "mbps_q": None, "p_us": None, "break_even": None})

    def test_a_token_is_64_kib_on_a_worker(self):
        self.assertEqual(M.TOKEN_BYTES, 218103808 // 13 // 256)          # a finished read of 13 chunks of 256 tokens on one worker
        self.assertEqual(round(M.TOKEN_BYTES / 243), 270)                 # the calibration note's break-even at the prefill constant

    def test_the_crossing(self):
        P, L, RC = "LOADING PAYS", "LEVEL", "RECOMPUTING PAYS"
        self.assertEqual(M.crossing([(32, P), (64, L), (96, RC), (128, RC)]), (64, 96))
        self.assertEqual(M.crossing([(64, RC), (128, RC)]), (None, 64))
        self.assertEqual(M.crossing([(32, P), (64, "RUNNING"), (128, RC)]), (32, 128))
        self.assertEqual(M.crossing([(32, P), (64, "NOT READ")]), (32, None))
        self.assertEqual((M.pays("AHEAD"), M.pays("LEVEL"), M.pays("BEHIND"), M.pays(None)), (P, L, RC, None))
        self.assertEqual((M.agrees(P, 0.5), M.agrees(P, 0.49), M.agrees(RC, 0.5), M.agrees(RC, 0.51), M.agrees(L, 0.0), M.agrees(None, 0.3), M.agrees(P, None)),
                         ("AGREES", "DISAGREES", "AGREES", "DISAGREES", "AGREES", None, None))

    def test_the_next_level_is_the_middle_of_the_bracket(self):
        """The registered rule: the first session at 64 threads, each next one in the middle (on the grid of 16) of the highest level
        where recomputing does not pay (0 = no reading job) and the lowest where it does (128 = the 12-25 session)."""
        P, L, RC = "LOADING PAYS", "LEVEL", "RECOMPUTING PAYS"
        nxt = lambda rows: M.next_level(rows)[0]  # noqa: E731
        self.assertEqual((nxt([]), nxt([(128, RC)])), (64, 64))
        self.assertEqual((nxt([(64, RC), (128, RC)]), nxt([(64, P), (128, RC)]), nxt([(64, L), (128, RC)])), (32, 96, 96))
        self.assertEqual((nxt([(32, RC), (64, RC), (128, RC)]), nxt([(32, P), (64, RC), (128, RC)]), nxt([(32, L), (64, RC), (128, RC)])), (16, 48, 48))
        self.assertEqual((nxt([(64, P), (96, RC), (128, RC)]), nxt([(64, P), (96, P), (128, RC)])), (80, 112))
        # no level: a session not read yet, three sessions read, a bracket one step wide, levels that do not order, no upper end
        for rows, why in (([(64, "RUNNING"), (128, RC)], "the session at 64 threads is not read yet"),
                          ([(64, "NOT READ"), (128, RC)], "the session at 64 threads is not read yet"),
                          ([(32, P), (48, P), (64, RC), (128, RC)], "the 3 registered sessions are read: the crossing lies between 48 and 64 threads"),
                          ([(16, RC), (32, RC), (128, RC)], "the bracket is one grid step wide: the crossing lies between 0 and 16 threads"),
                          ([(64, RC), (96, P), (128, RC)], "the levels do not order (recomputing pays at 64 threads and not at 96)"),
                          ([(64, P)], "no level is read as RECOMPUTING PAYS")):
            level, said = M.next_level(rows)
            self.assertIsNone(level, rows); self.assertIn(why, said)
        # every path of three sessions ends with a bracket one grid step wide
        for w1 in (P, RC):
            for w2 in (P, RC):
                for w3 in (P, RC):
                    rows = [(128, RC)]
                    for w in (w1, w2, w3):
                        t = nxt(rows); self.assertIn(t, M.GRID); rows.append((t, w))
                    lo, hi = M.crossing(rows)
                    self.assertEqual((hi or 0) - (lo or 0), 16, rows); self.assertIsNone(nxt(rows))

    def test_the_levels_run_are_found_on_disk(self):
        self.assertEqual(M.levels_run(self.root), ())
        world(self.root, "lm_sl064", LIGHT, s_class="all", s_mbps=380, e_mbps=400, threads=64)
        bank(self.root, "lm_sl032", "s")
        self.assertEqual(M.levels_run(self.root), (32, 64))

    def test_the_level_in_a_sessions_name(self):
        self.assertEqual([M.level_of(p) for p in ("lm_sl064", "lm_sl096b", "lm_sl128", "lm_k16", "lm_sl64", None)], [64, 96, 128, None, None, None])

    def test_the_table_over_the_levels(self):
        world(self.root, "lm_sl064", LIGHT, s_class="all", s_mbps=380, e_mbps=400, threads=64)
        world(self.root, "lm_sl096", HEAVY, threads=96)
        world(self.root, "lm_k16", HEAVY, threads=128)
        buf = io.StringIO()
        with mock.patch.object(M.C, "checks", return_value=[]), redirect_stdout(buf):
            rs = M.sweep(self.root)
        self.assertEqual(sorted(rs), [64, 96, 128], "the levels that ran, and the 12-25 session")
        self.assertEqual([rs[t]["l1"] for t in (64, 96, 128)], ["LOADING PAYS", "RECOMPUTING PAYS", "RECOMPUTING PAYS"])
        text = buf.getvalue()
        self.assertIn("THE CROSSING: recomputing does not pay up to 64 threads and pays from 96 threads", text)
        self.assertIn("  64 | lm_sl064 | 400 | 218 | 17.00 | 21.00 | 16.80 | -4.00 +- ", text)
        self.assertIn("THE READING JOB AT 96 THREADS -- session lm_sl096; arms banked: s e a n", text)
        self.assertLess(text.index("THE READING JOB AT 64 THREADS"), text.index("OVER THE LEVELS"))
        self.assertIn("THE NEXT SESSION BY THE REGISTERED RULE: 80 threads (session lm_sl080): the middle of 64 (recomputing does not pay) and 96 threads (it pays)", text)

    def test_main_prints_the_registration_first_and_writes_the_json(self):
        world(self.root, "lm_zx1", HEAVY)
        out = os.path.join(self.root, "r.json"); buf = io.StringIO()
        with mock.patch.object(M, "REPO", self.root), mock.patch.object(M.C, "checks", return_value=[]), redirect_stdout(buf):
            self.assertEqual(M.main(["--session", "lm_zx1", "64", "--json", out]), 0)
            self.assertEqual(M.main(["--session", "lm_zx1"]), 2)
        text = buf.getvalue()
        self.assertTrue(text.startswith("T294: the sweep over how busy the SSD is, Llama-3.1-8B (registered 01-01 in docs/notes/ssd_level_sweep_2027-01-01.md"))
        with open(out) as fh:
            j = json.load(fh)
        self.assertEqual(list(j["levels"]), ["64"]); self.assertNotIn("by", j["levels"]["64"]["arms"]["s"])


class TheRegistration(unittest.TestCase):
    def test_it_names_what_the_run_needs(self):
        for s in ("**Status: BINDING", "No arm had run when this line was written", "lm_sl064", "`lm_sl<threads in three digits>`", "at the middle of the bracket on the grid 16, 32, ..., 112 threads", "(`next_level`)",
                  "A fourth session, or a level under 16 threads (the runner takes 4 and 8), needs the user's word", "lm_k16", "logs/T294_GO",
                  "**fails if**", "2,733 MB/s", 'RLKV_T294_SESSIONS="llama31 sl064 forward 64"', "RLKV_COTENANT_READ_THREADS", "RLKV_COTENANT_READ_MIN_MBPS", "L1", "L2", "L3", "L4",
                  "## 7. Limits", "tools/analysis/analyze_ssd_level_sweep.py"):
            self.assertIn(s, NOTE)
        self.assertNotIn("LEVEL_CHECK", NOTE, "the level check's numbers are filled in")
        self.assertEqual(len(re.findall(r"\*\*fails if\*\*", NOTE)), 3, "L2, L3 and L4 each say what fails them")

    def test_the_reader_reads_what_is_registered(self):
        self.assertEqual((M.GRID, M.FIRST, M.MAX_SESSIONS), ((16, 32, 48, 64, 80, 96, 112), 64, 3)); self.assertEqual(M.REFERENCE, {128: ("lm_k16",)})
        self.assertEqual(M.ALLOWED, (4, 8) + M.GRID + (128,), "what the runner takes: the grid, 128, and two levels under the grid for a later session")
        self.assertEqual(M.KINDS, ("s", "e", "a", "n")); self.assertEqual(M.CLIENTS, 16)
        self.assertEqual(M.PAIRS[0], ("a", "n")); self.assertEqual(M.BASELINES, ("n", "a", "e"))
        doc = M.__doc__
        for s in ("L1  which choice pays while the SSD is busy", "L2  ours follows the better baseline while the SSD is busy", "L3  the rule's choice agrees with L1",
                  "L4  ours follows the best baseline over the whole run", "THE CROSSING"):
            self.assertIn(s, doc)

    def test_its_wording(self):
        self.assertNotRegex(NOTE, r"(?i)falsif|beats PCR|\bPEEK\b")
        self.assertNotRegex(NOTE, r"(?i)\b(wear|stall|TBW|fault|throttl)")
        self.assertNotRegex(NOTE, r"(?i)decision [12]\b")
        self.assertNotRegex(NOTE, r"(?i)\bpreload")

    def test_the_documents_name_it(self):
        self.assertIn("| `ssd_level_sweep/` | T294 |", read("experiments", "README.md"))
        self.assertIn("experiments/ssd_level_sweep/", read("README.md"))
        names = read("docs", "NAMES.md")
        for f in ("experiments/ssd_level_sweep/run_ssd_level_sweep.sh", "experiments/ssd_level_sweep/launch_ssd_level_sweep.sh",
                  "tools/analysis/analyze_ssd_level_sweep.py", "docs/notes/ssd_level_sweep_2027-01-01.md", "tests/test_run_ssd_level_sweep.py"):
            self.assertIn(f"| `{f}` | T294 |", names); self.assertTrue(os.path.exists(os.path.join(REPO, f)), f)
        self.assertIn("`analyze_ssd_level_sweep.py`", read("tools", "README.md"), "the tools index lists every tool (tests.test_tools_index)")
        own = read("experiments", "ssd_level_sweep", "README.md")
        for s in ("logs/T294_GO", "lm_sl064", "docs/notes/ssd_level_sweep_2027-01-01.md", "analyze_ssd_level_sweep.py", "RLKV_T294_SESSIONS"):
            self.assertIn(s, own)


if __name__ == "__main__":
    unittest.main()
