"""T283 (2026-12-09, step 26b): the preload started just in time at two sizes of the CPU tier --
experiments/just_in_time_preload/run_just_in_time_preload.sh, its launcher, the reader tools/analysis/analyze_just_in_time_preload.py
and the registration docs/notes/just_in_time_preload_2026-12-09.md.

Pinned: the runner is its donor (experiments/real_data_loader/run_real_data_loader.sh) line for line except the named changes; the
schedule has no SSD phase, the writer command is `false`, the CPU job is the driver's default (the synthetic one); the arm table --
four arms, their kinds, their CPU tiers, forward and reverse, the pilot's two arms of 600, the selection by RLKV_T283_ARMS and its
refusal of half a pair; each arm's env; the CPU tier reaches the engine from the arm's own field; the preflight's wants and the per-arm
check (run here on synthetic serve logs); the runner stops at logs/DRIVE_HOLD and passes the launch gate's room check, and does NOT
declare itself free of SSD writes; the launcher holds on T283_GO, needs a BINDING registration for the sessions and not for the pilot;
the reader's words on synthetic results (in a temporary root, under names no run banks); the registration reads DRAFT or BINDING and
carries a "fails if" for every reading.
"""
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
import _paths  # noqa: E402,F401 -- every tools/* subfolder on sys.path
import analyze_just_in_time_preload as J  # noqa: E402

D = os.path.join(REPO, "experiments", "just_in_time_preload")
RUNNER_PATH = os.path.join(D, "run_just_in_time_preload.sh")
LAUNCHER_PATH = os.path.join(D, "launch_just_in_time_preload.sh")
NOTE = os.path.join(REPO, "docs", "notes", "just_in_time_preload_2026-12-09.md")


def read(p):
    with open(p) as fh:
        return fh.read()


RUN, LAUNCH = read(RUNNER_PATH), read(LAUNCHER_PATH)
DONOR = read(os.path.join(REPO, "experiments", "real_data_loader", "run_real_data_loader.sh"))


def code(text):
    return [l for l in text.splitlines() if l.strip() and not l.lstrip().startswith("#")]


def bash(script, cwd=None, env=None):
    return subprocess.run(["bash", "-c", script], cwd=cwd, capture_output=True, text=True, env=env, timeout=60)


class TheRunnerIsItsDonorButForTheNamedChanges(unittest.TestCase):
    def test_it_parses(self):
        for p in (RUNNER_PATH, LAUNCHER_PATH):
            self.assertEqual(subprocess.run(["bash", "-n", p]).returncode, 0, p)
            self.assertTrue(os.access(p, os.X_OK), p)

    def test_every_other_donor_line_is_kept(self):
        mine = set(code(RUN))
        missing = [l for l in code(DONOR) if l not in mine]
        changed = ('case "$PHASE" in llama31)', "LOG=logs/t278_real_loader_", 'mkdir "$LOCK"', 'COTENANT_SCHEDULE="q,c,q,c,q,c,q,c,q,c"', "CPUJOB_CMD=",
                   '[ "$COTENANT_PH" = 200 ]', "CPU_SELF=", 'echo "$CPU_SELF"', "|| { say \"ABORT: the treatment preflight FAILED -- the data loader",
                   'say "  T278: the data loader', 'say "T278 a real data loader', "say \"OTHER USER'S WORK", "touch logs/T278_HOLD",
                   'RLKV_COTENANT_CPUJOB="$CPUJOB_CMD', "run_cell() { MNS=$2;", 'say "cell $1:', "for K in N A E S; do",
                   'say "T260/T261/T267 preflight PASSED', "LIST=", "IFS='|' read -r ARM MB LD WL NREQ KIND", "[ -f logs/T278_HOLD ]",
                   'case "$KIND" in N)', 'run_cell "$ARM" "$MB"', "tools/analysis/analyze_real_data_loader.py --session", 'echo "=== T278 COMPLETE')
        unexplained = [l for l in missing if not any(c in l for c in changed)]
        self.assertEqual(unexplained, [], "lines of the donor changed without being named here")
        self.assertLessEqual(len(missing), 26, "more donor lines changed than the named ones")

    def test_the_task_and_the_donor_are_named_at_the_top(self):
        head = RUN.split("\n", 40)
        self.assertIn("T283", head[1]); self.assertIn("LLAMA-3.1-8B", head[1])
        self.assertIn("---- the donor's header (T278), kept for the lineage:", RUN)
        self.assertIn("T283", LAUNCH.split("\n", 3)[1])
        for f in (RUNNER_PATH, LAUNCHER_PATH, NOTE, J.__file__):
            self.assertNotRegex(os.path.basename(f), r"t\d{3}|step|stage|slide")          # descriptive names only

    def test_no_ssd_phase_the_writer_cannot_start_and_the_cpu_job_is_the_synthetic_one(self):
        self.assertIn('COTENANT_SCHEDULE="q,c,q,c,q,c,q,c,q,c"', RUN)
        self.assertIn('[ "$DMODE" = pilot ] && COTENANT_SCHEDULE="q,c,q"', RUN)
        for sched in re.findall(r'COTENANT_SCHEDULE="([^"]*)"', "\n".join(code(RUN))):
            self.assertNotRegex(sched, r"[sb]", sched)                                    # no s, no b letter in any schedule
            self.assertRegex(sched, r"^[qc](,[qc])*$")
        self.assertIn("COTENANT_FOOT_GB=0", RUN)
        self.assertIn("  RLKV_COTENANT_WRITER=false \\\n  bash tools/cotenants/cotenant_schedule.sh", RUN)
        self.assertNotIn("RLKV_COTENANT_CPUJOB=", "\n".join(code(RUN)), "the driver's default CPU job (tools/cotenants/cpu_cotenant.py)")
        self.assertNotIn("data_loader_cotenant", "\n".join(code(RUN)))
        self.assertIn("tools/cotenants/cpu_cotenant.py --workers 1 --buf-mb 16 --secs 2", RUN)
        self.assertIn('! echo "$COTENANT_SCHEDULE" | grep -q "[sb]"', RUN)
        self.assertEqual(RUN.count('--schedule "$COTENANT_SCHEDULE"'), 2, "both effect checks of the other job carry the schedule")
        driver = read(os.path.join(REPO, "tools", "cotenants", "cotenant_schedule.sh"))
        self.assertIn('CPUJOB=${RLKV_COTENANT_CPUJOB:-".venv/bin/python3 tools/cotenants/cpu_cotenant.py --workers $NW --buf-mb 256"}', driver)

    def test_it_writes_the_ssd_tier_and_says_so_to_the_guards(self):
        self.assertNotIn("# NO SSD WRITER:", RUN, "this runner writes the local tier through LMCache")
        self.assertIn("LMCACHE_LOCAL_DISK=file://$LM_DISK_DIR/ LMCACHE_MAX_LOCAL_DISK_SIZE=$LM_DISK_GB", RUN)
        loop = re.search(r"^for C in \$LIST; do\n(.*?)^done", RUN, re.S | re.M).group(1)
        hold, alert, cell = loop.find("[ -f logs/DRIVE_HOLD ] && {"), loop.find("[ -f logs/ARM_ALERT ] && {"), loop.find('run_cell "$ARM"')
        self.assertTrue(0 <= hold < cell and 0 <= alert < cell, (hold, alert, cell))
        self.assertIn("break;", loop[hold:loop.find("\n", hold)]); self.assertIn("break;", loop[alert:loop.find("\n", alert)])
        self.assertIn("[ -f logs/T283_HOLD ] && {", loop); self.assertNotIn("T278_HOLD", "\n".join(code(RUN)))
        # the launch gate counts the tier's residue as room only for a runner that clears both scratch directories itself
        self.assertIn('find "${LM_DISK_DIR:?}" -mindepth 1 -delete', RUN); self.assertIn('find "${TIER_DIR:?}" -mindepth 1 -delete', RUN)
        gate = read(os.path.join(REPO, "tools", "guards", "chain_gate.sh"))
        self.assertIn("grep -qF 'find \"${LM_DISK_DIR:?}\" -mindepth 1 -delete' \"$f\"", gate)

    def test_t283_names(self):
        self.assertIn("LOG=logs/t283_jit_preload_${SUFFIX}${PHASE}_chain.log; LOCK=logs/.t283_jit_preload_${SUFFIX}${PHASE}.lock", RUN)
        self.assertIn("tools/analysis/analyze_just_in_time_preload.py $([ \"$DMODE\" = pilot ] && echo --pilot || echo --session) \"$LMP\"", RUN)
        self.assertIn('echo "=== T283 COMPLETE $PHASE $SUFFIX mode=$DMODE ($ARMS) ===" >> $LOG', RUN)
        self.assertNotIn("=== T278 COMPLETE", RUN)


