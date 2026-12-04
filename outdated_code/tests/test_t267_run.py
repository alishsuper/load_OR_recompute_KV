"""T267 (2026-11-18): the test of "no probe while the drive reads busy" -- scripts/t267_no_probe_llama31.sh, scripts/gated_t267_launch.sh,
tools/analyze_no_probe_busy_drive.py, the queue rows (T267 and the held T268) and the registration.

Pinned: the runner is T266's with three arms (t the fix, s the control, n) in that order, the fix's variable on t alone, its banner
proved in the preflight, its own names; the launcher is held on logs/T267_GO, runs one session and starts nothing after itself; the
reader's two bars on made-up arms, NOT READ on a probe sent under a busy flag, and its numbers on a banked arm line.
Must survive its own run: no absence of its own files is pinned."""
import json
import os
import random
import re
import sys
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
import analyze_no_probe_busy_drive as T  # noqa: E402


def read(p):
    with open(os.path.join(REPO, p)) as fh:
        return fh.read()


def code(p):
    return "\n".join(l for l in read(p).splitlines() if not l.lstrip().startswith("#"))


class TheRunner(unittest.TestCase):
    c = code("scripts/t267_no_probe_llama31.sh"); donor = code("experiments/ttft_under_changing_load/run_changing_load_three_models.sh")

    def test_three_arms_the_fix_first_the_control_beside_it(self):
        m = re.search(r'^LIST="(.*?)"', self.c, re.M).group(1).split()
        self.assertEqual([x.split("|")[-1] for x in m], ["T", "S", "N"]); self.assertEqual([x.split("|")[4] for x in m], ["2000"] * 3)
        self.assertEqual([re.search(r"\}\$\{P\}(\w)_s16b4", x).group(1) for x in m], ["t", "s", "n"])

    def test_the_fix_is_on_t_alone(self):
        self.assertIn('ENV_T="$ENV_S RLKV_SCHED_DEVQ_NOPROBE=1"', self.c); self.assertEqual(self.c.count("RLKV_SCHED_DEVQ_NOPROBE"), 1)
        self.assertIn('T) E="$ENV_T";; esac', self.c)
        self.assertIn('case $K in T) [ "${NP:-0}" -ge 1 ] && [ "${NPX:-0}" = 0 ] || T260_BAD="$T260_BAD $K(no no-probe banner)";; *) [ "${NP:-0}" = 0 ]', self.c)

    def test_t266s_design_is_unchanged(self):
        for w in ('COTENANT_SCHEDULE="q,s,c,b,q,c,s,q,b,q"', "COTENANT_PH=200; COTENANT_MAX_GB=10000; COTENANT_FOOT_GB=100", 'tools/analyze_changing_load_pilot.py --effect "$ARM"',
                  'ENV_S="$ENV_S $FAST_ENV $DEVQ_ENV RLKV_PREFETCH_RR_DEVQ=1"'):
            self.assertIn(w, self.c); self.assertIn(w, self.donor)

    def test_own_names(self):
        for w in ("LOG=logs/t267_no_probe_${SUFFIX}${PHASE}_chain.log", "--unit=rlkv-t267-${ARM}", "logs/T267_HOLD", "=== T267 COMPLETE", "tools/analyze_no_probe_busy_drive.py"):
            self.assertIn(w, self.c)
        self.assertNotIn("logs/T262_HOLD", self.c); self.assertNotIn("t262_dynamic_${SUFFIX}", self.c)


class TheLauncher(unittest.TestCase):
    c = code("scripts/gated_t267_launch.sh")

    def test_held_one_session_nothing_after(self):
        self.assertIn("[ -f logs/T267_GO ] || touch logs/T267_HOLD", self.c); self.assertIn("RUNNER=scripts/t267_no_probe_llama31.sh", self.c)
        self.assertIn("SESSIONS_STR=${RLKV_T267_SESSIONS:-llama31 np1 forward}", self.c); self.assertIn("=== T267 FINISHED", self.c)
        self.assertIn('stop "the no-probe switch (T267) is not on the tree"', self.c); self.assertIn("for K in t s n; do", self.c)
        tail = self.c[self.c.index('say "the reading: tools/analyze_no_probe_busy_drive.py"'):]
        self.assertNotRegex(tail, r"bash scripts/|touch logs/T2\d\d_GO|rm -f logs/T2\d\d_HOLD")
        self.assertNotIn("logs/T266_GO", self.c); self.assertNotIn("logs/T262_GO", self.c)


