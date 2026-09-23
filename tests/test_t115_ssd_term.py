"""T115 (2026-09-23): the SSD term under the same loads -- disk on, timers on, chained behind T114.

Built on the user's go ("yes, build t115 and chain it") after T114's llama session banked 5 of 5 with every registered
prediction MET. What this pins, and why:
  * the machinery is T114's runner VERBATIM except the named changes (unit name, disk flag, the treatment env on the client,
    the arm set), because T114's machinery is the one that just produced an anchor exact to the millisecond;
  * the load axis is the SCHEDULE'S, never --concurrency: the registration said "concurrency 8 and 16" and the T123 pilot
    showed that axis is dead here (16 duplicated 8 to within 15 ms);
  * every arm has the disk ON and the timers ON -- this task exists to fill the SSD column, and the column is typed per load;
  * the treatment env reaches the CLIENT, which writes provenance. T114 carried RLKV_TERM_TIMERS to the engine only, so a timed
    arm and its control stamped identically; T110 carried LMCACHE_MIN_RETRIEVE_TOKENS to the engine only, so a K arm stamped
    like its control. Both are fixed here from the start, and the K knob is now a stamped key;
  * the treatment preflight runs before any engine, with the same three questions T110 asked;
  * every wait arm is READ (tools/wait_arm_trace.py) before its TTFT is (T108);
  * the launcher waits on T114's FINISHED marker and its hold WAITS rather than refuses, so the T114 stamping fix can land at
    the same marker without racing the clean-tree check.
"""
import os
import re
import subprocess
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
R = "scripts/t115_ssd_term.sh"
L = "scripts/gated_t115_launch.sh"
T114 = "scripts/t114_gpu_load_sweep.sh"


def read(rel):
    with open(os.path.join(REPO, rel)) as fh:
        return fh.read()


