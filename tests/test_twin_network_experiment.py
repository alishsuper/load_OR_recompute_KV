"""T280, the second piece (12-07): the network tier with a twin as an experiment -- the three-switch topology's root step (its
text: it cannot run in the suite), the traffic agent (a real agent with a fake client), the co-tenant driver's middle-link
letters t and o, the runner's per-arm environments and refusals, the launcher's refusals, the reader on synthetic logs, and the
documents. Nothing here starts an engine, touches a GPU, a namespace or a switch, or needs root; the runner is only run on its
refusal paths (and skipped where the topology exists, where it would go further)."""
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
sys.path.insert(0, os.path.join(REPO, "experiments", "network_tier"))
import _paths  # noqa: E402,F401
import analyze_twin_network as A  # noqa: E402
import traffic_agent as TA  # noqa: E402

NT = os.path.join(REPO, "experiments", "network_tier")
SETUP = os.path.join(NT, "setup_twin_topology.sh")
AGENT = os.path.join(NT, "traffic_agent.py")
RUNNER = os.path.join(NT, "run_twin_network.sh")
LAUNCHER = os.path.join(NT, "launch_twin_network.sh")
DRIVER = os.path.join(REPO, "tools", "cotenants", "cotenant_schedule.sh")
NOTE = os.path.join(REPO, "docs", "notes", "twin_network_2026-12-07.md")
CLEAN_ENV = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}


def read(p):
    with open(p) as fh:
        return fh.read()


def code(text):
    """The script without its comment lines and trailing comments."""
    return "\n".join(re.sub(r"\s+#.*$", "", ln) for ln in text.splitlines() if not ln.lstrip().startswith("#"))


def wait_for(cond, timeout=10.0, step=0.05):
    end = time.time() + timeout
    while time.time() < end:
        if cond():
            return True
        time.sleep(step)
    return cond()


# ====================================================================================================== the root step
class TheTopologySetupText(unittest.TestCase):
    T = read(SETUP)

    def test_bash_syntax(self):
        self.assertEqual(subprocess.run(["bash", "-n", SETUP], capture_output=True).returncode, 0)

    def test_three_commands_and_the_cap(self):
        for branch in ('  setup) setup "${2:-45}" ;;', "  status) status ;;", "  teardown)"):
            self.assertIn(branch, self.T)
        self.assertIn('--cap-gb "$cap"', self.T)
        self.assertIn("CAP_GB must be a positive whole number", self.T)

    def test_the_engine_host_is_the_main_namespace_on_switch_one(self):
        self.assertIn('in_root() { [ "$1" = "$GPU_HOST" ]; }', self.T)
        self.assertIn('if ! in_root "$n"; then\n      ip netns add "$n"', self.T)                 # no namespace for the engine host
        self.assertIn('expect "the engine host\'s interface" "${H_IF[$GPU_HOST]:-}" ndgpu0', self.T)
        self.assertIn('expect "the engine host\'s switch" "${H_DPID[$GPU_HOST]:-}" 1', self.T)
        self.assertIn('grep -q "dev ${H_IF[$GPU_HOST]} "', self.T)                                 # the route to the cache is its port
        self.assertIn("nud permanent", self.T)                                                    # the Ryu app never forwards ARP

    def test_the_addresses_and_ports_the_runner_is_written_against(self):
        for needle in ('"${H_IP[$CACHE_HOST]:-}" 10.78.0.2', '"${H_IP[$X1_HOST]:-}" 10.78.0.3', '"${H_IP[$X2_HOST]:-}" 10.78.0.4',
                       '"${H_DPID[$X1_HOST]:-}" 2', '"${H_DPID[$X2_HOST]:-}" 3', '"${H_DPID[$CACHE_HOST]:-}" 3',
                       '"$MID_A $MID_B" "snds2-eth2 snds3-eth1"'):
            self.assertIn(needle, self.T)
        self.assertIn('swport() { echo "s${BR_OF[$1]}-eth$2"; }', self.T)                        # NDTwin keeps only s*-eth* interfaces
        r = read(RUNNER)
        for needle in ("KV_HOST=10.78.0.2; KV_PORT=65432; KV_CTL=65433", "GPU_IF=ndgpu0", "MID_IF=snds2-eth2", "TWIN_PATH=3-2,2-1"):
            self.assertIn(needle, r)

    def test_ten_gbit_on_the_middle_link_only_both_directions(self):
        self.assertIn('TBF="tbf rate 10gbit burst 16mbit latency 20ms"', self.T)
        tc = [ln.strip() for ln in code(self.T).splitlines() if "tc qdisc replace" in ln]
        self.assertEqual(len(tc), 2, tc)
        self.assertTrue(tc[0].startswith('tc qdisc replace dev "$MID_A" root $TBF'), tc)
        self.assertTrue(tc[1].startswith('tc qdisc replace dev "$MID_B" root $TBF'), tc)
        self.assertNotIn("TCLink", code(self.T))

    def test_sflow_towards_the_collector(self):
        self.assertIn('create sflow agent="$n" target="\\"$ND_COLLECTOR:$SFLOW_PORT\\"" header=128 sampling="$SAMPLING" polling=0', self.T)
        self.assertIn("SFLOW_PORT=6343", self.T)
        self.assertIn("fail-mode=secure protocols=OpenFlow13 external-ids:rlkv-owner=\"$SUDO_USER\"", self.T)

    def test_the_order_ryu_then_the_topology_then_the_routes_then_the_kernel_then_our_processes(self):
        body = self.T[self.T.index("\nsetup() {"):self.T.index('\ncase "$CMD" in')]
        marks = ["  start_ryu;", "ovs-vsctl add-br", 'say "waiting for Ryu\'s routes', "  start_twin\n", "kv_server.py", "iperf3 -s -D", "traffic_agent.py"]
        pos = [body.index(m) for m in marks]
        self.assertEqual(pos, sorted(pos), list(zip(marks, pos)))
        self.assertIn("Ryu installed no paths in 5 min", body)

    def test_ryu_runs_as_the_user_on_localhost_and_the_kernel_as_root_from_outside_the_repo(self):
        joined = self.T.replace("\\\n", " ")
        ryu = [ln for ln in joined.splitlines() if 'setsid nohup "$RYU_MANAGER" "$RYU_APP"' in ln]
        self.assertEqual(len(ryu), 1, ryu)
        self.assertIn("as_user env -C", ryu[0])
        for needle in ("--ofp-listen-host 127.0.0.1", "--ofp-tcp-listen-port 6633", "--wsapi-host 127.0.0.1", "--wsapi-port 8080"):
            self.assertIn(needle, ryu[0])
        self.assertIn('as_user() { sudo -u "$SUDO_USER" "$@"; }', self.T)
        kern = [ln for ln in joined.splitlines() if 'printf "1\\n2\\n"' in ln]
        self.assertEqual(len(kern), 1, kern)
        self.assertNotIn("as_user", kern[0]); self.assertNotIn("sudo -u", kern[0])
        self.assertIn("NDTWIN_HOME=${NDTWIN_HOME:-/home/alisher/rlkv_ops/step29/stage2}", self.T)
        self.assertIn("NDTwin is not in this repository", self.T)                                 # a clear refusal when it is missing
        self.assertIn('for f in "$ENVF" "$STATIC" "$RYU_MANAGER" "$RYU_APP" "$KERNEL"; do', self.T)

    def test_the_server_the_iperf3_server_and_the_agent_run_as_the_user_in_their_namespaces(self):
        joined = self.T.replace("\\\n", " ").splitlines()
        kv = [l for l in joined if "kv_server.py" in l and "ip netns exec" in l]
        # 12-09 (T282): two start lines -- setup's, and the cache-server sub-command's restart of it with another store; both as the user, pinned
        self.assertEqual(len(kv), 2, kv)
        for line in kv:
            self.assertTrue('ip netns exec "$CACHE_HOST" sudo -u "$SUDO_USER"' in line and 'taskset -c "$KV_CORES"' in line, line)
        in_setup = [l for l in self.T[self.T.index("\nsetup() {"):].replace("\\\n", " ").splitlines() if "kv_server.py" in l and "ip netns exec" in l]
        self.assertEqual(len(in_setup), 1, in_setup); self.assertIn('--cap-gb "$cap"', in_setup[0])
        ip3 = [l for l in joined if "iperf3 -s" in l]
        self.assertTrue(len(ip3) == 1 and 'ip netns exec "$X1_HOST" sudo -u "$SUDO_USER"' in ip3[0] and "taskset -c" in ip3[0], ip3)
        ag = [l for l in joined if "traffic_agent.py" in l and "ip netns exec" in l]
        self.assertTrue(len(ag) == 1 and 'ip netns exec "$X2_HOST" sudo -u "$SUDO_USER"' in ag[0], ag)
        self.assertIn('--cmd-file "$TRAFFIC_CMD" --status-file "$TRAFFIC_STATUS"', ag[0])
        self.assertIn("KV_CORES=${KV_CORES:-$((NCPU - 4))-$((NCPU - 1))}", self.T)                # the last four cores
        self.assertIn("TRAFFIC_CMD=/dev/shm/rlkv_twin_traffic.cmd; TRAFFIC_STATUS=/dev/shm/rlkv_twin_traffic.status", self.T)

    def test_guard_marker_idempotence_and_teardown(self):
        self.assertIn("MARK=/run/rlkv-ndtwin.owner", self.T)
        self.assertIn("was not made by this script", self.T)
        self.assertIn("does not carry external-ids:rlkv-owner=$SUDO_USER", self.T)
        self.assertIn("is already in use on this host", self.T)
        self.assertIn('if ours; then say "replacing our previous setup"; teardown; fi', self.T)
        td = self.T[self.T.index("\nteardown() {"):self.T.index("\ndiscover() {")]
        for needle in ('ip netns pids "$n"', "stop_twin", "stop_ryu", 'ovs-vsctl --if-exists del-br "$n"', 'ip netns del "$n"',
                       'ip addr del "$ND_COLLECTOR/32" dev lo', 'rm -f "$TRAFFIC_CMD" "$TRAFFIC_STATUS"', 'rm -f "$MARK"'):
            self.assertIn(needle, td)
        self.assertNotRegex(code(self.T), r"\bmn -c\b")                                           # never Mininet's clean-up
        st = self.T[self.T.index("\nstatus() {"):self.T.index("\nstart_ryu() {")]
        for needle in ("== bridge", "tc -s qdisc show", "NDTwin's API", "nodes /", "kv_server STATS", "traffic agent"):
            self.assertIn(needle, st)

    def test_nothing_of_stage_one_is_touched(self):
        c = code(self.T)
        for name in ("kvsrv", "kvnet0", "kvnet1", "10.77."):
            lines = [ln for ln in c.splitlines() if name in ln]
            self.assertTrue(lines, name)                                                          # it is named -- only to be refused
            for ln in lines:
                self.assertIn("die ", ln, f"{name} appears outside a refusal: {ln.strip()}")
        self.assertIn('[[ "$n" =~ ^(nd|snd)[a-z0-9-]+$ ]] || die', self.T)

    @unittest.skipIf(os.geteuid() == 0, "the suite runs as root")
    def test_as_a_non_root_user_it_refuses_before_touching_anything(self):
        for cmd in ("setup", "status", "teardown"):
            r = subprocess.run(["bash", SETUP, cmd], capture_output=True, text=True, timeout=30, env=CLEAN_ENV)
            self.assertEqual(r.returncode, 1, (cmd, r.stdout, r.stderr))
            self.assertIn("needs root", r.stdout)


