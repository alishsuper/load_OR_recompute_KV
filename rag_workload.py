"""
rag_workload.py -- reproduce PCR's RAG workload construction.

Target (PCR §6.1): Wikipedia corpus, SQuAD queries, MiniLM embeddings, top-2
docs retrieved per query, ~6.8k tokens average input, 16 output tokens,
dataset sizes 1,000 and 2,000, KV-reuse repetition ratios 40% and 35%.

Three construction details that decide whether KV reuse happens at all. Each
is a real trap, not a stylistic choice:

1. DOCUMENT ORDER MUST BE CANONICAL. KV-cache reuse is *prefix*-based. If
   query A retrieves (doc7, doc3) and query B retrieves (doc3, doc7), the
   token sequences differ from token 0 and share no reusable prefix at all --
   the repetition ratio would collapse to near zero for reasons that have
   nothing to do with the tiering policy. We sort retrieved docs by id so the
   same document *set* always yields the same prefix.

2. DOCUMENTS GO FIRST, QUERY LAST. Prompt is [doc][doc][query]. Putting the
   query first would make every prompt diverge at token ~0 and destroy reuse.

3. TOKENS ARE COUNTED WITH THE SERVING MODEL'S TOKENIZER. "6.8k tokens" is
   only meaningful in the tokenizer the engine actually uses; counting with
   MiniLM's tokenizer or with whitespace would silently miss the target.

Deviation from PCR that must be reported with any result: PCR does not state
its Wikipedia corpus size. Corpus size is the main lever on repetition ratio
(smaller corpus -> same docs retrieved more often), so we instead treat PCR's
*reported repetition ratios* (40% / 35%) as the thing to match, and tune
corpus size to hit them. The measured ratio is recorded in the manifest.
"""
from __future__ import annotations

import argparse
import json
import logging
import random
from dataclasses import dataclass, asdict
from pathlib import Path

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("rag_workload")

DATA_DIR = Path(__file__).parent / "data" / "workload"
EMBED_MODEL = "sentence-transformers/all-MiniLM-L6-v2"  # PCR's MiniLM
SERVING_MODEL = "Qwen/Qwen2.5-7B-Instruct"  # tokenizer must match what we serve

TARGET_INPUT_TOKENS = 6800  # PCR: ~6.8k average input
TOP_K = 2                   # PCR: top-2 documents per query
OUTPUT_TOKENS = 16          # PCR: fixed 16-token output (prefill-focused)


@dataclass
class WorkloadManifest:
    """Everything needed to interpret a result set. Saved next to the data."""
    name: str
    n_requests: int
    corpus_size: int
    top_k: int
    target_input_tokens: int
    measured_mean_input_tokens: float
    # Primary comparability metric vs PCR (token-level KV reuse).
    measured_kv_reuse_ratio: float
    # Secondary: fraction of requests that are exact doc-pair repeats.
    measured_repetition_ratio: float
    target_repetition_ratio: float
    output_tokens: int
    embed_model: str
    serving_model_tokenizer: str
    oversampled: bool
    seed: int


def build_corpus(corpus_size: int, min_chars: int, seed: int) -> list[dict]:
    """Stream Wikipedia articles long enough to fill ~half a 6.8k-token prompt.

    Cached on disk. Articles this long (>=20k chars) are rare, so collecting a
    few hundred means scanning tens of thousands of rows -- ~2 min per build.
    Since corpus size is the main tuning lever for the reuse ratio, re-tuning
    would otherwise re-stream Wikipedia every time. The stream is
    deterministic, so a cache of N docs is a valid superset for any request
    for <=N docs at the same min_chars.
    """
    import json as _json
    from datasets import load_dataset

    cache_dir = DATA_DIR / "_corpus_cache"
    cache_dir.mkdir(parents=True, exist_ok=True)
    cache = cache_dir / f"minchars{min_chars}.jsonl"

    if cache.exists():
        cached = [_json.loads(l) for l in cache.read_text().splitlines() if l]
        if len(cached) >= corpus_size:
            log.info("corpus cache hit: using %d of %d cached docs",
                     corpus_size, len(cached))
            return cached[:corpus_size]
        log.info("corpus cache has %d docs, need %d -- re-streaming",
                 len(cached), corpus_size)

    log.info("streaming Wikipedia for %d articles (min %d chars)...",
             corpus_size, min_chars)
    ds = load_dataset("wikimedia/wikipedia", "20231101.en",
                      split="train", streaming=True)
    corpus: list[dict] = []
    for i, row in enumerate(ds):
        text = row.get("text") or ""
        if len(text) < min_chars:
            continue
        corpus.append({"doc_id": len(corpus), "title": row.get("title", ""),
                       "text": text})
        if len(corpus) >= corpus_size:
            break
        if i > corpus_size * 200:  # safety valve against pathological streams
            log.warning("scanned %d rows, stopping early with %d docs", i, len(corpus))
            break
    log.info("corpus: %d docs", len(corpus))
    with cache.open("w") as f:
        for d in corpus:
            f.write(_json.dumps(d) + "\n")
    log.info("cached corpus -> %s", cache)
    return corpus


