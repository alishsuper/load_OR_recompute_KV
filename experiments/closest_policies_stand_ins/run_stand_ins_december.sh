#!/bin/bash
# T293 -- STAND-INS FOR THE TWO CLOSEST POLICIES, IN THE DECEMBER SETTING, LLAMA-3.1-8B (built 2026-12-31, not started: held by
# logs/T293_GO). The two closest works (WicketKV, Cascade v2) have no public code. Replayed on the saved logs, a Cascade-style
# policy makes the choices of "always load + prefetch" (arm h) and a WicketKV-style policy with a tight TTFT target is close to
# "load or recompute + prefetch without checks" (arm q). Both arms ran in November only (the other job WROTE to the SSD). In the
# December setting (the T500, the other SSD job READS with 128 threads) neither has a run, and the 12-25 session showed one
# condition, both other jobs busy, where always load leads both decisions by 2.3 to 3.5 s a request at up to 16 clients. The
# question here: do the two stand-ins lead both decisions in the December setting, over the run or where both jobs are busy?
# T290's runner (the sweep over the number of clients) at its 16-client level UNCHANGED -- its header below -- with these NAMED
# changes only:
#   (T293-1) THE LEVEL IS FIXED AT 16 CLIENTS (data/sched/stoch_a_w16.json, the arm tag _s16b4): three arguments, a fourth is
#            refused. The offered load is declared as in T290 (logs/.offered_load_<arm>: peak=16 slots=4; nothing changes at 16).
#   (T293-2) THREE arms in this order: s both decisions (T290's s, its env untouched: the SAME-DAY CONTROL), h always load +
#            prefetch (T256's h: every hit loaded at admission, the plain prefetch at arrival, pinned share 0.5), q load or
#            recompute + prefetch without checks (T240's q: x + the plain prefetch; with x's quiet-drive pricing and no probe on a
#            busy drive, as in T262). The donor already builds ENV_H and ENV_Q with the December switches; its arm list did not
#            run them. Arm files lm_<suffix>v{s,h,q}_s16b4. Never load, always load and the offline estimate are NOT re-run: they
#            are read from the 12-25 session of the same setting (lm_k16), and s shows how far the two days differ.
#   (T293-3) the preflight proves the switches of the three arms on their FINAL envs (the loop runs over S H Q): the fast split on
#            all three; the quiet-drive pricing and no probe on a busy drive on s and q, not on h; the quiet-drive pay on s alone;
#            the throughput rule (decision 2) on s alone; the plain prefetch at arrival on h and q, with "pinned at most 2.0 GB of
#            the 4 GB tier"; load-every-hit on h alone.
#   (T293-4) verify by effect, per arm: t293_arm_check (the banners of the arm's kind in its serve log, and none of another
#            kind's) at every check point of the run and at its end, beside tools/guards/effect_gate.py (which reads the pinned
#            coin of h and the prefetch of all three by their banners) and the other jobs against T290's schedule (unchanged).
#   (T293-5) names: session lm_si1 (forward: s h q); chain log logs/t293_stand_ins_<suffix>llama31_chain.log; HOLD file
#            logs/T293_HOLD; the reader tools/analysis/analyze_stand_ins_december.py; the per-arm end lines add q's.
# REGISTERED in docs/notes/closest_policies_stand_ins_2026-12-31.md. HELD: experiments/closest_policies_stand_ins/launch_stand_ins_december.sh (logs/T293_GO).
#
# ---- T290's header:
# T290 -- THE SWEEP OVER THE NUMBER OF CLIENTS, LLAMA-3.1-8B (built 2026-12-23, not started: held by logs/T290_GO). The latest
# changing-load run (T276's arm s on the T500, sessions lm_cn1 / lm_cn2: hiloc4800T3L, 2,000 requests, ten co-tenant phases
# q s c b q c s q b q, B = 4, TP 2, CPU tier 4 GB a rank) repeated at other numbers of clients, to see what the two decisions do when
# the wait in the queue is short. Every run so far offered up to 16 clients (data/sched/stoch_a_w16.json: requests wait about 17 s).
# T276's runner UNCHANGED -- its header below -- with these NAMED changes only:
#   (T290-1) A LEVEL, the fourth argument: 4, 8, 16 or 32 clients at most. It selects the arrival schedule data/sched/stoch_a_w<level>.json
#            (the same generator, seed, segments and pauses as stoch_a_w16; only the clients a segment allows differ: <level> in a
#            burst, half in a mid segment, an eighth -- at least 1 -- in a drain) and the arm's load tag _s<level>b4.
#   (T290-2) FIVE arms in this order: s both decisions (ours; T276's s), x load or recompute only (ours; T269's x), e the offline
#            estimate (T262's e), a always load (LMCache as shipped; T262's a), n never load (T262's n). Each env is the donor's
#            line, untouched. T276's arms u and w are not run (their env lines stay, unused); RLKV_T276_ARMS is gone.
#   (T290-3) THE T500 WITH THE READING JOB IS THE SETTING, not passed in: the quiet drive's read rate 2,733 MB/s for decision 1's
#            quiet-drive pricing AND for the estimate's constants (243 us a token / 2,733 MB/s: the last line of lm_qt1vx's chain
#            log, tools/analysis/analyze_heavy_writer_second_ssd.py --offc), the busy threshold 5 ms a read, the SSD-busy job 128
#            reading threads (RLKV_COTENANT_SSD_JOB=reads, exported here). These are lm_cn1 / lm_cn2's values. Another value from
#            the environment is refused. n, a and e have NOT run in this setting before (see the registration).
#   (T290-4) the preflight proves the switches of the five arms by their banners (T262's wants: none on n a, the fast split on e,
#            the fast split + the quiet-drive pricing + no probe on a busy drive on x s, the quiet-drive pay on s alone) and that
#            no arm carries T276's CPU-live banners.
#   (T290-5) LEVEL-AWARE CHECKS. The preload is asked for a request only when it will wait: every running slot taken (B = 4) or a
#            request ahead of it (lmcache_hook/rlkv_prefetch.py will_wait). With at most 4 clients for 4 slots an arrival finds a
#            free slot, so arm s asks for almost no preload BY CONSTRUCTION (lm_cn1vs / lm_cn2vs, the 2-client stretches: a lookup
#            at arrival for 3 and 4 of 90 requests). The effect gate's and the arm verdict's five preload checks ("looked up at
#            arrival", "promoted disk chunks", "admitted with a CPU-resident hit", "fit each hit to its predicted wait", "the full
#            promotion rate is measured") would end such an arm at 300 requests for a treatment that has nothing to act on. The
#            runner therefore DECLARES the offered load before each engine (logs/.offered_load_<arm>: peak=<level> slots=<B>), and
#            tools/guards/effect_gate.py / tools/analysis/arm_verdict.py read a zero in those five as a NOTE only when (a) the
#            declared peak does not exceed the slots AND (b) the arm's own counters agree: the arrival hook counted arrivals and
#            at most a tenth of them were sent a lookup. At 8, 16 and 32 clients nothing changes. Every other check is the donor's.
#   (T290-6) names: sessions lm_k08, lm_k04, lm_k32 (one a level, forward), lm_k16 kept free for the 16-client level; chain log
#            logs/t290_client_sweep_<suffix>llama31_chain.log; HOLD file logs/T290_HOLD; the reader
#            tools/analysis/analyze_client_count_sweep.py; the per-arm end lines follow the level's load tag and add the arrivals
#            that found a free slot.
# PRE-REGISTERED in docs/notes/client_count_sweep_2026-12-23.md. HELD: experiments/client_count_sweep/launch_client_count_sweep.sh (logs/T290_GO).
#
# ---- T276's header:
# T276 -- STEP 21: THE CPU TIER'S RATE MEASURED LIVE, LLAMA-3.1-8B (built 2026-12-03; the user, 11-30: "measure the CPU and PCIe
# rates live"; 12-03: "keep going with step 21 and 28"). T269's runner (slide 56's Llama setting: hiloc4800T3L, 2,000 requests, ten
# co-tenant phases q s c b q c s q b q, B = 4, TP 2, CPU tier 4 GB a rank) UNCHANGED -- its header below -- with these NAMED changes only:
#   (T276-1) TWO arms in this order: s exactly as slide 56's s (T269's s), and u = s + RLKV_SCHED_CPU_LIVE=1: rlkv_fused_copy times
#            every load from CPU memory to the GPU (batched_to_gpu: the queueing on the CPU, then the load stream's wait), the worker
#            turns each into a tier-C rate sample published as r_c_bps, decision 1 prices the CPU part at it (no faster than the link)
#            and charges the SSD part its CPU-to-GPU stage too. The fused-copy fix (RLKV_FUSED_COPY_FIX=1) is on in both, as in every arm.
#   (T276-2) the preflight proves the two new banners ("RLKV: SCHED CPU LIVE ACTIVE", "RLKV H2D TIMER ACTIVE") on u and their
#            ABSENCE on s, beside T260/T261/T267's banners on both.
#   (T276-3) names: sessions lm_cl1 (forward), lm_cl2 (reverse); chain log logs/t276_cpu_live_<suffix>llama31_chain.log; HOLD file
#            logs/T276_HOLD; the reader tools/analysis/analyze_cpu_tier_rate_live.py; per-arm end checks add u's counters (RLKV-H2D lines, rC on RLKV-DEC).
# PRE-REGISTERED in docs/notes/cpu_tier_rate_live_2026-12-03.md. HELD: experiments/cpu_tier_rate_live/launch_cpu_tier_rate_live.sh (logs/T276_GO).
#
# ---- T269's header:
# T269 -- DF: THE DYNAMIC RUN WITH THE FIX, the decision-1 arms again, LLAMA-3.1-8B (2026-11-18; built before T267's result; started
# only if T267 reads G1 HELPS and G2 NO COST with every check passed -- the user, 11-18: "yes, proceed that way"). T266's runner,
# setting, schedule and checks UNCHANGED (experiments/ttft_under_changing_load/run_changing_load_three_models.sh, its header below) -- with these NAMED changes only:
#   (T269-1) FOUR arms in this order: s decision 1 + decision 2's rate variant, x decision 1, q decision 1 + the plain preload -- each
#            WITH RLKV_SCHED_DEVQ_NOPROBE=1 (T267's fix: no probe while the drive flag reads busy, the busy spell's rate held) -- and
#            n always recompute, the control that ties these sessions to T266's (its code is untouched by the fix).
#   (T269-2) the preflight proves the fix's banner on s x q and its absence on n.
#   (T269-3) Llama-3.1-8B only; sessions lm_dx1 (forward), lm_dx2 (reverse); the reader is tools/analysis/analyze_changing_load_our_arms_llama31.py.
# PRE-REGISTERED in docs/notes/changing_load_our_arms_llama31_2026-11-18.md. HELD: experiments/ttft_under_changing_load/launch_changing_load_our_arms_llama31.sh (logs/T269_GO).
#
# ---- T262's header:
# T262 -- DR: ONE RUN WHOSE LOAD CHANGES, THREE MODELS (step 15; built 2026-11-16 night, NOT QUEUED: the user, "we can still build
# step 15 but don't queue it yet"). T263's runner (the pilot on Llama-3.1-8B) UNCHANGED in setting, schedule, arms, switches and checks
# (below, its own header) -- with these NAMED changes only:
#   (T262-1) the model is a phase: llama31 (as T263), qwen3 (Qwen3-8B: T244's phase line, workload hiloc4800, arm letter w) and mistral
#            (Mistral-7B-Instruct-v0.3: T246's phase line, workload hiloc4800MiL, the HF tokenizer, arm letter m);
#   (T262-2) the per-model constants, as each model's offline-estimate arm RAN in the heavy-writer sessions (T225's rule: the medians
#            of p and R_S over the quiet part of a decision-1 arm): llama31 243 us / 2,198 MB/s (T245 c3), qwen3 267 / 1,376 (T245 d3),
#            mistral 267 / 2,182 (T246 f3 k3 m3). The quiet drive's rate of T260 B / T261 is the same R_S a model
#            (RLKV_SCHED_DEVQ_RS_MBPS). CORRECTED 11-17: the 11-16 draft carried qwen3 286 / 291 (T229's earlier fit, under which a
#            quiet drive prices every load as not paying) and mistral 243 / 2,198. THESE ARE THE CRUCIAL'S: on another SSD they are
#            measured first (RLKV_T262_OFF_C / RLKV_T262_DEVQ_RS override them).
#   (T262-3) SPLIT PER MODEL (the user, 11-17: "we should separate step 15 per model. planning such a long run might be not that
#            good"): T262 = Qwen3-8B (experiments/ttft_under_changing_load/launch_changing_load_qwen3.sh, sessions dn4 dn5 dn6), T265 = Mistral-7B (experiments/ttft_under_changing_load/launch_changing_load_mistral.sh,
#            dn7 dn8 dn9); Llama-3.1-8B = T266 (experiments/ttft_under_changing_load/launch_changing_load_llama31.sh, dw1 dw2 dw3). T263 (the pilot, the capped writer) is read apart.
#   (T262-4) THE WRITER WRITES FOR THE WHOLE BUSY PHASE (11-17, after T263's deep dive; the user: "just run an experiment that is
#            correct"). In T263 a writer start stopped at 430 GB: a slow arm's phase outlasted it (always load + preload: the cap at
#            completion 1264 of phase 1200-1399), so slow arms spent part of every "SSD busy" phase beside a QUIET drive and entered
#            the next phase with it already quiet, while fast arms met the writer to the phase's last request and its flush after.
#            Here COTENANT_MAX_GB=10000 (never reached): every arm serves each busy phase's 200 requests beside a writing drive, and
#            every arm's writer is stopped at the phase's end. The reader refuses an arm whose writer stopped by itself.
# REGISTERED in docs/notes/changing_load_three_models_2026-11-17.md and docs/notes/changing_load_llama31_2026-11-17.md. HELD, NOT QUEUED: experiments/ttft_under_changing_load/launch_changing_load_qwen3.sh, experiments/ttft_under_changing_load/launch_changing_load_mistral.sh.
#
# ---- T263's header:
# T263 -- DY: ONE RUN WHOSE LOAD CHANGES, a pilot, LLAMA-3.1-8B (2026-11-16; Prof. Du, 11-16: "in reality they are going to be up and
# down"; the user: "maybe we can try dynamic run for one model" -- "let's try 2000 first"). T261's runner, model, workload, tiers and
# switches UNCHANGED (below, its own header and T260's, T256's) -- with these NAMED changes only:
#   (T263-1) 2,000 requests an arm; the other jobs follow a SCHEDULE of ten phases of 200 completions (tools/cotenants/cotenant_schedule.sh):
#            q s c b q c s q b q -- q quiet, s the SSD busy (T241's writer, not paced, up to 430 GB a start), c the CPU busy (T256's
#            job, 44 workers), b both. The writer's 100 GB footprint is kept free (COTENANT_FOOT_GB=100, as T241).
#   (T263-2) SEVEN arms in this order (slide 43's policies without the drive-gate decision 2; the user, 11-16): s decision 1 +
#            decision 2's rate variant (every fix of T260 / T261), h always load + preload (CachedAttention-style), x decision 1 and
#            q decision 1 + the plain preload (T260's fixes), e the offline estimate, a always load, n always recompute. Session lm_d1.
#   (T263-3) verify by effect: tools/analysis/analyze_changing_load_pilot.py --effect ARM (the driver followed the schedule: 4 writer starts, 3 CPU-job
#            starts, the CPU >= 85 % busy while its job ran, the writer wrote in every s / b phase); T256's two-start check is not run.
# PRE-REGISTERED in docs/notes/changing_load_pilot_2026-11-16.md. HELD: scripts/gated_t263_launch.sh (logs/T263_GO).
#
# ---- T261's header:
# T261 -- BC3: THE BUSY CPU AGAIN, WITH DECISION 2'S PAY TEST FIXED, LLAMA-3.1-8B (2026-11-16; the user: "let's fix it asap, we can hold
# off other tasks until we get a good correct results on busy CPU"). T260's runner, setting and checks UNCHANGED (below, its own header)
# with these NAMED changes only:
#   (T261-1) FOUR arms a h x s (T260's without n and e: their code is untouched by T261, and T260 measured them today), session lm_b3;
#   (T261-2) arm s adds RLKV_PREFETCH_RR_DEVQ=1 (lmcache_hook/rlkv_prefetch.py, T261, tests/test_prefetch_quiet_drive_pay.py): with the
#            scheduler's drive flag quiet, the rate rule's PAY test prices a preload at the quiet drive's rate; fit and headroom keep D;
#   (T261-3) the preflight proves the new banner on s alone.
# PRE-REGISTERED in docs/notes/quiet_drive_pay_2026-11-16.md. HELD: scripts/gated_t261_launch.sh (logs/T261_GO).
#
# ---- T260's header:
# T260 -- BC2: THE BUSY CPU AGAIN, WITH THE CPU FIX, LLAMA-3.1-8B (2026-11-16; the user: "we must reach the best results for decision 1
# + decision 2 for slide 43 (rate variant) please make some cpu fix and re-run it after kingston task"). T256's runner, setting and
# checks UNCHANGED (below, its own header) -- with these NAMED changes only:
#   (T260-1) SIX arms n a h e x s (T256's eight without q and j; the rate variant is decision 2 here), session names unused (lm_b2);
#   (T260-2) THE FIX, two switches in lmcache_hook/rlkv_sched_rule.py (T260, tests/test_sched_rule_cpu_fix.py):
#       (A) RLKV_SCHED_FAST_SPLIT=1 on EVERY arm that runs the scheduler hook (e, h, x, s): the same decisions at a fraction of the
#           hook's own cost (T256: a median 21-25 ms a decision on the busy requests, h paying it as much as x and s);
#       (B) RLKV_SCHED_DEVQ=1 on DECISION 1's arms only (x, s): while the drive's own read latency (/proc/diskstats, the tier's
#           device) stays below 5 ms a read, the SSD part is priced no worse than the quiet drive (>= 2,198 MB/s, wait <= 50 ms);
#           at once as measured when it rises. e keeps its constants, h loads every hit, n and a carry no hook.
#   (T260-3) a preflight that proves each arm's switches by its banners before any arm, and per-arm counters at the end.
# PRE-REGISTERED in docs/notes/busy_cpu_fix_2026-11-16.md. HELD: scripts/gated_t260_launch.sh (logs/T260_GO, the user's word).
#
# ---- T256's header, unchanged in substance:
# T256 -- BC: A BUSY CPU IN PLACE OF THE BUSY SSD, LLAMA-3.1-8B (2026-11-15; the user: "do you think we can make this kind of
# experiment but for busy CPU" -- "the one that we really need now is the one when we make cpu busy instead of making ssd busy" --
# chose cores + memory copies). T241's runner, model, workload (hiloc4800T3L), tiers on the Crucial (CPU tier 4 GB a rank, LMCache's
# disk 200 GB a rank), 1,000 requests, up to 16 clients, B = 4 -- with these NAMED changes only:
#   (1) THE OTHER JOB LOADS THE CPU AND WRITES NOTHING: tools/cotenants/cpu_cotenant.py (CPU_WORKERS = nproc - 4 processes, each copying a
#       256 MB buffer back and forth) is driven by tools/cotenants/cotenant_phases.sh through RLKV_COTENANT_WRITER in mode "phases": on from
#       completion 250 to 500 and from 750 to 1,000, stopped by the driver at the OFF mark -- the same requests beside every
#       policy. The SSD stays quiet for the whole run. The driver's byte cap is passed and ignored (the job writes no byte).
#   (2) EIGHT arms (seven as registered; the eighth, s, AMENDED 11-15 BEFORE THE START -- the user: "we don't need a separate rule for
#       ssd and cpu and compare them separately, we must use combined rule": s = x + decision 2's rate variant, the throughput
#       rule as T242 ran it (ENV_S: a preload is gated on how fast recent preloads complete end to end, whatever slows them; no
#       drive gate, no outcome gate; 2 GB pinned), run LAST so the seven registered arms are untouched), in this order --
#       n always-recompute; a always-load; h ALWAYS LOAD + PRELOAD (the CachedAttention-style policy in
#       our engine: every hit is loaded and every waiting hit that fits in the pinned 2 GB is preloaded -- T179's tf arm: the
#       scheduler hook in coin mode at P(load) = 1.00 with T150's preload at arrival; no probe, no current rate, no gate; not their
#       system: no eviction scheme of theirs, no layer-wise GPU loading); e the offline estimate (243 us / 2,198 MB/s: T245's
#       constants for this model on the Crucial); x decision 1 at the current rate; q = x + the plain preload; j = x + the drive
#       gate, 2 GB pinned. The three preload arms (h, q, j) carry the same pinned share (0.5: 2 GB of 4 GB a rank).
#   (3) VERIFY BY EFFECT: the CPU is sampled every 5 s for the whole arm (logs/cpu_busy_ARM.csv); at every in-run check and at the
#       arm's end tools/analysis/analyze_busy_cpu.py asks the other job's log and the sampler for the registration (two starts, the registered
#       workers, copies above zero, at least 85 % of the CPU while it ran, no writer line). An arm that fails is not banked.
#       T238's writer check (two starts that reached 430 GB) does not apply and is not run: there is no writer.
#   (4) OTHER USERS: before every arm tools/cotenants/cpu_cotenant.py foreign looks for 60 s; a process of another user above 50 % of a CPU
#       means the job would slow their work -- the arm is not started, logs/T262_HOLD and logs/ARM_ALERT are set, the session ends.
#   (5) no room is kept for a writer's footprint (COTENANT_FOOT_GB=0).
# No serving-path change. HELD: nothing runs without the user's word (scripts/gated_t256_launch.sh).
#
# PRE-REGISTERED in docs/notes/busy_cpu_2026-11-15.md.
#
# 12-30 (as the trace runner on two models, T292-5): A REFUSED START STOPS THE SESSION. A GPU preflight that refuses an arm's start,
# or GPUs that could not be freed after a failed start, set logs/T290_HOLD and logs/ARM_ALERT; the cell loop reads logs/T290_HOLD,
# logs/ARM_ALERT, logs/GPU_HOLD and logs/DRIVE_HOLD before every cell; a stopped session ends with "=== T290 STOPPED" and exit 3.
# Before that a refused preflight only wrote a line and the next arm was offered to the same machine.
#
#   usage: experiments/closest_policies_stand_ins/run_stand_ins_december.sh llama31 <suffix> forward|reverse
PHASE=${1:?llama31}; SUFFIX=${2:?suffix, e.g. si1}; ORDER=${3:-forward}; LEVEL=16   # T293-1: the level is not an argument
[ $# -le 3 ] || { echo "three arguments (llama31 <suffix> forward|reverse): T293 runs at up to 16 clients only, '$4' is refused"; exit 2; }   # T293-1
case "$LEVEL" in 4|8|16|32) ;; *) echo "level must be 4, 8, 16 or 32 (the clients a burst segment allows), not '$LEVEL'"; exit 2;; esac   # T290-1
case "$PHASE" in llama31) ;; *) echo "phase must be llama31 (T293 is registered on Llama-3.1-8B only)"; exit 2;; esac   # T293-5
case "$ORDER" in forward|reverse) ;; *) echo "order must be forward or reverse"; exit 2;; esac
LMP=lm_$SUFFIX
LOG=logs/t293_stand_ins_${SUFFIX}${PHASE}_chain.log; LOCK=logs/.t293_stand_ins_${SUFFIX}${PHASE}.lock   # T293-5
mkdir "$LOCK" 2>/dev/null || { echo "another t293 chain holds $LOCK"; exit 1; }
say() { echo "$(date +%H:%M:%S) $*" >> $LOG; }
restore_profile() { sudo -n powerprofilesctl set balanced 2>/dev/null; }
EV_PID=""; CT_PID=""; CS_PID=""
trap 'restore_profile; [ -n "$EV_PID" ] && kill "$EV_PID" 2>/dev/null; [ -n "$CT_PID" ] && kill -TERM "$CT_PID" 2>/dev/null; [ -n "$CS_PID" ] && kill "$CS_PID" 2>/dev/null; rmdir "$LOCK" 2>/dev/null' EXIT
: > $LOG
export TIER_DIR=/mnt/tier/ssd_tier; LM_DISK_DIR=/mnt/tier/lmcache_disk; TRIM=0; PROFILE=performance
mountpoint -q /mnt/tier || { say "ABORT: /mnt/tier is not mounted"; exit 1; }
[ "$(tools/drive/tier_ident.sh /mnt/tier/ssd_tier 2>/dev/null | sed -n 's/^TIER_DRIVE=//p')" = t500 ] || { say "ABORT: /mnt/tier is not the T500 (identity is by serial, not by nvme name)"; exit 1; }
V='vllm '   # split literal: a command line that CONTAINS the engine's two-word name must not read as an engine
case "$TIER_DIR" in /mnt/tier/*) ;; *) say "ABORT: refusing to clear TIER_DIR='$TIER_DIR'"; exit 1;; esac
if ! pgrep -f "${V}serve" >/dev/null 2>&1; then
  RES=$(du -sBG "$TIER_DIR" 2>/dev/null | cut -f1); find "${TIER_DIR:?}" -mindepth 1 -delete 2>/dev/null || true
  mkdir -p "$LM_DISK_DIR"; RES2=$(du -sBG "$LM_DISK_DIR" 2>/dev/null | cut -f1); find "${LM_DISK_DIR:?}" -mindepth 1 -delete 2>/dev/null || true
  say "cleared stale residue: tier ${RES:-?}, lmcache disk ${RES2:-?} (both are re-cleared at each engine start)"
fi
FREE=$(df -BG --output=avail /mnt/tier | tail -1 | tr -dc 0-9)
[ "${FREE:-0}" -ge 500 ] || { say "ABORT: /mnt/tier has only ${FREE}G free after clearing, need >= 500G"; exit 1; }
say "substrate PRE-REGISTERED (T500): TIER_DIR='$TIER_DIR' LM_DISK_DIR='$LM_DISK_DIR' on $(findmnt -no SOURCE,OPTIONS /mnt/tier), ${FREE}G free"
LMV=$(.venv_lmcache/bin/pip show lmcache 2>/dev/null | awk '/^Version:/{print $2}')
[ "$LMV" = "0.5.4" ] || { say "ABORT: LMCache in .venv_lmcache is '$LMV', the registration says 0.5.4"; exit 1; }
say "lmcache version asserted: $LMV (vllm $(.venv_lmcache/bin/pip show vllm 2>/dev/null | awk '/^Version:/{print $2}') in .venv_lmcache); the tier's files are EVICTED from the page cache per arm (tools/drive/pagecache_evictor.py) -- device_reads records block-layer bytes per arm"
# THE TREATMENT (T145): every tier file is kept out of the page cache, so a "disk" load reads the device. Checked here on the
# tier's own directory before any arm: files of its own, evicted the evictor's way, read back from the device.
mkdir -p "$LM_DISK_DIR"
SELF=$(.venv/bin/python3 tools/drive/pagecache_evictor.py "$LM_DISK_DIR" --selftest 2>&1 | tail -1)
case "$SELF" in "PAGECACHE SELFTEST OK"*) say "$SELF";; *) say "ABORT: the evictor cannot get a file out of the page cache on $LM_DISK_DIR -- every load would be a memory copy: $SELF"; exit 1;; esac
if [ -n "$PROFILE" ]; then sudo -n powerprofilesctl set "$PROFILE" 2>>$LOG && say "profile set: $(powerprofilesctl get)"; fi
PORT=8070
LM_CPU_GB=4; LM_REQS=1000; LM_MEM_MAX=120G; LM_PORT=8056; SERVE_CMD=serve     # T228: the CPU tier 4 GB per rank (P's setting)
# T228: the tier is fixed (P's 4 GB); no pilot picks it
PREFILL_US_L=300           # Llama-3: the rule's fallback before its first sample, Llama-2's, as T142 ran it
phase_llama3() { MODEL=$PWD/models/llama-3-8b-hf; TP=2; KV_BYTES=4294967296; LM_DISK_GB=200; }   # T142's
phase_llama() { MODEL=$PWD/models/llama-2-7b-hf; TP=2; KV_BYTES=17179869184; LM_DISK_GB=200; }   # T216: T192's Llama-2 line
phase_qwen()  { MODEL=Qwen/Qwen2.5-7B-Instruct;  TP=1; KV_BYTES=3758096384;  LM_DISK_GB=400; }   # T216: T168's Qwen2.5 line
phase_llama31() { MODEL=unsloth/Llama-3.1-8B-Instruct; TP=2; KV_BYTES=4294967296; LM_DISK_GB=200; }   # T231: Prof. Du's model (Floodgate), Llama-3's architecture, from the Hugging Face cache
phase_qwen3() { MODEL=Qwen/Qwen3-8B;              TP=2; KV_BYTES=4294967296;  LM_DISK_GB=200; }   # T229's line: Qwen3-8B on both GPUs (16 GB of weights), Llama-3's KV budget (T244)
phase_mistral() { MODEL=mistralai/Mistral-7B-Instruct-v0.3; TP=2; KV_BYTES=4294967296; LM_DISK_GB=200; SERVE_CMD="serve --tokenizer-mode hf"; }   # T246: Llama-3's geometry and KV budget; the HF tokenizer, as the workload was cut (auto would take mistral_common)
PREFILL_US_Q=240           # T216: Qwen2.5's measured constant (T53), as T168 ran the shared drive
K_TOKENS=8192              # NEVER LOAD: the context (--max-model-len 8192); no hit reaches it (T146's never-load arm)

TIMERS_ENV="RLKV_TERM_TIMERS=1"   # accounting only, as in every T118 arm
MEASURE_ENV_L="RLKV_LMCACHE_GATE_BYTES=268435456 RLKV_LMCACHE_GATE_MODE=measure RLKV_LMCACHE_PREFILL_US_PER_TOKEN=$PREFILL_US_L RLKV_LMCACHE_WAIT_FINISHED=1"
MEASURE_ENV_Q="RLKV_LMCACHE_GATE_BYTES=268435456 RLKV_LMCACHE_GATE_MODE=measure RLKV_LMCACHE_PREFILL_US_PER_TOKEN=$PREFILL_US_Q RLKV_LMCACHE_WAIT_FINISHED=1"   # T216: Qwen2.5
[ "$PHASE" = qwen ] && MEASURE_ENV_L="$MEASURE_ENV_Q"   # T216: the measure env follows the model (ENV_Z below reads MEASURE_ENV_L)
RULE_ENV="RLKV_SCHED_RULE=1 RLKV_SCHED_TIE_FRAC=0.10 RLKV_SCHED_STALE_S=60"     # T202: T197's rule env as it ran (T195's read fix off)
PREFETCH_ENV="RLKV_PREFETCH_AT_ARRIVAL=1 RLKV_PREFETCH_PIN_FRAC=0.5 RLKV_PREFETCH_TTL_S=120 RLKV_PREFETCH_MIN_AHEAD=1"   # T185: T150's preload at arrival, as T179's tf arm ran it
F_ENV="RLKV_PREFETCH_AT_ARRIVAL=1 RLKV_PREFETCH_PIN_FRAC=0.25 RLKV_PREFETCH_TTL_S=120 RLKV_PREFETCH_MIN_AHEAD=1 RLKV_PREFETCH_LEVERS=1 RLKV_PREFETCH_FIT_FRAC=0.8 RLKV_PREFETCH_PARALLEL=2 RLKV_PREFETCH_RATE_WINDOW_S=60 RLKV_PREFETCH_RATE=full RLKV_PREFETCH_REAL_MIN=4 RLKV_PREFETCH_REAL_BOOT=0.5 RLKV_PREFETCH_WHOLE=1"   # T187: T186's v3 env with the FULL promotion rate and whole hits only
O_ENV="$F_ENV RLKV_PREFETCH_OUTCOME=0.8 RLKV_PREFETCH_OUTCOME_N=20 RLKV_PREFETCH_OUTCOME_EXPLORE=8"   # T193: T187's timing choice + the outcome gate   # T197: T193's preload envs, verbatim
G_ENV="${O_ENV/RLKV_PREFETCH_OUTCOME_N=20/RLKV_PREFETCH_OUTCOME_N=8}"   # T202: T197's gated timing choice, the outcome window 20 -> 8
MINRET_ENV="LMCACHE_MIN_RETRIEVE_TOKENS=$K_TOKENS"       # LMCache's OWN knob above every hit; nothing of ours decides in that arm
PROBE_ENV="RLKV_SCHED_PROBE_S=15"                                # T155b: the one-chunk probe, every 15 s at most
FIX_ENV="RLKV_FUSED_COPY_FIX=1"                                  # T168: T163's copy, in EVERY arm
COTENANT_PH=200; COTENANT_MAX_GB=10000; COTENANT_FOOT_GB=100   # T263-1: ten phases of 200 completions; T262-4: NO CAP INSIDE A PHASE (10,000 GB is never reached); T241's footprint
COTENANT_SCHEDULE="q,s,c,b,q,c,s,q,b,q"                         # T263-1: quiet, SSD, CPU, both, quiet, CPU, SSD, quiet, both, quiet
COTENANT_RATE=max; COTENANT_MODE=phases                         # T256 (1): on at completions 250 and 750, stopped by the driver at 500 and at the arm's end
CPU_WORKERS=$(( $(nproc) - 4 )); CPU_BUF_MB=256                 # T256 (1): 44 of this box's 48 logical CPUs, each copying 256 MB back and forth
unset RLKV_COTENANT_WRITER RLKV_COTENANT_CPUJOB                 # T263: the driver's own two jobs (T241's writer, T256's CPU job)
# T290-3: the SSD-busy job READS, 128 threads (lm_cn1 / lm_cn2's job on the T500); the driver and both effect checks read it from the environment
[ "${RLKV_COTENANT_SSD_JOB:-reads}" = reads ] && [ "${RLKV_COTENANT_READ_THREADS:-128}" = 128 ] || { say "ABORT: T290 is registered with the reading job at 128 threads (RLKV_COTENANT_SSD_JOB='${RLKV_COTENANT_SSD_JOB:-}', RLKV_COTENANT_READ_THREADS='${RLKV_COTENANT_READ_THREADS:-}')"; exit 2; }
export RLKV_COTENANT_SSD_JOB=reads
CONC_CAP=64                       # a CAP, never the load: the schedule sets the in-flight count per request index
for S in stoch_a stoch_a_w16 stoch_a_w32 "stoch_a_w$LEVEL"; do   # T216: up to 16 offered; T290-1: and the level's own
  [ -f "data/sched/$S.json" ] || { say "ABORT: data/sched/$S.json is missing"; exit 1; }
done
case "$PHASE" in llama31) WL_CHECK=hiloc4800T3L;; qwen3) WL_CHECK=hiloc4800;; mistral) WL_CHECK=hiloc4800MiL;; esac
[ -s "data/workload/$WL_CHECK/requests.jsonl" ] || { say "ABORT: data/workload/$WL_CHECK/requests.jsonl is missing"; exit 1; }   # T262-1: the model's own workload
[ -x tools/cotenants/cotenant_phases.sh ] && grep -q 'WRITER=${RLKV_COTENANT_WRITER:-' tools/cotenants/cotenant_phases.sh && [ -f tools/cotenants/cpu_cotenant.py ] && [ -f tools/analysis/analyze_busy_cpu.py ] || { say "ABORT: the co-tenant driver (with its writer variable), the CPU job or the reader is missing"; exit 1; }
# TREATMENT PREFLIGHT (no engine, no writes). The worker env must measure finished loads and must NOT decide (measure mode); the
# scheduler side must install the rule AND the probe; the rule without the probe variable must print no probe banner; the
# never-load arm's threshold must be read by LMCache; the as-shipped arm's env must carry neither the rule nor a threshold.
PRE_OK=1
.venv/bin/python3 tools/run/treatment_preflight.py --lmcache --env "$MEASURE_ENV_L $TIMERS_ENV" \
  --expect wait_fin_samples --name "${LMP} worker (measure mode must sample finished loads)" >> $LOG 2>&1 || PRE_OK=0
.venv/bin/python3 tools/run/treatment_preflight.py --lmcache --env "$MEASURE_ENV_L $TIMERS_ENV" \
  --expect wait_decisions --name "${LMP} worker (measure mode must NOT decide)" >> $LOG 2>&1 && PRE_OK=0
BANNERS=$(env $RULE_ENV $PROBE_ENV RLKV_SCHED_KEY=preflight LMCACHE_MAX_LOCAL_CPU_SIZE=$LM_CPU_GB PYTHONPATH="$PWD/lmcache_hook" .venv_lmcache/bin/python3 -c "pass" 2>&1)
SCHED_BANNER=$(echo "$BANNERS" | grep -c "SCHED RULE ACTIVE"); PROBE_BANNER=$(echo "$BANNERS" | grep -c "SCHED PROBE ACTIVE probe_s=15")
NOPROBE=$(env $RULE_ENV RLKV_SCHED_KEY=preflight PYTHONPATH="$PWD/lmcache_hook" .venv_lmcache/bin/python3 -c "pass" 2>&1 | grep -c "SCHED PROBE ACTIVE")
kread() { env $1 LMCACHE_LOCAL_CPU=True .venv_lmcache/bin/python -c "import logging; logging.disable(logging.CRITICAL); from lmcache.v1.config import LMCacheEngineConfig as C; print(C.from_env().min_retrieve_tokens)" 2>/dev/null | tail -1; }
KSEEN=$(kread "$MINRET_ENV"); KSHIP=$(kread "$TIMERS_ENV")
say "  rule banner $SCHED_BANNER (want >= 1), probe banner $PROBE_BANNER (want >= 1), probe banner without its variable $NOPROBE (want 0), min_retrieve_tokens under the K env $KSEEN (want $K_TOKENS), as shipped $KSHIP (want below $K_TOKENS)"
[ "${SCHED_BANNER:-0}" -ge 1 ] || PRE_OK=0
[ "${PROBE_BANNER:-0}" -ge 1 ] || { say "  the probe banner is absent under the rule env (want >= 1)"; PRE_OK=0; }
[ "${NOPROBE:-0}" = 0 ] || PRE_OK=0
AFF_ON=$(echo "$BANNERS" | grep -c "SCHED READ PRICED AS A FIXED COST PLUS BYTES")   # T195
AFF_OFF=$(env RLKV_SCHED_RULE=1 RLKV_SCHED_KEY=preflight PYTHONPATH="$PWD/lmcache_hook" .venv_lmcache/bin/python3 -c "pass" 2>&1 | grep -c "SCHED READ PRICED AS A FIXED COST PLUS BYTES")
AFF_WANT=0   # T202: T197 ran without T195's fix
say "  T202: T195's read-fix banner under the rule env ${AFF_ON:-0} (want $([ "$AFF_WANT" = 1 ] && echo '>= 1' || echo 0)), without its variable ${AFF_OFF:-0} (want 0)"
{ [ "$AFF_WANT" = 1 ] && [ "${AFF_ON:-0}" -ge 1 ] || { [ "$AFF_WANT" = 0 ] && [ "${AFF_ON:-0}" = 0 ]; }; } && [ "${AFF_OFF:-0}" = 0 ] || PRE_OK=0
G_ON=$(env $RULE_ENV $G_ENV RLKV_SCHED_KEY=preflight LMCACHE_MAX_LOCAL_CPU_SIZE=$LM_CPU_GB PYTHONPATH="$PWD/lmcache_hook" .venv_lmcache/bin/python3 -c "pass" 2>&1 | grep -c "PREFETCH OUTCOME GATE ACTIVE target=0.80 window=8 explore=1/8")
G_OLD=$(env $RULE_ENV $O_ENV RLKV_SCHED_KEY=preflight LMCACHE_MAX_LOCAL_CPU_SIZE=$LM_CPU_GB PYTHONPATH="$PWD/lmcache_hook" .venv_lmcache/bin/python3 -c "pass" 2>&1 | grep -c "PREFETCH OUTCOME GATE ACTIVE target=0.80 window=20 explore=1/8")
say "  T202: the gate's banner with window 8 under its env ${G_ON:-0} (want >= 1), with window 20 under T197's env ${G_OLD:-0} (want >= 1: the substitution changed only the window)"
[ "${G_ON:-0}" -ge 1 ] && [ "${G_OLD:-0}" -ge 1 ] || PRE_OK=0
[ "$KSEEN" = "$K_TOKENS" ] || PRE_OK=0
[ -n "$KSHIP" ] && [ "$KSHIP" -lt "$K_TOKENS" ] || PRE_OK=0
[ "$PRE_OK" = 1 ] || { say "ABORT: the treatment preflight FAILED -- an arm would run under an env that does not do what its name says"; exit 1; }
case "$PHASE" in llama31) OFF_C="RLKV_SCHED_OFFLINE_P_US=243 RLKV_SCHED_OFFLINE_RS_MBPS=2733"; DEVQ_RS=2733;; qwen3) OFF_C="RLKV_SCHED_OFFLINE_P_US=267 RLKV_SCHED_OFFLINE_RS_MBPS=1376"; DEVQ_RS=1376;; mistral) OFF_C="RLKV_SCHED_OFFLINE_P_US=267 RLKV_SCHED_OFFLINE_RS_MBPS=2182"; DEVQ_RS=2182;; esac   # T262-2: T245 / T246's constants on the Crucial
OFF_C="${RLKV_T262_OFF_C:-$OFF_C}"; DEVQ_RS="${RLKV_T262_DEVQ_RS:-$DEVQ_RS}"; DEVQ_LAT="${RLKV_T262_DEVQ_LAT_MS:-5}"   # T262-2: another SSD: measured first, passed in
# T290-3: the T500's numbers are the registered setting (llama31's line above carries them: 2,733 MB/s, measured by lm_qt1vx); an override is refused
[ "$OFF_C" = "RLKV_SCHED_OFFLINE_P_US=243 RLKV_SCHED_OFFLINE_RS_MBPS=2733" ] && [ "$DEVQ_RS" = 2733 ] && [ "$DEVQ_LAT" = 5 ] || { say "ABORT: T290 is registered at 243 us / 2,733 MB/s and 5 ms (the T500); the environment gives OFF_C='$OFF_C' DEVQ_RS='$DEVQ_RS' DEVQ_LAT='$DEVQ_LAT'"; exit 1; }
OFF_ENV="RLKV_SCHED_OFFLINE=1 $OFF_C RLKV_SCHED_OFFLINE_WS_MS=0 RLKV_SCHED_OFFLINE_T0_MS=60 RLKV_SCHED_OFFLINE_RC_MBPS=0"   # T220: the estimate after Mooncake (T215's mode): no queue term, no probe
OFF_BANNER=$(env $RULE_ENV $OFF_ENV RLKV_SCHED_KEY=preflight PYTHONPATH="$PWD/lmcache_hook" .venv_lmcache/bin/python3 -c "pass" 2>&1 | grep -c "SCHED OFFLINE ESTIMATE ACTIVE")
say "  T220: offline-estimate banner under its env $OFF_BANNER (want >= 1); constants: $OFF_C"; [ "${OFF_BANNER:-0}" -ge 1 ] || { say "ABORT: the treatment preflight FAILED -- the offline estimate did not announce itself"; exit 1; }
ROOM_ENV="RLKV_PREFETCH_CPU_ROOM=1 RLKV_PREFETCH_CPU_ROOM_HOLD_S=30"   # T221: T212's CPU-room check (no preload within 30 s of a store-path wait)
CR_ON=$(env $RULE_ENV $G_ENV $ROOM_ENV RLKV_SCHED_KEY=preflight LMCACHE_MAX_LOCAL_CPU_SIZE=$LM_CPU_GB PYTHONPATH="$PWD/lmcache_hook" .venv_lmcache/bin/python3 -c "pass" 2>&1 | grep -c "PREFETCH CPU ROOM ACTIVE hold_s=30")
CR_OFF=$(env $RULE_ENV $G_ENV RLKV_SCHED_KEY=preflight LMCACHE_MAX_LOCAL_CPU_SIZE=$LM_CPU_GB PYTHONPATH="$PWD/lmcache_hook" .venv_lmcache/bin/python3 -c "pass" 2>&1 | grep -c "CPU ROOM")
say "  T221: cpu-room banner under g + the room env $CR_ON (want >= 1), under g's env $CR_OFF (want 0)"; [ "${CR_ON:-0}" -ge 1 ] && [ "${CR_OFF:-0}" = 0 ] || { say "ABORT: the treatment preflight FAILED -- the room check did not announce itself, or g's env carries it"; exit 1; }
DRIVE_ENV="RLKV_PREFETCH_DRIVE_MS=500"   # T224 (E): the drive gate -- no preload while decision 1's measured drive wait exceeds 500 ms
DG_ON=$(env $RULE_ENV $G_ENV $DRIVE_ENV RLKV_SCHED_KEY=preflight LMCACHE_MAX_LOCAL_CPU_SIZE=$LM_CPU_GB PYTHONPATH="$PWD/lmcache_hook" .venv_lmcache/bin/python3 -c "pass" 2>&1 | grep -c "PREFETCH DRIVE GATE ACTIVE limit_ms=500")
DG_OFF=$(env $RULE_ENV $G_ENV RLKV_SCHED_KEY=preflight LMCACHE_MAX_LOCAL_CPU_SIZE=$LM_CPU_GB PYTHONPATH="$PWD/lmcache_hook" .venv_lmcache/bin/python3 -c "pass" 2>&1 | grep -c "DRIVE GATE")
say "  T224: drive-gate banner under g + the drive env $DG_ON (want >= 1), under g's env $DG_OFF (want 0)"; [ "${DG_ON:-0}" -ge 1 ] && [ "${DG_OFF:-0}" = 0 ] || { say "ABORT: the treatment preflight FAILED -- the drive gate did not announce itself, or g's env carries it"; exit 1; }
NOW_ENV="RLKV_SCHED_RATE_NOW=1 RLKV_SCHED_PROBE_BUDGET_MS=150"   # T239: decision 1 at the drive's current rate; the probe grows to 150 ms of reads
RR_ENV="RLKV_PREFETCH_RATE_RULE=1 RLKV_PREFETCH_READ_BATCH=4"    # T239: decision 2's throughput rule, re-priced every 4 chunks
NOW_ON=$(env $RULE_ENV $PROBE_ENV $NOW_ENV RLKV_SCHED_KEY=preflight PYTHONPATH="$PWD/lmcache_hook" .venv_lmcache/bin/python3 -c "pass" 2>&1 | grep -c "SCHED CURRENT RATE ACTIVE window_s=20 stale_s=60 min_reads=2 probe_budget_ms=150")
NOW_OFF=$(echo "$BANNERS" | grep -c "SCHED CURRENT RATE")
say "  T239: current-rate banner under the rule env + its variables ${NOW_ON:-0} (want >= 1), under the rule env alone ${NOW_OFF:-0} (want 0)"
[ "${NOW_ON:-0}" -ge 1 ] && [ "${NOW_OFF:-0}" = 0 ] || { say "ABORT: the treatment preflight FAILED -- decision 1's current rate did not announce itself, or the control's env carries it"; exit 1; }
RR_ON=$(env $RULE_ENV $NOW_ENV $F_ENV $RR_ENV RLKV_SCHED_KEY=preflight LMCACHE_MAX_LOCAL_CPU_SIZE=$LM_CPU_GB PYTHONPATH="$PWD/lmcache_hook" .venv_lmcache/bin/python3 -c "pass" 2>&1 | grep -cE "PREFETCH RATE RULE ACTIVE window_s=20 stale_s=60 min_reads=2 batch=4")
RR_BAD=$(env $RULE_ENV $NOW_ENV $F_ENV $RR_ENV RLKV_SCHED_KEY=preflight LMCACHE_MAX_LOCAL_CPU_SIZE=$LM_CPU_GB PYTHONPATH="$PWD/lmcache_hook" .venv_lmcache/bin/python3 -c "pass" 2>&1 | grep -cE "DRIVE GATE ACTIVE|OUTCOME GATE ACTIVE|RATE RULE WARNING|RATE RULE INERT")
say "  T239: throughput-rule banner under its env ${RR_ON:-0} (want >= 1); a wait-based gate, a warning or INERT beside it ${RR_BAD:-0} (want 0)"
[ "${RR_ON:-0}" -ge 1 ] && [ "${RR_BAD:-0}" = 0 ] || { say "ABORT: the treatment preflight FAILED -- the throughput rule did not announce itself alone"; exit 1; }
F2_ENV="${F_ENV/RLKV_PREFETCH_PIN_FRAC=0.25/RLKV_PREFETCH_PIN_FRAC=0.5}"   # T240: the rule's arm s -- T187's timing env with the plain preload's pinned share
case "$F2_ENV" in *"RLKV_PREFETCH_PIN_FRAC=0.5 "*) ;; *) say "ABORT: the treatment preflight FAILED -- arm s's env does not carry the pinned share 0.5"; exit 1;; esac
S_ON=$(env $RULE_ENV $NOW_ENV $F2_ENV $RR_ENV RLKV_SCHED_KEY=preflight LMCACHE_MAX_LOCAL_CPU_SIZE=$LM_CPU_GB PYTHONPATH="$PWD/lmcache_hook" .venv_lmcache/bin/python3 -c "pass" 2>&1 | grep -cE "PREFETCH RATE RULE ACTIVE window_s=20 stale_s=60 min_reads=2 batch=4")
S_BAD=$(env $RULE_ENV $NOW_ENV $F2_ENV $RR_ENV RLKV_SCHED_KEY=preflight LMCACHE_MAX_LOCAL_CPU_SIZE=$LM_CPU_GB PYTHONPATH="$PWD/lmcache_hook" .venv_lmcache/bin/python3 -c "pass" 2>&1 | grep -cE "DRIVE GATE ACTIVE|OUTCOME GATE ACTIVE|RATE RULE WARNING|RATE RULE INERT")
Q_ON=$(env $RULE_ENV $PROBE_ENV $NOW_ENV $PREFETCH_ENV RLKV_SCHED_KEY=preflight LMCACHE_MAX_LOCAL_CPU_SIZE=$LM_CPU_GB PYTHONPATH="$PWD/lmcache_hook" .venv_lmcache/bin/python3 -c "pass" 2>&1 | grep -c "PREFETCH AT ARRIVAL ACTIVE")
Q_BAD=$(env $RULE_ENV $PROBE_ENV $NOW_ENV $PREFETCH_ENV RLKV_SCHED_KEY=preflight LMCACHE_MAX_LOCAL_CPU_SIZE=$LM_CPU_GB PYTHONPATH="$PWD/lmcache_hook" .venv_lmcache/bin/python3 -c "pass" 2>&1 | grep -cE "PREFETCH LEVERS ACTIVE|PREFETCH RATE RULE ACTIVE|DRIVE GATE ACTIVE|OUTCOME GATE ACTIVE|PREFETCH WHOLE HIT ACTIVE")
say "  T240: the rule at the pinned share 0.5 -- banner ${S_ON:-0} (want >= 1), a gate / warning beside it ${S_BAD:-0} (want 0); the plain preload on the current rate -- banner ${Q_ON:-0} (want >= 1), a lever, a rule or a gate beside it ${Q_BAD:-0} (want 0)"
[ "${S_ON:-0}" -ge 1 ] && [ "${S_BAD:-0}" = 0 ] && [ "${Q_ON:-0}" -ge 1 ] && [ "${Q_BAD:-0}" = 0 ] || { say "ABORT: the treatment preflight FAILED -- T240's two new arms did not announce themselves as registered"; exit 1; }
G2_ENV="${G_ENV/RLKV_PREFETCH_PIN_FRAC=0.25/RLKV_PREFETCH_PIN_FRAC=0.5}"   # T241: arm j -- arm d's preload env (T202's gated timing choice) with the plain preload's pinned share
case "$G2_ENV" in *"RLKV_PREFETCH_PIN_FRAC=0.5 "*) ;; *) say "ABORT: the treatment preflight FAILED -- arm j's env does not carry the pinned share 0.5"; exit 1;; esac
case "$G2_ENV" in *"RLKV_PREFETCH_PIN_FRAC=0.25"*) say "ABORT: the treatment preflight FAILED -- arm j's env still carries the pinned share 0.25"; exit 1;; esac
J_OUT=$(env $RULE_ENV $PROBE_ENV $NOW_ENV $G2_ENV $DRIVE_ENV RLKV_SCHED_KEY=preflight LMCACHE_MAX_LOCAL_CPU_SIZE=$LM_CPU_GB PYTHONPATH="$PWD/lmcache_hook" .venv_lmcache/bin/python3 -c "pass" 2>&1)
J_ON=$(echo "$J_OUT" | grep -c "PREFETCH DRIVE GATE ACTIVE limit_ms=500"); J_GATE=$(echo "$J_OUT" | grep -c "PREFETCH OUTCOME GATE ACTIVE target=0.80 window=8"); J_NOW=$(echo "$J_OUT" | grep -c "SCHED CURRENT RATE ACTIVE")
J_BAD=$(echo "$J_OUT" | grep -cE "PREFETCH RATE RULE ACTIVE|DRIVE GATE v2 ACTIVE|PREFETCH CPU ROOM ACTIVE")
A_BAD=$(env $TIMERS_ENV $FIX_ENV RLKV_SCHED_KEY=preflight LMCACHE_MAX_LOCAL_CPU_SIZE=$LM_CPU_GB PYTHONPATH="$PWD/lmcache_hook" .venv_lmcache/bin/python3 -c "pass" 2>&1 | grep -cE "SCHED RULE ACTIVE|SCHED PROBE ACTIVE|PREFETCH [A-Z ]*ACTIVE|MEASURE MODE ACTIVE")
case "$TIMERS_ENV $FIX_ENV" in *MIN_RETRIEVE*|*RLKV_SCHED*|*RLKV_PREFETCH*) A_BAD=$((A_BAD+1));; esac
say "  T241: arm j (x + arm d's env, pinned share 0.5) -- drive-gate banner ${J_ON:-0} (want >= 1), outcome-gate banner ${J_GATE:-0} (want >= 1), current-rate banner ${J_NOW:-0} (want >= 1), a rate rule / gate v2 / room check beside it ${J_BAD:-0} (want 0); always-load -- a rule, a probe, a preload or the measure mode under its env ${A_BAD:-0} (want 0)"
[ "${J_ON:-0}" -ge 1 ] && [ "${J_GATE:-0}" -ge 1 ] && [ "${J_NOW:-0}" -ge 1 ] && [ "${J_BAD:-0}" = 0 ] && [ "${A_BAD:-0}" = 0 ] || { say "ABORT: the treatment preflight FAILED -- T241's arm j or always-load did not announce itself as registered"; exit 1; }
LOAD_ALL_ENV="RLKV_SCHED_COIN=1.0 RLKV_SCHED_COIN_SEED=165"   # T165 / T179: every hit loaded at admission (the scheduler hook in coin mode, P(load) = 1)
H_OUT=$(env $TIMERS_ENV $MEASURE_ENV_L $RULE_ENV $LOAD_ALL_ENV $FIX_ENV $PREFETCH_ENV RLKV_SCHED_KEY=preflight LMCACHE_MAX_LOCAL_CPU_SIZE=$LM_CPU_GB PYTHONPATH="$PWD/lmcache_hook" .venv_lmcache/bin/python3 -c "pass" 2>&1)
H_COIN=$(echo "$H_OUT" | grep -c "SCHED COIN MODE ACTIVE p_load=1.00"); H_PF=$(echo "$H_OUT" | grep -c "PREFETCH AT ARRIVAL ACTIVE"); H_PIN=$(echo "$H_OUT" | grep -c "pinned at most 2.0 GB of the 4 GB tier")
H_BAD=$(echo "$H_OUT" | grep -cE "SCHED PROBE ACTIVE|SCHED CURRENT RATE ACTIVE|SCHED OFFLINE ESTIMATE ACTIVE|PREFETCH LEVERS ACTIVE|PREFETCH RATE RULE ACTIVE|DRIVE GATE ACTIVE|OUTCOME GATE ACTIVE|PREFETCH WHOLE HIT ACTIVE")
say "  T256: arm h (always load + preload) -- load-every-hit banner ${H_COIN:-0} (want >= 1), preload banner ${H_PF:-0} (want >= 1), 'pinned at most 2.0 GB of the 4 GB tier' ${H_PIN:-0} (want >= 1); a probe, the current rate, the estimate, a lever, a rule or a gate beside it ${H_BAD:-0} (want 0)"
[ "${H_COIN:-0}" -ge 1 ] && [ "${H_PF:-0}" -ge 1 ] && [ "${H_PIN:-0}" -ge 1 ] && [ "${H_BAD:-0}" = 0 ] || { say "ABORT: the treatment preflight FAILED -- arm h did not announce itself as always load + preload"; exit 1; }
[ "$COTENANT_PH" = 200 ] && [ "$COTENANT_MAX_GB" = 10000 ] && [ "$COTENANT_SCHEDULE" = "q,s,c,b,q,c,s,q,b,q" ] && [ "$CPU_WORKERS" -ge 8 ] && [ -x tools/cotenants/cotenant_schedule.sh ] && [ -f tools/analysis/analyze_changing_load_pilot.py ] || { say "ABORT: the treatment preflight FAILED -- the other jobs are not T263's (ten phases of 200, 430 GB a writer start, at least 8 CPU workers; the driver and the reader on the tree)"; exit 1; }
if [ "${RLKV_COTENANT_SSD_JOB:-writer}" = reads ]; then RD=$(.venv/bin/python3 tools/cotenants/read_cotenant.py --preflight 2>&1 | tail -1); case "$RD" in "READJOB OK"*) say "the SSD-busy job READS: $RD";; *) say "ABORT: the reading job's preflight: $RD"; exit 1;; esac; fi   # 12-16: s and b by reads
CPU_SELF=$(.venv/bin/python3 tools/cotenants/cpu_cotenant.py --workers 1 --buf-mb 16 --secs 2 --dir /tmp --rate-mbps max --max-gb 1 2>&1)   # T256: the job runs, copies, takes the writer's arguments and ends by itself -- one worker, 16 MB, 2 s
echo "$CPU_SELF" | grep -q "^CPUJOB START t=[0-9]* workers=1 buf_mb=16" && echo "$CPU_SELF" | grep -qE "^CPUJOB t=[0-9]+ workers=1 gb_s=[1-9]" && echo "$CPU_SELF" | grep -q "^CPUJOB END" \
  || { say "ABORT: the treatment preflight FAILED -- the CPU job's selftest did not copy: $(echo "$CPU_SELF" | tail -1)"; exit 1; }
say "  T256: the CPU job's selftest: $(echo "$CPU_SELF" | grep -E '^CPUJOB t=' | tail -1); for the arms: $CPU_WORKERS workers x $CPU_BUF_MB MB (nproc $(nproc))"
say "treatment preflight PASSED"
say "T293 stand-ins for the two closest policies in the December setting, model $PHASE, up to $LEVEL clients (stoch_a_w$LEVEL; s h q: both decisions (the same-day control), always load + prefetch, load or recompute + prefetch without checks; 2,000 requests an arm, schedule $COTENANT_SCHEDULE in phases of $COTENANT_PH) | phase=$PHASE order=$ORDER | B=4, CPU tier 4 GB per rank, the T500 (quiet read rate $DEVQ_RS MB/s, busy at $DEVQ_LAT ms a read), the SSD-busy job READING, the CPU job $CPU_WORKERS workers x $CPU_BUF_MB MB copies; cells ${RLKV_T155_CELLS:-all three}"   # T293-5
say "  disk=1 (LM_DISK_GB per phase); requests per arm: 1000; --concurrency is a CAP of $CONC_CAP, the schedule is the load"
Q=0
say "waiting for 5 quiet minutes (no engine)"
while [ $Q -lt 30 ]; do if pgrep -f "${V}serve" >/dev/null 2>&1; then Q=0; else Q=$((Q+1)); fi; sleep 10; done


temps() { tail -1 logs/nvme_temp.csv 2>/dev/null; }
TIER_NVME=$(tools/drive/tier_ident.sh "${TIER_DIR:-${RLKV_SSD_DIR:-data/ssd_tier}}" 2>/dev/null | sed -n 's/^TIER_DEVICE=//p')
TIER_NVME=${TIER_NVME:-/dev/nvme0n1}
thermal() {
  sudo -n /usr/sbin/nvme smart-log "${TIER_NVME:-/dev/nvme0n1}" 2>/dev/null \
    | awk -F: '/Thermal Management T1 Total Time/{t1=$2} /Thermal Management T2 Total Time/{t2=$2}
               END{gsub(/[ \t]/,"",t1); gsub(/[ \t]/,"",t2); printf "t1=%s t2=%s", t1?t1:"?", t2?t2:"?"}'
}
hard_teardown() {
  tools/run/reap_engine.sh >> $LOG 2>&1 || true
  pkill -9 -f 'from multiprocessing.spawn' 2>/dev/null; sleep 10
  for i in $(seq 1 30); do
    BUSY=$(nvidia-smi --query-compute-apps=pid --format=csv,noheader 2>/dev/null | wc -l)
    [ "$BUSY" = "0" ] && return 0; sleep 10
  done
  say "  WARNING: GPUs still busy after teardown -- refusing to start another engine"; return 1
}
cotenant_gb() { awk '/^DONE /{s += $2} END {printf "%d", s / 1e9}' "$1" 2>/dev/null || echo 0; }   # T155b: the writer's bytes, summed over its starts
t293_arm_check() { # arm serve-log -- T293-4: the arm is its kind (CUR_KIND is the cell's): S both decisions, H always load + prefetch, Q load or recompute + prefetch without checks
  local A=$1 SL=$2 OK=1
  has() { grep -q "$1" "$SL" 2>/dev/null; }
  case "$CUR_KIND" in
    S) has "PREFETCH RATE RULE ACTIVE window_s=20 stale_s=60 min_reads=2 batch=4" || { echo "  T293 $A: both decisions without the throughput rule's banner"; OK=0; }
       has "PREFETCH RATE RULE QUIET-DRIVE PAY ACTIVE" || { echo "  T293 $A: both decisions without the quiet-drive pay"; OK=0; }
       has "SCHED CURRENT RATE ACTIVE" && has "SCHED DEVICE QUIET PRICING ACTIVE" && has "SCHED NO PROBE ON A BUSY DRIVE ACTIVE" || { echo "  T293 $A: both decisions without the current rate, the quiet-drive pricing or no-probe-on-a-busy-drive"; OK=0; }
       has "SCHED COIN MODE ACTIVE" && { echo "  T293 $A: both decisions carries the load-every-hit banner"; OK=0; };;
    H) has "SCHED COIN MODE ACTIVE p_load=1.00" || { echo "  T293 $A: always load + prefetch without the load-every-hit banner (p_load=1.00)"; OK=0; }
       has "PREFETCH AT ARRIVAL ACTIVE" && has "pinned at most $(( LM_CPU_GB / 2 )).0 GB of the $LM_CPU_GB GB tier" || { echo "  T293 $A: always load + prefetch without the prefetch banner or its pinned share"; OK=0; }
       grep -qE "PREFETCH RATE RULE ACTIVE|SCHED CURRENT RATE ACTIVE|SCHED PROBE ACTIVE|SCHED DEVICE QUIET PRICING ACTIVE|SCHED NO PROBE ON A BUSY DRIVE ACTIVE|SCHED OFFLINE ESTIMATE ACTIVE" "$SL" 2>/dev/null && { echo "  T293 $A: always load + prefetch carries a rule's, a probe's or a pricing banner"; OK=0; }
       grep -qE " sched_coin_rec=[1-9]" "$SL" 2>/dev/null && { echo "  T293 $A: always load + prefetch recomputed a hit"; OK=0; };;
    Q) has "SCHED CURRENT RATE ACTIVE" && has "SCHED DEVICE QUIET PRICING ACTIVE" && has "SCHED NO PROBE ON A BUSY DRIVE ACTIVE" || { echo "  T293 $A: load or recompute + prefetch without the current rate, the quiet-drive pricing or no-probe-on-a-busy-drive"; OK=0; }
       has "PREFETCH AT ARRIVAL ACTIVE" && has "pinned at most $(( LM_CPU_GB / 2 )).0 GB of the $LM_CPU_GB GB tier" || { echo "  T293 $A: load or recompute + prefetch without the prefetch banner or its pinned share"; OK=0; }
       grep -qE "PREFETCH RATE RULE ACTIVE|PREFETCH LEVERS ACTIVE|DRIVE GATE ACTIVE|OUTCOME GATE ACTIVE|PREFETCH WHOLE HIT ACTIVE|SCHED COIN MODE ACTIVE|SCHED OFFLINE ESTIMATE ACTIVE" "$SL" 2>/dev/null && { echo "  T293 $A: the prefetch without checks carries a rule's, a gate's or the load-every-hit banner"; OK=0; };;
    *) echo "  T293 $A: kind '$CUR_KIND' is not one of S H Q"; OK=0;;
  esac
  grep -qE "SCHED CPU LIVE ACTIVE|PREFETCH JUST IN TIME ACTIVE|PINNED MEMORY ACCOUNTING ACTIVE" "$SL" 2>/dev/null && { echo "  T293 $A: a switch of another task is on (CPU live, just in time or the accounting)"; OK=0; }
  [ "$OK" = 1 ] && echo "  T293 $A: kind $CUR_KIND -- its banners and none of another kind's, as registered"
  [ "$OK" = 1 ]
}
lm_arm() { # tag disk_on extra_env
  local ARM=$1 DISK=$2 EXTRA=${3:-} B='bench_cl'
  while pgrep -f "${V}serve" >/dev/null 2>&1; do sleep 10; done; sleep 30
  tools/run/reap_shm.sh >> $LOG 2>&1
  tools/run/cool_down.sh auto 1200 "$LOG"
  rm -f "logs/.effect_fail_${ARM}"
  # 12-30: a void marker left by an earlier attempt of this arm is removed at the arm's start. While it exists the GPU keeper and the drive
  # keeper do not judge the arm (they never judge again an attempt they voided), so a repeated arm ran without both guards.
  if [ -f "logs/.substrate_void_${ARM}" ]; then say "  $ARM: the void marker of an earlier attempt is removed -- the GPU keeper and the drive keeper judge this attempt"; rm -f "logs/.substrate_void_${ARM}"; fi
  .venv/bin/python hw_etiquette.py >> $LOG 2>&1 || { say "PREFLIGHT FAILED for $ARM -- the arm is not started; logs/T293_HOLD set (the user decides)"; touch logs/T293_HOLD "logs/.effect_fail_${ARM}"; echo "T293_REFUSED_START $ARM $(date '+%m-%d %H:%M') the GPU preflight refused the start (another user's work on the GPUs?); see $LOG" >> logs/ARM_ALERT; return 1; }   # 12-30, as T292-5
  # T256 (4): the CPU job would slow another user's work -- look for 60 s; anyone above 50 % of a CPU stops the session
  if ! .venv/bin/python3 tools/cotenants/cpu_cotenant.py foreign --secs 60 --pct 50 >> $LOG 2>&1; then
    say "OTHER USER'S WORK on the CPU before $ARM -- the arm is not started; logs/T293_HOLD set (the user decides)"   # T293-5
    touch logs/T293_HOLD "logs/.effect_fail_${ARM}"; echo "T293_OTHER_USER $ARM $(date '+%m-%d %H:%M') another user's process is using the CPU; the CPU job was not started (see $LOG)" > logs/ARM_ALERT
    return 1
  fi
  .venv/bin/python3 tools/run/check_mem_budget.py --cpu-gb "$LM_CPU_GB" --tp "$TP" >> $LOG 2>&1 || { say "MEM BUDGET REFUSED for $ARM"; return 1; }
  find "${LM_DISK_DIR:?}" -mindepth 1 -delete; mkdir -p "$LM_DISK_DIR"
  case "$TIER_DIR" in /mnt/tier/*) find "${TIER_DIR:?}" -mindepth 1 -delete 2>/dev/null || true;; esac
  local FREE_NOW; FREE_NOW=$(df -BG --output=avail /mnt/tier | tail -1 | tr -dc 0-9)
  # LMCACHE_MAX_LOCAL_DISK_SIZE IS PER RANK (09-06: l6 filled the drive with 2 x 800 at TP=2). Qwen runs ONE rank,
  # so the requirement is TP x cap + margin, not the 2x T46 hard-coded -- copying that constant here would demand
  # 850 GB on a drive that has ~856 and abort the run for a footprint it does not have.
  local NEED=$((TP * LM_DISK_GB + 50 + COTENANT_FOOT_GB))     # T155b: and the co-tenant writer's footprint
  [ "${FREE_NOW:-0}" -ge "$NEED" ] || { say "ABORT $ARM: /mnt/tier has only ${FREE_NOW}G free before the engine (need >= ${NEED}G for ${TP} x ${LM_DISK_GB}G plus margin)"; return 1; }
  say "free space before $ARM: ${FREE_NOW}G (need ${NEED}G; tier + LMCache residue cleared)"
  rm -f "results/prefetch_ceiling/${ARM}.json.partial.json" "logs/pagecache_evictor_${ARM}.log" "logs/ttft_feed_${ARM}.jsonl" "logs/cotenant_${ARM}.log" "logs/cpu_busy_${ARM}.csv"
  # T290-5: the offered load, declared before the engine -- at most $LEVEL clients for $MNS running slots. The effect gate and the arm
  # verdict read it; with the peak above the slots (8, 16, 32) it changes nothing.
  echo "peak=$LEVEL slots=$MNS sched=$SCHED" > "logs/.offered_load_${ARM}"
  # T256 (3): the whole CPU's busy share every 5 s, for the whole arm -- /proc/stat's first line, idle + iowait against the total
  ( echo "t,busy_pct" > "logs/cpu_busy_${ARM}.csv"; read -r _ U N S I W Q SQ ST _ < /proc/stat; PT=$((U+N+S+I+W+Q+SQ+ST)); PI=$((I+W))
    while sleep 5; do read -r _ U N S I W Q SQ ST _ < /proc/stat; T=$((U+N+S+I+W+Q+SQ+ST)); ID=$((I+W))
      [ "$T" -gt "$PT" ] && echo "$(date +%s),$(( 100 - 100 * (ID - PI) / (T - PT) ))" >> "logs/cpu_busy_${ARM}.csv"; PT=$T; PI=$ID; done ) &
  CS_PID=$!
  # T145: the evictor runs for the whole arm -- started after the tier is cleared and before the engine, killed on every way out
  nice -n 10 .venv/bin/python3 tools/drive/pagecache_evictor.py "$LM_DISK_DIR" --period 1 --settle 1.5 --log "logs/pagecache_evictor_${ARM}.log" > /dev/null 2>&1 &
  EV_PID=$!
  local SL=logs/serve_lmcache_${ARM}.log; local TH0; TH0=$(thermal)
  say "=== $ARM START (lmcache $LMV, disk=$DISK, tier=$LM_DISK_DIR nvme=$(temps) thermal_before: $TH0 cached_kB=$(awk '/^Cached:/{print $2}' /proc/meminfo)) ==="
  tools/drive/device_reads.sh begin "$ARM" "$TIER_NVME" >> $LOG 2>&1
  env PYTHONHASHSEED=0 LMCACHE_LOCAL_CPU=True LMCACHE_MAX_LOCAL_CPU_SIZE=$LM_CPU_GB VLLM_USE_FLASHINFER_SAMPLER=0 \
    PYTHONPATH="$PWD/lmcache_hook" RLKV_SCHED_KEY=$ARM $EXTRA \
    $( [ "$DISK" = "1" ] && echo "LMCACHE_LOCAL_DISK=file://$LM_DISK_DIR/ LMCACHE_MAX_LOCAL_DISK_SIZE=$LM_DISK_GB" ) \
    nohup systemd-run --user --scope --quiet --unit=rlkv-t269-${ARM} -p MemoryMax=${LM_MEM_MAX} -p MemorySwapMax=0 \
      .venv_lmcache/bin/vllm $SERVE_CMD "$MODEL" --port $LM_PORT --max-model-len 8192 --gpu-memory-utilization 0.90 \
      --max-num-seqs $MNS --kv-cache-memory-bytes $KV_BYTES --tensor-parallel-size $TP --scheduling-policy priority \
      --kv-transfer-config '{"kv_connector":"LMCacheConnectorV1","kv_role":"kv_both"}' > "$SL" 2>&1 &
  local SRV=$! LAST_SZ=0 STUCK=0
  for i in $(seq 1 150); do
    grep -q "Application startup complete" "$SL" 2>/dev/null && break
    local SZ; SZ=$(stat -c%s "$SL" 2>/dev/null || echo 0)
    if [ "$SZ" = "$LAST_SZ" ]; then STUCK=$((STUCK+1)); else STUCK=0; fi; LAST_SZ=$SZ
    [ "$STUCK" -ge 30 ] && { say "  $ARM: log frozen 5 min -> wedged"; break; }
    sleep 10
  done
  grep -q "Application startup complete" "$SL" || { tools/drive/device_reads.sh end "$ARM" "$TIER_NVME" >> $LOG 2>&1; kill "$EV_PID" "$CS_PID" 2>/dev/null; EV_PID=""; CS_PID=""; return 7; }
  say "$ARM engine up"
  # T155b: the co-tenant driver, started with the engine up and before the client; it reads the arm's own TTFT feed
  bash tools/cotenants/cotenant_schedule.sh "$PWD/logs/ttft_feed_${ARM}.jsonl" "$PWD/logs/cotenant_${ARM}.log" "$TIER_DIR/cotenant" "$COTENANT_SCHEDULE" $COTENANT_PH $COTENANT_MAX_GB $CPU_WORKERS &
  CT_PID=$!; say "  other-job driver pid $CT_PID: schedule $COTENANT_SCHEDULE, phases of $COTENANT_PH completions (writer up to $COTENANT_MAX_GB GB a start; CPU job $CPU_WORKERS workers)"
  ( LAST=-1; ST=0
    EDONE=0; for i in $(seq 1 300); do sleep 300
      N=$(grep -c "200 OK" "$SL" 2>/dev/null || echo 0)
      NEXT=$(( (N / 300) * 300 ))
      if [ "${N:-0}" -ge 300 ] && [ "$NEXT" -gt "$EDONE" ]; then EDONE=$NEXT
        .venv/bin/python3 tools/guards/effect_gate.py "$ARM" --at "$EDONE" >> $LOG 2>&1 || { say "  EFFECT GATE FAILED on $ARM at $EDONE requests -- ending the arm (no retry)"; touch "logs/.effect_fail_${ARM}"; pkill -TERM -f "${B}ient.py"; }
        t293_arm_check "$ARM" "$SL" >> $LOG 2>&1 || { say "  T293: NOT ITS KIND on $ARM at $EDONE requests -- ending the arm (no retry)"; touch "logs/.effect_fail_${ARM}"; pkill -TERM -f "${B}ient.py"; }   # T293-4
        # T145, verify by effect: by 300 requests the tier has files and the evictor must have dropped some of them
        grep -qE "total_files=[1-9]" "logs/pagecache_evictor_${ARM}.log" 2>/dev/null || { say "  EVICTOR NOT EVICTING on $ARM at $EDONE requests -- ending the arm (no retry)"; touch "logs/.effect_fail_${ARM}"; pkill -TERM -f "${B}ient.py"; }
        grep -q "RLKV FUSED COPY FIX ACTIVE" "$SL" 2>/dev/null || { say "  FUSED COPY FIX NOT ACTIVE on $ARM at $EDONE requests -- ending the arm (no retry)"; touch "logs/.effect_fail_${ARM}"; pkill -TERM -f "${B}ient.py"; }   # T168
        .venv/bin/python3 tools/analysis/analyze_changing_load_pilot.py --effect-live "$ARM" >> $LOG 2>&1 || { say "  THE OTHER JOBS DO NOT FOLLOW THE SCHEDULE on $ARM at $EDONE requests -- ending the arm (no retry)"; touch "logs/.effect_fail_${ARM}"; pkill -TERM -f "${B}ient.py"; }   # T256 (3)
      fi
      if pgrep -f "${B}ient.py" >/dev/null 2>&1 && [ "$N" -gt 0 ] && [ "$N" = "$LAST" ]; then
        ST=$((ST+1)); [ "$ST" -ge 3 ] && { say "  $ARM WEDGED"; pkill -TERM -f "${B}ient.py"; ST=0; }
      else ST=0; fi; LAST=$N
    done ) & local WD=$!
  # `env`, not bare assignments: a word that BECOMES an assignment by expansion ($EXTRA -> RLKV_TERM_TIMERS=1) is not an
  # env prefix to bash, it is the COMMAND NAME -- exit 127, twice, on T115's first arm (09-23 13:56). The engine line
  # always went through env; the client line did not.
  env RLKV_SSD_DIR=$LM_DISK_DIR RLKV_SCHED_FILE=$PWD/data/sched/${SCHED}.json RLKV_CHECKPOINT_EVERY=200 \
  RLKV_TTFT_FEED=$PWD/logs/ttft_feed_${ARM}.jsonl \
  MAX_NUM_SEQS=$MNS TENSOR_PARALLEL=$TP CONCURRENCY=$CONC_CAP RLKV_SCHED_KEY=$ARM $EXTRA \
  .venv/bin/python3 "${B}ient.py" --requests "$WORKLOAD" \
    --base http://localhost:$LM_PORT --model "$MODEL" --rate 0.10 --burst 1 --concurrency $CONC_CAP --label lmcache --limit $LM_REQS \
    --out "$PWD/results/prefetch_ceiling/${ARM}.json" >> "logs/${ARM}.out" 2>&1
  say "$ARM client exit $? (cached_kB=$(awk '/^Cached:/{print $2}' /proc/meminfo) thermal_after: $(thermal))"
  kill -TERM "$CT_PID" 2>/dev/null; wait "$CT_PID" 2>/dev/null; CT_PID=""
  kill "$CS_PID" 2>/dev/null; CS_PID=""
  # T256 (3), verify by effect: the arm is the treatment only if the CPU job ran as registered (T238's writer check does not apply: no writer)
  .venv/bin/python3 tools/analysis/analyze_changing_load_pilot.py --effect "$ARM" >> $LOG 2>&1 || { say "  $ARM: the other jobs did not follow the schedule -- not banked"; touch "logs/.effect_fail_${ARM}"; }
  t293_arm_check "$ARM" "$SL" >> $LOG 2>&1 || { say "  $ARM: not its kind -- not banked"; touch "logs/.effect_fail_${ARM}"; }   # T293-4
  tools/drive/device_reads.sh end "$ARM" "$TIER_NVME" >> $LOG 2>&1
  say "  page cache: $(.venv/bin/python3 tools/drive/pagecache_evictor.py "$LM_DISK_DIR" --verify 2>&1 | tail -1); evictor: $(tail -1 "logs/pagecache_evictor_${ARM}.log" 2>/dev/null)"
  kill "$EV_PID" 2>/dev/null; EV_PID=""
  curl -s --max-time 30 "http://localhost:$LM_PORT/metrics" > "logs/metrics_${ARM}.prom" 2>/dev/null; say "  metrics snapshot: $(grep -c "^vllm:" "logs/metrics_${ARM}.prom" 2>/dev/null) vllm series -> logs/metrics_${ARM}.prom"
  kill $WD 2>/dev/null; kill -TERM $SRV 2>/dev/null; sleep 20; hard_teardown
  # T132 (09-30): the last check runs on the FINISHED arm. T131's Qwen rule arm passed at 300, its estimate left the band at request 752, the
  # client ended before the in-run check at 900, and the check that then failed was ignored -- the arm was banked. Now it is not.  # T132
  N=$(grep -c "200 OK" "$SL" 2>/dev/null || echo 0); [ "${N:-0}" -ge 300 ] && { .venv/bin/python3 tools/guards/effect_gate.py "$ARM" --at "$N" >> $LOG 2>&1 || { say "  EFFECT GATE FAILED on $ARM at the end ($N requests) -- not banked"; touch "logs/.effect_fail_${ARM}"; }; }  # T132
  grep -q "PAGECACHE EVICTOR ACTIVE" "logs/pagecache_evictor_${ARM}.log" 2>/dev/null && grep -qE "total_files=[1-9]" "logs/pagecache_evictor_${ARM}.log" 2>/dev/null \
    || { say "  $ARM: the page-cache evictor did not evict -- its loads may be memory copies; not banked"; touch "logs/.effect_fail_${ARM}"; }
  grep -q "RLKV FUSED COPY FIX ACTIVE" "$SL" 2>/dev/null || { say "  $ARM: the fused-copy fix was not active -- not banked"; touch "logs/.effect_fail_${ARM}"; }  # T168
  [ -s "results/prefetch_ceiling/${ARM}.json" ]
}
lm_run() { # tag disk_on extra_env
  tools/run/arm_banked.sh "$1" "$LM_DISK_DIR" && { say "$1 already banked ON THIS DRIVE — skipping (resume)"; return 0; }
  for ATTEMPT in 1 2 3; do
    lm_arm "$@" && [ ! -f "logs/.effect_fail_$1" ] && { say "  BANKED $1"; .venv/bin/python3 tools/analysis/arm_verdict.py "$1" --lmcache >> $LOG 2>&1 || say "  ARM VERDICT VOID for $1 -- see the lines above; the analysis will refuse the set"; return 0; }
    [ -f "logs/.effect_fail_$1" ] && { say "$1 EFFECT GATE FAILED -- not retried"; rm -f "logs/.effect_fail_$1"; hard_teardown; return 1; }
    say "$1 attempt $ATTEMPT failed; teardown then retry"
    hard_teardown || { say "$1 ABORTING: could not free the GPUs -- logs/T293_HOLD set (the user decides)"; touch logs/T293_HOLD; echo "T293_GPUS_NOT_FREE $1 $(date '+%m-%d %H:%M') the GPUs could not be freed after a failed start; see $LOG" >> logs/ARM_ALERT; return 1; }   # 12-30, as T292-5
  done
  say "$1 GAVE UP after 3 attempts"; return 1
}


phase_$PHASE
# RLKV_T155_CELLS names the cells to run (a smoke: one cell alone); unset = every cell
run_cell() { MNS=$2; SCHED=$3; WORKLOAD=$PWD/data/workload/$4/requests.jsonl; LM_REQS=$6; CUR_KIND=$7   # T293-4: the cell's kind, for its check
  if [ -n "${RLKV_T155_CELLS:-}" ]; then case " $RLKV_T155_CELLS " in *" ${1#$LMP} "*) ;; *) say "cell $1 skipped (RLKV_T155_CELLS=$RLKV_T155_CELLS)"; return 0;; esac; fi
  say "cell $1: B=$2 load=$3 workload=$4 requests=$6 kind=$7"
  lm_run "$1" 1 "$5"; }
ENV_N="$TIMERS_ENV $MINRET_ENV $FIX_ENV"; ENV_A="$TIMERS_ENV $FIX_ENV"; ENV_Z="$TIMERS_ENV $MEASURE_ENV_L $RULE_ENV $PROBE_ENV $FIX_ENV"; ENV_P="$ENV_Z $PREFETCH_ENV"; ENV_O="$ENV_Z $O_ENV"; ENV_G="$ENV_Z $G_ENV"   # T202
ENV_E="$TIMERS_ENV $MEASURE_ENV_L $RULE_ENV $FIX_ENV $OFF_ENV"   # T220: the estimate -- the rule's cuts from constants, no probe
ENV_C="$ENV_G $ROOM_ENV"   # T221: g + the CPU-room check
ENV_D="$ENV_G $DRIVE_ENV"   # T224 (E): g + the drive gate
ENV_F="$ENV_D RLKV_PREFETCH_DRIVE_RECENT_N=3 RLKV_PREFETCH_ABANDON=1 RLKV_PREFETCH_INFLIGHT_MB=512"
ENV_X="$ENV_Z $NOW_ENV"; ENV_J="$ENV_D $NOW_ENV"; ENV_K="$ENV_F $NOW_ENV"; ENV_R="$ENV_Z $NOW_ENV $F_ENV $RR_ENV"   # T239: x = z + the current rate; j / k = d / f on it; r = the throughput rule on it (T187's timing env, no outcome gate, no drive gate)   # T233 (E2): d + the gate that re-opens at once, abandons in-flight promotions when the writer starts, caps bytes in flight
ENV_Q="$ENV_X $PREFETCH_ENV"; ENV_S="$ENV_Z $NOW_ENV $F2_ENV $RR_ENV"   # T240: q = x + the plain preload (arm p's env); s = r with the pinned share 0.5
ENV_H="$TIMERS_ENV $MEASURE_ENV_L $RULE_ENV $LOAD_ALL_ENV $FIX_ENV $PREFETCH_ENV"   # T256: always load + preload -- T179's tf arm (ENV_F there), the pinned share 0.5 as q and j
ENV_J="$ENV_Z $G2_ENV $DRIVE_ENV $NOW_ENV"   # T241: j = T239's j (ENV_D + the current rate: z + T202's gated timing choice + the drive gate) with the pinned share 0.5
TIER_DEV=$(basename "$(findmnt -no SOURCE --target /mnt/tier 2>/dev/null)")   # T260-2 (B): the tier's block device, as /proc/diskstats names it
grep -qE "^ *[0-9]+ +[0-9]+ $TIER_DEV " /proc/diskstats || { say "ABORT: the T260 preflight FAILED -- the tier's device '$TIER_DEV' is not in /proc/diskstats"; exit 1; }
FAST_ENV="RLKV_SCHED_FAST_SPLIT=1"   # T260-2 (A): the cheaper side channel, on every arm that runs the hook
DEVQ_ENV="RLKV_SCHED_DEVQ=1 RLKV_SCHED_DEVQ_DEV=$TIER_DEV RLKV_SCHED_DEVQ_LAT_MS=$DEVQ_LAT RLKV_SCHED_DEVQ_RS_MBPS=$DEVQ_RS RLKV_SCHED_DEVQ_WS_MS=50"   # T260-2 (B): decision 1's arms only
ENV_E="$ENV_E $FAST_ENV"; ENV_H="$ENV_H $FAST_ENV"; ENV_X="$ENV_X $FAST_ENV $DEVQ_ENV"; ENV_S="$ENV_S $FAST_ENV $DEVQ_ENV RLKV_PREFETCH_RR_DEVQ=1"; ENV_Q="$ENV_Q $FAST_ENV $DEVQ_ENV"   # T261-2: the quiet-drive pay on s only
NP_ENV="RLKV_SCHED_DEVQ_NOPROBE=1"; ENV_S="$ENV_S $NP_ENV"; ENV_X="$ENV_X $NP_ENV"; ENV_Q="$ENV_Q $NP_ENV"   # T269-1: the fix on the three decision-1 arms
CPU_LIVE_ENV="RLKV_SCHED_CPU_LIVE=1"; ENV_U="$ENV_S $CPU_LIVE_ENV"   # T276-1: u = slide 56's s + the CPU tier's rate measured live
ENV_W="$ENV_U RLKV_SCHED_CPU_LIVE_NOW=1"   # 12-16: w = u + that rate taken over the last window's loads, not a per-load average
t260_banners() { env $1 RLKV_SCHED_KEY=preflight LMCACHE_MAX_LOCAL_CPU_SIZE=$LM_CPU_GB PYTHONPATH="$PWD/lmcache_hook" .venv_lmcache/bin/python3 -c "pass" 2>&1; }
T260_BAD=""
T293_BAD=""   # T293-3
for K in S H Q; do   # T293-3: the three arms
  case $K in N) E="$ENV_N";; A) E="$ENV_A";; E) E="$ENV_E";; X) E="$ENV_X";; S) E="$ENV_S";; H) E="$ENV_H";; Q) E="$ENV_Q";; esac   # T293-3: + h and q
  OUT=$(t260_banners "$E"); FS=$(echo "$OUT" | grep -c "SCHED FAST SPLIT ACTIVE keep=32"); DQ=$(echo "$OUT" | grep -c "SCHED DEVICE QUIET PRICING ACTIVE dev=$TIER_DEV lat_ms=$DEVQ_LAT ")
  QP=$(echo "$OUT" | grep -c "PREFETCH RATE RULE QUIET-DRIVE PAY ACTIVE"); case $K in S|U|W) [ "${QP:-0}" -ge 1 ] || T260_BAD="$T260_BAD $K(no quiet-drive pay)";; *) [ "${QP:-0}" = 0 ] || T260_BAD="$T260_BAD $K(quiet-drive pay)";; esac   # T261-3
  DQX=$(echo "$OUT" | grep -c "DEVICE QUIET PRICING NOT ACTIVE")
  case $K in N|A) WANT="0 0";; H|E) WANT="1 0";; X|Q|S) WANT="1 1";; esac   # T293-3: T262's wants, with h and q (as the trace runner's)
  CL=$(echo "$OUT" | grep -c "RLKV: SCHED CPU LIVE ACTIVE"); HT=$(echo "$OUT" | grep -c "RLKV H2D TIMER ACTIVE")   # T276-2
  case $K in U|W) [ "${CL:-0}" -ge 1 ] && [ "${HT:-0}" -ge 1 ] || T260_BAD="$T260_BAD $K(no cpu-live / h2d-timer banner)";; *) [ "${CL:-0}" = 0 ] && [ "${HT:-0}" = 0 ] || T260_BAD="$T260_BAD $K(cpu-live banner on a control)";; esac
  say "  T290: arm $K -- cpu-live banner ${CL:-0}, h2d-timer banner ${HT:-0} (want 0 on every arm: T276's u and w are not run)"
  CN=$(echo "$OUT" | grep -c "RLKV: SCHED CPU LIVE NOW ACTIVE window_s=20 min_loads=2")   # 12-16: on w alone
  case $K in W) [ "${CN:-0}" -ge 1 ] || T260_BAD="$T260_BAD $K(no cpu-live-now banner)";; *) [ "${CN:-0}" = 0 ] || T260_BAD="$T260_BAD $K(cpu-live-now banner)";; esac
  NP=$(echo "$OUT" | grep -c "SCHED NO PROBE ON A BUSY DRIVE ACTIVE dev=$TIER_DEV"); NPX=$(echo "$OUT" | grep -c "NO PROBE ON A BUSY DRIVE NOT ACTIVE")   # T267-2
  case $K in X|Q|S|U|W) [ "${NP:-0}" -ge 1 ] && [ "${NPX:-0}" = 0 ] || T260_BAD="$T260_BAD $K(no no-probe banner)";; *) [ "${NP:-0}" = 0 ] || T260_BAD="$T260_BAD $K(no-probe banner)";; esac
  GOT="$([ "${FS:-0}" -ge 1 ] && echo 1 || echo 0) $([ "${DQ:-0}" -ge 1 ] && echo 1 || echo 0)"
  say "  T260: arm $K -- fast-split banner ${FS:-0}, quiet-drive-pricing banner ${DQ:-0} (dev $TIER_DEV), not-active warning ${DQX:-0}; want '$WANT' (fast, quiet), got '$GOT'"
  [ "$GOT" = "$WANT" ] && [ "${DQX:-0}" = 0 ] || T260_BAD="$T260_BAD $K"
  # T293-3: the prefetch of each kind -- the throughput rule on s alone; the plain prefetch at arrival, pinned share 0.5, on h and q; load-every-hit on h alone
  RR=$(echo "$OUT" | grep -c "PREFETCH RATE RULE ACTIVE window_s=20 stale_s=60 min_reads=2 batch=4"); PA=$(echo "$OUT" | grep -c "PREFETCH AT ARRIVAL ACTIVE"); PIN=$(echo "$OUT" | grep -c "pinned at most $(( LM_CPU_GB / 2 )).0 GB of the $LM_CPU_GB GB tier")
  CO=$(echo "$OUT" | grep -c "SCHED COIN MODE ACTIVE p_load=1.00"); NOWB=$(echo "$OUT" | grep -c "SCHED CURRENT RATE ACTIVE"); GB=$(echo "$OUT" | grep -cE "DRIVE GATE ACTIVE|OUTCOME GATE ACTIVE|RATE RULE WARNING|RATE RULE INERT|JUST IN TIME|PINNED MEMORY ACCOUNTING")
  LV=$(echo "$OUT" | grep -cE "PREFETCH LEVERS ACTIVE|PREFETCH WHOLE HIT ACTIVE")   # the timing levers belong to s (T187's env); the plain prefetch has none
  say "  T293: arm $K -- throughput-rule banner ${RR:-0} (want >= 1 on S, 0 on H Q), prefetch-at-arrival banner ${PA:-0} and its pinned share ${PIN:-0} (want >= 1 on H Q), load-every-hit banner ${CO:-0} (want >= 1 on H, 0 on S Q), current-rate banner ${NOWB:-0} (want >= 1 on S Q, 0 on H), timing levers ${LV:-0} (want 0 on H Q), a gate or another task's switch beside it ${GB:-0} (want 0)"
  case $K in
    S) [ "${RR:-0}" -ge 1 ] && [ "${CO:-0}" = 0 ] && [ "${NOWB:-0}" -ge 1 ] && [ "${GB:-0}" = 0 ] || T293_BAD="$T293_BAD S";;
    H) [ "${RR:-0}" = 0 ] && [ "${PA:-0}" -ge 1 ] && [ "${PIN:-0}" -ge 1 ] && [ "${CO:-0}" -ge 1 ] && [ "${NOWB:-0}" = 0 ] && [ "${LV:-0}" = 0 ] && [ "${GB:-0}" = 0 ] || T293_BAD="$T293_BAD H";;
    Q) [ "${RR:-0}" = 0 ] && [ "${PA:-0}" -ge 1 ] && [ "${PIN:-0}" -ge 1 ] && [ "${CO:-0}" = 0 ] && [ "${NOWB:-0}" -ge 1 ] && [ "${LV:-0}" = 0 ] && [ "${GB:-0}" = 0 ] || T293_BAD="$T293_BAD Q";;
  esac
done
[ "$LM_CPU_GB" = 4 ] && [ -z "${T293_BAD:-}" ] || { say "ABORT: the T293 preflight FAILED -- an arm did not announce its prefetch as registered at the 4 GB tier (tier $LM_CPU_GB GB):${T293_BAD:-}"; exit 1; }
[ -z "$T260_BAD" ] && [ -f tools/analysis/analyze_changing_load_pilot.py ] || { say "ABORT: the T260 preflight FAILED -- the fix's switches did not announce themselves as registered on:${T260_BAD:- (the reader is missing)}"; exit 1; }
say "T260/T261/T267/T293 preflight PASSED: fast split on s h q, quiet-drive pricing and no probe on a busy drive on s q (dev $TIER_DEV), not on h; the quiet-drive pay and the throughput rule on s alone; the plain prefetch on h q; load-every-hit on h alone; no CPU-live banner on any arm"
case "$PHASE" in llama) P=l; WL=hiloc4800L;; qwen) P=q; WL=hiloc4800;; llama3) P=t; WL=hiloc4800T3L;; llama31) P=v; WL=hiloc4800T3L;; qwen3) P=w; WL=hiloc4800;; mistral) P=m; WL=hiloc4800MiL;; esac   # T216: the model's arm letter and workload; T231: v = Llama-3.1-8B
TAG="s${LEVEL}b4"; SW="stoch_a_w${LEVEL}"   # T290-1: the level's load tag and schedule
LIST="${LMP}${P}s_${TAG}|4|${SW}|${WL}|2000|S ${LMP}${P}h_${TAG}|4|${SW}|${WL}|2000|H ${LMP}${P}q_${TAG}|4|${SW}|${WL}|2000|Q"   # T293-2: three arms, 2,000 requests each
[ "$ORDER" = reverse ] && LIST=$(echo $LIST | tr ' ' '\n' | tac | tr '\n' ' ')
say "cell order ($ORDER): $(echo $LIST | tr ' ' '\n' | cut -d'|' -f1 | tr '\n' ' ')"
ARMS=""; STOPPED=0   # 12-30, as T292-5: 1 when a hold or an alert ended the cell loop
for C in $LIST; do
  IFS='|' read -r ARM MB LD WL NREQ KIND <<< "$C"
  [ -f logs/T293_HOLD ] && { say "logs/T293_HOLD is set -- $ARM and the cells after it are not started"; STOPPED=1; break; }   # T256 (4); T293-5
  [ -f logs/ARM_ALERT ] && { say "logs/ARM_ALERT is set -- $ARM and the cells after it are not started: $(head -c 160 logs/ARM_ALERT)"; STOPPED=1; break; }   # 12-30, as T292-5
  [ -f logs/GPU_HOLD ] && { say "logs/GPU_HOLD is set -- $ARM and the cells after it are not started"; STOPPED=1; break; }   # 12-30, as T292-5
  [ -f logs/DRIVE_HOLD ] && { say "logs/DRIVE_HOLD is set (the drive keeper stopped an arm) -- $ARM and the cells after it are not started; the user decides"; STOPPED=1; break; }   # 12-04: T276 cl1 went on to its next cell after a drive abort
  case "$KIND" in U) E="$ENV_U";; W) E="$ENV_W";; N) E="$ENV_N";; A) E="$ENV_A";; Z) E="$ENV_Z";; P) E="$ENV_P";; O) E="$ENV_O";; G) E="$ENV_G";; E) E="$ENV_E";; C) E="$ENV_C";; D) E="$ENV_D";; F) E="$ENV_F";; X) E="$ENV_X";; J) E="$ENV_J";; K) E="$ENV_K";; R) E="$ENV_R";; Q) E="$ENV_Q";; S) E="$ENV_S";; H) E="$ENV_H";; esac   # T221
  run_cell "$ARM" "$MB" "$LD" "$WL" "$E" "$NREQ" "$KIND"; ARMS="$ARMS $ARM"
done
# ---------------------------------------------------------------- verify-by-effect per arm, then the table
kconf() { grep -oE "'min_retrieve_tokens': [0-9]+" "$1" 2>/dev/null | grep -oE '[0-9]+$' | sort -n | tail -1; }
wstat() { grep -oE "$1=[0-9]+" "$2" 2>/dev/null | tail -1 | cut -d= -f2; }
wmax() { grep -oE "$1=[0-9]+" "$2" 2>/dev/null | cut -d= -f2 | sort -n | tail -1; }   # T290-6: the scheduler's counters -- the largest over the processes
for ARM in $ARMS; do
  SL=logs/serve_lmcache_${ARM}.log
  say "  $ARM: FUSED COPY FIX banner=$(grep -c 'RLKV FUSED COPY FIX ACTIVE' "$SL" 2>/dev/null) (MUST be > 0), TERM TIMERS banner=$(grep -c 'TERM TIMERS ACTIVE' "$SL" 2>/dev/null) (MUST be > 0), CPU reads=$(wstat term_cpu_reads "$SL"), ENOSPC lines=$(grep -c 'Errno 28' "$SL" 2>/dev/null) (MUST be 0), ttft feed rows=$(wc -l < logs/ttft_feed_${ARM}.jsonl 2>/dev/null || echo 0) (MUST be ~1000), evictor: $(tail -1 "logs/pagecache_evictor_${ARM}.log" 2>/dev/null | cut -c1-80)"
  case "$ARM" in
    *ta_*) say "    ALWAYS-LOAD (LMCache as shipped): rule banners=$(grep -c 'SCHED RULE ACTIVE' "$SL" 2>/dev/null) (MUST be 0) probe banners=$(grep -c 'SCHED PROBE ACTIVE' "$SL" 2>/dev/null) (MUST be 0) min_retrieve_tokens=$(kconf "$SL") (MUST NOT be $K_TOKENS)";;
    *tz_*) say "    RULE + PROBE: sched banner=$(grep -c 'SCHED RULE ACTIVE' "$SL" 2>/dev/null) (MUST be 1) probe banner=$(grep -c 'SCHED PROBE ACTIVE' "$SL" 2>/dev/null) (MUST be 1) measure banner=$(grep -c 'MEASURE MODE ACTIVE' "$SL" 2>/dev/null) (MUST be >= 1) probes=$(wstat sched_probe "$SL") decisions=$(wstat sched_decisions "$SL")";;
    *e_${TAG}) say "    OFFLINE-ESTIMATE RULE (T220): sched banner=$(grep -c 'SCHED RULE ACTIVE' "$SL" 2>/dev/null) (MUST be 1) offline banner=$(grep -c 'SCHED OFFLINE ESTIMATE ACTIVE' "$SL" 2>/dev/null) (MUST be 1) decisions=$(wstat sched_decisions "$SL") offline=$(wstat sched_offline_decisions "$SL") (MUST equal decisions) all=$(wstat sched_load_all "$SL") recompute=$(wstat sched_recompute "$SL")";;
    *p_s16b4) say "    RULE + PRELOAD (T216): sched banner=$(grep -c 'SCHED RULE ACTIVE' "$SL" 2>/dev/null) (MUST be 1) prefetch banner=$(grep -c 'PREFETCH AT ARRIVAL ACTIVE' "$SL" 2>/dev/null) (MUST be >= 1) promoted=$(wstat pf_promoted_keys "$SL") no_room=$(wstat pf_no_room "$SL") outcome banner=$(grep -c 'PREFETCH OUTCOME GATE' "$SL" 2>/dev/null) (MUST be 0)";;
    *g_s16b4) say "    RULE + THE GATED TIMING CHOICE, WINDOW 8 (T202 / T216): sched banner=$(grep -c 'SCHED RULE ACTIVE' "$SL" 2>/dev/null) (MUST be 1) outcome banner=$(grep -c 'PREFETCH OUTCOME GATE ACTIVE target=0.80 window=8' "$SL" 2>/dev/null) (MUST be >= 1) promoted=$(wstat pf_promoted_keys "$SL") refused by the gate=$(wstat pf_skip_outcome "$SL") done=$(wstat pf_outcome_done "$SL") late=$(wstat pf_outcome_late "$SL")";;
    *c_s16b4) say "    G + THE CPU-ROOM CHECK (T221): sched banner=$(grep -c 'SCHED RULE ACTIVE' "$SL" 2>/dev/null) (MUST be 1) outcome banner=$(grep -c 'PREFETCH OUTCOME GATE ACTIVE target=0.80 window=8' "$SL" 2>/dev/null) (MUST be >= 1) cpu-room banner=$(grep -c 'PREFETCH CPU ROOM ACTIVE' "$SL" 2>/dev/null) (MUST be >= 1) stalls=$(wstat pf_cpu_stalls "$SL") refused_room=$(wstat pf_skip_cpu_room "$SL") lmcache_waits=$(grep -c 'No eviction candidates' "$SL" 2>/dev/null) (T220's g: 157) refused_gate=$(wstat pf_skip_outcome "$SL") promoted=$(wstat pf_promote_bytes "$SL")";;
    *d_s16b4) say "    G + THE DRIVE GATE (T224): sched banner=$(grep -c 'SCHED RULE ACTIVE' "$SL" 2>/dev/null) (MUST be 1) outcome banner=$(grep -c 'PREFETCH OUTCOME GATE ACTIVE target=0.80 window=8' "$SL" 2>/dev/null) (MUST be >= 1) drive-gate banner=$(grep -c 'PREFETCH DRIVE GATE ACTIVE' "$SL" 2>/dev/null) (MUST be >= 1) looks=$(wstat pf_drive_checks "$SL") refused=$(wstat pf_skip_drive "$SL") dropped=$(wstat pf_drop_drive "$SL") lmcache_waits=$(grep -c 'No eviction candidates' "$SL" 2>/dev/null) promoted=$(wstat pf_promote_bytes "$SL")";;
    *f_s16b4) say "    G + THE DRIVE GATE v2 (T233, E2): sched banner=$(grep -c 'SCHED RULE ACTIVE' "$SL" 2>/dev/null) (MUST be 1) outcome banner=$(grep -c 'PREFETCH OUTCOME GATE ACTIVE target=0.80 window=8' "$SL" 2>/dev/null) (MUST be >= 1) drive-gate banner=$(grep -c 'PREFETCH DRIVE GATE ACTIVE' "$SL" 2>/dev/null) (MUST be >= 1) looks=$(wstat pf_drive_checks "$SL") refused=$(wstat pf_skip_drive "$SL") dropped=$(wstat pf_drop_drive "$SL") lmcache_waits=$(grep -c 'No eviction candidates' "$SL" 2>/dev/null) promoted=$(wstat pf_promote_bytes "$SL") v2 banner=$(grep -c 'PREFETCH DRIVE GATE v2 ACTIVE' "$SL" 2>/dev/null) (MUST be >= 1) abandoned=$(wstat pf_abandon_drive "$SL") inflight_refused=$(wstat pf_skip_inflight "$SL")";;
    *x_${TAG}|*s_${TAG}) say "    DECISION 1 AT THE CURRENT RATE (T239): sched banner=$(grep -c 'SCHED RULE ACTIVE' "$SL" 2>/dev/null) (MUST be 1) current-rate banner=$(grep -c 'SCHED CURRENT RATE ACTIVE' "$SL" 2>/dev/null) (MUST be >= 1) drive reads heard=$(wstat sched_now_reads "$SL") probes=$(wstat sched_probe "$SL") chunks they read=$(wstat sched_probe_chunks "$SL") | drive-gate banner=$(grep -c 'PREFETCH DRIVE GATE ACTIVE' "$SL" 2>/dev/null) v2 banner=$(grep -c 'PREFETCH DRIVE GATE v2 ACTIVE' "$SL" 2>/dev/null) rate-rule banner=$(grep -c 'PREFETCH RATE RULE ACTIVE' "$SL" 2>/dev/null) (x: 0 0 0; j: 1 0 0; k: 1 1 0; r: 0 0 1) | rule checks=$(wstat pf_rr_checks "$SL") started=$(wstat pf_rr_started "$SL") refused pay/fit/headroom/no-rate=$(wstat pf_rr_skip_pay "$SL")/$(wstat pf_rr_skip_fit "$SL")/$(wstat pf_rr_skip_headroom "$SL")/$(wstat pf_rr_no_rate "$SL") abandoned=$(wstat pf_rr_abandon "$SL") D=$(wstat pf_rr_d_mbps "$SL") MB/s k=$(wstat pf_rr_k_pct "$SL") %";;
    *q_${TAG}) say "    LOAD OR RECOMPUTE + THE PLAIN PRELOAD (T240's q; T293-5): sched banner=$(grep -c 'SCHED RULE ACTIVE' "$SL" 2>/dev/null) (MUST be 1) current-rate banner=$(grep -c 'SCHED CURRENT RATE ACTIVE' "$SL" 2>/dev/null) (MUST be >= 1) preload banner=$(grep -c 'PREFETCH AT ARRIVAL ACTIVE' "$SL" 2>/dev/null) (MUST be >= 1) throughput-rule banner=$(grep -c 'PREFETCH RATE RULE ACTIVE' "$SL" 2>/dev/null) (MUST be 0) promoted=$(wstat pf_promoted_keys "$SL") no_room=$(wstat pf_no_room "$SL") decisions=$(wstat sched_decisions "$SL") all=$(wstat sched_load_all "$SL") recompute=$(wstat sched_recompute "$SL")";;
    *h_s16b4) say "    ALWAYS LOAD + PRELOAD (T256, T179's tf): sched banner=$(grep -c 'SCHED RULE ACTIVE' "$SL" 2>/dev/null) (MUST be 1) load-every-hit banner=$(grep -c 'SCHED COIN MODE ACTIVE p_load=1.00' "$SL" 2>/dev/null) (MUST be 1) preload banner=$(grep -c 'PREFETCH AT ARRIVAL ACTIVE' "$SL" 2>/dev/null) (MUST be >= 1) probe / current-rate banners=$(grep -cE 'SCHED PROBE ACTIVE|SCHED CURRENT RATE ACTIVE' "$SL" 2>/dev/null) (MUST be 0) loaded=$(wstat sched_coin_load "$SL") recomputed=$(wstat sched_coin_rec "$SL") (MUST be 0) promoted=$(wstat pf_promoted_keys "$SL") no_room=$(wstat pf_no_room "$SL")";;
    *vn_${TAG}) say "    ALWAYS-RECOMPUTE (T241): min_retrieve_tokens=$(kconf "$SL") (MUST be $K_TOKENS), rule banners=$(grep -c 'SCHED RULE ACTIVE' "$SL" 2>/dev/null) (MUST be 0)";;
    *va_${TAG}) say "    ALWAYS-LOAD, LMCache as shipped (T241): rule banners=$(grep -c 'SCHED RULE ACTIVE' "$SL" 2>/dev/null) (MUST be 0) probe banners=$(grep -c 'SCHED PROBE ACTIVE' "$SL" 2>/dev/null) (MUST be 0) preload banners=$(grep -c 'PREFETCH AT ARRIVAL ACTIVE' "$SL" 2>/dev/null) (MUST be 0) min_retrieve_tokens=$(kconf "$SL") (MUST NOT be $K_TOKENS)";;
    *z_s16b4) say "    DECISION 1 AS IT IS (the control): sched banner=$(grep -c 'SCHED RULE ACTIVE' "$SL" 2>/dev/null) (MUST be 1) current-rate banner=$(grep -c 'SCHED CURRENT RATE ACTIVE' "$SL" 2>/dev/null) (MUST be 0) probes=$(wstat sched_probe "$SL")";;
    *tn_*) say "    NEVER-LOAD: min_retrieve_tokens=$(kconf "$SL") (MUST be $K_TOKENS), rule banners=$(grep -c 'SCHED RULE ACTIVE' "$SL" 2>/dev/null) (MUST be 0)";;
  esac
done
for ARM in $ARMS; do SL=logs/serve_lmcache_${ARM}.log; say "  T260 $ARM: fast-split banner=$(grep -c 'SCHED FAST SPLIT ACTIVE' "$SL" 2>/dev/null) quiet-pricing banner=$(grep -c 'SCHED DEVICE QUIET PRICING ACTIVE' "$SL" 2>/dev/null) relists=$(wstat sched_split_relist "$SL") devq quiet/busy decisions=$(wstat sched_devq_quiet "$SL")/$(wstat sched_devq_busy "$SL") repriced=$(wstat sched_devq_repriced "$SL") rule_us=$(wstat sched_rule_us "$SL") decisions=$(wstat sched_decisions "$SL")"; done
for ARM in $ARMS; do SL=logs/serve_lmcache_${ARM}.log   # T290-6: the offered load against the slots, and T276's treatment absent
  say "  T290 $ARM: declared $(cat "logs/.offered_load_${ARM}" 2>/dev/null) | arrivals=$(wmax pf_arrivals "$SL") found a free slot=$(wmax pf_skipped_idle "$SL") lookups at arrival=$(wmax pf_sent "$SL") preloads started=$(wmax pf_rr_started "$SL") (s only; at 4 clients nearly every arrival finds a free slot) | cpu-live banner=$(grep -c 'SCHED CPU LIVE ACTIVE' "$SL" 2>/dev/null) (MUST be 0)"
done
say "analysis (the registration is printed before any number)"
.venv/bin/python3 tools/analysis/analyze_stand_ins_december.py --session "$LMP" >> $LOG 2>&1 || say "analysis PENDING -- tools/analysis/analyze_stand_ins_december.py"   # T293-5
[ "$STOPPED" = 1 ] && { echo "=== T293 STOPPED $PHASE $SUFFIX ($ARMS) -- a hold or an alert; the user decides ===" >> $LOG; exit 3; }   # T293-5 (as T292-5)
echo "=== T293 COMPLETE $PHASE $SUFFIX up to $LEVEL clients tier=${LM_CPU_GB}GB ($ARMS) ===" >> $LOG
