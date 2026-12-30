"""T291 (2026-12-26): the preload started just in time, in the main run -- experiments/just_in_time_preload/run_just_in_time_main_run.sh,
its launcher, its reader (tools/analysis/analyze_just_in_time_main_run.py) and the registration.

Pinned: the runner is its donor (the T290 runner, the sweep over the number of clients) but for the named changes; the level is
fixed at 16 and a fourth argument is refused; three arms in the order s j n, each with its registered environment; the preflight
proves the accounting on s and j and the just-in-time start on j alone; the per-arm check tells the three kinds apart on a serve
log; the launcher holds on T291_GO, wants the registration BINDING and passes no level; the reader classifies a worker's preloads
as the 12-18 write-up did and reads J1-J4 as registered. Nothing here reads a file a run creates, and no test names a session of
the task as free (the fixtures use lm_zx / lm_zy)."""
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
import analyze_just_in_time_main_run as M  # noqa: E402


def read(*p):
    with open(os.path.join(REPO, *p)) as fh:
        return fh.read()


D = os.path.join(REPO, "experiments", "just_in_time_preload")
RUNNER_PATH = os.path.join(D, "run_just_in_time_main_run.sh")
RUN = read("experiments", "just_in_time_preload", "run_just_in_time_main_run.sh")
LAUNCH = read("experiments", "just_in_time_preload", "launch_just_in_time_main_run.sh")
DONOR = read("experiments", "client_count_sweep", "run_client_count_sweep.sh")
LDONOR = read("experiments", "client_count_sweep", "launch_client_count_sweep.sh")
JDONOR = read("experiments", "just_in_time_preload", "run_just_in_time_preload.sh")
NOTE = read("docs", "notes", "just_in_time_main_run_2026-12-26.md")
BUD = 2147483648


def code(text):
    return [l for l in text.splitlines() if l.strip() and not l.lstrip().startswith("#")]


class TheRunnerIsItsDonorButForTheNamedChanges(unittest.TestCase):
    def test_both_parse(self):
        for f in ("run_just_in_time_main_run.sh", "launch_just_in_time_main_run.sh"):
            self.assertEqual(subprocess.run(["bash", "-n", os.path.join(D, f)]).returncode, 0, f)
            self.assertTrue(os.access(os.path.join(D, f), os.X_OK), f)

    def test_every_other_donor_line_is_kept(self):
        mine = set(code(RUN))
        missing = [l for l in code(DONOR) if l not in mine]
        changed = ("PHASE=${1:?llama31}; SUFFIX=", "case \"$PHASE\" in llama31) ;;", "LOG=logs/t290_client_sweep_", "mkdir \"$LOCK\"",
                   "say \"T290 the sweep over the number of clients", "say \"OTHER USER'S WORK", "touch logs/T290_HOLD",
                   "run_cell() { MNS=$2;", "for K in N A E X S; do", "say \"T260/T261/T267/T290 preflight PASSED", "LIST=",
                   "[ -f logs/T290_HOLD ]", "case \"$KIND\" in U) E=\"$ENV_U\";;", "*x_${TAG}|*s_${TAG})",
                   "tools/analysis/analyze_client_count_sweep.py", "echo \"=== T290 COMPLETE",
                   # 12-30: both runners stop at the same four files and end a stopped session with exit 3 (as T292-5); the two
                   # lines below differ only in the task's name and the note at the line's end
                   "[ -f logs/ARM_ALERT ] && { say", "echo \"=== T290 STOPPED")
        unexplained = [l for l in missing if not any(c in l for c in changed)]
        self.assertEqual(unexplained, [], "lines of the donor changed without being named here")
        # 12-30: 16 -> 20. Four more lines carry the task's name since both runners stop at a refused start (the refused preflight,
        # the GPUs that could not be freed, the alert read before a cell, the STOPPED line).
        self.assertLessEqual(len(missing), 20, "the runner is a copy with named changes, not a rewrite")

    def test_the_header_names_each_change(self):
        head, body = RUN.split("\nPHASE=${1:?llama31}")
        for k in range(1, 6):
            self.assertIn(f"(T291-{k})", head, f"the header does not name change T291-{k}")
            self.assertIn(f"T291-{k}", body, f"change T291-{k} is not marked where it is made")
        self.assertIn("# ---- T290's header:", head)
        self.assertIn("REGISTERED in docs/notes/just_in_time_main_run_2026-12-26.md", head)

    def test_the_setting_is_the_sweeps(self):
        for s in ('COTENANT_SCHEDULE="q,s,c,b,q,c,s,q,b,q"', "export RLKV_COTENANT_SSD_JOB=reads", "LM_CPU_GB=4; LM_REQS=1000;",
                  '[ "$OFF_C" = "RLKV_SCHED_OFFLINE_P_US=243 RLKV_SCHED_OFFLINE_RS_MBPS=2733" ] && [ "$DEVQ_RS" = 2733 ] && [ "$DEVQ_LAT" = 5 ] || {',
                  "= t500 ] || { say \"ABORT: /mnt/tier is not the T500", "logs/DRIVE_HOLD"):
            self.assertIn(s, RUN); self.assertIn(s, DONOR)


