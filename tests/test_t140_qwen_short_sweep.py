"""T140 (2026-10-03): the SHORT-HIT coin sweep on Qwen2.5 -- its runner and its launcher.

Pinned, and why:
  * the runner's machinery is T118's VERBATIM except the unit name (the same pin as T136's runner);
  * everything else is T137's runner with the cell list changed -- twelve cells, two short lengths cut in QWEN tokens x THREE
    loads (the middle one added) x B 4/8, session 2 the exact reverse;
  * every arm runs the rule (it prices), the workers' measure mode with Qwen's constant, the timers and the coin with this
    session's seed; the preflight asks for the coin banner WITH that seed;
  * the launcher waits on T139 session 3's marker, has no merge, and from the hold on is T137's launcher: one chain gate with
    the one-time responder, then e1 (seed 136) and e2 (seed 137, reversed);
  * the reader knows the grid's arm names.
"""
import os
import re
import subprocess
import sys
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
R, L, R118, R137, L137 = ("scripts/t140_qwen_short_sweep.sh", "scripts/gated_t140_launch.sh", "scripts/t118_sched_rule.sh",
                          "scripts/t137_qwen_coin_sweep.sh", "scripts/gated_t137_launch.sh")
QWEN_WL = (("q6", "hiloc4800Q600"), ("q11", "hiloc4800Q1100"))


def read(rel):
    with open(os.path.join(REPO, rel)) as fh:
        return fh.read()


def cell_order(order):
    t = read(R)
    block = t[t.index('LIST=""\nfor LEN in'):t.index('ARMS=""\nfor C in $LIST')]
    script = f"LMP=lm_e1; ORDER={order}; TIMERS_ENV=; MEASURE_ENV_Q=; RULE_ENV=; COIN_ENV=\nsay() {{ :; }}\n" \
             + block + '\nfor C in $LIST; do echo "$C"; done\n'
    r = subprocess.run(["bash", "-c", script], capture_output=True, text=True, timeout=30)
    return [l.split("|") for l in r.stdout.split()]


