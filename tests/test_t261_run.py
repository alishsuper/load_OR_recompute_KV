"""T261 (2026-11-16): the busy CPU with decision 2's pay test fixed -- scripts/t261_busy_cpu_d2_llama31.sh, scripts/gated_t261_launch.sh,
tools/t261_analysis.py, the queue row and the registration. Pinned: four arms a h x s; the quiet-drive pay on s only (env and preflight);
T260's switches otherwise; T261's own names; the launcher held on logs/T261_GO after T258's marker, starting nothing after itself; the
reader's R1 against always load and R2 against CachedAttention-style. Must survive its own run: no absence of its own files is pinned."""
import json
import os
import re
import sys
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
import t261_analysis as R  # noqa: E402


def read(p):
    with open(os.path.join(REPO, p)) as fh:
        return fh.read()


class TheRunner(unittest.TestCase):
    s = read("scripts/t261_busy_cpu_d2_llama31.sh")

    def test_four_arms_in_order(self):
        arms = [c.split("|")[0] for c in re.search(r'^LIST="(.*?)"', self.s, re.M).group(1).split()]
        self.assertEqual(arms, ["${LMP}${P}%s_s16b4" % k for k in "ahxs"])

    def test_the_quiet_drive_pay_on_s_only(self):
        self.assertIn('ENV_S="$ENV_S $FAST_ENV $DEVQ_ENV RLKV_PREFETCH_RR_DEVQ=1"', self.s)
        self.assertEqual(sum(l.count("RLKV_PREFETCH_RR_DEVQ=1") for l in self.s.splitlines() if not l.lstrip().startswith("#")), 1)
        self.assertIn('case $K in S) [ "${QP:-0}" -ge 1 ]', self.s)

    def test_own_names(self):
        for w in ("LOG=logs/t261_busy_cpu_d2_${SUFFIX}${PHASE}_chain.log", "--unit=rlkv-t261-${ARM}", "logs/T261_HOLD", "=== T261 COMPLETE", 'tools/t261_analysis.py "$LMP"'):
            self.assertIn(w, self.s)
        self.assertNotIn("logs/T260_HOLD", self.s)


class TheLauncher(unittest.TestCase):
    s = read("scripts/gated_t261_launch.sh")

    def test_held_and_after_t260(self):
        self.assertIn("[ -f logs/T261_GO ] || touch logs/T261_HOLD", self.s)
        self.assertIn("PRED=T260; PREDLOG=logs/t260_launch.log", self.s); self.assertNotIn("t258_launch.log", self.s)
        self.assertIn('until [ "$(marks)" -ge 1 ]; do sleep 60; done', self.s)
        self.assertIn("SESSION=${RLKV_T261_SESSION:-llama31 b3 forward}", self.s)
        self.assertIn("for K in a h x s; do echo lm_${SFX}v${K}_s16b4; done", self.s)

    def test_it_starts_nothing_after_itself(self):
        tail = self.s[self.s.index('say "the reading: tools/t261_analysis.py"'):]
        self.assertNotRegex(tail, r"bash scripts/|touch logs/T2\d\d_GO|rm -f logs/T2\d\d_HOLD")


class TheReader(unittest.TestCase):
    def test_the_bars(self):
        self.assertEqual(R.KINDS, ("a", "h", "x", "s"))
        self.assertIn(("s", "h"), R.PAIRS); self.assertIn(("x", "a"), R.PAIRS)
        self.assertEqual(R.QPAY, "PREFETCH RATE RULE QUIET-DRIVE PAY ACTIVE")


class TheQueueAndTheRegistration(unittest.TestCase):
    def test_the_queue_row(self):
        q = json.loads(read("data/task_queue.json"))
        row = [t for t in q["tasks"] if t["id"] == "T261"]
        self.assertEqual(len(row), 1)
        self.assertLessEqual(len(row[0]["status"]), 60)
        self.assertRegex(row[0]["status"], r"^(held|next|running|done)")
        self.assertIn("gated_t261_launch.sh", row[0]["runner"])

    def test_the_registration(self):
        s = read("docs/notes/t261_d2_quiet_pay_2026-11-16.md")
        for w in ("R1", "R2", "BEHIND", "LEVEL", "AHEAD", "NOT READ", "336-356", "454"):
            self.assertIn(w, s)


if __name__ == "__main__":
    unittest.main()
