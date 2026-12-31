"""T293 (2026-12-31): stand-ins for the two closest policies, in the December setting --
experiments/closest_policies_stand_ins/run_stand_ins_december.sh, its launcher, its reader
(tools/analysis/analyze_stand_ins_december.py) and the registration.

Pinned: the runner is its donor (the T290 runner, the sweep over the number of clients) but for the named changes; the level is
fixed at 16 and a fourth argument is refused; three arms in the order s h q, each with the donor's own environment; the checks
before the session prove each arm's switches and refuse a swapped kind; the per-arm check tells the three kinds apart on a server
log; the launcher holds on T293_GO, wants the registration BINDING and runs one session; the reader reads S0-S4 as registered,
with the bars of the note. Nothing here reads a file a run creates, and no test names a session of the task as free (the fixtures
use lm_zx / lm_zy)."""
import contextlib
import io
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
import _paths  # noqa: E402,F401 -- every tools/* subfolder on sys.path
import analyze_stand_ins_december as M  # noqa: E402


def read(*p):
    with open(os.path.join(REPO, *p)) as fh:
        return fh.read()


D = os.path.join(REPO, "experiments", "closest_policies_stand_ins")
RUNNER_PATH = os.path.join(D, "run_stand_ins_december.sh")
RUN = read("experiments", "closest_policies_stand_ins", "run_stand_ins_december.sh")
LAUNCH = read("experiments", "closest_policies_stand_ins", "launch_stand_ins_december.sh")
DONOR = read("experiments", "client_count_sweep", "run_client_count_sweep.sh")
LDONOR = read("experiments", "just_in_time_preload", "launch_just_in_time_main_run.sh")
NOTE = read("docs", "notes", "closest_policies_stand_ins_2026-12-31.md")


def code(text):
    return [l for l in text.splitlines() if l.strip() and not l.lstrip().startswith("#")]


class TheRunnerIsItsDonorButForTheNamedChanges(unittest.TestCase):
    def test_both_parse(self):
        for f in ("run_stand_ins_december.sh", "launch_stand_ins_december.sh"):
            self.assertEqual(subprocess.run(["bash", "-n", os.path.join(D, f)]).returncode, 0, f)
            self.assertTrue(os.access(os.path.join(D, f), os.X_OK), f)

    def test_every_other_donor_line_is_kept(self):
        mine = set(code(RUN))
        missing = [l for l in code(DONOR) if l not in mine]
        changed = ("PHASE=${1:?llama31}; SUFFIX=", "case \"$PHASE\" in llama31) ;;", "LOG=logs/t290_client_sweep_", "mkdir \"$LOCK\"",
                   "say \"T290 the sweep over the number of clients", "say \"OTHER USER'S WORK", "touch logs/T290_HOLD",
                   "run_cell() { MNS=$2;", "for K in N A E X S; do", "case $K in N) E=\"$ENV_N\";; A) E=\"$ENV_A\";;",
                   "case $K in N|A) WANT=\"0 0\";;", "say \"T260/T261/T267/T290 preflight PASSED", "LIST=", "[ -f logs/T290_HOLD ]",
                   "tools/analysis/analyze_client_count_sweep.py", "echo \"=== T290 COMPLETE", "echo \"=== T290 STOPPED")
        unexplained = [l for l in missing if not any(c in l for c in changed)]
        self.assertEqual(unexplained, [], "lines of the donor changed without being named here")
        self.assertLessEqual(len(missing), 19, "the runner is a copy with named changes, not a rewrite")

    def test_the_header_names_each_change(self):
        head, body = RUN.split("\nPHASE=${1:?llama31}")
        for k in range(1, 6):
            self.assertIn(f"(T293-{k})", head, f"the header does not name change T293-{k}")
            self.assertIn(f"T293-{k}", body, f"change T293-{k} is not marked where it is made")
        self.assertIn("# ---- T290's header:", head)
        self.assertIn("REGISTERED in docs/notes/closest_policies_stand_ins_2026-12-31.md", head)

    def test_the_setting_is_the_sweeps(self):
        for s in ('COTENANT_SCHEDULE="q,s,c,b,q,c,s,q,b,q"', "export RLKV_COTENANT_SSD_JOB=reads", "LM_CPU_GB=4; LM_REQS=1000;",
                  '[ "$OFF_C" = "RLKV_SCHED_OFFLINE_P_US=243 RLKV_SCHED_OFFLINE_RS_MBPS=2733" ] && [ "$DEVQ_RS" = 2733 ] && [ "$DEVQ_LAT" = 5 ] || {',
                  "= t500 ] || { say \"ABORT: /mnt/tier is not the T500", "logs/DRIVE_HOLD"):
            self.assertIn(s, RUN); self.assertIn(s, DONOR)


class TheLevelIsFixed(unittest.TestCase):
    def test_sixteen_clients_and_no_fourth_argument(self):
        self.assertIn("ORDER=${3:-forward}; LEVEL=16   # T293-1", RUN)
        self.assertNotIn("LEVEL=${4", RUN)
        self.assertIn('TAG="s${LEVEL}b4"; SW="stoch_a_w${LEVEL}"', RUN)
        self.assertIn('echo "peak=$LEVEL slots=$MNS sched=$SCHED" > "logs/.offered_load_${ARM}"', RUN)
        for args in (["llama31", "zx1", "forward", "8"], ["llama31", "zx1", "forward", "16"], ["qwen3", "zx1", "forward"], ["llama31", "zx1", "sideways"]):
            cwd = tempfile.mkdtemp()
            r = subprocess.run(["bash", RUNNER_PATH] + args, capture_output=True, text=True, cwd=cwd, timeout=30)
            self.assertEqual(r.returncode, 2, args)
            self.assertEqual(os.listdir(cwd), [], "a refused call wrote nothing and took no lock")


