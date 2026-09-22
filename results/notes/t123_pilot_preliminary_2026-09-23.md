# T123 pilot, preliminary read: three of four sessions (2026-09-23 00:40)

Sessions banked: **llama B=4**, **llama B=8**, **qwen B=4** (4 of 4 levels each). Qwen B=8 is running; it started 23:34 and
should end around 02:40, at which point `scripts/gated_t113_merge.sh` merges the timers and `scripts/gated_t114_launch.sh`
starts the sweep. Read with the shipped tool, `tools/t123_analysis.py <prefix> --phase P --mns B` — the `--mns` matters: without
it the tool labels every session "max-num-seqs 4" and judges the anchor against a configuration the session does not have.

Nothing of ours decides anything in these arms. LMCache CPU tier only, no SSD in the path, so R and Q cannot confound the GPU
side. Every arm banked PASS with hit tokens > 0.

## What it says about the professors' questions

**Q1, "why is only the SSD's time in the comparison — what about CPU, GPU?"** Answered for the CPU term, and the answer is that
it is not close. On Qwen the CPU tier served ~205 one-document loads at every level and the load took a **median 7.8 ms against
a 799 ms recompute** for the same 3,328 tokens — about **1 %**. It is also **flat in load**: 7.8 ms at concurrency 1 and 7.8 ms
at 16, a ratio of 1.00. The pre-registered prediction (b) said that load time would at least double; it did not move at all.
That is a finding, not a failure: a term can be small AND insensitive, and the way to say so is to have measured it at every
level rather than to have called it negligible.

**Q3, "does the recompute time consider GPU load?"** Yes, measurably, and this is the cleanest number the pilot produced. On
Llama-2 at a FIXED offered load, doubling B from 4 to 8:

| | B = 4 | B = 8 | change |
|---|---|---|---|
| TTFT mean | 7,646 ms | 5,059 ms | **−2,587** |
| W, queue wait | 5,096 ms | 1,922 ms | **−3,174** |
| prefill (the recompute term) | 2,242 ms | 2,657 ms | **+415** |

Letting more requests run at once takes 3,174 ms out of the queue and puts 415 ms back into prefill, because the requests that
now run share each step. So `p` is **not** a constant of the model and hardware: it rose 18.5 % from one GPU-load level to
another with nothing else changed. Our rule uses a constant 300 µs/token, which the 09-21 record already names as a real gap;
this measures the size of it on one axis.

**"Is the load time worst or average?" (Q2)** The CPU term's distribution is degenerate here — P50, P90 and P99 are all 8 ms —
so on this tier the worst case and the average are the same number. That is a property of THIS term at THIS tier, and it must
not be carried over to the SSD term, where T110 measured median 0.39 s against p90 5.84 s on the same kind of load. The SSD
term is T115's job.

## The term that dominates, and is not in our rule at all

At every level above concurrency 4 the **queue wait W is the largest single term in TTFT**: 5,096 of 7,646 ms (67 %) on Llama
at B=4, 3,961 of 6,102 ms (65 %) on Qwen. Both loading and recomputing happen after it. This is the strongest argument in the
pilot for deciding on the scheduler side, where W is visible, and against pricing the decision from the drive alone.

## What did NOT work, recorded so it is not written up as a result

Prediction (a) — "mean TTFT rises more than linearly with concurrency" — reads **NOT MET** in all three sessions, and the
reading is an artefact, not a falsification. `--concurrency 16` duplicated `--concurrency 8` (7,646 vs 7,643 ms on Llama B=4;
6,102 vs 6,087 on Qwen), because the schedule file caps in-flight requests per request index, so the client never offered more.
The slope from 8 to 16 is therefore −0 ms/unit by construction. **Nobody should quote "TTFT is linear in load" from this.** It
is exactly why T114 varies the SCHEDULE (stoch_a, mean 6.9 offered; stoch_a_w32, mean 27.6) crossed with B, instead of
concurrency: the pilot's job was to find this, and it found it.

## One defect this exposed, fixed before the sweep

B is the axis both the pilot and T114 turn on, and **it is not in any banked arm's provenance**: `lm_p1lm4_*` and `lm_p1lm8_*`
are eight arms whose only difference is B, and none of the eight files contains the number. `tools/provenance.py` has looked for
`MAX_NUM_SEQS` since the beginning, and the pre-LMCache runners exported it; this generation passes `--max-num-seqs` straight to
vLLM, where the client never sees it. Fixed for T114 on branch `t113` (fc79e18), with a test that pins the stamp to the same
shell variable the flag gets. The pilot was deliberately NOT changed — it is running, and rewriting a `.sh` a shell is executing
kills it mid-run (09-07). **So for the pilot's arms, B is recoverable only from the tag**, and that sentence belongs beside any
number taken from them.
