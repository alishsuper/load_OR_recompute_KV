"""T292 (2026-12-27): Kimi's Mooncake traces on Qwen3-8B and Mistral-7B in the current setting --
experiments/mooncake_traces_chat_and_agents/run_mooncake_traces_two_models.sh, its launcher, its reader
(tools/analysis/analyze_mooncake_traces_two_models.py) and the registration (a DRAFT).

Pinned: the runner is its donor (T275's run_mooncake_traces.sh) but for the named changes; the model selects its arm letter and
its tokenizer's workloads; the setting is fixed and a model without measured constants is refused in every mode but the measuring
one; the arms are selected, n always among them; the pilot and the measuring step are what the header says; a refused start sets
the hold and the alert; the launcher has no default sessions, wants BINDING for mode full only and stops after a runner that did
not exit 0; the reader reads T1-T3 as registered. The runner and the launcher are only ever executed here on refusals that end
before any file is written, in an empty directory where no run could start; nothing reads a file a run creates, and the
fixtures' sessions (lm_zx, lm_zy) are not the task's."""
import contextlib
import io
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
import analyze_mooncake_traces_two_models as M  # noqa: E402


def read(*p):
    with open(os.path.join(REPO, *p)) as fh:
        return fh.read()


D = os.path.join(REPO, "experiments", "mooncake_traces_chat_and_agents")
RUNNER_PATH = os.path.join(D, "run_mooncake_traces_two_models.sh")
LAUNCH_PATH = os.path.join(D, "launch_mooncake_traces_two_models.sh")
RUN = read("experiments", "mooncake_traces_chat_and_agents", "run_mooncake_traces_two_models.sh")
LAUNCH = read("experiments", "mooncake_traces_chat_and_agents", "launch_mooncake_traces_two_models.sh")
DONOR = read("experiments", "mooncake_traces_chat_and_agents", "run_mooncake_traces.sh")
LDONOR = read("experiments", "just_in_time_preload", "launch_just_in_time_main_run.sh")
NOTE = read("docs", "notes", "mooncake_traces_two_models_2026-12-27.md")
HEAD, BODY = RUN.split("\nPHASE=${1:?qwen3|mistral|llama31}", 1)
BODY = "PHASE=${1:?qwen3|mistral|llama31}" + BODY
ARGS = BODY.split('\nmkdir "$LOCK"', 1)[0]          # the argument block: everything before the first file is written


def code(text):
    return [l for l in text.splitlines() if l.strip() and not l.lstrip().startswith("#")]


def clean_env(**extra):
    env = {k: v for k, v in os.environ.items() if not k.startswith("RLKV_")}
    env.update(extra)
    return env


def run_refusal(path, args, **env):
    """Run a script that must refuse: in an empty directory (no logs/ -- nothing could start there), no RLKV_ variable inherited."""
    with tempfile.TemporaryDirectory() as tmp:
        r = subprocess.run(["bash", path] + list(args), cwd=tmp, env=clean_env(**env), capture_output=True, text=True, timeout=60)
        left = os.listdir(tmp)
    return r.returncode, r.stdout + r.stderr, left


def args_vars(model, trace, suffix, order, show, **env):
    """The argument block alone, evaluated by bash: the names it derives."""
    script = ARGS + "\necho \"" + show + "\"\n"
    with tempfile.TemporaryDirectory() as tmp:
        r = subprocess.run(["bash", "-c", script, "x", model, trace, suffix, order], cwd=tmp, env=clean_env(**env), capture_output=True, text=True, timeout=60)
    return r.returncode, r.stdout.strip()


