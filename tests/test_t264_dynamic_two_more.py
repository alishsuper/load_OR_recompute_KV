"""T264 (2026-11-17): two more sessions of the dynamic pilot on Llama-3.1-8B -- scripts/gated_t264_launch.sh, tools/t264_analysis.py,
the queue row and the registration.

Pinned: the launcher is held on logs/T264_GO, follows a NEW T263 marker, runs T263's own runner for lm_dy2 (reverse) then lm_dy3
(forward), stops between sessions on a hold or an alert and starts nothing after itself; the reader pools the three sessions' blocks,
reads the two bars, RUNNING while an arm is missing and NOT READ on a failed check, and describes the two new sessions alone.
Must survive its own run: no absence of its own files is pinned."""
import json
import os
import random
import sys
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
import t264_analysis as P  # noqa: E402


def read(p):
    with open(os.path.join(REPO, p)) as fh:
        return fh.read()


def fake(means, seed, bad=None, n=2000, noise=0.5):
    """A T263 session dict: arm k has TTFT mean means[k] for every request, with noise."""
    rng = random.Random(seed); s = {}
    for k, m in means.items():
        by = {i: m + rng.gauss(0, noise) for i in range(n)}
        s[k] = {"arm": f"lm_x{seed}v{k}_s16b4", "by": by, "n": n, "whole": sum(by.values()) / n,
                "cond": {c: m for c in "qscb"}, "bad": list(bad or [])}
    return s


BASE = {"s": 20.0, "h": 24.0, "x": 21.0, "q": 20.8, "e": 26.0, "a": 25.0, "n": 23.0}


class TheLauncher(unittest.TestCase):
    s = read("scripts/gated_t264_launch.sh")

    def test_held_after_a_new_t263_marker(self):
        self.assertIn("PRED=T263; PREDLOG=logs/t263_launch.log", self.s)
        self.assertIn("logs/T264_GO", self.s); self.assertIn("logs/T264_HOLD", self.s)

    def test_the_two_sessions_on_the_pilots_runner(self):
        self.assertIn("SESSIONS_STR=${RLKV_T264_SESSIONS:-llama31 dy2 reverse|llama31 dy3 forward}", self.s)
        self.assertIn("scripts/t263_dynamic_llama31.sh", self.s)
        self.assertIn('bash "$RUNNER" "$S_PHASE" "$SFX" "$S_ORDER"', self.s)

    def test_it_stops_between_sessions_on_a_hold_or_an_alert(self):
        self.assertIn("[ -f logs/T264_HOLD ] || [ -f logs/T263_HOLD ]", self.s)
        self.assertIn("if [ -f logs/ARM_ALERT ]; then", self.s)

    def test_its_own_names_and_nothing_after_itself(self):
        self.assertIn("LOG=$MAIN/logs/t264_launch.log", self.s); self.assertIn("=== T264 FINISHED", self.s)
        self.assertNotIn("=== T263 FINISHED", self.s.split("say() {", 1)[1].replace("=== T263 (FINISHED", ""))
        body = "\n".join(l for l in self.s.splitlines() if not l.lstrip().startswith("#"))
        self.assertNotRegex(body, r"gated_t2(5[0-9]|6[0-35-9])_launch")


class TheReader(unittest.TestCase):
    def test_the_registered_sessions(self):
        self.assertEqual(P.SESSIONS, ("lm_d1", "lm_dy2", "lm_dy3")); self.assertEqual(P.ORDERS, ("forward", "reverse", "forward"))
        self.assertEqual(P.NEW, ("lm_dy2", "lm_dy3"))

    def test_pooling_uses_every_sessions_blocks(self):
        ss = [fake(BASE, i) for i in range(3)]
        one = P.pooled_pair(ss[:1], "s", "h"); three = P.pooled_pair(ss, "s", "h")
        self.assertAlmostEqual(three[0], -4.0, delta=0.1)
        self.assertLess(three[1], one[1])
        self.assertIsNone(P.pooled_pair(ss, "s", "h", lambda i: i < 5))

    def test_follows_and_holds_and_ahead(self):
        r = P.reading([fake(BASE, i) for i in range(3)])
        self.assertEqual((r["d1"], r["d2"], r["best"], r["fixed"], r["ahead"]), ("FOLLOWS", "HOLDS", "q", "n", True))
        self.assertEqual(r["agree"]["sh"][:2], (3, 3))
        self.assertAlmostEqual(r["new"]["s_best"][0], -0.8, delta=0.1)

    def test_behind_and_loses(self):
        m = dict(BASE, s=24.0, x=24.5)
        r = P.reading([fake(m, i) for i in range(3)])
        self.assertEqual((r["d1"], r["d2"], r["ahead"]), ("BEHIND", "LOSES", False))

    def test_running_while_an_arm_is_missing(self):
        ss = [fake(BASE, 0), fake(BASE, 1), fake({k: v for k, v in BASE.items() if k != "n"}, 2)]
        r = P.reading(ss)
        self.assertEqual((r["d1"], r["d2"]), ("RUNNING", "RUNNING")); self.assertIsNotNone(r["pairs"]["sh"]["whole"])

    def test_not_read_on_a_failed_check(self):
        r = P.reading([fake(BASE, 0), fake(BASE, 1, bad=["writer starts 3, registered 4"]), fake(BASE, 2)])
        self.assertEqual((r["d1"], r["d2"]), ("NOT READ", "NOT READ")); self.assertEqual(len(r["not_read"]), 7)


class TheQueueAndTheRegistration(unittest.TestCase):
    def test_the_queue_row(self):
        row = [t for t in json.loads(read("data/task_queue.json"))["tasks"] if t["id"] == "T264"]
        self.assertEqual(len(row), 1)
        self.assertLessEqual(len(row[0]["status"]), 60); self.assertRegex(row[0]["status"], r"^(held|next|running|done|cancelled)")   # 11-17: superseded by T266 before any arm
        self.assertIn("gated_t264_launch.sh", row[0]["runner"])

    def test_the_registration(self):
        s = read("docs/notes/t264_dynamic_two_more_2026-11-17.md")
        for w in ("D1", "D2", "FOLLOWS", "BEHIND", "HOLDS", "LOSES", "NOT READ", "POOLED", "lm_dy2 reverse", "lm_dy3 forward", "TWO NEW sessions"):
            self.assertIn(w, s)


if __name__ == "__main__":
    unittest.main()