class TheRunner(unittest.TestCase):
    def test_the_machinery_is_t118s_verbatim_except_the_unit_name(self):
        def mach(text):
            a = text.index('Q=0\nsay "waiting for 5 quiet minutes (no engine)"\n'); return text[a:text.index("\nphase_$PHASE\n", a)]
        self.assertEqual(mach(read(R)).replace("rlkv-t140-", "rlkv-t118-"), mach(read(R118)))

    def test_the_twelve_cells_are_the_short_grid_at_three_loads(self):
        cells = cell_order("forward")
        want = {(f"lm_e1{lab}_s{ld}b{b}", str(b), sched, wl) for lab, wl in QWEN_WL
                for ld, sched in (("8", "stoch_a"), ("16", "stoch_a_w16"), ("32", "stoch_a_w32")) for b in (4, 8)}
        self.assertEqual(len(cells), 12); self.assertEqual({tuple(c) for c in cells}, want)

    def test_session_two_is_the_exact_reverse(self):
        self.assertEqual(cell_order("reverse"), list(reversed(cell_order("forward"))))

    def test_the_reader_knows_these_arms(self):
        import t136_analysis as A
        self.assertEqual({c[0] for c in A.cells("lm_e1", "qwenshort")}, {c[0] for c in cell_order("forward")})
        self.assertEqual({(c[1], c[2]) for c in A.cells("lm_e1", "qwenshort")}, set(QWEN_WL))
        self.assertIn('tools/t136_analysis.py "$LMP" --phase qwenshort', read(R))

    def test_the_phase_is_qwen_and_every_arm_prices_measures_and_flips(self):
        t = read(R)
        self.assertIn("PHASE=qwen; SUFFIX=${1:?", t)
        self.assertIn('ENV_ARMS="$TIMERS_ENV $MEASURE_ENV_Q $RULE_ENV $COIN_ENV"', t)
        self.assertNotIn('ENV_ARMS="$TIMERS_ENV $MEASURE_ENV_L', t)
        self.assertIn('COIN_ENV="RLKV_SCHED_COIN=0.5 RLKV_SCHED_COIN_SEED=$SEED"', t)
        self.assertIn("LM_REQS=1000", t)
        self.assertIn("phase_qwen()  { MODEL=Qwen/Qwen2.5-7B-Instruct;  TP=1;", t)
        self.assertNotIn("MIN_RETRIEVE", t)

    def test_the_preflight_asks_qwens_worker_env_and_the_coin_with_this_seed(self):
        t = read(R)
        pre = t[t.index("# TREATMENT PREFLIGHT"):t.index('say "treatment preflight PASSED"')]
        self.assertEqual(pre.count('--env "$MEASURE_ENV_Q $TIMERS_ENV"'), 2)
        self.assertIn('grep -c "SCHED COIN MODE ACTIVE p_load=0.50 seed=$SEED "', pre)
        self.assertIn('[ "${COIN_BANNER:-0}" -ge 1 ] || PRE_OK=0', pre)

    def test_every_workload_is_checked_before_any_engine(self):
        t = read(R)
        self.assertIn("for W in hiloc4800Q600 hiloc4800Q1100; do", t)
        self.assertIn("for S in stoch_a stoch_a_w16 stoch_a_w32; do", t)
        self.assertLess(t.index("for W in hiloc4800Q600"), t.index('say "waiting for 5 quiet minutes'))

    def test_outside_the_named_changes_it_is_t137s_runner(self):
        """From the config block to the cell list, and from the order line to the end: T137's text with the names swapped."""
        def mid(x): return x[x.index("PORT=8070\n"):x.index("# TREATMENT PREFLIGHT")]
        ours = mid(read(R)).replace("hiloc4800Q600 hiloc4800Q1100", "W").replace("--tokenizer derives Q600 / Q1100", "D").replace("stoch_a stoch_a_w16 stoch_a_w32", "S")
        theirs = mid(read(R137)).replace("hiloc4800QXS hiloc4800QS hiloc4800 hiloc4800Q8", "W").replace("--tokenizer derives QXS / QS / Q8", "D").replace("stoch_a stoch_a_w32", "S")
        self.assertEqual(ours, theirs)
        def end(x): return x[x.index('[ "$ORDER" = reverse ] && LIST='):x.index('say "analysis (the registration')]
        self.assertEqual(end(read(R)).replace("RLKV_T140_CELLS", "RLKV_T137_CELLS"), end(read(R137)))

    def test_the_client_line_actually_runs(self):
        t = read(R)
        start = t.rindex("\n", 0, t.index("RLKV_SSD_DIR=$LM_DISK_DIR RLKV_SCHED_FILE")) + 1
        end = t.index("\n", t.index('--out "$PWD/results', start))
        block = t[start:end].replace('.venv/bin/python3 "${B}ient.py"', "true")
        script = ("set -u\nLM_DISK_DIR=/tmp; PWD=/tmp; SCHED=x; ARM=a; MNS=4; TP=1; CONC_CAP=64; B=x; WORKLOAD=w; LM_PORT=1; MODEL=m; LM_REQS=1\n"
                  "EXTRA='RLKV_SCHED_RULE=1 RLKV_SCHED_COIN=0.5 RLKV_SCHED_COIN_SEED=136'\n" + block + "\n")
        r = subprocess.run(["bash", "-c", script], capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr[-400:])

    def test_the_registration_is_in_the_header(self):
        h = read(R)[:4000].lower()
        for w in ("pre-registered", "predictions", "rises with", "three loads", "qwen tokens"):
            self.assertIn(w, h, w)

    def test_it_parses_and_names_no_engine_or_client_in_full(self):
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, R)]).returncode, 0)
        for word in ("vllm" + " serve", "bench_" + "client"):
            self.assertNotIn(word, read(R))


class TheLauncher(unittest.TestCase):
    def test_it_waits_on_t139_session_threes_marker(self):
        t = read(L)
        self.assertIn('until grep -q "=== T139 SESSION 3 FINISHED" logs/t139c_launch.log', t)
        self.assertIn('grep -qE "=== T139 SESSION 3 NOT RUN" logs/t139c_launch.log', t)
        self.assertLess(t.index("=== T139 SESSION 3 FINISHED"), t.index("Q=0; while [ $Q -lt 12 ]; do"))
        self.assertIn("RUNNER=scripts/t140_qwen_short_sweep.sh", t)

    def test_no_merge_and_no_reset(self):
        t = read(L)
        for word in ("git merge", "git reset", "BRANCH=", "commit -q -F"):
            self.assertNotIn(word, t, word)

    def test_the_hold_waits_before_the_quiet_wait_and_the_tree_must_be_clean(self):
        t = read(L)
        self.assertIn("while [ -f logs/T140_HOLD ]; do", t)
        self.assertLess(t.index("while [ -f logs/T140_HOLD ]"), t.index("Q=0; while [ $Q -lt 12 ]; do"))
        self.assertLess(t.index('[ "$DIRT" = "0" ] || stop'), t.index('tools/chain_gate.sh "$RUNNER"'))

    def test_the_gate_and_its_responder_are_t137s(self):
        cut = lambda x: x[x.index("refused() {"):x.index('say "gate passed')]
        ours = cut(read(L))
        for a, b in (("T140 is NOT started", "T137 is NOT started"), ("t140 qwen short-hit coin sweep (e1 seed 136, e2 seed 137)", "t137 qwen coin sweep (d1 seed 136, d2 seed 137)"),
                     ("=== T140 NOT RUN", "=== T137 NOT RUN"), ("ARM_ALERT.handled_t140_", "ARM_ALERT.handled_t137_")):
            ours = ours.replace(a, b)
        self.assertEqual(ours, cut(read(L137)))
        self.assertEqual(cut(read(L)).count('tools/chain_gate.sh "$RUNNER"'), 2)

    def test_two_sessions_new_seed_reversed_then_the_two_session_reader(self):
        t = read(L)
        self.assertIn('for SESSION in "e1 136 forward" "e2 137 reverse"; do', t)
        self.assertIn('bash "$RUNNER" "$SFX" "$SEED" "$ORDER"', t)
        self.assertIn("tools/t136_analysis.py lm_e1 lm_e2 --phase qwenshort", t)
        self.assertLess(t.index('bash "$RUNNER"'), t.index("=== T140 FINISHED"))

    def test_it_parses_is_not_named_like_a_runner_and_names_no_engine(self):
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, L)]).returncode, 0)
        self.assertIsNone(re.match(r"t[0-9]", os.path.basename(L)))
        for word in ("vllm" + " serve", "bench_" + "client"):
            self.assertNotIn(word, read(L))


