"""T254 -- K2: the heavy writer on the second SSD (the Kingston, the box's SYSTEM disk), Llama-3.1-8B. Registered 2026-11-15, held.

What must stay true: the runner is T241's outside its named lines; six arms; every delete is confined to one dedicated directory;
the identity is the Kingston's by serial; a free-space guard protects the other users; nothing starts without the user's word and
outside the agreed window; the launcher follows T249 (not T247), holds, and deletes nothing; the reader refuses an arm stamped with
another drive and calls an unstable drive unstable. These tests run nothing on an engine and write only under a temp directory."""
import json
import os
import random
import re
import shutil
import subprocess
import sys
import tempfile
import time
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
import analyze_heavy_writer_second_ssd as K  # noqa: E402

RUNNER = os.path.join(REPO, "scripts", "t254_second_ssd_llama31.sh")
LAUNCHER = os.path.join(REPO, "scripts", "gated_t254_launch.sh")
PARENT = os.path.join(REPO, "scripts", "t241_heavy_writer_llama31.sh")
NOTE = os.path.join(REPO, "docs", "notes", "t254_second_ssd_2026-11-15.md")


def _read(p):
    with open(p) as fh:
        return fh.read()


def _fn(text, name):
    """The shell function `name` of the runner, from its definition line to the first line that closes it."""
    lines = text.split("\n")
    i = next(n for n, l in enumerate(lines) if l.startswith(name + "() {"))
    j = i
    while j + 1 < len(lines) and lines[j + 1].startswith("  "):          # the body is indented; a one-line function has none
        j += 1
    return "\n".join(lines[i:j + 1])


def _bash(script, cwd, env=None):
    e = {k: v for k, v in os.environ.items() if not k.startswith(("GIT_", "RLKV_", "K2_"))}
    e.update(env or {})
    return subprocess.run(["bash", "-c", script], cwd=cwd, env=e, capture_output=True, text=True, timeout=60)


