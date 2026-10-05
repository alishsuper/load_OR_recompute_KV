"""tools/clear_dir.sh (2026-10-06): empty a scratch directory whatever it holds, and prove it is empty.

Pinned, and why:
  * it empties a directory whose file list is LONGER than the kernel's argument limit -- the case in which `rm -rf dir/*`
    is never executed. On 10-06 01:12 that left 373 GB of a Llama-3 arm (23,868 chunk files) on the tier under a log line that
    said "cleared": the next session aborted, three arms had run on residue, and the drive probe started at the wrong
    footprint. The old form is shown failing on the same directory, so the test fails if the premise ever changes;
  * it LOOKS afterwards: an entry it cannot delete makes it exit non-zero and say how many remain;
  * it keeps the directory itself and removes dotfiles and subdirectories;
  * it refuses a path outside the allowed root, the root itself, a file, a missing path -- and any call while an engine is alive;
  * the drive probe uses it and refuses to probe on top of residue; T142's owed session is run one cell per runner call with
    the tier emptied and checked before each (the runner's own glob clear then finds nothing).
"""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOOL = os.path.join(REPO, "tools", "clear_dir.sh")
NAME = "-home-alisher-RL_KV-models-llama-3-8b-hf@2@1@%016x@bfloat16.pt"          # the shape of an LMCache chunk file's name


def read(rel):
    with open(os.path.join(REPO, rel)) as fh:
        return fh.read()


class ClearDir(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="clear_dir_test_")
        self.addCleanup(lambda: (subprocess.run(["chmod", "-R", "u+rwx", self.root]), shutil.rmtree(self.root, ignore_errors=True)))
        self.d = os.path.join(self.root, "lmcache_disk"); os.mkdir(self.d)

    def run_tool(self, *dirs, engine_re="no_such_engin[e]_xyz", root=None):
        env = dict(os.environ, RLKV_CLEAR_ROOT=root or self.root, RLKV_CLEAR_ENGINE_RE=engine_re)
        return subprocess.run(["bash", TOOL, *dirs], capture_output=True, text=True, env=env, timeout=300)

    def test_a_file_list_longer_than_the_argument_limit_is_emptied_where_the_glob_form_is_not_even_run(self):
        arg_max = int(subprocess.run(["getconf", "ARG_MAX"], capture_output=True, text=True).stdout)
        per = len(os.path.join(self.d, NAME % 0)) + 1
        n = arg_max // per + 2000                                    # 10-06: 23,868 files, 2.32 MB against 2,097,152
        for i in range(n):
            open(os.path.join(self.d, NAME % i), "w").close()
        old = subprocess.run(["bash", "-c", 'rm -rf "$1"/*', "x", self.d], capture_output=True, text=True, timeout=120)
        self.assertNotEqual(old.returncode, 0, "the premise: the glob form fails on this many files")
        self.assertIn("Argument list too long", old.stderr)
        self.assertEqual(len(os.listdir(self.d)), n, "and it deleted nothing")
        r = self.run_tool(self.d)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn(f"emptied ({n} entries removed)", r.stdout)
        self.assertEqual(os.listdir(self.d), []); self.assertTrue(os.path.isdir(self.d), "the directory itself stays")

    def test_dotfiles_and_subdirectories_go_and_several_directories_are_taken(self):
        other = os.path.join(self.root, "ssd_tier"); os.mkdir(other)
        os.makedirs(os.path.join(self.d, ".evictor_selftest_1", "deep"))
        for p in (os.path.join(self.d, ".hidden"), os.path.join(self.d, ".evictor_selftest_1", "deep", "f"), os.path.join(other, "x")):
            open(p, "w").close()
        r = self.run_tool(other, self.d)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual((os.listdir(self.d), os.listdir(other)), ([], []))
        self.assertEqual(self.run_tool(self.d).returncode, 0, "an empty directory is fine")

    @unittest.skipIf(os.geteuid() == 0, "root deletes anything")
    def test_what_it_cannot_delete_makes_it_fail_and_say_so(self):
        locked = os.path.join(self.d, "locked"); os.mkdir(locked)
        open(os.path.join(locked, "f"), "w").close(); open(os.path.join(self.d, "free"), "w").close()
        os.chmod(locked, 0o500)
        r = self.run_tool(self.d)
        self.assertEqual(r.returncode, 1)
        self.assertIn("is NOT EMPTY after clearing: 2 of 3 entries remain", r.stderr)

    def test_refusals(self):
        outside = tempfile.mkdtemp(prefix="clear_dir_outside_"); self.addCleanup(shutil.rmtree, outside, ignore_errors=True)
        keep = os.path.join(outside, "keep"); open(keep, "w").close()
        f = os.path.join(self.root, "a_file"); open(f, "w").close()
        open(os.path.join(self.d, "x"), "w").close()
        for target, why in ((outside, "not below"), (self.root, "not below"), (f, "not a directory"), (os.path.join(self.root, "nope"), "no such directory"),
                            (os.path.join(self.d, ".."), "not below")):
            r = self.run_tool(target)
            self.assertEqual(r.returncode, 2, target); self.assertIn("REFUSED", r.stderr); self.assertIn(why, r.stderr)
        r = self.run_tool(self.d, outside)                         # one bad argument refuses the whole call, before anything is deleted
        self.assertEqual(r.returncode, 2); self.assertEqual(os.listdir(self.d), ["x"])
        self.assertTrue(os.path.exists(keep)); self.assertTrue(os.path.exists(f))
        self.assertEqual(subprocess.run(["bash", TOOL], capture_output=True, text=True).returncode, 2)

    def test_it_refuses_while_an_engine_is_alive(self):
        open(os.path.join(self.d, "x"), "w").close()
        marker = f"clear_dir_fake_engine_{os.getpid()}"
        p = subprocess.Popen(["bash", "-c", f"exec -a {marker} sleep 60"])
        self.addCleanup(p.kill)
        import time; time.sleep(0.3)
        r = self.run_tool(self.d, engine_re=marker[:-1] + "[" + marker[-1] + "]")
        self.assertEqual(r.returncode, 3); self.assertIn("an engine is alive", r.stderr); self.assertEqual(os.listdir(self.d), ["x"])

    def test_the_defaults_are_the_tier_and_the_engine(self):
        t = read("tools/clear_dir.sh")
        self.assertIn("ROOT=${RLKV_CLEAR_ROOT:-/mnt/tier}", t); self.assertIn("ENGINE_RE=${RLKV_CLEAR_ENGINE_RE:-'vll[m] serv[e]'}", t)
        self.assertIn('find "$REAL" -mindepth 1 -delete', t); self.assertNotRegex(t.split("set -u", 1)[1], r"rm -rf")


