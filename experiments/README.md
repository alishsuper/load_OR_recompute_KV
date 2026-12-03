# experiments

One folder per CURRENT experiment, named by what it tests. Each holds the experiment's runner (`run_*.sh`: one session, its
arms one after another) and launcher (`launch_*.sh`: waits for the go marker and a quiet box, runs the registered sessions and
the reader), and a README that names the task ID, the slide, the sessions, and where the registration, reader and result
note are. Finished experiments of earlier versions are under `outdated/` (their runners in `outdated/scripts/`).
`docs/NAMES.md` maps every descriptive name to its task ID.

| folder | task | what it tests | shown on |
|---|---|---|---|
| `ttft_under_changing_load/` | T262, T265, T266, T269 | the full system against six policies while another job loads the SSD, the CPU or both, three models | slide 56 of the 11-23 deck (presented 11-30) |
| `mooncake_traces_chat_and_agents/` | T275 (step 23) | the same comparison on Kimi's production traces: multi-turn chat and agents | slide 26 of `slides/11302026` (live) |
| `cpu_tier_rate_live/` | T276 (step 21) | the CPU tier's load rate measured live and fed to decision 1 | slide 25 of `slides/11302026` (part 1, from the logs) |

**Start everything from the repository root, by these paths** (`bash experiments/<what>/run_*.sh ...`). The runners assume the
root as their working directory, and the machine's guards recognise a running experiment by that command line: the pre-commit
guard that blocks serving-code commits during a run, the drive probe, the chain watchdog, every launcher's quiet check and the
status snapshot all match `bash experiments/<what>/run_*.sh` as well as the older `bash scripts/t<N>_*.sh`.

**How every experiment launches.** A launcher waits for its go marker (`logs/T<N>_GO`, the user's word; `logs/T<N>_HOLD` holds
it), for a quiet box (no engine, no runner, no other user's GPU job) and for the full test suite (`tools/chain_gate.sh`), then
runs its sessions; each arm = one policy serving the same 2,000 requests. Every arm is checked at 300 requests and at its end
(`tools/effect_gate.py`), banked to `results/prefetch_ceiling/<arm>.json` and committed (`tools/arm_file_keeper.sh`). Logs,
markers and engine unit names keep the task IDs (`logs/t262_dynamic_<session><model>_chain.log`, `rlkv-t262-<arm>`).