class TheRunner(unittest.TestCase):
    def setUp(self):
        self.t = _read(RUNNER)

    def test_it_is_t241s_outside_the_named_lines(self):
        mine = set(self.t.split("\n"))
        theirs = [l for l in _read(PARENT).split("\n") if l.strip() and not l.startswith("#")]
        gone = [l for l in theirs if l not in mine and l.replace("t241", "t254").replace("T241", "T254") not in mine]
        self.assertLess(len(gone), 45, gone[:5])                      # the named lines only: paths, clears, the arm list, the checks
        for keep in ("COTENANT_PH=250; COTENANT_MAX_GB=430; COTENANT_FOOT_GB=100", "COTENANT_RATE=max; COTENANT_MODE=fixed",
                     "phase_llama31() { MODEL=unsloth/Llama-3.1-8B-Instruct; TP=2; KV_BYTES=4294967296; LM_DISK_GB=200; }",
                     "LM_CPU_GB=4; LM_REQS=1000;", 'tools/cool_down.sh auto 1200 "$LOG"', "--max-model-len 8192"):
            self.assertIn(keep, self.t)

    def test_six_arms_in_order_and_no_seventh(self):
        m = re.search(r'^LIST="(.*?)"', self.t, re.M)
        kinds = [c.split("|")[-1] for c in m.group(1).split()]
        self.assertEqual(kinds, ["N", "A", "X", "E", "Q", "J"])                 # x before e: e's read constant is measured on x's quiet part
        self.assertEqual(len(m.group(1).split()), 6)

    def test_the_estimate_runs_on_the_kingstons_own_read_constant_or_not_at_all(self):
        """A baseline tuned for another drive is not a fair baseline: the Crucial's 2,198 MB/s never reaches arm e."""
        self.assertNotIn('ENV_E="$TIMERS_ENV $MEASURE_ENV_L $RULE_ENV $FIX_ENV $OFF_ENV"', self.t)
        self.assertIn('ENV_E=""', self.t)
        loop = self.t[self.t.index("for C in $LIST; do"):self.t.index("# ---------------------------------------------------------------- verify-by-effect")]
        self.assertIn('K2_OFFC=$(head -1 "$K2_OFFC_FILE" 2>/dev/null)', loop)
        self.assertIn('case "$K2_OFFC" in "RLKV_SCHED_OFFLINE_P_US=243 RLKV_SCHED_OFFLINE_RS_MBPS="[1-9]*) ;; *) say "cell $ARM NOT RUN', loop)
        self.assertIn('E="$TIMERS_ENV $MEASURE_ENV_L $RULE_ENV $FIX_ENV ${OFF_ENV/$OFF_C/$K2_OFFC}"', loop)
        self.assertLess(loop.index('if [ "$KIND" = E ]; then'), loop.index('run_cell "$ARM"'))
        self.assertGreater(loop.index('tools/analyze_heavy_writer_second_ssd.py --offc "$ARM"'), loop.index('run_cell "$ARM"'))    # measured after x ran
        self.assertIn('[ "$KIND" = X ] && [ ! -s "$K2_OFFC_FILE" ] && [ -s "results/prefetch_ceiling/${ARM}.json" ]', loop)   # once, from a banked x
        self.assertIn("K2_OFFC_FILE=logs/t254_offc_kingston.env", self.t)
        r = _bash('OFF_C="RLKV_SCHED_OFFLINE_P_US=243 RLKV_SCHED_OFFLINE_RS_MBPS=2198"; '
                  'OFF_ENV="RLKV_SCHED_OFFLINE=1 $OFF_C RLKV_SCHED_OFFLINE_WS_MS=0"; K2_OFFC="RLKV_SCHED_OFFLINE_P_US=243 RLKV_SCHED_OFFLINE_RS_MBPS=3100"; '
                  'echo "${OFF_ENV/$OFF_C/$K2_OFFC}"', REPO)
        self.assertEqual(r.stdout.strip(), "RLKV_SCHED_OFFLINE=1 RLKV_SCHED_OFFLINE_P_US=243 RLKV_SCHED_OFFLINE_RS_MBPS=3100 RLKV_SCHED_OFFLINE_WS_MS=0")
        self.assertEqual(K.P_US, 243)

    def test_only_llama31_is_accepted(self):
        self.assertIn('case "$PHASE" in llama31) ;;', self.t)

    def test_the_scratch_is_one_dedicated_directory_on_the_kingston(self):
        self.assertIn("K2_ROOT=/home/alisher/kingston_tier; K2_MIN_FREE_GB=100", self.t)
        self.assertIn("export TIER_DIR=$K2_ROOT/ssd_tier; LM_DISK_DIR=$K2_ROOT/lmcache_disk;", self.t)
        code = "\n".join(l for l in self.t.split("\n") if not l.lstrip().startswith("#"))
        self.assertNotIn("/mnt/tier/", code)                             # no path below the Crucial's mount
        self.assertNotIn("data/ssd_tier/", code)
        self.assertEqual(len(re.findall(r"K2_ROOT=", code)), 1)          # assigned once, never re-pointed

    def test_every_delete_goes_through_the_guarded_clear(self):
        code = "\n".join(l for l in self.t.split("\n") if not l.lstrip().startswith("#"))
        self.assertEqual(code.count("-delete"), 1)                        # inside k2_clear, nowhere else
        self.assertIn("-delete", _fn(self.t, "k2_clear"))
        self.assertIn('k2_safe "$D" ||', _fn(self.t, "k2_clear"))
        self.assertNotIn("rm -rf", code)
        self.assertNotIn("rm -r ", code)
        for l in code.split("\n"):                                       # every plain rm names files under logs/ or results/
            for m in re.finditer(r"\brm -f ([^;|&)]*)", l):
                for arg in re.findall(r'"[^"]*"|\S+', m.group(1)):
                    self.assertTrue(arg.strip('"').startswith(("logs/", "results/prefetch_ceiling/")), (arg, l[:120]))

    def test_the_identity_is_the_kingstons_by_serial(self):
        self.assertIn('[ "$(tools/tier_ident.sh "$TIER_DIR" 2>/dev/null | sed -n \'s/^TIER_DRIVE=//p\')" = kingston ]', self.t)
        self.assertIn('[ "$(tools/tier_ident.sh "$LM_DISK_DIR" 2>/dev/null | sed -n \'s/^TIER_DRIVE=//p\')" = kingston ]', self.t)
        self.assertNotIn("= crucial ]", self.t)
        reg = json.loads(_read(os.path.join(REPO, "data", "arm_substrate.json")))["drives"]
        self.assertEqual(reg["kingston"]["serial"], K.SERIAL)
        self.assertNotEqual(reg["crucial"]["serial"], K.SERIAL)

    def test_the_client_stamps_the_kingstons_directory_and_resume_asks_this_drive(self):
        self.assertIn("env RLKV_SSD_DIR=$LM_DISK_DIR ", self.t)
        self.assertIn('tools/arm_banked.sh "$1" "$LM_DISK_DIR"', self.t)

    def test_the_free_space_floor_is_in_every_space_check(self):
        self.assertIn('[ "${FREE:-0}" -ge 650 ]', self.t)
        self.assertIn("local NEED=$((TP * LM_DISK_GB + 50 + COTENANT_FOOT_GB + K2_MIN_FREE_GB))", self.t)
        self.assertIn('k2_guard "$ARM" & FG_PID=$!', self.t)
        self.assertLess(self.t.index('k2_guard "$ARM" & FG_PID=$!'), self.t.index("nohup systemd-run"))   # before the engine

    def test_the_drive_state_steps_before_each_arm(self):
        la = self.t[self.t.index("lm_arm() {"):self.t.index("lm_run() {")]
        self.assertLess(la.index("sudo -n /usr/sbin/fstrim -v /"), la.index("tools/cool_down.sh auto 1200"))
        self.assertLess(la.index("tools/cool_down.sh auto 1200"), la.index('k2_ref "$ARM"'))
        self.assertLess(la.index('k2_ref "$ARM"'), la.index("nohup systemd-run"))
        self.assertIn("logs/TRIM_HOLD", la)
        self.assertIn("K2 REF $ARM: write_mbps=", self.t)
        self.assertRegex("  K2 REF lm_k8vx_s16b4: write_mbps=2100 read_mbps=3000 bytes=8589934592", K._REF)

    def test_the_kingstons_throttling_is_stamped_before_and_after_every_arm(self):
        la = self.t[self.t.index("lm_arm() {"):self.t.index("lm_run() {")]
        self.assertLess(la.index('say "  K2 THERMAL $ARM before: $(k2_thermal)"'), la.index("nohup systemd-run"))
        self.assertGreater(la.index('say "  K2 THERMAL $ARM after: $(k2_thermal)"'), la.index('say "$ARM client exit'))
        f = _fn(self.t, "k2_thermal")
        self.assertIn('smart-log "$TIER_NVME"', f)                       # the tier's own disk (the Kingston), never a fixed nvme name
        self.assertNotIn("nvme1", f)
        for field in ("T1 Total Time", "T2 Total Time", "T1 Trans Count", "T2 Trans Count", "Warning Temperature Time", "Temperature Sensor 2"):
            self.assertIn(field, f)
        self.assertIn('case "$(k2_thermal)" in *"=?"*) say "ABORT', self.t)   # unreadable counters stop the run before any arm
        self.assertRegex("  K2 THERMAL lm_k8vx_s16b4 after: t1_s=1746012 t2_s=303689 t1_n=940 t2_n=79 warn_s=237 sensor2_c=89", K._THERM)
        self.assertIn("logs/nvme_temp.csv", self.t)                      # the sampler's field for this drive is checked by its header

    def test_the_parent_disk_is_read_not_the_partition(self):
        self.assertIn('PK=$(lsblk -no PKNAME "$TIER_NVME"', self.t)
        self.assertIn('[ -r "/sys/block/$(basename "${TIER_NVME:-none}")/stat" ] ||', self.t)

    def test_the_unit_and_the_logs_are_its_own(self):
        self.assertIn("--unit=rlkv-t254-${ARM}", self.t)
        self.assertIn("LOG=logs/t254_second_ssd_${SUFFIX}${PHASE}_chain.log", self.t)
        self.assertNotIn("t253", self.t)

    def test_bash_parses_both_scripts(self):
        for p in (RUNNER, LAUNCHER):
            self.assertEqual(subprocess.run(["bash", "-n", p], capture_output=True).returncode, 0, p)


