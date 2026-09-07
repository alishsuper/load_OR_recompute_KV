"""The LMCache arms' in-run effect gate must REPEAT (09-07 09:20).

T49 c9: the engine died at request 892 and the client fired 108 requests into a dead server for 40 minutes, because the
arm's watcher ran tools/effect_gate.py exactly once, at 300 requests, and LMCache arms are 1,000 requests long (the
1,500 milestone the vLLM-tier runners use never arrives). The gate greps the fatal engine line, so re-running it at every
300-request boundary bounds the loss at one poll interval (5 minutes).

This test pins the arithmetic (each boundary judged once, never re-judged) and the wiring in every LMCache runner.
"""
import os
import re
import subprocess
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RUNNERS = ("t44_lmcache_rule.sh", "t46_lmcache_wait.sh", "t49_capacity_matched.sh", "t34a_crucial_rerun.sh")


def body(name):
    with open(os.path.join(REPO, "scripts", name)) as fh:
        return fh.read()


class Wiring(unittest.TestCase):
    def test_every_lmcache_runner_repeats_the_gate_at_each_300_boundary(self):
        for name in RUNNERS:
            b = body(name)
            self.assertIn("EDONE=0; for i in $(seq 1 300); do sleep 300", b, name)
            self.assertIn('NEXT=$(( (N / 300) * 300 ))', b, name)
            self.assertIn('if [ "${N:-0}" -ge 300 ] && [ "$NEXT" -gt "$EDONE" ]; then EDONE=$NEXT', b, name)
            self.assertIn('tools/effect_gate.py "$ARM" --at "$EDONE"', b, name)
            self.assertNotIn('effect_gate.py "$ARM" --at 300', b, name)   # the once-only form is gone
            self.assertIn("EFFECT GATE FAILED on $ARM at $EDONE requests -- ending the arm (no retry)", b, name)

    def test_a_failed_gate_still_ends_the_arm_without_a_retry(self):
        for name in RUNNERS:
            b = body(name)
            self.assertIn('touch "logs/.effect_fail_${ARM}', b, name)

    def test_runners_stay_syntactically_valid(self):
        for name in RUNNERS:
            self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, "scripts", name)]).returncode, 0, name)


class Arithmetic(unittest.TestCase):
    """Replay the watcher's milestone arithmetic against a request-count sequence."""

    def replay(self, counts):
        lines = [l for l in body("t49_capacity_matched.sh").splitlines()
                 if "NEXT=$(( (N / 300) * 300 ))" in l or 'if [ "${N:-0}" -ge 300 ] && [ "$NEXT" -gt "$EDONE" ]' in l]
        self.assertEqual(len(lines), 2, "the watcher's two milestone lines")
        cond = re.search(r'if (\[ .*? \]) && (\[ .*? \]); then EDONE=\$NEXT', lines[1]).group(0)
        cond = cond[: cond.index("; then")] + '; then EDONE=$NEXT; echo "judged $EDONE"; fi'
        script = "EDONE=0\n" + "\n".join(f'N={n}\n{lines[0].strip()}\n{cond}' for n in counts)
        out = subprocess.run(["bash", "-c", script], capture_output=True, text=True)
        self.assertEqual(out.returncode, 0, out.stderr)
        return [int(l.split()[-1]) for l in out.stdout.split("\n") if l.startswith("judged")]

    def test_each_boundary_is_judged_once_and_only_once(self):
        # a 1,000-request LMCache arm polled every 5 minutes
        self.assertEqual(self.replay([0, 120, 305, 480, 615, 780, 905, 1000]), [300, 600, 900])

    def test_nothing_is_judged_before_300(self):
        self.assertEqual(self.replay([0, 12, 299]), [])

    def test_a_jump_past_several_boundaries_judges_the_latest(self):
        # a fast arm can pass 300 and 600 inside one poll: judge the newest milestone, never re-judge an old one
        self.assertEqual(self.replay([0, 650, 660, 1300]), [600, 1200])


if __name__ == "__main__":
    unittest.main()
