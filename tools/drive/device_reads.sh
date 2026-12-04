#!/bin/bash
# DEVICE-LEVEL READ/WRITE SAMPLING per arm (T34a, 2026-09-02; mandated by the IMNS'26 characterization).
#
# The old LMCache disk path is buffered I/O through the page cache, so a "load" reported by LMCache may
# never reach the device. This records the block layer's own counters around an arm, so device reads can
# be set against the loads the system claims. /sys/block/<dev>/stat fields (Documentation/block/stat.rst):
#   1 reads completed  2 reads merged  3 SECTORS READ  4 ms reading  5 writes completed  6 writes merged
#   7 SECTORS WRITTEN  8 ms writing ...   -- sectors are 512 bytes regardless of the device's block size.
#
#   tools/drive/device_reads.sh begin ARM /dev/nvme1n1     -> logs/device_reads_ARM.json (t0 + counters)
#   tools/drive/device_reads.sh end   ARM /dev/nvme1n1     -> adds t1, deltas, bytes; prints one summary line
# SYSFS=<dir> overrides /sys/block for tests.
set -u
CMD=${1:?begin|end}; ARM=${2:?arm}; DEV=${3:?/dev/nvmeXnY}
SYSFS=${SYSFS:-/sys/block}; OUT=${OUT_DIR:-logs}/device_reads_${ARM}.json
STAT="$SYSFS/$(basename "$DEV")/stat"
[ -r "$STAT" ] || { echo "device_reads: no $STAT" >&2; exit 1; }
read -r r_ios r_merged r_sect r_ms w_ios w_merged w_sect w_ms _rest < "$STAT"
NOW=$(date +%s)
case "$CMD" in
  begin)
    printf '{"arm":"%s","device":"%s","t0":%s,"r_sect0":%s,"w_sect0":%s,"r_ios0":%s,"w_ios0":%s}\n' \
      "$ARM" "$DEV" "$NOW" "$r_sect" "$w_sect" "$r_ios" "$w_ios" > "$OUT";;
  end)
    [ -s "$OUT" ] || { echo "device_reads: no begin record for $ARM" >&2; exit 1; }
    python3 - "$OUT" "$NOW" "$r_sect" "$w_sect" "$r_ios" "$w_ios" <<'PY'
import json, sys
p, t1, rs, ws, ri, wi = sys.argv[1], int(sys.argv[2]), int(sys.argv[3]), int(sys.argv[4]), int(sys.argv[5]), int(sys.argv[6])
d = json.load(open(p))
d.update({"t1": t1, "r_sect1": rs, "w_sect1": ws, "r_ios1": ri, "w_ios1": wi,
          "bytes_read": (rs - d["r_sect0"]) * 512, "bytes_written": (ws - d["w_sect0"]) * 512,
          "reads": ri - d["r_ios0"], "writes": wi - d["w_ios0"], "seconds": t1 - d["t0"]})
json.dump(d, open(p, "w"), indent=1)
print(f"device_reads {d['arm']} {d['device']}: read {d['bytes_read']/1e9:.1f} GB in {d['reads']} ios, "
      f"wrote {d['bytes_written']/1e9:.1f} GB in {d['writes']} ios over {d['seconds']} s")
PY
    ;;
  *) echo "usage: device_reads.sh begin|end ARM DEV" >&2; exit 2;;
esac