class ThePathGuard(unittest.TestCase):
    """k2_safe / k2_clear, run for real against a temp directory standing in for K2_ROOT."""

    def setUp(self):
        self.d = os.path.realpath(tempfile.mkdtemp(prefix="t254_guard_"))
        self.root = os.path.join(self.d, "kingston_tier")
        os.makedirs(os.path.join(self.root, "ssd_tier", "cotenant"))
        os.makedirs(os.path.join(self.d, "outside"))
        for p in ("kingston_tier/ssd_tier/a", "kingston_tier/ssd_tier/cotenant/b", "outside/keep", "kingston_tier/top"):
            open(os.path.join(self.d, p), "w").write("x")
        os.symlink(os.path.join(self.d, "outside"), os.path.join(self.root, "link"))
        t = _read(RUNNER)
        self.pre = f'K2_ROOT={self.root}; say() {{ echo "$*"; }}\n{_fn(t, "k2_safe")}\n{_fn(t, "k2_clear")}\n'

    def tearDown(self):
        shutil.rmtree(self.d, ignore_errors=True)

    def safe(self, path):
        return _bash(self.pre + f'k2_safe "{path}" && echo YES || echo NO', self.d).stdout.strip()

    def test_a_real_directory_below_the_root_is_accepted(self):
        self.assertEqual(self.safe(self.root + "/ssd_tier"), "YES")

    def test_everything_else_is_refused(self):
        for p in (self.root, self.root + "/", self.d, self.d + "/outside", "/", "/home/alisher", self.root + "/link",
                  self.root + "/ssd_tier/../../outside", self.root + "/missing", self.root + "//ssd_tier", "", self.root + "/top",
                  os.path.join(REPO, "data", "ssd_tier"), "/mnt/tier/ssd_tier"):
            self.assertEqual(self.safe(p), "NO", p)

    def test_the_clear_empties_only_the_directory_named(self):
        r = _bash(self.pre + f'k2_clear "{self.root}/ssd_tier"; echo rc=$?', self.d)
        self.assertIn("rc=0", r.stdout)
        self.assertEqual(os.listdir(os.path.join(self.root, "ssd_tier")), [])
        self.assertTrue(os.path.isdir(os.path.join(self.root, "ssd_tier")))
        self.assertTrue(os.path.exists(os.path.join(self.d, "outside", "keep")))
        self.assertTrue(os.path.exists(os.path.join(self.root, "top")))

    def test_a_refused_clear_deletes_nothing_and_says_so(self):
        for p in (self.root + "/link", self.d + "/outside", self.root):
            r = _bash(self.pre + f'k2_clear "{p}"; echo rc=$?', self.d)
            self.assertIn("rc=1", r.stdout)
            self.assertIn("REFUSED to clear", r.stdout)
        self.assertTrue(os.path.exists(os.path.join(self.d, "outside", "keep")))
        self.assertTrue(os.path.exists(os.path.join(self.root, "ssd_tier", "a")))

    def test_a_symlinked_root_is_refused(self):
        os.symlink(self.root, os.path.join(self.d, "alias"))
        pre = self.pre.replace(f"K2_ROOT={self.root}", f"K2_ROOT={self.d}/alias")
        self.assertEqual(_bash(pre + f'k2_safe "{self.d}/alias/ssd_tier" && echo YES || echo NO', self.d).stdout.strip(), "NO")


