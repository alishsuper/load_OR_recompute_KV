# results

| folder | what |
|---|---|
| `prefetch_ceiling/` | one JSON file per arm (one policy serving one workload in one session): every request's TTFT and the run's provenance |
| `notes/` | the written result of each current experiment (finished experiments' notes are under `outdated_code/results/notes/`) |
| `smoke/` | short checks run before an experiment's first arm |

## Reading a result file name
The current runs name an arm file `lm_<session><model><arm>_s<clients>b<running>.json`, for example `lm_dx1vs_s16b4.json`:

| part | in the example | meaning |
|---|---|---|
| `lm_` | `lm_` | served by vLLM + LMCache with our hook |
| session | `dx1` | two letters + a number: one session (one sitting of arms on a quiet box, in a fixed order). The number tells sessions of one experiment apart; which experiment a session belongs to is in its registration (`docs/notes/`) and in `experiments/*/README.md` |
| model | `v` | `v` Llama-3.1-8B, `w` Qwen3-8B, `m` Mistral-7B-v0.3, `t` Llama-3-8B, `l` Llama-2-7B, `q` Qwen2.5-7B |
| arm | `s` | the policy (letters below) |
| `s16` | `s16` | the arrival schedule: up to 16 clients at once (`data/sched/stoch_a_w16.json`; `s8` = `stoch_a`, up to 8; `s32` = up to 32) |
| `b4` | `b4` | at most 4 requests running at once in the engine (`--max-num-seqs`) |

Arm letters in the current runs: `s` decision 1 + decision 2 (ours), `x` decision 1 (ours), `q` decision 1 + the plain preload,
`n` always recompute, `h` load + preload (CachedAttention-style), `e` offline estimate (Mooncake-style), `a` always load (LMCache
as shipped), `b` the full system + the beyond-GPU counts + kept declines (T277, the step 23 fix test); T283's arms carry two
characters, `h4` `j4` `h2` `j2` (the preload at arrival / just in time, at a CPU tier of 4 / 2 GB a worker); earlier experiments used
other letters, defined in their registrations. Older files (before the current naming)
use `lm_<session>_<condition>.json` or other prefixes; their meaning is in the registration of the experiment that wrote them.
A `.partial.json` next to a file is the snapshot the client writes while the arm runs; the plain `.json` is the final one.

Inside a file: `results` -- one record per request (`index` = its position in the workload and the client's request id
`rlkv<index>`; `ttft` and `e2el` in seconds; `error` if it failed); `summary` -- the means and percentiles, and `provenance`
(`git_sha`, `git_dirty`, `config` = the arm's switches, `tier`, `host`, `kernel`, `nvidia_driver`, `vllm` = the client's, times).

## Sessions behind each validated result
| result | sessions | files |
|---|---|---|
| TTFT under changing load, slide 56 (`validation/ttft_under_changing_load/`) | Llama-3.1-8B dx1, dx2 (arms s x q n), dw1, dw2 (h e a); Qwen3-8B dn4, dn5; Mistral-7B dn7, dn8 | `lm_dx1v*`, `lm_dx2v*`, `lm_dw1v*`, `lm_dw2v*`, `lm_dn4w*`, `lm_dn5w*`, `lm_dn7m*`, `lm_dn8m*` (`_s16b4`) |
