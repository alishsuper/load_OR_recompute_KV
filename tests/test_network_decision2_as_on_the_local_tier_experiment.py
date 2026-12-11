"""T288 (12-11), the experiment's side of "decision 2 as on the local tier" (docs/notes/network_decision2_as_on_the_local_tier_2026-12-11.md):
the arms s w e l, their preflight, the lists, the launcher, the effect checks, the reader, the documents. The hook's side:
tests/test_network_decision2_as_on_the_local_tier.py.

Pinned here, and why:
  * THE ARMS: s is m, w is x, e is z and l is j, each plus the admission-time lookup in one exchange, and e and l plus the tail --
    nothing else; the pair of a row (s e, w l) differs in decision 2 only; no other arm carries the tail; the preflight says so on
    the real hook;
  * THE LISTS: a session that names one runs its cells in the order named, reversed in a reverse session; never in the pilot;
  * THE LAUNCHER starts them only on this registration reading BINDING, on a tree that has the switches and the reader, and
    refuses a taken session name of any session it was given;
  * THE EFFECT GATE, keyed on the tail's banner: counters present, a tail queued and -- if one ran -- a chunk fetched by the arm's
    end; NOT ACTIVE fails; a tail without the banner fails; the admission-time lookup must have answered;
  * THE READER: e - s (and the other pairs) pooled over the named sessions, the claim's bar and the sign of both sessions, the
    mechanism; also for the CPU-busy schedule; the older readings know nothing of it;
Nothing here starts an engine, touches a GPU or reads a session a run banks (lm_zx / lm_zy only). The tests must stay green after
the experiment has run: the registration may read DRAFT or BINDING."""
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
import test_network_cpu_busy_phases as CB  # noqa: E402

