"""tools/t118_analysis.py -- the first run of the scheduler-side rule, read by V split by decision class.

Pinned, and why: the registration prints first; the criterion is per request, by id, against the SAME request in the control
(the workload is deterministic per id), so a rule that is right on every request it touches and wrong in the aggregate -- the
T68 shape -- reads NOT MET on (b) while (a) may still say MET; the join takes the first row per id and compares only ids in
both feeds and in the decision log; a control that decided, a worker that decided under the rule, a rule arm without the
workers' measure mode, and a degenerate join are each INVALID by name; a slow decision or a p outside T114's range fails (c);
a zero CPU counter fails (d).
"""
import io
import json
import os
import sys
import tempfile
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
import t118_analysis as A  # noqa: E402

HIT = "Reqid: cmpl-rlkv%06d-0-ab, Total tokens 4800, Inference Engine computed tokens: 0, LMCache hit tokens: 3328\n"
DEC = ("RLKV-DEC req=cmpl-rlkv%06d-0-ab L=4800 gpu=0 hits=3328 hC=0 hS=13 p_us=%d rC_mbps=20000 rS_mbps=1200 waitS_ms=%d "
       "cut=%d class=%s tie=%d t_load_ms=%d t_rec_ms=1135 rtt_us=%d rule_us=%d\n")


