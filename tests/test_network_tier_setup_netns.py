"""experiments/network_tier/setup_netns.sh -- the network tier's one root step (12-05). It cannot run in the suite (root), so the
suite pins its text: the namespace and veth pair, a 10 Gbit/s token bucket on BOTH ends (the first test's method; Mininet's TCLink
caps at 1000 Mbit/s and was silently ignored), the server and iperf3 run as the invoking user on their own cores, the ownership
guard, and the status / teardown branches. Run as a non-root user it must refuse before touching anything."""
import os
import re
import subprocess
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(REPO, "experiments", "network_tier", "setup_netns.sh")
with open(SCRIPT) as _fh:
    TEXT = _fh.read()


class TheSetupText(unittest.TestCase):
    def test_bash_syntax(self):
        self.assertEqual(subprocess.run(["bash", "-n", SCRIPT], capture_output=True).returncode, 0)

    def test_namespace_veth_and_addresses(self):
        for needle in ('ip netns add "$NS"', 'ip link add "$V0" type veth peer name "$V1"', 'ip link set "$V1" netns "$NS"',
                       'ip addr add "$IP0/24" dev "$V0"', 'ip netns exec "$NS" ip addr add "$IP1/24" dev "$V1"'):
            self.assertIn(needle, TEXT)
        self.assertIn("NS=kvsrv; V0=kvnet0; V1=kvnet1; IP0=10.77.0.1; IP1=10.77.0.2", TEXT)

    def test_ten_gbit_token_bucket_on_both_ends(self):
        self.assertIn('TBF="tbf rate 10gbit burst 16mbit latency 20ms"', TEXT)
        self.assertIn('tc qdisc replace dev "$V0" root $TBF', TEXT)
        self.assertIn('ip netns exec "$NS" tc qdisc replace dev "$V1" root $TBF', TEXT)
        self.assertNotIn("TCLink", re.sub(r"#.*", "", TEXT))

    def test_server_and_iperf3_run_as_the_user_on_their_own_cores(self):
        joined = TEXT.replace("\\\n", " ").splitlines()                 # a command continued with \ is one command
        lines = [l for l in joined if "kv_server.py" in l and "ip netns exec" in l]
        self.assertTrue(lines and all('sudo -u "$SUDO_USER"' in l and "taskset -c" in l for l in lines), lines)
        iperf = [l for l in joined if "iperf3 -s" in l]
        self.assertTrue(iperf and all('sudo -u "$SUDO_USER"' in l and "taskset -c" in l for l in iperf), iperf)
        self.assertIn('--host "$IP1" --port "$PORT" --ctl-port "$CTL" --cap-gb "$cap"', TEXT)

    def test_guard_teardown_status_and_idempotence(self):
        self.assertIn("MARK=/run/rlkv-kvsrv.owner", TEXT)
        self.assertIn("was not made by this script", TEXT)              # refuses names it did not create
        self.assertIn('is already in use on this host', TEXT)          # refuses a taken subnet
        self.assertIn("ours && teardown", TEXT)                        # re-running replaces its own setup
        for branch in ("  setup) setup", "  status) status", "  teardown) ours ||"):
            self.assertIn(branch, TEXT)
        self.assertIn('ip netns pids "$NS"', TEXT)                     # teardown stops only processes inside the namespace


class AsANonRootUser(unittest.TestCase):
    @unittest.skipIf(os.geteuid() == 0, "the suite runs as root")
    def test_it_refuses_before_touching_anything(self):
        for cmd in ("setup", "status", "teardown"):
            r = subprocess.run(["bash", SCRIPT, cmd], capture_output=True, text=True, timeout=30)
            self.assertEqual(r.returncode, 1, (cmd, r.stdout, r.stderr))
            self.assertIn("needs root", r.stdout)


if __name__ == "__main__":
    unittest.main()
