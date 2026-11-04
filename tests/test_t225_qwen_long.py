"""T225 (11-04) -- Q: H on Qwen2.5 with long hits. The runner is H's verbatim but the named lines; the workload; the pilot gate, the fitted
constants, the futility rule and the bars; the launcher waits for H, runs the Qwen pilot, fits the estimate, then the full run; the
registration precedes every arm."""
import difflib
import json
import os
import subprocess
import sys
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
sys.path.insert(0, os.path.join(REPO, "tests"))
import t225_analysis as T  # noqa: E402
import registration_order as RO  # noqa: E402

R, L, NOTE = "scripts/t225_qwen_long.sh", "scripts/gated_t225_launch.sh", "docs/notes/t225_qwen_long_2026-11-04.md"
ARMS = [f"results/prefetch_ceiling/lm_{s}q{k}_s16b4.json" for s in ("k5", "m5") for k in "zp"] + \
       [f"results/prefetch_ceiling/lm_{s}q{k}_s16b4.json" for s in ("x4", "y4") for k in "naezpgcd"]
NAMED = ('case "$PHASE" in llama|qwen|llama3) ;; *) echo "phase must be llama, qwen or llama3 (T225', "LOG=logs/t225_qwen_long_", 'mkdir "$LOCK"',
         "LM_CPU_GB=${RLKV_T225_CPU_GB:-4}; LM_REQS=1000;", 'case "$LM_CPU_GB" in 4|8) ;;', "K_TOKENS=16384 ", '[ -n "${RLKV_T225_OFF_C:-}" ] && OFF_C="$RLKV_T225_OFF_C"',
         'say "T225 ', "    nohup systemd-run --user --scope --quiet --unit=rlkv-t225-", '      .venv_lmcache/bin/vllm $SERVE_CMD "$MODEL" --port $LM_PORT --max-model-len 16384',
         'case "$PHASE" in llama) P=l; WL=hiloc4800L;; qwen) P=q; WL=hiloc4800Q16;;', 'LIST="', "    *e_s16b4) say", "    *p_s16b4) say", "    *g_s16b4) say",
         "    *c_s16b4) say", "    *d_s16b4) say", ".venv/bin/python3 tools/t225_analysis.py", 'echo "=== T225 COMPLETE')


def _read(p):
    with open(os.path.join(REPO, p)) as fh:
        return fh.read()


def _body(text):
    lines = text.split("\n")
    return lines[next(i for i, l in enumerate(lines) if l.startswith("#   usage: ")) + 1:]


class T225(unittest.TestCase):
    def test_the_runner_is_hs_but_the_named_lines(self):
        diff = list(difflib.ndiff(_body(_read("scripts/t222_shared_up32.sh")), _body(_read(R))))
        added = [l[2:] for l in diff if l.startswith("+ ")]
        hit = [next((i for i, n in enumerate(NAMED) if l.startswith(n)), None) for l in added]
        self.assertNotIn(None, hit, [l for l, h in zip(added, hit) if h is None])
        self.assertEqual(sorted(set(hit)), list(range(len(NAMED))))
        self.assertEqual(len([l for l in diff if l.startswith("- ")]), len(added) - 1, "one line is new (the fitted constants); the rest replace one each")
        t = _read(R)
        self.assertEqual(t.count("_s16b4|4|stoch_a_w16|"), 8); self.assertNotIn("s32b4", t); self.assertIn('D) E="$ENV_D";;', t)
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, R)]).returncode, 0)
        self.assertTrue(os.access(os.path.join(REPO, R), os.X_OK))

    def test_the_workload(self):
        m = json.load(open(os.path.join(REPO, "data", "workload", "hiloc4800Q16", "manifest.json")))
        self.assertEqual((m["n_requests"], m["target_input_tokens"], m["serving_model_tokenizer"]), (4800, 16064, "Qwen/Qwen2.5-7B-Instruct"))
        self.assertLessEqual(m["measured_max_input_tokens"] + 16, 16384)                      # every prompt and its 16 output tokens fit the context
        self.assertGreater(m["measured_mean_input_tokens"], 14000)

    def test_the_reading(self):
        self.assertTrue(T.REGISTRATION.startswith("2026-11-04, before any arm ran"))
        self.assertEqual((T.LETTER, T.STATE, T.PILOT, T.PREFIXES, T.KINDS, T.QUIET_GAIN, T.BAND),
                         ("q", "s16b4", (("lm_k5", 4), ("lm_m5", 8)), ("lm_x4", "lm_y4"), ("n", "a", "e", "z", "p", "g", "c", "d"), 600, 300))
        out = []
        v = T.report(("lm_zq", "lm_zr"), out=out.append)
        self.assertEqual(set(v.values()), {"PENDING"})
        self.assertEqual(T.futility("lm_zq"), "PENDING"); self.assertEqual(T.offc(16), "NONE")
        if not os.path.exists(os.path.join(REPO, "results", "prefetch_ceiling", "lm_k5qz_s16b4.json")):
            self.assertEqual(T.offc(4), "NONE")

    def test_the_launcher_and_the_registration(self):
        t = _read(L)
        self.assertIn("PRED=T222; PREDLOG=logs/t222_launch.log", t); self.assertIn("RUNNER=scripts/t225_qwen_long.sh", t)
        self.assertIn('PILOT_CELLS="qz_s16b4 qp_s16b4"', t); self.assertIn('run_session k5 forward 4 "$PILOT_CELLS" && run_session m5 reverse 8 "$PILOT_CELLS"', t)
        self.assertIn('RLKV_T225_CPU_GB=$GB RLKV_T155_CELLS=$CELLS bash "$RUNNER" qwen "$SFX" "$ORDER"', t)
        self.assertIn('OFFC=$(.venv/bin/python3 tools/t225_analysis.py --offc "$TIER"', t); self.assertIn('export RLKV_T225_OFF_C="$OFFC"', t)
        self.assertIn('if run_session x4 forward "$TIER"; then', t); self.assertIn('*) run_session y4 reverse "$TIER";;', t)
        self.assertIn("logs/T225_HOLD", t); self.assertIn("=== T225 FINISHED", t); self.assertNotIn("git merge", t)
        for a in ARMS:
            self.assertIn(os.path.basename(a)[:-5], t)
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, L)]).returncode, 0)
        self.assertIn('"scripts/gated_t225_launch.sh|logs/t225_launch.log|=== T225 FINISHED"', _read("tools/launcher_watchdog.sh"))
        n = _read(NOTE)
        for s in ("k5", "m5", "x4 (forward)", "y4 (reverse)", "+300", "-600", "16,384", "hiloc4800Q16", "Fails if", "Llama-3-8B's window"):
            self.assertIn(s, n, s)
        self.assertEqual(RO.banked_before(NOTE, ARMS), []); self.assertEqual(RO.banked_before(L, ARMS), [])


if __name__ == "__main__":
    unittest.main()