class TheWindowAndTheWord(unittest.TestCase):
    def setUp(self):
        self.t = _read(RUNNER)
        self.fn = _fn(self.t, "k2_window")

    def win(self, window, now, minutes=60):
        env = {"K2_NOW": str(int(time.mktime(time.strptime(now, "%Y-%m-%d %H:%M"))))}
        if window is not None:
            env["RLKV_T254_WINDOW"] = window
        return _bash(self.fn + f"\nk2_window {minutes}", REPO, env).stdout.strip()

    def test_unset_or_malformed_is_bad(self):
        for w in (None, "", "tonight", "2026-11-16 22:00", "2026-11-17 06:00|2026-11-16 22:00", "x|y"):
            self.assertEqual(self.win(w, "2026-11-16 23:00"), "BAD", w)

    def test_early_open_closed(self):
        w = "2026-11-16 22:00|2026-11-17 06:00"
        self.assertEqual(self.win(w, "2026-11-16 21:59"), "EARLY")
        self.assertEqual(self.win(w, "2026-11-16 22:00"), "OPEN")
        self.assertEqual(self.win(w, "2026-11-17 05:00"), "OPEN")
        self.assertEqual(self.win(w, "2026-11-17 05:01"), "CLOSED")      # an arm of 60 minutes would end after the window
        self.assertEqual(self.win(w, "2026-11-17 07:00"), "CLOSED")

    def test_the_launcher_carries_the_same_function(self):
        body = lambda f: f.split("\n", 1)[1]  # noqa: E731
        self.assertEqual(body(_fn(_read(LAUNCHER), "window")), body(self.fn))

    def test_no_arm_starts_outside_the_window_or_under_the_hold(self):
        la = self.t[self.t.index("lm_arm() {"):self.t.index("lm_run() {")]
        self.assertLess(la.index('[ "$(k2_window "$K2_ARM_MIN")" = OPEN ] ||'), la.index("k2_clear"))
        self.assertIn("[ -f logs/.t254_window_closed ] || [ -f logs/T254_HOLD ] && {", self.t)

    def _run(self, go, env):
        d = tempfile.mkdtemp(prefix="t254_word_")
        try:
            os.makedirs(os.path.join(d, "logs")); os.makedirs(os.path.join(d, "scripts"))
            shutil.copy(RUNNER, os.path.join(d, "scripts"))
            if go:
                open(os.path.join(d, "logs", "T254_GO"), "w").close()
            r = _bash("bash scripts/t254_second_ssd_llama31.sh llama31 zz forward", d, env)
            return r.returncode, r.stdout, sorted(os.listdir(os.path.join(d, "logs")))
        finally:
            shutil.rmtree(d, ignore_errors=True)

    def test_it_refuses_without_the_users_word_and_touches_nothing(self):
        rc, out, left = self._run(False, {"RLKV_T254_WINDOW": "2020-01-01 00:00|2099-01-01 00:00"})
        self.assertEqual(rc, 3)
        self.assertIn("logs/T254_GO is absent", out)
        self.assertEqual(left, [])                                       # no lock, no log

    def test_it_refuses_without_an_open_window_and_touches_nothing(self):
        for env, word in (({}, "BAD"), ({"RLKV_T254_WINDOW": "2020-01-01 00:00|2020-01-02 00:00"}, "CLOSED"),
                          ({"RLKV_T254_WINDOW": "2098-01-01 00:00|2099-01-01 00:00"}, "EARLY")):
            rc, out, left = self._run(True, env)
            self.assertEqual(rc, 3, env)
            self.assertIn(f"is {word}", out)
            self.assertEqual(left, ["T254_GO"])


class TheFreeSpaceGuard(unittest.TestCase):
    """k2_guard, run for real in a temp directory with a stand-in driver and writer; the client's kill line is replaced (it would
    end a live run's client on this box)."""

    def _guard(self, free):
        t = _read(RUNNER)
        g = _fn(t, "k2_guard")
        kill = 'pkill -TERM -f "bench_cl""ient.py"'
        self.assertEqual(g.count(kill), 1)
        self.assertEqual(g.count("while sleep 10; do"), 1)
        g = g.replace(kill, "echo CLIENT_ENDED > logs/client_ended").replace("while sleep 10; do", "while sleep 0.2; do")
        d = tempfile.mkdtemp(prefix="t254_fsg_")
        os.makedirs(os.path.join(d, "logs"))
        script = (f'K2_MIN_FREE_GB=100; say() {{ echo "$*" >> logs/said; }}; k2_free() {{ echo {free}; }}\n{_fn(t, "k2_tree")}\n{g}\n'
                  '( trap "echo DRIVER_TERM > logs/driver_term; exit 0" TERM; sleep 300 & echo $! > logs/writer_pid; wait ) & D=$!\n'
                  'echo $D > logs/.t254_ct_pid_armx; sleep 0.5\n'
                  'k2_guard armx & G=$!; sleep 1.5; kill $G 2>/dev/null; W=$(cat logs/writer_pid)\n'
                  'kill -0 $W 2>/dev/null && echo WRITER_ALIVE || echo WRITER_DEAD; kill $W $D 2>/dev/null; true')
        try:
            r = _bash(script, d)
            return r.stdout, {f: _read(os.path.join(d, "logs", f)) for f in os.listdir(os.path.join(d, "logs"))}
        finally:
            shutil.rmtree(d, ignore_errors=True)

    def test_below_the_floor_it_stops_the_writer_and_the_client_and_holds(self):
        out, logs = self._guard(99)
        self.assertIn("WRITER_DEAD", out)
        self.assertIn("driver_term", logs)                               # the driver was asked to end (it empties its directory)
        self.assertIn("client_ended", logs)
        self.assertIn(".effect_fail_armx", logs)                         # the arm is not banked
        self.assertIn("T254_HOLD", logs)
        self.assertIn("T254_LOW_SPACE armx", logs["ARM_ALERT"])
        self.assertIn("FREE-SPACE GUARD on armx: / has 99G free, below 100G", logs["said"])

    def test_at_the_floor_or_above_it_does_nothing(self):
        out, logs = self._guard(100)
        self.assertIn("WRITER_ALIVE", out)
        for f in ("ARM_ALERT", "T254_HOLD", ".effect_fail_armx", "client_ended", "said"):
            self.assertNotIn(f, logs)


