# experiments

One folder per CURRENT experiment, named by what it tests. Each holds the experiment's runner (`run_*.sh`: one session, its
arms one after another) and launcher (`launch_*.sh`: waits for the go marker and a quiet machine, runs the registered sessions
and the reader), and a README that names the task number, the slide, the sessions, and where the registration, reader and result
note are. Finished experiments of earlier versions are under `outdated_code/` (their runners in `outdated_code/scripts/`).
`docs/NAMES.md` maps every descriptive name to its task number. The slides named here are in the group's meeting decks, which are
not in this repository.

| folder | task | what it tests | shown on |
|---|---|---|---|
| `ttft_under_changing_load/` | T262, T265, T266, T269 | the full system against six policies while another job loads the SSD, the CPU or both, three models | slide 56 of the 11-23 deck (presented 11-30); check it: `validation/ttft_under_changing_load/` |
| `mooncake_traces_chat_and_agents/` | T275 (step 23) | the same comparison on Kimi's production traces: multi-turn chat and agents | deck of 11-30, slide 26 |
| `mooncake_traces_chat_and_agents/` (`launch_mooncake_traces_fix.sh`) | T277 | step 23's two fixes (the GPU's own prefix is not counted as CPU memory; a declined request stays declined) on the chat trace: arms s, b, n | registered 12-04 |
| `mooncake_traces_chat_and_agents/` (`launch_mooncake_traces_two_models.sh`) | T292 | the chat and tool-agent traces on Qwen3-8B and Mistral-7B (Llama-3.1-8B selectable) in the current setting: arms selected from s, b, e, a, n; a measuring step and a pilot first | run 12-28 to 12-31 (three of the four sessions saved: Qwen3-8B chat and tool-agent, Mistral-7B chat; the Mistral-7B tool-agent session is open); registration `docs/notes/mooncake_traces_two_models_2026-12-27.md`, binding since 12-28 |
| `cpu_tier_rate_live/` | T276 (step 21) | the CPU tier's load rate measured live and fed to decision 1 | deck of 11-30, slides 25 (from the logs) and 30 (the runs) |
| `real_data_loader/` | T278 | the full system against always recompute, always load and the offline estimate while a real data loader (a tokenizer on 44 cores) loads the CPU; no SSD-busy phase | registered 12-05; not run yet |
| `network_tier/` | T279 | the KV cache on another machine over a shared 10 Gbit/s link (emulated): load or recompute priced from the link's live state | result 12-07: `docs/notes/network_tier_2026-12-05.md` |
| `network_tier/` (`run_twin_network.sh`, `launch_twin_network.sh`, `setup_twin_topology.sh`) | T280 | the same cache three emulated switches away, the busy link in the middle where the GPU host cannot see it: does the rule decide better with the path's state from a network digital twin (NDTwin) than from its own port? arms w (own view), t (+ twin), o (oracle), n, a, e | registration a DRAFT until the pilot: `docs/notes/twin_network_2026-12-07.md` |
| `network_tier/` (`run_network_preload.sh`, `launch_network_preload.sh`) | T281 | both decisions on the same three-switch network: the preload while a request waits, fetching from the remote cache, alone (u) and gated by the twin's view of the middle link (v), against decision 1 + the twin (t), the blind rule with its busy flag from its own loads (b), always recompute and always load; added 12-09, the rows without the twin: c (b + the preload) and d (c + the deadline gate on the host's own measurements) | registration a DRAFT until the pilot: `docs/notes/network_preload_2026-12-08.md` |
| `network_tier/` (`run_network_cache_on_a_drive.sh`, `launch_network_cache_on_a_drive.sh`, `kv_disk_store.py`) | T282 | the same three-switch network with the remote cache on an NVMe drive behind the cache server (400 GB where the earlier runs held 45 GB in memory): one session of v d u c a -- with the cache at the local tier's size, do the decisions and the twin matter more? | registration a DRAFT until the pilot: `docs/notes/network_cache_on_a_drive_2026-12-09.md` |
| `network_tier/` (the same two runners; `lmcache_hook/rlkv_net_fit.py`) | T285 | decision 2 fetches what fits: instead of refusing a hit that does not fit its wait, fetch the prefix that does, the same number of chunks on both GPU workers, decided once at arrival -- arms f (v with the twin's gate in fit mode), g (d with the gate without the twin in fit mode), h (f + the arrival lookup in one exchange), i (g + the same), read against v, u, d, c and the lookup's p, q, y | registration a DRAFT: `docs/notes/network_decision2_fetches_what_fits_2026-12-10.md` |
| `network_tier/` (the drive-store runner, `RLKV_T282_SCHEDULE=cpu`) | T287 | CPU-busy phases on the network tier: the local changing-load run's CPU job (44 workers, kept off the cache server's cores) in the schedule q,t,q,c,q,x,q,c,q,x -- does deciding how much to fetch (h, i) beat always preload (p, q) when the CPU is scarce? Built 12-11, a draft registration (`docs/notes/network_cpu_busy_phases_2026-12-11.md`), nothing run |
| `just_in_time_preload/` | T283 | decision 2's preload started just in time (its read ends 4 s before the predicted admission) against the preload at arrival, at the registered CPU tier (4 GB a worker) and a tight one (2 GB): TTFT and the pinned memory; quiet and CPU-busy phases, no SSD-busy phase | registration a DRAFT until the pilot: `docs/notes/just_in_time_preload_2026-12-09.md` |
| `network_tier/` (arms p q r of the two runners above; `kv_server.py`'s batched query) | T284 | the preload's lookup at arrival sits on the scheduler's path and costs 100-150 ms a request on LMCache's one socket a worker: answered in one exchange with the cache server on a connection of its own (p = u, q = c, y = v with it), and not sent at all when it cannot help (r) -- how much of the cost goes, and is the arm faster? | built 12-10, nothing run; registration a DRAFT: `docs/notes/network_lookup_one_round_trip_2026-12-10.md` |
| `network_tier/` (arms m x z j of the same two runners) | T286 | the fetch from the remote cache waits for pinned room: as built, a fetch that finds the pinned budget (2 GiB a worker) full ends, and stage 4's always-preload runs lost 208-340 fetches a run to it; with the switch the promoter waits until the requests admitted sooner release their pins -- m (p + the wait, with the twin), x (q + the wait, no twin), z / j (the same on top of T285's h / i), each beside its control in the same session | registration a DRAFT: `docs/notes/network_preload_waits_for_room_2026-12-11.md`; nothing run |
| `network_tier/` (arms s w e l of the same two runners) | T288 | decision 2 as on the local tier: s = always preload with the better fetch path (the lookup at admission in one exchange, a fetch waits for pinned room), e = s + decision 2 (the chunks that fit first, the rest behind every other preload), both with the twin; w / l the same two without it | registration a DRAFT: `docs/notes/network_decision2_as_on_the_local_tier_2026-12-11.md`; nothing run |
| `network_tier/` (arms so eo of the same two runners) | T289 | the twin and the host's own rate: the twin sees the link only, so with the CPU busy it prices the remote cache as fast while it is not; so = s and eo = e with the remote tier priced at the slower of the twin's view and the host's own fresh rate; on the CPU-busy schedule, beside s and e | registration a DRAFT: `docs/notes/network_twin_and_own_rate_2026-12-12.md`; nothing run |
| `network_tier/` (the drive-store runner, `RLKV_T282_SCHEDULE=ssd`) | -- | the cache server's drive busy: another job writing to the tier drive under the cache server's store, which the twin cannot see, in the schedule q,t,q,s,q,y,q,s,q,y (s the writer, y the middle link busy and the writer) -- does the host's own rate (so, eo) help there as it did with the CPU busy? Arms s so e eo; the writer level, the tier drive and (the full session) the guard's thresholds required; a pilot of so on q,s,q,y with the guard watching only. Built 12-15 | registration a DRAFT: `docs/notes/network_busy_cache_drive_2026-12-15.md` |
| `client_count_sweep/` | T290 | the latest changing-load run (Llama-3.1-8B, the T500, the reading SSD-busy job) at up to 4, 8 and 32 clients instead of 16: what load or recompute and the preload do when the wait in the queue is short; five arms a level (s x e a n) | run 12-23 to 12-26 (levels 4, 8, 16, 32); registration `docs/notes/client_count_sweep_2026-12-23.md` |
| `just_in_time_preload/` (the main run) | T291 | the latest changing-load run at up to 16 clients with the preload started just in time (margin 4 s) against the preload at arrival and never load: do more preloads complete under the pinned-memory limit, and what happens to TTFT where another job reads the SSD; three arms (s j n), two sessions | run 12-27 (two sessions, `lm_jr1` and `lm_jr2`); registration `docs/notes/just_in_time_main_run_2026-12-26.md`, with the result |
| `closest_policies_stand_ins/` | T293 | the latest changing-load run at up to 16 clients with our two arms that make the choices of the two closest policies (`docs/RELATED_WORK.md`): h always load + prefetch, q load or recompute + prefetch without checks, and s (ours) as the same-day control; does either lead ours over the run or where both other jobs are busy; three arms, one session | run 12-31 (session lm_si1): over the run neither stand-in leads ours (h 6.37 +- 1.92 s behind, q level); where both other jobs are busy both lead it (4.50 +- 0.68 and 5.90 +- 0.86 s); registration and result `docs/notes/closest_policies_stand_ins_2026-12-31.md` |
| `ssd_level_sweep/` | T294 | the latest changing-load run at up to 16 clients with the other job on the SSD (the reading job of the SSD-busy phases) at other levels than 128 threads: at which strength loading stops paying against recomputing, and whether load-or-recompute switches there; four arms a level (s e a n), three sessions, the first at 64 threads and each next one in the middle of the remaining range; the 128-thread level is the 12-25 session | run 01-01 (sessions lm_sl064, lm_sl032, lm_sl016): while the SSD is busy recomputing pays at 64 and 32 reading threads (always load 19.31 +- 1.46 and 4.59 +- 0.49 s behind never load) and loading pays at 16 (2.25 +- 0.26 s ahead); ours recomputes at 64 and 32, loads at 16, and leads the fastest baseline over the run at every level (5.00, 2.57 and 2.32 s); registration and result `docs/notes/ssd_level_sweep_2027-01-01.md` |