class WhoUsesIt(unittest.TestCase):
    def test_the_drive_probe_clears_with_it_and_will_not_probe_on_residue(self):
        t = read("tools/drive_probe.sh")
        self.assertIn('bash tools/clear_dir.sh /mnt/tier/ssd_tier /mnt/tier/lmcache_disk 2>&1 | tee -a "$LOG"', t)
        self.assertLess(t.index("tools/clear_dir.sh"), t.index("refusing to probe on top of residue"))
        self.assertLess(t.index("refusing to probe on top of residue"), t.index("tier before the probe:"))
        self.assertNotIn("lmcache_disk/*", t)

    def test_t142s_owed_session_runs_one_cell_per_call_on_a_tier_emptied_and_checked(self):
        t = read("scripts/gated_t142b_launch.sh")
        loop = t[t.index("for CELL in"):t.index("\ndone\n", t.index("for CELL in"))]
        clear = loop.index("if ! bash tools/clear_dir.sh /mnt/tier/ssd_tier /mnt/tier/lmcache_disk")
        call = loop.index('RLKV_T142_CELLS="$CELL" bash "$RUNNER" j2 144 reverse; RC=$?')
        self.assertLess(clear, call, "emptied before every call")
        self.assertIn('echo "T142B_TIER_NOT_EMPTY', loop[clear:call]); self.assertIn("RC_ALL=1; break", loop[clear:call])
        self.assertIn("cat logs/t142_llama3_coin_j2_chain.log >> logs/t142_llama3_coin_j2_cells.log", loop)
        # the cells are the runner's own reversed order
        sys.path.insert(0, os.path.join(REPO, "tests"))
        from test_t142_llama3_coin import cell_order
        want = [c[0][len("lm_j1"):] for c in cell_order("reverse")]
        self.assertEqual(loop.split("\n", 1)[0], "for CELL in " + " ".join(want) + "; do")
        self.assertIn("RUNNER=scripts/t142_llama3_coin.sh", t)
        self.assertIn('until grep -q "=== T143 FINISHED" logs/t143_launch.log 2>/dev/null; do', t)
        self.assertIn('echo "=== T142B FINISHED (worst runner exit $RC_ALL) ===" >> "$LOG"', t)

    def test_from_the_hold_to_the_gate_it_is_t142s_launcher(self):
        cut = lambda s: s[s.index("HELD=0"):s.index('say "gate passed;')]                 # noqa: E731
        theirs = (cut(read("scripts/gated_t142_launch.sh"))
                  .replace("logs/T142_HOLD", "logs/T142B_HOLD").replace("before T142 starts", "before T142's session j2 starts")
                  .replace("REFUSED by chain_gate: T142 is NOT started", "REFUSED by chain_gate: T142's session j2 is NOT started")
                  .replace("t142 llama-3 coin cells (j1 seed 143, j2 seed 144)", "t142b llama-3 coin cells, session j2 (seed 144)")
                  .replace("=== T142 NOT RUN: the chain gate refused ===", "=== T142B NOT RUN: the chain gate refused ===")
                  .replace("ARM_ALERT.handled_t142_", "ARM_ALERT.handled_t142b_"))
        self.assertEqual(cut(read("scripts/gated_t142b_launch.sh")), theirs)

    def test_the_runner_reads_the_cell_filter_the_launcher_sets(self):
        r = read("scripts/t142_llama3_coin.sh")
        self.assertIn('if [ -n "${RLKV_T142_CELLS:-}" ]; then case " $RLKV_T142_CELLS " in *" ${1#$LMP} "*) ;;', r)


if __name__ == "__main__":
    unittest.main()