class TheRunnerIsItsDonorButForTheNamedChanges(unittest.TestCase):
    def test_both_parse(self):
        for f in (RUNNER_PATH, LAUNCH_PATH):
            self.assertEqual(subprocess.run(["bash", "-n", f]).returncode, 0, f)
            self.assertTrue(os.access(f, os.X_OK), f)

    def test_every_other_donor_line_is_kept(self):
        mine = set(code(RUN))
        missing = [l for l in code(DONOR) if l not in mine]
        changed = ("TRACE=${1:?conv|tool}; SUFFIX=", "if [ \"$FIX\" = 1 ]; then [ \"$TRACE\" = conv ]", "PHASE=llama31", "FIX=${RLKV_TRACE_FIX:-0}",
                   "case \"$WINDOW\" in 32k) MAXLEN=32768;; 16k)", "case \"$TRACE\" in conv) WL_T275=", "PILOT_REQS=${RLKV_T275_PILOT_REQS:-}",
                   "a pilot needs a session suffix with a p", "NREQ_T275=${PILOT_REQS:-2000}", "LOG=logs/t275_traces_", "HOLDF=logs/T275_HOLD",
                   "LOG=logs/t277_tracefix_", "mkdir \"$LOCK\"", "python3 -c \"import json,sys; m=json.load(open('data/workload/$WL_CHECK/manifest.json'))",
                   "case \"$PHASE\" in llama31) OFF_C=", "OFF_C=\"${RLKV_T262_OFF_C:-$OFF_C}\"", "[ \"$COTENANT_PH\" = 200 ] && [ \"$COTENANT_MAX_GB\" = 10000 ]",
                   "say \"T275 step 23:", ".venv/bin/python hw_etiquette.py", "say \"OTHER USER'S WORK", "touch logs/T275_HOLD", "--unit=rlkv-t275-${ARM}",
                   "analyze_changing_load_pilot.py --effect-live \"$ARM\"", "analyze_changing_load_pilot.py --effect \"$ARM\"",
                   "hard_teardown || { say \"$1 ABORTING: could not free the GPUs\"", "KS=\"N A H E X Q S\"", "if [ \"$FIX\" = 1 ]; then   # T277: the two fixes",
                   "P=v; WL=$WL_T275", "LIST=\"${LMP}${P}s_s16b4", "[ \"$FIX\" = 1 ] && LIST=", "[ -f $HOLDF ] && { say", "[ -f logs/DRIVE_HOLD ] && { say",
                   "if [ \"$FIX\" = 1 ]; then   # T277", "analyze_mooncake_traces_fix.py --session", "else   # T277", "analyze_mooncake_traces.py --session",
                   "if [ \"$FIX\" = 1 ]; then echo \"=== T277 COMPLETE", "echo \"=== T275 COMPLETE")
        unexplained = [l for l in missing if not any(c in l for c in changed) and l.strip() != "fi"]
        self.assertEqual(unexplained, [], "lines of the donor changed without being named here")
        self.assertLessEqual(len(missing), 42, "the runner is a copy with named changes, not a rewrite")
        self.assertGreaterEqual(len([l for l in code(DONOR) if l in mine]), 300)

    def test_the_header_names_each_change(self):
        for k in range(1, 7):
            self.assertIn(f"(T292-{k})", HEAD, f"the header does not name change T292-{k}")
            self.assertIn(f"T292-{k}", BODY, f"change T292-{k} is not marked where it is made")
        self.assertIn("# ---- T275's header:", HEAD)
        self.assertIn("# T275 -- STEP 23: KIMI'S MOONCAKE TRACES", HEAD.split("# ---- T275's header:")[1], "the donor's header is kept below")
        self.assertIn("REGISTERED in\n# docs/notes/mooncake_traces_two_models_2026-12-27.md", HEAD.replace("REGISTERED in docs", "REGISTERED in\n# docs"))

    def test_the_arm_environments_are_the_donors(self):
        for l in code(DONOR):
            if l.startswith("ENV_") or l.startswith("NP_ENV=") or l.startswith("FAST_ENV=") or l.startswith("DEVQ_ENV="):
                self.assertIn(l, RUN)
        self.assertIn('ENV_B="$ENV_S RLKV_SCHED_CPU_BEYOND_GPU=1 RLKV_SCHED_KEEP_DECLINE=1"', RUN, "b is exactly T277's arm b")
        self.assertIn("phase_qwen3() { MODEL=Qwen/Qwen3-8B;", RUN)
        self.assertIn("phase_mistral() { MODEL=mistralai/Mistral-7B-Instruct-v0.3;", RUN)
        self.assertIn("phase_$PHASE", RUN)


class TheModelSelectsItsNames(unittest.TestCase):
    SHOW = "$P|$WL_T275|$WL_RATE|$MAXLEN|$LOG|$LOCK|$HOLDF|$LMP|$ARMS_SEL|$NREQ_T275|$SCHED_WANT"

    def test_each_model_and_trace_in_the_measuring_mode(self):
        want = {("qwen3", "conv"): ("w", "mcconv2000sp32q", "hiloc4800"), ("qwen3", "tool"): ("w", "mctool2000sp32q", "hiloc4800"),
                ("mistral", "conv"): ("m", "mcconv2000sp32m", "hiloc4800MiL"), ("mistral", "tool"): ("m", "mctool2000sp32m", "hiloc4800MiL"),
                ("llama31", "conv"): ("v", "mcconv2000sp32t", "hiloc4800T3L"), ("llama31", "tool"): ("v", "mctool2000sp32t", "hiloc4800T3L")}
        for (model, trace), (p, wl, rag) in want.items():
            rc, out = args_vars(model, trace, "zx", "forward", self.SHOW, RLKV_T292_MODE="rate")
            self.assertEqual(rc, 0, out)
            self.assertEqual(out, f"{p}|{wl}|{rag}|32768|logs/t292_traces_{model}_{trace}_zx_chain.log|logs/.t292_traces_{model}_{trace}_zx.lock|"
                                  f"logs/T292_HOLD|lm_zx|x|280|q")
            self.assertTrue(os.path.exists(os.path.join(REPO, "data", "workload", wl, "manifest.json")), wl)

    def test_the_full_mode_and_the_pilot_on_the_model_with_constants(self):
        rc, out = args_vars("llama31", "conv", "zx", "reverse", "$ARMS_SEL|$NREQ_T275|$SCHED_WANT|$T292_P_US|$T292_RS|$RLKV_COTENANT_SSD_JOB")
        self.assertEqual((rc, out), (0, "s b e a n|2000|q,s,c,b,q,c,s,q,b,q|243|2733|reads"))
        rc, out = args_vars("llama31", "tool", "zx", "forward", "$ARMS_SEL|$NREQ_T275|$SCHED_WANT", RLKV_T292_MODE="pilot")
        self.assertEqual((rc, out), (0, "s n|600|q,s,q"))
        rc, out = args_vars("llama31", "conv", "zx", "forward", "$ARMS_SEL", RLKV_T292_ARMS="b n")
        self.assertEqual((rc, out), (0, "b n"))

    def test_the_arm_files_follow_the_donors_pattern(self):
        self.assertIn('LIST=""; for K in $ARMS_SEL; do LIST="$LIST ${LMP}${P}${K}_s16b4|4|stoch_a_w16|${WL}|${NREQ_T275}|$(echo "$K" | tr a-z A-Z)"; done; LIST=${LIST# }', RUN)
        self.assertIn("[ \"$ORDER\" = reverse ] && LIST=$(echo $LIST | tr ' ' '\\n' | tac | tr '\\n' ' ')", RUN)
        self.assertIn('WL=$WL_T275; [ "$DMODE" = rate ] && WL=$WL_RATE', RUN)
        self.assertIn("--max-model-len $MAXLEN", RUN)
        self.assertIn("--unit=rlkv-t292-${ARM}", RUN)

    def test_wrong_arguments_are_refused_before_anything_is_written(self):
        for args, env, say in ((["gemma", "conv", "zx", "forward"], {}, "model must be qwen3, mistral or llama31"),
                               (["llama31", "rag", "zx", "forward"], {}, "trace must be conv or tool"),
                               (["llama31", "conv", "zx", "sideways"], {}, "order must be forward or reverse"),
                               (["llama31", "conv", "zx", "forward", "16k"], {}, "four arguments"),
                               (["llama31", "conv", "zx", "forward"], {"RLKV_T292_MODE": "smoke"}, "must be full, pilot or rate")):
            rc, out, left = run_refusal(RUNNER_PATH, args, **env)
            self.assertEqual(rc, 2, (args, out)); self.assertIn(say, out); self.assertEqual(left, [], "a refusal writes nothing")


