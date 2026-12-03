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
        self.assertIn("tools/analyze_mooncake_traces.py --session", self.t)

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
        unmarked = [l for l in new if "T275" not in l and not l.startswith(("case \"$TRACE\"", "PHASE=llama31", "  || {", "python3 -c", "[ -n \"$PILOT_REQS$PILOT_PH\" ]", "LIST=\"", "say \"  disk=1", "    nohup systemd-run --user --scope --quiet --unit=rlkv-t275-", "      .venv_lmcache/bin/vllm $SERVE_CMD \"$MODEL\" --port $LM_PORT --max-model-len $MAXLEN "))]
        self.assertEqual(unmarked, [])
        self.assertLessEqual(len(new), 40)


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
