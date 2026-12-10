"""T285 (12-10), the experiment: decision 2 fetches what fits -- the arms f, g (and h on a tree with the lookup's switch) in the two
runners and the drive launcher, the runner's preflight on the real hook, the effect gate's checks, the reader on synthetic logs,
and the documents. The hook's side is tests/test_rlkv_net_fit.py. Nothing here starts an engine, touches a GPU, a namespace, a
switch or the tier drive; no runner is run past its refusals.
Session names in every reader call are ones no run banks (lm_zx / lm_zy): this module must stay green after the task's own run."""
import os
import re
import subprocess
import sys
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools")); sys.path.insert(0, os.path.join(REPO, "tests"))
import _paths  # noqa: E402,F401
import analyze_network_preload as R  # noqa: E402
import test_network_preload_experiment as NP  # noqa: E402
import test_network_preload_hook as H  # noqa: E402
import test_network_cache_on_a_drive as CD  # noqa: E402

NT = os.path.join(REPO, "experiments", "network_tier")
RUNNER = os.path.join(NT, "run_network_preload.sh")
DRIVE_RUNNER = os.path.join(NT, "run_network_cache_on_a_drive.sh")
DRIVE_LAUNCHER = os.path.join(NT, "launch_network_cache_on_a_drive.sh")
READER = os.path.join(REPO, "tools", "analysis", "analyze_network_preload.py")
NOTE = os.path.join(REPO, "docs", "notes", "network_decision2_fetches_what_fits_2026-12-10.md")
CLEAN_ENV = NP.CLEAN_ENV
read, code, bash = NP.read, NP.code, CD.bash
HAS_LOOKUP = "LOOKUP_ENV=" in read(RUNNER)             # the lookup in one exchange (T284) is on this tree: arm h exists
KINDS = ("F", "G", "H", "I") if HAS_LOOKUP else ("F", "G")
W0, W1, EC = NP.W0, NP.W1, NP.EC


