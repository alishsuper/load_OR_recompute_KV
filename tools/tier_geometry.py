#!/usr/bin/env python3
"""Tier sizes for a model, from its config.json and the geometry rule every banked arm used.

The rule (scripts/fetch_gate.sh, 08-24): tiers are sized in BLOCKS so that the same request
sequence sees the same tier geometry on every model and only bytes-per-block change:
    GPU KV   4,096 blocks per GPU   (block = 16 tokens)
    DRAM     8,320 blocks
    SSD     51,200 blocks
KV_CACHE_BYTES is per worker, so it is divided by tensor-parallel degree; DRAM and SSD hold
whole blocks and are not.  Banked check: Llama-2-7B TP=2 -> 17,179,869,184 / 69,793,218,560 /
429,496,729,600; Qwen2.5-7B TP=1 -> 3,758,096,384 / 7,633,633,280 / 46,976,204,800.

Usage: tier_geometry.py <model_dir_or_config.json> [tp]   -> prints shell assignments
"""
import json
import os
import sys

BLOCK_TOKENS = 16
GPU_BLOCKS, DRAM_BLOCKS, SSD_BLOCKS = 4096, 8320, 51200


def per_token_kv_bytes(cfg):
    """2 (K and V) x layers x kv_heads x head_dim x 2 bytes (fp16/bf16)."""
    head_dim = cfg.get("head_dim") or cfg["hidden_size"] // cfg["num_attention_heads"]
    kv_heads = cfg.get("num_key_value_heads") or cfg["num_attention_heads"]
    return 2 * cfg["num_hidden_layers"] * kv_heads * head_dim * 2


def geometry(cfg, tp=1):
    block = BLOCK_TOKENS * per_token_kv_bytes(cfg)
    return {
        "BLOCK_BYTES": block,
        "KV_CACHE_BYTES": GPU_BLOCKS * block // tp,
        "DRAM_BYTES": DRAM_BLOCKS * block,
        "SSD_BYTES": SSD_BLOCKS * block,
    }


def load_cfg(path):
    if os.path.isdir(path):
        path = os.path.join(path, "config.json")
    return json.load(open(path))


def main(argv):
    if not argv:
        print(__doc__); return 2
    tp = int(argv[1]) if len(argv) > 1 else 1
    for k, v in geometry(load_cfg(argv[0]), tp).items():
        print(f"{k}={v}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
