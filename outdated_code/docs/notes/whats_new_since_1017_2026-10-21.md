# What is new since 10-17 -- a digest for the report (written Wed 2026-10-21 01:00; refreshed 16:30 with T181, T183's Llama-2 half and the 13-slide deck)

Everything below is banked, noted and on the 11-02 deck (`slides/11022026`, renamed from 10262026 on 10-26, slides 0a-0c, 19 main slides and 23 appendix slides, every slide
dated; `tools/fig_1019.py` draws it, `slides/11022026/render.sh` renders svg, png and the pptx). The notes named here are the
sources of every number; each slide's SOURCES list in `tools/fig_1019.py` names them too.

## The deck as it stands (slides 0a-0c and 19 main slides, 23 appendix; 10-23: problems 1 and 2, parts 1 and 2 merged, so two problems, two parts, two decisions; the user, 10-21 18:20: the model, where/when, the novelty, then each part with its experiments; 10-22: the words first, the problem first, the setup and the floors before the results)

0a. The words, first: a request's life (arrival, the queue, prefill, decode), the prefill as a picture (one pass over the prompt, out
come the KV cache and the first token; what it costs), the time to first token. 0b. The words, second: the KV cache and its tiers, a
hit as a picture (the seen part, the new tokens; the load lane, the recompute lane); for people who never heard of them (the user, 10-22).
0c. The words, third: the waiting queue (where a request waits when the batch is full, the expected wait from the queue's length and drain
rate), how long the wait is (measured), and why it can hide a load (a read started at arrival finishes inside it) (the user, 10-23).
1. The problem: a cached hit can be loaded or recomputed and today's systems fix the answer (LMCache as shipped, Mooncake, MTDS,
SGLang HiCache). 2. What is new, and the experiment that shows it: one rule in three parts, prose. 3. Where and when the rule
decides: two lanes, the request's path, two decision diamonds, the data feeding each. 4. The model: two paths to the first token,
one choice, the wait that hides a load. 5. Experiment setup: two GPUs, one SSD, three models, four loads, and how a result is judged (the
10-09 deck's slide 7 brought to today; the user, 10-22). 6. Part 1: the rule reads the state at the hit and decides per hit -- then 7
the floors of the five terms and how each is computed (the 10-09 deck's slide 8, three models; the user, 10-22), 8-10 the five
terms on each model (Llama-2, Qwen2.5, Llama-3), 11 three models, two paths (the flip with the KV bytes per token; the few-loads run
in the drive card: no flip from fewer loads), 12 time to first token: the rule against LMCache as shipped and never-load on three
models, in seconds (the two overloaded rows and the trace row measured; the two trace rows coming), 13 the searching time (T188 fills
its two dashes), 14 another job writes to the same SSD, the state changing within a run
(Llama-2 measured: beats as shipped by 17.5 s, trails never-load by the probe's cost, 1.5 s; T191 prices the probe). 15. Part 2: the
wait can hide a load; the rule hides one where loading pays -- then 16 the waiting queue per request, 17 what the wait hides, measured on three
models, 18 the wait used by the rule (T185 banked; T186's cells placeholders until they bank), 19 why the wait hides what it hides.
20. Where we stand, what runs next (the queue to T191), the hardware ask. Appendix: A1 the third-choice design, A2 the two decisions
in words, A3-A9 the proposition slides (pre-copy-fix numbers; backup), A10-A12 the prefetch pilots (backup), ..., A21 the copy fix.

## Results banked since 10-17, by the slide they feed

| task (banked) | what it measured | the reading | slide |
|---|---|---|---|
| T173 (10-18) | slide 4's last cells re-timed on our copy | a correct copy adds +10.9 / +9.8 us per token on Llama-2 (idle / light), +3.6 / +3.5 on Qwen2.5; no verdict moves | 8, 9 |
| T174 (10-18) | Qwen2.5's SSD load at one in flight and at B = 8 | flat: 20.6 / 20.5 / 21.0 us per token (57 KB per token never congests the drive) | 9 |
| T176 (10-20) | Llama-3's five terms at every column, 28 of 28 arms | SSD load 32-72 us per token against 213-325 to recompute (3-7x cheaper at every column); CPU load 6.7 flat; the decision 3.2 ms idle, 6.0-6.8 ms under load | 10 |
| T175 (10-18) | the Llama-3 control on Llama-2's two GPUs | CONFIRMS: loading beats recomputing on Llama-3 (d = -1,136 / -1,031 ms) where Llama-2 recomputes (+1,029 / +1,785): the KV bytes per token flip it, not the GPU count | 11 |
| T177 (10-20) | the rule against both fixed policies on Llama-3, busy and overloaded | CONFIRMS both bars at both loads: busy 7.29 / 4.67 / 4.62 s (never-load / the rule / as shipped), overloaded 40.13 / 25.41 / 25.46 s; the rule ties the better policy within 50 ms and beats never-load by 2.6 and 14.7 s | 12 |
| T183, Llama-2 half (10-21 16:21) | the rule against both fixed policies on Llama-2 at the overloaded load, two sessions | never-load stays the better fixed policy (42,434 / 42,717 ms); the rule 42,871 / 42,741: +437 / +24 ms against never-load, so the registered tie bar (+300 ms in both) holds in one run of two, (1) INCONCLUSIVE; -21,039 / -21,385 ms against as shipped (63,910 / 64,126), (2) CONFIRMS; on the slide 42.58 / 42.81 / 64.02 s; the Qwen2.5 half runs tonight | 12 |
| T183, Qwen2.5 half (10-21 20:36) | the same on Qwen2.5 at the overloaded load, two sessions | as shipped stays the better fixed policy (21,116 / 21,087 ms); the rule 21,135 / 21,142: +12 / +55 ms against as shipped, (1) CONFIRMS; -17,025 / -16,902 ms against never-load (38,143 / 38,044), (2) CONFIRMS; on the slide 38.09 / 21.14 / 21.10 s; no flip from busy to overloaded on any of the three models | 12 |
| T180 (10-21 23:34) | Llama-2 with one hit in ten loading (the coin at 0.1): does the path flip inside one model? | REFUTES: loaded minus recomputed +1,483 [+162, +2,803] and +2,619 [+1,197, +4,041] ms; the SSD load 873 / 1,654 us per token, no quieter than 688 at the coin of 0.5, because LMCache's stores (2.2 TB per arm) keep the drive busy whatever the loads do; the flip inside Llama-2 cannot come from fewer loads at this load | 11 |
| T182 (10-22 04:49) | the rule under the Mooncake conversation trace at its own arrivals, Qwen2.5, two sessions | CONFIRMS both: the rule - as shipped +18 / +17 ms, the rule - never-load -1,148 / -1,134 ms (3,696 / 2,547 / 2,529 and 3,669 / 2,535 / 2,518 ms); as shipped stays the better policy; the engine kept up in every arm; on the slide 3.68 / 2.54 / 2.52 s | 12 |
| T168 (10-17) | a second writer on the SSD, Qwen2.5, on our copy | CONFIRMS: the rule beats the better fixed policy by 1,364 / 1,276 ms and LMCache as shipped by 6,384 / 6,577 ms a request; the better fixed policy flips with the drive | 15 |
| T178 (10-20) | the same on Llama-3 | CONFIRMS: -531 / -543 ms against the better fixed policy, -7,377 / -7,296 against as shipped; with a LAG in the quiet half (the rule lands at 6,641 between always-load 4,964 and never-load 7,781): the measured rate recovers late on 128 KB per token | 15 |
| T184 (10-22 17:30) | the same on Llama-2 (512 KB per token), two sessions | bar (1) REFUTES: the rule 9,183 / 8,969 ms against never-load 7,601 / 7,558 (+1,582 / +1,411: its probes, 128 MB a chunk, on the saturated drive, LMCache's blocking read holding the engine); bar (2) CONFIRMS: -17,530 / -17,525 against as shipped 26,712 / 26,493 | 15 |
| T185, Llama-3 half (10-23 00:20) | the preload as the rule's own choice on Llama-3: never-load / the rule / as shipped / the rule + the preload at arrival, two sessions | CONFIRMS both: the rule + preload 4,079 / 4,063 ms against the rule alone 4,741 / 4,618 (-662 / -555) and as shipped 4,634 / 4,504 (-556 / -441); 97 % of the preloaded hits wholly in CPU memory at admission | 19 |
| T185, Qwen2.5 half (10-23 05:20) | the same on Qwen2.5, two sessions | REFUTES both, as expected: the rule + preload 3,684 / 3,692 ms against the rule alone 3,723 / 3,732 (-38 / -40) and as shipped 3,720 / 3,718 (-37 / -26); every preloaded hit in CPU memory at admission; 0.09 s to gain on this model | 19 |
| T165 (10-17) | what the wait hides, measured on Llama-2 (every hit loaded, with and without the preload at arrival) | REFUTES both: the wait hides a fifth of the load (SEEN / T_SSD 0.80 / 0.77) because the preloads queue on the drive; the model max(0, T_SSD - W_q) optimistic by +360 / +354 us per token; prefetch at arrival still cuts TTFT by 982 / 1,184 ms | 18 |
| T169 (10-17) | the same on Qwen2.5 | half hidden (0.45 / 0.46, INCONCLUSIVE), little to hide (-85 / -94 ms); the model REFUTES (+7) | 18 |
| T179 (10-20) | the same on Llama-3 | three quarters hidden (0.24 / 0.29, INCONCLUSIVE at the 0.25 bar); the model optimistic by +10 / +16 (INCONCLUSIVE); prefetch at arrival -789 / -744 ms of 4,824 / 4,765 (16 %) | 18 |
| T171, T172 (10-17) | the waiting queue read off-GPU on T165's and T169's arms | the room for reordering admissions: 484 / 518 ms on Llama-2 (gate OPEN), 4 / 3 ms on Qwen2.5 (CLOSED); a finished preload hides 91 % of a Llama-2 load, an unfinished one costs 1.4x no preload; the preload queue explains 28-39 % of the model's miss (REFUTES) | 20 |
| T179 (10-20) | the same readings on Llama-3 | 50 / 32 ms (CLOSED); a finished preload hides 92 %, an unfinished one costs about a load with no preload (the preloads do not crowd the drive at 128 KB per token) | 20 |
| T170 smoke (10-18) | the measured defer on the real engine | built and WORKS (deferrals mean 2.7 s, longest 11.6 s); its pilot is T181 (next row) | 3, 21 |
| T181 (10-21 10:09) | the measured defer's pilot on Llama-2: never-load / the preload / + stop at admission / + SGLang's fixed timeout / + our measured defer, two sessions of five arms | REFUTES both bars: deferring admission does not make the preload pay (+206 / +120 ms against never-load); the measured bound does not beat the fixed timeout (-204 / -20 ms); on Llama-2 every preload variant stays behind never-load, so the defer is closed there -- the path forward is the preload where loading pays (T185) and the timing choice (T186) | 17, 20, 21 |
| readings (10-20) | the waiting time and the searching time per request, three models, read offline from banked arms | `results/notes/waiting_time_reading_2026-10-20.md`, `results/notes/searching_time_reading_2026-10-20.md` | 13, 17, A1 |

Notes: `results/notes/t1NN_result_2026-10-DD.md` for each task above; registrations in `docs/notes/` (every bar set before the run).

## The three-model picture, in one paragraph

One rule, reading the drive's state at the hit, ties the better fixed policy on each model (within 65 ms at the busy load; at the overloaded load within 65 ms on Llama-3 and +24 / +437 ms on Llama-2, one run of two over the +300 ms bar) and beats the other
by 2.6 to 21.4 s a request (slide 12). Which fixed policy is better differs by model: never-load on Llama-2 (512 KB per token,
the SSD load 8x its floor at the busy load), always-load on Llama-3 (128 KB) and Qwen2.5 (57 KB) -- the same two GPUs for
Llama-2 and Llama-3, so the bytes per token flip it, not the hardware (slide 11). When another process writes to the drive, the
better fixed policy flips with the drive and the rule beats both on Qwen2.5 and Llama-3; on Llama-2 never-load stays the better policy and the rule lands 1.5 s behind it, paying
for its probes on the saturated drive, while 17.5 s ahead of as shipped (slide 14). The waiting queue hides a fifth
of a Llama-2 load, half of a Qwen2.5 one and three quarters of a Llama-3 one (slide 17): it pays only where the preloads do not
congest the drive; the room for reordering admissions is 484 / 518 ms on Llama-2 and under 50 ms on the other two (appendix A2, moved from the main deck 10-23).

## Running and queued (the engine is busy through Saturday night; the user's order of 10-20 and 10-21; ETAs of 10-22 12:45)

| task | what it runs | the slide it fills | ends about |
|---|---|---|---|
| T186 (banked 10-23 19:50) | the rule with the timing choice (start the preload only where the measured wait and the drive's rate say it fits), three models, two sessions each | 18 (the "+ timing" and "preloaded" columns): Llama-3 CONFIRMS (ties the plain preload, +19 / -9 ms, every hit preloaded), Qwen2.5 CONFIRMS as a tie (+18 / +4 ms), Llama-2 REFUTES as expected (+317 / +818 ms vs the rule alone; 0.88 / 0.89 preloaded: the fit priced a preload at its reads' rate while one completes at 180 MB/s); the three-model share bar INCONCLUSIVE -- results/notes/t186_result_2026-10-23.md | done |
| T189 (banked 10-24 00:21: CONFIRMS, +299 / +387 ms within the 1 % bar, 423 / 422 ms, both sessions) | the Llama-2 overloaded tie re-run: never-load and the rule, two sessions, the bar 1 % of never-load's mean | 12 (the Llama-2 overloaded row, now INCONCLUSIVE, and its footnote) | Sat 05:00 |
| T188 (banked 10-25 09:28: Qwen2.5 0.67 ms, max 1.18; Llama-3 0.67 ms, max 1.46; a reading, no bar) | LMCache's own lookup at one in flight: two never-load arms at the light load, Qwen2.5 and Llama-3 | 13 (the two dashes, both filled) | Sun 09:28 |
| T190 (banked 10-25 02:06: Llama-3 CONFIRMS both; Llama-2 REFUTES bar 1, 0.47 s behind never-load, bar 2 INCONCLUSIVE) | T182's trace replay on Llama-3 and Llama-2, at the trace's own arrivals, two sessions each | 12 (the two trace rows marked "T190, runs Sat") | Sat 20:00 |
| T191 (banked 10-24 05:51: REFUTES both bars; the priced probe halves the loss to 0.86 s behind never-load, past the +500 ms bar) | the probe priced on Llama-2 with another job on the SSD (T184's design; never-load and the rule + the priced probe: the interval between probes at least 100 times a chunk's expected read, capped at 300 s), two sessions | 15 (a row under Llama-2, the third card) | Sun 00:30 |
| T187 (banked 10-24 13:19: Llama-3 CONFIRMS both bars, ties the preload; Llama-2 REFUTES both, +1.4 s; registered 10-23 17:00) | the timing choice at the FULL promotion rate, whole hits only, on Llama-2 (beside the rule alone) and Llama-3 (beside the plain preload), two sessions each -- T186's fit priced a preload at its reads' rate (1.3-3.2 GB/s) while one completes at 165-180 MB/s on Llama-2 | 18 (the T186 card; the Llama-2 row if it pays) | Sun 10-25 06:00 |
| T192 (banked 10-25 06:19: CONFIRMS both bars; the rule 0.16 s from never-load, 18.7 s ahead of as shipped) | the probe priced from its LAST read on Llama-2 with another job on the SSD (T191's design, `RLKV_SCHED_PROBE_LAST=1`): the interval rose to the 300 s cap under the writer, 15-17 probes a run instead of 90-95 | 14 (the Llama-2 block, its reading and verdict, the third card, the title and takeaway; the closing slide) | Sun 06:19 |
| T193 (banked 10-25 14:03: bar 1 INCONCLUSIVE, -51 / +302 ms against the +300 bar; bar 2 CONFIRMS, 0.81 / 0.81 of started preloads done) | the timing choice gated on measured outcome on Llama-2: refuse new preloads while fewer than 80 % of the last 20 were done at admission; 0.13 s behind the rule alone against T187's 1.4 s | 18 (the Llama-2 row, its third verdict line) | Sun 14:03 |
| T194 (banked 10-25 21:55: CONFIRMS both bars; the rule +127 / +227 ms from never-load, -695 / -612 ms against as shipped) | the rule's CPU part counted beyond the GPU prefix, Llama-2 under the trace (T190's real miss: 'CPU part' loads read SSD chunks priced as a CPU copy); 2.70 / 2.88 / 3.53 s | 12 (the Llama-2 trace row: every row now ties) | Sun 21:55 |
| T195 (banked 10-26 04:45: (1) REFUTES, +432 / +473 ms in the quiet half against +300 (1.7 s before the fix); (2) CONFIRMS; (3) CONFIRMS, 1.13 s ahead of never-load) | a disk read priced as a fixed cost plus its bytes, Llama-3 with another job on the SSD (T178's lag: a probe's ~60 ms fixed cost read as a slow drive) | 14 (the Llama-3 block: 6.85 / 5.39 / 6.12 s) | Mon 04:45 |
| T196 (banked 10-26 11:57: CONFIRMS all four bars; the preload's gain 0.61 / 1.74 / 2.56 s at up to 8 / 16 / 32 offered, the wait 2.8 / 9.6 / 22.5 s) | the gain follows the wait, Llama-3 | a new main slide 19 (the closing slide is now 20) | Mon 11:57 |
| T197 (banked 10-26 17:15: (1) CONFIRMS, the gated choice -5 / -46 ms from the rule alone while the job writes; (2) INCONCLUSIVE, -998 / -83 ms on the quiet drive: its gate re-opens late; beside, the plain preload +26 / -128 ms writing, -1,876 / -1,402 ms quiet) | the preload with another job writing to the SSD, Llama-3 | 18 (a fourth row: 6.59 / 5.74 / 6.30 s) | Mon 17:15 |
| T198 (banked 10-26 23:01: (1) CONFIRMS, the gated choice -1 / -27 ms from the rule alone; (2) REFUTES as expected, the plain preload -56 / -50 ms against -300: the wait under the trace is 1.2 s) | the preload under the Mooncake trace, Llama-3 | 18 (a fifth row: 2.40 / 2.35 / 2.39 s) | Mon 23:01 |
| T199 (banked 10-27 03:29: CONFIRMS both; the gated timing choice with the plain preload's CPU room -3,652 / -2,481 ms against the rule alone, +106 / +88 ms from the plain preload) | the timing choice given the same CPU room, Llama-3 at up to 32 offered | 19 (a fourth row: 25.08 / 21.91 / 22.01 s) | Tue 03:29 |
| T200 (banked 10-27 09:57: (1) REFUTES, the quiet half +554 / +606 ms from always-load with the fixed cost capped at 0.1 s (T195: +432 / +473); (2) CONFIRMS +65 / +154; (3) CONFIRMS -1,126 / -1,031 ms) | the read's fixed cost capped at 0.1 s, Llama-3 with another job on the SSD | 14 keeps T195's (as registered); T201 runs without the cap | Tue 09:57 |
| T201 (banked 10-28 08:49: REFUTES -- the Llama-2 trace row +375 / +388 ms behind never-load with every fix on (T194 +127 / +227): the probe settings priced the drive at 1,449 / 2,437 MB/s and doubled the whole loads; Qwen2.5 CONFIRMS; Llama-2 shared drive (1) INCONCLUSIVE (2) CONFIRMS; Llama-3 shared drive (1) REFUTES (2) (3) CONFIRMS) | one rule, every fix on, four rows | 12 (footnote, takeaway narrowed); T204 tests the probe | Wed 08:49 |
| T202 (banked 10-28 16:26: CONFIRMS all three -- the outcome gate deciding from its last 8 preloads: Llama-3 + writer, writer on -196 / -133 ms, quiet -904 / -678 ms (T197 -998 / -83); Llama-2 busy -7 / -115 ms (T193 -51 / +302)) | the outcome gate that forgets faster | 18 (two rows' lines, the third card, the takeaway) | Wed 16:26 |
| T203 (banked 10-28 23:00: (1) INCONCLUSIVE, the quiet half +59 / +368 ms from always-load with the probe every 5 s (T195: +432 / +473); (2) REFUTES, +736 / +714 ms while the job writes (T195: +81 / +112); (3) CONFIRMS -910 / -935 ms) | the probe every 5 s, Llama-3 with another job on the SSD | 14 keeps T195's (as registered); the 15 s spacing stays | Wed 23:00 |
| T204 (banked 10-29 06:32: CONFIRMS both, the rule - never-load +222 / +65 ms, - as shipped -518 / -590 ms; 54 / 52 whole loads at 1.2 / 1.1 GB/s, T194's pattern) | every fix but the probe, Llama-2 under the trace | 12's footnote and takeaway: the probe was T201's cause; every fix at once ties, the probe kept to a shared drive | Thu 06:32 |
| T205 (banked 10-30 00:31: the overall bar CONFIRMS -- the trace +107 / +106 ms from never-load, -662 / -622 from as shipped; Llama-3 + writer: writer on -297 / -313 ms from never-load, whole run -911 / -1,119; the quiet half +1,006 / +1,008 REFUTES) | the drive's rate from a line over whole loads, every fix and the probe | 12's footnote and takeaway (one setting on both rows re-run); 2 and 8 drop the probe's clause; 14 keeps T195's | Fri 00:31 |

Each result goes on the deck as it banks (T183 -> slide 12; T180 -> slide 11's drive card; T182 -> slide 12's trace row; T184 -> slide 15;
T185 and T186 -> slide 18; T189 -> slide 12; T188 -> slide 13; T190 -> slide 12; T191 -> slide 15; T192 -> slide 14; T193 -> slide 18; T194 -> slide 12; T195 -> slide 14; T196 -> slide 19; T197 -> slide 18; T198 -> slide 18; T199 -> slide 19; T200 -> a note; T201 -> slide 12's footnote; T202 -> slide 18; T203 -> a note; T204 -> slide 12; T205 -> slide 12's footnote; every one -> the closing slide's table).

## Read since 10-17

Mooncake, FAST'25 (shared by Prof. Du 10-19): `docs/analysis/reference_notes/mooncake-fast25-qin.md`. Its load-or-recompute
choice has the same structure as ours but prices both sides from estimates, over DRAM, and asserts the decision cost negligible; ours
measures both resources in-run, on a drive, with the decision time measured (3-7 ms). Cite it beside T175 and slide 11.

## Wording that the notes support (and wording they do not)

* "The rule ties the better fixed policy and beats the other" (T167, T177); "LMCache as shipped" is always-load, never-load is
  LMCache with its own threshold at the context length.
* "At the overloaded load on Llama-2 the rule beats LMCache as shipped by 21 s a request and sits within 1 % of never-load; the
  registered tie bar (+300 ms in both runs) holds in one run of two" (T183) -- INCONCLUSIVE for that cell, never "CONFIRMS".
* "On a shared drive the rule beats both fixed policies, on two models, with a lag on Llama-3" (T168, T178) -- never without the lag.
* "The wait hides three quarters of the load on Llama-3" with "INCONCLUSIVE at the 0.25 bar" (T179) -- never "CONFIRMS".
* "None of the prior systems reads the drive's state at the hit" -- never "first to consider GPU load" (HiCache, py-kvcache,
  Mooncake do).
* No TTFT-win claim against PEEK; no "beats PCR"; no "scheduling".

## The drive

Crucial tier SSD at 108 % of its rated wear, 1,109 TB written (Wed 16:30), zero media errors, zero critical warnings, the error log unchanged at
24 entries, 69-73 C under loaded arms. The runs continue (the user, 10-15 and 10-18).