class TheSettingIsFixed(unittest.TestCase):
    def test_the_table(self):
        self.assertRegex(RUN, r"(?m)^  llama31\) T292_P_US=243; T292_RS=2733;;")
        tab = dict(re.findall(r"(?m)^  (\w+)\) +T292_P_US=(\d*); +T292_RS=\d*;;", RUN))
        self.assertEqual(set(tab), {"llama31", "qwen3", "mistral"})
        for m in ("qwen3", "mistral"):
            if not tab[m]:                    # until the measuring step fills the table: every mode but the measuring one refuses the model
                for mode in ("full", "pilot"):
                    rc, out, left = run_refusal(RUNNER_PATH, [m, "conv", "zx", "forward"], RLKV_T292_MODE=mode)
                    self.assertEqual(rc, 2, out); self.assertIn(f"REFUSED: {m} has no constants measured on this SSD", out)
                    self.assertIn("RLKV_T292_MODE=rate", out); self.assertEqual(left, [])
        # 12-28: the measuring steps filled the table (lm_rtq1wx: 270 us, 2,765 MB/s; lm_rtm1mx: 267 us, 2,636 MB/s)
        self.assertRegex(RUN, r"(?m)^  qwen3\)   T292_P_US=270; T292_RS=2765;;"); self.assertRegex(RUN, r"(?m)^  mistral\) T292_P_US=267; T292_RS=2636;;")
        for old in ("RLKV_SCHED_OFFLINE_RS_MBPS=2198", "RLKV_SCHED_OFFLINE_RS_MBPS=1376", "RLKV_SCHED_OFFLINE_RS_MBPS=2182", "T292_RS=1376", "T292_RS=2182"):
            self.assertNotIn(old, "\n".join(code(RUN)), "the earlier drive's constants are not carried over")

    def test_a_model_without_constants_is_refused_whatever_the_table_holds(self):
        script = ARGS.replace("T292_P_US=243; T292_RS=2733;;", "T292_P_US=; T292_RS=;;")
        self.assertNotEqual(script, ARGS)
        with tempfile.TemporaryDirectory() as tmp:
            r = subprocess.run(["bash", "-c", script + "\necho STARTED\n", "x", "llama31", "conv", "zx", "forward"], cwd=tmp, env=clean_env(),
                               capture_output=True, text=True, timeout=60)
            self.assertEqual(r.returncode, 2); self.assertIn("REFUSED: llama31 has no constants", r.stdout); self.assertNotIn("STARTED", r.stdout)
            r = subprocess.run(["bash", "-c", script + "\necho STARTED\n", "x", "llama31", "conv", "zx", "forward"], cwd=tmp,
                               env=clean_env(RLKV_T292_MODE="rate"), capture_output=True, text=True, timeout=60)
            self.assertEqual((r.returncode, r.stdout.strip()), (0, "STARTED"), "the measuring mode is how the table gets its values")

    def test_constants_from_the_environment_are_refused(self):
        for var, val in (("RLKV_T262_OFF_C", "RLKV_SCHED_OFFLINE_P_US=1 RLKV_SCHED_OFFLINE_RS_MBPS=1"), ("RLKV_T262_DEVQ_RS", "2198"), ("RLKV_T262_DEVQ_LAT_MS", "9")):
            rc, out, left = run_refusal(RUNNER_PATH, ["llama31", "conv", "zx", "forward"], **{var: val})
            self.assertEqual(rc, 2, out); self.assertIn("are not taken from the environment", out); self.assertEqual(left, [])
        rc, out = args_vars("qwen3", "conv", "zx", "forward", "ok", RLKV_T292_MODE="rate", RLKV_T262_DEVQ_RS="1")
        self.assertEqual((rc, out), (0, "ok"), "the measuring step takes the rate with no floor, as the Llama-3.1 step did")
        rc, out, _ = run_refusal(RUNNER_PATH, ["qwen3", "conv", "zx", "forward"], RLKV_T292_MODE="rate", RLKV_T262_DEVQ_LAT_MS="9")
        self.assertEqual(rc, 2, out)

    def test_the_reading_job_and_the_busy_threshold(self):
        for var, val in (("RLKV_COTENANT_SSD_JOB", "writer"), ("RLKV_COTENANT_READ_THREADS", "32")):
            rc, out, left = run_refusal(RUNNER_PATH, ["llama31", "conv", "zx", "forward"], **{var: val})
            self.assertEqual(rc, 2, out); self.assertIn("the reading job at 128 threads", out); self.assertEqual(left, [])
        for s in ("export RLKV_COTENANT_SSD_JOB=reads", 'DEVQ_RS=${T292_RS:-1}; DEVQ_LAT=5',
                  'OFF_C="RLKV_SCHED_OFFLINE_P_US=${T292_P_US:-1} RLKV_SCHED_OFFLINE_RS_MBPS=${T292_RS:-1}"',
                  '= t500 ] || { say "ABORT: /mnt/tier is not the T500', "LM_CPU_GB=4", 'COTENANT_SCHEDULE="$SCHED_WANT"',
                  '[ "$COTENANT_SCHEDULE" = "$SCHED_WANT" ] && [ "$CPU_WORKERS" -ge 8 ]'):
            self.assertIn(s, RUN)
        self.assertNotIn("${RLKV_T262_OFF_C:-$OFF_C}", RUN)


