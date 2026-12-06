#!/bin/bash
# LAUNCH GATE (2026-09-09): run the checks BEFORE handing the machine to the next task.
#
# WHY. The chain was stopped on 09-08 after seven consecutive start failures, and re-arming it only makes sense if a
# launch is gated on something. The failures were the driver's host DMA mapping (fixed by the reboot; 5/5 clean
# starts since) and, separately, arms whose treatment never engaged -- T58's measured arm ran twice, on two nights,
# and never executed its own decision rule. A hand launch at 03:00 checks none of that either, so the gate is
# strictly more protection than the manual path it replaces.
#
# Usage: tools/guards/chain_gate.sh NEXT_RUNNER [ARG]     -- exits 0 to launch, 1 to refuse (and says why).
set -u
NEXT=${1:?runner}; ARG=${2:-}
LOG=logs/chain_gate.log
say() { echo "$(date '+%m-%d %H:%M:%S') $*" | tee -a "$LOG"; }

[ -f "$NEXT" ] || { say "REFUSE: $NEXT does not exist"; exit 1; }

# 1. the box: no leftover mapping failures, no Xid, nobody else computing, memory for the offload region
if ! tools/run/post_reboot_check.sh > /tmp/chain_gate_host.$$ 2>&1; then
  say "REFUSE: host check failed --"; sed 's/^/    /' /tmp/chain_gate_host.$$ | tail -6 | tee -a "$LOG"
  rm -f /tmp/chain_gate_host.$$; exit 1
fi
rm -f /tmp/chain_gate_host.$$

# 2. the tier: capacity for the arms that follow.
#
# 09-09: this asked df alone, and would have refused tonight's T66 launch on a tier holding 856G of CAPACITY --
# 55G free and 801G of the finished phase's LMCache residue. Every runner clears that residue itself before EVERY
# engine (the ENOSPC guard of 09-03), so residue is not occupancy: it is space the next arm reclaims before it
# needs it. T62 clears only ahead of its own engines and never after its last one, so the tier is ALWAYS left full
# at a chain boundary -- which is precisely where this gate reads it. df alone turns every healthy hand-off from an
# LMCache phase into a refused night, and the refusal would have been found at breakfast.
#
# Residue counts only if the runner being launched actually clears it, so ask that runner instead of assuming it:
# one that does not clear is held to the df number, which for it is the truth. The gate itself deletes nothing --
# the runner does that, under its own no-engine-is-alive guard, and a gate that frees disks unattended is a worse
# failure than the one being fixed. The match is -F because what is being looked for is a literal line of shell
# containing regex-significant characters, not a pattern.
#
# 09-10 00:25, THE FIRST TIME THIS RAN FOR REAL, it refused anyway: "319G free + 0G reclaimable by
# scripts/t66_launch.sh". The chain does not hand this the runner, it hands it the LAUNCHER, and the clearing lives
# in the runner the launcher execs. I verified the fix by passing the runner myself, so the dry run passed and the
# real path failed. Follow the exec, and ask every script that will actually run.
FREE=$(df -BG --output=avail /mnt/tier | tail -1 | tr -dc 0-9)
CLEARERS="$NEXT"
# The exec target is written relative to the repo root the launcher cd's into, not to whatever cwd we have, so
# resolve it against the launcher's own location before falling back to cwd.
NEXT_ROOT=$(cd "$(dirname "$NEXT")/.." 2>/dev/null && pwd)
for e in $(grep -oE 'exec bash (scripts/[A-Za-z0-9_.-]+\.sh)' "$NEXT" 2>/dev/null | awk '{print $3}'); do
  for cand in "${NEXT_ROOT:-.}/$e" "$e"; do
    [ -f "$cand" ] && { CLEARERS="$CLEARERS $cand"; break; }
  done
done
RECLAIM=0
for f in $CLEARERS; do
  # a runner that empties both scratch directories before its engine -- by either spelling (10-07: `rm -rf dir/*` was replaced by
  # `find dir -mindepth 1 -delete`, which is never silently skipped above the kernel's argument limit)
  if { grep -qF 'rm -rf "${LM_DISK_DIR:?}"' "$f" || grep -qF 'find "${LM_DISK_DIR:?}" -mindepth 1 -delete' "$f"; } \
     && { grep -qF 'rm -rf "${TIER_DIR:?}"' "$f" || grep -qF 'find "${TIER_DIR:?}" -mindepth 1 -delete' "$f"; }; then
    for d in /mnt/tier/lmcache_disk /mnt/tier/ssd_tier; do
      R=$(timeout 120 du -sBG "$d" 2>/dev/null | cut -f1 | tr -dc 0-9)
      RECLAIM=$(( RECLAIM + ${R:-0} ))
    done
    break
  fi
