"""
Phase 0 - load-path probe against a running `vllm serve` instance.

Hypothesis under test: the offline `LLM` API never pumps the async job polling
(get_finished_jobs / on_schedule_end) that SSD->DRAM->GPU promotions depend on,
so promotions silently never fire. The online server runs a real scheduler
loop, so if that hypothesis holds, CPU_to_GPU transfer bytes should become
non-zero here where they were always 0 offline.

Reads Prometheus /metrics directly -- the server exposes the same
vllm:kv_offload_* counters, but unlike llm.get_metrics() they are scraped from
a live scheduler.

Usage: phase0_serve_probe.py [populate|reuse]
"""
import sys
import time
import urllib.request
import json

BASE = "http://localhost:8766"
MODEL = "Qwen/Qwen2.5-0.5B-Instruct"


def make_prompt(seed: int, n_tokens_approx: int = 2000) -> str:
    unit = f"Document {seed}: the quick brown fox jumps over the lazy dog. "
    reps = max(1, n_tokens_approx // 12)
    return unit * reps + "\nSummarize the above in one word."


def completion(prompt: str) -> float:
    """Send one completion, return wall-clock seconds."""
    body = json.dumps({
        "model": MODEL,
        "prompt": prompt,
        "max_tokens": 8,
        "temperature": 0.0,
    }).encode()
    req = urllib.request.Request(
        f"{BASE}/v1/completions", data=body,
        headers={"Content-Type": "application/json"},
    )
    t0 = time.perf_counter()
    with urllib.request.urlopen(req, timeout=120) as r:
        r.read()
    return time.perf_counter() - t0


def offload_metrics() -> dict[str, float]:
    """Scrape vllm:kv_offload_* counters from Prometheus /metrics."""
    with urllib.request.urlopen(f"{BASE}/metrics", timeout=30) as r:
        text = r.read().decode()
    out: dict[str, float] = {}
    for line in text.splitlines():
        if line.startswith("#") or "kv_offload" not in line:
            continue
        # e.g. vllm:kv_offload_total_bytes{transfer_type="CPU_to_GPU",...} 123.0
        name, _, value = line.rpartition(" ")
        out[name.strip()] = float(value)
    return out


def summarize(metrics: dict[str, float]) -> tuple[float, float]:
    """Sum load/store byte counters.

    CAREFUL: Prometheus emits a `<metric>_created` series alongside each
    counter whose VALUE IS A UNIX TIMESTAMP, not a measurement. Summing it
    yields ~1.79e9 and looks exactly like "1786 MB transferred" -- an easy
    false positive. Only `_total` series carry real values here.
    """
    Also: kv_offload_total_bytes{transfer_type=...} and
    kv_offload_{load,store}_bytes report the SAME transfers under two names,
    so summing both double-counts. Read one family only.
    """
    load = store = 0.0
    for name, value in metrics.items():
        if not name.split("{")[0].endswith("kv_offload_total_bytes_total"):
            continue
        if 'transfer_type="CPU_to_GPU"' in name:
            load += value
        elif 'transfer_type="GPU_to_CPU"' in name:
            store += value
    return load, store


def main() -> None:
    mode = sys.argv[1] if len(sys.argv) > 1 else "populate"

    if mode == "populate":
        print(f"cold prompt 0: {completion(make_prompt(0)):.3f}s")
        for seed in range(1, 13):
            completion(make_prompt(seed))
        print("flooded 12 prompts to force GPU+DRAM eviction -> SSD cascade")
        # Give async cascade jobs a moment to land on disk.
        time.sleep(3)
        load, store = summarize(offload_metrics())
        print(f"after populate: load={load/1e6:.1f}MB store={store/1e6:.1f}MB")
        return

    # reuse: the SSD tier is already warm from a previous server process.
    warm = completion(make_prompt(0))
    control = completion(make_prompt(4242))
    metrics = offload_metrics()
    load, store = summarize(metrics)

    print("---- raw kv_offload metrics ----")
    for name in sorted(metrics):
        if metrics[name]:
            print(f"  {name} = {metrics[name]}")
    print("---- result ----")
    print(f"SSD-warm prompt : {warm:.3f}s")
    print(f"never-seen ctrl : {control:.3f}s")
    print(f"CPU->GPU (load) : {load/1e6:.1f} MB")
    print(f"GPU->CPU (store): {store/1e6:.1f} MB")
    if load > 0:
        print("PASS: load path exercised on the server path")
    elif warm < control * 0.75:
        print("PASS (timing-only): warm request materially faster, counters still 0")
    else:
        print("FAIL: still no evidence of an SSD->DRAM->GPU promotion")


if __name__ == "__main__":
    main()