class TheLauncher(unittest.TestCase):
    def setUp(self):
        self.t = _read(LAUNCHER)

    def test_it_follows_t249_and_not_t247(self):
        self.assertIn("PRED=T249; PREDLOG=logs/t249_launch.log", self.t)
        self.assertIn('-ge 1 ]; do sleep 60; done', self.t)              # a marker already there counts
        code = "\n".join(l for l in self.t.split("\n") if not l.startswith("#"))
        self.assertNotIn("T247", code)
        self.assertNotIn("t247", code)

    def test_it_holds_unless_the_go_file_exists(self):
        self.assertIn("[ -f logs/T254_GO ] || touch logs/T254_HOLD", self.t)
        self.assertIn("while [ -f logs/T254_HOLD ]; do", self.t)
        self.assertIn('[ -f logs/T254_GO ] || stop "logs/T254_GO is absent', self.t)

    def test_it_refuses_a_missing_window_waits_for_an_early_one_and_rechecks_after_the_gate(self):
        self.assertIn('[ "$(window 60)" = BAD ] && stop', self.t)
        self.assertIn('while [ "$(window 60)" = EARLY ]; do', self.t)
        self.assertGreater(self.t.rindex('[ "$(window 60)" = OPEN ] || stop'), self.t.index('tools/chain_gate.sh "$RUNNER"'))

    def test_it_checks_the_kingston_and_deletes_nothing(self):
        self.assertIn('= kingston ] || stop', self.t)
        self.assertIn("-ge 650 ] || stop", self.t)
        self.assertIn('[ "$KCW" = 0 ] || stop', self.t)
        code = "\n".join(l for l in self.t.split("\n") if not l.startswith("#"))
        for bad in ("-delete", "rm -rf", "rm -r ", "fstrim", "RLKV_GATE_SKIP", "RLKV_ALLOW"):
            self.assertNotIn(bad, code)
        self.assertEqual(re.findall(r"\brm -f (\S+)", code), ["logs/T254_HOLD;"])

    def test_it_ends_without_releasing_or_starting_any_other_task(self):
        """The user, 11-15: "don't start any tasks yet. we will discuss what to run next" -- after T254 nothing starts."""
        code = "\n".join(l for l in self.t.split("\n") if not l.startswith("#"))
        for f in re.findall(r"logs/(T\d+_[A-Z]+)", code):
            self.assertTrue(f.startswith("T254_"), f)                    # it touches no other task's hold or go file
        self.assertEqual(sorted(set(re.findall(r"scripts/[a-z0-9_]+\.sh", code))), ["scripts/t254_second_ssd_llama31.sh"])
        self.assertNotIn("launcher_watchdog", code)
        self.assertNotIn("exec ", code)
        self.assertTrue(code.rstrip().endswith("exit $RC_ALL"))
        for d in ("scripts", "tools"):                                   # and nothing waits for its marker
            for f in os.listdir(os.path.join(REPO, d)):
                p = os.path.join(REPO, d, f)
                # 11-15 ~20:00, the user's later word: "just make it the task 7, and task 6 will be busy CPU task" -- T256's launcher (and
                # only it) may wait for T254's marker; it is held on its own go file
                if os.path.isfile(p) and f.endswith((".sh", ".py")) and f not in ("gated_t254_launch.sh", "t254_second_ssd_llama31.sh", "analyze_heavy_writer_second_ssd.py", "gated_t256_launch.sh"):
                    self.assertNotIn("t254_launch.log", _read(p), f)
                    self.assertNotIn("T254 FINISHED", _read(p), f)
                    self.assertNotIn("T254 COMPLETE", _read(p), f)

    def test_one_session_by_default_and_unused_names(self):
        self.assertIn('"${RLKV_T254_SESSIONS:-llama31 k8 forward}"', self.t)
        self.assertEqual(K.SESSIONS, ("lm_k8",))
        self.assertEqual(K.ALL_SESSIONS, ("lm_k8", "lm_l2", "lm_l3"))
        for f in os.listdir(os.path.join(REPO, "results", "prefetch_ceiling")):   # survives its own run: a file with these names is the Kingston's
            if f.startswith(K.ALL_SESSIONS) and f.endswith("_s16b4.json"):
                self.assertEqual(K.tier_of(f[:-5], REPO)[0], "kingston", f)

    def test_no_auto_start_list_names_it(self):
        self.assertNotEqual(os.path.basename(LAUNCHER), "t254_launch.sh")
        wd = _read(os.path.join(REPO, "tools", "launcher_watchdog.sh"))
        self.assertNotIn("t254", wd.lower())


def _arm(mean, seed, bad=(), secs=(200, 200)):
    rng = random.Random(seed)
    by = {i: mean + rng.gauss(0, 1.0) for i in range(1000)}
    return {"arm": f"lm_k8v{seed}_s16b4", "by": by, "whole": sum(by.values()) / 1000, "bad": list(bad), "writer": {"ok": True, "secs": list(secs)}}


def _session(n=18.5, a=21.5, e=22.0, x=15.5, q=16.0, j=15.0, bad=None):
    bad = bad or {}
    s = {k: _arm(m, i + 1, bad.get(k, ())) for i, (k, m) in enumerate((("n", n), ("a", a), ("e", e), ("x", x), ("q", q), ("j", j)))}
    for k in s:
        s[k]["arm"] = f"lm_k8v{k}_s16b4"
    return s


def _ref(s, w=2000, r=3000, **over):
    return {v["arm"]: over.get(k, (w, r)) for k, v in s.items()}


def _th(s, t1=300, t2=0, **over):
    return {v["arm"]: over.get(k, (t1, t2, 3, 0)) for k, v in s.items()}


