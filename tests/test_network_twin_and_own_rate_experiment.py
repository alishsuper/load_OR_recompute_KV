"""T289 (12-12), the experiment's side of "the twin and the host's own rate" (docs/notes/network_twin_and_own_rate_2026-12-12.md): the arms so
and eo, their preflight, the lists, the launcher, the effect check, the reader, the documents. The hook's side:
tests/test_network_twin_and_own_rate.py.

Pinned here, and why:
  * THE ARMS: so is s and eo is e, each plus the one switch; so and eo differ in decision 2 alone; no other arm carries it; the
    preflight says so on the real hook -- and fails an arm that would not run as its name says;
  * TWO LETTERS: the single ones are used up. Every place that reads a kind or a cell name copes: the list of a session, its order
    and its reverse, the cache server's question before the cell, the taken-name check, the drive guard's file names, the arm-file
    keeper, the reader (whose older readings never take such a cell for another arm's), the whole runner;
  * EITHER SCHEDULE: the CPU-busy one and the default one;
  * THE LAUNCHER starts them only on this registration reading BINDING, on a tree that has the switch, the arms and the reader;
  * THE EFFECT GATE, keyed on the banner: the counters present; by the end of a run whose schedule has CPU-busy phases the own rate
    was used at least once (a NOTE otherwise); NOT ACTIVE and a use without the banner fail;
  * THE READER: so - s, eo - e, eo - so, e - s by phase type, over the CPU-busy and the link + CPU phases together and the whole run,
    the bar, the mechanism; a session without the two arms prints what it printed before, to the byte.
Nothing here starts an engine, touches a GPU or reads a session a run banks (lm_zx / lm_zy only). The tests must stay green after the
experiment has run: the registration may read DRAFT or BINDING."""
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
import analyze_twin_network as A  # noqa: E402
import kv_drive_guard as G  # noqa: E402
import test_network_preload_experiment as PE  # noqa: E402
import test_network_preload_hook as H  # noqa: E402
import test_network_cpu_busy_phases as CB  # noqa: E402

NT = os.path.join(REPO, "experiments", "network_tier")
RUNNER, DRIVE_RUNNER, DRIVE_LAUNCHER = PE.RUNNER, os.path.join(NT, "run_network_cache_on_a_drive.sh"), os.path.join(NT, "launch_network_cache_on_a_drive.sh")
NOTE = os.path.join(REPO, "docs", "notes", "network_twin_and_own_rate_2026-12-12.md")
CLEAN_ENV, read = PE.CLEAN_ENV, PE.read
HAVE_LM = os.path.exists(os.path.join(REPO, ".venv_lmcache", "bin", "python3"))
OWN = "RLKV_SCHED_NET_TWIN_OWN=1"
EC, W0, W1 = "(EngineCore pid=1)", "(Worker_TP0 pid=2)", "(Worker_TP1 pid=3)"
OLDER = ("T", "U", "V", "B", "C", "D", "K", "N", "A", "P", "Q", "R", "Y", "F", "G", "H", "I", "M", "X", "Z", "J", "S", "W", "E", "L")
MINE = ("SO", "EO")
LINK, CPU = "q,t,q,o,q,t,q,o,q,o", CB.SCHEDULE


def bash(script, env=None, cwd=None, timeout=120):
    return subprocess.run(["bash", "-c", script], capture_output=True, text=True, cwd=cwd, timeout=timeout, env=dict(CLEAN_ENV, **(env or {})))


