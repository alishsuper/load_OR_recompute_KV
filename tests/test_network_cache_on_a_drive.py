"""T282 (12-09), the network tier with the remote cache on a drive: the root step's cache-server sub-command (its arguments, and
its restart against stubs -- it cannot be run without root), the runner (its arms, the store's checks, the drive guard beside an
arm, the holds; stage 3's runner, untouched, as its library), the launcher's refusals, the reader on synthetic logs, the documents.
Nothing here starts an engine, touches a GPU, a namespace, a switch, the cache server, the tier drive or /dev/shm: the scripts'
functions are taken out of the files and run in temporary trees against stubs, and the runner itself is only run on the refusals
that come before it loads anything. Session names in every reader call are ones no run banks (lm_zx / lm_zy)."""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools")); sys.path.insert(0, os.path.join(REPO, "tests"))
import _paths  # noqa: E402,F401
import analyze_network_preload as R  # noqa: E402
import kv_drive_guard as G  # noqa: E402
import test_chain_gate_reclaimable as CG  # noqa: E402
import test_network_preload_experiment as NP  # noqa: E402

NT = os.path.join(REPO, "experiments", "network_tier")
SETUP = os.path.join(NT, "setup_twin_topology.sh")
RUNNER = os.path.join(NT, "run_network_cache_on_a_drive.sh")
LAUNCHER = os.path.join(NT, "launch_network_cache_on_a_drive.sh")
LIB = os.path.join(NT, "run_network_preload.sh")
GUARD = os.path.join(REPO, "tools", "guards", "kv_drive_guard.py")
READER = os.path.join(REPO, "tools", "analysis", "analyze_network_preload.py")
NOTE = os.path.join(REPO, "docs", "notes", "network_cache_on_a_drive_2026-12-09.md")
CLEAN_ENV = {k: v for k, v in os.environ.items() if not k.startswith(("GIT_", "RLKV_", "KV_"))}
ME = subprocess.run(["id", "-un"], capture_output=True, text=True).stdout.strip()


def read(p):
    with open(p) as fh:
        return fh.read()


def write(p, text, mode=None):
    with open(p, "w") as fh:
        fh.write(text)
    if mode:
        os.chmod(p, mode)


def code(text):
    return "\n".join(re.sub(r"\s+#.*$", "", ln) for ln in text.splitlines() if not ln.lstrip().startswith("#"))


def fn(text, name):
    """A shell function's text, from its first line to the closing brace at the start of a line."""
    i = text.index(f"\n{name}() {{") + 1
    return text[i:text.index("\n}\n", i) + 3]


def bash(script, cwd=None, env=None, timeout=120):
    return subprocess.run(["bash", "-c", script], capture_output=True, text=True, cwd=cwd, timeout=timeout, env=dict(CLEAN_ENV, **(env or {})))


DISK_STATS = {"ok": True, "store": "disk", "disk_dir": "/mnt/tier/kv_cache_store", "cap_bytes": 400 * 10**9, "bypass": "o_direct",
              "bypass_note": "reads are O_DIRECT in 4096-byte blocks (ext4)", "keys": 0, "bytes": 0, "files": 0, "disk_bytes": 0, "writing_bytes": 0}
MEMORY_STATS = {"ok": True, "cap_bytes": 45 * 10**9, "keys": 0, "bytes": 0}


# ====================================================================================================== the root step's sub-command
class TheCacheServerSubCommand(unittest.TestCase):
    T = read(SETUP)

    def setUp(self):
        self.d = tempfile.mkdtemp(prefix="t282setup_"); self.addCleanup(shutil.rmtree, self.d, True)
        self.store = os.path.join(self.d, "store"); os.makedirs(self.store)
        os.makedirs(os.path.join(self.d, "repo", "logs")); os.makedirs(os.path.join(self.d, "repo", ".venv_lmcache", "bin"))
        write(os.path.join(self.d, "repo", ".venv_lmcache", "bin", "python3"), "#!/bin/sh\n", 0o755)
        self.pre = ('set -u\ndie() { echo "DIE: $*"; exit 1; }\nsay() { echo "SAY: $*"; }\n'
                    f'REPO={self.d}/repo; SUDO_USER=${{AS_USER:-{ME}}}; MARK=/run/x; CACHE_HOST=ndcache; KV_PORT=65432; KV_CTL=65433; KV_CORES=28-31\n'
                    'declare -A H_IP; H_IP[ndcache]=10.78.0.2\n')

    def args(self, *a, env=None):
        r = bash(self.pre + fn(self.T, "cache_server_args") + "cache_server_args " + " ".join(f"'{x}'" for x in a)
                 + '; echo "OK store=$CS_STORE dir=$CS_DIR cap=$CS_CAP"\n', env=env)
        return r.returncode, r.stdout + r.stderr

    def test_it_is_a_fourth_command_and_the_three_others_are_as_they_were(self):
        self.assertEqual(subprocess.run(["bash", "-n", SETUP], capture_output=True).returncode, 0)
        cases = self.T[self.T.index('\ncase "$CMD" in'):]
        for branch in ('  setup) setup "${2:-45}" ;;', "  status) status ;;", '  cache-server) cache_server "${2:-}" "${3:-}" "${4:-}" ;;', "  teardown)",
                       '  *) die "usage: sudo bash $0 [setup [CAP_GB]] | status | teardown" ;;'):
            self.assertIn(branch, cases, branch)
        self.assertIn("#   cache-server memory [CAP_GB] | disk <dir> <cap-gb>", self.T)          # the header says what it is

    def test_setup_still_starts_the_memory_store_with_its_one_line(self):
        body = self.T[self.T.index("\nsetup() {"):self.T.index('\ncase "$CMD" in')]
        joined = body.replace("\\\n", " ")
        kv = [ln for ln in joined.splitlines() if "kv_server.py" in ln and "ip netns exec" in ln]
        self.assertEqual(len(kv), 1)
        self.assertIn('--host "${H_IP[$CACHE_HOST]}" --port "$KV_PORT" --ctl-port "$KV_CTL" --cap-gb "$cap" >> "$log" 2>&1 < /dev/null &', kv[0])
        self.assertNotIn("disk", code(body).lower().replace("disk store", ""))                   # setup knows nothing of the drive
        self.assertNotIn("cache_server", body)

    def test_the_restart_uses_setups_start_line_with_the_stores_options(self):
        body = fn(self.T, "cache_server").replace("\\\n", " ")
        mine = [ln for ln in body.splitlines() if "kv_server.py" in ln and "ip netns exec" in ln]
        setup = [ln for ln in self.T[self.T.index("\nsetup() {"):].replace("\\\n", " ").splitlines() if "kv_server.py" in ln and "ip netns exec" in ln]
        self.assertEqual(len(mine), 1)
        norm = lambda s: re.sub(r"\s+", " ", s).strip()  # noqa: E731
        self.assertEqual(norm(mine[0]), norm(setup[0]).replace('--cap-gb "$cap"', '"${store_args[@]}"'))
        self.assertIn('store_args=(--disk-dir "$CS_DIR" --disk-cap-gb "$CS_CAP")', body); self.assertIn('store_args=(--cap-gb "$CS_CAP")', body)

    def test_it_touches_only_the_cache_server(self):
        body = code(fn(self.T, "cache_server") + fn(self.T, "kv_server_pids") + fn(self.T, "cache_server_args"))
        for word in ("ovs-vsctl", "ovs-ofctl", "ip link", "ip addr", "ip netns add", "ip netns del", "tc ", "stop_twin", "stop_ryu", "start_twin",
                     "start_ryu", "teardown", "TRAFFIC", "iperf", "pkill", "rm -", "mkdir -", "$X1_HOST", "$X2_HOST", "$MARK\"\n"):
            self.assertNotIn(word, body, word)
        self.assertIn('ip netns pids "$CACHE_HOST"', body); self.assertIn("experiments/network_tier/kv_server\\.py", body)
        self.assertLess(body.index("cache_server_args \"$@\""), body.index("kill "))              # the arguments are refused before anything stops
        self.assertLess(body.index("ours || die"), body.index("kill "))

    def test_the_arguments(self):
        self.assertEqual(self.args("memory"), (0, "OK store=memory dir= cap=45\n"))
        self.assertEqual(self.args("memory", "60"), (0, "OK store=memory dir= cap=60\n"))
        self.assertEqual(self.args("disk", self.store, "400"), (0, f"OK store=disk dir={self.store} cap=400\n"))

    def test_bad_arguments_are_refused(self):
        os.symlink(self.store, os.path.join(self.d, "link"))
        os.makedirs(os.path.join(self.d, "has space"))
        for a, why in (((), "usage: sudo bash"), (("ram",), "usage: sudo bash"), (("memory", "0"), "positive whole number"),
                       (("memory", "4x"), "positive whole number"), (("memory", "45", "extra"), "takes one argument"),
                       (("disk",), "needs the directory and the cap"), (("disk", self.store), "needs the directory and the cap"),
                       (("disk", "relative/dir", "400"), "must be an absolute path"), (("disk", os.path.join(self.d, "absent"), "400"), "is not an existing directory"),
                       (("disk", os.path.join(self.d, "link"), "400"), "is not an existing directory"),
                       (("disk", os.path.join(self.d, "has space"), "400"), "characters outside"), (("disk", self.store + "/../store", "400"), "'..' part"),
                       (("disk", self.store, "0"), "positive whole number"), (("disk", self.store, "400GB"), "positive whole number"),
                       (("disk", "/", "400"), "not a place for a store"), (("disk", os.path.join(self.d, "repo", "logs"), "400"), "not a place for a store")):
            rc, out = self.args(*a)
            self.assertEqual(rc, 1, (a, out)); self.assertIn(why, out, a); self.assertNotIn("OK store", out, a)

    def test_the_directory_must_belong_to_the_user_not_to_root(self):
        rc, out = self.args("disk", self.store, "400", env={"AS_USER": "someone_else"})
        self.assertEqual(rc, 1); self.assertIn(f"belongs to {ME}, not to someone_else", out); self.assertIn("not by root", out)

    def test_only_processes_running_the_server_inside_the_namespace_are_its_pids(self):
        srv = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)", "experiments/network_tier/kv_server.py", "--host", "x"])
        other = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)", "some_other_tool.py"])
        try:
            r = bash(self.pre + f'ip() {{ [ "$1 $2 $3" = "netns pids ndcache" ] && echo "{srv.pid} {other.pid} 99999999"; }}\n' + fn(self.T, "kv_server_pids") + "kv_server_pids\n")
            self.assertEqual(r.stdout.split(), [str(srv.pid)], r.stderr)
        finally:
            srv.kill(); other.kill(); srv.wait(); other.wait()

    def restart(self, args, stats, env=None, pids="101 102"):
        """cache_server against stubs: `ip netns exec` records its command line and, unless DIES, leaves a server pid; kill clears the
        pids unless STUBBORN; ctl answers once a server was started."""
        d = self.d
        write(os.path.join(d, "pids"), pids + "\n"); write(os.path.join(d, "stats"), json.dumps(stats) + "\n")
        for old in ("exec", "kills"):
            if os.path.exists(os.path.join(d, old)):
                os.remove(os.path.join(d, old))
        stubs = (f'T={d}\nours() {{ [ "${{OURS:-1}}" = 1 ]; }}\nexists_ns() {{ return 0; }}\nas_user() {{ "$@"; }}\nsleep() {{ command sleep 0.1; }}\n'
                 'kv_server_pids() { cat "$T/pids" 2>/dev/null; }\n'
                 'kill() { echo "kill $*" >> "$T/kills"; [ "${STUBBORN:-0}" = 1 ] || : > "$T/pids"; }\n'
                 'ip() { echo "$*" >> "$T/exec"; [ "${DIES:-0}" = 1 ] || echo 999 > "$T/pids"; }\n'
                 'ctl() { case "$1" in ping) [ -s "$T/pids" ] && [ -f "$T/exec" ];; stats) cat "$T/stats";; esac; }\n')
        r = bash(self.pre + stubs + fn(self.T, "store_line") + fn(self.T, "cache_server_args") + fn(self.T, "cache_server")
                 + "cache_server " + " ".join(f"'{x}'" for x in args) + "\n", env=dict(env or {}, KV_RESTART_WAIT_S="20"))
        got = lambda n: read(os.path.join(d, n)) if os.path.exists(os.path.join(d, n)) else ""  # noqa: E731
        return r.returncode, r.stdout + r.stderr, got("exec"), got("kills")

    def test_a_restart_onto_the_drive_stops_the_old_server_and_starts_the_disk_store_as_the_user_pinned(self):
        rc, out, ex, kills = self.restart(("disk", self.store, "400"), dict(DISK_STATS, disk_dir=self.store))
        self.assertEqual(rc, 0, out)
        self.assertEqual(kills.split("\n")[:2], ["kill 101", "kill 102"])                        # the old server, by pid, before anything starts
        self.assertEqual(ex.strip(), f"netns exec ndcache sudo -u {ME} setsid nohup taskset -c 28-31 {self.d}/repo/.venv_lmcache/bin/python3 "
                         f"{self.d}/repo/experiments/network_tier/kv_server.py --host 10.78.0.2 --port 65432 --ctl-port 65433 --disk-dir {self.store} --disk-cap-gb 400")
        self.assertIn("it empties the directory first; waiting up to 20 s", out)
        self.assertIn(f"the active store: disk {self.store}, cap 400 GB, reads bypass the page cache by o_direct (reads are O_DIRECT in 4096-byte blocks (ext4))", out)
        self.assertTrue(os.path.exists(os.path.join(self.d, "repo", "logs", "twin_network_kv_server.log")))

    def test_a_restart_back_into_memory(self):
        rc, out, ex, _ = self.restart(("memory",), MEMORY_STATS)
        self.assertEqual(rc, 0, out)
        self.assertTrue(ex.strip().endswith("--host 10.78.0.2 --port 65432 --ctl-port 65433 --cap-gb 45"), ex)
        self.assertIn("the active store: memory, cap 45 GB", out)

    def test_it_stops_when_the_server_that_came_up_is_not_the_store_asked_for(self):
        rc, out, _, _ = self.restart(("disk", self.store, "400"), MEMORY_STATS)
        self.assertEqual(rc, 1); self.assertIn("do not show the disk store asked for", out); self.assertIn("memory, cap 45 GB", out)
        rc, out, _, _ = self.restart(("disk", self.store, "400"), dict(DISK_STATS, disk_dir=self.store, cap_bytes=100 * 10**9))
        self.assertEqual(rc, 1); self.assertIn("do not show the disk store asked for", out)
        rc, out, _, _ = self.restart(("memory", "45"), dict(DISK_STATS, disk_dir=self.store))
        self.assertEqual(rc, 1); self.assertIn("do not show the memory store asked for", out)

    def test_a_server_that_exits_before_it_answers_is_said_with_its_log(self):
        write(os.path.join(self.d, "repo", "logs", "twin_network_kv_server.log"), "kv_server: REFUSED -- the directory is not empty and has no marker\n")
        rc, out, ex, _ = self.restart(("disk", self.store, "400"), DISK_STATS, env={"DIES": "1"})
        self.assertEqual(rc, 1); self.assertIn("exited before it answered", out); self.assertIn("REFUSED -- the directory is not empty", out)

    def test_nothing_is_started_when_the_old_server_does_not_stop_or_the_setup_is_not_ours(self):
        rc, out, ex, _ = self.restart(("disk", self.store, "400"), DISK_STATS, env={"STUBBORN": "1"})
        self.assertEqual(rc, 1); self.assertIn("did not stop", out); self.assertIn("nothing was started", out); self.assertEqual(ex, "")
        rc, out, ex, kills = self.restart(("disk", self.store, "400"), DISK_STATS, env={"OURS": "0"})
        self.assertEqual(rc, 1); self.assertIn("no setup of ours", out); self.assertEqual((ex, kills), ("", ""))
        rc, out, ex, kills = self.restart(("disk", "relative", "400"), DISK_STATS)
        self.assertEqual(rc, 1); self.assertEqual((ex, kills), ("", ""))                           # a bad argument stops nothing

    def test_status_says_which_store_is_active(self):
        st = self.T[self.T.index("\nstatus() {"):self.T.index("\nstart_ryu() {")]
        self.assertIn('echo "   the active store: $(store_line "$kvs")"', st); self.assertIn("kv_server STATS", st)
        self.assertIn('echo "   the KV server does not answer"', st)
        for stats, want in ((MEMORY_STATS, "memory, cap 45 GB"),
                            (DISK_STATS, "disk /mnt/tier/kv_cache_store, cap 400 GB, reads bypass the page cache by o_direct (reads are O_DIRECT in 4096-byte blocks (ext4))"),
                            (dict(DISK_STATS, bypass="fadvise", bypass_note=""), "disk /mnt/tier/kv_cache_store, cap 400 GB, reads bypass the page cache by fadvise")):
            r = bash(fn(self.T, "store_line") + "store_line \"$S\"\n", env={"S": json.dumps(stats)})
            self.assertEqual(r.stdout.strip(), want)
        self.assertEqual(bash(fn(self.T, "store_line") + "store_line 'not json'\n").stdout.strip(), "unreadable STATS")

    @unittest.skipIf(os.geteuid() == 0, "the suite runs as root")
    def test_as_a_non_root_user_the_sub_command_refuses_before_touching_anything(self):
        r = subprocess.run(["bash", SETUP, "cache-server", "disk", self.store, "400"], capture_output=True, text=True, timeout=30, env=CLEAN_ENV)
        self.assertEqual(r.returncode, 1); self.assertIn("needs root", r.stdout)
        self.assertEqual(os.listdir(self.store), [])


