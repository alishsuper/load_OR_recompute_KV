#!/usr/bin/env python3
"""A PRODUCTION-SHAPED WORKLOAD from a public serving trace (T97, 2026-10-03): the trace's prefix-reuse STRUCTURE, our text.

Why. Every arm so far comes from our own generators (one or two Wikipedia documents per request; a ShareGPT conversation
growing turn by turn). A production trace has a reuse structure nobody designed: how long the reused prefix is, how often a
request reuses anything, how far back the reused prefix was served, how long the new part is. The Mooncake FAST'25 traces
(kvcache-ai/Mooncake, FAST25-release/traces, Apache-2.0) publish exactly that per request -- timestamp, input_length,
output_length and the prefix-block hash ids of the prompt (512 tokens per block; hash_ids[0] = 0 is the shared system prompt
in the conversation and tool-agent traces) -- and nothing else: no text. The TEXT does not change our timings (loading and
recomputing both cost per token); the STRUCTURE does. So the trace supplies the structure and our corpus supplies the words.

What it builds. A window of `n` consecutive trace requests from `start` (the trace's steady state, not its cold first
minutes). Every DISTINCT block id in the window is given its own slice of a token stream made from our Wikipedia corpus
(distinct ids -> disjoint slices: no two different blocks ever share text, so no hit exists that the trace does not have).
A request's prompt is its blocks' slices in trace order, cut to its input_length (scaled by `scale`), decoded to text with the
serving tokenizer. Because hash ids are PREFIX hashes (a block id implies every block before it), two requests sharing a block
share the whole prompt up to it, character for character -- the reuse the trace records is the reuse the engine sees.

Pinned, and said in the manifest:
  * hits are measured WITHIN the window (the arm serves only these requests), against the most recent served request that
    holds the block, and in the serving tokenizer's tokens after re-tokenising the decoded prompt (what the engine sees),
    floored to LMCache's 256-token chunk; the window's IDEAL hit (blocks x 512) is recorded beside it;
  * a request longer than the serving window (`max_tokens`, less a 16-token re-tokenisation margin) is LEFT OUT by default
    (`over_window=drop`: a conversation that outgrew the window stops being served -- T139's selection), never truncated: a
    truncated turn would equal its truncated predecessor and read as a 100 % hit with no new tokens. The window is then the
    first `n` requests from `start` that fit; the manifest counts those left out (the tool-agent trace: 23 % of requests, the
    conversation trace 46 % -- their p90 is 17-27k tokens; no 8k-window model serves them). `over_window=truncate` keeps the
    trace's rows and cuts tails, for a tokenizer-window study only;
  * `scale` multiplies lengths (block and prompt alike) and must keep the block a multiple of 256 (0.5, 1.0, 1.5, ...);
  * `order`: `trace` serves the window as the trace orders it -- and 9 in 10 hits then have their source within 65k tokens,
    inside ONE engine's own prefix cache, because the fleet's other users are not in the trace; `spread` interleaves the
    sessions (T139's construction) so that at least 2 x 65,536 tokens and 65,536 NEW tokens pass between a request and its
    SESSION source -- the reused prefix has left the GPU and the CPU tier and the decision is about the SSD, as in every
    other arm. HOT prefixes (blocks held by >= 20 requests of the window: the three system prompts / tool descriptions, one of
    them 2,560 tokens deep) are exempt: in production they are re-requested every few milliseconds and sit in every engine's
    GPU cache; a request whose only hit is a hot prefix is not spread and is counted apart. Each session's own sequence (its
    hit and new-token lengths) is the trace's in both orders; the manifest measures both;
  * the trace's inter-arrival times are recorded, not replayed: the client's schedule is the load, as in every other arm;
  * the same trace window + seed give the same file.

Usage:
  trace_workload.py <name> --trace data/traces/mooncake/toolagent_trace.jsonl [--n 1000] [--start 2000] [--scale 1.0]
                    [--order trace|spread] [--max-tokens 7900] [--tokenizer models/llama-2-7b-hf]
                    [--corpus data/workload/_corpus_cache/minchars20000.jsonl]
  trace_workload.py <name> --verify
"""
from __future__ import annotations

