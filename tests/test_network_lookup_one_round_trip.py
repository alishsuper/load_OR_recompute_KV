"""T284 (12-10), the experiment: the lookup on the remote tier in one round trip -- arms p, q and r in stage 3's and stage 4's
runners (experiments/network_tier/run_network_preload.sh, run_network_cache_on_a_drive.sh), their preflight and the server check,
the effect gate's checks, the reader (tools/analysis/analyze_network_preload.py) and the documents. The hook's and the server's
side is tests/test_rlkv_net_lookup.py.

Pinned here, and why:
  * THE ARMS: p is u plus the lookup's switch and nothing else, q is c plus the same, r is p plus the skip and the gate's two
    settings; the admission-time switch rides in all three only when asked for; no arm that existed before carries a variable of
    the lookup; the arms are in a session's list only when named, the list without them is the one it was, and a named order
    puts each pair side by side;
  * THE PREFLIGHT (the runner's own block, on the real hook, no engine): p, q and r announce the banners of the arm each extends
    plus the lookup's, and none a NOT ACTIVE banner;
  * THE SERVER CHECK: a cell whose lookups use the batched query is not started against a cache server that does not answer it;
  * THE EFFECT GATE (keyed on the banners): batched lookups must have happened and the fallbacks must be reported; none batched
    fails at once, more fallbacks than batched lookups fails at the arm's end; the skip must have been consulted; NOT ACTIVE fails;
    an arm without the banners is judged exactly as before;
  * THE READER: p - u, q - c and r - p with the usual words; the arrival lookup's cost per arm and phase type from the scheduler's
    own line (the same measure in every arm); the batched exchange's and the skip's counters; each arm's busy phases beside the
    host's share of the link; and a session WITHOUT the three arms prints what it printed before, to the character.
Nothing here starts an engine, touches a GPU, a namespace or the live cache server. Session names in every reader call are ones no
run banks (lm_zx / lm_zy): this module must stay green after the task's own run."""
import io
import json
import os
import re
import subprocess
import sys
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools")); sys.path.insert(0, os.path.join(REPO, "tests"))
import _paths  # noqa: E402,F401
import analyze_network_preload as R  # noqa: E402
import test_network_preload_experiment as PE  # noqa: E402
import test_network_preload_hook as H  # noqa: E402

NT = os.path.join(REPO, "experiments", "network_tier")
RUNNER, DRIVE_RUNNER = PE.RUNNER, os.path.join(NT, "run_network_cache_on_a_drive.sh")
NOTE = os.path.join(REPO, "docs", "notes", "network_lookup_one_round_trip_2026-12-10.md")
CLEAN_ENV = PE.CLEAN_ENV
read = PE.read
HAVE_LM = os.path.exists(os.path.join(REPO, ".venv_lmcache", "bin", "python3"))
BL = "RLKV_PREFETCH_NET_BATCH_LOOKUP=1"
SB = "RLKV_SCHED_NET_BATCH_LOOKUP=1"
SKIP = {"RLKV_PREFETCH_NET_LOOKUP_SKIP=1", "RLKV_PREFETCH_FIT_FRAC=0.8", "RLKV_PREFETCH_RATE_WINDOW_S=60"}
EC, W0, W1 = "(EngineCore pid=1)", "(Worker_TP0 pid=2)", "(Worker_TP1 pid=3)"


def bash(script, env=None, cwd=None, timeout=120):
    return subprocess.run(["bash", "-c", script], capture_output=True, text=True, cwd=cwd, timeout=timeout, env=dict(CLEAN_ENV, **(env or {})))