# ====================================================================================================== the traffic agent
class TheTrafficAgentsCommands(unittest.TestCase):
    def test_the_three_commands(self):
        self.assertEqual(TA.parse_command("off\n"), ("off",))
        self.assertEqual(TA.parse_command(" on 8 "), ("on", 8))
        self.assertEqual(TA.parse_command("onoff 8 20 20"), ("onoff", 8, 20.0, 20.0))

    def test_anything_else_is_refused(self):
        for bad in ("", "on", "on 0", "on 65", "on x", "onoff 8 20", "onoff 8 0 20", "onoff 8 20 -1", "start 8", "on 8; rm -rf /"):
            with self.assertRaises(ValueError, msg=bad):
                TA.parse_command(bad)

    def test_the_on_off_cycle_starts_with_on(self):
        c = ("onoff", 8, 20.0, 10.0)
        self.assertTrue(TA.wanted(c, 100.0, 100.0)); self.assertTrue(TA.wanted(c, 100.0, 119.9))
        self.assertFalse(TA.wanted(c, 100.0, 120.1)); self.assertFalse(TA.wanted(c, 100.0, 129.9))
        self.assertTrue(TA.wanted(c, 100.0, 130.1))
        self.assertTrue(TA.wanted(("on", 4), 0.0, 1e9)); self.assertFalse(TA.wanted(("off",), 0.0, 5.0))


