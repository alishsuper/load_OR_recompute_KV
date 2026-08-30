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


# ---------------------------------------------------------------------------------------------
# T20 (08-29 13:10): the TTFT-reward bandit. The fetch-delay bandit above is one-sided -- only a
# FETCH yields an observation, and the delay it learns is close to what the adaptive rule already
# computes (bytes in flight / rate). This learner is rewarded with the REQUEST'S OWN TTFT, observed
# at the API layer for BOTH actions (the bench client feeds `{"rid", "ttft"}` lines into the file
# named by RLKV_TTFT_FEED; the tier maps them back to the decision it took for that request), so it
# holds one linear TTFT model per arm and picks, per request, the arm whose sampled TTFT is lower.
# Context adds the recent TTFT trend (EMA of the fed-back TTFTs). Decisions are sticky per request
# (one action for all of a request's SSD hits), which is the unit the reward is measured on.
# ---------------------------------------------------------------------------------------------
D_TTFT = 7
ARMS = ("fetch", "defer")


def context_ttft(inflight_load_bytes: int, inflight_load_jobs: int, rate_bps, inflight_store_bytes: int,
                 ttft_ema_s):
    """Dim 6 (added 08-29 17:25, before any T20 arm ran): the adaptive rule's own quantity, the wait a
    fetch would face = bytes in flight / delivered rate (s, clipped at 10, scaled by 5). A linear model
    cannot form that ratio from bytes and rate separately; the rule proved online that it carries the
    signal (+241 ms over the constant), so the learner gets it as a feature."""
    wait = 0.0 if not rate_bps else min(inflight_load_bytes / rate_bps, 10.0)
    return np.array([1.0,
                     inflight_load_bytes / (256 * 1024 ** 2),
                     float(inflight_load_jobs),
                     0.0 if rate_bps is None else rate_bps / 1e9,
                     inflight_store_bytes / (1024 ** 3),
                     0.0 if ttft_ema_s is None else ttft_ema_s / 5.0,
                     wait / 5.0], dtype=float)


D_COST = 8


def context_cost(inflight_load_bytes: int, inflight_load_jobs: int, rate_bps, inflight_store_bytes: int,
                 ttft_ema_s, prompt_tokens):
    """T26 context = the TTFT context + the request's prompt length (the recompute cost scales with the hit,
    which scales with the prompt), scaled by 8k tokens."""
    x = context_ttft(inflight_load_bytes, inflight_load_jobs, rate_bps, inflight_store_bytes, ttft_ema_s)
    return np.append(x, 0.0 if not prompt_tokens else float(prompt_tokens) / 8192.0)


def ttft_config_from_env(env=None) -> dict:
    env = os.environ if env is None else env
    return {
        "sigma": float(env.get("RLKV_TTFT_BANDIT_SIGMA", "1.0")),
        "epsilon": float(env.get("RLKV_TTFT_BANDIT_EPSILON", "0.05")),
        "lam": float(env.get("RLKV_TTFT_BANDIT_LAMBDA", "1.0")),
        "min_updates": int(env.get("RLKV_TTFT_BANDIT_MIN_UPDATES", "20")),
        "seed": int(env.get("RLKV_TTFT_BANDIT_SEED", "0")),
        # CONSERVATIVE mode (08-29 17:00, T24; all defaults = unconstrained learner, T20 unchanged):
        # override the hand rule only when the posterior-mean gap in favour of the learner's action is
        # >= margin_s; cap the override share; revert to the rule when overrides realise worse TTFT
        # than the model's own estimate of the rule's action (self-check), for revert_hold requests.
        "margin_s": float(env.get("RLKV_TTFT_BANDIT_MARGIN_S", "0")),
        "override_cap": float(env.get("RLKV_TTFT_BANDIT_OVERRIDE_CAP", "1.0")),
        "revert_window": int(env.get("RLKV_TTFT_BANDIT_REVERT_WINDOW", "100")),
        "revert_hold": int(env.get("RLKV_TTFT_BANDIT_REVERT_HOLD", "200")),
    }