class TheArmsAreSelected(unittest.TestCase):
    def test_the_rules(self):
        for arms, say in (("s e a", "must hold n"), ("s j n", "'j' is not one of s b e a n"), ("s s n", "names arm s twice"), ("x n", "arm x is the measuring step's")):
            rc, out, left = run_refusal(RUNNER_PATH, ["llama31", "conv", "zx", "forward"], RLKV_T292_ARMS=arms)
            self.assertEqual(rc, 2, (arms, out)); self.assertIn(say, out); self.assertEqual(left, [])
        rc, out, _ = run_refusal(RUNNER_PATH, ["llama31", "conv", "zx", "forward"], RLKV_T292_MODE="pilot", RLKV_T292_ARMS="s b n")
        self.assertEqual(rc, 2); self.assertIn("the pilot runs arms s and n only", out)
        rc, out, _ = run_refusal(RUNNER_PATH, ["qwen3", "conv", "zx", "forward"], RLKV_T292_MODE="rate", RLKV_T292_ARMS="s n")
        self.assertEqual(rc, 2); self.assertIn("the measuring step runs one arm, x", out)

    def test_the_preflight_proves_every_kind(self):
        for s in ('KS="N A H E X Q S B"', "if :; then   # T292-3 (T277): the two fixes announce themselves on b and nowhere else",
                  'case $K in B) [ "${BG:-0}" -ge 1 ] && [ "${KD:-0}" -ge 1 ] ||', '*) [ "${BG:-0}" = 0 ] && [ "${KD:-0}" = 0 ] ||',
                  "case $K in N|A) WANT=\"0 0\";; H|E) WANT=\"1 0\";; X|Q|S|B) WANT=\"1 1\";; esac",
                  'SCHED CPU PART COUNTED BEYOND THE GPU PREFIX', "SCHED KEEP DECLINE ACTIVE", "FIX=0"):
            self.assertIn(s, RUN)
        self.assertNotIn("RLKV_TRACE_FIX", "\n".join(code(RUN)))

    def test_the_modes_checks(self):
        for s in ('[ "$DMODE" = rate ] || .venv/bin/python3 tools/analysis/analyze_changing_load_pilot.py --effect-live "$ARM" --schedule "$COTENANT_SCHEDULE"',
                  '[ "$DMODE" = rate ] || .venv/bin/python3 tools/analysis/analyze_changing_load_pilot.py --effect "$ARM" --schedule "$COTENANT_SCHEDULE"',
                  '[ "$DMODE" = rate ] && WL_CHECK=$WL_RATE', 'DEVQ_RS="${RLKV_T262_DEVQ_RS:-$DEVQ_RS}"; DEVQ_LAT="${RLKV_T262_DEVQ_LAT_MS:-5}"',
                  'analyze_mooncake_traces_two_models.py --rate "$ARM"', 'analyze_mooncake_traces_two_models.py --pilot "$PHASE" "$TRACE" "$LMP"',
                  'analyze_mooncake_traces_two_models.py --session "$PHASE" "$TRACE" "$LMP"', '[ "$DMODE" = full ] || say "MODE $DMODE (T292-4): NOT A RESULT"',
                  'tools/guards/effect_gate.py "$ARM" --at "$EDONE"', 'tools/analysis/arm_verdict.py "$1" --lmcache'):
            self.assertIn(s, RUN)
        import analyze_changing_load_pilot as R
        self.assertEqual(R.starts(("q", "s", "q")), ([1], []), "the pilot's schedule: one start of the SSD-busy job, none of the CPU job")
        self.assertEqual(R.cond_of(250, ("q", "s", "q")), "s")


class TheModesScheduleIsTheOneTheRunUses(unittest.TestCase):
    """12-27: the first measuring step aborted at its preflight -- the donor's schedule line came AFTER the mode's and overwrote it."""

    def test_no_assignment_of_the_schedule_follows_the_modes(self):
        lines = RUN.split("\n")
        at = [i for i, l in enumerate(lines) if l.startswith("COTENANT_SCHEDULE=")]
        self.assertEqual(len(at), 2, at)
        self.assertTrue(lines[at[0]].startswith('COTENANT_SCHEDULE="q,s,c,b,q,c,s,q,b,q"'), lines[at[0]])
        self.assertTrue(lines[at[1]].startswith('COTENANT_SCHEDULE="$SCHED_WANT"'), lines[at[1]])
        self.assertEqual([l for l in lines[at[1] + 1:] if re.match(r"\s*COTENANT_SCHEDULE=", l)], [])


