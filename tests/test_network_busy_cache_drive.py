"""The network tier with the cache server's drive busy (12-15; docs/notes/network_busy_cache_drive_2026-12-15.md): the co-tenant
driver's letter y (the middle link steadily busy AND the writer) and its writer knobs, the drive guard's watch-only mode, the
drive-store runner's RLKV_T282_SCHEDULE=ssd (q,t,q,s,q,y,q,s,q,y; its pilot q,s,q,y of arm so), the reader's drive-busy phase types,
checks and summaries, the launcher, and the documents.

Pinned here, and why:
  * THE DRIVER: y starts the writer and tells the traffic agent "on N"; s in a twin schedule is the writer alone; N writers are one
    start, each in its own folder, and one that stops by itself stops them all (the cap); the folder, the budget a start and the
    rate come through the environment, because stage 3's library starts the driver with /tmp and 0 GB; with none of that set, an
    old schedule's writer command and lines are what they were;
  * THE GUARD'S WATCH-ONLY MODE: it marks and says every sample that would have stopped the arm, and stops nothing;
  * THE RUNNER: the ssd schedule refuses without the writer level, the tier drive's name, and (the full session) the guard's
    thresholds and the writer's rate -- before anything is loaded; the tier drive's identity is checked before anything touches the
    drive; the writer's folder is its own and is cleared only of the writer's files; the room counts every writer; the writer stays
    off the cache server's cores; RLKV_SSD_DIR names the store so the start stamp names the drive; the pilot is arm so alone with a
    guard that only watches; the other schedules start no writer;
  * THE READER: the session by its phase types; so - s and eo - e over the drive-busy and the link + drive phases together; the
    checks of the writer, the own rate's banner and the start stamp; the pilot's three conditions;
  * THE LAUNCHER runs the full session only on this registration reading BINDING, the pilot before, and every named cell unused.
Nothing here starts an engine, a GPU job, iperf or the real writer, or touches /mnt/tier: the writer is a fake script, the tier root
a directory under /tmp, the drive's identity a fake registry and a fake lsblk. Session names are ones no run banks (lm_zx..., zz...).
The tests must stay green after the experiment has run: the registration may read DRAFT or BINDING."""
import csv
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools")); sys.path.insert(0, os.path.join(REPO, "tests"))
import _paths  # noqa: E402,F401
import analyze_network_preload as R  # noqa: E402
import kv_drive_guard as G  # noqa: E402
import test_kv_drive_guard as KG  # noqa: E402
import test_network_cpu_busy_phases as CB  # noqa: E402

NT = os.path.join(REPO, "experiments", "network_tier")
RUNNER, LAUNCHER, DRIVER = CB.RUNNER, CB.LAUNCHER, CB.DRIVER
NOTE = os.path.join(REPO, "docs", "notes", "network_busy_cache_drive_2026-12-15.md")
CLEAN_ENV = CB.CLEAN_ENV
read, write, bash = CB.read, CB.write, CB.bash
SCHEDULE, PILOT = "q,t,q,s,q,y,q,s,q,y", "q,s,q,y"
HAVE_LM = os.path.exists(os.path.join(REPO, ".venv_lmcache", "bin", "python3"))
GUARD_ENV = {"RLKV_KV_GUARD_SLOW_READ_MS": "2000", "RLKV_KV_GUARD_SLOW_K": "3", "RLKV_KV_GUARD_SLOW_N": "5", "RLKV_KV_GUARD_BACKLOG_BYTES": "8000000000",
             "RLKV_KV_GUARD_BACKLOG_M": "6"}
FAKE_WRITER = r'''#!/bin/bash
# a writer that writes nothing: it records its arguments, and on TERM prints the writer's last line; FAKE_CAP_DIR's writer stops by itself
echo "$*" >> "$FAKE_ARGS"
case " $* " in *" $FAKE_CAP_DIR "*) sleep 1; echo "DONE 5000000000 1 0 ''"; exit 0;; esac
trap 'echo "DONE 7000000000 0 0 '"''"'"; exit 0' TERM
while :; do sleep 0.2; done
'''


