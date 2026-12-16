#!/bin/bash
# T155a, THE CO-TENANT PROBE (2026-10-12). Registration: docs/notes/t155a_cotenant_probe_2026-10-12.md. No engine, no GPU.
#
# Can a second writer on the tier SSD (a co-tenant) slow the reads of an LMCache disk hit for Qwen2.5-7B below the flip
# rate, 57,344 B per token / 260 us recompute = 220 MB/s? tools/cotenants/cotenant_probe.py prepares 40 Qwen-sized hits (18 chunk
# files of 14 MiB each, LMCache 0.5.4's layout) under /mnt/tier/ssd_tier/cotenant_probe/, then for a writer at 0, 250,
# 500 and max MB/s (and 0 again after, reported and not judged) waits 30 s and times 40 loads in LMCache's read pattern
# (4 threads, one buffered open()+readinto() per chunk file, one load at a time), each from the device: the hit's pages are
# dropped from the page cache and checked before every load. PASS if the no-writer median >= 440 MB/s and some writer
# rate's median < 220 MB/s; VOID otherwise (the log names the condition that failed).
#
# Guards, as tools/drive/drive_probe.sh, plus its own: refuses while an engine runs, while the GPU has compute apps, while a
# multi-arm runner is alive (it would start an engine under the probe), while logs/DRIVE_HOLD
# stands, and unless the tier is the T500 (12-16; the Crucial before) BY SERIAL (tools/drive/tier_ident.sh against data/arm_substrate.json). Empties the
# two scratch directories ONLY with tools/drive/clear_dir.sh and refuses on residue; never touches the models directory. Holds
# the trim keeper (logs/TRIM_HOLD) for its duration and releases the hold only if it set it. The probe re-checks for an
# engine or a runner before every load and stops (verdict ERROR) if one appears. The EXIT trap stops the writer, removes
# the probe directory, and appends the last line, "=== T155a FINISHED verdict=<PASS|VOID> ===" or
# "=== T155a FINISHED verdict=ERROR <why> ===".
# Cost (the log header prints it): ~5 min and ~0.2 TB written typical; <= 30 min and <= 1.16 TB worst; hard cap 1.4 TB.
# Usage: bash tools/cotenants/cotenant_probe.sh        exit 0 PASS, 3 VOID, 1 refused or ERROR
cd "$(dirname "$0")/../.." || exit 1
LOG=logs/t155a_cotenant_probe.log
JSON=logs/t155a_cotenant_probe.json
PIDF=logs/.t155a_writer.pid
SCRATCH_TIER=/mnt/tier/ssd_tier
SCRATCH_LMC=/mnt/tier/lmcache_disk
PROBE_DIR=/mnt/tier/ssd_tier/cotenant_probe
V='vllm '; R='bash scripts/'       # split literals: this script's own command line must never match a detector
RUN_ID="t155a_$(date +%Y%m%d_%H%M%S)_$$"
VERDICT=""; WHY="stopped before the verdict"; MADE_HOLD=0; PY=""; TOUCHED=0
mkdir -p logs
say() { echo "$(date '+%m-%d %H:%M:%S') [t155a] $*" >> "$LOG"; echo "$*"; }
refuse() { WHY="refused: $1"; say "REFUSED: $1"; exit 1; }
map_verdict() {   # the probe's exit code, the JSON's verdict, the JSON's why -> VERDICT=PASS|VOID, or WHY for an ERROR
  case "$1:$2" in
    0:PASS) VERDICT=PASS;;
    3:VOID) VERDICT=VOID;;
    *) WHY="${3:-the probe exited rc=$1 without a verdict (see $LOG)}";;
  esac
}

finish() {
  trap - EXIT INT TERM HUP
  if [ -n "$PY" ] && kill -0 "$PY" 2>/dev/null; then
    # our own child: its finally stops the writer and removes the probe's files
    kill -TERM "$PY" 2>/dev/null
    for _ in $(seq 1 180); do kill -0 "$PY" 2>/dev/null || break; sleep 1; done
    if kill -0 "$PY" 2>/dev/null; then say "the probe did not stop within 180 s; SIGKILL to pid $PY (our own child)"; kill -KILL "$PY" 2>/dev/null; fi
  fi
  local W; W=$(cat "$PIDF" 2>/dev/null)
  if [ -n "$W" ] && tr '\0' ' ' < "/proc/$W/cmdline" 2>/dev/null | grep -q "cotenant_probe.py writer"; then
    say "the writer (pid $W) outlived the probe; stopping it by its pid"
    kill -TERM "$W" 2>/dev/null
    for _ in $(seq 1 120); do kill -0 "$W" 2>/dev/null || break; sleep 1; done
    kill -0 "$W" 2>/dev/null && kill -KILL "$W" 2>/dev/null
  fi
  rm -f "$PIDF"
  if [ "$TOUCHED" = 1 ] && [ -e "$PROBE_DIR" ]; then
    # the probe's own directory only; clear_dir.sh first (it refuses while an engine is alive), then our own files by name
    bash tools/drive/clear_dir.sh "$PROBE_DIR" >> "$LOG" 2>&1 || find "$PROBE_DIR" -mindepth 1 -delete 2>/dev/null
    rmdir "$PROBE_DIR" 2>/dev/null
    [ -e "$PROBE_DIR" ] && say "WARNING: $PROBE_DIR could not be removed; remove it by hand"
  fi
  [ "$MADE_HOLD" = 1 ] && rm -f logs/TRIM_HOLD
  [ -n "$VERDICT" ] || VERDICT="ERROR $WHY"
  echo "=== T155a FINISHED verdict=$VERDICT ===" >> "$LOG"
  case "$VERDICT" in PASS) exit 0;; VOID) exit 3;; *) exit 1;; esac
}
trap finish EXIT
trap 'WHY="interrupted by a signal"; exit 1' INT TERM HUP