class TheReading(unittest.TestCase):
    def read(self, s, ref=None, th=None):
        return K.reading({"lm_k8": s}, {"lm_k8": _ref(s) if ref is None else ref}, {"lm_k8": _th(s) if th is None else th})

    def test_a_pair_throttled_unequally_is_not_read(self):
        s = _session()
        r = self.read(s, th=_th(s, q=(430, 0, 5, 0)))                    # q: 130 s more than x and j -- q - x and j - q are not read
        self.assertEqual(set(r["throttle_unread"]["lm_k8"]), {"qx", "jq"})
        self.assertEqual(r["outcome"], "TOO UNSTABLE TO READ")           # j - q is a bar's pair
        self.assertNotIn("lm_k8", r["diffs"]["jq"]["per"])
        self.assertIn("lm_k8", r["diffs"]["xn"]["per"])
        r = self.read(s, th=_th(s, q=(420, 0, 5, 0)))                    # 120 s: at the bound, read
        self.assertEqual(r["outcome"], "ORDER HOLDS")
        r = self.read(s, th=_th(s, n=(239, 61, 3, 1)))                   # the same total, 61 s of it in T2
        self.assertEqual(set(r["throttle_unread"]["lm_k8"]), {"xn"})
        self.assertEqual(r["outcome"], "TOO UNSTABLE TO READ")
        self.assertEqual((K.THROTTLE_S, K.THROTTLE_T2_S), (120, 60))

    def test_a_missing_throttling_stamp_is_not_assumed_equal(self):
        s = _session()
        th = _th(s); del th[s["e"]["arm"]]
        r = self.read(s, th=th)
        self.assertEqual(r["throttle_unread"]["lm_k8"], {"xe": "a throttling stamp is missing"})
        self.assertEqual(r["outcome"], "TOO UNSTABLE TO READ")
        self.assertEqual(K.reading({"lm_k8": s}, {"lm_k8": _ref(s)})["outcome"], "TOO UNSTABLE TO READ")   # no stamps at all

    def test_the_stamps_are_parsed_per_arm_and_a_retry_takes_the_last(self):
        d = tempfile.mkdtemp(prefix="t254_therm_")
        try:
            os.makedirs(os.path.join(d, "logs"))
            with open(os.path.join(d, "logs", "t254_second_ssd_k8llama31_chain.log"), "w") as fh:
                fh.write("10:00:00   K2 THERMAL lm_k8vx_s16b4 before: t1_s=100 t2_s=10 t1_n=5 t2_n=1 warn_s=237 sensor2_c=80\n"
                         "10:05:00   K2 THERMAL lm_k8vx_s16b4 before: t1_s=1000 t2_s=20 t1_n=6 t2_n=1 warn_s=237 sensor2_c=80\n"
                         "10:25:00   K2 THERMAL lm_k8vx_s16b4 after: t1_s=1400 t2_s=50 t1_n=9 t2_n=2 warn_s=237 sensor2_c=89\n"
                         "10:30:00   K2 THERMAL lm_k8vn_s16b4 before: t1_s=1400 t2_s=50 t1_n=9 t2_n=2 warn_s=237 sensor2_c=80\n")
            self.assertEqual(K.throttling("lm_k8", d), {"lm_k8vx_s16b4": (400, 30, 3, 1)})
        finally:
            shutil.rmtree(d, ignore_errors=True)

    def test_order_holds_when_the_crucials_order_repeats(self):
        r = self.read(_session())
        self.assertEqual((r["K1"], r["K2"], r["outcome"]), ("HOLDS", "HOLDS", "ORDER HOLDS"))
        self.assertEqual(r["K3"], ("AHEAD", "AHEAD"))
        self.assertEqual(r["order"], "j < x < q < n < a < e")

    def test_level_decision_2_still_holds_the_order(self):
        r = self.read(_session(j=15.5, q=15.5))
        self.assertEqual(r["K3"], ("LEVEL", "LEVEL"))
        self.assertEqual(r["outcome"], "ORDER HOLDS")

    def test_decision_2_behind_is_said(self):
        r = self.read(_session(j=16.5))
        self.assertEqual(r["K3"][0], "BEHIND")
        self.assertEqual(r["outcome"], "DECISION 1 HOLDS, DECISION 2 DOES NOT")

    def test_decision_1_behind_a_fixed_policy_does_not_carry(self):
        self.assertEqual(self.read(_session(a=14.0))["outcome"], "DECISION 1 DOES NOT CARRY")
        self.assertEqual(self.read(_session(n=14.0))["outcome"], "DECISION 1 DOES NOT CARRY")

    def test_inside_the_noise_is_inconclusive(self):
        r = self.read(_session(a=15.5))
        self.assertEqual((r["K1"], r["outcome"]), ("FAILS", "INCONCLUSIVE"))
        self.assertEqual(self.read(_session(e=15.5))["outcome"], "INCONCLUSIVE")

    def test_an_unstable_drive_is_not_read(self):
        s = _session()
        r = self.read(s, _ref(s, j=(1200, 3000)))                        # 2000 / 1200 = 1.67 x in write speed
        self.assertEqual(r["outcome"], "TOO UNSTABLE TO READ")
        self.assertIsNone(r["K1"])
        self.assertIn("write speed ranged 1200-2000", r["unstable"]["lm_k8"])
        self.assertEqual(self.read(s, _ref(s, a=(2000, 1900)))["outcome"], "TOO UNSTABLE TO READ")   # read speed
        self.assertEqual(self.read(s, _ref(s, a=(1400, 2100)))["outcome"], "ORDER HOLDS")            # 1.43 x and 1.43 x: inside
        self.assertEqual(K.REF_SPREAD, 1.5)

    def test_a_missing_reference_is_unstable_not_assumed_fine(self):
        s = _session()
        ref = _ref(s); del ref[s["q"]["arm"]]
        self.assertEqual(self.read(s, ref)["outcome"], "TOO UNSTABLE TO READ")

    def test_running_until_all_six_arms_are_there(self):
        s = _session(); del s["j"]
        self.assertEqual(self.read(s)["outcome"], "RUNNING")
        self.assertEqual(K.reading({}, {})["outcome"], "RUNNING")

    def test_an_arm_that_fails_a_check_is_not_read(self):
        r = self.read(_session(bad={"q": ("the writer: writer 2 had to wait for writer 1 (OVERLAP)",)}))
        self.assertEqual(r["outcome"], "INCONCLUSIVE")
        self.assertIsNone(r["order"])
        self.assertIn("OVERLAP", r["not_read"][0])
        self.assertNotIn("lm_k8", r["diffs"]["qx"]["per"])

    def test_three_sessions_need_the_sign_in_each(self):
        ss = {p: _session() for p in K.ALL_SESSIONS}
        refs = {p: _ref(s) for p, s in ss.items()}
        th = {p: _th(s) for p, s in ss.items()}
        self.assertEqual(K.reading(ss, refs, th, want=K.ALL_SESSIONS)["outcome"], "ORDER HOLDS")
        ss["lm_l2"] = _session(a=15.2)                                   # x behind always-load in one session
        self.assertEqual(K.reading(ss, refs, th, want=K.ALL_SESSIONS)["K1"], "FAILS")
        self.assertEqual(K.reading(ss, refs, th, want=K.ALL_SESSIONS[:1])["outcome"], "ORDER HOLDS")

    def test_the_pinned_bytes_are_read_in_t249s_form(self):
        self.assertIsNone(K.pinned_bad(2 << 30, 2 << 30))
        self.assertIsNone(K.pinned_bad(1, 2 << 30))
        for peak in (None, 0, (2 << 30) + 1):
            self.assertIn("registered above 0 and at most", K.pinned_bad(peak, 2 << 30))