# ====================================================================================================== the driver's letter y
class TheDriversLinkAndDriveLetter(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="busydrive_drv_", dir="/tmp"); self.addCleanup(shutil.rmtree, self.tmp, True)
        self.fake = os.path.join(self.tmp, "fake_writer.sh"); write(self.fake, FAKE_WRITER, 0o755)
        self.job = os.path.join(self.tmp, "fake_job.sh"); write(self.job, "#!/bin/bash\nexec sleep 300\n", 0o755)
        self.feed = os.path.join(self.tmp, "feed.jsonl"); open(self.feed, "w").close()
        self.log = os.path.join(self.tmp, "cot.log"); self.cmd = os.path.join(self.tmp, "traffic.cmd"); self.args = os.path.join(self.tmp, "args")

    def run_driver(self, schedule, steps, env=None, pause=2.5, maxgb="1"):
        e = dict(CLEAN_ENV, RLKV_COTENANT_NETJOB=self.job, RLKV_COTENANT_CPUJOB=self.job, RLKV_COTENANT_WRITER=self.fake, FAKE_ARGS=self.args,
                 FAKE_CAP_DIR="none", RLKV_COTENANT_TWIN_CMD=self.cmd, RLKV_COTENANT_TWIN_STATUS=os.path.join(self.tmp, "traffic.status"),
                 RLKV_COTENANT_TWIN_FLOWS="3")
        e.update(env or {})
        p = subprocess.Popen(["bash", DRIVER, self.feed, self.log, os.path.join(self.tmp, "w"), schedule, "2", maxgb, "2"], env=e)
        seen = []
        try:
            time.sleep(2.0); seen.append(read(self.cmd).strip() if os.path.exists(self.cmd) else None)
            for rows in steps:
                with open(self.feed, "a") as fh:
                    fh.write("{}\n" * rows)
                time.sleep(pause); seen.append(read(self.cmd).strip() if os.path.exists(self.cmd) else None)
        finally:
            p.terminate(); p.wait(timeout=30)
        return read(self.log), seen

    def test_s_is_the_writer_alone_and_y_is_the_traffic_and_the_writer(self):
        log, seen = self.run_driver(PILOT, [2, 2, 2, 2])
        self.assertEqual(seen, ["off", "off", "off", "on 3", "off"])
        order = [r"SSD ON at feed 2 phase 1 \(writer pid \d+, up to 1 GB\)", r"DONE 7000000000 0 0 ''", r"SSD OFF at feed 4 phase 2 after \d+ s",
                 r"SSD ON at feed 6 phase 3 \(writer pid \d+, up to 1 GB\)", r"TWINNET ON at feed 6 phase 3 \(3 flows, steady\)",
                 r"SSD OFF at feed 8 phase 4 after \d+ s", r"TWINNET OFF at feed 8 phase 4", "DRIVER END"]
        pos = [re.search(o, log).start() if re.search(o, log) else -1 for o in order]
        self.assertNotIn(-1, pos, log); self.assertEqual(pos, sorted(pos), log)
        self.assertEqual(log.count("SSD ON"), 2); self.assertEqual(log.count("TWINNET ON"), 1)       # s is the writer alone
        self.assertNotIn("CPU ON", log); self.assertNotIn(" NET ON", log); self.assertNotIn("its cap", log)
        self.assertIn("twin_flows=3", log.splitlines()[0])

    def test_n_writers_are_one_start_each_in_its_own_folder_with_the_callers_folder_budget_and_rate(self):
        wd = os.path.join(self.tmp, "writer")
        log, _ = self.run_driver("q,s", [2], env={"RLKV_COTENANT_WRITERS": "3", "RLKV_COTENANT_WRITER_MBPS": "250", "RLKV_COTENANT_WRITER_DIR": wd,
                                                  "RLKV_COTENANT_WRITER_MAX_GB": "7"}, maxgb="0")
        first = log.splitlines()[0]
        self.assertRegex(first, rf"DRIVER START schedule=q,s phase_reqs=2 max_gb_per_start=7 cpu_workers=2 feed=\S+ dir={re.escape(wd)} writers=3 writer_mbps=250$")
        self.assertRegex(log, r"SSD ON at feed 2 phase 1 \(3 writers, pids \d+ \d+ \d+, up to 7 GB each\)")
        args = sorted(read(self.args).splitlines())
        self.assertEqual(len(args), 3)
        for i, a in enumerate(args, 1):
            self.assertRegex(a, rf"^--dir {re.escape(wd)}/w{i} --rate-mbps 250 --max-gb 7 --parent-pid \d+$")
        self.assertEqual(log.count("DONE 7000000000 0 0"), 3); self.assertIn("SSD OFF at feed 2 (the arm's end)", log)
        self.assertEqual(os.listdir(wd), [])                                                     # the driver's end clears the folder it was given

    def test_one_writer_that_stops_by_itself_stops_them_all_and_is_its_cap(self):
        wd = os.path.join(self.tmp, "writer")
        log, _ = self.run_driver("q,s", [2], env={"RLKV_COTENANT_WRITERS": "3", "RLKV_COTENANT_WRITER_DIR": wd, "FAKE_CAP_DIR": f"{wd}/w2"}, pause=4.0)
        self.assertRegex(log, r"WRITER STOPPED BY ITSELF at feed 2 phase 1 after \d+ s \(its cap\) -- not restarted in this phase")
        self.assertIn("SSD OFF at feed 2 phase 1 (its cap)", log)
        self.assertEqual(log.count("SSD ON"), 1, log); self.assertEqual(log.count("DONE "), 3, log)       # the other two stopped with it
        self.assertEqual(len(R.writer_starts(log)), 1); self.assertTrue(R.writer_starts(log)[0]["capped"])

    def test_with_none_of_it_set_an_old_schedules_writer_is_what_it_was(self):
        log, _ = self.run_driver("q,s", [2])
        self.assertRegex(log.splitlines()[0], r"^\d\d:\d\d:\d\d DRIVER START schedule=q,s phase_reqs=2 max_gb_per_start=1 cpu_workers=2 feed=\S+ dir=\S+$")
        self.assertRegex(log, r"SSD ON at feed 2 phase 1 \(writer pid \d+, up to 1 GB\)")
        self.assertRegex(read(self.args), rf"^--dir {re.escape(os.path.join(self.tmp, 'w'))} --rate-mbps max --max-gb 1 --parent-pid \d+\n$")
        self.assertNotIn("writers=", log); self.assertNotIn("TWINNET", log)
        d = read(DRIVER)
        self.assertIn('$WRITER --dir "$DIR" --rate-mbps "$WRATE" --max-gb "$MAXGB" --parent-pid $$ >> "$LOG" 2>&1 &', d)
        self.assertIn('say "SSD ON at feed $N phase $K (writer pid $WPID, up to $MAXGB GB)"', d)
        self.assertIn('NWR=${RLKV_COTENANT_WRITERS:-1}; WRATE=${RLKV_COTENANT_WRITER_MBPS:-max}', d)

    def test_bad_settings_and_letters_are_refused(self):
        w = os.path.join(self.tmp, "w")
        for env, sched, why in (({"RLKV_COTENANT_WRITERS": "0"}, "q,s", "RLKV_COTENANT_WRITERS must be a positive whole number, not '0'"),
                                ({"RLKV_COTENANT_WRITERS": "two"}, "q,s", "not 'two'"),
                                ({"RLKV_COTENANT_WRITER_MBPS": "fast"}, "q,s", "RLKV_COTENANT_WRITER_MBPS must be max or a positive whole number, not 'fast'"),
                                ({"RLKV_COTENANT_WRITER_MAX_GB": "lots"}, "q,s", "RLKV_COTENANT_WRITER_MAX_GB must be a whole number of GB, not 'lots'"),
                                ({"RLKV_COTENANT_WRITER_DIR": "/etc/rlkv"}, "q,s", "refusing writer dir '/etc/rlkv'"),
                                ({}, "q,z", "q, s, c, b, n, m, t, o, x, y")):
            r = subprocess.run(["bash", DRIVER, self.feed, self.log, w, sched], capture_output=True, text=True, env=dict(CLEAN_ENV, **env), timeout=30)
            self.assertEqual(r.returncode, 2, (env, r.stdout)); self.assertIn(why, r.stdout)
        d = read(DRIVER)
        self.assertIn("x) WANT_C=1;; y) WANT_W=1;; esac", d)


# ====================================================================================================== the guard's watch-only mode
class TheGuardWatchesOnly(unittest.TestCase):
    ARM = "lm_zxvso_s16b4"

    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="busydrive_guard_", dir="/tmp"); self.addCleanup(shutil.rmtree, self.root, True)
        os.makedirs(os.path.join(self.root, "logs")); self.proc = os.path.join(self.root, "proc"); os.makedirs(self.proc)
        self.killed = []

    def run_loop(self, replies, **kw):
        n = len(replies); clock = iter(range(0, 5 * (n + 2), 5)); left = iter([False] * n + [True])
        return G.watch(self.ARM, self.root, "127.0.0.1", 1, 5.0, root=self.root, th=dict(G.DEFAULTS), stats=KG.FakeServer(replies),
                       clock=lambda: float(next(clock)), sleep=lambda s: None, stopped=lambda: next(left), stat_path=None,
                       proc=self.proc, kill=lambda pid, sig: self.killed.append((pid, sig)), **kw)

    def lg(self, name):
        return os.path.join(self.root, "logs", name)

    def test_it_marks_and_says_every_sample_that_would_have_stopped_the_arm_and_stops_nothing(self):
        replies = [KG.reply(0)] + [KG.reply(i, read_ms=900.0) for i in range(1, 9)]
        self.assertIsNone(self.run_loop(replies, watch_only=True))
        with open(self.lg(f"kv_drive_guard_{self.ARM}.csv"), newline="") as fh:
            rows = list(csv.DictReader(fh))
        self.assertEqual([r["verdict"] for r in rows], ["ok", "ok", "ok", "STOP", "ok", "ok", "STOP", "ok", "ok"])
        log = read(self.lg("kv_drive_guard.log"))
        self.assertIn("-- WATCH ONLY: it stops nothing", log); self.assertEqual(log.count("watch only (--watch-only): would have stopped -- the slowest read"), 2)
        for f in ("DRIVE_HOLD", "ARM_ALERT", f"kv_drive_guard_{self.ARM}.abort", f".effect_fail_{self.ARM}", f".substrate_void_{self.ARM}"):
            self.assertFalse(os.path.exists(self.lg(f)), f)
        self.assertEqual(self.killed, [])
        self.assertIsNone(G.summary(self.ARM, self.root)["stopped"])

    def test_an_error_no_room_or_a_silent_server_still_stops_the_arm_while_it_only_watches(self):
        # 12-15 review: only the busy drive's own signs (slow reads, a growing backlog) are watched; an error, no room, a store not on
        # the drive or a silent server is not the pilot's treatment -- it stops the arm as without --watch-only
        for bad in ({"read_errors": 1, "last_error": "EIO"}, {"put_no_room": 1}, {"store": "memory"}):
            with self.subTest(bad=bad):
                shutil.rmtree(os.path.join(self.root, "logs")); os.makedirs(os.path.join(self.root, "logs"))
                replies = [KG.reply(0), KG.reply(1, read_ms=900.0), KG.reply(2, read_ms=900.0), KG.reply(3, **bad), KG.reply(4)]
                self.assertIsNotNone(self.run_loop(replies, watch_only=True))
                self.assertTrue(os.path.exists(self.lg("DRIVE_HOLD")))
                self.assertNotIn("would have stopped", read(self.lg("kv_drive_guard.log")))

    def test_without_it_the_same_samples_stop_the_arm_and_the_command_line_takes_it(self):
        replies = [KG.reply(0)] + [KG.reply(i, read_ms=900.0) for i in range(1, 9)]
        self.assertIsNotNone(self.run_loop(replies))
        self.assertTrue(os.path.exists(self.lg("DRIVE_HOLD")))
        h = subprocess.run([sys.executable, os.path.join(REPO, "tools", "guards", "kv_drive_guard.py"), "--help"], capture_output=True, text=True, timeout=30)
        self.assertIn("--watch-only", h.stdout)