# ====================================================================================================== the runners' arms
class TheArms(unittest.TestCase):
    def envs(self, kinds, extra=None):
        return NP.TheRunnersArms().envs(RUNNER, kinds, extra)

    def twin(self, e, k):
        return {x.replace("zzv%s_" % k, "zzvX_") for x in e[k]}

    def test_f_is_v_and_g_is_d_with_the_gate_in_fit_mode_and_nothing_else(self):
        e = self.envs(("V", "D", "U", "C") + KINDS)
        self.assertEqual(self.twin(e, "F") - self.twin(e, "V"), {"RLKV_PREFETCH_NET_TWIN_GATE=fit"})
        self.assertEqual(self.twin(e, "V") - self.twin(e, "F"), {"RLKV_PREFETCH_NET_TWIN_GATE=deadline"})
        self.assertEqual(set(e["G"]) - set(e["D"]), {"RLKV_PREFETCH_NET_SELF_GATE=fit"})
        self.assertEqual(set(e["D"]) - set(e["G"]), {"RLKV_PREFETCH_NET_SELF_GATE=deadline"})
        self.assertEqual(self.twin(e, "F") - self.twin(e, "U"), {"RLKV_PREFETCH_NET_TWIN_GATE=fit", "RLKV_PREFETCH_FIT_FRAC=0.8", "RLKV_PREFETCH_RATE_WINDOW_S=60"})
        self.assertEqual(set(e["G"]) - set(e["C"]), {"RLKV_PREFETCH_NET_SELF_GATE=fit", "RLKV_PREFETCH_FIT_FRAC=0.8", "RLKV_PREFETCH_RATE_WINDOW_S=60"})
        self.assertFalse([x for x in e["G"] if "NET_TWIN" in x or "NET_DEV" in x or "TWIN_GATE" in x], "g: no twin and no port anywhere")
        for k in KINDS:
            self.assertEqual(len(e[k]), len({x.split("=", 1)[0] for x in e[k]}), k + ": a variable is set twice")
            self.assertIn("LMCACHE_REMOTE_URL=lm://10.78.0.2:65432", e[k]); self.assertIn("RLKV_PREFETCH_NET=1", e[k])

    @unittest.skipUnless(HAS_LOOKUP, "the lookup in one exchange (T284) is not on this tree: no arm h")
    def test_i_is_g_plus_the_arrival_lookup_in_one_exchange_as_q_is_to_c(self):
        e = self.envs(("G", "I", "C", "Q"))
        self.assertEqual(set(e["I"]) - set(e["G"]), {"RLKV_PREFETCH_NET_BATCH_LOOKUP=1"}); self.assertEqual(set(e["G"]) - set(e["I"]), set())
        self.assertEqual(set(e["I"]) - set(e["G"]), set(e["Q"]) - set(e["C"]))
        self.assertEqual(set(e["I"]) - set(e["Q"]), {"RLKV_PREFETCH_NET_SELF_GATE=fit", "RLKV_PREFETCH_FIT_FRAC=0.8", "RLKV_PREFETCH_RATE_WINDOW_S=60"})
        self.assertFalse([x for x in e["I"] if "NET_TWIN" in x or "NET_DEV" in x or "TWIN_GATE" in x], "i: no twin and no port anywhere")

    @unittest.skipUnless(HAS_LOOKUP, "the lookup in one exchange (T284) is not on this tree: no arm h")
    def test_h_is_f_plus_the_arrival_lookup_in_one_exchange_as_y_is_to_v(self):
        e = self.envs(("F", "H", "V", "Y", "P"))
        self.assertEqual(self.twin(e, "H") - self.twin(e, "P"), {"RLKV_PREFETCH_NET_TWIN_GATE=fit", "RLKV_PREFETCH_FIT_FRAC=0.8", "RLKV_PREFETCH_RATE_WINDOW_S=60"})
        self.assertEqual(self.twin(e, "H") - self.twin(e, "F"), {"RLKV_PREFETCH_NET_BATCH_LOOKUP=1"}); self.assertEqual(self.twin(e, "F") - self.twin(e, "H"), set())
        self.assertEqual(self.twin(e, "H") - self.twin(e, "F"), self.twin(e, "Y") - self.twin(e, "V"))

    def test_no_older_arm_carries_the_fit(self):
        e = self.envs(NP.TheRunnersArms.KINDS)
        for k, v in e.items():
            self.assertFalse([x for x in v if x.endswith("GATE=fit")], k)
        t = read(RUNNER)
        self.assertIn('case "$(arm_env $K preflight)" in *GATE=fit*) say "  preflight: arm $K carries the fit\'s mode"; PRE_OK=0;; esac', t)
        self.assertIn('NREQ=2000; PH=200; SCHEDULE="q,t,q,o,q,t,q,o,q,o"; LIST="${LMP}vt_s16b4|T ${LMP}vu_s16b4|U ${LMP}vv_s16b4|V '
                      '${LMP}vb_s16b4|B ${LMP}vc_s16b4|C ${LMP}vd_s16b4|D ${LMP}vn_s16b4|N ${LMP}va_s16b4|A"', t, "stage 3's own list is unchanged")

    def test_the_preflight_asks_the_fits_arms_for_their_banners_and_for_the_one_difference(self):
        t = read(RUNNER)
        for needle in ('FIT_KINDS="%s"' % " ".join(KINDS), "for K in $FIT_KINDS; do",
                       'case $K in F|H) WANT="1 1 1 1 1 1 0 0 1 0 0 1 0";; G|I) WANT="1 0 0 1 1 1 0 0 1 1 0 0 1";; esac',
                       '$(has "PREFETCH NET TWIN GATE ACTIVE mode=fit -- decision 2 fetches what fits.*fits 0.80 of the request\'s predicted wait")',
                       '$(has "PREFETCH NET SELF GATE ACTIVE mode=fit -- decision 2 fetches what fits.*fits 0.80 of the request\'s predicted wait")',
                       '[ "$DIFF_VF" = "RLKV_PREFETCH_NET_TWIN_GATE=deadline RLKV_PREFETCH_NET_TWIN_GATE=fit " ]',
                       '[ "$DIFF_DG" = "RLKV_PREFETCH_NET_SELF_GATE=deadline RLKV_PREFETCH_NET_SELF_GATE=fit " ]',
                       'case "$(arm_env G x)" in *NET_TWIN*|*NET_DEV*|*TWIN_GATE*)',
                       "ABORT: the treatment preflight FAILED for the fit's arms"):
            self.assertIn(needle, t, needle)
        block = t[t.index('FIT_KINDS="'):t.index("\nhard_teardown() {")]
        self.assertIn("PREFETCH NET (TWIN GATE |SELF GATE )?NOT ACTIVE", block)
        self.assertLess(t.index('FIT_KINDS="'), t.index("\nhard_teardown() {"), "before any arm can start")
        self.assertLess(t.index("ABORT: the treatment preflight FAILED for the fit's arms"), t.index("\nlm_arm() {"))
        self.assertLess(t.index("\nhard_teardown() {"), t.index('if [ "$MODE" = pilot ]; then'), "inside what the drive runner sources")

    @unittest.skipUnless(os.path.exists(os.path.join(REPO, ".venv_lmcache", "bin", "python3")), "no lmcache venv")
    def test_the_real_preflight_passes_for_the_fits_arms_on_the_hook_as_it_is(self):
        """The runner's own block for the fit's arms (its text, not a copy) on the real hook, no engine: f announces what v does and
        g what d does, each with its gate's banner in fit mode in the deadline banner's place."""
        t = read(RUNNER)
        body = t[t.index("KV_HOST=10.78.0.2"):t.index("arm_env()")]
        defs = "\n".join(ln for ln in body.splitlines() if (re.match(r"^[A-Z_]+=", ln) and "$(" not in ln) or ln.startswith("twin_file()"))
        head = t[t.index("arm_env()"):t.index("\nPRE_OK=1\n")]                     # arm_env, banners, remote_of, has
        block = t[t.index('FIT_KINDS="'):t.index("\nhard_teardown() {")]
        snippet = 'say() { echo "SAY $*"; }\n' + defs + "\n" + head + "\nPRE_OK=1\n" + block + "\necho PREFLIGHT_DONE\n"
        r = subprocess.run(["bash", "-c", snippet], capture_output=True, text=True, env=CLEAN_ENV, cwd=REPO, timeout=900)
        self.assertIn("PREFLIGHT_DONE", r.stdout, r.stdout[-1500:] + r.stderr[-800:])
        self.assertNotIn("ABORT", r.stdout, r.stdout[-1500:])
        self.assertIn("preflight F: the banners of the arm it changes, then the twin's gate in fit mode, the gate without the twin in fit mode: "
                      "want '1 1 1 1 1 1 0 0 1 0 0 1 0' got '1 1 1 1 1 1 0 0 1 0 0 1 0'; banners that must be absent: 0", r.stdout)
        self.assertIn("want '1 0 0 1 1 1 0 0 1 1 0 0 1' got '1 0 0 1 1 1 0 0 1 1 0 0 1'; banners that must be absent: 0", r.stdout)
        self.assertEqual(r.stdout.count("SAY   preflight "), len(KINDS), r.stdout[-1500:]); self.assertNotIn("SAY   preflight:", r.stdout, r.stdout[-1500:])

    def test_stage_threes_runner_adds_them_only_when_named(self):
        t = read(RUNNER)
        seg = t[t.index("for K in ${RLKV_T281_FIT_ARMS:-}; do"):]; seg = seg[:seg.index("\ndone\n") + 6]
        pre = 'say() { echo "SAY $*"; }\nLMP=lm_zx; LIST="A|T"; FIT_KINDS="%s"\n' % " ".join(KINDS)
        run = lambda env: bash(pre + seg + 'echo "LIST=$LIST"\n', env=env).stdout  # noqa: E731
        self.assertEqual(run({}), "LIST=A|T\n")
        self.assertEqual(run({"RLKV_T281_FIT_ARMS": "g f"}), "LIST=A|T lm_zxvg_s16b4|G lm_zxvf_s16b4|F\n")
        self.assertIn("ABORT: RLKV_T281_FIT_ARMS takes the letters %s, not 'v'" % " ".join(KINDS).lower(), run({"RLKV_T281_FIT_ARMS": "f v"}))
        if not HAS_LOOKUP:
            self.assertIn("not 'h'", run({"RLKV_T281_FIT_ARMS": "h"}))


