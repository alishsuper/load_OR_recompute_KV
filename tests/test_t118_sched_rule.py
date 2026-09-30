"""T118 (2026-09-23): the first run of the scheduler-side rule -- its runner, its launcher, and the T117 merge launcher.

Pinned, and why:
  * the runner's machinery is T115's VERBATIM except the named changes (unit name; the per-arm side-channel key on the engine
    AND the client), because T115's machinery is T114's, which produced an anchor exact to the millisecond;
  * ten arms, control beside treatment PER LOAD in one session per model: llama shipped / K=4096 / rule, qwen shipped / rule;
  * the rule arm's environment is exactly what the design says: RLKV_SCHED_RULE=1 (the decision, in the scheduler),
    RLKV_LMCACHE_GATE_MODE=measure (every measurement wrap in the workers, no decision there), the timers, and a key naming the
    arm on BOTH sides -- a stale side-channel record from a dead engine must never be read by the next arm;
  * the preflight asks the worker env the two questions that matter (it samples finished loads; it does NOT decide) and checks
    the scheduler side announces itself under the rule env;
  * no wait-rule trace and no T110 env survive from T115: the worker decides nothing here, so wait_arm_trace has nothing to read;
  * the launcher waits on T117's MERGED marker (the rule cannot run on a tree it is not on) and its hold WAITS; the merge
    launcher waits on a READY file, merges t117, re-runs the rule's tests ON THE MERGED TREE and rolls main back if they fail.
"""
import os
import re
import subprocess
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
R, L, M = "scripts/t118_sched_rule.sh", "scripts/gated_t118_launch.sh", "scripts/gated_t117_merge.sh"
T115, L115, M113 = "scripts/t115_ssd_term.sh", "scripts/gated_t115_launch.sh", "scripts/gated_t113_merge.sh"


def read(rel):
    with open(os.path.join(REPO, rel)) as fh:
        return fh.read()


