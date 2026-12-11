"""T286 (12-11), the experiment's side of "the fetch from the remote cache waits for pinned room"
(docs/notes/network_preload_waits_for_room_2026-12-11.md): the arms, the preflight, the lists, the launcher, the effect
checks, the reader, the documents. The hook's side: tests/test_network_preload_waits_for_room.py.

Pinned here, and why:
  * THE ARMS: m is p, x is q, z is h and j is i, each plus RLKV_PREFETCH_NET_ROOM_WAIT=1 and NOTHING else; no arm that existed
    before carries the switch; x and j name no twin and no port; the arms and their preflight sit in the part of stage 3's runner
    the drive runner loads; the preflight passes on the hook as it is;
  * THE LISTS: the drive runner's list is the one it was unless RLKV_T282_ARMS names one of the four; a session that names one
    runs its cells in the order named (each beside its control), not in the pilot; the cache server is asked for the batched
    query before such a cell (they batch their arrival lookup);
  * THE LAUNCHER starts them only on this registration reading BINDING (z and j: the fit's too) and refuses a taken session name;
  * THE EFFECT GATE, keyed on the wait's banner: its counters in the stats line; a wait by the arm's end (a note before it); no
    fetch ended for room without waiting; NOT ACTIVE fails; an arm without the banner is judged as before and must show no wait;
  * THE READER: m - p, x - q (and x - m, z - h, z - p, j - i, j - q) by request index pooled over the named sessions, each
    session's own difference and whether they share the sign; the mechanism's counters and table per arm and session; a session
    without the arms prints RUNNING and every older reading prints what it printed;
  * THE DOCUMENTS carry it, and nothing here reads a session a run banks (lm_zx / lm_zy only).
The tests must stay green after the experiment has run: the registration may read DRAFT or BINDING, result files may exist."""
import io
import os
import re
import subprocess
import sys
import tempfile
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools")); sys.path.insert(0, os.path.join(REPO, "tests"))
import _paths  # noqa: E402,F401
import analyze_network_preload as R  # noqa: E402
import test_network_preload_experiment as PE  # noqa: E402
import test_network_preload_hook as H  # noqa: E402

NT = os.path.join(REPO, "experiments", "network_tier")
RUNNER, DRIVE_RUNNER, DRIVE_LAUNCHER = PE.RUNNER, os.path.join(NT, "run_network_cache_on_a_drive.sh"), os.path.join(NT, "launch_network_cache_on_a_drive.sh")
NOTE = os.path.join(REPO, "docs", "notes", "network_preload_waits_for_room_2026-12-11.md")
CLEAN_ENV = PE.CLEAN_ENV
read = PE.read
HAVE_LM = os.path.exists(os.path.join(REPO, ".venv_lmcache", "bin", "python3"))
ROOM = "RLKV_PREFETCH_NET_ROOM_WAIT=1"
EC, W0, W1 = "(EngineCore pid=1)", "(Worker_TP0 pid=2)", "(Worker_TP1 pid=3)"
ALL_KINDS = ("T", "U", "V", "B", "C", "D", "K", "N", "A", "P", "Q", "R", "Y", "F", "G", "H", "I", "M", "X", "Z", "J")


def bash(script, env=None, cwd=None, timeout=120):
    return subprocess.run(["bash", "-c", script], capture_output=True, text=True, cwd=cwd, timeout=timeout, env=dict(CLEAN_ENV, **(env or {})))