class TheLevelIsFixed(unittest.TestCase):
    def test_sixteen_clients_and_no_fourth_argument(self):
        self.assertIn("ORDER=${3:-forward}; LEVEL=16   # T291-1", RUN)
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
        self.assertEqual([c.split("|")[-1] for c in cells], ["SA", "SJ", "N"])
        names = [c.split("|")[0].replace("${LMP}${P}", "lm_zx1v").replace("${TAG}", "s16b4") for c in cells]
        self.assertEqual(names, ["lm_zx1vs_s16b4", "lm_zx1vj_s16b4", "lm_zx1vn_s16b4"])
        for c in cells:
            self.assertEqual(c.split("|")[1:5], ["4", "${SW}", "${WL}", "2000"], c)
        self.assertEqual(len(re.findall(r"^LIST=", RUN, re.M)), 1, "one arm list: the runner takes no arm selection")
        self.assertIn('[ "$ORDER" = reverse ] && LIST=$(echo $LIST | tr \' \' \'\\n\' | tac | tr \'\\n\' \' \')', RUN)

    def test_each_arms_environment(self):
        c = "\n".join(code(RUN))
        self.assertIn('ENV_N="$TIMERS_ENV $MINRET_ENV $FIX_ENV"', c)                                  # never load: the donor's line
        self.assertIn('ENV_S="$ENV_Z $NOW_ENV $F2_ENV $RR_ENV"', c)
        self.assertIn('ENV_S="$ENV_S $FAST_ENV $DEVQ_ENV RLKV_PREFETCH_RR_DEVQ=1"', c)
        self.assertIn('NP_ENV="RLKV_SCHED_DEVQ_NOPROBE=1"; ENV_S="$ENV_S $NP_ENV"', c)
        self.assertIn('ACCT_ENV="RLKV_PREFETCH_PIN_ACCT=1"; JIT_ENV="RLKV_PREFETCH_JIT=1 RLKV_PREFETCH_JIT_MARGIN_S=4"', c)
        self.assertIn('ENV_SA="$ENV_S $ACCT_ENV"; ENV_SJ="$ENV_SA $JIT_ENV"', c)
        self.assertIn('ACCT_ENV="RLKV_PREFETCH_PIN_ACCT=1"; JIT_ENV="RLKV_PREFETCH_JIT=1 RLKV_PREFETCH_JIT_MARGIN_S=4"', JDONOR)   # T283's own two lines
        self.assertIn('ENV_SA="$ENV_S $ACCT_ENV"; ENV_SJ="$ENV_SA $JIT_ENV"', JDONOR)
        for k in ("SA", "SJ", "N"):
            self.assertRegex(c, r'case "\$KIND" in[^\n]*\b%s\) E="\$ENV_%s"' % (k, k), k)
        self.assertNotIn("JIT_MARGIN_S=6", c)
        lines = code(RUN)
        s_final = max(i for i, l in enumerate(lines) if re.search(r'\bENV_S="\$ENV_S ', l))
        sa = next(i for i, l in enumerate(lines) if l.startswith('ENV_SA="$ENV_S $ACCT_ENV"'))
        self.assertLess(s_final, sa, "the two preload kinds are built on the finished env of s")

    def test_the_preflight_proves_each_kind(self):
        self.assertIn("for K in N S; do   # T291-3", RUN)
        self.assertIn('case $K in N|A) WANT="0 0";; E) WANT="1 0";; X|S) WANT="1 1";; esac', RUN)
        self.assertIn('S_PLAIN=$(t260_banners "$ENV_S" | grep -cE "JUST IN TIME|PINNED MEMORY ACCOUNTING")', RUN)
        self.assertIn('N_PLAIN=$(t260_banners "$ENV_N" | grep -cE "JUST IN TIME|PINNED MEMORY ACCOUNTING|PREFETCH [A-Z ]*ACTIVE")', RUN)
        self.assertIn('for A in "SA $LM_CPU_GB" "SJ $LM_CPU_GB"; do', RUN)
        self.assertIn('set -- $A; case $1 in SA) E="$ENV_SA"; WJ=0;; SJ) E="$ENV_SJ"; WJ=1;; esac', RUN)
        self.assertIn('grep -c "PREFETCH PINNED MEMORY ACCOUNTING ACTIVE budget_bytes=$BUD "', RUN)
        self.assertIn('grep -c "PREFETCH JUST IN TIME ACTIVE margin_s=4 "', RUN)
        self.assertIn('[ "$LM_CPU_GB" = 4 ] && [ -z "$T291_BAD" ] || { say "ABORT: the T291 preflight FAILED', RUN)
        lines = RUN.splitlines()
        proof = next(i for i, l in enumerate(lines) if l.startswith('[ "$LM_CPU_GB" = 4 ] && [ -z "$T291_BAD" ]'))
        first_cell = next(i for i, l in enumerate(lines) if l.startswith("for C in $LIST; do"))
        self.assertLess(proof, first_cell, "the proof runs before any engine")

    def test_the_arm_check_is_called_in_the_run_and_at_its_end(self):
        self.assertEqual(len(re.findall(r'^\s+t291_arm_check "\$ARM" "\$SL" >> \$LOG 2>&1 \|\| \{', RUN, re.M)), 2)
        self.assertIn('NOT ITS KIND AT ITS TIER on $ARM at $EDONE requests -- ending the arm (no retry)"; touch "logs/.effect_fail_${ARM}"', RUN)
        self.assertIn('say "  $ARM: not its kind at its tier -- not banked"; touch "logs/.effect_fail_${ARM}"', RUN)
        self.assertIn("LM_REQS=$6; CUR_KIND=$7", RUN)
        self.assertEqual(RUN.count('tools/guards/effect_gate.py "$ARM" --at'), DONOR.count('tools/guards/effect_gate.py "$ARM" --at'))

    def test_its_own_names(self):
        c = "\n".join(code(RUN))
        self.assertIn("LOG=logs/t291_jit_main_run_${SUFFIX}${PHASE}_chain.log; LOCK=logs/.t291_jit_main_run_${SUFFIX}${PHASE}.lock", RUN)
        for s in ("[ -f logs/T291_HOLD ] && {", "[ -f logs/ARM_ALERT ] && {", "[ -f logs/DRIVE_HOLD ] && {", 'touch logs/T291_HOLD "logs/.effect_fail_${ARM}"; echo "T291_OTHER_USER $ARM',
                  'tools/analysis/analyze_just_in_time_main_run.py --session "$LMP"', "=== T291 COMPLETE $PHASE $SUFFIX up to $LEVEL clients",
                  "*x_${TAG}|*s_${TAG}|*j_${TAG})", "*vn_${TAG})"):
            self.assertIn(s, c)
        self.assertNotIn("T290_HOLD", c); self.assertNotIn("t290_client_sweep", c)