## Re-run an experiment on our server

**Before you start -- the machine is shared and an experiment owns it while it runs.**
- One experiment at a time. A run takes both GPUs, can write over 1 TB per arm to the SSD tier at `/mnt/tier`, and **clears**
  the tier's cache folders (`/mnt/tier/ssd_tier`, `/mnt/tier/lmcache_disk`) before each arm. Agree a time slot with whoever runs
  the current experiments.
- `/mnt/tier` belongs to the account that runs the experiments (mode 755): run from that account, or get write access first.
- The checks refuse to start while another user's process holds a GPU (`hw_etiquette.py`, `tools/guards/gpu_keeper.sh`), and a background
  keeper stops a run if the SSD stalls (`tools/guards/drive_keeper.sh`, below). Leave both on.

**The machine:** 2 x RTX 3090 (24 GB), 48 cores, 188 GB RAM, Ubuntu, Python 3.12, and a Crucial P5 NVMe SSD mounted at `/mnt/tier`
as the cache's disk tier. The runners check that drive by its serial number (`tools/drive/tier_ident.sh`, `data/arm_substrate.json`) and
refuse any other drive. Kernel and NVIDIA driver are stamped in every result file (7.0.0-42 / 595.99.02 since 11-10).

**After every reboot** (needs sudo): `sudo nvidia-smi -pm 1` (persistence) and `sudo nvidia-smi -lgc 1800,1800` (the GPU clock lock
every run since 11-22 assumes). The launch gate does not check the clock lock; `tools/run/clock_lock_check.py` does, under load.

