"""tools/conv_workload.py (T139, 2026-10-03): a multi-turn conversation workload whose cached prefix grows turn by turn.

Pinned, and why:
  * turn t's prompt is turn t-1's prompt EXTENDED, character for character -- without that there is no prefix to reuse and the
    workload measures nothing (rag_workload's trap #1 in another form);
  * a conversation's turns arrive in order, exactly `active` requests apart: the reuse distance is set by construction, not
    left to a shuffle, because it decides which tier holds the previous turn;
  * the hit a request can get is measured in TOKENS against its previous turn and floored to LMCache's 256-token chunk, and
    the manifest's numbers are those measurements (for the first 1,000 requests too -- what one arm serves);
  * nothing longer than the serving window, no conversation shorter than min_turns, scraped HTML stripped;
  * the same seed gives the same file; a source that runs out is said, not padded.
"""
import json
import os
import random
import sys
import tempfile
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
import conv_workload as C  # noqa: E402


def tok(text):
    """A stand-in tokenizer: a BOS, then one token per whitespace-separated word."""
    return [0] + [hash(w) for w in text.split()]


def source(n_conv=60, seed=0, turns=(6, 14), words=(40, 160)):
    rng = random.Random(seed)
    out = []
    for c in range(n_conv):
        msgs = []
        for t in range(rng.randint(*turns)):
            msgs.append({"from": "human", "value": " ".join(f"u{c}_{t}_{k}" for k in range(rng.randint(5, 30)))})
            msgs.append({"from": "gpt", "value": "<div class=\"markdown\"><p>" + " ".join(
                f"a{c}_{t}_{k}" for k in range(rng.randint(*words))) + "</p></div>"})
        out.append({"id": f"c{c}", "conversations": msgs})
    return out


def build(tmp, **kw):
    args = dict(n=400, active=10, max_tokens=1500, min_turns=4, min_final_tokens=300, seed=0, tokenize=tok, out_root=tmp, first=100)
    args.update(kw)
    return C.build("t_conv", args.pop("src", source()), **args)


class ThePrompts(unittest.TestCase):
    def test_each_turn_extends_the_previous_one_character_for_character(self):
        p = C.prompts_of([("hello", "hi there"), ("and then?", "this"), ("last", "")])
        self.assertEqual(p[0], "USER: hello\nASSISTANT:")
        self.assertEqual(p[1], "USER: hello\nASSISTANT: hi there\nUSER: and then?\nASSISTANT:")
        for a, b in zip(p, p[1:]):
            self.assertTrue(b.startswith(a) and len(b) > len(a))

    def test_scraped_html_is_stripped_and_entities_unescaped(self):
        self.assertEqual(C.clean('<div class="x"><p>a &lt; b &amp; c</p></div>\n\n\n\n<p>d</p>'), "a < b & c\n\nd")

    def test_a_malformed_conversation_is_refused(self):
        self.assertIsNone(C.turns_of({"conversations": [{"from": "gpt", "value": "x"}]}))
        self.assertIsNone(C.turns_of({"conversations": [{"from": "human", "value": "x"}, {"from": "human", "value": "y"}]}))
        self.assertIsNone(C.turns_of({"conversations": [{"from": "human", "value": "<p></p>"}, {"from": "gpt", "value": "y"}]}))
        self.assertEqual(C.turns_of({"conversations": [{"from": "human", "value": "x"}, {"from": "gpt", "value": "y"}]}), [("x", "y")])


