"""T194 (10-25) -- the CPU part counted beyond the GPU prefix, Llama-2 under the Mooncake conversation trace. The runner is T190's
verbatim but the named lines (the one phase, the names, the fix in the rule's env and its preflight, the reading); the reader is
T190's on Llama-2 with the mechanism beside it; the launcher waits for T193 and gates before two sessions; the registration precedes
every arm."""
import difflib
import os
import subprocess
import sys
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
sys.path.insert(0, os.path.join(REPO, "tests"))
import t194_analysis as T  # noqa: E402
import registration_order as RO  # noqa: E402

R, R190, L = "scripts/t194_cpu_beyond_gpu.sh", "scripts/t190_trace_two_models.sh", "scripts/gated_t194_launch.sh"
NOTE = "docs/notes/t194_cpu_beyond_gpu_2026-10-25.md"
ARMS = [f"results/prefetch_ceiling/lm_{s}l{k}_mc.json" for s in ("t3", "u3") for k in "nza"]


def _read(p):
    with open(os.path.join(REPO, p)) as fh:
        return fh.read()


def _body(text, usage):
    lines = text.split("\n")
    return lines[next(i for i, l in enumerate(lines) if l.startswith(usage)) + 1:]


class TheRunner(unittest.TestCase):
    def test_t190s_machinery_but_the_named_lines(self):
        ours = _body(_read(R), "#   usage: scripts/t194_cpu_beyond_gpu.sh")
        theirs = _body(_read(R190), "#   usage: scripts/t190_trace_two_models.sh")
        added = [l[2:] for l in difflib.ndiff(theirs, ours) if l.startswith("+ ")]
        named = ('case "$PHASE" in llama)', "LOG=logs/t194_cpu_beyond_", 'mkdir "$LOCK"', 'RULE_ENV="RLKV_SCHED_RULE=1 RLKV_SCHED_TIE_FRAC=0.10 RLKV_SCHED_STALE_S=60 RLKV_SCHED_CPU_BEYOND_GPU=1"',
                 "BEYOND_ON=$(env $RULE_ENV", "BEYOND_OFF=$(env RLKV_SCHED_RULE=1", 'say "  T194: the fix', '[ "${BEYOND_ON:-0}" -ge 1 ]', 'say "T194 ',
                 "    nohup systemd-run --user --scope --quiet --unit=rlkv-t194-", ".venv/bin/python3 tools/t194_analysis.py", 'echo "=== T194 COMPLETE')
        hit = [next((i for i, n in enumerate(named) if l.startswith(n)), None) for l in added]
        self.assertNotIn(None, hit, [l for l, h in zip(added, hit) if h is None]); self.assertEqual(sorted(set(hit)), list(range(len(named))), added)
        body = "\n".join(ours)
        for keep in ("--arrivals trace --time-scale $TIME_SCALE", 'LIST="${LMP}${P}n_mc|4|trace|N', "RLKV_FUSED_COPY_FIX=1", "LM_REQS=1500", "--max-model-len 8192",
                     "MODEL=$PWD/models/llama-2-7b-hf; TP=2", "mcconv1500l"):
            self.assertIn(keep, body, keep)
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, R)]).returncode, 0)
        self.assertTrue(os.access(os.path.join(REPO, R), os.X_OK))


class TheReader(unittest.TestCase):
    def test_t190s_reading_on_llama2_and_the_registration(self):
        self.assertTrue(T.REGISTRATION.startswith("2026-10-25, before any arm ran"))
        out = []
        d1, d2 = T.report(["lm_zx", "lm_zy"], out=out.append)                                 # prefixes no run banks: the PENDING path
        self.assertEqual((d1, d2), ([None, None], [None, None]))
        self.assertTrue(any("VERDICT (1)" in l and l.endswith("PENDING") for l in out), out[-5:])
        self.assertTrue(any("the mechanism is PENDING" in l for l in out), out)
        self.assertEqual(T.T190.T2.LETTER, "l")

    def test_the_mechanism_reads_the_fixed_decision_lines(self):
        line = ("(EngineCore pid=1) RLKV-DEC req=r1 L=5000 gpu=512 hits=5120 hC=2 hS=18 p_us=391 rC_mbps=0 rS_mbps=900 waitS_ms=0 cut=0 "
                "class=recompute tie=0 t_load_ms=0 t_rec_ms=1800 rtt_us=3000 rule_us=1500 hCb=0 hSb=18 admit_ms=900")
        self.assertEqual(T.DEC_RE.search(line).groups(), ("r1", "512", "2", "18", "0", "recompute", "0", "18"))
        raw = line.replace(" hCb=0 hSb=18", "")
        self.assertEqual(T.DEC_RE.search(raw).groups()[6:], (None, None))                   # T190's lines: no adjusted counts


class TheRegistrationAndTheLauncher(unittest.TestCase):
    def test_after_t193_the_gate_then_two_sessions(self):
        t = _read(L)
        self.assertIn('until grep -qE "=== T193 (FINISHED|NOT RUN)" logs/t193_launch.log', t); self.assertIn("waiting for T193's FINISHED marker", t)
        self.assertLess(t.index("=== T193 (FINISHED|NOT RUN)"), t.index('tools/chain_gate.sh "$RUNNER"'))
        self.assertNotIn("git merge", t)                                                     # the code reaches main in the gap, not by a merge here
        self.assertIn('grep -q "RLKV_SCHED_CPU_BEYOND_GPU" lmcache_hook/rlkv_sched_rule.py', t)
        self.assertIn('for SESSION in "llama t3 forward" "llama u3 reverse"; do', t)
        self.assertIn("for W in mcconv1500l; do", t); self.assertIn("logs/T194_HOLD", t); self.assertIn("logs/T194_RESUME", t)
        self.assertIn("RUNNER=scripts/t194_cpu_beyond_gpu.sh", t)
        for a in ARMS:
            self.assertIn(os.path.basename(a)[:-5], t)
        self.assertIn("tools/t194_analysis.py lm_t3 lm_u3", t); self.assertIn('echo "=== T194 FINISHED', t)
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, L)]).returncode, 0)
        n = _read(NOTE)
        for s in ("(the rule - the better) <= +300 ms in both sessions", "(the rule - the worse) < -300 ms in both sessions", "t3 (cells forward) and u3 (reverse)",
                  "after T193's", "Expectation, stated before the run", "0.55 requests/s", "142 of 144", "132 of 134", "No, wait for a gap"):
            self.assertIn(s, n, s)
        self.assertEqual(RO.banked_before(NOTE, ARMS), []); self.assertEqual(RO.banked_before(L, ARMS), [])


if __name__ == "__main__":
    unittest.main()