# ====================================================================================================== the runner
class TheRunner(unittest.TestCase):
    T = read(RUNNER)
    L = read(LIB)

    def test_syntax_and_bad_arguments_are_refused_before_anything_is_loaded(self):
        self.assertEqual(subprocess.run(["bash", "-n", RUNNER], capture_output=True).returncode, 0)
        first_load = self.T.index('. <(library)')
        for args, env, why in ((("zz9", "sideways"), {}, "order must be forward or reverse"), (("zz9",), {"RLKV_T282_MODE": "huge"}, "RLKV_T282_MODE must be pilot or full"),
                               (("zz9",), {"RLKV_T282_CAP_GB": "0"}, "RLKV_T282_CAP_GB must be"), (("zz9",), {"RLKV_T282_CAP_GB": "4e2"}, "RLKV_T282_CAP_GB must be"),
                               (("zz9",), {"RLKV_T282_CLEAR_WAIT_S": "soon"}, "RLKV_T282_CLEAR_WAIT_S must be"),
                               (("zz9",), {"RLKV_T282_STORE_DIR": "/tmp/somewhere"}, "must be a directory under /mnt/tier/"),
                               (("zz9",), {"RLKV_T282_STORE_DIR": "/mnt/tier/"}, "must be a directory under /mnt/tier/")):
            r = subprocess.run(["bash", RUNNER, *args], capture_output=True, text=True, env=dict(CLEAN_ENV, **env), timeout=30)
            self.assertEqual(r.returncode, 2, (args, env, r.stdout)); self.assertIn(why, r.stdout)
        self.assertEqual(len(re.findall(r"exit 2;;", self.T)), 14)                                 # 12-16: +1, the SSD-busy job's kind; 12-15: +7, the schedule's own case and the ssd option's settings
        self.assertLess(self.T.rindex("exit 2;;"), first_load)                                    # every such refusal sits before the library is loaded
        self.assertFalse(os.path.exists(os.path.join(REPO, "logs", "t282_network_cache_on_a_drive_zz9_chain.log")))
        self.assertFalse(os.path.exists(os.path.join(REPO, "logs", ".t282_network_cache_on_a_drive_zz9.lock")))

    def test_the_arms_the_order_the_schedule_and_the_pilot(self):
        self.assertIn('NREQ=2000; PH=200; SCHEDULE="q,t,q,o,q,t,q,o,q,o"; LIST="${LMP}vv_s16b4|V ${LMP}vd_s16b4|D ${LMP}vu_s16b4|U ${LMP}vc_s16b4|C ${LMP}va_s16b4|A"', self.T)
        self.assertIn('NREQ=300; PH=100; SCHEDULE="q,t,q"; LIST="${LMP}vu_s16b4|U"', self.T)
        self.assertIn('NREQ=2000; PH=200; SCHEDULE="q,t,q,o,q,t,q,o,q,o"; LIST=', self.L)       # stage 3's requests, phases and schedule
        self.assertNotRegex(code(self.T), r"\|T\b|\|B\b|\|K\b")                                      # t, b, k are not run
        self.assertEqual(re.findall(r".*\|N\b.*", code(self.T)), [ln for ln in code(self.T).splitlines() if ln.startswith('[ -z "$N_NAMED" ] || LIST=')])   # always recompute: only when named (12-17)
        self.assertIn("lm_run \"$@\"; RC=$?", fn(self.T, "run_cell"))

    def test_a_subset_of_the_arms_keeps_the_lists_order(self):
        """12-09 (the user: "three rows first"): RLKV_T282_ARMS picks letters of the full list; the order stays the list's own."""
        seg = self.T[self.T.index("T282_ARMS=${RLKV_T282_ARMS:-v d u c a}"):self.T.index('[ "$ORDER" = reverse ]')]
        pre = ('say() { echo "SAY $*"; }\nDMODE=full; LMP=lm_zx\n'
               'LIST="${LMP}vv_s16b4|V ${LMP}vd_s16b4|D ${LMP}vu_s16b4|U ${LMP}vc_s16b4|C ${LMP}va_s16b4|A"\n')
        run = lambda env: bash(pre + seg + 'echo "LIST=$LIST"\n', env=env).stdout
        self.assertIn("LIST=lm_zxvv_s16b4|V lm_zxvd_s16b4|D lm_zxvu_s16b4|U lm_zxvc_s16b4|C lm_zxva_s16b4|A", run({}))
        self.assertIn("LIST=lm_zxvu_s16b4|U lm_zxvc_s16b4|C lm_zxva_s16b4|A\n", run({"RLKV_T282_ARMS": "a c u"}))
        self.assertIn("ABORT: RLKV_T282_ARMS takes the letters v d u c a, not 't'", run({"RLKV_T282_ARMS": "u t"}))

    def test_always_recompute_runs_only_when_named_and_in_the_order_named(self):
        """12-17: the CPU-busy session with ours and the baselines ("eo l n so w a"); unnamed, the session is what it was."""
        seg = self.T[self.T.index("T282_ARMS=${RLKV_T282_ARMS:-v d u c a}"):self.T.index('say "T282 the network tier with the remote cache on a drive, mode')]
        pre = ('say() { echo "SAY $*"; }\nDMODE=${MODE_T:-full}; LMP=lm_zx; ORDER=${ORDER_T:-forward}; PORT_KINDS="S W E L"; OWN_KINDS="SO EO"; FIT_KINDS="F G H I"; ROOM_KINDS="M X Z J"\n'
               'LIST="${LMP}vv_s16b4|V ${LMP}vd_s16b4|D ${LMP}vu_s16b4|U ${LMP}vc_s16b4|C ${LMP}va_s16b4|A"\n')
        def run(env):
            out = bash(pre + seg + 'echo "LIST=$(echo $LIST)"\n', env=env).stdout
            return [c.split("|")[1] for c in out.split("LIST=")[1].split()] if "LIST=" in out else out
        self.assertEqual(run({"RLKV_T282_ARMS": "eo l n so w a"}), ["EO", "L", "N", "SO", "W", "A"])
        self.assertEqual(run({"RLKV_T282_ARMS": "eo l n so w a", "ORDER_T": "reverse"}), ["A", "W", "SO", "N", "L", "EO"])
        self.assertEqual(run({"RLKV_T282_ARMS": "n"}), ["N"]); self.assertEqual(run({"RLKV_T282_ARMS": "a n"}), ["A", "N"])
        self.assertEqual(run({}), ["V", "D", "U", "C", "A"]); self.assertEqual(run({"RLKV_T282_ARMS": "s so e eo"}), ["S", "SO", "E", "EO"])
        self.assertIn("ABORT: always recompute (n) is not run in the pilot", run({"RLKV_T282_ARMS": "u n", "MODE_T": "pilot"}))
        self.assertIn('N) echo "$ENV_N";;', self.L)                                                  # the library's own always recompute, unchanged

    def test_everything_an_arm_runs_is_stage_threes_through_the_library(self):
        c = code(self.T)
        self.assertIn('LIB=$(cd "$(dirname "$0")" && pwd)/run_network_preload.sh', c); self.assertIn('. <(library)', c)
        for own in ("arm_env()", "lm_arm()", "lm_run()", "hard_teardown()", "banners()", "ENV_", "PF_ENV", "RLKV_PREFETCH", "RLKV_SCHED", "systemd-run", "LMCACHE_"):
            self.assertNotIn(own, c, f"{own}: the runner must take it from stage 3's runner, not carry its own")
        self.assertIn("unset RLKV_T281_FLOWS RLKV_T281_ONOFF RLKV_T281_WORKLOAD RLKV_T281_QUIET_MBPS RLKV_T281_EVERY_RANK RLKV_T281_SKIP_ARM", c)
        self.assertLess(c.index("unset RLKV_T281_FLOWS"), c.index('. <(library)'))
        self.assertIn("NETLIB_LOG=logs/t282_network_cache_on_a_drive_${SUFFIX}_chain.log; NETLIB_LOCK=logs/.t282_network_cache_on_a_drive_${SUFFIX}.lock", c)
        self.assertNotIn("\ncd ", c[:c.index('. <(library)')])                                        # the library changes directory itself, from $0
        # the library's defaults are the registered ones the unset leaves in force
        for needle in ("FLOWS=${RLKV_T281_FLOWS:-8}", "ONOFF=${RLKV_T281_ONOFF:-20 20}", "WL=${RLKV_T281_WORKLOAD:-hiloc4800T3L}", "QUIET_MBPS=${RLKV_T281_QUIET_MBPS:-540}"):
            self.assertIn(needle, self.L)

    ARMS_AT = 'if [ "$MODE" = pilot ]; then'
    NAMES_AT = 'LOG=logs/t281_network_preload_${SUFFIX}_chain.log; LOCK=logs/.t281_network_preload_${SUFFIX}.lock'

    def ok(self, lib):
        """The runner's own check of the file it cuts (library_ok): its exit status."""
        defs = "\n".join(ln for ln in self.T.splitlines() if ln.startswith(("ARMS_AT=", "NAMES_AT=", "library_ok() {")))
        return bash(f"LIB='{lib}'\n" + defs + "\nlibrary_ok\n").returncode

    def cut(self, lib=LIB):
        """The runner's own `library` function (its two cut lines and the awk), run on a file: what it would source."""
        defs = "\n".join(ln for ln in self.T.splitlines() if ln.startswith(("ARMS_AT=", "NAMES_AT=", "library() {")))
        return bash(f"LIB='{lib}'\n" + defs + "\nlibrary\n").stdout

    def test_stage_threes_runner_is_not_touched_and_is_sourced_up_to_its_own_arm_list(self):
        self.assertIn(f"ARMS_AT='{self.ARMS_AT}'", self.T); self.assertIn(f"NAMES_AT='{self.NAMES_AT}'", self.T)
        lines = self.L.splitlines()
        self.assertEqual(lines.count(self.NAMES_AT), 1)                                             # its log and lock: one line, replaced
        self.assertTrue(lines[lines.index(self.ARMS_AT) + 1].startswith("  NREQ="))                # the FIRST such line opens its arm list
        self.assertEqual(self.ok(LIB), 0)
        for trace in ("NETLIB", "T282", "t282", "cache_on_a_drive", "kv_drive_guard"):
            self.assertNotIn(trace, self.L, f"{trace}: stage 3's runner must not know of this task")
        got = self.cut().splitlines(); n = lines.index(self.ARMS_AT)
        self.assertEqual(len(got), n)                                                                 # everything before its arm list, nothing after
        diff = [(a, b) for a, b in zip(got, lines[:n]) if a != b]
        self.assertEqual(diff, [("LOG=$NETLIB_LOG; LOCK=$NETLIB_LOCK", self.NAMES_AT)])               # one line differs: the log and the lock
        text = "\n".join(got)
        for needle in ("\nlm_arm() {", "\nlm_run() {", "arm_env() {", "treatment preflight PASSED", "hard_teardown() {", "nohup systemd-run --user --scope",
                       'tools/guards/effect_gate.py "$ARM" --at "$EDONE"', 'analyze_network_preload.py --effect "$ARM"', "tools/run/cool_down.sh auto 1200"):
            self.assertIn(needle, text, needle)
        for absent in ("NREQ=2000", "NREQ=600", "T281 COMPLETE", "for C in $LIST; do", "[ -f logs/T281_HOLD ]", "--session \"$LMP\""):
            self.assertNotIn(absent, text, absent)                                                    # none of stage 3's own session
        d = tempfile.mkdtemp(prefix="t282cut_"); self.addCleanup(shutil.rmtree, d, True)
        write(os.path.join(d, "cut.sh"), text + "\n")
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(d, "cut.sh")], capture_output=True).returncode, 0)
        loaded = 'declare -F lm_run >/dev/null && declare -F arm_env >/dev/null'
        self.assertIn('[ "${LOG:-}" = "$NETLIB_LOG" ] && [ "${LOCK:-}" = "$NETLIB_LOCK" ] && ' + loaded, self.T)   # and it checks what it loaded

    def test_it_refuses_a_library_without_its_two_cut_lines_exactly_once(self):
        early = self.L.replace("\nhard_teardown() {", "\n" + self.ARMS_AT + "\n  :\nfi\nhard_teardown() {", 1)   # such a line BEFORE the arm list: the cut would lose lm_arm
        for name, text in (("no arm list", self.L.replace(self.ARMS_AT, 'if [ "$MODE" = smoke ]; then')), ("an earlier line like the arm list's", early),
                           ("no log line", self.L.replace(self.NAMES_AT, "LOG=logs/other.log; LOCK=logs/.other.lock")),
                           ("two log lines", self.L.replace(self.NAMES_AT, self.NAMES_AT + "\n" + self.NAMES_AT))):
            d = tempfile.mkdtemp(prefix="t282nolib_", dir="/tmp"); self.addCleanup(shutil.rmtree, d, True)
            nt = os.path.join(d, "experiments", "network_tier"); os.makedirs(nt); os.makedirs(os.path.join(d, "logs"))
            shutil.copy(RUNNER, nt); write(os.path.join(nt, "run_network_preload.sh"), text)
            r = subprocess.run(["bash", os.path.join(nt, "run_network_cache_on_a_drive.sh"), "zz9"], capture_output=True, text=True, env=CLEAN_ENV, timeout=30)
            self.assertEqual(r.returncode, 1, name); self.assertIn("does not have the two lines this runner cuts it at", r.stdout, name)
            self.assertEqual(self.ok(os.path.join(nt, "run_network_preload.sh")), 1, name)
            self.assertEqual(os.listdir(os.path.join(d, "logs")), [], name)                              # refused before anything was loaded or written
        self.assertLess(self.T.index("library_ok || {"), self.T.index('. <(library)'))

    def test_it_is_an_ssd_writer_run_the_drive_hold_stops_it_and_the_gates_room_applies(self):
        self.assertNotIn("# NO SSD" + " WRITER:", self.T)
        loop = re.search(r"^for C in \$LIST; do\n(.*?)^done", self.T, re.S | re.M).group(1)
        for hold in ("[ -f logs/T282_HOLD ] && {", "[ -f logs/ARM_ALERT ] && {", "[ -f logs/DRIVE_HOLD ] && {"):
            self.assertIn(hold, loop); self.assertLess(loop.index(hold), loop.index('run_cell "$ARM"'))
            self.assertIn("break;", loop[loop.index(hold):loop.index("\n", loop.index(hold))])
        self.assertIn('[ -f logs/DRIVE_HOLD ] && { say "ABORT: logs/DRIVE_HOLD is set', self.T)   # and at its start
        for clear in ('find "${LM_DISK_DIR:?}" -mindepth 1 -delete', 'find "${TIER_DIR:?}" -mindepth 1 -delete'):
            self.assertIn(clear, self.T)                                                          # what the launch gate credits as room
        self.assertIn("TIER_DIR=$TIER_ROOT/ssd_tier; LM_DISK_DIR=$TIER_ROOT/lmcache_disk", self.T); self.assertIn("TIER_ROOT=${RLKV_T282_TIER_ROOT:-/mnt/tier}", self.T)
        self.assertIn('case "$TIER_ROOT" in /mnt/tier|/tmp/?*) ;; *)', self.T)                    # the tests' root: only under /tmp, never another drive
        r = subprocess.run(["bash", RUNNER, "zz9"], capture_output=True, text=True, env=dict(CLEAN_ENV, RLKV_T282_TIER_ROOT="/home/somewhere"), timeout=30)
        self.assertEqual(r.returncode, 2); self.assertIn("RLKV_T282_TIER_ROOT is for the tests", r.stdout)
        self.assertNotIn("export TIER_DIR", self.T)                                               # the engine has no disk tier: nothing of it in its environment
        rc, out = CG.run_gate(free_g=55, residue_g=802, runner_path=RUNNER)
        self.assertEqual(rc, 0, out); self.assertIn("802G reclaimable", out); self.assertNotIn("declares NO SSD WRITER", out)
        rc, out = CG.run_gate(free_g=438, residue_g=0, runner_path=RUNNER)                         # no exemption: 438G is under the gate's 450G
        self.assertEqual(rc, 1, out); self.assertIn("REFUSE", out)

    def test_the_residue_is_cleared_only_with_no_engine_alive_and_checked_gone(self):
        i = self.T.index("TIER_DIR=$TIER_ROOT/ssd_tier"); seg = self.T[i:self.T.index("\nrun_cell() {")]
        self.assertIn('if ! pgrep -f "${V}serve" >/dev/null 2>&1; then', seg)
        self.assertIn('LEFT=$(find "$TIER_DIR" "$LM_DISK_DIR" -mindepth 1 -print -quit 2>/dev/null)', seg); self.assertIn("did not clear", seg)
        self.assertIn('case "$STORE_DIR/" in "$TIER_DIR"/*|"$LM_DISK_DIR"/*)', seg)                 # the store is never inside what is cleared
        self.assertIn('store_ready "the session\'s start" ||', seg)
        self.assertNotRegex(code(self.T), r"rm -rf|find \"\$\{?STORE_DIR[^\n]*-delete")            # the store's files are the server's to delete (CLEAR)

    # ---- the store's checks
    def state(self, stats, where="/mnt/tier/kv_cache_store", cap="400", text=None):
        r = bash(fn(text or self.T, "store_state") + 'echo "$S" | store_state\n', env={"S": stats if isinstance(stats, str) else json.dumps(stats), "STORE_DIR": where, "CAP_GB": cap})
        return r.returncode, r.stdout.strip()

    def test_the_store_must_be_the_disk_store_as_registered_with_reads_past_the_page_cache(self):
        self.assertEqual(self.state(DISK_STATS), (0, "reads bypass the page cache by o_direct (reads are O_DIRECT in 4096-byte blocks (ext4))"))
        rc, out = self.state(dict(DISK_STATS, bypass="fadvise", bypass_note="O_DIRECT cannot be opened here: EINVAL"))
        self.assertEqual(rc, 0); self.assertIn("the fallback", out); self.assertIn("O_DIRECT cannot be opened here: EINVAL", out)   # accepted, with its note printed
        for stats, why in ((MEMORY_STATS, "the store is in memory (cap 45 GB), not on a drive"), (dict(DISK_STATS, disk_dir="/mnt/tier/other"), "its directory is /mnt/tier/other"),
                           (dict(DISK_STATS, cap_bytes=45 * 10**9), "its cap is 45 GB, not 400 GB"), (dict(DISK_STATS, bypass="off"), "do not bypass the page cache (bypass=off)")):
            rc, out = self.state(stats)
            self.assertEqual(rc, 1, stats); self.assertIn(why, out)
        self.assertEqual(self.state("not json"), (1, ""))
        self.assertEqual(fn(self.T, "store_state"), fn(read(LAUNCHER), "store_state"))             # the launcher asks the same question

    def ready(self, stats, env=None, leave_file=False, need="1"):
        d = tempfile.mkdtemp(prefix="t282ready_"); self.addCleanup(shutil.rmtree, d, True)
        store = os.path.join(d, "store"); os.makedirs(os.path.join(store, "ab"))
        write(os.path.join(store, ".rlkv_kv_server_store"), "marker\n")                             # the server's marker is not a chunk
        if leave_file:
            write(os.path.join(store, "ab", "cdef.7"), "x")
        write(os.path.join(d, "stats"), json.dumps(dict(stats, disk_dir=store) if stats.get("store") == "disk" else stats))
        pre = (f'T={d}\nLOG=$T/log; STORE_DIR={store}; CAP_GB=400; MARGIN_GB=20; NEED={need}; CLEAR_WAIT_S=900; SETUP_DISK="the user runs: X"\n'
               'say() { echo "$*"; }\nctl() { echo "ctl $1" >> "$T/ctl"; case "$1" in clear) [ "${CLEAR_FAILS:-0}" = 0 ];; stats) cat "$T/stats";; esac; }\n')
        r = bash(pre + fn(self.T, "store_state") + fn(self.T, "store_ready") + 'store_ready "lm_zxvu_s16b4"; echo "rc=$?"\n', env=env)
        return r.stdout + r.stderr, read(os.path.join(d, "ctl"))

    def test_before_an_arm_the_store_is_cleared_and_must_be_empty_in_the_index_and_on_the_drive_with_room(self):
        out, ctl = self.ready(DISK_STATS)
        self.assertIn("rc=0", out); self.assertEqual(ctl.split("\n")[:2], ["ctl clear", "ctl stats"])
        self.assertRegex(out, r"store ready for lm_zxvu_s16b4: disk \S+, cap 400G, reads bypass the page cache by o_direct.*; empty in the index and on the drive; \d+G free")
        for stats, kw, why in ((DISK_STATS, {"env": {"CLEAR_FAILS": "1"}}, "did not clear its store (waited up to 900 s)"),
                               (dict(DISK_STATS, keys=3, bytes=50000000, files=3, disk_bytes=50003968), {}, "the store is not empty after CLEAR"),
                               (dict(DISK_STATS, writing_bytes=4096), {}, "the store is not empty after CLEAR"),
                               (DISK_STATS, {"leave_file": True}, "CLEAR left a file on the drive"),
                               (DISK_STATS, {"need": "99999999"}, "need >= 99999999G"),
                               (MEMORY_STATS, {}, "is not the registered one: the store is in memory")):
            out, _ = self.ready(stats, **kw)
            self.assertIn("rc=1", out, why); self.assertIn(why, out); self.assertNotIn("store ready", out)
        self.assertIn("NEED=$((CAP_GB + MARGIN_GB))", self.T); self.assertIn("MARGIN_GB=20", self.T)
        self.assertIn('clear --host $KV_HOST --port $KV_CTL --timeout "$CLEAR_WAIT_S"', self.T)       # lm_arm's own clear waits as long
        self.assertGreater(self.T.index("\nctl() {"), self.T.index('. <(library)'))                        # defined after the library's, so it is the one in force

    # ---- an arm: the store, the guard beside it, stage 3's lm_run
    def cell(self, env=None, ready=True, with_tools=True, banked=False, store=True):
        d = tempfile.mkdtemp(prefix="t282cell_"); self.addCleanup(shutil.rmtree, d, True)
        for sub in ("logs", "results/prefetch_ceiling"):
            os.makedirs(os.path.join(d, sub))
        if store:
            os.makedirs(os.path.join(d, "store"))
        if with_tools:
            os.symlink(os.path.join(REPO, "tools"), os.path.join(d, "tools")); os.symlink(os.path.join(REPO, "experiments"), os.path.join(d, "experiments"))
        if banked:
            write(os.path.join(d, "results", "prefetch_ceiling", "lm_zxvu_s16b4.json"), "{}")
        line = lambda start: next(ln for ln in self.T.splitlines() if ln.startswith(start)) + "\n"  # noqa: E731
        pre = (f'cd {d}\nLOG=logs/chain.log; STORE_DIR={d}/store; KV_HOST=127.0.0.1; KV_CTL=1; GUARD_IV=1; GD_PID=""\n'
               'say() { echo "$*"; }\n' + f'store_ready() {{ echo "STORE-READY $1"; [ {int(ready)} = 1 ]; }}\n'
               'lm_run() { echo "LM_RUN $*"; eval "${LM_RUN_DOES:-:}"; return ${LM_RC:-0}; }\n' + line("stop_guard() {") + line("alert() {"))
        r = bash(pre + fn(self.T, "run_cell") + 'run_cell lm_zxvu_s16b4 U 300 q,t,q 100; echo "rc=$?"; [ -z "$GD_PID" ] && echo GUARD-STOPPED\n', env=env, timeout=180)
        logs = {n: read(os.path.join(d, "logs", n)) for n in os.listdir(os.path.join(d, "logs")) if os.path.isfile(os.path.join(d, "logs", n))}
        return r.stdout + r.stderr, logs

    def test_an_arm_runs_with_the_guard_beside_it_and_the_guard_is_stopped_after_it(self):
        out, logs = self.cell(env={"LM_RUN_DOES": 'kill -0 "$GD_PID" && echo GUARD-ALIVE-DURING-THE-ARM'})
        self.assertIn("STORE-READY lm_zxvu_s16b4", out); self.assertIn("LM_RUN lm_zxvu_s16b4 U 300 q,t,q 100", out)
        self.assertLess(out.index("STORE-READY"), out.index("drive guard pid")); self.assertLess(out.index("drive guard pid"), out.index("LM_RUN"))
        self.assertIn("GUARD-ALIVE-DURING-THE-ARM", out); self.assertIn("rc=0", out); self.assertIn("GUARD-STOPPED", out)
        self.assertIn("kv_drive_guard_lm_zxvu_s16b4.csv", logs); self.assertGreaterEqual(len(logs["kv_drive_guard_lm_zxvu_s16b4.csv"].splitlines()), 3)
        self.assertRegex(out, r'drive guard lm_zxvu_s16b4: \{"samples": \d+')                       # its summary goes into the chain log
        self.assertNotIn("ARM_ALERT", logs); self.assertNotIn("DRIVE_HOLD", logs)
        self.assertIn("guard ended (no stop)", logs["kv_drive_guard.log"])

    def test_an_ordinary_failure_of_the_arm_is_not_a_stop_of_the_session(self):
        out, logs = self.cell(env={"LM_RC": "1"})
        self.assertIn("rc=1", out); self.assertNotIn("ARM_ALERT", logs)

    def test_a_stop_by_the_guard_ends_the_session_and_says_so(self):
        out, logs = self.cell(env={"LM_RC": "1", "LM_RUN_DOES": "echo '{\"reason\": \"the write backlog grew\"}' > logs/kv_drive_guard_lm_zxvu_s16b4.abort; touch logs/.effect_fail_lm_zxvu_s16b4"})
        self.assertIn("rc=3", out); self.assertIn("STOPPED BY THE DRIVE GUARD", out); self.assertIn("the write backlog grew", out)
        self.assertIn("VOID by substrate, not banked, not retried", out); self.assertIn("nothing is restarted", out); self.assertIn("GUARD-STOPPED", out)
        self.assertNotIn(".effect_fail_lm_zxvu_s16b4", logs)

    def test_no_arm_without_an_empty_store_or_without_a_guard(self):
        out, logs = self.cell(ready=False)
        self.assertIn("rc=3", out); self.assertNotIn("LM_RUN", out); self.assertIn("T282_STORE_NOT_READY", logs["ARM_ALERT"])
        out, logs = self.cell(store=False)                                                         # the guard exits at once: no directory to watch
        self.assertIn("rc=3", out); self.assertNotIn("LM_RUN", out); self.assertIn("T282_GUARD_DOWN", logs["ARM_ALERT"])
        self.assertIn("the drive guard did not start", out)
        out, logs = self.cell(with_tools=False)
        self.assertIn("rc=3", out); self.assertNotIn("LM_RUN", out); self.assertIn("T282_GUARD_DOWN", logs["ARM_ALERT"])

    def test_a_guard_that_dies_during_the_arm_stops_the_session(self):
        out, logs = self.cell(env={"LM_RUN_DOES": 'kill -9 "$GD_PID"; command sleep 0.5'})
        self.assertIn("rc=3", out); self.assertIn("T282_GUARD_DIED", logs["ARM_ALERT"]); self.assertIn("ran unwatched", out)

    def test_a_banked_arm_is_skipped_untouched(self):
        out, logs = self.cell(banked=True)
        self.assertIn("already banked -- skipping (resume)", out); self.assertIn("rc=0", out)
        self.assertNotIn("STORE-READY", out); self.assertNotIn("LM_RUN", out); self.assertEqual(logs, {})

    def loop(self, holds=(), cell_rc="0"):
        d = tempfile.mkdtemp(prefix="t282loop_"); self.addCleanup(shutil.rmtree, d, True)
        os.makedirs(os.path.join(d, "logs"))
        for h in holds:
            write(os.path.join(d, "logs", h), "why\n")
        i = self.T.index('ARMS=""; STOPPED=0\n'); seg = self.T[i:self.T.index("\ndone\n", i) + 6]
        pre = ('say() { echo "$*"; }\nrun_cell() { echo "CELL $1 $2 $3 $4 $5"; return $CELL_RC; }\nNREQ=2000; PH=200; SCHEDULE=q,t\n'
               'LIST="lm_zxvv_s16b4|V lm_zxvd_s16b4|D lm_zxva_s16b4|A"\n')
        return bash(pre + seg + 'echo "stopped=$STOPPED arms=$ARMS"\n', cwd=d, env={"CELL_RC": cell_rc}).stdout

    def test_the_cell_loop(self):
        out = self.loop()
        self.assertEqual(out.count("CELL "), 3); self.assertIn("CELL lm_zxvv_s16b4 V 2000 q,t 200", out); self.assertIn("stopped=0 arms= lm_zxvv_s16b4 lm_zxvd_s16b4 lm_zxva_s16b4", out)
        for hold, why in (("DRIVE_HOLD", "logs/DRIVE_HOLD is set (a drive guard stopped an arm)"), ("T282_HOLD", "logs/T282_HOLD is set"), ("ARM_ALERT", "logs/ARM_ALERT is set")):
            out = self.loop(holds=(hold,))
            self.assertNotIn("CELL ", out, hold); self.assertIn(why, out); self.assertIn("stopped=1", out)
        out = self.loop(cell_rc="3")                                                               # the store, the guard or the drive
        self.assertEqual(out.count("CELL "), 1); self.assertIn("the session stops after lm_zxvv_s16b4", out); self.assertIn("stopped=1", out)
        self.assertEqual(self.loop(cell_rc="1").count("CELL "), 3)                                   # an arm that failed for another reason: the next one runs
        tail = self.T[self.T.index("\nsay \"analysis\""):]
        self.assertIn('analyze_network_preload.py --drive-pilot "$LMP"', tail); self.assertIn('analyze_network_preload.py --drive-session "$LMP"', tail)
        self.assertIn('echo "=== T282 COMPLETE $DMODE $SUFFIX ($ARMS)', tail); self.assertTrue(self.T.rstrip().endswith('[ "$STOPPED" = 0 ]'))

    def test_it_never_reads_as_an_engine_or_a_client_to_a_detector(self):
        t = read(RUNNER) + read(LAUNCHER)
        for literal in ("vllm" + " serve", "bench_cl" + "ient"):
            self.assertNotIn(literal, t, literal)
        self.assertIn('pgrep -f "${V}serve"', t)

    @unittest.skipIf(os.path.exists("/sys/class/net/ndgpu0"), "the topology exists: the runner would go past its first refusal (and its exit switches the traffic agent off)")
    def test_without_the_topology_the_runner_stops_at_once_under_its_own_log(self):
        log = os.path.join(REPO, "logs", "t282_network_cache_on_a_drive_zz8test_chain.log")
        try:
            r = subprocess.run(["bash", RUNNER, "zz8test"], capture_output=True, text=True, env=CLEAN_ENV, timeout=60)
            self.assertEqual(r.returncode, 1)
            self.assertIn("ndgpu0 does not exist -- run: sudo bash experiments/network_tier/setup_twin_topology.sh", read(log))
            self.assertFalse(os.path.exists(os.path.join(REPO, "logs", ".t282_network_cache_on_a_drive_zz8test.lock")))
            self.assertFalse(os.path.exists(os.path.join(REPO, "logs", "t281_network_preload_zz8test_chain.log")))
        finally:
            if os.path.exists(log):
                os.remove(log)


