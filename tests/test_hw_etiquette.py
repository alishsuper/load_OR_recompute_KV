"""
Exit criterion for hw_etiquette.py (per spec): can be pointed at a
synthetic "busy" GPU/DRAM/CPU state and correctly aborts or throttles.
"""
import os
import unittest
from unittest import mock

import hw_etiquette as hwe


class TestGpuCheck(unittest.TestCase):
    def test_foreign_process_aborts(self):
        other_uid = os.getuid() + 1
        csv_out = "12345, 8000\n"
        with mock.patch.object(hwe, "_run", return_value=csv_out), \
             mock.patch("os.stat") as mock_stat:
            mock_stat.return_value.st_uid = other_uid
            result = hwe.check_gpu()
        self.assertEqual(result.verdict, "abort")

    def test_own_process_passes(self):
        my_uid = os.getuid()
        csv_out = "12345, 8000\n"
        with mock.patch.object(hwe, "_run", return_value=csv_out), \
             mock.patch("os.stat") as mock_stat:
            mock_stat.return_value.st_uid = my_uid
            result = hwe.check_gpu()
        self.assertEqual(result.verdict, "pass")

    def test_empty_gpu_passes(self):
        with mock.patch.object(hwe, "_run", return_value=""), \
             mock.patch.object(hwe, "_gpu_preflight") as gp:
            gp.return_value.read_state.return_value = ([(0, 38, 0, 36, "Enabled"), (1, 15, 0, 32, "Enabled")], [])
            gp.return_value.MEM_MIB_MAX = 1024
            result = hwe.check_gpu()
        self.assertEqual(result.verdict, "pass")


class TestGpuScope(unittest.TestCase):
    """09-19: this asked about GPU_INDEX (0) ALONE while every serving arm runs --tensor-parallel-size 2, so anything
    that landed on gpu1 was invisible to all six runners that call this file. The box turned out not to be exclusive:
    a lingering user session's lazy-loading app allocates on whichever device it is pointed at."""

    def test_the_default_scope_asks_about_every_gpu(self):
        seen = {}

        def fake_run(cmd):
            seen["cmd"] = cmd
            return ""

        with mock.patch.object(hwe, "_run", fake_run), mock.patch.object(hwe, "_gpu_preflight") as gp:
            gp.return_value.read_state.return_value = ([], [])
            gp.return_value.MEM_MIB_MAX = 1024
            result = hwe.check_gpu()
        self.assertFalse(any(a.startswith("--id=") for a in seen["cmd"]),
                         "a per-GPU query cannot see the other GPU of a TP=2 arm")
        self.assertIn("all GPUs", result.detail)

    def test_a_caller_that_really_means_one_gpu_can_still_say_so(self):
        seen = {}

        def fake_run(cmd):
            seen["cmd"] = cmd
            return ""

        with mock.patch.object(hwe, "_run", fake_run), mock.patch.object(hwe, "_gpu_preflight") as gp:
            gp.return_value.read_state.return_value = ([], [])
            gp.return_value.MEM_MIB_MAX = 1024
            hwe.check_gpu(gpu_index=1, scope="index")
        self.assertIn("--id=1", seen["cmd"])

    def test_memory_held_with_no_process_aborts(self):
        """An orphaned allocation names no pid, so the ownership query above says nothing, and it still breaks the
        next engine (09-08: 'memory was not released')."""
        with mock.patch.object(hwe, "_run", return_value=""), \
             mock.patch.object(hwe, "_gpu_preflight") as gp:
            gp.return_value.read_state.return_value = ([(0, 9000, 0, 45, "Enabled"), (1, 15, 0, 40, "Enabled")], [])
            gp.return_value.MEM_MIB_MAX = 1024
            result = hwe.check_gpu()
        self.assertEqual(result.verdict, "abort")
        self.assertIn("gpu0 9000 MiB", result.detail)

    def test_our_own_engines_memory_is_not_an_orphan(self):
        """Mid-run the monitor calls this while OUR engine holds 23.7 GB. That is the run, not a leak."""
        with mock.patch.object(hwe, "_run", return_value="307888, 23716\n"), \
             mock.patch("os.stat") as st, mock.patch.object(hwe, "_gpu_preflight") as gp:
            st.return_value.st_uid = os.getuid()
            gp.return_value.read_state.return_value = ([(0, 23716, 100, 82, "Enabled")], ["307888"])
            gp.return_value.MEM_MIB_MAX = 1024
            result = hwe.check_gpu()
        self.assertEqual(result.verdict, "pass")
        gp.return_value.read_state.assert_not_called()

    def test_a_broken_orphan_check_never_overturns_the_answer_already_reached(self):
        with mock.patch.object(hwe, "_run", return_value=""), \
             mock.patch.object(hwe, "_gpu_preflight", side_effect=ImportError("no tools/ on this path")):
            result = hwe.check_gpu()
        self.assertEqual(result.verdict, "pass")


def _idle_budget(total: int) -> int:
    """What check_dram would grant on a machine with nothing else running."""
    return min(int(total * hwe.DRAM_TIER_CEILING_FRACTION),
               total - hwe.DRAM_SAFETY_MARGIN_BYTES)