class TTFTBandit:
    """Two-arm contextual bandit: TTFT ~ w_a . x for a in {fetch, defer}; Thompson sampling picks the
    arm with the lower sampled TTFT; the caller's fallback rule decides until BOTH arms have
    min_updates observations (the fallback takes both actions over time, so both arms warm up)."""

    def __init__(self, sigma=1.0, epsilon=0.05, lam=1.0, min_updates=20, seed=0, dim=D_TTFT,
                 margin_s=0.0, override_cap=1.0, revert_window=100, revert_hold=200, prefix="ttft"):
        self.prefix = prefix              # stats key prefix: "ttft" (T20) or "cost" (T26)
        self.sigma = float(sigma)
        self.epsilon = float(epsilon)
        self.min_updates = int(min_updates)
        self.dim = int(dim)
        # conservative mode: margin_s > 0 makes the hand rule the default and the learner an override
        self.margin_s = float(margin_s)
        self.override_cap = float(override_cap)
        self.revert_window = int(revert_window)
        self.revert_hold = int(revert_hold)
        self.n_override = self.n_follow = self.n_reverts = 0
        self.reverted_until = 0
        self._override_hist = []          # realised TTFT - predicted TTFT of the rule's action, per override
        self.last_decision = None         # {"override": bool, "pred_rule": float} for the tier to attach to the record
        self.A = {a: lam * np.eye(self.dim) for a in ARMS}
        self.b = {a: np.zeros(self.dim) for a in ARMS}
        self.n = {a: 0 for a in ARMS}
        self.n_fetch = self.n_defer = self.n_explore = self.n_fallback = 0
        self.last_pred = None
        self.last_ttft = None
        self._rng = np.random.default_rng(seed)
        self._py = random.Random(seed)

    @property
    def warm(self) -> bool:
        return min(self.n.values()) >= self.min_updates

    def mean(self, arm):
        return np.linalg.solve(self.A[arm], self.b[arm])

    def predict(self, arm, x) -> float:
        return float(self.mean(arm) @ x)

    def sample_predict(self, arm, x) -> float:
        cov = self.sigma ** 2 * np.linalg.inv(self.A[arm])
        return float(self._rng.multivariate_normal(self.mean(arm), cov) @ x)

    def update(self, arm, x, ttft_s: float, meta=None) -> None:
        x = np.asarray(x, dtype=float)
        self.A[arm] += np.outer(x, x)
        self.b[arm] += x * float(ttft_s)
        self.n[arm] += 1
        self.last_ttft = float(ttft_s)
        if meta and meta.get("override"):
            # self-check: did overriding the rule pay, against the model's own estimate of the rule?
            self._override_hist.append(float(ttft_s) - float(meta["pred_rule"]))
            self._override_hist = self._override_hist[-self.revert_window:]
            n_total = self.n["fetch"] + self.n["defer"]
            if (len(self._override_hist) >= self.revert_window // 2 and np.mean(self._override_hist) > 0
                    and n_total >= self.reverted_until):
                self.n_reverts += 1
                self.reverted_until = n_total + self.revert_hold
                self._override_hist = []

    @property
    def conservative(self) -> bool:
        return self.margin_s > 0

    def decide(self, x, fallback_defer: bool) -> bool:
        """True = DEFER (recompute), False = FETCH. Conservative mode: the rule decides unless the learner
        is confident by margin_s, the override share is under the cap, and no revert is in force."""
        self.last_decision = None
        if not self.warm:
            self.n_fallback += 1
            defer = fallback_defer
        elif self.conservative:
            mf, md = self.predict("fetch", x), self.predict("defer", x)
            self.last_pred = (mf, md)
            learner_defer = md < mf
            gap = abs(md - mf)
            n_dec = self.n_override + self.n_follow
            reverted = (self.n["fetch"] + self.n["defer"]) < self.reverted_until
            capped = n_dec > 0 and self.n_override / n_dec >= self.override_cap
            if learner_defer != fallback_defer and gap >= self.margin_s and not reverted and not capped:
                defer = learner_defer; self.n_override += 1
                self.last_decision = {"override": True, "pred_rule": md if fallback_defer else mf}
            else:
                defer = fallback_defer; self.n_follow += 1
        else:
            pf, pd = self.sample_predict("fetch", x), self.sample_predict("defer", x)
            self.last_pred = (pf, pd)
            defer = pd < pf
            if self._py.random() < self.epsilon:
                defer = not defer
                self.n_explore += 1
        if defer:
            self.n_defer += 1
        else:
            self.n_fetch += 1
        return defer

    def stats(self) -> dict:
        out = self._stats()
        return out if self.prefix == "ttft" else {k.replace("ttft_", self.prefix + "_", 1): v for k, v in out.items()}

    def _stats(self) -> dict:
        out = {"ttft_fetch": self.n_fetch, "ttft_defer": self.n_defer, "ttft_explore": self.n_explore,
               "ttft_updates": self.n["fetch"] + self.n["defer"], "ttft_obs_fetch": self.n["fetch"],
               "ttft_obs_defer": self.n["defer"], "ttft_fallback": self.n_fallback}
        for arm, tag in (("fetch", "wf"), ("defer", "wd")):
            w = self.mean(arm)
            out[f"ttft_{tag}_bytes"] = round(float(w[1]), 4); out[f"ttft_{tag}_jobs"] = round(float(w[2]), 4)
            out[f"ttft_{tag}_rate"] = round(float(w[3]), 4); out[f"ttft_{tag}_ema"] = round(float(w[5]), 4)
            if self.dim > 6:
                out[f"ttft_{tag}_wait"] = round(float(w[6]), 4)
        if self.conservative:
            out.update({"ttft_override": self.n_override, "ttft_follow": self.n_follow, "ttft_reverts": self.n_reverts,
                        "ttft_override_regret_ms": int(1000 * np.mean(self._override_hist)) if self._override_hist else 0})
        if self.last_pred is not None:
            out["ttft_pred_fetch_ms"] = int(self.last_pred[0] * 1000); out["ttft_pred_defer_ms"] = int(self.last_pred[1] * 1000)
        if self.last_ttft is not None:
            out["ttft_last_ms"] = int(self.last_ttft * 1000)
        return out
