#!/bin/bash
# FOOTPRINT CLIFF TEST (09-01 12:30, user's ask): where does the Kingston stop coping?
# The tier's exact pattern (32 threads, 8 MB O_DIRECT create/read/unlink) alone, no GPU, no engine, at a
# sequence of footprints. Known points: 20 GB 3.83 GB/s, 100 GB 3.03, 400 GB 2.48/2.51 with 19-21% deep stalls.
# Each level runs 20 min (enough for the fill plus ~12 min of steady state), then the next starts only if the
# previous PASSED. Pass = mean >= 2.8 GB/s AND slow windows (<= 1.0 GB/s) < 8% -- i.e. near the 08-29 operating
# point with no stall regime. A failing level is the cliff; the last passing level is the usable tier size.
set -u
cd "$(dirname "$0")/.."
LOG=logs/footprint_cliff.log
say() { echo "$(date +%H:%M:%S) $*" >> $LOG; }
: > $LOG
pgrep -f 'vll[m] serv[e]' > /dev/null && { say "REFUSING: an engine is running"; exit 1; }
touch logs/TRIM_HOLD
trap 'rm -f logs/TRIM_HOLD; rm -rf data/fp_probe' EXIT
for GB in "$@"; do
  rm -rf data/fp_probe; mkdir -p data/fp_probe logs/footprint
  FREE=$(df -BG --output=avail / | tail -1 | tr -dc '0-9')
  [ "$FREE" -gt $((GB + 200)) ] || { say "REFUSING ${GB}G: only ${FREE}G free"; break; }
  say "=== ${GB} GB START (drive $(tail -1 logs/nvme_temp.csv | cut -d, -f2) C, free ${FREE}G) ==="
  .venv/bin/python tools/tier_replay.py --dir data/fp_probe --footprint-gb "$GB" --block-mb 8 --threads 32 \
    --read-ratio 0.5 --duration-s 1200 --sample-s 10 --csv "logs/footprint/fp_${GB}.csv" > "logs/footprint/fp_${GB}.out" 2>&1
  OUT=$(.venv/bin/python tools/tier_replay.py --analyze "logs/footprint/fp_${GB}.csv" 2>&1 | head -2)
  say "${GB} GB: $(echo "$OUT" | tr '\n' ' ')"
  VERDICT=$(.venv/bin/python - "logs/footprint/fp_${GB}.csv" <<'PY'
import csv, statistics as st, sys
rows=[r for r in csv.DictReader(open(sys.argv[1])) if float(r["r_ops"])>0]
tot=[(float(r["read_MBps"])+float(r["write_MBps"]))/1000 for r in rows]
if not tot: print("NODATA"); raise SystemExit
mean=st.mean(tot); slow=sum(1 for x in tot if x<=1.0)/len(tot)
print(f"{'PASS' if (mean>=2.8 and slow<0.08) else 'FAIL'} mean={mean:.2f} slow={100*slow:.0f}%")
PY
)
  say "  ${GB} GB VERDICT: $VERDICT"
  case "$VERDICT" in PASS*) ;; *) say "  cliff found at ${GB} GB — stopping"; break;; esac
done
rm -rf data/fp_probe
echo "=== FOOTPRINT CLIFF COMPLETE ===" >> $LOG
