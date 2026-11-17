"""T262 (step 15; built 2026-11-16, NOT QUEUED): one run whose load changes on three models -- scripts/t262_dynamic_three_models.sh,
scripts/gated_t262_launch.sh, tools/t262_analysis.py and the draft registration. Pinned: T263's schedule, arms and switches unchanged;
the model as a phase with T244's / T246's lines, workloads and letters; per-model constants, overridable for another SSD; nine
sessions with unused names, forward / reverse / forward a model; the launcher held on logs/T262_GO and starting nothing after itself;
the pooled reader. Must survive its own run: no absence of its own files is pinned."""
import json
import os
import re
import sys
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
import t262_analysis as R  # noqa: E402


def read(p):
    with open(os.path.join(REPO, p)) as fh:
        return fh.read()


def code(p):
    return "\n".join(l for l in read(p).splitlines() if not l.lstrip().startswith("#"))


class TheRunner(unittest.TestCase):
    s = read("scripts/t262_dynamic_three_models.sh"); c = code("scripts/t262_dynamic_three_models.sh"); pilot = code("scripts/t263_dynamic_llama31.sh")

    def test_the_pilots_design_is_unchanged(self):
        for w in ('COTENANT_SCHEDULE="q,s,c,b,q,c,s,q,b,q"', "COTENANT_PH=200; COTENANT_MAX_GB=430; COTENANT_FOOT_GB=100",
                  'ENV_S="$ENV_S $FAST_ENV $DEVQ_ENV RLKV_PREFETCH_RR_DEVQ=1"; ENV_Q="$ENV_Q $FAST_ENV $DEVQ_ENV"', 'tools/t263_analysis.py --effect "$ARM"'):
            self.assertIn(w, self.c); self.assertIn(w, self.pilot)
        self.assertEqual(re.search(r'^LIST="(.*?)"', self.c, re.M).group(1), re.search(r'^LIST="(.*?)"', self.pilot, re.M).group(1))

    def test_three_models_with_their_own_lines(self):
        self.assertIn('case "$PHASE" in llama31|qwen3|mistral) ;;', self.c)
        donor = read("scripts/t246_heavy_writer_mistral.sh")
        for start in ("phase_qwen3()", "phase_mistral()", 'case "$PHASE" in llama) P=l; WL=hiloc4800L;;'):
            line = [l for l in donor.splitlines() if l.startswith(start)][0]
            self.assertIn(line, self.s, start)
        self.assertIn("llama31) WL_CHECK=hiloc4800T3L;; qwen3) WL_CHECK=hiloc4800;; mistral) WL_CHECK=hiloc4800MiL;;", self.c)

    def test_per_model_constants_and_the_override(self):
        self.assertIn('llama31) OFF_C="RLKV_SCHED_OFFLINE_P_US=243 RLKV_SCHED_OFFLINE_RS_MBPS=2198"; DEVQ_RS=2198;;', self.c)
        self.assertIn('qwen3) OFF_C="RLKV_SCHED_OFFLINE_P_US=267 RLKV_SCHED_OFFLINE_RS_MBPS=1376"; DEVQ_RS=1376;;', self.c)   # 11-17: as T245 d3 ran
        self.assertIn('mistral) OFF_C="RLKV_SCHED_OFFLINE_P_US=267 RLKV_SCHED_OFFLINE_RS_MBPS=2182"; DEVQ_RS=2182;;', self.c)   # as T246 ran
        self.assertNotIn("RS_MBPS=291", self.c)   # the 11-16 draft's value: below Qwen3's break-even, a quiet drive would never load

    def test_every_models_quiet_rate_is_above_its_break_even(self):
        kb = {"llama31": 128, "qwen3": 144, "mistral": 128}
        for ph, p_us, rs in re.findall(r'(\w+)\) OFF_C="RLKV_SCHED_OFFLINE_P_US=(\d+) RLKV_SCHED_OFFLINE_RS_MBPS=(\d+)"; DEVQ_RS=\d+', self.c):
            self.assertGreater(int(rs), 2 * kb[ph] * 1024 / int(p_us) * 1e6 / 2 ** 20, ph)
        self.assertIn('OFF_C="${RLKV_T262_OFF_C:-$OFF_C}"; DEVQ_RS="${RLKV_T262_DEVQ_RS:-$DEVQ_RS}"', self.c)
        self.assertIn("RLKV_SCHED_DEVQ_RS_MBPS=$DEVQ_RS", self.c); self.assertNotIn("RLKV_SCHED_DEVQ_RS_MBPS=2198", self.c)

    def test_own_names(self):
        for w in ("LOG=logs/t262_dynamic_${SUFFIX}${PHASE}_chain.log", "--unit=rlkv-t262-${ARM}", "logs/T262_HOLD", "=== T262 COMPLETE"):
            self.assertIn(w, self.c)
        self.assertNotIn("logs/T263_HOLD", self.c)