# ====================================================================================================== the runner
class TheRunnersOption(unittest.TestCase):
    T = read(RUNNER)

    def run_runner(self, env, suffix="zz9"):
        return subprocess.run(["bash", RUNNER, suffix], capture_output=True, text=True, env=dict(CLEAN_ENV, **env), timeout=60)

    def test_the_option_and_its_refusals_before_anything_is_loaded(self):
        ok = {"RLKV_T282_SCHEDULE": "ssd", "RLKV_T282_WRITERS": "2", "RLKV_T282_TIER_DRIVE": "fakedrive", "RLKV_T282_WRITER_MIN_MBPS": "900", **GUARD_ENV}
        drop = lambda *ks: {k: v for k, v in ok.items() if k not in ks}  # noqa: E731
        cases = [(drop("RLKV_T282_WRITERS"), "RLKV_T282_SCHEDULE=ssd needs RLKV_T282_WRITERS, the writer level the drive's calibration gives (a positive whole number), not '' -- there is no default"),
                 (dict(ok, RLKV_T282_WRITERS="0"), "not '0' -- there is no default"),
                 (drop("RLKV_T282_TIER_DRIVE"), "RLKV_T282_SCHEDULE=ssd needs RLKV_T282_TIER_DRIVE"),
                 (drop("RLKV_T282_WRITER_MIN_MBPS"), "RLKV_T282_SCHEDULE=ssd (full) needs RLKV_T282_WRITER_MIN_MBPS"),
                 (dict(ok, RLKV_T282_MODE="pilot", RLKV_T282_ARMS="s"), "the drive-busy pilot runs arm so alone"),
                 (dict(ok, RLKV_T282_MODE="pilot", RLKV_T282_LOOKUP_ARMS="p"), "the drive-busy pilot runs arm so alone"),
                 (dict(ok, RLKV_T282_WRITER_DIR="/var/tmp/w"), "RLKV_T282_WRITER_DIR must be a directory under /mnt/tier/, not '/var/tmp/w'"),
                 (dict(ok, RLKV_T282_WRITER_DIR="/mnt/tier"), "RLKV_T282_WRITER_DIR must be a directory under /mnt/tier/"),
                 (dict(ok, RLKV_T282_WRITER_CORES="all"), "RLKV_T282_WRITER_CORES must be a core list like 0-43, not 'all'"),
                 (dict(ok, RLKV_T282_WRITER_MBPS="fast"), "RLKV_T282_WRITER_MBPS must be max or a positive whole number"),
                 (dict(ok, RLKV_T282_WRITER_GB="0"), "RLKV_T282_WRITER_GB must be a positive whole number"),
                 (dict(ok, RLKV_T282_WRITER_BUDGET_GB="x"), "RLKV_T282_WRITER_BUDGET_GB must be a positive whole number"),
                 (dict(ok, RLKV_T282_WRITER_MIN_MBPS="lots"), "RLKV_T282_WRITER_MIN_MBPS must be a positive whole number"),
                 ({"RLKV_T282_SCHEDULE": "disk"}, "RLKV_T282_SCHEDULE must be link, cpu or ssd, not 'disk'")]
        for k in GUARD_ENV:
            cases.append((drop(k), f"needs the drive guard's thresholds given: {k} is not set"))
        for env, why in cases:
            r = self.run_runner(env)
            self.assertEqual(r.returncode, 2, (env, r.stdout)); self.assertIn(why, r.stdout)
        self.assertLess(self.T.index("there is no default"), self.T.index(". <(library)"))
        self.assertLess(self.T.index("needs the drive guard's thresholds given"), self.T.index(". <(library)"))
        self.assertFalse(os.path.exists(os.path.join(REPO, "logs", "t282_network_cache_on_a_drive_zz9_chain.log")))

    def test_the_drive_is_named_before_anything_touches_it_and_the_writers_folder_before_the_room(self):
        t = self.T
        ident = t.index("bash tools/drive/tier_ident.sh \"$STORE_DIR\"")
        self.assertLess(t.index(". <(library)"), ident)
        for later in ("S0=$(ctl stats)", 'find "${TIER_DIR:?}" -mindepth 1 -delete', 'store_ready "the session\'s start"'):
            self.assertLess(ident, t.index(later), later)
        self.assertLess(t.index("the writer's folder $WRITER_DIR: its residue cleared"), t.index('store_ready "the session\'s start" ||'))
        self.assertIn('[ "$SCHED_OPT" = ssd ] && { NEED=$((CAP_GB + WRITERS * WRITER_GB + MARGIN_GB));', t)
        self.assertIn('need >= ${NEED}G ($NEED_WHY)"', t); self.assertIn('NEED_WHY="the cap ${CAP_GB}G + ${MARGIN_GB}G"', t)   # the old schedules' line, to the byte

    def test_the_guard_only_watches_in_the_pilot_and_the_other_schedules_start_no_writer(self):
        t = self.T
        self.assertIn('GUARD_OPT=""; [ "$SCHED_OPT" = ssd ] && [ "$DMODE" = pilot ] && GUARD_OPT="--watch-only"', t)
        self.assertIn('python3 tools/guards/kv_drive_guard.py "$ARM" --dir "$STORE_DIR" --host $KV_HOST --port $KV_CTL --interval $GUARD_IV $GUARD_OPT >> logs/kv_drive_guard.out 2>&1 &', t)
        self.assertIn("unset RLKV_COTENANT_WRITER RLKV_COTENANT_WRITERS RLKV_COTENANT_WRITER_MBPS RLKV_COTENANT_WRITER_DIR RLKV_COTENANT_WRITER_MAX_GB", t)
        self.assertIn("export RLKV_SSD_DIR=$STORE_DIR", t)
        self.assertEqual(t.count("export RLKV_SSD_DIR"), 1)
        self.assertIn('NREQ=800; PH=200; SCHEDULE="q,s,q,y"; LIST="${LMP}vso_s16b4|SO"', t); self.assertIn('SCHEDULE="q,t,q,s,q,y,q,s,q,y"', t)
        self.assertIn('[ "$TIER_ROOT" = /mnt/tier ]; then\n    writer_link_check ||', t)

    def test_the_writers_cores_are_read_against_the_cache_servers_by_the_cpu_jobs_check(self):
        f = CB.fn(self.T, "cores_apart"); c = sorted(os.sched_getaffinity(0))[0]
        busy = subprocess.Popen(["taskset", "-c", str(c), sys.executable, "-c", "import time; time.sleep(60)", "kv_server.py", "--ctl-port", "59999"])
        self.addCleanup(lambda: (busy.kill(), busy.wait()))
        time.sleep(0.5)
        r = bash(f + f'cores_apart {c} 59999 "the writer\'s cores"\n')
        self.assertEqual(r.returncode, 1); self.assertIn(f"the cache server (pid {busy.pid}) may run on cores {c}, which meet the writer's cores {c}", r.stdout)
        r = bash(f + f"cores_apart {c} 59999\n")
        self.assertIn(f"which meet the CPU job cores {c}", r.stdout)                              # the CPU job's words, as before


