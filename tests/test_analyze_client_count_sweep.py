"""T290 (2026-12-23): the reader of the sweep over the number of clients -- tools/analysis/analyze_client_count_sweep.py.

Pinned on synthetic sessions in a temporary root (arms lm_zx..., lm_zy...): the per-arm table (TTFT whole and per phase kind, the
wait and the time after it from the engine's histograms, the wait up to the decision per phase kind, the decision and preload
counts), the five differences with the pooled 25-request block standard error, the bar (the larger of two standard errors and the
run-to-run floor), the four registered readings per level, RUNNING / NOT READ, and the checks that void an arm. And on the banked
16-client result files of 12-17 (lm_cn1, lm_cn2: in git, never rewritten) the reader's own numbers."""
import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
from unittest import mock

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
import _paths  # noqa: E402,F401 -- every tools/* subfolder on sys.path
import analyze_client_count_sweep as T  # noqa: E402

BASE = {"q": 2.0, "s": 4.0, "c": 3.0, "b": 6.0}


def ttft(i, shift=None, wobble=0.0):
    c = T.R.cond_of(i)
    return BASE[c] + (shift or {}).get(c, 0.0) + wobble * ((i * 7919) % 11 - 5) / 5.0


def bank(root, prefix, k, level, shift=None, wobble=0.0, n=2000, serve="", prom=None):
    name = T.arm_name(prefix, k, level)
    os.makedirs(os.path.join(root, "results", "prefetch_ceiling"), exist_ok=True); os.makedirs(os.path.join(root, "logs"), exist_ok=True)
    with open(os.path.join(root, "results", "prefetch_ceiling", name + ".json"), "w") as fh:
        json.dump({"results": [{"index": i, "ttft": ttft(i, shift, wobble)} for i in range(n)]}, fh)
    with open(os.path.join(root, "logs", f"serve_lmcache_{name}.log"), "w") as fh:
        fh.write(serve)
    if prom is not None:
        with open(os.path.join(root, "logs", f"metrics_{name}.prom"), "w") as fh:
            fh.write(prom)
    return name


def prom(n, wait_sum, ttft_sum):
    return ("# HELP x\n"
            f'vllm:request_queue_time_seconds_sum{{engine="0",model_name="m"}} {wait_sum}\n'
            f'vllm:request_queue_time_seconds_count{{engine="0",model_name="m"}} {n}\n'
            f'vllm:request_queue_time_seconds_bucket{{le="1.0",model_name="m"}} 7\n'
            f'vllm:time_to_first_token_seconds_sum{{engine="0",model_name="m"}} {ttft_sum}\n'
            f'vllm:time_to_first_token_seconds_count{{engine="0",model_name="m"}} {n}\n')


def dec(i, cls, admit_ms):
    return (f"(EngineCore_0 pid=1) RLKV-DEC req=cmpl-rlkv{i:06d}-0-9bf951ad L=6761 gpu=0 hits=3328 hC=0 hS=13 p_us=243 rC_mbps=0 rS_mbps=2733 "
            f"waitS_ms=0 cut=3328 class={cls} tie=0 t_load_ms=60 t_rec_ms=0 admit_ms={admit_ms}\n")


def session(root, prefix, level, shifts, serve_s=""):
    for k in T.KINDS:
        bank(root, prefix, k, level, shifts.get(k), wobble=0.05, serve=serve_s if k == "s" else "")


def read(level, prefixes, root):
    with mock.patch.object(T, "checks", return_value=[]):
        return T.reading(level, prefixes, root)


