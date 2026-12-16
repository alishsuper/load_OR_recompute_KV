"""T275 (step 23, 2026-11-30): the runner's named changes against T262's runner, the launcher's sessions and hold, the trace
workloads' manifests and the reader. Static: nothing here starts an engine or depends on files a T275 arm writes."""
import json
import os
import re
import subprocess
import sys
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RUNNER = os.path.join(REPO, "experiments", "mooncake_traces_chat_and_agents", "run_mooncake_traces.sh")
BASE = os.path.join(REPO, "experiments", "ttft_under_changing_load", "run_changing_load_three_models.sh")
LAUNCH = os.path.join(REPO, "experiments", "mooncake_traces_chat_and_agents", "launch_mooncake_traces.sh")
WL = os.path.join(REPO, "data", "workload")
WORKLOADS = {"mcconv2000sp32t": ("conversation", 32000), "mctool2000sp32t": ("toolagent", 32000),
             "mcconv2000sp16t": ("conversation", 16000), "mctool2000sp16t": ("toolagent", 16000)}


def text(p):
    with open(p) as fh:
        return fh.read()


class Runner(unittest.TestCase):
    def setUp(self):
        self.t, self.b = text(RUNNER), text(BASE)

    def test_syntax(self):
        self.assertEqual(subprocess.run(["bash", "-n", RUNNER]).returncode, 0)

    def test_window_sets_max_model_len_and_never_load(self):
        self.assertIn('case "$WINDOW" in 32k) MAXLEN=32768;; 16k) MAXLEN=16384;;', self.t)
        self.assertIn("--max-model-len $MAXLEN", self.t)
        self.assertNotIn("--max-model-len 8192", self.t)
        self.assertRegex(self.t, r"\nK_TOKENS=\$MAXLEN ")
        self.assertIn('MINRET_ENV="LMCACHE_MIN_RETRIEVE_TOKENS=$K_TOKENS"', self.t)

    def test_four_cells_s_e_a_n(self):
        line = next(l for l in self.t.splitlines() if l.startswith('LIST="'))
        cells = re.findall(r"\$\{P\}([a-z])_s16b4\|4\|stoch_a_w16\|\$\{WL\}\|\$\{NREQ_T275\}\|([A-Z])", line)
        self.assertEqual(cells, [("s", "S"), ("e", "E"), ("a", "A"), ("n", "N")])
        self.assertIn("NREQ_T275=${PILOT_REQS:-2000}", self.t)

    def test_workload_from_trace_and_window(self):
        self.assertIn('case "$TRACE" in conv) WL_T275=mcconv2000sp${WINDOW%k}t;; tool) WL_T275=mctool2000sp${WINDOW%k}t;; esac', self.t)
        self.assertIn("P=v; WL=$WL_T275", self.t)
        self.assertIn("WL_CHECK=$WL_T275", self.t)

    def test_pilot_needs_a_p_suffix_and_comes_after_the_check(self):
        self.assertIn('case "$SUFFIX" in *p*) ;; *) echo "a pilot needs a session suffix with a p (T275-6)"; exit 2;; esac', self.t)
        self.assertLess(self.t.index('[ "$COTENANT_PH" = 200 ]'), self.t.index('if [ -n "$PILOT_PH" ]; then COTENANT_PH=$PILOT_PH; fi'))

    def test_hold_and_names(self):
        self.assertIn("logs/T275_HOLD", self.t)
        self.assertNotIn("T262_HOLD", self.t)
        self.assertIn("--unit=rlkv-t275-${ARM}", self.t)
        self.assertIn("tools/analysis/analyze_mooncake_traces.py --session", self.t)

    def test_setting_lines_unchanged_from_t262(self):
        for key in ("ENV_Q=", "NP_ENV=", "DEVQ_ENV=", "FAST_ENV=", "OFF_ENV=", "COTENANT_SCHEDULE=", "COTENANT_PH=200;", "CPU_WORKERS=",
                    "F_ENV=", "F2_ENV=", "RR_ENV=", "NOW_ENV=", "LM_CPU_GB=4;", "phase_llama31()"):
            mine = [l for l in self.t.splitlines() if l.startswith(key)]
            theirs = [l for l in self.b.splitlines() if l.startswith(key)]
            self.assertTrue(theirs, key)
            self.assertEqual(mine, theirs, key)

    def test_every_other_line_is_t262s(self):
        body = self.t[self.t.index("TRACE=${1:?"):]
        base = set(self.b.splitlines())
        new = [l for l in body.splitlines() if l not in base]
        unmarked = [l for l in new if "T275" not in l and "T277" not in l and "RLKV_COTENANT_SSD_JOB" not in l and not l.startswith(("case \"$TRACE\"", "PHASE=llama31", "  || {", "python3 -c", "[ -n \"$PILOT_REQS$PILOT_PH\" ]", "LIST=\"", "say \"  disk=1", "    nohup systemd-run --user --scope --quiet --unit=rlkv-t275-", "      .venv_lmcache/bin/vllm $SERVE_CMD \"$MODEL\" --port $LM_PORT --max-model-len $MAXLEN "))]
        self.assertEqual(unmarked, [])
        self.assertLessEqual(len([l for l in new if 'T277' not in l and 'FIX' not in l]), 40)   # T277's lines are marked