done
ROOM=$(( ${FREE:-0} + RECLAIM ))
# 12-06 (T279): a runner that declares "# NO SSD WRITER:" keeps no disk tier and writes nothing to /mnt/tier (its test pins that:
# no s/b phase, no local disk) -- the per-rank room does not apply to it. Keyed on the declared property, not on a name.
if grep -q '^# NO SSD WRITER:' "$NEXT" 2>/dev/null; then say "room: $NEXT declares NO SSD WRITER -- the tier's room is not needed (${FREE}G free)"; ROOM=450; fi
[ "$ROOM" -ge 450 ] || { say "REFUSE: /mnt/tier has ${FREE}G free + ${RECLAIM}G reclaimable by $NEXT = ${ROOM}G, need >= 450G (risk 15: LMCache's budget is PER RANK)"; exit 1; }

# 2b. THE DRIVE (T105, 09-14). Both tier drives failed by getting SLOW under the working footprint with clean
# counters, and the Kingston's slow-sample fraction climbed for four days before anything aborted. tools/guards/drive_gate.py
# reads SMART, tools/drive/drain_check.py and the tier's sar history: REFUSE on a moved counter, a suspected slope or
# logs/DRIVE_HOLD; PROBE when the fraction is high, in which case the 400 GB footprint replay runs here (~20 min,
# ~0.7 TB) and the launch waits for its verdict (logs/DRIVE_ALLOW launches without it, on the human's word). The
# in-arm half is tools/guards/drive_keeper.sh, which must be alive -- a guard that is not running is a guard that passes
# (T60), so its absence refuses too. RLKV_GATE_SKIP_DRIVE=1 is for the space-logic tests; the chain never sets it.
# Fails CLOSED: a missing or broken drive_gate.py is a refusal, not a pass.
if [ "${RLKV_GATE_SKIP_DRIVE:-0}" != 1 ]; then
  pgrep -f '^bash tools/guards/drive_keeper\.sh' >/dev/null 2>&1 || { say "REFUSE: tools/guards/drive_keeper.sh is not running (start it with scripts/keepers_up.sh)"; echo "DRIVE_KEEPER_DOWN $(date '+%m-%d %H:%M') $NEXT $ARG" > logs/ARM_ALERT; exit 1; }
  DG_OUT=$(.venv/bin/python3 tools/guards/drive_gate.py --launch 2>&1); DG_RC=$?
  echo "$DG_OUT" | sed 's/^/    /' | tee -a "$LOG"
  if [ "$DG_RC" = 4 ]; then
    say "drive gate: PROBE REQUIRED before $NEXT -- running tools/drive/drive_probe.sh (~20 min, ~0.7 TB); touch logs/DRIVE_ALLOW to launch without it"
    if bash tools/drive/drive_probe.sh >> "$LOG" 2>&1; then
      DG_OUT=$(.venv/bin/python3 tools/guards/drive_gate.py --launch 2>&1); DG_RC=$?
      echo "$DG_OUT" | sed 's/^/    /' | tee -a "$LOG"
    else
      say "REFUSE: the drive probe FAILED or could not run -- logs/DRIVE_HOLD written; look at the drive before launching anything"
      echo "DRIVE_PROBE_FAILED $(date '+%m-%d %H:%M') $NEXT $ARG" > logs/ARM_ALERT
      echo "DRIVE_PROBE_FAILED $(date '+%m-%d %H:%M') -- see logs/drive_probe.log; remove this file after looking" > logs/DRIVE_HOLD
      exit 1
    fi
  fi
  if [ "$DG_RC" != 0 ]; then
    say "REFUSE: drive gate rc=$DG_RC -- not launching $NEXT on this drive"
    echo "DRIVE_GATE_REFUSED $(date '+%m-%d %H:%M') $NEXT $ARG" > logs/ARM_ALERT
    exit 1
  fi
fi

# 2c. THE GPU (09-19). The box is NOT exclusively ours, which is the assumption every check here was written under.
# `carina` has systemd linger enabled, so her session is rebuilt at every boot and runs a Gradio face-swap app on
# 0.0.0.0:7860 with no auth and LAZY-LOADED models: it holds zero GPU memory while idle and allocates the moment a
# stranger opens the page -- no ssh login, no trace in `last`. Step 1's post_reboot_check.sh sees foreign compute
# processes and WARNs, which arrives here as a pass: the comment at the top of step 1 promised an enforcement that
# did not exist. That WARN is deliberate and was left alone (09-08: a diagnostic should not veto another user's job
# unilaterally); the refusal belongs here instead, where -- unlike a guard's verdict -- it can be overridden on
# purpose. tools/guards/gpu_gate.py --launch refuses on a foreign process, on one of ours that was
# never reaped, on gpu_preflight's measured memory/utilisation bars for BOTH GPUs (every arm here is TP=2, and
# hw_etiquette asked about gpu0 alone), and while logs/GPU_HOLD exists. The in-arm half is tools/guards/gpu_keeper.sh: a
# guard that is not running is a guard that passes (T60), so its absence refuses too. Fails CLOSED.
# RLKV_GATE_SKIP_GPU=1 is for the space-logic tests; the chain never sets it.
if [ "${RLKV_GATE_SKIP_GPU:-0}" != 1 ]; then
  pgrep -f '^bash tools/guards/gpu_keeper\.sh' >/dev/null 2>&1 || { say "REFUSE: tools/guards/gpu_keeper.sh is not running (start it with scripts/keepers_up.sh)"; echo "GPU_KEEPER_DOWN $(date '+%m-%d %H:%M') $NEXT $ARG" > logs/ARM_ALERT; exit 1; }
  GG_OUT=$(.venv/bin/python3 tools/guards/gpu_gate.py --launch 2>&1); GG_RC=$?
  echo "$GG_OUT" | sed 's/^/    /' | tee -a "$LOG"
  if [ "$GG_RC" != 0 ]; then
    say "REFUSE: gpu gate rc=$GG_RC -- not launching $NEXT onto a GPU that is not ours alone"
    echo "GPU_GATE_REFUSED $(date '+%m-%d %H:%M') $NEXT $ARG" > logs/ARM_ALERT
    exit 1
  fi