import argparse
import json
import os
import statistics as st
import sys

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
WL = os.path.join(REPO, "data", "workload")
CORPUS = os.path.join(WL, "_corpus_cache", "minchars20000.jsonl")
CHUNK = 256
MARGIN = 16                           # re-tokenising a decoded prompt adds a BOS and a few boundary tokens
TRACE_BLOCK = 512                      # tokens per hash id in the Mooncake traces
SOURCE = "kvcache-ai/Mooncake FAST25-release/traces (Apache-2.0)"


def load_trace(path):
    rows = [json.loads(l) for l in open(path) if l.strip()]
    for r in rows:
        if not all(k in r for k in ("timestamp", "input_length", "hash_ids")):
            raise ValueError("not a Mooncake trace row: %r" % (sorted(r),))
    return rows


def block_tokens(scale):
    b = TRACE_BLOCK * scale
    if abs(b - round(b)) > 1e-9 or int(round(b)) % CHUNK:
        raise ValueError("scale %g gives a %g-token block; it must stay a multiple of the %d-token chunk" % (scale, b, CHUNK))
    return int(round(b))


def quantile(v, x):
    return sorted(v)[min(len(v) - 1, int(x * len(v)))] if v else 0


def trace_stats(rows, block=TRACE_BLOCK, within=True):
    """Hit structure of a request list. `within`: a block counts as seen only if an EARLIER ROW OF THIS LIST holds it (what an
    arm serving exactly these rows can hit). Returns per-row (hit_blocks, source_index) and the summary."""
    seen, per = {}, []
    for i, r in enumerate(rows):
        h = r["hash_ids"]; k = 0
        while k < len(h) and h[k] in seen:
            k += 1
        src = seen[h[k - 1]] if k else None
        per.append((k, src))
        for b in h:
            seen[b] = i
    L = [r["input_length"] for r in rows]
    hit_tok = [min(k * block, r["input_length"], rows[s]["input_length"]) if s is not None else 0 for (k, s), r in zip(per, rows)]
    hits = [x for x in hit_tok if x > 0]
    dist = [i - s for i, (k, s) in enumerate(per) if k]
    ts = [r["timestamp"] for r in rows]
    gaps = [b - a for a, b in zip(ts, ts[1:])]
    summary = {"n": len(rows), "input_tokens_mean": st.mean(L) if L else 0, "input_tokens_p50": quantile(L, 0.5),
               "input_tokens_p90": quantile(L, 0.9), "input_tokens_max": max(L) if L else 0,
               "requests_with_a_hit": len(hits), "hit_share": len(hits) / len(rows) if rows else 0,
               "hit_tokens_p10": quantile(hits, 0.1), "hit_tokens_p50": quantile(hits, 0.5), "hit_tokens_p90": quantile(hits, 0.9),
               "hits_below_4096": sum(x < 4096 for x in hits), "hits_at_or_above_4096": sum(x >= 4096 for x in hits),
               "kv_reuse_ratio": sum(hit_tok) / sum(L) if L and sum(L) else 0,
               "reuse_distance_p10": quantile(dist, 0.1), "reuse_distance_p50": quantile(dist, 0.5), "reuse_distance_p90": quantile(dist, 0.9),
               "distinct_blocks": len(seen), "blocks_per_request": sum(len(r["hash_ids"]) for r in rows) / len(rows) if rows else 0,
               "interarrival_ms_mean": st.mean(gaps) if gaps else 0, "interarrival_ms_p50": quantile(gaps, 0.5),
               "duration_s": (ts[-1] - ts[0]) / 1000.0 if len(ts) > 1 else 0}
    return per, hit_tok, summary


HOT_MIN = 20                   # a block held by >= this many requests of the window is a HOT prefix (a system prompt, a tool description)


def hot_blocks(win, hot_min=HOT_MIN):
    """Blocks that many requests of the window open with: system prompts and tool descriptions. The tool-agent window has
    three of them at its head (ids 0, 46, 74; one runs five blocks deep). In production these are re-requested every few
    milliseconds and live in every engine's GPU cache; they are never what the tiers decide about."""
    c = {}
    for r in win:
        for b in r["hash_ids"]:
            c[b] = c.get(b, 0) + 1
    return {b for b, n in c.items() if n >= hot_min}