# ====================================================================================================== the runner, whole
STUB_LIBRARY = r'''SUFFIX=${1:?suffix}; ORDER=${2:-forward}; MODE=${RLKV_T281_MODE:-full}
cd "$(dirname "$0")/../.." || exit 1
LMP=lm_$SUFFIX
LOG=logs/t281_network_preload_${SUFFIX}_chain.log; LOCK=logs/.t281_network_preload_${SUFFIX}.lock
mkdir "$LOCK" 2>/dev/null || { echo "another session holds $LOCK"; exit 1; }
say() { echo "$(date +%H:%M:%S) $*" >> "$LOG"; }
traffic_off() { :; }
CT_PID=""; stop_samplers() { :; }
trap 'stop_samplers; traffic_off; rmdir "$LOCK" 2>/dev/null' EXIT
: > "$LOG"
V='vllm '
KV_HOST=127.0.0.1; KV_PORT=$STUB_KV_PORT; KV_CTL=$STUB_KV_CTL
FLOWS=8; ONOFF="20 20"; WL=hiloc4800T3L; QUIET_MBPS=540
ctl() { python3 experiments/network_tier/kv_server_ctl.py "$1" --host $KV_HOST --port $KV_CTL; }
arm_env() { :; }
lm_run() { say "STUB lm_run $*"       # an arm without an engine: stores and loads through the cache server, then banks -- unless it was stopped
  ctl clear >> "$LOG" 2>&1 || return 1
  echo "{\"when\": \"before\", \"stats\": $(ctl stats)}" > "logs/kv_server_$1.jsonl"
  for i in 0 1 2 3; do echo "(EngineCore pid=1) LMCache INFO: Reqid: cmpl-rlkv00000$i-0-abcd, Total tokens 6764, Inference Engine computed tokens: 0, LMCache hit tokens: $((i % 2 * 3328)), need to load: 0"; done > "logs/serve_lmcache_$1.log"
  .venv_lmcache/bin/python3 -c "import os, sys, time; sys.path.insert(0, 'experiments/network_tier'); import kv_server_throughput as T
b = [os.urandom(4 << 20) for _ in range(6)]; T.run('$KV_HOST', $KV_PORT, 2, b, 'put'); time.sleep(1.0); T.run('$KV_HOST', $KV_PORT, 2, b, 'get')" >> "$LOG" 2>&1 || return 1
  for i in $(seq 1 14); do [ -f "logs/.effect_fail_$1" ] && { say "STUB: the client was ended"; return 1; }; sleep 1; done
  echo "{\"when\": \"after\", \"stats\": $(ctl stats)}" >> "logs/kv_server_$1.jsonl"
  echo '{"summary": {}, "results": []}' > "results/prefetch_ceiling/$1.json"; return 0; }

if [ "$MODE" = pilot ]; then
  NREQ=600; echo STAGE-3-ARMS-WOULD-RUN >> "$LOG"
fi
echo STAGE-3-ARMS-WOULD-RUN >> "$LOG"
'''


