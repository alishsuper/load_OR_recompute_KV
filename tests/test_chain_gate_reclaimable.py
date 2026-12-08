"""The launch gate must not read a tier's RESIDUE as its OCCUPANCY (2026-09-09).

tools/guards/chain_gate.sh refuses to hand the machine to the next runner unless /mnt/tier has room. It asked df alone,
and df at a chain boundary is systematically wrong: every runner clears the previous phase's residue before EVERY
engine (the ENOSPC guard of 09-03) but none clears after its LAST one, so an LMCache phase always hands over a tier
that looks full. Tonight T62 finishes with 55G free and 801G of its own reclaimable residue -- 856G of real
capacity -- and the gate would have refused T66, written CHAIN_GATE_REFUSED, and left the GPU idle until breakfast.

The credit is conditional: residue only counts if the runner being launched actually clears it, which the gate
establishes by reading that runner rather than assuming it.

The detection reads the launched script's own source, which makes it the fragile half. It has already failed once
in exactly that way. The first version asked only the script named on the command line, and at 00:25 on 09-10 -- the
first time it ran for real -- it refused the T66 launch anyway: "319G free + 0G reclaimable by scripts/t66_launch.sh".
The chain hands this a LAUNCHER; the clearing lives in the runner the launcher execs. I had verified the fix by
passing the runner myself, so the dry run passed and the real path failed, and the GPU sat idle until it was noticed.

So these tests drive the REAL launcher and the REAL runner, not fixtures: a fixture would have agreed with whichever
argument I happened to imagine.
"""
import os
import shutil
import subprocess
import tempfile
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GATE = os.path.join(REPO, "tools", "guards", "chain_gate.sh")
REAL_RUNNER = os.path.join(REPO, "outdated_code", "scripts", "t66_write_rl.sh")      # 11-01: moved under outdated_code/
REAL_LAUNCHER = os.path.join(REPO, "outdated_code", "scripts", "t66_launch.sh")

CLEARS = 'find "${LM_DISK_DIR:?}" -mindepth 1 -delete 2>/dev/null || true\nfind "${TIER_DIR:?}" -mindepth 1 -delete 2>/dev/null || true\n'


