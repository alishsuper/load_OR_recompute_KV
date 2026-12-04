"""tools/run/trace_workload.py (T97, 2026-10-03): a production-shaped workload -- a public trace's prefix-block structure, our text.

Pinned, and why:
  * two requests that share a trace block share the prompt up to that block, character for character, and two requests whose
    blocks differ share NOTHING beyond their common blocks -- distinct block ids get disjoint text, so the engine sees exactly
    the reuse the trace records, no more (a collision would invent a hit the trace does not have) and no less;
  * hits are measured within the window, against the most recent served request holding the block, after re-tokenising the
    decoded prompt, floored to the 256-token chunk -- the manifest's numbers are what one arm can serve;
  * a prompt over the serving window is cut at its TAIL (the reused head survives) and the manifest says how many and how much;
  * `scale` must keep the block a multiple of the chunk; the trace's timestamps are recorded, never replayed;
  * the same window gives the same file; a window past the trace's end is refused, not padded.
"""
import json
import os
import random
import sys
import tempfile
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
import _paths  # noqa: E402,F401 -- every tools/* subfolder on sys.path (12-04)
import trace_workload as T  # noqa: E402

WORDS = ["w%d" % i for i in range(5000)]
WORD_ID = {w: i + 1 for i, w in enumerate(WORDS)}


def tok(text):
    """A stand-in tokenizer: a BOS, then one token per whitespace-separated word (ids are stable per word)."""
    return [0] + [WORD_ID.get(w, 4999) for w in text.split()]


def dec(ids):
    return " ".join(WORDS[i - 1] for i in ids if i > 0)


def trace(n=400, seed=0, block=T.TRACE_BLOCK, shared_first=True):
    """A synthetic Mooncake-shaped trace: each request extends one of a few live 'sessions' by new blocks (prefix hashes)."""
    rng = random.Random(seed)
    rows, nxt, sessions = [], 1, []
    for i in range(n):
        if sessions and rng.random() < 0.7:
            base = list(rng.choice(sessions))
        else:
            base = [0] if shared_first else []
        new = rng.randint(1, 6)
        base = base + list(range(nxt, nxt + new)); nxt += new
        sessions.append(tuple(base))
        if len(sessions) > 8:
            sessions.pop(0)
        rows.append({"timestamp": i * 250, "input_length": len(base) * block - rng.randint(0, block - 1), "output_length": 100,
                     "hash_ids": base})
    return rows


def corpus_file(tmp, docs=60, words_per_doc=4000, name="corpus.jsonl"):
    p = os.path.join(tmp, name)
    rng = random.Random(1)
    with open(p, "w") as fh:
        for d in range(docs):
            fh.write(json.dumps({"doc_id": d, "text": " ".join(rng.choice(WORDS) for _ in range(words_per_doc))}) + "\n")
    return p


def build(tmp, **kw):
    args = dict(n=120, start=40, scale=1.0, max_tokens=7900, tokenize=tok, decode=dec, out_root=tmp)
    args.update(kw)
    if "corpus" not in args:
        args["corpus"] = corpus_file(tmp)
    return T.build("t_trace", args.pop("src", trace()), **args)


