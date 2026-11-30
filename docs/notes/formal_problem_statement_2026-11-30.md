# The problem, formally (step 22, 2026-11-30)

The 11-30 meeting asked: "make this question very formal" (02:06) and "bring in the concrete assumptions ... different
assumptions may have a different outcome of the decision" (09:39). This note states the two decisions as optimization problems,
lists every assumption with how it holds in our runs, and proves the three properties the rule rests on. It describes the
CURRENT implementation (slide 56's full system: decision 1 at the current rate + FAST_SPLIT + DEVQ + DEVQ_NOPROBE; decision 2 the
rate rule + RR_DEVQ, pinned share 0.5), with code references. Numbers are from slide 56's runs unless stated.

## 1. The system

One serving engine (vLLM 0.27.1) with LMCache 0.5.4 keeps KV in three tiers: GPU memory, pinned CPU memory (4 GB a GPU) and an
NVMe SSD (200 GB a GPU). KV is stored in chunks of C = 256 tokens. Requests arrive into a FIFO waiting queue; the engine admits up
to B = 4 at a time (`--max-num-seqs 4`). Other jobs (co-tenants) share the SSD and the CPU.

For a request i with a prompt of N_i tokens, at admission:

| symbol | meaning | how it is obtained |
|---|---|---|
| n_GPU | prompt prefix already in GPU memory (vLLM's own prefix cache) | vLLM |
| n_CPU | next part of the cached prefix, in CPU memory | LMCache lookup |
| n_SSD | next part of the cached prefix, on the SSD | LMCache lookup |
| b | KV bytes per token per GPU (64 KiB at TP 2 for Llama-3.1 / Mistral, 72 KiB Qwen3) | model geometry |
| p | GPU time per recomputed token under the current load | measured: per-request prefill wall time / tokens, EMA α = 0.1 (`rlkv_sched_rule.py:338`) |
| R_SSD, W_S | SSD read rate and the wait before a read starts | measured: drive reads of the last 20 s; with DEVQ, while /proc/diskstats read latency stays < 5 ms for 3 s the drive is "quiet" and priced no worse than R_SSD^q (2,198 MB/s Llama, 1,376 Qwen3, 2,182 Mistral) and W_S ≤ 50 ms |
| R_PCIe | CPU memory → GPU rate (PCIe) | fixed: 13.47 GB/s, measured once (`H2D_BPS`); the CPU copy rate R_CPU is not measured (step 21) |
| W_q | the request's wait in the queue | predicted at arrival: Ŵ_q = (a + 1) / λ̂, a = requests ahead, λ̂ = recent admission rate (`rlkv_prefetch.py:256`) |
| M | pinned CPU memory a preload may hold | setting: half the CPU tier |

## 2. Assumptions (concrete, with how each holds here)

| # | assumption | in our runs | if it fails |
|---|---|---|---|
| A1 | KV is usable only as a prefix (causal attention), and the cached prefix is ordered GPU, then CPU, then SSD | LMCache's lookup returns a prefix hit; the code takes the CPU chunks as the prefix (`decide`, docstring) | a CPU chunk behind an SSD chunk cannot be used without that SSD chunk; the CPU-only cut shrinks |
| A2 | recompute time is linear in the recomputed tokens at price p | p is a per-token wall time under the current batch, re-measured per request; prompts are 6,752-6,786 tokens, so the per-token cost varies little between requests | for very different prompt lengths attention's quadratic term makes p length-dependent |
| A3 | a load from a tier costs a fixed wait plus bytes over a rate; the CPU part then the SSD part, not overlapped with each other or with recompute | LMCache 0.5.4's retrieve is blocking (T117) | with overlapped loads the cost is a max, not a sum: loading would pay more often |
| A4 | the measured terms change slowly compared with one decision | p: EMA over requests; R_SSD, W_S: 20-s windows plus a 1-s drive flag; a load takes 0.1-1 s | a sudden change (a writer starting) is seen one window late: the 1-s flag bounds that |
| A5 | the per-hit decision is greedy: it minimizes this request's time, not the others' | the delay one load or recompute imposes on the other admitted requests is not priced | the system-level objective (mean TTFT over all requests) needs the admission order: step 25 |
| A6 | decode is negligible next to prefill | 16 output tokens a request: 0.37 % of the tokens the GPU processes (4,330 prefill tokens computed per request) | long outputs: p must exclude decode (a prefill-decode split makes it so: step 24) |
| A7 | the queue is FIFO and its wait is predicted by Little's law | median actual / predicted wait 1.00 (p10 0.55-0.61, p90 1.17-1.20); 20-24 % of requests are admitted before 0.8 Ŵ_q | an early admission ends a preload unfinished; the rest is decided again at admission (Prop. 4) |
| A8 | the workload: multi-user RAG, closed loop, shared documents | up to 16 clients; 2 documents from 200 + a question; 86 % of requests hit (~60 % of prompt tokens) | other reuse patterns: step 23 (Mooncake conversation and tool-agent traces) |
| A9 | one node; the SSD and CPU are shared with other jobs; the CPU and PCIe rates are fixed | R_PCIe measured once; R_CPU falls back to R_PCIe. BROKEN with the CPU busy (logs, 11-30): loads served whole from CPU memory run at 9.3-9.8 GB/s a GPU quiet but 0.7-0.8 GB/s with the CPU job on (one document 23-25 ms vs 280-316 ms; priced 16 ms) | the CPU part is priced 12-20x too cheap; it still paid (3-4x margin) but a busier CPU crosses the break-even: step 21 |

## 3. Decision 1: what to load at admission

Let h = n_CPU + n_SSD be the hit beyond the GPU's prefix. A **cut** c ∈ [0, h] loads the first c tokens of the hit and recomputes
the remaining h − c (tokens beyond the hit are recomputed whatever c is, so they cancel). Under A1-A3 the time of cut c is

    T(c) = L(c) + p · (h − c)

    L(c) = c · b / R_PCIe                                            for 0 ≤ c ≤ n_CPU
    L(c) = n_CPU · b / R_PCIe + W_S + (c − n_CPU) · b / R_SSD               for n_CPU < c ≤ h

**Problem D1.**  c* = argmin over c in [0, h] of T(c).

**Proposition 1 (three cuts suffice).** Some minimizer of T lies in {0, n_CPU, h}.

*Proof.* On [0, n_CPU], T is linear in c (slope b/R_PCIe − p), so its minimum there is at 0 or n_CPU. On (n_CPU, h], T is linear
(slope b/R_SSD − p) and T(n_CPU+) = T(n_CPU) + W_S ≥ T(n_CPU), since W_S ≥ 0; so its minimum over (n_CPU, h] is at h or is not below
T(n_CPU). Hence min T is attained at 0, n_CPU or h. □

(In chunks: c ranges over multiples of C; the same argument holds on the grid.) The implementation prices exactly these three
cuts (`_cands`, `rlkv_sched_rule.py:430`).

**Corollary 1 (when each part pays).**
- The CPU part pays iff R_CPU > b/p (R_CPU: the measured rate of a load from CPU memory, at most R_PCIe). Priced at the link,
  b/R_PCIe = 4.9 µs a token against p ≈ 285 µs (~58×). Measured in slide 56's logs (11-30): ~7 µs a token with the CPU quiet
  (margin 34-42×) but ~85 µs with the CPU busy (margin 3-4×, p10 2-3×): the CPU part still pays, by far less (step 21).
- Given the CPU part, the SSD part pays iff n_SSD · (p − b/R_SSD) > W_S, that is

      R_SSD > R*(n_SSD) = b / (p − W_S / n_SSD),    and R*(n_SSD) → b/p as W_S/n_SSD → 0.

  With p ≈ 285 µs, b/p ≈ 230 MB/s a GPU: a quiet drive (2,198 MB/s) is far above it; a drive beside the writer (median 24-78
  MB/s) is below it. The break-even rises for short hits (small n_SSD) and long waits (large W_S).

**Proposition 2 (robustness to estimation error).** Let T̂ be the estimated times, with |T̂(c) − T(c)| ≤ ε T(c) for the three
cuts, and let the rule pick ĉ with T̂(ĉ) ≤ T̂_min / (1 − τ) (the tie rule: within τ = 0.10 of the best, the cut that loads
less). Then

    T(ĉ) ≤ (1 + ε) / ((1 − ε)(1 − τ)) · T(c*).

*Proof.* T(ĉ) ≤ T̂(ĉ)/(1 − ε) ≤ T̂_min/((1 − ε)(1 − τ)) ≤ T̂(c*)/((1 − ε)(1 − τ)) ≤ (1 + ε) T(c*)/((1 − ε)(1 − τ)). □

So with 10 % estimation error the chosen cut costs at most ~1.36× the best one, and only when the cuts are close. Where they
are far apart (a busy drive: 24-78 MB/s against a 230 MB/s break-even) the choice is right for any ε below the gap.

## 4. Decision 2: preload while the request waits

At arrival of request i with an SSD part of B = n_SSD · b bytes, a queue of preloads with Q bytes outstanding, and the drive's
current rate D (with the preload efficiency k, priced at R̂ = k·D; while the drive flag reads quiet, the pay test uses
max(R̂, R_SSD^q)), decision 2 starts the preload iff all four hold (`_rate_rule_start`, `rlkv_prefetch.py:548-600`):

    P1 (pays)      B / R̂ < (1 − τ) · p · n_SSD                      the drive time is below the recompute time it saves
    P2 (fits)      W_S + (Q + B) / R̂ ≤ φ · Ŵ_q,  φ = 0.8          it ends inside most of the predicted wait
    P3 (headroom)  every queued preload still meets its own deadline with this one added
    P4 (room)      pinned bytes + B ≤ M

In flight it re-checks every 4 chunks and stops when the rest no longer fits before the predicted admission.

**Proposition 3 (what a finished preload buys).** If the preload ends before admission, decision 1 at admission sees the
part in CPU memory, and the request's load-or-recompute time falls from min(W_S + B/R_SSD, p·n_SSD) to B/R_PCIe. On a quiet drive
(Llama, a 3,328-token document, 0.2 GB a GPU) that is ~0.15 s to ~0.02 s; beside the writer, P1 refuses (the drive time
exceeds the recompute time).

**Proposition 4 (admission never waits for a preload).** At admission decision 1 prices what is in CPU memory at that
moment and what is still on the SSD, as in Section 3; it never waits for a preload. With what has reached CPU memory, its
options are no worse than without the preload. CORRECTED 11-30 (the step 26 replay): an unfinished preload is NOT stopped at
admission (RLKV_PREFETCH_STOP_AT_ADMISSION is off; `before_admission`, `read_batches`, `rlkv_prefetch.py:729-760, 869`). It
keeps reading unless the rest no longer fits the predicted admission (`rr_keep_going`), its chunks reach CPU memory only when
its read ends, and nothing of it stays pinned (pf_stale). So its reads can compete with the admission's own load of the same
part. In slide 56's runs that happened 10-16 times a run (pf_stale, TP0) out of 862-887 preloads started. A preload's other
costs are external: drive time other loads could have used (bounded by P1 and P3) and pinned memory (bounded by P4).

## 5. What the statement leaves open (the plan's steps)

1. **The externality (A5).** Both decisions are per request. The system objective is the mean TTFT over all requests:
   min over the admission order and the cuts of Σ_i (W_q,i + T_i(c_i)). A load that stalls the step and recomputed tokens that
   share the batch change the others' waits. This is where the admission order enters (step 25).
2. **Just-in-time preload (A7, P4).** A preload pinned at arrival holds memory for the rest of the wait: a median of 9-10 s
   after a 0.65-0.7 s read in slide 56's runs; 230-250 times a run (quiet and CPU-busy phases) a preload found no room. Starting
   it at Ŵ_q − (its read time + a margin) frees that memory, at the risk the early admissions (20-24 % before 0.8 Ŵ_q) end it
   unfinished: step 26.
3. **R_CPU and R_PCIe live (A9):** step 21.
4. **Other workloads (A2, A8):** step 23.

## 6. Where each result is shown

Slide 15 carries the model's notation; slides 9-10 decision 1's three cuts (Proposition 1); slide 12 / new 13 decision 2's
checks P1-P2; slide 56 the result. Proposition 2's bound is new (not on a slide); Corollary 1's numbers are the R* = b/p of
slide 15.