say "=== T155a co-tenant probe, run $RUN_ID: guards ==="
pgrep -f "${V}serve" >/dev/null 2>&1 && refuse "an engine is running"
[ "$(nvidia-smi --query-compute-apps=pid --format=csv,noheader 2>/dev/null | grep -c .)" = 0 ] || refuse "the GPU has compute apps"
pgrep -f "${R}t[0-9][0-9a-z_]*\.sh" >/dev/null 2>&1 && refuse "a multi-arm runner is alive (it would start an engine under the probe)"
# 10-12: NO refusal on a gated launcher. The probe is started BY one (scripts/gated_t155a_launch.sh) and T156's waits on the probe's
# marker; a waiting launcher starts nothing. One that acts starts a runner, which the line above and the per-load re-check catch.
[ -f logs/DRIVE_HOLD ] && refuse "logs/DRIVE_HOLD present: $(head -c 120 logs/DRIVE_HOLD)"

# THE DRIVE: the T500 (12-16; until then the Crucial), by serial (identity is by model and serial, never by the kernel's device name)
eval "$(bash tools/drive/tier_ident.sh "$SCRATCH_TIER" | grep -E '^TIER_(DEVICE|SERIAL|DRIVE|MODEL)=')"
WANT_SERIAL=$(.venv/bin/python3 -c "import json; print(json.load(open('data/arm_substrate.json'))['drives']['t500']['serial'])" 2>/dev/null)
[ "${TIER_DRIVE:-}" = t500 ] || refuse "the tier is not the T500 (tier_ident: drive '${TIER_DRIVE:-}', serial '${TIER_SERIAL:-}')"
[ -n "$WANT_SERIAL" ] && [ "$(echo "${TIER_SERIAL:-}" | tr '[:lower:]' '[:upper:]')" = "$(echo "$WANT_SERIAL" | tr '[:lower:]' '[:upper:]')" ] \
  || refuse "the tier's serial '${TIER_SERIAL:-}' is not the T500's ('$WANT_SERIAL')"
[ "$(findmnt -no TARGET --target "$SCRATCH_TIER" 2>/dev/null)" = /mnt/tier ] || refuse "$SCRATCH_TIER is not on the /mnt/tier mount"
say "drive: ${TIER_DRIVE} serial ${TIER_SERIAL} model ${TIER_MODEL:-?} on ${TIER_DEVICE:-?}"

# THE SCRATCH DIRECTORIES: emptied with tools/drive/clear_dir.sh (no argument list, and it looks afterwards); the probe's
# footprint is its own, never residue plus it
say "emptying $SCRATCH_TIER and $SCRATCH_LMC with tools/drive/clear_dir.sh"
bash tools/drive/clear_dir.sh "$SCRATCH_TIER" "$SCRATCH_LMC" 2>&1 | tee -a "$LOG"
[ "${PIPESTATUS[0]}" = 0 ] || refuse "the scratch directories could NOT be emptied; refusing to probe on top of residue"

eval "$(.venv/bin/python3 tools/cotenants/cotenant_probe.py plan --shell)"
FREE=$(df -BG --output=avail /mnt/tier | tail -1 | tr -dc 0-9)
[ "${FREE:-0}" -ge "${NEED_FREE_GB:-999999}" ] || refuse "only ${FREE}G free on /mnt/tier (need ${NEED_FREE_GB}G: the read set, the writer's footprint, 30G margin)"
say "free ${FREE}G (need ${NEED_FREE_GB}G); estimate ~${TYPICAL_MIN} min and ~${TYPICAL_WRITES_GB} GB written typical, <= ${WORST_MIN} min and <= ${WORST_WRITES_GB} GB worst"

if [ -f logs/TRIM_HOLD ]; then say "logs/TRIM_HOLD already present (another hold): kept, and left in place at the end"
else touch logs/TRIM_HOLD; MADE_HOLD=1; say "trim keeper held (logs/TRIM_HOLD) for the probe's duration"; fi

TOUCHED=1
.venv/bin/python3 tools/cotenants/cotenant_probe.py run --dir "$PROBE_DIR" --log "$LOG" --json "$JSON" --run-id "$RUN_ID" \
  --writer-pidfile "$PIDF" --drive "${TIER_DRIVE:-}" --serial "${TIER_SERIAL:-}" --device "${TIER_DEVICE:-}" >> "$LOG" 2>&1 &
PY=$!
wait "$PY"; RC=$?; PY=""

read_json() {
  .venv/bin/python3 -c 'import json, sys
try:
    d = json.load(open(sys.argv[1]))
except Exception:
    sys.exit(0)
print(str(d.get(sys.argv[3], "")).replace("\n", " ") if d.get("run_id") == sys.argv[2] else "")' "$JSON" "$RUN_ID" "$1" 2>/dev/null
}
VJ=$(read_json verdict); WJ=$(read_json why)
map_verdict "$RC" "$VJ" "$WJ"
[ "$VERDICT" = PASS ] && say "PASS: step b is worth building (logs: $LOG, $JSON)"
[ "$VERDICT" = VOID ] && say "VOID: $WJ"
exit 0
