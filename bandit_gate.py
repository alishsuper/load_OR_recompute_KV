"""Contextual bandit for the fetch-or-recompute decision (learned-controller lane, step 2).

The gate decides, per tier hit, whether to FETCH the block from the SSD tier or to answer MISS and
let the engine RECOMPUTE it. The fixed gate uses one constant (256 MB in flight); the adaptive rule
uses a measured load rate. This learner predicts the DELAY a fetch would incur from the context the
tier can see at decision time, and fetches when the sampled prediction is below the recompute cost.

  context x = [1, in-flight load bytes / 256 MB, in-flight load jobs, measured load rate / 1 GB/s,
               in-flight store bytes / 1 GB]
  model    : Bayesian linear regression  delay ~ w . x   (A = lam*I + sum x x^T, b = sum x*y)
  decide   : sample w~ from N(w_mean, sigma^2 A^-1) (Thompson sampling); fetch iff w~ . x <= c,
             where c = the recompute cost in seconds (RLKV_BANDIT_RECOMPUTE_S); epsilon-fetch keeps
             feedback flowing when the model is pessimistic.
  feedback : a fetched job's measured delay (submit -> finish) updates the posterior. A deferred
             decision yields no observation (the recompute happens in the engine) -- a one-sided
             bandit: the recompute arm's reward is the known constant c.
  cold start: until min_updates observations exist, the caller's fallback rule decides (the adaptive
             cap), so the arm is never worse than the hand rule while the model is empty.

Everything is measured, never nominal (the sentence that separates this from MTDS Eq. 9). Pure
Python + numpy; no torch, no threads; the tier calls it under its own lock.
"""
from __future__ import annotations

import os
import random

import numpy as np

D = 5  # context dimension incl. bias


def context(inflight_load_bytes: int, inflight_load_jobs: int, rate_bps, inflight_store_bytes: int):
    return np.array([1.0,
                     inflight_load_bytes / (256 * 1024 ** 2),
                     float(inflight_load_jobs),
                     0.0 if rate_bps is None else rate_bps / 1e9,
                     inflight_store_bytes / (1024 ** 3)], dtype=float)


def config_from_env(env=None) -> dict:
    env = os.environ if env is None else env
    return {
        "recompute_s": float(env.get("RLKV_BANDIT_RECOMPUTE_S", "0.5")),
        "sigma": float(env.get("RLKV_BANDIT_SIGMA", "0.3")),
        "epsilon": float(env.get("RLKV_BANDIT_EPSILON", "0.05")),
        "lam": float(env.get("RLKV_BANDIT_LAMBDA", "1.0")),
        "min_updates": int(env.get("RLKV_BANDIT_MIN_UPDATES", "20")),
        "seed": int(env.get("RLKV_BANDIT_SEED", "0")),
    }


class FetchDelayBandit:
    def __init__(self, recompute_s=0.5, sigma=0.3, epsilon=0.05, lam=1.0, min_updates=20, seed=0):
        self.c = float(recompute_s)
        self.sigma = float(sigma)
        self.epsilon = float(epsilon)
        self.min_updates = int(min_updates)
        self.A = lam * np.eye(D)
        self.b = np.zeros(D)
        self.n_updates = 0
        self.n_fetch = 0
        self.n_defer = 0
        self.n_explore = 0
        self.n_fallback = 0
        self.last_pred = None
        self.last_delay = None
        self._rng = np.random.default_rng(seed)
        self._py = random.Random(seed)

    # ---- model ---------------------------------------------------------------
    @property
    def warm(self) -> bool:
        return self.n_updates >= self.min_updates

    def mean(self):
        return np.linalg.solve(self.A, self.b)

    def predict(self, x) -> float:
        return float(self.mean() @ x)

    def sample_predict(self, x) -> float:
        cov = self.sigma ** 2 * np.linalg.inv(self.A)
        w = self._rng.multivariate_normal(self.mean(), cov)
        return float(w @ x)

    def update(self, x, delay_s: float) -> None:
        x = np.asarray(x, dtype=float)
        self.A += np.outer(x, x)
        self.b += x * float(delay_s)
        self.n_updates += 1
        self.last_delay = float(delay_s)

    # ---- decision ------------------------------------------------------------
    def decide(self, x, fallback_defer: bool) -> bool:
        """True = DEFER (recompute), False = FETCH. `fallback_defer` is the hand rule's answer,
        used while the model is cold."""
        if not self.warm:
            self.n_fallback += 1
            defer = fallback_defer
        else:
            pred = self.sample_predict(x)
            self.last_pred = pred
            defer = pred > self.c
            if defer and self._py.random() < self.epsilon:
                defer = False
                self.n_explore += 1
        if defer:
            self.n_defer += 1
        else:
            self.n_fetch += 1
        return defer

    def stats(self) -> dict:
        w = self.mean()
        out = {"bandit_fetch": self.n_fetch, "bandit_defer": self.n_defer, "bandit_explore": self.n_explore,
               "bandit_updates": self.n_updates, "bandit_fallback": self.n_fallback,
               "bandit_w_bytes": round(float(w[1]), 4), "bandit_w_jobs": round(float(w[2]), 4),
               "bandit_w_rate": round(float(w[3]), 4)}
        if self.last_pred is not None:
            out["bandit_pred_ms"] = int(self.last_pred * 1000)
        if self.last_delay is not None:
            out["bandit_delay_ms"] = int(self.last_delay * 1000)
        return out