class TheArms(unittest.TestCase):
    def test_three_arms_in_the_registered_order(self):
        m = re.search(r'^LIST="([^"]+)"', RUN, re.M)
        cells = m.group(1).split(" ")
        self.assertEqual([c.split("|")[-1] for c in cells], ["S", "H", "Q"])
        names = [c.split("|")[0].replace("${LMP}${P}", "lm_zx1v").replace("${TAG}", "s16b4") for c in cells]
        self.assertEqual(names, ["lm_zx1vs_s16b4", "lm_zx1vh_s16b4", "lm_zx1vq_s16b4"])
        self.assertEqual(names, [M.arm_name("lm_zx1", k) for k in M.KINDS], "the reader reads the names the runner writes")
        for c in cells:
            self.assertEqual(c.split("|")[1:5], ["4", "${SW}", "${WL}", "2000"], c)
        self.assertEqual(len(re.findall(r"^LIST=", RUN, re.M)), 1, "one arm list: the runner takes no arm selection")
        self.assertIn('[ "$ORDER" = reverse ] && LIST=$(echo $LIST | tr \' \' \'\\n\' | tac | tr \'\\n\' \' \')', RUN)

    def test_each_arms_environment_is_the_donors(self):
        for s in ('ENV_Q="$ENV_X $PREFETCH_ENV"; ENV_S="$ENV_Z $NOW_ENV $F2_ENV $RR_ENV"',
                  'ENV_H="$TIMERS_ENV $MEASURE_ENV_L $RULE_ENV $LOAD_ALL_ENV $FIX_ENV $PREFETCH_ENV"',
                  'LOAD_ALL_ENV="RLKV_SCHED_COIN=1.0 RLKV_SCHED_COIN_SEED=165"',
                  'PREFETCH_ENV="RLKV_PREFETCH_AT_ARRIVAL=1 RLKV_PREFETCH_PIN_FRAC=0.5 RLKV_PREFETCH_TTL_S=120 RLKV_PREFETCH_MIN_AHEAD=1"',
                  'ENV_E="$ENV_E $FAST_ENV"; ENV_H="$ENV_H $FAST_ENV"; ENV_X="$ENV_X $FAST_ENV $DEVQ_ENV"; ENV_S="$ENV_S $FAST_ENV $DEVQ_ENV RLKV_PREFETCH_RR_DEVQ=1"; ENV_Q="$ENV_Q $FAST_ENV $DEVQ_ENV"',
                  'NP_ENV="RLKV_SCHED_DEVQ_NOPROBE=1"; ENV_S="$ENV_S $NP_ENV"; ENV_X="$ENV_X $NP_ENV"; ENV_Q="$ENV_Q $NP_ENV"'):
            self.assertIn(s, RUN); self.assertIn(s, DONOR)
        c = "\n".join(code(RUN))
        for k in ("S", "H", "Q"):
            self.assertRegex(c, r'case "\$KIND" in[^\n]*\b%s\) E="\$ENV_%s"' % (k, k), k)
        lines = code(RUN)
        final = max(i for i, l in enumerate(lines) if re.search(r'\bENV_[SHQ]="\$ENV_[SHQ] ', l))
        self.assertLess(final, next(i for i, l in enumerate(lines) if l.startswith("for K in S H Q; do")), "the checks before the session read the finished environments")

    def test_the_checks_before_the_session_prove_each_kind(self):
        self.assertIn("for K in S H Q; do   # T293-3", RUN)
        self.assertIn('case $K in N|A) WANT="0 0";; H|E) WANT="1 0";; X|Q|S) WANT="1 1";; esac', RUN)
        self.assertIn('S) E="$ENV_S";; H) E="$ENV_H";; Q) E="$ENV_Q";; esac   # T293-3', RUN)
        self.assertIn('[ "$LM_CPU_GB" = 4 ] && [ -z "${T293_BAD:-}" ] || { say "ABORT: the T293 preflight FAILED', RUN)
        lines = RUN.splitlines()
        proof = next(i for i, l in enumerate(lines) if l.startswith('[ "$LM_CPU_GB" = 4 ] && [ -z "${T293_BAD:-}" ]'))
        first_cell = next(i for i, l in enumerate(lines) if l.startswith("for C in $LIST; do"))
        self.assertLess(proof, first_cell, "the proof runs before any engine")

    def test_the_arm_check_is_called_in_the_run_and_at_its_end(self):
        self.assertEqual(len(re.findall(r'^\s+t293_arm_check "\$ARM" "\$SL" >> \$LOG 2>&1 \|\| \{', RUN, re.M)), 2)
        self.assertIn('NOT ITS KIND on $ARM at $EDONE requests -- ending the arm (no retry)"; touch "logs/.effect_fail_${ARM}"', RUN)
        self.assertIn('say "  $ARM: not its kind -- not banked"; touch "logs/.effect_fail_${ARM}"', RUN)
        self.assertIn("LM_REQS=$6; CUR_KIND=$7", RUN)
        self.assertIn('run_cell "$ARM" "$MB" "$LD" "$WL" "$E" "$NREQ" "$KIND"', RUN)
        self.assertEqual(RUN.count('tools/guards/effect_gate.py "$ARM" --at'), DONOR.count('tools/guards/effect_gate.py "$ARM" --at'))

    def test_its_own_names(self):
        c = "\n".join(code(RUN))
        self.assertIn("LOG=logs/t293_stand_ins_${SUFFIX}${PHASE}_chain.log; LOCK=logs/.t293_stand_ins_${SUFFIX}${PHASE}.lock", RUN)
        for s in ("[ -f logs/T293_HOLD ] && {", "[ -f logs/ARM_ALERT ] && {", "[ -f logs/GPU_HOLD ] && {", "[ -f logs/DRIVE_HOLD ] && {",
                  'touch logs/T293_HOLD "logs/.effect_fail_${ARM}"; echo "T293_OTHER_USER $ARM', 'tools/analysis/analyze_stand_ins_december.py --session "$LMP"',
                  "=== T293 COMPLETE $PHASE $SUFFIX up to $LEVEL clients", "=== T293 STOPPED $PHASE $SUFFIX", "*x_${TAG}|*s_${TAG})", "*q_${TAG})", "*h_s16b4)"):
            self.assertIn(s, c)
        self.assertNotIn("T290_HOLD", c); self.assertNotIn("t290_client_sweep", c); self.assertNotIn("analyze_client_count_sweep.py", c)


