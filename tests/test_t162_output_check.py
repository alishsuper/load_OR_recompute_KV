"""T162 (10-15) -- the output check's reader: the leading match, the registered verdict's three outcomes, distinct prompts, and
the runner's guards (two engines, LMCache as shipped without our hooks, prefix cache off on A and on on B)."""
import json
import os
import subprocess
import sys
import tempfile
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
import t162_output_check as O  # noqa: E402


def _doc(pairs):
    return {"max_tokens": 32, "rows": [{"i": i, "first": {"tokens": a, "text": ""}, "second": {"tokens": b, "text": ""}}
                                       for i, (a, b) in enumerate(pairs)]}


class TheReader(unittest.TestCase):
    def test_the_leading_match(self):
        self.assertEqual(O.lead(list("abcd"), list("abxd")), 2)
        self.assertEqual(O.lead(list("abcd"), list("abcd")), 4)
        self.assertEqual(O.lead([], list("a")), 0)

    def test_the_three_registered_outcomes(self):
        same = [list("x" * 32)] * 2
        good = O.stats(_doc([(same[0], same[1])] * 16))
        bad = O.stats(_doc([(list("x" * 32), list("y" * 32))] * 16))
        mid = O.stats(_doc([(list("x" * 32), list("x" * 10 + "y" * 22))] * 16))
        self.assertTrue(O.verdict(bad, good).startswith("BROKEN"))
        self.assertTrue(O.verdict(good, good).startswith("CORRECT"))
        self.assertEqual(O.verdict(mid, good), "UNCLEAR")
        self.assertEqual((O.BROKEN_AT, O.CORRECT_AT, O.EXACT_SLACK), (4, 16, 0.25))

    def test_prompts_are_distinct_document_sets(self):
        with tempfile.NamedTemporaryFile("w", suffix=".jsonl", delete=False) as fh:
            for k in ("a", "a", "b", "c"):
                fh.write(json.dumps({"prompt": f"p-{k}", "prefix_key": k}) + "\n")
        try:
            self.assertEqual(O.prompts(fh.name, 3), ["p-a", "p-b", "p-c"])
        finally:
            os.unlink(fh.name)


class TheRunnerAndTheNote(unittest.TestCase):
    def test_the_runner_runs_two_engines_lmcache_as_shipped(self):
        p = os.path.join(REPO, "scripts", "t162_output_check.sh")
        self.assertEqual(subprocess.run(["bash", "-n", p]).returncode, 0)
        t = open(p).read()
        self.assertIn("env -u PYTHONPATH", t)
        self.assertIn('EXTRA=(--no-enable-prefix-caching --kv-transfer-config', t)
        self.assertIn("EXTRA=(--enable-prefix-caching)", t)
        self.assertIn("LMCACHE_LOCAL_CPU=True", t); self.assertNotIn("LMCACHE_LOCAL_DISK", t)
        self.assertIn("engine lmcache; RA=$?", t); self.assertIn("engine gpucache; RB=$?", t)

    def test_the_note_fixes_the_verdict_before_the_run(self):
        n = open(os.path.join(REPO, "docs", "notes", "t162_output_check_2026-10-15.md")).read()
        for s in ("**BROKEN**", "**CORRECT**", "**UNCLEAR**", "4 tokens or fewer", "16 or more", "minus 0.25"):
            self.assertIn(s, n, s)
        for out in ("logs/t162_qwen_lmcache.json", "logs/t162_llama_lmcache.json"):
            p = os.path.join(REPO, out)
            if os.path.exists(p):
                self.assertGreaterEqual(os.path.getmtime(p), os.path.getmtime(os.path.join(REPO, "docs", "notes",
                                                                                           "t162_output_check_2026-10-15.md")))


if __name__ == "__main__":
    unittest.main()
