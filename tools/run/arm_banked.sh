#!/bin/bash
# IS THIS ARM ALREADY BANKED ON *THIS* DRIVE?  (2026-09-02, T32)
#
# The resume guard used to be existence-only, in 15 runners:
#     [ -s "results/prefetch_ceiling/${ARM}.json" ] && skip
# Arm labels are reused across drives -- the Kingston and Crucial runs of T26 both bank as
# `adaptive_c1` -- so a Crucial arm whose label matched a banked KINGSTON arm was silently
# SKIPPED, and the pair then compared a Crucial arm against Kingston numbers. one_variable and
# fingerprint both PASS in that case, because the config really is identical; the substrate is
# what differs, and nothing downstream would have objected. It did not bite only because the
# Kingston `adaptive_c1` had guard-aborted with nothing banked.
#
# exit 0 = banked on this drive, skip it.  exit 1 = not banked here, run it.
# Usage: tools/run/arm_banked.sh ARM [TIER_DIR]
set -u
ARM=${1:?arm}; DIR=${2:-${RLKV_SSD_DIR:-data/ssd_tier}}
F="results/prefetch_ceiling/${ARM}.json"
[ -s "$F" ] || exit 1
HERE=$(dirname "$0")
eval "$("$HERE/../drive/tier_ident.sh" "$DIR" 2>/dev/null)" || true
python3 - "$F" "${TIER_DRIVE:-}" <<'PY'
import json,os,sys
f,want=sys.argv[1],sys.argv[2]
try: s=json.load(open(f))['summary']
except Exception: sys.exit(1)                       # unreadable/partial -> not banked, re-run
# 09-09: was `'crucial' if 'nvme1' in basename(dev)`, the pre-reboot mapping. The 09-08 23:50 reboot swapped the
# kernel names, so that line would have called every newly banked Crucial arm a Kingston arm -- and this guard
# would then RE-RUN arms that had already banked, silently, as "not banked on this drive".
sys.path.insert(0, 'tools')
import _paths  # tools/* subfolders (12-04)
import drive_ident
prov=(s.get('provenance') or {})
dev=(prov.get('tier') or {}).get('device')
have=drive_ident.drive_of_tier(prov.get('tier'), prov.get('epoch')) if dev else None
if not dev:
    arm=os.path.basename(f)[:-5]
    try:
        reg=json.load(open('data/arm_substrate.json'))
        have='crucial' if arm in reg.get('crucial',[]) else reg.get('default','kingston')
    except Exception: have=None
if not want or not have:
    sys.exit(0)                                     # cannot tell: keep the OLD behaviour (skip)
sys.exit(0 if have==want else 1)                    # different drive -> NOT banked here, re-run
PY