LIST_BLOCK = RUN[RUN.index("NREQ_ARM=2000;"):RUN.index('say "cell order ($ORDER)')]


def arm_list(mode="full", order="forward", arms=None):
    env = {"PATH": os.environ["PATH"]}
    if arms is not None:
        env["RLKV_T283_ARMS"] = arms
    r = bash('say() { echo "SAY $*"; }\nLMP=lm_zx1; P=v; WL=hiloc4800T3L; DMODE=%s; ORDER=%s\n%s\nfor C in $LIST; do echo "CELL $C"; done\n'
             % (mode, order, LIST_BLOCK), env=env)
    cells = [l[5:].split("|") for l in r.stdout.splitlines() if l.startswith("CELL ")]
    return cells, r.stdout, r.returncode


class TheArmTable(unittest.TestCase):
    def test_four_arms_their_kinds_and_their_tiers(self):
        cells, out, rc = arm_list()
        self.assertEqual(rc, 0, out)
        self.assertEqual([c[0] for c in cells], ["lm_zx1vh4_s16b4", "lm_zx1vj4_s16b4", "lm_zx1vh2_s16b4", "lm_zx1vj2_s16b4"])
        self.assertEqual([(c[5], c[6]) for c in cells], [("SA", "4"), ("SJ", "4"), ("SA", "2"), ("SJ", "2")])
        for c in cells:
            self.assertEqual(c[1:5], ["4", "stoch_a_w16", "hiloc4800T3L", "2000"], c)

    def test_reverse_is_the_same_arms_backwards(self):
        cells, out, rc = arm_list(order="reverse")
        self.assertEqual([c[0][7:9] for c in cells], ["j2", "h2", "j4", "h4"])

    def test_the_pilot_is_the_tight_pair_of_600(self):
        cells, out, rc = arm_list(mode="pilot")
        self.assertEqual([(c[0][7:9], c[4], c[5], c[6]) for c in cells], [("h2", "600", "SA", "2"), ("j2", "600", "SJ", "2")])

    def test_the_selection_keeps_the_lists_order_and_whole_pairs(self):
        self.assertEqual([c[0][7:9] for c in arm_list(arms="j2 h2")[0]], ["h2", "j2"])
        self.assertEqual([c[0][7:9] for c in arm_list(arms="h4 j4")[0]], ["h4", "j4"])
        self.assertEqual([c[0][7:9] for c in arm_list(arms="h4 j4", mode="pilot")[0]], ["h4", "j4"])
        cells, out, rc = arm_list(arms="h4 j2")
        self.assertNotEqual(rc, 0); self.assertIn("names one arm of the 4 GB pair without the other", out); self.assertEqual(cells, [])
        cells, out, rc = arm_list(arms="h2 s")
        self.assertNotEqual(rc, 0); self.assertIn("takes h4 j4 h2 j2 k4, not 's'", out)

    def test_each_arms_env(self):
        self.assertIn('ACCT_ENV="RLKV_PREFETCH_PIN_ACCT=1"; JIT_ENV="RLKV_PREFETCH_JIT=1 RLKV_PREFETCH_JIT_MARGIN_S=4"', RUN)
        self.assertIn('ENV_SA="$ENV_S $ACCT_ENV"; ENV_SJ="$ENV_SA $JIT_ENV"', RUN)
        self.assertIn('SA) E="$ENV_SA";; SJ) E="$ENV_SJ";; SK) E="$ENV_SK";; esac', RUN)
        # ENV_S is the donor's (the published full system's): its building lines are kept, whole
        for l in code(DONOR):
            if l.startswith(("ENV_Q=", "NP_ENV=", "F2_ENV=", "RR_ENV=", "NOW_ENV=", "DEVQ_ENV=", "FAST_ENV=")) or "ENV_S=\"$ENV_S $FAST_ENV" in l:
                self.assertIn(l, RUN, l[:60])

    def test_the_cpu_tier_reaches_the_engine_from_the_arms_own_field(self):
        self.assertIn("IFS='|' read -r ARM MB LD WL NREQ KIND CPUGB <<< \"$C\"", RUN)
        self.assertIn('run_cell "$ARM" "$MB" "$LD" "$WL" "$E" "$NREQ" "$KIND" "$CPUGB"; ARMS="$ARMS $ARM"', RUN)
        self.assertIn("LM_REQS=$6; CUR_KIND=$7; LM_CPU_GB=${8:?", RUN)
        self.assertIn("env PYTHONHASHSEED=0 LMCACHE_LOCAL_CPU=True LMCACHE_MAX_LOCAL_CPU_SIZE=$LM_CPU_GB ", RUN)
        self.assertIn('tools/run/check_mem_budget.py --cpu-gb "$LM_CPU_GB" --tp "$TP"', RUN)
        self.assertNotIn("PIN_FRAC=0.25 ", RUN.split('ENV_SA="$ENV_S $ACCT_ENV"')[1], "the pinned share is not touched after the arms are built")


