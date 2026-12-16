"""T269 (2026-11-18): the dynamic run with T267's fix on the decision-1 arms, Llama-3.1-8B -- experiments/ttft_under_changing_load/run_changing_load_our_arms_llama31.sh,
experiments/ttft_under_changing_load/launch_changing_load_our_arms_llama31.sh, tools/analysis/analyze_changing_load_our_arms_llama31.py, the queue row and the registration; and the Qwen3 / Mistral launchers armed by hand.

Pinned: the runner is T266's with four arms (s x q with the fix, n without) in that order and the banner proved per arm; the launcher is
held on its own GO file, two sessions forward / reverse, nothing after itself; the reader's three bars and the bridge to T266 on made-up
sessions. Must survive its own run: no absence of its own files is pinned."""
import json
import os
import random
import re
import sys
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
import _paths  # noqa: E402,F401 -- every tools/* subfolder on sys.path (12-04)
sys.path.insert(0, os.path.join(REPO, "tests"))
import names_map as NM  # noqa: E402  12-03: the register keeps task-era names
import analyze_changing_load_our_arms_llama31 as F  # noqa: E402


def read(p):
    with open(os.path.join(REPO, p)) as fh:
        return fh.read()


def code(p):
    return "\n".join(l for l in read(p).splitlines() if not l.lstrip().startswith("#"))


class TheRunner(unittest.TestCase):
    c = code("experiments/ttft_under_changing_load/run_changing_load_our_arms_llama31.sh"); donor = code("experiments/ttft_under_changing_load/run_changing_load_three_models.sh")

    def test_four_arms_the_fix_on_the_three_decision_1_arms(self):
        m = re.search(r'^LIST="(.*?)"', self.c, re.M).group(1).split()
        self.assertEqual([x.split("|")[-1] for x in m], ["S", "X", "Q", "N"]); self.assertEqual([x.split("|")[4] for x in m], ["2000"] * 4)
        self.assertIn('NP_ENV="RLKV_SCHED_DEVQ_NOPROBE=1"; ENV_S="$ENV_S $NP_ENV"; ENV_X="$ENV_X $NP_ENV"; ENV_Q="$ENV_Q $NP_ENV"', self.c)
        self.assertNotIn('ENV_N="$ENV_N $NP_ENV"', self.c)
        self.assertIn('case $K in X|Q|S) [ "${NP:-0}" -ge 1 ] && [ "${NPX:-0}" = 0 ] || T260_BAD="$T260_BAD $K(no no-probe banner)";; *) [ "${NP:-0}" = 0 ]', self.c)
        self.assertIn("for K in N X Q S; do", self.c)

    def test_t266s_design_is_unchanged_and_its_own_names(self):
        for w in ('COTENANT_SCHEDULE="q,s,c,b,q,c,s,q,b,q"', "COTENANT_PH=200; COTENANT_MAX_GB=10000; COTENANT_FOOT_GB=100", 'tools/analysis/analyze_changing_load_pilot.py --effect "$ARM"'):
            self.assertIn(w, self.c); self.assertIn(w, self.donor)
        for w in ("LOG=logs/t269_dynamic_fix_${SUFFIX}${PHASE}_chain.log", "--unit=rlkv-t269-${ARM}", "logs/T269_HOLD", "=== T269 COMPLETE"):
            self.assertIn(w, self.c)
        self.assertNotIn("logs/T267_HOLD", self.c); self.assertNotIn("logs/T262_HOLD", self.c)


class TheLaunchers(unittest.TestCase):
    c = code("experiments/ttft_under_changing_load/launch_changing_load_our_arms_llama31.sh")

    def test_held_two_sessions_nothing_after(self):
        self.assertIn("[ -f logs/T269_GO ] || touch logs/T269_HOLD", self.c); self.assertIn("RUNNER=experiments/ttft_under_changing_load/run_changing_load_our_arms_llama31.sh", self.c)
        self.assertIn("SESSIONS_STR=${RLKV_T269_SESSIONS:-llama31 dx1 forward|llama31 dx2 reverse}", self.c); self.assertIn("for K in s x q n; do", self.c)
        self.assertIn("=== T269 FINISHED", self.c); self.assertNotIn("logs/T267_GO", self.c)
        tail = self.c[self.c.index('say "the reading: tools/analysis/analyze_changing_load_our_arms_llama31.py"'):]
        self.assertNotRegex(tail, r"bash scripts/|touch logs/T2\d\d_GO|rm -f logs/T2\d\d_HOLD")

    def test_qwen3_and_mistral_can_be_armed_after_their_predecessor_ended(self):
        for p in ("experiments/ttft_under_changing_load/launch_changing_load_qwen3.sh", "experiments/ttft_under_changing_load/launch_changing_load_mistral.sh"):
            c = code(p)
            self.assertIn('until [ "$(marks)" -ge 1 ]; do sleep 60; done', c); self.assertNotIn('-gt "$N0" ]; do sleep 60', c)
            self.assertRegex(c, r"no engine, no runner and no probe for two minutes")   # the quiet check is the guard


def fake(means, seed, noise=0.5):
    rng = random.Random(seed); s = {}
    for k, (busy, other) in means.items():
        by = {i: (busy if F.T.BUSY(i) else other) + rng.gauss(0, noise) for i in range(2000)}
        s[k] = {"arm": "lm_z%dv%s" % (seed, k), "by": by, "whole": sum(by.values()) / 2000, "cond": {c: 1.0 for c in "qscb"}, "bad": []}
    return s