# ---------------------------------------------------------------- the two checks of the runner, run on made-up server lines
PIN = " -- at arrival the hit is looked up and its disk chunks move into the CPU tier; pinned at most 2.0 GB of the 4 GB tier\n"
COMMON = "RLKV: TERM TIMERS ACTIVE\nRLKV: SCHED RULE ACTIVE\nRLKV: SCHED FAST SPLIT ACTIVE keep=32 list_s=5\n"
PRICED = ("RLKV: SCHED CURRENT RATE ACTIVE window_s=20 stale_s=60 min_reads=2\n"
          "RLKV: SCHED DEVICE QUIET PRICING ACTIVE dev=nvme9n1 lat_ms=5 util=0.80 min_reads=8 n=3 period=1s rS_mbps=2733 wS_ms=50 -- quiet\n"
          "RLKV: SCHED NO PROBE ON A BUSY DRIVE ACTIVE dev=nvme9n1 -- a due probe is withheld\n")
S_LOG = (COMMON + PRICED + "RLKV: PREFETCH LEVERS ACTIVE -- \nRLKV: PREFETCH WHOLE HIT ACTIVE -- \n"
         "RLKV: PREFETCH RATE RULE ACTIVE window_s=20 stale_s=60 min_reads=2 batch=4 -- a preload is started if\n"
         "RLKV: PREFETCH RATE RULE QUIET-DRIVE PAY ACTIVE -- with the drive flag quiet\nRLKV: PREFETCH AT ARRIVAL ACTIVE" + PIN)
H_LOG = (COMMON + "RLKV: SCHED COIN MODE ACTIVE p_load=1.00 seed=165 -- each hit is loaded whole\nRLKV: PREFETCH AT ARRIVAL ACTIVE" + PIN
         + "RLKV-SCHED-STATS sched_decisions=900 sched_coin_on=1 sched_coin_load=900 sched_coin_rec=0\n")
Q_LOG = COMMON + PRICED + "RLKV: SCHED PROBE ACTIVE probe_s=15 -- a disk hit the rule would decline\nRLKV: PREFETCH AT ARRIVAL ACTIVE" + PIN
LOGS = {"S": S_LOG, "H": H_LOG, "Q": Q_LOG}


def arm_check(kind, serve_text, gb=4):
    """Run the runner's own t293_arm_check on a server log; (exit code, what it printed)."""
    m = re.search(r"^t293_arm_check\(\) \{.*?^\}\n", RUN, re.M | re.S)
    d = tempfile.mkdtemp(); sl = os.path.join(d, "serve.log")
    with open(sl, "w") as fh:
        fh.write(serve_text)
    r = subprocess.run(["bash", "-c", m.group(0) + f'\nLM_CPU_GB={gb}; CUR_KIND={kind}; t293_arm_check lm_zx1 "{sl}"'], capture_output=True, text=True, timeout=30)
    return r.returncode, r.stdout


def preflight(banners):
    """Run the runner's own checks before the session (the loop over S H Q and its two ABORT lines) with the hook's announcement
    lines replaced by the given text per kind; (exit code, what it said)."""
    lines = RUN.splitlines()
    a = next(i for i, l in enumerate(lines) if l == 'T260_BAD=""')
    b = next(i for i, l in enumerate(lines) if l.startswith('say "T260/T261/T267/T293 preflight PASSED'))
    d = tempfile.mkdtemp()
    for k, text in banners.items():
        with open(os.path.join(d, k), "w") as fh:
            fh.write(text)
    os.makedirs(os.path.join(d, "tools", "analysis")); open(os.path.join(d, "tools", "analysis", "analyze_changing_load_pilot.py"), "w").close()
    head = ('say() { echo "$*"; }\nt260_banners() { cat "%s/$1"; }\n' % d
            + "ENV_S=S; ENV_H=H; ENV_Q=Q; ENV_N=N; ENV_A=A; ENV_E=E; ENV_X=X; TIER_DEV=nvme9n1; DEVQ_LAT=5; LM_CPU_GB=4\n")
    r = subprocess.run(["bash", "-c", head + "\n".join(lines[a:b + 1])], capture_output=True, text=True, cwd=d, timeout=60)
    return r.returncode, r.stdout