class TheTraceStatistics(unittest.TestCase):
    def test_t182_every_request_carries_its_arrival_and_the_manifest_the_replay_scale(self):
        """10-20 (T182): arrival_s = the trace timestamp in seconds from the window's first request, in the order served; the
        manifest's replay block records the span, the window's own rate and the --time-scale that reaches --target-rate."""
        rows = trace(60)
        for i, r in enumerate(rows):
            r["timestamp"] = 1000 * (10 + 2 * i)                              # one request every 2 s
        tmp = tempfile.mkdtemp()
        man, built = T.build("t_arr", rows, n=40, start=0, max_tokens=7900, tokenize=tok, decode=dec, corpus=corpus_file(tmp),
                             out_root=tmp, target_rate=2.0, cpu_tier_tokens=279620)
        got = [json.loads(l)["arrival_s"] for l in open(os.path.join(tmp, "t_arr", "requests.jsonl"))]
        kept = [r for r in rows if r["input_length"] <= 7900 - T.MARGIN][:40]            # the window = the first 40 that fit
        self.assertEqual(got, [(r["timestamp"] - kept[0]["timestamp"]) / 1000.0 for r in kept]); self.assertEqual(got[:3], [0.0, 2.0, 4.0])
        span = got[-1]
        self.assertEqual(man["replay"]["span_s"], span); self.assertAlmostEqual(man["replay"]["original_rate_per_s"], round(39 / span, 3))
        self.assertAlmostEqual(man["replay"]["time_scale"], round((39 / span) / 2.0, 3)); self.assertTrue(man["replay"]["monotone_in_served_order"])
        self.assertEqual(man["built"]["cpu_tier_tokens_assumed"], 279620)
        self.assertIn("arrival_s", man["schedule_note"]); self.assertEqual(man["replay"]["target_rate_per_s"], 2.0)
        man2, _ = T.build("t_norate", rows, n=20, start=0, max_tokens=7900, tokenize=tok, decode=dec, corpus=corpus_file(tmp), out_root=tmp)
        self.assertTrue(man2["replay"]["arrival_s_recorded"]); self.assertIsNone(man2["replay"]["time_scale"])    # no target rate -> no scale

    def test_t182_a_tokenizer_given_as_a_hub_id_passes_through_and_a_repo_path_resolves(self):
        self.assertEqual(T.tokenizer_source("Qwen/Qwen2.5-7B-Instruct"), "Qwen/Qwen2.5-7B-Instruct")
        self.assertEqual(T.tokenizer_source("/abs/path"), "/abs/path")
        self.assertEqual(T.tokenizer_source("tools"), os.path.join(T.REPO, "tools"))

    def test_hits_are_the_leading_run_of_blocks_seen_earlier_in_the_list(self):
        rows = [{"timestamp": 0, "input_length": 1024, "hash_ids": [0, 1]},
                {"timestamp": 1, "input_length": 1536, "hash_ids": [0, 1, 2]},
                {"timestamp": 2, "input_length": 1024, "hash_ids": [0, 3]},
                {"timestamp": 3, "input_length": 2048, "hash_ids": [0, 1, 2, 4]}]
        per, hit_tok, s = T.trace_stats(rows)
        self.assertEqual(per, [(0, None), (2, 0), (1, 1), (3, 1)])
        self.assertEqual(hit_tok, [0, 1024, 512, 1536])
        self.assertEqual(s["requests_with_a_hit"], 3)
        self.assertEqual(s["reuse_distance_p50"], 1)

    def test_a_scale_that_breaks_the_chunk_is_refused(self):
        self.assertEqual(T.block_tokens(0.5), 256)
        self.assertEqual(T.block_tokens(1.5), 768)
        with self.assertRaises(ValueError):
            T.block_tokens(0.3)

    def test_a_row_that_is_not_a_trace_row_is_refused(self):
        with tempfile.TemporaryDirectory() as t:
            p = os.path.join(t, "x.jsonl"); open(p, "w").write(json.dumps({"prompt": "hi"}) + "\n")
            with self.assertRaises(ValueError):
                T.load_trace(p)