NT = os.path.join(REPO, "experiments", "network_tier")
RUNNER, DRIVE_RUNNER, DRIVE_LAUNCHER = PE.RUNNER, os.path.join(NT, "run_network_cache_on_a_drive.sh"), os.path.join(NT, "launch_network_cache_on_a_drive.sh")
NOTE = os.path.join(REPO, "docs", "notes", "network_decision2_as_on_the_local_tier_2026-12-11.md")
CLEAN_ENV, read = PE.CLEAN_ENV, PE.read
HAVE_LM = os.path.exists(os.path.join(REPO, ".venv_lmcache", "bin", "python3"))
ADM, TAIL, FIT = "RLKV_SCHED_NET_BATCH_LOOKUP=1", "RLKV_PREFETCH_NET_FIT_TAIL=1", {"RLKV_PREFETCH_FIT_FRAC=0.8", "RLKV_PREFETCH_RATE_WINDOW_S=60"}
EC, W0, W1 = "(EngineCore pid=1)", "(Worker_TP0 pid=2)", "(Worker_TP1 pid=3)"
OLDER = ("T", "U", "V", "B", "C", "D", "K", "N", "A", "P", "Q", "R", "Y", "F", "G", "H", "I", "M", "X", "Z", "J")
MINE = ("S", "W", "E", "L")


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

    def test_each_is_the_arm_it_extends_plus_its_switches_and_nothing_else(self):
        e = self.envs()
        for a, b, plus in (("M", "S", {ADM}), ("X", "W", {ADM}), ("Z", "E", {ADM, TAIL}), ("J", "L", {ADM, TAIL})):
            self.assertEqual((e[b] - e[a], e[a] - e[b]), (plus, set()), f"{b} is {a} plus its switches")
        self.assertEqual((e["E"] - e["S"], e["S"] - e["E"]), ({"RLKV_PREFETCH_NET_TWIN_GATE=fit", TAIL} | FIT, set()), "s and e differ in decision 2 alone")
        self.assertEqual((e["L"] - e["W"], e["W"] - e["L"]), ({"RLKV_PREFETCH_NET_SELF_GATE=fit", TAIL} | FIT, set()), "w and l too")
        for k in "WL":
            self.assertFalse([x for x in e[k] if "NET_TWIN" in x or "NET_DEV" in x or "TWIN_GATE" in x], f"{k} reads no twin and no port")
        for k in MINE:
            for x in ("RLKV_PREFETCH_NET_BATCH_LOOKUP=1", "RLKV_PREFETCH_NET_ROOM_WAIT=1", "LMCACHE_REMOTE_URL=lm://10.78.0.2:65432"):
                self.assertIn(x, e[k], k)

    def test_no_other_arm_carries_the_tail_and_the_lookups_option_does_not_set_it_twice(self):
        for extra in (None, {"RLKV_T281_SCHED_BATCH": "1"}, {"RLKV_T281_EVERY_RANK": "1"}):
            e = self.envs(extra)                                  # (asserts no variable is set twice)
            for k in OLDER + ("S", "W"):
                self.assertNotIn(TAIL, e[k], k)
            for k in MINE:
                self.assertIn(ADM, e[k], k)
        e = self.envs()
        self.assertEqual([k for k in OLDER if ADM in e[k]], [])

    # ---- the preflight on the real hook
    def preflight(self, patch=None):
        t = read(RUNNER)
        body = t[t.index("KV_HOST=10.78.0.2"):t.index("arm_env()")]
        defs = "\n".join(ln for ln in body.splitlines() if (re.match(r"^[A-Z_]+=", ln) and "$(" not in ln) or ln.startswith("twin_file()"))
        fns = t[t.index("arm_env()"):t.index("PRE_OK=1\nfor K in T U V B C D K N A; do")]
        mine = t[t.index('\nPORT_KINDS="S W E L"\n'):t.index('[ "$PRE_OK" = 1 ] || { say "ABORT: the treatment preflight FAILED for the arms of decision 2 as on the local tier')]
        for a, b in patch or ():
            self.assertEqual(fns.count(a), 1, a); fns = fns.replace(a, b)
        r = bash('say() { echo "SAY $*"; }\n' + defs + "\n" + fns + "\nPRE_OK=1\n" + mine + '\necho "PRE_OK=$PRE_OK"\n', cwd=REPO, timeout=900)
        self.assertEqual(r.returncode, 0, r.stdout[-2000:] + r.stderr[-800:])
        return r.stdout

    @unittest.skipUnless(HAVE_LM, "no lmcache venv")
    def test_the_real_preflight_passes_on_the_hook_as_it_is(self):
        said = self.preflight()
        self.assertIn("PRE_OK=1", said, said[-3000:])
        for k, want, plus in (("S", "1 1 1 1 1 1 0 0 1 0 0 0 0", "1 1 1 0"), ("W", "1 0 0 1 1 1 0 0 1 1 0 0 0", "1 1 1 0"),
                              ("E", "1 1 1 1 1 1 0 0 1 0 0 1 0", "1 1 1 1"), ("L", "1 0 0 1 1 1 0 0 1 1 0 0 1", "1 1 1 1")):
            line = [ln for ln in said.splitlines() if ln.startswith(f"SAY   preflight {k}: ")]
            self.assertEqual(len(line), 1, said[-2000:])
            self.assertIn(f"want '{want}' got '{want}'; the wait for room, the two lookups in one exchange and the fit's tail want '{plus}' got '{plus}'; "
                          f"banners that must be absent: 0; LMCache config = lm://10.78.0.2:65432 None ", line[0])
        self.assertNotIn("differ in", said); self.assertNotIn("carries", said)

    @unittest.skipUnless(HAVE_LM, "no lmcache venv")
    def test_the_preflight_fails_an_arm_that_would_not_run_as_its_name_says(self):
        said = self.preflight((('$ADM_ENV $TAIL_ENV $REMOTE_ENV";; L) echo', '$ADM_ENV $REMOTE_ENV";; L) echo'),                    # the tail missing from e,
                               (' S) echo "$ENV_T ', ' S) echo "$ENV_T $TAIL_ENV ')))                                        # and leaking into s
        self.assertIn("PRE_OK=0", said)
        self.assertIn("SAY   preflight: Z and E differ in 'RLKV_SCHED_NET_BATCH_LOOKUP=1 ' (want 'RLKV_PREFETCH_NET_FIT_TAIL=1 RLKV_SCHED_NET_BATCH_LOOKUP=1 ')", said)
        self.assertIn("SAY   preflight: M and S differ in", said); self.assertIn("SAY   preflight: arm S carries the tail's switch", said)
        self.assertIn("want '1 1 1 1' got '1 1 1 0'", said)

    def test_the_arms_and_their_preflight_are_in_the_part_the_drive_runner_loads(self):
        t = read(RUNNER); cut = t.index('\nif [ "$MODE" = pilot ]; then\n  NREQ='); i = t.index('\nPORT_KINDS="S W E L"\n')
        self.assertLess(i, cut); self.assertLess(t.index('\nROOM_KINDS="M X Z J"\n'), i); self.assertLess(i, t.index('\nFIT_KINDS="F G H I"\n'))
        self.assertLess(t.index('say "ABORT: the treatment preflight FAILED for the arms of decision 2 as on the local tier'), cut)
        self.assertNotIn("T282", t); self.assertNotIn("set -- ", t[i:t.index('\nFIT_KINDS="F G H I"\n')], "a sourced block must not reset the caller's arguments")

    # ---- the lists
    def stage4_list(self, env, pilot=False, order="forward"):
        t = read(DRIVE_RUNNER)
        seg = t[t.index("T282_ARMS=${RLKV_T282_ARMS:-v d u c a}"):t.index("say \"T282 the network tier with the remote cache on a drive, mode")]
        pre = ('say() { echo "SAY $*"; }\nLMP=lm_zx\nORDER=%s\nFIT_KINDS="F G H I"\nROOM_KINDS="M X Z J"\nPORT_KINDS="S W E L"\n' % order
               + ('DMODE=pilot\nLIST="${LMP}vu_s16b4|U"\n' if pilot else
                  'DMODE=full\nLIST="${LMP}vv_s16b4|V ${LMP}vd_s16b4|D ${LMP}vu_s16b4|U ${LMP}vc_s16b4|C ${LMP}va_s16b4|A"\n'))
        return bash(pre + seg + 'echo "LIST=$(echo $LIST)"\n', env=env).stdout

    def test_a_session_runs_the_cells_it_names_in_their_order_and_backwards_when_reversed(self):
        cells = lambda ks: "LIST=" + " ".join(f"lm_zxv{k}_s16b4|{k.upper()}" for k in ks) + "\n"  # noqa: E731
        for arms in ("s e", "s e w l", "p e q l", "e", "m s z e", "u s"):
            self.assertIn(cells(arms.split()), self.stage4_list({"RLKV_T282_ARMS": arms}), arms)
            self.assertIn(cells(arms.split()[::-1]), self.stage4_list({"RLKV_T282_ARMS": arms}, order="reverse"), arms)
        for arms, want in ((None, "vducA".lower()), ("p h q i", "phqi"), ("p m q x", "pmqx")):
            self.assertIn(cells(want), self.stage4_list({} if arms is None else {"RLKV_T282_ARMS": arms}), "a session without them is the one it was")
        out = self.stage4_list({"RLKV_T282_ARMS": "s e"}, pilot=True)
        self.assertIn("ABORT: the arms of decision 2 as on the local tier ( s e ) are not run in the pilot", out); self.assertNotIn("LIST=", out)
        self.assertIn("ABORT: RLKV_T282_ARMS takes the letters v d u c a, not 't'", self.stage4_list({"RLKV_T282_ARMS": "s t"}))

    def test_the_cache_server_is_asked_for_the_batched_query_before_such_a_cell_and_the_reader_runs_after_the_session(self):
        t, d = read(RUNNER), read(DRIVE_RUNNER)
        self.assertIn('case "$2" in P|Q|R|Y|H|I|M|X|Z|J|S|W|E|L) ;; *) return 0;; esac', t)
        cell = d[d.index("\nrun_cell() {"):]; cell = cell[:cell.index("\n}\n")]
        line = [ln for ln in cell.splitlines() if 'case "$2" in S|W|E|L) ctl exists' in ln]
        self.assertEqual(len(line), 1)
        pre = 'LOG=/dev/null; SETUP_DISK=x\nalert() { echo "ALERT $2"; }\nctl() { return ${CTL_RC:-0}; }\nf() { local ARM=$1\n' + line[0] + '\necho WENT-ON; }\n'
        self.assertIn("WENT-ON", bash(pre + "f a S\n").stdout); self.assertIn("WENT-ON", bash(pre + "f a P\n", env={"CTL_RC": "1"}).stdout)
        out = bash(pre + "f a E; echo rc=$?\n", env={"CTL_RC": "1"}).stdout
        self.assertIn("ALERT NO_BATCHED_QUERY", out); self.assertIn("rc=3", out)
        self.assertIn('if [ -n "$PORT_NAMED" ]; then', d); self.assertIn('analyze_network_preload.py --port-session "$LMP"', d)