# ====================================================================================================== the arms
class TheArms(unittest.TestCase):
    def envs(self, extra=None):
        e = PE.TheRunnersArms("test_the_control_is_stage_twos_arm_t_word_for_word").envs(kinds=OLDER + MINE, extra=extra)
        self.assertEqual(len(e), len(OLDER + MINE))
        for k, v in e.items():
            self.assertEqual(len(v), len({x.split("=", 1)[0] for x in v}), f"{k}: a variable is set twice")
        return {k: {x.replace(f"lm_zzv{k}_s16b4", "lm_zzv_s16b4") for x in v} for k, v in e.items()}        # the twin's file is named after the arm

    def test_each_is_the_arm_it_extends_plus_the_one_switch(self):
        for extra in (None, {"RLKV_T281_SCHED_BATCH": "1"}, {"RLKV_T281_EVERY_RANK": "1"}):
            e = self.envs(extra)
            for a, b in (("S", "SO"), ("E", "EO")):
                self.assertEqual((e[b] - e[a], e[a] - e[b]), ({OWN}, set()), f"{b} is {a} plus the switch")
            self.assertEqual((e["EO"] - e["SO"], e["SO"] - e["EO"]), (e["E"] - e["S"], set()), "so and eo differ in what s and e differ in: decision 2")
            self.assertEqual(e["EO"] - e["SO"], {"RLKV_PREFETCH_NET_TWIN_GATE=fit", "RLKV_PREFETCH_NET_FIT_TAIL=1", "RLKV_PREFETCH_FIT_FRAC=0.8", "RLKV_PREFETCH_RATE_WINDOW_S=60"})
            self.assertEqual([k for k in OLDER if any("NET_TWIN_OWN" in x for x in e[k])], [], "no other arm carries it")
            for k in MINE:
                for x in ("RLKV_SCHED_RATE_NOW=1", "RLKV_SCHED_NET_TWIN=/dev/shm/rlkv_twin_lm_zzv_s16b4.json", "RLKV_SCHED_DEVQ_RS_MBPS=540", "LMCACHE_REMOTE_URL=lm://10.78.0.2:65432"):
                    self.assertIn(x, e[k], k)

    # ---- the preflight on the real hook
    def preflight(self, patch=None):
        t = read(RUNNER)
        body = t[t.index("KV_HOST=10.78.0.2"):t.index("arm_env()")]
        defs = "\n".join(ln for ln in body.splitlines() if (re.match(r"^[A-Z_]+=", ln) and "$(" not in ln) or ln.startswith("twin_file()"))
        fns = t[t.index("arm_env()"):t.index("PRE_OK=1\nfor K in T U V B C D K N A; do")]
        mine = t[t.index('\nOWN_KINDS="SO EO"\n'):t.index('[ "$PRE_OK" = 1 ] || { say "ABORT: the treatment preflight FAILED for the arms of the twin and the host')]
        for a, b in patch or ():
            self.assertEqual(fns.count(a), 1, a); fns = fns.replace(a, b)
        r = bash('say() { echo "SAY $*"; }\n' + defs + "\n" + fns + "\nPRE_OK=1\n" + mine + '\necho "PRE_OK=$PRE_OK"\n', cwd=REPO, timeout=900)
        self.assertEqual(r.returncode, 0, r.stdout[-2000:] + r.stderr[-800:])
        return r.stdout

    @unittest.skipUnless(HAVE_LM, "no lmcache venv")
    def test_the_real_preflight_passes_on_the_hook_as_it_is(self):
        said = self.preflight()
        self.assertIn("PRE_OK=1", said, said[-3000:])
        for k, want, plus in (("SO", "1 1 1 1 1 1 0 0 1 0 0 0 0", "1 1 1 0 1"), ("EO", "1 1 1 1 1 1 0 0 1 0 0 1 0", "1 1 1 1 1")):
            line = [ln for ln in said.splitlines() if ln.startswith(f"SAY   preflight {k}: ")]
            self.assertEqual(len(line), 1, said[-2000:])
            self.assertIn(f"want '{want}' got '{want}'; the wait for room, the two lookups in one exchange, the fit's tail and the own rate want '{plus}' got '{plus}'; "
                          f"banners that must be absent: 0; LMCache config = lm://10.78.0.2:65432 None ", line[0])
        self.assertNotIn("differ in", said); self.assertNotIn("carries", said)

    @unittest.skipUnless(HAVE_LM, "no lmcache venv")
    def test_the_preflight_fails_an_arm_that_would_not_run_as_its_name_says(self):
        said = self.preflight((('SO) echo "$(arm_env S "$2") $OWN_ENV"', 'SO) echo "$(arm_env S "$2")"'),                        # the switch missing from so,
                               (' E) echo "$ENV_T ', ' E) echo "$ENV_T RLKV_SCHED_NET_TWIN_OWN=1 ')))                          # and leaking into e
        self.assertIn("PRE_OK=0", said)
        self.assertIn("SAY   preflight: S and SO differ in '' (want the own rate's switch alone)", said)
        self.assertIn("SAY   preflight: arm E carries the own rate's switch", said)
        self.assertIn("want '1 1 1 0 1' got '1 1 1 0 0'", said); self.assertIn("SAY   preflight: SO and EO differ in", said)

    def test_the_arms_and_their_preflight_are_in_the_part_the_drive_runner_loads(self):
        t = read(RUNNER); cut = t.index('\nif [ "$MODE" = pilot ]; then\n  NREQ='); i = t.index('\nOWN_KINDS="SO EO"\n')
        self.assertLess(t.index('\nPORT_KINDS="S W E L"\n'), i); self.assertLess(i, cut)
        self.assertLess(t.index('say "ABORT: the treatment preflight FAILED for the arms of the twin and the host'), cut)
        self.assertNotIn("T282", t); self.assertNotIn("set -- ", t[i:t.index('\nFIT_KINDS="F G H I"\n')], "a sourced block must not reset the caller's arguments")
        for path in (RUNNER, DRIVE_RUNNER, DRIVE_LAUNCHER):
            self.assertEqual(subprocess.run(["bash", "-n", path], capture_output=True).returncode, 0, path)


