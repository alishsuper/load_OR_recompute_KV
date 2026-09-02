#!/bin/bash
# WHICH DRIVE IS THE TIER ON — the single source of truth (2026-09-02, T32).
#
# Before this, every runner carried the Kingston's constants inline: 20 read its SMART in temps(),
# 17 defaulted TIER_DIR to its directory, 9 hardcoded its 12.8 s/lookup guard. When the tier moved to
# the Crucial on 09-01 those numbers silently described the wrong disk -- the T27 runner would have
# judged Crucial arms against the Kingston's guard, and every Crucial arm's `nvme=` field records the
# Kingston's idle temperature to this day.
#
# Resolve once, from TIER_DIR, against the registry in data/arm_substrate.json.
#   eval "$(tools/tier_ident.sh /mnt/tier/ssd_tier)"
#   -> TIER_DEVICE=/dev/nvme1n1 TIER_DRIVE=crucial TIER_TEMP_FIELD=4 TIER_ABS_LIMIT=20 TIER_COOL_C=48
# Unknown drive => the vars are set to empty and the caller must fail loudly rather than guess.
set -u
DIR=${1:-${RLKV_SSD_DIR:-data/ssd_tier}}
REG=${TIER_REGISTRY:-data/arm_substrate.json}
probe=$DIR; while [ -n "$probe" ] && [ ! -e "$probe" ]; do probe=$(dirname "$probe"); [ "$probe" = / ] && break; done
DEV=$(findmnt -no SOURCE --target "$probe" 2>/dev/null)
python3 - "$REG" "${DEV:-}" "$DIR" <<'PY'
import json,sys
reg,dev,d=sys.argv[1],sys.argv[2],sys.argv[3]
try: drives=json.load(open(reg))['drives']
except Exception: drives={}
name=""
for k,v in drives.items():
    if dev and v.get('device') and dev.rstrip('0123456789').rstrip('p')==v['device'].rstrip('0123456789').rstrip('p'):
        name=k; break
v=drives.get(name,{})
print(f'TIER_DIR={d}')
print(f'TIER_DEVICE={dev}')
print(f'TIER_DRIVE={name}')
print(f'TIER_TEMP_FIELD={v.get("temp_field","")}')
print(f'TIER_ABS_LIMIT={v.get("abs_limit","")}')
print(f'TIER_COOL_C={v.get("cool_c","")}')
PY