# ====================================================================================================== the arms
class TheArms(unittest.TestCase):
    def envs(self, extra=None):
        e = PE.TheRunnersArms("test_the_control_is_stage_twos_arm_t_word_for_word").envs(kinds=ALL_KINDS, extra=extra)
        self.assertEqual(len(e), len(ALL_KINDS))
        return {k: set(v) for k, v in e.items()}

    def retwin(self, env, a, b):
        """Arm a's environment with its twin file named as arm b's (the file is named after the arm)."""
        return {x.replace(f"lm_zzv{a}_s16b4", f"lm_zzv{b}_s16b4") for x in env}

    def test_each_is_its_control_plus_the_waits_switch_and_nothing_else(self):
        e = self.envs()
        for a, b in (("P", "M"), ("Q", "X"), ("H", "Z"), ("I", "J")):
            base = self.retwin(e[a], a, b)
            self.assertEqual(e[b] - base, {ROOM}, f"{b} is {a} plus the switch"); self.assertEqual(base - e[b], set(), b)
            self.assertEqual(len(e[b]), len({x.split("=", 1)[0] for x in e[b]}), f"{b}: a variable is set twice")
            self.assertIn("RLKV_PREFETCH_NET_BATCH_LOOKUP=1", e[b], "every one of these arms carries the arrival lookup in one exchange")
            self.assertFalse([x for x in e[b] if "ROOM_WAIT_S" in x or "PREFETCH_JIT" in x], "the cap is the default; no just-in-time start")
        for k in "XJ":
            self.assertFalse([x for x in e[k] if "NET_TWIN" in x or "NET_DEV" in x or "TWIN_GATE" in x], f"{k} reads no twin and no port")
        self.assertIn("RLKV_PREFETCH_NET_TWIN_GATE=fit", e["Z"]); self.assertIn("RLKV_PREFETCH_NET_SELF_GATE=fit", e["J"])
        self.assertFalse([x for x in e["M"] | e["X"] if "GATE" in x and "LMCACHE_GATE" not in x], "m and x carry no gate: they fetch whenever there is room")

    def test_no_arm_that_existed_before_carries_the_switch(self):
        for extra in (None, {"RLKV_T281_SCHED_BATCH": "1"}, {"RLKV_T281_EVERY_RANK": "1"}):
            e = self.envs(extra)
            for k in ALL_KINDS[:-4]:
                self.assertFalse([x for x in e[k] if "ROOM_WAIT" in x], k)
            for k in "MXZJ":
                self.assertIn(ROOM, e[k])

    def test_the_arms_and_their_preflight_are_in_the_part_the_drive_runner_loads(self):
        t = read(RUNNER); cut = t.index('\nif [ "$MODE" = pilot ]; then\n  NREQ=')
        for needle in ('ROOM_ENV="RLKV_PREFETCH_NET_ROOM_WAIT=1"',
                       'M) echo "$ENV_T RLKV_SCHED_NET_TWIN=$(twin_file "$2") $PF_ENV $LOOKUP_ENV $ROOM_ENV $REMOTE_ENV";;',
                       'X) echo "$ENV_B $PF_ENV $LOOKUP_ENV $ROOM_ENV $REMOTE_ENV";;',
                       'Z) echo "$ENV_T RLKV_SCHED_NET_TWIN=$(twin_file "$2") $PF_ENV RLKV_PREFETCH_NET_TWIN_GATE=fit $GATE_ENV $LOOKUP_ENV $ROOM_ENV $REMOTE_ENV";;',
                       'J) echo "$ENV_B $PF_ENV RLKV_PREFETCH_NET_SELF_GATE=fit $GATE_ENV $LOOKUP_ENV $ROOM_ENV $REMOTE_ENV";;',
                       '\nROOM_KINDS="M X Z J"\n', 'for PAIR in "P M" "Q X" "H Z" "I J"; do',
                       'say "ABORT: the treatment preflight FAILED for the arms that wait for pinned room'):
            self.assertIn(needle, t, needle); self.assertLess(t.index(needle), cut, needle)
        self.assertLess(t.index('\nROOM_KINDS="M X Z J"\n'), t.index("\nhard_teardown() {"), "stage 2's shared block stays line for line")
        self.assertLess(t.index('\nROOM_KINDS="M X Z J"\n'), t.index('\nFIT_KINDS="F G H I"\n'), "before the fit's block, which the fit's own test runs to its end")
        self.assertGreater(t.index('\nROOM_KINDS="M X Z J"\n'), t.index("\nlookup_server_ok() {"))
        self.assertNotIn("T282", t, "stage 3's runner does not name the drive runner's task")
        self.assertNotIn("set -- ", t[t.index('\nROOM_KINDS="M X Z J"\n'):t.index('\nFIT_KINDS="F G H I"\n')], "a sourced block must not reset the caller's arguments")

    def test_the_older_arms_environments_are_the_ones_they_were(self):
        """The line of arm_env up to the arms added here is byte for byte the line before them: the new cases sit behind arm y."""
        t = read(RUNNER); line = [ln for ln in t.splitlines() if ln.startswith("arm_env() {")]
        self.assertEqual(len(line), 1)
        head, tail = line[0].split(' M) echo "', 1)
        self.assertTrue(head.endswith('$GATE_ENV $LOOKUP_ENV $REMOTE_ENV";;'), "arm y's case is the last before them")
        self.assertEqual(re.findall(r" ([A-Z])\) echo ", ' M) echo "' + tail)[:4], ["M", "X", "Z", "J"], "the four first; a later task's cases sit behind them")
        self.assertEqual(re.findall(r" ([A-Z])\) echo ", " " + head[len("arm_env() { case \"$1\" in"):]),
                         ["T", "U", "V", "K", "B", "C", "D", "N", "A", "F", "G", "H", "I", "P", "Q", "R", "Y"], "the cases before them, in their order")
        self.assertTrue(line[0].endswith(" esac; }"))

    # ---- the preflight on the real hook
    def preflight(self, env=None, patch=None):
        t = read(RUNNER)
        body = t[t.index("KV_HOST=10.78.0.2"):t.index("arm_env()")]
        defs = "\n".join(ln for ln in body.splitlines() if (re.match(r"^[A-Z_]+=", ln) and "$(" not in ln) or ln.startswith("twin_file()"))
        fns = t[t.index("arm_env()"):t.index("PRE_OK=1\nfor K in T U V B C D K N A; do")]              # arm_env, banners, remote_of, has
        mine = t[t.index('\nROOM_KINDS="M X Z J"\n'):t.index('[ "$PRE_OK" = 1 ] || { say "ABORT: the treatment preflight FAILED for the arms that wait for pinned room')]
        if patch:
            fns = fns.replace(*patch); self.assertIn(patch[1], fns)
        snippet = 'say() { echo "SAY $*"; }\n' + defs + "\n" + fns + '\nPRE_OK=1\n' + mine + '\necho "PRE_OK=$PRE_OK"\n'
        r = bash(snippet, env=env, cwd=REPO, timeout=900)
        self.assertEqual(r.returncode, 0, r.stdout[-2000:] + r.stderr[-800:])
        return r.stdout

    @unittest.skipUnless(HAVE_LM, "no lmcache venv")
    def test_the_real_preflight_passes_on_the_hook_as_it_is(self):
        said = self.preflight()
        self.assertIn("PRE_OK=1", said, said[-3000:])
        for k, want in (("M", "1 1 1 1 1 1 0 0 1 0 0 0 0"), ("X", "1 0 0 1 1 1 0 0 1 1 0 0 0"), ("Z", "1 1 1 1 1 1 0 0 1 0 0 1 0"), ("J", "1 0 0 1 1 1 0 0 1 1 0 0 1")):
            line = [ln for ln in said.splitlines() if ln.startswith(f"SAY   preflight {k}: the banners of the arm it extends")]
            self.assertEqual(len(line), 1, said[-2000:])
            self.assertIn(f"want '{want}' got '{want}'; the wait for pinned room and the lookup in one exchange want '1 1' got '1 1'; banners that must be absent: 0;", line[0])
            self.assertIn("LMCache config = lm://10.78.0.2:65432 None ", line[0])
        self.assertNotIn("differ in", said); self.assertNotIn("carries", said)

    @unittest.skipUnless(HAVE_LM, "no lmcache venv")
    def test_the_preflight_fails_an_arm_that_would_not_wait_and_an_older_arm_that_would(self):
        t = read(RUNNER)
        # (1) the switch missing from arm x: its banner is not announced and x no longer differs from q
        said = self.preflight(patch=('X) echo "$ENV_B $PF_ENV $LOOKUP_ENV $ROOM_ENV $REMOTE_ENV";;', 'X) echo "$ENV_B $PF_ENV $LOOKUP_ENV $REMOTE_ENV";;'))
        self.assertIn("PRE_OK=0", said)
        self.assertIn("preflight X: the banners of the arm it extends want '1 0 0 1 1 1 0 0 1 1 0 0 0' got '1 0 0 1 1 1 0 0 1 1 0 0 0'; the wait for pinned room and the "
                      "lookup in one exchange want '1 1' got '0 1'", said)
        self.assertIn("SAY   preflight: Q and X differ in '' (want the wait's switch alone)", said)
        # (2) the switch leaking into arm p
        said = self.preflight(patch=('P) echo "$ENV_T RLKV_SCHED_NET_TWIN=$(twin_file "$2") $PF_ENV $LOOKUP_ENV $REMOTE_ENV";;',
                                     'P) echo "$ENV_T RLKV_SCHED_NET_TWIN=$(twin_file "$2") $PF_ENV $LOOKUP_ENV $ROOM_ENV $REMOTE_ENV";;'))
        self.assertIn("PRE_OK=0", said); self.assertIn("SAY   preflight: arm P carries the wait's switch", said)
        self.assertIn("SAY   preflight: P and M differ in '' (want the wait's switch alone)", said)
        self.assertIn('ROOM_ENV="RLKV_PREFETCH_NET_ROOM_WAIT=1"', t)

    # ---- the lists
    def stage4_list(self, env, pilot=False):
        t = read(DRIVE_RUNNER)
        seg = t[t.index("T282_ARMS=${RLKV_T282_ARMS:-v d u c a}"):t.index('[ "$ORDER" = reverse ]')]
        pre = ('say() { echo "SAY $*"; }\nLMP=lm_zx\nFIT_KINDS="F G H I"\nROOM_KINDS="M X Z J"\n' + ('DMODE=pilot\nLIST="${LMP}vu_s16b4|U"\n' if pilot else
               'DMODE=full\nLIST="${LMP}vv_s16b4|V ${LMP}vd_s16b4|D ${LMP}vu_s16b4|U ${LMP}vc_s16b4|C ${LMP}va_s16b4|A"\n'))
        return bash(pre + seg + 'echo "LIST=$LIST"\n', env=env).stdout

    def test_the_drive_runners_list_is_the_one_it_was_unless_one_of_them_is_named(self):
        self.assertIn("LIST=lm_zxvv_s16b4|V lm_zxvd_s16b4|D lm_zxvu_s16b4|U lm_zxvc_s16b4|C lm_zxva_s16b4|A\n", self.stage4_list({}))
        self.assertIn("LIST=lm_zxvu_s16b4|U\n", self.stage4_list({}, pilot=True))
        self.assertIn("LIST=lm_zxvu_s16b4|U lm_zxvc_s16b4|C lm_zxva_s16b4|A\n", self.stage4_list({"RLKV_T282_ARMS": "a c u"}), "the list's own order, as before")
        self.assertIn("LIST=lm_zxvp_s16b4|P lm_zxvy_s16b4|Y lm_zxvq_s16b4|Q\n", self.stage4_list({"RLKV_T282_ARMS": "p y q"}))
        self.assertIn("LIST=lm_zxvv_s16b4|V lm_zxvf_s16b4|F lm_zxvu_s16b4|U\n", self.stage4_list({"RLKV_T282_ARMS": "v f u"}))
        self.assertIn("LIST=lm_zxvp_s16b4|P lm_zxvh_s16b4|H lm_zxvq_s16b4|Q lm_zxvi_s16b4|I\n", self.stage4_list({"RLKV_T282_ARMS": "p h q i"}))
        self.assertIn("ABORT: RLKV_T282_ARMS takes the letters v d u c a, not 't'", self.stage4_list({"RLKV_T282_ARMS": "p t"}))

    def test_a_session_that_names_one_runs_its_cells_in_the_order_named(self):
        self.assertIn("LIST=lm_zxvp_s16b4|P lm_zxvm_s16b4|M lm_zxvq_s16b4|Q lm_zxvx_s16b4|X\n", self.stage4_list({"RLKV_T282_ARMS": "p m q x"}))
        self.assertIn("LIST=lm_zxvx_s16b4|X lm_zxvq_s16b4|Q lm_zxvm_s16b4|M lm_zxvp_s16b4|P\n", self.stage4_list({"RLKV_T282_ARMS": "x q m p"}))
        self.assertIn("LIST=lm_zxvm_s16b4|M lm_zxvx_s16b4|X\n", self.stage4_list({"RLKV_T282_ARMS": "m x"}), "the two alone")
        self.assertIn("LIST=lm_zxvm_s16b4|M lm_zxvu_s16b4|U\n", self.stage4_list({"RLKV_T282_ARMS": "m u"}), "beside one of the five, in the order named")
        self.assertIn("LIST=lm_zxvp_s16b4|P lm_zxvm_s16b4|M lm_zxvh_s16b4|H lm_zxvz_s16b4|Z lm_zxvq_s16b4|Q lm_zxvx_s16b4|X lm_zxvi_s16b4|I lm_zxvj_s16b4|J\n",
                      self.stage4_list({"RLKV_T282_ARMS": "p m h z q x i j"}), "with the fit's cells and the lookup's")
        self.assertIn("LIST=lm_zxvh_s16b4|H lm_zxvz_s16b4|Z\n", self.stage4_list({"RLKV_T282_ARMS": "h z"}))
        out = self.stage4_list({"RLKV_T282_ARMS": "p m"}, pilot=True)
        self.assertIn("ABORT: the arms that wait for pinned room ( m ) are not run in the pilot", out); self.assertNotIn("LIST=", out)
        out = self.stage4_list({"RLKV_T282_ARMS": "p m q x", "RLKV_T282_ARM_ORDER": "p q m x"})
        self.assertIn("LIST=lm_zxvp_s16b4|P lm_zxvq_s16b4|Q lm_zxvm_s16b4|M lm_zxvx_s16b4|X\n", out, "the order option still decides when given")
        self.assertIn("ABORT: RLKV_T282_ARMS takes the letters v d u c a, not 'w'", self.stage4_list({"RLKV_T282_ARMS": "m w"}))

    def test_reversed_the_session_runs_the_same_cells_backwards(self):
        t = read(DRIVE_RUNNER)
        seg = t[t.index("T282_ARMS=${RLKV_T282_ARMS:-v d u c a}"):t.index("say \"T282 the network tier with the remote cache on a drive, mode")]
        pre = ('say() { echo "SAY $*"; }\nLMP=lm_zx\nORDER=reverse\nFIT_KINDS="F G H I"\nROOM_KINDS="M X Z J"\nDMODE=full\n'
               'LIST="${LMP}vv_s16b4|V ${LMP}vd_s16b4|D ${LMP}vu_s16b4|U ${LMP}vc_s16b4|C ${LMP}va_s16b4|A"\n')
        out = bash(pre + seg + 'echo "LIST=$(echo $LIST)"\n', env={"RLKV_T282_ARMS": "p m q x"}).stdout
        self.assertIn("LIST=lm_zxvx_s16b4|X lm_zxvq_s16b4|Q lm_zxvm_s16b4|M lm_zxvp_s16b4|P\n", out)

    # ---- the server check
    def test_the_cache_server_is_asked_for_the_batched_query_before_such_a_cell(self):
        t = read(RUNNER)
        fn = t[t.index("\nlookup_server_ok() {") + 1:]; fn = fn[:fn.index("\n}\n") + 3]
        tmp = tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup); calls = os.path.join(tmp.name, "calls")
        pre = ('say() { echo "SAY $*"; }\nLOG=/dev/null; KV_HOST=10.78.0.2; KV_CTL=65433\nctl() { echo "CTL $1" >> %s; return ${CTL_RC:-0}; }\n' % calls)
        for kind in "MXZJ":
            r = bash(pre + fn + f"lookup_server_ok lm_zxv{kind.lower()}_s16b4 {kind}; echo rc=$?\n", env={"CTL_RC": "1"})
            self.assertIn("rc=1", r.stdout, kind)
            self.assertIn(f"SAY ABORT lm_zxv{kind.lower()}_s16b4: the KV server at 10.78.0.2:65433 does not answer the batched existence query", r.stdout)
        self.assertEqual(open(calls).read().count("CTL exists"), 4)
        for kind in "TUVBCDKNAFG":
            self.assertIn("rc=0", bash(pre + fn + f"lookup_server_ok lm_zxv{kind.lower()}_s16b4 {kind}; echo rc=$?\n", env={"CTL_RC": "1"}).stdout, kind)
        d = read(DRIVE_RUNNER); cell = d[d.index("\nrun_cell() {"):]; cell = cell[:cell.index("\n}\n")]
        line = [ln for ln in cell.splitlines() if 'case "$2" in M|X|Z|J) ctl exists' in ln]
        self.assertEqual(len(line), 1)
        self.assertLess(cell.index('case "$2" in M|X|Z|J) ctl exists'), cell.index("tools/guards/kv_drive_guard.py"), "asked before the guard and the engine")
        self.assertIn('  case "$2" in P|Q|R|Y) ctl exists', cell, "the lookup's own line is the one it was")
        pre = ('LOG=/dev/null; SETUP_DISK="the user runs: X"\nalert() { echo "ALERT $2: $1"; }\nctl() { return ${CTL_RC:-0}; }\n'
               'f() { local ARM=$1\n' + line[0] + '\necho WENT-ON; }\n')
        self.assertIn("WENT-ON", bash(pre + "f lm_zxvm_s16b4 M\n").stdout)
        self.assertIn("WENT-ON", bash(pre + "f lm_zxvu_s16b4 U\n", env={"CTL_RC": "1"}).stdout)
        r = bash(pre + "f lm_zxvx_s16b4 X; echo rc=$?\n", env={"CTL_RC": "1"})
        self.assertIn("ALERT NO_BATCHED_QUERY: the cache server does not answer the batched existence query lm_zxvx_s16b4 needs", r.stdout)
        self.assertIn("rc=3", r.stdout); self.assertNotIn("WENT-ON", r.stdout)


