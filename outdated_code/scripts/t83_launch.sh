#!/bin/bash
# T83 LAUNCHER — replicate T80's pair in a second session, ONLY if the first session earned it (2026-09-11).
#
# A positive RL result from one session is a talking point; from two it is a claim. This runs the same pair under
# suffix p2 iff T80's own verdict was a PASS (either form) or the REGISTERED NULL. On FAIL CONDITION MET, or with no
# verdict at all (T80 never ran, or aborted), it writes the NOT RUN marker into the p2 chain log so the next waiter
# proceeds, and starts nothing. No merge: branch t80 landed at T72's marker, and this checks the learner is in the
# file the engine imports before trusting that.
# LITERALS, not $1/$2: tests/test_chain_log_paths.py evaluates this derivation with the argv the exec line carries.
MODEL=llama; SUFFIX=p2
SFX="_${MODEL}_${SUFFIX}"
LOG=logs/t80_online_policy${SFX}_chain.log
say() { echo "$(date +%H:%M:%S) [launch] $*" >> "$LOG"; }
: > "$LOG"
cd "$(dirname "$0")/.." || exit 1
V='vllm '   # split literal: this file must not read as an engine to any pgrep in the tree
P1=logs/t80_online_policy_llama_p1_chain.log
VERD=$(grep -o "VERDICT: [A-Z ,]*" "$P1" 2>/dev/null | tail -1)
say "T80 p1 verdict line: ${VERD:-<none>}"
case "$VERD" in
  *"PASS"*|*"REGISTERED NULL"*) say "T80 p1 earned a replication ($VERD); running the pair again as p2";;
  *"FAIL CONDITION MET"*) say "T80 p1 FAILED; a replication would only replicate the loss"; echo "=== T80 NOT RUN: replication skipped -- p1 verdict was FAIL ===" >> "$LOG"; exit 0;;
  *) say "no T80 p1 verdict found (never ran, or aborted); nothing to replicate"; echo "=== T80 NOT RUN: replication skipped -- no p1 verdict ===" >> "$LOG"; exit 0;;
esac
if pgrep -f "${V}serve" >/dev/null 2>&1; then
  say "ABORT: an engine is still alive"; echo "=== T80 NOT RUN: replication skipped -- an engine was alive ===" >> "$LOG"; exit 0
fi
if ! grep -q 'online_policy_state' bounded_fs_tier.py; then
  say "ABORT: the learner is not in bounded_fs_tier.py (branch t80 never merged?)"; echo "=== T80 NOT RUN: replication skipped -- learner absent ===" >> "$LOG"; exit 0
fi
say "verified: the learner is in the serving path; starting the p2 pair"
exec bash scripts/t80_online_policy.sh llama p2
