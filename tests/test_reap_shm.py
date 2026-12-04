"""reap_shm.sh: contract tests.

A vLLM engine mmaps its DRAM offload region into /dev/shm (65 GB on our config).
The file is unlinked on a CLEAN exit -- but our teardown uses `pkill -9`, so every
wedged engine leaks 65 GB of a 150 GB tmpfs. Three such leaks wedged the chain on
2026-08-26 13:45: none_low2_v8's engine died with `OSError: [Errno 14] Bad address`
90 s into its run.

The property that must never break is the safety one, tested first: a region that
is still mapped by a live process must NEVER be removed. Reaping a live engine's
backing store would take down a running arm -- a far worse failure than the leak.
"""
import os
import subprocess
import tempfile
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REAP = os.path.join(REPO, "tools", "run", "reap_shm.sh")


class ReapShmTest(unittest.TestCase):
    def _run(self):
        return subprocess.run(["bash", REAP], capture_output=True, text=True, timeout=120)

    def test_exits_clean_and_reports_when_there_is_nothing_to_do(self):
        r = self._run()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("/dev/shm now:", r.stdout)

    def test_never_removes_a_region_a_live_process_maps(self):
        """The safety property. A live mapping must survive the reaper."""
        import mmap
        path = "/dev/shm/vllm_offload_pytest-live-guard.mmap"
        with open(path, "wb") as f:
            f.write(b"\0" * 4096)
        fd = os.open(path, os.O_RDWR)
        try:
            mm = mmap.mmap(fd, 4096)          # this process now maps it
            try:
                r = self._run()
                self.assertTrue(os.path.exists(path),
                                "reaper deleted a region that was still mapped")
                self.assertIn("keeping", r.stdout)
            finally:
                mm.close()
        finally:
            os.close(fd)
            if os.path.exists(path):
                os.unlink(path)

    def test_removes_an_orphaned_region(self):
        path = "/dev/shm/vllm_offload_pytest-orphan.mmap"
        with open(path, "wb") as f:
            f.write(b"\0" * 4096)
        try:
            r = self._run()
            self.assertFalse(os.path.exists(path), "orphaned region was not reaped")
            self.assertIn("reaped", r.stdout)
        finally:
            if os.path.exists(path):
                os.unlink(path)

    def test_leaves_unrelated_shm_files_alone(self):
        """Only vLLM offload regions are in scope; psm_* belong to torch/multiprocessing."""
        path = "/dev/shm/psm_pytest_unrelated"
        with open(path, "wb") as f:
            f.write(b"\0" * 128)
        try:
            self._run()
            self.assertTrue(os.path.exists(path), "reaper touched an unrelated shm file")
        finally:
            if os.path.exists(path):
                os.unlink(path)


if __name__ == "__main__":
    unittest.main()
