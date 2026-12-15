"""The network tier with CPU-busy phases (12-11): the co-tenant driver's letter x (the middle link steadily busy AND the CPU busy),
the drive-store runner's schedule option RLKV_T282_SCHEDULE=cpu (q,t,q,c,q,x,q,c,q,x) with the dynamic run's CPU job kept off the
cache server's cores, its checks before the first arm, the reader's phase types and its check of the CPU job, the launcher, and
the documents. Nothing here starts an engine, touches a GPU, a namespace, a switch or the tier drive; the runner is run whole only
in a temporary tree against a stub library and a cache server on 127.0.0.1.
Session names in every reader call are ones no run banks (lm_zx...): this module must stay green after the experiment's own run
and after its registration turns BINDING."""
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
import analyze_twin_network as A  # noqa: E402
import test_network_cache_on_a_drive as CD  # noqa: E402

NT = os.path.join(REPO, "experiments", "network_tier")
RUNNER = os.path.join(NT, "run_network_cache_on_a_drive.sh")
LAUNCHER = os.path.join(NT, "launch_network_cache_on_a_drive.sh")
DRIVER = os.path.join(REPO, "tools", "cotenants", "cotenant_schedule.sh")
NOTE = os.path.join(REPO, "docs", "notes", "network_cpu_busy_phases_2026-12-11.md")
CLEAN_ENV = dict(CD.CLEAN_ENV); CLEAN_ENV.pop("STUB_FOREIGN_RC", None)
read, write, code, fn, bash = CD.read, CD.write, CD.code, CD.fn, CD.bash
SCHEDULE = "q,t,q,c,q,x,q,c,q,x"
NCPU = len(os.sched_getaffinity(0))                              # what nproc prints


# ====================================================================================================== the driver's letter x
class TheDriversLinkAndCpuLetter(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="cpubusy_drv_", dir="/tmp")
        self.fake = os.path.join(self.tmp, "fake_job.sh"); write(self.fake, "#!/bin/bash\nexec sleep 300\n", 0o755)
        self.feed = os.path.join(self.tmp, "feed.jsonl"); open(self.feed, "w").close()
        self.log = os.path.join(self.tmp, "cot.log"); self.cmd = os.path.join(self.tmp, "traffic.cmd")
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def run_driver(self, schedule, steps, pause=2.5):
        e = dict(CLEAN_ENV, RLKV_COTENANT_NETJOB=self.fake, RLKV_COTENANT_CPUJOB=self.fake, RLKV_COTENANT_WRITER=self.fake,
                 RLKV_COTENANT_TWIN_CMD=self.cmd, RLKV_COTENANT_TWIN_STATUS=os.path.join(self.tmp, "traffic.status"), RLKV_COTENANT_TWIN_FLOWS="3")
        p = subprocess.Popen(["bash", DRIVER, self.feed, self.log, os.path.join(self.tmp, "w"), schedule, "2", "1", "2"], env=e)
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

    def test_c_is_the_cpu_job_alone_and_x_is_the_traffic_and_the_cpu_job(self):
        log, seen = self.run_driver("q,t,c,x,q", [2, 2, 2, 2])
        self.assertEqual(seen, ["off", "on 3", "off", "on 3", "off"])
        order = [r"TWINNET ON at feed 2 phase 1 \(3 flows, steady\)", r"CPU ON at feed 4 phase 2 \(job pid \d+, 2 workers\)", r"TWINNET OFF at feed 4 phase 2",
                 r"TWINNET ON at feed 6 phase 3 \(3 flows, steady\)", r"CPU OFF at feed 8 phase 4", r"TWINNET OFF at feed 8 phase 4", "DRIVER END"]
        pos = [re.search(x, log).start() if re.search(x, log) else -1 for x in order]
        self.assertNotIn(-1, pos, log); self.assertEqual(pos, sorted(pos), log)
        self.assertEqual(len(re.findall(r"CPU ON at feed", log)), 1, "the CPU job runs on from c into x: one start")
        self.assertNotIn("SSD ON", log); self.assertNotIn(" NET ON", log)

    def test_the_letter_is_in_the_drivers_list_and_other_letters_are_still_refused(self):
        r = subprocess.run(["bash", DRIVER, self.feed, self.log, os.path.join(self.tmp, "w"), "q,z"], capture_output=True, text=True, env=CLEAN_ENV, timeout=30)
        self.assertEqual(r.returncode, 2); self.assertIn("q, s, c, b, n, m, t, o, x", r.stdout)
        d = read(DRIVER)
        self.assertIn('case "$SCHEDULE" in *[toxy]*) TWIN=1;; esac', d); self.assertIn("x) WANT_C=1;;", d)       # 12-15: y (the link + the drive) too
        self.assertIn('case "$L" in t|x|y) TW="on $TF";; o) TW="onoff $TF $TONOFF";; *) TW=off;; esac', d)
        self.assertIn('CPUJOB=${RLKV_COTENANT_CPUJOB:-".venv/bin/python3 tools/cotenants/cpu_cotenant.py --workers $NW --buf-mb 256"}', d)