@unittest.skipUnless(os.path.exists(os.path.join(REPO, ".venv_lmcache", "bin", "python3")), "LMCache's Python (.venv_lmcache) is not in this tree: no cache server to run against")
class TheWholeRunnerAgainstARealDiskStoreServer(unittest.TestCase):
    """The runner file itself, run whole in a temporary tree: stage 3's runner replaced by a stub library with the same two cut
    lines (no topology, no engine, nothing in /dev/shm), a REAL kv_server.py with its disk store on 127.0.0.1, the real guard, the
    real reader. The tier's root is a directory under /tmp (RLKV_T282_TIER_ROOT): nothing touches /mnt/tier."""

    @classmethod
    def setUpClass(cls):
        import socket
        import time
        cls.tree = tempfile.mkdtemp(prefix="t282whole_", dir="/tmp"); nt = os.path.join(cls.tree, "experiments", "network_tier")
        for sub in ("experiments/network_tier", "logs", "results/prefetch_ceiling", "tier/kv_cache_store", "bin"):
            os.makedirs(os.path.join(cls.tree, sub))
        for link in ("tools", ".venv", ".venv_lmcache"):
            os.symlink(os.path.join(REPO, link), os.path.join(cls.tree, link))
        for f in ("run_network_cache_on_a_drive.sh", "kv_server.py", "kv_server_ctl.py", "kv_disk_store.py", "kv_server_throughput.py"):
            shutil.copy(os.path.join(NT, f), os.path.join(nt, f))
        write(os.path.join(nt, "run_network_preload.sh"), STUB_LIBRARY)                          # the two cut lines are stage 3's, word for word
        write(os.path.join(cls.tree, "bin", "pgrep"), "#!/bin/sh\nexit 1\n", 0o755)             # no engine is alive in this tree's world
        write(os.path.join(cls.tree, "bin", "mountpoint"), "#!/bin/sh\nexit 0\n", 0o755)        # the stand-in for /mnt/tier is a plain directory
        socks = [socket.socket() for _ in range(2)]
        for s in socks:
            s.bind(("127.0.0.1", 0))
        cls.port, cls.ctl = (s.getsockname()[1] for s in socks)
        for s in socks:
            s.close()
        cls.store = os.path.join(cls.tree, "tier", "kv_cache_store")
        cls.out = open(os.path.join(cls.tree, "logs", "server.out"), "w")
        cls.srv = subprocess.Popen([os.path.join(REPO, ".venv_lmcache", "bin", "python3"), os.path.join(nt, "kv_server.py"), "--host", "127.0.0.1", "--port", str(cls.port),
                                    "--ctl-port", str(cls.ctl), "--disk-dir", cls.store, "--disk-cap-gb", "1"], stdout=cls.out, stderr=subprocess.STDOUT,
                                   env=dict(CLEAN_ENV, CUDA_VISIBLE_DEVICES=""))                # the server and the stub's client never look at a GPU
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

    def session(self, suffix, mode, env=None, residue=True):
        tier = os.path.join(self.tree, "tier")
        if residue:
            for d, f in (("lmcache_disk", "old_chunk.pt"), ("ssd_tier/cotenant", "f")):
                os.makedirs(os.path.join(tier, d), exist_ok=True); write(os.path.join(tier, d, f), "residue\n")
        e = dict(CLEAN_ENV, PATH=os.path.join(self.tree, "bin") + os.pathsep + CLEAN_ENV["PATH"], RLKV_T282_MODE=mode, RLKV_T282_CAP_GB="1",
                 RLKV_T282_TIER_ROOT=tier, STUB_KV_PORT=str(self.port), STUB_KV_CTL=str(self.ctl), CUDA_VISIBLE_DEVICES="")
        e.update(env or {})
        r = subprocess.run(["bash", os.path.join(self.tree, "experiments", "network_tier", "run_network_cache_on_a_drive.sh"), suffix], capture_output=True, text=True,
                           env=e, timeout=600)
        lg = os.path.join(self.tree, "logs", f"t282_network_cache_on_a_drive_{suffix}_chain.log")
        return r.returncode, (read(lg) if os.path.exists(lg) else "") + r.stdout + r.stderr

    def lg(self, name):
        return os.path.join(self.tree, "logs", name)

    def test_1_the_pilot_runs_its_one_arm_with_the_store_checked_the_residue_cleared_and_the_guard_beside_it(self):
        rc, log = self.session("zz8", "pilot")
        self.assertEqual(rc, 0, log[-3000:])
        steps = ["NOTE: the tier's root is", f"the cache server's store: disk {self.store}, cap 1G, reads bypass the page cache by", "cleared the SSD runs' residue on the store's drive",
                 "store ready for the session's start", "T282 the network tier with the remote cache on a drive, mode pilot, session zz8 (forward): lm_zz8vu_s16b4 | 300 requests, schedule q,t,q of 100",
                 "cell lm_zz8vu_s16b4: kind U", "store ready for lm_zz8vu_s16b4", "drive guard pid", "STUB lm_run lm_zz8vu_s16b4 U 300 q,t,q 100", 'drive guard lm_zz8vu_s16b4: {"samples"',
                 "analysis", "T282 PILOT lm_zz8", "=== T282 COMPLETE pilot zz8 ( lm_zz8vu_s16b4) ==="]
        pos = [log.index(s) for s in steps]
        self.assertEqual(pos, sorted(pos), list(zip(steps, pos)))
        self.assertNotIn("STAGE-3-ARMS-WOULD-RUN", log); self.assertNotIn("STOPPED", log); self.assertNotIn("ABORT", log)
        self.assertFalse(os.path.exists(self.lg("t281_network_preload_zz8_chain.log")))            # the library wrote under this task's log
        self.assertFalse(os.path.exists(self.lg(".t281_network_preload_zz8.lock")))
        self.assertFalse(os.path.exists(self.lg(".t282_network_cache_on_a_drive_zz8.lock")))       # and its lock is released at the end
        tier = os.path.join(self.tree, "tier")
        self.assertEqual(os.listdir(os.path.join(tier, "lmcache_disk")), []); self.assertEqual(os.listdir(os.path.join(tier, "ssd_tier")), [])
        import csv
        with open(self.lg("kv_drive_guard_lm_zz8vu_s16b4.csv"), newline="") as fh:
            rows = list(csv.DictReader(fh))
        self.assertGreaterEqual(len(rows), 4); self.assertTrue(all(r["ok"] == "1" and r["verdict"] == "ok" for r in rows), rows[:3])
        self.assertTrue(any(r["put_mb_s"] not in ("", "0.0") for r in rows)); self.assertTrue(any(float(r["slowest_read_ms"] or 0) > 0 for r in rows))
        self.assertTrue(any(r["dev_write_mb_s"] != "" for r in rows), "the device under the store's directory was not resolved")
        self.assertFalse(os.path.exists(self.lg("DRIVE_HOLD"))); self.assertFalse(os.path.exists(self.lg("ARM_ALERT")))
        # the real reader on what the real server and the real guard wrote: 12 stores and 12 loads of 4 MiB, every load a read of the drive
        self.assertRegex(log, r"u the cache server \(disk, reads past the page cache by \w+\): 12 GETs, 12 served, 0\.1 GB out; 0\.1 GB stored, 0 evicted; "
                              r"the drive read 0\.1 GB and wrote 0\.1 GB \(read errors 0, write errors 0\); held at the end 0\.1 GB in 12 chunks")
        self.assertRegex(log, r"u the drive guard: \d+ of \d+ samples answered; the slowest read of a chunk per sample: median \d+\.\d ms")
        self.assertIn("u requests with a hit: 2 of 4 (50 %; LMCache's line per request); no decision lines", log)
        self.assertTrue(os.path.exists(os.path.join(self.tree, "results", "prefetch_ceiling", "lm_zz8vu_s16b4.json")))

    def test_2_a_stop_by_the_guard_ends_the_arm_and_the_session_and_the_next_start_is_refused(self):
        self.addCleanup(lambda: [os.remove(self.lg(f)) for f in ("DRIVE_HOLD", "ARM_ALERT") if os.path.exists(self.lg(f))])
        rc, log = self.session("zz9", "full", env={"RLKV_KV_GUARD_SLOW_READ_MS": "0.0001", "RLKV_KV_GUARD_SLOW_K": "1", "RLKV_KV_GUARD_SLOW_N": "1"})
        self.assertEqual(rc, 1, log[-3000:])
        for needle in ("session zz9 (forward): lm_zz9vv_s16b4 lm_zz9vd_s16b4 lm_zz9vu_s16b4 lm_zz9vc_s16b4 lm_zz9va_s16b4 | 2000 requests, schedule q,t,q,o,q,t,q,o,q,o of 200",
                       "cell lm_zz9vv_s16b4: kind V", "STUB: the client was ended", "lm_zz9vv_s16b4 STOPPED BY THE DRIVE GUARD", "the slowest read of a chunk was above 0 ms in 1 of the last 1 samples",
                       "the session stops after lm_zz9vv_s16b4", "=== T282 COMPLETE full zz9 ( lm_zz9vv_s16b4) STOPPED EARLY ==="):
            self.assertIn(needle, log, needle)
        self.assertNotIn("cell lm_zz9vd_s16b4", log)                                              # nothing is started after a stop
        for f in ("DRIVE_HOLD", "ARM_ALERT"):
            self.assertIn("KV_DRIVE_ABORT lm_zz9vv_s16b4", read(self.lg(f)), f)
        self.assertTrue(os.path.exists(self.lg(".substrate_void_lm_zz9vv_s16b4"))); self.assertFalse(os.path.exists(self.lg(".effect_fail_lm_zz9vv_s16b4")))
        self.assertFalse(os.path.exists(os.path.join(self.tree, "results", "prefetch_ceiling", "lm_zz9vv_s16b4.json")))
        rc, log = self.session("zza", "full")                                                      # the hold is still there: the user has not looked yet
        self.assertEqual(rc, 1); self.assertIn("ABORT: logs/DRIVE_HOLD is set -- this runner writes to the tier drive", log); self.assertNotIn("cleared the SSD runs' residue", log)
        self.assertTrue(os.path.exists(os.path.join(self.tree, "tier", "lmcache_disk", "old_chunk.pt")))

    def test_3_a_server_whose_store_is_not_the_registered_one_is_refused_before_anything_is_cleared(self):
        rc, log = self.session("zzb", "pilot", env={"RLKV_T282_CAP_GB": "400"})
        self.assertEqual(rc, 1); self.assertIn("ABORT: the cache server's store is not the registered one: its cap is 1 GB, not 400 GB", log)
        self.assertIn("cache-server disk", log); self.assertNotIn("cleared the SSD runs' residue", log)
        self.assertTrue(os.path.exists(os.path.join(self.tree, "tier", "lmcache_disk", "old_chunk.pt")))


