#!/usr/bin/env python3
"""Generate scripts/t155_cotenant_phases.sh from scripts/t154_prefetch_v3.sh (T155 step b, 10-12). Every change is listed here;
tests/test_t155b_cotenant_phases.py checks the runner on the tree is exactly generate()'s output.

    tools/gen_t155_runner.py          (rewrites scripts/t155_cotenant_phases.sh)
"""
import os
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
src = open(os.path.join(REPO, "scripts", "t154_prefetch_v3.sh")).read().split("\n")
usage = next(i for i, l in enumerate(src) if l.startswith("#   usage: scripts/t154_prefetch_v3.sh"))
lines = {i + 1: l for i, l in enumerate(src)}
body = src[usage + 1:]
HEADER = '''#!/bin/bash
# T155 STEP B -- THE RULE AGAINST BOTH FIXED POLICIES ON A DRIVE WHOSE STATE CHANGES (2026-10-12; the user approved T155, "I like
# you've created the tasks t155, t156 and t157"; step a PASSED at 23:05). T155a measured a Qwen2.5 hit's load at 4,501 MB/s on a quiet
# drive and 39 MB/s beside a second writer at full speed (1,012 MB/s); recomputing wins below ~220 MB/s. So on a SHARED drive the
# faster path for the same hit flips with the drive's state, and no fixed policy is right throughout. Here the second writer is
# switched ON and OFF inside every arm (tools/cotenant_phases.sh: off for completions 0-249, on 250-499, off 500-749, on 750-999):
#
#     arm                 treatment                                                    what it isolates
#     <sfx>qn_s8b4        never-load (LMCACHE_MIN_RETRIEVE_TOKENS=8192)                right in the writer's phases, wrong in the quiet ones
#     <sfx>qa_s8b4        LMCache as shipped: always load                              right in the quiet phases, wrong in the writer's
#     <sfx>qz_s8b4        the rule (T117) + the one-chunk probe (RLKV_SCHED_PROBE_S)   follows the drive, if it reads its state at the hit
#
# Qwen2.5 on one GPU, the busy load (stoch_a), B = 4, 1,000 requests, hiloc4800, the CPU tier 24 GB, the disk tier 400 GB; the
# page cache EVICTED for the whole arm (tools/pagecache_evictor.py, T143/T150): on Qwen the page cache served most loads before.
# THE PROBE: a rule that declines every disk hit stops measuring the drive (its rate and finished-load wait are averages of
# COMPLETED loads), so after a writer phase it would stay never-load (T108's trap); with RLKV_SCHED_PROBE_S=15 a disk hit it would
# decline loads its CPU part and ONE disk chunk when its last disk sample is older than 15 s (14 MB: ~0.36 s beside the writer).
# PRE-REGISTERED (docs/notes/t155b_cotenant_phases_2026-10-12.md, before any arm ran); tools/t155_analysis.py:
#   d = mean TTFT(the rule) - min(mean TTFT(never-load), mean TTFT(always-load)). CONFIRMS if d < -300 ms in every valid session
#   (two at least); REFUTES if d >= -300 ms in every valid session; INCONCLUSIVE otherwise.
#
# Machinery is scripts/t154_prefetch_v3.sh's VERBATIM except the changes listed in tools/gen_t155_runner.py (tests/test_t155b_cotenant_phases.py
# diffs it): the model (Qwen2.5), the arms, the probe, the co-tenant driver around the client, its verification, the names.
#
#   usage: scripts/t155_cotenant_phases.sh qwen <suffix> [forward|reverse]'''.split("\n")
REPS = [
 ('PHASE=${1:?llama}; SUFFIX=${2:?suffix, e.g. p1}; ORDER=${3:-forward}', 'PHASE=${1:?qwen}; SUFFIX=${2:?suffix, e.g. c1}; ORDER=${3:-forward}'),
 ('case "$PHASE" in llama) ;; *) echo "phase must be llama (the pilot is registered on Llama-2 only)"; exit 2;; esac',
  'case "$PHASE" in qwen) ;; *) echo "phase must be qwen (T155b is registered on Qwen2.5 only)"; exit 2;; esac'),
 ('LOG=logs/t154_prefetch_v3_${SUFFIX}${PHASE:0:1}_chain.log; LOCK=logs/.t154_prefetch_v3_${SUFFIX}${PHASE:0:1}.lock',
  'LOG=logs/t155_cotenant_phases_${SUFFIX}${PHASE:0:1}_chain.log; LOCK=logs/.t155_cotenant_phases_${SUFFIX}${PHASE:0:1}.lock'),
 ('another t154 chain holds $LOCK', 'another t155 chain holds $LOCK'),
 ('''EV_PID=""
trap 'restore_profile; [ -n "$EV_PID" ] && kill "$EV_PID" 2>/dev/null; rmdir "$LOCK" 2>/dev/null' EXIT''',
  '''EV_PID=""; CT_PID=""
trap 'restore_profile; [ -n "$EV_PID" ] && kill "$EV_PID" 2>/dev/null; [ -n "$CT_PID" ] && kill -TERM "$CT_PID" 2>/dev/null; rmdir "$LOCK" 2>/dev/null' EXIT'''),
 ('PREFILL_US_L=300           # Llama-2: the rule\'s fallback before its first sample, as in T118',
  'PREFILL_US_Q=240           # Qwen2.5: the rule\'s fallback before its first sample, as in T118 / T146'),
 ('phase_llama() { MODEL=$PWD/models/llama-2-7b-hf; TP=2; KV_BYTES=17179869184; LM_DISK_GB=200; }',
  'phase_qwen()  { MODEL=Qwen/Qwen2.5-7B-Instruct;  TP=1; KV_BYTES=3758096384;  LM_DISK_GB=400; }'),
 ('MEASURE_ENV_L="RLKV_LMCACHE_GATE_BYTES=268435456 RLKV_LMCACHE_GATE_MODE=measure RLKV_LMCACHE_PREFILL_US_PER_TOKEN=$PREFILL_US_L RLKV_LMCACHE_WAIT_FINISHED=1"',
  'MEASURE_ENV_Q="RLKV_LMCACHE_GATE_BYTES=268435456 RLKV_LMCACHE_GATE_MODE=measure RLKV_LMCACHE_PREFILL_US_PER_TOKEN=$PREFILL_US_Q RLKV_LMCACHE_WAIT_FINISHED=1"'),
 ('--unit=rlkv-t154-${ARM}', '--unit=rlkv-t155-${ARM}'),
 ('  local NEED=$((TP * LM_DISK_GB + 50))', '  local NEED=$((TP * LM_DISK_GB + 50 + COTENANT_FOOT_GB))     # T155b: and the co-tenant writer\'s footprint'),
 ('  rm -f "results/prefetch_ceiling/${ARM}.json.partial.json" "logs/pagecache_evictor_${ARM}.log"',
  '  rm -f "results/prefetch_ceiling/${ARM}.json.partial.json" "logs/pagecache_evictor_${ARM}.log" "logs/ttft_feed_${ARM}.jsonl" "logs/cotenant_${ARM}.log"'),
 ('  say "$ARM engine up"',
  '''  say "$ARM engine up"
  # T155b: the co-tenant driver, started with the engine up and before the client; it reads the arm's own TTFT feed
  bash tools/cotenant_phases.sh "$PWD/logs/ttft_feed_${ARM}.jsonl" "$PWD/logs/cotenant_${ARM}.log" "$TIER_DIR/cotenant" $COTENANT_PH $COTENANT_MAX_GB &
  CT_PID=$!; say "  co-tenant driver pid $CT_PID: off 0-$((COTENANT_PH-1)), on $COTENANT_PH-$((2*COTENANT_PH-1)), off, on (completions)"'''),
 ('''  say "$ARM client exit $? (cached_kB=$(awk '/^Cached:/{print $2}' /proc/meminfo) thermal_after: $(thermal))"''',
  '''  say "$ARM client exit $? (cached_kB=$(awk '/^Cached:/{print $2}' /proc/meminfo) thermal_after: $(thermal))"
  kill -TERM "$CT_PID" 2>/dev/null; wait "$CT_PID" 2>/dev/null; CT_PID=""
  local CT_ON CT_GB; CT_ON=$(grep -c "COTENANT ON" "logs/cotenant_${ARM}.log" 2>/dev/null); CT_GB=$(cotenant_gb "logs/cotenant_${ARM}.log")
  say "  co-tenant: $CT_ON writer phase(s), ${CT_GB} GB written ($(grep -c 'STOPPED BY ITSELF' "logs/cotenant_${ARM}.log" 2>/dev/null) capped)"
  # verify by effect: the arm is the treatment only if the writer ran in both of its phases and wrote
  if [ "${CT_ON:-0}" -lt 2 ] || [ "${CT_GB:-0}" -lt 50 ]; then say "  $ARM: the co-tenant did not run as registered -- not banked"; touch "logs/.effect_fail_${ARM}"; fi'''),
 ('# RLKV_T154_CELLS names the cells', '# RLKV_T155_CELLS names the cells'),
 ('  if [ -n "${RLKV_T154_CELLS:-}" ]; then case " $RLKV_T154_CELLS " in *" ${1#$LMP} "*) ;; *) say "cell $1 skipped (RLKV_T154_CELLS=$RLKV_T154_CELLS)"; return 0;; esac; fi',
  '  if [ -n "${RLKV_T155_CELLS:-}" ]; then case " $RLKV_T155_CELLS " in *" ${1#$LMP} "*) ;; *) say "cell $1 skipped (RLKV_T155_CELLS=$RLKV_T155_CELLS)"; return 0;; esac; fi'),
 ('  case "$KIND" in N) E="$ENV_N";; Z) E="$ENV_Z";; P) E="$ENV_P";; esac', '  case "$KIND" in N) E="$ENV_N";; A) E="$ENV_A";; Z) E="$ENV_Z";; esac'),
 ('.venv/bin/python3 tools/t154_analysis.py "$LMP" >> $LOG 2>&1 || say "analysis PENDING -- tools/t154_analysis.py', '.venv/bin/python3 tools/t155_analysis.py "$LMP" >> $LOG 2>&1 || say "analysis PENDING -- tools/t155_analysis.py'),
 ('echo "=== T154 COMPLETE $PHASE $SUFFIX ($ARMS) ===" >> $LOG', 'echo "=== T155 COMPLETE $PHASE $SUFFIX ($ARMS) ===" >> $LOG'),
]
text = "\n".join(body)
for a, b in REPS:
    assert text.count(a) == 1, ("missing or repeated", a[:90], text.count(a))
    text = text.replace(a, b, 1)
