# Baselines

The four policies our rule is compared against. Each is a **configuration** of the same engine (vLLM 0.27.1 + LMCache 0.5.4) and
of our hook (`lmcache_hook/`), not a separate code base: every baseline runs on the same engine, model, workload, load schedule
and SSD as our system, in the same session, and only the settings below differ -- so a difference in TTFT comes from the policy,
not from a different implementation. The settings are exactly what the runners set (every arm's full environment:
`config/arms_ttft_under_changing_load.md`; `tests/test_baseline_settings_match_the_runs.py` checks each file against it).

| baseline | settings file | where its behaviour comes from |
|---|---|---|
| always load (LMCache as shipped) | [`always_load.env`](always_load.env) | LMCache's default: every hit is loaded |
| always recompute | [`always_recompute.env`](always_recompute.env) | LMCache's own `min_retrieve_tokens` set above every hit |
| offline estimate (after Mooncake) | [`offline_estimate.env`](offline_estimate.env) | `lmcache_hook/rlkv_sched_rule.py`, the `OFFLINE` switch: our rule priced from constants fitted before the run |
| load + preload (after CachedAttention) | [`load_and_preload.env`](load_and_preload.env) | `lmcache_hook/rlkv_sched_rule.py` (`COIN = 1.0`: load every hit) and `lmcache_hook/rlkv_prefetch.py` (preload at arrival, no checks) |

To run one by hand, start the engine with the file's settings in its environment (`config/README.md` has the serve command), e.g.
`set -a; . baselines/always_recompute.env; set +a`. The offline estimate's file sets Llama-3.1-8B's two constants and lists the
other models'. In every file: `RLKV_FUSED_COPY_FIX=1` (our correct CPU<->GPU copy for vLLM's fused KV layout -- LMCache 0.5.4's
own is broken) and `RLKV_TERM_TIMERS=1` (accounting only).

## Always load -- LMCache as shipped (arm `a`)
LMCache's default: every cache hit is loaded from wherever it is (GPU, CPU memory, SSD), never recomputed. Nothing of ours decides.

    RLKV_TERM_TIMERS=1 RLKV_FUSED_COPY_FIX=1

Source: LMCache (Liu, Yao, Cheng, Jiang et al., Tensormesh + University of Chicago), arXiv 2510.09665; github.com/LMCache/LMCache.
Our notes: `docs/analysis/reference_notes/lmcache-paper-2510.09665.md`.

## Always recompute (arm `n`)
No hit is ever loaded: LMCache's own threshold is set above every hit (the context window), so every prompt token is recomputed.
Nothing of ours decides.

    RLKV_TERM_TIMERS=1 LMCACHE_MIN_RETRIEVE_TOKENS=8192 RLKV_FUSED_COPY_FIX=1

## Offline estimate, Mooncake-style (arm `e`)
Our rule's three cuts priced from constants fitted BEFORE the run (no live measurement, no queue term, no probe): the GPU's price
per token and the SSD's rate from earlier quiet runs of the same model on the same drive, as Mooncake's scheduler compares an
estimated transfer time with an estimated prefill time (its Algorithm 1).

    RLKV_TERM_TIMERS=1 RLKV_LMCACHE_GATE_BYTES=268435456 RLKV_LMCACHE_GATE_MODE=measure RLKV_LMCACHE_PREFILL_US_PER_TOKEN=300
    RLKV_LMCACHE_WAIT_FINISHED=1 RLKV_SCHED_RULE=1 RLKV_SCHED_TIE_FRAC=0.10 RLKV_SCHED_STALE_S=60 RLKV_FUSED_COPY_FIX=1
    RLKV_SCHED_OFFLINE=1 RLKV_SCHED_OFFLINE_P_US=<model> RLKV_SCHED_OFFLINE_RS_MBPS=<model> RLKV_SCHED_OFFLINE_WS_MS=0
    RLKV_SCHED_OFFLINE_T0_MS=60 RLKV_SCHED_OFFLINE_RC_MBPS=0 RLKV_SCHED_FAST_SPLIT=1

Constants (price per token, SSD rate): Llama-3.1-8B 243 us / 2,198 MB/s; Qwen3-8B 267 us / 1,376 MB/s; Mistral-7B 267 us /
2,182 MB/s. Source: Mooncake (Qin et al., Moonshot AI + Tsinghua), USENIX FAST 2025 and arXiv 2407.00079. Our notes:
`docs/analysis/reference_notes/mooncake-fast25-qin.md`, `mooncake-2407.00079.md`.

## Load + preload, CachedAttention-style (arm `h`)
Every hit is loaded at admission (our scheduler hook forced to "load" on every hit), and every waiting request's SSD part is
preloaded into CPU memory at arrival, as far as CPU memory allows, with no check of time or of the drive.

    RLKV_TERM_TIMERS=1 RLKV_LMCACHE_GATE_BYTES=268435456 RLKV_LMCACHE_GATE_MODE=measure RLKV_LMCACHE_PREFILL_US_PER_TOKEN=300
    RLKV_LMCACHE_WAIT_FINISHED=1 RLKV_SCHED_RULE=1 RLKV_SCHED_TIE_FRAC=0.10 RLKV_SCHED_STALE_S=60 RLKV_SCHED_COIN=1.0
    RLKV_SCHED_COIN_SEED=165 RLKV_FUSED_COPY_FIX=1 RLKV_PREFETCH_AT_ARRIVAL=1 RLKV_PREFETCH_PIN_FRAC=0.5 RLKV_PREFETCH_TTL_S=120
    RLKV_PREFETCH_MIN_AHEAD=1 RLKV_SCHED_FAST_SPLIT=1

Source: CachedAttention / AttentionStore (Gao et al., NUS + SJTU + Huawei Cloud), USENIX ATC 2024, arXiv 2403.19708. Our notes:
`docs/analysis/reference_notes/cachedattention-2403.19708.md`.

## Not baselines but our own ablations on the same slide
Decision 1 alone (arm `x`: `config/decision1.env`) and decision 1 + the plain preload (arm `q`: decision 1 + the four
`RLKV_PREFETCH_AT_ARRIVAL / PIN_FRAC / TTL_S / MIN_AHEAD` settings, no pays or fits test). The full system (arm `s`) is
decision 1 + decision 2 (`config/decision1.env` + `config/decision2.env`).