@unittest.skipUnless(HAVE_LM, "no lmcache venv")
class TheWholeRunnerOnTheDriveSchedule(CB.TheWholeRunnerOnTheCpuSchedule):
    """The runner file run whole, as the CPU-busy phases' own test does (a stub library that knows T288's and T289's kinds, a real
    cache server on 127.0.0.1 with its disk store under /tmp), with a fake drive registry and a fake lsblk for the identity check."""
    SERIAL = "FAKESER123"

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        path = os.path.join(cls.tree, "experiments", "network_tier", "run_network_preload.sh"); t = read(path)
        cut = "\nif [ \"$MODE\" = pilot ]; then"
        assert t.count(cut) == 1
        t = t.replace(cut, '\nPORT_KINDS="S W E L"; OWN_KINDS="SO EO"' + cut).replace(
            'lm_run() { say "STUB lm_run $*"', 'lm_run() { say "STUB lm_run $*"; say "STUB WRITER=${RLKV_COTENANT_WRITER:-none} N=${RLKV_COTENANT_WRITERS:-none} '
            'DIR=${RLKV_COTENANT_WRITER_DIR:-none} MAXGB=${RLKV_COTENANT_WRITER_MAX_GB:-none} SSD=${RLKV_SSD_DIR:-none} SERIAL=${RLKV_T282_TIER_SERIAL:-none}"')
        write(path, t)
        os.makedirs(os.path.join(cls.tree, "data"), exist_ok=True)
        write(os.path.join(cls.tree, "data", "arm_substrate.json"), json.dumps({"drives": {"fakedrive": {"serial": cls.SERIAL, "model": "FAKE MODEL", "device": "/dev/fake0"}}}))
        cls.lsblk = os.path.join(cls.tree, "bin", "fake_lsblk")
        write(cls.lsblk, '#!/bin/sh\ncase "$*" in *PKNAME*) echo "";; *MODEL*) echo "${FAKE_MODEL:-FAKE MODEL}";; *SERIAL*) echo "${FAKE_SERIAL:-FAKESER123}";; esac\n', 0o755)
        cls.wdir = os.path.join(cls.tree, "tier", "busy_drive_writer")

    def ssd(self, suffix, env=None, full=True):
        e = {"RLKV_T282_SCHEDULE": "ssd", "RLKV_T282_WRITERS": "2", "RLKV_T282_TIER_DRIVE": "fakedrive", "RLKV_T282_WRITER_GB": "1",
             "RLKV_T282_WRITER_CORES": str(self.first), "RLKV_LSBLK_CMD": self.lsblk, "RLKV_T282_ARMS": "s so" if full else "",
             "RLKV_T282_MODE": "full" if full else "pilot"}
        if full:
            e.update(GUARD_ENV, RLKV_T282_WRITER_MIN_MBPS="900")
        e.update(env or {})
        return self.session(suffix, env=e)

    def clean_alert(self):
        self.addCleanup(lambda: [os.remove(self.lg(f)) for f in ("ARM_ALERT", "T282_HOLD") if os.path.exists(self.lg(f))])

    def test_1_a_full_session_of_two_arms_on_the_drive_schedule(self):
        os.makedirs(os.path.join(self.wdir, "w1")); write(os.path.join(self.wdir, "w1", "w_000000001"), "x")   # a writer's residue: cleared
        rc, log = self.ssd("zzs")
        self.assertEqual(rc, 0, log[-3000:])
        writer = f"taskset -c {self.first} .venv/bin/python3 tools/cotenants/cotenant_probe.py writer --footprint-gb 1"
        steps = ["the tier drive: fakedrive (serial FAKESER123, ", "as RLKV_T282_TIER_DRIVE=fakedrive names it", "the cache server's store: disk",
                 f"the writer's folder {self.wdir}: its residue cleared", "store ready for the session's start",
                 f"the drive-busy schedule: 2 writer(s) on fakedrive, each at max MB/s (max: not paced), at most 1G on the drive and 430G a start, in {self.wdir} on cores {self.first}",
                 "the drive guard's thresholds {'SLOW_READ_MS': 2000.0, 'SLOW_K': 3, 'SLOW_N': 5, 'BACKLOG_BYTES': 8000000000.0, 'BACKLOG_M': 6, 'SILENT_S': 900.0}",
                 "NOTE: the writer-and-link check is not run in a test tree",
                 f"session zzs (forward): lm_zzsvs_s16b4 lm_zzsvso_s16b4 | 2000 requests, schedule {SCHEDULE} of 200",
                 "cell lm_zzsvs_s16b4: kind S", f"STUB lm_run lm_zzsvs_s16b4 S 2000 {SCHEDULE} 200",
                 f"STUB WRITER={writer} N=2 DIR={self.wdir} MAXGB=430 SSD={self.store} SERIAL={self.SERIAL}",
                 "cell lm_zzsvso_s16b4: kind SO", f"STUB lm_run lm_zzsvso_s16b4 SO 2000 {SCHEDULE} 200", "analysis",
                 "12-15 the cache server's drive busy, session(s) lm_zzs", "=== T282 COMPLETE full zzs ( lm_zzsvs_s16b4 lm_zzsvso_s16b4) ==="]
        pos = [log.find(s) for s in steps]
        self.assertNotIn(-1, pos, [s for s, p in zip(steps, pos) if p < 0] + [log[-2500:]]); self.assertEqual(pos, sorted(pos), list(zip(steps, pos)))
        self.assertRegex(log, rf"the cache server \(pid {self.srv.pid}\) is pinned to cores {self.last}, apart from the writer's cores {self.first}")
        self.assertIn("G free (need 23G)", log)                                                  # the cap 1G + 2 writers x 1G + 20G
        self.assertFalse(os.path.exists(os.path.join(self.wdir, "w1")))
        self.assertNotIn("WATCH ONLY", log); self.assertNotIn("STUB CPUJOB=taskset", log); self.assertNotIn("ABORT", log)

    def test_2_the_pilot_is_arm_so_alone_with_a_guard_that_only_watches(self):
        rc, log = self.ssd("zzp", full=False)
        self.assertEqual(rc, 0, log[-3000:])
        steps = [f"session zzp (forward): lm_zzpvso_s16b4 | 800 requests, schedule {PILOT} of 200", "cell lm_zzpvso_s16b4: kind SO",
                 "-- WATCH ONLY (the pilot): it stops nothing", f"STUB lm_run lm_zzpvso_s16b4 SO 800 {PILOT} 200", "analysis",
                 "12-15 PILOT lm_zzp -- the cache server's drive busy, arm so only", "=== T282 COMPLETE pilot zzp ( lm_zzpvso_s16b4) ==="]
        pos = [log.find(s) for s in steps]
        self.assertNotIn(-1, pos, [s for s, p in zip(steps, pos) if p < 0] + [log[-2500:]]); self.assertEqual(pos, sorted(pos), list(zip(steps, pos)))
        self.assertIn("lm_zzpvso_s16b4: guard started", read(self.lg("kv_drive_guard.log")))
        self.assertRegex(read(self.lg("kv_drive_guard.log")), r"lm_zzpvso_s16b4: guard started .* -- WATCH ONLY: it stops nothing")
        self.assertNotIn("PENDING", log)

    def test_3_the_drive_the_folder_the_room_and_the_cores_are_refused_before_an_arm(self):
        self.clean_alert()
        rc, log = self.ssd("zzi", env={"RLKV_T282_TIER_DRIVE": "otherdrive"})
        self.assertEqual(rc, 1); self.assertIn("is fakedrive (serial FAKESER123, ", log); self.assertIn("not RLKV_T282_TIER_DRIVE=otherdrive -- nothing was touched", log)
        self.assertNotIn("the cache server's store: disk", log)
        rc, log = self.ssd("zzj", env={"FAKE_SERIAL": "UNKNOWN9", "FAKE_MODEL": "OTHER MODEL"})                # a drive the registry does not know
        self.assertEqual(rc, 1, log[-800:]); self.assertIn("serial UNKNOWN9) is not a registered drive (data/arm_substrate.json) -- nothing was touched", log)
        self.assertNotIn("the cache server's store: disk", log)
        os.makedirs(self.wdir, exist_ok=True); stray = os.path.join(self.wdir, "notes.txt"); write(stray, "x")
        rc, log = self.ssd("zzk", env={"RLKV_T282_TIER_DRIVE": self.SERIAL})                      # by serial: the drive passes, the folder does not
        os.remove(stray)
        self.assertEqual(rc, 1); self.assertIn(f"as RLKV_T282_TIER_DRIVE={self.SERIAL} names it", log)
        self.assertIn(f"the writer's folder {self.wdir} holds something that is not the writer's ({stray}) -- nothing was cleared", log)
        for wd, why in ((os.path.join(self.store, "w"), "is inside the store or a folder this runner clears"),
                        (os.path.join(self.tree, "tier", "ssd_tier", "w"), "is inside the store or a folder this runner clears")):
            rc, log = self.ssd("zzl", env={"RLKV_T282_WRITER_DIR": wd})
            self.assertEqual(rc, 1, log[-800:]); self.assertIn(why, log)
        rc, log = self.ssd("zzm", env={"RLKV_T282_WRITER_GB": "999999"})
        self.assertEqual(rc, 1); self.assertRegex(log, r"need >= 2000019G \(the cap 1G \+ the writer's 2 x 999999G \+ 20G\)")
        os.remove(self.lg("ARM_ALERT"))
        rc, log = self.ssd("zzn", env={"RLKV_T282_WRITER_CORES": str(self.last)})
        self.assertEqual(rc, 1); self.assertIn(f"ABORT: the writer must stay off the cache server's cores: the cache server (pid {self.srv.pid}) may run on cores {self.last}, which meet the writer's cores {self.last}", log)
        self.assertNotIn("cell lm_zz", log)


