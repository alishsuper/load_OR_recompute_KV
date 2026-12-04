"""T262 (step 15; built 2026-11-16, NOT QUEUED): one run whose load changes on three models -- experiments/ttft_under_changing_load/run_changing_load_three_models.sh,
experiments/ttft_under_changing_load/launch_changing_load_qwen3.sh, tools/analyze_changing_load.py and the draft registration. Pinned: T263's schedule, arms and switches unchanged;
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
import _paths  # noqa: E402,F401 -- every tools/* subfolder on sys.path (12-04)
sys.path.insert(0, os.path.join(REPO, "tests"))
import names_map as NM  # noqa: E402  12-03: the register keeps task-era names
import analyze_changing_load as R  # noqa: E402


_FLAT = __import__("re").compile(r"tools/(?:analysis|cotenants|drive|figures|guards|hooks|run)/")   # 12-04: tools/ in subfolders; archived runners keep the flat paths


def _flat(s):
    return _FLAT.sub("tools/", s)

def read(p):
    q = os.path.join(REPO, p)
    if not os.path.exists(q):                 # 12-03: retired runners moved under outdated_code/, same paths below it
        q = os.path.join(REPO, "outdated_code", p)
    with open(q) as fh:
        return fh.read()


def code(p):
    return _flat("\n".join(l for l in read(p).splitlines() if not l.lstrip().startswith("#")))   # 12-04: flat tools/ paths


class TheRunner(unittest.TestCase):
    s = read("experiments/ttft_under_changing_load/run_changing_load_three_models.sh"); c = code("experiments/ttft_under_changing_load/run_changing_load_three_models.sh"); pilot = code("scripts/t263_dynamic_llama31.sh")

    def test_the_pilots_design_is_unchanged(self):
        for w in ('COTENANT_SCHEDULE="q,s,c,b,q,c,s,q,b,q"',
                  'ENV_S="$ENV_S $FAST_ENV $DEVQ_ENV RLKV_PREFETCH_RR_DEVQ=1"; ENV_Q="$ENV_Q $FAST_ENV $DEVQ_ENV"', 'tools/analyze_changing_load_pilot.py --effect "$ARM"'):
            self.assertIn(w, self.c); self.assertIn(w, self.pilot)
        self.assertEqual(re.search(r'^LIST="(.*?)"', self.c, re.M).group(1), re.search(r'^LIST="(.*?)"', self.pilot, re.M).group(1))

    def test_three_models_with_their_own_lines(self):
        self.assertIn('case "$PHASE" in llama31|qwen3|mistral) ;;', self.c)
        donor = read("scripts/t246_heavy_writer_mistral.sh")
        for start in ("phase_qwen3()", "phase_mistral()", 'case "$PHASE" in llama) P=l; WL=hiloc4800L;;'):
            line = [l for l in donor.splitlines() if l.startswith(start)][0]
            self.assertIn(line, self.s, start)
        self.assertIn("llama31) WL_CHECK=hiloc4800T3L;; qwen3) WL_CHECK=hiloc4800;; mistral) WL_CHECK=hiloc4800MiL;;", self.c)

    def test_the_fix_on_the_decision_1_arms(self):
        """T262-5 (11-19): T267's fix on x q s, proved per arm in the preflight; not on n a h e."""
        self.assertIn('NP_ENV="RLKV_SCHED_DEVQ_NOPROBE=1"; ENV_S="$ENV_S $NP_ENV"; ENV_X="$ENV_X $NP_ENV"; ENV_Q="$ENV_Q $NP_ENV"', self.c)
        self.assertIn('case $K in X|Q|S) [ "${NP:-0}" -ge 1 ] && [ "${NPX:-0}" = 0 ]', self.c)
        for k in ("N", "A", "H", "E"):
            self.assertNotIn(f'ENV_{k}="$ENV_{k} $NP_ENV"', self.c)
        src = read("tools/analysis/analyze_changing_load.py")
        self.assertIn('if np_on != (v["arm"].split("_")[1][-1] in "xqs"):', src); self.assertIn('if phase != "llama31":', src)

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
    q = code("experiments/ttft_under_changing_load/launch_changing_load_qwen3.sh"); m = code("experiments/ttft_under_changing_load/launch_changing_load_mistral.sh")

    def test_a_model_a_launcher_forward_reverse_forward(self):
        for c, var, model, key in ((self.q, "RLKV_T262_SESSIONS", "qwen3", "qwen3"), (self.m, "RLKV_T265_SESSIONS", "mistral", "mistral")):
            ss = re.search(r"SESSIONS_STR=\$\{" + var + r":-(.*?)\}", c).group(1).split("|")
            self.assertEqual([x.split()[0] for x in ss], [model] * 2)                      # 11-19: two sessions (the rule)
            self.assertEqual([x.split()[2] for x in ss], ["forward", "reverse"])
            self.assertEqual(tuple("lm_" + x.split()[1] for x in ss), R.MODELS[key][2][:2])   # the third stays named, run only on a trigger
            self.assertIn("RUNNER=experiments/ttft_under_changing_load/run_changing_load_three_models.sh", c)

    def test_held_in_a_chain_and_nothing_after(self):
        self.assertIn("[ -f logs/T262_GO ] || touch logs/T262_HOLD", self.q); self.assertIn("PRED=T266; PREDLOG=logs/t266_launch.log", self.q)
        self.assertIn("[ -f logs/T265_GO ] || touch logs/T265_HOLD", self.m); self.assertIn("PRED=T262; PREDLOG=logs/t262_launch.log", self.m)
        self.assertIn("[ -f logs/T265_HOLD ] || [ -f logs/T262_HOLD ]", self.m)   # the runner's own hold (another user's work)
        self.assertIn("LOG=$MAIN/logs/t265_launch.log", self.m); self.assertIn("=== T265 FINISHED", self.m); self.assertNotIn("logs/T262_GO", self.m)
        for c in (self.q, self.m):
            tail = c[c.index('say "the reading: tools/analyze_changing_load.py"'):]
            self.assertNotRegex(tail, r"bash scripts/|touch logs/T2\d\d_GO|rm -f logs/T2\d\d_HOLD")