class TheRunner(unittest.TestCase):
    def test_the_machinery_is_t115s_verbatim_except_the_named_changes(self):
        def mach(text):
            a = text.index('Q=0\nsay "waiting for 5 quiet minutes (no engine)"\n'); return text[a:text.index("\nphase_$PHASE\n#", a)]
        ours, theirs = mach(read(R)), mach(read(T115))
        # T132 (09-30), a named change: the finished arm gets a last effect check, and a failed check is never banked
        ours = "\n".join(l for l in ours.split("\n") if "# T132" not in l)
        ours = ours.replace('lm_arm "$@" && [ ! -f "logs/.effect_fail_$1" ] && {', 'lm_arm "$@" && {')
        ours = (ours.replace("rlkv-t118-", "rlkv-t115-")
                    .replace('PYTHONPATH="$PWD/lmcache_hook" RLKV_SCHED_KEY=$ARM $EXTRA', 'PYTHONPATH="$PWD/lmcache_hook" $EXTRA')
                    .replace("CONCURRENCY=$CONC_CAP RLKV_SCHED_KEY=$ARM $EXTRA", "CONCURRENCY=$CONC_CAP $EXTRA"))
        self.assertEqual(ours.rstrip("\n"), theirs.rstrip("\n"))

    def test_a_finished_arm_is_checked_once_more_and_a_failed_check_is_never_banked(self):
        """T132, from T131's Qwen rule arm: the in-run check passed at 300, the estimate left its band at request 752, the client
        ended before the check at 900, and the check that then FAILED was ignored -- 'BANKED', 'ARM VERDICT PASS'."""
        t = read(R)
        arm = t[t.index("lm_arm() {"):t.index("lm_run() {")]
        self.assertIn('tools/effect_gate.py "$ARM" --at "$N"', arm[arm.index("hard_teardown\n"):])
        self.assertIn('touch "logs/.effect_fail_${ARM}"', arm[arm.index("at the end"):])
        run = t[t.index("lm_run() {"):]
        self.assertIn('lm_arm "$@" && [ ! -f "logs/.effect_fail_$1" ] && { say "  BANKED $1";', run)
        self.assertLess(run.index("BANKED"), run.index('[ -f "logs/.effect_fail_$1" ] && { say "$1 EFFECT GATE FAILED'))

    def test_the_side_channel_key_names_the_arm_on_the_engine_and_the_client(self):
        t = read(R)
        engine = t[t.index("nohup systemd-run") - 400:t.index("nohup systemd-run")]
        client = t[t.index("RLKV_TTFT_FEED="):t.index('--out "$PWD/results')]
        self.assertIn("RLKV_SCHED_KEY=$ARM", engine, "the worker publishes under the arm's name")
        self.assertIn("RLKV_SCHED_KEY=$ARM", client, "the client stamps it (provenance)")

    def test_ten_arms_control_beside_treatment_per_load(self):
        t = read(R)
        cells = {"q0_s8b4": ("stoch_a", '"$TIMERS_ENV"'), "qz_s8b4": ("stoch_a", '"$TIMERS_ENV $MEASURE_ENV_Q $RULE_ENV"'),
                 "q0_s32b4": ("stoch_a_w32", '"$TIMERS_ENV"'), "qz_s32b4": ("stoch_a_w32", '"$TIMERS_ENV $MEASURE_ENV_Q $RULE_ENV"'),
                 "l0_s8b4": ("stoch_a", '"$TIMERS_ENV"'), "lk_s8b4": ("stoch_a", '"$TIMERS_ENV $MINRET_ENV"'),
                 "lz_s8b4": ("stoch_a", '"$TIMERS_ENV $MEASURE_ENV_L $RULE_ENV"'),
                 "l0_s32b4": ("stoch_a_w32", '"$TIMERS_ENV"'), "lk_s32b4": ("stoch_a_w32", '"$TIMERS_ENV $MINRET_ENV"'),
                 "lz_s32b4": ("stoch_a_w32", '"$TIMERS_ENV $MEASURE_ENV_L $RULE_ENV"')}
        for arm, (sched, env) in cells.items():
            self.assertRegex(t, rf"run_cell \$\{{LMP\}}{arm}\s+4 {sched}\s+{re.escape(env)}", arm)
        self.assertEqual(len(re.findall(r"^\s*run_cell \$\{LMP\}", t, re.M)), 10)
        # per load, the control is run BEFORE its treatments in the same session
        body = t[t.index("phase_$PHASE"):]
        for ctrl, treat in (("l0_s8b4", "lz_s8b4"), ("l0_s32b4", "lz_s32b4"), ("q0_s8b4", "qz_s8b4"), ("q0_s32b4", "qz_s32b4")):
            self.assertLess(body.index(ctrl), body.index(treat), f"{ctrl} must precede {treat}")

    def test_the_rule_arms_environment_is_the_designs(self):
        t = read(R)
        self.assertIn('RULE_ENV="RLKV_SCHED_RULE=1 RLKV_SCHED_TIE_FRAC=0.10 RLKV_SCHED_STALE_S=60"', t)
        self.assertRegex(t, r'MEASURE_ENV_L="RLKV_LMCACHE_GATE_BYTES=268435456 RLKV_LMCACHE_GATE_MODE=measure .*RLKV_LMCACHE_WAIT_FINISHED=1"')
        for m in ("L", "Q"):
            line = re.search(rf'^MEASURE_ENV_{m}="([^"]*)"', t, re.M).group(1)
            self.assertNotIn("RLKV_LMCACHE_WAIT_PROBE_STALE_S", line, "09-24 smoke: the probe knob without the wait rule reads PROBE INERT")
        self.assertRegex(t, r'MEASURE_ENV_Q="RLKV_LMCACHE_GATE_BYTES=268435456 RLKV_LMCACHE_GATE_MODE=measure .*PREFILL_US_PER_TOKEN=\$PREFILL_US_Q')
        self.assertNotIn("RLKV_LMCACHE_GATE_MODE=wait", t, "the worker must not decide in this task")
        self.assertNotIn("FIN_ENV", t); self.assertNotIn("wait_arm_trace", t)
        self.assertIn('MINRET_ENV="LMCACHE_MIN_RETRIEVE_TOKENS=$K_TOKENS"', t)

    def test_the_preflight_asks_the_worker_env_both_questions_and_the_scheduler_to_announce(self):
        t = read(R)
        pre = t[t.index("# TREATMENT PREFLIGHT"):t.index('say "treatment preflight PASSED"')]
        self.assertRegex(pre, r'--env "\$MEASURE_ENV_L \$TIMERS_ENV"\s*\\\n\s*--expect wait_fin_samples .*\|\| PRE_OK=0')
        self.assertRegex(pre, r'--env "\$MEASURE_ENV_L \$TIMERS_ENV"\s*\\\n\s*--expect wait_decisions .*&& PRE_OK=0')
        self.assertIn('grep -c "SCHED RULE ACTIVE"', pre)
        self.assertIn('[ "${SCHED_BANNER:-0}" -ge 1 ] ||', pre)
        self.assertLess(t.index("# TREATMENT PREFLIGHT"), t.index('say "waiting for 5 quiet minutes'))

    def test_the_per_family_checks_ask_the_right_questions(self):
        t = read(R)
        self.assertRegex(t, r"\*z_\*\).*sched banner=.*MUST be 1.*measure banner=.*MUST be > 0.*worker_decisions=.*MUST be 0.*fin_samples=.*MUST be > 0")
        self.assertRegex(t, r"\*k_\*\).*min_retrieve_tokens=.*MUST be \$K_TOKENS.*rule banners=.*MUST be 0")
        self.assertRegex(t, r"\*\)\s+say \"    control: rule banners=.*MUST be 0.*sched_decisions=.*MUST be 0")
        self.assertIn("CPU reads=$(wstat term_cpu_reads \"$SL\") (MUST be > 0 now)", t)

    def test_the_registration_and_four_predictions_are_in_the_header(self):
        h = read(R)[:7000].lower()
        for w in ("pre-registered", "v split by decision class", "(a)", "(b)", "(c)", "(d)", "ties load less", "externality"):
            self.assertIn(w, h, w)

    def test_it_parses_and_names_no_engine_or_client_in_full(self):
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, R)]).returncode, 0)
        for word in ("vllm" + " serve", "bench_" + "client"):
            self.assertNotIn(word, read(R))