class TheRunnerOnTheDrive(unittest.TestCase):
    T = read(DRIVE_RUNNER)

    def run_list(self, env, mode="full"):
        seg = self.T[self.T.index("T282_ARMS=${RLKV_T282_ARMS:-v d u c a}"):self.T.index('[ "$ORDER" = reverse ]')]
        pre = ('say() { echo "SAY $*"; }\nDMODE=%s; LMP=lm_zx; FIT_KINDS="%s"\n' % (mode, " ".join(KINDS))
               + 'LIST="${LMP}vv_s16b4|V ${LMP}vd_s16b4|D ${LMP}vu_s16b4|U ${LMP}vc_s16b4|C ${LMP}va_s16b4|A"\n')
        return bash(pre + seg + 'echo "LIST=$LIST"\n', env=env).stdout

    def test_unnamed_the_session_is_stage_fours(self):
        self.assertIn("LIST=lm_zxvv_s16b4|V lm_zxvd_s16b4|D lm_zxvu_s16b4|U lm_zxvc_s16b4|C lm_zxva_s16b4|A\n", self.run_list({}))
        self.assertIn("LIST=lm_zxvu_s16b4|U lm_zxvc_s16b4|C lm_zxva_s16b4|A\n", self.run_list({"RLKV_T282_ARMS": "a c u"}))
        self.assertIn('NREQ=2000; PH=200; SCHEDULE="q,t,q,o,q,t,q,o,q,o"; LIST="${LMP}vv_s16b4|V ${LMP}vd_s16b4|D ${LMP}vu_s16b4|U ${LMP}vc_s16b4|C ${LMP}va_s16b4|A"', self.T)

    def test_named_the_fits_cells_run_in_the_order_the_session_names_every_cell(self):
        self.assertIn("LIST=lm_zxvv_s16b4|V lm_zxvf_s16b4|F lm_zxvu_s16b4|U lm_zxvd_s16b4|D lm_zxvg_s16b4|G lm_zxvc_s16b4|C\n",
                      self.run_list({"RLKV_T282_ARMS": "v f u d g c"}))
        self.assertIn("LIST=lm_zxvf_s16b4|F lm_zxvg_s16b4|G\n", self.run_list({"RLKV_T282_ARMS": "f g"}), "a session of the fit's arms alone")
        self.assertIn("LIST=lm_zxvg_s16b4|G lm_zxvu_s16b4|U lm_zxvf_s16b4|F\n", self.run_list({"RLKV_T282_ARMS": "g u f"}))

    def test_a_letter_that_is_no_arm_and_the_fit_in_the_pilot_are_refused(self):
        self.assertIn("ABORT: RLKV_T282_ARMS takes the letters v d u c a, not 't'", self.run_list({"RLKV_T282_ARMS": "f t"}))
        self.assertIn("ABORT: the fit's arms", self.run_list({"RLKV_T282_ARMS": "u f"}, mode="pilot"))
        if not HAS_LOOKUP:
            self.assertIn("takes the letters v d u c a, not 'h'", self.run_list({"RLKV_T282_ARMS": "h"}))
        else:                                                   # the lookup's letters beside the fit's, in the order named
            self.assertIn("LIST=lm_zxvp_s16b4|P lm_zxvh_s16b4|H lm_zxvq_s16b4|Q lm_zxvi_s16b4|I lm_zxvy_s16b4|Y\n", self.run_list({"RLKV_T282_ARMS": "p h q i y"}))
            self.assertIn("LIST=lm_zxvp_s16b4|P lm_zxvh_s16b4|H lm_zxvq_s16b4|Q lm_zxvi_s16b4|I\n", self.run_list({"RLKV_T282_ARMS": "p h q i"}))

    def test_stage_threes_list_knob_is_not_taken_from_the_environment(self):
        self.assertRegex(self.T, r"\nunset RLKV_T281_FIT_ARMS\b")
        self.assertLess(self.T.index("unset RLKV_T281_FIT_ARMS"), self.T.index(". <(library)"))
        if HAS_LOOKUP:                                          # h and i ask the cache server for the batched query on a line of their own
            self.assertIn('  case "$2" in H|I) ctl exists >> "$LOG" 2>&1 || { alert', self.T); self.assertIn('  case "$2" in P|Q|R|Y) ctl exists', self.T)

    def test_the_launcher_wants_the_fits_own_binding_registration_and_an_unused_name(self):
        t = read(DRIVE_LAUNCHER)
        for needle in ("FIT_NOTE=docs/notes/network_decision2_fetches_what_fits_2026-12-10.md",
                       'case " ${RLKV_T282_ARMS:-} " in *" f "*|*" g "*|*" h "*|*" i "*)',
                       'grep -q "GATE ACTIVE mode=fit" lmcache_hook/rlkv_prefetch.py', "[ -f lmcache_hook/rlkv_net_fit.py ] || stop",
                       'grep -q -- "--fit-session" tools/analysis/analyze_network_preload.py',
                       'head -5 "$FIT_NOTE" 2>/dev/null | grep -q "Status: BINDING" || stop', "for K in f g h i; do", "for K in v d u c a; do"):
            self.assertIn(needle, t, needle)
        i = t.index("FIT_NOTE="); seg = t[i:t.index("esac\n", i) + 5]
        pre = 'stop() { echo "STOP $1"; exit 1; }\n'
        r = bash(pre + seg + "echo PASSED\n", cwd=REPO, env={"RLKV_T282_ARMS": "v d u c a"})
        self.assertEqual(r.stdout, "PASSED\n", "stage 4's own arms need nothing of the fit")
        r = bash(pre + seg + "echo PASSED\n", cwd=REPO, env={"RLKV_T282_ARMS": "v f u"})
        with open(NOTE) as fh:
            binding = "Status: BINDING" in "".join(fh.readlines()[:5])
        if binding:                                             # the test must survive the registration being made binding
            self.assertEqual(r.stdout, "PASSED\n")
        else:
            self.assertIn("does not read 'Status: BINDING' -- RLKV_T282_ARMS names an arm of the fit", r.stdout); self.assertNotIn("PASSED", r.stdout)
        self.assertLess(t.index("FIT_NOTE="), t.index("tools/guards/chain_gate.sh \"$RUNNER\""), "asked before the launch gate")