# ====================================================================================================== two letters: the lists, the cells, their names
class TheLists(unittest.TestCase):
    def stage4_list(self, env, pilot=False, order="forward", kinds='OWN_KINDS="SO EO"\n'):
        t = read(DRIVE_RUNNER)
        seg = t[t.index("T282_ARMS=${RLKV_T282_ARMS:-v d u c a}"):t.index("say \"T282 the network tier with the remote cache on a drive, mode")]
        pre = ('say() { echo "SAY $*"; }\nLMP=lm_zx\nORDER=%s\nFIT_KINDS="F G H I"\nROOM_KINDS="M X Z J"\nPORT_KINDS="S W E L"\n' % order + kinds
               + ('DMODE=pilot\nLIST="${LMP}vu_s16b4|U"\n' if pilot else
                  'DMODE=full\nLIST="${LMP}vv_s16b4|V ${LMP}vd_s16b4|D ${LMP}vu_s16b4|U ${LMP}vc_s16b4|C ${LMP}va_s16b4|A"\n'))
        return bash(pre + seg + 'echo "LIST=$(echo $LIST)"\n', env=env).stdout

    def test_a_session_runs_the_cells_it_names_in_their_order_and_backwards_when_reversed(self):
        cells = lambda ks: "LIST=" + " ".join(f"lm_zxv{k}_s16b4|{k.upper()}" for k in ks) + "\n"  # noqa: E731
        for arms in ("s so e eo", "so eo", "eo", "p so h eo", "u so", "so u", "eo v so", "m eo f so"):
            self.assertIn(cells(arms.split()), self.stage4_list({"RLKV_T282_ARMS": arms}), arms)
            self.assertIn(cells(arms.split()[::-1]), self.stage4_list({"RLKV_T282_ARMS": arms}, order="reverse"), arms)
        for arms, want in ((None, "vduca"), ("s e", "se"), ("p h q i", "phqi"), ("s e w l", "sewl")):
            for kinds in ('OWN_KINDS="SO EO"\n', ""):
                self.assertIn(cells(want), self.stage4_list({} if arms is None else {"RLKV_T282_ARMS": arms}, kinds=kinds), "a session without them is the one it was")

    def test_never_in_the_pilot_and_a_kind_that_is_not_one_is_refused(self):
        out = self.stage4_list({"RLKV_T282_ARMS": "so eo"}, pilot=True)
        self.assertIn("ABORT: the arms of the host's own rate ( so eo ) are not run in the pilot", out); self.assertNotIn("LIST=", out)
        for bad in ("s os", "s soe", "sso"):
            self.assertIn("ABORT: RLKV_T282_ARMS takes the letters v d u c a, not '", self.stage4_list({"RLKV_T282_ARMS": bad}), bad)
        self.assertIn("RLKV_T282_ARMS takes the letters v d u c a, not 'so'", self.stage4_list({"RLKV_T282_ARMS": "s so"}, kinds=""), "a library that does not know them refuses them")

    def test_the_cache_server_is_asked_for_the_batched_query_before_such_a_cell(self):
        d = read(DRIVE_RUNNER); cell = d[d.index("\nrun_cell() {"):]; cell = cell[:cell.index("\n}\n")]
        line = [ln for ln in cell.splitlines() if 'case "$2" in SO|EO) ctl exists' in ln]
        self.assertEqual(len(line), 1)
        pre = 'LOG=/dev/null; SETUP_DISK=x\nalert() { echo "ALERT $2"; }\nctl() { return ${CTL_RC:-0}; }\nf() { local ARM=$1\n' + line[0] + '\necho WENT-ON; }\n'
        self.assertIn("WENT-ON", bash(pre + "f a SO\n").stdout); self.assertIn("WENT-ON", bash(pre + "f a S\n", env={"CTL_RC": "1"}).stdout)
        out = bash(pre + "f a EO; echo rc=$?\n", env={"CTL_RC": "1"}).stdout
        self.assertIn("ALERT NO_BATCHED_QUERY", out); self.assertIn("rc=3", out)

    def test_the_arms_environment_is_asked_for_by_its_two_letter_kind(self):
        """The list's entry is <cell>|<KIND>; the library's arm takes the kind as it stands."""
        t = read(RUNNER)
        self.assertIn('EXTRA=$(arm_env "$2" "$1")', t); self.assertIn("IFS='|' read -r ARM KIND <<< \"$C\"", read(DRIVE_RUNNER))
        line = t[t.index("arm_env()"):].split("\n", 1)[0]
        self.assertIn('SO) echo "$(arm_env S "$2") $OWN_ENV";; EO) echo "$(arm_env E "$2") $OWN_ENV";; esac; }', line)

    def test_a_cells_name_is_no_other_arms_to_anything_that_reads_names(self):
        for k in R.OWN_NEW:
            arm = R.arm_name("lm_zx", k)
            self.assertEqual(arm, f"lm_zxv{k}_s16b4"); self.assertEqual(R.arm_letter(arm), ""); self.assertIsNone(A.KIND.search(arm))
            p = G.paths(arm, "/tmp/x")
            self.assertEqual((os.path.basename(p["csv"]), os.path.basename(p["abort"])), (f"kv_drive_guard_{arm}.csv", f"kv_drive_guard_{arm}.abort"))
        keeper = read(os.path.join(REPO, "tools", "guards", "arm_file_keeper.sh"))
        self.assertIn('ARM=$(basename "$F" .json)', keeper); self.assertIn('grep -qE "BANKED ${ARM}\\$" logs/*_chain.log', keeper)
        banked = bash('cd "$D" && F=results/prefetch_ceiling/lm_zxvso_s16b4.json; ARM=$(basename "$F" .json); grep -qE "BANKED ${ARM}\\$" logs/*_chain.log && echo yes || echo no\n',
                      env={"D": self.tree("lm_zxvso_s16b4")}).stdout
        self.assertEqual(banked, "yes\n")
        self.assertEqual(bash('cd "$D" && grep -qE "BANKED lm_zxvs_s16b4\\$" logs/*_chain.log && echo yes || echo no\n', env={"D": self.tree("lm_zxvso_s16b4")}).stdout, "no\n")

    def tree(self, arm):
        tmp = tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        os.makedirs(os.path.join(tmp.name, "logs"))
        with open(os.path.join(tmp.name, "logs", "t282_x_chain.log"), "w") as fh:
            fh.write(f"10:00:00   BANKED {arm}\n")
        return tmp.name