# ====================================================================================================== the launcher
class TheLauncher(unittest.TestCase):
    def setUp(self):
        self.t = read(DRIVE_LAUNCHER)
        i = self.t.index("ROOM_NOTE="); self.seg = self.t[i:self.t.index('IFS="|" read -r -a SESSIONS', i)]
        self.pre = 'stop() { echo "STOP $1"; exit 1; }\nFIT_NOTE=docs/notes/network_decision2_fetches_what_fits_2026-12-10.md\n'

    def tree(self, status="DRAFT", fit_status="BINDING", hook=True, reader=True):
        tmp = tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup); d = tmp.name
        for sub in ("lmcache_hook", "tools/analysis", "docs/notes"):
            os.makedirs(os.path.join(d, sub))
        with open(os.path.join(d, "lmcache_hook", "rlkv_prefetch.py"), "w") as fh:
            fh.write(("PREFETCH NET ROOM WAIT ACTIVE\n" if hook else "") + "PREFETCH NET BATCH LOOKUP\nGATE ACTIVE mode=fit\n")
        with open(os.path.join(d, "tools", "analysis", "analyze_network_preload.py"), "w") as fh:
            fh.write("--room-session\n" if reader else "\n")
        with open(os.path.join(d, "docs", "notes", "network_preload_waits_for_room_2026-12-11.md"), "w") as fh:
            fh.write("# x\n\n**Status: %s since x**\n" % status)
        with open(os.path.join(d, "docs", "notes", "network_decision2_fetches_what_fits_2026-12-10.md"), "w") as fh:
            fh.write("# x\n\n**Status: %s**\n" % fit_status)
        return d

    def run_it(self, arms, **kw):
        return bash(self.pre + self.seg + "echo PASSED\n", cwd=self.tree(**kw), env={"RLKV_T282_ARMS": arms}).stdout

    def test_the_arms_of_every_earlier_task_need_nothing_of_it(self):
        for arms in ("v d u c a", "p y q", "v f u", "p h q i"):
            self.assertEqual(self.run_it(arms, status="DRAFT", hook=False, reader=False), "PASSED\n", arms)
        self.assertEqual(bash(self.pre + self.seg + "echo PASSED\n", cwd=self.tree()).stdout, "PASSED\n", "RLKV_T282_ARMS unset: the default five")

    def test_named_they_need_this_registration_binding_the_switch_and_the_reader(self):
        self.assertEqual(self.run_it("p m q x", status="BINDING"), "PASSED\n")
        out = self.run_it("p m q x", status="DRAFT")
        self.assertIn("STOP docs/notes/network_preload_waits_for_room_2026-12-11.md does not read 'Status: BINDING' -- RLKV_T282_ARMS names an arm that waits "
                      "for pinned room (m x z j)", out); self.assertNotIn("PASSED", out)
        self.assertIn("STOP the wait for pinned room (RLKV_PREFETCH_NET_ROOM_WAIT, T286) is not on the tree", self.run_it("x", status="BINDING", hook=False))
        self.assertIn("STOP the reader has no --room-session", self.run_it("m", status="BINDING", reader=False))

    def test_z_and_j_need_the_fits_registration_too(self):
        self.assertEqual(self.run_it("p h z", status="BINDING", fit_status="BINDING"), "PASSED\n")
        out = self.run_it("q i j", status="BINDING", fit_status="DRAFT")
        self.assertIn("network_decision2_fetches_what_fits_2026-12-10.md does not read 'Status: BINDING' -- RLKV_T282_ARMS names z or j", out)
        self.assertEqual(self.run_it("p m q x", status="BINDING", fit_status="DRAFT"), "PASSED\n", "m and x do not need the fit")

    def test_it_asks_before_the_launch_gate_and_refuses_a_taken_session_name(self):
        t = self.t
        self.assertLess(t.index("ROOM_NOTE="), t.index('tools/guards/chain_gate.sh "$RUNNER"'))
        self.assertLess(t.index("FIT_NOTE="), t.index("ROOM_NOTE="), "the fit's note is named before the block that reads it for z and j")
        i = t.index("  for K in m x z j p q; do"); loop = t[i:t.index("  done\n", i) + 7]
        tmp = tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup); d = tmp.name
        os.makedirs(os.path.join(d, "results", "prefetch_ceiling")); os.makedirs(os.path.join(d, "logs"))
        open(os.path.join(d, "results", "prefetch_ceiling", "lm_zxvq_s16b4.json"), "w").write("{}")
        pre = 'stop() { echo "STOP $1"; exit 1; }\nSFX=zx\n'
        out = bash(pre + loop + "echo PASSED\n", cwd=d, env={"RLKV_T282_ARMS": "p m q x"}).stdout
        self.assertIn("STOP results/prefetch_ceiling/lm_zxvq_s16b4.json exists -- the session name is taken", out)
        self.assertEqual(bash(pre + loop + "echo PASSED\n", cwd=d, env={"RLKV_T282_ARMS": "p y q"}).stdout, "PASSED\n",
                         "a session without one of these arms is checked as it was before")
        open(os.path.join(d, "logs", "T282_RESUME"), "w").write("")
        self.assertEqual(bash(pre + loop + "echo PASSED\n", cwd=d, env={"RLKV_T282_ARMS": "p m q x"}).stdout, "PASSED\n", "a resume is the user's word")

    def test_the_launchers_defaults_are_the_ones_they_were(self):
        for needle in ('case "$MODE" in pilot) DEF="typ1 forward";; full) DEF="ty1 forward";;', "MODE=${RLKV_T282_MODE:-full}", "  for K in v d u c a; do", "  for K in f g h i; do"):
            self.assertIn(needle, self.t, needle)