class TheTrafficAgentRunning(unittest.TestCase):
    """A real agent; its client is a fake that records its flow count and sleeps."""
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="t280ag_", dir="/tmp")
        self.fake = os.path.join(self.tmp, "fake_client.sh")
        with open(self.fake, "w") as fh:
            fh.write('#!/bin/bash\necho "$1 $2 $3" >> "%s/started"\nexec sleep 300\n' % self.tmp)
        os.chmod(self.fake, 0o755)
        self.cmd = os.path.join(self.tmp, "cmd"); self.status = os.path.join(self.tmp, "status")
        self.p = None

    def tearDown(self):
        if self.p is not None and self.p.poll() is None:
            self.p.terminate()
            try:
                self.p.wait(timeout=15)
            except subprocess.TimeoutExpired:
                self.p.kill()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def command(self, text):
        with open(self.cmd + ".tmp", "w") as fh:
            fh.write(text + "\n")
        os.replace(self.cmd + ".tmp", self.cmd)

    def start(self, *extra):
        self.p = subprocess.Popen([sys.executable, AGENT, "--cmd-file", self.cmd, "--status-file", self.status, "--server", "10.9.9.9",
                                   "--port", "5999", "--client", self.fake + " {server} {port} {flows}", "--poll", "0.05", *extra],
                                  env=CLEAN_ENV)

    def st(self):
        try:
            return json.loads(read(self.status))
        except (OSError, ValueError):
            return {}

    def events(self):
        try:
            return [json.loads(ln) for ln in read(self.status + ".events").splitlines() if ln.strip()]
        except OSError:
            return []

    def alive(self, pid):
        try:
            os.kill(pid, 0)
            return True
        except (OSError, TypeError):
            return False

    def test_on_starts_the_client_and_off_stops_it_with_a_time_for_every_switch(self):
        self.command("off"); self.start()
        self.assertTrue(wait_for(lambda: self.st().get("cmd") == "off"))
        self.assertEqual(self.st()["state"], "off"); self.assertFalse(os.path.exists(os.path.join(self.tmp, "started")))
        t_a = time.time(); self.command("on 3")
        self.assertTrue(wait_for(lambda: self.st().get("state") == "on"))
        s = self.st(); pid = s["client_pid"]
        self.assertEqual((s["cmd"], s["mode"], s["flows"]), ("on 3", "on", 3)); self.assertTrue(self.alive(pid))
        self.assertEqual(read(os.path.join(self.tmp, "started")).strip(), "10.9.9.9 5999 3")      # server, port and flows filled in
        t_b = time.time(); self.command("off")
        self.assertTrue(wait_for(lambda: self.st().get("state") == "off" and self.st().get("cmd") == "off"))
        self.assertTrue(wait_for(lambda: not self.alive(pid)))
        sw = [e for e in self.events() if e["why"] != "command-only"]
        self.assertEqual([(e["state"], e["why"]) for e in sw], [("on", "command"), ("off", "command")])
        self.assertTrue(t_a - 0.01 <= sw[0]["t"] <= t_b + 0.01 and t_b - 0.01 <= sw[1]["t"] <= time.time() + 0.01, sw)
        self.assertEqual(sw[0]["flows"], 3); self.assertEqual(self.st()["n_switches"], 2)

    def test_onoff_switches_by_itself(self):
        self.command("onoff 2 0.6 0.6"); self.start()
        self.assertTrue(wait_for(lambda: len([e for e in self.events() if e["why"] in ("command", "cycle")]) >= 4, timeout=15))
        ev = [e for e in self.events() if e["why"] in ("command", "cycle")][:4]
        self.assertEqual([e["state"] for e in ev], ["on", "off", "on", "off"])
        self.assertEqual(ev[0]["why"], "command"); self.assertTrue(all(e["why"] == "cycle" for e in ev[1:]))
        gaps = [b["t"] - a["t"] for a, b in zip(ev, ev[1:])]
        self.assertTrue(all(0.4 < g < 1.5 for g in gaps), gaps)
        self.assertTrue(all(e["cmd"] == "onoff 2 0.6 0.6" for e in ev))

    def test_a_command_nobody_touches_goes_off_and_comes_back_when_touched(self):
        self.command("on 2"); self.start("--stale-s", "1.0")
        self.assertTrue(wait_for(lambda: self.st().get("state") == "on"))
        self.assertTrue(wait_for(lambda: self.st().get("state") == "off", timeout=10))          # no heartbeat: its writer is gone
        self.assertIn("stale", [e["why"] for e in self.events()]); self.assertIn("older than", self.st()["note"])
        os.utime(self.cmd, None)
        self.assertTrue(wait_for(lambda: self.st().get("state") == "on", timeout=10))

    def test_a_bad_or_missing_command_is_off_and_sigterm_stops_the_client(self):
        self.start()
        self.assertTrue(wait_for(lambda: self.st().get("state") == "off"))
        self.command("on 2")
        self.assertTrue(wait_for(lambda: self.st().get("state") == "on"))
        pid = self.st()["client_pid"]
        self.command("please stop")
        self.assertTrue(wait_for(lambda: self.st().get("state") == "off" and "bad command" in self.st().get("note", "")))
        self.assertTrue(wait_for(lambda: not self.alive(pid)))
        self.command("on 2")
        self.assertTrue(wait_for(lambda: self.st().get("state") == "on"))
        pid = self.st()["client_pid"]
        self.p.send_signal(signal.SIGTERM)
        self.assertEqual(self.p.wait(timeout=15), 0)
        self.assertFalse(self.alive(pid))
        self.assertEqual(self.st()["state"], "off"); self.assertEqual(self.events()[-1]["why"], "exit")

    def test_a_client_that_dies_is_restarted_and_both_switches_are_logged(self):
        self.command("on 2"); self.start()
        self.assertTrue(wait_for(lambda: self.st().get("state") == "on"))
        os.kill(self.st()["client_pid"], signal.SIGKILL)
        self.assertTrue(wait_for(lambda: [e["why"] for e in self.events()][-2:] == ["died", "restart"], timeout=15), self.events())


