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
#   eval "$(tools/drive/tier_ident.sh /mnt/tier/ssd_tier)"
#   -> TIER_DEVICE=/dev/nvme0n1 TIER_DRIVE=crucial TIER_TEMP_FIELD=4 TIER_ABS_LIMIT=20 TIER_COOL_C=48
# Unknown drive => the vars are set to empty and the caller must fail loudly rather than guess.
#
# 2026-09-09: IDENTITY IS BY MODEL AND SERIAL, NOT BY KERNEL DEVICE NAME. The 09-08 reboot swapped them --
# the Crucial went from nvme1n1 to nvme0n1 and the Kingston took nvme1n1 -- because nvme enumeration follows
# PCIe probe order and is not stable across boots. Every drive then matched nothing, identity resolved empty,
# and seven tests went red. Had the names swapped between two drives we BOTH use as tiers, matching on the
# device name would not have failed loudly: it would have confidently returned the other drive's thermal
# field, guard and TBW. Model and serial come off the hardware and survive a reboot; the device name is
# reported for the record and used only as a last-resort fallback.
set -u
DIR=${1:-${RLKV_SSD_DIR:-data/ssd_tier}}
REG=${TIER_REGISTRY:-data/arm_substrate.json}
probe=$DIR; while [ -n "$probe" ] && [ ! -e "$probe" ]; do probe=$(dirname "$probe"); [ "$probe" = / ] && break; done
DEV=$(findmnt -no SOURCE --target "$probe" 2>/dev/null)

# the parent DISK of the mounted device (/dev/nvme1n1p2 -> nvme1n1), then its hardware identity
LSBLK=${RLKV_LSBLK_CMD:-lsblk}
MODEL=""; SERIAL=""
if [ -n "${DEV:-}" ]; then
  PK=$($LSBLK -no PKNAME "$DEV" 2>/dev/null | head -1 | tr -d ' ')
  DISK=/dev/${PK:-$(basename "$DEV")}
  MODEL=$($LSBLK -dno MODEL "$DISK" 2>/dev/null | head -1 | sed 's/[[:space:]]*$//')
  SERIAL=$($LSBLK -dno SERIAL "$DISK" 2>/dev/null | head -1 | tr -d ' ')
fi

python3 - "$REG" "${DEV:-}" "$DIR" "${MODEL:-}" "${SERIAL:-}" <<'PY'
import json,sys
reg,dev,d,model,serial=sys.argv[1],sys.argv[2],sys.argv[3],sys.argv[4],sys.argv[5]
try: drives=json.load(open(reg))['drives']
except Exception: drives={}

def stem(x): return x.rstrip('0123456789').rstrip('p') if x else ''

name=""
# 1. serial: unique to the physical part, survives a reboot and even a re-cable
if not name and serial:
    for k,v in drives.items():
        if v.get('serial') and v['serial'].strip().upper()==serial.strip().upper(): name=k; break
# 2. model: stable across boots; distinct for the two drives we run on
if not name and model:
    for k,v in drives.items():
        if v.get('model') and v['model'].strip().upper()==model.strip().upper(): name=k; break
# 3. kernel device name: ONLY when the hardware told us nothing. If the drive DID report a model or serial and
#    neither is registered, this is a drive we have no limits for, and the honest answer is empty. Falling through
#    to the device name here is exactly the silent mislabel this file exists to prevent: after the 09-08 reboot
#    /dev/nvme0n1 is the Crucial, so an unregistered drive mounted there would have inherited the Crucial's
#    thermal field, its 20 s guard and its 600 TBW budget without a word.
if not name and dev and not model and not serial:
    for k,v in drives.items():
        if v.get('device') and stem(dev)==stem(v['device']): name=k; break

v=drives.get(name,{})
print(f'TIER_DIR={d}')
print(f'TIER_DEVICE={dev}')
# 09-10: this output is EVAL'd by cool_down.sh, and the Kingston's model carries a space
# ('KINGSTON SFYRD2000G'), so eval read it as a prefix assignment and tried to run SFYRD2000G:
# TIER_MODEL came out unset and a 'command not found' hit every caller's stderr. Only this field can
# contain a space, and only it is quoted -- runners parse the others with
# sed -n 's/^TIER_DRIVE=//p' and compare against a BARE word, so quoting them all would abort every
# runner on the tier check.
print("TIER_MODEL='" + str(model).replace("'", "'\\''") + "'")
print(f'TIER_SERIAL={serial}')
print(f'TIER_DRIVE={name}')
print(f'TIER_TEMP_FIELD={v.get("temp_field","")}')
print(f'TIER_ABS_LIMIT={v.get("abs_limit","")}')
print(f'TIER_COOL_C={v.get("cool_c","")}')
PY