class TheLauncher(unittest.TestCase):
    def test_it_waits_on_t117s_merge_marker_and_stops_on_its_refusal(self):
        t = read(L)
        self.assertIn('until grep -q "=== T117 MERGED" logs/t117_merge.log', t)
        self.assertIn('grep -qE "=== T117 NOT MERGED"', t)
        self.assertIn("RUNNER=scripts/t118_sched_rule.sh", t)

    def test_the_hold_waits_and_precedes_the_tree_check(self):
        t = read(L)
        self.assertIn("while [ -f logs/T118_HOLD ]; do", t)
        self.assertLess(t.index("while [ -f logs/T118_HOLD ]"), t.index("DIRT=$(git status"))

    def test_everything_after_the_hold_is_t115s_launcher(self):
        cut = lambda x: x[x.index("Q=0; while [ $Q -lt 12 ]; do"):]
        ours, theirs = cut(read(L)), cut(read(L115))
        for a, b in (("T118 is NOT started", "T115 is NOT started"), ("t118 sched rule", "t115 ssd term"),
                     ("t118_sched_rule_z1", "t115_ssd_term_s1"), ("T118", "T115"), ("t118", "t115")):
            ours = ours.replace(a, b)
        norm = lambda x: re.sub(r'say "session: \$PHASE \(.*', "SESSION_LINE", x)
        self.assertEqual(norm(ours).strip(), norm(theirs).strip())

    def test_it_parses_is_not_named_like_a_runner_and_names_no_engine(self):
        for f in (L, M):
            self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, f)]).returncode, 0, f)
            self.assertIsNone(re.match(r"t[0-9]", os.path.basename(f)))
            for word in ("vllm" + " serve", "bench_" + "client"):
                self.assertNotIn(word, read(f))


