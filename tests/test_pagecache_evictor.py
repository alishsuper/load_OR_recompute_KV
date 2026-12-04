"""tools/drive/pagecache_evictor.py (T141, 2026-10-05): keep the tier's files out of the page cache, so a "disk" load reads the disk.

Pinned, and why:
  * a settled file ends with NO pages in the cache, and a file that a load read back in is evicted AGAIN -- on the lab every
    Qwen coin load was a memory copy (T137: device read 0.0 GB), and on the pod the whole 80 GB tier fits the memory limit;
  * "ends with" is a bound, not one call (10-05, the pod's gate refused the first bundle): the pod's disk is an overlay
    mounted `volatile`, where fsync is a no-op, and a freshly written file stayed fully resident after fsync + DONTNEED. The
    evictor now flushes through a shared mapping as well, asks the kernel again after the calls, and retries a file that is
    still resident; the tests hold it to what the running evictor guarantees -- gone within GONE_WITHIN seconds of passes;
  * the mapped flush writes nothing: content and mtime are untouched (the mtime is the evictor's own key);
  * a file still being written (younger than `settle`) is left alone;
  * it never deletes or changes a file it was not given to make, and refuses the root or the home directory;
  * `--verify` reports residency without evicting; `--selftest` says whether eviction works on a filesystem and removes its files.
The tests need a real filesystem (tmpfs has no page cache to drop): they use a directory beside the repo's own files.
"""
import ast
import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
import _paths  # noqa: E402,F401 -- every tools/* subfolder on sys.path (12-04)
import pagecache_evictor as E  # noqa: E402

MB = 2 ** 20
TOOL = os.path.join(REPO, "tools", "drive", "pagecache_evictor.py")


BASE = os.environ.get("RLKV_EVICTOR_TEST_DIR") or REPO        # the pod's launcher points this at the tier's own filesystem


def no_page_cache_to_drop(path):
    try:
        out = subprocess.run(["findmnt", "-no", "FSTYPE", "-T", path], capture_output=True, text=True).stdout.strip()
    except OSError:
        return False
    return out in ("tmpfs", "ramfs") or out.startswith("nfs")


def sha(p):
    with open(p, "rb") as fh:
        return hashlib.sha256(fh.read()).hexdigest()


