"""scripts/gated_t127_launch.sh, gated_t128_launch.sh and gated_t129_launch.sh (2026-09-25): the two candidates for the box after T118, only one launched --
by the drive's second-probe verdict. T127 = T118 session 2 (the rule's owed replicate; writes the tier); T128 = T114 session 2 (the
GPU-load sweep, CPU tier only; the run for a drive that must not be written). Pinned: both are T126's launcher after the quiet wait,
verbatim except the names, runner and sessions; the sessions and suffixes; the hold and alert before every session; the markers the
watchdog reads; and that T128's runner never turns the disk on. 14:40: T129 = T118 session 3 behind T127; T128 re-chained behind T129.
"""
import os
import re
import subprocess
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
L126 = "scripts/gated_t126_launch.sh"


def read(rel):
    with open(os.path.join(REPO, rel)) as fh:
        return fh.read()


class BothLaunchers(unittest.TestCase):
    CASES = (("scripts/gated_t127_launch.sh", "T127", "t127", "scripts/t118_sched_rule.sh", '"z2 llama" "z2 qwen"'),
             ("scripts/gated_t128_launch.sh", "T128", "t128", "scripts/t114_gpu_load_sweep.sh", '"g2l llama" "g2q qwen"'),
             ("scripts/gated_t129_launch.sh", "T129", "t129", "scripts/t118_sched_rule.sh", '"z3 llama" "z3 qwen"'),
             ("scripts/gated_t130_launch.sh", "T130", "t130", "scripts/t114_gpu_load_sweep.sh", '"g3l llama" "g3q qwen"'),
             ("scripts/gated_t131_launch.sh", "T131", "t131", "scripts/t118_sched_rule.sh", '"z4 llama" "z4 qwen"'))   # 09-28: idle box, no marker
    # 09-25 14:40: the chain. T129 (T118 session 3) waits on T127's marker; T128 (T114 session 2, no longer the probe's FAIL branch)
    # waits on T129's. The watchdog STARTS any listed launcher whose marker is unwritten, and the quiet wait does not see a chain
    # gate as a runner -- at 14:15 it started T128 beside T127 and both ran the full suite at once (T128 killed by pid, 14:22).
    CHAIN = (("scripts/gated_t129_launch.sh", "T127", "t127"), ("scripts/gated_t128_launch.sh", "T129", "t129"),
             ("scripts/gated_t130_launch.sh", "T128", "t128"))   # 09-27 17:30: T114 session 3 behind T128 (session 2)

    def test_they_parse_are_not_named_like_runners_and_name_no_engine(self):
        for rel, *_ in self.CASES:
            self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, rel)]).returncode, 0, rel)
            self.assertIsNone(re.match(r"t[0-9]", os.path.basename(rel)))
            for word in ("vllm" + " serve", "bench_" + "client"):
                self.assertNotIn(word, read(rel), rel)

    def test_after_the_quiet_wait_they_are_t126s_launcher_up_to_the_session_loop(self):
        def part(text):
            a = text.index("Q=0; while [ $Q -lt 12 ]; do"); return text[a:text.index("RC_ALL=0\n", a)]
        theirs = part(read(L126))
        for rel, tid, tlow, runner, sessions in self.CASES:
            ours = part(read(rel))
            for a, b in ((f"{tid} is NOT started", "T126 is NOT started"), (f"=== {tid} NOT RUN", "=== T126 NOT RUN"),
                         (f"[{tlow}]", "[t126]")):
                ours = ours.replace(a, b)
            ours = re.sub(r'say "gate passed; .*"', 'say "gate passed; sessions s2 then s3, llama then qwen in each"', ours)
            ours = re.sub(r"t127 .*|t128 .*", "t126 ssd-term sessions 2 and 3", ours) if False else ours
            ours = ours.replace(f"{tlow} T118 session 2 (suffix z2), llama then qwen", "t126 ssd-term sessions 2 and 3")
            ours = ours.replace(f"{tlow} T114 session 2 (suffixes g2l / g2q), llama then qwen", "t126 ssd-term sessions 2 and 3")
            ours = ours.replace(f"{tlow} T118 session 3 (suffix z3), llama then qwen", "t126 ssd-term sessions 2 and 3")
            ours = ours.replace(f"{tlow} T114 session 3 (suffixes g3l / g3q), llama then qwen", "t126 ssd-term sessions 2 and 3")
            ours = ours.replace(f"{tlow} T118 session 4 (suffix z4), llama then qwen", "t126 ssd-term sessions 2 and 3")
            self.assertEqual(ours, theirs, rel)

    def test_the_sessions_runner_hold_and_marker(self):
        for rel, tid, tlow, runner, sessions in self.CASES:
            t = read(rel)
            self.assertIn(f"RUNNER={runner}", t); self.assertIn(f"for SESSION in {sessions}; do", t)
            self.assertIn('bash "$RUNNER" "$PHASE" "$SFX"; RC=$?', t)
            loop = t.index("for SESSION in")
            self.assertLess(t.index(f"[ -f logs/{tid}_HOLD ] && {{ say", loop), t.index('bash "$RUNNER"'))
            self.assertGreater(t.index("if [ -f logs/ARM_ALERT ]; then say", loop), loop)
            self.assertIn(f'echo "=== {tid} FINISHED (worst runner exit $RC_ALL) ==="', t)
            self.assertIn(f'"{rel}|logs/{tlow}_launch.log|=== {tid} FINISHED"', read("tools/launcher_watchdog.sh"))
            self.assertIn(f"while [ -f logs/{tid}_HOLD ]; do", t)

    def test_every_launcher_built_for_later_waits_on_the_previous_marker(self):
        for rel, prev, plow in self.CHAIN:
            t = read(rel)
            self.assertIn(f'until grep -q "=== {prev} FINISHED" logs/{plow}_launch.log 2>/dev/null; do', t, rel)
            self.assertIn(f'if grep -qE "=== {prev} NOT RUN" logs/{plow}_launch.log 2>/dev/null; then', t, rel)
            self.assertLess(t.index(f"=== {prev} FINISHED"), t.index("Q=0; while [ $Q -lt 12 ]; do"), f"{rel}: the marker wait precedes the quiet wait")
            self.assertNotIn("no marker to wait for", t, rel)

    def test_t128_never_writes_the_tier_and_the_runners_take_the_suffix(self):
        r114 = read("scripts/t114_gpu_load_sweep.sh"); r118 = read("scripts/t118_sched_rule.sh")
        self.assertIn('run_cell() { MNS=$2; SCHED=$3; lm_run "$1" 0 "$4"; }', r114, "T114's cells run with disk=0")
        self.assertIn("SUFFIX=${2:-g1${PHASE:0:1}}", r114, "T114's suffix carries the phase letter: g2l / g2q")
        self.assertIn("SUFFIX=${2:-z1}", r118, "T118's arms carry the phase letter themselves: one suffix z2")


