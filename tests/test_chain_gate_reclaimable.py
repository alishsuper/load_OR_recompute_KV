"""The launch gate must not read a tier's RESIDUE as its OCCUPANCY (2026-09-09).

tools/chain_gate.sh refuses to hand the machine to the next runner unless /mnt/tier has room. It asked df alone,
and df at a chain boundary is systematically wrong: every runner clears the previous phase's residue before EVERY
engine (the ENOSPC guard of 09-03) but none clears after its LAST one, so an LMCache phase always hands over a tier
that looks full. Tonight T62 finishes with 55G free and 801G of its own reclaimable residue -- 856G of real
capacity -- and the gate would have refused T66, written CHAIN_GATE_REFUSED, and left the GPU idle until breakfast.

The credit is conditional: residue only counts if the runner being launched actually clears it, which the gate
establishes by reading that runner rather than assuming it.

The detection reads the runner's own source, which makes it the fragile half: a runner rewritten to clear its
residue by some other spelling would be quietly held to df again, refusing a launch on a tier that has room.
test_detection_fires_on_the_real_runner asserts the credit against the runner that actually ships, so that drift
fails here rather than at 00:40 with nobody awake.
"""
import os
import shutil
import subprocess
import tempfile
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GATE = os.path.join(REPO, "tools", "chain_gate.sh")
REAL_RUNNER = os.path.join(REPO, "scripts", "t66_write_rl.sh")

CLEARS = 'rm -rf "${LM_DISK_DIR:?}"/* 2>/dev/null || true\nrm -rf "${TIER_DIR:?}"/* 2>/dev/null || true\n'


def run_gate(free_g, residue_g, runner_body=CLEARS, runner_path=None):
    """Drive the REAL gate in a sandbox, with the host check and the disk tools stubbed.

    df/du are stubbed rather than the numbers injected, because the gate's arithmetic lives in how it parses them
    (`tail -1 | tr -dc 0-9`), and that parsing is half of what can break.
    """
    d = tempfile.mkdtemp()
    os.makedirs(os.path.join(d, "tools"))
    os.makedirs(os.path.join(d, "logs"))
    bin_ = os.path.join(d, "bin")
    os.makedirs(bin_)
    shutil.copy(GATE, os.path.join(d, "tools", "chain_gate.sh"))

    with open(os.path.join(d, "tools", "post_reboot_check.sh"), "w") as fh:
        fh.write("#!/bin/bash\necho 'host ok'\nexit 0\n")
    os.chmod(os.path.join(d, "tools", "post_reboot_check.sh"), 0o755)

    with open(os.path.join(bin_, "df"), "w") as fh:
        fh.write("#!/bin/bash\necho Avail\necho %dG\n" % free_g)
    with open(os.path.join(bin_, "du"), "w") as fh:
        # one call per residue directory; the gate sums them, so halve the total across the two
        fh.write("#!/bin/bash\nprintf '%%dG\\t%%s\\n' %d \"${!#}\"\n" % (residue_g // 2))
    with open(os.path.join(bin_, "git"), "w") as fh:
        fh.write("#!/bin/bash\nexit 0\n")
    for n in ("df", "du", "git"):
        os.chmod(os.path.join(bin_, n), 0o755)

    if runner_path is None:
        runner_path = os.path.join(d, "runner.sh")
        with open(runner_path, "w") as fh:
            fh.write("#!/bin/bash\n" + runner_body)

    env = dict(os.environ, PATH=bin_ + os.pathsep + os.environ["PATH"])
    p = subprocess.run(["bash", os.path.join(d, "tools", "chain_gate.sh"), runner_path],
                       capture_output=True, text=True, env=env, cwd=d)
    shutil.rmtree(d, ignore_errors=True)
    return p.returncode, p.stdout + p.stderr


class ChainGateCountsReclaimable(unittest.TestCase):
    def test_tonights_handoff_is_not_refused(self):
        """55G free + 801G of residue the next runner clears = a launch, not a refusal."""
        rc, out = run_gate(free_g=55, residue_g=802)
        self.assertEqual(rc, 0, "the gate refused a tier with 857G of capacity:\n" + out)
        self.assertIn("GATE PASSED", out)

    def test_df_alone_would_have_refused(self):
        """Pin the premise: without the residue credit these same numbers are a refusal."""
        rc, out = run_gate(free_g=55, residue_g=0)
        self.assertEqual(rc, 1)
        self.assertIn("REFUSE", out)

    def test_genuinely_full_tier_still_refuses(self):
        """The credit must not become a blanket pass: nothing reclaimable and no room is still a refusal."""
        rc, out = run_gate(free_g=20, residue_g=100)
        self.assertEqual(rc, 1, "a tier with 120G of total capacity was allowed to launch:\n" + out)
        self.assertIn("REFUSE", out)

    def test_runner_that_does_not_clear_gets_no_credit(self):
        """Residue is only reclaimable if the launched runner clears it; otherwise df is the truth."""
        rc, out = run_gate(free_g=55, residue_g=802, runner_body="#!/bin/bash\necho no clearing here\n")
        self.assertEqual(rc, 1, "residue was credited to a runner that never clears it:\n" + out)
        self.assertIn("REFUSE", out)

    def test_detection_fires_on_the_real_runner(self):
        """The real T66 runner must earn the residue credit -- asserted against what ships, not a fixture."""
        self.assertTrue(os.path.exists(REAL_RUNNER), REAL_RUNNER)
        rc, out = run_gate(free_g=55, residue_g=802, runner_path=REAL_RUNNER)
        self.assertEqual(rc, 0, "the gate credited no residue to the real T66 runner:\n" + out)
        self.assertIn("802G reclaimable", out)

    def test_gate_deletes_nothing(self):
        """A gate that frees disks unattended is a worse failure than the one being fixed."""
        import re
        with open(GATE, encoding="utf-8") as fh:
            seg = fh.read().split("# 2. the tier", 1)[1].split("# 3.", 1)[0]
        seg = re.sub(r"'[^']*'", "''", seg)        # the search patterns are quoted literals, not commands
        seg = re.sub(r"(?m)^\s*#.*$", "", seg)     # nor is the prose explaining them
        self.assertNotIn("rm ", seg, "chain_gate.sh deletes tier data itself; the runner must do the clearing")


if __name__ == "__main__":
    unittest.main()