# ====================================================================================================== the driver's letters
class TheDriversMiddleLinkLetters(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="t280drv_", dir="/tmp")
        self.fake = os.path.join(self.tmp, "fake_job.sh")
        with open(self.fake, "w") as fh:
            fh.write("#!/bin/bash\nexec sleep 300\n")
        os.chmod(self.fake, 0o755)
        self.feed = os.path.join(self.tmp, "feed.jsonl"); open(self.feed, "w").close()
        self.log = os.path.join(self.tmp, "cot.log")
        self.cmd = os.path.join(self.tmp, "traffic.cmd"); self.status = os.path.join(self.tmp, "traffic.status")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def run_driver(self, schedule, steps, pause=2.5, during=None, **env):
        e = dict(CLEAN_ENV, RLKV_COTENANT_NETJOB=self.fake, RLKV_COTENANT_CPUJOB=self.fake, RLKV_COTENANT_WRITER=self.fake,
                 RLKV_COTENANT_TWIN_CMD=self.cmd, RLKV_COTENANT_TWIN_STATUS=self.status, RLKV_COTENANT_TWIN_FLOWS="3", **env)
        p = subprocess.Popen(["bash", DRIVER, self.feed, self.log, os.path.join(self.tmp, "w"), schedule, "2", "1", "2"], env=e)
        seen = []
        try:
            time.sleep(2.0); seen.append(read(self.cmd).strip() if os.path.exists(self.cmd) else None)
            for rows in steps:
                with open(self.feed, "a") as fh:
                    fh.write("{}\n" * rows)
                time.sleep(pause); seen.append(read(self.cmd).strip() if os.path.exists(self.cmd) else None)
                if during:
                    during()
        finally:
            p.terminate(); p.wait(timeout=30)
        return read(self.log), seen

    def test_t_and_o_write_the_agents_commands_and_log_each_switch(self):
        log, seen = self.run_driver("q,t,o,q", [2, 2, 2])
        self.assertEqual(seen, ["off", "on 3", "onoff 3 20 20", "off"])
        self.assertIn("twin_flows=3 twin_onoff=20,20 twin_cmd=" + self.cmd, log.splitlines()[0])
        self.assertRegex(log, r"TWINNET ON at feed 2 phase 1 \(3 flows, steady\)")
        self.assertRegex(log, r"TWINNET ONOFF at feed 4 phase 2 \(3 flows, 20 20 s on / off\)")
        self.assertRegex(log, r"TWINNET OFF at feed 6 phase 3")
        self.assertEqual(read(self.cmd).strip(), "off")                                           # and off again when the driver ends
        for other in ("NET ON at", "CPU ON", "SSD ON"):
            self.assertNotIn(other, log.replace("TWINNET ON at", ""))
        self.assertEqual(os.listdir(os.path.dirname(self.cmd)).count(os.path.basename(self.cmd)), 1)
        self.assertFalse([f for f in os.listdir(self.tmp) if f.endswith(".tmp")])                 # written under a temporary name, renamed

    def test_the_driver_ends_inside_a_busy_phase_with_the_link_switched_off(self):
        log, seen = self.run_driver("t", [], RLKV_COTENANT_TWIN_ONOFF="5 7")
        self.assertEqual(seen, ["on 3"]); self.assertEqual(read(self.cmd).strip(), "off")
        self.assertIn("TWINNET OFF at feed 0 (the arm's end)", log)

    def test_the_command_file_is_touched_as_a_heartbeat(self):
        stamps = []
        self.run_driver("t", [0, 0], pause=1.6, during=lambda: stamps.append(os.stat(self.cmd).st_mtime_ns))
        self.assertEqual(len(stamps), 2); self.assertGreater(stamps[1], stamps[0])

    def test_a_silent_agent_is_reported_and_a_following_one_is_not(self):
        log, _ = self.run_driver("t", [0, 0, 0], pause=2.5)                                       # no agent: no status file
        self.assertRegex(log, r"TWINNET AGENT SILENT at feed 0 phase 0")
        os.remove(self.log)
        with open(self.status, "w") as fh:
            json.dump({"t": time.time(), "cmd": "on 3", "state": "on"}, fh)
        log, _ = self.run_driver("t", [0, 0, 0], pause=2.5)
        self.assertNotIn("SILENT", log)

    def test_an_old_schedule_writes_no_command_and_logs_exactly_as_before(self):
        log, seen = self.run_driver("q,n,q", [2, 2])
        self.assertEqual(seen, [None, None, None]); self.assertFalse(os.path.exists(self.cmd))
        self.assertRegex(log.splitlines()[0], r"^\d\d:\d\d:\d\d DRIVER START schedule=q,n,q phase_reqs=2 max_gb_per_start=1 cpu_workers=2 "
                                              r"feed=\S+ dir=\S+ net_flows=8 net_host=10\.77\.0\.2$")
        self.assertNotIn("TWINNET", log)
        self.assertRegex(log, r"NET ON at feed 2 phase 1 \(job pid \d+, 8 flows to 10\.77\.0\.2\)")

    def test_bad_settings_are_refused(self):
        def run(schedule, **env):
            return subprocess.run(["bash", DRIVER, self.feed, self.log, os.path.join(self.tmp, "w"), schedule], capture_output=True,
                                  text=True, env=dict(CLEAN_ENV, RLKV_COTENANT_TWIN_CMD=self.cmd, **env))
        r = run("q,z"); self.assertEqual(r.returncode, 2); self.assertIn("q, s, c, b, n, m, t, o", r.stdout)   # (12-11: x is a letter now)
        self.assertEqual(run("t", RLKV_COTENANT_TWIN_FLOWS="0").returncode, 2)
        for bad in ("20", "20 x", "0 20", "20 20 20", "2.5 20"):
            self.assertEqual(run("o", RLKV_COTENANT_TWIN_ONOFF=bad).returncode, 2, bad)
        self.assertFalse(os.path.exists(self.cmd))


