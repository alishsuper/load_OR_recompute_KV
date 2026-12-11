"""T279, the network tier's third piece (12-05): the co-tenant driver's link phases (n, m), the runner's per-arm environments and
refusals, the launcher's refusals, and the reader on synthetic logs. Nothing here starts an engine, touches a GPU or needs root:
the runner is only run on its refusal paths (and skipped if the link kvnet0 exists, where it would go further)."""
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
sys.path.insert(0, os.path.join(REPO, "tools"))
import _paths  # noqa: E402,F401
import analyze_network_tier as A  # noqa: E402

DRIVER = os.path.join(REPO, "tools", "cotenants", "cotenant_schedule.sh")
RUNNER = os.path.join(REPO, "experiments", "network_tier", "run_network_tier.sh")
LAUNCHER = os.path.join(REPO, "experiments", "network_tier", "launch_network_tier.sh")
CLEAN_ENV = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}


def read(p):
    with open(p) as fh:
        return fh.read()


class TheDriversLinkPhases(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="t279drv_", dir="/tmp")
        self.fake = os.path.join(self.tmp, "fake_job.sh")
        with open(self.fake, "w") as fh:
            fh.write("#!/bin/bash\nexec sleep 300\n")
        os.chmod(self.fake, 0o755)
        self.feed = os.path.join(self.tmp, "feed.jsonl"); open(self.feed, "w").close()
        self.log = os.path.join(self.tmp, "cot.log")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def run_driver(self, schedule, steps):
        env = dict(CLEAN_ENV, RLKV_COTENANT_NETJOB=self.fake, RLKV_COTENANT_CPUJOB=self.fake, RLKV_COTENANT_WRITER=self.fake,
                   RLKV_COTENANT_NET_FLOWS="3")
        p = subprocess.Popen(["bash", DRIVER, self.feed, self.log, os.path.join(self.tmp, "w"), schedule, "2", "1", "2"], env=env)
        try:
            time.sleep(2.0)
            for rows in steps:
                with open(self.feed, "a") as fh:
                    fh.write("{}\n" * rows)
                time.sleep(2.5)
        finally:
            p.terminate(); p.wait(timeout=30)
        return read(self.log)

    def test_n_starts_and_stops_the_link_job_by_phase(self):
        log = self.run_driver("q,n,q", [2, 2])
        self.assertIn("net_flows=3 net_host=10.77.0.2", log.splitlines()[0])
        self.assertRegex(log, r"NET ON at feed 2 phase 1 \(job pid \d+, 3 flows to 10\.77\.0\.2\)")
        self.assertRegex(log, r"NET OFF at feed 4 phase 2")
        self.assertNotIn("CPU ON", log); self.assertNotIn("SSD ON", log)

    def test_m_runs_the_link_and_the_cpu_job_together(self):
        log = self.run_driver("m", [])
        self.assertRegex(log, r"NET ON at feed 0 phase 0"); self.assertRegex(log, r"CPU ON at feed 0 phase 0")
        self.assertIn("NET OFF at feed 0 (the arm's end)", log); self.assertIn("CPU OFF at feed 0 (the arm's end)", log)

    def test_an_old_schedule_logs_exactly_as_before(self):
        log = self.run_driver("q,c", [2])
        first = log.splitlines()[0]
        self.assertRegex(first, r"^\d\d:\d\d:\d\d DRIVER START schedule=q,c phase_reqs=2 max_gb_per_start=1 cpu_workers=2 feed=\S+ dir=\S+$")
        self.assertNotIn("NET", log)

    def test_bad_letters_and_flow_counts_are_refused(self):
        r = subprocess.run(["bash", DRIVER, self.feed, self.log, os.path.join(self.tmp, "w"), "q,z"], capture_output=True, text=True, env=CLEAN_ENV)
        self.assertEqual(r.returncode, 2); self.assertIn("q, s, c, b, n, m", r.stdout)
        r = subprocess.run(["bash", DRIVER, self.feed, self.log, os.path.join(self.tmp, "w"), "n"], capture_output=True, text=True,
                           env=dict(CLEAN_ENV, RLKV_COTENANT_NET_FLOWS="0"))
        self.assertEqual(r.returncode, 2)