# ====================================================================================================== the reader
class Tree:
    """A temporary tree with what the reader needs of an arm: the driver's log, the CPU sampler's file, the TTFTs."""

    def __init__(self, case):
        self.root = tempfile.mkdtemp(prefix="cpubusy_rd_", dir="/tmp"); case.addCleanup(shutil.rmtree, self.root, True)
        os.makedirs(os.path.join(self.root, "logs")); os.makedirs(os.path.join(self.root, "results", "prefetch_ceiling"))
        self.t0 = 1_800_000_000

    def cot(self, arm, schedule, ph, lines):
        write(os.path.join(self.root, "logs", f"cotenant_{arm}.log"),
              f"10:00:00 DRIVER START schedule={schedule} phase_reqs={ph} max_gb_per_start=0 cpu_workers=44 feed=f dir=d twin_flows=8 twin_onoff=20,20 twin_cmd=c\n"
              + "\n".join(lines) + "\n")

    def cpu(self, arm, busy_spans, secs=1000, quiet=11, busy=99):
        rows = ["t,busy_pct"] + [f"{self.t0 + s},{busy if any(a <= s < b for a, b in busy_spans) else quiet}" for s in range(0, secs, 5)]
        write(os.path.join(self.root, "logs", f"cpu_busy_{arm}.csv"), "\n".join(rows) + "\n")

    def ttft(self, arm, values):
        write(os.path.join(self.root, "results", "prefetch_ceiling", f"{arm}.json"),
              json.dumps({"summary": {}, "results": [{"index": i, "ttft": v} for i, v in enumerate(values)]}))