class TheDriveStamp(unittest.TestCase):
    """An arm whose result is stamped with another drive is NOT READ -- a Kingston arm can never pair with a Crucial one."""

    def _root(self, drive, serial):
        d = tempfile.mkdtemp(prefix="t254_stamp_")
        os.makedirs(os.path.join(d, "results", "prefetch_ceiling")); os.makedirs(os.path.join(d, "logs"))
        res = [{"index": i, "ttft": 1.0 + i % 7 / 10} for i in range(60)]
        json.dump({"summary": {"provenance": {"tier": {"drive": drive, "serial": serial}}}, "results": res},
                  open(os.path.join(d, "results", "prefetch_ceiling", "lm_zzvx_s16b4.json"), "w"))
        return d

    def test_the_stamp_is_read_from_the_result(self):
        d = self._root("crucial", "22333AE0D6F7")
        try:
            self.assertEqual(K.tier_of("lm_zzvx_s16b4", d), ("crucial", "22333AE0D6F7"))
            self.assertEqual(K.tier_of("lm_zzvn_s16b4", d), (None, None))
        finally:
            shutil.rmtree(d, ignore_errors=True)

    def test_a_crucial_arm_is_refused_and_the_borrowed_reader_is_restored(self):
        d = self._root("crucial", "22333AE0D6F7")
        keep = (K.TH.A.LETTER, dict(K.TH.PINNED))
        try:
            s = K.session("lm_zz", d)
            self.assertIn("stamped with drive crucial serial 22333AE0D6F7, registered kingston 50026B7686498AE0", s["x"]["bad"])
            self.assertEqual((K.TH.A.LETTER, dict(K.TH.PINNED)), keep)
        finally:
            shutil.rmtree(d, ignore_errors=True)

    def test_a_stamp_without_a_serial_takes_the_serial_the_runner_logged(self):
        # 11-15, arm n of k8: the client's stamp is {dir, device, model, drive, mount, ...} -- no serial; the reader refused the arm
        d = tempfile.mkdtemp(prefix="t254_serial_"); self.addCleanup(shutil.rmtree, d, True)
        os.makedirs(os.path.join(d, "logs")); os.makedirs(os.path.join(d, "results", "prefetch_ceiling"))
        with open(os.path.join(d, "results", "prefetch_ceiling", "lm_k8vn_s16b4.json"), "w") as fh:
            json.dump({"summary": {"provenance": {"tier": {"drive": "kingston", "model": "KINGSTON SFYRD2000G"}}}}, fh)
        self.assertEqual(K.tier_of("lm_k8vn_s16b4", d), ("kingston", None))
        self.assertIsNone(K.logged_serial("lm_k8", d))
        with open(os.path.join(d, "logs", "t254_second_ssd_k8llama31_chain.log"), "w") as fh:
            fh.write("18:03:06 substrate PRE-REGISTERED (Kingston, the system disk): TIER_DIR='x' on /dev/nvme0n1p2 rw, 762G free; serial %s; window w\n" % K.SERIAL)
        self.assertEqual(K.logged_serial("lm_k8", d), K.SERIAL)
        with open(os.path.join(d, "logs", "t254_second_ssd_k8llama31_chain.log"), "w") as fh:
            fh.write("18:03:06 substrate PRE-REGISTERED (Kingston, the system disk): TIER_DIR='x'; serial 22333AE0D6F7; window w\n")
        self.assertNotEqual(K.logged_serial("lm_k8", d), K.SERIAL)

    def test_a_kingston_arm_with_the_registered_serial_carries_no_stamp_line(self):
        d = self._root("kingston", K.SERIAL)
        try:
            self.assertFalse([b for b in K.session("lm_zz", d)["x"]["bad"] if "stamped" in b])
        finally:
            shutil.rmtree(d, ignore_errors=True)
        d = self._root("kingston", "OTHERSERIAL")
        try:
            self.assertTrue([b for b in K.session("lm_zz", d)["x"]["bad"] if "stamped" in b])
        finally:
            shutil.rmtree(d, ignore_errors=True)


def _dec(i, p, rs, off=""):
    return f"(EngineCore pid=1) RLKV-DEC req=cmpl-rlkv{i:06d}-0-abcd L=6761 gpu=0 hits=3328 hC=0 hS=13 p_us={p} rC_mbps=0 rS_mbps={rs} waitS_ms=0{off}\n"


