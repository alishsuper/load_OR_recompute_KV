"""T113 (2026-09-22): timers for the five terms -- and the first counters a CONTROL arm can carry.

The professors asked on 09-21 what each of the five times costs, and the user's rule is that none may be dismissed as small. Two
things in our own instrument blocked answering (T112, from banked arms):

  * LMCache's per-load line names no backend, so a load served from DRAM and one served from the drive look identical. On Qwen a
    QUARTER of the loads in a "disk tier" arm never touched the drive, and only ~10 % could be typed from stats windows because
    9-17 loads share a window.
  * The hook installs only when the gate is on, so the seven control arms print no counters at all and the levels cannot be
    compared between an arm that decides and one that does not.

RLKV_TERM_TIMERS=1 answers both with ACCOUNTING ONLY. What is pinned here is exactly that safety property -- it must be
impossible for the timers to change a decision -- plus the level stamp, t_dec, the banners, and the effect gate that fails an arm
whose timers measure nothing.
"""
import json
import os
import subprocess
import sys
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tests"))
sys.path.insert(0, os.path.join(REPO, "tools"))
import _paths  # noqa: E402,F401 -- every tools/* subfolder on sys.path (12-04)
from test_gated_admission import WAIT, drive  # noqa: E402
import effect_gate as eg  # noqa: E402

TIMERS = {"RLKV_TERM_TIMERS": "1"}
WAIT_TIMED = dict(WAIT, RLKV_TERM_TIMERS="1")
LOAD = ("def load(wall, disk=0, cpu=0):\n"
        "    G._fin_begin()\n"
        "    for _ in range(disk): rate()\n"
        "    G._fin['cpu_bytes'] += cpu\n"
        "    G._fin_end(wall)\n")


class TheSafetyProperty(unittest.TestCase):
    """The timers are accounting. If this class ever fails, a control arm carrying them is no longer a control."""

    def test_timers_alone_decide_nothing(self):
        o = drive(TIMERS, "out['mode'] = G.MODE; out['cap'] = G.CAP_BYTES; out['admit'] = G.ADMIT_MIN_TOUCH")
        self.assertEqual(o["cap"], 0, "no cap: contains() can never report a miss")
        self.assertEqual(o["admit"], 0, "no store admission")
        self.assertEqual(o["stats"]["wait_decisions"], 0, "nothing was priced")
        self.assertEqual(o["stats"]["term_timers_on"], 1)

    def test_the_rule_is_unchanged_when_the_timers_ride_along(self):
        """Same decisions with and without the timers: they must be observationally inert on the decision path."""
        body = LOAD + "rate(); load(5.0, disk=1); win(3)\n"
        a = drive(WAIT, body)["stats"]
        b = drive(WAIT_TIMED, body)["stats"]
        for k in ("wait_decisions", "wait_defer", "wait_fetch", "wait_fin_samples", "wait_fin_priced"):
            self.assertEqual(a[k], b[k], f"{k} moved when the timers were switched on")

    def test_off_by_default_so_every_banked_arm_is_reproducible(self):
        o = drive({}, "out['on'] = G.TERM_TIMERS")
        self.assertFalse(o["on"])
        self.assertEqual(o["stats"]["term_timers_on"], 0)
        self.assertEqual(o["stats"]["term_load_disk"], 0)


class TheLevelStamp(unittest.TestCase):
    def test_a_load_is_typed_by_the_bytes_each_level_actually_moved(self):
        o = drive(WAIT_TIMED, LOAD + "load(1.0, disk=1); load(1.0, cpu=4096); load(1.0, disk=1, cpu=4096); load(0.5)\n")
        s = o["stats"]
        self.assertEqual((s["term_load_disk"], s["term_load_cpu_only"], s["term_load_mixed"], s["term_load_empty"]), (1, 1, 1, 1))

    def test_a_retrieve_that_touched_both_is_mixed_and_is_never_apportioned(self):
        o = drive(WAIT_TIMED, LOAD + "load(2.0, disk=1, cpu=99)\n")
        s = o["stats"]
        self.assertEqual(s["term_load_mixed"], 1)
        self.assertEqual(s["term_load_disk"] + s["term_load_cpu_only"], 0, "a mixed load must not be counted as either level")

    def test_without_the_timers_no_load_is_typed(self):
        o = drive(WAIT, LOAD + "load(1.0, disk=1); load(1.0, cpu=4096)\n")
        s = o["stats"]
        self.assertEqual(s["term_load_disk"] + s["term_load_cpu_only"] + s["term_load_mixed"] + s["term_load_empty"], 0)

    def test_the_disk_wait_sampling_is_untouched_by_the_stamp(self):
        """The level stamp reads the same bytes the T110 estimator does; it must not consume or reset them."""
        o = drive(WAIT_TIMED, LOAD + "rate(); load(5.0, disk=1)\n")
        s = o["stats"]
        self.assertEqual(s["wait_fin_samples"], 1)
        self.assertGreater(s["wait_fin_wait_ms"], 0, "the wait EMA must still be fed")