class TheRunnersArms(unittest.TestCase):
    def envs(self):
        t = read(RUNNER)
        body = t[t.index("KV_HOST=10.77.0.2"):t.index("arm_env()")]
        defs = "\n".join(ln for ln in body.splitlines() if re.match(r"^[A-Z_]+=", ln) and "$(" not in ln.split("=", 1)[0])
        snippet = defs + "\n" + t[t.index("arm_env()"):].split("\n", 1)[0] + "\nfor K in X N A E; do echo \"$K|$(arm_env $K)\"; done\n"
        out = subprocess.run(["bash", "-c", snippet], capture_output=True, text=True, env=dict(CLEAN_ENV, RLKV_T279_QUIET_MBPS="700")).stdout
        return {ln.split("|", 1)[0]: ln.split("|", 1)[1] for ln in out.splitlines() if "|" in ln}

    def test_every_arm_loads_from_the_remote_tier_and_nothing_from_a_disk(self):
        e = self.envs()
        self.assertEqual(sorted(e), ["A", "E", "N", "X"])
        for k, v in e.items():
            self.assertIn("LMCACHE_REMOTE_URL=lm://10.77.0.2:65432", v, k); self.assertIn("LMCACHE_REMOTE_SERDE=naive", v, k)
            self.assertNotIn("LMCACHE_LOCAL_DISK", v, k); self.assertIn("RLKV_FUSED_COPY_FIX=1", v, k)

    def test_the_arms_carry_their_policies(self):
        e = self.envs()
        for s in ("RLKV_SCHED_RULE=1", "RLKV_SCHED_NET_TIER=1", "RLKV_SCHED_NET_DEV=kvnet0", "RLKV_SCHED_DEVQ=1", "RLKV_SCHED_DEVQ_RS_MBPS=700",
                  "RLKV_SCHED_RATE_NOW=1", "RLKV_SCHED_DEVQ_NOPROBE=1", "RLKV_SCHED_FAST_SPLIT=1"):
            self.assertIn(s, e["X"])
        self.assertNotIn("RLKV_SCHED_OFFLINE", e["X"]); self.assertNotIn("RLKV_PREFETCH", e["X"])
        self.assertIn("LMCACHE_MIN_RETRIEVE_TOKENS=8192", e["N"]); self.assertNotIn("RLKV_SCHED_RULE", e["N"])
        self.assertNotIn("RLKV_SCHED_RULE", e["A"]); self.assertNotIn("MIN_RETRIEVE", e["A"])
        for s in ("RLKV_SCHED_OFFLINE=1", "RLKV_SCHED_OFFLINE_P_US=243", "RLKV_SCHED_OFFLINE_RS_MBPS=700", "RLKV_SCHED_NET_TIER=1"):
            self.assertIn(s, e["E"])
        self.assertNotIn("RLKV_SCHED_NET_DEV", e["E"]); self.assertNotIn("RLKV_SCHED_DEVQ=1", e["E"])

    def test_the_pilot_and_the_full_session(self):
        t = read(RUNNER)
        self.assertIn('NREQ=600; SCHEDULE="q,n,q"; LIST="${LMP}va_s16b4|A ${LMP}vx_s16b4|X"', t)
        self.assertIn('NREQ=2000; SCHEDULE="q,n,q,n,q,n,q,n,q,n"; LIST="${LMP}vx_s16b4|X ${LMP}vn_s16b4|N ${LMP}va_s16b4|A ${LMP}ve_s16b4|E"', t)
        self.assertIn('[ "$MODE" = pilot ] || { say "ABORT: RLKV_T279_QUIET_MBPS', t)   # a full run needs the pilot's measured rate

    def test_arm_alert_and_its_own_hold_stop_a_session_but_the_drive_hold_does_not(self):
        t = read(RUNNER)
        self.assertIn("[ -f logs/T279_HOLD ] && {", t); self.assertIn("[ -f logs/ARM_ALERT ] && {", t)
        self.assertNotIn("[ -f logs/DRIVE_HOLD ]", t)   # no SSD writer, no disk tier: the drive keeper's stop does not concern it
        self.assertIn("ctl clear", t); self.assertIn("d.get('keys') == 0 and d.get('bytes') == 0", t)   # an empty store before every arm

    def test_bad_arguments_are_refused_before_anything(self):
        r = subprocess.run(["bash", RUNNER, "zz9", "sideways"], capture_output=True, text=True, env=CLEAN_ENV)
        self.assertEqual(r.returncode, 2)
        r = subprocess.run(["bash", RUNNER, "zz9"], capture_output=True, text=True, env=dict(CLEAN_ENV, RLKV_T279_MODE="huge"))
        self.assertEqual(r.returncode, 2)

    @unittest.skipIf(os.path.exists("/sys/class/net/kvnet0"), "the link exists: the runner would go past its first refusal")
    def test_without_the_link_the_runner_stops_at_once(self):
        log = os.path.join(REPO, "logs", "t279_network_tier_zz8test_chain.log")
        try:
            r = subprocess.run(["bash", RUNNER, "zz8test"], capture_output=True, text=True, env=CLEAN_ENV, timeout=60)
            self.assertEqual(r.returncode, 1)
            self.assertIn("kvnet0 does not exist", read(log))
            self.assertFalse(os.path.exists(os.path.join(REPO, "logs", ".t279_network_tier_zz8test.lock")))
        finally:
            if os.path.exists(log):
                os.remove(log)


