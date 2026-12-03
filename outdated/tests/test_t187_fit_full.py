"""T187 (10-23) -- the timing choice at the full promotion rate, whole hits only, on Llama-2 and Llama-3. The runner is T186's verbatim
but the named lines (the full-rate env and its preflight, two cells per model beside T186's better arm there); the reader judges by
two bars stated before the run (never hurts; a started preload finishes); the launcher waits for T191, refuses without the full-rate
fit on the tree, and gates before four sessions; the registration precedes every arm."""
import difflib
import os
import subprocess
import sys
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
sys.path.insert(0, os.path.join(REPO, "tests"))
import analyze_timing_choice_full_rate as T  # noqa: E402
import analyze_rule_llama3_busy_overloaded as T7  # noqa: E402
import registration_order as RO  # noqa: E402

R, R186, L = "scripts/t187_fit_full.sh", "scripts/t186_timing_rule.sh", "scripts/gated_t187_launch.sh"
NOTE = "docs/notes/t187_fit_full_2026-10-23.md"
ARMS = [f"results/prefetch_ceiling/lm_{s}{p}{k}_s8b4.json" for s, p, ks in (("y0", "l", "zf"), ("z0", "l", "zf"), ("p0", "t", "pf"), ("q0", "t", "pf")) for k in ks]


def _read(p):
    with open(os.path.join(REPO, p)) as fh:
        return fh.read()


def _body(text, usage):
    lines = text.split("\n")
    return lines[next(i for i, l in enumerate(lines) if l.startswith(usage)) + 1:]


class TheRunner(unittest.TestCase):
    def test_t186s_machinery_but_the_named_lines(self):
        ours = _body(_read(R), "#   usage: scripts/t187_fit_full.sh")
        theirs = _body(_read(R186), "#   usage: scripts/t186_timing_rule.sh")
        added = [l[2:] for l in difflib.ndiff(theirs, ours) if l.startswith("+ ")]
        named = ("PHASE=${1:?llama|llama3}; SUFFIX=${2:?suffix, e.g. y0}", 'case "$PHASE" in llama|llama3) ;; *) echo "phase must be llama or llama3 (T187)"',
                 "LOG=logs/t187_fit_full_", 'mkdir "$LOCK" 2>/dev/null || { echo "another t187 chain holds $LOCK"', 'F_ENV="RLKV_PREFETCH_AT_ARRIVAL=1',
                 "FB=$(env $RULE_ENV $F_ENV", 'LEV_BANNER=$(echo "$FB"', "NOFULL=$(env $RULE_ENV $PREFETCH_ENV", 'say "  T187: levers banner under the full-rate env',
                 '[ "${LEV_BANNER:-0}" -ge 1 ] && [ "${FULL_BANNER:-0}" -ge 1 ]', 'say "T187 the timing choice at the full promotion rate',
                 "    nohup systemd-run --user --scope --quiet --unit=rlkv-t187-", 'if [ "$PHASE" = llama3 ]; then P=t; else P=l; fi',
                 'if [ "$PHASE" = llama3 ]; then LIST="${LMP}${P}p_s8b4|4|stoch_a|P', '    F) run_cell "$ARM" "$MB" "$LD" "$RULE_ENV_P $F_ENV"',
                 '    *f_*) say "    RULE + THE TIMING CHOICE AT THE FULL RATE (T187)', ".venv/bin/python3 tools/analyze_timing_choice_full_rate.py", 'echo "=== T187 COMPLETE')
        hit = [next((i for i, n in enumerate(named) if l.startswith(n)), None) for l in added]
        self.assertNotIn(None, hit, [l for l, h in zip(added, hit) if h is None]); self.assertEqual(sorted(set(hit)), list(range(len(named))), added)
        removed = [l[2:] for l in difflib.ndiff(theirs, ours) if l.startswith("- ")]
        self.assertTrue(any(l.startswith("    *v_*) say ") for l in removed), "T186's timed arm's check goes with the arm")
        body = "\n".join(ours)
        self.assertNotIn("V3_ENV", body); self.assertNotIn("v_s8b4|", body); self.assertNotIn("V) run_cell", body); self.assertNotIn("PHASE\" = qwen ]; then P=q", body)
        self.assertIn("RLKV_PREFETCH_RATE=full RLKV_PREFETCH_REAL_MIN=4 RLKV_PREFETCH_REAL_BOOT=0.5 RLKV_PREFETCH_WHOLE=1", body)
        self.assertIn('grep -c "PREFETCH FULL RATE ACTIVE\\|PREFETCH WHOLE HIT ACTIVE"', body)
        for keep in ("FUSED COPY FIX NOT ACTIVE", "RLKV_FUSED_COPY_FIX=1", "tools/arm_banked.sh", "--max-model-len 8192", "phase_llama()", "phase_llama3()",
                     '"$RULE_ENV_P $PREFETCH_ENV"', '"$RULE_ENV_P $F_ENV"', "RLKV_PREFETCH_FIT_FRAC=0.8 RLKV_PREFETCH_PARALLEL=2", "RLKV_PREFETCH_PIN_FRAC=0.25",
                     '${LMP}${P}z_s8b4|4|stoch_a|Z ${LMP}${P}f_s8b4|4|stoch_a|F', "stoch_a|P ${LMP}${P}f_s8b4|4|stoch_a|F"):
            self.assertIn(keep, body, keep)
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, R)]).returncode, 0)