# ====================================================================================================== the effect gate
class TheEffectGate(H.TheEffectGate):
    WAIT = "RLKV: PREFETCH NET ROOM WAIT ACTIVE max_s=30 -- x\n"
    BATCH = "RLKV: PREFETCH NET BATCH LOOKUP ACTIVE timeout_ms=300 ctl=10.78.0.2:65433 -- x\n"
    BL = "RLKV-PF-STATS pf_net_bl_on=1 pf_net_bl_lookups=240 pf_net_bl_keys=3000 pf_net_bl_found=2500 pf_net_bl_us=96000 pf_net_bl_us_max=2400 pf_net_bl_fallbacks=0 pf_net_bl_errors=0\n"

    def room(self, **kw):
        base = dict(on=1, waits=40, got=33, admitted=6, timeouts=1, wait_ms=52000, wait_max_ms=4100, fetches=31, done=27)
        base.update(kw)
        return "RLKV-PF-STATS " + " ".join(f"pf_net_room_{k}={v}" for k, v in base.items()) + "\n"

    def judge(self, text, n=300):
        v, lines = self.eg._judge("lm_zxvm_s16b4", text, n, lmcache=True)
        return v, [l for l in lines if "pinned room" in l or "pf_no_room=" in l]

    def base(self, **pf):
        return self.HEAD + self.PF + self.BATCH + self.sched() + self.pf(**pf) + self.BL

    def test_an_arm_without_the_banner_is_judged_as_before(self):
        full = lambda text: self.eg._judge("lm_zxvp_s16b4", text, 300, lmcache=True)  # noqa: E731
        v, lines = self.judge(self.base())
        self.assertEqual(lines, [], "no line of the wait's in an arm that does not announce it")
        self.assertEqual(full(self.base()), full(self.base() + self.room(waits=0, got=0, admitted=0, timeouts=0, wait_ms=0, wait_max_ms=0, fetches=0, done=0)),
                         "its counters at zero without the banner: nothing is keyed on them")

    def test_an_arm_that_waits_passes_and_says_how_each_wait_ended(self):
        v, lines = self.judge(self.base(pf_no_room=1) + self.WAIT + self.room())
        self.assertTrue(self.has(lines, "PASS", "the wait for pinned room rides on the remote preload's banner"), lines)
        self.assertTrue(self.has(lines, "PASS", "remote fetches wait for pinned room: pf_net_room_waits=40 (room returned 33, ended by the request's own admission 6, "
                                                "by the cap 1; 52.0 s waited, longest 4.1 s); fetches that waited 31, of them finished whole 27; fetches ended for "
                                                "room pf_no_room=1"), lines)
        self.assertFalse([l for l in lines if "FAIL" in l], lines)

    def test_no_wait_yet_is_a_note_while_the_arm_runs_and_a_fail_at_its_end(self):
        zero = dict(waits=0, got=0, admitted=0, timeouts=0, wait_ms=0, wait_max_ms=0, fetches=0, done=0)
        v, lines = self.judge(self.base(pf_no_room=0) + self.WAIT + self.room(**zero))
        self.assertTrue(self.has(lines, "NOTE", "the pinned budget has not been found full yet; judged at the end of the arm"), lines)
        self.assertFalse([l for l in lines if "FAIL" in l], lines)
        v, lines = self.judge(self.base(pf_no_room=0) + self.WAIT + self.room(**zero) + self.END, n=2000)
        self.assertTrue(self.has(lines, "FAIL", "the pinned budget was never found full: the arm is always preload under the wait's name"), lines)

    def test_it_is_not_judged_before_300_requests(self):
        v, lines = self.judge(self.base(pf_no_room=0) + self.WAIT + self.room(waits=0, got=0, admitted=0, timeouts=0, wait_ms=0, wait_max_ms=0, fetches=0, done=0), n=120)
        self.assertEqual([l for l in lines if "pf_net_room_waits" in l], [])

    def test_its_counters_must_be_in_the_stats_line(self):
        v, lines = self.judge(self.base() + self.WAIT)
        self.assertTrue(self.has(lines, "FAIL", "the counters of the wait for pinned room (pf_net_room_waits, pf_net_room_timeouts) are not in the stats line"), lines)

    def test_a_fetch_that_ended_for_room_without_waiting_fails(self):
        v, lines = self.judge(self.base(pf_no_room=9) + self.WAIT + self.room(timeouts=2))
        self.assertTrue(self.has(lines, "FAIL", "pf_no_room=9 exceeds the waits ended by the cap (2): a fetch ended for room without waiting"), lines)
        v, lines = self.judge(self.base(pf_no_room=2) + self.WAIT + self.room(timeouts=2))
        self.assertFalse([l for l in lines if "FAIL" in l], lines)

    def test_not_active_fails_and_a_wait_without_the_banner_fails(self):
        v, lines = self.judge(self.base() + "RLKV: PREFETCH NET ROOM WAIT NOT ACTIVE -- RLKV_PREFETCH_NET_ROOM_WAIT=1 needs the remote preload active (x)\n")
        self.assertTrue(self.has(lines, "FAIL", "the wait for pinned room is NOT ACTIVE"), lines)
        v, lines = self.judge(self.base() + self.room(waits=3))
        self.assertTrue(self.has(lines, "FAIL", "an arm without the banner of the wait for pinned room shows pf_net_room_waits=3"), lines)

    def test_the_wait_without_the_remote_preloads_banner_fails(self):
        v, lines = self.judge(self.HEAD + "RLKV: PREFETCH AT ARRIVAL ACTIVE -- x\n" + self.sched() + self.pf() + self.WAIT + self.room())
        self.assertTrue(self.has(lines, "FAIL", "the wait for pinned room rides on the remote preload's banner"), lines)


