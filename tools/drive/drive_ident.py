"""Which physical drive is a device name talking about? (2026-09-09)

Kernel nvme names follow PCIe probe order and CHANGE ACROSS REBOOTS. The 09-08 23:50 reboot swapped ours: the Crucial
went /dev/nvme1n1 -> /dev/nvme0n1 and the Kingston took /dev/nvme1n1. Four places in the tree carried the old mapping
inline as `"crucial" if "nvme1" in base else "kingston"`, which is now exactly backwards -- so every arm banked after
the reboot would be filed as a Kingston arm, `check_pairing` would call a clean Crucial pair a cross-drive comparison,
and the resume guard would re-run arms that had already banked.

Two different questions, two different answers:

  current_drive()      -- what is mounted HERE, NOW. Answered from the hardware (serial, then model) via
                          tools/drive/tier_ident.sh, so it survives any future rename.
  drive_of_record()    -- what did a device name mean IN THE PROVENANCE THAT RECORDED IT. A name is only meaningful
                          against the boot it was written on, so this needs the arm's epoch. Without one we cannot
                          know, and the honest return is None rather than a coin flip.

The Kingston and the Crucial are separate experimental worlds (the user's standing requirement); an arm attributed to
the wrong one is worse than an arm with no attribution, because it still compares.
"""
from __future__ import annotations

import datetime
import json
import os
import re
import subprocess

_REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
_REGISTRY = os.path.join(_REPO, "data", "arm_substrate.json")

# The boot at which the names swapped. Before it, nvme1n1 was the Crucial; after it, nvme0n1 is.
RENAME_EPOCH = 1788882600          # 2026-09-08 23:50:00 +08:00, the boot at which they swapped
_BEFORE = {"nvme1n1": "crucial", "nvme0n1": "kingston"}
_AFTER = {"nvme0n1": "crucial", "nvme1n1": "kingston"}
# 09-14 14:35:52 +08:00: the box rebooted again and the kernel probed 21:00.0 (Kingston) first, so the names went
# BACK (journalctl -b 0 -k: nvme0 = 21:00.0, nvme1 = 22:00.0). Every boot is a coin flip; the eras are a list now.
RENAME_EPOCH_2 = 1789367752
# 2026-12-16 12:49:25 +08:00: a third NVMe drive (the T500, the tier from 13:01). From this boot on a bare name is no evidence of
# any drive: every arm carries the drive and its serial in its stamp (since 09-09), so a record with only a name is not attributed.
THIRD_DRIVE_EPOCH = 1797396565
_ERAS = [(0, _BEFORE), (RENAME_EPOCH, _AFTER), (RENAME_EPOCH_2, _BEFORE), (THIRD_DRIVE_EPOCH, {})]


def _disk(device):
    """/dev/nvme1n1p2 -> nvme1n1. Strip the PARTITION, not the trailing digits: rstrip("0123456789") turns nvme1n1
    into "nvme1n", which matches no drive. The old inline code got away with it only because it then asked
    `"nvme1" in base` rather than comparing."""
    if not device:
        return ""
    m = re.match(r"(nvme\d+n\d+)", os.path.basename(device))
    return m.group(1) if m else os.path.basename(device)


def drive_of_tier(tier, default_epoch=None):
    """The drive an arm's provenance `tier` block refers to.

    Prefers the stamped name (provenance has recorded `drive` since 09-09), then the serial against the registry,
    and only then falls back to reading the device name against the arm's epoch. Arms banked before 09-09 have
    only the device name, which is why that path still exists.
    """
    tier = tier or {}
    if tier.get("drive"):
        return tier["drive"]
    serial = (tier.get("serial") or "").strip().upper()
    if serial:
        for k, v in (registry().get("drives") or {}).items():
            if (v.get("serial") or "").strip().upper() == serial:
                return k
    return drive_of_record(tier.get("device"), default_epoch)


def drive_of_record(device, epoch=None):
    """The drive a RECORDED device name refers to, read against the boot it was written on.

    Returns "crucial", "kingston", or None when it cannot be known -- an undated record spanning the rename, or a
    name belonging to neither drive. None means "do not attribute", never "assume the usual one".
    """
    disk = _disk(device)
    if not disk:
        return None
    if epoch is None:
        # Undated. Only answer if EVERY era agrees, which they never do for our two drives -- so this is None in
        # practice and the caller must find a date. That is the point: guessing is what caused this.
        answers = {m.get(disk) for _, m in _ERAS}
        return answers.pop() if len(answers) == 1 else None
    era = _BEFORE
    for start, m in _ERAS:
        if float(epoch) >= start:
            era = m
    return era.get(disk)


def current_drive(tier_dir):
    """The drive mounted at tier_dir RIGHT NOW, identified from the hardware. "" if unregistered/unknown."""
    ident = os.path.join(_REPO, "tools", "drive", "tier_ident.sh")
    try:
        out = subprocess.run(["bash", ident, tier_dir], cwd=_REPO, capture_output=True, text=True, timeout=30).stdout
    except Exception:
        return ""
    for line in out.splitlines():
        if line.startswith("TIER_DRIVE="):
            return line.split("=", 1)[1].strip()
    return ""


def drive_of_serial(serial):
    """The registered drive with this serial, or None."""
    want = (serial or "").strip().upper()
    for k, v in (registry().get("drives") or {}).items():
        if want and (v.get("serial") or "").strip().upper() == want:
            return k
    return None


def drive_of_device(device, sysfs="/sys/block"):
    """The registered drive a kernel name is RIGHT NOW (its serial, from sysfs), or None. For the present only: a name in a
    record is read by drive_of_record against its date."""
    try:
        with open(os.path.join(sysfs, _disk(device), "device", "serial")) as fh:
            return drive_of_serial(fh.read())
    except OSError:
        return None


def tier_now(tier_dir="/mnt/tier/ssd_tier"):
    """{"device", "serial", "drive", "since"} of the drive under tier_dir now; `since` is the epoch at which the tier moved to it
    (the registry's tier_since), None when it is not recorded -- then no history is cut. Empty strings when nothing is mounted."""
    out = {"device": "", "serial": "", "drive": "", "since": None}
    ident = os.path.join(_REPO, "tools", "drive", "tier_ident.sh")
    try:
        txt = subprocess.run(["bash", ident, tier_dir], cwd=_REPO, capture_output=True, text=True, timeout=30).stdout
    except Exception:
        return out
    for line in txt.splitlines():
        k, _, v = line.partition("=")
        if k in ("TIER_DEVICE", "TIER_SERIAL", "TIER_DRIVE"):
            out[k[5:].lower()] = v.strip().strip("'")
    at = ((registry().get("drives") or {}).get(out["drive"]) or {}).get("tier_since")
    if at:
        out["since"] = datetime.datetime.strptime(at, "%Y-%m-%d %H:%M").timestamp()
    return out


def registry():
    try:
        return json.load(open(_REGISTRY))
    except Exception:
        return {}