def _bash_list(fix, order="forward"):
    """the runner's own LIST lines evaluated in bash: the cells a session runs."""
    t = text(RUNNER).splitlines()
    keep = [l for l in t if l.startswith('LIST="') or l.startswith('[ "$FIX" = 1 ] && LIST=') or l.startswith('[ "$ORDER" = reverse ] && LIST=')]
    src = 'LMP=lm_x; P=v; WL=w; NREQ_T275=2000; FIX=%s; ORDER=%s\n' % (fix, order) + "\n".join(keep) + '\necho $LIST | tr " " "\\n" | cut -d"|" -f1,6'
    return subprocess.run(["bash", "-c", src], capture_output=True, text=True).stdout.split()


class FixTest(unittest.TestCase):
    """T277 (12-04): the fix test -- s, b (s + beyond-GPU counts + kept declines), n on the conversation trace, under RLKV_TRACE_FIX=1."""
    def setUp(self):
        self.t = text(RUNNER)

    def test_without_the_variable_the_cells_are_t275s(self):
        self.assertEqual(_bash_list(0), ["lm_xvs_s16b4|S", "lm_xve_s16b4|E", "lm_xva_s16b4|A", "lm_xvn_s16b4|N"])
        self.assertEqual(_bash_list(0, "reverse"), ["lm_xvn_s16b4|N", "lm_xva_s16b4|A", "lm_xve_s16b4|E", "lm_xvs_s16b4|S"])

    def test_with_it_s_b_n_in_that_order(self):
        self.assertEqual(_bash_list(1), ["lm_xvs_s16b4|S", "lm_xvb_s16b4|B", "lm_xvn_s16b4|N"])

    def test_b_is_s_plus_exactly_the_two_fixes(self):
        line = next(l for l in self.t.splitlines() if l.startswith("ENV_B="))
        self.assertEqual(line.split("#")[0].strip(), 'ENV_B="$ENV_S RLKV_SCHED_CPU_BEYOND_GPU=1 RLKV_SCHED_KEEP_DECLINE=1"')
        self.assertGreater(self.t.index("ENV_B="), self.t.index('NP_ENV="RLKV_SCHED_DEVQ_NOPROBE=1"; ENV_S="$ENV_S $NP_ENV"'),
                           "b must be built from s's FINAL env")
        self.assertIn('B) E="$ENV_B";; esac   # T221; T277: B', self.t)

    def test_its_own_hold_log_reader_and_the_drive_hold(self):
        self.assertIn('HOLDF=logs/T277_HOLD', self.t)
        self.assertIn('LOG=logs/t277_tracefix_${SUFFIX}${TRACE}_chain.log', self.t)
        self.assertIn("tools/analysis/analyze_mooncake_traces_fix.py --session", self.t)
        self.assertIn('[ -f $HOLDF ] && {', self.t)
        self.assertIn("[ -f logs/DRIVE_HOLD ] && {", self.t)
        self.assertIn('the fix test runs the conversation trace only (T277)', self.t)

    def test_the_preflight_checks_the_fix_banners_on_b_only(self):
        self.assertIn('KS="N A H E X Q S"; [ "$FIX" = 1 ] && KS="$KS B"', self.t)
        self.assertIn('SCHED CPU PART COUNTED BEYOND THE GPU PREFIX', self.t)
        self.assertIn('SCHED KEEP DECLINE ACTIVE', self.t)