@unittest.skipUnless(HAVE_LM, "no lmcache venv")
class TheWholeRunner(CB.TheWholeRunnerOnTheCpuSchedule):
    """The runner file run whole, as the CPU-busy phases' own test does, with a library that knows the two kinds: a session on the
    CPU-busy schedule and one on the default schedule, reversed."""
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        path = os.path.join(cls.tree, "experiments", "network_tier", "run_network_preload.sh"); t = read(path)
        cut = "\nif [ \"$MODE\" = pilot ]; then"
        assert t.count(cut) == 1
        with open(path, "w") as fh:
            fh.write(t.replace(cut, '\nPORT_KINDS="S W E L"; OWN_KINDS="SO EO"' + cut))

    def test_a_session_of_the_two_arms_on_each_schedule(self):
        rc, log = self.session("zzo", env={"RLKV_T282_ARMS": "s so"})
        self.assertEqual(rc, 0, log[-3000:])
        steps = [f"session zzo (forward): lm_zzovs_s16b4 lm_zzovso_s16b4 | 2000 requests, schedule {CPU} of 200", f"STUB lm_run lm_zzovs_s16b4 S 2000 {CPU} 200", "cell lm_zzovso_s16b4: kind SO",
                 "logs/kv_drive_guard_lm_zzovso_s16b4.csv", f"STUB lm_run lm_zzovso_s16b4 SO 2000 {CPU} 200", "analysis", "=== T282 COMPLETE full zzo ( lm_zzovs_s16b4 lm_zzovso_s16b4) ==="]
        pos = [log.find(s) for s in steps]
        self.assertNotIn(-1, pos, [s for s, p in zip(steps, pos) if p < 0] + [log[-2500:]]); self.assertEqual(pos, sorted(pos), list(zip(steps, pos)))
        self.assertNotIn("ABORT", log); self.assertNotIn("PENDING", log); self.assertTrue(os.path.exists(self.lg("kv_drive_guard_lm_zzovso_s16b4.csv")))
        rc, log = self.session("zzq", env={"RLKV_T282_ARMS": "so", "RLKV_T282_SCHEDULE": ""})
        self.assertEqual(rc, 0, log[-3000:]); self.assertIn(f"STUB lm_run lm_zzqvso_s16b4 SO 2000 {LINK} 200", log); self.assertNotIn("PENDING", log); self.assertNotIn("CPU-busy schedule:", log)


for _name in [n for n in dir(CB.TheWholeRunnerOnTheCpuSchedule) if n.startswith("test_")]:     # the inherited ones run in their own module
    setattr(TheWholeRunner, _name, None)


