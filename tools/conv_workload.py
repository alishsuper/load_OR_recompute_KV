#!/usr/bin/env python3
"""A MULTI-TURN CONVERSATION WORKLOAD from a public chat dataset (T139, 2026-10-03): the cached prefix GROWS turn by turn.

Why. Every workload so far comes from one generator (rag_workload.py: Wikipedia documents, SQuAD questions, two documents per
request), so a cached prefix is exactly one or two documents long. A conversation is the other common reuse structure: turn t's
prompt is turn t-1's prompt plus the assistant's reply plus the next user message, so the previous turn's KV is a prefix of
this turn's, and its length is different at every turn. Two of the ten closest works (MTDS, CachedAttention) evaluate on
ShareGPT. The TEXT does not change our timings -- loading and recomputing both cost per token -- the STRUCTURE does.

What it builds. From the dataset's conversations (alternating human / gpt turns):
  * a request per human turn: prompt = every earlier turn + this user message, as plain text
        USER: <m1>\\nASSISTANT: <a1>\\nUSER: <m2>\\nASSISTANT:
    so turn t's prompt starts with turn t-1's prompt, character for character. The assistant text is the DATASET's reply (the
    engine's own 16-token answer is discarded), which is how a chat trace is replayed;
  * conversations are kept while the prompt fits the serving window (max_tokens, in the serving tokenizer's tokens) and only
    if they have at least min_turns such turns;
  * the order interleaves `active` conversations round-robin: a conversation's next turn arrives exactly `active` requests
    after its previous one (a finished conversation's slot is taken by a new one, which starts at its first turn). The reuse
    distance is therefore fixed by construction -- far enough that the previous turn's KV has left the GPU's own prefix cache
    (the manifest records the tokens that pass between a conversation's turns, to check it against the GPU's KV budget);
  * the first `active` conversations start MID-conversation, at a seeded random turn: a server sees conversations already
    under way, and without this the first rounds would be all first turns -- short prompts, no hits, nothing evicted -- and
    an arm of 1,000 requests would spend a third of itself warming up. A conversation that starts mid-way has no hit on its
    first request here (its earlier turns were never served), then continues turn by turn.

The manifest records what was BUILT, measured with the serving tokenizer: prompt lengths, and for every request the hit it
can get -- the token-level common prefix with its previous turn, floored to the 256-token chunk LMCache stores.

Usage:
  conv_workload.py <name> --source sg_90k_part1.json [--n 4800] [--active 60] [--max-tokens 8000] [--min-turns 6]
                   [--min-final-tokens 2500] [--seed 0] [--tokenizer models/llama-2-7b-hf] [--out-root data/workload]
"""
from __future__ import annotations

import argparse
import html
import json
import os
import random
import re
import statistics as st
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WL = os.path.join(REPO, "data", "workload")
CHUNK = 256
TAG = re.compile(r"<[^>]+>")
BLANKS = re.compile(r"\n{3,}")


def clean(text):
    """Dataset replies are scraped HTML: strip the tags, unescape the entities, collapse runs of blank lines."""
    return BLANKS.sub("\n\n", html.unescape(TAG.sub("", text or ""))).strip()


def turns_of(conv):
    """[(user message, assistant reply)] for a well-formed conversation (strictly alternating, starting with the human,
    nothing empty); None otherwise. A trailing human turn without a reply is kept with reply ''."""
    msgs = conv.get("conversations") or []
    out, i = [], 0
    while i < len(msgs):
        if msgs[i].get("from") != "human":
            return None
        u = clean(msgs[i].get("value"))
        a = ""
        if i + 1 < len(msgs):
            if msgs[i + 1].get("from") != "gpt":
                return None
            a = clean(msgs[i + 1].get("value"))
        if not u or (i + 1 < len(msgs) and not a):
            return None
        out.append((u, a)); i += 2
    return out or None


def prompts_of(turns):
    """One prompt per human turn; each is a character-for-character extension of the one before."""
    out, hist = [], ""
    for u, a in turns:
        hist += ("\n" if hist else "") + "USER: " + u + "\nASSISTANT:"
        out.append(hist)
        hist += " " + a
    return out


def common_prefix(a, b):
    n = min(len(a), len(b)); i = 0
    while i < n and a[i] == b[i]:
        i += 1
    return i


