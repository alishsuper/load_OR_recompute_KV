#!/bin/bash
# T161 STEP A LAUNCHER (2026-10-14; the user: the CPU-load row as mean / P90 / max, "go ahead") -- the copy probe of LMCache's
# CPU tier on ONE idle GPU, no engine, no drive writes. Waits for T160's FINISHED marker, then the quiet point (no engine, no
# runner), GPU 0 with no compute process, the cool-down and the hardware preflight, then tools/t161_copy_probe.py without our hooks.
# Registered in docs/notes/t161a_copy_probe_2026-10-14.md. Runs from this worktree (side branch slides-1014); writes into main's
# logs/ only.
#
# NOT NAMED t161a_launch.sh: tools/mid_run_commit_guard.sh reads `bash scripts/t[0-9]...sh` as a live multi-arm runner.
MAIN=$(cd "$(dirname "$0")/.." && pwd)
WT=$(cd "$(dirname "$0")/.." && pwd)
LOG=$MAIN/logs/t161a_launch.log
OUT=$MAIN/logs/t161a_probe.json
say() { echo "$(date '+%m-%d %H:%M:%S') [t161a] $*" >> "$LOG"; }
stop() { say "ABORT: $1"; echo "=== T161A NOT RUN: $1 ===" >> "$LOG"; exit 1; }
V='vllm '   # split literal: this file must not read as an engine to any pgrep in the tree
say "armed in $WT; waiting for T160's FINISHED marker"
until grep -qE "=== T160 (FINISHED|NOT RUN)" "$MAIN/logs/t160_launch.log" 2>/dev/null; do sleep 60; done
say "T160 ended: $(grep -E '=== T160 (FINISHED|NOT RUN)' "$MAIN/logs/t160_launch.log" | tail -1)"
while [ -f "$MAIN/logs/T161A_HOLD" ]; do sleep 60; done
Q=0; while [ $Q -lt 12 ]; do
  if pgrep -f "${V}serve" >/dev/null 2>&1 || pgrep -f 'bash scripts/t[0-9][0-9a-z_]*\.sh' >/dev/null 2>&1; then Q=0; else Q=$((Q+1)); fi
  sleep 10
done
say "quiet: no engine and no runner for two minutes"
[ -f "$MAIN/logs/ARM_ALERT" ] && stop "logs/ARM_ALERT present: $(head -c 160 "$MAIN/logs/ARM_ALERT")"
BUSY=$(nvidia-smi --query-compute-apps=pid --format=csv,noheader -i 0 2>/dev/null | wc -l)
[ "$BUSY" = "0" ] || stop "GPU 0 has $BUSY compute process(es) -- never share a GPU with someone else's job"
(cd "$MAIN" && tools/cool_down.sh auto 1200 "$LOG")   # the standard cool-down before every preflight (tests/test_cool_down.py)
(cd "$MAIN" && .venv/bin/python hw_etiquette.py >> "$LOG" 2>&1) || stop "hw_etiquette.py refused"
[ -f "$WT/tools/t161_copy_probe.py" ] || stop "the probe is not on the tree"
say "running the probe on GPU 0: $WT/tools/t161_copy_probe.py --out $OUT"
cd "$WT" || stop "cannot enter $WT"
env -u PYTHONPATH CUDA_VISIBLE_DEVICES=0 PYTHONHASHSEED=0 timeout 3600 "$MAIN/.venv_lmcache/bin/python" tools/t161_copy_probe.py \
  --out "$OUT" --reps 20 > "$MAIN/logs/t161a_probe.log" 2>&1
RC=$?
say "probe exit $RC (0 = every check passed; 1 = a verification failed; 2 = build failed, crashed or timed out)"
echo "=== T161A FINISHED (probe exit $RC) ===" >> "$LOG"
exit $RC