class TheSecondSessionsLauncher(unittest.TestCase):
    """10-04 03:30: e1 showed the six q6 cells can never be valid on this stack (every load CPU-only, the SSD term never
    engages, each refused by the end gate), and a keeper alert on a q11 cell (a 300-request timing artefact; the arm banked)
    stopped e2 before it began. T140B runs e2 on the six q11 cells only, behind T140's marker; T97 waits on T140B's marker."""
    LB = "scripts/gated_t140b_launch.sh"

    def test_it_waits_on_t140s_marker_and_runs_e2_on_the_q11_cells_only(self):
        t = read(self.LB)
        self.assertIn('until grep -q "=== T140 FINISHED" logs/t140_launch.log', t)
        self.assertIn('grep -qE "=== T140 NOT RUN" logs/t140_launch.log', t)
        self.assertIn('export RLKV_T140_CELLS="q11_s8b4 q11_s8b8 q11_s16b4 q11_s16b8 q11_s32b4 q11_s32b8"', t)
        self.assertLess(t.index("export RLKV_T140_CELLS"), t.index('for SESSION in "e2 137 reverse"; do'))
        self.assertNotIn('"e1 136 forward"', t)
        self.assertIn("RUNNER=scripts/t140_qwen_short_sweep.sh", t)
        self.assertLess(t.index('bash "$RUNNER"'), t.index("=== T140B FINISHED"))
        self.assertIn("tools/t136_analysis.py lm_e1 lm_e2 --phase qwenshort", t)

    def test_the_runner_reads_the_cell_filter(self):
        t = read(R)
        self.assertIn('if [ -n "${RLKV_T140_CELLS:-}" ]; then case " $RLKV_T140_CELLS " in *" ${1#$LMP} "*) ;;', t)

    def test_from_the_hold_to_the_gate_it_is_t140s_launcher(self):
        cut = lambda x: x[x.index("HELD=0"):x.index('say "gate passed')]
        ours = cut(read(self.LB))
        for a, b in (("T140B_HOLD", "T140_HOLD"), ("before T140B starts", "before T140 starts"), ("T140B is NOT started", "T140 is NOT started"),
                     ("t140b qwen short-hit coin sweep (e2 seed 137, q11 cells only)", "t140 qwen short-hit coin sweep (e1 seed 136, e2 seed 137)"),
                     ("=== T140B NOT RUN", "=== T140 NOT RUN"), ("ARM_ALERT.handled_t140b_", "ARM_ALERT.handled_t140_"), ("[t140b]", "[t140]")):
            ours = ours.replace(a, b)
        self.assertEqual(ours.replace('export RLKV_T140_CELLS="q11_s8b4 q11_s8b8 q11_s16b4 q11_s16b8 q11_s32b4 q11_s32b8"\n', ""), cut(read(L)))

    def test_no_merge_parses_not_named_like_a_runner_and_names_no_engine(self):
        t = read(self.LB)
        for word in ("git merge", "git reset", "BRANCH=", "commit -q -F", "vllm" + " serve", "bench_" + "client"):
            self.assertNotIn(word, t, word)
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, self.LB)]).returncode, 0)
        self.assertIsNone(re.match(r"t[0-9]", os.path.basename(self.LB)))


if __name__ == "__main__":
    unittest.main()
