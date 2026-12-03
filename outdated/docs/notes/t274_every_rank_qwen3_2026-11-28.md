# T274: decision 1 sees each rank's chunks, on Qwen3-8B (registered 2026-11-28, before any arm)

The user, 11-28: "yes build a1 and a2 with tests", then "let's run qwen first, after the meeting we can try llama and mistral".
Slide 56 stays the main result for Monday 11-30; T274 goes on its own slide (62) for the next discussion. Llama-3.1-8B and Mistral-7B
run only after the meeting, on the user's word (no chain).

## 1. Why: the larger busy-phase stall T273 found
T273 (`results/notes/t273_result_2026-11-28.md`, section 2.3): in the busy phases the full system's largest stall was loads of the
"CPU part" that a rank read from the busy SSD while decision 1 had priced them at the link rate (~17 ms). Busy phases, loads over 1 s
on the slower rank, two sessions:

| Cause | s (the full system) | v (s + the onset fix) |
|---|---|---|
| (i) the CPU chunks counted were ones vLLM's GPU prefix already held | 2 loads, 11.4 s | 4 loads, 38.3 s |
| (ii) one rank did not hold the chunks in CPU memory | 3 loads, 14.0 s | 8 loads, 43.9 s |
| neither | 2 loads, 7.7 s | 1 load, 1.6 s |

They sit mostly in phase 6 (the second SSD-busy phase), where s trailed always recompute by +1.52 and +0.77 s in the two sessions
(the SSD-busy column pooled: s - n +0.38 +- 0.37).

## 2. The fix (lmcache_hook/rlkv_sched_rule.py; tests/test_sched_rule_every_rank.py; commit "T274: decision 1 sees each rank's chunks")
Two switches on decision 1, scheduler side only; nothing changes once a load is sent:
- **a1, `RLKV_SCHED_CPU_BEYOND_GPU=1`** (T194, built and confirmed 10-25; unset in every runner since T206): the chunks vLLM's GPU
  prefix already holds come off the CPU count first, then off the disk count, before the cuts are priced. Fixed 11-28 for this run:
  its log suffix had replaced the drive flag's `devq=` / `hold=` / `onset=` fields (now appended), and the effect gate's check for it
  would have failed any arm with decision 2 (its `pf=1` sits between the fields and `admit_ms`).
