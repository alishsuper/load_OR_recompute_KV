"""Behavior-clone the clairvoyant's fire/hold decisions into a Learned policy.

Input: obslog JSONL rows (one per policy evaluation tick, from bench_client's
RLKV_WARM_OBSLOG mode -- see docs/notes/4a_integration_notes.md step-4 patch):
  {"obs": {...}, "decision": true/false}
produced by a clair-policy run. Output: weights JSON for warm_policy.Learned.

HONESTY CONSTRAINT: pause_remaining is CLAIRVOYANT information (knowing when
a pause ends requires the schedule) and is excluded from features here and at
inference. The learned policy sees only deployment-observable signals.

Plain logistic regression via gradient descent -- no sklearn dependency; the
feature space is tiny and the point is a transparent, priceable policy (the
compute-tax thesis applies to us too).

Usage: train_warm_policy.py OBSLOG.jsonl OUT_WEIGHTS.json [--epochs N]
"""
import json
import math
import random
import sys

FEATURES = ["inflight", "in_pause", "since_issue", "ewma_rate", "budget_left"]
BANNED = {"pause_remaining", "cursor", "t"}  # clairvoyant / index leakage


def load_rows(path):
    X, y = [], []
    for line in open(path):
        r = json.loads(line)
        obs = r["obs"]
        X.append([float(obs.get(f, 0.0)) for f in FEATURES])
        y.append(1.0 if r["decision"] else 0.0)
    return X, y


def standardize(X):
    n, d = len(X), len(X[0])
    mu = [sum(row[j] for row in X) / n for j in range(d)]
    sd = [max(1e-6, math.sqrt(sum((row[j] - mu[j]) ** 2 for row in X) / n))
          for j in range(d)]
    Xs = [[(row[j] - mu[j]) / sd[j] for j in range(d)] for row in X]
    return Xs, mu, sd


def train(X, y, epochs=200, lr=0.1, l2=1e-4, seed=0):
    rng = random.Random(seed)
    d = len(X[0])
    w = [0.0] * d
    b = 0.0
    idx = list(range(len(X)))
    for _ in range(epochs):
        rng.shuffle(idx)
        for i in idx:
            z = b + sum(w[j] * X[i][j] for j in range(d))
            zc = max(-30.0, min(30.0, z))
            p = 1.0 / (1.0 + math.exp(-zc))  # sigmoid(z), overflow-safe
            g = p - y[i]
            for j in range(d):
                w[j] -= lr * (g * X[i][j] + l2 * w[j])
            b -= lr * g
    return w, b


def main(argv):
    obslog, out = argv[0], argv[1]
    epochs = int(argv[argv.index("--epochs") + 1]) if "--epochs" in argv else 200
    X, y = load_rows(obslog)
    pos = sum(y)
    print(f"rows={len(X)} fires={pos:.0f} ({pos/len(X):.1%})")
    Xs, mu, sd = standardize(X)
    w, b = train(Xs, y, epochs=epochs)
    # Fold standardization into raw-space weights so warm_policy.Learned can
    # apply them directly to the obs dict: z = b' + sum(w'_f * obs[f]).
    raw_w = {f: w[j] / sd[j] for j, f in enumerate(FEATURES)}
    raw_b = b - sum(w[j] * mu[j] / sd[j] for j in range(len(FEATURES)))
    # training accuracy at threshold .5
    acc = sum(1 for i in range(len(Xs))
              if (b + sum(w[j]*Xs[i][j] for j in range(len(w))) > 0) == (y[i] > .5)
              ) / len(Xs)
    json.dump({"w": raw_w, "b": raw_b, "features": FEATURES,
               "train_acc": acc, "n": len(X)}, open(out, "w"), indent=1)
    print(f"train_acc={acc:.3f} -> {out}")
    print({f: round(raw_w[f], 4) for f in FEATURES}, "b=", round(raw_b, 4))


if __name__ == "__main__":
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    main(sys.argv[1:])
