"""T161 step a (10-14) -- the copy probe of LMCache's CPU tier. CPU-only checks (the probe itself needs an idle GPU and runs after
T160): the shapes are the served models' bytes per token, the link constants are this box's, the parent never imports torch, the
"Retrieved" parser reads a real serve-log line, and the launcher waits for T160, refuses a busy GPU and runs without our hooks."""
import ast
import os
import subprocess
import sys
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
import t161_copy_probe as P  # noqa: E402
sys.path.insert(0, os.path.join(REPO, "tests"))
import registration_order as RO  # noqa: E402

PROBE, LAUNCH = "tools/t161_copy_probe.py", "scripts/gated_t161a_launch.sh"
NOTE = "docs/notes/t161a_copy_probe_2026-10-14.md"


def _read(p):
    with open(os.path.join(REPO, p)) as fh:
        return fh.read()


class TheProbe(unittest.TestCase):
    def test_the_shapes_are_the_served_models_bytes_per_token(self):
        for case, bpt in (("qwen", 57344), ("llama", 262144)):
            c = P.CASES[case]
            self.assertEqual(c["layers"] * 2 * c["kv_heads"] * c["head_size"] * 2, bpt, case)   # K and V, two bytes each
            self.assertEqual(c["bytes_per_token"], bpt, case)
        self.assertEqual(P.CASES["llama"]["world_size"], 2)
        self.assertEqual(P.HITS, (3328, 6656)); self.assertEqual(P.CHUNK, 256)

    def test_the_link_constants_are_this_boxs(self):
        self.assertAlmostEqual(P.LINK_RAW_GBPS, 16 * 8 * 128 / 130 / 8, places=2)      # PCIe gen4 x8
        self.assertEqual(P.LINK_MEASURED_GBPS, 13.47)                                   # the roofline's pinned 1 GiB copy

    def test_the_parent_never_imports_torch_at_module_level(self):
        tree = ast.parse(_read(PROBE))
        top = [n for n in tree.body if isinstance(n, (ast.Import, ast.ImportFrom))]
        names = {a.name.split(".")[0] for n in top for a in n.names} | {n.module.split(".")[0] for n in top if isinstance(n, ast.ImportFrom) and n.module}
        self.assertFalse(names & {"torch", "lmcache", "vllm"}, names)

    def test_the_retrieved_parser_reads_a_served_line(self):
        line = ("[req_id=cmpl-x-0] Retrieved 6656 out of 6656 required tokens (from 6656 total tokens). size: 0.3555 gb, "
                "cost 15.1356 ms, throughput: 23.4856 GB/s;")
        m = P.RETRIEVED_RE.search(line)
        self.assertIsNotNone(m)
        self.assertEqual((m["retrieved"], m["size_gib"], m["cost_ms"], m["gibps"]), ("6656", "0.3555", "15.1356", "23.4856"))

    def test_the_cli_parses_without_a_gpu(self):
        r = subprocess.run([sys.executable, os.path.join(REPO, PROBE), "--help"], capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr); self.assertIn("--reps", r.stdout)


class TheLauncherAndTheNote(unittest.TestCase):
    def test_the_launcher_waits_for_t160_refuses_a_busy_gpu_and_runs_without_hooks(self):
        t = _read(LAUNCH)
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, LAUNCH)]).returncode, 0)
        self.assertIn('=== T160 (FINISHED|NOT RUN)', t)
        self.assertIn("--query-compute-apps=pid", t); self.assertIn("hw_etiquette.py", t)
        self.assertIn("env -u PYTHONPATH CUDA_VISIBLE_DEVICES=0", t)
        self.assertIn("=== T161A FINISHED", t); self.assertIn("logs/T161A_HOLD", t)

    def test_the_note_fixes_what_each_outcome_means_before_the_run(self):
        n = _read(NOTE)
        for s in ("15.75", "13.47", "23-26", "**A --", "**B --", "**C --", "VOID", "load_stream.synchronize()"):
            self.assertIn(s, n, s)
        # order, not file times (tests/registration_order.py): a merge rewrites the note's mtime, never its first commit
        self.assertEqual(RO.banked_before(NOTE, ["logs/t161a_probe.json"]), [], "the probe's output must not predate its registration")


if __name__ == "__main__":
    unittest.main()
