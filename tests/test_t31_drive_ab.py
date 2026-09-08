"""T31 must differ from the 08-28 reference pair in the SUBSTRATE and nothing else.

The whole value of T31 is that it is scripts/gate_pair_llama_v2.sh with the tier moved to the
second drive. If the model, geometry, workload or request count drifted, the +957 comparison is
meaningless. These tests pin the four intended differences and assert everything load-bearing
is verbatim.
"""
import re
import subprocess
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
T31 = (REPO / "scripts" / "t31_drive_ab.sh").read_text()
REF = (REPO / "scripts" / "gate_pair_llama_v2.sh").read_text()


def code(text):
    """Executable lines only -- comments explain the bug and must not satisfy an assertion."""
    return "\n".join(l for l in text.splitlines() if not l.lstrip().startswith("#"))


class TestT31Substrate(unittest.TestCase):
    def test_tier_is_the_crucial_and_is_not_inherited(self):
        self.assertIn("TIER_DIR=/mnt/tier/ssd_tier", code(T31))
        # must NOT read the substrate from the drift A/B verdict the way the reference does
        self.assertIn("claim1_substrate.py", code(REF))
        self.assertNotIn("claim1_substrate.py", code(T31))

    def test_it_refuses_to_run_on_the_wrong_drive(self):
        """Pinned the literal `/dev/nvme1n1` until 09-09. The 09-08 reboot swapped the kernel names, so that string
        now names the KINGSTON and the guard would refuse every legitimate run. What must be pinned is that T31
        refuses to run anywhere but the Crucial -- identified by serial, not by a name the kernel reassigns."""
        c = code(T31)
        self.assertIn("mountpoint -q /mnt/tier", c)
        self.assertIn("tools/tier_ident.sh /mnt/tier/ssd_tier", c)
        self.assertIn("= crucial", c)
        self.assertNotIn("= /dev/nvme1n1", c)
        self.assertIn("-ge 500", c)

    def test_guard_is_rescaled_to_20_not_the_kingston_12_8(self):
        c = code(T31)
        self.assertIsNotNone(re.search(r"^ABS_LIMIT=20\b", c, re.M),
                             "ABS_LIMIT must be the pre-registered 20")
        self.assertIsNone(re.search(r"^ABS_LIMIT=12\.8\b", c, re.M),
                          "the Kingston guard would abort a healthy Crucial arm")
        # 09-02 (T32): the reference no longer CARRIES 12.8 -- it DERIVES the limit from the tier
        # drive, with 12.8 only as the fallback. The invariant this line protects is unchanged:
        # the reference must not silently acquire the Crucial's 20 when it runs on the Kingston.
        ref = code(REF)
        self.assertIn("TIER_ABS_LIMIT", ref, "reference must derive its guard from the tier drive")
        self.assertIsNotNone(re.search(r"^ABS_LIMIT=\$\{ABS_LIMIT:-12\.8\}", ref, re.M),
                             "the reference's fallback must remain the Kingston's 12.8")
        # the relative guard compares the arms to each other and must NOT be re-scaled
        self.assertIn("REL_LIMIT=1.4", c)

    def test_cool_down_watches_the_tier_drive_not_nvme0(self):
        self.assertIn("NVME_TEMP_FIELD=4 tools/cool_down.sh", code(T31))

    def test_arm_tags_are_distinct_so_nothing_overwrites_a_banked_kingston_arm(self):
        self.assertIn("KEEP=belady_rec_cr; GATE=gated_cr", code(T31))
        for banked in ("belady_rec_g10", "gated_g10"):
            self.assertNotIn(banked, code(T31))

    def test_everything_load_bearing_is_verbatim(self):
        """Model, tier geometry, workload, concurrency and request count must match the reference."""
        for frag in (
            "RLKV_MODEL=$PWD/models/llama-2-7b-hf",
            "SSD_BYTES=429496729600 DRAM_BYTES=69793218560 KV_CACHE_BYTES=17179869184",
            "CONCURRENCY=8 MAX_NUM_SEQS=4 TENSOR_PARALLEL=2",
            "RLKV_SCHED_POLICY=priority RLKV_SCHED_FILE=$PWD/data/sched/stoch_a.json",
            "data/workload/hiloc4800L/requests.jsonl",
            'GATE_ENV="RLKV_FETCH_GATE_BYTES=268435456"',
            'MILESTONES="600 1200 1800 2400 3000 3600 4200"',
        ):
            self.assertIn(frag, code(REF), f"reference changed: {frag}")
            self.assertIn(frag, code(T31), f"T31 diverged from the reference: {frag}")

    def test_gate_must_fire_or_the_arm_is_void(self):
        c = code(T31)
        self.assertIn("CONGESTION-GATED FETCH ACTIVE", c)
        self.assertIn("gate_deferred=", c)

    def test_preregistration_records_the_reference_and_both_fail_conditions(self):
        self.assertIn("+957", T31)
        self.assertIn("FAIL CONDITION A", T31)
        self.assertIn("FAIL CONDITION B", T31)
        # the analysis must evaluate them, not just describe them
        self.assertIn("FAIL CONDITION A MET", code(T31))
        self.assertIn("FAIL CONDITION B MET", code(T31))
        self.assertIn("DIRECTIONAL PREDICTION MET", code(T31))

    def test_syntax(self):
        subprocess.run(["bash", "-n", str(REPO / "scripts" / "t31_drive_ab.sh")], check=True)


if __name__ == "__main__":
    unittest.main()