def load_queries(n: int, seed: int) -> list[str]:
    """SQuAD questions -- PCR's query source."""
    from datasets import load_dataset

    ds = load_dataset("rajpurkar/squad", split="train")
    questions = list(dict.fromkeys(ds["question"]))  # dedupe, keep order
    rng = random.Random(seed)
    rng.shuffle(questions)
    log.info("queries: %d unique SQuAD questions available, using %d",
             len(questions), min(n, len(questions)))
    return questions[:n]


def embed(texts: list[str], batch_size: int = 64):
    from sentence_transformers import SentenceTransformer

    # CPU by design: MiniLM is tiny and this must not contend with another
    # user's GPU job (see Shared-Hardware Etiquette).
    model = SentenceTransformer(EMBED_MODEL, device="cpu")
    return model.encode(texts, batch_size=batch_size, convert_to_numpy=True,
                        normalize_embeddings=True, show_progress_bar=True)


def build(args: argparse.Namespace) -> None:
    import numpy as np
    from transformers import AutoTokenizer

    rng = random.Random(args.seed)
    out_dir = DATA_DIR / args.name
    out_dir.mkdir(parents=True, exist_ok=True)

    corpus = build_corpus(args.corpus_size, args.min_doc_chars, args.seed)
    if len(corpus) < TOP_K:
        raise SystemExit("corpus too small to retrieve top-2")
    queries = load_queries(args.n_unique_queries, args.seed)

    log.info("embedding corpus (%d docs) with MiniLM on CPU...", len(corpus))
    doc_emb = embed([d["text"][:2000] for d in corpus])  # MiniLM truncates anyway
    log.info("embedding %d queries...", len(queries))
    q_emb = embed(queries)

    # Cosine similarity via normalized dot product; top-K per query.
    log.info("retrieving top-%d docs per query...", TOP_K)
    sims = q_emb @ doc_emb.T
    topk = np.argpartition(-sims, TOP_K, axis=1)[:, :TOP_K]

    tok = AutoTokenizer.from_pretrained(args.tokenizer)
    # Budget per doc so [doc][doc][query] lands near TARGET_INPUT_TOKENS.
    per_doc_tokens = (args.target_input_tokens - 64) // TOP_K

    def make_prompt(doc_ids: list[int], query: str) -> tuple[str, str]:
        # Trap #1: canonical order, or the shared prefix never lines up.
        doc_ids = sorted(doc_ids)
        parts = []
        for did in doc_ids:
            ids = tok.encode(corpus[did]["text"], add_special_tokens=False)
            parts.append(tok.decode(ids[:per_doc_tokens]))
        # Trap #2: documents first, query last.
        prompt = "".join(f"Document {i + 1}:\n{p}\n\n" for i, p in enumerate(parts))
        prompt += f"Question: {query}\nAnswer:"
        prefix_key = ",".join(str(d) for d in doc_ids)
        return prompt, prefix_key

    # Base set: one request per unique query.
    base: list[dict] = []
    for qi, query in enumerate(queries):
        doc_ids = [int(d) for d in topk[qi]]
        prompt, prefix_key = make_prompt(doc_ids, query)
        base.append({"prompt": prompt, "prefix_key": prefix_key,
                     "doc_ids": sorted(doc_ids), "query": query})

    # PCR dataset 1: full sampling + oversampling with replacement.
    # PCR dataset 2: full sampling, no oversampling.
    requests = list(base)
    if args.oversample > 0:
        if args.zipf_alpha > 0:
            # Zipfian query popularity: hot queries recur at short reuse
            # distances (GPU-resident, low warm value), mid-rank at tier
            # distances, cold at recompute distances -- the within-window
            # benefit VARIANCE that uniform oversampling (hiloc: value
            # concentrated but spillover-flat; lorep: value uniform) failed
            # to produce, and the precondition for selection to matter.
            w = [1.0 / (i + 1) ** args.zipf_alpha for i in range(len(base))]
            requests += [dict(x) for x in
                         rng.choices(base, weights=w, k=args.oversample)]
        else:
            requests += [dict(rng.choice(base)) for _ in range(args.oversample)]
    rng.shuffle(requests)
    if args.n_requests:
        requests = requests[:args.n_requests]

    # Measure what we actually built rather than assuming we hit the targets.
    #
    # TWO different "repetition ratio" definitions, and the distinction
    # matters. Request-level (fraction of requests whose full doc-pair was
    # seen before) cannot reproduce PCR's numbers: ds1 is 1,000 inputs plus
    # 1,000 rounds of oversampling, so duplicates alone force >=50%, and
    # PCR reports 40%. Token-level KV reuse -- what fraction of all prompt
    # tokens could be served from a previously-seen prefix -- is both
    # reachable and the quantity that actually predicts cache hit rate, so
    # we treat it as the primary comparability metric.
    #
    # Token-level is exact here without string matching: prompts are
    # [doc_a][doc_b][query] with canonically sorted doc ids, so a request
    # reuses 2 docs' worth of tokens if its pair was seen, 1 doc's worth if
    # only its FIRST doc was seen (a shared leading doc is a shared prefix),
    # and 0 otherwise. A shared *second* doc alone is NOT reusable -- the
    # prefix already diverged at doc_a.
    seen_pairs: set[tuple[int, ...]] = set()
    seen_firsts: set[int] = set()
    repeats = 0
    reusable_tokens = 0
    total_doc_tokens = 0
    for r in requests:
        dids = tuple(r["doc_ids"])
        if dids in seen_pairs:
            repeats += 1
            reusable_tokens += per_doc_tokens * len(dids)
        elif dids and dids[0] in seen_firsts:
            reusable_tokens += per_doc_tokens
        total_doc_tokens += per_doc_tokens * len(dids)
        seen_pairs.add(dids)
        if dids:
            seen_firsts.add(dids[0])
    repetition_ratio = repeats / len(requests) if requests else 0.0
    kv_reuse_ratio = reusable_tokens / total_doc_tokens if total_doc_tokens else 0.0

    lengths = [len(tok.encode(r["prompt"])) for r in requests[:200]]
    mean_tokens = sum(lengths) / len(lengths) if lengths else 0.0

    manifest = WorkloadManifest(
        name=args.name,
        n_requests=len(requests),
        corpus_size=len(corpus),
        top_k=TOP_K,
        target_input_tokens=args.target_input_tokens,
        measured_mean_input_tokens=mean_tokens,
        measured_kv_reuse_ratio=kv_reuse_ratio,
        measured_repetition_ratio=repetition_ratio,
        target_repetition_ratio=args.target_repetition_ratio,
        output_tokens=OUTPUT_TOKENS,
        embed_model=EMBED_MODEL,
        serving_model_tokenizer=args.tokenizer,
        oversampled=args.oversample > 0,
        seed=args.seed,
    )

    with (out_dir / "requests.jsonl").open("w") as f:
        for r in requests:
            f.write(json.dumps(r) + "\n")
    with (out_dir / "manifest.json").open("w") as f:
        json.dump(asdict(manifest), f, indent=2)

    log.info("=== workload %r written to %s ===", args.name, out_dir)
    log.info("requests            : %d", manifest.n_requests)
    log.info("mean input tokens   : %.0f (target %d)",
             mean_tokens, args.target_input_tokens)
    log.info("KV reuse ratio      : %.1f%% (target %.1f%%)  <- primary",
             kv_reuse_ratio * 100, args.target_repetition_ratio * 100)
    log.info("repeat-request ratio: %.1f%% (secondary)", repetition_ratio * 100)
    if abs(kv_reuse_ratio - args.target_repetition_ratio) > 0.10:
        log.warning(
            "repetition ratio is >10pp off target. Corpus size is the lever: "
            "SMALLER corpus -> same docs retrieved more often -> HIGHER "
            "repetition. Re-run with --corpus-size adjusted before using "
            "these numbers for a PCR comparison."
        )


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--name", default="pcr_ds1")
    p.add_argument("--corpus-size", type=int, default=500)
    p.add_argument("--n-unique-queries", type=int, default=1000)
    p.add_argument("--n-requests", type=int, default=1000,
                   help="PCR dataset 1: 1000, dataset 2: 2000")
    p.add_argument("--oversample", type=int, default=1000,
                   help="PCR ds1: 1000 rounds of oversampling; ds2: 0")
    p.add_argument("--target-repetition-ratio", type=float, default=0.40,
                   help="PCR ds1: 0.40, ds2: 0.35")
    p.add_argument("--target-input-tokens", type=int, default=TARGET_INPUT_TOKENS)
    # Must comfortably exceed per_doc_tokens = (target_input - 64)/TOP_K,
    # or docs get truncated short and the mean input lands under target.
    # At ~4 chars/token, a 3,368-token budget needs ~13.5k chars; 20k gives
    # margin. (Smoke run with 8k chars produced 6,121 tokens vs 6,800 target.)
    p.add_argument("--min-doc-chars", type=int, default=20000)
    p.add_argument("--tokenizer", default=SERVING_MODEL)
    p.add_argument("--zipf-alpha", type=float, default=0.0,
                   help="0 = uniform oversampling (original behavior); >0 "
                        "= Zipf-weighted query popularity with this exponent")
    p.add_argument("--seed", type=int, default=0)
    build(p.parse_args())


if __name__ == "__main__":
    main()