# ====================================================================================================== the effect gate
class TheEffectGate(H.TheEffectGate):
    FIT = "RLKV: PREFETCH NET TWIN GATE ACTIVE mode=fit -- decision 2 fetches what fits: x\n"
    SELF_FIT = "RLKV: PREFETCH NET SELF GATE ACTIVE mode=fit -- decision 2 fetches what fits: x\n"

    def fit(self, **kw):
        base = dict(pf_net_fit_checks=140, pf_net_fit_sent_none=3, pf_net_fit_sent_zero=6, pf_net_fit_cut=22, pf_net_fit_asked=390, pf_net_fit_kept=170,
                    pf_net_fit_whole=60, pf_net_fit_none=8, pf_net_fit_blind=4, pf_net_fit_recut=2, pf_net_fit_recut_keys=9)
        base.update(kw)
        return " " + " ".join(f"{k}={v}" for k, v in base.items())

    def judge(self, text, n=300):
        v, lines = self.eg._judge("lm_zxvf_s16b4", text, n, lmcache=True)
        return v, [l for l in lines if any(w in l for w in ("preload", "prefetch", "gate", "the fit", "number", "promot", "CONTROL"))]

    def arm(self, fit=None, gate=None, twin_busy=120, end=False):
        return (self.HEAD + self.PF + self.FIT + self.sched(twin_busy) + self.pf() + self.gate(**(gate or {})) + self.fit(**(fit or {})) + "\n"
                + (self.END if end else ""))

    def test_an_arm_that_cuts_passes_every_check_of_the_fit(self):
        v, lines = self.judge(self.arm())
        self.assertFalse([l for l in lines if "FAIL" in l], lines)
        self.assertTrue(self.has(lines, "PASS", "the fit is computed at arrival, once for every worker: pf_net_fit_checks=140"), lines)
        self.assertTrue(self.has(lines, "PASS", "the workers received the scheduler's number: 90 hit(s) (kept whole 60, cut to a prefix 22, nothing fits 8; without a number 4)"), lines)
        self.assertTrue(self.has(lines, "PASS", "preloads cut to a prefix: 22 (170 of 390 chunks kept); nothing fits 8; cut again at their start 2 (9 chunk(s) fewer)"), lines)
        self.assertTrue(self.has(lines, "PASS", "preloads from the remote tier: 30 started"), lines)
        self.assertTrue(self.has(lines, "PASS", "weighed arrivals on a busy path: 50"), lines)
        self.assertFalse([l for l in lines if "skip gate" in l], "the fit is not judged as the skip gate")

    def test_preloads_that_never_received_a_number_fail_the_arm(self):
        v, lines = self.judge(self.arm(fit=dict(pf_net_fit_cut=0, pf_net_fit_asked=0, pf_net_fit_kept=0, pf_net_fit_whole=0, pf_net_fit_none=0, pf_net_fit_blind=95)))
        self.assertEqual(v, "FAIL"); self.assertTrue(self.has(lines, "FAIL", "every preload ran without a number"), lines)
        v, lines = self.judge(self.arm(fit=dict(pf_net_fit_checks=0)))
        self.assertEqual(v, "FAIL"); self.assertTrue(self.has(lines, "FAIL", "the fit is not on the arrival path"), lines)

    def test_no_cut_is_a_note_until_the_path_has_been_busy_and_a_fail_after(self):
        none = dict(pf_net_fit_cut=0, pf_net_fit_asked=0, pf_net_fit_kept=0)
        v, lines = self.judge(self.arm(fit=none, gate=dict(pf_net_gate_busy=49)))
        self.assertTrue(self.has(lines, "NOTE", "preloads cut to a prefix: 0"), lines); self.assertFalse([l for l in lines if "FAIL" in l], lines)
        v, lines = self.judge(self.arm(fit=none, gate=dict(pf_net_gate_busy=50)))
        self.assertEqual(v, "FAIL"); self.assertTrue(self.has(lines, "FAIL", "the path was busy and no hit was cut: the arm is not the fit"), lines)
        v, lines = self.judge(self.arm(fit=none, gate=dict(pf_net_gate_busy=20), end=True), n=600)
        self.assertEqual(v, "FAIL"); self.assertTrue(self.has(lines, "FAIL", "the path was busy and no hit was cut"), lines)
        v, lines = self.judge(self.arm(fit=none, gate=dict(pf_net_gate_busy=0), twin_busy=4, end=True), n=600)
        self.assertFalse([l for l in lines if "FAIL" in l and "cut" in l], "a run whose path was never busy has nothing to cut")

    def test_it_is_not_judged_before_300_and_behind_the_fit_no_start_yet_is_a_note(self):
        zero = dict(pf_net_started=0, pf_net_bytes=0, pf_net_keys=0, pf_promoted_keys=0, pf_admit_cpu_only=0)
        text = self.HEAD + self.PF + self.FIT + self.sched() + self.pf(**zero) + self.gate() + self.fit(pf_net_fit_checks=0, pf_net_fit_cut=0) + "\n"
        v, lines = self.judge(text, n=120)
        self.assertFalse([l for l in lines if "FAIL" in l and ("fit" in l or "number" in l)], lines)
        v, lines = self.judge(self.HEAD + self.PF + self.FIT + self.sched() + self.pf(**zero) + self.gate() + self.fit() + "\n")
        self.assertTrue(self.has(lines, "NOTE", "none started yet behind the twin gate"), lines)

    def test_the_fit_without_the_twin_is_judged_by_the_same_checks(self):
        head = self.HEAD.replace("RLKV: SCHED NET TWIN ACTIVE mode=flag file=/dev/shm/x.json -- x\n", "RLKV: SCHED NET SELF FLAG ACTIVE k=2 frac=0.50 quiet_mbps=540 probe_s=15 -- x\n")
        text = head + self.PF + self.SELF_FIT + self.pf() + self.gate(pf_net_gate_own_priced=60) + self.fit() + "\n"
        v, lines = self.judge(text)
        self.assertFalse([l for l in lines if "FAIL" in l], lines)
        self.assertTrue(self.has(lines, "PASS", "the workers received the scheduler's number: 90 hit(s)"), lines)
        self.assertTrue(self.has(lines, "PASS", "the gate without the twin is consulted at arrival"), lines)
        v, lines = self.judge(head + self.PF + self.SELF_FIT + self.pf() + self.gate() + self.fit(pf_net_fit_cut=0) + "\n")
        self.assertEqual(v, "FAIL"); self.assertTrue(self.has(lines, "FAIL", "no hit was cut"), lines)

    def test_the_deadline_arms_are_judged_as_before(self):
        text = self.HEAD + self.PF + self.GATE % "deadline" + self.sched() + self.pf() + self.gate() + "\n"
        v, lines = self.judge(text)
        self.assertFalse([l for l in lines if "the fit" in l or "cut to a prefix" in l or "number" in l], lines)
        self.assertTrue(self.has(lines, "NOTE", "deadline gate: fits 28 (9 on a busy path), does not fit 12"), lines)