class ARefusedStartStopsTheSession(unittest.TestCase):
    def test_the_three_refusals_set_the_hold_and_the_alert(self):
        for l in ('.venv/bin/python hw_etiquette.py >> $LOG 2>&1 || { say "PREFLIGHT FAILED for $ARM -- the arm is not started; logs/T292_HOLD set (the user decides)"; touch logs/T292_HOLD "logs/.effect_fail_${ARM}"; echo "T292_REFUSED_START $ARM',
                  'touch logs/T292_HOLD "logs/.effect_fail_${ARM}"; echo "T292_OTHER_USER $ARM',
                  'hard_teardown || { say "$1 ABORTING: could not free the GPUs -- logs/T292_HOLD set (the user decides)"; touch logs/T292_HOLD; echo "T292_GPUS_NOT_FREE $1'):
            hit = [x for x in RUN.splitlines() if l in x]
            self.assertEqual(len(hit), 1, l)
            self.assertIn("logs/ARM_ALERT", hit[0])
            after = RUN.split(hit[0], 1)[1].splitlines()[1]
            self.assertTrue("return 1" in hit[0] or after.strip() == "return 1", "the arm is not started")
        self.assertNotIn("T275_HOLD", "\n".join(code(RUN)))

    def test_the_cell_loop_stops_at_each_hold(self):
        loop = RUN.split("for C in $LIST; do", 1)[1].split("\ndone", 1)[0]
        for s in ('[ -f $HOLDF ] && { say "$HOLDF is set', "[ -f logs/ARM_ALERT ] && { say", "[ -f logs/GPU_HOLD ] && { say", "[ -f logs/DRIVE_HOLD ] && { say"):
            line = [x for x in loop.splitlines() if s in x]
            self.assertEqual(len(line), 1, s); self.assertIn("STOPPED=1; break; }", line[0])
        self.assertLess(loop.index("logs/GPU_HOLD"), loop.index("run_cell "), "the holds are read before the cell starts")
        self.assertIn('[ "$STOPPED" = 1 ] && { echo "=== T292 STOPPED', RUN)
        self.assertIn("exit 3; }   # T292-5", RUN)
        self.assertLess(RUN.index("=== T292 STOPPED"), RUN.index("=== T292 COMPLETE"))


