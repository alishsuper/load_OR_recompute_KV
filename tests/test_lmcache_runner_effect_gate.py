"""The LMCache arms' in-run effect gate must REPEAT (09-07 09:20).

T49 c9: the engine died at request 892 and the client fired 108 requests into a dead server for 40 minutes, because the
arm's watcher ran tools/guards/effect_gate.py exactly once, at 300 requests, and LMCache arms are 1,000 requests long (the
1,500 milestone the vLLM-tier runners use never arrives). The gate greps the fatal engine line, so re-running it at every
300-request boundary bounds the loss at one poll interval (5 minutes).

This test pins the arithmetic (each boundary judged once, never re-judged) and the wiring in every LMCache runner.
"""
import os
import re
import subprocess
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _here_or_outdated(*parts):          # 11-01: the work before T108 moved under outdated_code/, same paths below it
    p = os.path.join(REPO, *parts)
    return p if os.path.exists(p) else os.path.join(REPO, "outdated_code", *parts)
RUNNERS = ("t44_lmcache_rule.sh", "t46_lmcache_wait.sh", "t49_capacity_matched.sh", "t34a_crucial_rerun.sh")


_FLAT = __import__("re").compile(r"tools/(?:analysis|cotenants|drive|figures|guards|hooks|run)/")   # 12-04: tools/ in subfolders; archived runners keep the flat paths


def _flat(s):
    return _FLAT.sub("tools/", s)

def body(name):
    with open(_here_or_outdated("scripts", name)) as fh:
        return _flat(fh.read())   # 12-04: archived runners keep flat tools/ paths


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
            self.assertEqual(subprocess.run(["bash", "-n", _here_or_outdated("scripts", name)]).returncode, 0, name)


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


VLLM_RUNNERS = ("t24_hybrid.sh", "t29_cap_sweep.sh", "t30_wait_rule.sh", "t34a_crucial_rerun.sh", "t34b_qwen_quad.sh",
                "t36_admission_attest.sh", "t37b_counterfactual.sh", "t41_mtds_rule.sh", "t43_warming_inversion.sh",
                "t47_gate_vs_wait.sh")


class VllmTierRunnersRepeatToo(unittest.TestCase):
    """09-07: the vLLM-tier arms checked at 300 and 1,500 only, so a death after 1,500 in a 4,800-request arm cost the
    remainder. The list now continues every 600 requests; DONE_E still judges each milestone exactly once."""

    def test_every_vllm_tier_runner_carries_the_repeating_list(self):
        for name in VLLM_RUNNERS:
            b = body(name)
            self.assertIn("for E in 300 1500 $(seq 2100 600 4800); do", b, name)
            self.assertIn('case " $DONE_E " in *" $E "*) continue;; esac', b, name)
            self.assertIn('tools/effect_gate.py "$ARM" --at "$E"', b, name)

    def test_the_milestone_list_is_ascending_and_covers_a_4800_request_arm(self):
        out = subprocess.run(["bash", "-c", 'for E in 300 1500 $(seq 2100 600 4800); do echo -n "$E "; done'],
                             capture_output=True, text=True)
        got = [int(x) for x in out.stdout.split()]
        self.assertEqual(got, sorted(got)); self.assertEqual(got[0], 300); self.assertEqual(got[1], 1500)
        self.assertLessEqual(max(got), 4800)
        self.assertTrue(all(b - a <= 600 for a, b in zip(got[1:], got[2:])), got)

    def test_each_milestone_is_judged_once(self):
        script = ('DONE_E=""; for N in 400 1600 1700 2200 2800 4600; do for E in 300 1500 $(seq 2100 600 4800); do '
                  'case " $DONE_E " in *" $E "*) continue;; esac; [ "$N" -ge "$E" ] || break; DONE_E="$DONE_E $E"; '
                  'echo "judged $E"; done; done')
        out = subprocess.run(["bash", "-c", script], capture_output=True, text=True)
        judged = [int(l.split()[-1]) for l in out.stdout.split("\n") if l.startswith("judged")]
        self.assertEqual(judged, [300, 1500, 2100, 2700, 3300, 3900, 4500])


if __name__ == "__main__":
    unittest.main()