def session_depth(h, k, hot):
    """How many of the k hit blocks are HOT, counted from the head; k beyond that is session reuse."""
    j = 0
    while j < k and h[j] in hot:
        j += 1
    return j


def spread(win, min_between, min_new_between, length=lambda r: r["input_length"], block=TRACE_BLOCK, hot_min=HOT_MIN):
    """Re-order a window so that a request's reused prefix has LEFT the GPU and the CPU tier before it returns.

    In the trace's own order 9 in 10 hits have their source within 65k tokens -- inside one engine's prefix cache -- because a
    production fleet's other users are not in the trace. T139's construction, applied to trace sessions: walk the trace order,
    and a request whose source was served fewer than `min_between` tokens ago (or fewer than `min_new_between` NEW tokens ago)
    is DEFERRED behind requests that are ready; every session keeps its own sequence (its hit and new-token lengths are the
    trace's), only the interleaving changes. When nothing is ready the earliest deferred request goes anyway and is counted
    (`forced`: typically the window's tail, where only chained extensions remain). Returns (rows, forced_ids): the rows in
    the new order and the set of trace ids that went before their time."""
    pending, out, forced = list(range(len(win))), [], set()
    pos, cum, cum_new = {}, [0], [0]              # pos: trace index -> position in the new order; cum: tokens before position
    seen = {}

    hot = hot_blocks(win, hot_min)

    def ready(i):
        h = win[i]["hash_ids"]; k = 0
        while k < len(h) and h[k] in seen:
            k += 1
        if k == 0 or session_depth(h, k, hot) == k:
            return True                                   # a hot-prefix-only hit: GPU-hot in production too, nothing to spread
        src = seen[h[k - 1]]
        return (cum[-1] - cum[src + 1]) >= min_between and (cum_new[-1] - cum_new[src + 1]) >= min_new_between

    while pending:
        pick = next((j for j, i in enumerate(pending) if ready(i)), None)
        if pick is None:
            pick = 0; forced.add(win[pending[0]].get("_i", pending[0]))
        i = pending.pop(pick)
        h = win[i]["hash_ids"]; k = 0
        while k < len(h) and h[k] in seen:
            k += 1
        L = length(win[i]); hit = min(k * block, L)
        cum.append(cum[-1] + L); cum_new.append(cum_new[-1] + L - hit)
        for b in h:
            seen[b] = len(out)
        out.append(win[i])
    return out, forced


def token_stream(tokenize, need, corpus=CORPUS):
    """At least `need` token ids of corpus text, document after document (no document straddles a block boundary's
    meaning -- it only needs to be text)."""
    ids = []
    with open(corpus) as fh:
        for line in fh:
            d = json.loads(line)
            ids.extend(tokenize(d["text"])[1:])            # drop the per-document BOS
            if len(ids) >= need:
                break
    if len(ids) < need:
        raise SystemExit("the corpus gives %d tokens; %d are needed (more documents in %s)" % (len(ids), need, corpus))
    return ids


def common_prefix(a, b):
    n = min(len(a), len(b)); i = 0
    while i < n and a[i] == b[i]:
        i += 1
    return i


GPU_KV_TOKENS = 65536          # --kv-cache-memory-bytes 17179869184 on Llama-2 at 0.25 MiB per token per GPU (T139's pin)
CPU_TIER_TOKENS = 65536        # LMCACHE_MAX_LOCAL_CPU_SIZE=16 GB per rank at 0.244 MiB per token per rank


def tokenizer_source(tokenizer_path):
    """A repo-relative model directory when it exists, else the path or hub id as given (T182: Qwen/Qwen2.5-7B-Instruct from the cache)."""
    if os.path.isabs(tokenizer_path):
        return tokenizer_path
    local = os.path.join(REPO, tokenizer_path)
    return local if os.path.exists(local) else tokenizer_path


