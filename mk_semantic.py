"""
mk_semantic.py -- stage A+B of the semantic-features funnel (#44).

A: map every unique block of hiloc1200 to the DOCUMENT it came from, embed the
   50 documents with the same MiniLM the workload was built with, and emit 4
   semantic columns per block:

       sem_pca1..3   PCA of the doc embedding, minmaxed over the corpus
       doc_prior     the doc's retrieval propensity, counted ONLY over the
                     first 200 requests -- no future leakage; this matches the
                     "profile your own traffic" deployment story and is the
                     only place any request history enters the features.

   Query-tail blocks (past the retrieved documents) get zeros: they are
   per-request one-offs and carrying "no document" honestly is the point.

B: THE KILL-TEST. Within v2 eviction windows, does semantics predict next-use
   BEYOND the 8 behavioral features? Reported as per-column |Spearman| plus an
   incremental ridge R^2 (rank-transformed next-use, pooled over sampled
   windows), and -- the mechanism test -- |rho| restricted to THIN-HISTORY
   candidates (n_requests <= 1), where behaviorals are blind and semantics is
   hypothesised to earn its keep. If B shows ~nothing, the funnel stops here
   and the lever is dead for the price of an analysis.
"""
from __future__ import annotations

import json
import re
from collections import Counter, deque

import numpy as np

from rl_env2 import BatchedCacheEnv
from rl_env import extract_features_np
from sim_bayesian_ties import MODEL, block_keys

SEM_PATH = "data/traces/derived/hiloc1200_sem.json"
PRIOR_REQUESTS = 200


def build_semantics():
    from transformers import AutoTokenizer
    tok = AutoTokenizer.from_pretrained(MODEL)

    derived = [json.loads(l) for l in
               open("data/traces/derived/hiloc1200.jsonl")]
    prompts = [json.loads(l)["prompt"] for l in
               open("data/workload/hiloc1200/requests.jsonl")]
    assert len(prompts) == len(derived)

    doc_ids: dict[str, int] = {}
    doc_texts: list[str] = []
    block_doc: dict[str, int] = {}          # block hex -> doc id (-1 = query)
    retrievals_prefix: Counter = Counter()

    splitter = re.compile(r"Document \d+:\n")
    for ri, (prompt, dblocks) in enumerate(zip(prompts, derived)):
        enc = tok(prompt, return_offsets_mapping=True)
        keys = [k.hex() for k in block_keys(enc["input_ids"])]
        if keys != dblocks:
            raise SystemExit(f"key mismatch at request {ri}: the tokenizer "
                             "path no longer matches the derived trace")
        # Character spans of the retrieved documents inside the prompt.
        marks = list(splitter.finditer(prompt))
        spans = []
        for mi, m in enumerate(marks):
            start = m.end()
            end = marks[mi + 1].start() if mi + 1 < len(marks) else len(prompt)
            text = prompt[start:end]
            fp = text[:200]
            if fp not in doc_ids:
                doc_ids[fp] = len(doc_texts)
                doc_texts.append(text[:2000])
            spans.append((start, end, doc_ids[fp]))
        if ri < PRIOR_REQUESTS:
            for _s, _e, d in spans:
                retrievals_prefix[d] += 1

        offsets = enc["offset_mapping"]
        for bi, key in enumerate(keys):
            if key in block_doc:
                continue                     # first writer wins, as everywhere
            mid_tok = bi * 16 + 8
            if mid_tok >= len(offsets):
                mid_tok = len(offsets) - 1
            ch = offsets[mid_tok][0]
            doc = -1
            for s, e, d in spans:
                if s <= ch < e:
                    doc = d
                    break
            block_doc[key] = doc

    print(f"documents={len(doc_texts)}  blocks mapped={len(block_doc):,}  "
          f"query-tail blocks={sum(1 for d in block_doc.values() if d < 0):,}")

    from sentence_transformers import SentenceTransformer
    st = SentenceTransformer("sentence-transformers/all-MiniLM-L6-v2")
    emb = st.encode(doc_texts, normalize_embeddings=True)

    centered = emb - emb.mean(0)
    _u, _s, vt = np.linalg.svd(centered, full_matrices=False)
    pca = centered @ vt[:3].T
    pca = (pca - pca.min(0)) / (pca.max(0) - pca.min(0) + 1e-9)

    mx = max(retrievals_prefix.values())
    prior = {d: retrievals_prefix.get(d, 0) / mx for d in range(len(doc_texts))}

    sem = {}
    for key, d in block_doc.items():
        if d < 0:
            sem[key] = [0.0, 0.0, 0.0, 0.0]
        else:
            sem[key] = [round(float(pca[d, 0]), 4), round(float(pca[d, 1]), 4),
                        round(float(pca[d, 2]), 4), round(prior[d], 4)]
    with open(SEM_PATH, "w") as f:
        json.dump(sem, f)
    print(f"-> {SEM_PATH}")
    return sem