@unittest.skipIf(no_page_cache_to_drop(BASE), "the test directory is on tmpfs or NFS: nothing to prove there")
class Eviction(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp(prefix=".evictor_test_", dir=BASE)
        self.addCleanup(shutil.rmtree, self.d, ignore_errors=True)

    def write(self, name, mb=8):
        p = os.path.join(self.d, name)
        with open(p, "wb") as fh:
            fh.write(os.urandom(mb * MB))
        return p

    def until_gone(self, p, seen, settle=0.0, now=None):
        """Passes until `p` has no pages in the cache: (passes, files that left over those passes). Fails past GONE_WITHIN."""
        t0, passes, left = time.time(), 0, 0
        while True:
            done, _, _ = E.one_pass(self.d, seen, settle, now=now)
            passes += 1; left += done
            if E.resident_bytes(p) == 0:
                return passes, left
            self.assertLess(time.time() - t0, E.GONE_WITHIN, f"{p} is still in the page cache after {passes} passes")
            time.sleep(E.RETRY)

    def test_a_settled_file_leaves_the_cache_and_keeps_its_content(self):
        p = self.write("chunk.pt")
        digest, mtime = sha(p), os.stat(p).st_mtime_ns
        self.assertGreater(E.resident_bytes(p), 0)
        _, left = self.until_gone(p, {})
        self.assertEqual(left, 1)
        self.assertEqual(os.path.getsize(p), 8 * MB)
        self.assertEqual(os.stat(p).st_mtime_ns, mtime, "the mtime is the evictor's key: a flush must not move it")
        self.assertEqual(sha(p), digest, "the file is untouched")

    def test_a_file_that_a_load_read_back_is_evicted_again(self):
        p = self.write("chunk.pt")
        seen = {}
        self.until_gone(p, seen)
        sha(p)                                                # a load
        self.assertGreater(E.resident_bytes(p), 0)
        _, left = self.until_gone(p, seen)
        self.assertEqual(left, 1)
        done, _, _ = E.one_pass(self.d, seen, settle=0.0)
        self.assertEqual(done, 0, "nothing resident, nothing to do")

    def test_a_file_still_being_written_is_left_alone(self):
        p = self.write("growing.pt")
        done, skipped, _ = E.one_pass(self.d, {}, settle=60.0)
        self.assertEqual((done, skipped), (0, 1)); self.assertGreater(E.resident_bytes(p), 0)
        _, left = self.until_gone(p, {}, settle=60.0, now=time.time() + 120)
        self.assertEqual(left, 1)

    def test_a_file_that_is_still_resident_after_the_calls_is_counted_and_flushed_again(self):
        """The pod, 10-05: the calls succeeded and the file stayed. That must show, and the next pass must flush again."""
        p = self.write("chunk.pt")
        real, calls = E.evict, []
        E.evict = lambda path, sync=True, mapped=True: calls.append(sync) or True         # the calls "succeed"; nothing leaves
        self.addCleanup(setattr, E, "evict", real)
        seen, stats = {}, {}
        self.assertEqual(E.one_pass(self.d, seen, settle=0.0, stats=stats)[0], 0)
        self.assertEqual(stats, {"stuck": 1}); self.assertNotIn(p, seen, "not remembered as flushed")
        E.one_pass(self.d, seen, settle=0.0, stats=stats)
        self.assertEqual(calls, [True, True], "flushed again, not just advised"); self.assertEqual(stats, {"stuck": 2})
        E.evict = real
        _, left = self.until_gone(p, seen)
        self.assertEqual(left, 1); self.assertIn(p, seen)

    def test_the_mapped_flush_writes_nothing(self):
        p = self.write("chunk.pt")
        digest, st = sha(p), os.stat(p)
        self.assertTrue(E.flush_mapped(p))
        after = os.stat(p)
        self.assertEqual((after.st_size, after.st_mtime_ns), (st.st_size, st.st_mtime_ns)); self.assertEqual(sha(p), digest)
        self.assertFalse(E.flush_mapped(os.path.join(self.d, "no_such_file")))
        empty = os.path.join(self.d, "empty.pt"); open(empty, "wb").close()
        self.assertTrue(E.flush_mapped(empty))

    @unittest.skipIf(os.geteuid() == 0, "root opens any file for writing")
    def test_a_file_that_cannot_be_opened_for_writing_falls_back_to_fsync_alone(self):
        p = self.write("readonly.pt"); os.chmod(p, 0o400)
        self.assertFalse(E.flush_mapped(p)); self.assertTrue(E.evict(p))

    def test_a_file_that_vanishes_between_passes_is_forgotten_not_fatal(self):
        p = self.write("gone.pt"); seen = {}
        self.until_gone(p, seen); self.assertIn(p, seen)
        os.remove(p)
        self.assertEqual(E.one_pass(self.d, seen, settle=0.0), (0, 0, 0)); self.assertNotIn(p, seen)
        self.assertFalse(E.evict(p))

    def test_verify_reports_and_does_not_evict(self):
        p = self.write("chunk.pt")
        total, res = E.verify(self.d)
        self.assertEqual(total, 8 * MB); self.assertGreater(res, 0)
        self.assertGreater(E.resident_bytes(p), 0, "verify left it in the cache")
        r = subprocess.run([sys.executable, TOOL, self.d, "--verify"], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0); self.assertIn("resident of", r.stdout)

    def test_once_ends_with_nothing_resident_and_says_what_it_did(self):
        p = self.write("chunk.pt")
        r = subprocess.run([sys.executable, TOOL, self.d, "--once", "--settle", "0"], capture_output=True, text=True, timeout=90)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("PAGECACHE EVICTOR ACTIVE", r.stdout); self.assertIn("evicted=1", r.stdout); self.assertIn("stuck=0", r.stdout)
        self.assertRegex(r.stdout, r"passes=\d+")
        self.assertEqual(E.resident_bytes(p), 0)

    def test_the_selftest_says_whether_eviction_works_here_and_leaves_nothing_behind(self):
        bystander = self.write("chunk.pt", mb=1)
        digest = sha(bystander)
        r = subprocess.run([sys.executable, TOOL, self.d, "--selftest"], capture_output=True, text=True, timeout=300)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        line = r.stdout.strip().splitlines()[-1]
        self.assertTrue(line.startswith(f"PAGECACHE SELFTEST OK on {os.path.realpath(self.d)}: the evictor's flush -- "), line)
        self.assertIn("fsync alone -- ", line); self.assertIn("read back: the device gave ", line)
        self.assertEqual(sorted(os.listdir(self.d)), ["chunk.pt"], "its own directory is removed")
        self.assertEqual(sha(bystander), digest)

    def test_a_selftest_whose_files_never_leave_fails(self):
        real = E.evict
        E.evict = lambda path, sync=True, mapped=True: True
        self.addCleanup(setattr, E, "evict", real)
        ok, line = E.selftest(self.d, n=2, mb=1, within=0.6)
        self.assertFalse(ok); self.assertIn("PAGECACHE SELFTEST FAILED", line); self.assertIn("STILL RESIDENT", line)
        self.assertEqual(os.listdir(self.d), [])


class Refusals(unittest.TestCase):
    def test_the_root_the_home_and_a_non_directory_are_refused(self):
        for target in ("/", os.path.expanduser("~"), os.path.join(REPO, "no_such_dir")):
            for mode in ("--once", "--selftest"):
                r = subprocess.run([sys.executable, TOOL, target, mode], capture_output=True, text=True, timeout=30)
                self.assertEqual(r.returncode, 2, target); self.assertIn("refusing", r.stderr)

    def test_only_the_selftest_writes_or_removes_and_only_the_flush_opens_for_writing(self):
        """The evictor runs beside a live tier. Outside --selftest (files of its own, in a directory of its own) nothing in it
        can create, change or remove a file; the mapped flush opens for writing -- msync needs it -- and maps read-only."""
        with open(TOOL) as fh:
            src = fh.read()
        funcs = {n.name: ast.get_source_segment(src, n) for n in ast.parse(src).body if isinstance(n, ast.FunctionDef)}
        writes = ("os.remove", "os.unlink", "shutil", "os.truncate", "O_WRONLY", "O_CREAT", "O_TRUNC", '"wb"', '"w"', "os.rename", "os.write", "os.mkdir")
        for name, code in funcs.items():
            for banned in writes + ("O_RDWR",):
                if name == "selftest" and banned in ("shutil", '"wb"', "os.mkdir"):
                    continue
                if name == "flush_mapped" and banned == "O_RDWR":
                    continue
                self.assertNotIn(banned, code.replace('open(a.log, "a"', ""), f"{banned} in {name}()")
        self.assertIn("mmap.PROT_READ, mmap.MAP_SHARED", funcs["flush_mapped"]); self.assertNotIn("PROT_WRITE", src.split('"""', 2)[2])
        self.assertIn('os.path.join(root, f".evictor_selftest_{os.getpid()}")', funcs["selftest"])
        self.assertIn("shutil.rmtree(d, ignore_errors=True)", funcs["selftest"])
        self.assertIn("os.POSIX_FADV_DONTNEED", funcs["evict"]); self.assertIn("os.fsync(fd)", funcs["evict"])
        self.assertIn("flush_mapped(path)", funcs["evict"])


if __name__ == "__main__":
    unittest.main()