class TheMergeLauncher(unittest.TestCase):
    def test_it_waits_on_a_ready_file_then_a_quiet_box(self):
        t = read(M)
        self.assertIn("until [ -f logs/T117_READY ]; do", t)
        self.assertLess(t.index("until [ -f logs/T117_READY ]"), t.index("Q=0; while [ $Q -lt 12 ]; do"))
        self.assertIn("BRANCH=t117", t)

    def test_it_reruns_the_rules_tests_on_the_merged_tree_and_rolls_back(self):
        t = read(M)
        self.assertIn("tests.test_sched_rule", t); self.assertIn("tests.test_t118_sched_rule", t)
        self.assertIn('git reset --hard "$BEFORE"', t)
        self.assertLess(t.index("git merge --no-ff"), t.index("tests.test_sched_rule"))
        self.assertIn('=== T117 MERGED', t)

    def test_everything_after_the_wait_is_the_t113_merge_launcher(self):
        cut = lambda x: x[x.index("# the dangerous window is a live SESSION"):]
        ours, theirs = cut(read(M)), cut(read(M113))
        theirs = theirs.replace("tests.test_term_timers tests.test_prefill_under_load tests.test_lmcache_crash_guard \\\n        tests.test_provenance_covers_tier tests.test_effect_gate",
                                "TESTS")
        ours = ours.replace("tests.test_sched_rule tests.test_term_timers tests.test_lmcache_crash_guard tests.test_provenance_covers_tier \\\n        tests.test_effect_gate tests.test_t118_sched_rule", "TESTS")
        for a, b in (("T117", "T113"), ("t117", "t113")):
            ours = ours.replace(a, b)
        strip = lambda x: "\n".join(l for l in x.splitlines() if not l.strip().startswith(("say \"", "git commit", "Co-Authored", "banking", "banked", "  say", "T1")) and "MERGED and verified" not in l and "any arm that" not in l and "is a value nobody" not in l and "the pilot" not in l and "last session" not in l)
        self.assertEqual(strip(ours).strip(), strip(theirs).strip())



class TheClientLineActuallyRuns(unittest.TestCase):
    """09-23 13:56: T115's first arm died twice with `client exit 127` before its first request -- $EXTRA on the client line
    as a bare word, which bash executes as the command name. The engine line always went through env. This EXECUTES the
    client prefix with a fake client and a non-empty EXTRA, the only kind of test that catches it."""

    def client_block(self):
        t = read(R)
        start = t.rindex("\n", 0, t.index("RLKV_SSD_DIR=$LM_DISK_DIR RLKV_SCHED_FILE")) + 1
        end = t.index("\n", t.index('--out "$PWD/results', start))
        return t[start:end]

    def test_it_goes_through_env(self):
        first = [l for l in self.client_block().splitlines() if not l.strip().startswith("#")][0]
        self.assertTrue(first.strip().startswith("env "), first)

    def test_the_prefix_executes_with_an_expanded_assignment(self):
        block = self.client_block().replace('.venv/bin/python3 "${B}ient.py"', "true")
        script = ("set -u\nLM_DISK_DIR=/tmp; PWD=/tmp; SCHED=x; ARM=a; MNS=4; TP=1; CONC_CAP=64; B=x; WORKLOAD=w; LM_PORT=1; MODEL=m; LM_REQS=1\n"
                  "EXTRA='RLKV_SCHED_RULE=1 RLKV_LMCACHE_GATE_MODE=measure'\n" + block + "\n")
        r = subprocess.run(["bash", "-c", script], capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr[-400:])


if __name__ == "__main__":
    unittest.main()


class TheCellFilter(unittest.TestCase):
    """09-24: the live smoke (pulled forward from Friday on the user's go) is the rule arm ALONE, run through the real runner so
    that the smoke exercises the same preflight, gate and verify lines T118 will. RLKV_T118_CELLS names the cells; unset runs all."""

    def _run_cell_text(self):
        t = read(R)
        a = t.index("run_cell() {"); return t[a:t.index("\n", t.index('lm_run "$1" 1 "$4"; }', a)) + 1]

    def test_unset_runs_every_cell_and_a_list_runs_only_the_named_ones(self):
        fn = self._run_cell_text()
        script = 'LMP=lm_zs; say() { :; }; lm_run() { echo "RUN $1"; }\n' + fn + '\n' \
                 'run_cell ${LMP}l0_s8b4 4 stoch_a x; run_cell ${LMP}lz_s8b4 4 stoch_a x; run_cell ${LMP}lz_s32b4 4 stoch_a_w32 x\n'
        r = subprocess.run(["bash", "-c", script], capture_output=True, text=True)
        self.assertEqual(r.stdout.split(), ["RUN", "lm_zsl0_s8b4", "RUN", "lm_zslz_s8b4", "RUN", "lm_zslz_s32b4"], r.stderr)
        r = subprocess.run(["bash", "-c", 'export RLKV_T118_CELLS="lz_s8b4"\n' + script], capture_output=True, text=True)
        self.assertEqual(r.stdout.split(), ["RUN", "lm_zslz_s8b4"], r.stderr)

    def test_the_launcher_never_sets_the_filter(self):
        self.assertNotIn("RLKV_T118_CELLS", read(L), "T118 proper runs every cell")
