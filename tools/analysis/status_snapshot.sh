#!/bin/bash
# One-screen status for the hourly report (09-04): which runner/arm is live and how far, what banked in the last hours,
# the watchers and keepers, the tier drive's temperature/wear/free space, and any alert. Split literals throughout: this
# file must never carry the engine's two-word name or the client's name, so a pgrep -f can never match itself.
cd "$(dirname "$0")/../.." || exit 1
V='vllm '; B='bench_cl'; W='chain_ne'
echo "== $(date '+%a %H:%M') =="
pgrep -af 'bash (scripts/t[0-9]|experiments/[a-z0-9_]+/run_)' | grep -oE '(scripts/t[0-9a-z_]+|experiments/[a-z0-9_]+/run_[a-z0-9_]+)\.sh( [a-z0-9]+)*' | sort -u | while read -r r; do echo "runner: $r"; done
S=$(ls -t logs/serve_*.log 2>/dev/null | head -1)
if pgrep -f "${V}serve" >/dev/null 2>&1; then
  A=$(basename "$S" .log | sed -E 's/^serve_(standard_lru|lmcache)_//'); N=$(grep -c '200 OK' "$S" 2>/dev/null)
  T0=$(stat -c %Y "$S" 2>/dev/null); AGE=$(( ( $(date +%s) - $(grep -m1 -oE '^[0-9]{2}:[0-9]{2}:[0-9]{2}' /dev/null 2>/dev/null; date -r "$S" +%s) ) / 60 ))
  echo "engine: arm=$A requests_done=$N log_idle_min=$AGE"
  grep -oE 'RLKV-LMCACHE gate stats: .*' "$S" 2>/dev/null | tail -1 | cut -c1-160
  grep -oE 'RLKV-SSD tier=.*' "$S" 2>/dev/null | tail -1 | grep -oE '(store_failed|loads|fetch_gate_deferred|fetch_gate_cap_bytes|wait_decisions|wait_defer|wait_fetch|wait_cold_fetch|wait_prefill_us_per_token|wait_svc_mbps)=[0-9]+' | tr '\n' ' '; echo
else echo "engine: none (cool-down / preflight / between arms)"; fi
for L in $(ls -t logs/t*_chain.log 2>/dev/null | head -2); do echo "-- $L"; grep -E 'START|BANKED|ABORT|GAVE UP|VOID|COMPLETE|FAILED|did NOT bank|STALLED' "$L" | tail -3 | cut -c1-140; done
echo "banked (last 12 h): $(find results/prefetch_ceiling -maxdepth 1 -name '*.json' ! -name '*.partial.json' -mmin -720 -printf '%f ' 2>/dev/null)"
echo "waiters: $(pgrep -af "${W}xt.sh" | awk '{printf "%s(%s) ", $(NF-1), $NF}')"
echo "keepers: $(for k in profile_keeper trim_keeper write_budget_keeper nvme_temp_sampler host_state_sampler effect_keeper drive_keeper; do pgrep -f "$k" >/dev/null && printf '%s ' "$k" || printf 'MISSING:%s ' "$k"; done)"
eval "$(bash tools/drive/tier_ident.sh /mnt/tier/ssd_tier 2>/dev/null | grep -E '^TIER_(DEVICE|DRIVE)=')"   # 12-16: the drive the tier is on now
D=$(sudo -n /usr/sbin/nvme smart-log "${TIER_DEVICE:-/dev/none}" 2>/dev/null); echo "${TIER_DRIVE:-tier drive}: temp $(grep -oE 'temperature\s*:\s*[0-9]+' <<<"$D" | grep -oE '[0-9]+$') C, wear $(grep -oE 'percentage_used\s*:\s*[0-9]+' <<<"$D" | grep -oE '[0-9]+$')%, T1 $(grep -oE 'T1 Total Time\s*:\s*[0-9]+' <<<"$D" | grep -oE '[0-9]+$'), free $(df -BG --output=avail /mnt/tier | tail -1 | tr -dc 0-9)G"
# DRAIN CHECK (user 09-08 01:30: "we should always check this in the future"). The Kingston collapse hid for three days
# because nobody read the SLOPE of the per-arm wait. Now every hourly report carries it, scoped to the live drive.
.venv/bin/python3 tools/drive/drain_check.py --quiet 2>/dev/null || true
# QUEUE DRIFT (09-08): the status column is hand-maintained and goes stale exactly when things move fastest.
# Report where it disagrees with the logs; never rewrite it here -- confident wrong text is worse than stale text.
.venv/bin/python3 tools/analysis/derive_status.py --quiet 2>/dev/null || true
# GPU (09-08): persistence_mode resets to Disabled on every boot, and with it off seven engine starts in seven
# failed in cudagraph capture. Surface it hourly so a reboot cannot silently reintroduce that.
.venv/bin/python3 tools/run/gpu_preflight.py 2>/dev/null | grep -E "WARN|FAIL" | sed "s/^/gpu: /" || true
[ -f logs/ARM_ALERT ] && echo "ALERT: $(cat logs/ARM_ALERT)"
pgrep -f "${B}ient.py" >/dev/null 2>&1 && ! pgrep -f "${V}serve" >/dev/null 2>&1 && echo "ALERT: orphaned client without an engine"
exit 0