class TheWholePhaseWriter(unittest.TestCase):
    """T262-4 / T266 (11-17): in T263 a writer start stopped at 430 GB, so a slow arm's busy phase outlasted it."""
    c = code("experiments/ttft_under_changing_load/run_changing_load_three_models.sh"); pilot = code("scripts/t263_dynamic_llama31.sh"); l = code("experiments/ttft_under_changing_load/launch_changing_load_llama31.sh")

    def test_no_cap_inside_a_phase_and_nothing_else_moved(self):
        self.assertIn("COTENANT_PH=200; COTENANT_MAX_GB=10000; COTENANT_FOOT_GB=100", self.c)
        self.assertIn('[ "$COTENANT_MAX_GB" = 10000 ]', self.c); self.assertNotIn("COTENANT_MAX_GB=430", self.c)
        self.assertIn("COTENANT_PH=200; COTENANT_MAX_GB=430; COTENANT_FOOT_GB=100", self.pilot)   # the pilot is not rewritten
        self.assertGreater(10000, 5 * 0.95 * 1470)   # the slowest arm's busy phase in T263's rates: ~1,470 s at ~0.91 GB/s

    def test_the_llama_launcher(self):
        ss = re.search(r"SESSIONS_STR=\$\{RLKV_T266_SESSIONS:-(.*?)\}", self.l).group(1).split("|")
        self.assertEqual([x.split() for x in ss], [["llama31", "dw1", "forward"], ["llama31", "dw2", "reverse"], ["llama31", "dw3", "forward"]])
        self.assertEqual(tuple("lm_" + x.split()[1] for x in ss), R.MODELS["llama31"][2])
        self.assertIn("RUNNER=experiments/ttft_under_changing_load/run_changing_load_three_models.sh", self.l); self.assertIn("[ -f logs/T266_GO ] || touch logs/T266_HOLD", self.l)
        self.assertIn("PRED=T264; PREDLOG=logs/t264_launch.log", self.l); self.assertIn('until [ "$(marks)" -ge 1 ]; do sleep 60; done', self.l)
        self.assertIn("=== T266 FINISHED", self.l); self.assertNotIn("logs/T262_GO", self.l)
        tail = self.l[self.l.index('say "the reading: tools/analyze_changing_load.py"'):]
        self.assertNotRegex(tail, r"bash scripts/|touch logs/T2\d\d_GO|rm -f logs/T2\d\d_HOLD")

    def test_the_registration_and_the_row(self):
        s = read("docs/notes/changing_load_llama31_2026-11-17.md")
        for w in ("COTENANT_MAX_GB=10000", "request 1264", "D1", "D2", "FOLLOWS", "HOLDS", "NOT READ", "STOPPED BY ITSELF", "SETTLED", "lm_dw1 forward, lm_dw2 reverse, lm_dw3 forward"):
            self.assertIn(w, s)
        row = {t["id"]: t for t in json.loads(read("data/task_queue.json"))["tasks"]}["T266"]
        self.assertTrue(NM.names(row["runner"], "launch_changing_load_llama31.sh"), row["runner"]); self.assertLessEqual(len(row["status"]), 60)
        self.assertRegex(row["status"], r"^(held|next|running|done)")