class TheArmCheck(unittest.TestCase):
    def test_each_kind_passes_on_its_own_log_only(self):
        for k in "SHQ":
            for other in "SHQ":
                rc, out = arm_check(k, LOGS[other])
                self.assertEqual(rc, 0 if k == other else 1, f"kind {k} on the log of {other}: {out}")
        self.assertEqual(arm_check("X", S_LOG)[0], 1, "an unknown kind is not passed")
        self.assertIn("as registered", arm_check("H", H_LOG)[1])

    def test_what_fails_each_kind(self):
        self.assertEqual(arm_check("H", H_LOG.replace("sched_coin_rec=0", "sched_coin_rec=3"))[0], 1, "always load that recomputed a hit")
        self.assertEqual(arm_check("H", H_LOG.replace("p_load=1.00", "p_load=0.50"))[0], 1, "a coin that is not pinned to load")
        self.assertEqual(arm_check("H", H_LOG + PRICED)[0], 1, "always load with the rule's pricing")
        self.assertEqual(arm_check("Q", Q_LOG + "RLKV: PREFETCH RATE RULE ACTIVE window_s=20 stale_s=60 min_reads=2 batch=4\n")[0], 1, "q with the throughput rule is s")
        self.assertEqual(arm_check("Q", Q_LOG.replace("RLKV: SCHED NO PROBE ON A BUSY DRIVE ACTIVE", "RLKV: nothing"))[0], 1)
        self.assertEqual(arm_check("S", S_LOG.replace("QUIET-DRIVE PAY ACTIVE", "QUIET-DRIVE PAY off"))[0], 1)
        self.assertEqual(arm_check("S", S_LOG.replace("PREFETCH RATE RULE ACTIVE window_s=20", "PREFETCH RATE RULE ACTIVE window_s=40"))[0], 1)
        for k in "SHQ":
            self.assertEqual(arm_check(k, LOGS[k] + "RLKV: SCHED CPU LIVE ACTIVE\n")[0], 1, "another task's switch")
            self.assertEqual(arm_check(k, LOGS[k] + "RLKV: PREFETCH JUST IN TIME ACTIVE margin_s=4\n")[0], 1)

    def test_the_pinned_share_is_half_of_the_tier(self):
        for k in "HQ":
            self.assertEqual(arm_check(k, LOGS[k], gb=8)[0], 1, "2.0 GB of a 4 GB tier is not half of an 8 GB one")
            self.assertEqual(arm_check(k, LOGS[k].replace("2.0 GB of the 4 GB", "4.0 GB of the 8 GB"), gb=8)[0], 0)


class TheChecksBeforeTheSession(unittest.TestCase):
    def test_the_three_kinds_pass(self):
        rc, out = preflight(LOGS)
        self.assertEqual(rc, 0, out)
        self.assertIn("preflight PASSED", out)
        for k in "SHQ":
            self.assertIn(f"T293: arm {k} -- ", out)

    def test_a_swapped_kind_is_refused(self):
        for bad, text in (("Q", H_LOG), ("H", Q_LOG), ("S", Q_LOG), ("Q", S_LOG), ("H", S_LOG)):
            rc, out = preflight({**LOGS, bad: text})
            self.assertEqual(rc, 1, f"{bad} announced as another kind was passed: {out}")
            self.assertRegex(out, r"ABORT: the T293 preflight FAILED[^\n]*: %s\b|ABORT: the T293 preflight FAILED[^\n]* %s\b" % (bad, bad))

    def test_each_single_wrong_line_is_refused(self):
        rr = "RLKV: PREFETCH RATE RULE ACTIVE window_s=20 stale_s=60 min_reads=2 batch=4 -- a preload is started if\n"
        for bad, text, why in (("Q", Q_LOG + rr, "q with the throughput rule's line alone"),
                               ("H", H_LOG + rr, "h with the throughput rule's line"),
                               ("H", H_LOG + "RLKV: SCHED CURRENT RATE ACTIVE window_s=20\n", "h with the current rate"),
                               ("Q", Q_LOG + "RLKV: SCHED COIN MODE ACTIVE p_load=1.00 seed=165\n", "q that loads every hit"),
                               ("S", S_LOG + "RLKV: SCHED COIN MODE ACTIVE p_load=1.00 seed=165\n", "s that loads every hit"),
                               ("H", H_LOG.replace("p_load=1.00", "p_load=0.50"), "h with a coin that is not pinned"),
                               ("Q", Q_LOG + "RLKV: PREFETCH LEVERS ACTIVE -- \n", "q with the timing levers"),
                               ("H", H_LOG + "RLKV: PREFETCH WHOLE HIT ACTIVE -- \n", "h with the whole-hit lever"),
                               ("Q", Q_LOG.replace("RLKV: PREFETCH AT ARRIVAL ACTIVE", "RLKV: nothing"), "q without its prefetch"),
                               ("S", S_LOG.replace("PREFETCH RATE RULE ACTIVE window_s=20", "PREFETCH RATE RULE ACTIVE window_s=40"), "s with another window"),
                               ("Q", Q_LOG + "RLKV: PREFETCH DRIVE GATE ACTIVE limit_ms=500\n", "q with a gate")):
            rc, out = preflight({**LOGS, bad: text})
            self.assertEqual(rc, 1, f"{why} was passed: {out}")
            self.assertIn("ABORT: the T293 preflight FAILED", out, why)

    def test_another_tasks_switch_is_refused(self):
        rc, out = preflight({**LOGS, "Q": Q_LOG + "RLKV: PREFETCH PINNED MEMORY ACCOUNTING ACTIVE budget_bytes=1\n"})
        self.assertEqual(rc, 1, out)
        rc, out = preflight({**LOGS, "H": H_LOG.replace("pinned at most 2.0 GB of the 4 GB tier", "pinned at most 1.0 GB of the 4 GB tier")})
        self.assertEqual(rc, 1, out)


