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


TWIN_FIELD = "gpu_twin_of"


def gpu_twins(name, pairs=500, out_root=WL, base_root=None, tokenizer_path=None):
    """T147 (10-08): a workload whose every second request repeats the previous request's two documents with ANOTHER request's
    question, so its document prefix is in vLLM's own GPU prefix cache at reuse distance one. Rows interleave original, twin,
    original, twin: index 2i is hiloc4800L's request i unchanged, index 2i+1 its twin, carrying TWIN_FIELD = i and
    shared_prefix_tokens = the tokens of the common prefix as served (BOS included). The twin's query is request (i + pairs)'s,
    so it differs from the original's; its prompt is make_prompt's template on the same documents."""
    from transformers import AutoTokenizer
    rows, man = load_base(base_root or (out_root if os.path.exists(os.path.join(out_root, BASE)) else WL))
    if 2 * pairs > len(rows):
        raise ValueError(f"{pairs} pairs need {2 * pairs} base requests; hiloc4800L has {len(rows)}")
    tok = AutoTokenizer.from_pretrained(tokenizer_path or os.path.join(REPO, man["serving_model_tokenizer"]))
    out, shared, lens = [], [], []
    for i in range(pairs):
        r = rows[i]
        cut = r["prompt"].rfind("Question:")
        prefix = r["prompt"][:cut]
        q2 = rows[i + pairs]["query"]
        if q2 == r["query"]:
            raise ValueError(f"request {i + pairs} asks request {i}'s question; pick another pairing")
        twin_prompt = prefix + f"Question: {q2}\nAnswer:"
        n_shared = len(tok(prefix, add_special_tokens=True)["input_ids"])
        out.append(dict(r))
        out.append({"prompt": twin_prompt, "prefix_key": r["prefix_key"], "doc_ids": r["doc_ids"], "query": q2,
                    TWIN_FIELD: i, "shared_prefix_tokens": n_shared})
        shared.append(n_shared)
        lens.append(len(tok(twin_prompt, add_special_tokens=True)["input_ids"]))
    od = os.path.join(out_root, name)
    os.makedirs(od, exist_ok=True)
    with open(os.path.join(od, "requests.jsonl"), "w") as f:
        for r in out:
            f.write(json.dumps(r) + "\n")
    m = dict(man)
    if tokenizer_path and not tokenizer_path.rstrip("/").endswith(man["serving_model_tokenizer"].rstrip("/")):
        m["serving_model_tokenizer"] = tokenizer_path          # the same model given by another path is not another tokenizer
    m.update({"name": name, "n_requests": len(out), "pairs": pairs, "derived_from": BASE,
              "measured_mean_input_tokens": st.mean(lens), "measured_max_input_tokens": max(lens),
              "mean_shared_prefix_tokens": st.mean(shared), "min_shared_prefix_tokens": min(shared), "max_shared_prefix_tokens": max(shared),
              "note": "T147: hiloc4800L's requests 0..pairs-1, each followed by a twin on the same documents with request (i + pairs)'s "
                      "question; the twin's document prefix is in the GPU prefix cache at reuse distance one"})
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
    ap.add_argument("--gpu-twins", type=int, metavar="PAIRS", help="T147: derive <name> as PAIRS (original, twin) pairs of hiloc4800L's first PAIRS requests")
    ap.add_argument("--base-root", help="where hiloc4800L lives when deriving into another root (a worktree without the big files)")
    a = ap.parse_args(argv)
    if a.verify:
        print(json.dumps(verify(a.verify, a.out_root)))
        return 0
    if a.gpu_twins:
        if not a.name:
            ap.error("name required")
        m = gpu_twins(a.name, a.gpu_twins, a.out_root, a.base_root, a.tokenizer)
        print(json.dumps({k: m[k] for k in ("name", "n_requests", "pairs", "mean_shared_prefix_tokens", "min_shared_prefix_tokens",
                                             "max_shared_prefix_tokens", "measured_mean_input_tokens", "measured_max_input_tokens")}))
        return 0
    if not a.name or not a.target:
        ap.error("name and target required")
    m = derive(a.name, a.target, a.limit, a.out_root, a.tokenizer)
    print(f"{m['name']}: n={m['n_requests']} target={m['target_input_tokens']} mean={m['measured_mean_input_tokens']:.0f} "
          f"max={m['measured_max_input_tokens']} short_docs={m['docs_shorter_than_budget']}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
