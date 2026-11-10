#!/usr/bin/env python3
"""Roofline floors for the five terms of the load-or-recompute model (the professors' suggestion, 09-30 meeting).

A roofline bound is the best time a piece of work can take on idle hardware: the larger of (work / peak compute) and
(bytes moved / peak bandwidth). It is the floor every OFFLINE threshold is implicitly built on (LMCache's bandwidth crossover,
py-kvcache's calibration). Beside it we put what the terms cost UNDER LOAD, measured -- the gap between the two is what moves
with the engine's state, which is proposition 1.

Per token of a prompt of n tokens, for a model with shape S on hardware H at tensor-parallel degree tp:
  T_rec floor  = FLOPs(S, n) / (peak_tensor_flops(H) * tp)        prefill is compute-bound; perfect TP scaling (optimistic)
  T_CPU floor  = kv_bytes(S) / (pcie_per_direction(H) * tp)       each rank moves its share over its own link
  T_SSD floor  = kv_bytes(S) / ssd_seq_read                       one drive serves every rank
  T_GPU, t_dec: CPU-side lookups and bookkeeping -- no FLOP or byte roofline; measured only
The waiting terms W_C, W_S are ZERO on a roofline: it is a no-contention bound by construction.

  tools/roofline.py                    print the floors (specs only)
  tools/roofline.py --probe            also MEASURE the ceilings on this box (GEMM, pinned H2D, O_DIRECT SSD read) and
                                       write data/roofline_ceilings.json
  tools/roofline.py --loads LOG...     per-token SSD load cost under load, from LMCache's own "Retrieved" lines
"""
import argparse
import datetime
import json
import os
import re
import socket
import subprocess
import sys
import time

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# Vendor peaks, each verified at its source (PDFs kept in reference_papers/hardware/, gitignored).
#   RTX 3090 FE: GA102 whitepaper V1, Table 9: "Peak FP16 Tensor TFLOPS with FP32 Accumulate 71/142" (dense/sparse), the same
#                for BF16; "Memory Bandwidth 936 GB/sec"; boost 1695 MHz. PyTorch GEMMs accumulate in FP32, so 71 is the peak.
#   A100 40GB PCIe: datasheet: "FP16 Tensor 312 TFLOPS | 624 TFLOPS*"; "GPU Memory Bandwidth 1,555GB/s"; "PCIe Gen4: 64GB/s"
#                   (both directions, so 32 GB/s each way).
#   Crucial P5 Plus 1TB (CT1000P5PSSD8, the tier): "Sequential Read ... 6600 MB/s", PCIe Gen4 x4.
# PCIe gen4 is 16 GT/s per lane with 128b/130b coding: 16e9 * 128/130 / 8 = 1.969 GB/s per lane per direction.
PCIE4_LANE = 16e9 * 128 / 130 / 8
HW = {
    "rtx3090": {"tensor_flops": 71e12, "mem_bw": 936e9, "pcie": 8 * PCIE4_LANE,          # our box negotiates x8 of x16
                "source": "GA102 whitepaper V1 Table 9; link width from nvidia-smi (x8 of a max x16)"},
    "a100_pcie_40gb": {"tensor_flops": 312e12, "mem_bw": 1555e9, "pcie": 16 * PCIE4_LANE,
                       "source": "NVIDIA A100 datasheet (40GB PCIe column)"},
}
SSD = {"crucial_p5plus_1tb": {"seq_read": 6.6e9, "source": "Crucial P5 Plus spec: sequential read 6600 MB/s"}}


