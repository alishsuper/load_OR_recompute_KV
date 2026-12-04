#!/bin/bash
# Keep a FAILED attempt's serve log (09-08 17:50). Every attempt writes the same logs/serve_*_<arm>.log, so when the
# runner retries, the previous attempt's evidence is overwritten. Tonight that lost T58 attempt 2's log before it could
# be classified -- we know only that the engine never became ready, not why.
#
# This is the STOPGAP. The real fix is one line in run_baseline.sh, which opens that log, but it is executing right now
# and rewriting a running script kills it mid-run (T36, 09-07). Applied at the chain's next marker; this keeper retires
# then. Until then a 20-minute cool-down sits between a failed attempt and the next engine start, so a 60 s poll has
# ample margin.
#
# Usage: tools/run/serve_log_archiver.sh [POLL_SECONDS]
cd "$(dirname "$0")/../.." || exit 1
POLL=${1:-60}
OUT=logs/attempts
mkdir -p "$OUT"
LOG=logs/serve_log_archiver.log
say() { echo "$(date +%H:%M:%S) $*" >> "$LOG"; }
# 09-08 17:50, caught on its first run: copying every "attempt N failed" line it could see meant copying the CURRENT
# serve log for failures that happened hours ago -- producing files labelled attempt1 and attempt2 that were both byte
# copies of attempt 3. Fabricated evidence is worse than lost evidence. So take a BASELINE of the failures already on
# disk and act only on ones appearing afterwards: the copy is then always taken inside the cool-down that follows a
# fresh failure, while the log still belongs to the attempt that failed.
SEEN=$(mktemp); trap 'rm -f "$SEEN" "$SEEN.now"' EXIT
grep -hoE "[a-z_0-9]+ attempt [0-9]+ failed" logs/*_chain.log 2>/dev/null | sort -u > "$SEEN"
say "archiver up (poll ${POLL}s) -> $OUT; $(wc -l < "$SEEN") pre-existing failure(s) ignored: their logs are already overwritten"
while true; do
  # "  <arm> attempt <n> failed (rc=..)" is what every runner writes on a failed attempt
  grep -hoE "[a-z_0-9]+ attempt [0-9]+ failed" logs/*_chain.log 2>/dev/null | sort -u > "$SEEN.now"
  comm -13 "$SEEN" "$SEEN.now" | while read -r ARM _ TRY _; do
    for PFX in serve_standard_lru serve_lmcache; do
      SRC="logs/${PFX}_${ARM}.log"; DST="$OUT/${PFX}_${ARM}.attempt${TRY}.log"
      [ -s "$SRC" ] || continue
      [ -e "$DST" ] && continue
      cp -p "$SRC" "$DST" 2>/dev/null && say "kept $(basename "$DST") ($(stat -c %s "$DST") bytes)"
    done
  done
  mv -f "$SEEN.now" "$SEEN" 2>/dev/null
  sleep "$POLL"
done
