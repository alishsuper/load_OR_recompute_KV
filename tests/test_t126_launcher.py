"""scripts/gated_t126_launch.sh (2026-09-24): T115's owed replicates -- sessions 2 and 3 of the SSD term, back to back.

Started on the user's word ("please start something running for the night run") with the box idle since T114b. Pinned:
everything after the quiet wait is T115's launcher verbatim except the names and the session loop; the four sessions are
T115's runner with suffixes s2 / s3, llama then qwen in each, so the arms are lm_s2lk_s8b4 ... lm_s3q_s32b4 and never
collide with session 1's; the hold and ARM_ALERT are honoured before EVERY session, not only at the start.
"""
import os
import re
import subprocess
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
L = "scripts/gated_t126_launch.sh"
L115 = "scripts/gated_t115_launch.sh"


def read(rel):
    with open(os.path.join(REPO, rel)) as fh:
        return fh.read()


class TheLauncher(unittest.TestCase):
    def test_it_parses_is_not_named_like_a_runner_and_names_no_engine(self):
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, L)]).returncode, 0)
        self.assertIsNone(re.match(r"t[0-9]", os.path.basename(L)))
        t = read(L)
        for word in ("vllm" + " serve", "bench_" + "client"):
            self.assertNotIn(word, t)

    def test_the_order_is_hold_then_quiet_then_alerts_then_clean_tree_then_gate_then_sessions(self):
        t = read(L)
        idx = [t.index(x) for x in ("while [ -f logs/T126_HOLD ]", "Q=0; while [ $Q -lt 12 ]", "[ -f logs/ARM_ALERT ] && stop", "logs/DRIVE_HOLD",
                                    "DIRT=$(", "chain_gate.sh", "for SESSION in")]
        self.assertEqual(idx, sorted(idx))
        self.assertNotIn('stop "logs/T126_HOLD present"', t, "the hold waits, it does not refuse")

    def test_everything_after_the_quiet_wait_is_t115s_launcher_up_to_the_session_loop(self):
        def part(text):
            a = text.index("Q=0; while [ $Q -lt 12 ]; do"); return text[a:text.index("RC_ALL=0\n", a)]
        ours = part(read(L)); theirs = part(read(L115))
        for a, b in (("T126 is NOT started", "T115 is NOT started"), ("t126 ssd-term sessions 2 and 3", "t115 ssd term"),
                     ("=== T126 NOT RUN", "=== T115 NOT RUN"), ("sessions s2 then s3, llama then qwen in each", "llama then qwen")):
            ours = ours.replace(a, b)
        self.assertEqual(ours, theirs)

    def test_the_four_sessions_are_t115s_runner_with_suffixes_s2_and_s3_llama_first(self):
        t = read(L)
        self.assertIn('for SESSION in "s2 llama" "s2 qwen" "s3 llama" "s3 qwen"; do', t)
        self.assertIn("RUNNER=scripts/t115_ssd_term.sh", t)
        self.assertIn('bash "$RUNNER" "$PHASE" "$SFX"; RC=$?', t)
        self.assertIn("logs/t115_ssd_term_${SFX}${PHASE:0:1}_chain.log", t)
        r = read("scripts/t115_ssd_term.sh")
        self.assertIn("SUFFIX=${2:-s1}", r, "the runner takes the suffix as its second argument")
        self.assertIn("LMP=lm_$SUFFIX", r, "so session 2's arms are lm_s2..., never session 1's")

    def test_the_hold_and_the_alert_are_honoured_before_every_session(self):
        t = read(L)
        loop = t.index("for SESSION in")
        self.assertGreater(t.index("[ -f logs/T126_HOLD ] && { say", loop), loop)
        self.assertGreater(t.index("if [ -f logs/ARM_ALERT ]; then say", loop), loop)
        self.assertLess(t.index("[ -f logs/T126_HOLD ] && { say", loop), t.index('bash "$RUNNER"'))

    def test_it_writes_the_finished_marker_the_watchdog_and_the_deriver_read(self):
        t = read(L)
        self.assertIn('echo "=== T126 FINISHED (worst runner exit $RC_ALL) ==="', t)
        self.assertIn('"scripts/gated_t126_launch.sh|logs/t126_launch.log|=== T126 FINISHED"', read("tools/launcher_watchdog.sh"))


if __name__ == "__main__":
    unittest.main()
