"""T137 (2026-10-01): the coin sweep on Qwen2.5 -- its runner and its launcher.

Pinned, and why:
  * the runner's machinery is T118's VERBATIM except the unit name (the same pin as T136's runner);
  * everything else is T136's runner with the phase fixed to qwen and the Qwen grid as the cell list -- sixteen cells, four
    lengths cut in QWEN tokens x two loads x B 4/8, session 2 the exact reverse;
  * every arm runs the rule (it prices), the workers' measure mode with Qwen's constant, the timers and the coin with this
    session's seed; the preflight asks for the coin banner WITH that seed;
  * the launcher waits on T136's FINISHED marker, has no merge, and from the hold on is T136's launcher minus its
    commit-and-merge block: one chain gate with the one-time responder, then d1 (seed 136) and d2 (seed 137, reversed);
  * the reader knows the grid's arm names.
"""
import os
import re
import subprocess
import sys
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
R, L, R118, R136, L136 = ("scripts/t137_qwen_coin_sweep.sh", "scripts/gated_t137_launch.sh", "scripts/t118_sched_rule.sh",
                          "scripts/t136_coin_sweep.sh", "scripts/gated_t136_launch.sh")
QWEN_WL = (("xs", "hiloc4800QXS"), ("s", "hiloc4800QS"), ("l", "hiloc4800"), ("l8", "hiloc4800Q8"))


def read(rel):
    with open(os.path.join(REPO, rel)) as fh:
        return fh.read()


def cell_order(order):
    t = read(R)
    block = t[t.index('LIST=""\nfor LEN in'):t.index('ARMS=""\nfor C in $LIST')]
    script = f"LMP=lm_d1; ORDER={order}; TIMERS_ENV=; MEASURE_ENV_Q=; RULE_ENV=; COIN_ENV=\nsay() {{ :; }}\n" \
             + block + '\nfor C in $LIST; do echo "$C"; done\n'
    r = subprocess.run(["bash", "-c", script], capture_output=True, text=True, timeout=30)
    return [l.split("|") for l in r.stdout.split()]


class TheRunner(unittest.TestCase):
    def test_the_machinery_is_t118s_verbatim_except_the_unit_name(self):
        def mach(text):
            a = text.index('Q=0\nsay "waiting for 5 quiet minutes (no engine)"\n'); return text[a:text.index("\nphase_$PHASE\n", a)]
        self.assertEqual(mach(read(R)).replace("rlkv-t137-", "rlkv-t118-"), mach(read(R118)))

    def test_the_sixteen_cells_are_the_grid_in_qwen_tokens(self):
        cells = cell_order("forward")
        want = {(f"lm_d1q{lab}_s{ld}b{b}", str(b), sched, wl) for lab, wl in QWEN_WL
                for ld, sched in (("8", "stoch_a"), ("32", "stoch_a_w32")) for b in (4, 8)}
        self.assertEqual(len(cells), 16); self.assertEqual({tuple(c) for c in cells}, want)

    def test_session_two_is_the_exact_reverse(self):
        self.assertEqual(cell_order("reverse"), list(reversed(cell_order("forward"))))

    def test_the_reader_knows_these_arms(self):
        import t136_analysis as A
        self.assertEqual({c[0] for c in A.cells("lm_d1", "qwengrid")}, {c[0] for c in cell_order("forward")})
        self.assertEqual({(c[1], c[2]) for c in A.cells("lm_d1", "qwengrid")}, set(QWEN_WL))
        self.assertIn('tools/t136_analysis.py "$LMP" --phase qwengrid', read(R))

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
        self.assertIn("for W in hiloc4800QXS hiloc4800QS hiloc4800 hiloc4800Q8; do", t)
        self.assertLess(t.index("for W in hiloc4800QXS"), t.index('say "waiting for 5 quiet minutes'))

    def test_outside_the_named_changes_it_is_t136s_runner(self):
        """From the config block to the cell list, and from the order line to the end: T136's text with the names swapped."""
        def mid(x): return x[x.index("PORT=8070\n"):x.index("# TREATMENT PREFLIGHT")]
        ours = mid(read(R)).replace("hiloc4800QXS hiloc4800QS hiloc4800 hiloc4800Q8", "W").replace("--tokenizer derives QXS / QS / Q8", "D")
        theirs = mid(read(R136)).replace("hiloc4800XS hiloc4800S hiloc4800L hiloc4800L8 hiloc4800", "W").replace("derives XS / L8", "D")
        self.assertEqual(ours, theirs)
        def end(x): return x[x.index('[ "$ORDER" = reverse ] && LIST='):x.index('say "analysis (the registration')]
        self.assertEqual(end(read(R)), end(read(R136)))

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
        for w in ("pre-registered", "predictions", "confirms / refutes / inconclusive", "100-700", "qwen tokens"):
            self.assertIn(w, h, w)

    def test_it_parses_and_names_no_engine_or_client_in_full(self):
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, R)]).returncode, 0)
        for word in ("vllm" + " serve", "bench_" + "client"):
            self.assertNotIn(word, read(R))