class TheLauncher(unittest.TestCase):
    def test_after_t191_four_sessions_on_unused_names_refusing_without_the_fit_on_the_tree(self):
        t = _read(L)
        for sv in ('until grep -qE "=== T191 (FINISHED|NOT RUN)" logs/t191_launch.log', "RUNNER=scripts/t187_fit_full.sh", "LOG=$MAIN/logs/t187_launch.log",
                   'for SESSION in "llama y0 forward" "llama z0 reverse" "llama3 p0 forward" "llama3 q0 reverse"; do',
                   "for A in lm_y0lz_s8b4 lm_y0lf_s8b4 lm_z0lz_s8b4 lm_z0lf_s8b4 lm_p0tp_s8b4 lm_p0tf_s8b4 lm_q0tp_s8b4 lm_q0tf_s8b4; do",
                   'grep -q "RLKV_PREFETCH_WHOLE" lmcache_hook/rlkv_prefetch.py 2>/dev/null || stop', "logs/T187_HOLD", "logs/T187_RESUME",
                   "for W in hiloc4800L hiloc4800T3L; do", "tools/chain_gate.sh", "re-running each alone",
                   "tools/analyze_timing_choice_full_rate.py --phase llama lm_y0 lm_z0", "tools/analyze_timing_choice_full_rate.py --phase llama3 lm_p0 lm_q0",
                   "tools/analyze_timing_choice_full_rate.py --two-models lm_y0 lm_z0 lm_p0 lm_q0", 'echo "=== T187 FINISHED'):
            self.assertIn(sv, t, sv)
        self.assertNotIn("T190", t); self.assertNotIn("probe priced", t); self.assertNotIn("RLKV_SCHED_PROBE_DUTY", t)
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, L)]).returncode, 0)

    def test_t191s_sessions_moved_off_the_names_t186_took(self):
        """10-23: T186's Llama-2 half banked lm_g0lz / lm_h0lz; T191 (registered with g0 / h0 the day before) would have been refused."""
        t = _read("scripts/gated_t191_launch.sh")
        self.assertIn('for SESSION in "llama w0 forward" "llama x0 reverse"; do', t)
        self.assertIn("for A in lm_w0ln_s8b4 lm_w0lz_s8b4 lm_x0ln_s8b4 lm_x0lz_s8b4; do", t)
        self.assertNotIn('"llama g0', t); self.assertNotIn('"llama h0', t); self.assertNotIn("lm_g0ln_s8b4", t); self.assertNotIn("lm_h0ln_s8b4", t)   # T186's names, not run
        # 10-24 06:13: the former "no such arm file yet" check refused T187's gate once T191 had banked lm_w0*/lm_x0* itself; a task's
        # test must survive the runs around it, so the check is on the launcher's text alone.


