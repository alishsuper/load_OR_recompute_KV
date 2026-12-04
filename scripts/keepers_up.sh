#!/bin/bash
# KEEPERS AND SAMPLERS UP — the companion to guards_up.sh, written 08-31 20:35 after a cold boot left all
# five silently absent for 4 hours: the bring-up used `pgrep -f tools/X || start`, and pgrep matched its OWN
# backgrounded subshell (the command line contains the pattern), so every start was skipped while the check
# reported success. Two rules encoded here:
#   1. detection is ANCHORED to the process's own argv ('^bash tools/x.sh'), never a bare substring;
#   2. the report is VERIFIED BY EFFECT -- each sampler's output file must have been written in the last
#      120 s -- because a live pid that is not writing is the failure mode that matters.
# Idempotent; safe from an @reboot cron entry and from any session.
cd "$(dirname "$0")/.."
start() {  # start "<anchored pattern>" cmd...
  local pat=$1; shift
  pgrep -f "$pat" > /dev/null || { setsid nohup "$@" > /dev/null 2>&1 < /dev/null & }
}
start '^bash tools/guards/profile_keeper\.sh'    bash tools/guards/profile_keeper.sh performance 30
start '^bash tools/guards/trim_keeper\.sh'       bash tools/guards/trim_keeper.sh 1800 / logs/trim_keeper.log
start '^bash tools/run/host_state_sampler\.sh' bash tools/run/host_state_sampler.sh 10 logs/host_state.csv
start '^bash tools/drive/nvme_temp_sampler\.sh'  bash tools/drive/nvme_temp_sampler.sh 5 logs/nvme_temp.csv
start '^bash tools/run/gpu_mem_trace\.sh'      bash tools/run/gpu_mem_trace.sh logs/gpu_mem.csv 1
start '^bash tools/guards/write_budget_keeper\.sh' bash tools/guards/write_budget_keeper.sh 300 logs/write_budget.csv
# 09-09: these two were the ONLY watchers that did not come back after the 09-08 23:50 reboot, because
# nothing armed them -- they had always been started by hand per run. The reboot was the first time that
# mattered: the effect gate's out-of-runner safety net and the failed-attempt log archiver were both absent
# for the first session afterwards, and nobody would have known until an arm failed with its evidence
# already overwritten. serve_log_archiver is still load-bearing: its 'real fix' -- one line in
# run_baseline.sh so each attempt writes its own log -- has never landed, so retries still overwrite the
# previous attempt's serve log (T58 attempt 2, 09-08, lost before it could be classified).
start '^bash tools/guards/effect_keeper\.sh'      bash tools/guards/effect_keeper.sh
start '^bash tools/run/serve_log_archiver\.sh' bash tools/run/serve_log_archiver.sh 60
# 09-14 (T105): the drive keeper samples the tier device's await every 30 s and aborts an arm whose trailing await
# doubles past 400 ms (or passes 1 s) -- the collapse both tier drives showed with clean counters. The launch gate
# refuses to start an engine unless this is running.
start '^bash tools/guards/drive_keeper\.sh'       bash tools/guards/drive_keeper.sh 30 logs/tier_await.csv
# 09-19: the GPU keeper. The box is not exclusively ours -- a lingering user session rebuilds a Gradio face-swap
# app at every boot, on 0.0.0.0 with no auth and lazy-loaded models, so a stranger opening the page allocates GPU
# mid-arm with no login and no trace. tools/guards/gpu_gate.py --arm judges ownership (never memory: our own engine holds
# 23.7 GB and that IS the arm) and the keeper voids the arm BY SUBSTRATE. The launch gate refuses while this is down.
start '^bash tools/guards/gpu_keeper\.sh'        bash tools/guards/gpu_keeper.sh 30
# 09-22: an arm that starts while anything is uncommitted is stamped not reproducible; this commits a banked arm
# file inside the cool-down, and stands down the moment anything else in the tree is dirty.
start '^bash tools/guards/arm_file_keeper\.sh'   bash tools/guards/arm_file_keeper.sh 60
# 09-22 (T120): the drive's own counters, archived by SERIAL every 6 h. Replacing the tier drive needs a TREND shown to the
# advisor, and before today the project held one SMART reading in its whole history -- a single file from 08-27. Anything that
# rotates (sysstat keeps seven days, and its rotation refused a launch on 09-22) is not evidence.
start '^bash tools/drive/smart_archiver\.sh'    bash tools/drive/smart_archiver.sh 21600
sudo -n powerprofilesctl set performance 2>/dev/null
sleep 15
NOW=$(date +%s); RC=0
# file:max_age_s -- write_budget.csv samples every 300 s, so it gets its own bound
for spec in logs/host_state.csv:120 logs/nvme_temp.csv:120 logs/gpu_mem.csv:120 logs/write_budget.csv:400 logs/tier_await.csv:120; do
  f=${spec%:*}; MAX=${spec##*:}
  AGE=$(( NOW - $(stat -c %Y "$f" 2>/dev/null || echo 0) ))
  if [ "$AGE" -gt "$MAX" ]; then echo "STALE: $f last written ${AGE}s ago (max ${MAX}s) — sampler not writing"; RC=1
  else echo "ok: $f written ${AGE}s ago"; fi
done
echo "profile: $(powerprofilesctl get 2>/dev/null) epp=$(cat /sys/devices/system/cpu/cpu0/cpufreq/energy_performance_preference 2>/dev/null)"
echo "keepers: profile=$(pgrep -cf '^bash tools/guards/profile_keeper\.sh') trim=$(pgrep -cf '^bash tools/guards/trim_keeper\.sh') write_budget=$(pgrep -cf '^bash tools/guards/write_budget_keeper\.sh') effect=$(pgrep -cf '^bash tools/guards/effect_keeper\.sh') archiver=$(pgrep -cf '^bash tools/run/serve_log_archiver\.sh') drive=$(pgrep -cf '^bash tools/guards/drive_keeper\.sh') gpu=$(pgrep -cf '^bash tools/guards/gpu_keeper\.sh') arm_file=$(pgrep -cf '^bash tools/guards/arm_file_keeper\.sh') smart=$(pgrep -cf '^bash tools/drive/smart_archiver\.sh')"
# 09-22: this line passed a hard-coded 10 TB, the budget T32 REPLACED on 09-02 with 90 (set from the ~69 TB/day we
# actually sustain back-to-back; 10 sits below the cost of a single pair). So the status line printed "OVER" on a
# healthy night while the live keeper, which uses its own default, was quiet -- the "monitor that shouts during every
# arm" failure the keeper's own header warns about. Let the keeper's default speak.
bash tools/guards/write_budget_keeper.sh --check logs/write_budget.csv ${RLKV_WRITE_BUDGET_TB:+"$RLKV_WRITE_BUDGET_TB"} | sed 's/^/write budget: /'
exit $RC