# ====================================================================================================== the arms
class TheArms(unittest.TestCase):
    def envs(self, extra=None):
        e = PE.TheRunnersArms("test_the_control_is_stage_twos_arm_t_word_for_word").envs(kinds=("T", "U", "V", "B", "C", "D", "K", "N", "A", "P", "Q", "R", "Y"), extra=extra)
        self.assertEqual(len(e), 13)
        return {k: set(v) for k, v in e.items()}

    def retwin(self, env, a, b):
        """Arm a's environment with its twin file named as arm b's (the file is named after the arm)."""
        return {x.replace(f"lm_zzv{a}_s16b4", f"lm_zzv{b}_s16b4") for x in env}

    def test_p_is_u_and_q_is_c_plus_the_lookups_switch_and_r_is_p_plus_the_skip(self):
        e = self.envs()
        self.assertEqual(e["P"] - self.retwin(e["U"], "U", "P"), {BL}); self.assertEqual(self.retwin(e["U"], "U", "P") - e["P"], set())
        self.assertEqual(e["Q"] - e["C"], {BL}); self.assertEqual(e["C"] - e["Q"], set())
        self.assertEqual(e["R"] - self.retwin(e["P"], "P", "R"), SKIP); self.assertEqual(self.retwin(e["P"], "P", "R") - e["R"], set())
        self.assertEqual(e["Y"] - self.retwin(e["V"], "V", "Y"), {BL}, "y is v plus the lookup's switch and nothing else")
        self.assertEqual(self.retwin(e["V"], "V", "Y") - e["Y"], set())
        for k in "PQRY":
            self.assertEqual(len(e[k]), len({x.split("=", 1)[0] for x in e[k]}), f"{k}: a variable is set twice")
            self.assertNotIn(SB, e[k], "the admission-time lookup's switch is in no arm unless asked for")
        self.assertFalse([x for x in e["Q"] if "NET_TWIN" in x or "NET_DEV" in x], "q reads no twin and no port")

    def test_no_arm_that_existed_before_carries_a_variable_of_the_lookup(self):
        for extra in (None, {"RLKV_T281_SCHED_BATCH": "1"}):
            e = self.envs(extra)
            for k in "TUVBCDKNA":
                self.assertFalse([x for x in e[k] if "BATCH_LOOKUP" in x or "LOOKUP_SKIP" in x], k)

    def test_the_admission_time_switch_rides_in_all_three_only_when_asked_for(self):
        off, on = self.envs(), self.envs({"RLKV_T281_SCHED_BATCH": "1"})
        for k in "PQRY":
            self.assertEqual(on[k] - off[k], {SB}, k); self.assertEqual(off[k] - on[k], set(), k)
        t = read(RUNNER)
        self.assertIn('case "$SCHED_BATCH" in 0|1) ;; *) say "ABORT: RLKV_T281_SCHED_BATCH must be 0 or 1', t)
        d = read(DRIVE_RUNNER)
        self.assertIn("RLKV_T281_SCHED_BATCH=${RLKV_T282_BATCH_AT_ADMISSION:-0}", d); self.assertIn("unset RLKV_T281_LOOKUP_ARMS RLKV_T281_ONLY_ARMS", d)
        self.assertLess(d.index("RLKV_T281_SCHED_BATCH=${RLKV_T282_BATCH_AT_ADMISSION:-0}"), d.index(". <(library)"))

    def test_the_arms_and_their_checks_are_in_the_part_the_drive_runner_loads(self):
        t = read(RUNNER); cut = t.index('\nif [ "$MODE" = pilot ]; then\n  NREQ=')
        for needle in ('P) echo "$ENV_T RLKV_SCHED_NET_TWIN=$(twin_file "$2") $PF_ENV $LOOKUP_ENV $REMOTE_ENV";;', 'Q) echo "$ENV_B $PF_ENV $LOOKUP_ENV $REMOTE_ENV";;',
                       'R) echo "$ENV_T RLKV_SCHED_NET_TWIN=$(twin_file "$2") $PF_ENV $LOOKUP_ENV $SKIP_ENV $REMOTE_ENV";;', "\nlookup_server_ok() {",
                       "for K in P Q R Y; do", 'DIFF_UP=$(comm -3', 'DIFF_CQ=$(comm -3', 'DIFF_PR=$(comm -3', 'DIFF_VY=$(comm -3',
                       'Y) echo "$ENV_T RLKV_SCHED_NET_TWIN=$(twin_file "$2") $PF_ENV RLKV_PREFETCH_NET_TWIN_GATE=deadline $GATE_ENV $LOOKUP_ENV $REMOTE_ENV";;'):
            self.assertIn(needle, t); self.assertLess(t.index(needle), cut, needle)
        self.assertLess(t.index("\nlookup_server_ok() {"), t.index("\nhard_teardown() {"), "stage 2's shared block stays line for line")

    # ---- the lists
    def stage3_list(self, env, mode="full"):
        t = read(RUNNER)
        seg = t[t.index("# T284 (12-10): the lookup's arms, only when named"):t.index('[ "$ORDER" = reverse ]')]
        full = ('LIST="${LMP}vt_s16b4|T ${LMP}vu_s16b4|U ${LMP}vv_s16b4|V ${LMP}vb_s16b4|B ${LMP}vc_s16b4|C ${LMP}vd_s16b4|D ${LMP}vn_s16b4|N ${LMP}va_s16b4|A"'
                if mode == "full" else 'LIST="${LMP}vt_s16b4|T ${LMP}vu_s16b4|U ${LMP}vv_s16b4|V ${LMP}vb_s16b4|B"')
        return bash('say() { echo "SAY $*"; }\nLMP=lm_zx\n' + full + "\n" + seg + 'echo "LIST=$LIST"\n', env=env).stdout

    def test_stage_threes_list_is_the_one_it_was_unless_the_arms_are_named(self):
        self.assertIn("LIST=lm_zxvt_s16b4|T lm_zxvu_s16b4|U lm_zxvv_s16b4|V lm_zxvb_s16b4|B lm_zxvc_s16b4|C lm_zxvd_s16b4|D lm_zxvn_s16b4|N lm_zxva_s16b4|A\n",
                      self.stage3_list({}))
        out = self.stage3_list({"RLKV_T281_LOOKUP_ARMS": "p q r y"})
        self.assertTrue(out.strip().endswith("lm_zxva_s16b4|A lm_zxvp_s16b4|P lm_zxvq_s16b4|Q lm_zxvr_s16b4|R lm_zxvy_s16b4|Y"), out)
        self.assertIn("LIST=lm_zxvt_s16b4|T lm_zxvu_s16b4|U lm_zxvv_s16b4|V lm_zxvb_s16b4|B lm_zxvp_s16b4|P\n", self.stage3_list({"RLKV_T281_LOOKUP_ARMS": "p"}, "pilot"))
        self.assertIn("ABORT: RLKV_T281_LOOKUP_ARMS takes the letters p q r y, not 'u'", self.stage3_list({"RLKV_T281_LOOKUP_ARMS": "p u"}))

    def test_only_arms_keeps_the_named_cells_in_the_named_order(self):
        out = self.stage3_list({"RLKV_T281_LOOKUP_ARMS": "p q r", "RLKV_T281_ONLY_ARMS": "u p c q r"})
        self.assertIn("LIST=lm_zxvu_s16b4|U lm_zxvp_s16b4|P lm_zxvc_s16b4|C lm_zxvq_s16b4|Q lm_zxvr_s16b4|R\n", out)
        self.assertIn("LIST=lm_zxvu_s16b4|U lm_zxvp_s16b4|P\n", self.stage3_list({"RLKV_T281_LOOKUP_ARMS": "p", "RLKV_T281_ONLY_ARMS": "u p u"}, "pilot"))
        out = self.stage3_list({"RLKV_T281_ONLY_ARMS": "u p"})
        self.assertIn("ABORT: RLKV_T281_ONLY_ARMS names 'p', which is not a cell of this session's list", out); self.assertNotIn("LIST=", out)

    def stage4_list(self, env, pilot=False):
        t = read(DRIVE_RUNNER)
        seg = t[t.index("T282_ARMS=${RLKV_T282_ARMS:-v d u c a}"):t.index('[ "$ORDER" = reverse ]')]
        pre = ('say() { echo "SAY $*"; }\nLMP=lm_zx\n' + ('DMODE=pilot\nLIST="${LMP}vu_s16b4|U"\n' if pilot else
               'DMODE=full\nLIST="${LMP}vv_s16b4|V ${LMP}vd_s16b4|D ${LMP}vu_s16b4|U ${LMP}vc_s16b4|C ${LMP}va_s16b4|A"\n'))
        return bash(pre + seg + 'echo "LIST=$LIST"\n', env=env).stdout

    def test_stage_fours_list_is_the_one_it_was_unless_the_arms_are_named(self):
        self.assertIn("LIST=lm_zxvv_s16b4|V lm_zxvd_s16b4|D lm_zxvu_s16b4|U lm_zxvc_s16b4|C lm_zxva_s16b4|A\n", self.stage4_list({}))
        self.assertIn("LIST=lm_zxvu_s16b4|U\n", self.stage4_list({}, pilot=True))
        out = self.stage4_list({"RLKV_T282_ARMS": "u c", "RLKV_T282_LOOKUP_ARMS": "p q r"})
        self.assertIn("LIST=lm_zxvu_s16b4|U lm_zxvc_s16b4|C lm_zxvp_s16b4|P lm_zxvq_s16b4|Q lm_zxvr_s16b4|R\n", out)
        out = self.stage4_list({"RLKV_T282_ARMS": "u c", "RLKV_T282_LOOKUP_ARMS": "p q r", "RLKV_T282_ARM_ORDER": "u p c q r"})
        self.assertIn("LIST=lm_zxvu_s16b4|U lm_zxvp_s16b4|P lm_zxvc_s16b4|C lm_zxvq_s16b4|Q lm_zxvr_s16b4|R\n", out)
        self.assertIn("LIST=lm_zxvu_s16b4|U lm_zxvp_s16b4|P\n", self.stage4_list({"RLKV_T282_LOOKUP_ARMS": "p"}, pilot=True))
        self.assertIn("ABORT: RLKV_T282_LOOKUP_ARMS takes the letters p q r y, not 'a'", self.stage4_list({"RLKV_T282_LOOKUP_ARMS": "a"}))

    def test_stage_fours_own_arm_option_takes_the_lookups_letters_and_runs_them_in_the_order_named(self):
        self.assertIn("LIST=lm_zxvp_s16b4|P lm_zxvy_s16b4|Y lm_zxvq_s16b4|Q\n", self.stage4_list({"RLKV_T282_ARMS": "p y q"}))
        self.assertIn("LIST=lm_zxvu_s16b4|U lm_zxvp_s16b4|P lm_zxvv_s16b4|V lm_zxvy_s16b4|Y\n", self.stage4_list({"RLKV_T282_ARMS": "u p v y"}))
        self.assertIn("LIST=lm_zxvy_s16b4|Y lm_zxvv_s16b4|V\n", self.stage4_list({"RLKV_T282_ARMS": "y v"}), "the order named, not the list's")
        self.assertIn("LIST=lm_zxvp_s16b4|P\n", self.stage4_list({"RLKV_T282_ARMS": "p"}, pilot=True))
        self.assertIn("LIST=lm_zxvu_s16b4|U lm_zxvp_s16b4|P\n", self.stage4_list({"RLKV_T282_ARMS": "u p"}, pilot=True))
        self.assertIn("ABORT: RLKV_T282_ARMS takes the letters v d u c a, not 't'", self.stage4_list({"RLKV_T282_ARMS": "p t"}))
        self.assertIn("LIST=lm_zxvu_s16b4|U lm_zxvc_s16b4|C lm_zxva_s16b4|A\n", self.stage4_list({"RLKV_T282_ARMS": "a c u"}), "without a lookup letter: the list's own order, as before")
        out = self.stage4_list({"RLKV_T282_ARMS": "u c", "RLKV_T282_LOOKUP_ARMS": "p q", "RLKV_T282_ARM_ORDER": "u p c"})
        self.assertIn("ABORT: RLKV_T282_ARM_ORDER must name every cell of this session once", out); self.assertNotIn("LIST=", out)
        out = self.stage4_list({"RLKV_T282_ARMS": "u c", "RLKV_T282_ARM_ORDER": "u p c"})
        self.assertIn("ABORT: RLKV_T282_ARM_ORDER names 'p', which is not a cell of this session", out)

    # ---- the server check
    def test_a_cell_of_the_lookup_is_not_started_against_a_server_without_the_query(self):
        t = read(RUNNER)
        fn = t[t.index("\nlookup_server_ok() {") + 1:]; fn = fn[:fn.index("\n}\n") + 3]
        import tempfile
        tmp = tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup); calls = os.path.join(tmp.name, "calls")
        asked = lambda: (open(calls).read() if os.path.exists(calls) else "")  # noqa: E731
        pre = ('say() { echo "SAY $*"; }\nLOG=/dev/null; KV_HOST=10.78.0.2; KV_CTL=65433\nctl() { echo "CTL $1" >> %s; return ${CTL_RC:-0}; }\n' % calls)
        for kind in "TUVBCDKNA":
            r = bash(pre + fn + f"lookup_server_ok lm_zxv{kind.lower()}_s16b4 {kind}; echo rc=$?\n", env={"CTL_RC": "1"})
            self.assertIn("rc=0", r.stdout, kind); self.assertEqual(asked(), "", "an arm without the lookup never asks")
        for kind in "PQRY":
            r = bash(pre + fn + f"lookup_server_ok lm_zxv{kind.lower()}_s16b4 {kind}; echo rc=$?\n")
            self.assertIn("rc=0", r.stdout, kind); self.assertIn("CTL exists", asked())
            r = bash(pre + fn + f"lookup_server_ok lm_zxv{kind.lower()}_s16b4 {kind}; echo rc=$?\n", env={"CTL_RC": "1"})
            self.assertIn("rc=1", r.stdout, kind)
            self.assertIn(f"SAY ABORT lm_zxv{kind.lower()}_s16b4: the KV server at 10.78.0.2:65433 does not answer the batched existence query", r.stdout)
            self.assertIn("setup_twin_topology.sh cache-server", r.stdout)
        self.assertIn('  lookup_server_ok "$ARM" "$KIND" || continue', t)
        self.assertLess(t.index('  lookup_server_ok "$ARM" "$KIND" || continue'), t.index('  lm_run "$ARM" "$KIND" "$NREQ" "$SCHEDULE" "$PH"; ARMS="$ARMS $ARM"'))

    def test_on_the_drive_the_session_stops_with_an_alert(self):
        d = read(DRIVE_RUNNER); cell = d[d.index("\nrun_cell() {"):]; cell = cell[:cell.index("\n}\n")]
        line = [ln for ln in cell.splitlines() if 'case "$2" in P|Q|R|Y) ctl exists' in ln]
        self.assertEqual(len(line), 1)
        self.assertLess(cell.index('case "$2" in P|Q|R|Y) ctl exists'), cell.index("tools/guards/kv_drive_guard.py"), "asked before the guard and the engine")
        pre = ('LOG=/dev/null; SETUP_DISK="the user runs: X"\nalert() { echo "ALERT $2: $1"; }\nctl() { return ${CTL_RC:-0}; }\n'
               'f() { local ARM=$1\n' + line[0] + '\necho WENT-ON; }\n')
        self.assertIn("WENT-ON", bash(pre + "f lm_zxvp_s16b4 P\n").stdout)
        self.assertIn("WENT-ON", bash(pre + "f lm_zxvu_s16b4 U\n", env={"CTL_RC": "1"}).stdout)
        r = bash(pre + "f lm_zxvq_s16b4 Q; echo rc=$?\n", env={"CTL_RC": "1"})
        self.assertIn("ALERT NO_BATCHED_QUERY: the cache server does not answer the batched existence query lm_zxvq_s16b4 needs", r.stdout)
        self.assertIn("rc=3", r.stdout); self.assertNotIn("WENT-ON", r.stdout)

    # ---- the preflight on the real hook
    def preflight(self, env=None):
        t = read(RUNNER)
        body = t[t.index("KV_HOST=10.78.0.2"):t.index("arm_env()")]
        defs = "\n".join(ln for ln in body.splitlines() if (re.match(r"^[A-Z_]+=", ln) and "$(" not in ln) or ln.startswith("twin_file()"))
        fns = t[t.index("arm_env()"):t.index("PRE_OK=1\nfor K in T U V B C D K N A; do")]              # arm_env, banners, remote_of, has
        mine = t[t.index("# added 12-10 (T284): no arm above carries a variable of the lookup"):t.index('[ "$PRE_OK" = 1 ] || { say "ABORT: the treatment preflight FAILED')]
        snippet = 'say() { echo "SAY $*"; }\n' + defs + "\n" + fns + "\nPRE_OK=1\n" + mine + '\necho "PRE_OK=$PRE_OK"\n'
        r = bash(snippet, env=env, cwd=REPO, timeout=900)
        self.assertEqual(r.returncode, 0, r.stdout[-2000:] + r.stderr[-800:])
        return r.stdout

    @unittest.skipUnless(HAVE_LM, "no lmcache venv")
    def test_the_real_preflight_passes_for_p_q_and_r_on_the_hook_as_it_is(self):
        said = self.preflight()
        self.assertIn("PRE_OK=1", said, said[-3000:])
        for k, want in (("P", "1 1 1 1 1 1 0 0 1 0 0"), ("Q", "1 0 0 1 1 1 0 0 1 1 0"), ("R", "1 1 1 1 1 1 0 0 1 0 0"), ("Y", "1 1 1 1 1 1 1 0 1 0 0")):
            line = [ln for ln in said.splitlines() if ln.startswith(f"SAY   preflight {k}: the banners of the arm it extends")]
            self.assertEqual(len(line), 1, said[-2000:])
            self.assertIn(f"want '{want}' got '{want}'; banners that must be absent: 0; the lookup's banners '{'1 0 1' if k == 'R' else '1 0 0'}'", line[0])
            self.assertIn("LMCache config = lm://10.78.0.2:65432 None ", line[0])
        self.assertNotIn("differ in", said); self.assertNotIn("carries a", said); self.assertNotIn("the lookup's banners (arrival in one exchange", said)

    @unittest.skipUnless(HAVE_LM, "no lmcache venv")
    def test_with_the_admission_time_switch_asked_for_all_three_announce_it(self):
        said = self.preflight({"RLKV_T281_SCHED_BATCH": "1"})
        self.assertIn("PRE_OK=1", said, said[-3000:])
        for k in "PQRY":
            line = [ln for ln in said.splitlines() if ln.startswith(f"SAY   preflight {k}: the banners of the arm it extends")][0]
            self.assertIn(f"the lookup's banners '{'1 1 1' if k == 'R' else '1 1 0'}'", line)