class TheReader(unittest.TestCase):
    def test_the_state_the_letters_the_bases_the_bars_and_the_registration(self):
        self.assertEqual((T.STATE, T.LETTER, T.BASE, T.BAND, T.RES_OK, T.RES_NO), ("s8b4", {"llama": "l", "llama3": "t"}, {"llama": "z", "llama3": "p"}, T7.BAND, 0.80, 0.60))
        self.assertEqual([k for k, _ in T.KINDS["llama"]], ["z", "f"]); self.assertEqual([k for k, _ in T.KINDS["llama3"]], ["p", "f"])
        self.assertEqual(T.BANNERS["f"], ("SCHED RULE ACTIVE", "PREFETCH AT ARRIVAL ACTIVE", "PREFETCH LEVERS ACTIVE", "PREFETCH FULL RATE ACTIVE", "PREFETCH WHOLE HIT ACTIVE"))
        self.assertTrue(T.REGISTRATION.startswith("2026-10-23, before any arm ran"))
        for s in ("(1) \"The timing choice never hurts\"", "(2) \"A preload the choice starts is a preload that finishes\"", "Reported, not judged: the preload share",
                  "Expectation, stated before the run", "Fails if"):
            self.assertIn(s, T.REGISTRATION, s)
        self.assertEqual(T.resident_verdict([0.85, 0.9]), "CONFIRMS"); self.assertEqual(T.resident_verdict([0.3, 0.5]), "REFUTES")
        self.assertEqual(T.resident_verdict([0.85, 0.5]), "INCONCLUSIVE"); self.assertEqual(T.resident_verdict([None, 0.9]), "PENDING")
        ok, no = (lambda d: d <= T.BAND), (lambda d: d > T.BAND)
        self.assertEqual(T7.verdict([19.0, -9.0], ok, no), "CONFIRMS"); self.assertEqual(T7.verdict([317.0, 818.0], ok, no), "REFUTES")
        self.assertEqual(T7.verdict([100.0, 400.0], ok, no), "INCONCLUSIVE")

    def test_the_share_counts_the_partial_refusals(self):
        text = "RLKV-PF-STATS pf_fit_checked=400 pf_skip_no_fit=100 pf_skip_partial=150 pf_skip_late=10 pf_skip_no_rate=0 pf_trimmed=0 pf_promoted_keys=9 pf_full_mbps=180 pf_full_samples=50 pf_backlog_max_bytes=0 pf_pred_n=0 pf_pred_ms_sum=0 pf_actual_ms_sum=0 pf_stale=3"
        c = T.counters(text)
        self.assertAlmostEqual(c["share"], 1 - 260 / 400); self.assertEqual(c["pf_full_mbps"], 180)


class TheRegistration(unittest.TestCase):
    def test_the_note_precedes_every_arm_and_names_the_bars(self):
        note = _read(NOTE)
        self.assertTrue(note.startswith("# T187: the timing choice at the full promotion rate, whole hits only (registered 2026-10-23, before any arm ran)"))
        for s in ("## What T186's counters say", "## The change", "## The design", "## The bars, set before the run", "**Expectation, stated before the run.**", "**Fails if**",
                  "RLKV_PREFETCH_RATE=full", "RLKV_PREFETCH_WHOLE=1", "y0 (cells forward) and z0 (reverse); Llama-3 p0 and q0", "after T191's FINISHED marker",
                  "<= +300 ms in both sessions", ">= 0.80 in", "< 0.60 in"):
            self.assertIn(s, note, s)
        self.assertEqual(RO.banked_before(NOTE, ARMS), []); self.assertEqual(RO.banked_before(L, ARMS), [])


if __name__ == "__main__":
    unittest.main()