# ====================================================================================================== the launcher
class TheLauncher(unittest.TestCase):
    def setUp(self):
        self.t = read(DRIVE_LAUNCHER)
        i = self.t.index("ROOM_NOTE="); self.seg = self.t[i:self.t.index('IFS="|" read -r -a SESSIONS', i)]
        self.pre = 'stop() { echo "STOP $1"; exit 1; }\nFIT_NOTE=docs/notes/network_decision2_fetches_what_fits_2026-12-10.md\n'

    HOOK = ("PREFETCH NET ROOM WAIT ACTIVE", "PREFETCH NET FIT TAIL ACTIVE", "SCHED NET BATCH LOOKUP", "GATE ACTIVE mode=fit", "PREFETCH NET BATCH LOOKUP")

    def run_it(self, arms, status="BINDING", hook=HOOK, reader="--port-session\n"):
        tmp = tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup); d = tmp.name
        for sub in ("lmcache_hook", "tools/analysis", "docs/notes"):
            os.makedirs(os.path.join(d, sub))
        for path, text in (("lmcache_hook/rlkv_prefetch.py", "\n".join(hook)), ("tools/analysis/analyze_network_preload.py", reader),
                           ("docs/notes/" + os.path.basename(NOTE), "# x\n\n**Status: %s since x**\n" % status)):
            with open(os.path.join(d, path), "w") as fh:
                fh.write(text)
        return bash(self.pre + self.seg + "echo PASSED\n", cwd=d, env={} if arms is None else {"RLKV_T282_ARMS": arms}).stdout

    def test_named_they_need_this_registration_binding_the_switches_and_the_reader_and_no_other_session_needs_any_of_it(self):
        for arms in (None, "v d u c a", "p y q", "p h q i"):
            self.assertEqual(self.run_it(arms, status="DRAFT", hook=(), reader=""), "PASSED\n", arms)
        for arms in ("s e", "s e w l", "l"):
            self.assertEqual(self.run_it(arms), "PASSED\n")
            self.assertIn("does not read 'Status: BINDING' -- RLKV_T282_ARMS names an arm of decision 2 as on the local tier (s w e l)", self.run_it(arms, status="DRAFT"))
        for gone in self.HOOK[:4]:
            out = self.run_it("s e", hook=tuple(x for x in self.HOOK if x != gone))
            self.assertIn("STOP", out, gone); self.assertIn("is not on the tree", out, gone)
        self.assertIn("STOP the reader has no --port-session", self.run_it("s e", reader=""))

    def test_the_real_hook_and_the_real_reader_have_what_it_asks_for_and_it_asks_before_the_launch_gate(self):
        hook = read(os.path.join(REPO, "lmcache_hook", "rlkv_prefetch.py"))
        for needle in self.HOOK:
            self.assertIn(needle, hook)
        self.assertIn("--port-session", read(PE.READER))
        self.assertIn("PORT_NOTE=docs/notes/" + os.path.basename(NOTE), self.t)
        self.assertLess(self.t.index("PORT_NOTE="), self.t.index('tools/guards/chain_gate.sh "$RUNNER"'))

    def test_a_taken_name_of_any_of_its_sessions_stops_it(self):
        t = self.t; i = t.index('IFS="|" read -r -a SESSIONS'); loop = t[i:t.index('if [ "${RLKV_T282_SCHEDULE:-link}" = cpu ]; then', i)]
        tmp = tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup); d = tmp.name
        os.makedirs(os.path.join(d, "results", "prefetch_ceiling")); os.makedirs(os.path.join(d, "logs"))
        go = lambda arms: bash('stop() { echo "STOP $1"; exit 1; }\nSESSIONS_STR="zx forward|zy reverse"\n' + loop + "echo PASSED\n", cwd=d, env={"RLKV_T282_ARMS": arms}).stdout  # noqa: E731
        self.assertEqual(go("s e"), "PASSED\n")
        with open(os.path.join(d, "results", "prefetch_ceiling", "lm_zyve_s16b4.json"), "w") as fh:
            fh.write("{}")
        self.assertIn("STOP results/prefetch_ceiling/lm_zyve_s16b4.json exists -- the session name is taken", go("s e"))
        self.assertEqual(go("s"), "PASSED\n", "a cell the session does not name is not asked for")


