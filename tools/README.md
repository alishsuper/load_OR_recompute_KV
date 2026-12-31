# tools/

The active tools, in subfolders by role (12-04). **Every file under this folder is listed here** (tests/test_tools_index.py checks it, and that
no two tools share a name). Run any of them from the repository root, e.g. `.venv/bin/python3 tools/analysis/analyze_changing_load.py`.
A tool imports another by name: `_paths.py` (imported right after `tools/` is put on `sys.path`) puts every subfolder on `sys.path`.

A tool that nothing current uses any more -- its task is done and no current runner, reader, test, keeper, hook, deck builder or ops job
reaches it -- moves to `outdated_code/tools/` with `git mv`, together with its tests, and leaves this index in the same commit. The 11-10
clean-up moved 61 tools, 137 scripts and 94 tests of finished tasks there; the 11-24 revision 25 tools, 94 scripts and 33 tests.

| folder | what it holds | files |
|---|---|---|
| `analysis/` | Readers and verdicts | 41 |
| `figures/` | The drawing library `fig_1109 | 12 |
| `guards/` | What watches a live run, from outside the runners | 16 |
| `hooks/` | The tracked pre-commit hook (`pre-commit`; `install | 6 |
| `drive/` | The SSD tier | 12 |
| `cotenants/` | The other jobs | 6 |
| `run/` | What a runner calls around an arm | 16 |

## `analysis/`