class TheRealClasses(unittest.TestCase):
    """Smoke tests on LMCache's OWN classes: a contract test that passes against a stub proves nothing (T48's lesson)."""

    LM = os.path.join(REPO, ".venv_lmcache", "bin", "python")

    @unittest.skipUnless(os.path.exists(os.path.join(REPO, ".venv_lmcache", "bin", "python")), "no LMCache venv")
    def test_the_methods_we_wrap_still_exist_with_the_signatures_we_forward(self):
        code = (
            "import inspect, json\n"
            "from lmcache.v1.storage_backend.local_cpu_backend import LocalCPUBackend\n"
            "from lmcache.v1.lookup_client.lmcache_lookup_client import LMCacheLookupClient\n"
            "out = {'cpu_get': [p for p in inspect.signature(LocalCPUBackend.get_blocking).parameters],\n"
            "       'lookup': [p for p in inspect.signature(LMCacheLookupClient.lookup).parameters]}\n"
            "print(json.dumps(out))\n")
        r = subprocess.run([self.LM, "-c", code], capture_output=True, text=True, timeout=180, cwd=REPO)
        self.assertEqual(r.returncode, 0, r.stderr[-1500:])
        # not "the last line": the timers now print a counter line at exit (09-23), so find OUR line rather than assume
        # nothing follows it. A test that depends on being last breaks the moment the code it tests reports anything.
        d = json.loads(next(l for l in reversed(r.stdout.strip().splitlines()) if l.lstrip().startswith("{")))
        self.assertEqual(d["cpu_get"][:2], ["self", "key"], "the CPU read signature moved; the wrapper forwards positionally")
        self.assertEqual(d["lookup"][0], "self")

    @unittest.skipUnless(os.path.exists(os.path.join(REPO, ".venv_lmcache", "bin", "python")), "no LMCache venv")
    def test_installing_on_the_real_classes_wraps_both_and_says_so(self):
        code = (
            "import os, sys, json\n"
            "sys.path.insert(0, os.path.join(%r, 'lmcache_hook'))\n"
            "os.environ['RLKV_TERM_TIMERS'] = '1'\n"
            "import rlkv_lmcache_gate as G\n"
            "ok = G.install_term_timers()\n"
            "from lmcache.v1.storage_backend.local_cpu_backend import LocalCPUBackend\n"
            "from lmcache.v1.lookup_client.lmcache_lookup_client import LMCacheLookupClient\n"
            "print(json.dumps({'ok': ok, 'cpu': bool(LocalCPUBackend.__dict__.get('_rlkv_termed')),\n"
            "                  'lookup': bool(LMCacheLookupClient.__dict__.get('_rlkv_termed')),\n"
            "                  'twice': G.install_term_timers()}))\n") % REPO
        r = subprocess.run([self.LM, "-c", code], capture_output=True, text=True, timeout=180, cwd=REPO)
        self.assertEqual(r.returncode, 0, r.stderr[-1500:])
        d = json.loads(next(l for l in reversed(r.stdout.strip().splitlines()) if l.lstrip().startswith("{")))
        self.assertTrue(d["ok"] and d["cpu"] and d["lookup"], d)
        self.assertIn("TERM TIMERS ACTIVE", r.stdout)
        self.assertFalse(d["twice"], "a second install must be a no-op, not a double wrap")


