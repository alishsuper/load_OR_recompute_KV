# The supporting claims' gaps, closed in text (T157, 2026-10-12)

This file is T157, approved by the user on 10-12: for each in-paper supporting claim (C5, C4, C3, C9, C1, then C10's
decision-time point) it states the open gap and gives the paper text that closes it by citation and wording, with no new run.
Every number in a "Text for the paper" part is traced to a banked note listed under that claim's "Sources" (checked by
`tests/test_supporting_claims_text.py`).

## C5: the LMCache baseline on our tier

**Claim.** LMCache 0.5.4 as shipped, on our drive, is the baseline every result compares against; on Llama-2 its disk tier serves
hits more slowly than recomputing them.

### The gap

One LMCache version on one consumer drive past 90 % of its rated wear: a reviewer may say the drive, not LMCache, made the disk
tier slow. The probe numbers that answer this lived only in a log, and the eviction-crash guard was not disclosed.

### Text for the paper

Every comparison runs against LMCache 0.5.4 as shipped, inside vLLM 0.27.1, with PYTHONHASHSEED=0 so that the scheduler and the
workers hash prefixes alike and LMCache serves its hits. Its disk tier is one consumer NVMe drive that passed 90 % of its rated
wear during the experiments, so a reader may ask whether the drive, not LMCache, made the disk tier slow. We probe the drive alone,
with no engine running, by replaying the tier's own I/O pattern (32 threads that create, read and unlink 8 MB files with O_DIRECT)
at the tier's 400 GB working footprint, and judge each probe against the drive's first probe (2026-09-20: 25th percentile of the
mixed read and write throughput 1.24 GB/s). The latest probe (2026-10-12, at 93 % wear) read 1.31 GB/s with 0 % slow windows over
37 windows; the one before it (2026-10-11, at 89 % wear) read 1.27 GB/s with 0 % slow windows over 36. Both pass: wear did not slow
the drive at its working footprint. Of the 19 probes after the first, 17 passed, one failed on its share of slow windows with the
25th percentile unchanged (2026-09-24, 14 % against a 10 % ceiling; it passed again after TRIM), and one is void because it ran on
top of 361 GB of an arm's leftover files. The tier-cost arms ran before the first probe, on the same drive at lower wear; for them
the evidence is that the model, not the drive, sets the sign. At a disk budget matched to our tier (2 x 200 GB), LMCache's disk
tier costs Llama-2 3,373 ± 105 ms per request over LMCache's own cpu-only mode (T76; 3,245 ± 106 in T49c11) and saves Qwen2.5
2,388 ± 60 ms (T53); on Qwen2.5 it still saves 2,340 ± 56 ms when 82 % of the tier's load is read from the device rather than
the page cache (T96). Cpu-only is not the floor: LMCache's CPU tier is 641 ± 19 ms slower than native vLLM on Llama-2 (T81;
626 ms with a between-session SD of 22 ms over five sessions, T95) and 649 ± 32 ms faster on Qwen2.5 (T84). The configuration
with both of our mechanisms moves between sessions by an SD of 132 ms against cpu-only (six sessions, T95), so we report the
interval across sessions, never one session's point. One defect of LMCache 0.5.4 is guarded in every arm since 2026-09-08: its
disk backend can store a chunk it already holds without serialising that write against its own eviction, after which evicting
the chunk raises FileNotFoundError and kills the engine (reproduced with LMCache's classes alone, nothing of ours loaded, T73);
the guard turns the event into a counted no-op, and the count was 0 in all 251 arms that printed it (197 earlier arms did not
print it).

### Sources

- `results/notes/drive_probe_2026-10-12.md` (the two probes, the baseline, the record, the wear; banked by T157)
- `results/notes/lmcache_ttft_table_2026-09-11.md` (LMCache 0.5.4; T49c11, T76, T53)
- `results/notes/system_model_parameters_2026-09-20.md` (vLLM 0.27.1)
- `results/notes/t96_qwen_pagecache_2026-09-20.md`
- `results/notes/t81_stock_anchor_2026-09-11.md`
- `results/notes/t84_stock_anchor_qwen_2026-09-12.md`
- `results/notes/t95_session_variance_2026-10-01.md`
- `docs/notes/t73_eviction_crash_2026-10-11.md`

## C4: capture is not TTFT

**Claim.** A higher hit rate (capture) does not mean a lower TTFT; the proxy inverts.

### The gap

The claim was shown offline, on captured traces. The live instances that show the same inversion were banked but not cited.

### Text for the paper

The inversion is not only an offline effect; two live instances on our stack show it. First, LMCache's own disk tier on Llama-2:
in T44 the disk arms served 45 % of prompt tokens from LMCache's tiers, yet mean TTFT rose from 7,664 ms (cpu-only) to 12,374 ms,
4,710 ± 127 ms slower per request. Two more sessions repeated it: 4,812 ± 124 ms with the disk arm serving 47.4 % of prompt tokens
against 3.2 % for cpu-only (T46, session w8), and 4,946 ± 127 ms (T46, session w9). Second, our own prefetch pilots on Llama-2 at
the busy load, which move a request's hit from the SSD into the CPU tier while the request waits in line before admission. In T150,
24-26 % of the prefetched requests reached admission with the hit CPU-resident and the rule's CPU loads rose from 21 per arm to
131 and 136, yet requests were slower than never loading, by 620 ms [467, 772] and 664 ms [497, 831] in the two sessions. T152
added three levers (a predictor of the wait, a fit of each promotion to that wait, and a charge for the drive's waiting reads); the
CPU loads were 145 and 221 against 21 in the rule's own arm, and requests were 533 ms [358, 707] and 702 ms [561, 843] slower than
never loading. In both instances more of each hit came from a cache and the requests got slower: the cost sits on the drive's
queue and in the wait before admission, where a capture rate does not look.

### Sources

- `results/notes/lmcache_ttft_table_2026-09-11.md` (T44: 7,664, 12,374, +4,710 ± 127; T46 session w9: +4,946 ± 127)
- `data/task_queue.json` (T44's result: 45 % of prompt tokens; T46's result_w8: +4,812 ± 124, hits 3.2 % / 47.4 %)
- `results/notes/t150_result_2026-10-11.md`
- `results/notes/t152_result_2026-10-12.md` (on main since the deck merge, 1ed13e5)

## C3: six train/serve gaps between cache simulators and serving engines

**Claim.** A policy trained in a cache simulator meets a different system in the engine; we name six gaps between the two.

### The gap

LPC names one of the six (synthetic timestamps) and was not credited, and T74, registered as the sharpest instance, failed its own
test. Recommended wording (below): keep SIX gaps, credit LPC for the timing gap, and report T74 as a failed attempt at a seventh
instance. T74 was never one of the six: its row says "C3 gains no instance" and its note "C3 gains no new instance". Rewording T74
to the capacities where the simulator's curve was monotone would pick sizes after the fact against its registered bar, and
dropping to five gaps would remove a gap that T74 never tested.

### Text for the paper

A policy trained in a cache simulator meets a different system in the engine. We name six gaps between the two, each found by
diffing decisions: log what the engine's evictor saw and chose, then diff it against the simulator's replay of the same requests.
(G1) Constant-live features: per-decision scalars broadcast to every candidate, so a learner fits arbitrary weights to them. (G2)
Unwired provenance: a feature the simulator computes would be constant in the engine. (G3) Action-space subset: the simulator
trains the SSD tier's choice while the engine also ranks DRAM. (G4) Recency semantics: the simulator ages blocks one at a time,
the engine ages request and chunk batches, interleaved. (G5) Metric cadence: an engine counter fires several times per logical
access. (G6) Timing: a deterministic schedule flatters bets on imminent reuse. One of the six has been named before. LPC
(NeurIPS 2025) trains its eviction predictor offline on a held-out half of each trace and states as a limitation that "our
evaluation relies on workloads augmented with synthetic timestamps, which may not fully capture real-world user behavior". That is
G6, and we credit LPC with it. LPC names none of the other five, nor do the other neighbours we read in full (KVP, LCR, and
KVCache Cache in the Wild from ATC'25), and none of the four measures a gap against an engine. We also report an instance that
failed its registered test. T74 asked whether the write-side simulator's LRU model explains why a write policy that passed offline
did not hold live; it required the simulator's P(loaded | gap) to fall monotonically with the gap where the engine's does not. On
one stream scored both ways, the engine's curve was non-monotone (55.7, 42.5, 30.0, 29.5 and 52.7 % over five gap buckets), but
so was the simulator's once its capacity loosened: monotone at 3,200 and 6,400 blocks, neither at 12,800, non-monotone at
25,600. By its registered rule the test failed: the eviction model does not separate the two, the write-side reversal stays an
unexplained empirical fact, and the list gains no seventh instance. None of the six rests on T74.

### Sources

- `docs/paper/WRITEUP.md` (section 6: the six gaps and how each was found)
- `docs/analysis/RELATED_WORK.md` (the LPC row: NeurIPS 2025, trained offline on a held-out trace half, names one gap)
- `docs/analysis/reference_notes/lpc-neurips25.md` (the limitation sentence; grepped in the PDF, see below)
- `data/claims_context.json` (C3's nearest: KVP, LCR, KVCache Cache in the Wild ATC'25, LPC, all read in full)
- `results/notes/t74_lru_model_2026-09-10.md`

The LPC quotation is verbatim in the paper's PDF (reference_papers/lpc-learned-prefix-caching-neurips25.pdf, its limitations
paragraph); the test re-greps it in the PDF text whenever the PDF is present.

## C9: measurement traps, each of which produced a wrong answer

**Claim.** Each trap below produced a wrong answer inside this project before a check caught it; each check is now a test.

### The gap

The list kept growing, and not every entry produced a wrong number: some cost only time (a waiter that matched its own command
line, a side worktree missing its ignored inputs, a commit hook that timed out). A list padded with those reads as a diary, not a
finding.

### Text for the paper

Each trap below produced an answer we reported and then retracted. We keep only those, and leave out the traps that cost time
but no result. Every check is a test in our suite.

| trap | the wrong answer | the check | its test |
|---|---|---|---|
| A custom counter trusted over the engine's own | Our queue counter read the scheduler's queue empty 99.8 % of the time; vLLM's own waiting count showed it non-empty in 995 of 1,041 samples. | Cross-check every custom instrument against the engine's native telemetry. | `tests/test_engine_adapter.py` |
| A per-process hash | Without PYTHONHASHSEED, LMCache's builtin hash differs between the scheduler and the workers, so every LMCache arm before the fix served zero hit tokens and every LMCache number until then was void. | An LMCache arm that served no hit tokens is VOID. | `tests/test_arm_verdict.py` |
| A patch on a path the library never calls | The treatment patched LMCache's asynchronous read path; the engine read through the synchronous one, so a treated arm ran untreated. | Contract tests on the library's real classes, and an effect gate that stops an arm whose treatment counters stay at zero. | `tests/test_lmcache_hook_real.py` |
| A request's wall time read as a price | The prefill cost estimated from each request's wall time read 15x too high: batch sharing and tier hits fold other work into one request's time. | Price prefill from the engine's step samples. | `tests/test_wait_gate.py` |
| One process's stats line | In a multi-process engine the scheduler prints its own, all-zero stats line; a verifier that read it saw a treatment doing nothing. | Take the maximum of each counter over every process's line. | `tests/test_arm_verdict.py` |
| An artefact read as an inversion | On the first drive, warming with foresight looked like an inversion; it came from that version's lookup engine. On the second drive foresight hurts (−234 ± 72) and no warming helps. | Name the drive and the lookup engine in every arm, and re-run a surprising sign on the other drive before reading it. | `tests/test_t43_warming_inversion.py` |
| A rule that stopped measuring | Six LMCache wait-rule arms were read as the rule recovering the tier's cost (2,859 ms in one of them). Their measured rate froze at 831 to 871 MB/s, under the 873 MB/s break-even, and from then on they declined every load: they were never-load arms under the rule's name. | Trace the rule's measured rate over every wait arm before reading it. | `tests/test_wait_arm_trace.py` |
| Cells of one session counted as agreements | A coin pilot on the A100 was read as eight cells agreeing on a flip. The cells of one session share one coin assignment, so the pilot was two draws, and four further sessions did not replicate it. | Judge a coin result by sessions, never by cells. | `tests/test_t145_llama2_idle_coin.py` |

One more retracted answer predates the suite: a per-request oracle choosing the better of two runs showed 40 % headroom,
manufactured from the noise between runs. It is enforced as a method (an oracle bound is computed within one run or from a
simulator, never across runs), not by a test, and the paper lists it with that caveat.

### Sources

- `docs/paper/WRITEUP.md` (section C.4: 99.8 %, 995 of 1,041, the 40 % oracle)
- `data/claims_context.json` (C9: the hash, the patch, the 15x estimate, the stats line, the inversion and its −234 ± 72; C10: 2,859, 831-871 and 873 MB/s)
- `data/risk_register.json` (risk 14: the hashes differed between the scheduler and the workers)
- `results/notes/t141b_a100_result_2026-10-06.md` (the pilot's flip did not replicate; a session is one draw)

## C1: measurement methodology on real hardware

**Claim.** We measure policy-scale effects on real, power-capped consumer GPUs, with the box's own confounds named and held fixed.

### The gap

Risks 1 and 5: every live number comes from one box, and a host effect we found there (the CPU power state) may not carry to
other machines.

### Text for the paper

All live measurements come from one box: two RTX 3090 GPUs and one consumer NVMe drive as the tier. We name the box's own
confound and hold it fixed rather than generalise it: switching the host CPU's power profile from performance to power-saver
moved the SSD-lookup wait 1.58x in an A/B on our own tier stack, so a keeper pins the profile in every arm. We then calibrate the GPU-side terms on one second machine, an A100 pod (T125: Qwen2.5 at TP=1 on both
machines, CPU tier only, four cells). The A100 prices a prefill token 2.64-2.68x cheaper than the 3090 in every cell, and the
price still follows the batch, not the offered load: 115 to 142 us per token from B=4 to B=8, and 115 to 113 from the lighter to
the heavier load. The decision itself was 1.38-1.62x slower on the pod (0.81-0.88 ms against 0.52-0.58 ms), because the lookup
is answered by the host. This is a calibration, not a replication: the pod has no local disk, so there is no SSD term on it, and
no TTFT result is claimed from it. We therefore state the methodology as one box plus one calibration.

### Sources

- `results/notes/t125_a100_twin_2026-09-29.md`
- `results/notes/t114b_host_cpu_2026-09-23.md` (the 1.58x A/B on our own tier stack; the performance profile is the keeper's pin)
- `data/risk_register.json` (risks 1 and 5: the governor pinned in every arm; one box plus one calibration)

## C10: the decision time (point 3 of C10's gap only)

**Claim (the point only).** Deciding costs time, and the rule counts it; under load that time is spent inside the wait.

### The gap

The worst decision took 26-39 ms, so T118's registered bound (10 ms on the maximum) was not met, and the text did not say where
that time is paid. C10's other open points (the tie with the best fixed policy, the CPU-load term) stay with T155 and T156.

### Text for the paper

Deciding costs time, and we measure it rather than assume it away. On the scheduler side a decision costs 2.6-3.8 ms on average
(the lookup's round trip to LMCache's index plus our arithmetic), but its tail is longer than we registered: the worst single
decision in a session took 25.48 to 38.75 ms over five Llama-2 sessions (26.27 ms in T118's first), and 31.21 ms on Qwen2.5 in
T118, so T118's bound of 10 ms on the maximum was not met. Under load this time is not on the request's critical path. A Llama-2
request at the busy load waits about 5 s in line before admission, and when the lookup is issued at arrival instead (T150), its
worst case was 11 to 20.1 ms, inside that wait. At light load there is no wait, and the lookup, about 2.5 ms per request, is paid
on the critical path.

### Sources

- `results/notes/t118_llama_2026-09-25.md` (2.6-3.8 ms mean; 26.27 ms worst; the 10 ms bar)
- `results/notes/t118_qwen_2026-09-25.md` (31.21 ms)
- `results/notes/t127_sched_rule_session2_2026-09-27.md` (38.75 ms)
- `results/notes/t129_sched_rule_session3_2026-09-27.md` (29.33 ms; "worst 26-39 ms")
- `results/notes/t131_sched_rule_session4_2026-09-28.md` (25.48 ms; the four sessions)
- `results/notes/t133_sched_rule_session5_2026-10-01.md` (31.35 ms)
- `results/notes/t150_result_2026-10-11.md` (the wait 5.03-5.07 s at the busy load; lookup max 11 ms and 20.1 ms)
- `results/notes/searching_time_reading_2026-10-09.md` (about 2.5 ms per request at one in flight)