fi

# 3. the tree: an arm that starts dirty is stamped "not reproducible" (it did that to T54, and to T49 c11 today)
if [ -n "$(git status --porcelain | grep -v '^?? results/' || true)" ]; then
  say "WARN: the tree is dirty -- the next arms will stamp code_version 'not reproducible'"
  git status --porcelain | grep -v '^?? results/' | head -5 | sed 's/^/    /' | tee -a "$LOG"
fi

# THE FULL SUITE RUNS HERE, not on every commit (09-10, the user's decision). This is the moment the stakes are
# real: the machine is idle, nothing is serving, and an arm is about to run for two to six hours on this code. A
# red suite here costs eight minutes; a broken serving path here costs the night AND can put a wrong number in
# the paper. On every COMMIT it cost 3.4 hours across 25 commits and caught one broken test of my own.
# RLKV_GATE_SKIP_SUITE=1 is for dry-running this gate by hand to check space; the chain never sets it.
# RECURSION GUARD. tests/test_chain_gate_reclaimable.py INVOKES this gate, so without this the suite would run a
# test that runs the gate that runs the suite. The marker is exported into the suite's own environment, so any
# nested invocation -- from a test today or one written next month -- skips it instead of forking a second suite.
if [ "${RLKV_GATE_SKIP_SUITE:-0}" != 1 ] && [ "${RLKV_IN_GATE_SUITE:-0}" != 1 ]; then
  say "running the full suite before launching $NEXT (an arm is about to run for hours on this code)"
  # 10-25: the limit was 1200 s and the suite had grown to 1,163 s green (06:42); at 09:54 it cut T193's suite off at exactly 1,200 s
  # with no FAIL / ERROR line, and the refusal read as RED with "no module named". Now: a limit with room (RLKV_GATE_SUITE_TIMEOUT,
  # default 2400 s, twice the suite), a TIMED OUT refusal that says so, and the suite's whole output kept in logs/chain_gate_suite.out.
  SUITE_TIMEOUT=${RLKV_GATE_SUITE_TIMEOUT:-5400}   # 11-17: the green suite reached 2,443 s (1,657 s on 11-12); the limit keeps half again over it
  SUITE=$(cd "$(git rev-parse --show-toplevel)" && RLKV_IN_GATE_SUITE=1 timeout "$SUITE_TIMEOUT" .venv/bin/python3 -m unittest discover -s tests -p 'test_*.py' 2>&1)
  SUITE_RC=$?
  echo "$SUITE" > logs/chain_gate_suite.out
  if [ "$SUITE_RC" = 124 ]; then
    say "REFUSE: the test suite TIMED OUT after ${SUITE_TIMEOUT}s -- unfinished, not red ($(echo "$SUITE" | grep -cE '^(FAIL|ERROR):') FAIL/ERROR line(s) before the cut; the output: logs/chain_gate_suite.out)"
    echo "$SUITE" | grep -E '^(FAIL|ERROR):' | head -10 | sed 's/^/    /' | tee -a "$LOG"
    echo "CHAIN_SUITE_TIMEOUT $(date '+%m-%d %H:%M') $NEXT $ARG (after ${SUITE_TIMEOUT}s)" > logs/ARM_ALERT
    exit 1
  fi
  if [ "$SUITE_RC" != 0 ]; then
    say "REFUSE: the test suite is RED -- not launching $NEXT on code that does not pass its own tests"
    echo "$SUITE" | grep -E '^(FAIL|ERROR):' | head -10 | sed 's/^/    /' | tee -a "$LOG"
    echo "CHAIN_SUITE_RED $(date '+%m-%d %H:%M') $NEXT $ARG" > logs/ARM_ALERT
    exit 1
  fi
  say "suite green: $(echo "$SUITE" | grep -oE 'Ran [0-9]+ tests[^)]*' | tail -1)"
fi
say "GATE PASSED for $NEXT $ARG (tier ${FREE}G free + ${RECLAIM}G reclaimable = ${ROOM}G)"
exit 0