def arm_check(kind, serve_text, gb=4):
    """Run the runner's own t291_arm_check on a serve log; (exit code, what it printed)."""
    m = re.search(r"^t291_arm_check\(\) \{.*?^\}\n", RUN, re.M | re.S)
    d = tempfile.mkdtemp(); sl = os.path.join(d, "serve.log")
    with open(sl, "w") as fh:
        fh.write(serve_text)
    r = subprocess.run(["bash", "-c", m.group(0) + f'\nLM_CPU_GB={gb}; CUR_KIND={kind}; t291_arm_check lm_zx1 "{sl}"'], capture_output=True, text=True, timeout=30)
    return r.returncode, r.stdout


ACCT = f"RLKV: PREFETCH AT ARRIVAL ACTIVE -- pinned at most 2.0 GB of the 4 GB tier\nRLKV: PREFETCH PINNED MEMORY ACCOUNTING ACTIVE budget_bytes={BUD} -- accounting only\n"
JITB = "RLKV: PREFETCH JUST IN TIME ACTIVE margin_s=4 -- a preload accepted at arrival is started later\n"


def stats(rank=0, jit=None, budget=BUD, **kw):
    v = {"pf_acct": 1, "pf_acct_ms": 1000000, "pf_budget_bytes": budget, "pf_pin_mbs": 2000000, "pf_hold_mbs": 2100000, "pf_pin_peak_bytes": BUD,
         "pf_hold_peak_bytes": BUD, "pf_no_room": 250, "pf_unpinned_at_admission": 600, "pf_stale": 17, "pf_rr_started": 880, "pf_skip_late": 0}
    if jit is not None:
        v.update({"pf_jit_on": 1, "pf_jit_delayed": 700, "pf_jit_at_once": 100, "pf_jit_never": jit, "pf_jit_released": 650, "pf_jit_gone": 0,
                  "pf_jit_done_at_adm": 600, "pf_jit_late_at_adm": 40, "pf_jit_delay_ms_sum": 7000000, "pf_jit_delay_ms_max": 30000})
    v.update(kw)
    return f"(Worker_TP{rank} pid={100 + rank}) RLKV-PF-STATS " + " ".join(f"{k}={x}" for k, x in v.items()) + "\n"