for _name in [n for n in dir(CB.TheWholeRunnerOnTheCpuSchedule) if n.startswith("test_")]:     # the inherited ones run in their own module
    setattr(TheWholeRunnerOnTheDriveSchedule, _name, None)


# ====================================================================================================== the reader
def hms(e):
    return time.strftime("%H:%M:%S", time.localtime(e))


class Tree:
    """A temporary tree with what the reader reads of an arm on the drive-busy schedule: the driver's log (with real clock times from
    t0), the TTFT feed's rows, the TTFTs, the guard's CSV, the engine's log, the start stamp."""

    def __init__(self, case):
        self.root = tempfile.mkdtemp(prefix="busydrive_rd_", dir="/tmp"); case.addCleanup(shutil.rmtree, self.root, True)
        os.makedirs(os.path.join(self.root, "logs")); os.makedirs(os.path.join(self.root, "results", "prefetch_ceiling"))
        self.t0 = 1_800_000_000.0

    def lg(self, name):
        return os.path.join(self.root, "logs", name)

    def driver(self, arm, schedule=SCHEDULE, ph=200, writers=2, starts=None, extra=(), end=True, phase_s=100, cap=None, errors=0, header=True):
        """The driver's log: phase K starts at t0 + 10 + K x phase_s; a drive-busy run's first phase starts the writer, the next
        phase without it stops it."""
        sched = schedule.split(","); t = lambda k: self.t0 + 10 + k * phase_s  # noqa: E731
        lines = [f"{hms(self.t0 + 10)} DRIVER START schedule={schedule} phase_reqs={ph} max_gb_per_start=430 cpu_workers=44 feed=f dir=/mnt/tier/busy_drive_writer "
                 "twin_flows=8 twin_onoff=20,20 twin_cmd=c" + (f" writers={writers} writer_mbps=max" if header else "")]
        on = None
        for k, c in enumerate(sched + ["q"]):
            if c in "ty" and (k == 0 or sched[k - 1] not in "ty"):
                lines.append(f"{hms(t(k))} TWINNET ON at feed {k * ph} phase {k} (8 flows, steady)")
            if c not in "ty" and k > 0 and sched[k - 1] in "ty":
                lines.append(f"{hms(t(k))} TWINNET OFF at feed {k * ph} phase {k}")
            want = c in "sy" if (starts is None or k < len(sched)) else False
            if starts is not None:
                want = k in starts or (on is not None and c in "sy")
            if want and on is None:
                on = k
                pids = " ".join(str(100 + i) for i in range(writers))
                lines.append(f"{hms(t(k))} SSD ON at feed {k * ph} phase {k} " + (f"({writers} writers, pids {pids}, up to 430 GB each)" if writers > 1 else "(writer pid 100, up to 430 GB)"))
                lines.append("W 1000000 1 0 0")
            elif not want and on is not None:
                capped = cap == on
                if capped:
                    lines.append(f"{hms(t(k) - 5)} WRITER STOPPED BY ITSELF at feed {k * ph - 3} phase {on} after {phase_s - 5} s (its cap) -- not restarted in this phase")
                lines += [f"DONE {int(phase_s * 1e9)} {1 if capped and i == 0 else 0} {errors} {'OSError' if errors else ''!r}" for i in range(writers)]
                lines.append(f"{hms(t(k))} SSD OFF at feed {k * ph} phase {k} after {phase_s} s" if not capped else f"{hms(t(k) - 5)} SSD OFF at feed {k * ph - 3} phase {on} (its cap)")
                on = None
        lines += list(extra)
        if end:
            lines.append(f"{hms(t(len(sched)) + 1)} DRIVER END")
        write(self.lg(f"cotenant_{arm}.log"), "\n".join(lines) + "\n")
        write(self.lg(f"ttft_feed_{arm}.jsonl"), "{}\n" * (len(sched) * ph))

    def serve(self, arm, lines=(), own=None, used=12):
        own = own if own is not None else R.DRIVE_KIND.search(arm).group(1) in R.OWN_NEW
        head = ["(APIServer pid=1) INFO: Application startup complete.", "(EngineCore pid=1) RLKV SCHED NET TWIN ACTIVE"]
        if own:
            head.append(f"(EngineCore pid=1) RLKV {R.OWN_BANNER} window_s=30")
        tail = [f"(EngineCore pid=1) RLKV-SCHED sched_net_own_checks=40 sched_net_own_none=0 sched_net_own_used={used} sched_net_own_changed={used}"] if own else []
        write(self.lg(f"serve_lmcache_{arm}.log"), "\n".join(head + list(lines) + tail) + "\n")

    def stamp(self, arm, serial="FAKESER123", drive="fakedrive", at="start", ttfts=None):
        tier = {"dir": "/mnt/tier/kv_cache_store", "device": "/dev/nvme9n1p1", "model": "FAKE MODEL", "drive": drive, "mount": "/mnt/tier rw"}
        if serial:
            tier["serial"] = serial
        write(os.path.join(self.root, "results", "prefetch_ceiling", f"{arm}.json"),
              json.dumps({"summary": {"provenance": {"stamped_at": at, "tier": tier}}, "results": [{"index": i, "ttft": v} for i, v in enumerate(ttfts or [])]}))

    def guard(self, arm, read_ms, n, iv=5.0, start=0.0, stop_at=()):
        """The guard's CSV: n samples every iv s from t0 + start; read_ms(t) gives each sample's slowest read."""
        rows = [",".join(G.COLUMNS)]
        for j in range(n):
            t = self.t0 + start + j * iv
            row = {c: "" for c in G.COLUMNS}
            ms = read_ms(t - self.t0 - iv / 2)                                                    # the middle of the sample's interval
            row.update(t=f"{t:.1f}", ok="1", slowest_read_ms=f"{ms:.1f}", drop_pending_bytes="0", put_no_room="0", read_errors="0",
                       write_errors="0", drop_errors="0", dev_write_mb_s=f"{1500.0 if ms > 50 else 100.0:.1f}", verdict="STOP" if j in stop_at else "ok")
            rows.append(",".join(row[c] for c in G.COLUMNS))
        write(self.lg(f"kv_drive_guard_{arm}.csv"), "\n".join(rows) + "\n")


ENV = {"RLKV_T282_WRITERS": "2", "RLKV_T282_TIER_SERIAL": "FAKESER123", "RLKV_T282_TIER_NAME": "fakedrive", "RLKV_T282_TIER_DRIVE": "fakedrive"}


