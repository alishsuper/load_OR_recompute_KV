# T275 (step 23) -- Kimi's Mooncake traces: multi-turn chat and agents (slide 26 of slides/11302026, live)

**What it tests.** Do the decisions and the gains of the TTFT-under-changing-load runs hold beyond RAG, on production prefix-reuse
patterns? Kimi's public Mooncake traces (`data/traces/mooncake/`, Apache-2.0): the conversation trace (multi-turn chat) and the
tool-agent trace (agents), replayed with our text in the spread order (each session's earlier turns far enough back that they
have left the GPU and CPU memory), inside a 32k-token window, under the same changing load (ten phases, q s c b q c s q b q) and
with the same four policies: `s` the full system, `e` offline estimate, `a` always load, `n` always recompute. Llama-3.1-8B.

**Runner** `run_mooncake_traces.sh <conv|tool> <suffix> <forward|reverse> [32k|16k]`; **launcher**
`launch_mooncake_traces.sh` (go marker `logs/T275_GO`; `logs/T275_RESUME` lets a session re-run only its unbanked arms).
**Sessions** conv lm_tc1 (forward) / lm_tc2 (reverse), tool lm_tt1 (forward) / lm_tt2 (reverse).
**Workloads** `data/workload/mcconv2000sp32t`, `data/workload/mctool2000sp32t` (built by `tools/trace_workload.py`).
**Registration** `docs/notes/mooncake_traces_chat_and_agents_2026-11-30.md` (section 6: the 12-03 amendment before the re-runs). **Reader**
`tools/analyze_mooncake_traces.py`.

Status 12-03: the first pass banked 9 of 16 arms; 7 arms voided (another user's GPU jobs on 12-01 night; one effect-gate fix)
are re-running.