def signal_check(sem, sample_every: int = 3):
    reqs = [json.loads(l) for l in open("data/traces/derived/hiloc1200.jsonl")]
    env = BatchedCacheEnv(reqs, tier_blocks=10672, dram_blocks=5336)

    future: dict[str, deque[int]] = {}
    pos = 0
    for r, lo, hi in env.schedule():
        for k in reqs[r][lo:hi]:
            future.setdefault(k, deque()).append(pos)
            pos += 1
    INF = float("inf")
    clock = {"t": 0}

    rows_beh, rows_sem, rows_nu, rows_thin = [], [], [], []
    state = {"i": 0}

    def probe(cands, tracker, needed, qdepth):
        state["i"] += 1
        if state["i"] % sample_every == 0:
            t = clock["t"]
            nu = []
            for k in cands:
                d = future.get(k)
                while d and d[0] < t:
                    d.popleft()
                nu.append(d[0] - t if d else INF)
            X = extract_features_np(cands, tracker, needed, 0, qdepth)
            S = np.array([sem.get(k, [0, 0, 0, 0]) for k in cands], np.float64)
            thin = np.array([(tracker.get(k).n_requests if tracker.get(k)
                              else 0) <= 1 for k in cands])
            rows_beh.append(np.asarray(X, np.float64))
            rows_sem.append(S)
            rows_nu.append(np.asarray(nu))
            rows_thin.append(thin)
        return cands                          # behave exactly as LRU

    probe.tick = clock.__setitem__ and (lambda n: clock.__setitem__(
        "t", clock["t"] + n))
    env.run(probe)

    from scipy.stats import spearmanr

    def win_rho(col_vals):
        rs = []
        for v, nu in zip(col_vals, rows_nu):
            if len(set(nu.tolist())) > 1 and len(set(v.tolist())) > 1:
                r = spearmanr(v, nu).statistic
                if np.isfinite(r):
                    rs.append(abs(r))
        return float(np.mean(rs)) if rs else 0.0

    print(f"\nwindows sampled: {len(rows_nu)}")
    names = ["sem_pca1", "sem_pca2", "sem_pca3", "doc_prior"]
    print(f"{'column':<12}{'|rho| all':>10}{'|rho| thin-history':>20}")
    for c, n in enumerate(names):
        allr = win_rho([S[:, c] for S in rows_sem])
        thinr_list = []
        for S, nu, th in zip(rows_sem, rows_nu, rows_thin):
            if th.sum() > 10:
                v, u = S[th, c], nu[th]
                if len(set(u.tolist())) > 1 and len(set(v.tolist())) > 1:
                    r = spearmanr(v, u).statistic
                    if np.isfinite(r):
                        thinr_list.append(abs(r))
        thinr = float(np.mean(thinr_list)) if thinr_list else 0.0
        print(f"{n:<12}{allr:>10.3f}{thinr:>20.3f}")
    # reference: the strongest behavioral, same metric
    print(f"{'block_pos':<12}{win_rho([B[:, 4] for B in rows_beh]):>10.3f}"
          f"{'(reference)':>20}")

    # pooled incremental ridge on rank-transformed next-use
    def ranked(nu):
        finite = np.where(np.isfinite(nu), nu, np.nanmax(
            np.where(np.isfinite(nu), nu, 0)) * 2 + 1)
        order = finite.argsort().argsort().astype(np.float64)
        return (order - order.mean()) / (order.std() + 1e-9)

    Xb = np.concatenate(rows_beh)
    Xs = np.concatenate(rows_sem)
    y = np.concatenate([ranked(nu) for nu in rows_nu])

    def ridge_r2(X):
        X = np.hstack([X, np.ones((len(X), 1))])
        w = np.linalg.solve(X.T @ X + 1e-3 * np.eye(X.shape[1]), X.T @ y)
        resid = y - X @ w
        return 1 - resid.var() / y.var()

    r2b = ridge_r2(Xb)
    r2bs = ridge_r2(np.hstack([Xb, Xs]))
    print(f"\npooled ridge R^2:  behavioral(8)={r2b:.4f}   "
          f"+semantic(12)={r2bs:.4f}   incremental={r2bs - r2b:+.4f}")
    print("\nKILL RULE: incremental R^2 ~0 AND thin-history |rho| ~0 means the")
    print("lever is dead; anything clearly nonzero earns the stage-C retrain.")


if __name__ == "__main__":
    sem = build_semantics()
    signal_check(sem)