# ====================================================================================================== the reader
class TheReader(unittest.TestCase):
    """Stage 3's synthetic session (q,t,o,q of 150; every fourth request a 13-chunk hit) with an arm in fit mode: in the steady-busy
    phase every hit is cut to 5 chunks on both workers (the decision then loads the CPU prefix and recomputes the rest), one
    request has nothing fetched, one is cut again at its start on one worker; elsewhere the hit is kept whole."""
    P = "lm_zx"

    def setUp(self):
        self.np = NP.TheReader(); self.np.setUp(); self.addCleanup(self.np.fx.tearDown)
        self.root = self.np.root

    def fit_arm(self, prefix, k, ttft, uneven=False):
        name = R.arm_name(prefix, k)
        self.np.fx.arm(name, ttft=ttft)
        L = ["RLKV: SCHED RULE ACTIVE -- x", "RLKV: PREFETCH AT ARRIVAL ACTIVE -- x", "RLKV: PREFETCH NET ACTIVE -- x",
             "RLKV: PREFETCH NET %s GATE ACTIVE mode=fit -- decision 2 fetches what fits: x" % ("SELF" if k == "g" else "TWIN")]
        for i in range(0, 600, 4):
            rid = f"cmpl-rlkv{i:06d}-0-abcd"; busy = 150 <= i < 300
            L.append(f"{EC} RLKV-PF-NET-FIT req={rid} k={5 if busy else 484} pred_ms=12000 q={0 if busy else 1} rate_mbps=97 src=own backlog_mb=300 chunk_mb=16.8 rank=0 books=2")
            if busy and i == 152:                                 # nothing fits: no chunk fetched on either worker
                for w in (W0, W1):
                    L.append(f"{w} RLKV-PF-NET req={rid} act=skip why=nothing_fits keys=13 est_mb=221 q=0 fit=none k=0 kept=0 of=13 pred_ms=900")
                hc, hs, cls = 0, 13, "recompute"
            elif busy:
                for w in (W0, W1):
                    kept = 4 if (uneven and w == W1 and i == 156) else 5
                    L.append(f"{w} RLKV-PF-NET req={rid} act=queue keys={kept} est_mb=85 q=0 fit=cut k={kept} kept={kept} of=13 pred_ms=12000")
                    if i == 160 and w == W1:
                        L.append(f"{w} RLKV-PF-NET req={rid} act=recut why=busy_at_start keys=3 of=5 rate_mbps=25 left_ms=2100")
                    got = 3 if (i == 160 and w == W1) else kept
                    L += [f"{w} RLKV-PF-NET-W req={rid} keys={got} got={got} pinned={got} bytes={got * 17000000} ms=900 end=done pinned_total_gb=0.1",
                          f"{w} RLKV-PF-NET-ADM req={rid} state=partial pinned={got} of=13 bytes={got * 17000000}"]
                hc, hs, cls = 5, 8, "cpu"
            else:
                for w in (W0, W1):
                    L += [f"{w} RLKV-PF-NET req={rid} act=queue keys=13 est_mb=221 q=1 fit=whole k=484 kept=13 of=13 pred_ms=12000",
                          f"{w} RLKV-PF-NET-W req={rid} keys=13 got=13 pinned=13 bytes=221000000 ms=450 end=done pinned_total_gb=0.2",
                          f"{w} RLKV-PF-NET-ADM req={rid} state=done pinned=13 of=13 bytes=221000000"]
                hc, hs, cls = 13, 0, "cpu"
            L.append(f"{EC} RLKV-DEC req={rid} L=6761 gpu=0 hits=3328 hC={hc} hS={hs} p_us=260 rC_mbps=0 rS_mbps=540 waitS_ms=0 cut=3328 "
                     f"class={cls} tie=0 t_load_ms=0 t_rec_ms=0 rtt_us=1 rule_us=1 devq=1 twin=0 pf=1 admit_ms=20000")
        for w in (W0, W1):
            L.append(f"{w} RLKV-PF-STATS pf_on=1 pf_net_started=149 pf_net_done=149 pf_net_partial=0 pf_net_bytes=9000000000 pf_net_keys=1600 pf_net_ms=70000 "
                     f"pf_net_gate={5 if k == 'g' else 4} pf_net_gate_fit=149 pf_net_gate_skip=1 pf_net_fit_cut=36 pf_net_fit_asked=468 pf_net_fit_kept=180 "
                     f"pf_net_fit_whole=113 pf_net_fit_none=1 pf_net_fit_blind=0 pf_net_fit_recut={1 if w == W1 else 0} pf_net_fit_recut_keys={2 if w == W1 else 0}")
        L.append(f"{EC} RLKV-PF-STATS pf_on=1 pf_sent=150 pf_lookup_us=2000000 pf_net_gate={5 if k == 'g' else 4} pf_net_gate_checks=150 pf_net_gate_quiet=112 "
                 f"pf_net_gate_busy=38 pf_net_fit_checks=150 pf_net_fit_sent_none=0 pf_net_fit_sent_zero=1 pf_net_fit_books=2")
        with open(os.path.join(self.root, "logs", f"serve_lmcache_{name}.log"), "w") as fh:
            fh.write("\n".join(L) + "\n")
        return name

    def test_a_request_cut_to_a_prefix_is_read_from_the_workers_lines(self):
        name = self.fit_arm(self.P, "f", {"q": 16.0, "t": 19.0, "o": 18.0})
        tab = R.preload_table(name, self.root)
        t = tab["t"]
        self.assertEqual((t["hits"], t["hits_all_cpu"], t["hits_part_cpu"], t["hits_no_cpu"], t["recomputed"]), (37, 0, 36, 1, 1))
        self.assertEqual((t["chunks_cpu_of_part"], t["chunks_of_part"]), (36 * 5, 36 * 13))
        self.assertEqual((t["fit_mode"], t["fit_cut"], t["fit_kept"], t["fit_asked"], t["fit_whole"], t["fit_none"], t["fit_blind"]), (True, 36, 360, 936, 0, 1, 0))
        self.assertEqual((t["fit_recut"], t["fit_recut_chunks"], t["fit_uneven_k"], t["fit_uneven_kept"]), (1, 2, 0, 0))
        self.assertEqual((t["gate_refused"], t["queued"], t["partial_before"], t["finished_before"]), (1, 36, 36, 0), "a cut preload that fetched its prefix is in CPU memory in part")
        q = tab["q"]
        self.assertEqual((q["fit_whole"], q["fit_cut"], q["hits_all_cpu"], q["hits_part_cpu"], q["finished_before"]), (q["hits"], 0, q["hits"], 0, q["hits"]))
        self.assertEqual(tab["whole"]["fit_requests"], 150)

    def test_what_one_worker_held_and_the_other_did_not(self):
        """The registration's mechanism lines are read from these counts (v on lm_ty1: 214 refused by one worker only, 7,593 chunks)."""
        name = self.fit_arm(self.P, "f", {"q": 16.0, "t": 19.0, "o": 18.0})
        s = R.one_sided(name, self.root)
        self.assertEqual((s["t"]["refused_some"], s["t"]["refused_all"], s["t"]["chunks"]), (0, 1, 2), "worker 1 cut one preload again: 3 chunks against 5")
        self.assertEqual((s["q"]["refused_some"], s["q"]["refused_all"], s["q"]["chunks"], s["q"]["cpu_not_both"][0]), (0, 0, 0, 0))
        self.assertEqual(s["q"]["cpu_both"][0], R.preload_table(name, self.root)["q"]["hits"]); self.assertIsNotNone(s["q"]["cpu_both"][1])
        self.assertEqual((s["t"]["cpu_both"], s["t"]["cpu_not_both"]), ((0, None), (0, None)), "a prefix is not priced as whole in CPU memory")
        self.np.session("lm_zy", arms="v")                       # stage 3's fixture: in the busy phase worker 1 is still fetching at admission
        v = R.one_sided(R.arm_name("lm_zy", "v"), self.root)
        self.assertGreater(v["t"]["chunks"], 0); self.assertEqual(v["t"]["refused_some"], 0); self.assertGreater(v["t"]["refused_all"], 0)
        self.assertIsNone(R.one_sided(R.arm_name("lm_zw", "v"), self.root))
        out = []
        R.fit_lines("f", name, self.root, out.append)
        line = [l for l in out if "f steady busy: one worker and not the other" in l][0]
        self.assertIn("preloads refused or dropped by one worker only 0 (by every worker 1); chunks held at admission by one worker and not the other 2", line)

    def test_a_refusal_by_the_scheduler_itself_is_no_workers(self):
        name = self.fit_arm(self.P, "f", {"q": 16.0, "t": 19.0, "o": 18.0})
        with open(os.path.join(self.root, "logs", f"serve_lmcache_{name}.log"), "a") as fh:
            fh.write(f"{EC} RLKV-PF-NET req=cmpl-rlkv000002-0-abcd act=skip why=no_wait\n")
        s = R.one_sided(name, self.root)
        self.assertEqual((s["q"]["refused_some"], s["q"]["refused_all"]), (0, 1), "no lookup was sent: no worker fetched a half")
        self.assertEqual(len(R.workers_of(R.requests(R.serve_log(name, self.root)))), 2)

    def test_workers_given_or_keeping_different_numbers_are_counted(self):
        name = self.fit_arm(self.P, "f", {"q": 16.0, "t": 19.0, "o": 18.0}, uneven=True)
        t = R.preload_table(name, self.root)["t"]
        self.assertEqual((t["fit_uneven_k"], t["fit_uneven_kept"]), (1, 1))

    def test_the_per_arm_line_gains_cut_to_a_prefix_beside_refused_only_in_fit_mode(self):
        name = self.fit_arm(self.P, "f", {"q": 16.0, "t": 19.0, "o": 18.0})
        out = []
        R.preload_lines("f", name, self.root, out.append)
        busy = [l for l in out if "f steady busy:" in l][0]
        self.assertIn("the gate refused 1, cut to a prefix 36 (360 of 936 chunks kept), dropped at the start 0", busy)
        self.np.session("lm_zy", arms="v")
        out = []
        R.preload_lines("v", R.arm_name("lm_zy", "v"), self.root, out.append)
        self.assertFalse([l for l in out if "cut to a prefix" in l], "an arm in deadline mode prints the line it printed before")
        self.assertTrue([l for l in out if "the gate refused" in l and ", dropped at the start" in l])

    def test_the_fits_own_lines_per_arm(self):
        name = self.fit_arm(self.P, "g", {"q": 16.0, "t": 19.0, "o": 18.0})
        out = []
        x = R.fit_lines("g", name, self.root, out.append)
        busy = [l for l in out if "g steady busy:" in l][0]
        self.assertIn("hits 37: recomputed at admission 1; in CPU memory at admission whole 0 / in part 36 (180 of their 468 chunks) / not at all 1; "
                      "loaded from the remote tier 0", busy)
        self.assertIn("the fit, by request: kept whole 0, cut to a prefix 36 (360 of 936 chunks kept, summed over the workers), nothing fits 1, "
                      "without a number 0, cut again at the start 1 (2 chunk(s) fewer); the two workers given different numbers 0, keeping "
                      "different numbers of chunks 0", busy)
        c = [l for l in out if "the fit's counters" in l][0]
        self.assertIn("the scheduler computed a number at 150 waiting arrival(s) from 2 worker book(s) (none sent, no chunk measured yet: 0; zero sent: 1)", c)
        self.assertIn("kept whole 226, cut 72 (360 of 936 chunks kept), nothing fits 2, without a number 0, cut again at the start 1 (2 chunk(s) fewer)", c)
        self.assertEqual((x["counters"]["mode"], x["counters"]["set"]), (5, True))
        self.np.session("lm_zy", arms="u")
        out = []
        R.fit_lines("u", R.arm_name("lm_zy", "u"), self.root, out.append)
        self.assertFalse([l for l in out if "the fit" in l], "an arm that is not in fit mode gets the hits' line only")
        self.assertTrue([l for l in out if "recomputed at admission" in l and "in part" in l])
        self.assertIsNone(R.fit_lines("f", R.arm_name("lm_zw", "f"), self.root, out.append))

    def test_the_readings_side_by_side(self):
        p = self.P
        self.np.session(p, arms="vudc")                                              # v, u, d: 20 s when steadily busy; c: 22 s
        self.fit_arm(p, "f", {"q": 16.0, "t": 18.0, "o": 19.0}); self.fit_arm(p, "g", {"q": 16.0, "t": 20.0, "o": 19.0})
        r = R.fit_session(p, root=self.root, n=200)
        self.assertEqual(r["sources"], {k: p for k in "fgvudc"})
        t = r["rows"]["t"]
        self.assertEqual(sorted(k for k, v in t["means"].items() if v), sorted("fgvudc"))
        self.assertAlmostEqual(t["readings"]["f_v"]["d"][0], -2.0, delta=0.4); self.assertEqual(t["readings"]["f_v"]["verdict"], "HELPS")
        self.assertAlmostEqual(t["readings"]["f_u"]["d"][0], -2.0, delta=0.4); self.assertEqual(t["readings"]["f_u"]["verdict"], "HELPS")
        self.assertEqual(t["readings"]["g_d"]["verdict"], "LEVEL"); self.assertEqual(t["readings"]["g_c"]["verdict"], "HELPS")
        self.assertAlmostEqual(t["readings"]["g_f"]["d"][0], 2.0, delta=0.4); self.assertEqual(t["readings"]["g_f"]["verdict"], "HURTS")
        self.assertTrue(all(x["side_by_side"] for n, x in t["readings"].items() if n in ("f_v", "f_u", "g_d", "g_c", "g_f")))
        self.assertIsNone(t["readings"]["h_f"]["d"]); self.assertEqual(t["readings"]["h_f"]["verdict"], "RUNNING")
        self.assertEqual(r["rows"]["q"]["readings"]["f_v"]["verdict"], "LEVEL")
        out = []
        res = R.fit_report(p, (), (), self.root, out.append, n=100)
        text = "\n".join(out)
        for needle in ("T285 decision 2 fetches what fits", "ONE SESSION", "DESCRIBED", "none is a registered verdict",
                       "f - v", "f - u", "g - d", "g - c", "g - f", "f - u: does deciding how much to fetch beat always fetching, with the twin",
                       "f - v: does fetching what fits beat all-or-nothing, with the twin", "f steady busy: hits 37: recomputed at admission 1",
                       "v steady busy: hits", "cut to a prefix 36 (360 of 936 chunks kept)", "the preload, per arm of this session:"):
            self.assertIn(needle, text, needle)
        self.assertNotIn("not side by side", text.replace("NOT run side by side", "")); self.assertNotIn("h - f", text)
        self.assertTrue(res["one_session"]); self.assertEqual(res["controls_from"], {}); self.assertEqual(sorted(res["arms"]), sorted("fgvudc"))

    def test_tonights_session_the_fit_beside_the_lookups_arms(self):
        """p h q i (y): the fit with the lookup in one exchange against always preloading with it, with the twin and without."""
        for k, t in (("p", 20.0), ("q", 22.0), ("y", 21.0)):
            self.np.fx.arm(R.arm_name(self.P, k), ttft={"q": 16.0, "t": t, "o": 19.0})
        self.fit_arm(self.P, "h", {"q": 16.0, "t": 18.0, "o": 19.0}); self.fit_arm(self.P, "i", {"q": 16.0, "t": 22.0, "o": 19.0})
        r = R.fit_session(self.P, root=self.root, n=200)
        self.assertEqual(r["sources"], {k: self.P for k in "hipqy"})
        t = r["rows"]["t"]["readings"]
        self.assertEqual((t["h_p"]["verdict"], t["i_q"]["verdict"], t["h_y"]["verdict"], t["i_h"]["verdict"]), ("HELPS", "LEVEL", "HELPS", "HURTS"))
        self.assertAlmostEqual(t["h_p"]["d"][0], -2.0, delta=0.4); self.assertIsNone(t["f_v"]["d"])
        out = []
        R.fit_report(self.P, (), (), self.root, out.append, n=100)
        text = "\n".join(out)
        for needle in ("h - p", "i - q", "h - y", "i - h", "h f + the arrival lookup in one exchange", "i g + the arrival lookup in one exchange (no twin)",
                       "p u + the arrival lookup in one exchange", "h steady busy: hits 37", "i steady busy: one worker and not the other"):
            self.assertIn(needle, text, needle)
        self.assertNotIn("f - v", text)

    def test_an_arm_from_another_session_is_labelled_and_its_readings_are_marked(self):
        self.np.session("lm_zy", arms="vu")
        self.fit_arm(self.P, "f", {"q": 16.0, "t": 18.0, "o": 19.0})
        r = R.fit_session(self.P, controls=("lm_zy",), root=self.root, n=100)
        self.assertEqual(r["sources"], {"f": self.P, "v": "lm_zy", "u": "lm_zy"})
        self.assertFalse(r["rows"]["t"]["readings"]["f_v"]["side_by_side"]); self.assertIsNotNone(r["rows"]["t"]["readings"]["f_v"]["d"])
        out = []
        res = R.fit_report(self.P, ("lm_zy",), (), self.root, out.append, n=100)
        text = "\n".join(out)
        self.assertIn("[from lm_zy: NOT run side by side]", text); self.assertIn("-> HELPS (not side by side)", text)
        self.assertEqual(res["controls_from"], {"v": "lm_zy", "u": "lm_zy"})
        self.assertNotIn("g - d", text, "a reading with a missing arm is not printed")
        r = R.fit_session(self.P, root=self.root, n=100)                            # no controls named: nothing is borrowed
        self.assertEqual(r["sources"], {"f": self.P}); self.assertIsNone(r["rows"]["t"]["readings"]["f_v"]["d"])

    def test_a_session_that_has_not_started_reads_running_and_the_command_line(self):
        out = []
        res = R.fit_report("lm_zw", (), (), self.root, out.append, n=50)
        self.assertIn("RUNNING (no arm has a result yet)", "\n".join(out)); self.assertEqual(res["arms"], {})
        self.assertEqual(R._names_after(["--controls", "a", "b", "--reuse-recompute", "c"], "--controls"), ["a", "b"])
        self.assertEqual(R._names_after(["--controls", "a", "b", "--reuse-recompute", "c"], "--reuse-recompute"), ["c"])
        self.assertEqual(R._names_after(["x"], "--controls"), [])
        self.assertIn('a[:1] == ["--fit-session"]', read(READER))

    def test_the_older_tables_are_the_ones_they_were(self):
        self.assertEqual(R.ARMS[:9], ("t", "u", "v", "b", "c", "d", "k", "n", "a")); self.assertEqual(R.DRIVE_ARMS[:5], ("v", "d", "u", "c", "a"))
        self.assertEqual(R.FIT_ARMS, ("f", "g", "h", "i")); self.assertEqual(R.FIT_BASE, ("v", "u", "d", "c", "a", "p", "q", "y"))
        self.assertEqual([x[0] for x in R.FIT_READINGS], ["f_v", "f_u", "g_d", "g_c", "g_f", "h_f", "i_g", "h_p", "i_q", "h_y", "i_h"])
        self.np.session("lm_zy", arms="v")
        t = R.preload_table(R.arm_name("lm_zy", "v"), self.root)["t"]
        self.assertFalse(t["fit_mode"]); self.assertEqual((t["fit_cut"], t["fit_uneven_k"]), (0, 0))
        self.assertGreater(t["gate_refused"], 0)


