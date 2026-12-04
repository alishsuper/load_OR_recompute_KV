"""Refuse to start an engine on a GPU that is not free (2026-09-08).

T58's first arm needed three attempts -- a CUDA fault in cudagraph capture, then an engine that never became ready,
then success -- and the GPU state before ALL THREE was identical and clean: 38 MiB, 0%, no compute processes. So this
guard deliberately does NOT try to predict that flake; a rule of "never start after a CUDA error" would have abandoned
an arm that then ran perfectly.

It catches what the flake is easily confused with: starting on a GPU an earlier engine still holds. Tonight's reap at
17:14 had to force-kill a process, so that scenario is real.

Every threshold here is measured, and the tests use the measured states verbatim.
"""
import os
import subprocess
import sys
import tempfile
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
import _paths  # noqa: E402,F401 -- every tools/* subfolder on sys.path (12-04)
import gpu_preflight as gp  # noqa: E402

TOOL = os.path.join(REPO, "tools", "run", "gpu_preflight.py")

# measured on this machine, 09-08, before all three of T58's attempts
IDLE = "0, 38, 0, 41, Enabled\n1, 38, 0, 39, Enabled\n---PROCS---\n"
# measured while T58's arm 1 was serving
BUSY = "0, 23716, 100, 82, Enabled\n1, 23693, 100, 72, Enabled\n---PROCS---\n307888\n307889\n"


def smi(body):
    d = tempfile.mkdtemp()
    p = os.path.join(d, "smi.txt")
    open(p, "w").write(body)
    return p


class TheMeasuredStates(unittest.TestCase):
    def test_the_idle_state_before_all_three_attempts_is_READY(self):
        ok, lines = gp.check(*gp.read_state(smi(IDLE)))
        self.assertTrue(ok, "\n".join(lines))

    def test_a_held_engine_is_NOT_READY_and_names_the_pids_to_reap(self):
        ok, lines = gp.check(*gp.read_state(smi(BUSY)))
        self.assertFalse(ok)
        joined = "\n".join(lines)
        self.assertIn("307888", joined, "the guard must name the pids: the rule is to reap BY PID, never by pattern")
        self.assertIn("307889", joined)
        self.assertIn("23716 MiB", joined)

    def test_the_thresholds_sit_between_the_two_measured_states(self):
        self.assertGreater(gp.MEM_MIB_MAX, 38, "must not fire on the measured idle state")
        self.assertLess(gp.MEM_MIB_MAX, 23693, "must fire on a held engine")
        self.assertGreater(gp.UTIL_MAX, 0)
        self.assertLess(gp.UTIL_MAX, 100)


class WhatItDeliberatelyDoesNotDo(unittest.TestCase):
    def test_temperature_alone_never_blocks(self):
        """A blocking temperature bar would be a guess, and a wrong guess stalls the queue rather than saving an arm."""
        hot = "0, 38, 0, 88, Enabled\n1, 38, 0, 86, Enabled\n---PROCS---\n"
        ok, lines = gp.check(*gp.read_state(smi(hot)))
        self.assertTrue(ok, "hot but idle is still ready")
        self.assertIn("not blocking", "\n".join(lines))

    def test_it_does_not_look_at_past_cuda_errors_at_all(self):
        src = open(TOOL).read()
        self.assertIn("does NOT try to predict the flake", src)
        self.assertNotIn("AcceleratorError", src, "predicting the transient is the classifier's job, not this guard's")


class FailureModes(unittest.TestCase):
    def test_an_unresponsive_nvidia_smi_is_NOT_READY_rather_than_assumed_fine(self):
        ok, lines = gp.check(None, None)
        self.assertFalse(ok)
        self.assertIn("do not start an engine blind", "\n".join(lines))

    def test_memory_held_with_no_process_is_still_caught(self):
        """An orphaned allocation shows no pid but still breaks the next engine."""
        orphan = "0, 9000, 0, 45, Enabled\n1, 38, 0, 40, Enabled\n---PROCS---\n"
        ok, lines = gp.check(*gp.read_state(smi(orphan)))
        self.assertFalse(ok)
        self.assertIn("memory was not released", "\n".join(lines))

    def test_no_gpus_reported_is_NOT_READY(self):
        ok, _ = gp.check([], [])
        self.assertFalse(ok)

    def test_every_failure_says_what_to_do(self):
        for state in (BUSY, "0, 9000, 0, 45, Enabled\n---PROCS---\n"):
            ok, lines = gp.check(*gp.read_state(smi(state)))
            self.assertFalse(ok)
            self.assertTrue(any(len(l) > 40 and not l.startswith(("PASS", "FAIL")) or "reap" in l or "released" in l
                                for l in lines), "a guard that only says NO gets overridden")


class Cli(unittest.TestCase):
    def test_exit_codes(self):
        self.assertEqual(subprocess.run([sys.executable, TOOL, "--smi-file", smi(IDLE)],
                                        capture_output=True, timeout=120).returncode, 0)
        self.assertEqual(subprocess.run([sys.executable, TOOL, "--smi-file", smi(BUSY)],
                                        capture_output=True, timeout=120).returncode, 1)

    def test_quiet_prints_nothing_when_ready(self):
        r = subprocess.run([sys.executable, TOOL, "--smi-file", smi(IDLE), "--quiet"],
                           capture_output=True, text=True, timeout=120)
        self.assertEqual(r.stdout.strip(), "", "a guard that chatters on success gets ignored on failure")


class PersistenceMode(unittest.TestCase):
    """09-08: persistence_mode DEFAULTS TO DISABLED ON EVERY BOOT, and nothing in the preflight noticed. With it off,
    seven engine starts in seven failed in vLLM's cudagraph capture, after four succeeded that morning when they were
    spread over nine hours. That is correlation, not proof -- so it warns rather than blocks, and escalates on request."""

    OFF = "0, 38, 0, 41, Disabled\n1, 38, 0, 39, Disabled\n---PROCS---\n"

    def test_disabled_persistence_warns_but_does_not_block_by_default(self):
        ok, lines = gp.check(*gp.read_state(smi(self.OFF)))
        self.assertTrue(ok, "an unproven hypothesis must not block a run")
        joined = "\n".join(lines)
        self.assertIn("WARN", joined)
        self.assertIn("sudo nvidia-smi -pm 1", joined, "a warning without the remedy is noise")
        self.assertIn("resets to Disabled on every boot", joined, "the recurrence is the point")

    def test_it_can_be_escalated_to_a_hard_failure(self):
        ok, lines = gp.check(*gp.read_state(smi(self.OFF)), require_persistence=True)
        self.assertFalse(ok)
        self.assertIn("FAIL", "\n".join(lines))

    def test_enabled_persistence_passes_and_still_says_a_reboot_resets_it(self):
        ok, lines = gp.check(*gp.read_state(smi(IDLE)))
        self.assertTrue(ok)
        self.assertIn("resets to Disabled on every boot", "\n".join(lines))

    def test_an_smi_without_the_column_does_not_invent_a_verdict(self):
        """Older callers query four fields; absence of the column must not read as Disabled."""
        four = "0, 38, 0, 41\n1, 38, 0, 39\n---PROCS---\n"
        ok, lines = gp.check(*gp.read_state(smi(four)))
        self.assertTrue(ok)
        self.assertNotIn("persistence", "\n".join(lines).lower())


if __name__ == "__main__":
    unittest.main()