# Only this module's own gate tests run from the class above: the inherited ones are the remote preload's and run in their own module.
for _name in [n for n in dir(H.TheEffectGate) if n.startswith("test_")]:
    setattr(TheEffectGate, _name, None)


# ====================================================================================================== the reader
class TheReader(PE.TheReader):
    """Stage 3's synthetic arm (schedule q,t,o,q of 150; every fourth request carries a hit on the remote cache). In a control (p, q, h,
    i) every fifth preload of a quiet or on-off phase is cut by the pinned budget on one worker; in an arm with the wait (m, x, z, j)
    that fetch waits 0.9 s for room and finishes."""

    def serve_room(self, name, wait, twin=True):
        L = ["RLKV: SCHED RULE ACTIVE -- x", "RLKV: PREFETCH AT ARRIVAL ACTIVE -- x", "RLKV: PREFETCH NET ACTIVE -- x",
             "RLKV: PREFETCH NET BATCH LOOKUP ACTIVE timeout_ms=300 ctl=10.78.0.2:65433 -- x"]
        if twin:
            L.append("RLKV: SCHED NET TWIN ACTIVE mode=flag file=/dev/shm/x.json -- x")
        if wait:
            L.append("RLKV: PREFETCH NET ROOM WAIT ACTIVE max_s=30 -- x")
        tail = " room_waits=0 room_ms=0" if wait else ""
        n = cut = 0
        for i in range(0, 600, 4):
            rid = f"cmpl-rlkv{i:06d}-0-abcd"; busy = 150 <= i < 300
            n += 1; tight = (not busy) and n % 5 == 0
            for w in (W0, W1):
                L.append(f"{w} RLKV-PF-NET req={rid} act=queue keys=13 est_mb=221")
            hc, hs, cls = 13, 0, "all"
            if busy:                                              # the link is the limit: worker 1 still loading at admission
                L += [f"{W0} RLKV-PF-NET-W req={rid} keys=13 got=13 pinned=13 bytes=221000000 ms=3000 end=done pinned_total_gb=0.2{tail}",
                      f"{W0} RLKV-PF-NET-ADM req={rid} state=done pinned=13 of=13 bytes=221000000",
                      f"{W1} RLKV-PF-NET-ADM req={rid} state=loading pinned=5 of=13 bytes=85000000",
                      f"{W1} RLKV-PF-NET-W req={rid} keys=13 got=6 pinned=5 bytes=102000000 ms=1500 end=admitted pinned_total_gb=0.1{tail}"]
                hc, hs, cls = 5, 8, "recompute"
            elif tight and not wait:                              # the budget is full: worker 0's fetch ends with 4 chunks
                cut += 1
                L += [f"{W0} RLKV-PF-NET-W req={rid} keys=13 got=4 pinned=4 bytes=68000000 ms=150 end=no_room pinned_total_gb=2.0",
                      f"{W0} RLKV-PF-NET-ADM req={rid} state=partial pinned=4 of=13 bytes=68000000",
                      f"{W1} RLKV-PF-NET-W req={rid} keys=13 got=13 pinned=13 bytes=221000000 ms=450 end=done pinned_total_gb=1.9",
                      f"{W1} RLKV-PF-NET-ADM req={rid} state=done pinned=13 of=13 bytes=221000000"]
                hc, hs, cls = 4, 9, "all"
            else:
                for w in (W0, W1):
                    waited = tight and wait and w == W0
                    cut += waited
                    L += [f"{w} RLKV-PF-NET-W req={rid} keys=13 got=13 pinned=13 bytes=221000000 ms={1350 if waited else 450} end=done pinned_total_gb=0.2"
                          + ((" room_waits=1 room_ms=900" if waited else tail) if wait else ""),
                          f"{w} RLKV-PF-NET-ADM req={rid} state=done pinned=13 of=13 bytes=221000000"]
            L.append(f"{EC} RLKV-DEC req={rid} L=6761 gpu=0 hits=3328 hC={hc} hS={hs} p_us=260 rC_mbps=0 rS_mbps=540 waitS_ms=0 cut=3328 "
                     f"class={cls} tie=0 t_load_ms=0 t_rec_ms=0 rtt_us=1 rule_us=1 devq=1 twin=0 pf=1 admit_ms=20000")
        self.cut = cut
        for w, mine in ((W0, cut), (W1, 0)):
            L.append(f"{w} RLKV-PF-STATS pf_on=1 pf_net_started=150 pf_net_done=110 pf_net_partial=1 pf_net_bytes=9000000000 pf_net_keys=1700 pf_net_ms=70000 "
                     f"pf_no_room={0 if wait else mine} pf_cpu_stalls=0 pf_skip_cpu_room=0 pf_errors=0"
                     + (f" pf_net_room_on=1 pf_net_room_waits={mine} pf_net_room_got={mine} pf_net_room_admitted=0 pf_net_room_timeouts=0 "
                        f"pf_net_room_wait_ms={900 * mine} pf_net_room_wait_max_ms={900 if mine else 0} pf_net_room_fetches={mine} pf_net_room_done={mine}" if wait else ""))
        with open(os.path.join(self.root, "logs", f"serve_lmcache_{name}.log"), "w") as fh:
            fh.write("\n".join(L) + "\n")

    def room_arm(self, prefix, k, ttft):
        name = R.arm_name(prefix, k)
        self.fx.arm(name, ttft=ttft)
        self.serve_room(name, wait=k in R.ROOM_ARMS, twin=k in ("p", "m", "h", "z"))
        return name

    def room_session(self, prefix, m=None, x=None, arms="pmqx"):
        base = {"p": {"q": 11.0, "t": 21.0, "o": 12.5}, "m": m or {"q": 10.5, "t": 21.0, "o": 12.0},
                "q": {"q": 11.0, "t": 21.0, "o": 12.5}, "x": x or {"q": 10.5, "t": 21.0, "o": 12.0},
                "h": {"q": 11.0, "t": 20.0, "o": 12.5}, "z": {"q": 10.5, "t": 20.0, "o": 12.0},
                "i": {"q": 11.0, "t": 20.5, "o": 12.5}, "j": {"q": 10.5, "t": 20.5, "o": 12.0}}
        for k in arms:
            self.room_arm(prefix, k, base[k])

    def text(self, fn, *a, **kw):
        buf = io.StringIO(); res = fn(*a, root=self.root, out=lambda s: buf.write(s + "\n"), **kw)
        return buf.getvalue(), res

    # ---- the readings
    def test_the_two_readings_pooled_over_two_sessions_with_each_sessions_own(self):
        self.room_session("lm_zx"); self.room_session("lm_zy", m={"q": 10.7, "t": 21.0, "o": 12.2})
        r = R.room_session(["lm_zx", "lm_zy"], self.root, n=300)
        self.assertEqual(r["sessions"], ["lm_zx", "lm_zy"]); self.assertEqual(r["arms"]["m"], ["lm_zx", "lm_zy"]); self.assertEqual(r["arms"]["z"], [])
        q, t, w = r["rows"]["q"], r["rows"]["t"], r["rows"]["whole"]
        self.assertAlmostEqual(q["readings"]["m_p"]["d"][0], -0.4, places=2); self.assertEqual(q["readings"]["m_p"]["verdict"], "HELPS")
        self.assertAlmostEqual(q["readings"]["m_p"]["by_session"]["lm_zx"][0], -0.5, places=2)
        self.assertAlmostEqual(q["readings"]["m_p"]["by_session"]["lm_zy"][0], -0.3, places=2)
        self.assertIs(q["readings"]["m_p"]["same_sign"], True)
        self.assertEqual(t["readings"]["m_p"]["verdict"], "LEVEL"); self.assertAlmostEqual(t["readings"]["m_p"]["d"][0], 0.0, places=2)
        self.assertEqual((w["readings"]["m_p"]["verdict"], w["readings"]["x_q"]["verdict"]), ("HELPS", "HELPS"))
        self.assertEqual(w["readings"]["m_p"]["d"][2], 1200, "600 pairs a session")
        self.assertEqual(w["readings"]["z_h"]["verdict"], "RUNNING"); self.assertIsNone(w["readings"]["z_h"]["d"])
        self.assertAlmostEqual(w["means"]["p"], (11.0 * 300 + 21.0 * 150 + 12.5 * 150) / 600 + 0.03, places=2)
        self.assertIsNone(w["means"]["z"])

    def test_sessions_that_disagree_in_sign_are_said_to(self):
        self.room_session("lm_zx"); self.room_session("lm_zy", m={"q": 11.6, "t": 21.0, "o": 13.0})
        text, res = self.text(R.room_report, ["lm_zx", "lm_zy"], n=300)
        self.assertIs(res["readings"]["whole"]["readings"]["m_p"]["same_sign"], False)
        self.assertIs(res["readings"]["whole"]["readings"]["x_q"]["same_sign"], True)
        line = [ln for ln in text.splitlines() if ln.strip().startswith("m - p")]
        self.assertEqual(len(line), 4); self.assertIn("the sessions DISAGREE in sign", line[-1])
        self.assertIn("the same sign", [ln for ln in text.splitlines() if ln.strip().startswith("x - q")][-1])

    def test_one_session_is_read_alone_and_says_no_sign(self):
        self.room_session("lm_zx")
        text, res = self.text(R.room_report, ["lm_zx"], n=300)
        self.assertIsNone(res["readings"]["whole"]["readings"]["m_p"]["same_sign"])
        self.assertNotIn("by session", text); self.assertRegex(text, r"whole run  : .*\n +m - p -0\.3[78] \+- 0\.0\d -> HELPS\n")
        self.assertEqual(res["readings"]["whole"]["readings"]["x_m"]["verdict"], "LEVEL")

    def test_the_fits_arms_are_read_when_run_and_an_arm_in_one_session_only_is_marked(self):
        self.room_session("lm_zx", arms="pmqxhzij"); self.room_session("lm_zy")
        text, res = self.text(R.room_report, ["lm_zx", "lm_zy"], n=300)
        self.assertEqual(res["arms"]["z"], ["lm_zx"])
        self.assertIn("z h + the wait for pinned room (fetches what fits, and waits for room; the twin) [only in lm_zx]", text)
        w = res["readings"]["whole"]["readings"]
        self.assertEqual((w["z_h"]["verdict"], w["j_i"]["verdict"]), ("HELPS", "HELPS")); self.assertEqual(w["z_h"]["d"][2], 600)
        self.assertIn("z - h", text); self.assertIn("j - q: what fits and when, against always preload, without the twin", text)

    # ---- the mechanism
    def test_the_mechanisms_table_shows_what_the_budget_cut_in_a_control_and_what_waited_instead(self):
        self.room_session("lm_zx")
        p = R.room_table(R.arm_name("lm_zx", "p"), self.root); m = R.room_table(R.arm_name("lm_zx", "m"), self.root)
        self.assertEqual((p["q"]["preloaded"], p["t"]["preloaded"], p["o"]["preloaded"], p["whole"]["preloaded"]), (75, 37, 38, 150))
        cut_q, cut_o = p["q"]["cut_by_budget"], p["o"]["cut_by_budget"]
        self.assertEqual((cut_q + cut_o, p["t"]["cut_by_budget"]), (self.cut, 0)); self.assertGreater(cut_q, 5)
        self.assertEqual(p["q"]["whole"], 75 - cut_q); self.assertEqual((p["q"]["waited"], p["whole"]["waited"]), (0, 0))
        self.assertEqual((m["q"]["whole"], m["q"]["cut_by_budget"], m["q"]["waited"], m["q"]["waited_whole"]), (75, 0, cut_q, cut_q))
        self.assertAlmostEqual(m["q"]["waited_s"], 0.9 * cut_q)
        self.assertEqual((m["t"]["whole"], m["t"]["loading"], m["t"]["waited"]), (0, 37, 0), "the busy link is the limit there, not the budget")
        self.assertEqual((p["q"]["hits_all_cpu"], m["q"]["hits_all_cpu"], m["q"]["hits"]), (75 - cut_q, 75, 75))
        self.assertIsNone(R.room_table(R.arm_name("lm_zy", "m"), self.root))

    def test_the_counters_are_summed_over_the_workers_and_only_an_arm_with_the_switch_has_them(self):
        self.room_session("lm_zx")
        p = R.room_counters(R.arm_name("lm_zx", "p"), self.root); m = R.room_counters(R.arm_name("lm_zx", "m"), self.root)
        self.assertFalse(p["set"]); self.assertEqual((p["no_room"], p["waits"]), (self.cut, 0))
        self.assertTrue(m["set"]); self.assertEqual((m["on"], m["no_room"], m["waits"], m["got"], m["timeouts"], m["fetches"], m["done"]), (1, 0, self.cut, self.cut, 0, self.cut, self.cut))
        self.assertEqual((m["wait_ms"], m["wait_max_ms"]), (900 * self.cut, 900))

    def test_the_report_prints_the_mechanism_per_arm_and_session(self):
        self.room_session("lm_zx")
        text, res = self.text(R.room_report, ["lm_zx"], n=300)
        c = self.cut
        self.assertIn("T286 the remote fetch waits for pinned room (the network tier, the remote cache on a drive), session(s) lm_zx:", text)
        self.assertIn(f"    m lm_zx the wait for pinned room (workers summed): waited {c} time(s) -- room returned {c}, ended by the request's own admission 0, by the cap 0; "
                      f"{0.9 * c:.1f} s in all, longest 0.9 s; fetches that waited {c}, of them finished whole {c}; fetches ended for room (pf_no_room) 0; the store "
                      f"path's waits for room 0, preloads refused for them 0", text)
        self.assertIn(f"    p lm_zx no wait for pinned room in this arm; fetches ended for room (pf_no_room) {c};", text)
        self.assertRegex(text, r"    m lm_zx quiet      : requests with a preload 75: whole in CPU memory on every worker at admission 75 \(100 %\), cut by the budget 0, "
                               r"still loading 0, not started 0; hits the rule saw whole in CPU memory 75 of 75 \(100 %\); a fetch waited for room in \d+ \(\d+\.\d s\), \d+ of them whole at admission")
        self.assertRegex(text, r"    p lm_zx quiet      : requests with a preload 75: whole in CPU memory on every worker at admission \d+ \(\d+ %\), cut by the budget \d+, still loading 0")
        self.assertNotRegex(text, r"    p lm_zx quiet .*a fetch waited")
        self.assertEqual(sorted(res["mechanism"]["lm_zx"]), ["m", "p", "q", "x"])
        self.assertEqual(res["mechanism"]["lm_zx"]["m"]["counters"]["waits"], c)

    def test_a_session_without_the_arms_reads_running(self):
        self.session("lm_zx", arms="tuvb")
        text, res = self.text(R.room_report, ["lm_zx"], n=200)
        self.assertIn("arms: RUNNING (no arm has a result yet)", text); self.assertEqual(res["mechanism"], {})
        self.assertEqual(res["readings"]["whole"]["readings"]["m_p"]["verdict"], "RUNNING")

    def test_the_command_line_takes_the_sessions_and_writes_the_json(self):
        self.assertIn('if a[:1] == ["--room-session"] and len(a) >= 2 and not a[1].startswith("--"):', read(PE.READER))
        r = subprocess.run([sys.executable, PE.READER, "--room-session"], capture_output=True, text=True, env=CLEAN_ENV)
        self.assertEqual(r.returncode, 2, "without a session: the usage"); self.assertIn("--room-session PREFIX [PREFIX ...]", r.stdout)

    def test_every_older_reading_prints_what_it_printed(self):
        """A session of the older arms read by the older reports: the arms added here are in none of their lists."""
        self.assertEqual(R.ARMS, ("t", "u", "v", "b", "c", "d", "k", "n", "a")); self.assertEqual(R.LOOKUP_ARMS, ("p", "q", "r", "y"))
        for k in R.ROOM_ARMS:
            self.assertNotIn(k, R.ALL_ARMS); self.assertNotIn(k, R.FIT_ARMS + R.FIT_BASE)
        self.session("lm_zx", arms="tuvbna")
        before, _ = self.text(R.report, ["lm_zx"], n=200)
        self.room_arm("lm_zx", "m", {"q": 10.5, "t": 21.0, "o": 12.0})                 # a cell of this task banked beside them
        after, _ = self.text(R.report, ["lm_zx"], n=200)
        self.assertEqual(before, after)