class TheLauncher(unittest.TestCase):
    def test_held_until_the_users_word(self):
        self.assertIn("[ -f logs/T293_GO ] || touch logs/T293_HOLD", LAUNCH)
        self.assertIn('[ -f logs/T293_GO ] || stop "logs/T293_GO is absent', LAUNCH)
        self.assertNotRegex(LAUNCH, r"touch logs/T293_GO|> *logs/T293_GO")
        for old in ("T291_GO", "T291_HOLD", "T291_RESUME", "RLKV_T291_SESSIONS", "t291_launch.log", "lm_jr1", "lm_jr2"):
            self.assertNotIn(old, LAUNCH)

    def test_one_session_and_no_level(self):
        self.assertIn("SESSIONS_STR=${RLKV_T293_SESSIONS:-llama31 si1 forward}", LAUNCH)
        self.assertIn('bash "$RUNNER" "$S_PHASE" "$SFX" "$S_ORDER"; RC=$?', LAUNCH)
        self.assertIn("RUNNER=experiments/closest_policies_stand_ins/run_stand_ins_december.sh", LAUNCH)
        self.assertIn('ARMS_STR="s h q"', LAUNCH)
        self.assertIn("for A in $(for K in $ARMS_STR; do echo lm_${SFX}v${K}_s${S_LEVEL}b4; done); do", LAUNCH)
        self.assertIn("S_PHASE=$1; SFX=$2; S_LEVEL=16", LAUNCH)
        self.assertIn('[ -z "${4:-}" ] || stop "session \'$SESSION\': three words', LAUNCH)
        self.assertIn('[ ! -f logs/T293_RESUME ] && stop "results/prefetch_ceiling/$A.json exists', LAUNCH)
        self.assertEqual(M.SESSIONS, ("lm_si1",)); self.assertEqual("".join(M.KINDS), "shq")

    def test_the_registration_must_be_binding_and_the_code_on_the_tree(self):
        for s in ("NOTE=docs/notes/closest_policies_stand_ins_2026-12-31.md", 'grep -q "lm_si1" "$NOTE"', "grep -q '^\\*\\*Status: BINDING' \"$NOTE\" || stop",
                  'grep -q "SCHED COIN MODE ACTIVE" lmcache_hook/rlkv_sched_rule.py', 'grep -q "PREFETCH AT ARRIVAL ACTIVE" lmcache_hook/rlkv_prefetch.py',
                  'grep -q "SCHED COIN MODE ACTIVE" tools/guards/effect_gate.py', 'grep -q "^t293_arm_check() {" "$RUNNER"', "analyze_stand_ins_december"):
            self.assertIn(s, LAUNCH)
        self.assertRegex(NOTE, r"(?m)^\*\*Status: BINDING", "the launcher's own grep finds the status line")
        for f, s in (("lmcache_hook/rlkv_sched_rule.py", "SCHED COIN MODE ACTIVE"), ("lmcache_hook/rlkv_prefetch.py", "PREFETCH AT ARRIVAL ACTIVE"),
                     ("tools/guards/effect_gate.py", "SCHED COIN MODE ACTIVE"), ("tools/guards/effect_gate.py", "PREFETCH AT ARRIVAL ACTIVE")):
            self.assertIn(s, read(*f.split("/")), f)
        for s in ('ENV_Q="$ENV_Q $NP_ENV"', 'ENV_H="$ENV_H $FAST_ENV"'):                       # the launcher's own two greps of the runner
            self.assertIn(f"grep -q '{s}' \"$RUNNER\"", LAUNCH); self.assertIn(s, RUN)

    def test_the_house_checks_are_kept(self):
        for s in ("others() {", "while others; do sleep 60; done", '[ -f logs/ARM_ALERT ]  && stop', '[ -f logs/DRIVE_HOLD ] && stop',
                  '= t500 ] || stop "/mnt/tier is not the T500', "main's tree is dirty", 'tools/guards/chain_gate.sh "$RUNNER"',
                  'grep -q "^CHAIN_SUITE_RED" logs/ARM_ALERT', "if [ -f logs/DRIVE_HOLD ]; then say", "if [ -f logs/ARM_ALERT ]; then say",
                  "if [ -f logs/T293_HOLD ]; then say", "Co-Authored-By: Claude Fable 5.2 <noreply@anthropic.com>"):
            self.assertIn(s, LAUNCH)
        kept = [l for l in code(LDONOR) if l in set(code(LAUNCH))]
        self.assertGreaterEqual(len(kept), 80, "the launcher keeps its donor's checks line for line where no name changes")

    def test_no_process_literal_that_matches_itself(self):
        self.assertIn("V='vllm '", LAUNCH)
        self.assertIn("launch_stand_ins_decembe[r]", LAUNCH)
        self.assertNotIn("launch_stand_ins_december.sh'", LAUNCH)

    def test_the_watchdog_does_not_know_it(self):
        self.assertNotIn("stand_ins_december", read("tools", "guards", "launcher_watchdog.sh"))


# ---------------------------------------------------------------- the reader, on made-up sessions in a temporary root
BASE = {"q": 10.0, "s": 21.0, "c": 22.0, "b": 39.0}
REF_SHIFT = {"s": None, "n": {"q": 6.5, "s": 0.0, "c": 7.3, "b": 0.7}, "a": {"q": 1.2, "s": 50.0, "c": 1.7, "b": -2.9}, "e": {"q": 1.1, "s": 45.0, "c": 2.1, "b": -2.6}}
H_USUAL = {"q": 0.7, "s": 50.0, "c": 0.5, "b": -3.0}      # always load + prefetch: pays where the SSD is busy alone, leads where both are busy
Q_USUAL = {"q": 0.3, "s": 1.8, "c": 0.4, "b": 0.5}


def ttft(i, shift=None, wobble=0.05):
    c = M.R.cond_of(i)
    return BASE[c] + (shift or {}).get(c, 0.0) + wobble * ((i * 7919) % 11 - 5) / 5.0


