"""T73 -- LMCache 0.5.4's eviction crash is THEIR defect: reproduced with LMCache's own classes, no rlkv module loaded, no GPU.

The harness (tools/t73_eviction_repro.py) is run in the engine's venv as a subprocess, as tests/test_lmcache_hook_real.py runs
its probes; skipped where that venv is absent. The forced window is deterministic and is asserted; the storm is a rate and is
only required to run clean (its control, with re-stores refused, must see no missing file).
The tabulation (tools/t73_tabulate.py) is tested on text: the guard's banner names FileNotFoundError in a sentence, which
is not a crash -- the first pass over the logs counted 452 crashes that way.
"""
import json
import os
import subprocess
import sys
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PY = os.path.join(REPO, ".venv_lmcache", "bin", "python3")
HARNESS = os.path.join(REPO, "tools", "t73_eviction_repro.py")
sys.path.insert(0, os.path.join(REPO, "tools"))
import t73_tabulate as T  # noqa: E402


def run(*args, timeout=240):
    env = dict(os.environ, CUDA_VISIBLE_DEVICES="")
    r = subprocess.run([PY, HARNESS, *args], cwd=REPO, env=env, capture_output=True, text=True, timeout=timeout)
    lines = [ln for ln in r.stdout.splitlines() if ln.startswith("{")]
    assert lines, f"no JSON from the harness: rc {r.returncode}\n{r.stdout[-800:]}\n{r.stderr[-1500:]}"
    return json.loads(lines[-1])


@unittest.skipUnless(os.path.exists(PY), "LMCache venv not present")
class TheirDefect(unittest.TestCase):
    def test_the_forced_window_raises_from_lmcache_own_remove_with_none_of_our_code_loaded(self):
        out = run("window")
        self.assertFalse(out["rlkv_loaded"], "the question is whose defect this is; nothing of ours may be loaded")
        self.assertFalse(out["guard"])
        self.assertEqual(out["lmcache"], "0.5.4")
        self.assertTrue(out["after_window"]["K_in_dict"], "the re-stored key is back in the dict")
        self.assertFalse(out["after_window"]["K_file_exists"], "... and its file is gone: the competing eviction removed the rewrite")
        self.assertEqual(out["third_store"], "FileNotFoundError", "the next eviction of that key kills the worker")
        self.assertTrue(out["raised_from"].endswith("LocalDiskBackend.remove"))
        self.assertIn("No such file or directory", out["error"])

    def test_under_our_guard_the_same_window_is_a_counted_no_op(self):
        """What every arm since 09-08 does with it (rlkv_lmcache_gate.install_crash_guard): the C5 sentence."""
        out = run("window", "--with-guard")
        self.assertTrue(out["guard"])
        self.assertFalse(out["after_window"]["K_file_exists"])
        self.assertEqual(out["third_store"], "no error")
        self.assertEqual(out["evict_missing_file"], 1, "the swallowed eviction is counted, once")

    def test_the_storm_runs_clean_and_its_control_sees_no_missing_file(self):
        """Short runs: the rate itself is the note's number (20 s, four threads); here only the shape. With re-stores refused
        (our T54 behaviour) the window cannot open, so the control must count zero."""
        out = run("storm", "--seconds", "3", "--threads", "2", "--cap-chunks", "16", "--workset", "64")
        self.assertEqual(out["other_errors"], 0, out)
        self.assertFalse(out["rlkv_loaded"])
        self.assertGreater(out["writes"], 0, out)
        if out["writes"] > 16:        # the cap was reached, so LMCache must have evicted (on a loaded box three seconds may not get there)
            self.assertGreater(out["removes"], 0, out)
        ctl = run("storm", "--seconds", "3", "--threads", "2", "--cap-chunks", "16", "--workset", "64", "--skip-present")
        self.assertEqual(ctl["missing_file_errors"], 0, ctl)
        self.assertGreater(ctl["skipped_present"], 0, ctl)
        if ctl["writes"] > 16:
            self.assertGreater(ctl["removes"], 0, ctl)


class Tabulation(unittest.TestCase):
    BANNER = ("(Worker_TP0 pid=1) RLKV: LMCACHE EVICTION CRASH GUARD ACTIVE (LocalDiskBackend.remove swallows a missing file and counts it in "
              "evict_missing_file; upstream 0.5.4 raises FileNotFoundError there and kills the worker). This is the ONLY change made to an ungated baseline arm.\n")

    def test_the_banner_alone_is_a_guarded_arm_with_the_count_unknown(self):
        row = T.classify_text(self.BANNER)
        self.assertTrue(row["banner"]); self.assertFalse(row["stats"]); self.assertFalse(row["crash"], "a sentence, not a traceback")
        self.assertIsNone(row["evict_missing_file"]); self.assertFalse(row["tp2"])

    def test_the_stats_line_carries_the_count_and_the_store_path(self):
        text = self.BANNER + ("(Worker_TP1 pid=2) RLKV-LMCACHE gate stats: gate_deferred=0 reads=3 put_skip_existing_on=0 put_skip_existing=0 "
                              "admit_min_touch=3 admit_offers=120 evict_missing_file=2 final=1\n")
        row = T.classify_text(text)
        self.assertTrue(row["stats"]); self.assertEqual(row["evict_missing_file"], 2); self.assertEqual(row["skip_present"], 0)
        self.assertTrue(row["store_wrapper"]); self.assertTrue(row["tp2"]); self.assertFalse(row["crash"])

    def test_a_stats_line_without_the_key_is_zero_events(self):
        row = T.classify_text(self.BANNER + "RLKV-LMCACHE gate stats: gate_deferred=0 reads=3 final=1\n")
        self.assertEqual(row["evict_missing_file"], 0); self.assertIsNone(row["skip_present"]); self.assertFalse(row["store_wrapper"])

    def test_the_traceback_is_a_crash(self):
        text = ("(Worker_TP0 pid=1) ERROR 09-07 06:39:25 [multiproc_executor.py:1018]     os.remove(path)\n"
                "(Worker_TP0 pid=1) ERROR 09-07 06:39:25 [multiproc_executor.py:1018] FileNotFoundError: [Errno 2] No such file or directory: '/mnt/tier/x.pt'\n")
        row = T.classify_text(text)
        self.assertTrue(row["crash"]); self.assertFalse(row["banner"])

    def test_the_summary_classes_add_up(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            for name, text in (("lm_a", self.BANNER), ("lm_b", self.BANNER + "RLKV-LMCACHE gate stats: evict_missing_file=1 put_skip_existing_on=0 admit_offers=1 final=1\n"),
                               ("lm_c", "ERROR x\nFileNotFoundError: [Errno 2] gone\n"), ("lm_d", "nothing of ours\n")):
                with open(os.path.join(d, f"serve_lmcache_{name}.log"), "w") as fh:
                    fh.write(text)
            import glob
            rows, s = T.tabulate(glob.glob(os.path.join(d, "serve_lmcache_lm_*.log")))
        self.assertEqual(s["serve_logs"], 4); self.assertEqual(s["guarded"], 2); self.assertEqual(s["unguarded"], 2)
        self.assertEqual(s["crashed"], ["lm_c"]); self.assertEqual(s["counted"], 1); self.assertEqual(s["counted_nonzero"], [("lm_b", 1)])
        self.assertEqual(s["guarded_uncounted"], 1); self.assertEqual(s["counted_restore_path_upstream"], 1)
        self.assertIn("| crashed (the traceback) | 1 | lm_c", T.render(s))


if __name__ == "__main__":
    unittest.main()