# ====================================================================================================== the launcher
class TheLauncher(unittest.TestCase):
    T = read(LAUNCHER)

    def test_it_is_held_and_refuses_without_the_topology_the_twin_the_agent_or_the_disk_store(self):
        self.assertEqual(subprocess.run(["bash", "-n", LAUNCHER], capture_output=True).returncode, 0)
        for needle in ("[ -f logs/T282_GO ] || touch logs/T282_HOLD", 'ip link show ndgpu0 >/dev/null 2>&1 || stop', 'ip link show snds2-eth2 >/dev/null 2>&1 || stop',
                       "twin_poller.py --path 3-2,2-1 --out /dev/shm/rlkv_twin_launch_check.json --once",
                       "[ -s /dev/shm/rlkv_twin_traffic.status ] && [ -w /dev/shm/rlkv_twin_traffic.cmd ] || stop",
                       'ST=$(echo "$STATS" | store_state) || stop "the cache server\'s store is not the registered one',
                       "RUNNER=experiments/network_tier/run_network_cache_on_a_drive.sh", 'tools/guards/chain_gate.sh "$RUNNER"',
                       "cache-server disk $STORE_DIR $CAP_GB", "STORE_DIR=${RLKV_T282_STORE_DIR:-/mnt/tier/kv_cache_store}; CAP_GB=${RLKV_T282_CAP_GB:-400}"):
            self.assertIn(needle, self.T, needle)
        self.assertLess(self.T.index("| store_state) || stop"), self.T.index("# a quiet box"))    # the store is asked before the two-minute wait
        self.assertNotIn("T281_GO", self.T); self.assertNotIn("T281_HOLD", self.T)

    def test_a_bad_mode_or_cap_is_refused_before_anything_is_written(self):
        for env in ({"RLKV_T282_MODE": "huge"}, {"RLKV_T282_CAP_GB": "lots"}):
            r = subprocess.run(["bash", LAUNCHER], capture_output=True, text=True, env=dict(CLEAN_ENV, **env), timeout=30)
            self.assertEqual(r.returncode, 2, r.stdout)
        self.assertLess(self.T.index('*) echo "RLKV_T282_MODE must be pilot or full"; exit 2'), self.T.index("touch logs/T282_HOLD"))
        self.assertLess(self.T.index("RLKV_T282_CAP_GB must be"), self.T.index("touch logs/T282_HOLD"))
        self.assertLess(self.T.index("RLKV_T282_CAP_GB must be"), self.T.index('\nsay "armed'))

    def test_the_sessions_the_taken_names_and_the_binding_registration(self):
        self.assertIn('pilot) DEF="typ1 forward";; full) DEF="ty1 forward";;', self.T)
        self.assertIn("SESSIONS_STR=${RLKV_T282_SESSIONS:-$DEF}", self.T)
        self.assertIn("for K in v d u c a; do", self.T); self.assertIn('[ ! -f logs/T282_RESUME ] && stop', self.T)
        i = self.T.index('if [ "$MODE" = full ]; then'); seg = self.T[i:self.T.index("\nfi\n", i)]
        self.assertIn('head -5 "$NOTE" 2>/dev/null | grep -q "Status: BINDING" || stop', seg)
        self.assertIn("NOTE=docs/notes/network_cache_on_a_drive_2026-12-09.md", self.T)
        self.assertIn('RLKV_T282_MODE=$MODE RLKV_T282_STORE_DIR=$STORE_DIR RLKV_T282_CAP_GB=$CAP_GB RLKV_T282_CLEAR_WAIT_S=$CLEAR_WAIT_S bash "$RUNNER" "$SFX" "$S_ORDER"', self.T)

    def test_the_session_names_are_this_tasks_own(self):
        """lm_ty1 / lm_typ1 carry no arm of another task: tools/run/arm_banked.sh and the resume check key on the name alone."""
        res = os.path.join(REPO, "results", "prefetch_ceiling")
        stage3 = [n for n in os.listdir(res) if re.match(r"lm_tx(p?\d)v", n)]
        self.assertTrue(stage3, "stage 3's sessions are lm_tx1, lm_tx2, lm_txp1")
        for n in os.listdir(res):
            m = re.match(r"lm_(ty1|typ1)v([a-z])_s16b4\.json(\.partial\.json)?$", n)   # 12-09: the client's own partial file beside a run's result (the test must survive the task's pilot)
            if n.startswith(("lm_ty1v", "lm_typ1v")):
                self.assertTrue(m and m.group(2) in "vduca", f"{n}: not an arm this task runs")

    def test_the_drive_hold_stops_it_and_its_quiet_check_cannot_match_itself(self):
        self.assertRegex(self.T, r"\[ -f logs/DRIVE_HOLD \] && stop"); self.assertIn("[ -f logs/DRIVE_HOLD ] && { say \"DRIVE_HOLD appeared before", self.T)
        self.assertIn('[ -f logs/ARM_ALERT ] && stop', self.T)
        self.assertIn("grep -v 'launch_network_cache_on_a_drive'", self.T)
        self.assertNotIn("RLKV_GATE_SKIP", self.T)                                                # the gate's drive and room checks are not skipped

    def test_the_store_is_emptied_and_checked_before_the_gate_reads_the_drives_room(self):
        i_clear = self.T.index('ctl clear --timeout "$CLEAR_WAIT_S"'); i_gate = self.T.index('tools/guards/chain_gate.sh "$RUNNER"')
        self.assertLess(i_clear, i_gate)
        self.assertIn("d.get(k) == 0 for k in ('keys', 'bytes', 'files', 'disk_bytes')", self.T[i_clear:i_gate])
        self.assertGreater(i_clear, self.T.index("the session name is taken"))                     # nothing is cleared for a refused launch

    def test_it_asks_the_tree_for_what_this_task_built(self):
        for needle in ('ARMS_AT=$(sed -n "s/^ARMS_AT=\'\\(.*\\)\'$/\\1/p" "$RUNNER")', "END { exit !(n == 1 && at && list) }' \"$LIB\" 2>/dev/null \\\n  || stop",
                       "[ -f tools/guards/kv_drive_guard.py ] || stop",
                       'grep -q -- "--drive-session" tools/analysis/analyze_network_preload.py', "experiments/network_tier/kv_disk_store.py",
                       '[ -f "$NOTE" ] || stop', '[ "$(git rev-parse --abbrev-ref HEAD)" = "main" ] || stop',
                       'grep -q "PREFETCH NET SELF GATE ACTIVE" lmcache_hook/rlkv_prefetch.py'):
            self.assertIn(needle, self.T, needle)
        # the launcher's own question, asked here: it reads the two cut lines out of the runner, then runs the runner's check on stage 3's file
        i = self.T.index("ARMS_AT=$(sed -n"); seg = self.T[i:self.T.index("|| stop", self.T.index("END { exit", i))]
        r = bash(f"stop() {{ echo \"STOP $1\"; }}\nRUNNER='{RUNNER}'; LIB='{LIB}'\n" + seg + '|| echo REFUSED\necho "arms=$ARMS_AT"; echo "names=$NAMES_AT"\n')
        self.assertEqual(r.stdout, f"arms={TheRunner.ARMS_AT}\nnames={TheRunner.NAMES_AT}\n", r.stderr)
        r = bash(f"stop() {{ echo \"STOP $1\"; }}\nRUNNER='{RUNNER}'; LIB='{LAUNCHER}'\n" + seg + '|| echo REFUSED\n')    # a file without the two lines
        self.assertEqual(r.stdout, "REFUSED\n")
        self.assertEqual(subprocess.run(["grep", "-q", r'"store": "disk"\|store="disk"', os.path.join(NT, "kv_disk_store.py")]).returncode, 0)


