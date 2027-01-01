# T275 (step 23) -- Kimi's Mooncake traces: multi-turn chat and agents (slide 26 of slides/11302026, live)

**What it tests.** Do the decisions and the gains of the TTFT-under-changing-load runs hold beyond RAG, on production prefix-reuse
patterns? Kimi's public Mooncake traces (`data/traces/mooncake/`, Apache-2.0): the conversation trace (multi-turn chat) and the
tool-agent trace (agents), replayed with our text in the spread order (each session's earlier turns far enough back that they
have left the GPU and CPU memory), inside a 32k-token window, under the same changing load (ten phases, q s c b q c s q b q) and
with the same four policies: `s` the full system, `e` offline estimate, `a` always load, `n` always recompute. Llama-3.1-8B.

**Runner** `run_mooncake_traces.sh <conv|tool> <suffix> <forward|reverse> [32k|16k]`; **launcher**
`launch_mooncake_traces.sh` (go marker `logs/T275_GO`; `logs/T275_RESUME` lets a session re-run only its unbanked arms).
**Sessions** conv lm_tc1 (forward) / lm_tc2 (reverse), tool lm_tt1 (forward) / lm_tt2 (reverse).
**Workloads** `data/workload/mcconv2000sp32t`, `data/workload/mctool2000sp32t` (built by `tools/run/trace_workload.py`).
**Registration** `docs/notes/mooncake_traces_chat_and_agents_2026-11-30.md` (section 6: the 12-03 amendment before the re-runs). **Reader**
`tools/analysis/analyze_mooncake_traces.py`.

Status 12-04: done -- 16 arms, two sessions a trace; the result is section 7 of the registration (the full system FOLLOWS always
recompute on both traces, behind it while the SSD is busy).

## The fix test (T277, registered 12-04)

**What it tests.** Step 23's deep dive traced the busy-SSD loss to two defects: decisions counted the GPU's own 512-token prefix as
a CPU part (the T194 switch `RLKV_SCHED_CPU_BEYOND_GPU` was off), and a declined request asked again by vLLM was answered from
LMCache's lookup cache and loaded anyway (fixed by `RLKV_SCHED_KEEP_DECLINE`, T277). One session on the conversation trace, three
arms in this order: `s` (as above), `b` = s + both switches, `n` always recompute.

**Runner** `run_mooncake_traces.sh conv <suffix>` with `RLKV_TRACE_FIX=1`; **launcher** `launch_mooncake_traces_fix.sh` (go marker
`logs/T277_GO`; waits for step 21 and step 28's heavy pilot). **Session** lm_tf1 (forward). **Registration**
`docs/notes/mooncake_traces_fix_test_2026-12-04.md`. **Reader** `tools/analysis/analyze_mooncake_traces_fix.py`.

## The traces on Qwen3-8B and Mistral-7B (T292, registered 12-28: arms s b e a n, one session a model and trace)

**What it tests.** Do the traces' results on Llama-3.1-8B hold on two more models, in the current setting (the T500, the reading
SSD-busy job at 128 threads, up to 16 clients, the same ten phases)? Arms selected from `s` (both decisions, the preload at
arrival), `b` (s + the fix test's two switches), `e` offline estimate, `a` always load, `n` never load; `n` is always run.

**Runner** `run_mooncake_traces_two_models.sh <qwen3|mistral|llama31> <conv|tool> <suffix> <forward|reverse>` with
`RLKV_T292_MODE=full|pilot|rate` and, in mode full, `RLKV_T292_ARMS="s b e a n"`. The setting is fixed in the runner; the
model's two constants on this SSD come from the runner's table, and a model without them is refused in every mode but `rate`
(the measuring step: arm x, 280 requests of the model's RAG workload, no other job; its last line gives the two values).
`pilot`: arms s and n, 600 requests, phases q s q; never a result. In modes pilot and full the runner writes
`logs/.stall_reads_only_<arm>`: the drive gate's stall rule then judges only the samples that move mostly reads (the arm's own
stores of new prefixes keep the SSD utilised on a trace; 12-28).
At an arm's start the runner removes the void marker (`logs/.substrate_void_<arm>`) of an earlier attempt of the same arm, so the
GPU keeper and the drive keeper judge an arm that is run again (12-30; every runner does; `tests/test_runners_clear_the_void_marker.py`).
**Launcher** `launch_mooncake_traces_two_models.sh` (go marker `logs/T292_GO`; `logs/T292_RESUME`; sessions from
`RLKV_T292_SESSIONS="model trace suffix order|..."`, no default; mode full needs the registration to read BINDING; it stops
before the next session at `logs/T292_HOLD`, `logs/ARM_ALERT`, `logs/GPU_HOLD`, `logs/DRIVE_HOLD` or a runner that did not exit 0).
**Workloads** `data/workload/mcconv2000sp32q`, `mctool2000sp32q` (Qwen3-8B's tokenizer), `mcconv2000sp32m`, `mctool2000sp32m`
(Mistral-7B's), `...32t` (Llama-3.1-8B's). **Registration** `docs/notes/mooncake_traces_two_models_2026-12-27.md`.
**Reader** `tools/analysis/analyze_mooncake_traces_two_models.py` (`--session`, `--pilot`, `--rate`).

Status 01-01: run 12-28 to 12-31 with arms s b e a n, one session a model and trace, and no new Llama-3.1-8B session (decided
12-27). Three of the four sessions are saved (Qwen3-8B chat and tool-agent, Mistral-7B chat); the Mistral-7B tool-agent session
is open.