class TheReader(unittest.TestCase):
    def test_models_letters_and_sessions(self):
        self.assertEqual({k: v[1] for k, v in R.MODELS.items()}, {"llama31": "v", "qwen3": "w", "mistral": "m"})
        self.assertEqual(sum(len(v[2]) for v in R.MODELS.values()), 9)
        self.assertEqual(R.MODELS["llama31"][2], ("lm_dw1", "lm_dw2", "lm_dw3"))   # T266; the pilot (lm_d1, the capped writer) is read apart

    def test_an_arm_whose_writer_stopped_by_itself_is_not_read(self):
        import tempfile
        d = tempfile.mkdtemp(prefix="t266_"); os.makedirs(os.path.join(d, "logs")); os.makedirs(os.path.join(d, "results", "prefetch_ceiling"))
        arm = "lm_zzvn_s16b4"
        with open(os.path.join(d, "results", "prefetch_ceiling", arm + ".json"), "w") as fh:
            json.dump({"results": [{"index": i, "ttft": 1.0} for i in range(2000)]}, fh)
        with open(os.path.join(d, "logs", "cotenant_" + arm + ".log"), "w") as fh:
            fh.write("05:00:00 WRITER STOPPED BY ITSELF at feed 1264 phase 6 after 471 s (its cap) -- not restarted in this phase\n")
        s = R.one_session("llama31", "lm_zz", d)
        self.assertIn("the writer stopped by itself inside a phase (its cap)", s["n"]["bad"])

    def test_a_third_session_only_on_a_technical_trigger(self):
        import random
        def mk(seed, shift=0.0, bad=()):
            rng = random.Random(seed)
            return {k: {"arm": "lm_z%dv%s" % (seed, k), "whole": w, "by": {i: w + (shift if k == "s" else 0.0) + rng.gauss(0, 0.5) for i in range(2000)},
                        "cond": {c: w for c in "qscb"}, "bad": list(bad)} for k, w in dict(s=20.0, q=21.0, x=21.5, n=24.0, h=25.0, a=26.0, e=27.0).items()}
        self.assertEqual(R.two_sound([mk(1), mk(2)]), (True, []))
        ok, why = R.two_sound([mk(1), mk(2, shift=3.0)])             # the sessions differ by more than their noise
        self.assertFalse(ok); self.assertIn("differs between the sessions", why[0])
        self.assertTrue(R.two_sound([mk(1, shift=3.0), mk(2, shift=3.0)])[0])   # s BEHIND in both: no technical trigger -- who won is not one
        self.assertFalse(R.two_sound([mk(1), mk(2, bad=["the writer stopped by itself inside a phase (its cap)"])])[0])
        self.assertFalse(R.two_sound([mk(1), mk(2)], ["lm_zvh: the drive throttled (40 s T1, 0 s T2)"])[0])
        self.assertFalse(R.two_sound([mk(1)])[0])                    # one session is not two

    def test_throttle_seconds_are_read_from_the_chain_log(self):
        import tempfile
        d = tempfile.mkdtemp(prefix="t266_th_"); os.makedirs(os.path.join(d, "logs"))
        with open(os.path.join(d, "logs", "t262_dynamic_zzllama31_chain.log"), "w") as fh:
            fh.write("17:00:00 === lm_zzvs_s16b4 START (lmcache 0.5.4, thermal_before: t1=406 t2=0 cached_kB=1) ===\n"
                     "18:00:00 lm_zzvs_s16b4 client exit 0 (cached_kB=1 thermal_after: t1=406 t2=0)\n"
                     "18:30:00 === lm_zzvh_s16b4 START (lmcache 0.5.4, thermal_before: t1=406 t2=0 cached_kB=1) ===\n"
                     "20:30:00 lm_zzvh_s16b4 client exit 0 (cached_kB=1 thermal_after: t1=451 t2=0)\n")
        self.assertEqual(R.throttled("lm_zz", "llama31", d), ["lm_zzvh_s16b4: the drive throttled (45 s T1, 0 s T2)"])

    def test_settled_leaves_out_the_first_25_after_each_change(self):
        self.assertTrue(R.SETTLED(0)); self.assertTrue(R.SETTLED(199)); self.assertFalse(R.SETTLED(200)); self.assertFalse(R.SETTLED(224))
        self.assertTrue(R.SETTLED(225)); self.assertFalse(R.SETTLED(1400))

    def test_the_pooled_pair(self):
        mk = lambda d: {"s": {"by": {i: 2.0 + d for i in range(2000)}}, "h": {"by": {i: 2.0 for i in range(2000)}}}  # noqa: E731
        m, se = R.pooled_pair([mk(0.2), mk(0.4), mk(0.6)], "s", "h")
        self.assertAlmostEqual(m, 0.4); self.assertGreater(se, 0.0)
        self.assertIsNone(R.pooled_pair([{}, {}], "s", "h"))
        self.assertAlmostEqual(R.pooled_pair([mk(1.0)], "s", "h", lambda i: R.R.cond_of(i) == "s")[0], 1.0)


class TheRegistrationAndTheQueue(unittest.TestCase):
    def test_the_registration(self):
        s = read("docs/notes/changing_load_three_models_2026-11-17.md")
        for w in ("NOT QUEUED", "D1", "D2", "FOLLOWS", "HOLDS", "another SSD", "lm_dn4", "lm_dn7", "267 / 1,376", "267 / 2,182", "per-model check"):
            self.assertIn(w, s)

    def test_a_row_a_model_held(self):
        rows = {t["id"]: t for t in json.loads(read("data/task_queue.json"))["tasks"]}
        for tid, launcher in (("T262", "launch_changing_load_qwen3.sh"), ("T265", "launch_changing_load_mistral.sh")):
            self.assertTrue(NM.names(rows[tid]["runner"], launcher), rows[tid]["runner"]); self.assertLessEqual(len(rows[tid]["status"]), 60)
            self.assertRegex(rows[tid]["status"], r"^(held|next|running|done)")


if __name__ == "__main__":
    unittest.main()