# ====================================================================================================== the reader
class TheReader(unittest.TestCase):
    """Stage 3's synthetic session (schedule q,t,o,q of 150) read as the drive session: arms v d u c a, LMCache's own line per
    request added to every engine log (every second request hits), the server's STATS of a disk store, the guard's CSV."""
    P = "lm_zx"

    def setUp(self):
        self.fx = NP.TheReader(); self.fx.setUp(); self.addCleanup(self.fx.tearDown)
        self.root = self.fx.root

    def build(self, prefix=None, arms="vduca", a_ttft=None, d=None, stop=None):
        prefix = prefix or self.P
        self.fx.session(prefix, arms=arms, d=d)
        for k in arms:
            arm = R.arm_name(prefix, k); L = os.path.join(self.root, "logs")
            lines = [f"(EngineCore pid=10) LMCache INFO: Reqid: cmpl-rlkv{i:06d}-0-abcd, Total tokens 6764, Inference Engine computed tokens: 0, "
                     f"LMCache hit tokens: {3328 if i % 2 == 0 else 0}, need to load: 0" for i in range(600)]
            if k == "a":                                                                # always load: no rule, no decision line
                write(os.path.join(L, f"serve_lmcache_{arm}.log"), "\n".join(lines) + "\n")
            else:
                with open(os.path.join(L, f"serve_lmcache_{arm}.log"), "a") as fh:
                    fh.write("\n".join(lines) + "\n")
            before = dict(DISK_STATS, gets=100, get_hits=90, get_misses=10, bytes_out=10**9, bytes_in=10**10, evictions=5, read_bytes=10**9,
                          write_bytes=10**10, read_errors=0, write_errors=0)
            after = dict(before, gets=4100, get_hits=4000, get_misses=100, bytes_out=61 * 10**9, bytes_in=910 * 10**9, evictions=30005,
                         read_bytes=61 * 10**9, write_bytes=910 * 10**9, keys=23000, disk_bytes=399 * 10**9)
            write(os.path.join(L, f"kv_server_{arm}.jsonl"), json.dumps({"when": "before", "stats": before}) + "\n" + json.dumps({"when": "after", "stats": after}) + "\n")
            rows = [",".join(G.COLUMNS)]
            for j in range(100):
                row = {c: "" for c in G.COLUMNS}
                row.update(t=5 * j, ok=1, slowest_read_ms=(900.0 if j == 40 else 14.0 + j % 4), slowest_write_ms=30.0, drop_pending_bytes=(j % 10) * 10**8,
                           put_no_room=0, read_errors=0, write_errors=0, drop_errors=0, dev_read_mb_s=800 + j, dev_write_mb_s=1500, verdict="ok")
                rows.append(",".join(str(row[c]) for c in G.COLUMNS))
            write(os.path.join(L, f"kv_drive_guard_{arm}.csv"), "\n".join(rows) + "\n")
            if stop and k == stop:
                write(os.path.join(L, f"kv_drive_guard_{arm}.abort"), json.dumps({"arm": arm, "reason": "the write backlog grew in 6 samples in a row"}) + "\n")
        return prefix

    def test_the_hit_share_by_lmcaches_own_line_and_by_the_rules_decision_lines(self):
        p = self.build()
        h = R.hit_share(R.arm_name(p, "u"), self.root)
        self.assertEqual((h["requests"], h["with_hit"], h["share"]), (600, 300, 0.5))
        self.assertEqual((h["decisions_with_hit"], h["share_decisions"]), (150, 0.25))            # the fixture's rule sees a hit on every fourth request
        a = R.hit_share(R.arm_name(p, "a"), self.root)
        self.assertEqual((a["with_hit"], a["share"], a["share_decisions"]), (300, 0.5, None))      # always load prints no decision line
        self.assertIsNone(R.hit_share(R.arm_name("lm_zy", "u"), self.root))

    def test_what_the_server_served_and_the_drive_read(self):
        s = R.server_io(R.arm_name(self.build(), "v"), self.root)
        self.assertEqual((s["store"], s["bypass"], s["gets"], s["get_hits"], s["get_bytes"], s["drive_read_bytes"], s["put_bytes"], s["evictions"]),
                         ("disk", "o_direct", 4000, 3910, 60 * 10**9, 60 * 10**9, 900 * 10**9, 30000))
        self.assertEqual((s["held_bytes_at_end"], s["keys_at_end"], s["read_errors"]), (399 * 10**9, 23000, 0))
        self.assertIsNone(R.server_io(R.arm_name("lm_zy", "v"), self.root))

    def test_the_readings_of_one_session(self):
        p = self.build(d={"q": 16.0, "t": 23.0, "o": 19.0})                                        # without the twin, both decisions are 3 s slower when steadily busy
        r = R.drive_session(p, root=self.root, n=200)
        self.assertEqual(sorted(r), sorted(R.KEYS))
        t = r["t"]
        self.assertEqual(sorted(t["means"]), sorted("vduca")); self.assertEqual(sorted(t["readings"]), ["c_u", "d_c", "d_v", "v_u"]); self.assertEqual(sorted(t["against_a"]), ["c", "d", "u", "v"])
        self.assertAlmostEqual(t["means"]["a"][0], 42.0, delta=0.5); self.assertEqual(t["means"]["a"][2], 150); self.assertGreater(t["means"]["a"][1], 0.0)
        self.assertAlmostEqual(t["readings"]["d_v"]["d"][0], 3.0, delta=0.4); self.assertEqual(t["readings"]["d_v"]["verdict"], "HURTS")
        self.assertEqual(t["readings"]["v_u"]["verdict"], "LEVEL")
        self.assertAlmostEqual(t["readings"]["c_u"]["d"][0], 2.0, delta=0.4); self.assertEqual(t["readings"]["c_u"]["verdict"], "HURTS")
        self.assertEqual(t["against_a"]["v"]["verdict"], "HELPS"); self.assertAlmostEqual(t["against_a"]["v"]["d"][0], -22.0, delta=0.6)
        self.assertEqual(r["q"]["readings"]["d_v"]["verdict"], "LEVEL")
        self.assertIsNone(t["recompute"])                                                          # no stage 3 session named: nothing reused

    def test_always_recompute_is_reused_from_the_named_stage_three_sessions_and_never_tested(self):
        p = self.build(); self.fx.session("lm_zy", arms="n")
        r = R.drive_session(p, reuse=("lm_zy",), root=self.root, n=100)
        self.assertAlmostEqual(r["t"]["recompute"][0], 19.5, delta=0.3); self.assertEqual(r["t"]["recompute"][1], 150)
        self.assertNotIn("n", r["t"]["means"]); self.assertNotIn("n", r["t"]["against_a"])
        out = []
        res = R.drive_report(p, ("lm_zy",), self.root, out.append, n=100)
        text = "\n".join(out)
        self.assertIn("always recompute is NOT run here -- reused from stage 3 (lm_zy, the 45 GB memory store: it never loads)", text)
        self.assertRegex(text, r"steady busy: v \d+\.\d\d \+- \d\.\d\d  d .*  \| n \(reused from stage 3\) 19\.\d\d")
        self.assertEqual(res["reused_recompute_from"], ["lm_zy"]); self.assertTrue(res["one_session"])

    def test_the_report_is_labelled_one_session_and_prints_every_reading_and_every_arms_lines(self):
        p = self.build(stop="c")
        out = []
        res = R.drive_report(p, (), self.root, out.append, n=100)
        text = "\n".join(out)
        self.assertIn("ONE SESSION: every SE below is WITHIN THE RUN", out[0]); self.assertIn("none is a registered verdict", out[0])
        self.assertIn("always recompute is not run here (it never loads) and no stage 3 session was named", text)
        for needle in ("d - v ", "c - u ", "v - u ", "d - c ", "against always load: v - a ", "| d - a ", "| u - a ", "| c - a ",
                       "v decision 1 + decision 2, both using the twin", "d decision 1 + decision 2, own measurements", "u decision 1 using the twin + always preload",
                       "c decision 1 + always preload", "a always load",
                       "u requests with a hit: 300 of 600 (50 %; LMCache's line per request); by the rule's decision lines 150 of 600 (25 %)",
                       "a requests with a hit: 300 of 600 (50 %; LMCache's line per request); no decision lines (no rule in this arm)",
                       "at 45 GB in memory: about 27 % (decision lines); the local tier of the published table: about 86 %",
                       "v the cache server (disk, reads past the page cache by o_direct): 4000 GETs, 3910 served, 60.0 GB out; 900.0 GB stored, 30000 evicted; "
                       "the drive read 60.0 GB and wrote 900.0 GB (read errors 0, write errors 0); held at the end 399.0 GB in 23000 chunks",
                       "v the drive guard: 100 of 100 samples answered; the slowest read of a chunk per sample: median 16.0 ms, worst 900.0 ms; the slowest write 30.0 ms; "
                       "the largest write backlog 0.90 GB; the device up to 899 MB/s read, 1500 MB/s written; errors 0, no room 0; no stop",
                       "c the drive guard: 100 of 100 samples answered", "STOPPED THE ARM: the write backlog grew in 6 samples in a row",
                       "the preload, per arm:", "v whole run  : hits 150"):
            self.assertIn(needle, text, needle)
        self.assertEqual(sorted(res["arms"]), sorted("vduca")); self.assertEqual(sorted(res["preload"]), sorted("vduc"))
        self.assertEqual(res["arms"]["c"]["guard"]["stopped"], "the write backlog grew in 6 samples in a row")
        json.dumps(res, default=str)

    def test_a_missing_arm_reads_running(self):
        p = self.build(arms="vu")
        out = []
        R.drive_report(p, (), self.root, out.append, n=100)
        text = "\n".join(out)
        self.assertIn("d - v -- -> RUNNING", text); self.assertIn("v - u ", text); self.assertIn("    d: RUNNING (no log yet)", text); self.assertIn("    a: RUNNING (no log yet)", text)
        self.assertNotIn("v - u -- -> RUNNING", text)

    def test_the_pilot_reads_arm_u_alone(self):
        p = self.build(prefix="lm_zy", arms="u")
        out = []
        res = R.drive_pilot(p, self.root, out.append)
        text = "\n".join(out)
        self.assertIn("T282 PILOT lm_zy -- the remote cache on a drive, arm u only", out[0]); self.assertIn("NOT a result", out[0])
        self.assertRegex(text, r"u: 600 requests; mean TTFT quiet 16\.0\d s, steady busy 20\.0\d s")
        self.assertIn("u requests with a hit: 300 of 600", text); self.assertIn("u the cache server (disk", text); self.assertIn("u the drive guard:", text)
        self.assertIn("this share says only that hits are served from the drive", text)
        self.assertEqual(res["u"]["requests"], 600)
        out = []
        self.assertEqual(R.drive_pilot("lm_zw", self.root, out.append), {}); self.assertIn("RUNNING", out[1])

    def test_the_command_line_and_stage_threes_modes_are_as_they_were(self):
        d = tempfile.mkdtemp(prefix="t282rd_"); self.addCleanup(shutil.rmtree, d, True)
        js = os.path.join(d, "out.json")
        env = dict(CLEAN_ENV)
        r = subprocess.run([sys.executable, READER, "--drive-session", "lm_zx", "--reuse-recompute", "lm_zy", "--json", js], capture_output=True, text=True, env=env, cwd=REPO, timeout=300)
        self.assertEqual(r.returncode, 0, r.stderr[-500:]); self.assertIn("ONE SESSION", r.stdout); self.assertIn("reused from stage 3 (lm_zy,", r.stdout)
        self.assertEqual(json.load(open(js))["session"], "lm_zx")
        r = subprocess.run([sys.executable, READER, "--drive-pilot", "lm_zx"], capture_output=True, text=True, env=env, cwd=REPO, timeout=120)
        self.assertEqual(r.returncode, 0); self.assertIn("T282 PILOT lm_zx", r.stdout)
        r = subprocess.run([sys.executable, READER], capture_output=True, text=True, env=env, cwd=REPO, timeout=120)
        self.assertEqual(r.returncode, 2); self.assertIn("--drive-session PREFIX [--reuse-recompute P [P ...]]", r.stdout); self.assertIn("--session P [P ...]", r.stdout)
        self.assertEqual(R.ARMS, ("t", "u", "v", "b", "c", "d", "k", "n", "a")); self.assertEqual(R.DRIVE_ARMS, ("v", "d", "u", "c", "a"))