def model_shape(config_path):
    """The numbers the floors need, from a Hugging Face config.json. dtype is 2 bytes (fp16 / bf16) in every arm we run."""
    with open(config_path) as fh:
        c = json.load(fh)
    L, h = c["num_hidden_layers"], c["hidden_size"]
    heads = c["num_attention_heads"]; kv = c.get("num_key_value_heads", heads)
    hd = c.get("head_dim", h // heads); inter = c["intermediate_size"]
    q_dim, kv_dim = heads * hd, kv * hd
    per_layer = h * q_dim + 2 * h * kv_dim + q_dim * h + 3 * h * inter      # q, k, v, o projections + a gated MLP
    return {"layers": L, "hidden": h, "heads": heads, "kv_heads": kv, "head_dim": hd, "q_dim": q_dim,
            "linear_params": L * per_layer,                                  # embeddings and the LM head excluded:
            "kv_bytes_per_token": 2 * L * kv_dim * 2}                        # prefill computes logits for the last token only


def flops_per_token(shape, n):
    """FLOPs to prefill one token of an n-token prompt: 2 per linear weight, plus attention -- QK^T and AV each cost 2*t*q_dim
    per layer at position t, averaged over the prompt (mean t = n / 2)."""
    return 2 * shape["linear_params"] + 2 * shape["layers"] * shape["q_dim"] * n


def tp_comm_bytes_per_token(shape, tp):
    """Tensor parallelism all-reduces the activations twice per layer (after attention and after the MLP). A ring all-reduce
    moves 2 (tp - 1) / tp of the buffer through each GPU's link; the buffer is hidden * 2 bytes per token."""
    if tp <= 1:
        return 0.0
    return 2 * shape["layers"] * shape["hidden"] * 2 * 2 * (tp - 1) / tp


def floors(shape, hw, tp, n, ssd):
    """The idle floors of the three terms that have a roofline, in microseconds per token."""
    rec = flops_per_token(shape, n) / (hw["tensor_flops"] * tp) * 1e6
    comm = tp_comm_bytes_per_token(shape, tp) / hw["pcie"] * 1e6          # no NVLink on our box: the all-reduce rides PCIe
    cpu = shape["kv_bytes_per_token"] / (hw["pcie"] * tp) * 1e6
    disk = shape["kv_bytes_per_token"] / ssd["seq_read"] * 1e6
    return {"rec_us": rec, "comm_us": comm, "cpu_us": cpu, "ssd_us": disk,
            "ssd_beats_recompute_idle": disk < rec, "cpu_beats_recompute_idle": cpu < rec}


A100_POD_MEASURED_FLOPS = 196e12     # the pod's warmed FP16 GEMM (docs/notes/a100_twin_plan_2026-09-23.md): a 250 W PCIe part


def ridge_point(hw):
    """The roofline's ridge point I* = peak compute / peak memory bandwidth, in FLOP per byte: a kernel whose arithmetic
    intensity is below it is bound by memory bandwidth, above it by compute (the model the professors named on 09-30; the
    survey they shared on 10-01, "I/O for LLM Inference", Eq. 2)."""
    return hw["tensor_flops"] / hw["mem_bw"]


def attention_share(shape, n):
    """Share of an n-token prefill's FLOPs spent in the attention kernel (QK^T and AV), the rest being the weight GEMMs."""
    return 2 * shape["layers"] * shape["q_dim"] * n / flops_per_token(shape, n)


def prefill_speedup_bound(shape, n, hw_a, hw_b):
    """The roofline's bound on how much faster hw_b prefills than hw_a. Each kernel class runs at min(peak, bandwidth x I): the
    weight GEMMs at I ~ n (a matrix is loaded once and reused across the n tokens), the attention kernel at I ~ head_dim."""
    def per_flop(hw):
        a = attention_share(shape, n)
        return (1 - a) / min(hw["tensor_flops"], hw["mem_bw"] * n) + a / min(hw["tensor_flops"], hw["mem_bw"] * shape["head_dim"])
    return per_flop(hw_a) / per_flop(hw_b)


def measured_hw(name, ceilings):
    """The same hardware with its MEASURED ceilings (data/roofline_ceilings.json) in place of the vendor peaks."""
    hw = dict(HW[name])
    g = ceilings["gpus"]
    hw["tensor_flops"] = min(x["gemm_fp16_flops"] for x in g)
    hw["pcie"] = min(x["h2d_bytes_s"] for x in g)
    return hw


def find_config(repo_rel, hf_name):
    p = os.path.join(REPO, repo_rel)
    if os.path.exists(p):
        return p
    import glob
    hits = glob.glob(os.path.expanduser(f"~/.cache/huggingface/hub/models--{hf_name.replace('/', '--')}/snapshots/*/config.json"))
    return hits[0] if hits else None


RETRIEVED = re.compile(r"req_id=(\S+?)\].*?Retrieved (\d+) out of .*?size: ([\d.]+) gb, cost ([\d.]+) ms", re.I)


def load_costs(log_path):
    """Per-request load cost from LMCache's own "Retrieved" lines: one line per TP rank; the request waits for the slower rank,
    so its load time is the MAX over ranks. Returns [(tokens, ms, us_per_token)]."""
    per = {}
    with open(log_path, errors="ignore") as fh:
        for line in fh:
            m = RETRIEVED.search(line)
            if m:
                rid, tok, ms = m.group(1), int(m.group(2)), float(m.group(4))
                t0, ms0 = per.get(rid, (tok, 0.0))
                per[rid] = (tok, max(ms0, ms))
    return [(tok, ms, ms * 1000.0 / tok) for tok, ms in per.values() if tok > 0]


def quantile(v, q):
    v = sorted(v)
    return v[min(len(v) - 1, max(0, int(round(q * (len(v) - 1)))))] if v else None


# ---------------------------------------------------------------------------------------------------- measured ceilings
def probe_gemm(dev, dtype_name, n=8192, reps=30):
    import torch
    dt = getattr(torch, dtype_name)
    a = torch.randn(n, n, device=dev, dtype=dt); b = torch.randn(n, n, device=dev, dtype=dt)
    for _ in range(5):
        a @ b
    torch.cuda.synchronize(dev); t0 = time.perf_counter()
    for _ in range(reps):
        a @ b
    torch.cuda.synchronize(dev)
    return 2 * n ** 3 * reps / (time.perf_counter() - t0)


def probe_h2d(dev, gib=1, reps=10):
    import torch
    src = torch.empty(gib << 30, dtype=torch.uint8, pin_memory=True)
    dst = torch.empty(gib << 30, dtype=torch.uint8, device=dev)
    dst.copy_(src, non_blocking=True); torch.cuda.synchronize(dev)
    t0 = time.perf_counter()
    for _ in range(reps):
        dst.copy_(src, non_blocking=True)
    torch.cuda.synchronize(dev)
    return (gib << 30) * reps / (time.perf_counter() - t0)


def probe_ssd(directory, size_gib=8):
    """Sequential O_DIRECT read of a fresh file on the tier (fio), deleted afterwards. The write costs size_gib on a drive that
    takes ~14 TB a day in normal runs; the read is what is measured."""
    os.makedirs(directory, exist_ok=True)
    path = os.path.join(directory, "roofline_probe.bin")
    try:
        subprocess.run(["fio", "--name=w", f"--filename={path}", "--rw=write", "--bs=8M", f"--size={size_gib}G",
                        "--direct=1", "--ioengine=libaio", "--iodepth=16"], check=True, capture_output=True)
        out = subprocess.run(["fio", "--name=r", f"--filename={path}", "--rw=read", "--bs=8M", f"--size={size_gib}G",
                              "--direct=1", "--ioengine=libaio", "--iodepth=32", "--numjobs=1", "--output-format=json"],
                             check=True, capture_output=True, text=True).stdout
        return json.loads(out)["jobs"][0]["read"]["bw_bytes"]
    finally:
        if os.path.exists(path):
            os.remove(path)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--probe", action="store_true", help="measure the ceilings on this box")
    ap.add_argument("--ssd-dir", default="/mnt/tier/roofline_probe")
    ap.add_argument("--loads", nargs="*", default=[], help="LMCache serve logs to read per-token load costs from")
    a = ap.parse_args(argv)

    ceil_path = os.path.join(REPO, "data", "roofline_ceilings.json")
    ceilings = json.load(open(ceil_path)) if os.path.exists(ceil_path) else None
    ssd_meas = {"seq_read": ceilings["ssd_read_bytes_s"]} if ceilings else None
    # the arms we run: Llama-2 at TP=2 on the two 3090s (hits of 6,656 tokens), Qwen2.5 at TP=1 (hits of 3,328);
    # 10-20: Llama-3-8B at TP=2 on the same two GPUs (T175-T179; hiloc4800T3L cuts each document to the same token budget, so
    # its hits are 3,328 / 6,656 tokens as Llama-2's)
    for label, cfg, hf, tp, n in (("Llama-2-7B", "models/llama-2-7b-hf/config.json", "meta-llama/Llama-2-7b-hf", 2, 6656),
                                  ("Qwen2.5-7B", "", "Qwen/Qwen2.5-7B-Instruct", 1, 3328),
                                  ("Llama-3-8B", "models/llama-3-8b-hf/config.json", "meta-llama/Meta-Llama-3-8B", 2, 6656)):
        path = find_config(cfg, hf) if cfg else find_config("-", hf)
        if not path:
            print(label, ": config.json not found"); continue
        sh = model_shape(path)
        print("%s: kv %d B/token, %.2f GFLOP/token at n=%d, TP=%d" % (label, sh["kv_bytes_per_token"], flops_per_token(sh, n) / 1e9, n, tp))
        rows = [("rtx3090, vendor peaks", HW["rtx3090"], SSD["crucial_p5plus_1tb"], tp)]
        if ceilings:
            rows.append(("rtx3090, measured ceilings", measured_hw("rtx3090", ceilings), ssd_meas, tp))
        rows.append(("a100, vendor peaks (TP=1)", HW["a100_pcie_40gb"], SSD["crucial_p5plus_1tb"], 1))
        for name, hw, ssd, t in rows:
            f = floors(sh, hw, t, n, ssd)
            print("  %-28s rec %6.1f  tp-comm %5.1f  cpu %5.1f  ssd %5.1f  us/token" % (name, f["rec_us"], f["comm_us"], f["cpu_us"], f["ssd_us"]))
    for log in a.loads:
        c = load_costs(log)
        us = [x[2] for x in c]
        print("%s: %d loads, us/token p50 %.0f p90 %.0f" % (os.path.basename(log), len(c), quantile(us, .5) or 0, quantile(us, .9) or 0))
    if a.probe:
        import torch
        res = {"when": datetime.datetime.now().isoformat(timespec="seconds"), "host": socket.gethostname(), "gpus": []}
        for i in range(torch.cuda.device_count()):
            dev = torch.device("cuda", i)
            g = {"index": i, "name": torch.cuda.get_device_name(i),
                 "gemm_fp16_flops": probe_gemm(dev, "float16"), "gemm_bf16_flops": probe_gemm(dev, "bfloat16"),
                 "h2d_bytes_s": probe_h2d(dev)}
            res["gpus"].append(g)
            print("GPU%d %s: fp16 %.1f TFLOPS, bf16 %.1f TFLOPS, pinned H2D %.2f GB/s"
                  % (i, g["name"], g["gemm_fp16_flops"] / 1e12, g["gemm_bf16_flops"] / 1e12, g["h2d_bytes_s"] / 1e9))
            torch.cuda.empty_cache()
        res["ssd_read_bytes_s"] = probe_ssd(a.ssd_dir)
        print("SSD O_DIRECT sequential read: %.2f GB/s" % (res["ssd_read_bytes_s"] / 1e9))
        with open(os.path.join(REPO, "data", "roofline_ceilings.json"), "w") as fh:
            json.dump(res, fh, indent=1)
    return 0


if __name__ == "__main__":
    sys.exit(main())
