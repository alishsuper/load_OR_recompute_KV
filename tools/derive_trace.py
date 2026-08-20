"""Derive and cache a block-hash trace for a workload, standalone (no
training pipeline). Mirrors stage1_train.py's derive(), which is a pure
CPU tokenization -- deterministic, no live engine needed.
"""
import json
import os
import sys

# Read args BEFORE truncating argv -- the first version truncated first and
# silently re-derived the default trace whatever name was passed.
name = sys.argv[1] if len(sys.argv) > 1 else "hiloc4800"
path = sys.argv[2] if len(sys.argv) > 2 else f"data/workload/{name}/requests.jsonl"
limit = int(sys.argv[3]) if len(sys.argv) > 3 else None

sys.argv = sys.argv[:1]  # sim_bayesian_ties may parse argv on import; be safe
from sim_bayesian_ties import load_traces  # noqa: E402

CACHE_DIR = "data/traces/derived"
os.makedirs(CACHE_DIR, exist_ok=True)
out = os.path.join(CACHE_DIR, f"{name}.jsonl")

print(f"deriving {name} (tokenising {path}) ...", flush=True)
traces = [[k.hex() for k in blocks] for blocks in load_traces(path, limit)]
with open(out, "w") as f:
    for blocks in traces:
        f.write(json.dumps(blocks) + "\n")

uniq = len({k for b in traces for k in b})
touches = sum(len(b) for b in traces)
print(f"{name}: {len(traces)} requests  {touches:,} touches  {uniq:,} unique "
      f"(reuse {1 - uniq/touches:.1%})  -> {out}")