class TheLauncher(unittest.TestCase):
    def test_it_is_held_and_refuses_without_the_link_the_server_or_the_pilots_rate(self):
        t = read(LAUNCHER)
        self.assertIn("[ -f logs/T279_GO ] || touch logs/T279_HOLD", t)
        self.assertIn('ip link show kvnet0 >/dev/null 2>&1 || stop', t)
        self.assertIn("kv_server_ctl.py stats --host 10.77.0.2 --port 65433 >/dev/null 2>&1", t)
        self.assertIn('stop "RLKV_T279_QUIET_MBPS is not set', t)
        self.assertIn('[ -f logs/ARM_ALERT ] && stop', t)
        self.assertIn("tools/guards/chain_gate.sh \"$RUNNER\"", t)

    def test_the_drive_hold_is_reported_not_obeyed(self):
        t = read(LAUNCHER)
        self.assertNotRegex(t, r"\[ -f logs/DRIVE_HOLD \] && stop")
        self.assertRegex(t, r"\[ -f logs/DRIVE_HOLD \] && say")

    def test_its_quiet_check_cannot_match_itself(self):
        self.assertIn("grep -v 'launch_network_tier'", read(LAUNCHER))


class TheReader(unittest.TestCase):
    """Synthetic logs: a session with schedule q,n,q (PHASE_REQS 200, 600 requests)."""
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="t279rd_")
        os.makedirs(os.path.join(self.root, "logs")); os.makedirs(os.path.join(self.root, "results", "prefetch_ceiling"))
        self.t0 = int(time.time()) - 3600

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def hms(self, t):
        return time.strftime("%H:%M:%S", time.localtime(t))

    def arm(self, name, ttft_q, ttft_n, net_on=True, busy_mbps=900.0):
        L = os.path.join(self.root, "logs")
        lines = [f"{self.hms(self.t0)} DRIVER START schedule=q,n,q phase_reqs=200 max_gb_per_start=0 cpu_workers=44 feed=f dir=d net_flows=8 net_host=10.77.0.2"]
        if net_on:
            lines += [f"{self.hms(self.t0 + 100)} NET ON at feed 200 phase 1 (job pid 1, 8 flows to 10.77.0.2)",
                      f"{self.hms(self.t0 + 200)} NET OFF at feed 400 phase 2"]
        with open(os.path.join(L, f"cotenant_{name}.log"), "w") as fh:
            fh.write("\n".join(lines) + "\n")
        with open(os.path.join(L, f"ttft_feed_{name}.jsonl"), "w") as fh:
            fh.write("{}\n" * 600)
        with open(os.path.join(L, f"net_bytes_{name}.csv"), "w") as fh:
            fh.write("t,rx_bytes,tx_bytes\n"); rx = 0
            for t in range(self.t0, self.t0 + 300, 2):
                rx += int((busy_mbps if self.t0 + 100 < t <= self.t0 + 200 else 50.0) * 2e6)
                fh.write(f"{t}.00,{rx},0\n")
        res = [{"index": i, "ttft": (ttft_n if 200 <= i < 400 else ttft_q) + (i % 7) * 0.01, "error": None} for i in range(600)]
        json.dump({"summary": {}, "results": res}, open(os.path.join(self.root, "results", "prefetch_ceiling", f"{name}.json"), "w"))

    def test_effect_passes_when_the_link_job_followed_the_schedule(self):
        self.arm("lm_t1vx_s16b4", 1.0, 2.0)
        ok, why = A.effect("lm_t1vx_s16b4", root=self.root)
        self.assertTrue(ok, why)
        rates = A.link_rates("lm_t1vx_s16b4", root=self.root)
        self.assertGreater(min(rates["n"]), 800); self.assertLess(max(rates["q"]), 100)

    def test_effect_fails_without_a_net_on_or_with_an_idle_link(self):
        self.arm("lm_t2vx_s16b4", 1.0, 2.0, net_on=False)
        ok, why = A.effect("lm_t2vx_s16b4", root=self.root)
        self.assertFalse(ok); self.assertTrue(any("no NET ON" in w for w in why), why)
        self.arm("lm_t3vx_s16b4", 1.0, 2.0, busy_mbps=50.0)
        ok, why = A.effect("lm_t3vx_s16b4", root=self.root)
        self.assertFalse(ok); self.assertTrue(any("carried a median" in w for w in why), why)

    def test_the_session_reading_follows_the_paired_difference(self):
        # x 0.5 s faster than every baseline in every phase -> LEADS; then x equal to the best -> FOLLOWS
        self.arm("lm_s1vx_s16b4", 1.0, 1.5); self.arm("lm_s1vn_s16b4", 1.5, 2.0)
        self.arm("lm_s1va_s16b4", 1.6, 3.0); self.arm("lm_s1ve_s16b4", 1.7, 3.1)
        r = A.pooled(["lm_s1"], root=self.root, n=200)
        for key in ("q", "n", "whole"):
            self.assertEqual(r[key]["verdict"], "LEADS", (key, r[key])); self.assertEqual(r[key]["best"], "n")
        self.arm("lm_s2vx_s16b4", 1.5, 2.0); self.arm("lm_s2vn_s16b4", 1.5, 2.0)
        self.arm("lm_s2va_s16b4", 1.6, 3.0); self.arm("lm_s2ve_s16b4", 1.7, 3.1)
        r = A.pooled(["lm_s2"], root=self.root, n=200)
        self.assertEqual(r["whole"]["verdict"], "FOLLOWS", r["whole"])

    def test_a_missing_arm_reads_running(self):
        self.arm("lm_s3vx_s16b4", 1.0, 1.5)
        self.assertEqual(A.pooled(["lm_s3"], root=self.root, n=50)["whole"]["verdict"], "RUNNING")


if __name__ == "__main__":
    unittest.main()
