"""T190 (10-21) -- the rule under the Mooncake conversation trace on Llama-3 and Llama-2. The two workloads (T97's tool, each serving
model's tokenizer, the replay block); the runner is T182's verbatim but the named lines (the phases, their workloads, the time scale
from each manifest, the names, the reading); the reader is T182's per phase; the launcher waits for T188 and gates before four
sessions; the registration precedes every arm."""
import difflib
import json
import os
import subprocess
import sys
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
sys.path.insert(0, os.path.join(REPO, "tests"))
import t190_analysis as T  # noqa: E402
import registration_order as RO  # noqa: E402

R, R182, L = "scripts/t190_trace_two_models.sh", "scripts/t182_trace_replay.sh", "scripts/gated_t190_launch.sh"
NOTE = "docs/notes/t190_trace_two_models_2026-10-21.md"
MANS = {"llama3": ("data/workload/mcconv1500t/manifest.json", "llama-3-8b-hf", 0.9), "llama": ("data/workload/mcconv1500l/manifest.json", "llama-2-7b-hf", 0.55)}
ARMS = [f"results/prefetch_ceiling/lm_{s}{p}{k}_mc.json" for s, p in (("r0", "t"), ("v0", "t"), ("t0", "l"), ("u0", "l")) for k in "nza"]


def _read(p):
    with open(os.path.join(REPO, p)) as fh:
        return fh.read()


def _body(text, usage):
    lines = text.split("\n")
    return lines[next(i for i, l in enumerate(lines) if l.startswith(usage)) + 1:]


class TheWorkloads(unittest.TestCase):
    def test_each_manifest_is_the_trace_in_the_serving_models_tokens_with_its_replay_scale(self):
        for phase, (man, tok, rate) in MANS.items():
            m = json.load(open(os.path.join(REPO, man)))
            self.assertEqual((m["n_requests"], m["source_trace"], m["window_start"], m["max_tokens"], m["order"], m["over_window"]),
                             (1500, "conversation_trace.jsonl", 1000, 8000, "trace", "drop"), phase)
            self.assertIn(tok, m["serving_model_tokenizer"], phase)
            self.assertAlmostEqual(m["replay"]["target_rate_per_s"], rate, places=3); self.assertGreater(m["replay"]["time_scale"], 0.0)


class TheRunner(unittest.TestCase):
    def test_t182s_machinery_but_the_named_lines(self):
        ours = _body(_read(R), "#   usage: scripts/t190_trace_two_models.sh")
        theirs = _body(_read(R182), "#   usage: scripts/t182_trace_replay.sh")
        added = [l[2:] for l in difflib.ndiff(theirs, ours) if l.startswith("+ ")]
        named = ("PHASE=${1:?llama3|llama}", 'case "$PHASE" in llama3|llama)', "LOG=logs/t190_trace_", 'mkdir "$LOCK"', 'WL_NAME=$( [ "$PHASE" = llama3 ]',
                 "TIME_SCALE=$(.venv/bin/python3 -c", '[ -n "$TIME_SCALE" ] ||', "phase_llama3()", "phase_llama()", 'say "T190 ', 'say "  disk=1 (LM_DISK_GB=200 per rank, two ranks)',
                 "    nohup systemd-run --user --scope --quiet --unit=rlkv-t190-", ".venv/bin/python3 tools/t190_analysis.py", 'echo "=== T190 COMPLETE')
        hit = [next((i for i, n in enumerate(named) if l.startswith(n)), None) for l in added]
        self.assertNotIn(None, hit, [l for l, h in zip(added, hit) if h is None]); self.assertEqual(sorted(set(hit)), list(range(len(named))), added)
        body = "\n".join(ours)
        self.assertNotIn("mcconv1500q", body); self.assertNotIn("Qwen", body.split("phase_llama()")[1][:200])
        for keep in ("--arrivals trace --time-scale $TIME_SCALE", 'LIST="${LMP}${P}n_mc|4|trace|N', "RLKV_FUSED_COPY_FIX=1", "LM_REQS=1500", "--max-model-len 8192",
                     "MODEL=$PWD/models/llama-3-8b-hf; TP=2", "MODEL=$PWD/models/llama-2-7b-hf; TP=2", "mcconv1500t", "mcconv1500l"):
            self.assertIn(keep, body, keep)
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, R)]).returncode, 0)


class TheReader(unittest.TestCase):
    def test_t182s_reading_per_phase_and_the_registration(self):
        self.assertEqual((T.LETTER, T.BUSY_BETTER), ({"llama3": "t", "llama": "l"}, {"llama3": "as shipped", "llama": "never-load"}))
        self.assertTrue(T.REGISTRATION.startswith("2026-10-21, before any arm ran"))
        for phase in ("llama3", "llama"):
            out = []
            d1, d2 = T.report(["lm_zx", "lm_zy"], phase, out=out.append)                      # prefixes no run banks: the PENDING path
            self.assertEqual((d1, d2), ([None, None], [None, None])); self.assertTrue(any("not banked" in l for l in out))
            self.assertTrue(any("VERDICT (1)" in l and l.endswith("PENDING") for l in out), out[-3:])
            self.assertEqual(T.T2.LETTER, T.LETTER[phase])


class TheRegistrationAndTheLauncher(unittest.TestCase):
    def test_after_t188_the_gate_then_four_sessions(self):
        t = _read(L)
        self.assertIn('until grep -qE "=== T187 (FINISHED|NOT RUN)" logs/t187_launch.log', t); self.assertIn("waiting for T187's FINISHED marker", t)   # 10-24 (the user): after T191 and T187
        self.assertLess(t.index("=== T187 (FINISHED|NOT RUN)"), t.index('tools/chain_gate.sh "$RUNNER"'))
        self.assertIn('for SESSION in "llama3 r0 forward" "llama3 v0 reverse" "llama t0 forward" "llama u0 reverse"; do', t)
        self.assertIn("for W in mcconv1500t mcconv1500l; do", t); self.assertIn("logs/T190_HOLD", t); self.assertIn("logs/T190_RESUME", t)
        self.assertIn("RUNNER=scripts/t190_trace_two_models.sh", t)
        for a in ARMS:
            self.assertIn(os.path.basename(a)[:-5], t)
        self.assertIn("tools/t190_analysis.py --phase llama3 lm_r0 lm_v0", t); self.assertIn("tools/t190_analysis.py --phase llama lm_t0 lm_u0", t)
        self.assertIn('echo "=== T190 FINISHED', t)
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, L)]).returncode, 0)
        n = _read(NOTE)
        for s in ("(the rule - the better) <= +300 ms in both sessions", "(the rule - the worse) < -300 ms in both sessions", "r0 (cells forward) and v0 (reverse)",
                  "t0 (forward) and u0 (reverse)", "after T188's FINISHED marker", "Expectation, stated before the run", "0.9 requests/s", "0.55 requests/s"):
            self.assertIn(s, n, s)
        self.assertEqual(RO.banked_before(NOTE, ARMS), []); self.assertEqual(RO.banked_before(L, ARMS), [])


if __name__ == "__main__":
    unittest.main()
