"""Checks 6-8 of the pairing gate and the back-catalogue runner.

Written 08-27 after `last -x reboot` showed FOUR boots in the experiment window, not the one
we had been treating as the only era boundary. The gate's job is to say so from the files
alone, before anyone quotes a number from a pair that straddles one."""
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from datetime import datetime, timedelta

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
import check_pairing as cp  # noqa: E402


def _arm(d, name, end, hours, n_ok=100, n_req=100, model="m", conc=8, kv="1"):
    """A summary-bearing arm whose run window ends at `end` (datetime) and lasts `hours`."""
    p = os.path.join(d, f"{name}.json")
    kvo = {f'vllm:kv_offload_load_bytes_total{{engine="0",model_name="/x/{model}"}}': 1.0,
           f'vllm:cache_config_info{{kv_cache_memory_bytes="{kv}",model_name="/x/{model}",'
           f'num_gpu_blocks="4"}}': 1.0}
    json.dump({"summary": {"duration_s": hours * 3600, "n_ok": n_ok, "n_failed": 0,
                           "n_requests": n_req, "concurrency": conc, "kv_offload": kvo},
               "results": [{"index": i, "prefix_key": f"k{i}", "started_at": float(i),
                            "ttft": 1.0, "error": None} for i in range(n_ok)]}, open(p, "w"))
    os.utime(p, (end.timestamp(), end.timestamp()))
    return p


class Flags:
    def __init__(self): self.f = {}
    def __call__(self, name, level, msg): self.f[name] = (level, msg)


BOOT = datetime(2026, 8, 24, 22, 52)
EVENTS = [(BOOT, "reboot", False, ""), (datetime(2026, 8, 23, 6, 0), "power_loss", True, "")]


class SystemEventsTest(unittest.TestCase):
    def setUp(self): self.d = tempfile.mkdtemp()

    def test_pair_straddling_a_boot_fails(self):
        a = _arm(self.d, "a", BOOT - timedelta(hours=2), 1.5)
        b = _arm(self.d, "b", BOOT + timedelta(hours=3), 1.5)
        f = Flags(); cp.check_system_events(a, b, f, events=EVENTS)
        self.assertEqual(f.f["system_events"][0], "FAIL")
        self.assertIn("straddles", f.f["system_events"][1])

    def test_arm_whose_own_window_contains_a_boot_fails_as_salvaged(self):
        """trough_low2's shape: the file's mtime is after the outage, its data before."""
        a = _arm(self.d, "a", BOOT + timedelta(hours=1), 3.0)   # window 19:52 -> 23:52
        b = _arm(self.d, "b", BOOT + timedelta(hours=4), 1.0)
        f = Flags(); cp.check_system_events(a, b, f, events=EVENTS)
        self.assertEqual(f.f["system_events"][0], "FAIL")
        self.assertIn("salvaged", f.f["system_events"][1])

    def test_same_boot_passes(self):
        a = _arm(self.d, "a", BOOT + timedelta(hours=30), 2.0)
        b = _arm(self.d, "b", BOOT + timedelta(hours=33), 2.0)
        f = Flags(); cp.check_system_events(a, b, f, events=EVENTS)
        self.assertEqual(f.f["system_events"][0], "PASS")

    def test_within_24h_of_unclean_shutdown_warns(self):
        t = datetime(2026, 8, 23, 6, 0)
        a = _arm(self.d, "a", t + timedelta(hours=12), 2.0)
        b = _arm(self.d, "b", t + timedelta(hours=15), 2.0)
        f = Flags(); cp.check_system_events(a, b, f, events=EVENTS)
        self.assertEqual(f.f["system_events"][0], "WARN")

    def test_no_events_is_a_note_not_a_crash(self):
        a = _arm(self.d, "a", BOOT, 1.0); b = _arm(self.d, "b", BOOT, 1.0)
        f = Flags(); cp.check_system_events(a, b, f, events=[])
        self.assertEqual(f.f["system_events"][0], "NOTE")

    def test_real_event_file_parses_and_names_the_outage(self):
        ev, suspect = cp.load_events()
        self.assertTrue(any(k == "power_loss" and t.date() == datetime(2026, 8, 23).date()
                            for t, k, _, _ in ev))
        self.assertGreaterEqual(len(ev), 4, "four boots were observed on 08-27")
        self.assertEqual(ev, sorted(ev))


