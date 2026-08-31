#!/bin/bash
# HOST CANARY (08-31 12:20, user's ask: "how do we know when to reboot?"). Reproduces the T22 v3 contention
# mechanism in miniature, no engine: a GPU<->CPU copy load (~ the engine's KV traffic) runs while the tier's
# I/O pattern measures the drive for DUR seconds. Healthy host: the drive holds >~1.5 GB/s mixed under the
# copies; the degraded state (08-30/31): it collapses toward 0.2-0.5. Appends one line to logs/host_canary.csv:
# epoch,mixed_GBps_under_copies,copy_GBps,drive_temp_C,uptime_days. Run after every boot (baseline) and before
# a chain start; < 50% of the post-boot baseline => reboot advised. Refuses if any engine or GPU tenant runs.
set -u
cd /home/alisher/RL_KV
DUR=${1:-120}
pgrep -f "vllm serve" >/dev/null 2>&1 && { echo "engine running — refusing"; exit 1; }
[ "$(nvidia-smi --query-compute-apps=pid --format=csv,noheader 2>/dev/null | grep -c .)" = 0 ] || { echo "GPU busy — refusing"; exit 1; }
mkdir -p data/host_canary logs
COPY_LOG=$(mktemp)
.venv/bin/python - "$DUR" > "$COPY_LOG" 2>&1 <<'PY' &
import sys, time, torch
dur = float(sys.argv[1]); dev = torch.device("cuda:0")
x = torch.empty(256 * 1024 * 1024, dtype=torch.uint8, pin_memory=True)   # 256 MB pinned
g = torch.empty_like(x, device=dev)
n = 0; t0 = time.time()
while time.time() - t0 < dur + 15:
    g.copy_(x, non_blocking=False); x.copy_(g, non_blocking=False); n += 2
    if n % 40 == 0: print(f"copy_GBps={n * 0.25 / (time.time() - t0):.1f}", flush=True)
print(f"FINAL copy_GBps={n * 0.25 / (time.time() - t0):.1f}")
PY
COPY_PID=$!
sleep 10   # let the copies reach steady state
.venv/bin/python tools/tier_replay.py --dir data/host_canary --footprint-gb 20 --block-mb 8 --threads 32 \
  --read-ratio 0.5 --duration-s "$DUR" --sample-s 5 --csv logs/host_canary_last.csv > /dev/null 2>&1
kill $COPY_PID 2>/dev/null; wait $COPY_PID 2>/dev/null
rm -rf data/host_canary
MIX=$(.venv/bin/python - <<'PY'
import csv, statistics as st
rows=[r for r in csv.DictReader(open("logs/host_canary_last.csv")) if float(r["r_ops"])>0]
print(f"{st.mean((float(r['read_MBps'])+float(r['write_MBps']))/1000 for r in rows[len(rows)//3:]):.2f}" if rows else "0")
PY
)
CP=$(grep -oE 'FINAL copy_GBps=[0-9.]+' "$COPY_LOG" | cut -d= -f2); rm -f "$COPY_LOG"
T=$(tail -1 logs/nvme_temp.csv 2>/dev/null | cut -d, -f2)
UP=$(awk '{printf "%.1f", $1/86400}' /proc/uptime)
echo "$(date +%s),$MIX,$CP,${T:-0},$UP" >> logs/host_canary.csv
echo "host_canary: drive ${MIX} GB/s mixed under ${CP:-?} GB/s of GPU<->CPU copies (temp ${T:-?} C, up ${UP} d)"