class TheEstimatesConstant(unittest.TestCase):
    """T245's procedure (T225's rule), repeated on this drive: the medians over the first 250 requests of a decision-1 arm."""

    def _root(self, x_rs=(3000, 3100, 3200), e_p=243, e_rs=3100, n=120):
        d = tempfile.mkdtemp(prefix="t254_offc_")
        os.makedirs(os.path.join(d, "logs")); os.makedirs(os.path.join(d, "results", "prefetch_ceiling"))
        with open(os.path.join(d, "logs", "serve_lmcache_lm_k8vx_s16b4.log"), "w") as fh:
            for i in range(n):
                fh.write(_dec(i, 240 + i % 7, x_rs[i % len(x_rs)]))
            for i in range(250, 400):
                fh.write(_dec(i, 400, 50))                               # the other job writes: not part of the fit
        with open(os.path.join(d, "logs", "serve_lmcache_lm_k8ve_s16b4.log"), "w") as fh:
            fh.write("RLKV: SCHED RULE ACTIVE\nRLKV: SCHED OFFLINE ESTIMATE ACTIVE\n")
            for i in range(60):
                fh.write(_dec(i, e_p, e_rs, " off=1"))
        res = [{"index": i, "ttft": 1.0 + i % 7 / 10} for i in range(60)]
        for k in "xe":
            with open(os.path.join(d, "results", "prefetch_ceiling", f"lm_k8v{k}_s16b4.json"), "w") as fh:
                json.dump({"summary": {"provenance": {"tier": {"drive": "kingston", "serial": K.SERIAL}}}, "results": res}, fh)
        return d

    def test_the_quiet_part_only_and_the_models_p(self):
        d = self._root()
        try:
            self.assertEqual(K.offc("lm_k8vx_s16b4", d), (243, 3100))
            self.assertEqual(K.offc_env("lm_k8vx_s16b4", d), "RLKV_SCHED_OFFLINE_P_US=243 RLKV_SCHED_OFFLINE_RS_MBPS=3100")
            self.assertEqual(K.offc_env("lm_k8vn_s16b4", d), "NONE")
        finally:
            shutil.rmtree(d, ignore_errors=True)

    def test_too_few_decisions_give_none(self):
        d = self._root(n=20)
        try:
            self.assertIsNone(K.offc("lm_k8vx_s16b4", d))
            self.assertTrue([b for b in K.session("lm_k8", d)["e"]["bad"] if "no read constant can be measured" in b])
        finally:
            shutil.rmtree(d, ignore_errors=True)

    def test_an_estimate_priced_with_another_drives_constant_is_not_read(self):
        d = self._root(e_rs=2198)                                        # the Crucial's
        try:
            bad = K.session("lm_k8", d)["e"]["bad"]
            self.assertTrue([b for b in bad if "priced with p [243] us, R_S [2198] MB/s; registered 243 us and this drive's 3100 MB/s" in b], bad)
        finally:
            shutil.rmtree(d, ignore_errors=True)
        d = self._root(e_p=250)
        try:
            self.assertTrue([b for b in K.session("lm_k8", d)["e"]["bad"] if "priced with p [250]" in b])
        finally:
            shutil.rmtree(d, ignore_errors=True)

    def test_an_estimate_priced_with_this_drives_constant_passes_that_check(self):
        d = self._root()
        try:
            self.assertFalse([b for b in K.session("lm_k8", d)["e"]["bad"] if "priced with" in b or "read constant" in b])
        finally:
            shutil.rmtree(d, ignore_errors=True)

    def test_the_procedure_reproduces_t245s_constants_on_the_crucial(self):
        if not os.path.exists(os.path.join(REPO, "logs", "serve_lmcache_lm_i5vx_s16b4.log")):
            self.skipTest("the Crucial's first session's log is not here")
        self.assertEqual(K.offc("lm_i5vx_s16b4", REPO), (243, 2198))

    def test_the_command_line_prints_the_variables_or_none(self):
        r = subprocess.run([sys.executable, os.path.join(REPO, "tools", "analyze_heavy_writer_second_ssd.py"), "--offc", "lm_zz_no_such_arm"], capture_output=True, text=True)
        self.assertEqual((r.stdout.strip(), r.returncode), ("NONE", 1))


class TheRegistration(unittest.TestCase):
    def test_the_registration_is_in_the_docstring_and_the_note(self):
        note = _read(NOTE)
        for phrase in ("K1", "K2", "K3", "TOO UNSTABLE TO READ", "ORDER HOLDS", "DECISION 1 DOES NOT CARRY", "DECISION 1 HOLDS, DECISION 2 DOES NOT",
                       "INCONCLUSIVE", "1.5", "243", "first 250", "not a fair baseline", "1,746,012", "303,689", "120 s", "60 s", "2,198", "kingston_tier", "RLKV_T254_WINDOW", "logs/T254_GO", "data/ssd_tier"):
            self.assertIn(phrase, note, phrase)
            if phrase not in ("logs/T254_GO", "RLKV_T254_WINDOW", "data/ssd_tier"):
                self.assertIn(phrase, K.__doc__, phrase)
        self.assertIn("HELD", K.REGISTRATION)

    def test_the_crucials_order_in_the_registration_is_what_its_files_say(self):
        c = K.crucial_order(REPO)
        if c is None:
            self.skipTest("the Crucial's reference files are not all on this tree")
        self.assertEqual(K.order(c), "j < x < q < n < a < e")
        self.assertIn("j < x < q < n < a < e", K.__doc__)

    def test_the_queue_row(self):
        q = json.loads(_read(os.path.join(REPO, "data", "task_queue.json")))
        rows = q["tasks"] if isinstance(q, dict) else q
        row = next(r for r in rows if r["id"] == "T254")
        self.assertLessEqual(len(row["status"]), 60)
        # 11-15: "held" at the build; "next" once the user gave the go, then "running" and "done" -- the test must survive its own run
        self.assertRegex(row["status"], r"^(held|next|running|done)")
        self.assertIn("scripts/t254_second_ssd_llama31.sh", row["runner"])
        self.assertIn("ORDER HOLDS", row["passes_if"])
        t247 = next(r for r in rows if r["id"] == "T247")
        if not str(t247["status"]).startswith("done") and not str(row["status"]).startswith("done"):
            self.assertLess(row["order"], t247["order"])                 # the user, 11-15: T254 before T247, which stays held


if __name__ == "__main__":
    unittest.main()