def fake(means, seed, bad=(), noise=0.5):
    rng = random.Random(seed); s = {}
    for k, (busy, other) in means.items():
        by = {i: (busy if T.BUSY(i) else other) + rng.gauss(0, noise) for i in range(2000)}
        s[k] = {"arm": "lm_zzv%s_s16b4" % k, "by": by, "bad": list(bad) if k == "t" else []}
    return s


class TheReader(unittest.TestCase):
    def test_the_registered_arms_and_the_busy_requests(self):
        self.assertEqual((T.SESSION, T.KINDS), ("lm_np1", ("t", "s", "n")))
        self.assertEqual(sum(1 for i in range(2000) if T.BUSY(i)), 800)
        self.assertTrue(T.BUSY(250) and T.BUSY(700) and T.BUSY(1300) and T.BUSY(1700)); self.assertFalse(T.BUSY(0) or T.BUSY(450) or T.BUSY(1999))

    def test_helps_and_no_cost(self):
        r = T.reading(fake({"t": (29.0, 14.5), "s": (30.8, 14.5), "n": (28.9, 21.2)}, 1))
        self.assertEqual((r["g1"], r["g2"]), ("HELPS", "NO COST")); self.assertAlmostEqual(r["pairs"]["ts"]["busy"][0], -1.8, delta=0.15)

    def test_no_gain_harms_and_costs(self):
        self.assertEqual(T.reading(fake({"t": (30.8, 14.5), "s": (30.8, 14.5), "n": (28.9, 21.2)}, 2))["g1"], "NO MEASURABLE GAIN")
        r = T.reading(fake({"t": (33.0, 16.0), "s": (30.8, 14.5), "n": (28.9, 21.2)}, 3))
        self.assertEqual((r["g1"], r["g2"]), ("HARMS", "COSTS"))

    def test_running_and_not_read(self):
        s = fake({"t": (29.0, 14.5), "s": (30.8, 14.5), "n": (28.9, 21.2)}, 4)
        self.assertEqual(T.reading({k: v for k, v in s.items() if k != "n"})["g1"], "RUNNING")
        bad = fake({"t": (29.0, 14.5), "s": (30.8, 14.5), "n": (28.9, 21.2)}, 5, bad=["3 probe(s) sent while the drive flag read busy"])
        self.assertEqual((T.reading(bad)["g1"], T.reading(bad)["g2"]), ("NOT READ", "NOT READ"))

    def test_the_decision_line_is_parsed_with_its_flag(self):
        line = ("RLKV-DEC req=cmpl-rlkv000650-0-b63ca950 L=6766 gpu=0 hits=3328 hC=0 hS=13 p_us=404 rC_mbps=0 rS_mbps=17 waitS_ms=177 cut=256 class=probe "
                "tie=0 t_load_ms=0 t_rec_ms=1491 rtt_us=32544 rule_us=3500 devq=0 pf=1 admit_ms=29366")
        m = T._DEC.findall(line)
        self.assertEqual((m[0][0], m[0][4]), ("000650", "probe")); self.assertIn(" devq=0", m[0][5]); self.assertEqual(T.R.cond_of(650), "b")


class TheQueueAndTheRegistration(unittest.TestCase):
    def test_the_rows(self):
        rows = {t["id"]: t for t in json.loads(read("data/task_queue.json"))["tasks"]}
        a, b = rows["T267"], rows["T268"]
        self.assertIn("gated_t267_launch.sh", a["runner"]); self.assertRegex(a["status"], r"^(held|next|running|done)")
        self.assertRegex(b["status"], r"^held"); self.assertIn("after monday's meeting", b["why"])
        for t in (a, b):
            self.assertLessEqual(len(t["status"]), 60)

    def test_the_registration(self):
        s = read("docs/notes/no_probe_busy_drive_2026-11-18.md")
        for w in ("G1", "G2", "HELPS", "NO MEASURABLE GAIN", "HARMS", "NO COST", "COSTS", "NOT READ", "RLKV_SCHED_DEVQ_NOPROBE=1", "+3.35 +- 0.67", "101 probes",
                  "the control, beside the treatment", "Expected, written before the run"):
            self.assertIn(w, s)


if __name__ == "__main__":
    unittest.main()