GOOD = {"s": (28.9, 14.5), "x": (30.0, 16.0), "q": (31.0, 15.0), "n": (28.9, 21.2)}


class TheReader(unittest.TestCase):
    def test_the_registered_sessions(self):
        self.assertEqual((F.SESSIONS, F.ORDERS, F.OLD, F.KINDS), (("lm_dx1", "lm_dx2"), ("forward", "reverse"), ("lm_dw1", "lm_dw2"), ("s", "x", "q", "n")))

    def test_follows_holds_level(self):
        r = F.reading([fake(GOOD, 1), fake(GOOD, 2)])
        self.assertEqual((r["f1"], r["f2"], r["f3"], r["best"]), ("FOLLOWS", "HOLDS", "LEVEL", "q"))

    def test_still_behind_where_the_ssd_is_busy(self):
        m = dict(GOOD, s=(31.5, 14.5))
        r = F.reading([fake(m, 1), fake(m, 2)])
        self.assertEqual((r["f1"], r["f3"]), ("FOLLOWS", "STILL BEHIND"))

    def test_behind_and_loses(self):
        m = dict(GOOD, s=(40.0, 22.0), x=(40.0, 23.0))
        r = F.reading([fake(m, 1), fake(m, 2)])
        self.assertEqual((r["f1"], r["f2"]), ("BEHIND", "LOSES"))

    def test_running_and_not_read(self):
        self.assertEqual(F.reading([fake(GOOD, 1)])["f1"], "RUNNING")
        bad = fake(GOOD, 2); bad["x"]["bad"] = ["2 probe(s) sent while the drive flag read busy"]
        self.assertEqual(F.reading([fake(GOOD, 1), bad])["f1"], "NOT READ")

    def test_the_bridge(self):
        new = [{"n": {"whole": 24.3}}, {"n": {"whole": 24.5}}]; old = [{"n": {"whole": 24.26}}, {"n": {"whole": 24.19}}]
        d, allow, ok = F.bridge(new, old)
        self.assertAlmostEqual(d, 0.175, places=3); self.assertAlmostEqual(allow, 0.64, places=2); self.assertTrue(ok)
        self.assertFalse(F.bridge([{"n": {"whole": 26.0}}, {"n": {"whole": 26.2}}], old)[2])
        self.assertIsNone(F.bridge(new, old[:1]))


class TheQueueAndTheRegistration(unittest.TestCase):
    def test_the_row(self):
        row = {t["id"]: t for t in json.loads(read("data/task_queue.json"))["tasks"]}["T269"]
        self.assertTrue(NM.names(row["runner"], "launch_changing_load_our_arms_llama31.sh"), row["runner"]); self.assertLessEqual(len(row["status"]), 60); self.assertRegex(row["status"], r"^(held|next|running|done)")

    def test_the_registration(self):
        s = read("docs/notes/changing_load_our_arms_llama31_2026-11-18.md")
        for w in ("F1", "F2", "F3", "FOLLOWS", "HOLDS", "LEVEL", "STILL BEHIND", "NOT READ", "The bridge", "yes, proceed that way", "before T267's result", "lm_dx1 forward"):
            self.assertIn(w, s)


class AnotherTierDrive(unittest.TestCase):
    """12-16: the per-drive numbers are passed in, never edited, and the quiet read rate has a short mode of its own."""
    REPO_ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

    def test_every_runner_takes_the_busy_latency_and_the_quiet_rate_from_the_environment(self):
        import glob
        n = 0
        for f in glob.glob(os.path.join(self.REPO_, "experiments", "*", "run_*.sh")):
            t = open(f).read()
            if "RLKV_SCHED_DEVQ_LAT_MS=" not in t:
                continue
            n += 1
            self.assertIn('DEVQ_RS="${RLKV_T262_DEVQ_RS:-$DEVQ_RS}"; DEVQ_LAT="${RLKV_T262_DEVQ_LAT_MS:-5}"', t, f)
            self.assertIn("RLKV_SCHED_DEVQ_LAT_MS=$DEVQ_LAT ", t, f)
            self.assertIn('SCHED DEVICE QUIET PRICING ACTIVE dev=$TIER_DEV lat_ms=$DEVQ_LAT ")', t, f)
            self.assertNotIn("DEVQ_LAT_MS=5 ", t, f)
        self.assertGreaterEqual(n, 6)

    def test_the_quiet_rate_mode_is_one_short_arm_without_another_job_and_never_the_default(self):
        t = open(os.path.join(self.REPO_, "experiments", "ttft_under_changing_load", "run_changing_load_our_arms_llama31.sh")).read()
        self.assertIn("QRO=${RLKV_QUIET_RATE_ONLY:-0}", t)
        self.assertIn('[ "$QRO" = 1 ] && { COTENANT_SCHEDULE="q"; SCHED_WANT="q"; }', t)
        self.assertIn('[ "$QRO" = 1 ] && LIST="${LMP}${P}x_s16b4|4|stoch_a_w16|${WL}|280|X"', t)
        self.assertIn('--offc "$ARM"', t)
        self.assertLess(t.index('if [ "$QRO" = 1 ]; then'), t.index('say "analysis (the registration is printed before any number)"'))


if __name__ == "__main__":
    unittest.main()