# ====================================================================================================== the effect gate
class TheEffectGate(H.TheEffectGate):
    FIT = "RLKV: PREFETCH NET TWIN GATE ACTIVE mode=fit -- decision 2 fetches what fits: x\n"
    BANNER = "RLKV: PREFETCH NET FIT TAIL ACTIVE -- the chunks of a hit past the number that fits (K) x\n"
    ADM = "RLKV: SCHED NET BATCH LOOKUP ACTIVE timeout_ms=300 ctl=10.78.0.2:65433 -- x\n"

    def tail(self, **kw):
        base = dict(queued=30, started=22, keys=95, bytes=1600000000, ms=4200, stale=9, gap=0, nothing=0, only_admitted=4, end_done=12, end_admitted=5, end_no_room=2,
                    end_preempted=2, end_fail=1)
        base.update(kw)
        return "RLKV-PF-STATS pf_net_tail_on=1 " + " ".join(f"pf_net_tail_{k}={v}" for k, v in base.items()) + "\n"

    def judge(self, text, n=300):
        _v, lines = self.eg._judge("lm_zxve_s16b4", text, n, lmcache=True)
        return [l for l in lines if "tail" in l or "admission-time lookup" in l]

    def base(self, fit=True):
        return self.HEAD + self.PF + (self.FIT if fit else "") + self.sched() + self.pf()

    def test_an_arm_that_fetched_tails_passes_and_says_how_they_ended(self):
        lines = self.judge(self.base() + self.BANNER + self.tail())
        self.assertFalse([l for l in lines if "FAIL" in l], lines)
        self.assertTrue(self.has(lines, "PASS", "the fit's tail rides on the remote preload's banner and on the gate's in fit mode"), lines)
        self.assertTrue(self.has(lines, "PASS", "the fit's tails (one worker's): pf_net_tail_queued=30, taken up 22 time(s), 95 chunk(s) fetched (1.6 GB in 4.2 s); the turns "
                                                "ended: the hit's last chunk 12, admitted 5, no pinned room 2, a first-pass preload came 2, a chunk did not come 1; its request "
                                                "admitted or dropped before its turn 9"), lines)

    def test_none_queued_or_none_fetched_is_a_note_while_it_runs_and_a_fail_at_the_end(self):
        for kw, why in ((dict(queued=0, started=0, keys=0), "no tail was queued: the arm is always preload under the tail's name"),
                        (dict(queued=8, started=5, keys=0), "every tail that ran fetched nothing: the arm is the fit without its tail")):
            text = self.base() + self.BANNER + self.tail(**kw)
            lines = self.judge(text)
            self.assertFalse([l for l in lines if "FAIL" in l], lines); self.assertTrue(self.has(lines, "NOTE", "judged at the end of the arm"), lines)
            self.assertTrue(self.has(self.judge(text + self.END, n=2000), "FAIL", why), kw)
        self.assertFalse([l for l in self.judge(self.base() + self.BANNER + self.tail(queued=8, started=0, keys=0) + self.END, n=2000) if "FAIL" in l], "queued and none ran")

    def test_its_counters_must_be_in_the_stats_line_and_it_is_not_judged_before_300_requests(self):
        self.assertTrue(self.has(self.judge(self.base() + self.BANNER), "FAIL", "the counters of the fit's tail (pf_net_tail_queued, pf_net_tail_keys) are not in the stats line"))
        self.assertEqual([l for l in self.judge(self.base() + self.BANNER + self.tail(queued=0, keys=0), n=120) if "pf_net_tail_queued=" in l], [])

    def test_not_active_the_tail_without_the_fit_and_a_tail_without_the_banner_fail(self):
        self.assertTrue(self.has(self.judge(self.base() + "RLKV: PREFETCH NET FIT TAIL NOT ACTIVE -- x\n" + self.tail(queued=0, started=0)), "FAIL", "the fit's tail is NOT ACTIVE"))
        self.assertTrue(self.has(self.judge(self.base(fit=False) + self.BANNER + self.tail()), "FAIL", "the fit's tail rides on the remote preload's banner and on the gate's in fit mode"))
        for kw in (dict(queued=3, started=0), dict(queued=0, started=3)):
            self.assertTrue(self.has(self.judge(self.base() + self.tail(**kw)), "FAIL", "an arm without the banner of the fit's tail shows"), kw)

    def test_an_arm_without_it_is_judged_as_before(self):
        full = lambda text: self.eg._judge("lm_zxvh_s16b4", text, 300, lmcache=True)  # noqa: E731
        self.assertEqual(self.judge(self.base()), [])
        self.assertEqual(full(self.base()), full(self.base() + self.tail(**{k: 0 for k in ("queued", "started", "keys", "bytes", "ms", "stale", "end_done")})))

    def test_the_admission_time_lookup_must_have_answered_and_its_fallbacks_are_counted(self):
        abl = lambda n, f: "RLKV-PF-STATS pf_net_abl_on=1 pf_net_abl_lookups=%d pf_net_abl_keys=900 pf_net_abl_found=800 pf_net_abl_us=700000 pf_net_abl_us_max=9000 pf_net_abl_fallbacks=%d pf_net_abl_errors=0\n" % (n, f)  # noqa: E731
        self.assertTrue(self.has(self.judge(self.base() + self.ADM + abl(280, 2)), "PASS", "the admission-time lookup's remote part is answered in one exchange: pf_net_abl_lookups=280"))
        self.assertTrue(self.has(self.judge(self.base() + self.ADM + abl(0, 280)), "FAIL", "NO lookup was answered by the batched query"))
        self.assertTrue(self.has(self.judge(self.base() + self.ADM + abl(20, 280) + self.END, n=2000), "FAIL", "more admission-time lookups fell back (280) than were answered"))
        self.assertTrue(self.has(self.judge(self.base() + "RLKV: SCHED NET BATCH LOOKUP NOT ACTIVE -- x\n"), "FAIL", "the admission-time lookup's batched query is NOT ACTIVE"))


