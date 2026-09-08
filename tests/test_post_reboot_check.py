"""The reboot actually cleared the fault -- or it did not (2026-09-08).

The engine-start CUDA fault was diagnosed as the nvidia driver failing to DMA-map the 69.79 GB host offload region:
the kernel logs "Cannot map memory ... 0x1040000 pages" (17,039,360 x 4 KiB, exactly cpu_bytes_to_use) at the second
cudaHostRegister fails, and vLLM then dies in cudagraph capture reporting a cause that is not the cause. It degrades
with uptime -- 0 occurrences 08-31..09-06, 2 on 09-07, 7 on 09-08 across 14 starts -- so the remedy is a reboot and
the only question afterwards is whether it took.

These tests pin the ONE decision this guard makes: does it refuse to launch when the kernel is still failing to map?
A guard that says "fit to launch" on a box that is still broken costs three arms' machine hours, which is what the
09-08 T58 session actually lost.
"""
import os
import subprocess
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOOL = os.path.join(REPO, "tools", "post_reboot_check.sh")

# the real kernel line from 09-08 22:40:51, the second rank 0's cudaHostRegister failed
REAL_FAILURE = ("echo 'Sep 08 22:40:51 host kernel: Cannot map memory with base addr 0x7148ea000000 "
                "and size of 0x1040000 pages'")
CLEAN = "echo 'Sep 08 23:50:01 host kernel: Linux version 7.0.0-31-generic'"
MEMINFO_OK = "MemTotal:  197715908 kB\nMemAvailable: 192490200 kB\n"
MEMINFO_LOW = "MemTotal:  197715908 kB\nMemAvailable:  41943040 kB\n"   # 40 GB, under the 69.79 GB region


def run(kmsg=CLEAN, smi="true", meminfo=MEMINFO_OK):
    import tempfile
    with tempfile.NamedTemporaryFile("w", suffix=".meminfo", delete=False) as fh:
        fh.write(meminfo)
        path = fh.name
    try:
        env = dict(os.environ, RLKV_KMSG_CMD=kmsg, RLKV_SMI_COMPUTE_CMD=smi, RLKV_MEMINFO=path)
        p = subprocess.run([TOOL], capture_output=True, text=True, env=env, cwd=REPO)
        return p.returncode, p.stdout
    finally:
        os.unlink(path)


class TheRebootTook(unittest.TestCase):
    def test_a_clean_kernel_log_is_fit_to_launch(self):
        rc, out = run()
        self.assertEqual(rc, 0, out)
        self.assertIn("fit to launch", out)
        self.assertIn("no host DMA mapping failures since boot", out)

    def test_the_real_09_08_kernel_line_refuses_to_launch(self):
        rc, out = run(kmsg=REAL_FAILURE)
        self.assertEqual(rc, 1, out)
        self.assertIn("DO NOT LAUNCH", out)
        self.assertIn("cold power cycle", out,
                      "if a reboot did not clear it, the guard must name the next step, not just fail")

    def test_an_xid_error_refuses_and_says_it_is_the_gpu_itself(self):
        rc, out = run(kmsg="echo 'NVRM: Xid (PCI:0000:41:00): 79, GPU has fallen off the bus'")
        self.assertEqual(rc, 1, out)
        self.assertIn("that IS the GPU", out,
                      "an Xid is hardware; it must not be confused with the driver-state fault a reboot fixes")

    def test_too_little_memory_for_the_region_refuses(self):
        rc, out = run(meminfo=MEMINFO_LOW)
        self.assertEqual(rc, 1, out)
        self.assertIn("69.79 GB", out, "the refusal must name the size that will not fit")

    def test_someone_else_computing_warns_but_does_not_refuse(self):
        """A shared box: another user's process is a reason to ASK, not for the guard to veto unilaterally."""
        rc, out = run(smi="echo 12345")
        self.assertEqual(rc, 0, out)
        self.assertIn("check whose before launching", out)


if __name__ == "__main__":
    unittest.main()
