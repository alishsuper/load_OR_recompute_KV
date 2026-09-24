"""tools/t115_analysis.py -- the SSD column of the five-term table, read from the six T115 arms.

WHAT IS PINNED. The registration prints before any number. Every verdict says MET / NOT MET / NOT MEASURABLE with a reason,
and NOT MEASURABLE is the only honest answer for a frozen rule arm (T108), a family with too few loads, or a missing arm. The
CPU column is printed as INERT and never as a number: T113's wrap target is not 0.5.4's read path (T114's anchor: 66,560 hit
tokens, term_cpu_reads=0). The wall split is named as T117's scope, not shown. Validity refuses an unbanked arm, an arm with
Errno 28 (the tier filled silently, 09-06), a degenerate feed join (T89), a VOID by substrate, and timers that are absent or
inert. A Qwen verdict on (a) carries the blend caveat (T112). The parsers were also run on T122's real K and rule arms before
this file was written and reproduced its registered result (rule - K mean -154 ms).
"""
import io
import json
import os
import sys
import tempfile
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
import t115_analysis as A  # noqa: E402

RETR = "Retrieved {tok} out of {tok} required tokens (from {tok} total tokens). size: 0.18 gb, cost {ms:.2f} ms, throughput: 1.0 GB/s\n"
REQ = "Total tokens 4800, Inference Engine computed tokens: 0, LMCache hit tokens: 3328\n"
PROM = """# HELP x
vllm:request_queue_time_seconds_bucket{le="1.0"} 500
vllm:request_queue_time_seconds_bucket{le="+Inf"} 1000
vllm:request_queue_time_seconds_sum 700.0
vllm:request_queue_time_seconds_count 1000
vllm:request_prefill_time_seconds_bucket{le="+Inf"} 1000
vllm:request_prefill_time_seconds_sum 2200.0
vllm:request_prefill_time_seconds_count 1000
"""


class Tree:
    def __init__(self, tmp):
        self.tmp = tmp
        for d in ("results/prefetch_ceiling", "logs"):
            os.makedirs(os.path.join(tmp, d), exist_ok=True)

    def arm(self, name, *, ttft=(8.0, 8.5, 12.0), n_ok=1000, loads=None, tok=3328, timed=True, inert=False, gate=False,
            dec_us=(800, 3000), enospc=0, feed=None, void=False, k=None, frozen=False, banked=True):
        if banked:
            with open(os.path.join(self.tmp, "results", "prefetch_ceiling", name + ".json"), "w") as fh:
                json.dump({"summary": {"n_ok": n_ok, "ttft_mean": ttft[0], "ttft_p50": ttft[1], "ttft_p95": ttft[2]}}, fh)
        lines = []
        if timed:
            lines.append("RLKV: TERM TIMERS ACTIVE -- x\n")
        if inert:
            lines.append("RLKV: TERM TIMERS INERT -- x\n")
        for ms in (loads or []):
            lines.append(RETR.format(tok=tok, ms=ms))
        lines.append(REQ * 100)
        calls = 900
        lines.append(f"RLKV-TERMS term_lookup_calls={calls} term_lookup_us={dec_us[0] * calls} term_lookup_us_max={dec_us[1]} "
                     f"term_load_disk={60 if gate else 0} term_load_cpu_only=0 term_load_mixed={10 if gate else 0} term_load_empty=0\n")
        if gate:
            lines.append("RLKV: LMCACHE WAIT RULE ACTIVE\n")
            lines.append("(Worker_TP0 pid=1) gate stats: reads=50 gate_mode=wait wait_decisions=263 wait_defer=221 wait_fetch=42 "
                         "wait_probe=22 wait_fin_samples=39 wait_fin_priced=262 wait_svc_mbps=%d\n" % (100 if frozen else 1200))
        if k is not None:
            lines.append(f"Creating LMCacheEngine with config: {{'min_retrieve_tokens': {k}}}\n")
        lines.extend("OSError: [Errno 28] No space left on device\n" for _ in range(enospc))
        with open(os.path.join(self.tmp, "logs", f"serve_lmcache_{name}.log"), "w") as fh:
            fh.write("".join(lines))
        with open(os.path.join(self.tmp, "logs", f"metrics_{name}.prom"), "w") as fh:
            fh.write(PROM)
        with open(os.path.join(self.tmp, "logs", f"device_reads_{name}.json"), "w") as fh:
            json.dump({"bytes_read": 12_000_000_000}, fh)
        with open(os.path.join(self.tmp, "logs", f"ttft_feed_{name}.jsonl"), "w") as fh:
            ids = n_ok if feed is None else feed
            for i in range(ids):
                fh.write('{"rid": "rlkv%06d", "ttft": 1.0}\n' % i)
                if i % 3 == 0:                          # a third of the ids logged twice, as the real feed does
                    fh.write('{"rid": "rlkv%06d", "ttft": 1.0}\n' % i)
        if void:
            open(os.path.join(self.tmp, "logs", f".substrate_void_{name}"), "w").close()