for _name in [n for n in dir(H.TheEffectGate) if n.startswith("test_")]:       # the inherited ones run in their own module
    setattr(TheEffectGate, _name, None)


# ====================================================================================================== the reader
class TheReader(unittest.TestCase):
    LINK = "q,t,q,o,q,t,q,o,q,o"

    def setUp(self):
        self.t = CB.Tree(self)

    def arm(self, prefix, k, gain=None, schedule=LINK, tail=True):
        """One arm of 2,000 requests; gain {letter: seconds}; every 10th request a hit, whole in CPU memory, in part, not at all in turn."""
        name = R.arm_name(prefix, k); letters = schedule.split(","); self.t.cot(name, schedule, 200, [])
        self.t.ttft(name, [12.0 + (i % 11) * 0.2 + (gain or {}).get(letters[i // 200], 0.0) + (0.05 if (i * 7) % 3 else -0.05) for i in range(2000)])
        L = []
        for j, i in enumerate(range(0, 2000, 10)):
            rid = f"cmpl-rlkv{i:06d}-0-abcd"; hc, hs, cls = ((13, 0, "cpu"), (6, 7, "cpu"), (0, 13, "recompute"))[j % 3]
            for w, n in ((W0, hc), (W1, max(0, hc - 1))):
                L += [f"{w} RLKV-PF-NET req={rid} act=queue keys=13 est_mb=221", f"{w} RLKV-PF-NET-ADM req={rid} state=partial pinned={n} of=13 bytes=1"]
            L.append(f"{EC} RLKV-DEC req={rid} L=6761 gpu=0 hits=3328 hC={hc} hS={hs} p_us=260 rC_mbps=0 rS_mbps=540 waitS_ms=0 cut=3328 class={cls} tie=0 t_load_ms=0 "
                     f"t_rec_ms=0 rtt_us=25000 rule_us=1 devq=1 pf=1 admit_ms=9000")
        for w in (W0, W1):
            L.append(f"{w} RLKV-PF-STATS pf_on=1 pf_no_room=1 pf_net_room_on=1 pf_net_room_waits=40 pf_net_room_got=35 pf_net_room_admitted=4 pf_net_room_timeouts=1 "
                     "pf_net_room_wait_ms=50000 pf_net_abl_on=1 pf_net_abl_lookups=800 pf_net_abl_us=2000000 pf_net_abl_us_max=40000 pf_net_abl_fallbacks=3 pf_net_abl_errors=1"
                     + (" pf_net_tail_on=1 pf_net_tail_queued=90 pf_net_tail_started=70 pf_net_tail_keys=300 pf_net_tail_bytes=5000000000 pf_net_tail_ms=11000 pf_net_tail_stale=25 "
                        "pf_net_tail_end_done=40 pf_net_tail_end_admitted=20 pf_net_tail_end_no_room=6 pf_net_tail_end_preempted=3 pf_net_tail_end_fail=1" if tail and k in "el" else ""))
        with open(os.path.join(self.t.root, "logs", f"serve_lmcache_{name}.log"), "w") as fh:
            fh.write("\n".join(L) + "\n")

    def report(self, *prefixes, n=200):
        buf = io.StringIO(); r = R.port_report(list(prefixes), root=self.t.root, out=lambda s: buf.write(s + "\n"), n=n)
        return buf.getvalue(), r

    def test_two_sessions_of_s_and_e_pooled_with_each_sessions_own_and_the_claims_bar(self):
        for p, g in (("lm_zx", -0.6), ("lm_zy", -0.4)):
            self.arm(p, "s"); self.arm(p, "e", {"t": g, "o": g, "q": g})
        text, r = self.report("lm_zx", "lm_zy")
        x = r["readings"]["whole"]["readings"]["e_s"]
        self.assertAlmostEqual(x["d"][0], -0.5); self.assertEqual((x["d"][2], x["verdict"], x["same_sign"]), (4000, "HELPS", True))
        self.assertEqual(list(r["readings"]), ["q", "t", "o", "whole"]); self.assertEqual(r["readings"]["t"]["readings"]["e_s"]["d"][2], 800)
        self.assertEqual(r["claims"]["e_s"], {"beats": True, "costs_nothing": True, "two_sessions": True}); self.assertNotIn("l_w", r["claims"])
        self.assertRegex(text, r'the claim "decision 2 beats always preload on the same path", with the twin: STANDS \(e - s -0\.50 \+- 0\.\d\d, the bar -0\.\d\d s; the sessions agree in sign\); "it costs nothing against always preload": STANDS')
        self.assertIn("e - s -0.50", text); self.assertNotIn("  l - w", text); self.assertNotIn("  e - p", text)

    def test_the_claim_fails_when_the_sessions_disagree_or_the_difference_is_short_of_the_bar_or_positive(self):
        for p, g in (("lm_zx", -3.0), ("lm_zy", 0.5)):
            self.arm(p, "s"); self.arm(p, "e", {c: g for c in "qto"})
        text, r = self.report("lm_zx", "lm_zy")
        self.assertEqual(r["claims"]["e_s"]["beats"], False); self.assertIn("FAILS", text); self.assertIn("the sessions DISAGREE in sign", text)
        for p in ("lm_zx", "lm_zy"):
            self.arm(p, "e", {c: 1.0 for c in "qto"})
        _t, r = self.report("lm_zx", "lm_zy")
        self.assertEqual((r["claims"]["e_s"]["beats"], r["claims"]["e_s"]["costs_nothing"], r["readings"]["whole"]["readings"]["e_s"]["verdict"]), (False, False, "HURTS"))
        self.arm("lm_zx", "e"); text, r = self.report("lm_zx")
        self.assertFalse(r["claims"]["e_s"]["beats"]); self.assertIn("ONE session so far: no registered verdict", text)

    def test_an_arm_in_one_session_only_is_paired_in_that_session(self):
        for p in ("lm_zx", "lm_zy"):
            self.arm(p, "s"); self.arm(p, "e")
        self.arm("lm_zx", "w"); self.arm("lm_zx", "l", {"t": -1.0}); self.arm("lm_zx", "p")
        text, r = self.report("lm_zx", "lm_zy")
        w = r["readings"]["whole"]["readings"]
        self.assertEqual((w["l_w"]["d"][2], w["s_w"]["d"][2], w["s_p"]["d"][2]), (2000, 2000, 2000)); self.assertIsNone(w["l_w"]["same_sign"]); self.assertIsNone(w["l_q"]["d"])
        self.assertIn("[only in lm_zx]", text); self.assertIn("l - w", text)

    def test_the_cpu_busy_schedule_is_read_by_its_own_phase_types(self):
        self.arm("lm_zx", "s", schedule=CB.SCHEDULE); self.arm("lm_zx", "e", {"x": -2.0}, schedule=CB.SCHEDULE)
        text, r = self.report("lm_zx")
        self.assertEqual(list(r["readings"]), ["q", "t", "c", "x", "whole"])
        self.assertAlmostEqual(r["readings"]["x"]["readings"]["e_s"]["d"][0], -2.0); self.assertEqual(r["readings"]["c"]["readings"]["e_s"]["d"][2], 400)
        self.assertIn("link + CPU", text); self.assertNotIn("on-off", text)

    def test_the_mechanism(self):
        self.arm("lm_zx", "s"); self.arm("lm_zx", "e"); text, r = self.report("lm_zx")
        m = r["mechanism"]["lm_zx"]
        self.assertEqual((m["e"]["tail"]["queued"], m["e"]["tail"]["keys"], m["e"]["tail"]["end_done"], m["s"]["tail"]["set"]), (180, 600, 80, False), "summed over the workers")
        self.assertEqual((m["e"]["room"]["waits"], m["e"]["admission_lookup"]["abl_lookups"], m["e"]["admission_lookup"]["abl_ms_mean"], m["e"]["admission_lookup"]["abl_fallbacks"]), (80, 1600, 2.5, 6))
        self.assertEqual(m["e"]["admission_rtt"]["whole"], (200, 25.0))
        w = m["s"]["phases"]["whole"]; self.assertEqual((w["hits"], w["hits_all_cpu"], w["hits_part_cpu"], w["hits_no_cpu"], w["recomputed"]), (200, 67, 67, 66, 66))
        self.assertEqual(m["s"]["one_sided"]["whole"]["chunks"], 134)
        self.assertIn("    e lm_zx the fit's tail (workers summed): queued 180, taken up 140 time(s), 600 chunk(s) fetched (10.0 GB in 22 s); the turns ended: the hit's last chunk 80, "
                      "admitted 40, no pinned room 12, a first-pass preload came 6, a chunk did not come 2; its request admitted or dropped before its turn 50\n", text)
        self.assertNotIn("    s lm_zx the fit's tail", text)
        self.assertIn("waits for pinned room 80 (100 s; room returned 70, ended by the admission 8, by the cap 2); fetches ended for room 2; the lookup at admission: 1600 answered in "
                      "one exchange, mean 2.5 ms (longest 40), fallbacks 6 (2 failed exchange(s)); as the rule timed it 25 ms a decision (5 s in all); chunks held at admission by one "
                      "worker and not the other 134", text)
        self.assertIn("    s lm_zx whole run  : hits 200: in CPU memory at admission whole 67 (34 %), in part 67, none 66; recomputed at admission 66 (33 %); the lookup at admission 25 ms; "
                      "one worker only 134 chunk(s)", text)

    def test_a_tail_missing_from_its_arm_or_in_another_is_said(self):
        self.arm("lm_zx", "s"); self.arm("lm_zx", "e", tail=False); text, _r = self.report("lm_zx")
        self.assertIn("    e lm_zx NO TAIL in this arm's log -- it should carry one", text)
        log = os.path.join(self.t.root, "logs", "serve_lmcache_lm_zxvs_s16b4.log")
        with open(log, "a") as fh:
            fh.write(f"{W0} RLKV-PF-STATS pf_net_tail_on=1 pf_net_tail_queued=1\n")
        self.assertIn("UNEXPECTED: this arm must carry no tail", self.report("lm_zx")[0])

    def test_a_session_without_the_arms_reads_running_and_the_command_line(self):
        text, r = self.report("lm_zx")
        self.assertIn("arms: RUNNING (no arm has a result yet)", text); self.assertEqual((r["mechanism"], r["claims"]), ({}, {}))
        self.assertIn('if a[:1] == ["--port-session"] and len(a) >= 2 and not a[1].startswith("--"):', read(PE.READER))
        out = subprocess.run([sys.executable, PE.READER, "--port-session"], capture_output=True, text=True, env=CLEAN_ENV)
        self.assertEqual(out.returncode, 2); self.assertIn("--port-session PREFIX [PREFIX ...]", out.stdout)

    def test_the_older_readings_know_nothing_of_the_new_arms(self):
        for k in R.PORT_ARMS:
            self.assertNotIn(k, R.ALL_ARMS + R.FIT_ARMS + R.FIT_BASE + R.ROOM_ARMS + R.ROOM_BASE)


# ====================================================================================================== the documents
class TheDocuments(unittest.TestCase):
    def test_the_registration_is_a_draft_or_binding_with_its_case_arms_sessions_readings_and_limits(self):
        t = read(NOTE); head = "\n".join(t.split("\n", 5)[:5])
        self.assertTrue("Status: DRAFT" in head or "Status: BINDING" in head, head[:200])
        for needle in ("T288", "## 1. The question", "## 2. The case from the logs", "## 3. What changes", "## 4. Arms", "## 5. Sessions", "## 6. Readings", "## 7. Checks", "## 8. Limits",
                       "| s |", "| **e** |", "| w, l |", "e - s", "l - w", "fails if", "-2 SE", "disagree in sign", "not run in these sessions", 'RLKV_T282_ARMS="s e"',
                       "--port-session", "RLKV_PREFETCH_NET_FIT_TAIL=1", "RLKV_SCHED_NET_BATCH_LOOKUP=1", "RLKV_PREFETCH_NET_ROOM_WAIT=1", "-0.1 +- 0.13", "LEVEL", "one worker"):
            self.assertIn(needle, t, needle)
        self.assertNotRegex(t.lower(), r"falsif")
        for word in ("wear", "health", "tbw", "worn"):
            self.assertNotIn(word, t.lower(), word)

    def test_the_maps_name_it_and_the_file_names_carry_no_number_of_a_task(self):
        rd = read(os.path.join(NT, "README.md")); cfg = read(os.path.join(REPO, "config", "README.md")); names = read(os.path.join(REPO, "docs", "NAMES.md"))
        self.assertIn("## Decision 2 as on the local tier (T288)", rd); self.assertIn('RLKV_T282_ARMS="s e"', rd)
        self.assertIn("| `RLKV_PREFETCH_NET_FIT_TAIL=1` | **under construction (T288", cfg)
        self.assertIn("RLKV_PREFETCH_NET_FIT_TAIL=1", read(os.path.join(REPO, "lmcache_hook", "README.md")))
        self.assertIn("T288", read(os.path.join(REPO, "experiments", "README.md")))
        for path in (NOTE, __file__, os.path.join(REPO, "tests", "test_network_decision2_as_on_the_local_tier.py")):
            self.assertTrue(os.path.exists(path), path); self.assertNotRegex(os.path.basename(path), r"(?i)(t\d{3}|step\d|slide\d|stage\d)")
            self.assertIn("| `%s` | T288 |" % os.path.relpath(path, REPO), names)

    def test_no_reader_call_here_uses_a_session_a_run_banks(self):
        self.assertNotRegex(read(__file__), r'(report|arm|arm_name)\(\[?"lm_[a-y]')


if __name__ == "__main__":
    unittest.main()