# ====================================================================================================== the launcher
class TheLauncher(unittest.TestCase):
    HOOK = "SCHED NET TWIN AND OWN RATE ACTIVE"

    def run_it(self, arms, status="BINDING", hook=HOOK, reader="def own_report\n", lib='OWN_KINDS="SO EO"\n'):
        t = read(DRIVE_LAUNCHER); i = t.index("OWN_NOTE="); seg = t[i:t.index('case " ${RLKV_T282_ARMS:-} " in *" z "*|*" j "*)', i)]
        tmp = tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup); d = tmp.name
        for sub in ("lmcache_hook", "tools/analysis", "docs/notes"):
            os.makedirs(os.path.join(d, sub))
        for path, text in (("lmcache_hook/rlkv_sched_rule.py", hook), ("tools/analysis/analyze_network_preload.py", reader), ("lib.sh", lib),
                           ("docs/notes/" + os.path.basename(NOTE), "# x\n\n**Status: %s since x**\n" % status)):
            with open(os.path.join(d, path), "w") as fh:
                fh.write(text)
        return bash('stop() { echo "STOP $1"; exit 1; }\nLIB=lib.sh\n' + seg + "echo PASSED\n", cwd=d, env={} if arms is None else {"RLKV_T282_ARMS": arms}).stdout

    def test_named_they_need_this_registration_binding_the_switch_the_arms_and_the_reader_and_no_other_session_needs_any_of_it(self):
        for arms in (None, "v d u c a", "s e", "s e w l", "p h q i"):
            self.assertEqual(self.run_it(arms, status="DRAFT", hook="", reader="", lib=""), "PASSED\n", arms)
        for arms in ("s so e eo", "so", "eo"):
            self.assertEqual(self.run_it(arms), "PASSED\n")
            self.assertIn("does not read 'Status: BINDING' -- RLKV_T282_ARMS names an arm of the host's own rate (so eo)", self.run_it(arms, status="DRAFT"))
            for kw in ({"hook": ""}, {"reader": ""}, {"lib": ""}):
                self.assertIn("STOP", self.run_it(arms, **kw), kw)

    def test_the_tree_has_what_it_asks_for_and_it_asks_before_the_launch_gate(self):
        t = read(DRIVE_LAUNCHER)
        self.assertIn(self.HOOK, read(os.path.join(REPO, "lmcache_hook", "rlkv_sched_rule.py"))); self.assertIn("\ndef own_report(", read(PE.READER))
        self.assertIn('\nOWN_KINDS="SO EO"\n', read(RUNNER)); self.assertIn("OWN_NOTE=docs/notes/" + os.path.basename(NOTE) + "\n", t)
        self.assertLess(t.index("LIB=experiments/network_tier/run_network_preload.sh"), t.index("OWN_NOTE=")); self.assertLess(t.index("OWN_NOTE="), t.index('tools/guards/chain_gate.sh "$RUNNER"'))

    def test_a_taken_name_of_any_of_its_sessions_stops_it(self):
        t = read(DRIVE_LAUNCHER); i = t.index('IFS="|" read -r -a SESSIONS'); loop = t[i:t.index("# the store emptied BEFORE the gate", i)]
        tmp = tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup); d = tmp.name
        os.makedirs(os.path.join(d, "results", "prefetch_ceiling")); os.makedirs(os.path.join(d, "logs"))
        go = lambda arms, **env: bash('stop() { echo "STOP $1"; exit 1; }\nSESSIONS_STR="zx forward|zy reverse"\n' + loop + "echo PASSED\n", cwd=d, env=dict({"RLKV_T282_ARMS": arms}, **env)).stdout  # noqa: E731
        self.assertEqual(go("s so e eo"), "PASSED\n")
        with open(os.path.join(d, "results", "prefetch_ceiling", "lm_zyveo_s16b4.json"), "w") as fh:
            fh.write("{}")
        for env in ({}, {"RLKV_T282_SCHEDULE": "cpu"}):
            self.assertIn("STOP results/prefetch_ceiling/lm_zyveo_s16b4.json exists -- the session name is taken", go("s so e eo", **env))
            self.assertEqual(go("s so", **env), "PASSED\n", "a cell the session does not name is not asked for"); self.assertEqual(go("s e", **env), "PASSED\n")


# ====================================================================================================== the effect gate
class TheEffectGate(H.TheEffectGate):
    BANNER = "RLKV: SCHED NET TWIN AND OWN RATE ACTIVE window_s=30 min_reads=2 quiet_mbps=540 -- x\n"
    ARM = "lm_zxvso_s16b4"

    def own(self, **kw):
        base = dict(checks=210, none=12, used=160, changed=150, last_mbps=115); base.update(kw)
        return "RLKV-SCHED " + " ".join(f"sched_net_own_{k}={v}" for k, v in base.items()) + "\nRLKV-PF-STATS pf_net_gate_ownq_priced=9\n"

    def judge(self, text, n=300, schedule=None):
        cwd = os.getcwd(); tmp = tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup); os.makedirs(os.path.join(tmp.name, "logs"))
        if schedule:
            with open(os.path.join(tmp.name, "logs", f"cotenant_{self.ARM}.log"), "w") as fh:
                fh.write(f"10:00:00 DRIVER START schedule={schedule} phase_reqs=200 max_gb_per_start=0\n")
        os.chdir(tmp.name)
        try:
            _v, lines = self.eg._judge(self.ARM, text, n, lmcache=True)
        finally:
            os.chdir(cwd)
        return [l for l in lines if "host's own rate" in l]

    def base(self, twin=True):
        head = self.HEAD if twin else "\n".join(l for l in self.HEAD.splitlines() if "SCHED NET TWIN ACTIVE" not in l) + "\n"
        return head + self.PF + self.sched() + self.pf()

    def test_an_arm_that_used_it_passes_and_says_how_often(self):
        lines = self.judge(self.base() + self.BANNER + self.own(), schedule=CPU)
        self.assertFalse([l for l in lines if "FAIL" in l], lines)
        self.assertTrue(self.has(lines, "PASS", "the host's own rate rides on the twin's banner"), lines)
        self.assertTrue(self.has(lines, "PASS", "the host's own rate: 210 remote part(s) priced while the path read quiet, 160 of them at the host's own rate (last 115 MB/s), 12 without a "
                                                "fresh one; the choice changed 150 time(s); decision 2's gate priced 9 arrival(s) at it"), lines)

    def test_never_used_fails_at_the_end_of_a_run_with_cpu_busy_phases_only(self):
        text = self.base() + self.BANNER + self.own(used=0, changed=0)
        for sched in (CPU, "q,c,q"):
            self.assertTrue(self.has(self.judge(text, schedule=sched), "NOTE", "judged at the end of the arm (its schedule has CPU-busy phases)"))
            self.assertTrue(self.has(self.judge(text + self.END, n=2000, schedule=sched), "FAIL", "the arm is its control under the own rate's name"))
        for sched in (LINK, None):
            lines = self.judge(text + self.END, n=2000, schedule=sched)
            self.assertFalse([l for l in lines if "FAIL" in l], lines); self.assertTrue(self.has(lines, "NOTE", "none in a run without CPU-busy phases, as expected"), lines)

    def test_its_counters_must_be_in_the_stats_line_and_it_is_not_judged_before_300_requests(self):
        self.assertTrue(self.has(self.judge(self.base() + self.BANNER), "FAIL", "the counters of the host's own rate (sched_net_own_checks, sched_net_own_used) are not in the stats line"))
        self.assertEqual([l for l in self.judge(self.base() + self.BANNER + self.own(used=0), n=120) if "priced while" in l], [])

    def test_not_active_without_the_twin_and_a_use_without_the_banner_fail(self):
        self.assertTrue(self.has(self.judge(self.base() + "RLKV: SCHED NET TWIN AND OWN RATE NOT ACTIVE -- x\n"), "FAIL", "the host's own rate is NOT ACTIVE"))
        self.assertTrue(self.has(self.judge(self.base(twin=False) + self.BANNER + self.own()), "FAIL", "the host's own rate rides on the twin's banner"))
        self.assertTrue(self.has(self.judge(self.base() + self.own()), "FAIL", "an arm without the banner of the host's own rate shows sched_net_own_used=160"))

    def test_an_arm_without_it_is_judged_as_before(self):
        self.assertEqual(self.judge(self.base()), [])

    def test_the_schedule_is_read_from_the_drivers_own_line(self):
        self.assertFalse(self.eg.cpu_busy_phases("lm_zx_no_such_arm_s16b4"))