class FingerprintTest(unittest.TestCase):
    def setUp(self): self.d = tempfile.mkdtemp()

    def test_differing_kv_capacity_fails(self):
        """The q_pad2_CONFOUNDED_capacity102400 shape."""
        a = _arm(self.d, "a", BOOT, 1.0, kv="1000"); b = _arm(self.d, "b", BOOT, 1.0, kv="2000")
        f = Flags(); cp.check_fingerprint(a, b, f)
        self.assertEqual(f.f["fingerprint"][0], "FAIL"); self.assertIn("kv_cache_bytes", f.f["fingerprint"][1])

    def test_differing_model_fails(self):
        a = _arm(self.d, "a", BOOT, 1.0, model="llama"); b = _arm(self.d, "b", BOOT, 1.0, model="qwen")
        f = Flags(); cp.check_fingerprint(a, b, f)
        self.assertEqual(f.f["fingerprint"][0], "FAIL")

    def test_matching_passes(self):
        a = _arm(self.d, "a", BOOT, 1.0); b = _arm(self.d, "b", BOOT, 1.0)
        f = Flags(); cp.check_fingerprint(a, b, f)
        self.assertEqual(f.f["fingerprint"][0], "PASS")


class CompleteTest(unittest.TestCase):
    def setUp(self): self.d = tempfile.mkdtemp()

    def test_arm_that_stopped_early_is_flagged(self):
        a = _arm(self.d, "a", BOOT, 1.0, n_ok=100, n_req=100)
        b = _arm(self.d, "b", BOOT, 1.0, n_ok=38, n_req=4800)   # the q_pcie2 fragment
        f = Flags(); cp.check_complete(a, b, f)
        self.assertEqual(f.f["complete_A"][0], "PASS")
        self.assertEqual(f.f["complete_B"][0], "FAIL")

    def test_mostly_complete_warns(self):
        b = _arm(self.d, "b", BOOT, 1.0, n_ok=4000, n_req=4800)  # trough_low2
        f = Flags(); cp.check_complete(b, b, f)
        self.assertEqual(f.f["complete_A"][0], "WARN")


class RunnerTest(unittest.TestCase):
    def test_manifest_arms_all_exist_on_disk(self):
        man = json.load(open(os.path.join(REPO, "data", "claim_pairs.json")))
        rd = os.path.join(REPO, "results", "prefetch_ceiling")
        missing = [a for c in man["claims"].values()
                   for row in c["pairs"] + c.get("series", []) for a in row[:-1]
                   if not os.path.exists(os.path.join(rd, f"{a}.json"))]
        self.assertEqual(missing, [], f"manifest names arms that are not banked: {missing}")

    def test_series_split_by_a_boot_fails(self):
        d = tempfile.mkdtemp()
        for n, off in (("x1", -3), ("x2", 2), ("x4", 4)):
            _arm(d, n, BOOT + timedelta(hours=off), 1.0)
        sys.path.insert(0, os.path.join(REPO, "tools"))
        import catalogue_audit as ca
        # catalogue_audit imported load_events BY NAME, so patch its binding, not cp's
        real = ca.load_events
        ca.load_events = lambda *a, **k: (EVENTS, 24.0)
        try:
            v, why = ca.audit_series(d, ["x1", "x2", "x4"])
        finally:
            ca.load_events = real
        self.assertEqual(v, "FAIL"); self.assertIn("x1 | x2, x4", why)

    def test_runs_end_to_end_on_the_real_catalogue(self):
        p = subprocess.run([sys.executable, os.path.join(REPO, "tools", "catalogue_audit.py"), "--json"],
                           capture_output=True, text=True, timeout=300)
        self.assertIn(p.returncode, (0, 2), p.stderr[-500:])
        out = json.loads(p.stdout)
        self.assertIn("1 tier cost on Llama (MHA)", out)
        # the retracted pair MUST fail the gate now; that is the whole point of the audit
        row = next(r for r in out["1 tier cost on Llama (MHA)"]
                   if r["control"] == "belady_rec_v4" and r["treatment"] == "bypass_v4c")
        self.assertEqual(row["verdict"], "FAIL")


if __name__ == "__main__":
    unittest.main()