class TheT95Launcher(unittest.TestCase):
    """09-30: T95 (session-to-session variance) on T81's runner, which takes only a suffix. Launched into an idle box while the T132
    work sits on the t132 branch; up to the session loop it is T126's launcher, as every launcher here is."""
    REL = "outdated_code/scripts/gated_t95_launch.sh"

    def test_it_parses_is_not_named_like_a_runner_and_names_no_engine(self):
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, self.REL)]).returncode, 0)
        self.assertIsNone(re.match(r"t[0-9]", os.path.basename(self.REL)))
        for word in ("vllm" + " serve", "bench_" + "client"):
            self.assertNotIn(word, read(self.REL))

    def test_after_the_quiet_wait_it_is_t126s_launcher_up_to_the_session_loop(self):
        def part(text):
            a = text.index("Q=0; while [ $Q -lt 12 ]; do"); return text[a:text.index("RC_ALL=0\n", a)]
        ours = part(read(self.REL))
        for a, b in (("T95 is NOT started", "T126 is NOT started"), ("=== T95 NOT RUN", "=== T126 NOT RUN"), ("[t95]", "[t126]")):
            ours = ours.replace(a, b)
        ours = re.sub(r'say "gate passed; .*"', 'say "gate passed; sessions s2 then s3, llama then qwen in each"', ours)
        ours = ours.replace("t95 T81 runner x3 (suffixes n3 n4 n5), llama", "t126 ssd-term sessions 2 and 3")
        self.assertEqual(ours, part(read(L126)))

    def test_the_sessions_runner_hold_and_marker(self):
        t = read(self.REL)
        self.assertIn("RUNNER=scripts/t81_stock_anchor.sh", t)
        self.assertIn("for SFX in n3 n4 n5; do", t)
        self.assertIn('bash "$RUNNER" "$SFX"; RC=$?', t)
        loop = t.index("for SFX in")
        self.assertLess(t.index("[ -f logs/T95_HOLD ] && { say", loop), t.index('bash "$RUNNER"'))
        self.assertIn('echo "=== T95 FINISHED (worst runner exit $RC_ALL) ==="', t)
        self.assertIn("while [ -f logs/T95_HOLD ]; do", t)
        self.assertIn('SUFFIX=${1:-n1}', read("outdated_code/scripts/t81_stock_anchor.sh"), "T81's runner takes the suffix as its only argument")