out = text.split("\n")
def swap_line(prefix, new):
    idx = [i for i, l in enumerate(out) if l.startswith(prefix)]
    assert len(idx) == 1, (prefix, idx); out[idx[0]] = new
swap_line('PREFETCH_ENV="', 'PROBE_ENV="RLKV_SCHED_PROBE_S=15"                                # T155b: the one-chunk probe, every 15 s at most\n'
          'COTENANT_PH=250; COTENANT_MAX_GB=1500; COTENANT_FOOT_GB=100    # T155b: phases of 250 completions; each writer PHASE capped (10-13: 600 cut phase 1 short)')
swap_line('ENV_N="', 'ENV_N="$TIMERS_ENV $MINRET_ENV"; ENV_A="$TIMERS_ENV"; ENV_Z="$TIMERS_ENV $MEASURE_ENV_Q $RULE_ENV $PROBE_ENV"')
swap_line('LIST="', 'LIST="${LMP}qn_s8b4|4|stoch_a|hiloc4800|1000|N ${LMP}qa_s8b4|4|stoch_a|hiloc4800|1000|A ${LMP}qz_s8b4|4|stoch_a|hiloc4800|1000|Z"')
swap_line('    *lw_*)', '''    *qa_*) say "    ALWAYS-LOAD (LMCache as shipped): rule banners=$(grep -c 'SCHED RULE ACTIVE' "$SL" 2>/dev/null) (MUST be 0) probe banners=$(grep -c 'SCHED PROBE ACTIVE' "$SL" 2>/dev/null) (MUST be 0) min_retrieve_tokens=$(kconf "$SL") (MUST NOT be $K_TOKENS)";;''')
swap_line('    *lz_*)', '''    *qz_*) say "    RULE + PROBE: sched banner=$(grep -c 'SCHED RULE ACTIVE' "$SL" 2>/dev/null) (MUST be 1) probe banner=$(grep -c 'SCHED PROBE ACTIVE' "$SL" 2>/dev/null) (MUST be 1) measure banner=$(grep -c 'MEASURE MODE ACTIVE' "$SL" 2>/dev/null) (MUST be >= 1) probes=$(wstat sched_probe "$SL") decisions=$(wstat sched_decisions "$SL")";;''')
swap_line('    *ln_*)', '''    *qn_*) say "    NEVER-LOAD: min_retrieve_tokens=$(kconf "$SL") (MUST be $K_TOKENS), rule banners=$(grep -c 'SCHED RULE ACTIVE' "$SL" 2>/dev/null) (MUST be 0)";;''')
# the treatment preflight: T154's checked the prefetch's banners; T155b checks the rule, the PROBE and the never-load threshold
a = next(k for k, l in enumerate(out) if l.startswith('[ -s "data/workload/hiloc4800L/requests.jsonl" ]'))
b = next(k for k, l in enumerate(out) if l.startswith('say "T154 prefetch during the wait'))
out[a:b + 1] = [
 '[ -s "data/workload/hiloc4800/requests.jsonl" ] || { say "ABORT: data/workload/hiloc4800/requests.jsonl is missing"; exit 1; }',
 '[ -x tools/cotenant_phases.sh ] && grep -q "def writer_main" tools/cotenant_probe.py || { say "ABORT: the co-tenant driver or its writer is missing"; exit 1; }',
 '# TREATMENT PREFLIGHT (no engine, no writes). The worker env must measure finished loads and must NOT decide (measure mode); the',
 '# scheduler side must install the rule AND the probe; the rule without the probe variable must print no probe banner; the',
 "# never-load arm's threshold must be read by LMCache; the as-shipped arm's env must carry neither the rule nor a threshold.",
 'PRE_OK=1',
 '.venv/bin/python3 tools/treatment_preflight.py --lmcache --env "$MEASURE_ENV_Q $TIMERS_ENV" \\',
 '  --expect wait_fin_samples --name "${LMP} worker (measure mode must sample finished loads)" >> $LOG 2>&1 || PRE_OK=0',
 '.venv/bin/python3 tools/treatment_preflight.py --lmcache --env "$MEASURE_ENV_Q $TIMERS_ENV" \\',
 '  --expect wait_decisions --name "${LMP} worker (measure mode must NOT decide)" >> $LOG 2>&1 && PRE_OK=0',
 'BANNERS=$(env $RULE_ENV $PROBE_ENV RLKV_SCHED_KEY=preflight LMCACHE_MAX_LOCAL_CPU_SIZE=$LM_CPU_GB PYTHONPATH="$PWD/lmcache_hook" .venv_lmcache/bin/python3 -c "pass" 2>&1)',
 'SCHED_BANNER=$(echo "$BANNERS" | grep -c "SCHED RULE ACTIVE"); PROBE_BANNER=$(echo "$BANNERS" | grep -c "SCHED PROBE ACTIVE probe_s=15")',
 'NOPROBE=$(env $RULE_ENV RLKV_SCHED_KEY=preflight PYTHONPATH="$PWD/lmcache_hook" .venv_lmcache/bin/python3 -c "pass" 2>&1 | grep -c "SCHED PROBE ACTIVE")',
 'kread() { env $1 LMCACHE_LOCAL_CPU=True .venv_lmcache/bin/python -c "import logging; logging.disable(logging.CRITICAL); from lmcache.v1.config import LMCacheEngineConfig as C; print(C.from_env().min_retrieve_tokens)" 2>/dev/null | tail -1; }',
 'KSEEN=$(kread "$MINRET_ENV"); KSHIP=$(kread "$TIMERS_ENV")',
 'say "  rule banner $SCHED_BANNER (want >= 1), probe banner $PROBE_BANNER (want >= 1), probe banner without its variable $NOPROBE (want 0), min_retrieve_tokens under the K env $KSEEN (want $K_TOKENS), as shipped $KSHIP (want below $K_TOKENS)"',
 '[ "${SCHED_BANNER:-0}" -ge 1 ] || PRE_OK=0',
 '[ "${PROBE_BANNER:-0}" -ge 1 ] || { say "  the probe banner is absent under the rule env (want >= 1)"; PRE_OK=0; }',
 '[ "${NOPROBE:-0}" = 0 ] || PRE_OK=0',
 '[ "$KSEEN" = "$K_TOKENS" ] || PRE_OK=0',
 '[ -n "$KSHIP" ] && [ "$KSHIP" -lt "$K_TOKENS" ] || PRE_OK=0',
 '[ "$PRE_OK" = 1 ] || { say "ABORT: the treatment preflight FAILED -- an arm would run under an env that does not do what its name says"; exit 1; }',
 'say "treatment preflight PASSED"',
 'say "T155b the rule against both fixed policies on a drive whose state changes | phase=$PHASE order=$ORDER | never-load / LMCache as shipped / the rule + the probe; the busy load, B=4; disk ON, timers ON, the page cache evicted, a co-tenant writer at full speed on completions $COTENANT_PH-$((2*COTENANT_PH-1)) and $((3*COTENANT_PH))-$((4*COTENANT_PH-1)); CPU tier $LM_CPU_GB GB"',
]
# the GB-written helper, defined before lm_arm
i = next(k for k, l in enumerate(out) if l.startswith("lm_arm() {"))
out.insert(i, '''cotenant_gb() { awk '/^DONE /{s += $2} END {printf "%d", s / 1e9}' "$1" 2>/dev/null || echo 0; }   # T155b: the writer's bytes, summed over its starts''')
TEXT = "\n".join(HEADER + out)


def generate():
    return TEXT


if __name__ == "__main__":
    with open(os.path.join(REPO, "scripts", "t155_cotenant_phases.sh"), "w") as fh:
        fh.write(generate())
    print("wrote scripts/t155_cotenant_phases.sh")
