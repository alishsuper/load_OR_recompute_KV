"""T193 (10-24) -- the outcome gate on the timing choice, Llama-2. The runner is T187's verbatim but the named lines (Llama-2 only, the
outcome env and its preflight, the cells, the names); the reader judges by two bars stated before the run, bar 2 on the worker's own
record of started preloads; the launcher waits for T188, merges the branch in that gap with T193's tests on the merged tree, refuses
without the gate on the tree, and gates before two sessions; the registration precedes every arm."""
import difflib
import os
import subprocess
import sys
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
sys.path.insert(0, os.path.join(REPO, "tests"))
import analyze_outcome_gate as T  # noqa: E402
import registration_order as RO  # noqa: E402

R, R187, L = "scripts/t193_outcome_gate.sh", "scripts/t187_fit_full.sh", "scripts/gated_t193_launch.sh"
NOTE = "docs/notes/t193_outcome_gate_2026-10-24.md"
ARMS = [f"results/prefetch_ceiling/lm_{s}l{k}_s8b4.json" for s in ("d2", "e2") for k in "zo"]


def _read(p):
    with open(os.path.join(REPO, p)) as fh:
        return fh.read()


def _body(text, usage):
    lines = text.split("\n")
    return lines[next(i for i, l in enumerate(lines) if l.startswith(usage)) + 1:]


class TheRunner(unittest.TestCase):
    def test_t187s_machinery_but_the_named_lines(self):
        ours = _body(_read(R), "#   usage: scripts/t193_outcome_gate.sh")
        theirs = _body(_read(R187), "#   usage: scripts/t187_fit_full.sh")
        added = [l[2:] for l in difflib.ndiff(theirs, ours) if l.startswith("+ ")]
        named = ("PHASE=${1:?llama}; SUFFIX=${2:?suffix, e.g. d2}", 'case "$PHASE" in llama) ;; *) echo "phase must be llama (T193',
                 "LOG=logs/t193_outcome_", 'mkdir "$LOCK" 2>/dev/null || { echo "another t193 chain', 'O_ENV="$F_ENV RLKV_PREFETCH_OUTCOME=0.8',
                 "OUT_BANNER=$(env $RULE_ENV $O_ENV", 'NOOUT=$(echo "$FB" | grep -c "OUTCOME GATE")', 'say "  T193: outcome-gate banner',
                 '[ "${OUT_BANNER:-0}" -ge 1 ] && [ "${NOOUT:-0}" = 0 ] || PRE_OK=0', 'say "T193 the outcome gate',
                 "    nohup systemd-run --user --scope --quiet --unit=rlkv-t193-", 'LIST="${LMP}${P}z_s8b4|4|stoch_a|Z ${LMP}${P}o_s8b4|4|stoch_a|O"',
                 '    O) run_cell "$ARM" "$MB" "$LD" "$RULE_ENV_P $O_ENV"', '    *o_*) say "    RULE + THE GATED TIMING CHOICE (T193)',
                 ".venv/bin/python3 tools/analyze_outcome_gate.py", 'echo "=== T193 COMPLETE')
        hit = [next((i for i, n in enumerate(named) if l.startswith(n)), None) for l in added]
        self.assertNotIn(None, hit, [l for l, h in zip(added, hit) if h is None]); self.assertEqual(sorted(set(hit)), list(range(len(named))), added)
        body = "\n".join(ours)
        for keep in ("MODEL=$PWD/models/llama-2-7b-hf; TP=2; KV_BYTES=17179869184", "RLKV_FUSED_COPY_FIX=1", "RLKV_PREFETCH_RATE=full",
                     "RLKV_PREFETCH_WHOLE=1", "RLKV_PREFETCH_OUTCOME_N=20", "RLKV_PREFETCH_OUTCOME_EXPLORE=8", "hiloc4800L/requests.jsonl",
                     "if [ \"$PHASE\" = llama3 ]; then P=t; else P=l; fi"):
            self.assertIn(keep, body, keep)
        self.assertNotIn("${LMP}${P}f_s8b4", body.split("LIST=", 1)[1].split("\n", 1)[0])    # T187's ungated arm is not re-run
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, R)]).returncode, 0)