class TheRunner(unittest.TestCase):
    def test_the_machinery_is_t114s_verbatim_except_the_named_changes(self):
        def mach(text, end):
            a = text.index('Q=0\nsay "waiting for 5 quiet minutes (no engine)"\n'); return text[a:text.index(end, a)]
        ours = mach(read(R), "\nphase_$PHASE\n#")
        theirs = mach(read(T114), "\nphase_$PHASE\n#")
        # 09-23 13:15: T114's client line gained $EXTRA too (the stamping fix, 36035fc), so the two runners are now identical
        # there and the normalisation that declared it a difference had to go -- the chain gate refused T115 on this line.
        ours = ours.replace("rlkv-t115-", "rlkv-t114-")
        self.assertEqual(ours.rstrip("\n"), theirs.rstrip("\n"))

    def test_the_load_axis_is_the_schedule_at_b4_never_concurrency(self):
        t = read(R)
        for arm, sched in (("q_s8b4", "stoch_a"), ("q_s32b4", "stoch_a_w32"), ("lk_s8b4", "stoch_a"), ("lr_s8b4", "stoch_a"),
                           ("lk_s32b4", "stoch_a_w32"), ("lr_s32b4", "stoch_a_w32")):
            self.assertRegex(t, rf"run_cell \$\{{LMP\}}{arm}\s+4 {sched}\b", f"cell {arm} is missing or wrong")
        self.assertRegex(t, r"--concurrency \$CONC_CAP")
        self.assertNotRegex(t, r"for CONC in", "concurrency must not be swept: the pilot showed it is not a load axis here")

    def test_every_arm_has_the_disk_on_and_the_timers_on(self):
        t = read(R)
        self.assertIn('run_cell() { MNS=$2; SCHED=$3; lm_run "$1" 1 "$4"; }', t, "disk flag must be 1 in every cell")
        for line in re.findall(r"run_cell \$\{LMP\}\S+ .*", t):
            self.assertIn("$TIMERS_ENV", line, line)

    def test_the_three_families_carry_the_envs_t110_used(self):
        t = read(R)
        self.assertIn('MINRET_ENV="LMCACHE_MIN_RETRIEVE_TOKENS=$K_TOKENS"', t)
        self.assertIn("RLKV_LMCACHE_WAIT_FINISHED=1", t)
        self.assertIn("RLKV_LMCACHE_GATE_MODE=wait", t)
        self.assertRegex(t, r'run_cell \$\{LMP\}lk_s8b4 .*"\$TIMERS_ENV \$MINRET_ENV"')
        self.assertRegex(t, r'run_cell \$\{LMP\}lr_s8b4 .*"\$TIMERS_ENV \$FIN_ENV_L"')
        self.assertRegex(t, re.compile(r'run_cell \$\{LMP\}q_s8b4 .*"\$TIMERS_ENV"$', re.M), "qwen is LMCache as shipped: the timers only")

    def test_the_treatment_env_reaches_the_client_that_writes_provenance(self):
        """THE defect of T114 (timers) and T110 (the K knob), fixed here from the start."""
        t = read(R)
        client = t[t.index("RLKV_TTFT_FEED="):t.index('--out "$PWD/results')]
        self.assertIn("$EXTRA", client, "the client must see the same treatment env as the engine")
        self.assertIn("MAX_NUM_SEQS=$MNS", client)
        self.assertIn("LMCACHE_MIN_RETRIEVE_TOKENS", read("tools/provenance.py"), "the K knob must be a stamped key")

    def test_the_treatment_preflight_runs_before_any_engine(self):
        t = read(R)
        pre = t.index("treatment_preflight.py")
        self.assertLess(pre, t.index('say "waiting for 5 quiet minutes'), "the preflight must precede the quiet wait")
        self.assertLess(pre, t.index("lm_arm() {"))
        self.assertRegex(t, re.compile(r'--env "\$FIN_ENV_L" --expect wait_decisions [^\n]*\\\n[^\n]*--expect wait_fin_priced'))
        self.assertRegex(t, r'--env "\$CTRL_ENV \$TIMERS_ENV"\s*\\\n\s*--expect wait_decisions .*&& PRE_OK=0')
        self.assertRegex(t, r'--env "\$MINRET_ENV \$TIMERS_ENV"\s*\\\n\s*--expect wait_decisions .*&& PRE_OK=0')
        self.assertIn('[ "$KSEEN" = "$K_TOKENS" ] && [ "$KDEF" = "0" ] || PRE_OK=0', t)
        self.assertIn('[ "$PRE_OK" = 1 ] || { say "ABORT: the treatment preflight FAILED', t)

    def test_wait_arms_are_traced_before_their_ttft_is_read(self):
        t = read(R)
        self.assertIn("tools/wait_arm_trace.py $RULE_ARMS", t)
        self.assertLess(t.index("wait_arm_trace.py $RULE_ARMS"), t.index("t115_analysis.py"))
        self.assertIn('RULE_ARMS="${LMP}lr_s8b4 ${LMP}lr_s32b4"', t)

    def test_the_registration_and_the_three_predictions_are_in_the_header(self):
        t = read(R)
        for word in ("pre-registered", "prediction", "(a)", "(b)", "(c)", "deliverable", "wait_arm_trace"):
            self.assertIn(word, t[:6000].lower(), word)
        self.assertIn("The registration said \"concurrency 8 and 16\"", t[:6000],
                      "the axis correction must be stated where the next reader will look")

    def test_the_per_arm_checks_ask_each_family_the_right_question(self):
        t = read(R)
        self.assertRegex(t, r"\*lk_\*\).*min_retrieve_tokens=\$\(kconf .*MUST be \$K_TOKENS.*our banners=.*MUST be 0")
        self.assertRegex(t, r"\*lr_\*\).*fin banner=.*decisions=.*probes=.*fin_samples=.*min_retrieve_tokens=\$\(kconf .*MUST be 0")
        self.assertIn("ENOSPC lines=$(grep -c 'Errno 28'", t, "a full tier fails silently (09-06); every arm is asked")

    def test_it_parses_and_names_no_engine_or_client_in_full(self):
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, R)]).returncode, 0)
        t = read(R)
        for word in ("vllm" + " serve", "bench_" + "client"):
            self.assertNotIn(word, t)


