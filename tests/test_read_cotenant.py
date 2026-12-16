"""12-16: the SSD-busy job that reads (tools/cotenants/read_cotenant.py), its place in the driver, and the check that it ran."""
import os
import subprocess
import sys
import tempfile
import threading
import time
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
import _paths  # noqa: E402,F401
import analyze_changing_load_pilot as CL  # noqa: E402
import read_cotenant as R  # noqa: E402

MB = 1 << 20
JOB = os.path.join(REPO, "tools", "cotenants", "read_cotenant.py")
DRIVER = os.path.join(REPO, "tools", "cotenants", "cotenant_schedule.sh")


def small_set(d, n=2, size=8 * MB):
    """n whole files of `size`, as prepare() makes them."""
    R.prepare(d, n * size / 1e9, file_bytes=size, direct=False, block=MB)
    return R.data_files(d, n * size / 1e9, file_bytes=size)


class TheJob(unittest.TestCase):
    def test_prepare_completes_a_partial_set_and_keeps_whole_files(self):
        with tempfile.TemporaryDirectory() as d:
            files = small_set(d); self.assertEqual([os.path.basename(f) for f in files], ["r000", "r001"])
            before = os.stat(files[0]).st_mtime_ns
            with open(files[1], "r+b") as fh:
                fh.truncate(MB)
            self.assertEqual(R.data_files(d, 16 * MB / 1e9, file_bytes=8 * MB), [], "a short file is no data set")
            self.assertEqual(R.prepare(d, 16 * MB / 1e9, file_bytes=8 * MB, direct=False, block=MB), 1)
            self.assertEqual(os.stat(files[0]).st_mtime_ns, before); self.assertEqual(os.path.getsize(files[1]), 8 * MB)

    def test_it_reads_until_told_and_writes_nothing(self):
        with tempfile.TemporaryDirectory() as d:
            files = small_set(d); stop = threading.Event(); out = {}
            t = threading.Thread(target=lambda: out.update(R.run(files, 4, stop, direct=False, every=0.05))); t.start(); time.sleep(0.3)
            stop.set(); t.join(5)
            self.assertGreater(out["read"], 8 * MB); self.assertEqual((out["capped"], out["errors"]), (False, 0))
            self.assertEqual(sorted(os.listdir(d)), ["r000", "r001"]); self.assertEqual([os.path.getsize(f) for f in files], [8 * MB] * 2)

    def test_its_cap_and_a_failed_read_are_reported(self):
        with tempfile.TemporaryDirectory() as d:
            files = small_set(d)
            self.assertTrue(R.run(files, 2, threading.Event(), max_bytes=4 * MB, direct=False)["capped"])
            out = R.run([files[0], os.path.join(d, "gone")], 2, threading.Event(), direct=False)
            self.assertEqual(out["errors"], 2); self.assertIn("gone", out["last_error"])

    def test_the_preflight_makes_the_set_and_fails_a_slow_or_broken_job(self):
        with tempfile.TemporaryDirectory() as d:
            kw = dict(file_bytes=8 * MB, direct=False, secs=0.3)
            ok, line = R.preflight(d, 16 * MB / 1e9, 2, floor=1.0, **kw); self.assertTrue(ok, line); self.assertIn("READJOB OK threads=2", line); self.assertIn("made=2", line)
            ok, line = R.preflight(d, 16 * MB / 1e9, 2, floor=1e9, **kw); self.assertFalse(ok); self.assertIn("READJOB FAILED", line)

    def test_without_its_data_set_or_paced_it_refuses(self):
        with tempfile.TemporaryDirectory() as d:
            r = subprocess.run([sys.executable, JOB, "--data", d, "--secs", "1"], capture_output=True, text=True, timeout=30)
            self.assertEqual(r.returncode, 2); self.assertIn("--prepare", r.stderr)
            r = subprocess.run([sys.executable, JOB, "--data", d, "--rate-mbps", "100"], capture_output=True, text=True, timeout=30)
            self.assertEqual(r.returncode, 2); self.assertIn("not paced", r.stderr)


FAKE = '''import signal, sys, time
signal.signal(signal.SIGTERM, lambda *a: (print("DONE 490000000000 0 0 ''", flush=True), sys.exit(0)))
print("FAKE " + " ".join(sys.argv[1:]), flush=True)
while True: time.sleep(0.05)
'''