class TheArmTable(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp()

    def test_ttft_whole_and_per_phase_kind(self):
        bank(self.root, "lm_zx1", "n", 4)
        v = T.arm("lm_zx1", "n", 4, self.root)
        self.assertEqual(v["arm"], "lm_zx1vn_s4b4"); self.assertEqual(v["n"], 2000)
        for c in "qscb":
            self.assertAlmostEqual(v["cond"][c], BASE[c], places=9)
        self.assertAlmostEqual(v["whole"], (4 * 2.0 + 2 * 4.0 + 2 * 3.0 + 2 * 6.0) / 10, places=9)          # q s c b q c s q b q
        self.assertIsNone(T.arm("lm_zx1", "a", 4, self.root), "an arm that is not banked is None")

    def test_the_wait_and_the_time_after_it_from_the_engines_histograms(self):
        bank(self.root, "lm_zx1", "a", 8, prom=prom(2000, 2000 * 6.5, 2000 * 8.25))
        e = T.arm("lm_zx1", "a", 8, self.root)["engine"]
        self.assertAlmostEqual(e[0], 6.5); self.assertAlmostEqual(e[1], 8.25); self.assertAlmostEqual(e[2], 1.75)
        bank(self.root, "lm_zx1", "n", 8)
        self.assertIsNone(T.arm("lm_zx1", "n", 8, self.root)["engine"], "no snapshot: no number, not a zero")
        two = prom(1000, 1000.0, 3000.0) + prom(1000, 3000.0, 5000.0)                                   # two engines' series are summed
        self.assertAlmostEqual(T.engine_times(two)[0], 2.0); self.assertAlmostEqual(T.engine_times(two)[2], 2.0)

    def test_decisions_and_the_wait_up_to_the_decision(self):
        serve = (dec(5, "cpu", 400) + dec(5, "all", 900) + dec(210, "all", 2000) + dec(420, "recompute", 600) + dec(610, "recompute", -1)
                 + dec(700, "probe", -1) + "(Worker_TP1 pid=2) RLKV-DEC req=cmpl-rlkv000900-0-aa L=1 gpu=1 hits=2 class=all admit_ms=50\n")
        bank(self.root, "lm_zx1", "x", 4, serve=serve)
        v = T.arm("lm_zx1", "x", 4, self.root)
        self.assertEqual(v["dec"], (1, 2, 2, 1))                          # CPU part, everything, recompute, other: the FIRST line of a request counts
        self.assertAlmostEqual(v["wait_dec"]["q"], (0.4 + 0.05) / 2)      # request 5 (its first line) and request 900: quiet phases
        self.assertAlmostEqual(v["wait_dec"]["s"], 2.0); self.assertAlmostEqual(v["wait_dec"]["c"], 0.6)
        self.assertIsNone(v["wait_dec"]["b"], "a wait that was not measured (admit_ms=-1) is not a zero")
        bank(self.root, "lm_zx1", "a", 4, serve=serve)
        self.assertIsNone(T.arm("lm_zx1", "a", 4, self.root)["dec"], "always load takes no decision: its lines are not read")

    def test_the_preload_asked_started_finished_whole(self):
        serve = ("(EngineCore_0 pid=1) RLKV-PF-STATS pf_arrivals=1200 pf_sent=30 pf_skipped_idle=1170\n"
                 "(EngineCore_0 pid=1) RLKV-PF-STATS pf_arrivals=2000 pf_sent=64 pf_skipped_idle=1935 final=1\n"
                 "(Worker_TP0 pid=2) RLKV-PF-STATS pf_arrivals=0 pf_sent=0 pf_skipped_idle=0\n"
                 "(Worker_TP0 pid=2) RLKV-PF-W req=cmpl-rlkv000007-0-aa disk_keys=13 promoted=13 pinned=13 bytes=5 ms=9\n"
                 "(Worker_TP0 pid=2) RLKV-PF-W req=cmpl-rlkv000008-0-aa disk_keys=13 promoted=6 pinned=6 bytes=5 ms=9\n"
                 "(Worker_TP0 pid=2) RLKV-PF-W req=cmpl-rlkv000009-0-aa disk_keys=0 promoted=0 pinned=0 bytes=0 ms=0\n"
                 "(Worker_TP1 pid=3) RLKV-PF-W req=cmpl-rlkv000010-0-aa disk_keys=13 promoted=13 pinned=13 bytes=5 ms=9\n")
        bank(self.root, "lm_zx1", "s", 4, serve=serve)
        self.assertEqual(T.arm("lm_zx1", "s", 4, self.root)["pre"], {"arrivals": 2000, "asked": 64, "no_wait": 1935, "started": 2, "whole": 1})
        bank(self.root, "lm_zx1", "x", 4, serve=serve)
        self.assertIsNone(T.arm("lm_zx1", "x", 4, self.root)["pre"])


class TheDifferencesAndTheBar(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp()

    def test_the_mean_difference_and_its_block_standard_error(self):
        session(self.root, "lm_zx1", 8, {"s": {"q": -1.0, "s": 0.5}, "n": {}})
        r = read(8, ["lm_zx1"], self.root)
        d = r["pairs"]["sn"]["d"]
        self.assertAlmostEqual(d["q"][0], -1.0, places=6); self.assertAlmostEqual(d["s"][0], 0.5, places=6)
        self.assertAlmostEqual(d["c"][0], 0.0, places=6)
        self.assertAlmostEqual(d["whole"][0], (4 * -1.0 + 2 * 0.5) / 10, places=6)
        self.assertGreater(d["whole"][1], 0.0); self.assertLess(d["whole"][1], 0.3)
        self.assertEqual(sorted(r["pairs"]), ["sa", "se", "sn", "sx", "xn"])

    def test_pooled_over_a_levels_sessions(self):
        session(self.root, "lm_zx1", 8, {"s": {"q": -1.0}}); session(self.root, "lm_zy1", 8, {"s": {"q": -2.0}})
        r = read(8, ["lm_zx1", "lm_zy1"], self.root)
        self.assertAlmostEqual(r["pairs"]["sn"]["d"]["q"][0], -1.5, places=6)

    def test_the_bar_is_the_larger_of_two_standard_errors_and_the_floor(self):
        self.assertEqual(T.verdict((-0.26, 0.01), "s", "n"), "AHEAD"); self.assertEqual(T.verdict((-0.24, 0.01), "s", "n"), "LEVEL")
        self.assertEqual(T.verdict((+0.26, 0.01), "x", "n"), "BEHIND")
        self.assertEqual(T.verdict((-0.50, 0.30), "s", "n"), "LEVEL", "inside two standard errors")
        self.assertEqual(T.verdict((-0.50, 0.01), "s", "a"), "LEVEL", "pairs with a or e carry the wider floor (0.80 s)")
        self.assertEqual(T.verdict((-0.90, 0.01), "s", "e"), "AHEAD")
        self.assertEqual(T.verdict((-0.11, 0.01), "s", "x", "q"), "AHEAD"); self.assertEqual(T.verdict((-0.09, 0.01), "s", "x", "q"), "LEVEL")
        self.assertEqual(T.verdict((+1.0, 0.01), "s", "n", "b"), "LEVEL"); self.assertIsNone(T.verdict(None, "s", "n"))

    def test_the_floors_are_above_the_largest_same_arm_difference_of_the_note(self):
        """lm_cn1 - lm_cn2 (s: +0.16 whole, +0.04 q, -0.36 s, +0.27 c, +0.84 b; w: -0.23, -0.02, -0.05, +0.22, -1.25) and T266's a, e."""
        seen = {"whole": 0.23, "q": 0.04, "s": 0.36, "c": 0.27, "b": 1.25}
        for c, v in seen.items():
            self.assertGreater(T.FLOOR["ours"][c], v); self.assertLessEqual(T.FLOOR["ours"][c], 2.5 * max(v, 0.04) + 1e-9)
        for c, v in {"whole": 0.78, "s": 2.14, "b": 2.17, "q": 0.17}.items():
            self.assertGreater(T.FLOOR["base"][c], v)


class TheRegisteredReadings(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp()

    def pf(self, asked, arrivals=2000):
        return f"(EngineCore_0 pid=1) RLKV-PF-STATS pf_arrivals={arrivals} pf_sent={asked} pf_skipped_idle={arrivals - asked}\n"

    def test_up_to_4_clients_as_predicted(self):
        """The preload is not asked, s is x; load or recompute ahead of never load; s not behind the fastest baseline."""
        sh = {"s": {c: -0.6 for c in "qscb"}, "x": {c: -0.6 for c in "qscb"}, "a": {c: -0.5 for c in "qscb"}, "e": {c: -0.4 for c in "qscb"}}
        session(self.root, "lm_zx1", 4, sh, serve_s=self.pf(60))
        r = read(4, ["lm_zx1"], self.root)
        self.assertEqual((r["r1"], r["r2"], r["r3"], r["r4"]), ("FOLLOWS", "AHEAD", "LEVEL", "CONFIRMS"))
        self.assertEqual(r["best"], "a"); self.assertAlmostEqual(r["asked_share"], 0.03)

    def test_the_readings_that_fail(self):
        sh = {"s": {c: +1.5 for c in "qscb"}, "x": {c: +0.0 for c in "qscb"}, "a": {c: -0.5 for c in "qscb"}}
        session(self.root, "lm_zx1", 8, sh, serve_s=self.pf(400))
        r = read(8, ["lm_zx1"], self.root)
        self.assertEqual(r["r1"], "BEHIND"); self.assertEqual(r["r2"], "LEVEL")       # predicted AHEAD: it reads what it is
        self.assertEqual(r["r3"], "BEHIND"); self.assertEqual(r["r4"], "FAILS")       # 20 % asked, predicted 60-85 %

    def test_the_asked_share_bands(self):
        for level, asked, want in ((4, 200, "CONFIRMS"), (4, 201, "FAILS"), (8, 1500, "CONFIRMS"), (8, 1900, "FAILS"), (16, 1894, "CONFIRMS"),
                                   (32, 1700, "FAILS"), (32, 1990, "CONFIRMS")):
            root = tempfile.mkdtemp(); bank(root, "lm_zx1", "s", level, serve=self.pf(asked))          # R4 needs arm s alone
            self.assertEqual(read(level, ["lm_zx1"], root)["r4"], want, (level, asked))

    def test_running_while_an_arm_is_missing(self):
        bank(self.root, "lm_zx1", "s", 32, serve=self.pf(1990)); bank(self.root, "lm_zx1", "x", 32)
        r = read(32, ["lm_zx1"], self.root)
        self.assertEqual((r["r1"], r["r2"]), ("RUNNING", "RUNNING")); self.assertIn(r["r3"], ("LEVEL", "AHEAD", "BEHIND")); self.assertEqual(r["r4"], "CONFIRMS")
        self.assertEqual(T.reading(4, ["lm_zy9"], self.root)["have"], [])

    def test_not_read_when_an_arm_fails_a_check(self):
        session(self.root, "lm_zx1", 8, {}, serve_s=self.pf(1500))
        r = T.reading(8, ["lm_zx1"], self.root)                            # the real checks: these bare logs carry no banner
        self.assertEqual((r["r1"], r["r2"], r["r3"], r["r4"]), ("NOT READ",) * 4)
        self.assertTrue(any("lm_zx1vs_s8b4" in x for x in r["not_read"]))

    def test_the_report_prints_every_arm_every_pair_and_the_four_readings(self):
        session(self.root, "lm_zx1", 4, {"s": {"q": -0.5}}, serve_s=self.pf(60))
        out = []
        with mock.patch.object(T, "checks", return_value=[]):
            T.report(4, ["lm_zx1"], self.root, out=out.append)
        text = "\n".join(out)
        for s in ("up to 4 clients -- sessions lm_zx1; arms banked: s x e a n", "s both decisions (ours) [lm_zx1vs_s4b4]", "n never load [lm_zx1vn_s4b4]",
                  "s - n: whole", "s - a: whole", "s - e: whole", "x - n: whole", "s - x: whole", "asked for 60 (a lookup at arrival), 1940 found a free slot",
                  "R1 ours against the best baseline", "R2 load or recompute", "R3 the preload in the quiet phases, s - x (predicted LEVEL)",
                  "R4 the preload is asked for 3 % of arrivals (predicted 0-10 %): CONFIRMS"):
            self.assertIn(s, text)
        self.assertNotRegex(text, r"(?i)decision [12]\b")


class TheChecksThatVoidAnArm(unittest.TestCase):
    RULE = "RLKV: SCHED RULE ACTIVE -- x\nRLKV: SCHED CURRENT RATE ACTIVE -- x\n"
    FAST = "RLKV: SCHED FAST SPLIT ACTIVE keep=32 -- x\n"
    DEVQ = "RLKV: SCHED DEVICE QUIET PRICING ACTIVE dev=nvme1n1 lat_ms=5.0 rS_mbps=2733 -- x\n"
    NOPR = "RLKV: SCHED NO PROBE ON A BUSY DRIVE ACTIVE -- x\n"
    S = RULE + FAST + DEVQ + NOPR + "RLKV: PREFETCH AT ARRIVAL ACTIVE\nRLKV: PREFETCH RATE RULE ACTIVE -- x\nRLKV: PREFETCH RATE RULE QUIET-DRIVE PAY ACTIVE -- x\n"
    X = RULE + FAST + DEVQ + NOPR
    E = "RLKV: SCHED RULE ACTIVE -- x\n" + FAST + "RLKV: SCHED OFFLINE ESTIMATE ACTIVE p_us=243 rS_mbps=2733 wS_ms=0 t0_ms=60 rC_mbps=0 -- x\n"

    def chk(self, k, serve, level=8, decl=None):
        root = tempfile.mkdtemp(); os.makedirs(os.path.join(root, "logs"))
        name = T.arm_name("lm_zx1", k, level)
        if decl:
            with open(os.path.join(root, "logs", f".offered_load_{name}"), "w") as fh:
                fh.write(decl)
        with mock.patch.object(T.R, "other_jobs", return_value={"bad": []}):
            return T.checks(k, name, serve, level, root)

    def test_the_registered_arms_pass(self):
        for k, serve in (("s", self.S), ("x", self.X), ("e", self.E), ("a", ""), ("n", "")):
            self.assertEqual(self.chk(k, serve), [], k)

    def test_another_quiet_drive_rate_or_other_constants(self):
        self.assertTrue(any("2,733" in b for b in self.chk("s", self.S.replace("rS_mbps=2733", "rS_mbps=2198"))))
        self.assertTrue(any("243" in b for b in self.chk("e", self.E.replace("rS_mbps=2733", "rS_mbps=2198"))))
        self.assertTrue(any("243" in b for b in self.chk("e", self.E.replace("p_us=243", "p_us=267"))))

    def test_missing_or_foreign_switches(self):
        self.assertTrue(any("switches" in b for b in self.chk("x", self.X.replace(self.NOPR, ""))))
        self.assertTrue(any("switches" in b for b in self.chk("x", self.S)) or any("present" in b for b in self.chk("x", self.S)))
        self.assertTrue(any("present" in b for b in self.chk("n", self.RULE)))
        self.assertTrue(any("CPU-live" in b for b in self.chk("s", self.S + "RLKV: SCHED CPU LIVE ACTIVE -- x\n")))
        self.assertTrue(self.chk("s", self.X), "s without the preload's banners is not s")

    def test_the_declared_load_must_be_the_levels(self):
        self.assertEqual(self.chk("s", self.S, level=4, decl="peak=4 slots=4 sched=x\n"), [])
        self.assertTrue(any("declared at most 8" in b for b in self.chk("s", self.S, level=4, decl="peak=8 slots=4 sched=x\n")))
        self.assertEqual(self.chk("s", self.S, level=16), [], "the 12-17 sessions declared nothing: not a reason to void")

    def test_the_other_jobs_are_read_as_the_reading_job_and_the_environment_is_left_alone(self):
        seen = {}
        def fake(cot, cpu, **kw):
            seen["job"] = os.environ.get("RLKV_COTENANT_SSD_JOB"); return {"bad": ["the SSD-busy job x"]}
        root = tempfile.mkdtemp(); os.makedirs(os.path.join(root, "logs"))
        for before in (None, "writer"):
            with mock.patch.dict(os.environ, {} if before is None else {"RLKV_COTENANT_SSD_JOB": before}):
                if before is None:
                    os.environ.pop("RLKV_COTENANT_SSD_JOB", None)
                with mock.patch.object(T.R, "other_jobs", side_effect=fake):
                    bad = T.checks("a", "lm_zx1va_s8b4", "", 8, root)
                self.assertEqual(seen["job"], "reads"); self.assertIn("the SSD-busy job x", bad)
                self.assertEqual(os.environ.get("RLKV_COTENANT_SSD_JOB"), before)


class TheNamesAndTheLevels(unittest.TestCase):
    def test_sessions_per_level_and_the_arm_names(self):
        self.assertEqual(T.SESSIONS[4], ("lm_k04",)); self.assertEqual(T.SESSIONS[8], ("lm_k08",)); self.assertEqual(T.SESSIONS[32], ("lm_k32",))
        self.assertEqual(T.SESSIONS[16], ("lm_cn1", "lm_cn2", "lm_k16"))
        self.assertEqual(T.arm_name("lm_zx1", "s", 32), "lm_zx1vs_s32b4")
        self.assertEqual(T.KINDS, ("s", "x", "e", "a", "n")); self.assertEqual(T.PAIRS, (("s", "n"), ("s", "a"), ("s", "e"), ("x", "n"), ("s", "x")))

    def test_the_launchers_sessions_are_the_readers(self):
        with open(os.path.join(REPO, "experiments", "client_count_sweep", "launch_client_count_sweep.sh")) as fh:
            launch = fh.read()
        for level, sfx in ((8, "k08"), (4, "k04"), (32, "k32")):
            self.assertIn(f"llama31 {sfx} forward {level}", launch); self.assertIn("lm_" + sfx, T.SESSIONS[level])

    def test_no_numbered_decision_in_what_it_prints(self):
        self.assertFalse([v for v in T.NAMES.values() if "decision 1" in v or "decision 2" in v])


class TheBanked16ClientFiles(unittest.TestCase):
    """The self-check on what exists: arm s of 12-17 (results/prefetch_ceiling/lm_cn{1,2}vs_s16b4.json, in git)."""
    def test_the_two_sessions_of_arm_s(self):
        for prefix, whole in (("lm_cn1", 20.45), ("lm_cn2", 20.29)):
            by = T.A.ttft_by_index(T.arm_name(prefix, "s", 16))
            self.assertEqual(len(by), 2000)
            self.assertAlmostEqual(sum(by.values()) / len(by), whole, places=2)

    def test_the_run_to_run_difference_the_floor_stands_on(self):
        x, y = T.A.ttft_by_index("lm_cn1vs_s16b4"), T.A.ttft_by_index("lm_cn2vs_s16b4")
        d = T.R.paired(x, y)
        self.assertAlmostEqual(d[0], 0.16, places=2); self.assertLess(abs(d[0]), T.FLOOR["ours"]["whole"])
        for c, v in (("q", 0.04), ("s", -0.36), ("c", 0.27), ("b", 0.84)):
            dc = T.R.paired(x, y, lambda i, c=c: T.R.cond_of(i) == c)
            self.assertAlmostEqual(dc[0], v, places=2); self.assertLess(abs(dc[0]), T.FLOOR["ours"][c])

    def test_main_runs_on_the_tree_as_it_is(self):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            self.assertEqual(T.main(["--level", "16"]), 0)
        self.assertIn("up to 16 clients", buf.getvalue())


if __name__ == "__main__":
    unittest.main()