# ====================================================================================================== the documents
class TheDocuments(unittest.TestCase):
    def test_the_registration_is_a_draft_or_binding_with_its_readings_its_stop_rule_and_its_disclosures(self):
        t = read(NOTE)
        head = t.split("\n", 4)[2] + t.split("\n", 4)[0]   # DRAFT before the pilot, BINDING after it: the test must survive the task's own run
        self.assertTrue("DRAFT" in head or "BINDING" in head, head[:120])
        for needle in ("T282", "## 1. The question", "do the decisions", "matter more than they did at 45 GB", "400 GB", "27 %", "86 %", "## 2. Setup", "--disk-dir", "--disk-cap-gb 400",
                       "O_DIRECT", "cache-server disk /mnt/tier/kv_cache_store 400", "cache-server memory 45", "## 3. Arms", "| v |", "| d |", "| u |", "| c |", "| a |",
                       "ONE session", "lm_ty1", "Always recompute is NOT run", "lm_tx1, lm_tx2", "q t q o q t q o q o", "## 5. The pilot", "lm_typ1", "arm u only", "300 requests",
                       "q t q of 100", "--drive-pilot lm_typ1", "## 6. Readings", "DESCRIBED", "--drive-session lm_ty1 --reuse-recompute lm_tx1 lm_tx2", "**d - v**", "**c - u**",
                       "**v - u**", "**d - c**", "against a", "the hit share", "HELPS", "LEVEL", "HURTS", "none of them is a registered verdict", "within-run SE",
                       "## 7. The stop rule for the drive", "logs/DRIVE_HOLD", "logs/ARM_ALERT", "500 ms in 3 of 5", "one slow sample is not a stop", "4 GB", "6 samples in a row",
                       "put_no_room", "nothing is restarted", "RLKV_KV_GUARD_", "## 8. Disclosures", "One session", "on the same machine as the engine",
                       "Reads bypass the page cache", "Always recompute is reused from stage 3", "first live run"):
            self.assertIn(needle, t, needle)
        self.assertNotRegex(t.lower(), r"falsif")
        for word in ("wear", "health", "smart ", "tbw", "reallocat", "aging", "old drive", "failing"):
            self.assertNotIn(word, t.lower(), word)

    def test_the_notes_numbers_are_the_codes(self):
        t = read(NOTE)
        self.assertEqual(G.DEFAULTS, {"SLOW_READ_MS": 500.0, "SLOW_K": 3, "SLOW_N": 5, "BACKLOG_BYTES": 4e9, "BACKLOG_M": 6, "SILENT_S": 900.0})
        self.assertIn("no STATS for 900 s", t); self.assertIn("waits up to 900 s", t); self.assertIn("at least 420 GB free", t)
        r = read(RUNNER)
        self.assertIn("CAP_GB=${RLKV_T282_CAP_GB:-400}; CLEAR_WAIT_S=${RLKV_T282_CLEAR_WAIT_S:-900}", r); self.assertIn("MARGIN_GB=20; GUARD_IV=5", r)

    def test_the_readmes_and_the_names_table_carry_the_new_files(self):
        names = read(os.path.join(REPO, "docs", "NAMES.md"))
        for f in ("experiments/network_tier/run_network_cache_on_a_drive.sh", "experiments/network_tier/launch_network_cache_on_a_drive.sh",
                  "experiments/network_tier/kv_disk_store.py", "experiments/network_tier/kv_server_throughput.py", "tools/guards/kv_drive_guard.py",
                  "docs/notes/network_cache_on_a_drive_2026-12-09.md", "tests/test_network_cache_on_a_drive.py", "tests/test_kv_drive_guard.py", "tests/test_kv_disk_store.py"):
            self.assertIn(f"| `{f}` | T282 |", names, f)
            self.assertTrue(os.path.exists(os.path.join(REPO, f)), f)
            self.assertNotRegex(os.path.basename(f), r"t\d{3}|step|stage|slide")                  # descriptive names only
        rd = read(os.path.join(NT, "README.md"))
        for needle in ("## The experiment on the drive (T282, stage 4)", "touch logs/T282_GO", "RLKV_T282_MODE=pilot", "RLKV_T282_MODE=full", "launch_network_cache_on_a_drive.sh",
                       "run_network_cache_on_a_drive.sh", "mkdir -p /mnt/tier/kv_cache_store",
                       "sudo bash experiments/network_tier/setup_twin_topology.sh cache-server disk /mnt/tier/kv_cache_store 400",
                       "sudo bash experiments/network_tier/setup_twin_topology.sh cache-server memory 45", "du -sh /mnt/tier/*",
                       "analyze_network_preload.py --drive-pilot lm_typ1", "analyze_network_preload.py --drive-session lm_ty1 --reuse-recompute lm_tx1 lm_tx2",
                       "tools/guards/kv_drive_guard.py", "logs/kv_drive_guard_<arm>.csv", "KV_RESTART_WAIT_S", "docs/notes/network_cache_on_a_drive_2026-12-09.md",
                       "tests/test_network_cache_on_a_drive.py", "tests/test_kv_drive_guard.py"):
            self.assertIn(needle, rd, needle)
        self.assertIn("T282", read(os.path.join(REPO, "experiments", "README.md")))
        self.assertIn("`kv_drive_guard.py`", read(os.path.join(REPO, "tools", "README.md")))
        for f in (RUNNER, LAUNCHER, GUARD):
            self.assertIn("T282", read(f).split("\n", 3)[1], f)

    def test_nothing_in_the_new_files_speaks_of_the_drive_beyond_what_is_measured(self):
        rd = read(os.path.join(NT, "README.md"))
        new_section = rd[rd.index("## The experiment on the drive (T282, stage 4)"):]
        for name, text in ((RUNNER, read(RUNNER)), (LAUNCHER, read(LAUNCHER)), (GUARD, read(GUARD)), (NOTE, read(NOTE)), ("the README's section", new_section),
                           ("the sub-command", fn(read(SETUP), "cache_server") + fn(read(SETUP), "cache_server_args"))):
            low = text.lower()
            for word in ("wear", "smart ", "tbw", "reallocat", "aging", "old drive", "failing", "worn"):
                self.assertNotIn(word, low, (name, word))


if __name__ == "__main__":
    unittest.main()