class TheArmCheck(unittest.TestCase):
    def test_each_kind_passes_on_its_own_log_only(self):
        s, j, n = ACCT + stats(), ACCT + JITB + stats(jit=100), "RLKV FUSED COPY FIX ACTIVE\n"
        self.assertEqual(arm_check("SA", s)[0], 0); self.assertEqual(arm_check("SJ", j)[0], 0); self.assertEqual(arm_check("N", n)[0], 0)
        self.assertEqual(arm_check("SA", j)[0], 1, "the just-in-time start under the arrival-time arm's name")
        self.assertEqual(arm_check("SJ", s)[0], 1, "the preload at arrival under the just-in-time arm's name")
        self.assertEqual(arm_check("N", s)[0], 1); self.assertEqual(arm_check("N", j)[0], 1)
        self.assertEqual(arm_check("SA", n)[0], 1); self.assertEqual(arm_check("S", s)[0], 1, "an unknown kind is not passed")

    def test_the_budget_is_half_of_the_tier(self):
        self.assertEqual(arm_check("SA", ACCT + stats(budget=BUD // 2))[0], 1, "another budget in the stats line")
        self.assertEqual(arm_check("SA", ACCT + stats() + stats(rank=1, budget=BUD // 2))[0], 1, "one worker with another budget")
        self.assertEqual(arm_check("SA", ACCT)[0], 1, "no stats line yet")
        self.assertEqual(arm_check("SJ", ACCT + JITB.replace("margin_s=4", "margin_s=6") + stats(jit=1))[0], 1, "another margin")


class TheLauncher(unittest.TestCase):
    def test_held_until_the_users_word(self):
        self.assertIn("[ -f logs/T291_GO ] || touch logs/T291_HOLD", LAUNCH)
        self.assertIn('[ -f logs/T291_GO ] || stop "logs/T291_GO is absent', LAUNCH)
        self.assertNotRegex(LAUNCH, r"touch logs/T291_GO|> *logs/T291_GO")
        for old in ("T290_GO", "T290_HOLD", "T290_RESUME", "RLKV_T290_SESSIONS", "t290_launch.log"):
            self.assertNotIn(old, LAUNCH)

    def test_the_two_sessions_and_no_level(self):
        self.assertIn("SESSIONS_STR=${RLKV_T291_SESSIONS:-llama31 jr1 forward|llama31 jr2 reverse}", LAUNCH)
        self.assertIn('bash "$RUNNER" "$S_PHASE" "$SFX" "$S_ORDER"; RC=$?', LAUNCH)
        self.assertIn("RUNNER=experiments/just_in_time_preload/run_just_in_time_main_run.sh", LAUNCH)
        self.assertIn('ARMS_STR="s j n"', LAUNCH)
        self.assertIn("for A in $(for K in $ARMS_STR; do echo lm_${SFX}v${K}_s${S_LEVEL}b4; done); do", LAUNCH)
        self.assertIn("S_PHASE=$1; SFX=$2; S_LEVEL=16", LAUNCH)
        self.assertIn('[ -z "${4:-}" ] || stop "session \'$SESSION\': three words', LAUNCH)
        self.assertIn('[ ! -f logs/T291_RESUME ] && stop "results/prefetch_ceiling/$A.json exists', LAUNCH)

    def test_the_registration_must_be_binding_and_the_code_on_the_tree(self):
        for s in ("NOTE=docs/notes/just_in_time_main_run_2026-12-26.md", 'grep -q "lm_jr1" "$NOTE"', "grep -q '^\\*\\*Status: BINDING' \"$NOTE\" || stop",
                  'grep -q "PREFETCH JUST IN TIME ACTIVE" lmcache_hook/rlkv_prefetch.py', 'grep -q "PREFETCH PINNED MEMORY ACCOUNTING ACTIVE" lmcache_hook/rlkv_prefetch.py',
                  'grep -q "PREFETCH JUST IN TIME ACTIVE" tools/guards/effect_gate.py', 'grep -q "^t291_arm_check() {" "$RUNNER"', "analyze_just_in_time_main_run"):
            self.assertIn(s, LAUNCH)
        self.assertRegex(NOTE, r"(?m)^\*\*Status: BINDING", "the launcher's own grep finds the status line")
        for f, s in (("lmcache_hook/rlkv_prefetch.py", "PREFETCH JUST IN TIME ACTIVE"), ("lmcache_hook/rlkv_prefetch.py", "PREFETCH PINNED MEMORY ACCOUNTING ACTIVE"),
                     ("tools/guards/effect_gate.py", "PREFETCH JUST IN TIME ACTIVE")):
            self.assertIn(s, read(*f.split("/")), f)

    def test_the_house_checks_are_kept(self):
        for s in ("others() {", "while others; do sleep 60; done", '[ -f logs/ARM_ALERT ]  && stop', '[ -f logs/DRIVE_HOLD ] && stop',
                  '= t500 ] || stop "/mnt/tier is not the T500', "main's tree is dirty", 'tools/guards/chain_gate.sh "$RUNNER"',
                  'grep -q "^CHAIN_SUITE_RED" logs/ARM_ALERT', "if [ -f logs/DRIVE_HOLD ]; then say", "if [ -f logs/ARM_ALERT ]; then say",
                  "if [ -f logs/T291_HOLD ]; then say", "Co-Authored-By: Claude Fable 5.2 <noreply@anthropic.com>"):
            self.assertIn(s, LAUNCH)
        kept = [l for l in code(LDONOR) if l in set(code(LAUNCH))]
        self.assertGreaterEqual(len(kept), 60, "the launcher keeps its donor's checks line for line where no name changes")

    def test_no_process_literal_that_matches_itself(self):
        self.assertIn("V='vllm '", LAUNCH)
        self.assertIn("launch_just_in_time_main_ru[n]", LAUNCH)
        self.assertNotIn("launch_just_in_time_main_run.sh'", LAUNCH)

    def test_the_watchdog_does_not_know_it(self):
        self.assertNotIn("just_in_time_main_run", read("tools", "guards", "launcher_watchdog.sh"))


# ---------------------------------------------------------------- the reader, on synthetic sessions in a temporary root
BASE = {"q": 2.0, "s": 4.0, "c": 3.0, "b": 6.0}


def ttft(i, shift=None, wobble=0.05):
    c = M.R.cond_of(i)
    return BASE[c] + (shift or {}).get(c, 0.0) + wobble * ((i * 7919) % 11 - 5) / 5.0


def pfw(n_complete, n_cut, n_empty, n_adm, rank=0, first=0):
    out, i = [], first
    for n, (dk, pr, pin) in ((n_complete, (13, 13, 13)), (n_cut, (13, 5, 5)), (n_empty, (13, 0, 0)), (n_adm, (13, 13, 0))):
        for _ in range(n):
            out.append(f"(Worker_TP{rank} pid={100 + rank}) RLKV-PF-W req=cmpl-rlkv{i:06d}-0-ab disk_keys={dk} promoted={pr} pinned={pin} bytes=1 ms=5 pinned_total_gb=0.10\n")
            i += 1
    return "".join(out)


def bank(root, prefix, k, shift=None, serve="", n=2000):
    name = M.arm_name(prefix, k)
    os.makedirs(os.path.join(root, "results", "prefetch_ceiling"), exist_ok=True); os.makedirs(os.path.join(root, "logs"), exist_ok=True)
    with open(os.path.join(root, "results", "prefetch_ceiling", name + ".json"), "w") as fh:
        json.dump({"results": [{"index": i, "ttft": ttft(i, shift)} for i in range(n)]}, fh)
    with open(os.path.join(root, "logs", f"serve_lmcache_{name}.log"), "w") as fh:
        fh.write(serve)
    return name


S_SERVE = ACCT + pfw(615, 102, 148, 17) + pfw(611, 104, 153, 17, rank=1) + stats() + stats(rank=1)          # the write-up's run 1, rank 0 and 1
J_SERVE = ACCT + JITB + pfw(700, 20, 20, 40) + pfw(700, 20, 20, 40, rank=1) + stats(jit=100, pf_pin_mbs=700000, pf_no_room=50) + stats(rank=1, jit=96, pf_pin_mbs=700000, pf_no_room=50)


def session(root, prefix, j_shift=None, s_serve=S_SERVE, j_serve=J_SERVE, kinds="sjn"):
    for k in kinds:
        bank(root, prefix, k, {"s": None, "j": j_shift, "n": {"q": 1.0, "s": 0.0, "c": 4.0, "b": 8.0}}[k], {"s": s_serve, "j": j_serve, "n": ""}[k])


def reading(prefixes, root):
    with mock.patch.object(M.C, "checks", return_value=[]):
        return M.reading(prefixes, root)


class TheReader(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp()

    def test_a_started_preloads_four_ends_are_the_write_ups(self):
        self.assertEqual([M.outcome(13, 13, 13), M.outcome(13, 5, 5), M.outcome(13, 0, 0), M.outcome(13, 13, 0), M.outcome(13, 13, 12)],
                         ["complete", "cut short", "empty", "admitted meanwhile", "admitted meanwhile"])
        p = M.preloads(S_SERVE)
        self.assertEqual((p["started"], p["complete"], p["cut short"], p["empty"], p["admitted meanwhile"], p["never"], p["accepted"]), (882, 615, 102, 148, 17, 0, 882))
        self.assertAlmostEqual(p["limit_of_started"], 250 / 882)                       # the write-up's "27-28 %": 28.3 % in run 1
        self.assertEqual(p["other_rank"]["started"], 885)
        self.assertIsNone(M.preloads("no preload line"))

    def test_the_last_line_of_a_request_counts(self):
        two = pfw(0, 1, 0, 0) + pfw(1, 0, 0, 0)                                        # the same request: cut short, then complete
        self.assertEqual(M.outcomes(two)[0], {"started": 1, "complete": 1, "cut short": 0, "empty": 0, "admitted meanwhile": 0})

    def test_never_started_preloads_are_accepted_ones(self):
        p = M.preloads(J_SERVE)
        self.assertEqual((p["started"], p["never"], p["accepted"], p["complete"]), (780, 100, 880, 700))   # rank 0's own counter, not the other rank's 96
        self.assertAlmostEqual(p["complete_of_accepted"], 700 / 880); self.assertAlmostEqual(p["complete_of_started"], 700 / 780)

    def test_the_arm_table(self):
        session(self.root, "lm_zx1")
        with mock.patch.object(M.C, "checks", return_value=[]):
            v = M.arm("lm_zx1", "j", self.root); n = M.arm("lm_zx1", "n", self.root)
        self.assertEqual((v["arm"], v["n"], v["bad"]), ("lm_zx1vj_s16b4", 2000, []))
        self.assertAlmostEqual(v["cond"]["b"], 6.0, places=2); self.assertAlmostEqual(v["whole"], (4 * 2.0 + 2 * 4.0 + 2 * 3.0 + 2 * 6.0) / 10, places=3)
        self.assertAlmostEqual(v["mem"]["pin_mbs_req"], 350.0); self.assertEqual(v["mem"]["no_room"], 50)
        self.assertEqual(v["mem"]["jit"]["never"], 98)                                 # a worker's, averaged
        self.assertEqual((n["pre"], n["mem"], n["bad"]), (None, None, []))
        self.assertIsNone(M.arm("lm_zy9", "s", self.root), "an arm that is not banked is None")

    def test_the_readings_when_the_just_in_time_start_helps(self):
        for p in ("lm_zx1", "lm_zx2"):
            session(self.root, p, j_shift={"q": -0.2, "s": 0.0, "c": -0.8, "b": 0.0})
        r = reading(["lm_zx1", "lm_zx2"], self.root)
        self.assertEqual((r["j1"], r["j2"], r["j3"]), ("CONFIRMS", "HELPS", "HOLDS"))
        self.assertAlmostEqual(r["pairs"]["js"]["whole"][0], (4 * -0.2 + 2 * -0.8) / 10, places=6)
        self.assertAlmostEqual(r["pairs"]["js"]["c"][0], -0.8, places=6); self.assertAlmostEqual(r["pairs"]["sn"]["b"][0], -8.0, places=6)
        self.assertEqual(r["j1_shares"], [(615 / 882, 700 / 880)] * 2)
        self.assertEqual(r["j4"], [(1000.0, 350.0)] * 2)

    def test_j2_fails_only_when_it_hurts_and_j3_on_either_busy_part(self):
        session(self.root, "lm_zx1", j_shift={"q": 0.5, "s": 0.0, "c": 0.5, "b": 0.0})
        r = reading(["lm_zx1"], self.root)
        self.assertEqual((r["j2"], r["j3"]), ("HURTS", "HOLDS"))
        root2 = tempfile.mkdtemp(); session(root2, "lm_zx1", j_shift={"q": -0.5, "s": 0.0, "c": -0.5, "b": 0.6})
        r = reading(["lm_zx1"], root2)
        self.assertEqual((r["j2"], r["j3"], r["j3_words"]), ("HELPS", "FAILS", {"s": "LEVEL", "b": "HURTS"}))
        root3 = tempfile.mkdtemp(); session(root3, "lm_zx1")
        self.assertEqual(reading(["lm_zx1"], root3)["j2"], "LEVEL")

    def test_j1_fails_if_one_session_does_not_complete_more(self):
        session(self.root, "lm_zx1")
        session(self.root, "lm_zx2", j_serve=ACCT + JITB + pfw(500, 20, 20, 40) + stats(jit=300))          # 500 of 880 accepted: below s's 615 of 882
        r = reading(["lm_zx1", "lm_zx2"], self.root)
        self.assertEqual(r["j1"], "FAILS")
        self.assertGreater(500 / 580, 615 / 882, "the share of the STARTED ones would have passed: it is not the reading")

    def test_running_and_not_read(self):
        session(self.root, "lm_zx1", kinds="sn")
        r = reading(["lm_zx1"], self.root)
        self.assertEqual((r["j1"], r["j2"], r["j3"]), ("RUNNING",) * 3)
        self.assertIsNotNone(r["pairs"]["sn"]["whole"])
        root2 = tempfile.mkdtemp(); session(root2, "lm_zx1", j_serve=ACCT + pfw(700, 20, 20, 40) + stats())   # j without its banner
        r = reading(["lm_zx1"], root2)
        self.assertEqual((r["j1"], r["j2"], r["j3"]), ("NOT READ",) * 3)
        self.assertTrue(any("just-in-time banner (margin 4 s) is missing" in x for x in r["not_read"]))

    def test_the_checks_that_void_an_arm(self):
        with mock.patch.object(M.C, "checks", return_value=[]):
            chk = lambda k, serve, n=2000: M.checks(k, "x", serve, M.J.memory(serve, n) if k != "n" else None, n, self.root)  # noqa: E731
            self.assertEqual(chk("s", S_SERVE), []); self.assertEqual(chk("j", J_SERVE), []); self.assertEqual(chk("n", ""), [])
            self.assertTrue(any("present on the arrival-time arm" in b for b in chk("s", J_SERVE)))
            self.assertTrue(any("never load carries" in b for b in chk("n", ACCT)))
            self.assertTrue(any("no accounting banner" in b for b in chk("s", pfw(1, 0, 0, 0) + stats())))
            self.assertTrue(any("registered 2147483648" in b for b in chk("s", ACCT + stats(budget=BUD // 2))))
            self.assertTrue(any("no worker printed" in b for b in chk("s", ACCT)))
            self.assertTrue(any("no preload was held" in b for b in chk("j", ACCT + JITB + stats(jit=5, pf_jit_delayed=0))))
            self.assertTrue(any("requests served without error" in b for b in chk("s", S_SERVE, 1900)))

    def test_the_arms_own_setting_is_checked_as_the_sweeps(self):
        with mock.patch.object(M.C, "checks", return_value=["the other jobs"]) as c:
            session(self.root, "lm_zx1")
            v = {k: M.arm("lm_zx1", k, self.root) for k in "sjn"}
        self.assertEqual([call.args[0] for call in c.call_args_list], ["s", "s", "n"], "j is checked as the sweep's arm s")
        self.assertEqual([call.args[3] for call in c.call_args_list], [16, 16, 16])
        self.assertTrue(all("the other jobs" in v[k]["bad"] for k in "sjn"))

    def test_the_report_prints_the_registration_first(self):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf), mock.patch.object(M, "REPO", self.root), mock.patch.object(M, "report", wraps=lambda *a, **k: M.reading([], self.root)):
            M.main([])
        self.assertIn("docs/notes/just_in_time_main_run_2026-12-26.md", buf.getvalue().splitlines()[0])
        session(self.root, "lm_zx1", j_shift={"c": -0.8})
        lines = []
        with mock.patch.object(M.C, "checks", return_value=[]):
            M.report(["lm_zx1"], self.root, out=lines.append)
        text = "\n".join(lines)
        for s in ("accepted 880 = started 780 + never started 100", "complete 615, cut short 102, empty 148, admitted meanwhile 17", "28.3 % of the started",
                  "J1 more preloads complete (complete / accepted, rank 0; s -> j by session: 69.7 % -> 79.5 %): CONFIRMS", "J2 TTFT over the whole run, j - s",
                  "J3 the SSD-busy parts, j - s", "350 / 1000 (35 %)", "refused for no room 250", "never started 98"):
            self.assertIn(s, text)


class TheRegistration(unittest.TestCase):
    def test_it_names_what_the_run_needs(self):
        for s in ("**Status: BINDING (2026-12-26", "No arm had run when this line was written", "lm_jr1", "lm_jr2", "logs/T291_GO", "lm_jr{1,2}v{s,j,n}_s16b4",
                  "RLKV_PREFETCH_PIN_ACCT=1", "RLKV_PREFETCH_JIT=1 RLKV_PREFETCH_JIT_MARGIN_S=4", "**J1 ", "**J2 ", "**J3 ", "**J4 ", "0.51 +- 0.12 s",
                  "28.3 / 27.7 %", "stoch_a_w16", "q s c b q c s q b q", "## 6. Expected", "## 7. Limits", "within the run-to-run floor"):
            self.assertIn(s, NOTE)
        self.assertEqual(len(re.findall(r"\*\*Fails if\*\*", NOTE)), 3, "J1, J2 and J3 each say what fails them")

    def test_the_reader_reads_what_is_registered(self):
        self.assertEqual((M.SESSIONS, M.KINDS, M.LEVEL, M.BUDGET), (("lm_jr1", "lm_jr2"), ("s", "j", "n"), 16, BUD))
        self.assertEqual(M.PAIRS, (("j", "s"), ("s", "n"), ("j", "n")))
        self.assertEqual(M.J.JIT_BANNER, "PREFETCH JUST IN TIME ACTIVE margin_s=4 ")

    def test_its_wording(self):
        self.assertNotRegex(NOTE, r"(?i)falsif|beats PCR|\bPEEK\b")
        self.assertNotRegex(NOTE, r"(?i)\b(wear|stall|TBW|fault|throttl)")
        self.assertNotRegex(NOTE, r"(?i)decision [12]\b")

    def test_the_documents_name_it(self):
        self.assertIn("| `just_in_time_preload/` (the main run) | T291 |", read("experiments", "README.md"))
        self.assertIn("experiments/just_in_time_preload/", read("README.md"))
        names = read("docs", "NAMES.md")
        for f in ("experiments/just_in_time_preload/run_just_in_time_main_run.sh", "experiments/just_in_time_preload/launch_just_in_time_main_run.sh",
                  "tools/analysis/analyze_just_in_time_main_run.py", "docs/notes/just_in_time_main_run_2026-12-26.md", "tests/test_run_just_in_time_main_run.py"):
            self.assertIn(f"| `{f}` | T291 |", names); self.assertTrue(os.path.exists(os.path.join(REPO, f)), f)
        own = read("experiments", "just_in_time_preload", "README.md")
        for s in ("logs/T291_GO", "lm_jr1", "docs/notes/just_in_time_main_run_2026-12-26.md", "analyze_just_in_time_main_run.py", "launch_just_in_time_main_run.sh"):
            self.assertIn(s, own)


if __name__ == "__main__":
    unittest.main()