**Steps**, everything from the repository root:

```bash
# 1. two Python environments: tools / analysis / tests, and serving (vLLM 0.27.1 + LMCache 0.5.4; exact versions in vllm/)
python3 -m venv .venv          && .venv/bin/pip install -r vllm/requirements-tools.txt
python3 -m venv .venv_lmcache  && .venv_lmcache/bin/pip install -r vllm/requirements-serving.txt
bash tools/hooks/install.sh                 # the pre-commit test gate
mkdir -p logs                               # run logs (not in git)

# 2. the models come from the Hugging Face Hub on first use: unsloth/Llama-3.1-8B-Instruct, Qwen/Qwen3-8B,
#    mistralai/Mistral-7B-Instruct-v0.3. The request sets come from the release (they are not in git; data/README.md):
gh release download ttft-under-changing-load -p workloads.tar.zst -D release/
zstd -dc release/workloads.tar.zst | tar -xf -          # -> data/workload/hiloc4800T3L, hiloc4800, hiloc4800MiL

# 3. the background guards and keepers (memory guard, watchdogs, drive / GPU keepers, samplers)
bash scripts/guards_up.sh && bash scripts/keepers_up.sh

# 4. the launch gate: host and driver, >= 450 GB free on the tier, the drive keeper and a drive check, an idle GPU that is ours
#    alone, the full test suite green (~40 min). It prints REFUSE and why, or GATE PASSED.
tools/guards/chain_gate.sh experiments/ttft_under_changing_load/run_changing_load_three_models.sh

# 5. one session: seven arms of 2,000 requests on Qwen3-8B, ~13 h (about 1.7 h an arm, setup included). The session name
#    (here dn9) must not exist yet in results/prefetch_ceiling/; "reverse" runs the arms in the opposite order.
bash experiments/ttft_under_changing_load/run_changing_load_three_models.sh qwen3 dn9 forward
tail -f logs/t262_dynamic_dn9qwen3_chain.log      # the session's own log (log names keep the task numbers)

# 6. read it: the registered bars first, then the table
.venv/bin/python3 tools/analysis/analyze_changing_load.py --model qwen3
```