def run_gate(free_g, residue_g, runner_body=CLEARS, runner_path=None):
    """Drive the REAL gate in a sandbox, with the host check and the disk tools stubbed.

    df/du are stubbed rather than the numbers injected, because the gate's arithmetic lives in how it parses them
    (`tail -1 | tr -dc 0-9`), and that parsing is half of what can break.
    """
    d = tempfile.mkdtemp()
    for _s in ("tools", "tools/analysis", "tools/cotenants", "tools/drive", "tools/figures", "tools/guards", "tools/hooks", "tools/run"):   # 12-04: tools/ in subfolders
        os.makedirs(os.path.join(d, _s), exist_ok=True)
    os.makedirs(os.path.join(d, "logs"))
    bin_ = os.path.join(d, "bin")
    os.makedirs(bin_)
    shutil.copy(GATE, os.path.join(d, "tools", "guards", "chain_gate.sh"))

    with open(os.path.join(d, "tools", "run", "post_reboot_check.sh"), "w") as fh:
        fh.write("#!/bin/bash\necho 'host ok'\nexit 0\n")
    os.chmod(os.path.join(d, "tools", "run", "post_reboot_check.sh"), 0o755)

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

    # RLKV_GATE_SKIP_SUITE: these tests check the gate's SPACE logic, not the full suite it now also runs before
    # a launch -- and without it the suite would run a test that runs the gate that runs the suite.
    # RLKV_GATE_SKIP_DRIVE (09-14, T105): the drive gate is exercised by tests/test_drive_gate.py in its own sandbox;
    # here it would need a keeper, SMART and sar, none of which are the space logic under test.
    env = dict(os.environ, PATH=bin_ + os.pathsep + os.environ["PATH"], RLKV_GATE_SKIP_SUITE="1", RLKV_GATE_SKIP_DRIVE="1",
               # RLKV_GATE_SKIP_GPU (09-19): the GPU gate is exercised by tests/test_gpu_gate.py in its own
               # sandbox; these tests are about the SPACE logic and must not depend on who is on the GPU.
               RLKV_GATE_SKIP_GPU="1")
    p = subprocess.run(["bash", os.path.join(d, "tools", "guards", "chain_gate.sh"), runner_path],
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

    def test_the_real_launcher_earns_the_credit_through_its_exec(self):
        """THE 00:25 FAILURE. chain_next launches t66_launch.sh, not t66_write_rl.sh.

        The launcher clears nothing itself -- it merges, tests, and execs the runner that owns the engine and the
        residue. Asking only the launcher scores every launcher at zero reclaimable and refuses every chain that
        goes through one, which is every chain with a side branch to merge.
        """
        self.assertTrue(os.path.exists(REAL_LAUNCHER), REAL_LAUNCHER)
        with open(REAL_LAUNCHER, encoding="utf-8") as fh:
            launcher = fh.read()
            self.assertNotIn('rm -rf "${LM_DISK_DIR:?}"', launcher, "the launcher now clears residue itself; this test's premise needs revisiting")
            self.assertNotIn('find "${LM_DISK_DIR:?}" -mindepth 1 -delete', launcher, "the launcher now clears residue itself; this test's premise needs revisiting")
        rc, out = run_gate(free_g=55, residue_g=802, runner_path=REAL_LAUNCHER)
        self.assertEqual(rc, 0, "the gate refused the real launcher on a tier with 857G of capacity:\n" + out)
        self.assertIn("802G reclaimable", out)

    def test_a_launcher_whose_runner_does_not_clear_gets_no_credit(self):
        """Following the exec must not become a blanket pass: the followed script still has to clear."""
        import tempfile
        d = tempfile.mkdtemp()
        runner = os.path.join(d, "inner.sh")
        with open(runner, "w") as fh:
            fh.write("#!/bin/bash\necho no clearing here\n")
        launcher = os.path.join(d, "outer.sh")
        with open(launcher, "w") as fh:
            fh.write("#!/bin/bash\nexec bash %s llama\n" % runner)
        rc, out = run_gate(free_g=55, residue_g=802, runner_path=launcher)
        self.assertEqual(rc, 1, "residue was credited through an exec to a runner that never clears:\n" + out)

    def test_gate_deletes_nothing(self):
        """A gate that frees disks unattended is a worse failure than the one being fixed."""
        import re
        with open(GATE, encoding="utf-8") as fh:
            seg = fh.read().split("# 2. the tier", 1)[1].split("# 3.", 1)[0]
        seg = re.sub(r"'[^']*'", "''", seg)        # the search patterns are quoted literals, not commands
        seg = re.sub(r"(?m)^\s*#.*$", "", seg)     # nor is the prose explaining them
        self.assertNotIn("rm ", seg, "chain_gate.sh deletes tier data itself; the runner must do the clearing")



class ARunnerWithNoSsdWriterNeedsNoTierRoom(unittest.TestCase):
    """12-06 (T279): the network-tier pilot was refused for 438G free on /mnt/tier, though its runner keeps no disk tier and writes
    nothing there. The gate skips the room requirement for a runner that DECLARES it ("# NO SSD WRITER:"), and for no other."""
    GATE = open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tools", "guards", "chain_gate.sh")).read()

    def test_the_exemption_is_keyed_on_the_declaration_and_sits_before_the_refusal(self):
        i = self.GATE.index("grep -q '^# NO SSD WRITER:' \"$NEXT\"")
        j = self.GATE.index('[ "$ROOM" -ge 450 ] ||')
        self.assertLess(i, j)

    def test_the_network_runner_declares_it_and_the_writer_runners_do_not(self):
        import glob
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        decl = {os.path.basename(p) for p in glob.glob(os.path.join(root, "experiments", "*", "run_*.sh"))
                if any(l.startswith("# NO SSD WRITER:") for l in open(p))}
        # 12-07: T280, the same tier three switches away; 12-08: T281, both decisions on that network (no disk tier either)
        self.assertEqual(decl, {"run_network_tier.sh", "run_twin_network.sh", "run_network_preload.sh"})

if __name__ == "__main__":
    unittest.main()