def dec(cls, n, first=0):
    return "".join(f"(EngineCore pid=1) RLKV-DEC req=cmpl-rlkv{i:06d}-0-ab L=6761 gpu=0 hits=3328 hC=13 hS=0 p_us=270 cut=3328 class={cls} tie=0 admit_ms=900\n"
                   for i in range(first, first + n))


def bank(root, prefix, k, shift=None, serve="", n=2000):
    name = M.arm_name(prefix, k)
    os.makedirs(os.path.join(root, "results", "prefetch_ceiling"), exist_ok=True); os.makedirs(os.path.join(root, "logs"), exist_ok=True)
    with open(os.path.join(root, "results", "prefetch_ceiling", name + ".json"), "w") as fh:
        json.dump({"results": [{"index": i, "ttft": ttft(i, shift)} for i in range(n)]}, fh)
    with open(os.path.join(root, "logs", f"serve_lmcache_{name}.log"), "w") as fh:
        fh.write(serve)
    return name


def world(root, prefix="lm_zx1", h=H_USUAL, q=Q_USUAL, s=None, kinds="shq", ref="snae"):
    for k in kinds:
        bank(root, prefix, k, {"s": s, "h": h, "q": q}[k], {"s": S_LOG, "h": H_LOG + dec("coin_load", 50), "q": Q_LOG + dec("cpu", 30) + dec("recompute", 20, 30)}[k])
    for k in ref:
        bank(root, M.REFERENCE, k, REF_SHIFT[k])


def reading(root, prefix="lm_zx1"):
    with mock.patch.object(M, "checks", return_value=[]):
        return M.reading(prefix, root)


