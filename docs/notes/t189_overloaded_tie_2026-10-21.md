# T189: the tie on Llama-2 at the overloaded load, re-run with a bar that fits the load (registered 2026-10-21, before any arm ran)

## Why

T183 (10-21) read the rule against never-load on Llama-2 at the overloaded load in two sessions: the rule - never-load +437 ms in
d9 and +24 ms in l9, against a +300 ms bar that must hold in both. Verdict (1) INCONCLUSIVE, as registered. The rule sat within 1 %
of never-load (42,871 against 42,434; 42,741 against 42,717 ms) and beat LMCache as shipped by 21 s a request. The +300 ms bar was
written for the busy load's 7-8 s means and kept for the overloaded load, where it is tighter than the arms' own session-to-session
spread (never-load differed by 283 ms between the two sessions with nothing changed). The user, 10-21: "do we leave it like this? or
we can do something about it?" -> "register t189". The banked pair is never re-judged: its bar stays, its reading stays on the slide
and in `results/notes/t183_result_2026-10-21.md`; this is a fresh pair under a bar stated before the run.

## The design: `scripts/t189_overloaded_tie.sh llama <suffix> [forward|reverse]`

T183's runner verbatim except the named lines (`tests/test_t189_overloaded_tie.py` diffs it): Llama-2 only, two arms per session:

| arm | treatment |
|---|---|
| `lm_<sfx>ln_s32b4` | never-load (LMCACHE_MIN_RETRIEVE_TOKENS=8192) |
| `lm_<sfx>lz_s32b4` | the scheduler-side rule (T117), measure mode, the timers |

The overloaded load (stoch_a_w32: up to 32 offered, B = 4), 1,000 requests per arm, disk on, the page cache not evicted, our copy
(RLKV_FUSED_COPY_FIX=1). LMCache as shipped is not re-run: the rule's win over it (-21,039 / -21,385 ms) is settled. Two sessions,
n0 (cells forward) and o0 (reverse) -- names no file carries. Launcher `scripts/gated_t189_launch.sh`, after T186's FINISHED marker;
T188 re-pointed to follow T189 (the user: the tie matters more for slide 9 than two lookup cells).

## What is read (fixed now) -- `tools/t189_analysis.py lm_n0 lm_o0`

Per request joined by id, ms: d = TTFT(the rule) - TTFT(never-load), mean with a naive 95 % interval, per session.

- **The bar, a share of the mean:** the rule ties never-load if d <= 1 % of never-load's mean TTFT in that session (about 426 ms at
  42.6 s). **CONFIRMS** if it holds in both sessions; **REFUTES** if d > 1 % in both; **INCONCLUSIVE** otherwise.
- **The null, printed beside the bar and never used to move it:** the mean of d under 2,000 random sign flips of the per-request
  differences; its 95th percentile of |mean| is the noise a tie bar must exceed to mean anything. On T183's pairs the per-request
  interval half-widths were about 200-215 ms, so the 1 % bar (about 426 ms) sits above the noise; the reader says so or says not.
- **Reported, not judged:** the P95 difference; T183's first pair (+437 / +24 ms, INCONCLUSIVE at +300) beside the new one.

**Valid per arm:** T167's checks (>= 900 answers, the fix's banner, never-load at 8,192). A session with an invalid arm is not read.

**Expectation, stated before the run:** CONFIRMS. T183's two readings were 1.0 % and 0.06 % of never-load's mean; a 1 % bar held in
one of them and nearly in the other. A REFUTES (both sessions above 1 %) would say the rule's cost at this load is real, not noise,
and slide 9 would carry it.

## On the slide

If CONFIRMS: slide 9's Llama-2 overloaded verdict cell reads "CONFIRMS (re-run, the 1 % bar; the first pair INCONCLUSIVE at +300 ms)"
and the footnote names both pairs. If not: the cell keeps T183's INCONCLUSIVE and adds T189's reading. Either way the first pair is
not hidden.

## Cost

Four arms, about 3.6 hours after T186's gate (Llama-2 arms about 30 minutes each at this load, the cool-downs), about 9 TB written
(every hit stored, 512 KB per token) on a drive at 109 % of its rated wear with no faults (the user: run on, report any SSD issue at
once). Llama-2 on both GPUs.