class TheLauncher(unittest.TestCase):
    def test_it_waits_on_t114s_finished_marker_and_stops_on_its_refusal(self):
        t = read(L)
        self.assertIn('until grep -q "=== T114 FINISHED" logs/t114_launch.log', t)
        self.assertIn('grep -qE "=== T114 NOT RUN"', t)

    def test_the_hold_waits_rather_than_refuses(self):
        """The T114 stamping fix lands at the same marker; a refusal here would cost the night to a one-line commit."""
        t = read(L)
        self.assertIn("while [ -f logs/T115_HOLD ]; do", t)
        self.assertNotIn('stop "logs/T115_HOLD present"', t)
        self.assertLess(t.index("while [ -f logs/T115_HOLD ]"), t.index("DIRT=$(git status"), "the hold must precede the tree check")

    def test_everything_after_the_hold_is_t114s_launcher(self):
        def after_hold(text, start_marker):
            a = text.index(start_marker); return text[a:]
        ours = after_hold(read(L), "Q=0; while [ $Q -lt 12 ]; do")
        theirs = after_hold(read("scripts/gated_t114_launch.sh"), "Q=0; while [ $Q -lt 12 ]; do")
        theirs = theirs.replace('[ -f logs/T114_HOLD ] && stop "logs/T114_HOLD present"\n', '')
        # the declared differences, each mapped back explicitly -- a regex soup here hid a real one on the first run
        for a, b in (("T115 is NOT started", "the sweep is NOT started"), ("t115 ssd term", "t114 gpu-load sweep"),
                     ("t115_ssd_term_s1", "t114_gpu_load_sweep_g1"), ("T115", "T114"), ("t115", "t114")):
            ours = ours.replace(a, b)
        ours = re.sub(r'say "session: \$PHASE \(.*', 'SESSION_LINE', ours)
        theirs = re.sub(r'say "session: \$PHASE \(.*', 'SESSION_LINE', theirs)
        self.assertEqual(ours.strip(), theirs.strip())

    def test_it_runs_the_t115_runner_llama_then_qwen(self):
        t = read(L)
        self.assertIn("RUNNER=scripts/t115_ssd_term.sh", t)
        self.assertIn("for PHASE in llama qwen; do", t)
        self.assertIn('=== T115 FINISHED', t)

    def test_it_parses_is_not_named_like_a_runner_and_names_no_engine(self):
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, L)]).returncode, 0)
        self.assertIsNone(re.match(r"t[0-9]", os.path.basename(L)))
        t = read(L)
        for word in ("vllm" + " serve", "bench_" + "client"):
            self.assertNotIn(word, t)



class TheClientLineActuallyRuns(unittest.TestCase):
    """09-23 13:56: T115's first arm died twice with `client exit 127` -- command not found -- before its first request.
    $EXTRA had been put on the client line as a bare word; bash treats only LITERAL assignment words as an env prefix, and
    a word that becomes an assignment by expansion is the command name. So `RLKV_TERM_TIMERS=1` was executed as a program.
    The engine line never had this problem because it goes through `env`. This test EXECUTES the client prefix with a fake
    client and a non-empty EXTRA, which is the only kind of test that catches it."""

    def client_block(self):
        t = read(R)
        start = t.rindex("\n", 0, t.index("RLKV_SSD_DIR=$LM_DISK_DIR RLKV_SCHED_FILE")) + 1
        end = t.index("\n", t.index('--out "$PWD/results', start))
        return t[start:end]

    def test_it_goes_through_env(self):
        block = self.client_block()
        first = [l for l in block.splitlines() if not l.strip().startswith("#")][0]
        self.assertTrue(first.strip().startswith("env "), "the client line must be invoked through env:\n" + first)

    def test_the_prefix_executes_with_an_expanded_assignment(self):
        block = self.client_block()
        # replace the real client with `true`, feed it a non-empty EXTRA, and RUN it
        block = block.replace('.venv/bin/python3 "${B}ient.py"', "true")
        script = ("set -u\nLM_DISK_DIR=/tmp; PWD=/tmp; SCHED=x; ARM=a; MNS=4; TP=1; CONC_CAP=64; B=x; WORKLOAD=w; LM_PORT=1; MODEL=m; LM_REQS=1\n"
                  "EXTRA='RLKV_TERM_TIMERS=1 LMCACHE_MIN_RETRIEVE_TOKENS=4096'\n" + block + "\n")
        r = subprocess.run(["bash", "-c", script], capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, "the client prefix does not execute with an expanded assignment:\n" + r.stderr[-400:])


if __name__ == "__main__":
    unittest.main()