class TheReader(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp()

    def test_the_arm_table(self):
        world(self.root)
        with mock.patch.object(M, "checks", return_value=[]):
            v = M.arm("lm_zx1", "h", self.root)
        self.assertEqual((v["arm"], v["n"], v["bad"]), ("lm_zx1vh_s16b4", 2000, []))
        self.assertAlmostEqual(v["cond"]["b"], 36.0, places=2); self.assertAlmostEqual(v["cond"]["s"], 71.0, places=2)
        self.assertEqual(v["classes"], {"coin_load": 50})
        self.assertIsNone(M.arm("lm_zy9", "s", self.root), "an arm that is not banked is None")
        self.assertEqual(sorted(M.reference(self.root)), ["a", "e", "n", "s"])

    def test_the_first_decision_of_a_request_counts(self):
        self.assertEqual(M.classes(dec("recompute", 2) + dec("all", 3)), {"recompute": 2, "all": 1})
        self.assertEqual(M.classes("no decision line"), {})

    def test_the_readings_as_expected(self):
        world(self.root)
        r = reading(self.root)
        self.assertEqual((r["s0"], r["s1"], r["s2"], r["s3"], r["s4"]), ("WITHIN", "HOLDS", "HOLDS", "SEEN", "LEVEL"))
        self.assertAlmostEqual(r["pairs"]["hs"]["b"][0], -3.0, places=6); self.assertAlmostEqual(r["pairs"]["hs"]["s"][0], 50.0, places=6)
        self.assertAlmostEqual(r["pairs"]["qs"]["whole"][0], (4 * 0.3 + 2 * 1.8 + 2 * 0.4 + 2 * 0.5) / 10, places=6)
        self.assertEqual(r["words"]["hs"], {"whole": "BEHIND", "q": "BEHIND", "s": "BEHIND", "c": "LEVEL", "b": "AHEAD"})
        self.assertEqual(r["words"]["qs"]["s"], "BEHIND")
        self.assertEqual(sorted(r["cross"]), ["h", "q", "s"]); self.assertEqual(sorted(r["cross"]["h"]), ["a", "e", "n"])
        self.assertAlmostEqual(r["cross"]["h"]["a"]["b"][0], -0.1, places=6)

    def test_s1_and_s2_fail_only_when_the_stand_in_is_ahead_past_its_floor(self):
        world(self.root, h={c: -1.0 for c in "qscb"}, q={c: -0.3 for c in "qscb"})          # past h's floor (0.80), past q's (0.25)
        r = reading(self.root)
        self.assertEqual((r["s1"], r["s2"]), ("FAILS", "FAILS"))
        root2 = tempfile.mkdtemp(); world(root2, h={c: -0.7 for c in "qscb"}, q={c: -0.2 for c in "qscb"})   # inside the floors: a tie
        r = reading(root2)
        self.assertEqual((r["s1"], r["s2"], r["words"]["hs"]["whole"], r["words"]["qs"]["whole"]), ("HOLDS", "HOLDS", "LEVEL", "LEVEL"))

    def test_s3_is_seen_only_past_the_both_busy_floor(self):
        world(self.root, h={"q": 0.7, "s": 50.0, "c": 0.5, "b": -2.0})                     # inside 2.20
        r = reading(self.root)
        self.assertEqual((r["s3"], r["words"]["hs"]["b"]), ("NOT SEEN", "LEVEL"))
        root2 = tempfile.mkdtemp(); world(root2, h={"q": 0.7, "s": 50.0, "c": 0.5, "b": 4.0}, q={"q": 0.0, "s": 0.0, "c": 0.0, "b": -2.0})
        r = reading(root2)
        self.assertEqual((r["s3"], r["s4"]), ("NOT SEEN", "AHEAD"))

    def test_the_control_decides_whether_another_days_baselines_are_read(self):
        world(self.root, s={c: 0.7 for c in "qscb"}, h={c: 0.7 + H_USUAL[c] for c in "qscb"}, q={c: 0.7 + Q_USUAL[c] for c in "qscb"})
        r = reading(self.root)
        self.assertEqual((r["s0"], r["cross"]), ("THE DAY DIFFERS", {}))
        self.assertEqual((r["s1"], r["s2"], r["s3"]), ("HOLDS", "HOLDS", "SEEN"), "the same-session readings stand")
        root2 = tempfile.mkdtemp(); world(root2, s={"q": 0.0, "s": 0.0, "c": 0.0, "b": 2.5})   # whole +0.5: within; both busy inside its own range
        r = reading(root2)
        self.assertEqual((r["s0"], r["control_words"]["b"]), ("WITHIN", "WITHIN"))
        root3 = tempfile.mkdtemp(); world(root3, ref="nae")                                     # no s of 12-25 on the tree
        self.assertEqual(reading(root3)["s0"], "NOT READ")

    def test_running_and_not_read(self):
        world(self.root, kinds="sh")
        r = reading(self.root)
        self.assertEqual((r["s0"], r["s1"], r["s2"], r["s3"], r["s4"]), ("WITHIN", "HOLDS", "RUNNING", "SEEN", "RUNNING"))
        root2 = tempfile.mkdtemp(); world(root2)
        with mock.patch.object(M, "checks", side_effect=lambda k, *a: ["its switches"] if k == "h" else []):
            r = M.reading("lm_zx1", root2)
        self.assertEqual((r["s1"], r["s2"], r["s3"], r["s4"]), ("NOT READ", "HOLDS", "NOT READ", "LEVEL"))
        self.assertEqual(r["not_read"], ["lm_zx1vh_s16b4: its switches"]); self.assertNotIn("h", r["cross"])

    def test_the_checks_that_void_an_arm(self):
        with mock.patch.object(M.R, "other_jobs", return_value={"bad": []}):
            chk = lambda k, serve: M.checks(k, "x", serve, self.root)  # noqa: E731
            h, q = H_LOG + dec("coin_load", 5), Q_LOG + dec("cpu", 5)
            self.assertEqual(chk("h", h), []); self.assertEqual(chk("q", q.replace("nvme9n1", "nvme2n1")), [])
            self.assertTrue(any("did not load every hit" in b for b in chk("h", h + dec("recompute", 1, 5))))
            self.assertTrue(any("did not load every hit" in b for b in chk("h", h.replace("sched_coin_rec=0", "sched_coin_rec=2"))))
            self.assertTrue(any("SCHED CURRENT RATE ACTIVE present" in b for b in chk("h", h + PRICED)))
            self.assertTrue(any("PREFETCH RATE RULE ACTIVE present" in b for b in chk("q", q + "RLKV: PREFETCH RATE RULE ACTIVE window_s=20\n")))
            self.assertTrue(any("switches" in b and "registered (1, 1, 0, 1)" in b for b in chk("q", q.replace("SCHED NO PROBE ON A BUSY DRIVE ACTIVE", "off"))))
            self.assertTrue(any("not priced at 2,733 MB/s" in b for b in chk("q", q.replace("rS_mbps=2733 ", "rS_mbps=2198 "))))
            self.assertTrue(any("half of the 4 GB tier" in b for b in chk("h", h.replace("2.0 GB of the 4 GB", "1.0 GB of the 4 GB"))))
            self.assertTrue(any("another task" in b for b in chk("q", q + "RLKV: PREFETCH JUST IN TIME ACTIVE margin_s=4\n")))

    def test_ours_is_checked_as_the_sweeps_arm(self):
        with mock.patch.object(M.C, "checks", return_value=["the other jobs"]) as c:
            self.assertEqual(M.checks("s", "lm_zx1vs_s16b4", S_LOG, self.root), ["the other jobs"])
        self.assertEqual(c.call_args.args, ("s", "lm_zx1vs_s16b4", S_LOG, 16, self.root))

    def test_the_bars_are_the_notes(self):
        self.assertIn("| h | 0.80 | 0.20 | 2.20 | 0.75 | 2.20 |", NOTE); self.assertIn("| q | 0.25 | 0.25 | 0.60 | 0.30 | 1.60 |", NOTE)
        self.assertEqual([M.FLOOR["h"][c] for c in ("whole", "q", "s", "c", "b")], [0.80, 0.20, 2.20, 0.75, 2.20])
        self.assertEqual([M.FLOOR["q"][c] for c in ("whole", "q", "s", "c", "b")], [0.25, 0.25, 0.60, 0.30, 1.60])
        self.assertIn("whole 0.65, quiet 0.30, SSD busy 0.60,\n  CPU busy 0.40, both busy 2.60 s", NOTE)
        self.assertEqual([M.DAY[c] for c in ("whole", "q", "s", "c", "b")], [0.65, 0.30, 0.60, 0.40, 2.60])
        for c in ("whole", "q", "s", "c", "b"):                                                 # never below the sweep's own floors
            self.assertGreaterEqual(M.FLOOR["h"][c], M.C.FLOOR["base"][c]); self.assertGreaterEqual(M.FLOOR["q"][c], M.C.FLOOR["ours"][c])
        self.assertEqual(M.verdict((-0.9, 0.5), "h"), "LEVEL", "two standard errors are the bar when they exceed the floor")
        self.assertEqual(M.verdict((-1.1, 0.5), "h"), "AHEAD"); self.assertIsNone(M.verdict(None, "h"))

    def test_the_noise_table_reads_the_sessions_the_floors_come_from(self):
        for p, sh in (("lm_dw1", None), ("lm_dw2", {"c": 0.71})):
            bank(self.root, p, "h", sh); bank(self.root, p, "q", sh)
        for p, sh in zip(M.DAY_SESSIONS, (None, {"b": 1.0}, {"b": 2.59}, None, None)):
            bank(self.root, p, "s", sh)
        lines = []
        rows = M.noise(self.root, out=lines.append)
        self.assertEqual(len(rows), 2 + 10)
        self.assertIn("CPU busy -0.71", lines[0]); self.assertIn("both busy 2.59", lines[2]); self.assertIn("the day-to-day range of s", lines[3])

    def test_the_report_prints_the_registration_first(self):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf), mock.patch.object(M, "report", wraps=lambda *a, **k: M.reading("lm_zy9", self.root)):
            M.main([])
        self.assertIn("docs/notes/closest_policies_stand_ins_2026-12-31.md", buf.getvalue().splitlines()[0])
        world(self.root)
        lines = []
        with mock.patch.object(M, "checks", return_value=[]):
            M.report("lm_zx1", self.root, out=lines.append)
        text = "\n".join(lines)
        for s in ("session lm_zx1; arms banked: s h q", "h always load + prefetch [lm_zx1vh_s16b4]", "by class of the first decision: coin_load 50",
                  "by class of the first decision: cpu 30, recompute 20", "12-25 a always load (as shipped) [lm_k16va_s16b4]", "h - s: whole ",
                  "S0 the control, s today - s of 12-25", "S1 the whole run, h - s", "fails if h is AHEAD): HOLDS", "S3 both busy, h - s (-3.00 +- 0.00",
                  "): SEEN", "S4 both busy, q - s", "h today against 12-25's baselines (another day; described)"):
            self.assertIn(s, text)
        out = os.path.join(self.root, "r.json")
        with contextlib.redirect_stdout(io.StringIO()), mock.patch.object(M, "REPO", self.root), mock.patch.object(M, "checks", return_value=[]), \
                mock.patch.object(M, "report", wraps=lambda p=None, root=None, out=print: M.reading("lm_zx1", self.root)):
            M.main(["--json", out])
        with open(out) as fh:
            j = json.load(fh)
        self.assertEqual(j["reading"]["s3"], "SEEN"); self.assertNotIn("by", j["reading"]["arms"]["h"])