for _name in [n for n in dir(H.TheEffectGate) if n.startswith("test_")]:       # the inherited ones run in their own module
    setattr(TheEffectGate, _name, None)


# ====================================================================================================== the reader
class TheReader(unittest.TestCase):
    def setUp(self):
        self.t = CB.Tree(self)

    def arm(self, prefix, k, gain=None, schedule=CPU):
        """One arm of 2,000 requests; gain {letter: seconds}; every 10th request a hit with 13 remote chunks. In a CPU-busy phase (c, x)
        the arms with the own rate recompute it (two in three at the own rate); the others load it: predicted 0.45 s, measured 2.5 on
        the slower worker."""
        name = R.arm_name(prefix, k); letters = schedule.split(","); self.t.cot(name, schedule, 200, [])
        self.t.ttft(name, [12.0 + (i % 11) * 0.2 + (gain or {}).get(letters[i // 200], 0.0) + (0.05 if (i * 7) % 3 else -0.05) for i in range(2000)])
        own = k in R.OWN_NEW; L = []
        for j, i in enumerate(range(0, 2000, 10)):
            rid = f"cmpl-rlkv{i:06d}-0-abcd"; busy = letters[i // 200] in "cx"; q = 0 if letters[i // 200] == "t" else 1
            used = own and busy and j % 3 < 2; cls = "recompute" if (used or q == 0) else "all"; t = 450 if cls == "all" else 0
            note = (f" own_mbps={115 if used else 560}" + (" own_used=1 own_was=all" if used else "")) if own and q else ""
            L.append(f"{EC} RLKV-DEC req={rid} L=6761 gpu=0 hits=3328 hC=0 hS=13 p_us=360 rC_mbps=0 rS_mbps=540 waitS_ms=0 cut=3328 class={cls} tie=0 t_load_ms={t} t_rec_ms=0 "
                     f"rtt_us=6000 rule_us=1 devq={q} twin={1 - q}{note} pf=1 admit_ms=9000")
            L.append(f"{EC} RLKV-PF-NET-FIT req={rid} k=40 pred_ms=20000 q={q} rate_mbps=115 src={'ownq' if used else ('quiet' if q else 'own')} backlog_mb=0 chunk_mb=16.0 rank=1 books=2")
            if cls == "all":
                for w, ms in ((W0, 2500.0 if busy else 600.0), (W1, 1700.0 if busy else 500.0)):
                    L.append(f"{w} [req_id={rid}] Retrieved 3328 out of 3328 required tokens (from 3328 total tokens). size: 0.2 GB, cost {ms} ms, throughput: 1.0 GB/s")
        if own:
            L.append(f"{EC} RLKV-SCHED sched_net_own_checks=180 sched_net_own_none=2 sched_net_own_used=54 sched_net_own_changed=54 sched_net_own_last_mbps=115")
            L.append(f"{EC} RLKV-PF-STATS pf_net_gate_ownq_priced=54" + (" pf_net_tail_on=1 pf_net_tail_queued=9" if k == "eo" else ""))
        with open(os.path.join(self.t.root, "logs", f"serve_lmcache_{name}.log"), "w") as fh:
            fh.write("\n".join(L) + "\n")

    def report(self, *prefixes, n=200):
        buf = io.StringIO(); r = R.port_report(list(prefixes), root=self.t.root, out=lambda s: buf.write(s + "\n"), n=n)
        return buf.getvalue(), r

    def session(self, prefix="lm_zx", so=None, eo=None, schedule=CPU):
        for k, g in (("s", None), ("so", so), ("e", None), ("eo", eo)):
            self.arm(prefix, k, g, schedule)

    def test_the_four_differences_by_phase_type_the_two_cpu_types_together_and_the_bar(self):
        self.session(so={"c": -4.0, "x": -2.0}, eo={"c": -4.0, "x": -2.0, "q": -0.5})
        text, r = self.report("lm_zx"); rows = r["own_rate"]["readings"]
        self.assertEqual(list(rows), ["q", "t", "c", "x", "cx", "whole"])
        d = lambda key, name: round(rows[key]["readings"][name]["d"][0], 3)  # noqa: E731
        self.assertEqual((d("c", "so_s"), d("x", "so_s"), d("cx", "so_s"), d("whole", "so_s"), d("q", "so_s"), d("whole", "eo_so"), d("whole", "e_s")), (-4.0, -2.0, -3.0, -1.2, 0.0, -0.25, 0.0))
        self.assertEqual(rows["cx"]["readings"]["so_s"]["d"][2], 800); self.assertEqual(rows["cx"]["readings"]["so_s"]["verdict"], "HELPS")
        self.assertEqual(r["own_rate"]["claims"], {"so_s": {"whole": True, "cx": True}, "eo_e": {"whole": True, "cx": True}})
        self.assertIn("  CPU busy + link + CPU: s ", text); self.assertIn("so - s -3.00", text)
        self.assertRegex(text, r'the claim "the host\'s own rate helps", always preload, the CPU-busy and the link \+ CPU phases: STANDS \(so - s -3\.00 \+- \d\.\d\d, the bar -\d\.\d\d s; ONE session so far')
        self.session(so={"c": 1.0}, eo=None); _t, r = self.report("lm_zx")
        self.assertEqual(r["own_rate"]["claims"]["so_s"], {"whole": False, "cx": False})

    def test_two_sessions_must_agree_in_sign(self):
        self.session("lm_zx", so={"c": -9.0, "x": -9.0}); self.session("lm_zy", so={"c": 1.0, "x": 1.0})
        text, r = self.report("lm_zx", "lm_zy")
        self.assertFalse(r["own_rate"]["claims"]["so_s"]["cx"]); self.assertIn("the sessions DISAGREE in sign", text)

    def test_the_mechanism_the_hits_with_a_remote_part_and_the_loads_predicted_against_measured_time(self):
        self.session()
        text, r = self.report("lm_zx"); m = r["own_rate"]["mechanism"]["lm_zx"]
        s, so = m["s"]["phases"]["cx"], m["so"]["phases"]["cx"]
        self.assertEqual((s["hits"], s["loaded"], s["recompute"], s["quiet"], s["own_used"], s["own_was"]), (80, 80, 0, 80, 0, {}))
        self.assertEqual((so["hits"], so["loaded"], so["recompute"], so["own_used"], so["own_was"]), (80, 26, 54, 54, {"all -> recompute": 54}))
        self.assertEqual((set(s["predicted_ms"]), set(s["measured_ms"]), set(s["recompute_ms"])), ({450}, {2500.0}, {13 * 256 * 0.36}))
        self.assertEqual((so["fit_src"], s["fit_src"]), ({"ownq": 54, "quiet": 26}, {"quiet": 80}))
        self.assertEqual((m["so"]["phases"]["t"]["recompute"], m["so"]["phases"]["q"]["loaded"]), (20, 100))
        self.assertEqual(m["so"]["counters"], {"checks": 180, "none": 2, "used": 54, "changed": 54, "set": True, "fit": 54}); self.assertFalse(m["s"]["counters"]["set"])
        self.assertIn("    so lm_zx the own rate: 180 remote part(s) priced while the path read quiet, 54 at the host's own rate (2 without a fresh one), the choice another than the quiet "
                      "price's 54 time(s); decision 2 priced 54 arrival(s) at it\n", text)
        self.assertIn("    so lm_zx CPU busy + link + CPU: hits with a remote part 80: loaded 26, the remote part recomputed 54 (the CPU part loaded 0), probes 0; priced while the path read "
                      "quiet 80, at the host's own rate 54 (all -> recompute 54); the loaded ones (26 timed), median: predicted 0.45 s (mean 0.45, p90 0.45), measured 2.50 s (mean 2.50, "
                      "p90 2.50), recomputing their remote part 1.20 s (mean 1.20, p90 1.20); decision 2's rate: ownq 54, quiet 26\n", text)
        self.assertIn("tail", m["eo"]["path"]); self.assertEqual(m["eo"]["path"]["tail"]["queued"], 9); self.assertNotIn("UNEXPECTED", text)

    def test_an_arm_that_should_carry_it_and_does_not_and_one_that_should_not_are_said(self):
        self.session()
        with open(os.path.join(self.t.root, "logs", "serve_lmcache_lm_zxvs_s16b4.log"), "a") as fh:
            fh.write(f"{EC} RLKV-SCHED sched_net_own_checks=1\n")
        path = os.path.join(self.t.root, "logs", "serve_lmcache_lm_zxvso_s16b4.log"); t = read(path)
        with open(path, "w") as fh:
            fh.write(t.replace("sched_net_own_", "sched_x_"))
        text, _r = self.report("lm_zx")
        self.assertIn("UNEXPECTED: this arm must not carry the switch", text); self.assertIn("    so lm_zx NO OWN RATE in this arm's log -- it should carry one", text)

    def test_the_default_schedule_has_no_cpu_types(self):
        self.session(schedule=LINK); _t, r = self.report("lm_zx")
        self.assertEqual(list(r["own_rate"]["readings"]), ["q", "t", "o", "whole"]); self.assertEqual(list(r["own_rate"]["claims"]["so_s"]), ["whole"])

    def test_a_session_without_the_two_arms_prints_what_it_printed_before(self):
        self.arm("lm_zx", "s"); self.arm("lm_zx", "e", {"x": -2.0})
        text, r = self.report("lm_zx")
        self.assertNotIn("own_rate", r); self.assertNotIn("T289", text); self.assertNotIn("own rate", text); self.assertIsNone(R.own_session(["lm_zx"], root=self.t.root))
        real = R.own_report; R.own_report = lambda *a, **k: None
        try:
            self.assertEqual(self.report("lm_zx")[0], text)
        finally:
            R.own_report = real

    def test_everything_above_its_section_is_the_session_without_it(self):
        self.arm("lm_zx", "s"); self.arm("lm_zx", "e", {"x": -2.0}); before, r0 = self.report("lm_zx")
        self.arm("lm_zx", "so"); self.arm("lm_zx", "eo"); after, r1 = self.report("lm_zx")
        self.assertTrue(after.startswith(before)); self.assertIn("\nT289 the twin and the host's own rate, session(s) lm_zx: ", after)
        self.assertEqual({k: v for k, v in r1.items() if k != "own_rate"}, r0)

    def test_the_older_readings_know_nothing_of_the_new_arms(self):
        for k in R.OWN_NEW:
            self.assertNotIn(k, R.ALL_ARMS + R.FIT_ARMS + R.FIT_BASE + R.ROOM_ARMS + R.ROOM_BASE + R.PORT_ARMS + R.PORT_BASE)


# ====================================================================================================== the documents
class TheDocuments(unittest.TestCase):
    def test_the_registration_is_a_draft_or_binding_with_its_case_arms_session_readings_and_limits(self):
        t = read(NOTE); head = "\n".join(t.split("\n", 5)[:5])
        self.assertTrue("Status: DRAFT" in head or "Status: BINDING" in head, head[:200])
        for needle in ("T289", "## 1. The question", "## 2. The case", "## 3. What changes", "## 4. Arms", "## 5. The session", "## 6. Readings", "## 7. Checks", "## 8. Limits", "| **so** |",
                       "| **eo** |", "so - s", "eo - e", "eo - so", "e - s", "fails if", "-2 SE", 'RLKV_T282_ARMS="s so e eo"', "RLKV_T282_SCHEDULE=cpu", "lm_wd1", "--port-session",
                       "RLKV_SCHED_NET_TWIN_OWN=1", "FASTEST read", "Expected, written before the run", "chosen on the logs"):
            self.assertIn(needle, t, needle)
        self.assertNotRegex(t.lower(), r"falsif")
        for word in ("wear", "health", "tbw", "worn"):
            self.assertNotIn(word, t.lower(), word)

    def test_the_notes_numbers_are_the_codes(self):
        t = read(NOTE); rule = read(os.path.join(REPO, "lmcache_hook", "rlkv_sched_rule.py"))
        self.assertIn('os.environ.get("RLKV_SCHED_NET_TWIN_OWN_WINDOW_S", "30")', rule); self.assertIn("ended in the last 30 s (`RLKV_SCHED_NET_TWIN_OWN_WINDOW_S`), at least two of", t)
        self.assertIn("calibrated 540 MB/s", t); self.assertIn("q t q c q x q c q x", t)

    def test_the_maps_name_it_and_the_file_names_carry_no_number_of_a_task(self):
        rd = read(os.path.join(NT, "README.md")); cfg = read(os.path.join(REPO, "config", "README.md")); names = read(os.path.join(REPO, "docs", "NAMES.md"))
        self.assertIn("## The twin and the host's own rate (T289)", rd); self.assertIn('RLKV_T282_ARMS="s so e eo"', rd)
        self.assertIn("| `RLKV_SCHED_NET_TWIN_OWN=1` (+ `RLKV_SCHED_NET_TWIN_OWN_WINDOW_S` 30) | **under construction (T289", cfg)
        self.assertIn("RLKV_SCHED_NET_TWIN_OWN=1", read(os.path.join(REPO, "lmcache_hook", "README.md")))
        self.assertIn("T289", read(os.path.join(REPO, "experiments", "README.md")))
        for path in (NOTE, __file__, os.path.join(REPO, "tests", "test_network_twin_and_own_rate.py")):
            self.assertTrue(os.path.exists(path), path); self.assertNotRegex(os.path.basename(path), r"(?i)(t\d{3}|step\d|slide\d|stage\d)")
            self.assertIn("| `%s` | T289 |" % os.path.relpath(path, REPO), names)

    def test_no_reader_call_here_uses_a_session_a_run_banks(self):
        self.assertNotRegex(read(__file__), r'(report|arm|session|arm_name)\(\[?"lm_[a-y]')


if __name__ == "__main__":
    unittest.main()
