"""Convert Meta's Llama-2-7B consolidated checkpoint to HF format for vLLM.

transformers 5.x dropped the bundled convert_llama_weights_to_hf script, so
this is the same well-known mapping done directly: attention weights get the
rotary permutation (Meta interleaves rotary pairs; HF splits halves), names
map layers.N.attention.* -> model.layers.N.self_attn.*, and params.json
becomes config.json. Llama-2 is MHA (no n_kv_heads in params.json), which is
the entire reason this model is here: ~512KB of KV per token, 9x Qwen2.5-7B.

Context note: Llama-2's native context is 4096; our workload is ~6.8k-token
prompts (PCR's spec). We serve with linear rope scaling x2 (8192). Output
QUALITY under scaling is irrelevant here -- 16-token outputs, we measure
latency -- but it must be declared in the writeup.
"""
import gc
import json
import os

import torch
from safetensors.torch import save_file

SRC = "models/llama-2-7b-meta/llama-2-7b"
OUT = "models/llama-2-7b-hf"
os.makedirs(OUT, exist_ok=True)

params = json.load(open(f"{SRC}/params.json"))
dim = params["dim"]                      # 4096
n_layers = params["n_layers"]            # 32
n_heads = params["n_heads"]              # 32
assert "n_kv_heads" not in params, "expected MHA llama-2-7b"

print("loading consolidated.00.pth ...", flush=True)
sd = torch.load(f"{SRC}/consolidated.00.pth", map_location="cpu",
                weights_only=True)


def permute(w):
    # Meta stores rotary dims interleaved; HF expects the two halves split.
    return (w.view(n_heads, dim // n_heads // 2, 2, dim)
             .transpose(1, 2).reshape(dim, dim))


out, index, shard, shard_bytes, shard_id = {}, {}, {}, 0, 1
MAX_SHARD = 5 * 1024**3


def put(name, tensor):
    global shard, shard_bytes, shard_id
    t = tensor.to(torch.float16).contiguous()
    if shard_bytes + t.numel() * 2 > MAX_SHARD and shard:
        flush()
    shard[name] = t
    shard_bytes += t.numel() * 2


def flush():
    global shard, shard_bytes, shard_id
    fname = f"model-{shard_id:05d}.safetensors"
    print(f"  writing {fname} ({shard_bytes/1e9:.1f}GB, {len(shard)} tensors)",
          flush=True)
    save_file(shard, f"{OUT}/{fname}", metadata={"format": "pt"})
    for k in shard:
        index[k] = fname
    shard, shard_bytes = {}, 0
    shard_id += 1


put("model.embed_tokens.weight", sd["tok_embeddings.weight"])
for i in range(n_layers):
    put(f"model.layers.{i}.self_attn.q_proj.weight",
        permute(sd[f"layers.{i}.attention.wq.weight"]))
    put(f"model.layers.{i}.self_attn.k_proj.weight",
        permute(sd[f"layers.{i}.attention.wk.weight"]))
    put(f"model.layers.{i}.self_attn.v_proj.weight",
        sd[f"layers.{i}.attention.wv.weight"])
    put(f"model.layers.{i}.self_attn.o_proj.weight",
        sd[f"layers.{i}.attention.wo.weight"])
    put(f"model.layers.{i}.mlp.gate_proj.weight",
        sd[f"layers.{i}.feed_forward.w1.weight"])
    put(f"model.layers.{i}.mlp.down_proj.weight",
        sd[f"layers.{i}.feed_forward.w2.weight"])
    put(f"model.layers.{i}.mlp.up_proj.weight",
        sd[f"layers.{i}.feed_forward.w3.weight"])
    put(f"model.layers.{i}.input_layernorm.weight",
        sd[f"layers.{i}.attention_norm.weight"])
    put(f"model.layers.{i}.post_attention_layernorm.weight",
        sd[f"layers.{i}.ffn_norm.weight"])
put("model.norm.weight", sd["norm.weight"])
put("lm_head.weight", sd["output.weight"])
flush()

total = sum(2 * t.numel() for t in [])  # index total computed below
config = {
    "architectures": ["LlamaForCausalLM"],
    "model_type": "llama",
    "hidden_size": dim,
    "intermediate_size": 11008,
    "num_hidden_layers": n_layers,
    "num_attention_heads": n_heads,
    "num_key_value_heads": n_heads,     # MHA: kv heads == heads
    # Meta ships vocab_size=-1 as a placeholder in params.json
    "vocab_size": 32000,
    "max_position_embeddings": 4096,
    "rms_norm_eps": params.get("norm_eps", 1e-5),
    "rope_theta": 10000.0,
    "hidden_act": "silu",
    "tie_word_embeddings": False,
    "torch_dtype": "float16",
    "bos_token_id": 1,
    "eos_token_id": 2,
}
json.dump(config, open(f"{OUT}/config.json", "w"), indent=2)
json.dump({"metadata": {"total_size": sum(
    os.path.getsize(f"{OUT}/{f}") for f in set(index.values()))},
    "weight_map": index},
    open(f"{OUT}/model.safetensors.index.json", "w"), indent=2)
json.dump({"bos_token_id": 1, "eos_token_id": 2},
          open(f"{OUT}/generation_config.json", "w"))
del sd
gc.collect()
print(f"done: {len(index)} tensors -> {OUT}")