class TheRegistration(unittest.TestCase):
    def test_it_names_what_the_run_needs(self):
        for s in ("**Status: BINDING (2026-12-31", "No arm had run when this line was written", "lm_si1", "logs/T293_GO", "`lm_si1vs_s16b4`", "`lm_si1vh_s16b4`",
                  "`lm_si1vq_s16b4`", "RLKV_SCHED_COIN=1.0", "**S0 ", "**S1 ", "**S2 ", "**S3 ", "**S4 ", "+15.74 +- 2.64 / +16.08 +- 2.63 s",
                  "+1.24 +- 0.53 / +1.08 +- 0.41 s", "**both busy -2.90 +- 0.57**", "stoch_a_w16", "q s c b q c s q b q", "## 6. Expected", "## 7. Limits",
                  "the same-day control", "`lm_k16`", "not the\nauthors' systems"):
            self.assertIn(s, NOTE)
        self.assertEqual(len(re.findall(r"\*\*Fails if\*\*", NOTE)), 3, "S1, S2 and S3 each say what fails them")

    def test_the_reader_reads_what_is_registered(self):
        self.assertEqual((M.SESSIONS, M.KINDS, M.LEVEL, M.REFERENCE), (("lm_si1",), ("s", "h", "q"), 16, "lm_k16"))
        self.assertEqual(M.PAIRS, (("h", "s"), ("q", "s")))
        self.assertEqual(M.SWITCHES, {"h": (1, 0, 0, 0), "q": (1, 1, 0, 1)})
        self.assertEqual(M.C.SWITCHES["s"], (1, 1, 1, 1))
        self.assertIn("SCHED COIN MODE ACTIVE p_load=1.00", M.BANNERS["h"][0]); self.assertIn("PREFETCH RATE RULE ACTIVE", M.BANNERS["h"][1])
        self.assertIn("PREFETCH AT ARRIVAL ACTIVE", M.BANNERS["q"][0]); self.assertIn("PREFETCH RATE RULE ACTIVE", M.BANNERS["q"][1])

    def test_its_wording(self):
        own = read("experiments", "closest_policies_stand_ins", "README.md")
        for text in (NOTE, own):
            self.assertNotRegex(text, r"(?i)falsif|beats PCR|\bPEEK\b|\bSOTA\b")
            self.assertNotRegex(text, r"(?i)\b(wear|stall|TBW|fault|throttl)")
            self.assertNotRegex(text, r"(?i)decision [12]\b")
            self.assertNotRegex(text, r"(?i)\bRL\b|reinforcement")

    def test_the_documents_name_it(self):
        self.assertIn("| `closest_policies_stand_ins/` | T293 |", read("experiments", "README.md"))
        self.assertIn("experiments/closest_policies_stand_ins/", read("README.md"))
        names = read("docs", "NAMES.md")
        for f in ("experiments/closest_policies_stand_ins/run_stand_ins_december.sh", "experiments/closest_policies_stand_ins/launch_stand_ins_december.sh",
                  "tools/analysis/analyze_stand_ins_december.py", "docs/notes/closest_policies_stand_ins_2026-12-31.md", "tests/test_run_stand_ins_december.py"):
            self.assertIn(f"| `{f}` | T293 |", names); self.assertTrue(os.path.exists(os.path.join(REPO, f)), f)
        self.assertIn("`analyze_stand_ins_december.py`", read("tools", "README.md"), "the tools index lists every tool (the launch gate's suite was red on 12-31 17:17 without it)")
        own = read("experiments", "closest_policies_stand_ins", "README.md")
        for s in ("logs/T293_GO", "lm_si1", "docs/notes/closest_policies_stand_ins_2026-12-31.md", "analyze_stand_ins_december.py", "launch_stand_ins_december.sh"):
            self.assertIn(s, own)


if __name__ == "__main__":
    unittest.main()
