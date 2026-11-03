"""T217 (11-03, A) -- mixed hit lengths in one run, Llama-3 at up to 8: never-load, the rule alone, LMCache as shipped on hiloc4800T3M.
The generator's --mixed option cuts each document to its own seeded budget; the runner is T215's verbatim but the named lines; the reader
judges the rule against both fixed policies and reports the decisions by hit-length bin; the launcher waits for T216; the registration
precedes every arm."""
import difflib
import json
import os
import subprocess
import sys
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
sys.path.insert(0, os.path.join(REPO, "tests"))
import ctx_workloads as CW  # noqa: E402
import t217_analysis as T  # noqa: E402
import registration_order as RO  # noqa: E402

R, L, NOTE = "scripts/t217_mixed_hits.sh", "scripts/gated_t217_launch.sh", "docs/notes/t217_mixed_hits_2026-11-03.md"
ARMS = [f"results/prefetch_ceiling/lm_{s}t{k}_s8b4.json" for s in ("k8", "m8") for k in "nza"]
NAMED = ("PHASE=${1:?llama3m}", 'case "$PHASE" in llama3m)', 'case "$LOAD" in 8)', "LOG=logs/t217_", 'mkdir "$LOCK"', "phase_llama3m() {", "  llama3m-8)",
         'say "T217 mixed hit lengths', "    nohup systemd-run --user --scope --quiet --unit=rlkv-t217-", "P=t   # T217", 'RULE_ENV_P="$TIMERS_ENV $MEASURE_ENV_L $RULE_ENV $FIX_ENV"   # T217',
         'LIST="${LMP}${P}n_s${LOAD}b4|4|${SCHED}|N ${LMP}${P}z_s${LOAD}b4|4|${SCHED}|Z ${LMP}${P}a_s${LOAD}b4|4|${SCHED}|A ${LMP}${P}e_s${LOAD}b4|4|${SCHED}|E"', ".venv/bin/python3 tools/t217_analysis.py", 'echo "=== T217 COMPLETE')
MANIFEST = os.path.join(REPO, "data", "workload", "hiloc4800T3M", "manifest.json")


def _read(p):
    with open(os.path.join(REPO, p)) as fh:
        return fh.read()


def _body(text):
    lines = text.split("\n")
    return lines[next(i for i, l in enumerate(lines) if l.startswith("#   usage: scripts/")) + 1:]


class TheMixedCut(unittest.TestCase):
    def test_the_generator_has_the_option(self):
        import inspect
        self.assertIn("mixed", inspect.signature(CW.derive).parameters); self.assertIn("--mixed", _read("tools/ctx_workloads.py"))

    @unittest.skipUnless(os.path.exists(MANIFEST), "hiloc4800T3M is not on this tree (an ignored input)")
    def test_the_workload_spans_the_break_even(self):
        m = json.load(open(MANIFEST))
        self.assertEqual(m["mixed_doc_budget"], [128, 3328]); self.assertEqual(m["n_requests"], 4800); self.assertEqual(m["derived_from"], "hiloc4800L")
        self.assertLess(m["doc_budget_min"], 300); self.assertGreater(m["doc_budget_max"], 3000)
        self.assertLess(m["measured_min_input_tokens"], 1024); self.assertGreater(m["measured_max_input_tokens"], 5000); self.assertLess(m["measured_max_input_tokens"], 8192)


class T217(unittest.TestCase):
    def test_the_runner_is_t215s_but_the_named_lines(self):
        added = [l[2:] for l in difflib.ndiff(_body(_read("scripts/t215_offline_estimate.sh")), _body(_read(R))) if l.startswith("+ ")]
        hit = [next((i for i, n in enumerate(NAMED) if l.startswith(n)), None) for l in added]
        self.assertNotIn(None, hit, [l for l, h in zip(added, hit) if h is None])
        self.assertEqual(sorted(set(hit)), list(range(len(NAMED))))
        t = _read(R)
        self.assertIn("WORKLOAD=$PWD/data/workload/hiloc4800T3M/requests.jsonl", t)
        self.assertIn('  llama3m-8) OFF_C="RLKV_SCHED_OFFLINE_P_US=251 RLKV_SCHED_OFFLINE_RS_MBPS=3503";;', t); self.assertIn('    E) run_cell "$ARM" "$MB" "$LD" "$RULE_ENV_P $OFF_ENV"', t)
        self.assertIn('    N) run_cell "$ARM" "$MB" "$LD" "$TIMERS_ENV $MINRET_ENV $FIX_ENV";;', t); self.assertIn('    A) run_cell "$ARM" "$MB" "$LD" "$CTRL_ENV $TIMERS_ENV $FIX_ENV";;', t)
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, R)]).returncode, 0)
        self.assertTrue(os.access(os.path.join(REPO, R), os.X_OK))

    def test_the_reading(self):
        self.assertTrue(T.REGISTRATION.startswith("2026-11-03, before any arm ran"))
        self.assertEqual((T.LETTER, T.STATE, T.PREFIXES, T.KINDS), ("t", "s8b4", ("lm_k8", "lm_m8"), ("n", "z", "a", "e"))); self.assertEqual(T.BAND, 300)
        self.assertEqual([b[2] for b in T.BINS], ["under 1,024", "1,024-2,560", "2,560-4,096", "over 4,096"]); self.assertEqual(T.rid_index("rlkv000042"), 42)
        out = []
        self.assertEqual(T.report(("lm_zq", "lm_zr"), out=out.append), {"beats_both": "PENDING", "beats_estimate": "PENDING"})
        self.assertEqual(sum("PENDING --" in l for l in out), 2)

    def test_the_launcher_and_the_registration(self):
        t = _read(L)
        self.assertIn('until grep -qE "=== T216 (FINISHED|NOT RUN)" logs/t216_launch.log', t); self.assertIn("RUNNER=scripts/t217_mixed_hits.sh", t)
        self.assertIn("RLKV_T217_SESSIONS:-llama3m k8 forward 8|llama3m m8 reverse 8", t); self.assertIn("logs/T217_HOLD", t); self.assertNotIn("git merge", t)
        self.assertIn('bash "$RUNNER" "$PHASE" "$SFX" "$ORDER" "$LOAD"; RC=$?', t); self.assertIn("hiloc4800T3M", t)
        for a in ARMS:
            self.assertIn(os.path.basename(a)[:-5], t)
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, L)]).returncode, 0)
        n = _read(NOTE)
        for s in ("k8 (forward)", "m8 (reverse)", "--mixed 128:3328", "264-6,464", "-300", "never-load", "as shipped", "offline-estimate rule"):
            self.assertIn(s, n, s)
        self.assertEqual(RO.banked_before(NOTE, ARMS), []); self.assertEqual(RO.banked_before(L, ARMS), [])


if __name__ == "__main__":
    unittest.main()
