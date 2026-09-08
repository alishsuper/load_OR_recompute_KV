"""Every failure signature we have already paid to learn, recognised in one line (2026-09-08).

T58's first arm died and the chain log said only "attempt 1 failed (rc=1)". The cause -- a CUDA fault in vLLM's
cudagraph capture, the known Llama TP=2 start flake -- was forty lines into a 65 KB serve log behind the engine's config
dump, and finding it took most of an hour. That hour has now been paid three times this week: once for the LMCache
eviction crash (twice, actually, since the guard was absent both times) and once for ENOSPC in September.

These tests pin the classifier against the REAL logs of those failures, not synthetic ones. If a signature stops
matching its own historical evidence, that is the test failing, and the next person pays the hour again.
"""
import os
import subprocess
import sys
import tempfile
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
import classify_arm_failure as caf  # noqa: E402

TOOL = os.path.join(REPO, "tools", "classify_arm_failure.py")

# The actual logs, kept as evidence. A missing one skips rather than fails: they are run artefacts, not fixtures.
REAL = [
    # The live serve log is OVERWRITTEN on every retry -- attempt 3 destroyed attempt 1's traceback at 17:36 -- so the
    # CUDA specimen is kept as a fixture. The other three are still live logs and are read as such.
    ("tests/fixtures/cudagraph_capture_t58_20260908.log", "cudagraph_capture", "T58's first arm, 09-08 16:35"),
    ("logs/serve_lmcache_lm_c10_disk.log", "lmcache_evict_crash", "T49 c10's disk arm, 09-08 03:18"),
    ("logs/serve_lmcache_lm_c9_disk.log", "lmcache_evict_crash", "T49 c9's disk arm, 09-07 06:39"),
    ("results/invalid/t34a_enospc_2026-09-03/serve_standard_lru_belady_rec_c4.log", "enospc", "T34a, 09-03"),
]


class AgainstOurOwnHistory(unittest.TestCase):
    def test_every_failure_we_have_actually_had_is_recognised(self):
        checked = 0
        for rel, expect, when in REAL:
            path = os.path.join(REPO, rel)
            if not os.path.exists(path):
                continue
            key, meaning, advice = caf.classify(open(path, errors="ignore").read())
            self.assertEqual(key, expect, f"{rel} ({when}) should classify as {expect}, got {key}")
            self.assertTrue(meaning and advice, f"{rel}: a classification with no advice is half a diagnosis")
            checked += 1
        self.assertGreaterEqual(checked, 2, "the real logs are the evidence; at least two must be present to test against")


class Precision(unittest.TestCase):
    def test_a_HEALTHY_lmcache_arm_is_not_reported_as_the_eviction_crash(self):
        """The trap this nearly walked into: a healthy LMCache arm mentions local_disk_backend six times, so a
        signature matching that module alone would report every clean run as the crash."""
        for arm in ("lm_c10_disk_wait", "lm_s1_rule", "lm_s1_rule_admit"):
            p = os.path.join(REPO, "logs", f"serve_lmcache_{arm}.log")
            if not os.path.exists(p):
                continue
            key, _, _ = caf.classify(open(p, errors="ignore").read())
            self.assertIsNone(key, f"{arm} completed and must not be classified ({key})")


    def test_a_hang_is_distinguished_from_the_cuda_fault(self):
        """T58 hit BOTH in one arm: attempt 1 raised a CUDA error, attempt 2 hung with nothing raised at all and only
        the watchdog noticed. They look nothing alike in a log and need the same response, but a reader must be able to
        tell which happened."""
        self.assertEqual(caf.classify("ENGINE_WEDGED 09-08 17:13 pid=1 port=8073 age=915s")[0], "engine_never_ready")
        self.assertEqual(caf.classify("NEVER_READY serve_standard_lru_x.log")[0], "engine_never_ready")
        self.assertEqual(caf.classify("torch.AcceleratorError: CUDA error: invalid argument")[0], "cudagraph_capture")

    def test_our_own_startup_banners_are_never_reported_as_the_fatal_line(self):
        """09-08: it pointed at "RLKV: storable_chunks clamp ACTIVE (root-cause fix for the _build_store_jobs
        assertion)" -- a healthy banner containing the word "assertion". A diagnostic aimed at a benign line is worse
        than one that says nothing."""
        text = ("(Worker_TP0 pid=1) RLKV: storable_chunks clamp ACTIVE (root-cause fix for the _build_store_jobs assertion)\n"
                "RuntimeError: the real problem\n")
        self.assertEqual(caf.first_fatal(text), "RuntimeError: the real problem")

    def test_a_healthy_log_is_not_classified_as_anything(self):
        """The engine's startup config dump contains the word 'error' in field names; a classifier that fires on a
        healthy arm would cry wolf on every run."""
        for arm in ("wait_a10_b1l", "belady_rec_b1l"):
            p = os.path.join(REPO, "logs", f"serve_standard_lru_{arm}.log")
            if not os.path.exists(p):
                continue
            key, _, _ = caf.classify(open(p, errors="ignore").read())
            self.assertIsNone(key, f"{arm} banked cleanly and must not be classified as a failure ({key})")

    def test_a_mid_run_death_is_not_confused_with_the_start_flake(self):
        """They need different responses: the start flake is retried, a mid-run death is investigated."""
        start = "torch.AcceleratorError: CUDA error: invalid argument\n in capture_model\n"
        mid = "vllm.v1.engine.exceptions.EngineDeadError: EngineCore encountered an issue\n"
        self.assertEqual(caf.classify(start)[0], "cudagraph_capture")
        self.assertEqual(caf.classify(mid)[0], "engine_dead_midrun")

    def test_the_lmcache_crash_wins_over_the_generic_engine_death(self):
        """c9 and c10 raised BOTH: the FileNotFoundError is the cause, EngineDeadError only its consequence."""
        both = ("FileNotFoundError: [Errno 2] No such file or directory: '/mnt/tier/lmcache_disk/x@half.pt'\n"
                "  in local_disk_backend.remove\n"
                "vllm.v1.engine.exceptions.EngineDeadError: EngineCore encountered an issue\n")
        # the two markers are on DIFFERENT LINES here, as they are in the real logs: a line-bound regex missed this
        self.assertEqual(caf.classify(both)[0], "lmcache_evict_crash")

    def test_enospc_is_recognised_in_all_three_phrasings(self):
        for text in ("OSError: [Errno 28] No space left on device", "write failed: ENOSPC", "Errno 28"):
            self.assertEqual(caf.classify(text)[0], "enospc", text)