# Only this module's own reader tests run from the class above: the inherited ones are stage 3's and run in their own module.
for _name in [n for n in dir(PE.TheReader) if n.startswith("test_")]:
    setattr(TheReader, _name, None)


# ====================================================================================================== the documents
class TheDocuments(unittest.TestCase):
    def test_the_registration_is_a_draft_or_binding_with_its_case_arms_readings_and_disclosures(self):
        t = read(NOTE)
        head = "\n".join(t.split("\n", 5)[:5])              # DRAFT before the sessions are fixed, BINDING after -- the test must survive the task's own run
        self.assertTrue("Status: DRAFT" in head or "Status: BINDING" in head, head[:200])
        for needle in ("T286", "## 1. The question", "## 2. The case from the logs", "## 3. What changes", "## 4. Arms", "## 5. Sessions", "## 6. Readings",
                       "## 7. Checks", "## 8. Disclosures", "RLKV_PREFETCH_NET_ROOM_WAIT=1", "RLKV_PREFETCH_NET_ROOM_WAIT_S", "| p |", "| **m** |", "| q |", "| **x** |",
                       "| z, j |", "m - p", "x - q", "x - m", "HELPS", "LEVEL", "HURTS", "2 SE", "DESCRIBED", "fails if", "NOT EXPLAINED",
                       "**2a. Order: nothing to gain.**", "none was for a request admitted earlier", "**Not built.**", "0.13-0.16 s",
                       "| lm_ty1 u | 57,756 | 39,806 (69 %) | 331 | 213 | 4,951 |", "| lm_ty2 c | 58,092 | 41,783 (72 %) | 340 | 245 | 5,157 |",
                       "0.51, 0.30, 0.32, 0.55", "-0.17, -0.18, -0.42, -0.12", "0.24, 0.10, 0.08, 0.33", "off by 3.0-3.1 s on\naverage", "RLKV_PREFETCH_JIT` stays refused",
                       "closed loop", "77-79 %", "+-0.12 to +-0.19 s", "about 1 s between sessions", "a quarter of the control's", "at least 5 points",
                       "pf_no_room", "pf_net_room_waits", "pf_cpu_stalls", "--room-session", 'RLKV_T282_ARMS="p m q x"', "forward|<s2> reverse",
                       "The prediction is a replay's", "A modest effect", "New code on its first live run", "The wait uses no twin", "emulated", "One model",
                       "PREFETCH NET ROOM WAIT ACTIVE max_s=30", "effect gate"):
            self.assertIn(needle, t, needle)
        self.assertNotRegex(t.lower(), r"falsif")
        for word in ("wear", "health", "smart ", "tbw", "worn"):
            self.assertNotIn(word, t.lower(), word)

    def test_the_folders_readme_the_switch_table_the_hooks_readme_and_the_names_map_carry_it(self):
        rd = read(os.path.join(NT, "README.md")); cfg = read(os.path.join(REPO, "config", "README.md")); names = read(os.path.join(REPO, "docs", "NAMES.md"))
        hook = read(os.path.join(REPO, "lmcache_hook", "README.md")); exp = read(os.path.join(REPO, "experiments", "README.md"))
        for needle in ("## The remote fetch waits for pinned room (T286)", 'RLKV_T282_ARMS="p m q x"', "--room-session",
                       "docs/notes/network_preload_waits_for_room_2026-12-11.md", "tests/test_network_preload_waits_for_room.py",
                       "tests/test_network_preload_waits_for_room_experiment.py", "| m | p + the wait for pinned room", "| x | q + the same (no twin) |"):
            self.assertIn(needle, rd, needle)
        self.assertIn("| `RLKV_PREFETCH_NET_ROOM_WAIT=1` (+ `RLKV_PREFETCH_NET_ROOM_WAIT_S` 30) | **under construction (T286", cfg)
        self.assertEqual(cfg.count("under construction (T286"), 1)
        for v in ("`RLKV_PREFETCH_NET_ROOM_WAIT=1`", "`RLKV_PREFETCH_NET_ROOM_WAIT_S`", "docs/notes/network_preload_waits_for_room_2026-12-11.md"):
            self.assertIn(v, hook, v)
        for row in ("| `docs/notes/network_preload_waits_for_room_2026-12-11.md` | T286 |", "| `tests/test_network_preload_waits_for_room.py` | T286 |",
                    "| `tests/test_network_preload_waits_for_room_experiment.py` | T286 |"):
            self.assertIn(row, names, row)
        self.assertIn("| `network_tier/` (arms m x z j of the same two runners) | T286 |", exp)
        mine = rd[rd.index("## The remote fetch waits for pinned room (T286)"):] + "".join(ln for d in (cfg, hook, exp, names) for ln in d.splitlines() if "T286" in ln)
        for word in ("wear", "worn", "tbw", "health"):
            self.assertNotIn(word, mine.lower(), word)

    def test_the_file_names_carry_no_task_step_or_slide_number(self):
        for path in (NOTE, __file__, os.path.join(REPO, "tests", "test_network_preload_waits_for_room.py")):
            self.assertTrue(os.path.exists(path), path)
            self.assertNotRegex(os.path.basename(path), r"(?i)(t\d{3}|step\d|slide\d|stage\d)")

    def test_the_runners_headers_name_the_arms(self):
        t = read(RUNNER); d = read(DRIVE_RUNNER); l = read(DRIVE_LAUNCHER)
        for needle in ("#   m  p + RLKV_PREFETCH_NET_ROOM_WAIT=1", "#   x  q + the same (no twin)", "#   z  h + the same", "#   j  i + the same (no twin)",
                       "docs/notes/network_preload_waits_for_room_2026-12-11.md"):
            self.assertIn(needle, t, needle)
        for needle in ("#   m  p + the wait for pinned room (RLKV_PREFETCH_NET_ROOM_WAIT=1)", "docs/notes/network_preload_waits_for_room_2026-12-11.md", '"p m q x"'):
            self.assertIn(needle, d, needle)
        self.assertIn("docs/notes/network_preload_waits_for_room_2026-12-11.md must read BINDING", l)

    def test_the_reader_names_the_arms_and_no_reader_call_here_uses_a_session_a_run_banks(self):
        src = read(PE.READER)
        for needle in ('ROOM_ARMS = ("m", "x", "z", "j")', 'ROOM_BASE = ("p", "q", "h", "i")', "def room_session(", "def room_table(", "def room_counters(", "def room_report("):
            self.assertIn(needle, src)
        me = read(__file__)
        self.assertNotRegex(me, r'(session|arm|arm_name|report|pooled|room_table|room_counters|room_arm)\(\[?"lm_[a-y]')    # only lm_zx / lm_zy in reader calls


if __name__ == "__main__":
    unittest.main()
