"""T136 (2026-09-30): the coin sweep -- its runner and its merge-then-launch launcher.

Pinned, and why:
  * the runner's machinery is T118's VERBATIM except the unit name: T118's machinery is T115's, which is T114's, which produced an
    anchor exact to the millisecond; the cells change, the way an arm is run does not;
  * the cells are the user's (09-30 22:00): four lengths x two loads x two batch caps on Llama, one Qwen control; session 2
    runs the SAME cells in exactly the reverse order;
  * every arm runs the rule (it prices), the workers' measure mode (the finished-load wait), the timers and the coin with this
    session's seed; the preflight asks the scheduler side to name the coin WITH that seed;
  * the client line goes through env (T115's exit 127) -- executed, not read;
  * the launcher waits on T133's FINISHED marker, commits the branch on a quiet box, merges T132's way, tests the MERGED tree and
    rolls back on failure, and only then gates and runs c1 (seed 136) and c2 (seed 137, reversed);
  * a RED suite at the gate is answered once (each red module alone, then one more gate), anything else refuses (09-25).
"""
import os
import re
import subprocess
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
R, L, R118, M132 = "scripts/t136_coin_sweep.sh", "scripts/gated_t136_launch.sh", "scripts/t118_sched_rule.sh", "scripts/gated_t132_merge.sh"


def read(rel):
    with open(os.path.join(REPO, rel)) as fh:
        return fh.read()


def cell_order(order, phase="llama"):
    t = read(R)
    block = t[t.index('if [ "$PHASE" = qwen ]; then\n  LIST='):t.index('ARMS=""\nfor C in $LIST')]
    script = f"LMP=lm_c1; PHASE={phase}; ORDER={order}; TIMERS_ENV=; MEASURE_ENV_L=; MEASURE_ENV_Q=; RULE_ENV=; COIN_ENV=\n" \
             "say() { :; }\n" + block + '\nfor C in $LIST; do echo "$C"; done\n'
    r = subprocess.run(["bash", "-c", script], capture_output=True, text=True, timeout=30)
    return [l.split("|") for l in r.stdout.split()]


class TheRunner(unittest.TestCase):
    def test_the_machinery_is_t118s_verbatim_except_the_unit_name(self):
        def mach(text):
            a = text.index('Q=0\nsay "waiting for 5 quiet minutes (no engine)"\n'); return text[a:text.index("\nphase_$PHASE\n", a)]
        self.assertEqual(mach(read(R)).replace("rlkv-t136-", "rlkv-t118-"), mach(read(R118)))

    def test_the_sixteen_llama_cells_are_the_users(self):
        cells = cell_order("forward")
        self.assertEqual(len(cells), 16)
        want = {(f"lm_c1{lab}_s{ld}b{b}", str(b), sched, wl)
                for lab, wl in (("xs", "hiloc4800XS"), ("s", "hiloc4800S"), ("l", "hiloc4800L"), ("l8", "hiloc4800L8"))
                for ld, sched in (("8", "stoch_a"), ("32", "stoch_a_w32")) for b in (4, 8)}
        self.assertEqual({tuple(c) for c in cells}, want)

    def test_session_two_runs_the_same_cells_in_exactly_the_reverse_order(self):
        self.assertEqual(cell_order("reverse"), list(reversed(cell_order("forward"))))

    def test_the_qwen_control_is_one_cell(self):
        self.assertEqual(cell_order("forward", "qwen"), [["lm_c1q_s32b4", "4", "stoch_a_w32", "hiloc4800"]])

    def test_every_arm_prices_measures_and_flips_with_this_sessions_seed(self):
        t = read(R)
        self.assertIn('COIN_ENV="RLKV_SCHED_COIN=0.5 RLKV_SCHED_COIN_SEED=$SEED"', t)
        self.assertIn('RULE_ENV="RLKV_SCHED_RULE=1 RLKV_SCHED_TIE_FRAC=0.10 RLKV_SCHED_STALE_S=60"', t)
        self.assertIn('ENV_ARMS="$TIMERS_ENV $MEASURE_ENV_L $RULE_ENV $COIN_ENV"', t)
        self.assertIn('ENV_ARMS="$TIMERS_ENV $MEASURE_ENV_Q $RULE_ENV $COIN_ENV"', t)
        self.assertIn('run_cell "$ARM" "$MB" "$LD" "$WL" "$ENV_ARMS"', t)
        self.assertNotIn("MIN_RETRIEVE", t, "no K arm and no LMCache threshold in a coin sweep")
        self.assertIn("LM_REQS=1000", t)

    def test_the_preflight_asks_for_the_coin_with_this_seed_and_both_worker_questions(self):
        t = read(R)
        pre = t[t.index("# TREATMENT PREFLIGHT"):t.index('say "treatment preflight PASSED"')]
        self.assertIn('grep -c "SCHED COIN MODE ACTIVE p_load=0.50 seed=$SEED "', pre)
        self.assertIn('[ "${COIN_BANNER:-0}" -ge 1 ] || PRE_OK=0', pre)
        self.assertRegex(pre, r'--expect wait_fin_samples .*\|\| PRE_OK=0')
        self.assertRegex(pre, r'--expect wait_decisions .*&& PRE_OK=0')
        self.assertLess(t.index("# TREATMENT PREFLIGHT"), t.index('say "waiting for 5 quiet minutes'))

    def test_every_workload_is_checked_before_any_engine(self):
        t = read(R)
        self.assertIn("for W in hiloc4800XS hiloc4800S hiloc4800L hiloc4800L8 hiloc4800; do", t)
        self.assertLess(t.index("for W in hiloc4800XS"), t.index('say "waiting for 5 quiet minutes'))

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
        h = read(R)[:5000].lower()
        for w in ("pre-registered", "confirms proposition 1", "refutes", "inconclusive", "both sessions", "8,192"):
            self.assertIn(w, h, w)

    def test_it_parses_and_names_no_engine_or_client_in_full(self):
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, R)]).returncode, 0)
        for word in ("vllm" + " serve", "bench_" + "client"):
            self.assertNotIn(word, read(R))


