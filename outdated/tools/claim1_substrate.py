#!/usr/bin/env python3
"""Turn the drift A/B's pre-registered verdict into the substrate for the claim-1 pair.

Reads logs/drift_ab_chain.log (the VERDICT line written by tools/drift_ab_report.py) and
prints shell assignments. The mapping was fixed BEFORE the A/B ran:
  DRIVE NAMED (arm D)        -> TIER_DIR=/mnt/tier/ssd_tier  (tier on the Crucial)
  DRIVE STATE NAMED (arm C)  -> TRIM=1                        (fstrim before each arm)
  CPU POWER NAMED (arm B)    -> PROFILE=performance           (pinned for the arms)
  nothing named / no log     -> defaults, and the pair is still worth running: it is the
                                same-session number on today's substrate either way.
Several can be named at once; each maps independently.
"""
import os
import re
import sys


def decide(text):
    line = ""
    for l in text.splitlines():
        if l.strip().startswith("VERDICT"):
            line = l
    d = {"TIER_DIR": "", "TRIM": "0", "PROFILE": "", "VERDICT": re.sub(r"\s+", " ", line.strip())[:300]}
    if "DRIVE NAMED" in line:
        d["TIER_DIR"] = "/mnt/tier/ssd_tier"
    if "DRIVE STATE NAMED" in line:
        d["TRIM"] = "1"
    if "CPU POWER NAMED" in line:
        d["PROFILE"] = "performance"
    return d


def main(path="logs/drift_ab_chain.log"):
    text = open(path).read() if os.path.exists(path) else ""
    for k, v in decide(text).items():
        print(f"{k}={v!r}" if k == "VERDICT" else f"{k}={v}")
    return 0


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:2]))