class TestDramCheck(unittest.TestCase):
    def test_memory_pressure_shrinks_budget(self):
        # 188GB total, only 15GB available -> below safety margin -> abort
        fake_meminfo = {"MemTotal": 188 * 1024**3, "MemAvailable": 15 * 1024**3}
        with mock.patch.object(hwe, "_read_meminfo", return_value=fake_meminfo):
            result = hwe.check_dram()
        self.assertEqual(result.verdict, "abort")

    def test_moderate_pressure_throttles(self):
        # 88GB in use by someone else. Budget = 100 - 20 = 80GB, well under
        # what an idle machine would grant, so this is foreign pressure.
        fake_meminfo = {"MemTotal": 188 * 1024**3, "MemAvailable": 100 * 1024**3}
        with mock.patch.object(hwe, "_read_meminfo", return_value=fake_meminfo):
            result = hwe.check_dram()
        self.assertEqual(result.verdict, "throttle")
        self.assertLess(result.dram_budget_bytes, _idle_budget(188 * 1024**3))

    def test_plenty_free_passes_at_ceiling(self):
        # Derived from the constants, not hardcoded: the 65% cap was lifted on
        # 2026-08-07 and this test previously encoded it, so it broke when the
        # ceiling moved. It should assert the POLICY, not one setting of it.
        fake_meminfo = {"MemTotal": 188 * 1024**3, "MemAvailable": 183 * 1024**3}
        with mock.patch.object(hwe, "_read_meminfo", return_value=fake_meminfo):
            result = hwe.check_dram()
        self.assertEqual(result.verdict, "pass")
        expected = min(int(188 * 1024**3 * hwe.DRAM_TIER_CEILING_FRACTION),
                       183 * 1024**3 - hwe.DRAM_SAFETY_MARGIN_BYTES)
        self.assertAlmostEqual(result.dram_budget_bytes, expected, delta=1024**3)

    def test_safety_margin_always_reserved(self):
        # The etiquette guarantee that survived the cap being lifted: never
        # claim memory the other users on this box need.
        total = 188 * 1024**3
        fake_meminfo = {"MemTotal": total, "MemAvailable": total}
        with mock.patch.object(hwe, "_read_meminfo", return_value=fake_meminfo):
            result = hwe.check_dram()
        self.assertEqual(result.verdict, "pass")
        self.assertLessEqual(
            result.dram_budget_bytes, total - hwe.DRAM_SAFETY_MARGIN_BYTES)


class TestCpuCheck(unittest.TestCase):
    def test_high_load_throttles(self):
        with mock.patch("os.getloadavg", return_value=(40.0, 40.0, 40.0)), \
             mock.patch("os.cpu_count", return_value=48):
            result = hwe.check_cpu()
        self.assertEqual(result.verdict, "throttle")

    def test_idle_passes(self):
        with mock.patch("os.getloadavg", return_value=(0.1, 0.1, 0.1)), \
             mock.patch("os.cpu_count", return_value=48):
            result = hwe.check_cpu()
        self.assertEqual(result.verdict, "pass")


class TestDiskCheck(unittest.TestCase):
    def test_low_disk_aborts(self):
        fake_usage = mock.Mock(free=50 * 1024**3)  # below 200GB floor
        with mock.patch("shutil.disk_usage", return_value=fake_usage):
            result = hwe.check_disk()
        self.assertEqual(result.verdict, "abort")

    def test_plenty_disk_passes(self):
        fake_usage = mock.Mock(free=1_600 * 1024**3)
        with mock.patch("shutil.disk_usage", return_value=fake_usage):
            result = hwe.check_disk()
        self.assertEqual(result.verdict, "pass")


class TestPreflightAggregate(unittest.TestCase):
    def test_any_abort_raises(self):
        with mock.patch.object(hwe, "check_gpu", return_value=hwe.CheckResult("pass", "")), \
             mock.patch.object(hwe, "check_dram", return_value=hwe.CheckResult("pass", "", dram_budget_bytes=1)), \
             mock.patch.object(hwe, "check_cpu", return_value=hwe.CheckResult("pass", "")), \
             mock.patch.object(hwe, "check_disk", return_value=hwe.CheckResult("abort", "disk full")):
            with self.assertRaises(hwe.EtiquetteViolation):
                hwe.preflight(raise_on_abort=True)



class TestShmCheck(unittest.TestCase):
    """/dev/shm exhaustion killed three engine startups; guard it."""

    def test_full_shm_aborts(self):
        fake = mock.Mock(total=95 * 1024**3, free=1 * 1024**3)
        with mock.patch("shutil.disk_usage", return_value=fake), \
             mock.patch("glob.glob", return_value=[]):
            self.assertEqual(hwe.check_shm().verdict, "abort")

    def test_leaked_mmap_files_throttle(self):
        fake = mock.Mock(total=95 * 1024**3, free=90 * 1024**3)
        with mock.patch("shutil.disk_usage", return_value=fake), \
             mock.patch("glob.glob", return_value=["a", "b", "c", "d"]):
            self.assertEqual(hwe.check_shm().verdict, "throttle")

    def test_clean_shm_passes(self):
        fake = mock.Mock(total=95 * 1024**3, free=95 * 1024**3)
        with mock.patch("shutil.disk_usage", return_value=fake), \
             mock.patch("glob.glob", return_value=[]):
            self.assertEqual(hwe.check_shm().verdict, "pass")


if __name__ == "__main__":
    unittest.main()
