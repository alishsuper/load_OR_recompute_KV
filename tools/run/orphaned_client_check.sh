#!/bin/bash
# ORPHANED-CLIENT DETECTOR — engine dead, client still hanging.
#
# THE FAILURE, TWICE. 08-25 03:30: lm_disk's EngineCore died mid-run; the chain script and
# bench_client both stayed alive, so every guard reported health while the arm produced
# nothing for 9 minutes. 08-26 23:50: belady_rec_v8b's Worker_TP0 died (exit code None)
# 11 minutes in; bench_client hung for 8 more minutes with no engine to talk to, and the
# run only ended because a human looked.
#
# WHY THE EXISTING GUARDS MISS IT. arm_health's STALLED check needs a partial file that
# stops growing for STALL_N polls (8 minutes) before it fires. chain_watchdog needs the
# WHOLE chain down. NEVER_READY only covers engines that never started. None of them names
# the actual condition: a client talking to nothing.
#
# WHY IT MATCHES ON /proc/<pid>/comm AND NOT ON pgrep -f ALONE. The first version of this
# script used `pgrep -f bench_client.py` and immediately flagged the shell that was running
# the check, because that shell's own command line contained the string. Any monitoring
# command, grep, or editor session mentioning the filename would have produced a false
# alarm — and a guard that cries wolf on routine commands gets ignored, which is worse than
# no guard. So a process counts only if it is a real interpreter (comm starts with python)
# whose argv actually invokes the target.
#
# Usage:  orphaned_client_check.sh          prints OK or ALERT <reason>; exit 0/1
set -u

# Count processes whose ARGV matches $1 AND whose comm is a python interpreter.
count_real() {
  local pat=$1 n=0 p comm
  for p in $(pgrep -f "$pat" 2>/dev/null); do
    [ -r "/proc/$p/comm" ] || continue
    comm=$(cat "/proc/$p/comm" 2>/dev/null)
    # comm values observed in production, and why each is needed:
    #   python3  bench_client.py, and vLLM worker/engine children
    #   vllm     the API server -- python names the process from .venv/bin/vllm, LOWERCASE.
    #            Missing this was a live FALSE POSITIVE at 08-27 00:20: the guard reported
    #            "no engine" while both GPUs sat at 100% with 23.7 GB each, because the
    #            first version only accepted python* and VLLM*.
    #   VLLM::*  EngineCore and Worker_TP, which set their own names.
    case "$comm" in python*|vllm*|VLLM*) n=$((n+1)) ;; esac
  done
  echo "$n"
}

ENGINE=$(count_real 'vllm serve')
CLIENT=$(count_real 'bench_client\.py')

if [ "$CLIENT" -gt 0 ] && [ "$ENGINE" = "0" ]; then
  echo "ALERT orphaned client: ${CLIENT} bench_client alive with NO engine (08-25 03:30 / 08-26 23:50 pattern), engine=${ENGINE} client=${CLIENT}"
  exit 1
fi
echo "OK engine=${ENGINE} client=${CLIENT}"
exit 0