class FixLauncher(unittest.TestCase):
    """T277: the fix test's launcher -- its own go / hold, the predecessors, the fixes on the tree, one session s b n."""
    F = os.path.join(REPO, "experiments", "mooncake_traces_chat_and_agents", "launch_mooncake_traces_fix.sh")

    def test_syntax_hold_and_names(self):
        t = text(self.F)
        self.assertEqual(subprocess.run(["bash", "-n", self.F]).returncode, 0)
        self.assertIn("[ -f logs/T277_GO ] || touch logs/T277_HOLD", t)
        for old in ("T275_GO", "T275_HOLD", "t275_launch", "T275_RESUME"):
            self.assertNotIn(old, t)
        self.assertIn("LOG=$MAIN/logs/t277_launch.log", t)
        self.assertIn('=== T277 FINISHED', t)

    def test_waits_for_step_21_and_step_28s_pilot(self):
        t = text(self.F)
        self.assertIn("pgrep -f 'launch_cpu_tier_rate_liv[e]'", t)
        self.assertIn("pgrep -f 'step28/pilot\\.p[y]'", t)
        self.assertIn("pilot_heavy.json", t)
        self.assertLess(t.index("waiting() {"), t.index("Q=0; while [ $Q -lt 12 ]; do"))

    def test_the_fixes_must_be_on_the_tree_and_the_runner_runs_in_fix_mode(self):
        t = text(self.F)
        for s in ("SCHED CPU PART COUNTED BEYOND THE GPU PREFIX", "SCHED KEEP DECLINE ACTIVE", "tools/analysis/analyze_mooncake_traces_fix.py",
                  'RLKV_TRACE_FIX=1 bash "$RUNNER" conv "$SFX" "$S_ORDER" "$S_WIN"'):
            self.assertIn(s, t)
        self.assertIn("for K in s b n; do echo lm_${SFX}${P}${K}_s16b4; done", t)

    def test_one_session_tf1(self):
        m = re.search(r"SESSIONS_STR=\$\{RLKV_T277_SESSIONS:-([^}]*)\}", text(self.F))
        self.assertEqual(m.group(1), "tf1 forward 32k")


class Launcher(unittest.TestCase):
    def test_syntax_and_hold(self):
        t = text(LAUNCH)
        self.assertEqual(subprocess.run(["bash", "-n", LAUNCH]).returncode, 0)
        self.assertIn("[ -f logs/T275_GO ] || touch logs/T275_HOLD", t)
        self.assertNotIn("T266", t)
        self.assertIn('RUNNER=experiments/mooncake_traces_chat_and_agents/run_mooncake_traces.sh', t)

    def test_default_sessions(self):
        t = text(LAUNCH)
        m = re.search(r"SESSIONS_STR=\$\{RLKV_T275_SESSIONS:-([^}]*)\}", t)
        sessions = [s.split() for s in m.group(1).split("|")]
        self.assertEqual([(s[0], s[1], s[2]) for s in sessions],
                         [("conv", "tc1", "forward"), ("conv", "tc2", "reverse"), ("tool", "tt1", "forward"), ("tool", "tt2", "reverse")])
        self.assertTrue(all(s[3] in ("32k", "16k") for s in sessions))
        self.assertTrue(all("p" not in s[1] for s in sessions))


@unittest.skipUnless(all(os.path.isfile(os.path.join(WL, w, "manifest.json")) for w in WORKLOADS), "the T275 workloads are not built here")
class Workloads(unittest.TestCase):
    def test_manifests(self):
        for name, (trace, mt) in WORKLOADS.items():
            m = json.load(open(os.path.join(WL, name, "manifest.json")))
            self.assertEqual(m["n_requests"], 2000, name)
            self.assertEqual(m["order"], "spread", name)
            self.assertEqual(m["max_tokens"], mt, name)
            self.assertEqual(m["source_trace"], f"{trace}_trace.jsonl", name)
            self.assertEqual(m["serving_model_tokenizer"], "models/llama-3-8b-hf", name)
            self.assertEqual(m["window_start"], 1000, name)


class Reader(unittest.TestCase):
    def test_reader(self):
        sys.path.insert(0, os.path.join(REPO, "tools"))
        import _paths  # noqa: E402,F401 -- every tools/* subfolder on sys.path (12-04)
        import analyze_mooncake_traces as T
        self.assertEqual(T.KINDS, ("s", "e", "a", "n"))
        self.assertEqual(T.LETTER, "v")
        prefixes = [p for _n, ps in T.TRACES.values() for p in ps]
        self.assertEqual(len(prefixes), len(set(prefixes)))
        self.assertTrue(all(p.startswith(("lm_tc", "lm_tt")) for p in prefixes))
        r = T.trace_reading("conv", root=os.path.join(REPO, "tests", "_no_such_root_t275"))
        self.assertEqual(r["d1"], "RUNNING")


if __name__ == "__main__":
    unittest.main()