Mistral-7B and Llama-3.1-8B (arms h, e, a) use the same runner with `mistral` / `llama31`; Llama-3.1-8B's s, x, q, n use
`run_changing_load_our_arms_llama31.sh`. Which runner, sessions and result note belong to which part of the table:
`ttft_under_changing_load/README.md`. `.venv/bin/python3 -m unittest discover -s tests` runs the whole suite (~40 min, no GPU);
`bash tools/analysis/status_snapshot.sh` shows what runs, what was saved and the drive's health. Serving by hand, with every switch:
`config/README.md`.

**Start everything from the repository root, by these paths** (`bash experiments/<what>/run_*.sh ...`). The runners assume the
root as their working directory, and the machine's guards recognise a running experiment by that command line: the pre-commit
guard that blocks serving-code commits during a run, the drive probe, the chain watchdog, every launcher's quiet check and the
status snapshot all match `bash experiments/<what>/run_*.sh` as well as the older `bash scripts/t<N>_*.sh`.

**How every experiment launches.** A launcher waits for its go marker (`logs/T<N>_GO`, the user's word; `logs/T<N>_HOLD` holds
it), for a quiet machine (no engine, no runner, no other user's GPU job) and for the launch gate (`tools/guards/chain_gate.sh`), then
runs its sessions; each arm = one policy serving the same 2,000 requests. While an arm runs, the runner checks that the policy
under test actually acts (`tools/guards/effect_gate.py`, every few hundred requests and at the end); an arm that fails is not saved and
not retried. A saved arm is `results/prefetch_ceiling/<arm>.json`, committed by `tools/guards/arm_file_keeper.sh`. Logs, markers and
engine unit names keep the task numbers (`logs/t262_dynamic_<session><model>_chain.log`, `rlkv-t262-<arm>`).

**The chain every experiment follows:** registration `docs/notes/<what>_<date>.md` (written before any run: the question, the
arms, the bars) -> runner and launcher here -> result files `results/prefetch_ceiling/lm_*.json` and logs `logs/` -> reader
`tools/analyze_<what>.py` -> result note `results/notes/<what>_result_<date>.md` -> slide. A runner is a copy of an earlier runner
except the lines its test names (`tests/test_run_<what>.py` diffs the two), so a design's lineage can be followed back, into
`outdated_code/` where it began.

## The SSD guard

During every arm `tools/guards/drive_keeper.sh` samples the tier drive every 30 s and stops the arm (writing `logs/DRIVE_HOLD`)
if its reads stay under a floor set from the drive's own probe (`tools/guards/drive_gate.py`) for half the samples: numbers
measured on a drive that is not keeping up would not measure the policy. Every runner stops at that marker until a person has
checked the drive (`tools/drive/drain_check.py`, `tools/drive/drive_health.py`). The kernel's read-time counter (`rd_ticks` in
/proc/diskstats) is not monotonic on this drive and is not used; the busy flag reads the per-read latency.