def build(name, source, n=4800, active=60, max_tokens=8000, min_turns=6, min_final_tokens=2500, seed=0, tokenize=None,
          tokenizer_path="models/llama-2-7b-hf", out_root=WL, first=1000):
    """Build the workload. `tokenize(text) -> token ids` defaults to the serving tokenizer (with its BOS, as the engine adds)."""
    if tokenize is None:
        from transformers import AutoTokenizer
        tok = AutoTokenizer.from_pretrained(os.path.join(REPO, tokenizer_path) if not os.path.isabs(tokenizer_path) else tokenizer_path)
        tokenize = lambda text: tok(text, add_special_tokens=True)["input_ids"]  # noqa: E731
    convs = source if isinstance(source, list) else json.load(open(source))
    order = list(range(len(convs)))
    random.Random(seed).shuffle(order)

    def candidates():
        """Conversations in seeded order that are well formed, long enough in turns, and grow to a useful length."""
        for ci in order:
            turns = turns_of(convs[ci])
            if not turns or len(turns) < min_turns:
                continue
            kept = []                                             # [(prompt, token ids)] while it fits the window
            for p in prompts_of(turns):
                ids = tokenize(p)
                if len(ids) > max_tokens:
                    break
                kept.append((p, ids))
            if len(kept) < min_turns or len(kept[-1][1]) < min_final_tokens:
                continue
            yield str(convs[ci].get("id", ci)), kept

    gen = candidates()
    slots, used, rows, exhausted = [], 0, [], False

    def take():
        nonlocal used, exhausted
        try:
            cid, kept = next(gen)
        except StopIteration:
            exhausted = True
            return None
        used += 1
        return {"cid": cid, "kept": kept, "t": 0}

    rng = random.Random(seed + 1)
    for _ in range(active):
        s = take()
        if s is None:
            break
        s["t"] = rng.randint(0, max(0, len(s["kept"]) - 2))        # mid-conversation, with at least two turns left
        slots.append(s)
    if len(slots) < active:
        raise SystemExit(f"only {len(slots)} usable conversation(s); need {active} active at once")
    k = 0
    while len(rows) < n:
        s = slots[k]
        if s["t"] >= len(s["kept"]):
            new = take()
            if new is None:
                break                                              # the source ran out: a shorter workload, said in the manifest
            slots[k] = s = new
        p, ids = s["kept"][s["t"]]
        prev = s["kept"][s["t"] - 1][1] if s.get("served") else None      # a hit needs the previous turn to have been SERVED
        hit = (common_prefix(prev, ids) // CHUNK) * CHUNK if prev is not None else 0
        rows.append({"prompt": p, "prefix_key": s["cid"], "conv_id": s["cid"], "turn": s["t"] + 1, "tokens": len(ids), "hit_tokens": hit})
        s["t"] += 1; s["served"] = True
        k = (k + 1) % active

    od = os.path.join(out_root, name)
    os.makedirs(od, exist_ok=True)
    with open(os.path.join(od, "requests.jsonl"), "w") as fh:
        for r in rows:
            fh.write(json.dumps({"prompt": r["prompt"], "prefix_key": r["prefix_key"], "conv_id": r["conv_id"], "turn": r["turn"]}) + "\n")

    def stats(sub):
        toks = [r["tokens"] for r in sub]; hits = [r["hit_tokens"] for r in sub if r["hit_tokens"] > 0]
        q = lambda v, x: sorted(v)[min(len(v) - 1, int(x * len(v)))] if v else 0  # noqa: E731
        return {"n": len(sub), "mean_input_tokens": st.mean(toks) if toks else 0, "max_input_tokens": max(toks) if toks else 0,
                "requests_with_a_hit": len(hits), "hit_share": len(hits) / len(sub) if sub else 0,
                "hit_tokens_p10": q(hits, 0.10), "hit_tokens_p50": q(hits, 0.50), "hit_tokens_p90": q(hits, 0.90),
                "hit_tokens_max": max(hits) if hits else 0, "hits_below_4096": sum(h < 4096 for h in hits),
                "hits_at_or_above_4096": sum(h >= 4096 for h in hits),
                "kv_reuse_ratio": sum(hits) / sum(toks) if toks else 0,
                "conversations": len({r["conv_id"] for r in sub}), "max_turn": max((r["turn"] for r in sub), default=0)}

    # tokens that pass through the engine between a conversation's consecutive turns (what must exceed the GPU's KV budget
    # for the previous turn to have left the GPU's own prefix cache), and the NEW tokens among them (what the tiers must hold)
    cum, cum_new, last_i, between, between_new = [0], [0], {}, [], []
    for i, r in enumerate(rows):
        cum.append(cum[-1] + r["tokens"]); cum_new.append(cum_new[-1] + r["tokens"] - r["hit_tokens"])
        j = last_i.get(r["conv_id"])
        if j is not None:
            between.append(cum[i] - cum[j + 1]); between_new.append(cum_new[i] - cum_new[j + 1])
        last_i[r["conv_id"]] = i
    qq = lambda v, x: sorted(v)[min(len(v) - 1, int(x * len(v)))] if v else 0  # noqa: E731

    man = {"name": name, "n_requests": len(rows), "kind": "multi-turn conversation (prefix grows turn by turn)",
           "source": os.path.basename(source) if isinstance(source, str) else "in-memory",
           "source_dataset": "RyokoAI/ShareGPT52K (cc0-1.0)", "serving_model_tokenizer": tokenizer_path,
           "active_conversations": active, "reuse_distance_requests": active, "max_tokens": max_tokens, "min_turns": min_turns,
           "min_final_tokens": min_final_tokens, "seed": seed, "chunk_tokens": CHUNK, "output_tokens": 16,
           "conversations_used": used, "source_exhausted": exhausted, "initial_slots_start_mid_conversation": True,
           "tokens_between_turns_min": min(between) if between else 0, "tokens_between_turns_p10": qq(between, 0.10),
           "tokens_between_turns_p50": qq(between, 0.50),
           "new_tokens_between_turns_min": min(between_new) if between_new else 0,
           "new_tokens_between_turns_p10": qq(between_new, 0.10), "new_tokens_between_turns_p50": qq(between_new, 0.50),
           "measured_mean_input_tokens": st.mean(r["tokens"] for r in rows) if rows else 0,
           "all": stats(rows), "first_%d" % first: stats(rows[:first]),
           "note": "turn t's prompt = turn t-1's prompt + the dataset's reply + the next user message; hit_tokens = the "
                   "token-level common prefix with the previous turn, floored to the 256-token chunk"}
    json.dump(man, open(os.path.join(od, "manifest.json"), "w"), indent=1)
    return man, rows


def verify(name, out_root=WL):
    """Re-read a built workload: every non-first turn's prompt starts with its conversation's previous prompt, turns are in
    order, and a conversation's consecutive turns are exactly `active` requests apart."""
    rows = [json.loads(l) for l in open(os.path.join(out_root, name, "requests.jsonl")) if l.strip()]
    man = json.load(open(os.path.join(out_root, name, "manifest.json")))
    last, ok_prefix, ok_order, dist = {}, True, True, set()
    for i, r in enumerate(rows):
        prev = last.get(r["conv_id"])
        if prev is not None:
            ok_prefix = ok_prefix and r["prompt"].startswith(rows[prev]["prompt"]) and len(r["prompt"]) > len(rows[prev]["prompt"])
            ok_order = ok_order and r["turn"] == rows[prev]["turn"] + 1
            dist.add(i - prev)
        else:                                   # only the first `active` requests may open a conversation mid-way
            ok_order = ok_order and (r["turn"] == 1 or i < man["active_conversations"])
        last[r["conv_id"]] = i
    return {"n": len(rows), "prefix_extends": ok_prefix, "turns_in_order": ok_order, "reuse_distances": sorted(dist),
            "active": man["active_conversations"]}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("name")
    ap.add_argument("--source")
    ap.add_argument("--n", type=int, default=4800)
    ap.add_argument("--active", type=int, default=60)
    ap.add_argument("--max-tokens", type=int, default=8000)
    ap.add_argument("--min-turns", type=int, default=6)
    ap.add_argument("--min-final-tokens", type=int, default=2500)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--tokenizer", default="models/llama-2-7b-hf")
    ap.add_argument("--out-root", default=WL)
    ap.add_argument("--verify", action="store_true")
    a = ap.parse_args(argv)
    if a.verify:
        print(json.dumps(verify(a.name, a.out_root)))
        return 0
    if not a.source:
        ap.error("--source is required to build")
    man, _ = build(a.name, a.source, a.n, a.active, a.max_tokens, a.min_turns, a.min_final_tokens, a.seed,
                   tokenizer_path=a.tokenizer, out_root=a.out_root)
    f = man["first_1000"]
    print(f"{man['name']}: n={man['n_requests']} conversations={man['conversations_used']} mean={man['measured_mean_input_tokens']:.0f} "
          f"tokens | first 1,000: mean {f['mean_input_tokens']:.0f}, max {f['max_input_tokens']}, hits {f['requests_with_a_hit']} "
          f"({f['hit_share']:.0%}), hit tokens p10/p50/p90 {f['hit_tokens_p10']}/{f['hit_tokens_p50']}/{f['hit_tokens_p90']}, "
          f"below/at-or-above 4,096: {f['hits_below_4096']}/{f['hits_at_or_above_4096']}, reuse {f['kv_reuse_ratio']:.0%}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