# ====================================================================================================== the effect gate
class TheEffectGate(H.TheEffectGate):
    BATCH = "RLKV: PREFETCH NET BATCH LOOKUP ACTIVE timeout_ms=300 ctl=10.78.0.2:65433 -- x\n"
    ADM = "RLKV: SCHED NET BATCH LOOKUP ACTIVE timeout_ms=300 ctl=10.78.0.2:65433 -- x\n"
    LSKIP = "RLKV: PREFETCH NET LOOKUP SKIP ACTIVE src=twin fit_frac=0.80 -- x\n"

    def bl(self, p="pf_net_bl_", **kw):
        base = dict(on=1, lookups=240, keys=3000, found=2500, hits=2400, us=96000, us_max=2400, fallbacks=0, errors=0)
        base.update(kw)
        return "RLKV-PF-STATS " + " ".join(f"{p}{k}={v}" for k, v in base.items()) + "\n"

    def judge(self, text, n=300):
        v, lines = self.eg._judge("lm_zxvp_s16b4", text, n, lmcache=True)
        return v, [l for l in lines if any(w in l for w in ("exchange", "batched", "lookup skip", "lookup's counters", "fell back"))]

    def base(self):
        return self.HEAD + self.PF + self.sched() + self.pf()

    def test_an_arm_without_the_banners_is_judged_as_before(self):
        full = lambda text: self.eg._judge("lm_zxvu_s16b4", text, 300, lmcache=True)  # noqa: E731
        v, lines = self.judge(self.base())
        self.assertEqual(lines, [], "no line of the lookup's in an arm that does not announce it")
        self.assertEqual(full(self.base()), full(self.base() + self.bl()), "counters without the banner: nothing is keyed on them")

    def test_p_must_have_answered_lookups_in_one_exchange_and_reports_its_fallbacks(self):
        v, lines = self.judge(self.base() + self.BATCH + self.bl(fallbacks=3, errors=1))
        self.assertTrue(self.has(lines, "PASS", "the arrival lookup's remote part is answered in one exchange: pf_net_bl_lookups=240 (3000 key(s) asked, "
                                                "2500 found; the exchange mean 0.40 ms, longest 2.4 ms); fallbacks to LMCache's per-key path: 3 (1 failed exchange(s))"), lines)
        self.assertTrue(self.has(lines, "PASS", "the arrival lookup's batched query rides on the remote preload's banner"), lines)
        self.assertFalse([l for l in lines if "FAIL" in l], lines)

    def test_no_batched_lookup_fails_at_once(self):
        v, lines = self.judge(self.base() + self.BATCH + self.bl(lookups=0, keys=0, found=0, us=0, us_max=0, fallbacks=240, errors=48))
        self.assertTrue(self.has(lines, "FAIL", "NO lookup was answered by the batched query: is the cache server one that answers EXISTS"), lines)
        self.assertTrue(self.has(lines, "FAIL", "fallbacks to LMCache's per-key path: 240 (48 failed exchange(s))"), lines)

    def test_its_counters_must_be_in_the_stats_line(self):
        v, lines = self.judge(self.base() + self.BATCH)
        self.assertTrue(self.has(lines, "FAIL", "the arrival lookup's counters (pf_net_bl_lookups, pf_net_bl_fallbacks) are not in the stats line"), lines)

    def test_more_fallbacks_than_batched_lookups_is_a_note_while_it_runs_and_fails_at_the_end(self):
        text = self.base() + self.BATCH + self.bl(lookups=40, fallbacks=200, errors=40)
        v, lines = self.judge(text)
        self.assertTrue(self.has(lines, "NOTE", "more arrival lookups fell back (200) than were answered in one exchange (40)"), lines)
        self.assertFalse([l for l in lines if "FAIL" in l], lines)
        v, lines = self.judge(text + self.END, n=2000)
        self.assertTrue(self.has(lines, "FAIL", "more arrival lookups fell back (200)"), lines)

    def test_it_is_not_judged_before_300_requests(self):
        v, lines = self.judge(self.base() + self.BATCH + self.bl(lookups=0, fallbacks=0), n=120)
        self.assertFalse([l for l in lines if "FAIL" in l], lines); self.assertFalse([l for l in lines if "answered in one exchange" in l], lines)

    def test_the_admission_time_switch_is_held_to_the_same(self):
        v, lines = self.judge(self.base() + self.BATCH + self.ADM + self.bl() + self.bl("pf_net_abl_", lookups=300, fallbacks=1))
        self.assertTrue(self.has(lines, "PASS", "the admission-time lookup's remote part is answered in one exchange: pf_net_abl_lookups=300"), lines)
        v, lines = self.judge(self.base() + self.BATCH + self.ADM + self.bl() + self.bl("pf_net_abl_", lookups=0, fallbacks=300))
        self.assertTrue(self.has(lines, "FAIL", "the admission-time lookup's remote part"), lines)

    def test_not_active_banners_fail(self):
        for banner, needle in (("RLKV: PREFETCH NET BATCH LOOKUP NOT ACTIVE -- x\n", "the arrival lookup's batched query is NOT ACTIVE"),
                               ("RLKV: SCHED NET BATCH LOOKUP NOT ACTIVE -- x\n", "the admission-time lookup's batched query is NOT ACTIVE"),
                               ("RLKV: PREFETCH NET LOOKUP SKIP NOT ACTIVE -- x\n", "the lookup skip is NOT ACTIVE")):
            v, lines = self.judge(self.base() + banner)
            self.assertTrue(self.has(lines, "FAIL", needle), lines)

    def test_r_must_carry_the_skips_counter_and_have_consulted_it(self):
        sk = "RLKV-PF-STATS pf_net_lskip_on=1 pf_net_lskip_checks=%d pf_net_lskip_quiet=200 pf_net_lskip_fits=30 pf_net_lskip_no_est=6 pf_net_lskips=%d pf_net_lskip_rate_mbps=1\n"
        v, lines = self.judge(self.base() + self.BATCH + self.LSKIP + self.bl() + sk % (280, 44))
        self.assertTrue(self.has(lines, "PASS", "the lookup skip is consulted at arrival: pf_net_lskip_checks=280 (the path read quiet 200; busy and one chunk fits 30; "
                                                "busy with the wait, the chunk's size or the rate unknown 6); no lookup sent pf_net_lskips=44"), lines)
        self.assertFalse([l for l in lines if "FAIL" in l], lines)
        v, lines = self.judge(self.base() + self.BATCH + self.LSKIP + self.bl() + sk % (280, 0))          # consulted, never skipped: not a failure
        self.assertFalse([l for l in lines if "FAIL" in l], lines)
        v, lines = self.judge(self.base() + self.BATCH + self.LSKIP + self.bl() + sk % (0, 0))
        self.assertTrue(self.has(lines, "FAIL", "never consulted"), lines)
        v, lines = self.judge(self.base() + self.BATCH + self.LSKIP + self.bl())
        self.assertTrue(self.has(lines, "FAIL", "the lookup skip's counters (pf_net_lskip_checks, pf_net_lskips) are not in the stats line"), lines)