class Tree:
    def __init__(self, tmp):
        self.tmp = tmp
        for d in ("results/prefetch_ceiling", "logs"):
            os.makedirs(os.path.join(tmp, d), exist_ok=True)

    def arm(self, name, ttfts, *, rule=False, measure=None, classes=None, p_us=380, worker_dec=0, k=None, cpu_reads=500,
            rtt_us=3000, rule_us=800, banked=True, feed_ids=None, timers=True, control_decides=0):
        n = len(ttfts)
        mean = sum(ttfts) / n; s = sorted(ttfts)
        if banked:
            with open(os.path.join(self.tmp, "results", "prefetch_ceiling", name + ".json"), "w") as fh:
                json.dump({"summary": {"n_ok": n, "ttft_mean": mean, "ttft_p50": s[n // 2], "ttft_p95": s[int(0.95 * n)]}}, fh)
        lines = []
        if timers:
            lines.append("RLKV: TERM TIMERS ACTIVE -- x\n")
        measure = rule if measure is None else measure
        if rule:
            lines.append("RLKV: SCHED RULE ACTIVE -- x\n")
        if measure:
            lines.append("RLKV: LMCACHE MEASURE MODE ACTIVE (x)\n")
        for i in range(n):
            lines.append(HIT % i)
            if rule and classes:
                cls = classes[i]
                cut = {"recompute": 0, "cpu": 0, "all": 3328}[cls]
                lines.append(DEC % (i, p_us, 5000 if cls == "recompute" else 50, cut, cls, 0, 5400 if cls == "recompute" else 120, rtt_us, rule_us))
        if k is not None:
            lines.append("Creating LMCacheEngine with config: {'min_retrieve_tokens': %d}\n" % k)
        dec = sum(1 for c in (classes or []) if c) if rule else control_decides
        rec = sum(1 for c in (classes or []) if c == "recompute"); cpu = sum(1 for c in (classes or []) if c == "cpu")
        lines.append(f"RLKV-SCHED sched_decisions={dec} sched_recompute={rec} sched_cut_cpu={cpu} sched_load_all={dec - rec - cpu} sched_tie=3 "
                     f"sched_split_missing=2 sched_p_us={p_us} sched_p_step_us=100 sched_rule_us_max={rule_us} sched_rtt_us_max={rtt_us} sched_b_used=4\n")
        lines.append(f"(Worker_TP0 pid=1) gate stats: reads=100 gate_mode=measure wait_decisions={worker_dec} wait_fin_samples=40 term_cpu_reads={cpu_reads} term_lookup_calls=900\n")
        with open(os.path.join(self.tmp, "logs", f"serve_lmcache_{name}.log"), "w") as fh:
            fh.write("".join(lines))
        with open(os.path.join(self.tmp, "logs", f"ttft_feed_{name}.jsonl"), "w") as fh:
            ids = range(n) if feed_ids is None else feed_ids
            for i in ids:
                fh.write('{"rid": "rlkv%06d", "ttft": %f}\n' % (i, ttfts[i]))
                if i % 3 == 0:
                    fh.write('{"rid": "rlkv%06d", "ttft": 99.0}\n' % i)          # a repeated id: the FIRST row must win


def session(tree, rule_acted_gain=2.0, rule_unacted_loss=0.03, n=60):
    """Control K at 8.0 s; the rule acts (recompute) on the first 10 requests and wins `rule_acted_gain` each, and leaves the
    other 50 as loads that each lose `rule_unacted_loss` -- the T68 shape when the loss is large."""
    A.ROOT = tree.tmp
    for load in A.LOADS:
        base = 8.0 if load == "s8b4" else 40.0
        tree.arm(f"lm_z1l0_{load}", [base + 0.3] * n)
        tree.arm(f"lm_z1lk_{load}", [base] * n, k=4096)
        classes = ["recompute"] * 10 + ["all"] * (n - 10)
        ttfts = [base - rule_acted_gain] * 10 + [base + rule_unacted_loss] * (n - 10)
        tree.arm(f"lm_z1lz_{load}", ttfts, rule=True, classes=classes)
    return {f"{f}_{l}": A.read_arm(f"lm_z1{f}_{l}") for f, _ in A.FAMILY["llama"] for l in A.LOADS}


class Verdicts(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory(); self.addCleanup(self.tmpdir.cleanup)
        self.tree = Tree(self.tmpdir.name); self.addCleanup(setattr, A, "ROOT", REPO)

    def test_a_rule_that_wins_where_it_acts_and_costs_little_elsewhere_meets_a_and_b(self):
        rows = session(self.tree)
        self.assertEqual(A.validity(rows)[0], "VALID", A.validity(rows))
        v = {l: (s, d) for l, s, d in A.predictions(rows, "llama")}
        self.assertEqual(v["a"][0], "MET", v["a"])
        self.assertEqual(v["b"][0], "MET", v["b"])
        self.assertIn("gain on acted +20.0 s over 10 req", v["b"][1])
        self.assertIn("loss on unacted +1.5 s over 50 req", v["b"][1])
        self.assertEqual(v["c"][0], "MET", v["c"]); self.assertEqual(v["d"][0], "MET", v["d"])

    def test_the_t68_shape_fails_b_while_the_mean_can_still_pass_a(self):
        """Right on every request it touched, wrong in the aggregate: 10 wins of 2 s against 50 losses of 0.5 s."""
        rows = session(self.tree, rule_acted_gain=2.0, rule_unacted_loss=0.5)
        v = {l: (s, d) for l, s, d in A.predictions(rows, "llama")}
        self.assertEqual(v["b"][0], "NOT MET", v["b"])
        self.assertIn("loss on unacted +25.0 s over 50 req", v["b"][1])
        self.assertEqual(v["a"][0], "MET", "the mean is +83 ms: within the band, which is exactly why the mean alone misleads")

    def test_the_join_takes_the_first_row_per_id_and_only_ids_in_both_feeds(self):
        rows = session(self.tree)
        rl, ct = rows["lz_s8b4"], rows["lk_s8b4"]
        self.assertEqual(len(rl["feed"]), 60); self.assertTrue(all(v < 90 for v in rl["feed"].values()), "the 99.0 repeats must not win")
        ct["feed"].pop("rlkv000005")
        g = A.split_v(rl, ct)
        self.assertEqual(sum(len(v) for v in g.values()), 59)

    def test_a_slow_decision_or_a_p_outside_t114s_range_fails_c(self):
        rows = session(self.tree)
        rows["lz_s32b4"]["sched"]["rule_us_max"] = 12_000
        self.assertEqual({l: s for l, s, d in A.predictions(rows, "llama")}["c"], "NOT MET")
        rows = session(self.tree); rows["lz_s8b4"]["sched"]["p_us"] = 600
        self.assertEqual({l: s for l, s, d in A.predictions(rows, "llama")}["c"], "NOT MET")

    def test_a_dead_cpu_counter_fails_d(self):
        rows = session(self.tree); rows["l0_s8b4"]["cpu_reads"] = 0
        self.assertEqual({l: s for l, s, d in A.predictions(rows, "llama")}["d"], "NOT MET")


class Validity(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory(); self.addCleanup(self.tmpdir.cleanup)
        self.tree = Tree(self.tmpdir.name); self.addCleanup(setattr, A, "ROOT", REPO)

    def test_each_refusal_names_its_arm_and_reason(self):
        rows = session(self.tree)
        cases = {
            "control and the rule acted": lambda: rows["lk_s8b4"].update(rule_on=True),
            "the WORKER decided": lambda: rows["lz_s8b4"].update(worker_decisions=7),
            "not in measure mode": lambda: rows["lz_s32b4"].update(measure_on=False),
            "sched_decisions=0": lambda: rows["lz_s8b4"]["sched"].update(decisions=0),
            "split missing": lambda: rows["lz_s8b4"]["sched"].update(split_missing=50),
            "K arm reads min_retrieve_tokens=0": lambda: rows["lk_s32b4"].update(min_retrieve=0),
            "the join degenerated": lambda: rows["l0_s8b4"].update(feed={f"rlkv{i:06d}": 1.0 for i in range(30)}),
            "not banked": lambda: rows["l0_s32b4"].update(banked=False),
        }
        for reason, mutate in cases.items():
            with self.subTest(reason=reason):
                rows = session(Tree(tempfile.mkdtemp()))
                mutate()
                v, why = A.validity(rows)
                self.assertEqual(v, "INVALID", reason); self.assertIn(reason, why)


class TheValidityBand(unittest.TestCase):
    """10-03 (T139): the effect gate's floor is 100 us/token since 10-01; T118's sessions were judged at 150. The band is an
    option so a later task's reader agrees with the gate that judged its arms, and T118's default does not move."""

    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory(); self.addCleanup(self.tmpdir.cleanup)
        self.tree = Tree(self.tmpdir.name); self.addCleanup(setattr, A, "ROOT", REPO)

    def test_a_price_between_the_two_floors_is_invalid_at_150_and_valid_at_100(self):
        rows = session(self.tree)
        rows["lz_s8b4"]["sched"].update(p_us=130)
        v, why = A.validity(rows)
        self.assertEqual(v, "INVALID"); self.assertIn("outside 150-700", why)
        self.assertEqual(A.validity(rows, (100, 700))[0], "VALID")
        rows["lz_s8b4"]["sched"].update(p_us=90)
        v, why = A.validity(rows, (100, 700))
        self.assertEqual(v, "INVALID"); self.assertIn("outside 100-700", why)

    def test_the_default_on_the_command_line_is_t118s(self):
        with open(os.path.join(REPO, "tools", "t118_analysis.py")) as fh:
            src = fh.read()
        self.assertIn('ap.add_argument("--p-floor", type=int, default=150', src)
        self.assertIn('ap.add_argument("--p-ceil", type=int, default=700', src)
        self.assertIn("validity(rows, (a.p_floor, a.p_ceil))", src)

    def test_a_price_above_700_is_invalid_at_t118s_ceiling_and_valid_at_the_gates_since_10_04(self):
        """10-04 (user's go): T97's production-shaped trace reads 620-760; the gate's ceiling is 1,000 and T97 passes --p-ceil 1000."""
        rows = session(self.tree)
        rows["lz_s8b4"]["sched"].update(p_us=759)
        v, why = A.validity(rows, (100, 700))
        self.assertEqual(v, "INVALID"); self.assertIn("outside 100-700", why)
        self.assertEqual(A.validity(rows, (100, 1000))[0], "VALID")
        rows["lz_s8b4"]["sched"].update(p_us=2346)
        self.assertEqual(A.validity(rows, (100, 1000))[0], "INVALID")


class TheOutput(unittest.TestCase):
    def test_the_registration_prints_first_and_names_the_criterion(self):
        tmp = tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        A.ROOT = tmp.name; self.addCleanup(setattr, A, "ROOT", REPO); Tree(tmp.name)
        buf = io.StringIO(); real = sys.stdout; sys.stdout = buf
        try:
            A.main(["lm_z1", "--phase", "llama"])
        finally:
            sys.stdout = real
        out = buf.getvalue()
        self.assertLess(out.index("REGISTERED PREDICTIONS"), out.index("not banked"))
        self.assertIn("V SPLIT BY DECISION CLASS", out); self.assertIn("never the mean alone", out)


if __name__ == "__main__":
    unittest.main()


class TheDecisionLineCarriesAProcessPrefix(unittest.TestCase):
    """09-25, T118's first session: every RLKV-DEC line in the serve log reads "(EngineCore pid=N) RLKV-DEC ...", so the anchored
    ^RLKV-DEC matched nothing and prediction (b) reported "no per-request join" with 564 decisions on disk."""

    def test_a_prefixed_line_parses_and_joins_by_its_rlkv_id(self):
        line = ("(EngineCore pid=3971572) RLKV-DEC req=cmpl-rlkv000068-0-8aed6e6e L=6773 gpu=0 hits=3328 hC=0 hS=13 p_us=285 rC_mbps=0 "
                "rS_mbps=1817 waitS_ms=589 cut=3328 class=recompute tie=0 t_load_ms=0 t_rec_ms=949 rtt_us=2937 rule_us=575\n")
        d = A.decisions(line)
        self.assertEqual(list(d), ["rlkv000068"])
        self.assertEqual(d["rlkv000068"]["class"], "recompute"); self.assertEqual(d["rlkv000068"]["t_rec_ms"], 949)
        self.assertEqual(A.decisions("RLKV-DEC req=cmpl-rlkv000001-0-x L=1 gpu=0 hits=1 hC=0 hS=1 p_us=1 class=all tie=1 "
                                     "t_load_ms=1 t_rec_ms=1 rtt_us=1 rule_us=1\n")["rlkv000001"]["class"], "all")