class UnknownIsUseful(unittest.TestCase):
    def test_an_unrecognised_failure_prints_its_first_fatal_line_and_asks_to_be_added(self):
        d = tempfile.mkdtemp()
        p = os.path.join(d, "serve.log")
        open(p, "w").write("INFO all fine\nWARNING deprecated thing\n"
                           "RuntimeError: the tier gremlin ate the weights\nINFO more\n")
        r = subprocess.run([sys.executable, TOOL, "zz", "--log", p], capture_output=True, text=True, timeout=120)
        self.assertEqual(r.returncode, 1)
        self.assertIn("UNRECOGNISED", r.stdout)
        self.assertIn("tier gremlin", r.stdout, "the first fatal line must be shown, or the tool has told you nothing")
        self.assertIn("add it to SIGNATURES", r.stdout)

    def test_warnings_are_not_mistaken_for_the_fatal_line(self):
        self.assertIsNone(caf.first_fatal("WARNING: deprecated\nresource_tracker: leaked semaphore\n"))

    def test_a_missing_log_says_so_rather_than_guessing(self):
        r = subprocess.run([sys.executable, TOOL, "no_such_arm"], cwd=REPO, capture_output=True, text=True, timeout=120)
        self.assertEqual(r.returncode, 1)
        self.assertIn("no serve log found", r.stdout)


class EverySignatureCarriesItsHistory(unittest.TestCase):
    def test_each_signature_names_when_it_cost_us(self):
        """A signature without its incident is folklore; with it, the next reader can check the reasoning."""
        for key, pats, meaning, advice in caf.SIGNATURES:
            self.assertTrue(meaning.strip(), key)
            self.assertTrue(advice.strip(), key)
        joined = " ".join(a for _, _, _, a in caf.SIGNATURES)
        for incident in ("T49 c9", "T34a", "T58"):
            self.assertIn(incident, joined, f"{incident} is a signature we paid for; cite it")


class EvidenceOutlivesTheRetry(unittest.TestCase):
    def test_the_cuda_specimen_is_preserved_as_a_fixture(self):
        """A runner's retry overwrites the serve log, so a signature whose only specimen is a live log loses its
        subject the moment the arm succeeds. Fixtures are how a failure stays checkable."""
        p = os.path.join(REPO, "tests", "fixtures", "cudagraph_capture_t58_20260908.log")
        self.assertTrue(os.path.exists(p))
        body = open(p).read()
        self.assertIn("EXCERPT captured", body, "a fixture must say what it is and where it came from")
        self.assertEqual(caf.classify(body)[0], "cudagraph_capture")


if __name__ == "__main__":
    unittest.main()


class HostRegisterBeatsCudagraph(unittest.TestCase):
    """09-08. Both signatures match "CUDA error: invalid argument", so which one wins is the entire question. For three
    days the cudagraph answer sent us at the GPU -- persistence mode, memory, config -- when the log had already said
    the offload region failed to pin."""

    REAL = ("WARNING 09-08 22:40:51 [gpu_worker.py:138] cudaHostRegister failed for rank=0 (code=1) - "
            "transfers will still work but may be slower (unpinned DMA)\n"
            "ERROR 09-08 22:41:02 [multiproc_executor.py:1007] torch.AcceleratorError: CUDA error: invalid argument\n")

    def test_the_host_register_line_wins_over_the_cudagraph_traceback(self):
        self.assertEqual(caf.classify(self.REAL)[0], "host_register_failed",
                         "the cudagraph traceback is where the fault surfaces, not where it comes from")

    def test_a_cuda_fault_with_no_host_register_line_is_still_the_cudagraph_flake(self):
        self.assertEqual(caf.classify("ERROR torch.AcceleratorError: CUDA error: invalid argument\n")[0], "cudagraph_capture",
                         "widening host_register_failed to catch this would mislabel every unrelated CUDA fault")

    def test_a_clean_start_is_not_classified_as_either(self):
        clean = ("INFO [gpu_worker.py:480] Allocating 32 CPU tensors...\n"
                 "INFO Application startup complete.\n")
        self.assertEqual(caf.classify(clean)[0], None, "a healthy start must not match a failure signature")