class TheLaunchers(unittest.TestCase):
    q = code("scripts/gated_t262_launch.sh"); m = code("scripts/gated_t265_launch.sh")

    def test_a_model_a_launcher_forward_reverse_forward(self):
        for c, var, model, key in ((self.q, "RLKV_T262_SESSIONS", "qwen3", "qwen3"), (self.m, "RLKV_T265_SESSIONS", "mistral", "mistral")):
            ss = re.search(r"SESSIONS_STR=\$\{" + var + r":-(.*?)\}", c).group(1).split("|")
            self.assertEqual([x.split()[0] for x in ss], [model] * 3)
            self.assertEqual([x.split()[2] for x in ss], ["forward", "reverse", "forward"])
            self.assertEqual(tuple("lm_" + x.split()[1] for x in ss), R.MODELS[key][2])
            self.assertIn("RUNNER=scripts/t262_dynamic_three_models.sh", c)

    def test_held_in_a_chain_and_nothing_after(self):
        self.assertIn("[ -f logs/T262_GO ] || touch logs/T262_HOLD", self.q); self.assertIn("PRED=T264; PREDLOG=logs/t264_launch.log", self.q)
        self.assertIn("[ -f logs/T265_GO ] || touch logs/T265_HOLD", self.m); self.assertIn("PRED=T262; PREDLOG=logs/t262_launch.log", self.m)
        self.assertIn("[ -f logs/T265_HOLD ] || [ -f logs/T262_HOLD ]", self.m)   # the runner's own hold (another user's work)
        self.assertIn("LOG=$MAIN/logs/t265_launch.log", self.m); self.assertIn("=== T265 FINISHED", self.m); self.assertNotIn("logs/T262_GO", self.m)
        for c in (self.q, self.m):
            tail = c[c.index('say "the reading: tools/t262_analysis.py"'):]
            self.assertNotRegex(tail, r"bash scripts/|touch logs/T2\d\d_GO|rm -f logs/T2\d\d_HOLD")


class TheReader(unittest.TestCase):
    def test_models_letters_and_sessions(self):
        self.assertEqual({k: v[1] for k, v in R.MODELS.items()}, {"llama31": "v", "qwen3": "w", "mistral": "m"})
        self.assertEqual(sum(len(v[2]) for v in R.MODELS.values()), 9)
        self.assertEqual(R.MODELS["llama31"][2], ("lm_d1", "lm_dy2", "lm_dy3"))   # T263 + T264: not run again

    def test_the_pooled_pair(self):
        mk = lambda d: {"s": {"by": {i: 2.0 + d for i in range(2000)}}, "h": {"by": {i: 2.0 for i in range(2000)}}}  # noqa: E731
        m, se = R.pooled_pair([mk(0.2), mk(0.4), mk(0.6)], "s", "h")
        self.assertAlmostEqual(m, 0.4); self.assertGreater(se, 0.0)
        self.assertIsNone(R.pooled_pair([{}, {}], "s", "h"))
        self.assertAlmostEqual(R.pooled_pair([mk(1.0)], "s", "h", lambda i: R.R.cond_of(i) == "s")[0], 1.0)


class TheRegistrationAndTheQueue(unittest.TestCase):
    def test_the_registration(self):
        s = read("docs/notes/t262_dynamic_per_model_2026-11-17.md")
        for w in ("NOT QUEUED", "D1", "D2", "FOLLOWS", "HOLDS", "another SSD", "lm_dn4", "lm_dn7", "267 / 1,376", "267 / 2,182", "per-model check"):
            self.assertIn(w, s)

    def test_a_row_a_model_held(self):
        rows = {t["id"]: t for t in json.loads(read("data/task_queue.json"))["tasks"]}
        for tid, launcher in (("T262", "gated_t262_launch.sh"), ("T265", "gated_t265_launch.sh")):
            self.assertIn(launcher, rows[tid]["runner"]); self.assertLessEqual(len(rows[tid]["status"]), 60)
            self.assertRegex(rows[tid]["status"], r"^(held|next|running|done)")


if __name__ == "__main__":
    unittest.main()