class TheCheckOfTheWriterTheBannerAndTheStamp(unittest.TestCase):
    def arm(self, k="so", env=ENV, **kw):
        t = Tree(self); arm = R.arm_name("lm_zx", k)
        t.driver(arm, **{x: v for x, v in kw.items() if x in ("schedule", "writers", "starts", "extra", "end", "cap", "errors", "header")})
        t.serve(arm, **{x: v for x, v in kw.items() if x in ("own", "used")})
        t.stamp(arm, **{x: v for x, v in kw.items() if x in ("serial", "drive", "at")})
        return R.ssd_effect(arm, live=kw.get("live", False), root=t.root, env=env)

    def test_an_arm_that_ran_as_registered_passes_and_an_old_schedule_is_not_read(self):
        self.assertEqual(self.arm(), []); self.assertEqual(self.arm("s"), []); self.assertEqual(self.arm("eo"), [])
        t = Tree(self); arm = R.arm_name("lm_zx", "s")
        for sched in ("q,t,q,o,q,t,q,o,q,o", "q,t,q,c,q,x,q,c,q,x", "q,s,c,b,q,c,s,q,b,q"):
            write(t.lg(f"cotenant_{arm}.log"), f"10:00:00 DRIVER START schedule={sched} phase_reqs=200\n10:00:01 SSD ON at feed 3 phase 0 (writer pid 1, up to 0 GB)\n")
            self.assertEqual(R.ssd_effect(arm, root=t.root, env={}), [])

    def test_the_writer_against_the_schedule(self):
        self.assertIn("phase 5 (y) has no SSD ON", self.arm(starts=(3, 7, 9)))
        self.assertIn("SSD ON in phase 2, which is not a drive-busy phase", self.arm(starts=(2, 3, 5, 7, 9)))
        self.assertIn("the writer reached its cap (430 GB a writer) in the start of phase 7", self.arm(cap=7))
        self.assertTrue(any("write error(s) in the start of phase 3" in r for r in self.arm(errors=2)))
        self.assertIn("a start in phase 3 ran 3 writer(s), the driver's level is 2", self.arm(extra=["10:00:00 SSD ON at feed 600 phase 3 (3 writers, pids 1 2 3, up to 430 GB each)"]))
        self.assertIn("the driver ran 3 writer(s), the session's level is 2", self.arm(writers=3))
        self.assertIn("the driver's start line names no writer level (writers=N writer_mbps=R): not the registered writer", self.arm(header=False))
        self.assertIn("another job ran beside the writer (CPU ON)", self.arm(extra=["10:00:00 CPU ON at feed 700 phase 3 (job pid 1, 44 workers)"]))
        self.assertIn("no DRIVER END line: the driver did not end with the arm", self.arm(end=False))
        self.assertNotIn("no DRIVER END line: the driver did not end with the arm", self.arm(end=False, live=True))
        slow = self.arm(env=dict(ENV, RLKV_T282_WRITER_MIN_MBPS="20000"))
        self.assertTrue(any(r.startswith("the writer wrote under its level (20000 MB/s): phase 3 2000 MB/s") for r in slow), slow)
        self.assertEqual(self.arm(env=dict(ENV, RLKV_T282_WRITER_MIN_MBPS="1500")), [])

    def test_the_own_rates_banner_in_so_and_eo_only_and_used_by_the_end(self):
        self.assertIn(f"arm so has no '{R.OWN_BANNER}' banner", self.arm("so", own=False))
        self.assertIn("arm e carries the own rate's banner, which only so and eo may", self.arm("e", own=True))
        self.assertIn("arm eo never priced a remote part at the host's own rate in a run with drive-busy phases: it ran as its control", self.arm("eo", used=0))
        self.assertEqual(self.arm("eo", used=0, live=True), [])

    def test_the_start_stamp_names_the_tier_drive(self):
        self.assertIn("the start stamp names otherdrive (serial OTHER1), not the tier drive fakedrive (serial FAKESER123)", self.arm(serial="OTHER1", drive="otherdrive"))
        self.assertTrue(self.arm(serial="OTHER1", drive="fakedrive"))                              # by serial when both have one
        self.assertEqual(self.arm(serial=None, drive="fakedrive"), [])                             # a partition's stamp: by the name the serial resolved to
        self.assertIn("the arm's start stamp is rebuilt", self.arm(at="rebuilt"))
        self.assertEqual(self.arm(env={"RLKV_T282_WRITERS": "2", "RLKV_T282_TIER_DRIVE": "FAKESER123"}), [])
        self.assertIn("the tier drive to compare the start stamp with is not given (RLKV_T282_TIER_DRIVE)", self.arm(env={"RLKV_T282_WRITERS": "2"}))

    def test_the_arms_effect_check_carries_it(self):
        t = Tree(self); arm = R.arm_name("lm_zx", "so")
        t.driver(arm, cap=3); t.serve(arm); t.stamp(arm)
        ok, why = R.effect(arm, root=t.root)
        self.assertFalse(ok); self.assertIn("the writer reached its cap (430 GB a writer) in the start of phase 3", why)


