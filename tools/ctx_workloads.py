#!/usr/bin/env python3
"""Derive shorter/longer-prefix variants of hiloc4800L with the SAME request sequence.

Why derive instead of regenerate: the generator (rag_workload.py) fixes the corpus, the
queries, the retrieval and the shuffle from the seed; target_input_tokens only sets how many
tokens of each document survive (per_doc = (target - 64) // 2). So a length variant is the
same 4,800 requests -- same prefix keys, same doc pairs, same queries, same order -- with each
document cut at a different token count. Deriving from the banked workload guarantees that,
regardless of which exact CLI produced hiloc4800L (its recipe was not recorded).

Documents come from the corpus cache the generator used (data/workload/_corpus_cache/
minchars20000.jsonl, doc_id = line index), tokenized with the serving tokenizer named in
hiloc4800L's manifest. Prompt template is copied from rag_workload.make_prompt.

Usage:
  ctx_workloads.py <name> <target_tokens> [--limit N] [--out-root DIR] [--tokenizer PATH_OR_HUB_ID]
  ctx_workloads.py --verify <name>          # sequence identical to hiloc4800L + token stats
"""
import argparse
import json
import os
import statistics as st
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WL = os.path.join(REPO, "data", "workload")
BASE = "hiloc4800L"
TOP_K = 2


def load_base(root=WL):
    rows = [json.loads(l) for l in open(os.path.join(root, BASE, "requests.jsonl")) if l.strip()]
    man = json.load(open(os.path.join(root, BASE, "manifest.json")))
    return rows, man


def load_corpus(n, root=WL):
    p = os.path.join(root, "_corpus_cache", "minchars20000.jsonl")
    docs = [json.loads(l) for l in open(p) if l.strip()]
    return docs[:n]


def make_prompt(doc_texts, query):
    prompt = "".join(f"Document {i + 1}:\n{p}\n\n" for i, p in enumerate(doc_texts))
    return prompt + f"Question: {query}\nAnswer:"


def derive(name, target, limit=None, out_root=WL, tokenizer_path=None):
    from transformers import AutoTokenizer
    rows, man = load_base(out_root if os.path.exists(os.path.join(out_root, BASE)) else WL)
    tok = AutoTokenizer.from_pretrained(tokenizer_path or os.path.join(REPO, man["serving_model_tokenizer"]))
    corpus = load_corpus(man["corpus_size"], WL)
    per_doc = (target - 64) // TOP_K
    cut = {}  # doc_id -> text cut at per_doc tokens (tokenize each doc once)
    out, lens, short_docs = [], [], 0
    for r in rows[:limit] if limit else rows:
        parts = []
        for did in r["doc_ids"]:
            if did not in cut:
                ids = tok.encode(corpus[did]["text"], add_special_tokens=False)
                if len(ids) < per_doc:
                    short_docs += 1
                cut[did] = tok.decode(ids[:per_doc])
            parts.append(cut[did])
        prompt = make_prompt(parts, r["query"])
        lens.append(len(tok(prompt, add_special_tokens=True)["input_ids"]))
        out.append({"prompt": prompt, "prefix_key": r["prefix_key"], "doc_ids": r["doc_ids"], "query": r["query"]})
    od = os.path.join(out_root, name)
    os.makedirs(od, exist_ok=True)
    with open(os.path.join(od, "requests.jsonl"), "w") as f:
        for r in out:
            f.write(json.dumps(r) + "\n")
    m = dict(man)
    if tokenizer_path:          # 10-01 (T137): a variant cut with ANOTHER model's tokenizer says so -- the lengths are in ITS tokens
        m["serving_model_tokenizer"] = tokenizer_path
    m.update({"name": name, "n_requests": len(out), "target_input_tokens": target,
              "measured_mean_input_tokens": st.mean(lens), "measured_max_input_tokens": max(lens),
              "derived_from": BASE, "docs_shorter_than_budget": short_docs,
              "note": "same request sequence as hiloc4800L; only the per-document token cut differs"})
    json.dump(m, open(os.path.join(od, "manifest.json"), "w"), indent=1)
    return m


def verify(name, root=WL):
    base, _ = load_base(root)
    rows = [json.loads(l) for l in open(os.path.join(root, name, "requests.jsonl")) if l.strip()]
    n = len(rows)
    same = all(a["prefix_key"] == b["prefix_key"] and a["doc_ids"] == b["doc_ids"] and a["query"] == b["query"]
               for a, b in zip(base[:n], rows))
    m = json.load(open(os.path.join(root, name, "manifest.json")))
    return {"n": n, "sequence_identical": same, "mean_tokens": m.get("measured_mean_input_tokens"),
            "max_tokens": m.get("measured_max_input_tokens"), "short_docs": m.get("docs_shorter_than_budget")}


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("name", nargs="?")
    ap.add_argument("target", nargs="?", type=int)
    ap.add_argument("--limit", type=int)
    ap.add_argument("--out-root", default=WL)
    ap.add_argument("--tokenizer", help="cut with this tokenizer (a path or a cached hub id) instead of hiloc4800L's; recorded in the manifest")
    ap.add_argument("--verify")
    a = ap.parse_args(argv)
    if a.verify:
        print(json.dumps(verify(a.verify, a.out_root)))
        return 0
    if not a.name or not a.target:
        ap.error("name and target required")
    m = derive(a.name, a.target, a.limit, a.out_root, a.tokenizer)
    print(f"{m['name']}: n={m['n_requests']} target={m['target_input_tokens']} mean={m['measured_mean_input_tokens']:.0f} "
          f"max={m['measured_max_input_tokens']} short_docs={m['docs_shorter_than_budget']}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
