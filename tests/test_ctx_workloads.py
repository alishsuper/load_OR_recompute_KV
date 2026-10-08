"""ctx_workloads: a length variant must be the SAME request sequence as hiloc4800L with only
the per-document token cut changed, and its token counts must land near the target."""
import json
import os
import shutil
import sys
import tempfile
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
os.environ.setdefault("CUDA_VISIBLE_DEVICES", "")
import ctx_workloads as cw  # noqa: E402


class CtxWorkloadsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not os.path.exists(os.path.join(cw.WL, cw.BASE, "requests.jsonl")):
            raise unittest.SkipTest("hiloc4800L not present")
        cls.tmp = tempfile.mkdtemp()
        os.makedirs(os.path.join(cls.tmp, cw.BASE))
        # a 30-request slice of the base, so the derivation runs in seconds
        with open(os.path.join(cw.WL, cw.BASE, "requests.jsonl")) as src, \
             open(os.path.join(cls.tmp, cw.BASE, "requests.jsonl"), "w") as dst:
            for i, l in enumerate(src):
                if i >= 30:
                    break
                dst.write(l)
        shutil.copy(os.path.join(cw.WL, cw.BASE, "manifest.json"), os.path.join(cls.tmp, cw.BASE, "manifest.json"))
        cls.short = cw.derive("t_short", 3400, out_root=cls.tmp)
        cls.long = cw.derive("t_long", 10200, out_root=cls.tmp)

    def test_sequence_identical_to_base(self):
        for n in ("t_short", "t_long"):
            v = cw.verify(n, self.tmp)
            self.assertTrue(v["sequence_identical"], n)
            self.assertEqual(v["n"], 30)

    def test_tokens_land_near_target(self):
        self.assertLess(abs(self.short["measured_mean_input_tokens"] - 3400), 150)
        self.assertLess(abs(self.long["measured_mean_input_tokens"] - 10200), 250)
        self.assertLess(self.long["measured_max_input_tokens"], 12288 - 16, "must fit MAX_MODEL_LEN=12288")

    def test_manifest_records_derivation(self):
        m = json.load(open(os.path.join(self.tmp, "t_long", "manifest.json")))
        self.assertEqual(m["derived_from"], cw.BASE)
        self.assertEqual(m["target_input_tokens"], 10200)
        self.assertEqual(m["docs_shorter_than_budget"], 0)

    def test_another_models_tokenizer_is_recorded_and_its_tokens_land_near_the_target(self):
        """T137 (10-01): the Qwen sweep's lengths are cut in QWEN tokens; the manifest must say whose tokens they are."""
        qwen = "Qwen/Qwen2.5-7B-Instruct"
        os.environ.setdefault("HF_HUB_OFFLINE", "1")
        try:
            m = cw.derive("t_qwen", 3400, out_root=self.tmp, tokenizer_path=qwen)
        except Exception as exc:  # noqa: BLE001 -- the tokenizer is not in this machine's cache
            self.skipTest(f"Qwen tokenizer not available offline: {exc!r}")
        self.assertEqual(m["serving_model_tokenizer"], qwen)
        self.assertLess(abs(m["measured_mean_input_tokens"] - 3400), 150)
        self.assertTrue(cw.verify("t_qwen", self.tmp)["sequence_identical"])
        base = json.load(open(os.path.join(self.tmp, "t_short", "manifest.json")))
        self.assertNotEqual(base["serving_model_tokenizer"], qwen, "the default keeps hiloc4800L's tokenizer")

    def test_gpu_twins_interleave_originals_with_same_document_twins(self):
        """T147 (10-08): index 2i is hiloc4800L's request i unchanged; 2i+1 repeats its two documents with request (i + pairs)'s
        question, so the twin's prompt shares the original's whole document prefix and differs only after 'Question:'."""
        m = cw.gpu_twins("twins", pairs=10, out_root=self.tmp)
        rows = [json.loads(l) for l in open(os.path.join(self.tmp, "twins", "requests.jsonl"))]
        base = [json.loads(l) for l in open(os.path.join(self.tmp, cw.BASE, "requests.jsonl"))]
        self.assertEqual(len(rows), 20); self.assertEqual(m["pairs"], 10)
        for i in range(10):
            o, tw = rows[2 * i], rows[2 * i + 1]
            self.assertEqual(o, base[i]); self.assertNotIn(cw.TWIN_FIELD, o)
            self.assertEqual(tw[cw.TWIN_FIELD], i); self.assertEqual(tw["doc_ids"], o["doc_ids"]); self.assertEqual(tw["prefix_key"], o["prefix_key"])
            cut = o["prompt"].rfind("Question:")
            self.assertTrue(tw["prompt"].startswith(o["prompt"][:cut])); self.assertNotEqual(tw["query"], o["query"])
            self.assertEqual(tw["query"], base[i + 10]["query"]); self.assertTrue(tw["prompt"].endswith(f"Question: {tw['query']}\nAnswer:"))
            self.assertGreater(tw["shared_prefix_tokens"], 0.9 * cut / 5, "the shared prefix is thousands of tokens, not a header")
        self.assertEqual(m["derived_from"], cw.BASE); self.assertEqual(m["serving_model_tokenizer"], "models/llama-2-7b-hf")
        self.assertEqual(m["min_shared_prefix_tokens"], min(r["shared_prefix_tokens"] for r in rows if cw.TWIN_FIELD in r))

    def test_prompt_template_matches_generator(self):
        p = cw.make_prompt(["AAA", "BBB"], "why?")
        self.assertTrue(p.startswith("Document 1:\nAAA\n\nDocument 2:\nBBB\n\n"))
        self.assertTrue(p.endswith("Question: why?\nAnswer:"))


if __name__ == "__main__":
    unittest.main()