# ====================================================================================================== the documents
class TheDocuments(unittest.TestCase):
    def test_the_registration_is_a_draft_or_binding_with_the_case_the_rule_the_readings_and_the_disclosures(self):
        t = read(NOTE)
        head = "\n".join(t.split("\n", 4)[:3])                 # DRAFT now, BINDING once the user makes it so -- the test must survive that
        self.assertTrue("DRAFT" in head or "BINDING" in head, head[:160]); self.assertIn("T285", head)
        for needle in ("lm_ty1", "13.59", "14.32", "274", "183", "601", "131", "289", "608", "556", "3,782", "11,585", "214", "275", "7,593", "4,022",
                       "1.87 M", "1.65 M", "3.53 s", "1.07 s", "207\n  of 314", "one worker and not the other", "A LEVEL f - v is a possible outcome",
                       "K = min over the workers r of max { n : (B_r + n x c_r) / R_r <= 0.8 x W }", "charged at the chunks it KEPT",
                       "|k=<K>", "before the first miss", "CUT AGAIN, not dropped", "Two changes at once",
                       "RLKV_PREFETCH_NET_TWIN_GATE=fit", "RLKV_PREFETCH_NET_SELF_GATE=fit", "| f |", "| g |", "| h |", "| i |", "h - p", "i - q",
                       "f - v: does it beat all-or-nothing?", "f - u: does deciding how much to fetch beat always fetching?", "g - d", "g - c",
                       "fails if", "2 SE", "HELPS", "LEVEL", "HURTS", "DESCRIBED", "One session", "not run side by side", "--fit-session",
                       "New code on its first live run", "RLKV_T282_ARMS", "effect_gate.py", "every-rank"):
            self.assertIn(needle, t, needle)
        self.assertNotRegex(t.lower(), r"falsif")
        for word in ("wear", "health", "smart ", "tbw", "reallocat"):
            self.assertNotIn(word, t.lower(), word)

    def test_the_readmes_and_the_names_table_carry_the_new_files(self):
        names = read(os.path.join(REPO, "docs", "NAMES.md"))
        for f in ("lmcache_hook/rlkv_net_fit.py", "docs/notes/network_decision2_fetches_what_fits_2026-12-10.md", "tests/test_rlkv_net_fit.py",
                  "tests/test_network_decision2_fetches_what_fits.py"):
            self.assertIn(f"| `{f}` | T285 |", names, f); self.assertTrue(os.path.exists(os.path.join(REPO, f)), f)
            self.assertNotRegex(os.path.basename(f), r"t\d{3}|step|stage|slide")                      # descriptive names only
        rd = read(os.path.join(NT, "README.md"))
        for needle in ("## Decision 2 fetches what fits (T285)", "RLKV_PREFETCH_NET_TWIN_GATE=fit", "RLKV_PREFETCH_NET_SELF_GATE=fit", "| f |", "| g |", "| h |", "| i |",
                       'RLKV_T282_ARMS="v f u d g c"', "analyze_network_preload.py --fit-session lm_tz1", "--controls lm_ty1", "RLKV_T281_FIT_ARMS",
                       "docs/notes/network_decision2_fetches_what_fits_2026-12-10.md", "tests/test_rlkv_net_fit.py"):
            self.assertIn(needle, rd, needle)
        self.assertIn("RLKV_PREFETCH_NET_TWIN_GATE=deadline|skip", rd, "stage 3's own lines stand")
        self.assertIn("T285", read(os.path.join(REPO, "experiments", "README.md")))
        cfg = read(os.path.join(REPO, "config", "README.md"))
        self.assertIn("`RLKV_PREFETCH_NET_TWIN_GATE=fit`, `RLKV_PREFETCH_NET_SELF_GATE=fit`", cfg); self.assertIn("`RLKV_PREFETCH_NET_TWIN_GATE=skip\\|deadline`", cfg)
        hook = read(os.path.join(REPO, "lmcache_hook", "README.md"))
        for needle in ("RLKV_PREFETCH_NET_TWIN_GATE=fit", "RLKV_PREFETCH_NET_SELF_GATE=fit", "rlkv_net_fit.py", "K = min over the workers", "`|k=`", "test_rlkv_net_fit.py"):
            self.assertIn(needle, hook, needle)
        for f in (os.path.join(REPO, "lmcache_hook", "rlkv_net_fit.py"), __file__, os.path.join(REPO, "tests", "test_rlkv_net_fit.py")):
            self.assertIn("T285", read(f).split("\n", 2)[0], f)
        self.assertIn("T285", read(READER)); self.assertIn("T285", read(RUNNER)); self.assertIn("T285", read(DRIVE_RUNNER)); self.assertIn("T285", read(DRIVE_LAUNCHER))

    def test_nothing_of_the_fit_speaks_of_a_drives_condition(self):
        for f in (NOTE, os.path.join(REPO, "lmcache_hook", "rlkv_net_fit.py"), os.path.join(REPO, "tests", "test_rlkv_net_fit.py")):
            low = read(f).lower()
            for word in ("wear", "smart ", "tbw", "reallocat"):
                self.assertNotIn(word, low, (f, word))


if __name__ == "__main__":
    unittest.main()
