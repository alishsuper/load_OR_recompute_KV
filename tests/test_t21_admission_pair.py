"""T21's runner must differ from its control in the ADMISSION variable and nothing else.

The fetch gate is fixed at 256 MB in BOTH arms here -- T21 is not a gate experiment. If the gate
env leaked into only one arm the pair would measure two things at once, which is the exact failure
the pairing gate's one_variable check exists to catch.
"""
import re
import subprocess
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
RUN = (REPO / "scripts" / "t21_admission_pair.sh").read_text()
T31 = (REPO / "scripts" / "t31_drive_ab.sh").read_text()


def code(t):
    return "\n".join(l for l in t.splitlines() if not l.lstrip().startswith("#"))


class TestT21Runner(unittest.TestCase):
    def test_syntax(self):
        subprocess.run(["bash", "-n", str(REPO / "scripts" / "t21_admission_pair.sh")], check=True)

    def test_the_gate_is_in_BOTH_arms_and_is_not_the_variable(self):
        c = code(RUN)
        self.assertIn('BASE_ENV="RLKV_FETCH_GATE_BYTES=268435456"', c)
        self.assertIn('run_guarded "$KEEP" first none "$BASE_ENV"', c)
        self.assertIn('run_guarded "$GATE" second "$KEEP" "$BASE_ENV $GATE_ENV"', c)

    def test_admission_is_the_only_differing_variable(self):
        c = code(RUN)
        m = re.search(r'^GATE_ENV="([^"]*)"', c, re.M)
        self.assertIsNotNone(m, "GATE_ENV must be set")
        for tok in m.group(1).split():
            self.assertTrue(tok.startswith("RLKV_STORE_ADMIT_"),
                            f"{tok} is not an admission variable — the pair would test two things")

    def test_treatment_threshold_is_two(self):
        self.assertIn("RLKV_STORE_ADMIT_SEEN=2", code(RUN))

    def test_control_arm_leaves_admission_off(self):
        """The control must NOT set the admission var at all; production defaults to 0."""
        c = code(RUN)
        base = re.search(r'^BASE_ENV="([^"]*)"', c, re.M).group(1)
        self.assertNotIn("ADMIT", base)

    def test_arm_tags_are_new_and_overwrite_nothing_banked(self):
        c = code(RUN)
        self.assertIn("KEEP=storeall_t21; GATE=admit_t21", c)
        for banked in ("belady_rec_cr", "gated_cr", "belady_rec_g10", "gated_g10"):
            self.assertNotIn(banked, c)

    def test_runs_on_the_crucial_with_the_rescaled_guard(self):
        c = code(RUN)
        self.assertIn("TIER_DIR=/mnt/tier/ssd_tier", c)
        self.assertIsNotNone(re.search(r"^ABS_LIMIT=20\b", c, re.M))
        self.assertIn("REL_LIMIT=1.4", c)
        self.assertIn("NVME_TEMP_FIELD=4 tools/cool_down.sh", c)

    def test_verify_by_effect_checks_the_ADMISSION_banner_not_the_gate_banner(self):
        c = code(RUN)
        self.assertIn("STORE ADMISSION ACTIVE", c)
        self.assertIn("store_declined_admission", c)
        self.assertNotIn("CONGESTION-GATED FETCH ACTIVE", c)

    def test_load_bearing_config_is_verbatim_from_t31(self):
        for frag in (
            "RLKV_MODEL=$PWD/models/llama-2-7b-hf",
            "SSD_BYTES=429496729600 DRAM_BYTES=69793218560 KV_CACHE_BYTES=17179869184",
            "CONCURRENCY=8 MAX_NUM_SEQS=4 TENSOR_PARALLEL=2",
            "data/workload/hiloc4800L/requests.jsonl",
            'MILESTONES="600 1200 1800 2400 3000 3600 4200"',
        ):
            self.assertIn(frag, code(T31), f"T31 changed: {frag}")
            self.assertIn(frag, code(RUN), f"T21 diverged: {frag}")

    def test_preregistration_and_both_fail_conditions_are_evaluated(self):
        self.assertIn("FAIL A", RUN)
        self.assertIn("FAIL B", RUN)
        self.assertIn("FAIL CONDITION A MET", code(RUN))
        self.assertIn("CONSTRAINT MET", code(RUN))

    def test_uses_its_own_port_and_lock(self):
        c = code(RUN)
        self.assertIn("PORT=8061", c)
        self.assertIn("LOCK=logs/.t21_admission_pair.lock", c)
        self.assertNotIn("PORT=8059", c)


if __name__ == "__main__":
    unittest.main()