# ====================================================================================================== the runner
class TheRunnersArms(unittest.TestCase):
    KINDS = ("W", "T", "R", "O", "N", "A", "E")

    def envs(self):
        t = read(RUNNER)
        body = t[t.index("KV_HOST=10.78.0.2"):t.index("arm_env()")]
        defs = "\n".join(ln for ln in body.splitlines() if (re.match(r"^[A-Z_]+=", ln) and "$(" not in ln) or ln.startswith("twin_file()"))
        snippet = defs + "\n" + t[t.index("arm_env()"):].split("\n", 1)[0] + "\nfor K in " + " ".join(self.KINDS) \
            + "; do echo \"$K|$(arm_env $K lm_zzv${K}_s16b4)\"; done\n"
        out = subprocess.run(["bash", "-c", snippet], capture_output=True, text=True, env=dict(CLEAN_ENV, RLKV_T280_QUIET_MBPS="700")).stdout
        return {ln.split("|", 1)[0]: ln.split("|", 1)[1].split() for ln in out.splitlines() if "|" in ln}

    def test_every_arm_loads_from_the_cache_in_the_twin_topology_and_nothing_from_a_disk(self):
        e = self.envs()
        self.assertEqual(sorted(e), sorted(self.KINDS))
        for k, v in e.items():
            self.assertIn("LMCACHE_REMOTE_URL=lm://10.78.0.2:65432", v, k); self.assertIn("LMCACHE_REMOTE_SERDE=naive", v, k)
            self.assertFalse([x for x in v if x.startswith("LMCACHE_LOCAL_DISK")], k); self.assertIn("RLKV_FUSED_COPY_FIX=1", v, k)
            self.assertEqual(len(v), len({x.split("=", 1)[0] for x in v}), f"{k}: a variable is set twice")

    def test_w_is_stage_ones_rule_with_its_own_port(self):
        w = self.envs()["W"]
        for s in ("RLKV_SCHED_RULE=1", "RLKV_SCHED_NET_TIER=1", "RLKV_SCHED_NET_DEV=ndgpu0", "RLKV_SCHED_DEVQ=1", "RLKV_SCHED_DEVQ_RS_MBPS=700",
                  "RLKV_SCHED_RATE_NOW=1", "RLKV_SCHED_DEVQ_NOPROBE=1", "RLKV_SCHED_FAST_SPLIT=1", "RLKV_SCHED_PROBE_S=15"):
            self.assertIn(s, w)
        self.assertFalse([x for x in w if "NET_TWIN" in x or "OFFLINE" in x or "PREFETCH" in x])

    def test_t_is_w_plus_the_twins_file_and_r_differs_only_in_the_mode(self):
        e = self.envs(); w, t, r = set(e["W"]), set(e["T"]), set(e["R"])
        self.assertEqual(t - w, {"RLKV_SCHED_NET_TWIN=/dev/shm/rlkv_twin_lm_zzvT_s16b4.json", "RLKV_SCHED_NET_TWIN_MODE=flag"})
        self.assertEqual(w - t, set())
        self.assertEqual(r - w, {"RLKV_SCHED_NET_TWIN=/dev/shm/rlkv_twin_lm_zzvR_s16b4.json", "RLKV_SCHED_NET_TWIN_MODE=rate"})
        self.assertEqual(w - r, set())

    def test_the_oracle_is_w_with_the_middle_links_port_and_no_twin(self):
        e = self.envs(); w, o = set(e["W"]), set(e["O"])
        self.assertEqual(o - w, {"RLKV_SCHED_NET_DEV=snds2-eth2"}); self.assertEqual(w - o, {"RLKV_SCHED_NET_DEV=ndgpu0"})

    def test_the_three_baselines(self):
        e = self.envs()
        self.assertIn("LMCACHE_MIN_RETRIEVE_TOKENS=8192", e["N"]); self.assertFalse([x for x in e["N"] if x.startswith("RLKV_SCHED")])
        self.assertFalse([x for x in e["A"] if x.startswith("RLKV_SCHED") or "MIN_RETRIEVE" in x])
        for s in ("RLKV_SCHED_OFFLINE=1", "RLKV_SCHED_OFFLINE_P_US=243", "RLKV_SCHED_OFFLINE_RS_MBPS=700", "RLKV_SCHED_NET_TIER=1"):
            self.assertIn(s, e["E"])
        self.assertFalse([x for x in e["E"] if x.startswith(("RLKV_SCHED_NET_DEV", "RLKV_SCHED_DEVQ=", "RLKV_SCHED_NET_TWIN"))])

    def test_the_pilot_and_the_full_session(self):
        t = read(RUNNER)
        self.assertIn('NREQ=600; PH=150; SCHEDULE="q,t,o,q"; LIST="${LMP}va_s16b4|A ${LMP}vw_s16b4|W ${LMP}vt_s16b4|T ${LMP}vo_s16b4|O ${LMP}vr_s16b4|R"', t)
        self.assertIn('NREQ=2000; PH=200; SCHEDULE="q,t,q,o,q,t,q,o,q,o"; LIST="${LMP}vw_s16b4|W ${LMP}vt_s16b4|T ${LMP}vo_s16b4|O '
                      '${LMP}vn_s16b4|N ${LMP}va_s16b4|A ${LMP}ve_s16b4|E"', t)
        self.assertIn('[ "${RLKV_T280_RATE_ARM:-0}" = 1 ] && LIST="$LIST ${LMP}vr_s16b4|R"', t)   # r in a full session only on purpose
        self.assertIn('[ "$MODE" = pilot ] || { say "ABORT: RLKV_T280_QUIET_MBPS', t)
        self.assertIn("FLOWS=${RLKV_T280_FLOWS:-8}", t)
        self.assertIn('RLKV_COTENANT_TWIN_FLOWS=$FLOWS RLKV_COTENANT_TWIN_ONOFF="$ONOFF"', t)
        self.assertIn('"$SCHEDULE" "$PH" 0', t)                                                   # the phase length reaches the driver

    def test_the_twin_is_polled_before_the_engine_and_the_samplers_run_beside_every_arm(self):
        t = read(RUNNER); arm = t[t.index("\nlm_arm() {"):t.index("\nlm_run() {")]
        i_poll = arm.index('twin_poller.py --api "$TWIN_API" --path "$TWIN_PATH" --out "$TWF" --log "logs/twin_poller_${ARM}.jsonl"')
        i_fresh = arm.index('fresh_json "$TWF" ok 3 ||'); i_engine = arm.index("nohup systemd-run --user --scope")
        self.assertLess(i_poll, i_fresh); self.assertLess(i_fresh, i_engine)
        for needle in ('logs/twin_mid_bytes_${ARM}.csv', "while sleep 1; do", "/sys/class/net/$MID_IF/statistics/rx_bytes",
                       'tail -n 0 -F "$TRAFFIC_STATUS.events" > "logs/twin_traffic_${ARM}.jsonl"',
                       'analyze_twin_network.py --stamp "$SL" "logs/twin_decisions_${ARM}.log"', "analyze_twin_network.py --effect-live",
                       'analyze_twin_network.py --effect "$ARM"', "--unit=rlkv-t280-${ARM}"):
            self.assertIn(needle, arm)
        self.assertLess(arm.index("ctl clear"), i_engine); self.assertIn("d.get('keys') == 0 and d.get('bytes') == 0", arm)
        self.assertIn("stop_samplers; traffic_off", t[t.index("trap '"):].split("\n", 1)[0])       # a dying runner leaves the link quiet
        self.assertIn('TWIN_API=http://127.0.0.1:8000; TWIN_PATH=3-2,2-1', t)                      # the direction of a load

    def test_arm_alert_and_its_own_hold_stop_a_session_but_the_drive_hold_does_not(self):
        t = read(RUNNER)
        self.assertIn("[ -f logs/T280_HOLD ] && {", t); self.assertIn("[ -f logs/ARM_ALERT ] && {", t)
        self.assertNotIn("[ -f logs/DRIVE_HOLD ]", t)
        self.assertTrue(any(ln.startswith("# NO SSD WRITER:") for ln in t.splitlines()))
        self.assertFalse(re.search(r"\b[sbnm]\b", " ".join(re.findall(r'SCHEDULE="([^"]*)"', t))))  # no SSD, CPU or stage-1 link job

    def test_bad_arguments_are_refused_before_anything(self):
        r = subprocess.run(["bash", RUNNER, "zz9", "sideways"], capture_output=True, text=True, env=CLEAN_ENV)
        self.assertEqual(r.returncode, 2)
        r = subprocess.run(["bash", RUNNER, "zz9"], capture_output=True, text=True, env=dict(CLEAN_ENV, RLKV_T280_MODE="huge"))
        self.assertEqual(r.returncode, 2)
        self.assertEqual(subprocess.run(["bash", "-n", RUNNER], capture_output=True).returncode, 0)

    @unittest.skipIf(os.path.exists("/sys/class/net/ndgpu0"), "the topology exists: the runner would go past its first refusal")
    def test_without_the_topology_the_runner_stops_at_once(self):
        log = os.path.join(REPO, "logs", "t280_twin_network_zz8test_chain.log")
        try:
            r = subprocess.run(["bash", RUNNER, "zz8test"], capture_output=True, text=True, env=CLEAN_ENV, timeout=60)
            self.assertEqual(r.returncode, 1)
            self.assertIn("ndgpu0 does not exist -- run: sudo bash experiments/network_tier/setup_twin_topology.sh", read(log))
            self.assertFalse(os.path.exists(os.path.join(REPO, "logs", ".t280_twin_network_zz8test.lock")))
        finally:
            if os.path.exists(log):
                os.remove(log)


class TheLauncher(unittest.TestCase):
    T = read(LAUNCHER)

    def test_it_is_held_and_refuses_without_the_topology_the_twin_the_agent_or_the_pilots_rate(self):
        self.assertEqual(subprocess.run(["bash", "-n", LAUNCHER], capture_output=True).returncode, 0)
        self.assertIn("[ -f logs/T280_GO ] || touch logs/T280_HOLD", self.T)
        self.assertIn('ip link show ndgpu0 >/dev/null 2>&1 || stop', self.T)
        self.assertIn('ip link show snds2-eth2 >/dev/null 2>&1 || stop', self.T)
        self.assertIn("kv_server_ctl.py stats --host 10.78.0.2 --port 65433 >/dev/null 2>&1", self.T)
        self.assertIn("twin_poller.py --path 3-2,2-1 --out /dev/shm/rlkv_twin_launch_check.json --once", self.T)
        self.assertIn("[ -s /dev/shm/rlkv_twin_traffic.status ] && [ -w /dev/shm/rlkv_twin_traffic.cmd ] || stop", self.T)
        self.assertIn('stop "RLKV_T280_QUIET_MBPS is not set', self.T)
        self.assertIn('[ -f logs/ARM_ALERT ] && stop', self.T)
        self.assertIn("RUNNER=experiments/network_tier/run_twin_network.sh", self.T)
        self.assertIn("tools/guards/chain_gate.sh \"$RUNNER\"", self.T)
        self.assertIn("for K in w t r o n a e; do", self.T)                                       # a taken session name is refused
        self.assertNotIn("T279_", self.T); self.assertNotIn("10.77.", self.T); self.assertNotIn("kvnet0", self.T)

    def test_the_drive_hold_is_reported_not_obeyed(self):
        self.assertNotRegex(self.T, r"\[ -f logs/DRIVE_HOLD \] && stop")
        self.assertRegex(self.T, r"\[ -f logs/DRIVE_HOLD \] && say")

    def test_its_quiet_check_cannot_match_itself(self):
        self.assertIn("grep -v 'launch_twin_network'", self.T)