class TheLauncher(unittest.TestCase):
    def test_no_default_sessions_and_a_known_mode(self):
        rc, out, left = run_refusal(LAUNCH_PATH, [])
        self.assertEqual(rc, 2, out); self.assertIn("RLKV_T292_SESSIONS is not set", out); self.assertEqual(left, [])
        self.assertIn("SESSIONS_STR=${RLKV_T292_SESSIONS:-}", LAUNCH)
        self.assertLess(LAUNCH.index("RLKV_T292_SESSIONS is not set"), LAUNCH.index("touch logs/T292_HOLD"), "refused before it arms")
        self.assertLess(LAUNCH.index("RLKV_T292_MODE must be full, pilot or rate"), LAUNCH.index("touch logs/T292_HOLD"))
        self.assertLess(LAUNCH.index("RLKV_T292_ARMS selects arms in mode full only"), LAUNCH.index("touch logs/T292_HOLD"))

    def test_held_until_the_users_word(self):
        self.assertIn("[ -f logs/T292_GO ] || touch logs/T292_HOLD", LAUNCH)
        self.assertIn('[ -f logs/T292_GO ] || stop "logs/T292_GO is absent', LAUNCH)
        self.assertNotRegex(LAUNCH, r"touch logs/T292_GO|> *logs/T292_GO")
        for old in ("T291_GO", "T291_HOLD", "T291_RESUME", "RLKV_T291_SESSIONS", "t291_launch.log"):
            self.assertNotIn(old, LAUNCH)

    def test_the_mode_and_the_arms_are_passed_through(self):
        for s in ('export RLKV_T292_MODE=$DMODE; [ "$DMODE" = full ] && export RLKV_T292_ARMS="$ARMS_STR"',
                  'case "$DMODE" in full) ARMS_STR="${RLKV_T292_ARMS:-s b e a n}";; pilot) ARMS_STR="s n";; rate) ARMS_STR="x";; esac',
                  'bash "$RUNNER" "$S_PHASE" "$S_TRACE" "$SFX" "$S_ORDER"; RC=$?',
                  "RUNNER=experiments/mooncake_traces_chat_and_agents/run_mooncake_traces_two_models.sh",
                  "for A in $(for K in $ARMS_STR; do echo lm_${SFX}${LET}${K}_s16b4; done); do",
                  '[ ! -f logs/T292_RESUME ] && stop "results/prefetch_ceiling/$A.json exists', '[ $# = 4 ] || stop "session \'$SESSION\': four words'):
            self.assertIn(s, LAUNCH)

    def test_binding_for_a_result_a_draft_for_the_two_steps(self):
        self.assertIn("NOTE=docs/notes/mooncake_traces_two_models_2026-12-27.md", LAUNCH)
        self.assertIn('if [ "$DMODE" = full ]; then grep -q \'^\\*\\*Status: BINDING\' "$NOTE" || stop', LAUNCH)
        self.assertIn("else grep -qE '^\\*\\*Status: (DRAFT|BINDING)' \"$NOTE\" || stop", LAUNCH)
        self.assertRegex(NOTE, r"(?m)^\*\*Status: (DRAFT|BINDING)", "the launcher's own grep finds the status line")

    def test_a_model_without_constants_is_stopped_before_the_gate(self):
        line = '[ "$DMODE" = rate ] || grep -qE "^  $S_PHASE\\) +T292_P_US=[0-9]+; +T292_RS=[0-9]+;;" "$RUNNER" || stop'
        self.assertIn(line, LAUNCH)
        self.assertLess(LAUNCH.index(line), LAUNCH.index('if ! tools/guards/chain_gate.sh "$RUNNER"'))
        self.assertRegex(RUN, r"(?m)^  llama31\) +T292_P_US=[0-9]+; +T292_RS=[0-9]+;;", "the launcher's pattern reads the runner's table")

    def test_the_house_checks_are_kept(self):
        for s in ("others() {", "while others; do sleep 60; done", '[ -f logs/ARM_ALERT ]  && stop', '[ -f logs/DRIVE_HOLD ] && stop', '[ -f logs/GPU_HOLD ]   && stop',
                  '= t500 ] || stop "/mnt/tier is not the T500', "main's tree is dirty", 'tools/guards/chain_gate.sh "$RUNNER"',
                  'grep -q "^CHAIN_SUITE_RED" logs/ARM_ALERT', "Co-Authored-By: Claude Fable 5.2 <noreply@anthropic.com>",
                  'grep -q "SCHED KEEP DECLINE ACTIVE" lmcache_hook/rlkv_sched_rule.py', 'grep -q "SCHED CPU PART COUNTED BEYOND THE GPU PREFIX" lmcache_hook/rlkv_sched_rule.py'):
            self.assertIn(s, LAUNCH)
        hook = read("lmcache_hook", "rlkv_sched_rule.py")
        self.assertIn("SCHED KEEP DECLINE ACTIVE", hook); self.assertIn("SCHED CPU PART COUNTED BEYOND THE GPU PREFIX", hook)
        kept = [l for l in code(LDONOR) if l in set(code(LAUNCH))]
        self.assertGreaterEqual(len(kept), 45, "the launcher keeps its donor's checks line for line where no name changes")

    def session_loop(self, runner_body, sessions, pre=""):
        """The launcher's own session loop, run in an empty directory against a stand-in runner; returns (exit, calls, log)."""
        loop = LAUNCH.split("\nRC_ALL=0\n", 1)[1]
        with tempfile.TemporaryDirectory() as tmp:
            os.mkdir(os.path.join(tmp, "logs"))
            with open(os.path.join(tmp, "stand_in.sh"), "w") as fh:
                fh.write("#!/bin/bash\necho \"$*\" >> calls.txt\n" + runner_body + "\n")
            script = ('say() { echo "$*"; }; LOG=launch.log; DMODE=full; RUNNER=stand_in.sh\nSESSIONS=(' + " ".join(f'"{s}"' for s in sessions) + ")\n"
                      + pre + "\nRC_ALL=0\n" + loop)
            r = subprocess.run(["bash", "-c", script], cwd=tmp, env=clean_env(), capture_output=True, text=True, timeout=60)
            def text(name):
                if not os.path.exists(os.path.join(tmp, name)):
                    return ""
                with open(os.path.join(tmp, name)) as fh:
                    return fh.read()
            calls, log = text("calls.txt").split("\n")[:-1], text("launch.log")
        return r.returncode, calls, r.stdout + log

    def test_it_stops_after_a_runner_that_did_not_exit_0(self):
        two = ["qwen3 conv zx forward", "mistral conv zy forward"]
        rc, calls, out = self.session_loop("exit 0", two)
        self.assertEqual((rc, calls), (0, two), out)
        rc, calls, out = self.session_loop("exit 3", two)
        self.assertEqual((rc, calls), (3, two[:1]), "a refused start in the first session: the second is not started")
        self.assertIn("the sessions after zx are not started", out); self.assertIn("worst runner exit 3", out)
        rc, calls, out = self.session_loop("exit 2", two)
        self.assertEqual((rc, calls), (2, two[:1]))

    def test_it_stops_at_each_hold_file(self):
        two = ["qwen3 conv zx forward", "mistral conv zy forward"]
        for f in ("T292_HOLD", "ARM_ALERT", "GPU_HOLD", "DRIVE_HOLD"):
            rc, calls, out = self.session_loop(f"touch logs/{f}; exit 0", two)
            self.assertEqual(calls, two[:1], f"{f} set during the first session: the second is not started")
            self.assertNotEqual(rc, 0, f)
            rc, calls, out = self.session_loop("exit 0", two, pre=f"touch logs/{f}")
            self.assertEqual(calls, [], f"{f} present: no session is started")

    def test_no_process_literal_that_matches_itself(self):
        self.assertIn("V='vllm '", LAUNCH)
        self.assertIn("launch_mooncake_traces_two_model[s]", LAUNCH)
        self.assertNotIn("launch_mooncake_traces_two_models.sh'", LAUNCH)

    def test_the_watchdog_does_not_know_it(self):
        self.assertNotIn("mooncake_traces_two_models", read("tools", "guards", "launcher_watchdog.sh"))


def arm(mean, n=2000, bad=(), name="lm_zx"):
    """A stand-in arm: TTFT per request, a small deterministic ripple around `mean`."""
    by = {i: mean + ((i * 7) % 11 - 5) * 0.05 for i in range(n)}
    return {"arm": name, "by": by, "whole": sum(by.values()) / n, "bad": list(bad), "window": 32768,
            "cond": {c: (lambda v: sum(v) / len(v) if v else None)([t for i, t in by.items() if M.R.cond_of(i) == c]) for c in "qscb"}}


def busy_shift(a, d):
    """The same arm, d seconds slower where the SSD is busy (alone or with the CPU)."""
    by = {i: t + (d if M.R.cond_of(i) in M.BUSY else 0.0) for i, t in a["by"].items()}
    return {**a, "by": by, "whole": sum(by.values()) / len(by)}