class TheCountersReachTheLog(unittest.TestCase):
    """THE defect of 09-23, and the reason a wrapping test is not enough.

    T114's first arm failed its effect gate with term_lookup_calls=0 after wrapping everything correctly: the counters were
    incremented in-process and NEVER PRINTED. The gate's reporter is started only when the GATE is on, and T113's whole
    point is that the timers install independently of it -- so an arm with RLKV_TERM_TIMERS=1 and no gate variables (which
    is exactly what the GPU-load sweep runs) counted everything and reported nothing. Numbers that never leave the process
    are not measurements. Every test above this one passed while that was true."""

    LM = os.path.join(REPO, ".venv_lmcache", "bin", "python3")

    @unittest.skipUnless(os.path.exists(os.path.join(REPO, ".venv_lmcache", "bin", "python3")), "no lmcache venv")
    def test_a_counter_line_is_emitted_without_the_gate_being_on(self):
        code = (
            "import os, sys\n"
            "sys.path.insert(0, os.path.join(%r, 'lmcache_hook'))\n"
            "os.environ['RLKV_TERM_TIMERS'] = '1'\n"
            "os.environ['RLKV_TERM_TIMERS_PERIOD_S'] = '1'\n"   # no gate variable is set anywhere here
            "import rlkv_lmcache_gate as G, time\n"
            "G.install_term_timers()\n"
            "with G._lock:\n"
            "    G.stats['term_lookup_calls'] += 7\n"
            "time.sleep(2.5)\n") % REPO
        r = subprocess.run([self.LM, "-c", code], capture_output=True, text=True, timeout=180, cwd=REPO)
        self.assertEqual(r.returncode, 0, r.stderr[-1500:])
        out = r.stdout + r.stderr
        self.assertIn("term_lookup_calls=7", out,
                      "the timers counted but printed nothing -- this is exactly what failed T114's anchor:\n" + out[-1200:])

    @unittest.skipUnless(os.path.exists(os.path.join(REPO, ".venv_lmcache", "bin", "python3")), "no lmcache venv")
    def test_an_arm_shorter_than_the_period_still_reports_at_exit(self):
        """A 300-request gate can arrive before the first tick; without the atexit line a short arm reads as zero."""
        code = (
            "import os, sys\n"
            "sys.path.insert(0, os.path.join(%r, 'lmcache_hook'))\n"
            "os.environ['RLKV_TERM_TIMERS'] = '1'\n"
            "os.environ['RLKV_TERM_TIMERS_PERIOD_S'] = '600'\n"  # the periodic tick will never come
            "import rlkv_lmcache_gate as G\n"
            "G.install_term_timers()\n"
            "with G._lock:\n"
            "    G.stats['term_cpu_reads'] += 3\n") % REPO
        r = subprocess.run([self.LM, "-c", code], capture_output=True, text=True, timeout=180, cwd=REPO)
        out = r.stdout + r.stderr
        self.assertIn("term_cpu_reads=3", out, out[-1200:])
        self.assertIn("final=1", out)

    def test_the_line_carries_every_counter_the_effect_gate_reads(self):
        """The gate greps `\\bname=(\\d+)`; a counter it asks for that the line omits reads as absent, not zero."""
        sys.path.insert(0, os.path.join(REPO, "lmcache_hook"))
        import rlkv_lmcache_gate as G
        line = G.term_stats_line()
        for key in ("term_lookup_calls", "term_lookup_us", "term_lookup_us_max", "term_cpu_reads",
                    "term_load_disk", "term_load_cpu_only", "term_load_mixed"):
            self.assertRegex(line, r"\b%s=\d+" % key, line)


class TheEffectGate(unittest.TestCase):
    def line(self, **kw):
        base = dict(term_lookup_calls=500, term_lookup_us=1_000_000, term_lookup_us_max=9_000,
                    term_cpu_reads=100, term_load_disk=40, term_load_cpu_only=10, term_load_mixed=2)
        base.update(kw)
        return "RLKV-LMCACHE gate stats: " + " ".join(f"{k}={v}" for k, v in base.items()) + "\n"

    def judge(self, text, n=300):
        return eg.judge("arm", "RLKV: TERM TIMERS ACTIVE\n" + text, n, lmcache=True)

    def test_an_arm_whose_lookup_is_never_timed_fails(self):
        verdict, lines = self.judge(self.line(term_lookup_calls=0))
        self.assertEqual(verdict, "FAIL")
        self.assertTrue(any("t_dec is empty" in x for x in lines), lines)

    def test_an_arm_that_measures_is_passed_and_reports_its_levels(self):
        """Judged on the TIMER lines only: a synthetic log carries none of the arm's other required evidence (hits, the
        crash-guard banner), and those failures belong to other checks."""
        _verdict, lines = self.judge(self.line())
        timer = [x for x in lines if "term_lookup_calls" in x or "levels stamped" in x or "t_dec" in x]
        self.assertTrue(any(x.startswith("  PASS") and "term_lookup_calls=500" in x for x in timer), timer)
        self.assertTrue(any("levels stamped per load: 40 disk, 10 cpu-only, 2 mixed" in x for x in timer), timer)
        self.assertTrue(any("mean 2.00 ms, max 9.00 ms" in x for x in timer), timer)
        self.assertFalse([x for x in timer if x.startswith("  FAIL")], timer)

    def test_an_inert_banner_fails_the_arm(self):
        verdict, lines = eg.judge("arm", "RLKV: TERM TIMERS INERT -- nothing was wrapped\n", 300, lmcache=True)
        self.assertEqual(verdict, "FAIL")
        self.assertTrue(any("INERT" in x for x in lines), lines)

    def test_an_arm_without_the_banner_is_untouched(self):
        """T108's and T110's banked arms carry no timer banner and must not acquire a new way to fail."""
        _verdict, lines = eg.judge("arm", "RLKV-LMCACHE gate stats: wait_decisions=5 wait_defer=1 wait_fetch=4\n", 300, lmcache=True)
        self.assertFalse(any("term" in x.lower() for x in lines), lines)


if __name__ == "__main__":
    unittest.main()