Readers and verdicts: one reader per task (`analyze_*`: its registered bars, the checks that void an arm, `--json` for a slide), older readers the current ones import as libraries, the per-arm verdict, and the slide data (attainment, the writer's slowdown, the five summary tables, the task status). Readers of finished tasks live on under `outdated_code/tools/`.

`analyze_both_decisions_llama31.py`  `analyze_both_decisions_shared_host.py`  `analyze_busy_cpu.py`  `analyze_changing_load.py`  `analyze_changing_load_our_arms_llama31.py`  `analyze_changing_load_pilot.py`  `analyze_real_data_loader.py`  `analyze_cpu_tier_rate_live.py`  `analyze_cpu_tier_room_llama2.py`  `analyze_decision1_current_rate.py`  `analyze_fixed_writer_pilot.py`  `analyze_heavy_writer_llama31.py`  `analyze_heavy_writer_mistral.py`  `analyze_heavy_writer_qwen3.py`  `analyze_heavy_writer_second_ssd.py`  `analyze_measured_defer_pilot.py`  `analyze_mooncake_traces.py`  `analyze_mooncake_traces_fix.py`  `analyze_no_probe_busy_drive.py`  `analyze_offline_estimate_heavy_writer.py`  `analyze_outcome_gate.py`  `analyze_plain_preload_vs_rate_rule.py`  `analyze_preload_conversation_trace.py`  `analyze_preload_cpu_room.py`  `analyze_rule_llama3_busy_overloaded.py`  `analyze_rule_on_fixed_copy.py`  `analyze_session_stability.py`  `analyze_shared_ssd_three_models.py`  `analyze_timing_choice_full_rate.py`  `arm_verdict.py`  `attainment.py`  `check_pairing.py`  `derive_status.py`  `gate_learnability.py`  `old_writer_review.py`  `preload_pays.py`  `status_snapshot.sh`  `summary_tables.py`  `t237_analysis.py`  `writer_slowdown.py`
`analyze_both_decisions_llama31.py`  `analyze_both_decisions_shared_host.py`  `analyze_busy_cpu.py`  `analyze_changing_load.py`  `analyze_changing_load_our_arms_llama31.py`  `analyze_changing_load_pilot.py`  `analyze_just_in_time_preload.py`  `analyze_just_in_time_main_run.py`  `analyze_client_count_sweep.py`  `analyze_cpu_tier_rate_live.py`  `analyze_cpu_tier_room_llama2.py`  `analyze_decision1_current_rate.py`  `analyze_fixed_writer_pilot.py`  `analyze_heavy_writer_llama31.py`  `analyze_heavy_writer_mistral.py`  `analyze_heavy_writer_qwen3.py`  `analyze_heavy_writer_second_ssd.py`  `analyze_measured_defer_pilot.py`  `analyze_mooncake_traces.py`  `analyze_mooncake_traces_fix.py`  `analyze_mooncake_traces_two_models.py`  `analyze_stand_ins_december.py`  `analyze_ssd_level_sweep.py`  `analyze_network_preload.py`  `analyze_network_tier.py`  `analyze_no_probe_busy_drive.py`  `analyze_offline_estimate_heavy_writer.py`  `analyze_outcome_gate.py`  `analyze_plain_preload_vs_rate_rule.py`  `analyze_preload_conversation_trace.py`  `analyze_preload_cpu_room.py`  `analyze_rule_llama3_busy_overloaded.py`  `analyze_rule_on_fixed_copy.py`  `analyze_session_stability.py`  `analyze_shared_ssd_three_models.py`  `analyze_timing_choice_full_rate.py`  `analyze_twin_network.py` (T280, the network tier with a twin: the middle link followed the schedule, the pilot's summary, t - w / t - best / t - o per phase type, and each arm's reaction delay after a switch of the middle link)  `arm_verdict.py`  `attainment.py`  `check_pairing.py`  `derive_status.py`  `gate_learnability.py`  `old_writer_review.py`  `preload_pays.py`  `status_snapshot.sh`  `summary_tables.py`  `t237_analysis.py`  `writer_slowdown.py`

## `figures/`

The drawing library `fig_1109.py` (`Svg`, `head`, `fit`, `card`, `footer`, ...) and the earlier decks' builders it imports, and the renderers: `render_deck.sh` turns a deck folder's svg/ into png/ and editable pptx/; `deck_pptx.sh` and `svg2pptx.py` build the pptx. The current decks are drawn by slide scripts kept outside the repository that import `fig_1109.py`.

`deck_pptx.sh`  `fig_0831.py`  `fig_0903.py`  `fig_0930.py`  `fig_1009.py`  `fig_1019.py`  `fig_1109.py`  `fig_1109_attainment.py`  `fig_1109_papers.py`  `fig_1on1.py`  `render_deck.sh`  `svg2pptx.py`

## `guards/`

What watches a live run, from outside the runners: the keepers (`scripts/keepers_up.sh` and `scripts/guards_up.sh` start them at boot), the gates a launcher passes before an arm (`chain_gate.sh` runs the full suite, unless that suite already passed on the same code: see below) and the in-arm gates (effect, drive, GPU), the launcher and engine-start watchdogs, and the git health check. `kv_drive_guard.py` is started by one runner beside each of its arms (the network tier with the remote cache on a drive): it watches the cache server's disk store and the device under it, and stops the arm on an error, slow reads, a growing write backlog or a store with no room.

`arm_file_keeper.sh`  `chain_gate.sh`  `drive_gate.py`  `drive_keeper.sh`  `effect_gate.py`  `effect_keeper.sh`  `engine_start_watchdog.sh`  `git_health.sh`  `gpu_gate.py`  `gpu_keeper.sh`  `kv_drive_guard.py`  `launcher_watchdog.sh`  `profile_keeper.sh`  `suite_pass_record.sh`  `trim_keeper.sh`  `write_budget_keeper.sh`

**The full suite is not run twice on the same code (12-11).** The pre-commit hook runs the full suite for a serving-path commit and the launch gate ran it again before the launch that followed (an hour of idle GPU). `suite_pass_record.sh` keeps a record of every pass of the full suite, written by the hook and by the gate, under the git tree hash the suite ran on, in the common git dir (`<git-common-dir>/rlkv_suite_pass/<tree>`: shared by every worktree, never inside a work tree). The hook records the tree of the index, and only when the working tree equals it; the gate records HEAD's tree, and only when the tree is clean before and after the suite. A red or timed-out suite records nothing.

| the gate finds | what it does |
|---|---|
| a clean tree and a record younger than 24 h for HEAD's tree | logs `suite NOT run again ... the full suite already passed on exactly this code: tree <hash> passed <when> in the <hook or gate>` and does not run the suite |
| a clean tree and a young record whose tree differs from HEAD's only by arm files added under `results/prefetch_ceiling/` (what `arm_file_keeper.sh` commits) and by `docs/notes/*.md` | the same, logged as `reused across N data/notes-only commits: <paths>`; `RLKV_GATE_SUITE_REUSE_STRICT=1` turns this case off |
| anything else: a modified, staged or stray untracked file, any other path in the difference, a deleted or modified result file, a record older than 24 h, no record | runs the suite as before and records its pass |

`RLKV_GATE_SUITE_REUSE=0` runs the suite whatever is recorded; `RLKV_GATE_SKIP_SUITE=1` is still the hand dry run (no run, no reuse, no record). A record covers tracked files only: the suite also reads logs and ignored inputs, and a worktree seeded with fewer of them skips tests, so the reuse line carries where the suite ran and its last line (`OK (skipped=N)`). Tests: `tests/test_suite_pass_record.py`.

## `hooks/`

The tracked pre-commit hook (`pre-commit`; `install.sh` copies it into git's hooks folder) and the guards it runs: a script that is executing is not rewritten, the serving path does not change mid-run, no huge files, and the fast invariants before the suite. After a full-suite pass it records the pass for the launch gate (`guards/`, above). The installed copy is shared by every worktree: run `install.sh` after a change to `pre-commit` reaches main.

`install.sh`  `large_file_guard.sh`  `mid_run_commit_guard.sh`  `pre-commit`  `precommit_fast.sh`  `running_script_guard.sh`

## `drive/`

The SSD tier: which drive the tier is on (`tier_ident.sh`, `drive_ident.py`), its health and trend (`drive_health.py`, `drain_check.py`, `drive_case.py`, `drive_probe.sh`, `tier_replay.py`), its samplers and archivers, clearing a scratch folder, and the page-cache evictor that makes a read a disk read.

`clear_dir.sh`  `device_reads.sh`  `drain_check.py`  `drive_case.py`  `drive_health.py`  `drive_ident.py`  `drive_probe.sh`  `nvme_temp_sampler.sh`  `pagecache_evictor.py`  `smart_archiver.sh`  `tier_ident.sh`  `tier_replay.py`

## `cotenants/`

The other jobs: the writer on the tier's drive and its probe (`cotenant_probe.py`), the phase drivers that switch the writer and the CPU job on and off during a run (`cotenant_phases.sh`, `cotenant_schedule.sh`; the latter also drives the link's traffic: letters n, m for the one-link network tier, t, o for the twin topology's middle link, through the traffic agent's control file, the letter `x` for that link steadily busy together with the CPU job, and the letter `y` for that link steadily busy together with the writer; the writer's folder, budget, rate and number through `RLKV_COTENANT_WRITER_DIR`, `_WRITER_MAX_GB`, `_WRITER_MBPS`, `_WRITERS`), the CPU job (`cpu_cotenant.py`), and the SSD-busy job that reads instead of writing (`read_cotenant.py`, `RLKV_COTENANT_SSD_JOB=reads`).

`cotenant_phases.sh`  `cotenant_probe.py`  `cotenant_probe.sh`  `cotenant_schedule.sh`  `cpu_cotenant.py`  `data_loader_cotenant.py` (a real data loader as the CPU job: a tokenizer on N cores, the CPU job's line format)  `read_cotenant.py`

## `run/`

What a runner calls around an arm: is it banked already, the cool-down, engine teardown, preflights (memory, GPU, clock lock, the treatment), the provenance stamp, detectors for a wedged engine or an orphaned client, samplers, the failed-attempt archiver, and the trace workload builder.

`arm_banked.sh`  `check_mem_budget.py`  `clock_lock_check.py`  `cool_down.sh`  `gpu_mem_trace.sh`  `gpu_preflight.py`  `host_state_sampler.sh`  `never_ready_check.sh`  `orphaned_client_check.sh`  `post_reboot_check.sh`  `provenance.py`  `reap_engine.sh`  `reap_shm.sh`  `rebuild_provenance.py`  `serve_log_archiver.sh`  `trace_workload.py`  `treatment_preflight.py`

`rebuild_provenance.py` (12-13): rebuilds the start stamp of the arms whose `import provenance` failed between the 12-04 split of
tools/ and the fix b069fffe (100 arms banked 12-05 21:07 .. 12-12 18:10: dl1 dl2 jt1 jt2 jtp1 nt1 nt2 ntp1 tw1 tw2 twp1 tx1 tx2 txp1
ty1 ty2 typ1 tz1 tz2 uc1 uc2 ud1 ud2 vb1 vb2 and wd1, which ran before the fix too). Each field from what the run left: the start
from the client's log (an upper bound, 3.3-3.9 s after the true stamp), `git_sha` from the main checkout's HEAD reflog, `git_dirty`
from the arm-file keeper's log, host / kernel / driver from the journal entry of the arm's engine scope and its boot's kernel log,
`vllm` from the client venv, `config` from the runner AT THE ARM'S COMMIT run as a side-effect-free slice in a sandbox (its log lines
re-rendered against the chain log, the engine's banners checked; the session's own `RLKV_T<task>_*` knobs from the launch log or
read off chain-log lines), `tier` from the mount the client's `RLKV_SSD_DIR` resolved to -- for the network runners, which never
set it for the client, that is stamp()'s default `data/ssd_tier` on the root filesystem's drive, written as stamp() would have.
Marked `"stamped_at": "rebuilt"` with `sources`, `unknown` and `original_error`; nothing but `summary["provenance"]` changes (hashed
before and after); a file whose stamp is not the broken one is refused. Dry run by default, `--write` to apply, `--validate ARM...`
to rebuild arms WITH true stamps blind and compare. VALIDATION (14 arms: tc2 n a e s, tt1 s e, tt2 s, cl1 s u, cl2 u, jt1/jt2 h4 j4):
every field agrees on 14 of 14 (config: the same keys, values and order) except the tier temperature (8 agree, 2 differ, 4
ambiguous), which is therefore never written. check_pairing.py reports a rebuilt stamp as "rebuilt".

`_paths.py` (this folder): every subfolder on `sys.path`.

Retired 12-03 (the repo reorganization; history kept with git mv): t222_analysis.py t257_analysis.py t258_analysis.py t261_analysis.py chain_next.sh ctx_workloads.py decision_breakdown.py load_time_profile.py prefill_under_load.py shared_breakdown.py slide4_pooled_cells.py t114_analysis.py t115_analysis.py t118_analysis.py t123_analysis.py t136_analysis.py t143_analysis.py t146_analysis.py t148_analysis.py t149_analysis.py t156_analysis.py t158_analysis.py wait_arm_trace.py wait_breakdown.py -> outdated_code/tools/.
Retired 12-03 (second pass: finished tasks' readers; the current ones renamed by what they read, docs/NAMES.md): t215_analysis.py t219_analysis.py t223_analysis.py t228_analysis.py t229_analysis.py t231_analysis.py t232_analysis.py t233_analysis.py t234_analysis.py t242_analysis.py t248_analysis.py t249_analysis.py t260_analysis.py t261_analysis.py t270_analysis.py t271_analysis.py t272_analysis.py t273_analysis.py t274_analysis.py -> outdated_code/tools/.