class TheLauncher(unittest.TestCase):
    def test_it_waits_on_t133s_finished_marker_and_stops_if_t133_did_not_run(self):
        t = read(L)
        self.assertIn('until grep -q "=== T133 FINISHED" logs/t133_launch.log', t)
        self.assertIn('grep -qE "=== T133 NOT RUN" logs/t133_launch.log', t)
        self.assertLess(t.index("=== T133 FINISHED"), t.index("Q=0; while [ $Q -lt 12 ]; do"))

    def test_the_hold_waits_before_the_quiet_wait(self):
        t = read(L)
        self.assertIn("while [ -f logs/T136_HOLD ]; do", t)
        self.assertLess(t.index("while [ -f logs/T136_HOLD ]"), t.index("Q=0; while [ $Q -lt 12 ]; do"))

    def test_commit_merge_test_rollback_come_before_any_session(self):
        t = read(L)
        order = ['git commit -q -F "$MSG"', 'git merge --no-ff --no-edit "$BRANCH"', "tests.test_sched_rule",
                 'git reset --hard "$BEFORE"', "=== T136 MERGED", 'tools/chain_gate.sh "$RUNNER"', 'bash "$RUNNER"']
        pos = [t.index(x) for x in order]
        self.assertEqual(pos, sorted(pos), order)
        for mod in ("tests.test_t136_coin_sweep", "tests.test_t136_analysis", "tests.test_effect_gate", "tests.test_provenance_covers_tier"):
            self.assertIn(mod, t)
        self.assertIn("BRANCH=t136", t); self.assertIn("WT=/tmp/rlkv_t136", t)

    def test_the_merge_block_is_t132s(self):
        cut = lambda x: x[x.index('BEFORE=$(git rev-parse HEAD)'):x.index("# A merge clean by git")]
        self.assertEqual(cut(read(L)), cut(read(M132)))

    def test_two_sessions_new_seed_reversed(self):
        self.assertIn('for SESSION in "llama c1 136 forward" "qwen c1 136 forward" "llama c2 137 reverse" "qwen c2 137 reverse"; do',
                      read(L))
        self.assertIn('bash "$RUNNER" "$PHASE" "$SFX" "$SEED" "$ORDER"', read(L))

    def test_a_red_suite_is_answered_once_and_anything_else_refuses(self):
        t = read(L)
        resp = t[t.index("# THE RESPONDER"):t.index('say "gate passed')]
        self.assertIn('grep -q "^CHAIN_SUITE_RED" logs/ARM_ALERT 2>/dev/null || refused', resp)
        self.assertIn('discover -s tests -p "$M.py"', resp)
        self.assertEqual(resp.count('tools/chain_gate.sh "$RUNNER"'), 2, "one gate, and one more after the modules pass alone")
        self.assertIn('[ "$ALONE_OK" = 1 ] || refused', resp)

    def test_the_responder_reads_the_gates_own_failure_lines(self):
        t = read(L)
        cmd = re.search(r"MODS=\$\((.*)\)\n", t).group(1).replace("tail -40 logs/chain_gate.log", "cat")
        sample = "    FAIL: test_x (test_sched_rule.TheCoin.test_x)\n    ERROR: test_y (tests.test_effect_gate.A.test_y)\n"
        r = subprocess.run(["bash", "-c", cmd], input=sample, capture_output=True, text=True, timeout=30)
        self.assertEqual(r.stdout.split(), ["test_effect_gate", "test_sched_rule"])

    def test_it_parses_is_not_named_like_a_runner_and_names_no_engine(self):
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, L)]).returncode, 0)
        self.assertIsNone(re.match(r"t[0-9]", os.path.basename(L)))
        for word in ("vllm" + " serve", "bench_" + "client"):
            self.assertNotIn(word, read(L))


if __name__ == "__main__":
    unittest.main()
