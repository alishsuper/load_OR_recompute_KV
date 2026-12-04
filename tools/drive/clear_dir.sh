#!/bin/bash
# tools/drive/clear_dir.sh DIR [DIR ...] -- empty a scratch directory WHATEVER it holds, and prove it is empty (2026-10-06).
#
# Why. Every runner and the drive probe cleared the tier with `rm -rf "$DIR"/*`. On 10-06 01:12 T142's Llama-3 long-hit arms
# had left 23,868 chunk files in /mnt/tier/lmcache_disk: the glob expanded to 2.32 MB of arguments, over the kernel's limit
# (getconf ARG_MAX = 2,097,152), `rm` was never executed, and -- with `2>/dev/null || true` -- nobody was told. The log said
# "cleared stale residue"; the next session aborted on free space, three arms had already run on the previous arm's 373 GB,
# and the drive probe started at the wrong footprint under a line that said "(scratch cleared)".
#
# This deletes with find (no argument list), then LOOKS: exit 0 only if every directory named is empty afterwards. It keeps
# the directory itself. It refuses anything that is not a directory strictly below the allowed root (/mnt/tier; the tests set
# RLKV_CLEAR_ROOT), and it refuses while an engine is alive -- the tier is an engine's working set.
set -u
ROOT=${RLKV_CLEAR_ROOT:-/mnt/tier}
ENGINE_RE=${RLKV_CLEAR_ENGINE_RE:-'vll[m] serv[e]'}      # bracketed: this script's own command line must never match
[ $# -ge 1 ] || { echo "usage: clear_dir.sh DIR [DIR ...]" >&2; exit 2; }
ROOT_REAL=$(realpath -e "$ROOT" 2>/dev/null) || { echo "clear_dir: the root '$ROOT' does not exist" >&2; exit 2; }
for D in "$@"; do
  REAL=$(realpath -e "$D" 2>/dev/null) || { echo "clear_dir: REFUSED '$D': no such directory" >&2; exit 2; }
  [ -d "$REAL" ] || { echo "clear_dir: REFUSED '$D': not a directory" >&2; exit 2; }
  case "$REAL" in "$ROOT_REAL"/?*) ;; *) echo "clear_dir: REFUSED '$D': not below $ROOT_REAL" >&2; exit 2;; esac
done
if pgrep -f "$ENGINE_RE" >/dev/null 2>&1; then echo "clear_dir: REFUSED: an engine is alive -- the tier is its working set" >&2; exit 3; fi
RC=0
for D in "$@"; do
  REAL=$(realpath -e "$D")
  N=$(find "$REAL" -mindepth 1 2>/dev/null | wc -l)
  find "$REAL" -mindepth 1 -delete 2>/dev/null
  LEFT=$(find "$REAL" -mindepth 1 2>/dev/null | wc -l)
  if [ "$LEFT" = 0 ]; then echo "clear_dir: $REAL emptied ($N entries removed)"
  else echo "clear_dir: $REAL is NOT EMPTY after clearing: $LEFT of $N entries remain" >&2; RC=1; fi
done
exit $RC