class TheWorkload(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp()
        cls.man, cls.rows = build(cls.tmp)
        cls.reqs = [json.loads(l) for l in open(os.path.join(cls.tmp, "t_trace", "requests.jsonl"))]

    def test_the_client_gets_the_fields_it_reads_and_sources_precede(self):
        for i, r in enumerate(self.reqs):
            self.assertIn("prompt", r); self.assertIn("prefix_key", r)
            if r["hit_source"] is not None:
                self.assertLess(r["hit_source"], i)
        v = T.verify("t_trace", self.tmp)
        self.assertTrue(v["sources_precede"]); self.assertEqual(v["n"], len(self.reqs))

    def test_shared_blocks_mean_a_shared_prompt_head_and_nothing_more(self):
        for r in self.rows:
            if r["hit_source"] is None:
                continue
            src, k = self.rows[r["hit_source"]], r["hit_blocks"]
            # the shared head: exactly the k shared blocks' text (the stand-in tokenizer has no boundary effects)
            self.assertTrue(r["prompt"].startswith(dec(tok(src["prompt"])[1:1 + k * T.TRACE_BLOCK])[:len(r["prompt"])]))
            self.assertEqual(r["hit_tokens"], min((k * T.TRACE_BLOCK // T.CHUNK) * T.CHUNK, (r["tokens"] // T.CHUNK) * T.CHUNK,
                                                  (src["tokens"] // T.CHUNK) * T.CHUNK))
            # beyond the shared blocks the prompts differ at the first new block
            a, b = tok(src["prompt"]), tok(r["prompt"])
            if len(a) > 1 + k * T.TRACE_BLOCK and len(b) > 1 + k * T.TRACE_BLOCK:
                self.assertNotEqual(a[1 + k * T.TRACE_BLOCK], b[1 + k * T.TRACE_BLOCK])

    def test_distinct_blocks_get_disjoint_text(self):
        seen = {}
        src = trace()
        for r in self.rows:
            w = src[r["trace_index"]]
            ids = tok(r["prompt"])[1:]
            for j, b in enumerate(w["hash_ids"]):
                piece = tuple(ids[j * T.TRACE_BLOCK:(j + 1) * T.TRACE_BLOCK])
                if len(piece) < T.TRACE_BLOCK:
                    break
                self.assertEqual(seen.setdefault(b, piece), piece, "a block's text changed between requests")
        texts = list(seen.values())
        self.assertEqual(len(set(texts)), len(texts), "two different blocks share text")

    def test_the_realized_hit_matches_the_ideal_when_the_tokenizer_has_no_boundary_effects(self):
        """ideal = shared blocks x block, bounded by both prompts' SERVED lengths (a source's partial last block, a truncated
        source) -- what the engine can hit; the stand-in tokenizer has no boundary effects, so realized == ideal exactly."""
        self.assertEqual(self.man["built"]["realized_minus_ideal_hit_tokens_mean"], 0.0)
        self.assertTrue(all(r["hit_tokens"] == r["ideal_hit_tokens"] for r in self.rows))
        self.assertTrue(all(r["hit_tokens"] % T.CHUNK == 0 for r in self.rows))

    def test_the_manifest_reports_what_was_measured(self):
        m, b = self.man, self.man["built"]
        self.assertEqual(m["n_requests"], 120); self.assertEqual(m["window_start"], 40); self.assertEqual(m["block_tokens"], 512)
        self.assertEqual(b["requests_with_a_hit"], sum(r["hit_tokens"] > 0 for r in self.rows))
        self.assertEqual(b["hits_below_4096"] + b["hits_at_or_above_4096"], b["requests_with_a_hit"])
        self.assertAlmostEqual(b["kv_reuse_ratio"], sum(r["hit_tokens"] for r in self.rows) / sum(r["tokens"] for r in self.rows))
        self.assertIn("interarrival_ms_p50", m["trace_window_ideal"]); self.assertIn("recorded", m["schedule_note"])
        self.assertEqual(m["source_dataset"], T.SOURCE)
        self.assertEqual(m["trace_full"]["n"], 400)

    def test_the_same_window_gives_the_same_file_and_another_window_another(self):
        with tempfile.TemporaryDirectory() as t2:
            _, rows2 = build(t2)
            self.assertEqual([r["prompt"] for r in rows2], [r["prompt"] for r in self.rows])
        with tempfile.TemporaryDirectory() as t3:
            _, rows3 = build(t3, start=100)
            self.assertNotEqual([r["prompt"] for r in rows3], [r["prompt"] for r in self.rows])


class TruncationAndScale(unittest.TestCase):
    def test_a_request_over_the_window_is_left_out_by_default_and_counted(self):
        with tempfile.TemporaryDirectory() as t:
            man, rows = build(t, max_tokens=2600, n=60)
            self.assertEqual(man["over_window"], "drop")
            self.assertGreater(man["requests_over_the_window_left_out"], 0)
            self.assertEqual(man["built"]["requests_truncated"], 0)
            self.assertLessEqual(man["built"]["max_input_tokens"], 2600)
            self.assertEqual(len(rows), 60, "the window is still n requests: the first n that fit")
            lo, hi = man["window_span_in_trace"]
            self.assertEqual(hi - lo + 1, 60 + man["requests_over_the_window_left_out"])
            self.assertTrue(all(r["prompt"] != rows[r["hit_source"]]["prompt"] for r in rows if r["hit_source"] is not None),
                            "no request repeats its source's prompt (that is what truncation would do)")

    def test_a_long_prompt_is_cut_at_the_tail_and_counted_when_truncation_is_asked_for(self):
        with tempfile.TemporaryDirectory() as t:
            man, rows = build(t, max_tokens=1200, over_window="truncate")
            b = man["built"]
            self.assertGreater(b["requests_truncated"], 0)
            self.assertEqual(b["requests_truncated"], sum(r["truncated"] for r in rows))
            self.assertLessEqual(b["max_input_tokens"], 1200)
            self.assertGreater(b["tokens_lost_to_truncation"], 0)
            # the head survives: a truncated request with a source still hits it
            cut = [r for r in rows if r["truncated"] and r["hit_source"] is not None and r["hit_blocks"] * 512 <= 1200 - T.MARGIN]
            self.assertTrue(cut)
            self.assertTrue(all(r["hit_tokens"] > 0 for r in cut))

    def test_scale_halves_the_block_and_the_lengths(self):
        with tempfile.TemporaryDirectory() as t:
            man, rows = build(t, scale=0.5, max_tokens=10 ** 6)             # no truncation on either side
            self.assertEqual(man["block_tokens"], 256)
            full = build(tempfile.mkdtemp(), max_tokens=10 ** 6)[1]
            self.assertAlmostEqual(sum(r["tokens"] for r in rows) / sum(r["tokens"] for r in full), 0.5, delta=0.01)
            self.assertEqual([r["trace_index"] for r in rows], [r["trace_index"] for r in full], "the same window at both scales")

    def test_the_spread_order_moves_session_reuse_past_both_tiers_and_leaves_hot_prefixes_alone(self):
        with tempfile.TemporaryDirectory() as t:
            tr, ts = build(t, n=150, start=20, max_tokens=10 ** 6, corpus=corpus_file(t, docs=120))
        with tempfile.TemporaryDirectory() as t:
            sp, ss = build(t, n=150, start=20, max_tokens=10 ** 6, order="spread", min_between=1500, min_new_between=400,
                           corpus=corpus_file(t, docs=120))
        self.assertEqual(sp["order"], "spread")
        # what cannot be spread is the window's tail, where only chained extensions remain; it is counted, not averaged in
        self.assertTrue(all(pos >= 0.8 * len(ss) for pos in sp["spread_forced_positions"]), sp["spread_forced_positions"])
        self.assertEqual(sp["spread_forced"], sum(r["spread_forced"] for r in ss))
        self.assertEqual(sorted(r["trace_index"] for r in ss), sorted(r["trace_index"] for r in ts), "the same requests, another order")
        self.assertNotEqual([r["trace_index"] for r in ss], [r["trace_index"] for r in ts])
        self.assertEqual({r["trace_index"]: r["hit_blocks"] for r in ss}, {r["trace_index"]: r["hit_blocks"] for r in ts},
                         "every request keeps its hit depth: sessions keep their own sequence")
        b = sp["built"]
        self.assertGreater(b["requests_with_session_reuse"], 0)
        self.assertGreaterEqual(b["tokens_between_request_and_source_min"], 1500)
        self.assertGreaterEqual(b["new_tokens_between_request_and_source_min"], 400)
        # the shared first block (id 0) is hot: a request whose only hit is that block is not spread and is counted apart
        self.assertGreaterEqual(b["hot_blocks"], 1)
        self.assertEqual(b["requests_with_hot_prefix_only_hit"] + b["requests_with_session_reuse"], b["requests_with_a_hit"])
        self.assertLess(tr["built"]["tokens_between_request_and_source_min"], 1500, "the trace order itself does not clear the tiers")

    def test_when_the_window_cannot_be_spread_far_enough_the_forced_requests_are_counted(self):
        with tempfile.TemporaryDirectory() as t:
            sp, ss = build(t, n=150, start=20, max_tokens=10 ** 6, order="spread", min_between=60000, min_new_between=1500,
                           corpus=corpus_file(t, docs=120))
        self.assertGreater(sp["spread_forced"], 0)
        self.assertEqual(len(ss), 150, "nothing is dropped for the spread; the shortfall is said")

    def test_a_window_past_the_end_is_refused(self):
        with tempfile.TemporaryDirectory() as t, self.assertRaises(SystemExit):
            build(t, start=350, n=120)

    def test_a_corpus_too_small_for_the_blocks_is_refused(self):
        with tempfile.TemporaryDirectory() as t, self.assertRaises(SystemExit):
            build(t, corpus=corpus_file(t, docs=1, words_per_doc=600, name="small.jsonl"))


if __name__ == "__main__":
    unittest.main()