# ====================================================================================================== the reader
class TheReader(unittest.TestCase):
    """Synthetic logs of one arm: schedule q,t,o,q with phases of 150 (the pilot's), one request a second, the middle link busy
    in phase 1 and switching every 20 s in phase 2."""
    PH = 150

    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="t280rd_")
        os.makedirs(os.path.join(self.root, "logs")); os.makedirs(os.path.join(self.root, "results", "prefetch_ceiling"))
        self.t0 = float(int(time.time()) - 7200)

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def busy_at(self, t):
        s = t - self.t0
        if 150 <= s < 300:
            return True
        return 300 <= s < 450 and int((s - 300) // 20) % 2 == 0

    def events(self):
        ev = [{"t": self.t0 + 1, "state": "off", "flows": 0, "cmd": "off", "why": "command-only"},
              {"t": self.t0 + 150, "state": "on", "flows": 8, "cmd": "on 8", "why": "command"},
              {"t": self.t0 + 300, "state": "on", "flows": 8, "cmd": "onoff 8 20 20", "why": "command-only"}]
        for j in range(1, 8):
            ev.append({"t": self.t0 + 300 + 20 * j, "state": "off" if j % 2 else "on", "flows": 8, "cmd": "onoff 8 20 20", "why": "cycle"})
        ev.append({"t": self.t0 + 450, "state": "off", "flows": 8, "cmd": "off", "why": "command"})
        return ev

    def arm(self, name, ttft=None, lag=0.0, blind=False, twin_on=True, agent_events=True, mid_busy=1150.0, twin_ok=True, silent=False):
        """lag: seconds the arm's decisions trail the middle link's state; blind: it loads whatever the link does."""
        L = os.path.join(self.root, "logs"); hm = lambda t: time.strftime("%H:%M:%S", time.localtime(t))  # noqa: E731
        lines = [f"{hm(self.t0)} DRIVER START schedule=q,t,o,q phase_reqs=150 max_gb_per_start=0 cpu_workers=44 feed=f dir=d twin_flows=8 twin_onoff=20,20 twin_cmd=c"]
        if twin_on:
            lines += [f"{hm(self.t0 + 150)} TWINNET ON at feed 150 phase 1 (8 flows, steady)",
                      f"{hm(self.t0 + 300)} TWINNET ONOFF at feed 300 phase 2 (8 flows, 20 20 s on / off)",
                      f"{hm(self.t0 + 450)} TWINNET OFF at feed 450 phase 3"]
        if silent:
            lines.append(f"{hm(self.t0 + 156)} TWINNET AGENT SILENT at feed 152 phase 1 (its status s does not show 'on 8')")
        with open(os.path.join(L, f"cotenant_{name}.log"), "w") as fh:
            fh.write("\n".join(lines) + "\n")
        with open(os.path.join(L, f"ttft_feed_{name}.jsonl"), "w") as fh:
            fh.write("{}\n" * 600)
        with open(os.path.join(L, f"twin_traffic_{name}.jsonl"), "w") as fh:
            for e in (self.events() if agent_events else []):
                fh.write(json.dumps(e) + "\n")
        with open(os.path.join(L, f"twin_mid_bytes_{name}.csv"), "w") as fh:
            fh.write("t,mid_rx_bytes,mid_tx_bytes,own_rx_bytes,own_tx_bytes\n"); rx = own = 0
            for s in range(600):
                t = self.t0 + s + 0.5
                rx += int((mid_busy if self.busy_at(t - 0.5) else 60.0) * 1e6); own += int(40e6)
                fh.write(f"{t:.2f},{rx},0,{own},0\n")
        with open(os.path.join(L, f"twin_poller_{name}.jsonl"), "w") as fh:
            for s in range(600):
                t = self.t0 + s + 0.2; use = (9.6e9 if self.busy_at(t - 0.4) else 0.4e9)
                rec = {"t": t, "ok": True, "hops": [{"src": 3, "dst": 2, "capacity_bps": 1e10, "usage_bps": use, "left_bps": 1e10 - use, "up": True},
                                                    {"src": 2, "dst": 1, "capacity_bps": 1e10, "usage_bps": 3e8, "left_bps": 9.7e9, "up": True}],
                       "path_util": use / 1e10} if twin_ok else {"t": t, "ok": False, "error": "API: refused"}
                fh.write(json.dumps(rec) + "\n")
        with open(os.path.join(L, f"twin_decisions_{name}.log"), "w") as fh:
            for i in range(600):                                       # one decision a second; every second one has a remote part
                t = self.t0 + i + 0.7
                busy = False if blind else self.busy_at(t - lag)
                hs = 13 if i % 2 == 0 else 0
                fh.write(f"{t:.3f} (EngineCore pid=1) RLKV-DEC req=cmpl-rlkv{i:06d}-0-abcd L=6761 gpu=0 hits=3328 hC=0 hS={hs} p_us=260 rC_mbps=0 "
                         f"rS_mbps={120 if busy else 540} waitS_ms=0 cut=3328 class={'recompute' if busy else 'all'} tie=0 t_load_ms=0 t_rec_ms=0 "
                         f"rtt_us=1 rule_us=1 devq={0 if busy else 1} admit_ms=5\n")
                if i % 50 == 0:
                    fh.write(f"{t:.3f} (EngineCore pid=1) RLKV-DEVQ dev=net:ndgpu0 lat_ms=- util=0.10 quiet=1\n")
        if ttft is not None:
            res = [{"index": i, "ttft": ttft[A.phase(i, ["q", "t", "o", "q"], 150)] + (i % 7) * 0.01, "error": None} for i in range(600)]
            json.dump({"summary": {}, "results": res}, open(os.path.join(self.root, "results", "prefetch_ceiling", f"{name}.json"), "w"))

    # ---- the checks per arm
    def test_effect_passes_when_the_middle_link_followed_the_schedule(self):
        self.arm("lm_p1vt_s16b4")
        self.assertEqual(A.schedule_of("lm_p1vt_s16b4", self.root)[:2], (["q", "t", "o", "q"], 150))
        ok, why = A.effect("lm_p1vt_s16b4", root=self.root)
        self.assertTrue(ok, why)
        by = A.rates_by_state("lm_p1vt_s16b4", self.root)
        self.assertGreater(min(by["steady"]["mid"]), 1000); self.assertGreater(min(by["on"]["mid"]), 1000)
        self.assertLess(max(by["quiet"]["mid"]), 100); self.assertLess(max(by["off"]["mid"]), 100)
        self.assertLess(max(by["steady"]["own"]), 50)                                              # the host's own port stays flat: blind
        tw, share = A.twin_by_state("lm_p1vt_s16b4", self.root)
        self.assertEqual(share, 1.0)
        self.assertGreater(sorted(tw["steady"])[len(tw["steady"]) // 2], 1000); self.assertLess(sorted(tw["quiet"])[len(tw["quiet"]) // 2], 100)

    def test_effect_fails_without_the_drivers_lines_a_silent_agent_an_idle_link_or_no_switching(self):
        self.arm("lm_p2vw_s16b4", twin_on=False)
        ok, why = A.effect("lm_p2vw_s16b4", root=self.root)
        self.assertFalse(ok); self.assertTrue(any("phase 1 (t) has no TWINNET ON" in w for w in why), why)
        self.assertTrue(any("phase 2 (o) has no TWINNET ONOFF" in w for w in why), why)
        self.arm("lm_p3vw_s16b4", silent=True)
        ok, why = A.effect("lm_p3vw_s16b4", root=self.root)
        self.assertFalse(ok); self.assertTrue(any("did not take a command" in w for w in why), why)
        self.arm("lm_p4vw_s16b4", mid_busy=80.0)
        ok, why = A.effect("lm_p4vw_s16b4", root=self.root)
        self.assertFalse(ok); self.assertTrue(any("steady-busy phases" in w for w in why), why)
        self.arm("lm_p5vw_s16b4", agent_events=False)
        ok, why = A.effect("lm_p5vw_s16b4", root=self.root)
        self.assertFalse(ok); self.assertTrue(any("switched 0 time(s) on" in w for w in why), why)

    def test_a_twin_arm_needs_the_twins_answers_and_another_arm_does_not(self):
        self.arm("lm_p6vt_s16b4", twin_ok=False); self.arm("lm_p6vr_s16b4", twin_ok=False); self.arm("lm_p6vw_s16b4", twin_ok=False)
        for k in ("t", "r"):
            ok, why = A.effect(f"lm_p6v{k}_s16b4", root=self.root)
            self.assertFalse(ok); self.assertTrue(any("the twin's poller answered" in w for w in why), why)
        self.assertTrue(A.effect("lm_p6vw_s16b4", root=self.root)[0])

    def test_the_live_check_does_not_ask_for_a_phase_that_has_just_begun(self):
        self.arm("lm_p7vt_s16b4", twin_on=False)
        with open(os.path.join(self.root, "logs", "ttft_feed_lm_p7vt_s16b4.jsonl"), "w") as fh:
            fh.write("{}\n" * 152)                                                                 # two completions into phase 1
        self.assertTrue(A.effect("lm_p7vt_s16b4", live=True, root=self.root)[0])
        with open(os.path.join(self.root, "logs", "ttft_feed_lm_p7vt_s16b4.jsonl"), "w") as fh:
            fh.write("{}\n" * 170)
        self.assertFalse(A.effect("lm_p7vt_s16b4", live=True, root=self.root)[0])

    # ---- the reaction to a switch
    def test_the_reaction_delay_is_the_time_to_the_first_decision_that_follows_the_new_state(self):
        self.arm("lm_r1vo_s16b4", lag=1.0); self.arm("lm_r1vw_s16b4", lag=12.0); self.arm("lm_r1vx_s16b4", blind=True)
        fast = A.reaction("lm_r1vo_s16b4", self.root); slow = A.reaction("lm_r1vw_s16b4", self.root); blind = A.reaction("lm_r1vx_s16b4", self.root)
        for r in (fast, slow, blind):
            self.assertEqual(r["busy"]["switches"], 4); self.assertEqual(r["quiet"]["switches"], 4)     # 1 steady + 3 on halves; 4 offs
        self.assertEqual(fast["busy"]["reacted"], 4); self.assertTrue(1.0 <= fast["busy"]["delay_s"] <= 3.0, fast)
        self.assertTrue(1.0 <= fast["quiet"]["delay_s"] <= 3.0, fast); self.assertLessEqual(fast["busy"]["floor_s"], 2.0)
        self.assertTrue(12.0 <= slow["busy"]["delay_s"] <= 14.0, slow); self.assertTrue(12.0 <= slow["quiet"]["delay_s"] <= 14.0, slow)
        self.assertGreater(slow["busy"]["against_before"], fast["busy"]["against_before"])
        self.assertTrue(12.0 <= slow["busy"]["flag_delay_s"] <= 14.0, slow)
        self.assertEqual(blind["busy"]["reacted"], 0); self.assertIsNone(blind["busy"]["delay_s"])    # it never recomputes: no reaction
        self.assertEqual(blind["quiet"]["reacted"], 4)                                                 # loading is right when it clears

    def test_decisions_against_the_middle_links_state_are_counted_by_traffic_state(self):
        self.arm("lm_r2vw_s16b4", blind=True); self.arm("lm_r2vo_s16b4", lag=0.0)
        b = A.against_state("lm_r2vw_s16b4", self.root); o = A.against_state("lm_r2vo_s16b4", self.root)
        self.assertEqual(b["steady"][0], b["steady"][1]); self.assertGreater(b["steady"][0], 60)        # every busy decision loads
        self.assertEqual(b["on"][0], b["on"][1]); self.assertEqual(b["quiet"][1], 0); self.assertEqual(b["off"][1], 0)
        self.assertLessEqual(o["steady"][1], 1); self.assertLessEqual(o["on"][1], 4)
        self.assertEqual(sum(v[0] for v in b.values()), 300)                                           # only hits with a remote part

    # ---- the registered readings
    def session(self, p, t, w, o=None, base=None):
        base = base or {"n": {"q": 2.0, "t": 2.0, "o": 2.0}, "a": {"q": 1.6, "t": 4.0, "o": 3.0}, "e": {"q": 1.7, "t": 3.9, "o": 2.9}}
        self.arm(f"{p}vt_s16b4", ttft=t, lag=1.0); self.arm(f"{p}vw_s16b4", ttft=w, lag=12.0)
        self.arm(f"{p}vo_s16b4", ttft=o or t, lag=0.5)
        for k, v in base.items():
            self.arm(f"{p}v{k}_s16b4", ttft=v)

    def test_r1_helps_where_the_twin_arm_is_faster_and_level_where_it_is_not(self):
        self.session("lm_s1", t={"q": 1.5, "t": 2.0, "o": 2.0}, w={"q": 1.5, "t": 2.6, "o": 2.7})
        r = A.pooled(["lm_s1"], root=self.root, n=200)
        self.assertEqual(r["t"]["r1"]["verdict"], "HELPS", r["t"]); self.assertEqual(r["o"]["r1"]["verdict"], "HELPS", r["o"])
        self.assertEqual(r["q"]["r1"]["verdict"], "LEVEL", r["q"])
        self.assertAlmostEqual(r["o"]["r1"]["d"][0], -0.7, places=6); self.assertEqual(r["o"]["r1"]["d"][2], 150)
        self.assertEqual(r["whole"]["r1"]["verdict"], "HELPS")
        self.assertEqual(r["q"]["r2"]["verdict"], "LEADS"); self.assertEqual(r["q"]["r2"]["best"], "a")
        self.assertEqual(r["t"]["r2"]["verdict"], "FOLLOWS"); self.assertEqual(r["t"]["r2"]["best"], "n")
        self.assertAlmostEqual(r["t"]["r3"]["d"][0], 0.0, places=6); self.assertAlmostEqual(r["t"]["o_w"]["d"][0], -0.6, places=6)

    def test_r1_hurts_and_r2_behind_when_the_twin_arm_is_slower(self):
        self.session("lm_s2", t={"q": 1.5, "t": 2.9, "o": 3.0}, w={"q": 1.5, "t": 2.6, "o": 2.7}, o={"q": 1.5, "t": 2.0, "o": 2.0})
        r = A.pooled(["lm_s2"], root=self.root, n=200)
        self.assertEqual(r["t"]["r1"]["verdict"], "HURTS"); self.assertEqual(r["o"]["r1"]["verdict"], "HURTS")
        self.assertEqual(r["t"]["r2"]["verdict"], "BEHIND"); self.assertAlmostEqual(r["o"]["r3"]["d"][0], 1.0, places=6)

    def test_a_missing_arm_reads_running_and_two_sessions_pool(self):
        self.arm("lm_s3vt_s16b4", ttft={"q": 1.5, "t": 2.0, "o": 2.0})
        r = A.pooled(["lm_s3"], root=self.root, n=50)
        self.assertEqual(r["whole"]["r1"]["verdict"], "RUNNING"); self.assertEqual(r["whole"]["r2"]["verdict"], "RUNNING")
        self.session("lm_s4", t={"q": 1.5, "t": 2.0, "o": 2.0}, w={"q": 1.5, "t": 2.6, "o": 2.7})
        self.session("lm_s5", t={"q": 1.5, "t": 2.0, "o": 2.0}, w={"q": 1.5, "t": 2.6, "o": 2.7})
        self.assertEqual(A.pooled(["lm_s4", "lm_s5"], root=self.root, n=100)["o"]["r1"]["d"][2], 300)

    def test_the_report_and_the_pilot_print_every_reading(self):
        self.session("lm_s6", t={"q": 1.5, "t": 2.0, "o": 2.0}, w={"q": 1.5, "t": 2.6, "o": 2.7})
        out = []
        res = A.report(["lm_s6"], root=self.root, out=out.append, n=100)
        txt = "\n".join(out)
        for needle in ("steady busy", "on-off", "whole run", "R1 t - w", "-> HELPS (registered)", "R2 t - best (n)", "R3 t - o",
                       "lm_s6 w after the link turned busy", "lm_s6 t after the link turned quiet"):
            self.assertIn(needle, txt)
        json.dumps(res, default=str)
        self.arm("lm_s6va_s16b4", ttft={"q": 1.6, "t": 4.0, "o": 3.0})
        out = []
        res = A.pilot("lm_s6", root=self.root, out=out.append)
        txt = "\n".join(out)
        self.assertEqual(sorted(res), ["a", "o", "t", "w"])                                         # r did not run here
        self.assertEqual(res["w"]["priced_quiet_mbps"], 540); self.assertIn("-> RLKV_T280_QUIET_MBPS", txt)
        self.assertIn("AGAINST the middle link's state", txt); self.assertIn("nothing for the twin to add", txt)
        self.assertLess(res["w"]["own_mbps"]["steady"], 50); self.assertGreater(res["w"]["mid_mbps"]["steady"], 1000)

    # ---- the stamper
    def test_the_stamper_copies_decision_lines_with_the_time_they_appeared(self):
        src = os.path.join(self.root, "serve.log"); out = os.path.join(self.root, "stamped.log")
        open(src, "w").close()
        p = subprocess.Popen([sys.executable, os.path.join(REPO, "tools", "analysis", "analyze_twin_network.py"), "--stamp", src, out], env=CLEAN_ENV)
        try:
            time.sleep(0.5); t_a = time.time()
            with open(src, "a") as fh:
                fh.write("INFO something else\n(EngineCore pid=7) RLKV-DEC req=cmpl-rlkv000004-0-ab L=1 gpu=0 hits=1 hC=0 hS=2 p_us=1 rC_mbps=0 "
                         "rS_mbps=500 waitS_ms=0 cut=1 class=all tie=0 devq=1 twin=0 admit_ms=1\n(EngineCore pid=7) RLKV-DEVQ dev=net:ndgpu0 "
                         "lat_ms=- util=0.9 quiet=0 src=twin\nhalf a li")
            self.assertTrue(wait_for(lambda: os.path.exists(out) and len(read(out).splitlines()) == 2))
            with open(src, "w") as fh:                                                              # the engine restarts: a new log
                fh.write("(EngineCore pid=8) RLKV-DEVQ dev=net:ndgpu0 lat_ms=- util=0.1 quiet=1\n")
            self.assertTrue(wait_for(lambda: len(read(out).splitlines()) == 3))
        finally:
            p.terminate(); p.wait(timeout=15)
        lines = read(out).splitlines()
        self.assertTrue(all(t_a - 0.01 <= float(ln.split(" ", 1)[0]) <= time.time() for ln in lines), lines)
        self.assertIn("RLKV-DEC req=cmpl-rlkv000004", lines[0]); self.assertIn("src=twin", lines[1]); self.assertIn("pid=8", lines[2])
        m = A.DEC.match(lines[0])
        self.assertEqual((int(m.group(2)), int(m.group(5)), m.group(7)), (4, 2, "all"))


# ====================================================================================================== the documents
class TheDocuments(unittest.TestCase):
    def test_the_registration_is_a_draft_with_its_readings_and_disclosures(self):
        t = read(NOTE)
        head = t.split("\n", 4)[2] + t.split("\n", 4)[0]   # 12-07: DRAFT before the pilot, BINDING after it -- the test must survive the task's own run
        self.assertTrue("DRAFT" in head or "BINDING" in head, head[:120])
        for needle in ("R1", "R2", "R3", "HELPS", "LEVEL", "HURTS", "LEADS", "FOLLOWS", "BEHIND", "fails if", "2 SE",
                       "q t q o q t q o q o", "RLKV_SCHED_NET_TWIN", "ndgpu0", "snds2-eth2", "nothing for the twin to add",
                       "emulated", "sampled", "1 %", "0.4 s", "root", "deprecated", "one model", "oracle"):
            self.assertIn(needle, t, needle)
        self.assertNotRegex(t.lower(), r"falsif")
        for word in ("wear", "health", "smart ", "tbw"):
            self.assertNotIn(word, t.lower(), word)

    def test_the_readmes_and_the_names_table_carry_the_new_files(self):
        names = read(os.path.join(REPO, "docs", "NAMES.md"))
        for f in ("experiments/network_tier/setup_twin_topology.sh", "experiments/network_tier/traffic_agent.py",
                  "experiments/network_tier/run_twin_network.sh", "experiments/network_tier/launch_twin_network.sh",
                  "tools/analysis/analyze_twin_network.py", "docs/notes/twin_network_2026-12-07.md", "tests/test_twin_network_experiment.py"):
            self.assertIn(f"| `{f}` | T280 |", names, f)
        rd = read(os.path.join(NT, "README.md"))
        for needle in ("sudo bash experiments/network_tier/setup_twin_topology.sh", "touch logs/T280_GO", "RLKV_T280_MODE=pilot",
                       "launch_twin_network.sh", "analyze_twin_network.py --pilot lm_twp1", "setup_twin_topology.sh teardown",
                       "traffic_agent.py", "RLKV_T280_QUIET_MBPS"):
            self.assertIn(needle, rd, needle)
        self.assertIn("T280", read(os.path.join(REPO, "experiments", "README.md")))
        self.assertIn("`analyze_twin_network.py`", read(os.path.join(REPO, "tools", "README.md")))
        for f in (SETUP, AGENT, RUNNER, LAUNCHER, os.path.join(REPO, "tools", "analysis", "analyze_twin_network.py")):
            self.assertIn("T280", read(f).split("\n", 4)[1] + read(f).split("\n", 4)[0] + read(f).split("\n", 4)[2], f)
            self.assertNotRegex(os.path.basename(f), r"t\d{3}")                                     # descriptive names only


if __name__ == "__main__":
    unittest.main()