class TheReadersPhaseTypes(unittest.TestCase):
    def test_the_drive_schedule_is_read_by_its_own_types_and_the_old_ones_as_before(self):
        self.assertEqual(R.keys_of(SCHEDULE.split(",")), ("q", "t", "s", "y", "whole"))
        self.assertEqual(R.own_keys(SCHEDULE.split(",")), ("q", "t", "s", "y", "sy", "whole"))
        self.assertEqual(R.keys_of(PILOT.split(",")), ("q", "s", "y", "whole"))
        self.assertIs(R.keys_of("q,t,q,o,q,t,q,o,q,o".split(",")), R.KEYS)
        self.assertEqual(R.keys_of(CB.SCHEDULE.split(",")), ("q", "t", "c", "x", "whole")); self.assertEqual(R.own_keys(CB.SCHEDULE.split(",")), ("q", "t", "c", "x", "cx", "whole"))
        self.assertEqual((R.NAME["s"], R.NAME["y"], R._name("sy")), ("drive busy", "link + drive", "drive busy + link + drive"))
        local = "q,s,c,b,q,c,s,q,b,q".split(",")                                                 # the local changing-load run's: its s is the same writer
        self.assertFalse(R._drive_sched(local)); self.assertEqual(R.keys_of(local), ("q", "c", "whole")); self.assertEqual(R.own_keys(local), ("q", "c", "whole"))
        self.assertIs(R.keys_of("q,s,q,b".split(",")), R.KEYS)                                     # read as before this option

    def test_so_minus_s_and_eo_minus_e_over_the_drive_busy_and_link_plus_drive_phases_and_the_whole_run(self):
        t = Tree(self); letters = SCHEDULE.split(",")
        gain = {"so": {"s": -3.0, "y": -1.0}, "eo": {"s": -3.0, "y": -1.0}}
        for k in R.OWN_ARMS:
            arm = R.arm_name("lm_zx", k); t.driver(arm)
            t.stamp(arm, ttfts=[12.0 + (i % 11) * 0.2 + gain.get(k, {}).get(letters[i // 200], 0.0) + (0.05 if (i * 7) % 3 else -0.05) for i in range(2000)])
        buf = io.StringIO(); r = R.own_report(["lm_zx"], root=t.root, out=lambda s: buf.write(s + "\n"), n=200); text = buf.getvalue()
        rows = r["readings"]
        self.assertEqual(list(rows), ["q", "t", "s", "y", "sy", "whole"])
        d = lambda key, name: round(rows[key]["readings"][name]["d"][0], 3)  # noqa: E731
        self.assertEqual((d("s", "so_s"), d("y", "so_s"), d("sy", "so_s"), d("whole", "so_s"), d("q", "so_s"), d("sy", "eo_e")), (-3.0, -1.0, -2.0, -0.8, 0.0, -2.0))
        self.assertEqual(rows["sy"]["readings"]["so_s"]["d"][2], 800); self.assertEqual(rows["sy"]["readings"]["so_s"]["verdict"], "HELPS")
        self.assertEqual(r["claims"], {"so_s": {"whole": True, "sy": True}, "eo_e": {"whole": True, "sy": True}})
        self.assertIn("  drive busy + link + drive: s ", text)
        self.assertRegex(text, r'the claim "the host\'s own rate helps", always preload, the drive-busy and the link \+ drive phases: STANDS \(so - s -2\.00 \+- \d\.\d\d')
        self.assertNotIn("CPU-busy", text)


class TheMechanismAndThePilot(unittest.TestCase):
    ARM = "lm_zxvso_s16b4"

    def pilot(self, s_reads=80.0, s_own=200, s_twin=0, cap=None, stop_at=(), q_own=900):
        """A pilot of arm so: phases of 200 s from t0 + 10 (q, s, q, y); a guard sample every 5 s; per phase 100 decisions on hits with
        a remote part (request index 2i of the phase), the twin's reading and the own rate as given."""
        t = Tree(self)
        t.driver(self.ARM, schedule=PILOT, phase_s=200, cap=cap)
        t.stamp(self.ARM, ttfts=[10.0 + (i // 200) for i in range(800)])
        reads = {"q": 20.0, "s": s_reads, "y": 90.0}
        t.guard(self.ARM, lambda s: reads[PILOT.split(",")[min(3, max(0, int((s - 10) // 200)))]] if s >= 10 else 20.0, 170, stop_at=stop_at)
        L = []
        for k, c in enumerate(PILOT.split(",")):
            for j in range(100):
                i = k * 200 + 2 * j; rid = f"cmpl-rlkv{i:06d}-0-abcd"
                if c == "y":
                    note = "devq=0 twin=1"; rs = 60
                else:
                    tw = 1 if (c == "s" and s_twin and j % 5 == 0) else 0                 # s_twin: a fifth of the drive-busy hits read busy
                    note = f"devq={1 - tw} twin={tw}" + (f" own_mbps={s_own if c == 's' else q_own}" if not tw else ""); rs = 540
                L.append(f"(EngineCore pid=1) RLKV-DEC req={rid} L=6761 gpu=0 hits=3328 hC=0 hS=13 p_us=360 rC_mbps=0 rS_mbps={rs} waitS_ms=0 cut=3328 class=all tie=0 "
                         f"t_load_ms=450 t_rec_ms=0 rtt_us=6000 rule_us=1 {note} pf=1 admit_ms=9000")
                L.append(f"(Worker_TP0 pid=2) RLKV-PF-NET-W req={rid} keys=13 got=13 pinned=13 bytes=218103808 ms={600 if c == 'q' else 2400} end=done pinned_total_gb=0.20 room_waits=0 room_ms=0")
        t.serve(self.ARM, L)
        return t

    def run_pilot(self, t, env=None):
        buf = io.StringIO(); r = R.busy_drive_pilot("lm_zx", root=t.root, out=lambda s: buf.write(s + "\n"), env=dict(GUARD_ENV, **(env or {})))
        return buf.getvalue(), r

    def test_the_guards_samples_in_the_phase_they_lie_in_by_the_drivers_clock(self):
        t = self.pilot(); g = R.guard_by_phase(self.ARM, root=t.root)
        self.assertEqual(sorted(g), ["q", "s", "y"])
        self.assertEqual((g["q"]["samples"], g["s"]["samples"], g["y"]["samples"]), (80, 40, 40))     # a sample counts where its whole interval lies
        t2 = self.pilot(cap=1)                                                                    # after a cap the driver says nothing at the next boundary:
        self.assertNotIn("s", R.guard_by_phase(self.ARM, root=t2.root))                          # where that phase ends is not known, its samples are left out
        self.assertEqual((set(g["q"]["read_ms"]), set(g["s"]["read_ms"]), set(g["y"]["read_ms"])), ({20.0}, {80.0}, {90.0}))
        d = R.drive_rates(self.ARM, root=t.root)
        self.assertEqual((d["s"]["hits"], d["s"]["twin_quiet"], d["y"]["twin_busy"], d["s"]["own_mbps"][:2], d["y"]["busy_rs_mbps"][:1]), (100, 100, 100, [200, 200], [60]))
        self.assertAlmostEqual(R._med(d["q"]["fetch_mb_s"]), 218103808 / 600 / 1000)

    def test_a_pilot_that_meets_the_three_conditions_passes(self):
        text, r = self.run_pilot(self.pilot())
        self.assertTrue(r["passes"], text); self.assertEqual(r["items"], {"1": True, "2a": True, "2b": True, "3": True})
        self.assertIn("(1) the twin read the path quiet on 100 % of the drive-busy phases' hits with a remote part (the bar 90 %): PASS", text)
        self.assertIn("(2a) the cache server's slowest chunk read per guard sample, median: quiet 20 ms, drive busy 80 ms (4.0 x), link + drive 90 ms", text)
        self.assertIn("(2b) the host's own rate while the path read quiet, median: quiet 900 MB/s (200), drive busy 200 MB/s (100)", text)
        self.assertIn("  PILOT PASSES\n", text)
        self.assertIn("for the registration's slots: the writer level 2 writer(s) at max MB/s each, the writers wrote 2000 MB/s a start", text)

    def test_each_condition_fails_on_its_own(self):
        for kw, item in (({"s_twin": 1}, "1"), ({"s_reads": 30.0}, "2a"), ({"s_own": 850}, "2b"), ({"cap": 3}, "3"), ({"stop_at": (60,)}, "3")):
            text, r = self.run_pilot(self.pilot(**kw))
            self.assertFalse(r["passes"], kw); self.assertFalse(r["items"][item], kw); self.assertIn(f"PILOT FAILS -- ", text)
            self.assertEqual([k for k, v in r["items"].items() if not v], [item], (kw, text))

    def test_the_thresholds_at_which_the_samples_stop_nothing(self):
        th = dict(G.DEFAULTS)
        rows = [{"t": str(5 * j), "ok": "1", "slowest_read_ms": str(v), "drop_pending_bytes": "0"} for j, v in enumerate([20, 600, 700, 800, 20, 20, 20])]
        self.assertEqual(len(R.guard_replay(rows, th)), 1)
        self.assertEqual(R.guard_room(rows, th)["SLOW_READ_MS"], 600.0)
        rows = [{"t": str(5 * j), "ok": "1", "slowest_read_ms": "20", "drop_pending_bytes": str(int(b * 1e9))} for j, b in enumerate([1, 2, 3, 4, 5, 6, 7, 8])]
        self.assertTrue(R.guard_replay(rows, dict(th, BACKLOG_BYTES=4e9)))
        self.assertEqual(R.guard_room(rows, dict(th, BACKLOG_BYTES=4e9))["BACKLOG_BYTES"], 8e9)
        text, r = self.run_pilot(self.pilot(s_reads=2500.0))
        self.assertFalse(r["items"]["3"]); self.assertEqual(r["guard_room"]["SLOW_READ_MS"], 2500.0)
        self.assertIn("for these samples to stop nothing the slowest-read threshold must be at least 2500 ms (with SLOW_K 3 of SLOW_N 5)", text)

    def test_the_sessions_mechanism_per_arm(self):
        t = self.pilot()
        buf = io.StringIO(); r = R.busy_drive_report(["lm_zx"], root=t.root, out=lambda s: buf.write(s + "\n")); text = buf.getvalue()
        self.assertEqual(list(r["arms"]["lm_zx"]), ["so"])
        self.assertIn("    so lm_zx the writer: 2 start(s): phase 1 2 writer(s) 400 GB in 200 s (2000 MB/s); phase 3 2 writer(s) 400 GB in 200 s (2000 MB/s)", text)
        self.assertIn("    so lm_zx the cache server's slowest chunk read per guard sample, median (p90): quiet 20 (20) ms over 80; drive busy 80 (80) ms over 40", text)
        self.assertIn("    so lm_zx the start stamp: drive fakedrive, serial FAKESER123", text)
        self.assertEqual(R.main(["--drive-busy-session", "lm_zx_no_such"]), 0)


# ====================================================================================================== the launcher
class TheLauncher(unittest.TestCase):
    T = read(LAUNCHER)

    def gate(self, status, mode="full", env=None):
        tmp = tempfile.mkdtemp(prefix="busydrive_ln_", dir="/tmp"); self.addCleanup(shutil.rmtree, tmp, True)
        note = os.path.join(tmp, "note.md"); write(note, f"# x\n\n**Status: {status} (x)**\n")
        seg = self.T[self.T.index('case "${RLKV_T282_SCHEDULE:-link}" in'):self.T.index("FIT_NOTE=")]
        e = {"RLKV_T282_SCHEDULE": "ssd", "RLKV_T282_WRITERS": "2", "RLKV_T282_TIER_DRIVE": "fakedrive"}
        e.update(env or {})
        r = bash(f'stop() {{ echo "STOP $1"; exit 1; }}\nMODE={mode}; RUNNER=experiments/network_tier/run_network_cache_on_a_drive.sh; LIB=experiments/network_tier/run_network_preload.sh\n'
                 f'CPU_NOTE={note}; SSD_NOTE={note}\n' + seg + 'echo "PASSED ARMS=${RLKV_T282_ARMS:-}"\n', cwd=REPO, env={k: v for k, v in e.items() if v is not None})
        return r.stdout

    def test_the_full_session_only_on_this_registration_reading_binding_and_the_pilot_before(self):
        self.assertIn("SSD_NOTE=docs/notes/network_busy_cache_drive_2026-12-15.md", self.T)
        self.assertEqual(self.gate("BINDING"), "PASSED ARMS=s so e eo\n")
        self.assertEqual(self.gate("BINDING", env={"RLKV_T282_ARMS": "so s"}), "PASSED ARMS=so s\n")
        self.assertIn("does not read 'Status: BINDING' -- RLKV_T282_SCHEDULE=ssd", self.gate("DRAFT"))
        self.assertEqual(self.gate("DRAFT", mode="pilot"), "PASSED ARMS=\n")
        self.assertIn("STOP the drive-busy pilot runs arm so alone", self.gate("DRAFT", mode="pilot", env={"RLKV_T282_ARMS": "so"}))
        self.assertIn("STOP RLKV_T282_SCHEDULE=ssd needs RLKV_T282_WRITERS", self.gate("BINDING", env={"RLKV_T282_WRITERS": None}))
        self.assertIn("STOP RLKV_T282_SCHEDULE=ssd needs RLKV_T282_TIER_DRIVE", self.gate("BINDING", env={"RLKV_T282_TIER_DRIVE": None}))
        self.assertIn('[ "${RLKV_T282_SCHEDULE:-link}" = ssd ] && [ "$MODE" = pilot ] && DEF="tspp1 forward"', self.T)

    def test_every_named_cell_must_be_unused(self):
        seg = self.T[self.T.index('if [ "${RLKV_T282_SCHEDULE:-link}" = ssd ]; then'):self.T.index("# the store emptied BEFORE the gate")]
        tmp = tempfile.mkdtemp(prefix="busydrive_nm_", dir="/tmp"); self.addCleanup(shutil.rmtree, tmp, True)
        os.makedirs(os.path.join(tmp, "results", "prefetch_ceiling")); os.makedirs(os.path.join(tmp, "logs"))
        write(os.path.join(tmp, "results", "prefetch_ceiling", "lm_zzsvso_s16b4.json"), "{}")
        run = lambda mode, env: bash(f'stop() {{ echo "STOP $1"; exit 1; }}\nSESSIONS=("zzs forward"); MODE={mode}\n' + seg + "echo PASSED\n", cwd=tmp, env=env).stdout  # noqa: E731
        self.assertIn("STOP results/prefetch_ceiling/lm_zzsvso_s16b4.json exists -- the session name is taken", run("full", {"RLKV_T282_SCHEDULE": "ssd", "RLKV_T282_ARMS": "s so"}))
        self.assertIn("STOP results/prefetch_ceiling/lm_zzsvso_s16b4.json exists", run("pilot", {"RLKV_T282_SCHEDULE": "ssd"}))
        self.assertEqual(run("full", {"RLKV_T282_SCHEDULE": "ssd", "RLKV_T282_ARMS": "s e"}), "PASSED\n")
        self.assertEqual(run("full", {"RLKV_T282_ARMS": "s so"}), "PASSED\n")                          # another schedule: the launcher's own checks, as before


# ====================================================================================================== the documents
class TheDocuments(unittest.TestCase):
    def test_the_registration_is_a_draft_or_binding_with_its_question_readings_pilot_and_open_slots(self):
        n = read(NOTE)
        self.assertRegex("\n".join(n.splitlines()[:5]), r"\*\*Status: (DRAFT|BINDING)")
        for needle in ("q t q s q y q s q y", "RLKV_T282_SCHEDULE=ssd", "so - s", "eo - e", "fails if", "drive busy", "link + drive", "taskset -c 0-43",
                       "540 MB/s", "--port-session", "--drive-busy-session", "--drive-busy-pilot", "--watch-only", "q s q y", "800 requests",
                       "RLKV_T282_WRITERS", "RLKV_T282_TIER_DRIVE", "RLKV_T282_WRITER_MIN_MBPS", "RLKV_KV_GUARD_SLOW_READ_MS", "TO BE FILLED", "Limits",
                       "400 G", "100 G", "20 G", "at least 90 %", "2 x the quiet", "0.9 x the quiet", "15 s"):
            self.assertIn(needle, n, needle)
        self.assertNotRegex(n, r"\bfalsif")
        self.assertNotRegex(n, r"(?i)\b(wear|fault|stall|replac)|\bTBW\b")              # the tier drive is named by its model, no reason given

    def test_the_notes_numbers_are_the_codes(self):
        n, t = read(NOTE), read(RUNNER)
        self.assertEqual(R.DRIVE_PILOT, {"twin_quiet": 0.90, "read_slower": 2.0, "own_falls": 0.90})
        self.assertIn("WRITER_GB=${RLKV_T282_WRITER_GB:-100}", t); self.assertIn("WRITER_BUDGET_GB=${RLKV_T282_WRITER_BUDGET_GB:-430}", t)
        self.assertIn("MARGIN_GB=20", t); self.assertIn("WRITER_CHECK_S=15", t); self.assertIn("LINK_MIN_MBPS=600", t)
        self.assertIn("WRITER_DIR=${RLKV_T282_WRITER_DIR:-$TIER_ROOT/busy_drive_writer}", t); self.assertIn("/mnt/tier/busy_drive_writer", n)
        self.assertIn("RLKV_T282_WRITER_CORES:-0-$(( $(nproc) - 5 ))", t)

    def test_the_readmes_and_the_names_list_know_it(self):
        self.assertIn("RLKV_T282_SCHEDULE=ssd", read(os.path.join(NT, "README.md")))
        self.assertIn("network_busy_cache_drive_2026-12-15.md", read(os.path.join(NT, "README.md")))
        self.assertIn("the letter `y`", read(os.path.join(REPO, "tools", "README.md")))
        self.assertIn("RLKV_T282_SCHEDULE=ssd", read(os.path.join(REPO, "config", "README.md")))
        self.assertIn("RLKV_T282_SCHEDULE=ssd", read(os.path.join(REPO, "experiments", "README.md")))
        names = read(os.path.join(REPO, "docs", "NAMES.md"))
        self.assertIn("`docs/notes/network_busy_cache_drive_2026-12-15.md`", names); self.assertIn("`tests/test_network_busy_cache_drive.py`", names)
        for f in (RUNNER, LAUNCHER, DRIVER, os.path.join(REPO, "tools", "analysis", "analyze_network_preload.py"), os.path.join(REPO, "tools", "guards", "kv_drive_guard.py")):
            self.assertNotRegex(read(f), r"(?i)\b(wear|stall)", f)


if __name__ == "__main__":
    unittest.main()
