"""T165 (10-15) -- T_SSD seen, measured. The runner is T150's verbatim but the named lines (two arm kinds that load every hit at
admission, the fix, the cells, the checks, the reading); the reader joins the two arms per request and reads the registered
verdicts on synthetic logs whose answer is known; the registration precedes every arm; the launcher waits for T164."""
import difflib
import os
import subprocess
import sys
import tempfile
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
sys.path.insert(0, os.path.join(REPO, "tests"))
import t165_analysis as T  # noqa: E402
import registration_order as RO  # noqa: E402

R, R150, L = "scripts/t165_ssd_seen.sh", "scripts/t150_prefetch_pilot.sh", "scripts/gated_t165_launch.sh"
NOTE = "docs/notes/t165_ssd_seen_2026-10-15.md"
ARMS = [f"results/prefetch_ceiling/lm_{s}{a}_s8b4.json" for s in ("a5", "b5") for a in ("la", "lf")]


def _read(p):
    with open(os.path.join(REPO, p)) as fh:
        return fh.read()


def _body(text, usage):
    lines = text.split("\n")
    return lines[next(i for i, l in enumerate(lines) if l.startswith(usage)) + 1:]


def _arm(root, arm, reqs):
    """reqs: [(index, hC, hS, wait_ms, cost_ms, tokens)] -> a serve log with one decision line and one Retrieved line each."""
    os.makedirs(os.path.join(root, "logs"), exist_ok=True)
    with open(os.path.join(root, "logs", f"serve_lmcache_{arm}.log"), "w") as fh:
        for i, hc, hs, w, cost, tok in reqs:
            fh.write(f"RLKV-DEC req=cmpl-rlkv{i:06d}-0-x L=6800 gpu=0 hits={tok} hC={hc} hS={hs} p_us=300 cut={tok} class=all "
                     f"tie=0 rtt_us=1 rule_us=1 admit_ms={w}\n")
            fh.write(f"[req_id=cmpl-rlkv{i:06d}-0-x] Retrieved {tok} out of {tok} required tokens (from {tok} total tokens). "
                     f"size: 1.0 gb, cost {cost} ms, throughput: 1.0 GB/s;\n")


class TheReader(unittest.TestCase):
    def _two_arms(self, root, prefix, seen_of, n=40):
        # la: the whole SSD load, 2,000 ms for 3,328 tokens (601 us per token); lf: what is left at admission, with a 5 s wait
        _arm(root, f"{prefix}la_s8b4", [(i, 0, 13, 5000, 2000.0, 3328) for i in range(n)])
        _arm(root, f"{prefix}lf_s8b4", [(i, 13, 0, 5000, seen_of(i), 3328) for i in range(n)])

    def test_a_hidden_load_confirms_both_verdicts(self):
        with tempfile.TemporaryDirectory() as root:
            for p in ("lm_x1", "lm_x2"):
                self._two_arms(root, p, lambda i: 20.0 + (i % 3))       # only the CPU hop is left: about 6 us per token
            lines = []
            v1, v2 = T.report(["lm_x1", "lm_x2"], root, out=lines.append)
            self.assertEqual(v1, ["hides", "hides"]); self.assertEqual(v2, ["holds", "holds"])
            self.assertTrue(any("VERDICT (1) the wait hides the SSD load: CONFIRMS" in l for l in lines), lines)

    def test_a_load_that_still_shows_refutes_both(self):
        with tempfile.TemporaryDirectory() as root:
            for p in ("lm_x1", "lm_x2"):
                self._two_arms(root, p, lambda i: 1800.0 + 10 * (i % 5))  # the prefetch did not land: most of the load is left
            lines = []
            v1, v2 = T.report(["lm_x1", "lm_x2"], root, out=lines.append)
            self.assertEqual(v1, ["shows", "shows"]); self.assertEqual(v2, ["optimistic", "optimistic"])
            self.assertTrue(any("VERDICT (2) the model predicts the seen time: REFUTES" in l for l in lines), lines)

    def test_requests_need_an_ssd_part_and_a_known_wait(self):
        with tempfile.TemporaryDirectory() as root:
            _arm(root, "lm_x1la_s8b4", [(0, 13, 0, 5000, 10.0, 3328), (1, 0, 13, 5000, 2000.0, 3328)])
            _arm(root, "lm_x1lf_s8b4", [(0, 13, 0, 5000, 10.0, 3328), (1, 13, 0, -1, 20.0, 3328)])
            self.assertEqual(T.rows("lm_x1", root), [])                 # 0: no SSD part in la; 1: no known wait in lf


class TheRunnerAndTheLauncher(unittest.TestCase):
    def test_t150s_machinery_but_the_named_lines(self):
        ours = _body(_read(R), "#   usage: scripts/t165_ssd_seen.sh")
        theirs = _body(_read(R150), "#   usage: scripts/t150_prefetch_pilot.sh")
        d = list(difflib.ndiff(theirs, ours))
        added = [l[2:] for l in d if l.startswith("+ ")]
        self.assertIn('LIST="${LMP}la_s8b4|4|stoch_a|hiloc4800L|1000|A ${LMP}lf_s8b4|4|stoch_a|hiloc4800L|1000|F"', added)
        self.assertIn('LOAD_ALL_ENV="RLKV_SCHED_COIN=1.0 RLKV_SCHED_COIN_SEED=165 RLKV_FUSED_COPY_FIX=1"   # T165: every hit loaded at admission, on the fixed copy', added)
        self.assertEqual(sum("RLKV FUSED COPY FIX ACTIVE" in l for l in added), 4)   # milestone, finished arm, two per-arm reports
        body = "\n".join(ours)
        for keep in ("pagecache_evictor.py", "EVICTOR NOT EVICTING", 'PREFETCH_ENV="RLKV_PREFETCH_AT_ARRIVAL=1 RLKV_PREFETCH_PIN_FRAC=0.5'):
            self.assertIn(keep, body, keep)
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, R)]).returncode, 0)

    def test_the_launcher_waits_for_t164_and_runs_two_sessions(self):
        t = _read(L)
        self.assertIn('until grep -qE "=== T164 (FINISHED|NOT RUN)" logs/t164_launch.log', t)
        self.assertLess(t.index("=== T164 (FINISHED|NOT RUN)"), t.index("chain_gate.sh"))
        self.assertIn('"a5 forward" "b5 reverse"', t); self.assertIn("tools/t165_analysis.py lm_a5 lm_b5", t)
        for a in ARMS:
            self.assertIn(os.path.basename(a)[:-5], t)
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, L)]).returncode, 0)

    def test_the_note_fixes_the_verdicts_before_any_arm(self):
        n = _read(NOTE)
        for s in ("0.25 x", "0.75 x", "+/- 0.10 x", "max(0, T_SSD - W_q)", "P(load) = 1", "a5", "b5"):
            self.assertIn(s, n, s)
        self.assertEqual(RO.banked_before(NOTE, ARMS), [])
        self.assertEqual(RO.banked_before(L, ARMS), [])


if __name__ == "__main__":
    unittest.main()