class TheReader(unittest.TestCase):
    def reading(self, *sessions):
        with mock.patch.object(M, "one_session", side_effect=list(sessions)):
            return M.reading("qwen3", "conv", [f"lm_z{chr(120 + i)}" for i in range(len(sessions))])

    def test_t1_against_the_best_baseline(self):
        r = self.reading({"s": arm(10.0), "e": arm(14.0), "a": arm(13.0), "n": arm(11.0)})
        self.assertEqual((r["best"], r["T1"]), ("n", {"s": "LEADS"}))
        self.assertIsNone(r["T2"]); self.assertIsNone(r["T3"])
        r = self.reading({"s": arm(12.0), "e": arm(14.0), "a": arm(13.0), "n": arm(11.0)})
        self.assertEqual(r["T1"], {"s": "BEHIND"})
        r = self.reading({"s": arm(11.0), "a": arm(13.0), "n": arm(11.0)})
        self.assertEqual(r["T1"], {"s": "FOLLOWS"})
        self.assertEqual([M.t1(x) for x in ((-1.0, 0.4), (-0.7, 0.4), (0.8, 0.4), (0.81, 0.4), None)], ["LEADS", "FOLLOWS", "FOLLOWS", "BEHIND", "NOT READ"])

    def test_t2_and_t3_only_with_both_of_ours(self):
        s = arm(11.0)
        r = self.reading({"s": s, "b": busy_shift(s, -2.0), "n": arm(12.0)})
        self.assertEqual((r["T2"], r["T3"]), ("MET", "MET")); self.assertEqual(set(r["T1"]), {"s", "b"})
        r = self.reading({"s": s, "b": busy_shift(s, 0.0), "n": arm(12.0)})
        self.assertEqual((r["T2"], r["T3"]), ("NOT MET", "MET"))
        slow_calm = {**s, "by": {i: t + (1.0 if M.R.cond_of(i) in M.CALM else 0.0) for i, t in s["by"].items()}}
        r = self.reading({"s": s, "b": slow_calm, "n": arm(12.0)})
        self.assertEqual(r["T3"], "NOT MET (worse)")

    def test_running_and_not_read(self):
        r = self.reading({"s": arm(10.0), "n": arm(11.0)}, {"s": arm(10.0)})
        self.assertEqual(r["T1"], {"s": "RUNNING"})
        r = self.reading({"s": arm(10.0, bad=["the no-probe banner is missing on s"]), "n": arm(11.0)})
        self.assertEqual(r["T1"], {"s": "NOT READ"}); self.assertEqual(r["further"][0], "an arm is NOT READ")
        r = self.reading({"a": arm(13.0), "n": arm(11.0)})
        self.assertEqual(r["T1"], {}, "no arm of ours: nothing is read")

    def test_a_further_session_only_on_the_technical_trigger(self):
        r = self.reading({"s": arm(10.0), "n": arm(11.0)}, {"s": arm(10.0), "n": arm(11.0)})
        self.assertEqual((r["T1"], r["further"]), ({"s": "LEADS"}, []))
        r = self.reading({"s": arm(10.0), "n": arm(11.0)}, {"s": arm(13.0), "n": arm(11.0)})
        self.assertEqual(len(r["further"]), 1); self.assertIn("differs between the sessions by more than their noise", r["further"][0])

    def test_the_report_and_the_pilot(self):
        buf = []
        with mock.patch.object(M, "one_session", side_effect=[{"s": arm(10.0), "b": arm(9.9), "n": arm(11.0)}]):
            M.report("mistral", "tool", ["lm_zx"], out=buf.append)
        text = "\n".join(buf)
        for s in ("the Mooncake tool-agent trace on Mistral-7B", "T1 OURS OVER THE WHOLE RUN, arm s: LEADS (the best baseline: never load)", "T1 OURS OVER THE WHOLE RUN, arm b:",
                  "T2 THE TWO FIXES WHERE THE SSD IS BUSY:", "T3 THE TWO FIXES WHERE IT IS CALM:", "s - n: whole", "b - s: whole", "docs/notes/mooncake_traces_two_models_2026-12-27.md"):
            self.assertIn(s, text)
        self.assertNotRegex(text, r"(?i)decision [12]\b")
        buf = []
        with mock.patch.object(M, "one_session", side_effect=[{"s": arm(10.0, n=600), "n": arm(11.0, n=600)}]) as one:
            M.report("qwen3", "conv", ["lm_zx"], out=buf.append, pilot=True)
        self.assertEqual(one.call_args[0][3], ("q", "s", "q"), "the pilot is read against its own schedule")
        text = "\n".join(buf)
        self.assertIn("A PILOT, NOT A RESULT", text); self.assertNotIn("T1 OURS", text); self.assertNotIn("CPU busy", text)

    def test_the_measuring_steps_line(self):
        with mock.patch.object(M.S2, "offc", return_value=(271, 2650)):
            self.assertTrue(M.rate("lm_zxwx_s16b4").startswith("T292_P_US=271 T292_RS=2650 "))
        with mock.patch.object(M.S2, "offc", return_value=None):
            self.assertTrue(M.rate("lm_zxwx_s16b4").startswith("NONE (fewer than 30 decisions or 10 measured reads"))

    def test_its_names_and_its_command_line(self):
        self.assertEqual({k: v[1] for k, v in M.MODELS.items()}, {"llama31": "v", "qwen3": "w", "mistral": "m"})
        self.assertEqual(M.ARMS, ("s", "b", "e", "a", "n"))
        self.assertEqual(M.SESSIONS, {}, "no session is registered while the registration is a DRAFT") if "Status: DRAFT" in NOTE else None
        for argv in (["--session", "gemma", "conv", "lm_zx"], ["--session", "qwen3", "rag", "lm_zx"], ["--session", "qwen3", "conv"],
                     ["--pilot", "qwen3", "conv", "lm_zx", "lm_zy"], ["--rate"]):
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(M.main(argv), 2, argv)

    def test_the_checks_one_session_adds(self):
        import inspect
        src = inspect.getsource(M.one_session)
        for s in ('os.environ["RLKV_COTENANT_SSD_JOB"] = "reads"', "F.FIX_BANNERS", "M.NOPROBE not in serve", "ran at different windows", "R.KINDS = ARMS",
                  "A.LETTER, R.KINDS = keep[0], keep[1]"):
            self.assertIn(s, src)