class TheWorkload(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp()
        cls.man, cls.rows = build(cls.tmp)
        cls.reqs = [json.loads(l) for l in open(os.path.join(cls.tmp, "t_conv", "requests.jsonl"))]

    def test_a_built_workload_verifies(self):
        v = C.verify("t_conv", self.tmp)
        self.assertTrue(v["prefix_extends"]); self.assertTrue(v["turns_in_order"])
        self.assertEqual(v["reuse_distances"], [10], "a conversation's turns are exactly `active` requests apart")
        self.assertEqual(v["n"], self.man["n_requests"])

    def test_the_client_gets_the_two_fields_it_reads(self):
        for r in self.reqs:
            self.assertIn("prompt", r); self.assertIn("prefix_key", r)
            self.assertEqual(r["prefix_key"], r["conv_id"])

    def test_nothing_exceeds_the_window_and_no_conversation_is_too_short(self):
        self.assertLessEqual(max(r["tokens"] for r in self.rows), 1500)
        last = {}
        for r in self.rows:
            last[r["conv_id"]] = r["turn"]
        tail = {r["conv_id"] for r in self.rows[-10:]}               # still running at the end: may be cut short
        finished = {c: t for c, t in last.items() if c not in tail}
        self.assertTrue(finished)
        self.assertTrue(all(t >= 4 for t in finished.values()), finished)   # a replaced conversation reached min_turns

    def test_the_first_slots_start_mid_conversation_and_every_later_one_at_its_first_turn(self):
        first_seen = {}
        for i, r in enumerate(self.rows):
            first_seen.setdefault(r["conv_id"], (i, r["turn"]))
        opening = [t for i, t in first_seen.values() if i < 10]
        self.assertGreater(max(opening), 1, "the trace opens with conversations already under way")
        self.assertTrue(all(t == 1 for i, t in first_seen.values() if i >= 10))
        self.assertTrue(all(self.rows[i]["hit_tokens"] == 0 for i, _ in first_seen.values()),
                        "a conversation's first SERVED request has no hit, even mid-conversation")
        self.assertTrue(self.man["initial_slots_start_mid_conversation"])

    def test_the_tokens_between_a_conversations_turns_are_measured(self):
        m = self.man
        self.assertGreater(m["tokens_between_turns_min"], 0)
        self.assertLessEqual(m["tokens_between_turns_min"], m["tokens_between_turns_p10"])
        self.assertLessEqual(m["tokens_between_turns_p10"], m["tokens_between_turns_p50"])
        self.assertLess(m["new_tokens_between_turns_p50"], m["tokens_between_turns_p50"])

    def test_the_hit_is_the_token_prefix_with_the_previous_turn_floored_to_the_chunk(self):
        by_conv = {}
        for r in self.rows:
            prev = by_conv.get(r["conv_id"])
            if prev is None:
                self.assertEqual(r["hit_tokens"], 0)
            else:
                # the stand-in tokenizer is word-based, so the previous prompt's tokens are a prefix except its last word
                # ("ASSISTANT:"), which the reply does not change: the common prefix is the whole previous prompt
                self.assertEqual(r["hit_tokens"], (prev["tokens"] // 256) * 256)
                self.assertEqual(r["hit_tokens"] % 256, 0)
            by_conv[r["conv_id"]] = r

    def test_the_manifest_reports_what_was_measured(self):
        m = self.man
        self.assertEqual(m["n_requests"], len(self.rows))
        self.assertEqual(m["reuse_distance_requests"], 10)
        f = m["first_100"]
        sub = self.rows[:100]
        self.assertEqual(f["requests_with_a_hit"], sum(r["hit_tokens"] > 0 for r in sub))
        self.assertAlmostEqual(f["mean_input_tokens"], sum(r["tokens"] for r in sub) / 100)
        self.assertEqual(f["hits_below_4096"] + f["hits_at_or_above_4096"], f["requests_with_a_hit"])
        self.assertAlmostEqual(f["kv_reuse_ratio"], sum(r["hit_tokens"] for r in sub) / sum(r["tokens"] for r in sub))
        self.assertEqual(m["source_dataset"], "RyokoAI/ShareGPT52K (cc0-1.0)")

    def test_the_same_seed_gives_the_same_file_and_another_seed_another(self):
        with tempfile.TemporaryDirectory() as t2:
            _, rows2 = build(t2)
            self.assertEqual([r["prompt"] for r in rows2], [r["prompt"] for r in self.rows])
        with tempfile.TemporaryDirectory() as t3:
            _, rows3 = build(t3, seed=1)
            self.assertNotEqual([r["prefix_key"] for r in rows3[:10]], [r["prefix_key"] for r in self.rows[:10]])

    def test_a_source_that_runs_out_is_said_not_padded(self):
        with tempfile.TemporaryDirectory() as t4:
            man, rows = build(t4, src=source(n_conv=12), n=5000)
            self.assertTrue(man["source_exhausted"]); self.assertLess(man["n_requests"], 5000)

    def test_too_few_conversations_for_the_active_set_is_refused(self):
        with tempfile.TemporaryDirectory() as t5, self.assertRaises(SystemExit):
            build(t5, src=source(n_conv=5))


if __name__ == "__main__":
    unittest.main()