class TheDriver(unittest.TestCase):
    def drive(self, env, sched="q,s,q", rows=(0, 3, 6)):
        with tempfile.TemporaryDirectory() as d:
            feed, log = os.path.join(d, "feed"), os.path.join(d, "log"); open(feed, "w").close()
            p = subprocess.Popen(["bash", DRIVER, feed, log, os.path.join(d, "w"), sched, "3", "10000", "8"], cwd=REPO, env=dict(os.environ, **env),
                                 stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
            try:
                for n in rows:
                    with open(feed, "w") as fh:
                        fh.write("x\n" * n)
                    time.sleep(2.5)
                    if p.poll() is not None:
                        break
            finally:
                p.terminate(); out = p.communicate(timeout=20)[0]
            return p.returncode, out, open(log).read() if os.path.exists(log) else ""

    def test_reads_is_named_in_the_start_line_and_started_as_the_ssd_job(self):
        with tempfile.TemporaryDirectory() as d:
            fake = os.path.join(d, "fake.py"); open(fake, "w").write(FAKE)
            env = {"RLKV_COTENANT_SSD_JOB": "reads", "RLKV_COTENANT_WRITER": f"{sys.executable} {fake}"}
            _, _, log = self.drive(env)
        self.assertRegex(log, r"DRIVER START .* ssd_job=reads read_threads=128\n"); self.assertIn("SSD ON at feed 3 phase 1", log)
        self.assertIn("DONE 490000000000 0 0", log); self.assertRegex(log, r"SSD OFF at feed 6 phase 2")

    def test_the_default_is_the_writer_and_its_line_is_unchanged(self):
        with tempfile.TemporaryDirectory() as d:
            fake = os.path.join(d, "fake.py"); open(fake, "w").write(FAKE)
            _, _, log = self.drive({"RLKV_COTENANT_WRITER": f"{sys.executable} {fake}"}, rows=(0,))
        self.assertNotIn("ssd_job", log)
        t = read("tools", "cotenants", "cotenant_schedule.sh")
        self.assertIn('WRITER=${RLKV_COTENANT_WRITER:-".venv/bin/python3 tools/cotenants/cotenant_probe.py writer"}', t)
        self.assertIn('".venv/bin/python3 tools/cotenants/read_cotenant.py --threads $RTH"', t)

    def test_an_unknown_job_or_level_is_refused(self):
        for env in ({"RLKV_COTENANT_SSD_JOB": "both"}, {"RLKV_COTENANT_SSD_JOB": "reads", "RLKV_COTENANT_READ_THREADS": "many"}):
            rc, out, log = self.drive(env, rows=(0,))
            self.assertEqual((rc, log), (2, "")); self.assertIn("must be", out)


START = "12:00:00 DRIVER START schedule=q,s,q phase_reqs=200 max_gb_per_start=10000 cpu_workers=44 feed=f dir=d"


def a_log(reads=True, gb=1650, secs=340, capped=0, errors=0, threads=128):
    return (START + (f" ssd_job=reads read_threads={threads}" if reads else "") + "\n12:05:00 SSD ON at feed 200 phase 1 (writer pid 7, up to 10000 GB)\n"
            f"DONE {gb * 10**9} {capped} {errors} ''\n12:10:40 SSD OFF at feed 400 phase 2 after {secs} s\n13:00:00 DRIVER END\n")


class TheCheck(unittest.TestCase):
    def setUp(self):
        self.old = {k: os.environ.pop(k, None) for k in ("RLKV_COTENANT_SSD_JOB", "RLKV_COTENANT_READ_THREADS")}

    def tearDown(self):
        for k, v in self.old.items():
            os.environ.pop(k, None)
            if v is not None:
                os.environ[k] = v

    def test_the_job_that_ran_must_be_the_sessions(self):
        self.assertEqual(CL.ssd_job_bad(a_log(reads=False)), []); self.assertEqual(CL.ssd_job_bad(a_log(), "reads"), [])
        self.assertIn("was 'reads'", CL.ssd_job_bad(a_log())[0]); self.assertIn("was 'writer'", CL.ssd_job_bad(a_log(reads=False), "reads")[0])
        self.assertIn("64 threads", CL.ssd_job_bad(a_log(threads=64), "reads")[0])

    def test_a_slow_a_capped_and_a_failing_job_are_named(self):
        self.assertIn("read 1471 MB/s", CL.ssd_job_bad(a_log(gb=500), "reads")[0])
        self.assertIn("capped 1", CL.ssd_job_bad(a_log(capped=1), "reads")[0]); self.assertIn("errors 3", CL.ssd_job_bad(a_log(errors=3), "reads")[0])
        self.assertEqual(CL.ssd_job_bad(a_log(gb=20, secs=8), "reads"), [], "a start under 30 s has no rate to judge")

    def test_other_jobs_carries_it(self):
        os.environ["RLKV_COTENANT_SSD_JOB"] = "reads"
        self.assertTrue(any("'writer'" in b for b in CL.other_jobs(a_log(reads=False), "", live=True)["bad"]))


def read(*p):
    with open(os.path.join(REPO, *p)) as fh:
        return fh.read()


class TheRunners(unittest.TestCase):
    def test_each_proves_the_job_before_any_arm(self):
        for p in ("cpu_tier_rate_live/run_cpu_tier_rate_live.sh", "mooncake_traces_chat_and_agents/run_mooncake_traces.sh"):
            t = read("experiments", p); line = next(l for l in t.splitlines() if l.startswith('if [ "${RLKV_COTENANT_SSD_JOB:-writer}" = reads ]; then'))
            self.assertIn("read_cotenant.py --preflight", line); self.assertIn("exit 1", line); self.assertLess(t.index(line), t.index("\nfor C in $LIST; do"), p)

    def test_the_network_runner_takes_one_reading_job_and_counts_reads(self):
        t = read("experiments", "network_tier", "run_network_cache_on_a_drive.sh")
        self.assertIn("SSD_JOB=${RLKV_T282_SSD_JOB:-writer}", t); self.assertIn('c[1] if sys.argv[2] == "reads" else c[4]', t)
        self.assertIn("read_cotenant.py --threads $READ_THREADS", t); self.assertIn("WRITER_BUDGET_GB=100000", t)
        env = {k: v for k, v in os.environ.items() if not k.startswith("RLKV_")}
        for more, why in (({"RLKV_T282_SSD_JOB": "both"}, "RLKV_T282_SSD_JOB must be"), ({"RLKV_T282_SSD_JOB": "reads", "RLKV_T282_READ_THREADS": "0"}, "RLKV_T282_SSD_JOB must be"),
                          ({"RLKV_T282_SSD_JOB": "reads", "RLKV_T282_WRITERS": "2"}, "RLKV_T282_WRITERS must be 1")):
            e = dict(env, RLKV_T282_SCHEDULE="ssd", RLKV_T282_MODE="pilot", RLKV_T282_WRITERS="1", RLKV_T282_TIER_DRIVE="t500"); e.update(more)
            r = subprocess.run(["bash", os.path.join(REPO, "experiments", "network_tier", "run_network_cache_on_a_drive.sh"), "zz9"], capture_output=True, text=True, env=e, timeout=30)
            self.assertEqual(r.returncode, 2, r.stdout); self.assertIn(why, r.stdout)

    def test_the_documents_name_it(self):
        self.assertIn("`read_cotenant.py`", read("tools", "README.md")); self.assertIn("`read_cotenant.py`", read("docs", "NAMES.md"))
        self.assertIn("RLKV_COTENANT_SSD_JOB", read("config", "README.md")); self.assertIn("RLKV_T282_SSD_JOB", read("config", "README.md"))
        for p in (("tools", "cotenants", "read_cotenant.py"), ("tools", "cotenants", "cotenant_schedule.sh"), ("docs", "notes", "ssd_busy_by_reads_2026-12-16.md")):
            self.assertNotRegex(read(*p), r"(?i)\b(wear|stall|TBW)")

    def test_the_data_set_is_outside_every_cleared_folder(self):
        self.assertEqual(R.DATA, "/mnt/tier/busy_drive_reads")
        for p in ("cpu_tier_rate_live/run_cpu_tier_rate_live.sh", "mooncake_traces_chat_and_agents/run_mooncake_traces.sh", "network_tier/run_network_cache_on_a_drive.sh"):
            t = read("experiments", p)
            self.assertNotRegex(t, r"rm -rf [^\n]*/mnt/tier/(\*|\"| )"); self.assertNotIn("busy_drive_reads", t)


if __name__ == "__main__":
    unittest.main()