class TheRegistration(unittest.TestCase):
    def test_it_is_a_draft_that_names_what_is_open(self):
        # 12-28: BINDING on the user's word of 12-27 (the three decisions the draft named are made in the status line)
        self.assertRegex(NOTE, r"(?m)^\*\*Status: BINDING since 2026-12-28, before any session's first arm \(the user, 12-27: arms s b e a n; "
                               r"one session a model and trace; no new Llama-3\.1-8B session\)\.\*\*$")
        # 01-01: lm_ttm1 saved no arm (two arms ended at the 300-request check while nothing was on the SSD yet); the session runs again as lm_ttm2
        self.assertEqual(M.SESSIONS, {("qwen3", "conv"): ["lm_tcq1"], ("qwen3", "tool"): ["lm_ttq1"], ("mistral", "conv"): ["lm_tcm1"], ("mistral", "tool"): ["lm_ttm2"]})
        self.assertIn("## Amendment 2027-01-01", NOTE)
        for s in ("runs once more under the unused name `lm_ttm2`", "at the end the same reading still FAILS", "its two started arms are not results"):
            self.assertIn(s, NOTE)

    def test_the_readings_and_the_sections(self):
        for s in ("## 1. The question", "## 2. The case", "## 3. What changes", "## 4. The measuring step and the pilot", "## 5. Arms and sessions",
                  "## 6. The readings", "## 7. Expected", "## 8. Limits", "**T1, ours over the whole run**", "**T2, the two fixes where the SSD is busy**",
                  "**T3, the two fixes where it is calm**", "T1 fails if BEHIND", "T3 fails if", "**NOT READ**", "**A further session** only on a technical trigger",
                  "not formally read; see the fix-test note", "No number of a pilot is a result", "RLKV_T292_MODE=rate", "RLKV_T292_MODE=pilot",
                  "tools/analysis/analyze_mooncake_traces_two_models.py", "243 us a token, 2,733 MB/s"):
            self.assertIn(s, NOTE)

    def test_the_numbers_it_quotes_from_the_earlier_notes(self):
        t275 = read("docs", "notes", "mooncake_traces_chat_and_agents_2026-11-30.md")
        for row in ("| chat | 41.01 | 53.52 | 52.87 | 41.62 | -0.61 +- 0.34 |", "| tool-agent | 19.29 | 23.04 | 22.95 | 19.83 | -0.54 +- 0.23 |"):
            self.assertIn(row, t275); self.assertIn(row, NOTE)
        self.assertAlmostEqual(2 * (0.43 ** 2 + 0.41 ** 2) ** 0.5, 1.19, places=2); self.assertAlmostEqual(2 * (0.26 ** 2 + 0.35 ** 2) ** 0.5, 0.87, places=2)
        self.assertIn("(1.19 s and 0.87 s)", NOTE)

    def test_its_wording(self):
        self.assertNotRegex(NOTE, r"(?i)falsif|beats PCR|\bPEEK\b|state of the art")
        self.assertNotRegex(NOTE, r"(?i)\b(wear|stall|TBW|fault|throttl|replac)")
        self.assertNotRegex(NOTE, r"(?i)decision [12]\b")
        self.assertNotRegex(HEAD.split("# ---- T275's header:")[0], r"(?i)\b(wear|stall|TBW|fault|throttl|replac)|decision [12]\b")

    def test_the_documents_name_it(self):
        self.assertIn("| `mooncake_traces_chat_and_agents/` (`launch_mooncake_traces_two_models.sh`) | T292 |", read("experiments", "README.md"))
        names = read("docs", "NAMES.md")
        for f in ("experiments/mooncake_traces_chat_and_agents/run_mooncake_traces_two_models.sh", "experiments/mooncake_traces_chat_and_agents/launch_mooncake_traces_two_models.sh",
                  "tools/analysis/analyze_mooncake_traces_two_models.py", "docs/notes/mooncake_traces_two_models_2026-12-27.md", "tests/test_run_mooncake_traces_two_models.py"):
            self.assertIn(f"| `{f}` | T292 |", names); self.assertTrue(os.path.exists(os.path.join(REPO, f)), f)
        self.assertIn("`analyze_mooncake_traces_two_models.py`", read("tools", "README.md"))
        own = read("experiments", "mooncake_traces_chat_and_agents", "README.md")
        for s in ("logs/T292_GO", "RLKV_T292_SESSIONS", "docs/notes/mooncake_traces_two_models_2026-12-27.md", "analyze_mooncake_traces_two_models.py",
                  "launch_mooncake_traces_two_models.sh", "RLKV_T292_MODE=full|pilot|rate"):
            self.assertIn(s, own)


if __name__ == "__main__":
    unittest.main()
