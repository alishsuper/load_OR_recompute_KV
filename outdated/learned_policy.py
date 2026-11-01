"""
learned_policy.py -- the trained scorer as a live eviction policy.

This is the arm the whole project exists to test. Everything before it is
either a baseline or an offline measurement; no learned policy had ever run
inside the engine until this file.

THE INTERFACE IT HAS TO HONOUR, and why each part is not negotiable:

  * `extract_features_np` assumes `candidates` arrives COLDEST-FIRST, because
    feature 0 (`lru_rank`) is literally the position in that list. The engine
    adapter's `rank()` closure passes the tier's own LRU order, and
    `TierTracker.lru_candidates` is coldest-first, so this holds -- but it is
    an ordering contract, not a hint, and a caller that sorts first would
    silently feed the model a constant.
  * Higher score = evict sooner (`Scorer`'s docstring, and `agent_from_scorer`
    takes `argmax`). Ranking is therefore descending, with a STABLE sort so
    ties fall back to coldest-first -- matching `np.argmax`, which returns the
    first maximum, i.e. the coldest of a tied group.
  * `Scorer.load` refuses weights whose feature list differs from this build's.
    That check is the reason `in_dram`-class drift cannot recur silently, and
    it is why this class does not catch the exception.

PREFETCH IS DELIBERATELY INERT. The scorer was trained on eviction decisions
only -- `CacheEnv` consults the agent exactly where a victim must be chosen.
Giving this arm a prefetcher would make it differ from LRU on two axes at
once, and the project has already been burned by exactly that: the PREFETCH
SWEEP could not separate prefetch presence from prefetch policy. Keep the
contrast to eviction ordering alone.
"""
from __future__ import annotations

import logging
import os
from typing import Sequence

import numpy as np

import fast_score
from baselines import QueuedRequest, TieringPolicy
from rl_env import _HITS_SCALE, extract_features_np
from tier_tracker import Tier, TierTracker

# Feature-level decision log, sampled. Complements the per-call window log in
# bounded_fs_tier: that one shows WHAT the policy was offered (and what pinning
# hid from it); this one shows what the policy COMPUTED -- features, scores and
# the resulting order -- so a sim/live diff can tell "different candidates"
# from "different features for the same candidate". The tier is recorded
# because live this method ranks BOTH tiers and the sim only recently learned
# to do the same.
_DECLOG_PATH = os.environ.get("RLKV_DECISION_LOG")
_declog_file = None

logger = logging.getLogger("rlkv.learned")

# Where to load weights from when the policy is built by name. Set per-arm in
# the sweep script; there is no default model on purpose, so a run that forgot
# to set it fails loudly instead of silently scoring with zeros.
MODEL_ENV = "RLKV_MODEL"


class LearnedEvictionPolicy(TieringPolicy):
    """Ranks eviction candidates with a trained `Scorer`."""

    name = "learned_eviction"

    def __init__(self, tracker: TierTracker, scorer=None,
                 model_path: str | None = None):
        super().__init__(tracker)
        if scorer is None:
            path = model_path or os.environ.get(MODEL_ENV)
            if not path:
                raise ValueError(
                    f"{self.name} needs a checkpoint: set ${MODEL_ENV} or pass "
                    f"model_path. Refusing to run with an untrained scorer -- "
                    f"a zero-weight net ranks by nothing and would be reported "
                    f"as a learned policy that ties LRU.")
            from rl_agent import Scorer
            scorer = Scorer.load(path)
            logger.warning("rlkv: learned policy loaded %s", path)
        self._scorer = scorer
        # Same structure PCR builds: block -> (queue_pos, block_idx). The
        # features consume `needed` and `queue_depth`, so a learned arm on an
        # idle queue reads its two queue features as constants -- the same
        # regime dependence PCR has, and worth checking with q_busy before
        # believing any result.
        self._needed: dict[str, tuple[int, int]] = {}
        self._queue_depth = 0
        self.stats = {"rankings": 0, "candidates": 0, "empty": 0}
        # Compile now, not on the first evict(). numba JITs on first call, and
        # that call would otherwise land on the scheduler thread -- a ~1s stall
        # exactly where bug #1 starved the scheduler and completed 32/100
        # requests.
        fast_score.warm(self._scorer)

    # -- queue ---------------------------------------------------------
    def observe_queue(self, pending: Sequence[QueuedRequest]) -> None:
        needed: dict[str, tuple[int, int]] = {}
        for qpos, req in enumerate(pending):
            for bidx, bh in enumerate(req.block_hashes):
                score = (qpos, bidx)
                if bh not in needed or score < needed[bh]:
                    needed[bh] = score
        self._needed = needed
        self._queue_depth = len(pending)

    # -- eviction ------------------------------------------------------
    def rank_eviction(self, tier: Tier,
                      candidates: Sequence[str] | None = None) -> list[str]:
        cands = (list(candidates) if candidates is not None
                 else list(self.tracker.lru_candidates(tier)))
        if not cands:
            self.stats["empty"] += 1
            return []
        if fast_score.HAVE_NUMBA:
            # Fused path: feature extraction and the MLP forward in one
            # compiled call. The numpy path below stays the specification and
            # `test_fused_matches_numpy` pins the two together.
            rows, known = self.tracker.raw_rows(cands)
            nget = self._needed.get
            qpos = np.asarray(
                [(-1.0 if nget(k) is None else nget(k)[0]) for k in cands],
                dtype=np.float32)
            scores = fast_score.score(rows, known, qpos, self._queue_depth,
                                      _HITS_SCALE, self._scorer)
        else:
            X = extract_features_np(cands, self.tracker, self._needed,
                                    0, self._queue_depth)
            scores = self._scorer(X)
        # Descending by score; stable so ties keep coldest-first order.
        order = np.argsort(-scores, kind="stable")
        self.stats["rankings"] += 1
        self.stats["candidates"] += len(cands)

        if _DECLOG_PATH and self.stats["rankings"] % 50 == 1:
            # Sampled, so the extra extract_features_np call (~90us) lands on
            # 2% of rankings -- noise against the 85.7us it profiles.
            self._declog_full(tier, cands, scores, order)
        return [cands[i] for i in order]

    def _declog_full(self, tier, cands, scores, order) -> None:
        global _declog_file
        try:
            import json
            X = extract_features_np(cands, self.tracker, self._needed,
                                    0, self._queue_depth)
            rec = {"rank_call": self.stats["rankings"], "tier": tier.name,
                   "n": len(cands),
                   "cands": [k[:16] for k in cands],
                   "feats": np.round(X, 4).tolist(),
                   "scores": np.round(scores, 5).tolist(),
                   "top": [int(i) for i in order[:16]]}
            if _declog_file is None:
                _declog_file = open(_DECLOG_PATH + ".feats", "a", buffering=1)
            _declog_file.write(json.dumps(rec, separators=(",", ":")) + "\n")
        except Exception:  # noqa: BLE001
            logger.exception("rlkv: feature decision log failed; continuing")

    def stats_line(self) -> str:
        s = self.stats
        n = s["rankings"] or 1
        return (f"learned_rankings={s['rankings']} "
                f"learned_cands_mean={s['candidates'] / n:.1f} "
                f"learned_empty={s['empty']}")