class TheReadersPhaseTypes(unittest.TestCase):
    def test_a_schedule_without_a_cpu_letter_is_read_by_the_keys_it_always_was(self):
        self.assertEqual(R.KEYS, ("q", "t", "o", "whole"))
        for sched in (None, [], ["q", "t", "q", "o", "q", "t", "q", "o", "q", "o"], ["q", "t", "q"], ["q", "t", "o", "q"]):
            self.assertIs(R.keys_of(sched), R.KEYS, sched)
        self.assertEqual({k: A.NAME[k] for k in A.NAME}, {k: R.NAME[k] for k in A.NAME})          # the old names, unchanged

    def test_a_schedule_with_cpu_letters_is_read_by_its_own_types(self):
        self.assertEqual(R.keys_of(SCHEDULE.split(",")), ("q", "t", "c", "x", "whole"))
        self.assertEqual(R.keys_of(["q", "c", "o"]), ("q", "o", "c", "whole"))
        self.assertEqual((R.NAME["c"], R.NAME["x"]), ("CPU busy", "link + CPU"))

    def test_the_pairs_of_one_session_by_phase_type_with_the_paired_block_bootstrap(self):
        t = Tree(self); P = "lm_zx"; sched = SCHEDULE.split(",")
        base = [10.0 + (i % 7) * 0.1 for i in range(2000)]
        gain = {"q": 0.0, "t": 0.0, "c": -1.0, "x": -2.0}
        for k, off in (("p", None), ("h", gain), ("q", None), ("i", {"q": 0.0, "t": 0.0, "c": 0.5, "x": 0.0})):
            arm = R.arm_name(P, k); t.cot(arm, SCHEDULE, 200, [])
            t.ttft(arm, [v + (off[sched[i // 200]] if off else 0.0) for i, v in enumerate(base)])
        r = R.fit_session(P, root=t.root, n=200)
        self.assertEqual(list(r["rows"]), ["q", "t", "c", "x", "whole"])
        rd = {k: r["rows"][k]["readings"] for k in r["rows"]}
        self.assertEqual([rd[k]["h_p"]["verdict"] for k in ("q", "t", "c", "x")], ["LEVEL", "LEVEL", "HELPS", "HELPS"])
        self.assertAlmostEqual(rd["c"]["h_p"]["d"][0], -1.0); self.assertEqual(rd["c"]["h_p"]["d"][2], 400)       # two CPU-busy phases of 200
        self.assertAlmostEqual(rd["x"]["h_p"]["d"][0], -2.0); self.assertEqual(rd["t"]["h_p"]["d"][2], 200)
        self.assertAlmostEqual(rd["whole"]["h_p"]["d"][0], (-1.0 * 400 - 2.0 * 400) / 2000)
        self.assertEqual(rd["c"]["i_q"]["verdict"], "HURTS"); self.assertTrue(rd["c"]["h_p"]["side_by_side"])
        out = []; R.fit_report(P, root=t.root, out=out.append, n=200); text = "\n".join(out)
        for name in ("quiet      ", "steady busy", "CPU busy   ", "link + CPU ", "whole run  "):
            self.assertIn(f"  {name}: ", text)
        self.assertNotIn("on-off", text)
        self.assertRegex(text, r"h - p -1\.00 \+- 0\.00[^|]* -> HELPS")
        d = R.drive_session(P, root=t.root, n=200)                                                # the runner's closing summary reads the same types
        self.assertEqual(list(d), ["q", "t", "c", "x", "whole"])

    def test_the_busy_phases_of_the_link_are_the_ones_with_traffic(self):
        seg = read(os.path.join(REPO, "tools", "analysis", "analyze_network_preload.py"))
        self.assertIn('busy = [j for j, c in enumerate(sched) if c in ("t", "o", "x", "y")]', seg)      # 12-15: y (the link + the drive) has traffic too


class TheCheckThatTheCpuJobRanInItsPhasesAndInNoOther(unittest.TestCase):
    ARM = "lm_zxvh_s16b4"

    def arm(self, on=((3, 300, 400), (5, 500, 600), (7, 700, 800), (9, 900, 1000)), died=False, workers=44, end=True, **cpu):
        t = Tree(self); lines = []
        for k, a, b in on:
            lines += [f"10:00:01 CPU ON at feed {k * 200} phase {k} (job pid 1, 44 workers)", f"CPUJOB START t={t.t0 + a} workers={workers} buf_mb=256",
                      f"CPUJOB t={t.t0 + a + 1} workers={workers} gb_s=300.0", f"CPUJOB END t={t.t0 + b} workers={workers} secs={b - a} gb=1",
                      f"10:00:02 CPU OFF at feed {(k + 1) * 200} phase {k + 1}"]
        if died:
            lines.append("10:00:03 CPU JOB DIED at feed 650 phase 3")
        if end:
            lines.append("10:00:09 DRIVER END")
        t.cot(self.ARM, SCHEDULE, 200, lines)
        t.cpu(self.ARM, cpu.pop("busy_spans", [(a, b) for _k, a, b in on]), **cpu)
        return t.root

    def test_a_job_that_followed_the_schedule_passes(self):
        self.assertEqual(R.cpu_effect(self.ARM, root=self.arm()), [])
        self.assertEqual(R.cpu_effect(self.ARM, live=True, root=self.arm(on=((3, 300, 400),), end=False)), [])   # in the run: what has happened so far

    def test_what_fails_it(self):
        why = lambda **kw: "; ".join(R.cpu_effect(self.ARM, root=self.arm(**kw)))  # noqa: E731
        self.assertIn("3 CPU-job starts, registered 4", why(on=((3, 300, 400), (5, 500, 600), (7, 700, 800))))
        self.assertIn("starts in phases [] / [1, 5, 7, 9], registered [] / [3, 5, 7, 9]", why(on=((1, 100, 200), (5, 500, 600), (7, 700, 800), (9, 900, 1000))))
        self.assertIn("the CPU job died inside a phase", why(died=True))
        self.assertIn("the driver did not end", why(end=False))
        self.assertIn("CPU 60 % busy while its job ran, registered at least 85 %", why(busy=60))
        self.assertIn("a CPU job started with ['4'] workers, the driver's count is 44", why(workers=4))
        self.assertIn("CPU 40 % busy on average while no CPU job ran, registered under 30 %", why(quiet=40))
        t = Tree(self); t.cot(self.ARM, SCHEDULE, 200, ["10:00:09 DRIVER END"]); t.cpu(self.ARM, [])
        self.assertIn("no CPU job wrote its START line", "; ".join(R.cpu_effect(self.ARM, root=t.root)))

    def test_a_schedule_without_a_cpu_letter_is_never_asked(self):
        t = Tree(self); t.cot(self.ARM, "q,t,q,o,q,t,q,o,q,o", 200, ["10:00:03 CPU JOB DIED at feed 650 phase 3"]); t.cpu(self.ARM, [], quiet=99)
        self.assertEqual(R.cpu_effect(self.ARM, root=t.root), [])
        self.assertEqual(R.cpu_effect("lm_zxvq_s16b4", root=t.root), [])                             # no driver log at all

    def test_the_arms_effect_check_carries_it_and_wants_the_traffic_on_in_an_x_phase(self):
        src = read(os.path.join(REPO, "tools", "analysis", "analyze_network_preload.py"))
        body = src[src.index("def effect(arm, live=False, root=None):"):src.index("def cpu_effect(")]
        self.assertIn("reasons += cpu_effect(arm, live=live, root=root)", body)
        t = Tree(self)
        t.cot(self.ARM, "q,x,q", 2, ["10:00:01 TWINNET ON at feed 2 phase 1 (8 flows, steady)", "10:00:02 TWINNET OFF at feed 4 phase 2"])
        write(os.path.join(t.root, "logs", f"ttft_feed_{self.ARM}.jsonl"), "{}\n" * 6)
        self.assertEqual(A.effect(self.ARM, live=True, root=t.root), (True, []))
        t.cot(self.ARM, "q,x,q", 2, [])
        self.assertIn("phase 1 (x) has no TWINNET ON", "; ".join(A.effect(self.ARM, live=True, root=t.root)[1]))
        t.cot(self.ARM, "q,c,q", 2, ["10:00:01 TWINNET ON at feed 2 phase 1 (8 flows, steady)"])
        self.assertIn("TWINNET ON in phase 1, which is not such a phase", "; ".join(A.effect(self.ARM, live=True, root=t.root)[1]))


# ====================================================================================================== the runner
class TheRunnersSchedule(unittest.TestCase):
    T = read(RUNNER)

    def test_the_option_and_its_refusals_before_anything_is_loaded(self):
        self.assertEqual(subprocess.run(["bash", "-n", RUNNER], capture_output=True).returncode, 0)
        for env, why in (({"RLKV_T282_SCHEDULE": "busy"}, "RLKV_T282_SCHEDULE must be link, cpu or ssd, not 'busy'"),        # 12-15: ssd too
                         ({"RLKV_T282_SCHEDULE": "cpu", "RLKV_T282_CPU_CORES": "all"}, "RLKV_T282_CPU_CORES must be a core list like 0-43, not 'all'")):
            r = subprocess.run(["bash", RUNNER, "zz7"], capture_output=True, text=True, env=dict(CLEAN_ENV, **env), timeout=30)
            self.assertEqual(r.returncode, 2, r.stdout); self.assertIn(why, r.stdout)
        self.assertLess(self.T.index("RLKV_T282_CPU_CORES must be"), self.T.index(". <(library)"))
        self.assertFalse(os.path.exists(os.path.join(REPO, "logs", "t282_network_cache_on_a_drive_zz7_chain.log")))

    def test_the_schedule_is_ten_phases_of_200_with_quiet_between_the_loaded_ones(self):
        self.assertIn(f'[ "$SCHED_OPT" = cpu ] && SCHEDULE="{SCHEDULE}"', self.T)
        self.assertIn("SCHED_OPT=${RLKV_T282_SCHEDULE:-link}", self.T)
        self.assertIn('NREQ=2000; PH=200; SCHEDULE="q,t,q,o,q,t,q,o,q,o"; LIST="${LMP}vv_s16b4|V', self.T)         # the default is as it was
        s = SCHEDULE.split(",")
        self.assertEqual(len(s), 10); self.assertEqual(s[0::2], ["q"] * 5)
        self.assertEqual(sorted(set(s)), ["c", "q", "t", "x"]); self.assertEqual((s.count("c"), s.count("x"), s.count("t")), (2, 2, 1))
        self.assertIn('[ "$DMODE" = full ] || { say "ABORT: the CPU-busy schedule', self.T)

    def test_the_cpu_job_is_the_dynamic_runs_kept_off_the_cache_servers_cores(self):
        self.assertIn("CPU_WORKERS=$(( $(nproc) - 4 )); CPU_BUF_MB=256;", self.T)
        self.assertIn('CPUJOB_CMD="taskset -c $CPU_CORES .venv/bin/python3 tools/cotenants/cpu_cotenant.py --workers $CPU_WORKERS --buf-mb $CPU_BUF_MB"', self.T)
        self.assertIn("CPU_CORES=${RLKV_T282_CPU_CORES:-0-$(( $(nproc) - 5 ))}", self.T)
        dyn = read(os.path.join(REPO, "experiments", "ttft_under_changing_load", "run_changing_load_three_models.sh"))
        self.assertIn("CPU_WORKERS=$(( $(nproc) - 4 )); CPU_BUF_MB=256", dyn)                         # the same job as the dynamic run's
        block = self.T[self.T.index('if [ "$SCHED_OPT" = cpu ]; then\n  [ "$DMODE" = full ]'):self.T.index("run_cell() {")]
        order = ["cores_apart \"$CPU_CORES\" \"$KV_CTL\"", "--workers 1 --buf-mb 16 --secs 2", 'export RLKV_COTENANT_CPUJOB="$CPUJOB_CMD"',
                 'foreign_ok "the session\'s first arm" || exit 1', "cpu_link_check ||", "else\n  unset RLKV_COTENANT_CPUJOB"]
        pos = [block.index(x) for x in order]; self.assertEqual(pos, sorted(pos))
        self.assertIn('if [ "$SCHED_OPT" = cpu ]; then foreign_ok "$ARM" || return 3; fi', fn(self.T, "run_cell"))
        self.assertIn("cpu_cotenant.py foreign --secs \"$FOREIGN_S\" --pct 50", fn(self.T, "foreign_ok"))

    @unittest.skipUnless(NCPU >= 2 and shutil.which("taskset"), "needs two cores and taskset")
    def test_the_cache_servers_cores_are_read_from_the_process_itself(self):
        tmp = tempfile.mkdtemp(prefix="cpubusy_core_", dir="/tmp"); self.addCleanup(shutil.rmtree, tmp, True)
        fake = os.path.join(tmp, "kv_server.py"); write(fake, "import time\ntime.sleep(120)\n")
        allowed = sorted(os.sched_getaffinity(0)); last, first = allowed[-1], allowed[0]
        p = subprocess.Popen(["taskset", "-c", str(last), sys.executable, fake, "--host", "127.0.0.1", "--ctl-port", "59123"])
        self.addCleanup(lambda: (p.kill(), p.wait()))
        time.sleep(0.5)
        run = lambda cores, port: bash(fn(self.T, "cores_apart") + f'cores_apart "{cores}" {port}\n')  # noqa: E731
        r = run(str(first), 59123); self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn(f"the cache server (pid {p.pid}) is pinned to cores {last}, apart from the CPU job cores {first}", r.stdout)
        r = run(f"{first}-{last}", 59123); self.assertEqual(r.returncode, 1)
        self.assertIn(f"may run on cores {last}, which meet the CPU job cores {first}-{last}", r.stdout)
        r = run(str(first), 59124); self.assertEqual(r.returncode, 1); self.assertIn("no process runs kv_server.py with --ctl-port 59124", r.stdout)

    def check(self, step_bytes, pct=90, rc=0):
        tmp = tempfile.mkdtemp(prefix="cpubusy_chk_", dir="/tmp"); self.addCleanup(shutil.rmtree, tmp, True)
        os.makedirs(os.path.join(tmp, "logs")); write(os.path.join(tmp, "n"), "0\n"); write(os.path.join(tmp, "b"), "0\n")
        job = os.path.join(tmp, "job.sh"); write(job, '#!/bin/bash\necho "CPUJOB START t=1 workers=4 buf_mb=256"\nexec sleep 60\n', 0o755)
        pre = (f'T={tmp}\nsay() {{ echo "SAY $*"; }}\ntraffic_off() {{ echo off > "$TRAFFIC_CMD"; }}\nsleep() {{ command sleep 0.3; }}\n'
               f'timeout() {{ return {rc}; }}\n'
               'cat() { case "$1" in /sys/*) local n; n=$(command cat "$T/n"); echo "$n"; echo $((n + STEP)) > "$T/n";; *) command cat "$@";; esac; }\n'
               f'busy_now() {{ local k; k=$(command cat "$T/b"); echo $((k + 1)) > "$T/b"; [ "$k" = 0 ] && echo "0 0" || echo "1000 {1000 - pct * 10}"; }}\n'
               f'SUFFIX=zz7; FLOWS=8; TRAFFIC_CMD=$T/cmd; MID_IF=mid0; TWIN_API=x; TWIN_PATH=y; KV_HOST=h; KV_CTL=1; STEP={step_bytes}\n'
               f'CPU_WORKERS=4; CPU_BUF_MB=256; CPU_CHECK_S=15; CPU_MIN_BUSY=85; LINK_MIN_MBPS=600; CPUJOB_CMD={job}\n')
        r = bash(pre + fn(self.T, "cpu_link_check") + 'cpu_link_check; echo "RC=$?"; echo "CMD=$(command cat $TRAFFIC_CMD)"\n', cwd=tmp)
        return r.stdout + r.stderr

    def test_the_check_before_the_first_arm_runs_the_job_and_the_traffic_together(self):
        out = self.check(15 * 10**9)
        self.assertIn("SAY   the CPU job and the link's traffic together for 15 s, no engine: the box 90 % busy, the middle link 1000 MB/s\n", out)
        self.assertIn("RC=0", out); self.assertIn("CMD=off", out)                                   # the traffic is switched off again
        out = self.check(3 * 10**9)
        self.assertIn("the middle link 200 MB/s -- FAILED: the middle link carried 200 MB/s beside the CPU job, under 600", out); self.assertIn("RC=1", out)
        out = self.check(15 * 10**9, pct=40); self.assertIn("FAILED: the box was 40 % busy, under 85 %;", out); self.assertIn("RC=1", out)
        out = self.check(15 * 10**9, rc=1)
        self.assertIn("the twin gave no state for the path within 5 s; the cache server did not answer within 5 s;", out); self.assertIn("RC=1", out)

    def test_it_never_reads_as_an_engine_or_a_client_to_a_detector(self):
        for bad in ("vllm serve", "bench_client.py"):
            self.assertNotIn(bad, self.T)


STUB_LIBRARY = CD.STUB_LIBRARY.replace('arm_env() { :; }\n', 'arm_env() { :; }\nFIT_KINDS="F G H I"\n').replace(
    'lm_run() { say "STUB lm_run $*"', 'lm_run() { say "STUB lm_run $*"; say "STUB CPUJOB=${RLKV_COTENANT_CPUJOB:-none}"')


@unittest.skipUnless(os.path.exists(os.path.join(REPO, ".venv_lmcache", "bin", "python3")) and NCPU >= 2 and shutil.which("taskset"),
                     "LMCache's Python (.venv_lmcache), two cores and taskset are needed: no pinned cache server to run against")
class TheWholeRunnerOnTheCpuSchedule(unittest.TestCase):
    """The runner file run whole in a temporary tree (as tests/test_network_cache_on_a_drive.py does): a stub library, a REAL
    kv_server.py with its disk store on 127.0.0.1 PINNED to the last core, the CPU job's cores set to the first core, and the
    dynamic run's look for other users answered by a stub (another user's work on this shared box must not turn the test red)."""

    @classmethod
    def setUpClass(cls):
        import socket
        assert "FIT_KINDS" in STUB_LIBRARY and "STUB CPUJOB" in STUB_LIBRARY
        cls.tree = tempfile.mkdtemp(prefix="cpubusy_whole_", dir="/tmp"); nt = os.path.join(cls.tree, "experiments", "network_tier")
        for sub in ("experiments/network_tier", "logs", "results/prefetch_ceiling", "tier/kv_cache_store", "bin", ".venv/bin"):
            os.makedirs(os.path.join(cls.tree, sub))
        for link in ("tools", ".venv_lmcache"):
            os.symlink(os.path.join(REPO, link), os.path.join(cls.tree, link))
        write(os.path.join(cls.tree, ".venv", "bin", "python3"),
              '#!/bin/sh\ncase " $* " in *" foreign "*) echo "STUB foreign check"; exit "${STUB_FOREIGN_RC:-0}";; esac\n'
              f'exec {os.path.join(REPO, ".venv", "bin", "python3")} "$@"\n', 0o755)
        for f in ("run_network_cache_on_a_drive.sh", "kv_server.py", "kv_server_ctl.py", "kv_disk_store.py", "kv_server_throughput.py"):
            shutil.copy(os.path.join(NT, f), os.path.join(nt, f))
        write(os.path.join(nt, "run_network_preload.sh"), STUB_LIBRARY)
        write(os.path.join(cls.tree, "bin", "pgrep"), "#!/bin/sh\nexit 1\n", 0o755)
        write(os.path.join(cls.tree, "bin", "mountpoint"), "#!/bin/sh\nexit 0\n", 0o755)
        socks = [socket.socket() for _ in range(2)]
        for s in socks:
            s.bind(("127.0.0.1", 0))
        cls.port, cls.ctl = (s.getsockname()[1] for s in socks)
        for s in socks:
            s.close()
        allowed = sorted(os.sched_getaffinity(0)); cls.first, cls.last = allowed[0], allowed[-1]
        cls.store = os.path.join(cls.tree, "tier", "kv_cache_store")
        cls.out = open(os.path.join(cls.tree, "logs", "server.out"), "w")
        cls.srv = subprocess.Popen(["taskset", "-c", str(cls.last), os.path.join(REPO, ".venv_lmcache", "bin", "python3"), os.path.join(nt, "kv_server.py"),
                                    "--host", "127.0.0.1", "--port", str(cls.port), "--ctl-port", str(cls.ctl), "--disk-dir", cls.store, "--disk-cap-gb", "1"],
                                   stdout=cls.out, stderr=subprocess.STDOUT, env=dict(CLEAN_ENV, CUDA_VISIBLE_DEVICES=""))
        end = time.time() + 180
        while time.time() < end and cls.srv.poll() is None:
            if subprocess.run([sys.executable, os.path.join(nt, "kv_server_ctl.py"), "ping", "--host", "127.0.0.1", "--port", str(cls.ctl)], capture_output=True).returncode == 0:
                return
            time.sleep(0.5)
        cls.tearDownClass()
        raise RuntimeError("the cache server did not come up: " + read(os.path.join(cls.tree, "logs", "server.out"))[-600:])

    @classmethod
    def tearDownClass(cls):
        if cls.srv.poll() is None:
            cls.srv.kill()
        cls.srv.wait(); cls.out.close()
        shutil.rmtree(cls.tree, ignore_errors=True)

    def session(self, suffix, env=None):
        e = dict(CLEAN_ENV, PATH=os.path.join(self.tree, "bin") + os.pathsep + CLEAN_ENV["PATH"], RLKV_T282_MODE="full", RLKV_T282_CAP_GB="1",
                 RLKV_T282_TIER_ROOT=os.path.join(self.tree, "tier"), STUB_KV_PORT=str(self.port), STUB_KV_CTL=str(self.ctl), CUDA_VISIBLE_DEVICES="",
                 RLKV_T282_SCHEDULE="cpu", RLKV_T282_CPU_CORES=str(self.first), RLKV_T282_ARMS="p h")
        e.update(env or {})
        r = subprocess.run(["bash", os.path.join(self.tree, "experiments", "network_tier", "run_network_cache_on_a_drive.sh"), suffix], capture_output=True, text=True,
                           env=e, timeout=600)
        lg = os.path.join(self.tree, "logs", f"t282_network_cache_on_a_drive_{suffix}_chain.log")
        return r.returncode, (read(lg) if os.path.exists(lg) else "") + r.stdout + r.stderr

    def lg(self, name):
        return os.path.join(self.tree, "logs", name)

    def test_1_a_session_of_two_arms_on_the_cpu_schedule(self):
        rc, log = self.session("zzc")
        self.assertEqual(rc, 0, log[-3000:])
        job = f"taskset -c {self.first} .venv/bin/python3 tools/cotenants/cpu_cotenant.py --workers {NCPU - 4} --buf-mb 256"
        steps = [f"the CPU-busy schedule: the dynamic run's CPU job, {NCPU - 4} workers x 256 MB on cores {self.first}", "STUB foreign check",
                 "NOTE: the CPU-and-link check is not run in a test tree",
                 f"session zzc (forward): lm_zzcvp_s16b4 lm_zzcvh_s16b4 | 2000 requests, schedule {SCHEDULE} of 200",
                 "cell lm_zzcvp_s16b4: kind P", f"STUB lm_run lm_zzcvp_s16b4 P 2000 {SCHEDULE} 200", f"STUB CPUJOB={job}",
                 "cell lm_zzcvh_s16b4: kind H", f"STUB lm_run lm_zzcvh_s16b4 H 2000 {SCHEDULE} 200", "analysis",
                 "(400 GB behind the cache server), session lm_zzc", "T285 decision 2 fetches what fits", "=== T282 COMPLETE full zzc ( lm_zzcvp_s16b4 lm_zzcvh_s16b4) ==="]
        pos = [log.find(s) for s in steps]
        self.assertNotIn(-1, pos, [s for s, p in zip(steps, pos) if p < 0] + [log[-2500:]]); self.assertEqual(pos, sorted(pos), list(zip(steps, pos)))
        self.assertRegex(log, rf"the cache server \(pid {self.srv.pid}\) is pinned to cores {self.last}, apart from the CPU job cores {self.first}; its selftest: CPUJOB t=\d+ workers=1 gb_s=")
        self.assertEqual(log.count("STUB foreign check"), 3)                                        # before the session's first arm and before each arm
        self.assertNotIn("ABORT", log); self.assertNotIn("PENDING", log)
        self.assertFalse(os.path.exists(self.lg("T282_HOLD"))); self.assertFalse(os.path.exists(self.lg("ARM_ALERT")))

    def test_2_the_job_is_refused_on_the_cache_servers_cores_and_in_the_pilot(self):
        rc, log = self.session("zzd", env={"RLKV_T282_CPU_CORES": f"{self.first}-{self.last}"})
        self.assertEqual(rc, 1); self.assertIn("ABORT: the CPU job must stay off the cache server's cores: the cache server", log)
        self.assertNotIn("cell lm_zzd", log); self.assertNotIn("STUB foreign check", log)
        rc, log = self.session("zze", env={"RLKV_T282_MODE": "pilot", "RLKV_T282_ARMS": "u"})
        self.assertEqual(rc, 1); self.assertIn("ABORT: the CPU-busy schedule (RLKV_T282_SCHEDULE=cpu) is the full session's", log)

    def test_3_another_users_work_on_the_cpu_stops_the_session_with_a_hold(self):
        self.addCleanup(lambda: [os.remove(self.lg(f)) for f in ("T282_HOLD", "ARM_ALERT") if os.path.exists(self.lg(f))])
        rc, log = self.session("zzf", env={"STUB_FOREIGN_RC": "1"})
        self.assertEqual(rc, 1); self.assertIn("OTHER USER'S WORK on the CPU before the session's first arm -- the CPU job is not started; logs/T282_HOLD set", log)
        self.assertTrue(os.path.exists(self.lg("T282_HOLD"))); self.assertIn("T282_OTHER_USER", read(self.lg("ARM_ALERT")))
        self.assertNotIn("cell lm_zzf", log)


# ====================================================================================================== the launcher
class TheLauncher(unittest.TestCase):
    T = read(LAUNCHER)

    def gate(self, schedule, status, mode="full"):
        tmp = tempfile.mkdtemp(prefix="cpubusy_ln_", dir="/tmp"); self.addCleanup(shutil.rmtree, tmp, True)
        note = os.path.join(tmp, "note.md"); write(note, f"# x\n\n**Status: {status} (x)**\n")
        seg = self.T[self.T.index('case "${RLKV_T282_SCHEDULE:-link}" in'):self.T.index("FIT_NOTE=")]
        env = {"RLKV_T282_SCHEDULE": schedule} if schedule else {}
        r = bash(f'stop() {{ echo "STOP $1"; exit 1; }}\nMODE={mode}; RUNNER=experiments/network_tier/run_network_cache_on_a_drive.sh; CPU_NOTE={note}\n' + seg + "echo PASSED\n",
                 cwd=REPO, env=env)
        return r.stdout

    def test_the_cpu_schedule_runs_only_on_its_own_binding_registration(self):
        self.assertEqual(subprocess.run(["bash", "-n", LAUNCHER], capture_output=True).returncode, 0)
        self.assertIn("CPU_NOTE=docs/notes/network_cpu_busy_phases_2026-12-11.md\n", self.T)
        self.assertEqual(self.gate(None, "DRAFT"), "PASSED\n"); self.assertEqual(self.gate("link", "DRAFT"), "PASSED\n")
        self.assertEqual(self.gate("cpu", "BINDING"), "PASSED\n")
        self.assertIn("does not read 'Status: BINDING' -- RLKV_T282_SCHEDULE=cpu", self.gate("cpu", "DRAFT"))
        self.assertIn("STOP RLKV_T282_SCHEDULE=cpu is the full session's schedule", self.gate("cpu", "BINDING", mode="pilot"))
        self.assertIn("STOP RLKV_T282_SCHEDULE must be link, cpu or ssd, not 'busy'", self.gate("busy", "BINDING"))       # 12-15: ssd too

    def test_every_named_cell_must_be_unused(self):
        seg = self.T[self.T.index('if [ "${RLKV_T282_SCHEDULE:-link}" = cpu ]; then'):self.T.index("# the store emptied BEFORE the gate")]
        tmp = tempfile.mkdtemp(prefix="cpubusy_nm_", dir="/tmp"); self.addCleanup(shutil.rmtree, tmp, True)
        os.makedirs(os.path.join(tmp, "results", "prefetch_ceiling")); os.makedirs(os.path.join(tmp, "logs"))
        write(os.path.join(tmp, "results", "prefetch_ceiling", "lm_zzcvq_s16b4.json"), "{}")
        run = lambda env: bash('stop() { echo "STOP $1"; exit 1; }\nSESSIONS=("zzc forward")\n' + seg + "echo PASSED\n", cwd=tmp, env=env).stdout  # noqa: E731
        self.assertIn("STOP results/prefetch_ceiling/lm_zzcvq_s16b4.json exists -- the session name is taken", run({"RLKV_T282_SCHEDULE": "cpu", "RLKV_T282_ARMS": "p h q i"}))
        self.assertEqual(run({"RLKV_T282_SCHEDULE": "cpu", "RLKV_T282_ARMS": "p h"}), "PASSED\n")
        self.assertEqual(run({"RLKV_T282_ARMS": "p h q i"}), "PASSED\n")                               # the default schedule: the launcher's own checks, as before

    def test_the_schedule_reaches_the_runner_through_the_environment(self):
        self.assertIn('RLKV_T282_MODE=$MODE RLKV_T282_STORE_DIR=$STORE_DIR RLKV_T282_CAP_GB=$CAP_GB RLKV_T282_CLEAR_WAIT_S=$CLEAR_WAIT_S bash "$RUNNER" "$SFX" "$S_ORDER"', self.T)
        self.assertNotIn("unset RLKV_T282_SCHEDULE", self.T); self.assertNotIn("unset RLKV_T282_CPU_CORES", self.T)


# ====================================================================================================== the documents
class TheDocuments(unittest.TestCase):
    def test_the_registration_is_a_draft_or_binding_with_its_case_its_readings_and_its_limits(self):
        n = read(NOTE)
        self.assertRegex("\n".join(n.splitlines()[:5]), r"\*\*Status: (DRAFT|BINDING)")
        for needle in (SCHEDULE.replace(",", " "), "RLKV_T282_SCHEDULE=cpu", "h - p", "i - q", "fails if", "CPU busy", "link + CPU", "taskset -c 0-43",
                       "540 MB/s", "44 workers", "--fit-session", "Disclosures"):
            self.assertIn(needle, n, needle)
        self.assertNotRegex(n, r"\bfalsif")

    def test_the_notes_numbers_are_the_codes(self):
        n = read(NOTE); t = read(RUNNER)
        self.assertIn(f'SCHEDULE="{SCHEDULE}"', t)
        self.assertIn("CPU_MIN_BUSY=85; LINK_MIN_MBPS=600; FOREIGN_S=60", t); self.assertEqual(R.CPU_MAX_QUIET, 30.0)
        for needle in ("85 %", "600 MB/s", "30 %", "60 s"):
            self.assertIn(needle, n, needle)

    def test_the_readmes_and_the_names_table_carry_it(self):
        self.assertIn("RLKV_T282_SCHEDULE=cpu", read(os.path.join(NT, "README.md")))
        self.assertIn("network_cpu_busy_phases_2026-12-11.md", read(os.path.join(NT, "README.md")))
        self.assertIn("network_cpu_busy_phases_2026-12-11.md", read(os.path.join(REPO, "docs", "NAMES.md")))
        self.assertIn("test_network_cpu_busy_phases.py", read(os.path.join(REPO, "docs", "NAMES.md")))
        self.assertIn("RLKV_T282_SCHEDULE", read(os.path.join(REPO, "config", "README.md")))
        self.assertIn("RLKV_T282_SCHEDULE=cpu", read(os.path.join(REPO, "experiments", "README.md")))
        self.assertIn("letter `x`", read(os.path.join(REPO, "tools", "README.md")))

    def test_the_new_files_have_descriptive_names_and_say_nothing_of_the_drives_health(self):
        for p in (NOTE, os.path.abspath(__file__)):
            self.assertNotRegex(os.path.basename(p), r"(?i)\bt\d{3}|step\d|slide\d")
        self.assertNotRegex(read(NOTE), r"(?i)\bwear\b|worn|TBW|drive (problem|fault|failure)|failing drive")


if __name__ == "__main__":
    unittest.main()