class ThePreflightAndTheArmCheck(unittest.TestCase):
    def test_the_preflight_wants(self):
        self.assertIn('for A in "SA 4" "SJ 4" "SA 2" "SJ 2"; do', RUN)
        self.assertIn('grep -c "PREFETCH PINNED MEMORY ACCOUNTING ACTIVE budget_bytes=$BUD "', RUN)
        self.assertIn('grep -c "pinned at most $(( $2 / 2 )).0 GB of the $2 GB tier"', RUN)
        self.assertIn('grep -c "PREFETCH JUST IN TIME ACTIVE margin_s=4 "', RUN)
        self.assertIn('S_PLAIN=$(t260_banners "$ENV_S" | grep -cE "JUST IN TIME|PINNED MEMORY ACCOUNTING")', RUN)
        self.assertIn('[ "${S_PLAIN:-1}" = 0 ] || { say "ABORT: the T283 preflight FAILED', RUN)
        self.assertIn('[ -z "$T283_BAD" ] || { say "ABORT: the T283 preflight FAILED', RUN)
        self.assertLess(RUN.index('[ -z "$T283_BAD" ]'), RUN.index("NREQ_ARM=2000;"), "the preflight ends before any arm is listed")
        hook = read(os.path.join(REPO, "lmcache_hook", "rlkv_prefetch.py"))
        for banner in ("RLKV: PREFETCH JUST IN TIME ACTIVE margin_s=%g ", "RLKV: PREFETCH PINNED MEMORY ACCOUNTING ACTIVE budget_bytes=%d ",
                       "RLKV: PREFETCH JUST IN TIME NOT ACTIVE", "pinned at most %.1f GB of the %.0f GB tier"):
            self.assertIn(banner, hook, banner)

    def test_the_arm_check_runs_in_the_run_and_at_the_end(self):
        self.assertEqual(RUN.count('t283_arm_check "$ARM" "$SL" >> $LOG 2>&1 ||'), 2)
        wd = RUN[RUN.index("EDONE=0; for i in $(seq 1 300)"):RUN.index("done ) & local WD=$!")]
        self.assertIn('t283_arm_check "$ARM" "$SL"', wd); self.assertIn("tools/guards/effect_gate.py \"$ARM\" --at \"$EDONE\"", wd)
        self.assertIn('touch "logs/.effect_fail_${ARM}"; pkill -TERM -f "${B}ient.py"; }   # T283-4', wd)

    FN = RUN[RUN.index("t283_arm_check() {"):RUN.index("lm_arm() { # tag disk_on extra_env")]

    def check(self, kind, gb, text):
        with tempfile.NamedTemporaryFile("w", suffix=".log", delete=False) as fh:
            fh.write(text); path = fh.name
        try:
            r = bash("%s\nCUR_KIND=%s; LM_CPU_GB=%s\nt283_arm_check lm_zx1vxx_s16b4 %s\n" % (self.FN, kind, gb, path))
        finally:
            os.unlink(path)
        return r.returncode, r.stdout

    @staticmethod
    def serve(gb, jit, stat_budget=None):
        bud = gb * 1024 ** 3 // 2
        t = ("RLKV: PREFETCH AT ARRIVAL ACTIVE -- Scheduler.add_request (pinned at most %d.0 GB of the %d GB tier, released after 120 s)\n"
             "RLKV: PREFETCH PINNED MEMORY ACCOUNTING ACTIVE budget_bytes=%d -- accounting only (T283)\n" % (gb // 2, gb, bud))
        st = "pf_on=1 pf_no_room=3 pf_acct=1 pf_budget_bytes=%d pf_pin_mbs=77 pf_hold_mbs=80" % (bud if stat_budget is None else stat_budget)
        if jit:
            t += "RLKV: PREFETCH JUST IN TIME ACTIVE margin_s=4 -- a preload accepted at arrival is started later (T283)\n"
            st += " pf_jit_on=1 pf_jit_delayed=9 pf_jit_at_once=1"
        return t + "(Worker_TP0 pid=5) RLKV-PF-STATS %s\n(Worker_TP1 pid=6) RLKV-PF-STATS %s\n" % (st, st)

    def test_each_kind_at_each_tier_passes_as_registered(self):
        for kind, gb, jit in (("SA", 4, False), ("SJ", 4, True), ("SA", 2, False), ("SJ", 2, True)):
            rc, out = self.check(kind, gb, self.serve(gb, jit))
            self.assertEqual(rc, 0, (kind, gb, out)); self.assertIn("as registered", out)

    def test_the_wrong_tier_fails(self):
        rc, out = self.check("SA", 2, self.serve(4, False))                               # the tight arm started at the registered size
        self.assertNotEqual(rc, 0); self.assertIn("no accounting banner with budget_bytes=1073741824", out)
        self.assertIn("pinned at most 1.0 GB of the 2 GB tier", out)
        rc, out = self.check("SA", 2, self.serve(2, False, stat_budget=2147483648))       # one rank printing another budget
        self.assertNotEqual(rc, 0); self.assertIn("pf_budget_bytes=1073741824", out)

    def test_the_wrong_kind_fails(self):
        rc, out = self.check("SJ", 2, self.serve(2, False))
        self.assertNotEqual(rc, 0); self.assertIn("a just-in-time arm without its banner", out)
        rc, out = self.check("SA", 2, self.serve(2, True))
        self.assertNotEqual(rc, 0); self.assertIn("an arrival-time arm carries the just-in-time banner or its counters", out)

    def test_no_serve_log_fails(self):
        r = bash("%s\nCUR_KIND=SA; LM_CPU_GB=4\nt283_arm_check lm_zx1vxx_s16b4 /nonexistent/serve.log\n" % self.FN)
        self.assertNotEqual(r.returncode, 0)


class TheLauncher(unittest.TestCase):
    def test_held_on_the_users_word(self):
        self.assertIn("[ -f logs/T283_GO ] || touch logs/T283_HOLD", LAUNCH)
        self.assertIn('[ -f logs/T283_GO ] || stop "logs/T283_GO is absent', LAUNCH)
        self.assertIn("RUNNER=experiments/just_in_time_preload/run_just_in_time_preload.sh", LAUNCH)
        self.assertIn("NOTE=docs/notes/just_in_time_preload_2026-12-09.md", LAUNCH)

    def test_the_sessions_and_the_pilot(self):
        self.assertIn('pilot) DEF="llama31 jtp1 forward"; DEF_ARMS="h2 j2";;', LAUNCH)
        self.assertIn('full) DEF="llama31 jt1 forward|llama31 jt2 reverse"; DEF_ARMS="h4 j4 h2 j2";;', LAUNCH)
        self.assertIn('RLKV_T283_MODE=$MODE RLKV_T283_ARMS="$ARMS_STR" bash "$RUNNER" "$S_PHASE" "$SFX" "$S_ORDER"', LAUNCH)

    def test_the_sessions_need_a_binding_registration_and_the_pilot_does_not(self):
        seg = LAUNCH[LAUNCH.index('if [ "$MODE" = full ]; then'):]
        seg = seg[:seg.index("\nfi") + 3]
        self.assertIn('head -5 "$NOTE" 2>/dev/null | grep -q "Status: BINDING" || stop', seg)
        self.assertLess(LAUNCH.index('grep -q "Status: BINDING"'), LAUNCH.index("tools/guards/chain_gate.sh"))

    def test_it_refuses_on_an_alert_or_a_drive_hold_and_runs_the_gate(self):
        self.assertIn('[ -f logs/ARM_ALERT ]  && stop', LAUNCH)
        self.assertIn('[ -f logs/DRIVE_HOLD ] && stop', LAUNCH)
        self.assertIn('if [ -f logs/DRIVE_HOLD ]; then say "DRIVE_HOLD appeared before $SFX', LAUNCH)
        self.assertIn('if [ -f logs/ARM_ALERT ]; then say "ARM_ALERT appeared before $SFX', LAUNCH)
        self.assertIn('if ! tools/guards/chain_gate.sh "$RUNNER" >> "$LOG" 2>&1; then', LAUNCH)
        self.assertIn('[ "$(git rev-parse --abbrev-ref HEAD)" = "main" ] || stop', LAUNCH)

    def test_the_session_names_must_be_unused_unless_resumed(self):
        self.assertIn("for K in h4 j4 h2 j2 k4; do", LAUNCH)
        self.assertIn('[ -f "results/prefetch_ceiling/$A.json" ] && [ ! -f logs/T283_RESUME ] && stop', LAUNCH)

    def test_it_waits_for_any_other_launcher_and_not_for_itself(self):
        self.assertIn("grep -v 'launch_just_in_time_preloa[d]'", LAUNCH)
        self.assertIn("while others; do sleep 60; done", LAUNCH)
        e = "vl" + "lm se" + "rve"
        self.assertNotIn(e, LAUNCH); self.assertNotIn(e, "\n".join(code(RUN)[:0]))       # the split literal only

    def test_the_schedule_check_reads_the_values_not_the_comments(self):
        line = next(l for l in LAUNCH.splitlines() if "COTENANT_SCHEDULE=" in l and l.lstrip().startswith("!"))
        check = line.split("||")[0].strip()

        def refused(runner_text):
            with tempfile.NamedTemporaryFile("w", suffix=".sh", delete=False) as fh:
                fh.write(runner_text); path = fh.name
            ok = bash(check.replace('"$RUNNER"', '"%s"' % path)).returncode == 0
            os.unlink(path)
            return not ok
        self.assertFalse(refused(RUN), "the real runner's clean schedules are refused")
        self.assertTrue(refused('COTENANT_SCHEDULE="q,s,c,b"   # quiet\n'))
        self.assertTrue(refused('[ "$DMODE" = pilot ] && COTENANT_SCHEDULE="q,b,q"\n'), "the pilot's schedule is read too")
        self.assertFalse(refused('COTENANT_SCHEDULE="q,c,q,c"   # no SSD-busy phase, both busy never\n'))

    def test_what_must_be_on_the_tree(self):
        for needle in ('grep -q "PREFETCH JUST IN TIME ACTIVE" lmcache_hook/rlkv_prefetch.py', 'grep -q "PREFETCH PINNED MEMORY ACCOUNTING ACTIVE" lmcache_hook/rlkv_prefetch.py',
                       'grep -q "PREFETCH JUST IN TIME ACTIVE" tools/guards/effect_gate.py', "analyze_just_in_time_preload cpu_cotenant cotenant_probe"):
            self.assertIn(needle, LAUNCH, needle)
        for s in ("T278_GO", "T278_HOLD", "data_loader_cotenant", "analyze_real_data_loader", "minchars20000"):
            self.assertNotIn(s, LAUNCH, s)


# ------------------------------------------------------------------------------------------------------------------ the reader
WANT_BANNERS = "".join("RLKV: %s x\n" % b for b in J.WANT)


def fake_arm(root, prefix, k, ttft, nreq=2000, schedule=J.SCHEDULE, pin_mbs=1000.0, no_room=200, peak=None, jit=None, banner_budget=None,
             done=400, stale=20, room_waits=0, cpu_only=500, mixed=50, disk_only=450, margin=None, never=60):
    """One banked arm in a temporary root: its result file, serve log (banners, two workers' stats, the engine core's, decision lines),
    the driver's log and the CPU sampler -- as the runner leaves them."""
    arm = J.arm_name(prefix, k)
    os.makedirs(os.path.join(root, "results", "prefetch_ceiling"), exist_ok=True); os.makedirs(os.path.join(root, "logs"), exist_ok=True)
    with open(os.path.join(root, "results", "prefetch_ceiling", arm + ".json"), "w") as fh:
        json.dump({"results": [{"index": i, "ttft": ttft(i), "error": None} for i in range(nreq)]}, fh)
    bud = J.budget_bytes(k) if banner_budget is None else banner_budget
    jit = J.JIT[k] if jit is None else jit
    t = WANT_BANNERS + "RLKV: PREFETCH PINNED MEMORY ACCOUNTING ACTIVE budget_bytes=%d -- accounting only\n" % bud
    st = ("pf_on=1 pf_no_room=%d pf_stale=%d pf_unpinned_at_admission=%d pf_skip_late=2 pf_rr_started=%d pf_acct=1 pf_budget_bytes=%d pf_pin_mbs=%d "
          "pf_hold_mbs=%d pf_pin_peak_bytes=%d pf_hold_peak_bytes=%d pf_acct_ms=%d"
          % (no_room, stale, done, done + stale, bud, pin_mbs, pin_mbs * 1.1, bud if peak is None else peak, bud if peak is None else peak, 3600000))
    if jit:
        margin = (6 if k == "k4" else 4) if margin is None else margin                    # T283-7: k4 starts with the margin 6 s
        t += "RLKV: PREFETCH JUST IN TIME ACTIVE margin_s=%d -- held\n" % margin
        st += (" pf_jit_on=1 pf_jit_margin_ms=%d pf_jit_delayed=380 pf_jit_at_once=40 pf_jit_never=%d pf_jit_released=320 pf_jit_gone=%d "
               "pf_jit_delay_ms_sum=4940000 pf_jit_delay_ms_max=21000 pf_jit_done_at_adm=%d pf_jit_late_at_adm=%d" % (margin * 1000, never, never, done, stale))
    for w in (0, 1):
        t += "(Worker_TP%d pid=%d) RLKV-PF-STATS pf_on=1 pf_no_room=1 pf_acct=1 pf_budget_bytes=%d pf_pin_mbs=3\n" % (w, 10 + w, bud)   # an earlier line
        t += "(Worker_TP%d pid=%d) RLKV-PF-STATS %s\n" % (w, 10 + w, st)
    t += ("(EngineCore pid=9) RLKV-PF-STATS pf_on=1 pf_sent=1700 pf_admit_cpu_only=%d pf_admit_mixed=%d pf_admit_disk_only=%d pf_admit_no_hit=0\n"
          % (cpu_only, mixed, disk_only))
    t += "(APIServer pid=8) RLKV-PF-STATS pf_on=1 pf_sent=0 pf_admit_cpu_only=0 pf_no_room=0 final=1\n"
    for i in range(0, nreq, 2):
        t += ("(EngineCore pid=9) RLKV-DEC req=cmpl-rlkv%06d-0-abc L=6761 gpu=0 hits=3328 hC=%d hS=%d p_us=273 class=cpu\n"
              % (i, 13 if i % 4 == 0 else 0, 0 if i % 4 == 0 else 13))
    t += "No eviction candidates found in local cpu backend. Waiting\n" * room_waits
    with open(os.path.join(root, "logs", "serve_lmcache_%s.log" % arm), "w") as fh:
        fh.write(t)
    phases = [p for p, c in enumerate(schedule) if c == "c"]
    cot = "".join("CPU ON at feed %d phase %d (job pid 1, 44 workers)\nCPUJOB START t=%d workers=44 buf_mb=256\nCPUJOB END t=%d workers=44 secs=600\n"
                  "CPU OFF at feed %d phase %d\n" % (200 * p, p, 1000 * p, 1000 * p + 600, 200 * p + 200, p + 1) for p in phases) + "DRIVER END\n"
    with open(os.path.join(root, "logs", "cotenant_%s.log" % arm), "w") as fh:
        fh.write(cot)
    with open(os.path.join(root, "logs", "cpu_busy_%s.csv" % arm), "w") as fh:
        fh.write("t,busy_pct\n" + "".join("%d,95.0\n" % (1000 * p + s) for p in phases for s in range(20, 590, 10)))
    return arm


def base(i):
    return 15.0 + (i % 25) * 0.2 + (i // 200) % 2 * 4.0                                  # quiet ~17.4 s, CPU busy ~21.4 s


def session(root, prefix, d2=0.0, d4=0.0, mem2=0.5, mem4=0.36, **kw):
    fake_arm(root, prefix, "h4", base, pin_mbs=1000, **kw)
    fake_arm(root, prefix, "j4", lambda i: base(i) + d4 + 0.01 * ((i * 7) % 5 - 2), pin_mbs=1000 * mem4, no_room=30, **kw)
    fake_arm(root, prefix, "h2", lambda i: base(i) + 0.8, pin_mbs=900, no_room=600, **kw)
    fake_arm(root, prefix, "j2", lambda i: base(i) + 0.8 + d2 + 0.01 * ((i * 7) % 5 - 2), pin_mbs=900 * mem2, no_room=150, **kw)


class TheReader(unittest.TestCase):
    def test_the_three_words_at_two_standard_errors(self):
        self.assertEqual(J.verdict((-1.0, 0.2)), "HELPS"); self.assertEqual(J.verdict((-0.3, 0.2)), "LEVEL")
        self.assertEqual(J.verdict((0.3, 0.2)), "LEVEL"); self.assertEqual(J.verdict((0.5, 0.2)), "HURTS")
        self.assertEqual(J.verdict(None), "NOT READ"); self.assertEqual(J.verdict((0.5, None)), "NOT READ")

    def test_the_arms_the_schedule_and_the_budgets(self):
        self.assertEqual(J.KINDS, ("h4", "j4", "h2", "j2")); self.assertEqual(J.SESSIONS, ("lm_jt1", "lm_jt2")); self.assertEqual(J.PILOT, "lm_jtp1")
        self.assertEqual("".join(J.SCHEDULE), "qcqcqcqcqc"); self.assertEqual("".join(J.PILOT_SCHEDULE), "qcq")
        self.assertEqual([J.budget_bytes(k) for k in J.KINDS], [2 * 1024 ** 3, 2 * 1024 ** 3, 1024 ** 3, 1024 ** 3])
        self.assertEqual(J.arm_name("lm_zx1", "j2"), "lm_zx1vj2_s16b4")
        self.assertEqual([J.cond_of(i) for i in (0, 199, 200, 399, 1600, 1999, 2500)], ["q", "q", "c", "c", "q", "c", "q"])
        self.assertEqual([J.cond_of(i, J.PILOT_SCHEDULE) for i in (0, 200, 400, 600)], ["q", "c", "q", "q"])

    def test_nothing_banked_reads_running(self):
        with tempfile.TemporaryDirectory() as d:
            os.makedirs(os.path.join(d, "results", "prefetch_ceiling")); os.makedirs(os.path.join(d, "logs"))
            r, sessions = J.reading(root=d, prefixes=["lm_zx1", "lm_zx2"])
            self.assertEqual((r["r1"], r["r3"], r["r2"]), ("RUNNING", "RUNNING", {"4": "RUNNING", "2": "RUNNING"}))
            self.assertEqual(sessions, [{}, {}])

    def test_two_sessions_tight_tier_helps_registered_tier_level_memory_freed(self):
        with tempfile.TemporaryDirectory() as d:
            session(d, "lm_zx1", d2=-0.6); session(d, "lm_zx2", d2=-0.5)
            lines = []
            r = J.report(root=d, out=lines.append, prefixes=["lm_zx1", "lm_zx2"])
            self.assertEqual(r["not_read"], [], r["not_read"])
            self.assertEqual((r["r1"], r["r3"]), ("HELPS", "LEVEL")); self.assertEqual(r["r2"], {"4": "FREES", "2": "FREES"})
            self.assertAlmostEqual(r["pairs"]["j2-h2"]["whole"][0], -0.55, places=2)
            self.assertAlmostEqual(r["pairs"]["j2-h2"]["q"][0], -0.55, places=2); self.assertAlmostEqual(r["pairs"]["j2-h2"]["c"][0], -0.55, places=2)
            self.assertEqual([round(x[0], 2) for x in r["per_session"]["j2-h2"]], [-0.6, -0.5])
            self.assertEqual(r["r2_rows"]["4"], [(0.18, 0.5), (0.18, 0.5)])                    # MB x s a request: 360 / 2,000 against 1,000 / 2,000
            text = "\n".join(lines)
            for needle in ("R1 THE TIGHT TIER (j2 - h2, TTFT over the whole run): HELPS", "R2 PINNED MEMORY: at 4 GB FREES", "at 2 GB FREES",
                           "R3 THE REGISTERED TIER (j4 - h4, TTFT over the whole run): LEVEL", "never started 60", "no room (pf_no_room) 600 a worker",
                           "hits in CPU memory at admission: 50 % of the preloaded requests (500 CPU / 50 mixed / 450 SSD), chunks whole 50 %"):
                self.assertIn(needle, text, needle)

    def test_per_arm_means_and_a_workers_memory(self):
        with tempfile.TemporaryDirectory() as d:
            session(d, "lm_zx1")
            a = J.one_arm("lm_zx1", "h2", root=d)
            self.assertAlmostEqual(a["ttft"]["q"][0], 15.0 + 2.4 + 0.8, places=2); self.assertAlmostEqual(a["ttft"]["c"][0], 15.0 + 2.4 + 4.8, places=2)
            self.assertAlmostEqual(a["ttft"]["whole"][0], 15.0 + 2.4 + 2.8, places=2); self.assertGreater(a["ttft"]["whole"][1], 0)
            m = a["mem"]
            self.assertEqual((m["workers"], m["budget_bytes"], m["budgets"]), (2, 1024 ** 3, [1024 ** 3]))
            self.assertEqual(m["pin_mbs"], 900, "each worker's LAST line, not an earlier one, and never the API server's zeros")
            self.assertAlmostEqual(m["pin_mbs_req"], 0.45); self.assertAlmostEqual(m["mean_pinned_bytes"], 900e6 / 3600.0)
            self.assertEqual(m["peak_pinned_bytes"], 1024 ** 3); self.assertEqual((m["no_room"], m["done_at_adm"], m["late_at_adm"]), (600, 400, 20))
            self.assertEqual(m["jit"], {}); self.assertEqual(m["admit"]["cpu_share"], 50.0)
            j = J.one_arm("lm_zx1", "j2", root=d)["mem"]["jit"]
            self.assertEqual((j["delayed"], j["at_once"], j["never"]), (380, 40, 60))

    def test_hurts_and_not_freed(self):
        with tempfile.TemporaryDirectory() as d:
            session(d, "lm_zx1", d2=0.7, d4=0.6, mem4=0.9, mem2=1.2)
            r, _ = J.reading(root=d, prefixes=["lm_zx1"])
            self.assertEqual((r["r1"], r["r3"]), ("HURTS", "HURTS")); self.assertEqual(r["r2"], {"4": "NOT FREED", "2": "NOT FREED"})

    def test_the_4_gb_bar_is_a_quarter_less_in_every_session(self):
        with tempfile.TemporaryDirectory() as d:
            session(d, "lm_zx1", mem4=0.5); session(d, "lm_zx2", mem4=0.8)
            r, _ = J.reading(root=d, prefixes=["lm_zx1", "lm_zx2"])
            self.assertEqual(r["r2"]["4"], "NOT FREED", "one session above 0.75 x")
            self.assertEqual(J.R2_FACTOR_4GB, 0.75)

    def test_an_arm_that_fails_a_check_makes_its_pair_not_read_and_only_its_pair(self):
        with tempfile.TemporaryDirectory() as d:
            session(d, "lm_zx1", d2=-0.6)
            fake_arm(d, "lm_zx1", "j2", lambda i: base(i), jit=False)                         # the just-in-time arm without its banner
            r, _ = J.reading(root=d, prefixes=["lm_zx1"])
            self.assertEqual(r["r1"], "NOT READ"); self.assertEqual(r["r2"]["2"], "NOT READ"); self.assertEqual(r["r3"], "LEVEL")
            self.assertTrue(any("just-in-time banner is missing" in x for x in r["not_read"]), r["not_read"])
            fake_arm(d, "lm_zx1", "h4", base, banner_budget=1024 ** 3)                        # the registered arm at the tight budget
            r, _ = J.reading(root=d, prefixes=["lm_zx1"])
            self.assertEqual(r["r3"], "NOT READ"); self.assertTrue(any("half of the 4 GB tier" in x for x in r["not_read"]))

    def test_one_pair_alone_is_read_on_its_own_arms(self):
        with tempfile.TemporaryDirectory() as d:
            fake_arm(d, "lm_zx1", "h2", base); fake_arm(d, "lm_zx1", "j2", lambda i: base(i) - 0.5 + 0.01 * (i % 3), pin_mbs=400)
            r, _ = J.reading(root=d, prefixes=["lm_zx1"])
            self.assertEqual((r["r1"], r["r2"]["2"]), ("HELPS", "FREES")); self.assertEqual((r["r3"], r["r2"]["4"]), ("RUNNING", "RUNNING"))

    def test_the_pilot(self):
        with tempfile.TemporaryDirectory() as d:
            kw = dict(nreq=600, schedule=J.PILOT_SCHEDULE)
            fake_arm(d, "lm_zxp", "h2", base, no_room=180, **kw)
            fake_arm(d, "lm_zxp", "j2", lambda i: base(i) - 0.4 + 0.01 * (i % 3), pin_mbs=300, no_room=20, room_waits=7, **kw)
            lines = []
            r = J.pilot("lm_zxp", root=d, out=lines.append)
            self.assertEqual(r["not_read"], [], r["not_read"])
            q = r["pilot"]
            self.assertEqual((q["banked"], q["checks"], q["binds"], q["jit_acts"]), (True, True, True, True))
            self.assertEqual(q["room_waits"], {"h2": 0, "j2": 7})
            text = "\n".join(lines)
            self.assertIn("P1 both arms banked and every check passed: YES", text); self.assertIn("P2 the tight tier binds", text)
            self.assertIn("described, no bar", text)
            fake_arm(d, "lm_zxp", "h2", base, no_room=0, peak=200 * 1024 ** 2, **kw)           # the budget never filled: the tier does not bind
            self.assertFalse(J.pilot("lm_zxp", root=d, out=lambda *_: None)["pilot"]["binds"])

    def test_the_main_entry_points(self):
        with tempfile.TemporaryDirectory() as d:
            out = os.path.join(d, "r.json")
            keep = J.REPO
            try:
                J.REPO = d
                os.makedirs(os.path.join(d, "results", "prefetch_ceiling")); os.makedirs(os.path.join(d, "logs"))
                r = J.reading(root=d, prefixes=["lm_zx1"])[0]
                self.assertEqual(r["r1"], "RUNNING")
            finally:
                J.REPO = keep
            p = subprocess.run([sys.executable, J.__file__, "--pilot", "lm_zxp", "--json", out], capture_output=True, text=True, cwd=REPO, timeout=120)
            self.assertEqual(p.returncode, 0, p.stderr[-400:]); self.assertIn("T283 PILOT lm_zxp", p.stdout)
            self.assertIn("pilot", json.load(open(out)))


class TheRegistrationAndTheIndexes(unittest.TestCase):
    def test_the_registration_is_a_draft_or_binding_and_every_reading_can_fail(self):
        t = read(NOTE)
        head = t.split("\n", 4)[2] + t.split("\n", 4)[0]          # DRAFT before the pilot, BINDING after it: this test survives the task's own run
        self.assertTrue("DRAFT" in head or "BINDING" in head, head[:120])
        self.assertIn("Status: ", head); self.assertIn("T283", head)
        for needle in ("## 1. The question", "**R1, the tight tier, TTFT:**", "**R2, pinned memory:**", "**R3, the registered tier, TTFT:**",
                       "HELPS", "LEVEL", "HURTS", "FREES", "NOT READ", "RUNNING", "lm_jt1", "lm_jt2", "lm_jtp1", "q c q c q c q c q c",
                       "**h4**", "**j4**", "**h2**", "**j2**", "RLKV_PREFETCH_JIT=1", "RLKV_PREFETCH_JIT_MARGIN_S=4", "RLKV_PREFETCH_PIN_ACCT=1",
                       "The prediction is the replay's", "The co-tenant is synthetic", "there is no SSD-busy phase, and it is one model",
                       "logs/DRIVE_HOLD", "logs/T283_GO", "0.75 x h4"):
            self.assertIn(needle, t, needle)
        self.assertGreaterEqual(t.count("**fails if**"), 4, "R1, R2 at each tier, R3")
        self.assertEqual(float(re.search(r"j4 <= ([0-9.]+) x h4", t).group(1)), J.R2_FACTOR_4GB, "the bar in the note is the reader's")
        self.assertNotIn("falsif", t.lower())

    def test_the_readmes_and_the_names_table_carry_the_new_files(self):
        names = read(os.path.join(REPO, "docs", "NAMES.md"))
        for f in ("experiments/just_in_time_preload/run_just_in_time_preload.sh", "experiments/just_in_time_preload/launch_just_in_time_preload.sh",
                  "tools/analysis/analyze_just_in_time_preload.py", "docs/notes/just_in_time_preload_2026-12-09.md",
                  "tests/test_prefetch_just_in_time.py", "tests/test_run_just_in_time_preload.py"):
            self.assertIn(f"| `{f}` | T283 |", names, f)
            self.assertTrue(os.path.exists(os.path.join(REPO, f)), f)
        self.assertIn("| `just_in_time_preload/` | T283 |", read(os.path.join(REPO, "experiments", "README.md")))
        self.assertIn("`analyze_just_in_time_preload.py`", read(os.path.join(REPO, "tools", "README.md")))
        cfg = read(os.path.join(REPO, "config", "README.md"))
        self.assertIn("| `RLKV_PREFETCH_JIT=1` (+ `RLKV_PREFETCH_JIT_MARGIN_S` 4) |", cfg); self.assertIn("| `RLKV_PREFETCH_PIN_ACCT=1` |", cfg)
        self.assertIn("### The preload started just in time (under test, T283; off by default)", read(os.path.join(REPO, "lmcache_hook", "README.md")))
        rd = read(os.path.join(D, "README.md"))
        for needle in ("touch logs/T283_GO; RLKV_T283_MODE=pilot setsid nohup bash experiments/just_in_time_preload/launch_just_in_time_preload.sh &",
                       "touch logs/T283_GO; setsid nohup bash experiments/just_in_time_preload/launch_just_in_time_preload.sh &", 'RLKV_T283_ARMS="h2 j2"',
                       "docs/notes/just_in_time_preload_2026-12-09.md", "--pilot [lm_jtp1]", "lm_jt1", "lm_jt2", "logs/DRIVE_HOLD"):
            self.assertIn(needle, rd, needle)

    def test_nothing_in_the_new_files_speaks_of_the_drive_beyond_what_is_measured(self):
        new_header = RUN[:RUN.index("---- the donor's header (T278)")]
        for name, text in (("the runner's header", new_header), ("the launcher", LAUNCH), ("the note", read(NOTE)), ("the README", read(os.path.join(D, "README.md"))),
                           ("the reader", read(J.__file__))):
            low = text.lower()
            for word in ("wear", "smart ", "tbw", "reallocat", "aging", "old drive", "failing", "worn"):
                self.assertNotIn(word, low, (name, word))



# ------------------------------------------------------------------------------------------------ T283-7 (12-15): the margin 6 s
NOTE6 = os.path.join(REPO, "docs", "notes", "just_in_time_margin_6s_2026-12-15.md")


class TheMarginSixArm(unittest.TestCase):
    """Arm k4 = j4 with RLKV_PREFETCH_JIT_MARGIN_S=6 at 4 GB, beside its control j4; run only when named; the default runs unchanged."""

    def test_k4_runs_only_when_named_beside_its_control_j4(self):
        self.assertEqual([c[0][7:9] for c in arm_list()[0]], ["h4", "j4", "h2", "j2"], "the default list does not run k4")
        cells, out, rc = arm_list(arms="j4 k4")
        self.assertEqual(rc, 0, out)
        self.assertEqual([(c[0][7:9], c[5], c[6]) for c in cells], [("j4", "SJ", "4"), ("k4", "SK", "4")])
        for c in cells:
            self.assertEqual(c[1:5], ["4", "stoch_a_w16", "hiloc4800T3L", "2000"], c)
        self.assertEqual([c[0][7:9] for c in arm_list(arms="j4 k4", order="reverse")[0]], ["k4", "j4"])
        self.assertEqual([c[0][7:9] for c in arm_list(arms="k4 j4")[0]], ["j4", "k4"], "the list's order, not the naming's")
        self.assertEqual([c[0][7:9] for c in arm_list(arms="h4 j4 k4")[0]], ["h4", "j4", "k4"])
        for bad in ("k4", "h4 k4", "k4 h2 j2"):
            cells, out, rc = arm_list(arms=bad)
            self.assertNotEqual(rc, 0, bad); self.assertIn("names k4 without its control j4", out); self.assertEqual(cells, [])

    def test_its_env_and_its_preflight_only_when_named(self):
        self.assertIn('JIT6_ENV="RLKV_PREFETCH_JIT=1 RLKV_PREFETCH_JIT_MARGIN_S=6"; ENV_SK="$ENV_SA $JIT6_ENV"', RUN)
        self.assertIn('JIT_ENV="RLKV_PREFETCH_JIT=1 RLKV_PREFETCH_JIT_MARGIN_S=4"', RUN)
        blk = RUN[RUN.index('case " ${RLKV_T283_ARMS:-} " in *" k4 "*)'):RUN.index('say "T283 preflight PASSED')]
        for needle in ('env $ENV_SK RLKV_SCHED_KEY=preflight LMCACHE_MAX_LOCAL_CPU_SIZE=4', 'grep -c "PREFETCH JUST IN TIME ACTIVE margin_s=6 "',
                       'grep -c "PREFETCH JUST IN TIME ACTIVE margin_s=4 "', '[ "${J4:-0}" = 0 ]', '[ "${J6:-0}" -ge 1 ]', '[ "${RR:-0}" -ge 1 ]', '[ "${QP:-0}" -ge 1 ]', '[ "${BESIDE:-0}" = 0 ]', "exit 1"):
            self.assertIn(needle, blk, needle)
        self.assertLess(RUN.index('case " ${RLKV_T283_ARMS:-} " in *" k4 "*)'), RUN.index("NREQ_ARM=2000;"), "before any arm is listed")

    FN = RUN[RUN.index("t283_arm_check() {"):RUN.index("lm_arm() { # tag disk_on extra_env")]

    def check(self, kind, margin):
        bud = 4 * 1024 ** 3 // 2
        text = ("RLKV: PREFETCH AT ARRIVAL ACTIVE -- Scheduler.add_request (pinned at most 2.0 GB of the 4 GB tier, released after 120 s)\n"
                "RLKV: PREFETCH PINNED MEMORY ACCOUNTING ACTIVE budget_bytes=%d -- accounting only (T283)\n"
                "RLKV: PREFETCH JUST IN TIME ACTIVE margin_s=%d -- a preload accepted at arrival is started later (T283)\n"
                "(Worker_TP0 pid=5) RLKV-PF-STATS pf_on=1 pf_acct=1 pf_budget_bytes=%d pf_jit_on=1\n" % (bud, margin, bud))
        with tempfile.NamedTemporaryFile("w", suffix=".log", delete=False) as fh:
            fh.write(text); path = fh.name
        try:
            r = bash("%s\nCUR_KIND=%s; LM_CPU_GB=4\nt283_arm_check lm_zx1vxx_s16b4 %s\n" % (self.FN, kind, path))
        finally:
            os.unlink(path)
        return r.returncode, r.stdout

    def test_the_arm_check_wants_each_arms_own_margin(self):
        rc, out = self.check("SK", 6); self.assertEqual(rc, 0, out); self.assertIn("as registered", out)
        rc, out = self.check("SK", 4); self.assertNotEqual(rc, 0); self.assertIn("a margin-6 arm without its banner (margin 6 s)", out)
        rc, out = self.check("SJ", 6); self.assertNotEqual(rc, 0); self.assertIn("a just-in-time arm without its banner (margin 4 s)", out)
        rc, out = self.check("SJ", 4); self.assertEqual(rc, 0, out)

    def test_the_launcher_runs_k4_only_in_a_full_session_on_its_binding_registration(self):
        self.assertIn("for K in $ARMS_STR; do case $K in h4|j4|h2|j2|k4) ;;", LAUNCH)
        self.assertIn("NOTE6=docs/notes/just_in_time_margin_6s_2026-12-15.md", LAUNCH)
        seg = LAUNCH[LAUNCH.index('if [ "$K4" = 1 ]; then   # T283-7: the margin 6 s'):]
        seg = seg[:seg.index("\nfi") + 3]
        self.assertIn('[ "$MODE" = full ] || stop "the arm k4 (margin 6 s) is not run in the pilot"', seg)
        self.assertIn('head -5 "$NOTE6" 2>/dev/null | grep -q "Status: BINDING" || stop', seg)
        self.assertLess(LAUNCH.index('head -5 "$NOTE6"'), LAUNCH.index("tools/guards/chain_gate.sh"))
        self.assertIn("tools/analysis/analyze_just_in_time_preload.py --margin $PRE", LAUNCH)
        self.assertIn('*" k4 "*) .venv/bin/python3 tools/analysis/analyze_just_in_time_preload.py --margin "$LMP"', RUN)
        r = subprocess.run(["bash", LAUNCHER_PATH], capture_output=True, text=True, timeout=30,
                           env={"PATH": os.environ["PATH"], "RLKV_T283_ARMS": "j4 x4"}, cwd="/tmp")
        self.assertEqual(r.returncode, 2); self.assertIn("takes h4 j4 h2 j2 k4, not 'x4'", r.stdout)

    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="jit6_reader_", dir="/tmp")
        self.addCleanup(lambda: subprocess.run(["rm", "-rf", self.root]))

    def pair(self, prefix, d=-0.3, never6=30, margin6=None):
        fake_arm(self.root, prefix, "j4", base, pin_mbs=360, no_room=30, never=60)
        fake_arm(self.root, prefix, "k4", lambda i: base(i) + d + 0.01 * ((i * 7) % 5 - 2), pin_mbs=490, no_room=60, never=never6, margin=margin6)

    def test_the_reading_helps_fewer_never_started_and_the_memory_described(self):
        self.pair("lm_zj1"); self.pair("lm_zj2")
        lines = []
        r = J.margin_report(["lm_zj1", "lm_zj2"], root=self.root, out=lines.append)
        self.assertEqual(r["not_read"], [], r["not_read"])
        self.assertEqual(r["m1"], "HELPS"); self.assertEqual(r["m2"], "FEWER")
        self.assertAlmostEqual(r["pair"]["whole"][0], -0.3, places=2)
        self.assertEqual(r["never"], [(30, 60), (30, 60)]); self.assertEqual([round(a / b, 2) for a, b in r["pin"]], [1.36, 1.36])
        text = "\n".join(lines)
        for needle in ("M1 THE MARGIN 6 S (k4 - j4, TTFT over the whole run): HELPS", "M2 FEWER PRELOADS NEVER STARTED", "M3 THE MEMORY IT COSTS",
                       "k4 (just in time, margin 6 s, 4 GB; 2000 requests)", "never started 30 / 60  30 / 60"):
            self.assertIn(needle, text, needle)

    def test_level_not_fewer_running_and_not_read(self):
        self.pair("lm_zj1", d=0.0, never6=70); self.pair("lm_zj2", d=0.0, never6=50)
        r = J.margin_report(["lm_zj1", "lm_zj2"], root=self.root, out=lambda *_: None)
        self.assertEqual((r["m1"], r["m2"]), ("LEVEL", "NOT FEWER"))
        self.assertEqual(J.margin_report(["lm_zj1", "lm_zj3"], root=self.root, out=lambda *_: None)["m1"], "RUNNING")
        self.pair("lm_zj4", margin6=4)                                                    # k4 started with the 4 s margin
        r = J.margin_report(["lm_zj1", "lm_zj4"], root=self.root, out=lambda *_: None)
        self.assertEqual(r["m1"], "NOT READ"); self.assertTrue(any("the just-in-time banner is missing" in x for x in r["not_read"]), r["not_read"])

    def test_the_old_readings_do_not_see_k4(self):
        self.assertEqual(J.KINDS, ("h4", "j4", "h2", "j2")); self.assertEqual(J.PAIRS, (("j4", "h4"), ("j2", "h2")))
        self.pair("lm_zj1")
        a = J.one_arm("lm_zj1", "k4", root=self.root)
        self.assertEqual(a["bad"], [])
        fake_arm(self.root, "lm_zj5", "k4", base, margin=6)
        with open(os.path.join(self.root, "logs", "serve_lmcache_lm_zj5vk4_s16b4.log"), "a") as fh:
            fh.write("RLKV: PREFETCH JUST IN TIME ACTIVE margin_s=4 -- both\n")
        self.assertIn("the margin-6 arm carries the 4 s just-in-time banner", J.one_arm("lm_zj5", "k4", root=self.root)["bad"])

    def test_the_registration_and_the_indexes(self):
        t = read(NOTE6)
        head = "\n".join(t.splitlines()[:5])
        self.assertIn("Status: BINDING", head); self.assertIn("T283-7", head)
        for needle in ("lm_jm1", "lm_jm2", "j4", "k4", "RLKV_PREFETCH_JIT_MARGIN_S=6", "--margin lm_jm1 lm_jm2", "M1", "M2", "M3"):
            self.assertIn(needle, t, needle)
        self.assertGreaterEqual(t.count("**fails if**"), 2, "M1 and M2")
        self.assertIn("| `docs/notes/just_in_time_margin_6s_2026-12-15.md` | T283-7 |", read(os.path.join(REPO, "docs", "NAMES.md")))
        rd = read(os.path.join(D, "README.md"))
        self.assertIn('RLKV_T283_SESSIONS="llama31 jm1 forward|llama31 jm2 reverse" RLKV_T283_ARMS="j4 k4"', rd)
        low = t.lower()
        for word in ("wear", "smart ", "tbw", "reallocat", "aging", "old drive", "failing", "worn"):
            self.assertNotIn(word, low, word)


if __name__ == "__main__":
    unittest.main()