class TheLauncher(unittest.TestCase):
    def test_it_waits_on_t136s_finished_marker(self):
        t = read(L)
        self.assertIn('until grep -q "=== T136 FINISHED" logs/t136_launch.log', t)
        self.assertIn('grep -qE "=== T136 NOT RUN" logs/t136_launch.log', t)
        self.assertLess(t.index("=== T136 FINISHED"), t.index("Q=0; while [ $Q -lt 12 ]; do"))
        self.assertIn("RUNNER=scripts/t137_qwen_coin_sweep.sh", t)

    def test_no_merge_and_no_reset(self):
        t = read(L)
        for word in ("git merge", "git reset", "BRANCH=", "commit -q -F"):
            self.assertNotIn(word, t, word)

    def test_the_hold_waits_before_the_quiet_wait_and_the_tree_must_be_clean(self):
        t = read(L)
        self.assertIn("while [ -f logs/T137_HOLD ]; do", t)
        self.assertLess(t.index("while [ -f logs/T137_HOLD ]"), t.index("Q=0; while [ $Q -lt 12 ]; do"))
        self.assertLess(t.index('[ "$DIRT" = "0" ] || stop'), t.index('tools/chain_gate.sh "$RUNNER"'))

    def test_the_gate_and_its_responder_are_t136s(self):
        cut = lambda x: x[x.index("refused() {"):x.index('say "gate passed')]
        ours = cut(read(L))
        for a, b in (("T137 is NOT started", "T136 is NOT started"), ("t137 qwen coin sweep (d1 seed 136, d2 seed 137)", "t136 coin sweep (c1 seed 136, c2 seed 137)"),
                     ("=== T137 NOT RUN", "=== T136 NOT RUN"), ("ARM_ALERT.handled_t137_", "ARM_ALERT.handled_t136_")):
            ours = ours.replace(a, b)
        self.assertEqual(ours, cut(read(L136)))
        self.assertEqual(cut(read(L)).count('tools/chain_gate.sh "$RUNNER"'), 2)

    def test_two_sessions_new_seed_reversed_then_the_two_session_reader(self):
        t = read(L)
        self.assertIn('for SESSION in "d1 136 forward" "d2 137 reverse"; do', t)
        self.assertIn('bash "$RUNNER" "$SFX" "$SEED" "$ORDER"', t)
        self.assertIn("tools/t136_analysis.py lm_d1 lm_d2 --phase qwengrid", t)
        self.assertLess(t.index('bash "$RUNNER"'), t.index("=== T137 FINISHED"))

    def test_it_parses_is_not_named_like_a_runner_and_names_no_engine(self):
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, L)]).returncode, 0)
        self.assertIsNone(re.match(r"t[0-9]", os.path.basename(L)))
        for word in ("vllm" + " serve", "bench_" + "client"):
            self.assertNotIn(word, read(L))


if __name__ == "__main__":
    unittest.main()