class TheReader(unittest.TestCase):
    def test_the_state_the_letter_the_bars_and_the_registration(self):
        self.assertEqual((T.STATE, T.LETTER, tuple(k for k, _ in T.KINDS), T.BAND, T.DONE_OK, T.DONE_NO), ("s8b4", "l", ("z", "o"), 300.0, 0.80, 0.60))
        self.assertEqual(T.T187, {"y0": 1377, "z0": 1402})
        self.assertTrue(T.REGISTRATION.startswith("2026-10-24, before any arm ran"))
        self.assertIn("PREFETCH OUTCOME GATE ACTIVE", T.BANNERS["o"])
        out = []
        d1, dn = T.report(["lm_zx", "lm_zy"], out=out.append)                           # prefixes no run banks: the PENDING path
        self.assertEqual((d1, dn), ([None, None], [None, None]))
        self.assertTrue(any("VERDICT (1, Llama-2)" in l and l.endswith("PENDING") for l in out), out[-4:])
        self.assertTrue(any("VERDICT (2, Llama-2)" in l and l.endswith("PENDING") for l in out), out[-4:])

    def test_bar_2_reads_the_workers_record_of_started_preloads(self):
        text = "RLKV-PF-STATS pf_outcome_done=17 pf_outcome_late=3 pf_skip_outcome=120 pf_outcome_explore=14\n"
        g = T.gate_counters(text)
        self.assertEqual((g["pf_outcome_done"], g["pf_outcome_late"]), (17, 3)); self.assertAlmostEqual(g["done_share"], 0.85)
        self.assertIsNone(T.gate_counters("nothing here\n")["done_share"])
        self.assertEqual((T.done_verdict([0.85, 0.81]), T.done_verdict([0.5, 0.55]), T.done_verdict([0.85, 0.7]), T.done_verdict([0.9, None])),
                         ("CONFIRMS", "REFUTES", "INCONCLUSIVE", "PENDING"))


class TheRegistrationAndTheLauncher(unittest.TestCase):
    def test_after_t188_the_merge_the_code_check_the_gate_then_two_sessions(self):
        t = _read(L)
        self.assertIn('until grep -qE "=== T188 (FINISHED|NOT RUN)" logs/t188_launch.log', t); self.assertIn("waiting for T188's FINISHED marker", t)
        self.assertLess(t.index("=== T188 (FINISHED|NOT RUN)"), t.index("git merge --no-ff"))
        self.assertLess(t.index("git merge --no-ff"), t.index('tools/chain_gate.sh "$RUNNER"'))
        self.assertIn("BRANCH=t193-outcome", t); self.assertIn('git reset --hard "$BEFORE"', t)
        self.assertIn("tests.test_t193_outcome_gate tests.test_prefetch_outcome_gate", t)
        self.assertIn('grep -q "RLKV_PREFETCH_OUTCOME" lmcache_hook/rlkv_prefetch.py', t)
        self.assertIn('for SESSION in "llama d2 forward" "llama e2 reverse"; do', t); self.assertIn('bash "$RUNNER" "$PHASE" "$SFX" "$ORDER"', t)
        self.assertIn("for W in hiloc4800L; do", t); self.assertIn("logs/T193_HOLD", t); self.assertIn("logs/T193_RESUME", t)
        for a in ARMS:
            self.assertIn(os.path.basename(a)[:-5], t)
        self.assertIn("tools/analyze_outcome_gate.py lm_d2 lm_e2", t); self.assertIn('echo "=== T193 FINISHED', t)
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, L)]).returncode, 0)

    def test_the_registration_precedes_every_arm(self):
        n = _read(NOTE)
        for s in ("CONFIRMS if d <= +300 ms in both sessions", "CONFIRMS if the done share >= 0.80 in both sessions",
                  "Sessions d2 (cells forward) and e2 (cells reverse)", "after T188's FINISHED marker", "RLKV_PREFETCH_OUTCOME=0.8",
                  "Gate on measured outcome", "Expectation, stated before the run", "1,552 MB/s", "264 MB/s"):
            self.assertIn(s, n, s)
        self.assertEqual(RO.banked_before(NOTE, ARMS), []); self.assertEqual(RO.banked_before(L, ARMS), [])


if __name__ == "__main__":
    unittest.main()