- **a2, `RLKV_SCHED_CPU_EVERY_RANK=1`** (new): a chunk counts as in CPU memory only if every rank that published the lookup holds it
  there (the smallest CPU count over the ranks); the rest of the hit's chunks count as on disk -- the slower rank's split. The hit
  (LMCache's minimum) and the rates are unchanged. The decision line keeps the one rank's `hC` / `hS` and adds `hCe= hSe= ranks=`.

## 3. Design
T273's run, unchanged except the arms (`scripts/t274_every_rank_qwen3.sh`, named changes L1-L5 in its header):
- Qwen3-8B (TP=2), workload hiloc4800, 2,000 requests, ten phases of 200 (q s c b q c s q b q), the writer for each whole busy phase,
  the CPU job (44 of 48 cores), up to 16 in flight, the Crucial, LMCache 0.5.4 (4 GB CPU tier a rank, 200 GB disk), the page cache
  evicted, the engine as shipped, GPU clocks locked at 1,800 MHz.
- **Three arms:** **s** the full system as shipped (T262's ENV_S, as T273 ran it), **y** = s + a1 + a2, **n** always recompute.
- **Two sessions**, opposite orders: **lm_ec1** forward (s y n), **lm_ec2** reverse (n y s). A third only on a technical trigger and
  the user's word. s and n are re-run beside y (not borrowed from T273): the same day, the same drive state.
- Checks per arm (as T273, plus): y must print both banners ("SCHED CPU PART COUNTED BEYOND THE GPU PREFIX", "SCHED CPU PART COUNTED
  ON EVERY RANK"), s and n neither; no busy-onset or abandon banner anywhere. The effect gate judges y's two switches at every 300
  requests (T194's: the lines carry hCb / hSb and every GPU-covered count moved; T274's: >= 95 % of lines carry hCe / hSe, >= 95 % of
  those from two ranks, never more CPU chunks than the one rank's count).

## 4. The bars (tools/t274_analysis.py; pooled over the two sessions, the 25-request block SE)
- **G1, the fix's job:** y - s over the SSD-busy and both-busy requests: **HELPS** below -2 SE, **HURTS** above +2 SE, else **LEVEL**.
- **G2, no harm where the drive is quiet:** y - s over the quiet and CPU-busy requests: **HOLDS** unless above +2 SE (**HURTS**).
- **G3, fastest in every column:** per condition y has the lowest pooled mean of s, y, n (YES / NO a column).
- **Better** = G1 HELPS and G2 HOLDS.
- NOT READ: an arm failed a check (T263's banners and switches, the other jobs' schedule, the writer to each busy phase's end, the
  no-probe banner on s and y, y's two banners and none on s / n, no onset or abandon banner, 2,000 requests).
- Technical trigger: an arm NOT READ, the drive throttled during an arm, or the sessions' y - s over the busy requests differ by more
  than 2 sqrt(se1^2 + se2^2).
- **Described beside (the mechanism):** per condition, in s and y: the busy-phase loads of the "CPU part" that took over 1 s on the
  slower rank (count and seconds), the loads of a whole hit from the SSD, and in y the decisions whose CPU count another rank lowered
  (`hCe < hC`) or the GPU prefix moved (`hCb`).

## 5. Expected by the author before the run
- y's busy-phase CPU-part loads over 1 s: from T273's s level (5 to 7 a two-session run, 25-33 s of the engine held) to about 2
  (the "neither" kind stays); the decisions they were become recomputes (~1 s of prefill each for a 13-chunk part at p ~308 us).
- The SSD-busy column: y - n about 0 (s - n was +0.38 +- 0.37); the most the removed stalls can give is about 0.4 s over that column.
- **G1 is most likely LEVEL**: over the busy requests (SSD busy + both busy) the expected gain is about 0.1-0.2 s against a pooled SE
  of about 0.2 s (T273's F1 SE 0.21). The mechanism counts (section 4) are what this run can show with two sessions; HELPS needs the
  gain to be about twice what the author expects.
- G2 HOLDS: in quiet phases a part priced as on disk is still cheap to load (the quiet drive's rate), so y's choices there should
  match s's; in CPU-busy phases the same. A risk: a quiet-phase hit that one rank holds in CPU and the other on disk is now loaded at
  the SSD's price -- still cheaper than recompute on a quiet drive, so the choice should not change.

## 6. Cost and risks
- 6 arms x ~2 h 20 min (with a 20-minute cool-down each) = ~14 h after the launcher's gate (the full suite, ~40 min). Crucial writes
  as T273 (~0.4 % of its rating). Expected end ~Sun 05:00 if launched ~Sat 14:00.
- Risk: T274's effect-gate check ends y if fewer than 95 % of its lines come from two ranks (a rank's side-channel file stale). The
  smoke test (section 7) shows the share before any arm.

## 7. Smoke test (before the launch; RLKV_T274_SMOKE=1, one y arm of 400 requests: the first quiet and SSD-busy phases)
Run directly (`RLKV_T274_SMOKE=1 bash scripts/t274_every_rank_qwen3.sh qwen3 smk1 forward`); never banked; its result file moved out
of results/prefetch_ceiling before the launch. Must show: both banners, the decision lines carrying `hCe= hSe= ranks=2` and `hCb= hSb=`
with `devq=` kept, the effect gate PASS on both checks at 300 requests.

## 8. Result (2026-11-29; full note `results/notes/t274_result_2026-11-29.md`, slide 62 final)
- 6 of 6 arms banked; ec2's first y arm was voided by the drive keeper (22:55 Sat) and re-run with s on the user's word.
- **G1 LEVEL** (y - s over the busy requests +0.01 +- 0.22 s), **G2 HOLDS** (+0.03 +- 0.11 s), **G3** quiet NO, SSD busy NO, CPU busy
  YES, both busy NO. **Better: NO**, as the author expected (section 5).
- The mechanism: busy-phase CPU-part loads over 1 s went from 6 (49 s) in s to 0 in y (expected ~2). The SSD-busy column gained
  -0.52 +- 0.33 s, and y ties always recompute there (+0.21 +- 0.30; expected about 0).
- The both-busy column lost +0.54 +- 0.21 s. The cause is the whole-hit reads both arms make (T273's guard hole (b), and a read
  decided before the writer starts), which ran 2-3x longer in y, not y's decisions. Why the drive was slower for them is not traced.