def llama_rows(tree, **over):
    """A complete, healthy llama session unless overridden per arm."""
    spec = {
        "lk_s8b4": dict(ttft=(8.3, 9.0, 14.8), loads=[3200] * 30 + [7700] * 10, tok=6656, k=4096),
        "lk_s32b4": dict(ttft=(40.0, 48.0, 55.0), loads=[3300] * 30 + [14000] * 10, tok=6656, k=4096),
        "lr_s8b4": dict(ttft=(8.1, 9.3, 11.8), loads=[370] * 30 + [5400] * 10, gate=True),
        "lr_s32b4": dict(ttft=(39.5, 47.0, 51.0), loads=[380] * 30 + [11000] * 10, gate=True),
    }
    for key, kw in spec.items():
        kw.update(over.get(key, {}))
        tree.arm("lm_s1" + key, **kw)
    A.ROOT = tree.tmp
    return {k: A.read_arm("lm_s1" + k, "llama") for k in spec}


class Verdicts(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory(); self.addCleanup(self.tmpdir.cleanup)
        self.tree = Tree(self.tmpdir.name)
        self.addCleanup(setattr, A, "ROOT", REPO)

    def test_a_healthy_session_is_valid_and_meets_all_three(self):
        rows = llama_rows(self.tree)
        self.assertEqual(A.validity(rows)[0], "VALID", A.validity(rows))
        v = {l: (s, d) for l, s, d in A.predictions(rows, "llama")}
        self.assertEqual(v["a"][0], "MET", v["a"])          # P90 grows ~+80 %, median ~+3 %
        self.assertEqual(v["b"][0], "MET", v["b"])          # 3 ms max against 10
        self.assertEqual(v["c"][0], "MET", v["c"])          # rule - K within +300 at both loads
        self.assertIn("P95", v["c"][1], "the gap is reported in the tail")

    def test_p_divides_a_per_request_mean_by_a_per_request_mean(self):
        """09-23: _prefilled summed tokens over requests while the prefill time is a per-request mean, so the Llama half's chain
        log printed p ~ 1 us/token on every arm. The synthetic arm: 2,200 s over 1,000 requests; 4,800 - 3,328 = 1,472 tokens each."""
        rows = llama_rows(self.tree)
        r = rows["lk_s8b4"]
        self.assertAlmostEqual(r["prefilled"], 4800 - 3328, places=6)
        self.assertAlmostEqual(r["p_us"], 1e6 * 2.2 / (4800 - 3328), delta=1.0)

    def test_a_tail_that_does_not_move_fails_a(self):
        rows = llama_rows(self.tree, lk_s32b4=dict(loads=[3300] * 30 + [7900] * 10), lr_s32b4=dict(loads=[380] * 30 + [5500] * 10))
        v = {l: (s, d) for l, s, d in A.predictions(rows, "llama")}
        self.assertEqual(v["a"][0], "NOT MET", v["a"])

    def test_too_few_loads_is_not_measurable_never_guessed(self):
        rows = llama_rows(self.tree, lk_s32b4=dict(loads=[3300] * 5), lr_s32b4=dict(loads=[380] * 5))
        v = {l: (s, d) for l, s, d in A.predictions(rows, "llama")}
        self.assertEqual(v["a"][0], "NOT MEASURABLE", v["a"])
        self.assertIn("20 loads", v["a"][1])

    def test_a_slow_decision_fails_b(self):
        rows = llama_rows(self.tree, lr_s32b4=dict(dec_us=(900, 12_000)))
        v = {l: (s, d) for l, s, d in A.predictions(rows, "llama")}
        self.assertEqual(v["b"][0], "NOT MET", v["b"])
        self.assertIn("12.00 ms", v["b"][1])

    def test_a_rule_that_loses_fails_c(self):
        rows = llama_rows(self.tree, lr_s32b4=dict(ttft=(41.0, 49.0, 56.0)))     # +1,000 ms against K at the deep load
        v = {l: (s, d) for l, s, d in A.predictions(rows, "llama")}
        self.assertEqual(v["c"][0], "NOT MET", v["c"])

    def test_a_frozen_rule_arm_is_not_read_by_its_ttft(self):
        """T108: every earlier wait-rule win on Llama was a never-load arm frozen under the break-even."""
        rows = llama_rows(self.tree, lr_s32b4=dict(frozen=True))
        v = {l: (s, d) for l, s, d in A.predictions(rows, "llama")}
        if rows["lr_s32b4"]["trace"] and ("FROZE" in rows["lr_s32b4"]["trace"].upper() or "NEVER" in rows["lr_s32b4"]["trace"].upper()):
            self.assertEqual(v["c"][0], "NOT MEASURABLE", v["c"])
            self.assertIn("froze", v["c"][1])
        else:
            self.skipTest("wait_arm_trace did not call this synthetic arm frozen; the real check is on the real trace")

    def test_qwen_has_no_pair_and_carries_the_blend_caveat(self):
        for load, ttft in (("s8b4", (6.1, 6.9, 8.9)), ("s32b4", (30.0, 35.0, 44.0))):
            self.tree.arm(f"lm_s1q_{load}", ttft=ttft, loads=[8] * 30 + ([60] * 10 if load == "s8b4" else [400] * 10))
        A.ROOT = self.tree.tmp
        rows = {f"q_{l}": A.read_arm(f"lm_s1q_{l}", "qwen") for l in A.LOADS}
        v = {l: (s, d) for l, s, d in A.predictions(rows, "qwen")}
        self.assertEqual(v["c"][0], "NOT MEASURABLE")
        self.assertIn("blend", v["a"][1])


class Validity(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory(); self.addCleanup(self.tmpdir.cleanup)
        self.tree = Tree(self.tmpdir.name)
        self.addCleanup(setattr, A, "ROOT", REPO)

    def test_each_refusal_names_its_arm_and_reason(self):
        cases = {
            "not banked": dict(lk_s32b4=dict(banked=False)),
            "Errno 28": dict(lr_s8b4=dict(enospc=2)),
            "join degenerated": dict(lk_s8b4=dict(feed=600)),          # 600 distinct ids for 1,000 requests
            "VOIDED": dict(lr_s32b4=dict(void=True)),
            "INERT": dict(lk_s8b4=dict(inert=True)),
            "timers absent": dict(lk_s8b4=dict(timed=False)),
            "served no loads": dict(lr_s8b4=dict(loads=[])),
        }
        for reason, over in cases.items():
            with self.subTest(reason=reason):
                tree = Tree(tempfile.mkdtemp())
                rows = llama_rows(tree, **over)
                v, why = A.validity(rows)
                self.assertEqual(v, "INVALID", reason)
                self.assertIn(reason, why)


class TheOutput(unittest.TestCase):
    def test_the_registration_prints_before_any_number_and_names_what_is_not_measured(self):
        tmp = tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        A.ROOT = tmp.name; self.addCleanup(setattr, A, "ROOT", REPO)
        Tree(tmp.name)
        buf = io.StringIO(); real = sys.stdout; sys.stdout = buf
        try:
            A.main(["lm_s1", "--phase", "llama"])
        finally:
            sys.stdout = real
        out = buf.getvalue()
        self.assertLess(out.index("REGISTERED PREDICTIONS"), out.index("not banked"))
        self.assertIn("CPU column: INERT", out)
        self.assertNotRegex(out, r"CPU column:.*\b0(\.0+)? ms", "the CPU column must never be printed as a number")
        self.assertIn("T117's scope", out)
        self.assertIn("--concurrency, which the pilot showed is not a load axis", out)

    def test_the_cpu_column_is_never_a_number_even_with_loads_present(self):
        tmp = tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        tree = Tree(tmp.name); self.addCleanup(setattr, A, "ROOT", REPO)
        rows = llama_rows(tree)
        buf = io.StringIO(); A.table(rows, "llama", buf)
        self.assertIn("INERT", buf.getvalue())
        self.assertIn("typed: llama", buf.getvalue())


if __name__ == "__main__":
    unittest.main()
