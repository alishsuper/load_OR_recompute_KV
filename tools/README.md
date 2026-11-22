# tools/

The active tools, by role. **Every file in this folder is listed here** (tests/test_tools_index.py checks it). A tool that nothing current
uses any more -- its task is done and no current runner, reader, test, keeper, hook, deck builder or ops job reaches it -- moves to
`outdated/tools/` with `git mv`, together with its tests, and leaves this index in the same commit (see the README's *outdated/* section).
The 11-10 clean-up moved 61 tools, 137 scripts and 94 tests of finished tasks (T99-T218 era) there.

## The deck (slides/11162026)

the builder, its slide modules and drawing helpers, and the renderers.

`fig_1109.py`  `fig_1109_attainment.py`  `fig_1109_papers.py`  `fig_1019.py`  `fig_1009.py`  `fig_0930.py`  `fig_0903.py`  `fig_0831.py`  `fig_1on1.py`  `render_deck.sh`  `deck_pptx.sh`  `svg2pptx.py`

## The deck's data

tools that write slides/11162026/data/*.json for the builder.

`attainment.py`  `writer_slowdown.py`  `decision_breakdown.py`  `wait_breakdown.py`  `shared_breakdown.py`  `slide4_pooled_cells.py`  `summary_tables.py`

## Task readers -- the current tasks

one per task: its registered bars, the futility check, the slide's data (`--json`).

`old_writer_review.py`  `preload_pays.py`  `t215_analysis.py`  `t216_analysis.py`  `t217_analysis.py`  `t219_analysis.py`  `t220_analysis.py`  `t221_analysis.py`  `t222_analysis.py`  `t223_analysis.py`  `t225_analysis.py`  `t228_analysis.py`  `t229_analysis.py`  `t231_analysis.py`  `t232_analysis.py`  `t233_analysis.py`  `t234_analysis.py`  `t235_analysis.py`  `t237_analysis.py`  `t238_pilot.py`  `t239_analysis.py`  `t240_analysis.py`  `t241_analysis.py`  `t242_analysis.py`  `t243_analysis.py`  `t244_analysis.py`  `t245_analysis.py`  `t247_analysis.py`  `t248_analysis.py`  `t249_analysis.py`  `t246_analysis.py`  `t253_analysis.py`  `t254_analysis.py`  `t255_analysis.py`  `t256_analysis.py`  `t258_analysis.py`  `t260_analysis.py`  `t261_analysis.py`  `t263_analysis.py`  `t264_analysis.py`  `t262_analysis.py`  `t267_analysis.py`  `t269_analysis.py`  `t270_analysis.py`  `t271_analysis.py`  `t257_analysis.py`  `cpu_cotenant.py`

## Task readers -- older, kept as libraries

finished tasks whose readers the current readers still import (arm parsing, waits, pairing).

`t108_analysis.py`  `t114_analysis.py`  `t114b_analysis.py`  `t115_analysis.py`  `t118_analysis.py`  `t123_analysis.py`  `t136_analysis.py`  `t143_analysis.py`  `t144_analysis.py`  `t145_analysis.py`  `t146_analysis.py`  `t148_analysis.py`  `t149_analysis.py`  `t150_analysis.py`  `t152_analysis.py`  `t156_analysis.py`  `t158_analysis.py`  `t165_analysis.py`  `t167_analysis.py`  `t177_analysis.py`  `t181_analysis.py`  `t182_analysis.py`  `t185_analysis.py`  `t186_analysis.py`  `t187_analysis.py`  `t190_analysis.py`  `t193_analysis.py`  `t196_analysis.py`  `t198_analysis.py`  `t199_analysis.py`  `t208_analysis.py`  `t211_analysis.py`  `t212_analysis.py`  `t213_analysis.py`  `t92_analysis.py`

## Keepers, guards and samplers

long-running; scripts/guards_up.sh and scripts/keepers_up.sh start them at boot (crontab @reboot).

`arm_file_keeper.sh`  `launcher_watchdog.sh`  `engine_start_watchdog.sh`  `drive_keeper.sh`  `effect_keeper.sh`  `gpu_keeper.sh`  `profile_keeper.sh`  `trim_keeper.sh`  `write_budget_keeper.sh`  `nvme_temp_sampler.sh`  `host_state_sampler.sh`  `serve_log_archiver.sh`  `smart_archiver.sh`

## The run pipeline

what runners and launchers call: the chain gate, preflights, arm bookkeeping, the co-tenant, workloads.

`chain_gate.sh`  `chain_next.sh`  `arm_banked.sh`  `arm_verdict.py`  `cool_down.sh`  `clear_dir.sh`  `reap_engine.sh`  `reap_shm.sh`  `treatment_preflight.py`  `effect_gate.py`  `gpu_gate.py`  `clock_lock_check.py`  `gpu_preflight.py`  `drive_gate.py`  `drive_probe.sh`  `check_pairing.py`  `check_mem_budget.py`  `provenance.py`  `cotenant_phases.sh`  `cotenant_schedule.sh`  `cotenant_probe.py`  `cotenant_probe.sh`  `pagecache_evictor.py`  `device_reads.sh`  `ctx_workloads.py`  `trace_workload.py`  `never_ready_check.sh`  `orphaned_client_check.sh`  `prefill_under_load.py`  `load_time_profile.py`  `tier_replay.py`  `gate_learnability.py`  `wait_arm_trace.py`  `wait_time_reading.py`  `gpu_mem_trace.sh`  `t170_smoke.py`

## The drive and status

the tier drive's identity and health, and the hourly status.

`tier_ident.sh`  `drive_ident.py`  `drive_health.py`  `drive_case.py`  `drain_check.py`  `status_snapshot.sh`  `derive_status.py`  `post_reboot_check.sh`

## Git hygiene

the pre-commit hook (tools/hooks/) and the guards it runs.

`precommit_fast.sh`  `git_health.sh`  `large_file_guard.sh`  `mid_run_commit_guard.sh`  `running_script_guard.sh`

`hooks/` holds the tracked pre-commit hook and `hooks/install.sh`, which links it into .git/hooks.
