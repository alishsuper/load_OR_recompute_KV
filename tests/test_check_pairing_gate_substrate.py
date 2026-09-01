"""check 9 (substrate) must not FAIL a closed-loop gate pair for the gate working.

09-01, T31: the same 256 MB gate that moved the Kingston's wait 7.9 -> 8.1 moved the Crucial's
12.0 -> 6.5 (1.84x), because a slower substrate keeps in-flight bytes above the cap for longer and
the gate deferred 1,154 hits. Both arms were flat and healthy at every milestone, yet check 9
FAILed and the runner started a re-run that could never pass its own 1.4x relative guard.

Ratio alone cannot separate that from the 08-28 slow-state confound (15.6 vs 8.1, 1.93x) -- doing
so needs each arm's expected band for its substrate, which check_pairing does not have. The one
discrimination physics allows: a gate only DEFERS loads, so it can only LOWER the gated arm's wait.
These tests pin both halves -- the relaxation AND the safety property it must keep.
"""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
from check_pairing import check_pair  # noqa: E402

GATE = "RLKV_FETCH_GATE_BYTES"
# A real arm stamps many variables; an ungated arm simply lacks the gate key. An empty dict would
# trip the "arms predate config stamps" branch and test nothing.
BASE = {"RLKV_MODEL": "models/llama-2-7b-hf", "SSD_BYTES": "429496729600",
        "DRAM_BYTES": "69793218560", "CONCURRENCY": "8"}


def arm(wait_s, config, n=200, concurrency=8):
    """A banked arm with a given mean lookup wait and gate config (merged onto BASE)."""
    config = {**BASE, **config}
    rows = [{"index": i, "prefix_key": f"k{i}", "started_at": 2.0 * i, "scheduled_at": 2.0 * i,
             "ttft": 1.0, "e2el": 2.0, "output_tokens": 1, "error": None} for i in range(n)]
    doc = {"results": rows, "summary": {
        "n_ok": n, "duration_s": 2.0 * n, "ttft_mean": 1.0, "ttft_p99": 2.0,
        "concurrency": concurrency,
        "kv_offload": {"kv_offload_lookup_async_delay_seconds_sum": wait_s * 1000.0,
                       "kv_offload_lookup_async_delay_seconds_count": 1000.0},
        "provenance": {"epoch": 1_788_000_000.0, "config": config,
                       "concurrency": 8, "kv_cache_bytes": 1, "model": "llama-2-7b-hf",
                       "n_requests": n, "num_gpu_blocks": 4096}}}
    f = tempfile.NamedTemporaryFile("w", suffix=".json", delete=False)
    json.dump(doc, f); f.close()
    return f.name


def substrate(a, b):
    return check_pair(a, b, max_div_min=1e9)["checks"]["substrate"]


class TestGateSubstrate(unittest.TestCase):
    def test_t31_case_is_a_note_not_a_fail(self):
        """The real T31 numbers: ungated 12.0, gated 6.5, only the gate differs."""
        keep = arm(12.0, {})
        gated = arm(6.5, {GATE: "268435456"})
        r = substrate(keep, gated)
        self.assertEqual(r["level"], "NOTE", r)
        self.assertIn("s/lookup vs", r["msg"])   # the ratio is still reported, just not judged
        self.assertIn("deferred", r["msg"])

    def test_gated_arm_SLOWER_is_still_judged(self):
        """SAFETY PROPERTY. Deferral cannot raise the gated arm's wait, so if the gated arm is
        the slow one the gap is machine state and must still FAIL."""
        keep = arm(6.5, {})
        gated = arm(12.0, {GATE: "268435456"})
        r = substrate(keep, gated)
        self.assertEqual(r["level"], "FAIL", r)
        self.assertIn("different substrate states", r["msg"])

    def test_same_gate_on_both_sides_is_still_judged(self):
        """An A/A' has no treatment to explain a gap -- the check must stay live."""
        a = arm(12.0, {GATE: "268435456"})
        b = arm(6.5, {GATE: "268435456"})
        self.assertEqual(substrate(a, b)["level"], "FAIL")

    def test_same_state_gate_pair_still_passes(self):
        """The Kingston case (7.9 vs 8.1) must remain a PASS, not become a NOTE."""
        keep = arm(7.9, {})
        gated = arm(8.1, {GATE: "268435456"})
        self.assertEqual(substrate(keep, gated)["level"], "PASS")

    def test_cap_sweep_smaller_cap_faster_is_a_note(self):
        """Both arms gated: the smaller cap defers more, so it should be faster -> explained."""
        big = arm(11.0, {GATE: "1073741824"})
        small = arm(6.0, {GATE: "134217728"})
        self.assertEqual(substrate(big, small)["level"], "NOTE")

    def test_cap_sweep_smaller_cap_SLOWER_is_judged(self):
        """Inverted cap sweep cannot be the treatment -> judged."""
        big = arm(6.0, {GATE: "1073741824"})
        small = arm(11.0, {GATE: "134217728"})
        self.assertEqual(substrate(big, small)["level"], "FAIL")

    def test_open_loop_note_is_unchanged(self):
        keep = arm(12.0, {}, concurrency=0)
        gated = arm(6.5, {GATE: "268435456"}, concurrency=0)
        r = substrate(keep, gated)
        self.assertEqual(r["level"], "NOTE")
        self.assertIn("open loop", r["msg"])

    def test_non_gate_treatment_still_reported_not_judged(self):
        a = arm(12.0, {"RLKV_BYPASS": "1"})
        b = arm(6.5, {})
        r = substrate(a, b)
        self.assertEqual(r["level"], "NOTE")
        self.assertIn("changes the lookup path", r["msg"])


if __name__ == "__main__":
    unittest.main()
