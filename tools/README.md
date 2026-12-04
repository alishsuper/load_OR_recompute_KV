# tools/

The active tools, by role. **Every file in this folder is listed here** (tests/test_tools_index.py checks it). A tool that nothing current
uses any more -- its task is done and no current runner, reader, test, keeper, hook, deck builder or ops job reaches it -- moves to
`outdated/tools/` with `git mv`, together with its tests, and leaves this index in the same commit (see the README's *outdated/* section).
The 11-10 clean-up moved 61 tools, 137 scripts and 94 tests of finished tasks (T99-T218 era) there; the 11-24 revision moved the
finished or retired tasks that nothing current reaches (T92-T264 era): 25 tools, 94 scripts and 33 tests, with 248 registration and result notes.

## The deck helpers

the drawing library (`fig_1109.py`: `Svg`, `head`, `fit`, `card`, `footer`, ...) and the renderers. The current deck
(slides/11232026) is drawn by slide scripts kept outside the repository (~/rlkv_ops/slides_1123) that import `fig_1109.py`;
`render_deck.sh` turns each svg into png + an editable pptx. The 11-02 to 11-16 decks' own builders stay here (`fig_1019.py`, ...).

`fig_1109.py`  `fig_1109_attainment.py`  `fig_1109_papers.py`  `fig_1019.py`  `fig_1009.py`  `fig_0930.py`  `fig_0903.py`  `fig_0831.py`  `fig_1on1.py`  `render_deck.sh`  `deck_pptx.sh`  `svg2pptx.py`

## The deck's data

tools that compute slide data from the banked arms (attainment, breakdowns, the task table).

`attainment.py`  `writer_slowdown.py`  `summary_tables.py`

## Task readers -- the current tasks

one per task: its registered bars, the checks that void an arm, the slide's data (`--json`). The main slides read T262/T265
(the dynamic run, `analyze_changing_load.py`), T269 (Llama-3.1-8B), T270 and T271 (the rate sweeps); the appendix the others.

`t237_analysis.py`  `analyze_decision1_current_rate.py`  `analyze_heavy_writer_llama31.py`  `analyze_heavy_writer_qwen3.py`  `analyze_heavy_writer_mistral.py`  `analyze_heavy_writer_second_ssd.py`  `analyze_preload_cpu_room.py`  `analyze_busy_cpu.py`  `analyze_changing_load.py`  `analyze_changing_load_pilot.py`  `analyze_no_probe_busy_drive.py`  `analyze_changing_load_our_arms_llama31.py`  `analyze_mooncake_traces.py`  `analyze_mooncake_traces_fix.py`  `analyze_cpu_tier_rate_live.py`  `old_writer_review.py`  `preload_pays.py`  `cpu_cotenant.py`

## Task readers -- older, kept as libraries

finished tasks whose readers the current readers still import (arm parsing, waits, pairing, phase splits).

`analyze_rule_on_fixed_copy.py`  `analyze_rule_llama3_busy_overloaded.py`  `analyze_measured_defer_pilot.py`  `analyze_timing_choice_full_rate.py`  `analyze_outcome_gate.py`  `analyze_preload_conversation_trace.py`  `analyze_cpu_tier_room_llama2.py`  `analyze_shared_ssd_three_models.py`  `analyze_both_decisions_shared_host.py`  `analyze_both_decisions_llama31.py`  `analyze_fixed_writer_pilot.py`  `analyze_plain_preload_vs_rate_rule.py`  `analyze_session_stability.py`  `analyze_offline_estimate_heavy_writer.py`

## Keepers, guards and samplers

long-running; scripts/guards_up.sh and scripts/keepers_up.sh start them at boot (crontab @reboot).

`arm_file_keeper.sh`  `launcher_watchdog.sh`  `engine_start_watchdog.sh`  `drive_keeper.sh`  `effect_keeper.sh`  `gpu_keeper.sh`  `profile_keeper.sh`  `trim_keeper.sh`  `write_budget_keeper.sh`  `nvme_temp_sampler.sh`  `host_state_sampler.sh`  `serve_log_archiver.sh`  `smart_archiver.sh`

## The run pipeline

what runners and launchers call: the chain gate, preflights, arm bookkeeping, the co-tenant, workloads.

`chain_gate.sh`  `arm_banked.sh`  `arm_verdict.py`  `cool_down.sh`  `clear_dir.sh`  `reap_engine.sh`  `reap_shm.sh`  `treatment_preflight.py`  `effect_gate.py`  `gpu_gate.py`  `clock_lock_check.py`  `gpu_preflight.py`  `drive_gate.py`  `drive_probe.sh`  `check_pairing.py`  `check_mem_budget.py`  `provenance.py`  `cotenant_phases.sh`  `cotenant_schedule.sh`  `cotenant_probe.py`  `cotenant_probe.sh`  `pagecache_evictor.py`  `device_reads.sh`  `trace_workload.py`  `never_ready_check.sh`  `orphaned_client_check.sh`  `tier_replay.py`  `gate_learnability.py`  `gpu_mem_trace.sh`

## The drive and status

the tier drive's identity and health, and the hourly status.

`tier_ident.sh`  `drive_ident.py`  `drive_health.py`  `drive_case.py`  `drain_check.py`  `status_snapshot.sh`  `derive_status.py`  `post_reboot_check.sh`

## Git hygiene

the pre-commit hook (tools/hooks/) and the guards it runs.

`precommit_fast.sh`  `git_health.sh`  `large_file_guard.sh`  `mid_run_commit_guard.sh`  `running_script_guard.sh`

`hooks/` holds the tracked pre-commit hook and `hooks/install.sh`, which links it into .git/hooks.

Retired 12-03 (the repo reorganization; history kept with git mv): t222_analysis.py t257_analysis.py t258_analysis.py t261_analysis.py chain_next.sh ctx_workloads.py decision_breakdown.py load_time_profile.py prefill_under_load.py shared_breakdown.py slide4_pooled_cells.py t114_analysis.py t115_analysis.py t118_analysis.py t123_analysis.py t136_analysis.py t143_analysis.py t146_analysis.py t148_analysis.py t149_analysis.py t156_analysis.py t158_analysis.py wait_arm_trace.py wait_breakdown.py -> outdated/tools/.
Retired 12-03 (second pass: finished tasks' readers; the current ones renamed by what they read, docs/NAMES.md): t215_analysis.py t219_analysis.py t223_analysis.py t228_analysis.py t229_analysis.py t231_analysis.py t232_analysis.py t233_analysis.py t234_analysis.py t242_analysis.py t248_analysis.py t249_analysis.py t260_analysis.py t261_analysis.py t270_analysis.py t271_analysis.py t272_analysis.py t273_analysis.py t274_analysis.py -> outdated/tools/.