def build(name, trace, n=1000, start=2000, scale=1.0, max_tokens=7900, tokenizer_path="models/llama-2-7b-hf", tokenize=None,
          decode=None, corpus=CORPUS, out_root=WL, seed=0, order="trace", min_between=2 * GPU_KV_TOKENS, min_new_between=CPU_TIER_TOKENS,
          over_window="drop", cpu_tier_tokens=CPU_TIER_TOKENS, target_rate=None):
    """Build the workload. `tokenize(text)->ids` (with BOS) and `decode(ids)->text` default to the serving tokenizer.
    T182 (10-20): every request also carries `arrival_s`, its trace timestamp in seconds from the window's first request (in the
    order served; meaningful for order='trace'), which bench_client.py --arrivals trace replays; `cpu_tier_tokens` sizes the CPU-tier
    share for the serving model (Llama-2's 65,536 by default); `target_rate` (requests/s) records the --time-scale that reaches it."""
    if tokenize is None or decode is None:
        from transformers import AutoTokenizer
        tok = AutoTokenizer.from_pretrained(tokenizer_source(tokenizer_path))
        tokenize = lambda text: tok(text, add_special_tokens=True)["input_ids"]  # noqa: E731
        decode = lambda ids: tok.decode(ids, skip_special_tokens=True)           # noqa: E731
    block = block_tokens(scale)
    rows_all = load_trace(trace) if isinstance(trace, str) else trace
    if start + n > len(rows_all):
        raise SystemExit("the trace has %d requests; the window %d+%d runs past its end" % (len(rows_all), start, n))
    for i, r in enumerate(rows_all):
        r.setdefault("_i", i)
    if over_window == "drop":
        # a request longer than the serving window is LEFT OUT (a conversation that outgrew the window stops being served),
        # never truncated: a truncated turn would equal its truncated predecessor and read as a 100 % hit with no new tokens
        fits = [r for r in rows_all[start:] if int(round(r["input_length"] * scale)) <= max_tokens - MARGIN]
        if len(fits) < n:
            raise SystemExit("only %d requests from %d fit %d tokens; the window needs %d" % (len(fits), start, max_tokens, n))
        win = fits[:n]
        dropped = (win[-1]["_i"] - start + 1) - n           # trace rows inside the span that were left out
    elif over_window == "truncate":
        win = rows_all[start:start + n]; dropped = 0
    else:
        raise ValueError("over_window must be 'drop' or 'truncate', not %r" % (over_window,))
    _, _, trace_order_stats = trace_stats(win)                # the window as the trace orders it, in the trace's own tokens
    forced = set()
    if order == "spread":
        served_len = lambda r: min(int(round(r["input_length"] * scale)), max_tokens - MARGIN)  # noqa: E731
        win, forced = spread(win, min_between, min_new_between, length=served_len, block=block)
    elif order != "trace":
        raise ValueError("order must be 'trace' or 'spread', not %r" % (order,))
    per, _, win_stats = trace_stats(win)                      # the window's structure in the order SERVED, trace tokens
    _, _, full_stats = trace_stats(rows_all)

    distinct = []
    index = {}
    for r in win:
        for b in r["hash_ids"]:
            if b not in index:
                index[b] = len(distinct); distinct.append(b)
    stream = token_stream(tokenize, len(distinct) * block, corpus)

    def slice_of(b):
        i = index[b]
        return stream[i * block:(i + 1) * block]

    hot = hot_blocks(win)
    rows, prompt_ids, kept_len, truncated, lost = [], [], [], 0, 0
    for i, r in enumerate(win):
        length = int(round(r["input_length"] * scale))
        ids = []
        for b in r["hash_ids"]:
            ids.extend(slice_of(b))
            if len(ids) >= length:
                break
        ids = ids[:length]
        if len(ids) > max_tokens - MARGIN:
            truncated += 1; lost += len(ids) - (max_tokens - MARGIN)
            ids = ids[:max_tokens - MARGIN]
        kept_len.append(len(ids))
        prompt = decode(ids)
        real_ids = tokenize(prompt)
        if len(real_ids) > max_tokens:
            raise SystemExit("request %d re-tokenises to %d tokens > max_tokens %d: the margin %d is too small for this tokenizer"
                             % (r["_i"], len(real_ids), max_tokens, MARGIN))
        prompt_ids.append(real_ids)
        k, src = per[i]
        hit = (common_prefix(prompt_ids[src], real_ids) // CHUNK) * CHUNK if src is not None else 0
        # the hit the window allows: the shared blocks, bounded by what BOTH prompts actually hold (a source's partial last
        # block, a truncated source), floored to the chunk -- the tokenizer's boundary effects are the only difference left
        ideal = (min(k * block, len(ids), kept_len[src]) // CHUNK) * CHUNK if src is not None else 0
        session = src if (k and session_depth(r["hash_ids"], k, hot) < k) else None     # reuse beyond the hot prefix
        rows.append({"prompt": prompt, "prefix_key": "mc%d" % (r["hash_ids"][k - 1] if k else r["hash_ids"][0]),
                     "trace_index": r["_i"], "blocks": len(r["hash_ids"]), "hit_blocks": k, "hit_source": src, "session_source": session,
                     "arrival_s": (r["timestamp"] - win[0]["timestamp"]) / 1000.0 if "timestamp" in r and "timestamp" in win[0] else None,
                     "spread_forced": r["_i"] in forced,
                     "tokens": len(real_ids), "hit_tokens": hit, "ideal_hit_tokens": ideal, "truncated": len(ids) < length})

    od = os.path.join(out_root, name)
    os.makedirs(od, exist_ok=True)
    with open(os.path.join(od, "requests.jsonl"), "w") as fh:
        for r in rows:
            fh.write(json.dumps({"prompt": r["prompt"], "prefix_key": r["prefix_key"], "trace_index": r["trace_index"],
                                 "hit_source": r["hit_source"], "session_source": r["session_source"], "arrival_s": r["arrival_s"]}) + "\n")

    cum, cum_new, between, between_new = [0], [0], [], []
    for i, r in enumerate(rows):
        cum.append(cum[-1] + r["tokens"]); cum_new.append(cum_new[-1] + r["tokens"] - r["hit_tokens"])
        if r["session_source"] is not None and not r["spread_forced"]:        # a forced request is counted, not averaged in
            between.append(cum[i] - cum[r["session_source"] + 1]); between_new.append(cum_new[i] - cum_new[r["session_source"] + 1])
    def stats(sub):
        toks = [r["tokens"] for r in sub]; hits = [r["hit_tokens"] for r in sub if r["hit_tokens"] > 0]
        sess = [r["hit_tokens"] for r in sub if r["session_source"] is not None]
        return {"n": len(sub), "mean_input_tokens": st.mean(toks), "max_input_tokens": max(toks), "input_tokens_p50": quantile(toks, 0.5),
                "requests_with_a_hit": len(hits), "hit_share": len(hits) / len(sub),
                "hit_tokens_p10": quantile(hits, 0.1), "hit_tokens_p50": quantile(hits, 0.5), "hit_tokens_p90": quantile(hits, 0.9),
                "hit_tokens_max": max(hits) if hits else 0, "hits_below_4096": sum(h < 4096 for h in hits),
                "hits_at_or_above_4096": sum(h >= 4096 for h in hits), "kv_reuse_ratio": sum(r["hit_tokens"] for r in sub) / sum(toks),
                "requests_with_session_reuse": len(sess), "requests_with_hot_prefix_only_hit": len(hits) - len(sess),
                "session_hit_tokens_p10": quantile(sess, 0.1), "session_hit_tokens_p50": quantile(sess, 0.5), "session_hit_tokens_p90": quantile(sess, 0.9),
                "session_hits_below_4096": sum(h < 4096 for h in sess), "session_hits_at_or_above_4096": sum(h >= 4096 for h in sess)}

    built = dict(stats(rows))
    built.update({"requests_truncated": truncated, "truncated_share": truncated / len(rows), "tokens_lost_to_truncation": lost,
                  "realized_minus_ideal_hit_tokens_mean": st.mean(r["hit_tokens"] - r["ideal_hit_tokens"] for r in rows),
                  "hot_blocks": len(hot), "hot_block_min_requests": HOT_MIN,
                  "tokens_between_request_and_source_p10": quantile(between, 0.1), "tokens_between_request_and_source_p50": quantile(between, 0.5),
                  "tokens_between_request_and_source_min": min(between) if between else 0,
                  "sources_within_gpu_budget_share": sum(b < GPU_KV_TOKENS for b in between) / len(between) if between else 0,
                  "new_tokens_between_request_and_source_p50": quantile(between_new, 0.5),
                  "new_tokens_between_request_and_source_min": min(between_new) if between_new else 0,
                  "sources_within_cpu_tier_share": sum(b < cpu_tier_tokens for b in between_new) / len(between_new) if between_new else 0,
                  "cpu_tier_tokens_assumed": cpu_tier_tokens})
    arr = [r["arrival_s"] for r in rows if r["arrival_s"] is not None]
    span = (max(arr) - min(arr)) if arr else 0.0
    replay = {"arrival_s_recorded": bool(arr), "span_s": round(span, 1), "original_rate_per_s": round((len(arr) - 1) / span, 3) if span else None,
              "target_rate_per_s": target_rate, "time_scale": (round(((len(arr) - 1) / span) / target_rate, 3) if (span and target_rate) else None),
              "monotone_in_served_order": all(a <= b for a, b in zip(arr, arr[1:]))}
    man = {"name": name, "n_requests": len(rows), "kind": "production-shaped: a public trace's prefix-block structure, our text",
           "source_trace": os.path.basename(trace) if isinstance(trace, str) else "in-memory", "source_dataset": SOURCE,
           "trace_block_tokens": TRACE_BLOCK, "scale": scale, "block_tokens": block, "window_start": start, "window_n": n,
           "max_tokens": max_tokens, "serving_model_tokenizer": tokenizer_path, "corpus": os.path.basename(corpus), "seed": seed,
           "over_window": over_window, "requests_over_the_window_left_out": dropped, "window_span_in_trace": [start, win[-1]["_i"]],
           "order": order, "spread_min_tokens_between": min_between if order == "spread" else None,
           "spread_min_new_tokens_between": min_new_between if order == "spread" else None, "spread_forced": len(forced),
           "spread_forced_positions": sorted(i for i, r in enumerate(rows) if r["spread_forced"]),
           "trace_order_ideal": trace_order_stats,
           "chunk_tokens": CHUNK, "output_tokens": 16, "distinct_blocks_in_window": len(distinct),
           "requests_starting_with_the_shared_block": sum(r["hash_ids"][0] == win[0]["hash_ids"][0] for r in win) / len(win),
           "schedule_note": "the trace's arrival times are recorded (trace_window.interarrival_ms_*, and per request as arrival_s); "
                            "replayed ONLY by bench_client.py --arrivals trace (T182); otherwise the client's schedule sets the load",
           "replay": replay,
           "trace_full": full_stats, "trace_window_ideal": win_stats, "built": built, "first_300": stats(rows[:300]),
           "units_note": "trace_full, trace_order_ideal and trace_window_ideal are in the trace's own tokens (unscaled, "
                         "untruncated; trace_window_ideal in the order served); built is in the serving tokenizer's tokens "
                         "after scale and truncation",
           "note": "hit_tokens = token-level common prefix with the most recent served request holding the block, after "
                   "re-tokenising the decoded prompt, floored to the 256-token chunk; ideal = trace blocks x block_tokens"}
    json.dump(man, open(os.path.join(od, "manifest.json"), "w"), indent=1)
    return man, rows


def verify(name, out_root=WL):
    """Re-read a built workload: every request with a hit source starts with that source's prompt up to the shared part, and
    a request's source is always an earlier request."""
    rows = [json.loads(l) for l in open(os.path.join(out_root, name, "requests.jsonl")) if l.strip()]
    man = json.load(open(os.path.join(out_root, name, "manifest.json")))
    ok_order = all(r["hit_source"] is None or r["hit_source"] < i for i, r in enumerate(rows))
    shared = []
    for i, r in enumerate(rows):
        s = r["hit_source"]
        if s is not None:
            a, b = rows[s]["prompt"], r["prompt"]
            shared.append(common_prefix(a, b) / max(1, min(len(a), len(b))))
    return {"n": len(rows), "sources_precede": ok_order, "requests_with_a_source": len(shared),
            "min_shared_char_fraction": min(shared) if shared else None, "block_tokens": man["block_tokens"]}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("name")
    ap.add_argument("--trace")
    ap.add_argument("--n", type=int, default=1000)
    ap.add_argument("--start", type=int, default=2000)
    ap.add_argument("--scale", type=float, default=1.0)
    ap.add_argument("--max-tokens", type=int, default=7900)
    ap.add_argument("--tokenizer", default="models/llama-2-7b-hf")
    ap.add_argument("--corpus", default=CORPUS)
    ap.add_argument("--out-root", default=WL)
    ap.add_argument("--order", choices=("trace", "spread"), default="trace",
                    help="trace: the trace's own order (9 in 10 sources inside one engine's GPU cache); spread: sessions interleaved so the reused prefix has left the GPU and the CPU tier")
    ap.add_argument("--min-between", type=int, default=2 * GPU_KV_TOKENS)
    ap.add_argument("--min-new-between", type=int, default=CPU_TIER_TOKENS)
    ap.add_argument("--over-window", choices=("drop", "truncate"), default="drop")
    ap.add_argument("--cpu-tier-tokens", type=int, default=CPU_TIER_TOKENS, help="T182: the CPU tier in the serving model's tokens (Qwen2.5: 16 GB / 57,344 B = 279,620)")
    ap.add_argument("--target-rate", type=float, default=None, help="T182: record the --time-scale that replays the window at this mean rate (requests/s)")
    ap.add_argument("--verify", action="store_true")
    a = ap.parse_args(argv)
    if a.verify:
        print(json.dumps(verify(a.name, a.out_root)))
        return 0
    if not a.trace:
        ap.error("--trace is required to build")
    man, _ = build(a.name, a.trace, a.n, a.start, a.scale, a.max_tokens, tokenizer_path=a.tokenizer, corpus=a.corpus, out_root=a.out_root,
                   order=a.order, min_between=a.min_between, min_new_between=a.min_new_between, over_window=a.over_window,
                   cpu_tier_tokens=a.cpu_tier_tokens, target_rate=a.target_rate)
    b, w = man["built"], man["trace_window_ideal"]
    print(f"{man['name']}: n={b['n']} from {man['source_trace']}[{man['window_start']}:{man['window_start'] + man['window_n']}] x{man['scale']:g} "
          f"| mean {b['mean_input_tokens']:.0f} tokens (window ideal {w['input_tokens_mean'] * man['scale']:.0f}), max {b['max_input_tokens']}, "
          f"over the window: {man['requests_over_the_window_left_out']} left out, {b['requests_truncated']} truncated | hits {b['requests_with_a_hit']} ({b['hit_share']:.0%}; "
          f"trace window {w['hit_share']:.0%}), hit tokens p10/p50/p90 {b['hit_tokens_p10']}/{b['hit_tokens_p50']}/{b['hit_tokens_p90']}, "
          f"below/at-or-above 4,096: {b['hits_below_4096']}/{b['hits_at_or_above_4096']}, reuse {b['kv_reuse_ratio']:.0%} "
          f"(window ideal {w['kv_reuse_ratio']:.0%}); realized-ideal hit {b['realized_minus_ideal_hit_tokens_mean']:+.0f} tokens | order {man['order']}: "
          f"session reuse on {b['requests_with_session_reuse']} requests (hot-prefix-only hits {b['requests_with_hot_prefix_only_hit']}; {b['hot_blocks']} hot blocks), "
          f"sources inside the GPU budget {b['sources_within_gpu_budget_share']:.0%}, inside the CPU tier {b['sources_within_cpu_tier_share']:.0%}, "
          f"min tokens between {b['tokens_between_request_and_source_min']}, forced {man['spread_forced']}")
    r = man["replay"]
    print(f"replay: arrival_s recorded {r['arrival_s_recorded']}, span {r['span_s']} s, original rate {r['original_rate_per_s']}/s, "
          f"target {r['target_rate_per_s']}/s -> --time-scale {r['time_scale']}, monotone {r['monotone_in_served_order']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
