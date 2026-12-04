#!/usr/bin/env python3
"""Is the GPU clock lock on? (T271-5; the user, 11-22: `sudo nvidia-smi -lgc 1800,1800`.) At idle a locked and an unlocked 3090 both
read 210 MHz, so the lock shows only under load: a light matmul load (a few seconds on every GPU) unlocked boosts to 1,815-1,860 MHz;
locked holds 1,800. Prints CLOCK LOCK OK / CLOCK LOCK OFF with the samples; exit 0 when every busy sample is at or under the cap.

    tools/run/clock_lock_check.py [--cap 1815] [--seconds 15]     (run with a python that has torch, e.g. .venv/bin/python3)
"""
import subprocess
import sys
import threading
import time


def verdict(samples, cap=1815, busy=50):
    """samples: [(gpu, clock_mhz, util_pct)]. (ok, max clock per GPU among busy samples, reason)."""
    per = {}
    for g, c, u in samples:
        if u >= busy:
            per[g] = max(per.get(g, 0), c)
    if not per:
        return False, per, "no busy sample: the load did not reach the GPUs"
    hi = {g: c for g, c in per.items() if c > cap}
    return (not hi), per, ("" if not hi else "above the cap on GPU " + ", ".join(f"{g} ({c:.0f} MHz)" for g, c in sorted(hi.items())))


def sample():
    out = subprocess.run(["nvidia-smi", "--query-gpu=index,clocks.gr,utilization.gpu", "--format=csv,noheader,nounits"],
                         capture_output=True, text=True, timeout=30).stdout
    rows = []
    for line in out.strip().splitlines():
        g, c, u = [x.strip() for x in line.split(",")]
        rows.append((int(g), float(c), float(u)))
    return rows


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    cap = float(argv[argv.index("--cap") + 1]) if "--cap" in argv else 1815.0
    secs = float(argv[argv.index("--seconds") + 1]) if "--seconds" in argv else 15.0
    import torch
    n = torch.cuda.device_count()
    stop = time.time() + secs

    def load(i):
        x = torch.randn(2048, 2048, device=f"cuda:{i}", dtype=torch.float16)
        while time.time() < stop:
            for _ in range(20):
                x @ x
            torch.cuda.synchronize(i); time.sleep(0.002)
    th = [threading.Thread(target=load, args=(i,)) for i in range(n)]
    for t in th:
        t.start()
    time.sleep(min(6.0, secs / 2)); got = []
    while time.time() < stop - 1:
        got += sample(); time.sleep(1.0)
    for t in th:
        t.join()
    ok, per, why = verdict(got, cap)
    print(("CLOCK LOCK OK" if ok else "CLOCK LOCK OFF") + f": max busy clock per GPU {per} (cap {cap:.0f} MHz)" + (f" -- {why}" if why else ""))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
