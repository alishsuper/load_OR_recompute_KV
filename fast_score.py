"""
fast_score.py -- fused feature-extraction + scoring for the serving hot path.

WHY THIS EXISTS. `LearnedEvictionPolicy.rank_eviction` cost 195.7us against
LRU's 0.6us. At ~30,579 rankings per run and closed-loop concurrency 8 that is
40ms of TTFT per request, against a measured Belady ceiling of 98.2ms -- so the
capture gate was 71-104%, unreachable even by a perfect policy. Vectorising the
tracker's feature mirror took it to 136.3us; the remainder is not arithmetic but
~40 numpy DISPATCHES at ~1.5us each, a cost independent of candidate count.
This collapses them into one compiled call.

SCOPE IS DELIBERATELY NARROW. Only the serving path is fused.
`rl_env.extract_features_np` is untouched, so:
  * training and the offline simulator keep running the reviewed numpy code;
  * `test_features_np_matches_reference` still pins numpy to the readable
    reference implementation, which stays the specification;
  * `test_fused_matches_numpy` pins THIS to numpy.
So the chain reference -> numpy -> fused is checked link by link, and a numba
regression cannot silently change what the agent learned.

FLOAT SEMANTICS. Accumulation order differs from numpy's BLAS, so the fused
scores are not bit-identical. What must hold is the RANKING, since that is all
`rank_eviction` returns -- the test asserts order equality plus a tight
numerical tolerance, not bit equality.
"""
from __future__ import annotations

import numpy as np

try:                                            # pragma: no cover - env dependent
    from numba import njit
    HAVE_NUMBA = True
except Exception:                               # pragma: no cover
    HAVE_NUMBA = False

    def njit(*args, **kwargs):                  # type: ignore[misc]
        def deco(fn):
            return fn
        return deco if args and callable(args[0]) is False else (
            args[0] if args else deco)


@njit(cache=True, fastmath=False)
def _fused(rows, known, qpos, queue_depth, hits_scale, W1, b1, W2, b2):
    """Features for `n` candidates, then an 8->H->1 MLP, in one compiled pass.

    Mirrors `rl_env.extract_features_np` exactly, including the tie rule in
    `_minmax` (all-equal -> 0.5) and the `info is None` branch (block_pos 1.0).
    """
    n = rows.shape[0]
    h = W1.shape[1]
    scores = np.empty(n, dtype=np.float32)

    hits = np.empty(n, dtype=np.float32)
    ivl = np.empty(n, dtype=np.float32)
    rln = np.empty(n, dtype=np.float32)
    rln_mm = np.empty(n, dtype=np.float32)
    for i in range(n):
        hits[i] = rows[i, 0]
        ivl[i] = np.log1p(rows[i, 1])
        rln[i] = rows[i, 3] if known[i] else 1.0
        rln_mm[i] = rows[i, 3] if known[i] else 0.0

    # Three min-max normalisations in one pass over the candidates.
    h_lo = h_hi = hits[0]
    i_lo = i_hi = ivl[0]
    r_lo = r_hi = rln_mm[0]
    for i in range(1, n):
        if hits[i] < h_lo: h_lo = hits[i]
        if hits[i] > h_hi: h_hi = hits[i]
        if ivl[i] < i_lo: i_lo = ivl[i]
        if ivl[i] > i_hi: i_hi = ivl[i]
        if rln_mm[i] < r_lo: r_lo = rln_mm[i]
        if rln_mm[i] > r_hi: r_hi = rln_mm[i]
    h_span = h_hi - h_lo
    i_span = i_hi - i_lo
    r_span = r_hi - r_lo

    denom = n - 1 if n > 1 else 1
    x = np.empty(8, dtype=np.float32)
    for i in range(n):
        x[0] = np.float32(i) / np.float32(denom)
        v = np.log1p(hits[i]) / hits_scale
        x[1] = v if v < 1.0 else np.float32(1.0)
        x[2] = np.float32(0.5) if h_span < 1e-12 else (hits[i] - h_lo) / h_span
        x[3] = np.float32(0.5) if i_span < 1e-12 else (ivl[i] - i_lo) / i_span
        if known[i]:
            d = rln[i] - 1.0
            if d < 1.0:
                d = np.float32(1.0)
            bp = rows[i, 2] / d
            x[4] = bp if bp < 1.0 else np.float32(1.0)
        else:
            x[4] = np.float32(1.0)
        x[5] = np.float32(0.5) if r_span < 1e-12 else (rln_mm[i] - r_lo) / r_span
        if qpos[i] >= 0.0:
            x[6] = np.float32(1.0)
            q = (qpos[i] + 1.0) / (queue_depth + 1.0)
            x[7] = q if q < 1.0 else np.float32(1.0)
        else:
            x[6] = np.float32(0.0)
            x[7] = np.float32(1.0)

        acc = np.float32(b2)
        for j in range(h):
            z = b1[j]
            for k in range(8):
                z += x[k] * W1[k, j]
            if z > 0.0:
                acc += z * W2[j]
        scores[i] = acc
    return scores


def score(rows, known, qpos, queue_depth, hits_scale, scorer):
    """Fused scores for one decision. Higher = evict sooner, as everywhere."""
    return _fused(np.ascontiguousarray(rows, dtype=np.float32),
                  np.ascontiguousarray(known),
                  np.ascontiguousarray(qpos, dtype=np.float32),
                  np.float32(queue_depth), np.float32(hits_scale),
                  np.ascontiguousarray(scorer.W1, dtype=np.float32),
                  np.ascontiguousarray(scorer.b1, dtype=np.float32),
                  np.ascontiguousarray(scorer.W2, dtype=np.float32),
                  np.float32(scorer.b2))


def warm(scorer) -> None:
    """Force JIT compilation off the hot path.

    numba compiles on FIRST CALL. Inside EngineCore that first call is an
    `evict()` on the scheduler thread, and a ~1s stall there is precisely the
    failure that produced this project's bug #1 (hot-path cost starved the
    scheduler, 32/100 requests completed). `cache=True` makes it a one-off per
    build, but the first run after a rebuild still pays it -- so pay it at
    policy construction instead.
    """
    if not HAVE_NUMBA:
        return
    n = 4
    score(np.zeros((n, 4), np.float32), np.ones(n, dtype=bool),
          np.full(n, -1.0, np.float32), 0, 1.0, scorer)