class TheT132MergeAndT133(unittest.TestCase):
    """09-30: T132 (estimator floor, the CPU tier never priced free, the runner's final check) was built on the t132 worktree branch
    while T95 ran. The merge launcher waits for T95's FINISHED marker and a quiet box, commits the branch (its full suite is the
    commit's gate), merges T117's way and verifies on the merged tree. T133 (T118 session 5) waits for the merge marker."""
    M = "scripts/gated_t132_merge.sh"
    L = "scripts/gated_t133_launch.sh"

    def test_they_parse_are_not_named_like_runners_and_name_no_engine(self):
        for rel in (self.M, self.L):
            self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, rel)]).returncode, 0, rel)
            self.assertIsNone(re.match(r"t[0-9]", os.path.basename(rel)))
            for word in ("vllm" + " serve", "bench_" + "client"):
                self.assertNotIn(word, read(rel), rel)

    def test_the_merge_waits_for_t95_then_a_quiet_box_then_commits_then_merges_and_verifies(self):
        t = read(self.M)
        order = [t.index('until grep -q "=== T95 FINISHED" logs/t95_launch.log'), t.index("Q=0; while [ $Q -lt 12 ]; do"),
                 t.index('git commit -q -F "$MSG"'), t.index('git merge --no-ff --no-edit "$BRANCH"'),
                 t.index("tests.test_sched_rule"), t.index("=== T132 MERGED")]
        self.assertEqual(order, sorted(order))
        self.assertIn('if grep -qE "=== T95 NOT RUN" logs/t95_launch.log', t)
        self.assertIn('git reset --hard "$BEFORE"', t)
        self.assertIn("BRANCH=t132", t); self.assertIn("WT=/tmp/rlkv_t132", t)
        self.assertIn("tests.test_t118_sched_rule", t); self.assertIn("tests.test_effect_gate", t)

    def test_the_merge_is_t117s_after_the_quiet_wait_except_the_branch_commit(self):
        cut = lambda x: x[x.index("# the dangerous window is a live SESSION"):]
        ours = cut(read(self.M))
        a, b = ours.index("# (3) the branch commit"), ours.index("BEFORE=$(git rev-parse HEAD)")
        ours = ours[:a] + ours[b:]
        theirs = cut(read("scripts/gated_t117_merge.sh"))
        for x, y in (("T132", "T117"), ("t132", "t117")):
            ours = ours.replace(x, y)
        strip = lambda x: "\n".join(l for l in x.splitlines() if not l.strip().startswith(("say \"", "Co-Authored")))
        self.assertEqual(strip(ours).strip(), strip(theirs).strip())

    def test_t133_waits_for_the_merge_and_checks_the_runner_carries_t132(self):
        t = read(self.L)
        self.assertLess(t.index('until grep -q "=== T132 MERGED" logs/t132_merge.log'), t.index("Q=0; while [ $Q -lt 12 ]; do"))
        self.assertIn('if grep -qE "=== T132 NOT MERGED" logs/t132_merge.log', t)
        self.assertIn('grep -q "# T132" "$RUNNER"', t)
        self.assertIn("RUNNER=scripts/t118_sched_rule.sh", t)
        self.assertIn('for SESSION in "z5 llama" "z5 qwen"; do', t)
        self.assertIn('echo "=== T133 FINISHED (worst runner exit $RC_ALL) ==="', t)

    def test_t133_after_the_quiet_wait_is_t126s_launcher(self):
        def part(text):
            a = text.index("Q=0; while [ $Q -lt 12 ]; do"); return text[a:text.index("RC_ALL=0\n", a)]
        ours = part(read(self.L))
        for a, b in (("T133 is NOT started", "T126 is NOT started"), ("=== T133 NOT RUN", "=== T126 NOT RUN"), ("[t133]", "[t126]")):
            ours = ours.replace(a, b)
        ours = re.sub(r'say "gate passed; .*"', 'say "gate passed; sessions s2 then s3, llama then qwen in each"', ours)
        ours = ours.replace("t133 T118 session 5 (suffix z5), llama then qwen", "t126 ssd-term sessions 2 and 3")
        self.assertEqual(ours, part(read(L126)))


if __name__ == "__main__":
    unittest.main()
