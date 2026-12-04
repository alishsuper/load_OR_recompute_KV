#!/bin/bash
# T95 LAUNCHER (2026-09-30 16:00) -- SESSION-TO-SESSION VARIANCE: T81's stock-anchor runner (native vLLM / LMCache cpu-only /
# LMCache disk + both, Llama-2) three more times, suffixes n3 n4 n5. Launched into an IDLE box on the user's word ("step 3 only needs
# cpu, right? maybe we can run something on gpu in parallel so it's no idle?"), so it has no marker to wait for. Everything from the
# quiet wait to the session loop is T126's launcher verbatim except the names (the test diffs it): a hold (logs/T95_HOLD) is honoured
# before the gate and before every session, ARM_ALERT stops it the same way, the chain gate runs ONCE (full suite + host/DRAM/GPU/drive
# gates). The T132 work lives on the t132 branch in /tmp/rlkv_t132 and is merged only after this launcher's FINISHED marker.
#
# NOT NAMED t95_launch.sh: tools/mid_run_commit_guard.sh reads `bash scripts/t[0-9]...sh` as a live multi-arm runner.
MAIN=$(cd "$(dirname "$0")/.." && pwd)
LOG=$MAIN/logs/t95_launch.log
RUNNER=scripts/t81_stock_anchor.sh
say() { echo "$(date '+%m-%d %H:%M:%S') [t95] $*" >> "$LOG"; }
stop() { say "ABORT: $1"; echo "=== T95 NOT RUN: $1 ===" >> "$LOG"; echo "T95_LAUNCH_FAILED $(date '+%m-%d %H:%M') $1" > "$MAIN/logs/ARM_ALERT"; exit 1; }
cd "$MAIN" || exit 1
V='vllm '   # split literal: this file must not read as an engine to any pgrep in the tree

say "armed; no marker to wait for (the box is idle) -- T95, T81's runner three times (suffixes n3 n4 n5), llama"
HELD=0
while [ -f logs/T95_HOLD ]; do
  [ "$HELD" = 0 ] && say "logs/T95_HOLD present -- waiting; remove the hold to proceed"
  HELD=1; sleep 60
done
[ "$HELD" = 1 ] && say "hold released"

Q=0; while [ $Q -lt 12 ]; do
  if pgrep -f "${V}serve" >/dev/null 2>&1 || pgrep -f 'bash scripts/t[0-9][0-9a-z_]*\.sh' >/dev/null 2>&1; then Q=0; else Q=$((Q+1)); fi
  sleep 10
done
say "quiet: no engine and no runner for two minutes"

[ -f logs/ARM_ALERT ] && stop "logs/ARM_ALERT present: $(head -c 160 logs/ARM_ALERT)"
[ -f logs/DRIVE_HOLD ] && stop "logs/DRIVE_HOLD present"
DIRT=$(git status --porcelain | grep -v '^??' | wc -l)
[ "$DIRT" = "0" ] || stop "main's tree is dirty ($DIRT modified path(s)); an arm must stamp a clean tree"
[ -f "$RUNNER" ] || stop "$RUNNER is not on the tree -- the merge did not carry it"

if ! tools/chain_gate.sh "$RUNNER" >> "$LOG" 2>&1; then
  say "REFUSED by chain_gate: T95 is NOT started"
  [ -f logs/ARM_ALERT ] || echo "CHAIN_GATE_REFUSED $(date '+%m-%d %H:%M') t95 T81 runner x3 (suffixes n3 n4 n5), llama" > logs/ARM_ALERT
  echo "=== T95 NOT RUN: the chain gate refused ===" >> "$LOG"; exit 1
fi
say "gate passed; T81 runner x3 (suffixes n3 n4 n5), llama"

RC_ALL=0
for SFX in n3 n4 n5; do
  [ -f logs/T95_HOLD ] && { say "logs/T95_HOLD appeared before session $SFX -- stopping the chain here"; break; }
  if [ -f logs/ARM_ALERT ]; then say "ARM_ALERT appeared before session $SFX -- stopping: $(head -c 160 logs/ARM_ALERT)"; RC_ALL=1; break; fi
  say "session $SFX: T81's runner verbatim with suffix $SFX"
  bash "$RUNNER" "$SFX"; RC=$?
  say "session $SFX: runner exit $RC"
  [ "$RC" = "0" ] || RC_ALL=$RC
done
echo "=== T95 FINISHED (worst runner exit $RC_ALL) ===" >> "$LOG"
exit $RC_ALL