# Only this module's own gate tests run from the class above: the inherited ones are the remote preload's and run in their own module.
for _name in [n for n in dir(H.TheEffectGate) if n.startswith("test_")]:
    setattr(TheEffectGate, _name, None)


# ====================================================================================================== the reader
class TheReader(PE.TheReader):
    """Stage 3's synthetic session plus the lookup's arms: p and r as u, q as c, each with the scheduler's line per arrival lookup
    (slow in u and c, fast in p, q, r), the lookup's banners and the workers' counters."""

    def lookups(self, name, ms_by_phase, skipped=(), banners=(), stats=()):
        L = list(banners)
        for i in range(0, 600, 2):                                         # every second request waits and is looked up
            if i in skipped:
                L.append(f"{EC} RLKV-PF-LSKIP req=cmpl-rlkv{i:06d}-0-abcd pred_ms=6000 chunk_mb=16.0 rate_mbps=0.0 src=left ahead=2")
                continue
            ms = ms_by_phase["qtoq"[i // 150]]
            L.append(f"{EC} RLKV-PF req=cmpl-rlkv{i:06d}-0-abcd L=6761 hits=3328 ahead=11 running=4/4 rtt_us={int(ms * 1000)}")
        L += list(stats)
        with open(os.path.join(self.root, "logs", f"serve_lmcache_{name}.log"), "a") as fh:
            fh.write("\n".join(L) + "\n")

    def arm(self, prefix, k, ttft, **kw):
        if k not in R.LOOKUP_ARMS:
            name = super().arm(prefix, k, ttft, **kw)
            if k == "v":
                self.lookups(name, {"q": 130.0, "t": 300.0, "o": 200.0})
            if k in ("u", "c"):
                self.lookups(name, {"q": 100.0, "t": 220.0, "o": 160.0})
            return name
        name = R.arm_name(prefix, k)
        self.fx.arm(name, ttft=ttft, **kw)
        self.serve(name, {"q": "c", "y": "v"}.get(k, "u"), twin_banner=k != "q")
        banners = ["RLKV: PREFETCH NET BATCH LOOKUP ACTIVE timeout_ms=300 ctl=10.78.0.2:65433 -- x"]
        stats = [f"{W0} RLKV-PF-STATS pf_on=1 pf_net_bl_on=1 pf_net_bl_lookups=290 pf_net_bl_keys=3800 pf_net_bl_found=1900 pf_net_bl_hits=1850 "
                 f"pf_net_bl_us=87000 pf_net_bl_us_max=4100 pf_net_bl_fallbacks=2 pf_net_bl_errors=1",
                 f"{W1} RLKV-PF-STATS pf_on=1 pf_net_bl_on=1 pf_net_bl_lookups=292 pf_net_bl_keys=3800 pf_net_bl_found=1900 pf_net_bl_hits=1850 "
                 f"pf_net_bl_us=87600 pf_net_bl_us_max=2900 pf_net_bl_fallbacks=0 pf_net_bl_errors=0"]
        skipped = ()
        if k == "r":
            banners.append("RLKV: PREFETCH NET LOOKUP SKIP ACTIVE src=twin fit_frac=0.80 -- x")
            skipped = tuple(range(150, 300, 4))                            # in the steady-busy phase every second lookup is not sent
            stats.append(f"{EC} RLKV-PF-STATS pf_on=1 pf_net_lskip_on=1 pf_net_lskip_checks=300 pf_net_lskip_quiet=225 pf_net_lskip_fits=30 "
                         f"pf_net_lskip_no_est=7 pf_net_lskips=38 pf_net_lskip_rate_mbps=0")
        self.lookups(name, {"q": 3.0, "t": 9.0, "o": 5.0}, skipped, banners, stats)
        return name

    def session(self, prefix, arms="tuvbcdna", **kw):
        base = {"p": {"q": 15.0, "t": 18.0, "o": 17.5}, "q": {"q": 15.0, "t": 21.0, "o": 20.0}, "r": {"q": 15.0, "t": 18.0, "o": 17.5},
                "y": {"q": 15.0, "t": 17.0, "o": 17.5}}
        super().session(prefix, arms="".join(k for k in arms if k not in R.LOOKUP_ARMS), **kw)
        for k in arms:
            if k in R.LOOKUP_ARMS:
                self.arm(prefix, k, base[k])

    def text(self, fn, *a, **kw):
        buf = io.StringIO(); res = fn(*a, root=self.root, out=lambda s: buf.write(s + "\n"), **kw)
        return buf.getvalue(), res

    def test_the_three_described_readings_carry_the_usual_words(self):
        self.session("lm_zx", arms="tuvbcdnapqry")                          # u: 16 / 20 / 19, p: 15 / 18 / 17.5; c: 16 / 22 / 20, q: 15 / 21 / 20; v as u, y: 15 / 17 / 17.5
        r = R.pooled(["lm_zx"], self.root, n=300)
        self.assertEqual({k: (r[k]["lookup"]["y_v"]["verdict"], r[k]["lookup"]["y_p"]["verdict"]) for k in ("q", "t", "o")},
                         {"q": ("HELPS", "LEVEL"), "t": ("HELPS", "HELPS"), "o": ("HELPS", "LEVEL")})
        self.assertAlmostEqual(r["t"]["lookup"]["y_v"]["d"][0], -3.0, places=2); self.assertAlmostEqual(r["t"]["lookup"]["y_p"]["d"][0], -1.0, places=2)
        lk = {k: {n: r[k]["lookup"][n]["verdict"] for n in ("p_u", "q_c", "r_p")} for k in ("q", "t", "o", "whole")}
        self.assertEqual(lk["t"], {"p_u": "HELPS", "q_c": "HELPS", "r_p": "LEVEL"})
        self.assertEqual(lk["o"], {"p_u": "HELPS", "q_c": "LEVEL", "r_p": "LEVEL"})
        self.assertEqual(lk["q"], {"p_u": "HELPS", "q_c": "HELPS", "r_p": "LEVEL"})
        self.assertAlmostEqual(r["t"]["lookup"]["p_u"]["d"][0], -2.0, places=2); self.assertAlmostEqual(r["t"]["lookup"]["q_c"]["d"][0], -1.0, places=2)
        self.assertEqual([(a, b) for _n, a, b, _w in R.LOOKUP], [("p", "u"), ("q", "c"), ("r", "p"), ("y", "v"), ("y", "p")])
        self.assertEqual(R.ARMS, ("t", "u", "v", "b", "c", "d", "k", "n", "a"), "the arms that existed are the tuple they were")
        self.assertEqual(R.ALL_ARMS, R.ARMS + ("p", "q", "r", "y")); self.assertEqual(R.DRIVE_ARMS, ("v", "d", "u", "c", "a"))

    def test_a_session_without_the_arms_prints_what_it_printed_before(self):
        self.session("lm_zx")
        before, res = self.text(R.report, ["lm_zx"], n=200)
        self.assertNotIn("12-10", before); self.assertNotIn("in one exchange", before); self.assertNotIn("lookup skip", before)
        self.assertNotIn("lookup", res)
        r0 = R.pooled(["lm_zx"], self.root, n=200)
        self.assertEqual({n: r0["t"]["lookup"][n]["verdict"] for n in r0["t"]["lookup"]}, dict.fromkeys(("p_u", "q_c", "r_p", "y_v", "y_p"), "RUNNING"))
        self.session("lm_zx", arms="pqr")
        r1 = R.pooled(["lm_zx"], self.root, n=200)
        for key in R.KEYS:
            for name in ("r1", "r2", "u_t"):
                self.assertEqual(r0[key][name], r1[key][name], "adding the lookup's arms moves no number that was there")
            self.assertEqual(r0[key]["added"], r1[key]["added"]); self.assertEqual(r0[key]["r4"], r1[key]["r4"])
        after, res = self.text(R.report, ["lm_zx"], n=200)
        kept = [ln for ln in before.split("  the preload, per session and arm:")[0].splitlines() if ln.lstrip().startswith(("R1 ", "R4 ", "added 12-09"))]
        self.assertEqual(len(kept), 12)
        for ln in kept:                                                    # every registered and added reading's line, to the character
            self.assertIn(ln + "\n", after)
        self.assertIn("added 12-10 (described; the lookup in one exchange, and the skip): p - u ", after)
        self.assertIn("lookup", res)

    def test_the_lookups_cost_is_read_per_arm_and_phase_type_from_the_schedulers_own_line(self):
        self.session("lm_zx", arms="tuvbcdnapqr")
        u, p, r = (R.lookup_cost(R.arm_name("lm_zx", k), self.root) for k in "upr")
        self.assertEqual((u["q"]["n"], u["t"]["n"], u["o"]["n"], u["whole"]["n"]), (150, 75, 75, 300))
        self.assertAlmostEqual(u["t"]["mean_ms"], 220.0); self.assertAlmostEqual(p["t"]["mean_ms"], 9.0); self.assertAlmostEqual(p["t"]["max_ms"], 9.0)
        self.assertAlmostEqual(u["whole"]["total_s"], (150 * 100 + 75 * 220 + 75 * 160) / 1000.0)
        self.assertAlmostEqual(p["whole"]["total_s"], (150 * 3 + 75 * 9 + 75 * 5) / 1000.0)
        self.assertEqual((r["t"]["n"], r["t"]["skipped"], r["whole"]["skipped"], r["q"]["skipped"]), (37, 38, 38, 0))
        self.assertEqual(u["t"]["skipped"], 0)
        self.assertIsNone(R.lookup_cost(R.arm_name("lm_zy", "p"), self.root))
        self.assertIsNone(R.lookup_cost(R.arm_name("lm_zx", "t"), self.root)["whole"]["mean_ms"], "the control sends no lookup at arrival")

    def test_the_lookups_lines_carry_the_cost_the_exchange_the_skip_and_the_busy_phases(self):
        self.session("lm_zx", arms="tuvbcdnapqr")
        text, res = self.text(R.report, ["lm_zx"], n=200)
        sec = text[text.index("  the lookup at arrival (added 12-10, described)"):]
        self.assertIn("lm_zx u the arrival lookup on the scheduler's path: quiet 150 lookups, mean 100.0 ms, median 100.0 ms, longest 100 ms, 15.0 s in all; "
                      "steady busy 75 lookups, mean 220.0 ms", sec)
        self.assertIn("lm_zx p the arrival lookup on the scheduler's path: quiet 150 lookups, mean 3.0 ms", sec)
        self.assertIn("lm_zx p in one exchange (the workers, each for its own half): 582 batched lookup(s), 7600 key(s) asked, 3800 found, 3700 before the first "
                      "miss; the exchange mean 0.30 ms, longest 4.1 ms; fell back to LMCache's per-key path 2 time(s) (1 failed exchange(s))", sec)
        self.assertIn("lm_zx r the lookup skip: consulted 300 (the path read quiet 225; busy and one chunk fits 30; busy with the wait, the chunk's size or the "
                      "rate unknown 7); no lookup sent 38", sec)
        self.assertIn("steady busy 37 lookups, mean 9.0 ms, median 9.0 ms, longest 9 ms, 0.3 s in all, 38 not sent", sec)
        self.assertNotIn("lm_zx u in one exchange", sec); self.assertNotIn("lm_zx c the lookup skip", sec)
        self.assertRegex(sec, r"lm_zx u its busy phases \(mean TTFT s / the host's share of the middle link while the traffic was on\): 2t 20\.\d+ / 3\.5 %, 3o 19\.\d+ / 3\.5 %")
        self.assertRegex(sec, r"lm_zx p - lm_zx u per busy phase \(TTFT s / the host's share of the link, points\): 2t -2\.00 / [+-]0\.0, 3o -1\.50 / [+-]0\.0")
        self.assertRegex(sec, r"lm_zx q - lm_zx c per busy phase .*2t -1\.00 / [+-]0\.0"); self.assertRegex(sec, r"lm_zx r - lm_zx p per busy phase .*2t [+-]0\.00")
        self.assertEqual(sorted(k for k in res["lookup"] if " - " not in k), ["lm_zx c", "lm_zx p", "lm_zx q", "lm_zx r", "lm_zx u", "lm_zx v"])
        self.assertIn("lm_zx u hits at admission: quiet 75 hit(s), loaded 75, recomputed 0, in CPU memory 75; steady busy 37 hit(s), loaded 18, recomputed 19", sec)
        self.assertEqual(res["lookup"]["lm_zx u"]["hits"]["t"], {"hits": 37, "loaded": 18, "recomputed": 19, "hits_all_cpu": 18})
        self.assertEqual(res["lookup"]["lm_zx p"]["counters"]["bl_lookups"], 582)
        pre = text[text.index("  the preload, per session and arm:"):text.index("  the smarter blind rule")]
        for k in "pqr":
            self.assertIn(f"lm_zx {k} the hook: lookups at arrival ", pre)

    def test_the_busy_phases_are_the_traffic_agents_and_the_share_is_the_hosts_port_over_the_middle_link(self):
        self.session("lm_zx", arms="tuvbcdnap")
        bp = R.busy_phases(R.arm_name("lm_zx", "u"), self.root)
        self.assertEqual([(b["phase"], b["type"]) for b in bp], [(1, "t"), (2, "o")])
        self.assertAlmostEqual(bp[0]["ttft"], 20.0, delta=0.1); self.assertAlmostEqual(bp[0]["own_mb_s"], 40.0, delta=0.5)
        self.assertAlmostEqual(bp[0]["mid_mb_s"], 1150.0, delta=5.0); self.assertAlmostEqual(bp[0]["share"], 40.0 / 1150.0, delta=0.002)
        self.assertAlmostEqual(bp[1]["share"], 40.0 / 1150.0, delta=0.002, msg="in an on-off phase only the samples with the traffic on are read")
        self.assertEqual(R.busy_phases(R.arm_name("lm_zy", "u"), self.root), [])
        self.assertIsNone(R.corr([1.0, 2.0], [1.0, 2.0])); self.assertIsNone(R.corr([1.0, 1.0, 1.0], [1.0, 2.0, 3.0]))
        self.assertAlmostEqual(R.corr([1.0, 2.0, 3.0], [3.0, 2.0, 1.0]), -1.0)

    def test_on_the_drive_the_same_readings_and_only_when_an_arm_ran(self):
        for k, t in (("v", {"q": 14.0, "t": 18.0, "o": 16.0}), ("d", {"q": 14.0, "t": 18.0, "o": 16.0}), ("u", {"q": 14.0, "t": 19.0, "o": 16.0}),
                     ("c", {"q": 14.0, "t": 19.0, "o": 16.0}), ("a", {"q": 15.0, "t": 30.0, "o": 20.0})):
            self.arm("lm_zx", k, t)
        before, res0 = self.text(R.drive_report, "lm_zx", n=200)
        self.assertNotIn("12-10", before); self.assertNotIn("lookup", res0); self.assertNotIn("lookup", res0["readings"]["t"])
        self.arm("lm_zx", "p", {"q": 13.5, "t": 17.0, "o": 15.5}); self.arm("lm_zx", "q", {"q": 13.5, "t": 18.5, "o": 16.0})
        after, res = self.text(R.drive_report, "lm_zx", n=200)
        for key in R.KEYS:
            self.assertEqual(res0["readings"][key]["means"], res["readings"][key]["means"]); self.assertEqual(res0["readings"][key]["readings"], res["readings"][key]["readings"])
            self.assertEqual(res0["readings"][key]["against_a"], res["readings"][key]["against_a"])
        row = res["readings"]["t"]
        self.assertEqual((row["lookup"]["p_u"]["verdict"], row["lookup"]["q_c"]["verdict"], row["lookup"]["r_p"]["verdict"]), ("HELPS", "HELPS", "RUNNING"))
        self.assertAlmostEqual(row["lookup"]["p_u"]["d"][0], -2.0, places=2); self.assertEqual(row["lookup_against_a"]["p"]["verdict"], "HELPS")
        self.assertIn("added 12-10 (the lookup in one exchange: p = u, q = c, y = v with it; r = p + the skip): p 1", after)
        self.assertIn("| p - u -2.00 +- ", after); self.assertIn("  the lookup at arrival (added 12-10, described)", after)
        self.assertIn("    p the hook: lookups at arrival ", after); self.assertIn("    p in one exchange (the workers, each for its own half): 582 batched lookup(s)", after)
        self.assertEqual(sorted(k for k in res["lookup"] if " - " not in k), ["c", "p", "q", "u", "v"])

    def test_on_the_drive_the_lookups_arms_can_be_read_against_the_controls_of_another_session_labelled_so(self):
        for k, t in (("v", {"q": 14.0, "t": 19.5, "o": 16.0}), ("u", {"q": 14.0, "t": 19.0, "o": 16.0}), ("c", {"q": 14.0, "t": 19.0, "o": 16.0})):
            self.arm("lm_zy", k, t)                                         # the earlier session: the controls
        for k, t in (("p", {"q": 13.5, "t": 17.0, "o": 15.5}), ("y", {"q": 13.5, "t": 17.0, "o": 15.5}), ("q", {"q": 13.5, "t": 18.5, "o": 16.0})):
            self.arm("lm_zx", k, t)                                         # tonight's: the lookup's arms alone
        text, res = self.text(R.drive_report, "lm_zx", n=200, controls=["lm_zy"])
        row = res["readings"]["t"]
        self.assertEqual({n: row["lookup"][n]["verdict"] for n in ("p_u", "q_c", "y_v")}, dict.fromkeys(("p_u", "q_c", "y_v"), "RUNNING"), "no control ran beside them")
        self.assertEqual(row["lookup"]["y_p"]["verdict"], "LEVEL")
        cs = row["lookup_controls"]["lm_zy"]
        self.assertEqual(sorted(cs), ["p_u", "q_c", "y_v"])
        self.assertAlmostEqual(cs["p_u"]["d"][0], -2.0, places=2); self.assertAlmostEqual(cs["y_v"]["d"][0], -2.5, places=2); self.assertEqual(cs["y_v"]["verdict"], "HELPS")
        self.assertIn("against the controls of ANOTHER session (lm_zy; not run side by side: the SE is within-run and does not carry the run-to-run variation): "
                      "p - u[lm_zy] -2.00 +- ", text)
        self.assertIn("y - v[lm_zy] -2.50 +- ", text); self.assertIn("    v[lm_zy] the arrival lookup on the scheduler's path: quiet 150 lookups, mean 130.0 ms", text)
        self.assertEqual(res["controls_from"], ["lm_zy"])
        _t, res0 = self.text(R.drive_report, "lm_zx", n=200)
        self.assertEqual(res0["readings"]["t"]["lookup_controls"], {}); self.assertNotIn("controls_from", res0)


for _name in [n for n in dir(PE.TheReader) if n.startswith("test_")]:      # stage 3's own reader tests run in their own module
    setattr(TheReader, _name, None)


# ====================================================================================================== the documents
class TheDocuments(unittest.TestCase):
    def test_the_registration_is_a_draft_or_binding_with_its_case_arms_readings_and_disclosures(self):
        t = read(NOTE)
        head = t.split("\n", 4)[2] + t.split("\n", 4)[0]   # DRAFT before the sessions are fixed, BINDING after -- the test must survive the task's own run
        self.assertTrue("DRAFT" in head or "BINDING" in head, head[:120])
        for needle in ("T284", "## 1. The question", "## 2. What the finished runs say", "## 3. What changes", "## 4. Arms", "## 5. Readings", "## 6. Checks",
                       "## 8. Disclosures", "RLKV_PREFETCH_NET_BATCH_LOOKUP=1", "RLKV_SCHED_NET_BATCH_LOOKUP=1", "RLKV_PREFETCH_NET_LOOKUP_SKIP=1",
                       "| p |", "| q |", "| r |", "| y |", "p - u", "q - c", "r - p", "y - v", "y - p", "--controls", "recomputed", "HELPS", "LEVEL", "HURTS", "2 SE", "DESCRIBED", "Fails if", "control port",
                       "EXISTS", "before the first miss", "falls back", "300 ms", "rests 5 s", "must be restarted", "kv_server_ctl.py exists",
                       "the wait for the socket", "UPPER bound", "lm_tx1", "lm_ty1", "6.0 %", "11.2 %", "link share", "chunk bytes / rate > 0.8 x predicted wait",
                       "left bandwidth", "never run on a live engine", "side by side", "RLKV_T281_LOOKUP_ARMS", "RLKV_T282_LOOKUP_ARMS", "emulated", "One model",
                       "effect gate", "pilot", "0.6 ms"):
            self.assertIn(needle, t, needle)
        self.assertNotRegex(t.lower(), r"falsif")
        for word in ("wear", "health", "smart ", "tbw"):
            self.assertNotIn(word, t.lower(), word)

    def test_the_folders_readme_the_switch_table_and_the_names_map_carry_it(self):
        rd = read(os.path.join(NT, "README.md")); cfg = read(os.path.join(REPO, "config", "README.md")); names = read(os.path.join(REPO, "docs", "NAMES.md"))
        hook = read(os.path.join(REPO, "lmcache_hook", "README.md"))
        for needle in ("## The lookup in one round trip (T284, stage 3b)", "`kv_server_ctl.py exists`", 'RLKV_T281_LOOKUP_ARMS="p q r y" RLKV_T281_ONLY_ARMS="u p v y c q r"',
                       'RLKV_T282_ARMS="p y q"', "restart the cache server",
                       "docs/notes/network_lookup_one_round_trip_2026-12-10.md", "tests/test_rlkv_net_lookup.py", "tests/test_network_lookup_one_round_trip.py"):
            self.assertIn(needle, rd, needle)
        for v in ("`RLKV_PREFETCH_NET_BATCH_LOOKUP=1`", "`RLKV_SCHED_NET_BATCH_LOOKUP=1`", "`RLKV_PREFETCH_NET_LOOKUP_SKIP=1`", "`RLKV_PREFETCH_NET_BATCH_TIMEOUT_MS`",
                  "`RLKV_PREFETCH_NET_BATCH_ADDR`"):
            self.assertIn(v, cfg, v)
        self.assertEqual(cfg.count("under construction (T284"), 3)
        for v in ("RLKV_PREFETCH_NET_BATCH_LOOKUP=1", "RLKV_SCHED_NET_BATCH_LOOKUP=1", "RLKV_PREFETCH_NET_LOOKUP_SKIP=1", "rlkv_net_lookup.py"):
            self.assertIn(v, hook, v)
        for row in ("| `lmcache_hook/rlkv_net_lookup.py` | T284 |", "| `docs/notes/network_lookup_one_round_trip_2026-12-10.md` | T284 |",
                    "| `tests/test_rlkv_net_lookup.py` | T284 |", "| `tests/test_network_lookup_one_round_trip.py` | T284 |"):
            self.assertIn(row, names, row)
        for path in ("lmcache_hook/rlkv_net_lookup.py", "docs/notes/network_lookup_one_round_trip_2026-12-10.md"):
            self.assertTrue(os.path.exists(os.path.join(REPO, path)), path)

    def test_the_runners_headers_name_the_arms_and_their_options(self):
        t = read(RUNNER); d = read(DRIVE_RUNNER)
        for needle in ("#   p  u + the arrival lookup's remote part in ONE exchange", "#   q  c + the same (no twin)", "#   r  p + no arrival lookup at all",
                       "#   y  v + the arrival lookup in ONE exchange",
                       "RLKV_T281_LOOKUP_ARMS", "RLKV_T281_ONLY_ARMS", "RLKV_T281_SCHED_BATCH=1", "docs/notes/network_lookup_one_round_trip_2026-12-10.md"):
            self.assertIn(needle, t, needle)
        for needle in ("RLKV_T282_LOOKUP_ARMS", "RLKV_T282_ARM_ORDER", "RLKV_T282_BATCH_AT_ADMISSION", "docs/notes/network_lookup_one_round_trip_2026-12-10.md"):
            self.assertIn(needle, d, needle)

    def test_the_reader_names_the_arms_and_no_reader_call_here_uses_a_session_a_run_banks(self):
        src = read(PE.READER)
        for needle in ('LOOKUP_ARMS = ("p", "q", "r", "y")', "def lookup_cost(", "def busy_phases(", "def lookup_section("):
            self.assertIn(needle, src)
        me = read(__file__)
        self.assertNotRegex(me, r'(session|arm|arm_name|report|pooled|lookup_cost|busy_phases)\("lm_[a-y]')    # only lm_zx / lm_zy in reader calls


if __name__ == "__main__":
    unittest.main()
