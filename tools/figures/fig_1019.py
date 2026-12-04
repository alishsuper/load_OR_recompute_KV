#!/usr/bin/env python3
"""The 11-02 meeting (10-19 until 10-17, 10-26 until 10-25) -- the slides to ADD or UPDATE in the user's own deck (the user, 10-09: "just create those ones that
need to be added or updated to the existing one ... I will keep adding to the existing slides"). Each figure cites the banked
note it draws from (SOURCES; tests/test_fig_1019.py greps every number on a slide in those notes). The folder slides/11022026
is gitignored; `.venv/bin/python tools/figures/fig_1019.py && slides/11022026/render.sh` writes svg/, png/, pptx/ and deck.pptx.

Slides today (10-09): the waiting queue measured (Prof. Du's point, read offline), the searching time (his question), the
prefetch-during-the-wait design. To come as results land: the five terms with every cell measured (T149), the prefetch pilot,
the proposition 1 / 2 experiments reframed as what we ran.
"""
import html
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

sys.path.insert(1, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # tools/ (12-04: tools/ is in subfolders)

import _paths  # noqa: E402,F401 -- every tools/* subfolder on sys.path
from fig_1on1 import INK, MUTED, GRID, GREEN, Svg, _blend                                      # noqa: E402
from fig_0831 import rrect, head, AMBER, SLATE                                                 # noqa: E402
from fig_0831 import write as _write0                                                            # noqa: E402
from fig_0903 import fit, label, footer, centered, para, card                                  # noqa: E402
import fig_1009 as F9                                                                        # noqa: E402  the 10-09 deck: slide 5's data
import fig_0930 as P                                                                         # noqa: E402  the 09-30 model slide's pieces

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
DECK = os.path.join(REPO, "slides", "11022026")       # 10-26 (the user): "rename it" -- was 10262026 (a link keeps the old name); 10-17: was 10192026
MEETING = "11-02 meeting"                            # 10-25 (the user): "it was moved to november 2"; 10-26: the folder renamed to 11022026
RN = "results/notes/"
WAIT = RN + "waiting_time_reading_2026-10-09.md"
WAIT3 = RN + "waiting_time_reading_2026-10-20.md"      # 10-20 19:30: the same reading on Qwen2.5 and Llama-3 (the user: "the table like that for qwen and llama-3")
SEARCH = RN + "searching_time_reading_2026-10-09.md"
SEARCH3 = RN + "searching_time_reading_2026-10-20.md"   # 10-20 19:45: the same reading on Qwen2.5 and Llama-3 (the user: "searching time is done only for llama-2.7?")
FIVE = RN + "five_terms_estimates_2026-10-07.md"
PERREQ = RN + "five_terms_per_request_2026-10-08.md"
T148R = RN + "t148_cpu_load_result_2026-10-09.md"
T149R = RN + "t149_result_2026-10-10.md"                 # 10-10: both terms at every state on Llama-2, two sessions (the Qwen half follows)
RED, BLUE = "#c0392b", "#2a78d6"
# 10-25 11:40 (the user, before a couple of days away): "highlight the results for a new experiments ... all the experiments results that
# completed yesterday and from today, please highlight with different color" -- every cell or row banked Sat 10-24 or Sun 10-25 sits on a
# highlighter-yellow band (no other fill on the deck uses it), with a one-line legend on the slide. HIGHLIGHT_NEW = False removes both.
HIGHLIGHT_NEW = True
NEW_FILL = "#fff0a0"
GREEN_FILL = "#c4ecc4"                                              # 10-31 (the user, the cells filled that day: "also please highlight with green color")
GREEN_LEGEND = "highlighted green: filled or reworded this weekend"   # 11-01 (the user): "highlight in green if you change anything"; no digits: the theory slides carry none
FILLED_1031 = {}                                                     # slide stem (no number) -> the texts filled on 10-31; set beside each slide's rows
NEW_LEGEND = "highlighted: changed since Saturday"                 # 10-25: the runs that bank while the user is away join it; 10-29: every change since 10-24 (was "... results banked since Saturday")
NEW_TASKS = ("T187", "T188", "T189", "T190", "T191", "T192", "T193", "T194", "T195", "T196", "T197", "T198", "T199", "T201", "T202", "T204")   # banked 10-24 to 10-26 (T195 04:45)


def new_band(s, at, x0, x1, y0, y1):
    """A highlight band under a new result, inserted at index `at` of the drawing (before the table's lines and text)."""
    if HIGHLIGHT_NEW:
        s.parts.insert(at, f'<rect x="{x0:.1f}" y="{y0:.1f}" width="{x1 - x0:.1f}" height="{y1 - y0:.1f}" fill="{NEW_FILL}"/>')


def new_legend(s, x, y, right, size=11):
    if HIGHLIGHT_NEW:
        s.rect(x, y - 10, 24, 13, NEW_FILL); s.line(x, y - 10, x + 24, y - 10, GRID, 0.6); s.line(x, y + 3, x + 24, y + 3, GRID, 0.6)
        fit(s, x + 30, y, NEW_LEGEND, size, right=right, fill=INK)

SLIDES = {1: ("01_the_waiting_queue", "the waiting queue, measured"),
          2: ("02_searching_time", "the searching time"),
          3: ("03_prefetch_during_the_wait", "the third choice: load during the wait"),
          4: ("04_roofline", "the five terms, measured"),
          # 10-09 12:30 (the user): "bring all the important experiments from the proposition 1 and proposition 2 to the upcoming
          # meeting slides" -- and, 10-09 09:35, P1/P2 are shown as experiments we ran, not as the novelty. Slide 5 indexes them;
          # 6-10 are the 10-09 deck's appendix figures drawn under this header (their data and sources unchanged); 11 is T146.
          5: ("05_p1_p2_the_experiments", "propositions 1 and 2: the experiments"),
          6: ("06_p1_the_price_follows_the_batch", "proposition 1, experiment"),
          7: ("07_p1_the_paths_cross", "proposition 1, experiment"),
          8: ("08_p1_a_coin_per_hit", "proposition 1, the direct test"),
          9: ("09_p2_deciding_pays_where_the_gap_is", "proposition 2, experiment"),
          10: ("10_p2_the_rule_on_three_workloads", "proposition 2, experiment"),
          11: ("11_p2_never_load_beside_the_rule", "proposition 2, experiment"),
          # 10-09 16:30 (the user): "add the waiting line as a window to the model slide" -- the 09-30/10-09 model slide redrawn with
          # the wait in line before admission as a window both paths pay and a load started at arrival can hide in.
          12: ("12_the_model_with_the_window", "the model, with the wait"),
          # 10-11: the prefetch pilot's result (T150), beside slide 3's design -- the user, 10-09: "based on the experiment results,
          # you may keep adding (updating) those slides later".
          13: ("13_prefetch_pilot_result", "the prefetch pilot, measured"),
          # 10-12 (the user, 10-11: "update the slides after you complete all the tasks"): proposition 3 measured (T92 + T151), the
          # price term's model and its offline replay (T153), and the two caveats the queue closed (T99, T73).
          14: ("14_p3_a_load_costs_the_others", "proposition 3, measured"),
          15: ("15_p3_the_price_for_the_others", "proposition 3, the price term"),
          16: ("16_two_caveats_closed", "two caveats closed"),
          # 10-12 (the user: "update the meeting slides as long as you get any results from the experiments"): one slide per result
          # as it banks -- T152, the prefetch with the three levers.
          17: ("17_prefetch_pilot_2_levers", "the prefetch pilot 2, measured"),
          18: ("18_prefetch_pilot_3_realized_rate", "the prefetch pilot 3, measured"),
          # 10-12 21:40 (the user: "yes, add the t157 summary slide"): what each supporting claim now rests on.
          19: ("19_supporting_claims_closed_in_text", "the supporting claims, gaps closed"),
          # 10-12 23:05: T155 step a, the co-tenant probe (no engine) -- the drive's state flips the faster path for Qwen2.5.
          20: ("20_a_cotenant_flips_the_drive", "a co-tenant writer, measured"),
          # 10-13 01:20: T156, the CPU-load term under load read after the wait -- one session so far (Llama-2 k1).
          21: ("21_cpu_load_term_after_the_wait", "the CPU-load term, after the wait"),
          # 10-13 12:25: T155 step b, the rule against both fixed policies on a drive whose state changes -- session o3 (o4 running).
          22: ("22_the_rule_follows_the_drive", "the rule on a changing drive"),
          # 10-13 16:25: T158, the GPU-hit term under overload read after the wait -- the last open cell of the five-term table.
          23: ("23_gpu_hit_term_after_the_wait", "the GPU-hit term, after the wait"),
          # 10-15 (the user: "New slide + footnote"): T161 step a (the copy probe) and T162 (the answer check) -- LMCache's CPU-tier
          # load returns wrong KV on vLLM 0.27.1's fused layout; T163 (our copy) is checked end to end.
          # 10-16 (slides per result; the 10-15 plan: "T167 comparison slide"): the rule against never-load and LMCache as shipped,
          # re-run at the busy load on our corrected copy -- slide 11's comparison and T118's, on loads that are right.
          24: ("24_lmcache_load_returns_wrong_kv", "LMCache's load returns wrong KV"),
          25: ("25_the_rule_against_the_fixed_policies", "the rule against the fixed policies"),
          # 10-17 (T165's registration: "slide 12's footnote and a new slide"): the window on slide 12, measured -- a load started at
          # arrival still costs most of T_SSD at admission.
          26: ("26_the_window_measured", "the load done during the wait"),
          # 10-17 (slides per result; the user, 10-16: "re-run t155b on the fixed copy"): slide 22's comparison on loads that are right
          27: ("27_the_shared_drive", "the shared drive"),
          # 10-17 (slides per result; the user: "yeah go ahead", steps 1 and 2 of the waiting-queue plan): T171, T172 off-GPU.
          28: ("28_the_window_bimodal", "the preload, read offline"),
          # 10-17 (the user: "2. yes", a closing "next steps / questions" slide): where we stand, what we propose, what we ask.
          29: ("29_next_steps_and_questions", "next steps, and our questions"),
          # 10-18 (the user: "can we add one figure for qwen showing all these five terms. let's call it 4.1"): slide 4 for Qwen2.5,
          # numbered 4.1 -- a sub-slide keeps its parent's number (SUB), so no later slide is renumbered.
          30: ("30_qwen", "the five terms, Qwen2.5"),
          # 10-18 23:14 (the user: "add the three-models slide after T175"): slide 4.3 -- the SSD load against recompute on the three
          # models, one method; 4.2 is Llama-3's five terms (T176, to come).
          31: ("31_three_models", "three models, two paths"),
          32: ("32_llama3", "the five terms, Llama-3"),
          33: ("33_the_two_decisions", "where and when the rule decides"),
          34: ("34_the_two_decisions_in_words", "the two decisions, in words"),
          35: ("35_what_is_new", "what is new, and where it is tested"),
          36: ("36_part_1", "part 1 of what is new"),
          38: ("38_part_2", "part 2 of what is new"),                                  # 10-23: was part 3; 37 (part 2) retired
          39: ("39_the_wait_used", "the wait, used by the rule"),
          40: ("40_the_problem", "the problem"),
          41: ("41_the_words_request", "the words, first"),
          42: ("42_the_words_cache", "the words, second"),
          43: ("43_experiment_setup", "experiment setup"),
          44: ("44_the_floors", "the floors of the five terms"),
          45: ("45_the_two_decisions_priced", "the two decisions, priced"),
          46: ("46_the_words_queue", "the words, third"),
          47: ("47_the_gain_follows_the_wait", "the gain follows the wait"),   # 10-26: T196 (the user: "All three")
          48: ("48_decision_1_in_steps", "decision 1, step by step"),         # 10-29 (the user, after the lab rehearsal): each decision as pseudocode
          49: ("49_decision_2_in_steps", "decision 2, step by step")}
REUSED = {6: "10_the_price_follows_the_batch", 7: "11_the_paths_cross", 8: "12_a_coin_per_hit",
          9: "13_deciding_pays_where_the_gap_is", 10: "14_the_rule_on_three_workloads"}       # this deck's number -> the 10-09 stem
T146R = RN + "t146_never_load_beside_rule_2026-10-08.md"
T150R = RN + "t150_result_2026-10-11.md"
T92R = RN + "t92_result_2026-10-11.md"                       # 10-11: T92 read at the floor moved after the run
T151R = RN + "t151_result_2026-10-12.md"                     # 10-12: T92's magnitude, CONFIRMS on Llama-2
T153N = "docs/notes/t153_price_for_the_others_2026-10-11.md"  # the price term: the model and the replay's summary
T153R = RN + "t153_replay_2026-10-11.md"                     # the replay, arm by arm
T99R = RN + "t99_result_2026-10-11.md"                       # the cool-down floor
T73N = "docs/notes/t73_eviction_crash_2026-10-11.md"         # LMCache 0.5.4's eviction crash                     # 10-11: the prefetch pilot, two sessions on Llama-2
T150REG = "docs/notes/t150_prefetch_pilot_2026-10-09.md"
T152R = RN + "t152_result_2026-10-12.md"                      # 10-12: prefetch pilot 2, the three levers (two sessions)
T152REG = "docs/notes/t152_prefetch_levers_2026-10-11.md"     # its registration
T154R = RN + "t154_result_2026-10-12.md"                      # 10-12: prefetch pilot 3, the realized rate (i1; i2 when it banks)
T154REG = "docs/notes/t154_prefetch_v3_2026-10-12.md"         # its registration
T157T = "docs/paper/supporting_claims_text_2026-10-12.md"      # 10-12: T157, the supporting claims' gaps closed in text
DRIVE12 = RN + "drive_probe_2026-10-12.md"                    # the two drive probes it cites
T155AR = RN + "t155a_probe_result_2026-10-12.md"              # 10-12: T155 step a, the co-tenant probe (PASS)
T155AREG = "docs/notes/t155a_cotenant_probe_2026-10-12.md"    # its registration
T156R = RN + "t156_result_2026-10-13.md"                      # 10-13: T156, the CPU-load term after the wait (filled per session)
T156REG = "docs/notes/t156_cpu_term_after_the_wait_2026-10-12.md"   # its registration
T155BR = RN + "t155b_result_2026-10-13.md"                    # 10-13: T155 step b, the co-tenant phases (filled per session)
T155BREG = "docs/notes/t155b_cotenant_phases_2026-10-12.md"   # its registration and its amendment
T158R = RN + "t158_result_2026-10-13.md"                      # 10-13: T158, the GPU-hit term after the wait (filled per session)
T158REG = "docs/notes/t158_gpu_hit_after_the_wait_2026-10-13.md"    # its registration     # its registration: the loads, B, requests per arm, the bar
T159R = RN + "t159_result_2026-10-14.md"                      # 10-14: T159, the GPU-hit term at the busy load after the wait
T159REG = "docs/notes/t159_gpu_hit_busy_after_the_wait_2026-10-14.md"    # its registration
DEC14 = RN + "decision_time_same_sessions_2026-10-14.md"       # 10-14: the decision busy / overloaded read in the same sessions (T146)
POOL14 = RN + "slide4_pooled_cells_2026-10-14.md"               # 10-14: the CPU-load / GPU-hit cells, busy and overloaded as one
T160REG = "docs/notes/t160_batch_of_eight_2026-10-14.md"        # 10-14: T160, the batch-of-8 column (registered; running)
T160R = RN + "t160_result_2026-10-14.md"                       # 10-14 21:30: T160's results, part by part
T164R = RN + "t164_result_2026-10-15.md"                        # 10-15 20:00: T164, the CPU-load row on the fixed copy
T166R = RN + "t166_result_2026-10-16.md"                        # 10-16 21:36: T166, the SSD row on the fixed copy
T173R = RN + "t173_result_2026-10-18.md"                        # 10-18 03:51: T173, the idle / light SSD cells on the fixed copy
T165REG = "docs/notes/t165_ssd_seen_2026-10-15.md"                 # 10-15: T165, T_SSD seen (with its 10-16 addendum)
T165R = RN + "t165_result_2026-10-17.md"                         # 10-17 02:17: T165 FINISHED, REFUTES both
T169REG = "docs/notes/t169_ssd_seen_qwen_2026-10-17.md"            # 10-17: T169, T_SSD seen on Qwen2.5
T169R = RN + "t169_result_2026-10-17.md"
T17XREG = "docs/notes/t171_t172_queue_analyses_2026-10-17.md"        # 10-17: T171, T172 registered (off-GPU)
T17XR = RN + "t171_t172_result_2026-10-17.md"                       # 10-17: T171 gate OPEN Llama-2 / CLOSED Qwen2.5; T172 REFUTES                         # 10-17 12:24: T169 FINISHED, (1) INCONCLUSIVE (2) REFUTES
T168REG = "docs/notes/t168_cotenant_fixed_copy_2026-10-16.md"      # 10-16: T168, T155b on the fixed copy
T168R = RN + "t168_result_2026-10-17.md"                         # 10-17 08:22: T168 FINISHED, CONFIRMS
T175R = RN + "t175_result_2026-10-18.md"                          # 10-18 23:14: T175, the Llama-3 control (CONFIRMS)
T174R = RN + "t174_result_2026-10-18.md"                          # 10-18: T174, Qwen2.5 SSD idle / light / B = 8 (per cell)
T179R = RN + "t179_result_2026-10-20.md"                          # 10-20 23:22: T179, the waiting queue on Llama-3 (INCONCLUSIVE x2, the gate CLOSED)
T181R = RN + "t181_result_2026-10-21.md"                          # 10-21 10:09: T181, the defer pilot on Llama-2, REFUTES both bars
T176R = RN + "t176_result_2026-10-19.md"                          # 10-20 03:46: T176, Llama-3's five terms at every column (28 arms)
Q41 = RN + "slide4_1_qwen_cells_2026-10-18.md"                       # 10-18: slide 4.1's cells, read and sourced
A100N = "docs/notes/a100_twin_plan_2026-09-23.md"                    # the A100 pod: NFS home, no local disk
T170SR = RN + "t170_smoke_result_2026-10-18.md"                   # 10-18 08:09: T170's smoke (the defer works; the reader flagged log noise)
HICACHE = "docs/analysis/reference_notes/sglang-hicache.md"
RELATED = "docs/analysis/RELATED_WORK.md"                                  # 10-22: the problem slide: the related-work map (read at source)
LMCACHEN = "docs/analysis/reference_notes/lmcache-paper-2510.09665.md"      # LMCache's own paper: "should be adaptive", the crossover, the static knob
TEMPOKVN = "docs/analysis/reference_notes/tempokv-2609.35065.md"            # 10-27 sweep: TempoKV times SSD staging against the wait, always loads
HOT26N = "docs/analysis/reference_notes/restore-or-recompute-hotstorage26.md"   # 10-27 sweep: our part-1 question, simulated
RW = "docs/analysis/RELATED_WORK.md"                                      # sec 0, the 10-27 sweep: LMCache's eager prefetch (opt-in) and empty policy slot (rc)
MOONCAKEN = "docs/analysis/reference_notes/mooncake-fast25-qin.md"          # Mooncake FAST'25: Algorithm 1 from estimates, over DRAM
MTDSN = "docs/analysis/reference_notes/mtds-s40747-2026.md"                  # MTDS: nominal bandwidth, then measured latencies         # SGLang HiCache's prefetch stop policies, read at source (09-22)
T155BR = RN + "t155b_result_2026-10-13.md"
T161AR = RN + "t161a_copy_probe_2026-10-15.md"                  # 10-15: T161 step a, the copy probe (and its HND addendum)
T162R = RN + "t162_result_2026-10-15.md"                        # 10-15: T162, the answer check (BROKEN on both models)
T163REG = "docs/notes/fused_copy_fix_2026-10-15.md"         # 10-15: T163, our fused-layout copy and its end-to-end check
T163R = RN + "fused_copy_fix_result_2026-10-15.md"                         # 10-15 12:10: T163 PASSES (CORRECT on both models)
T167REG = "docs/notes/t167_rule_fixed_copy_2026-10-15.md"           # 10-15: T167, the rule against never-load and LMCache as shipped
T167R = RN + "t167_result_2026-10-16.md"                          # 10-16 15:02: T167 FINISHED, both models
T177R = RN + "t177_result_2026-10-20.md"
T178R = RN + "t178_result_2026-10-20.md"
T184R = RN + "t184_result_2026-10-22.md"                          # 10-22 17:30: T184, another job on the SSD on Llama-2: bar 1 REFUTES (the probe's cost), bar 2 CONFIRMS
T183R = RN + "t183_result_2026-10-21.md"        # 10-21 16:21: the Llama-2 half banked (d9, l9); the Qwen2.5 half (t9, z9) tonight
T183REG = "docs/notes/t183_overloaded_two_models_2026-10-20.md"
T192R = RN + "t192_result_2026-10-25.md"                                 # 10-25 06:19: T192 banked, CONFIRMS both bars (the probe priced from the last read)
T200R = RN + "t200_result_2026-10-27.md"                                 # 10-27 09:57: T200 banked, (1) REFUTES, (2) (3) CONFIRMS; slide 14 keeps T195's
T205R = RN + "t205_result_2026-10-30.md"                                 # 10-30 00:31: T205 banked, CONFIRMS the overall bar; the quiet half REFUTES
T205REG = "docs/notes/t205_read_slope_2026-10-29.md"
T204R = RN + "t204_result_2026-10-29.md"                                 # 10-29 06:32: T204 banked, CONFIRMS both (slide 12's footnote)
T203R = RN + "t203_result_2026-10-28.md"                                 # 10-28 23:00: T203 banked, (1) INCONCLUSIVE (2) REFUTES (3) CONFIRMS; slide 14 keeps T195's
T206R = RN + "t206_result_2026-10-31.md"                                 # 10-31 09:42: T206 banked, REFUTES overall (slide 16's Llama-3 line)
T212R = RN + "t212_result_2026-11-02.md"                                 # 11-02: T212 banked, the CPU tier's room (slide 21's third Llama-2 row)
T210R = RN + "t210_result_2026-11-02.md"                                 # 11-02: T210 banked, LMCache as shipped at up to 16 and 32 (slide 21)
T213R = RN + "t213_result_2026-11-02.md"                                 # 11-02: T213 banked, slide 21's Llama-2 as-shipped and preload-at-32 cells
T211R = RN + "t211_result_2026-11-01.md"                                 # 11-01: T211 banked, Llama-2 at up to 16 and 32 (slide 21's Llama-2 rows)
T209R = RN + "t209_result_2026-10-31.md"                                 # 10-31 21:12: T209 banked, CONFIRMS (slide 21's up-to-8 cells, the clean pairs)
T208R = RN + "t208_result_2026-10-31.md"                                 # 10-31 19:06: T208 banked, CONFIRMS both loads (slides 20 and 21's timing cells)
T207R = RN + "t207_result_2026-10-31.md"                                 # 10-31 12:50: T207 banked, CONFIRMS both (slide 20's Qwen2.5 gated cell)
T202R = RN + "t202_result_2026-10-28.md"                                 # 10-28 16:26: T202 banked, CONFIRMS all three (the outcome gate's window 20 -> 8)
T201R = RN + "t201_result_2026-10-28.md"                                 # 10-28 08:49: T201 banked, REFUTES (the Llama-2 trace row, every fix on)
T199R = RN + "t199_result_2026-10-27.md"                                 # 10-27 03:29: T199 banked, CONFIRMS both (the timing choice with the plain preload's CPU room)
T204REG = "docs/notes/t204_no_probe_2026-10-28.md"                       # 10-28 (the user: "yes, register it after T203"): every fix but the probe, slide 12
T203REG = "docs/notes/t203_probe_5s_2026-10-27.md"                       # 10-27 (the user: "yes, register it after T202"): the probe every 5 s, slide 14
PREFETCH_PY, SCHED_PY = "lmcache_hook/rlkv_prefetch.py", "lmcache_hook/rlkv_sched_rule.py"   # 10-29: the two decisions' own code, the pseudocode slides' source
T202REG = "docs/notes/t202_fast_gate_2026-10-26.md"                      # 10-26 (the user: "ok"): T202 registered, the outcome gate's window 20 -> 8, after T201
T198R = RN + "t198_result_2026-10-26.md"                                 # 10-26 23:01: T198 banked, (1) CONFIRMS, (2) REFUTES as expected (the preload under the trace)
T197R = RN + "t197_result_2026-10-26.md"                                 # 10-26 17:15: T197 banked, (1) CONFIRMS, (2) INCONCLUSIVE (the preload on a shared drive)
T196R = RN + "t196_result_2026-10-26.md"                                 # 10-26 11:57: T196 banked, CONFIRMS all four bars (the gain follows the wait)
T195R = RN + "t195_result_2026-10-26.md"                                 # 10-26 04:45: T195 banked, (1) REFUTES, (2) and (3) CONFIRMS
T194R = RN + "t194_result_2026-10-25.md"                                 # 10-25 21:55: T194 banked, CONFIRMS both (the CPU part beyond the GPU prefix)
T193R = RN + "t193_result_2026-10-25.md"                                 # 10-25 14:03: T193 banked, (1) INCONCLUSIVE, (2) CONFIRMS (the gated timing choice)
T194REG = "docs/notes/t194_cpu_beyond_gpu_2026-10-25.md"                  # 10-25: T194 registered, the CPU part beyond the GPU prefix (slide 12's miss), after T193
T195REG = "docs/notes/t195_read_affine_2026-10-25.md"
T196REG = "docs/notes/t196_wait_sweep_2026-10-26.md"                      # 10-26: T196-T198 registered (the user: "All three")
T197REG = "docs/notes/t197_shared_preload_2026-10-26.md"
T198REG = "docs/notes/t198_trace_preload_2026-10-26.md"
T199REG = "docs/notes/t199_pin_half_2026-10-26.md"                        # 10-26: T199-T201 registered (the user: "Add all three")
T200REG = "docs/notes/t200_t0_cap_2026-10-26.md"
T201REG = "docs/notes/t201_one_rule_2026-10-26.md"                     # 10-25: T195 registered, a read as a fixed cost plus bytes (slide 14's Llama-3 lag), after T194
T191R = RN + "t191_result_2026-10-24.md"                                 # 10-24 05:51: T191 banked, REFUTES both bars (the priced probe halves the loss, 0.86 s behind never-load)
T190R = RN + "t190_result_2026-10-24.md"                                 # 10-24 19:05: T190's Llama-3 half banked, CONFIRMS both (Llama-2 running)
T189R = RN + "t189_result_2026-10-24.md"                                 # 10-24 00:21: T189 banked, CONFIRMS (the Llama-2 overloaded tie within 1 %, both sessions)
T180R = RN + "t180_result_2026-10-22.md"                          # 10-21 23:34: T180 banked, REFUTES (the drive no quieter with a tenth of the loads)
T180REG = "docs/notes/t180_few_loads_2026-10-19.md"                      # 10-19: T180 registered, Llama-2 with few loads sharing the drive (slide 4's "--" row)
T181REG = "docs/notes/t181_defer_pilot_2026-10-19.md"                    # 10-19: T181 registered, the measured defer's pilot (the closing slide)
T182R = RN + "t182_result_2026-10-22.md"                          # 10-22 04:49: T182 banked, CONFIRMS both (the trace on Qwen2.5)
T182REG = "docs/notes/t182_trace_replay_2026-10-20.md"
T184REG = "docs/notes/t184_cotenant_llama2_2026-10-21.md"
T185REG = "docs/notes/t185_preload_rule_2026-10-21.md"
T185R = RN + "t185_result_2026-10-23.md"                          # 10-23 00:20: T185, the Llama-3 half (c0, d0): CONFIRMS both; the Qwen2.5 half running
T190REG = "docs/notes/t190_trace_two_models_2026-10-21.md"               # 10-21: T190 registered, the trace on Llama-3 and Llama-2, after T188 (Saturday)
T187R = RN + "t187_result_2026-10-24.md"                                 # 10-24 13:19: T187 banked, Llama-3 CONFIRMS both bars, Llama-2 REFUTES both
T187REG = "docs/notes/t187_fit_full_2026-10-23.md"                       # 10-23 17:00: T187 registered, the timing choice at the full promotion rate, after T191
T193REG = "docs/notes/t193_outcome_gate_2026-10-24.md"                    # 10-24: T193 registered, the outcome gate on the timing choice, after T188
T192REG = "docs/notes/t192_probe_last_2026-10-24.md"                      # 10-24: T192 registered, the probe priced from the last read, after T190
T191REG = "docs/notes/t191_probe_priced_2026-10-22.md"                    # 10-22 19:00: T191 registered, the probe priced on Llama-2 with another job on the SSD, after T190
T189REG = "docs/notes/t189_overloaded_tie_2026-10-21.md"                 # 10-21: T189 registered, the Llama-2 overloaded tie re-run with the 1 % bar, after T186, before T188
T188REG = "docs/notes/t188_lookup_alone_2026-10-21.md"                  # 10-21: T188 registered, LMCache's own lookup at one in flight on Qwen2.5 and Llama-3 (slide 6's dashes), after T186
T186R = "results/notes/t186_result_2026-10-23.md"                            # 10-23 15:55: T186's Llama-2 and Llama-3 halves (the Qwen2.5 half coming)
T186REG = "docs/notes/t186_timing_rule_2026-10-21.md"                    # 10-21: T186 registered, the rule with the timing choice on three models, after T185                   # 10-21: T185 registered, the preload as the rule's choice on Llama-3 and Qwen2.5, after T184                 # 10-21: T184 registered, another job on the SSD, Llama-2 (slide 6's third block)                   # 10-20: T182 registered, the rule under the Mooncake trace (slide 5's "--" row)       # 10-20: T183 registered, the overloaded cells on Llama-2 and Qwen2.5 (slide 5's "--")                          # 10-20 20:00: T178, the shared drive on Llama-3 (CONFIRMS, 6 arms)                          # 10-20 13:09: T177, the rule on Llama-3, busy and overloaded (12 arms)
T118LR = RN + "t118_llama_2026-09-25.md"; T118QR = RN + "t118_qwen_2026-09-25.md"   # the earlier rule - shipped, LMCache's copy
T146REG = "docs/notes/t146_never_load_beside_rule_2026-10-07.md"        # the registration: the loads, B, requests per arm, the threshold
SOURCES = {"01_the_waiting_queue": [WAIT, WAIT3, PERREQ, T148R, T165R, T169R, T179R, T17XR, T181R, T176R, T177R, T173R, T174R], "02_searching_time": [SEARCH, SEARCH3, FIVE, PERREQ, T174R, T173R, T167R, T176R, T175R, T177R, T188REG],
           "03_prefetch_during_the_wait": [WAIT, WAIT3, PERREQ, T148R, SEARCH, T166R, T165R, T169R, T179R, T150R, T152R, T154R, T181R, T185REG, T186REG],
           "04_roofline": [F9.ROOF, F9.FIVE, F9.T147R, F9.T148R, T149R, T156R, T158R, T159R, DEC14, POOL14, T160REG, T160R, T164R, T166R, T173R],   # 10-13: T156 / T158; 10-14: T159, the decision, the merged cells, T160
           "05_p1_p2_the_experiments": [T146R, F9.T133, F9.T136, F9.T137],
           "11_p2_never_load_beside_the_rule": [T146R, T146REG, F9.T136],
           "12_the_model_with_the_window": [WAIT, T165R, T169R, T179R],          # 10-17 (the user): pure modelling; the measurement is slide 26 (named, 10-21)
           "13_prefetch_pilot_result": [T150R, T150REG],
           "14_p3_a_load_costs_the_others": [T151R, T92R],
           "15_p3_the_price_for_the_others": [T153N, T153R, T151R],
           "16_two_caveats_closed": [T99R, T73N],
           "17_prefetch_pilot_2_levers": [T152R, T152REG, T150R],
           "18_prefetch_pilot_3_realized_rate": [T154R, T154REG, T152R],
           "19_supporting_claims_closed_in_text": [T157T, DRIVE12],
           "20_a_cotenant_flips_the_drive": [T155AR, T155AREG],
           "21_cpu_load_term_after_the_wait": [T156R, T156REG, T149R, T164R],
           "22_the_rule_follows_the_drive": [T155BR, T155BREG, T155AR],
           "23_gpu_hit_term_after_the_wait": [T158R, T158REG, T159R, T159REG, T156R, T149R, T164R],
           "24_lmcache_load_returns_wrong_kv": [T161AR, T162R, T163REG, T163R, T164R, T166R],
           "25_the_rule_against_the_fixed_policies": [T205R, T205REG, T204R, T204REG, T201R, T194R, T194REG, T190R, T189R, T167REG, T167R, T146R, T118LR, T118QR, T166R, T177R, T183REG, T183R, T182REG, T189REG, T190REG, T182R],
           "26_the_window_measured": [T165REG, T165R, T167R, T166R, T169REG, T169R, T179R],
           "27_the_shared_drive": [T206R, T195R, T195REG, T192R, T191R, T168REG, T168R, T155AR, T155BR, T178R, T184REG, T184R, T191REG],
           "28_the_window_bimodal": [T17XREG, T17XR, T165R, T169R, T179R, T181R],
           "29_next_steps_and_questions": [T205R, T205REG, T204R, T204REG, T203R, T202R, T201R, T203REG, T202REG, T200R, T199R, T198R, T197R, T196R, T195R, T194R, T193R, T194REG, T195REG, T196REG, T197REG, T198REG, T199REG, T200REG, T201REG, T192R, T190R, T187R, T185R, T184R, T167R, T168R, T17XR, HICACHE, T170SR, T175R, A100N, T180REG, T181REG, T182REG, T183REG, T184REG, T181R, T185REG, T186REG, T188REG, T189REG, T190REG, T191REG, T187REG],
           "30_qwen": [Q41, T164R, T173R, T174R, T149R, POOL14, DEC14, T160R, FIVE, F9.ROOF],
           "31_three_models": [T175R, T166R, T173R, T167R, T168R, T180REG, T180R],
           "32_llama3": [T176R, T175R, F9.ROOF],
           "33_the_two_decisions": [T185R, SEARCH, SEARCH3, WAIT, WAIT3, T179R, T167R, T177R, T185REG, T186REG],
           "34_the_two_decisions_in_words": [T185R, SEARCH, SEARCH3, WAIT, WAIT3, T179R, T167R, T177R, T185REG, T186REG],
           "48_decision_1_in_steps": [PREFETCH_PY, SCHED_PY, T186REG, T187REG, T193REG, T202REG],   # 10-29: the code as it runs, and the registrations that set each step
           "49_decision_2_in_steps": [SCHED_PY, T191REG, T192REG, T194REG, T195REG],
           "35_what_is_new": [T185R, T184R, T167R, T177R, T183R, T175R, SEARCH, SEARCH3, T168R, T178R, T184REG, T165R, T169R, T179R, T181R, T185REG, T186REG, T176R, T173R, FIVE],
           "36_part_1": [T185R, T184R, T167R, T177R, T183R, T175R, SEARCH, SEARCH3, T168R, T178R, T184REG, T165R, T169R, T179R, T181R, T185REG, T186REG, T176R, T173R, FIVE], "38_part_2": [T185R, T167R, T177R, T183R, T175R, SEARCH, SEARCH3, T168R, T178R, T184REG, T165R, T169R, T179R, T181R, T185REG, T186REG, T176R],
           "47_the_gain_follows_the_wait": [T213R, T210R, T212R, T211R, T209R, T208R, T199R, T199REG, T196R, T196REG, T185R, T179R],   # 10-31: T208
           "39_the_wait_used": [T167R, T190R, T195R, T207R, T208R, T209R, T202R, T202REG, T198R, T198REG, T197R, T197REG, T193R, T187R, T17XR, T185REG, T186REG, T186R, T187REG, T165R, T169R, T179R, T181R, T154R, T150R, T185R, T177R],
           "40_the_problem": [RELATED, LMCACHEN, MOONCAKEN, TEMPOKVN, HOT26N, RW, MTDSN, HICACHE, T167R, T177R, T168R, T181R],
           "41_the_words_request": [T175R], "42_the_words_cache": [T175R],
           "43_experiment_setup": [T176R, T184R, T161AR, T165R, T182R, A100N, T150R, T168R],
           "44_the_floors": [F9.ROOF, FIVE, T176R, Q41],
           "45_the_two_decisions_priced": [SEARCH, SEARCH3, WAIT, WAIT3, T179R, T167R, T177R, T185REG, T186REG, T165R, T169R],
           "46_the_words_queue": [WAIT, WAIT3, PERREQ, T148R, T165R, T169R, T179R, T17XR, T181R, T176R, T177R, T173R, T174R, T165R, T169R, T179R]}
# 10-19 (the user: "we have too many slides ... show only the most important ones. others just can go to appendix" -- "yes, apply
# the split"): MAIN tells the story in eight slides (the defer pilot's result joins as the ninth when T181 banks); APPENDIX holds the
# detail, A1 onward, in the story's order. Each slide keeps its id; POS gives its place ("3" or "A12"); stems sort main-first.
MAIN = [41, 42, 46, 40, 35, 33, 12, 48, 49, 43, 36, 44, 4, 30, 32, 31, 25, 2, 27, 38, 1, 26, 39, 47, 29]   # 10-29 (the user): the two decisions as pseudocode after the model, "before any experiment"   # 10-26: 47 (T196) after the wait used   # 10-22 (the user): slide 0, the words, first;   # 10-22 (the user): the problem, the novelty, the flow, the model, then the parts   # 10-21 18:20 (the user): the model, where/when, then the novelty, then each part with its experiments   # 10-21 (the user): the searching time (6); the model (9) and where and when the rule decides (10) after the waiting queue (8)
APPENDIX = [3, 28, 34, 5, 6, 7, 8, 9, 10, 11, 13, 17, 18, 14, 15, 16, 19, 20, 22, 21, 23, 24, 45]   # 10-20 (the user): the copy-fix slide LAST in the appendix ("it's ok"); no main slide names it -- provenance, not the novelty
ORDER = MAIN + APPENDIX
N_MAIN, N_APP = len(MAIN), len(APPENDIX)
PREFACE = (41, 42, 46)                                                                  # 10-22 (the user): "it should be slide 0"; two halves, 0a and 0b
POS = {i: (f"0{chr(97 + k)}" if i in PREFACE else str(k + 1 - len(PREFACE))) for k, i in enumerate(MAIN)} | {i: f"A{k + 1}" for k, i in enumerate(APPENDIX)}
N_NUMBERED = sum(1 for i in MAIN if i not in PREFACE)
assert sorted(ORDER) == sorted(SLIDES), "ORDER must place every slide exactly once"
_ID_OF = {SLIDES[i][0]: i for i in SLIDES}
SLIDES = {i: ((f"0{POS[i]}_" if i in PREFACE else f"{int(POS[i]):02d}_" if i in MAIN else f"A{int(POS[i][1:]):02d}_") + SLIDES[i][0][3:], SLIDES[i][1]) for i in SLIDES}
SOURCES = {SLIDES[_ID_OF[k]][0]: v for k, v in SOURCES.items()}
# 10-17 (the user: "every slide should contain information when it was updated"): the date each slide's text last changed, read
# from every committed version of this file, with the fingerprint of the text it dates (sha1 of the slide's text without its
# header line). tests/test_fig_1019.py recomputes the fingerprint: a slide whose text changes fails until its date is moved.
UPDATED = {1: ("10-29", "c3278be414"), 2: ("10-29", "517961e2de"), 3: ("10-29", "28e4a1a092"), 4: ("10-29", "889fb4a564"),
           5: ("10-29", "03f84f0aeb"), 6: ("10-09", "4de80b8860"), 7: ("10-09", "a958b36b4b"), 8: ("10-09", "ca4250da4b"),
           9: ("10-09", "b36cd71f0b"), 10: ("10-09", "b1ada875f4"), 11: ("10-29", "ee4b3020f5"),
           12: ("11-01", "0e6c59efd8"), 13: ("10-23", "f456cf2be0"), 14: ("10-23", "eaf6558700"),
           15: ("10-23", "5caf74bbdb"), 16: ("10-12", "12d469615b"), 17: ("10-29", "f30706cf46"),
           18: ("10-29", "f611d73258"), 19: ("10-13", "fbca68ee96"), 20: ("10-13", "89f02a5506"),
           21: ("10-29", "9a03d2994c"), 22: ("10-29", "e841a3ed85"), 23: ("10-29", "431bc31c44"),
           24: ("10-23", "9a81a84a7d"), 25: ("10-30", "e7a0b34220"), 26: ("11-01", "ea3ff22f60"),
           27: ("11-01", "5499f06d82"), 28: ("10-29", "5058222357"), 29: ("11-01", "3ffe4fb8f6"), 30: ("10-29", "932c41e047"), 31: ("10-29", "2f0750e4c6"),
           32: ("10-29", "022b2dc85a"), 33: ("10-29", "acaad1f70e"), 34: ("10-29", "a8026b0647"), 35: ("10-30", "760f681e2d"), 36: ("10-30", "9e96374a07"), 38: ("11-01", "61672202f5"), 39: ("11-01", "46a576cfb7"), 40: ("10-29", "e2198a2176"), 41: ("10-23", "3612b578e0"), 42: ("10-22", "0e50941fda"), 43: ("10-30", "9d696ec85b"), 44: ("10-22", "646ac53300"), 45: ("10-29", "52c33d5ed5"), 46: ("10-29", "770e6d751f"), 47: ("11-01", "b2eebbb8a9"), 48: ("10-31", "e04d956e21"), 49: ("10-30", "4cd0077869")}
THIS_WEEK = (2, 3, 12, 25, 26, 27, 28, 29, 30, 31, 32, 33, 34, 35, 36, 38, 39, 40, 41, 42, 43, 44, 45, 46)    # the copy fix and the runs on the correct copy, 10-15 to 10-17: "NEW THIS WEEK" in the header
for _n, _stem9 in REUSED.items():
    SOURCES[SLIDES[_n][0]] = list(F9.SOURCES[_stem9])
T147R = F9.T147R


def _resolve(t):
    """§N (a slide's id) -> its display number."""
    return re.sub(r"§(\d+)", lambda m: str(POS[int(m.group(1))]), t)


# 10-28 (the user, before the read-through): "if you change anything from Saturday, please highlight yellow (wording or numbers or
# figures)". data/deck_baseline_1024.json holds every slide's text as rendered at 876efae (10-23 23:46, the last version before
# Saturday 10-24); write() lays the highlighter band under every text a slide did not carry then -- a new result, a changed number, a
# reworded line -- and under every text of a slide that did not exist then. The appendix header line (the meeting's date) is left out.
_BASELINE_FILE = os.path.join(REPO, "data", "deck_baseline_1024.json")


def _norm(text):
    """A text with every slide number it cites replaced by '#': inserting a slide renumbers the ones after it (10-29: the two pseudocode
    slides moved 5-20 to 7-22), and a line whose only change is such a number has not changed for the reader."""
    text = re.sub(r"\b([Ss]lides?) A?\d+\b", r"\1 #", text)
    for _ in range(4):
        text = re.sub(r"(#(?:,| to| and| or|;)) A?\d+\b", r"\1 #", text)
    return text


SINCE_SAT = ({k: sorted({_norm(x) for x in v}) for k, v in json.load(open(_BASELINE_FILE))["slides"].items()}
             if os.path.exists(_BASELINE_FILE) else {})
_TEXT_PART = re.compile(r'<text x="([-\d.]+)" y="([-\d.]+)" font-size="([\d.]+)" text-anchor="(\w+)"([^>]*)>(.*?)</text>', re.S)


# Helvetica's advance widths (AFM, 1/1000 em) for ASCII: the band's length is the text's own, not fit()'s upper bound (0.50 em a character
# ran the bands ~12 % past the text). Bold is ~7 % wider; a character outside the table counts as a digit.
_HELV = dict(zip(" !\"#$%&'()*+,-./0123456789:;<=>?@ABCDEFGHIJKLMNOPQRSTUVWXYZ[\\]^_`abcdefghijklmnopqrstuvwxyz{|}~",
                 (278, 278, 355, 556, 556, 889, 667, 191, 333, 333, 389, 584, 278, 333, 278, 278) + (556,) * 10
                 + (278, 278, 584, 584, 584, 556, 1015, 667, 667, 722, 722, 667, 611, 778, 722, 278, 500, 667, 556, 833, 722, 778, 667, 778, 722,
                    667, 611, 722, 667, 944, 667, 667, 611, 278, 278, 278, 469, 556, 333, 556, 556, 500, 556, 556, 278, 556, 556, 222, 222, 500,
                    222, 833, 556, 556, 556, 556, 333, 500, 278, 556, 500, 722, 500, 500, 500, 334, 260, 334, 584)))


def _width(txt, size, bold=False, spaced=False):
    """The rendered width, a little over rather than under (a band that stops short of its text reads as a different claim): Helvetica's
    widths +7 % (small text renders wider), bold +12 % (the renderer's bold face is wider than Helvetica-Bold); a letter-spaced label by label()'s
    own estimate."""
    if spaced:
        return len(txt) * (0.72 * size + 3.75) * 0.97
    return sum(_HELV.get(c, 556) for c in txt) / 1000 * size * (1.12 if bold else 1.07)


def _stem(out):
    """The slide's file name without its number: '17_the_window_measured.svg' -> 'the_window_measured'."""
    return re.sub(r"^(?:\d+[a-z]?|A\d+)_", "", os.path.splitext(os.path.basename(out))[0])


NO_HIGHLIGHT = {"decision_1_in_steps", "decision_2_in_steps", "part_2"}   # 10-30 (the user): "remove yellow highlight from slides 5 and 6"; "... from slide 17"


def mark_changes(s, out):
    """Band every text the slide did not carry on Saturday (SINCE_SAT); on a slide new since then, every text -- except the slides the
    user exempted (NO_HIGHLIGHT, by stem). Returns the count."""
    if not (HIGHLIGHT_NEW and SINCE_SAT) or (_stem(out) in NO_HIGHLIGHT and not FILLED_1031.get(_stem(out))):
        return 0
    yellow_ok = _stem(out) not in NO_HIGHLIGHT                                      # 11-01: those slides keep yellow off, green on
    from fig_0903 import _adv
    base = SINCE_SAT.get(_stem(out))
    base = set(base) if base is not None else None
    greens = FILLED_1031.get(_stem(out), ())
    bands, legend, n_green = [], False, 0
    for i, part in enumerate(s.parts):
        m = _TEXT_PART.match(part)
        if not m:
            continue
        raw = m.group(6)
        if raw == NEW_LEGEND:
            legend = True
            continue
        if raw == GREEN_LEGEND or raw.startswith(MEETING):
            continue
        unchanged = base is not None and _norm(raw) in base
        raw_u = html.unescape(raw)
        green = raw_u in greens or (not unchanged and len(raw_u) >= 20 and any(raw_u in g for g in greens))   # 10-31: filled, green; 11-01: a reworded paragraph's changed lines
        if not green and (not yellow_ok or unchanged):
            continue
        x, y, size, anchor, rest = float(m.group(1)), float(m.group(2)), float(m.group(3)), m.group(4), m.group(5)
        txt = html.unescape(raw)
        w = _width(txt, size, 'font-weight="bold"' in rest, "letter-spacing" in rest)
        left = x - w if anchor == "end" else x - w / 2 if anchor == "middle" else x
        n_green += green
        bands.append((i, f'<rect x="{left - 2:.1f}" y="{y - 0.82 * size - 1:.1f}" width="{w + 4:.1f}" height="{1.07 * size + 2:.1f}" fill="{GREEN_FILL if green else NEW_FILL}"/>'))
    for i, rect in reversed(bands):
        s.parts.insert(i, rect)
    xr = 1240
    if len(bands) > n_green and not legend:                                          # a slide with no legend of its own: one in the bottom-right corner
        lw = _adv(NEW_LEGEND, 9) + 30
        new_legend(s, 1240 - lw, 713, 1240, size=9); xr = 1240 - lw - 16
    if n_green:                                                                      # 10-31: the green legend, bottom right (left of the yellow one there)
        gw = _adv(GREEN_LEGEND, 9) + 30
        s.rect(xr - gw, 703, 24, 13, GREEN_FILL); s.line(xr - gw, 703, xr - gw + 24, 703, GRID, 0.6); s.line(xr - gw, 716, xr - gw + 24, 716, GRID, 0.6)
        fit(s, xr - gw + 30, 713, GREEN_LEGEND, 9, right=xr, fill=INK)
    return len(bands)


def write(s, out):
    """fig_0831.write, with every §id resolved to the slide's place in ORDER first, and the changes since Saturday banded."""
    s.parts = [_resolve(x) for x in s.parts]
    s.texts = [tuple(_resolve(v) if isinstance(v, str) else v for v in t) for t in s.texts]
    mark_changes(s, out)
    _write0(s, out)


def header_line(n):
    """The muted line above the title: the meeting, the slide's place (main, or the appendix), the date its text last changed."""
    if n in PREFACE:
        return f"{MEETING}  ·  slide {POS[n]}, before the results  ·  updated {UPDATED[n][0]}"
    if n in MAIN:
        return f"{MEETING}  ·  slide {POS[n]} of {N_NUMBERED}  ·  updated {UPDATED[n][0]}"
    return f"{MEETING}  ·  appendix {POS[n]} of A{N_APP}  ·  updated {UPDATED[n][0]}"


def shead(s, n, title, sub):
    head(s, title, sub)
    if n not in MAIN:                                                               # 10-22 (the user): the main slides carry no meeting line, slide number, date or "new this week"
        hl = header_line(n)
        fit(s, 40, 28, hl, 12, right=860, fill=MUTED)
        if n in THIS_WEEK:
            from fig_0903 import _adv
            fit(s, 40 + _adv(hl, 12) + 14, 28, "NEW THIS WEEK", 12, right=860, fill=RED, weight="bold")
    fit(s, 1240, 28, SLIDES[n][1].upper(), 12, left=870, anchor="end", fill=MUTED, weight="bold")


def col_lines(s, xs, y_top, y_end, gap=6):
    """Thin vertical lines between a table's columns, at each column's start minus the gap, the first column excepted
    (10-21, the user: 'tables ... need the line that separate columns. that's easier to read')."""
    for x in xs[1:]:
        s.line(x - gap, y_top, x - gap, y_end, GRID, 0.8)


def two_row_header(s, cols, y_end, y1=116, y2=131, y_rule=138, y_top=104):
    """A table header on two rows -- the column's name over its unit -- with a thin line between the columns down to y_end
    (10-20, the user: names that do not run together, the units kept). cols: (x, right, name, unit)."""
    for x, right, name, unit in cols:
        label(s, x, y1, name, MUTED, size=10, right=right)
        if unit:
            fit(s, x, y2, unit, 10, right=right, fill=MUTED)
    s.line(40, y_rule, 1240, y_rule, GRID, 1)
    for x, _, _, _ in cols[1:]:
        s.line(x - 6, y_top, x - 6, y_end, GRID, 0.8)


def takeaway(s, txt):
    footer(s, 694, txt, 15, fill=INK)


def wrap(text, size, width, bold=False):
    """Greedy line wrap on the renderer's own advance-width estimate (fig_0903._adv): lines that fit `width` px at `size`."""
    try:
        from fig_0903 import _adv
    except ImportError:  # pragma: no cover
        from fig_1on1 import _adv
    lines, cur = [], ""
    for word in text.split():
        cand = (cur + " " + word).strip()
        if cur and max(_adv(cand, size, bold), 0.55 * size * len(cand)) > width:     # the canvas guard uses 0.55 em
            lines.append(cur); cur = word
        else:
            cur = cand
    if cur:
        lines.append(cur)
    return lines


# ====================================================================== 1: the waiting queue
# results/notes/waiting_time_reading_2026-10-09.md and _2026-10-20.md: vLLM's request_queue_time_seconds histogram per banked arm;
# 10-23 23:10 (the user: "the number in the cell must be mean p90 and max ... don't include any range"; the 10-20 note's second
# addendum): one number per cell, milliseconds, pooled over every banked arm at the state. The wait from vLLM's histogram (the
# mean exact, P90 interpolated, max the top bucket's upper edge); the TTFT from the client's per-request records (exact).
WAIT_MODELS = (("Llama-2-7B", "512 KB per token", "2 / 6 / 10 / 8 arms"), ("Qwen2.5-7B", "57 KB per token", "2 / 2 / 8 / 2 arms"), ("Llama-3-8B", "128 KB per token", "2 / 2 / 8 / 8 arms"))
WAIT_MS = {"Llama-2-7B": (("0.02", "< 300", "< 300"), ("0.02", "< 300", "< 300"), ("5,050", "9,338", "< 20,000"), ("39,996", "51,516", "< 60,000")),
           "Qwen2.5-7B": (("0.02", "< 300", "< 300"), ("0.02", "< 300", "< 300"), ("3,175", "8,264", "< 15,000"), ("27,894", "39,160", "< 50,000")),
           "Llama-3-8B": (("0.02", "< 300", "< 300"), ("0.02", "< 300", "< 300"), ("3,548", "8,513", "< 15,000"), ("28,847", "45,675", "< 60,000"))}
TTFT_MS = {"Llama-2-7B": (("1,786", "2,154", "3,214"), ("1,296", "1,769", "1,788"), ("7,627", "9,958", "17,988"), ("42,598", "52,826", "61,319")),
           "Qwen2.5-7B": (("1,295", "1,592", "1,624"), ("1,299", "1,597", "1,628"), ("4,889", "8,364", "12,768"), ("29,824", "41,042", "47,166")),
           "Llama-3-8B": (("1,410", "1,712", "1,765"), ("1,409", "1,714", "1,769"), ("5,657", "8,985", "13,547"), ("30,958", "48,127", "52,727"))}
# 10-23 23:30 (the user: "the purpose of showing ttft here is to show that waiting takes a lot of ttft ... just for ttft table show the
# percentage of the wait there for mean value"): the pooled wait mean over the pooled TTFT mean, per state.
WAIT_SHARE = {"Llama-2-7B": ("0 %", "0 %", "66 %", "94 %"), "Qwen2.5-7B": ("0 %", "0 %", "65 %", "94 %"), "Llama-3-8B": ("0 %", "0 %", "63 %", "93 %")}
WAIT_OVER = ("Waits longer than the hit's SSD load, busy / overloaded: Llama-2 73 / 96 %, Llama-3 79 / 97 %; Qwen2.5's load (0.07 s) is below "
             "the histogram's first bucket: 78 / 97 % wait longer than 0.3 s.")
# 10-21 (the user: "slide 7 should talk about the future direction based on this data? how can we use waiting queue?"); 10-23: three lines each
WAIT_NEXT = (("Preload in the wait, where loading pays", "A load started at arrival can finish before admission, and the TTFT drops by the part "
              "of the load done during the wait. How often it finishes, and what it saves per model: slide §26.", GREEN),
             ("Where recomputing pays, the wait buys little", "On Llama-2 a preload is a long read on a drive the waiting requests share: the preloads "
              "queue behind each other, and one unfinished at admission is still paid for (slide §26; appendix §28 and §3).", RED),
             ("Two decision points: at arrival, then at admission", "At arrival the rule decides whether to start the hit's load now, from the expected "
              "wait and the drive's measured rate; at admission it prices what is left. Measure, not guess, at both.", BLUE))


def fig_01(out):
    s = Svg("Slide §1: the waiting queue measured on three models -- the time a request spends in vLLM's waiting queue before admission, "
            "per state, and its time to first token; one number per cell, pooled over every banked arm at the state")
    shead(s, 1, "Queue wait per request at four loads on three models: under load it is the TTFT",
          "Two tables in milliseconds per request, one number per cell: the wait in vLLM's queue, then the time to first token and the wait's share of it.")
    # 10-23 (the user: "make slide 16 table like a table from slides 8,9,10", then "mean p90 and max, that's all ... one more separate
    # table ... no range"): the models as rows, the load states as columns, a cell of mean / P90 with the max under it, twice.
    XT, XS, CW = 40, 230, 252
    xs = [XS + k * CW for k in range(4)]

    def table(y, name, legend, cells, arms):
        label(s, XT, y, name, MUTED, size=9, right=1240)
        for x, (nm, sub_) in zip(xs, STATES_04[:4]):
            fit(s, x, y + 22, nm, 13, right=x + CW - 8, fill=INK, weight="bold")
            fit(s, x, y + 37, sub_, 10, right=x + CW - 6, fill=MUTED)
        fit(s, XT, y + 37, legend, 10, right=XS - 8, fill=MUTED)
        s.line(XT, y + 46, xs[-1] + CW - 10, y + 46, GRID, 1)
        r = y + 70
        for model, kv, narms in WAIT_MODELS:
            fit(s, XT, r, model, 14, right=XS - 8, fill=INK, weight="bold")
            fit(s, XT, r + 15, kv, 10, right=XS - 8, fill=MUTED)
            if arms:
                fit(s, XT, r + 28, narms, 10, right=XS - 8, fill=MUTED)
            for x, (line1, line2) in zip(xs, cells[model]):
                fit(s, x, r, line1, 14, right=x + CW - 8, fill=INK, weight="bold")
                fit(s, x, r + 16, line2, 11, right=x + CW - 6, fill=MUTED)
            r += 50
        s.line(XT, r - 20, xs[-1] + CW - 10, r - 20, GRID, 1)
        col_lines(s, [XT] + xs, y + 12, r - 20)
        return r - 14

    wait_cells = {m: [(mean + " / " + p90, "max " + mx) for mean, p90, mx in WAIT_MS[m]] for m in WAIT_MS}
    ttft_cells = {m: [(mean, "the wait is " + sh + " of it") for (mean, _p90, _mx), sh in zip(TTFT_MS[m], WAIT_SHARE[m])] for m in TTFT_MS}
    y = table(104, "THE WAIT IN THE QUEUE, PER REQUEST, MS  (ARRIVAL TO ADMISSION; VLLM'S HISTOGRAM)", "cell: mean / P90, then the max", wait_cells, True)
    y = table(y + 8, "THE TIME TO FIRST TOKEN, PER REQUEST, MS: THE MEAN, AND HOW MUCH OF IT IS THE WAIT  (THE CLIENT'S RECORDS)", "cell: mean, then the wait's share", ttft_cells, False)
    fit(s, 40, y + 14, _resolve("Verdicts: none registered on this slide, a reading pooled over every banked arm at the state (the arms per cell: the note); the bars on the load done during the wait: slide §26. The load states are slide §43's."), 10, right=1240, fill=MUTED)   # 10-23 (the user): a verdict on every row
    fit(s, 40, y + 28, "Wait P90: interpolated inside vLLM's histogram bucket; wait max: the upper edge of the highest non-empty bucket (vLLM reports a histogram, not each wait). TTFT: every request's own record; its P90 and max are in the note.", 10, right=1240, fill=MUTED)
    fit(s, 40, y + 42, WAIT_OVER, 10, right=1240, fill=MUTED)
    for k, (name, text, c) in enumerate(WAIT_NEXT):
        x0 = 40 + k * 404
        card(s, x0, y + 56, 392, 72, c, tint=0.06)
        fit(s, x0 + 18, y + 74, name, 11, right=x0 + 380, fill=INK, weight="bold")
        para(s, x0 + 18, y + 89, wrap(_resolve(text), 10, 360), size=10, lh=12.5, right=x0 + 384)
    takeaway(s, "Under load the wait is seconds, long enough for a hit's load; where loading pays, the rule can start it at arrival (slides §26 to §47).")   # 10-29 (the read-through): was "it pays where loading pays (Qwen2.5, Llama-3)", which slides 17-18 refute on Qwen2.5
    write(s, out)


# ====================================================================== 2: the searching time
# 10-14 (the user: "2 can we do it now?"): the two "--" cells of LMCache alone filled from never-load arms with the timers on --
# T149's at one in flight (Llama-2), T146's on Qwen2.5 (the note's addendum).
SEARCH_ROWS = (("one in flight", "idle and light, T145 / T148", "1.73-1.97", "2.28-2.51", "3.63-4.09", "0.72-0.84", "0.98-1.11", "1.24-1.48", "2.45-2.82", "0.62-0.69"),
               ("busy load", "the rule, T146 (4 sessions)", "3.96-4.25", "6.11-7.18", "15.26-16.55", "1.75-1.83", "2.95-3.20", "6.77-11.73", "5.71-6.08", "1.09-1.24"),
               ("overloaded", "the rule, T146 (4 sessions)", "3.93-4.21", "6.00-6.67", "11.50-24.80", "1.74-1.79", "2.80-2.90", "9.49-13.25", "5.67-5.99", "1.17-1.18"))
# 10-20 19:45 (results/notes/searching_time_reading_2026-10-20.md): the same reading on Qwen2.5 and Llama-3, the arms since the copy fix.
SEARCH_Q_ROWS = (("one in flight", "idle and light, T174 (the coin)", "1.88-1.99", "2.41-2.59", "2.79-4.00", "0.78-0.79", "0.94-1.00", "1.09-1.40", "2.66-2.77", "0.67"),   # 10-25 08:05: T188 qwen m0
                 ("busy load", "the rule T167, the coin T173", "3.01-3.11", "3.82-4.09", "7.59-14.50", "1.37-1.52", "2.60-2.83", "12.61-19.07", "4.40-4.63", "0.81"),
                 ("overloaded", "the coin, T173", "3.01-3.10", "4.04-4.27", "7.24-9.15", "1.48-1.57", "2.45-2.62", "25.45-28.23", "4.49-4.67", "0.79"))
SEARCH_L3_ROWS = (("one in flight", "idle and light, T176 (the coin)", "2.08-2.12", "2.61-2.84", "3.77-5.57", "1.05-1.08", "1.28-1.36", "1.71-1.88", "3.14-3.19", "0.67"),   # 10-25 09:28: T188 llama3 m0
                  ("busy load", "the rule T177, the coin T175", "4.12-4.25", "6.61-6.98", "12.30-23.62", "1.85-2.03", "2.59-2.99", "4.35-10.39", "5.97-6.26", "1.14"),
                  ("overloaded", "the rule T177, the coin T176", "4.02-4.29", "6.33-7.19", "11.92-18.51", "1.86-1.99", "2.65-2.96", "7.97-14.53", "5.87-6.28", "1.17-1.23"))
SEARCH_NEW = {("Qwen2.5-7B", "one in flight"), ("Llama-3-8B", "one in flight")}   # 10-25: T188's two cells (the highlight)
SEARCH_BLOCKS = (("Llama-2-7B", "two GPUs", SEARCH_ROWS), ("Qwen2.5-7B", "one GPU", SEARCH_Q_ROWS), ("Llama-3-8B", "two GPUs", SEARCH_L3_ROWS))


def fig_02(out):
    s = Svg("Slide §2: the searching time per request -- what it is (the lookup round trip to LMCache's index and our pricing), how big "
            "per state, against the terms, and where it is paid; read offline from the scheduler's decision lines")
    shead(s, 2, "The searching time: what it is, how big, where it is paid",
          "Three models. Per request at admission: the lookup's round trip to LMCache's index on the worker, then our pricing of the three cuts. Milliseconds.")
    # 10-21 (the user: "i don't see measurement units"): the unit on every column, the three groups named and bracketed
    for x, r, name in ((330, 624, "THE LOOKUP, PER REQUEST"), (630, 919, "OUR PRICING, PER REQUEST"), (925, 1240, "LOOKUP + PRICING")):
        label(s, x, 100, name, MUTED, size=10, right=r); s.line(x, 106, r - 2, 106, GRID, 1.2)
    cols = ((40, 146, "MODEL", ""), (150, 326, "STATE", "requests offered"), (330, 466, "LOOKUP", "mean, ms"), (470, 541, "P90", "ms"), (545, 626, "MAX", "ms"),
            (630, 766, "PRICING", "mean, ms"), (770, 841, "P90", "ms"), (845, 921, "MAX", "ms"), (925, 1056, "BOTH", "mean, ms"), (1060, 1240, "LMCACHE ALONE", "its own lookup, ms"))
    y_end = 160 + (sum(len(r) for _, _, r in SEARCH_BLOCKS) - 1) * 29 + 11
    mark = len(s.parts); new_legend(s, 40, 100, 324, size=9)                            # 10-25: the new results' highlight
    two_row_header(s, cols, y_end)
    for x in (324, 624, 919):
        s.line(x, 92, x, y_end, GRID, 2.4)
    i = 0
    for model, gpus, rows in SEARCH_BLOCKS:
        for k, (st_, sub, lm, lp, lx, pm, pp, px, both, alone) in enumerate(rows):
            y = 160 + i * 29
            if k == 0:
                fit(s, 40, y, model, 14, right=146, fill=INK, weight="bold")
            if k == 1:
                fit(s, 40, y, gpus, 10, right=146, fill=MUTED)
            fit(s, 150, y, st_, 13, right=326, fill=INK, weight="bold")
            if (model, st_) in SEARCH_NEW:
                new_band(s, mark, 1058, 1240, y - 18, y + 11)
            for x, v, w in ((330, lm, "bold"), (470, lp, "normal"), (545, lx, "normal"), (630, pm, "bold"), (770, pp, "normal"), (845, px, "normal"), (925, both, "bold"), (1060, alone, "normal")):
                fit(s, x, y, v, 13, right=x + 110, fill=INK, weight=w)
            s.line(40, y + 11, 1240, y + 11, GRID, 1.0 if k == len(rows) - 1 else 0.5)
            i += 1
    fit(s, 40, 436, "bold: the mean; P90 and max beside it. One in flight: the coin arms; under load: the rule and the coin arms. LMCache alone: never-load arms (one in flight: the light load).", 10, right=1240, fill=MUTED)
    boxes = (("What it is", ["the lookup: a socket round trip to LMCache's index -- which", "chunks exist and in which tier; the pricing: our arithmetic", "over the three cuts. Paid once per request, at admission."], SLATE),
             ("How big, on every model", ["2.7-3.2 ms at one in flight, 4.4-6.3 ms under load (worst 17-28);", "one GPU to ask (Qwen2.5) is the cheapest. LMCache's own lookup", "is 0.6-1.2 ms of it; the rest is our side channel, cost we can shrink."], AMBER),
             ("Against the terms", ["milliseconds against seconds: 0.3 % of a 6,656-token hit's", "recompute (1.81 s), 0.1 % of its SSD load (4.36 s); a tenth of a", "256-token hit's recompute (57 ms). It does not scale with the hit."], BLUE),
             ("Where it is paid", ["under load, inside the wait: a lookup at arrival costs nothing", "visible; at light load, on the critical path -- the case where", "proposition 2 says to skip the check on short hits."], GREEN))
    for k, (name, lines, c) in enumerate(boxes):
        x0, y0 = 40 + (k % 2) * 610, 452 + (k // 2) * 92
        rrect(s, x0, y0, 590, 84, _blend(c, 0.10), stroke=c, sw=1.5, rx=8)
        fit(s, x0 + 16, y0 + 21, name, 13, right=x0 + 580, fill=INK, weight="bold")
        para(s, x0 + 16, y0 + 40, lines, size=11, lh=16, right=x0 + 582)
    para(s, 40, 648, ["The decision row of the five-terms slide is these two pieces added; paid per request, not per token, it is cheapest where the wait already exists.",
                      _resolve("Verdicts: none registered on this table; every cell is a reading of the decision lines, milliseconds against seconds (the bars: slides §25, §27).")],
         size=12, lh=18, right=1240)
    takeaway(s, "Searching costs milliseconds per request against seconds per hit; under load it runs during the wait, at light load proposition 2 skips it.")
    write(s, out)


# ====================================================================== 3: prefetch during the wait
def fig_03(out):
    s = Svg("Slide §3: the third choice, load during the wait -- at arrival the hit's SSD chunks move into CPU memory while the request waits "
            "in line; at admission the rule prices what is left; what it gave on three models, measured; what runs next (T185, T186)")
    shead(s, 3, "The third choice: load during the wait, not only at admission",
          "The wait is seconds and a hit's load fits inside it (Prof. Du's point); per hit the rule then has three choices, not two.")
    steps = (("arrival", "the request reaches the engine", SLATE), ("waiting queue", "seconds under load (slide §1)", AMBER),
             ("admission", "the lookup, the rule, the decision", BLUE), ("prefill", "the first token", GREEN))
    for k, (name, sub, c) in enumerate(steps):
        x0 = 40 + k * 304
        rrect(s, x0, 112, 280, 62, _blend(c, 0.10), stroke=c, sw=1.5, rx=8)
        fit(s, x0 + 16, 138, name, 15, right=x0 + 270, fill=INK, weight="bold"); fit(s, x0 + 16, 160, _resolve(sub), 12, right=x0 + 270, fill=MUTED)
        if k < 3:
            s.line(x0 + 282, 143, x0 + 302, 143, INK, 1.5)
    rrect(s, 40, 192, 1200, 74, _blend(RED, 0.08), stroke=RED, sw=1.5, rx=8)
    fit(s, 56, 218, "THE THIRD CHOICE, under the waiting queue: at arrival, under load, the lookup runs and the hit's SSD chunks move into CPU memory while the request waits", 13, right=1224, fill=INK, weight="bold")
    fit(s, 56, 244, "the GPU holds nothing early; at admission the rule prices what is left: the CPU hop (0.047 s) instead of the SSD hop (4.36 s busy on Llama-2, 0.45 s on Llama-3)", 12, right=1224, fill=MUTED)
    rules = (("When to start it", "only if the predicted wait exceeds the transfer time at the drive's measured rate, counting the preloads already "
                                   "ahead on the drive; at one in flight nothing changes (T186, the timing choice)", AMBER),
             ("What moves, where", "the SSD part of the hit into the CPU tier, not the GPU: the visible cost of the hit falls from the SSD hop to the "
                                    "CPU hop (0.047 s); the GPU's memory is untouched until admission", BLUE),
             ("The budget: the drive", "every preload adds reads to a drive already at 8.0x its floor under load on Llama-2 (512 KB per token): the "
                                        "preloads crowd each other and 44 % finish before admission; at 128 KB per token (Llama-3), 77 % do", RED),
             ("The feedback", "a preload shortens the waits it relies on: the decision must predict the equilibrium wait, which the scheduler can "
                               "read per request, and the drive's queue, which a single load's rate does not show", GREEN))
    for k, (name, text, c) in enumerate(rules):
        x0, y0 = 40 + (k % 2) * 610, 284 + (k // 2) * 94
        card(s, x0, y0, 590, 84, c, tint=0.06)
        fit(s, x0 + 18, y0 + 24, name, 14, right=x0 + 580, fill=INK, weight="bold")
        para(s, x0 + 18, y0 + 44, wrap(text, 11, 556), size=11, lh=15, right=x0 + 582)
    label(s, 40, 478, "WHAT IT GAVE, MEASURED", MUTED, size=11, right=700)
    para(s, 40, 498, wrap(_resolve("Llama-2: a fifth of the load done during the wait; every preload variant behind never-load (T150 +620 / +664 ms, T152 +533 / +702, T154 +888 / +276, "
                                   "T181 +0.21 / +0.12 s): where recomputing pays, the wait buys little. Llama-3: three quarters done, 0.77 s a request saved with every hit "
                                   "preloaded (T179); Qwen2.5: half done, 0.09 s (T169). The wait pays where loading pays (slides §26, §1)."), 12, 1196),
         size=12, lh=17, right=1240)
    # 10-23 (the user, "ok"): the inputs behind slide §26's shares live here (they were its first, second and fifth columns)
    label(s, 40, 546, _resolve("THE INPUTS BEHIND SLIDE §26, PER MODEL: THE SSD LOAD PER HIT TOKEN AND THE WAIT (THE MEAN OF TWO SESSIONS)"), MUTED, size=10, right=1240)
    two_row_header(s, W8_APPX_COLS, 644, y1=564, y2=578, y_rule=584, y_top=554)
    for i, (model, _sub) in enumerate(W8_MODELS):
        y = 601 + i * 19
        fit(s, 40, y, model, 12, right=236, fill=INK, weight="bold")
        for (x, r, _n, _u), row in zip(W8_APPX_COLS[1:], (W8_ROWS[k] for k in W8_APPX)):
            fit(s, x, y, row[2 + i], 12, right=r, fill=INK)
    s.line(40, 644, 1240, 644, GRID, 1)
    takeaway(s, "Load during the wait is the rule's third choice: it pays where loading pays, decided per hit from the measured wait and the drive's state.")
    write(s, out)


# ====================================================================== 4: the five terms, roofline and measured -- every cell a value
# 10-09 11:35 (the user): "include 05_roofline ... with all the values filled ... I don't like the word reported instead of the
# value". The 10-09 deck's slide 5 under this deck's header, its data unchanged (F9), and the two measured rows carry values in
# every cell that has a measurement: the term's own cost (the price minus the measured saving) with the saving and its source
# below. At the busy load the cost reads NEGATIVE -- a loaded or cached request there also skips its wait, every request gained
# (the control moved; T147, T148) -- and the cell says so instead of "reported". Idle and overloaded: T149 measures them
# (Fri-Sun); the cells name it until it banks, then carry its values.
# 10-10 20:00: T149's two Llama-2 sessions fill every cell (results/notes/t149_result_2026-10-10.md). The cell is the term's own
# cost, the price minus the measured saving, over the two sessions; the sub-line the saving and its source. Negative = the treated
# side saved more than the price; "wide" = the interval spans the price (INCONCLUSIVE by the registered bar, said in the footnote).
# 10-13 (the user: "make sure they are up to date"): T149's three INCONCLUSIVE cells re-read after each request's wait -- the CPU load
# busy and overloaded by T156, the GPU hit overloaded by T158 (both CONFIRMS on both models, two sessions each).
# 10-14 (the user: "2 go ahead"): the GPU hit busy, T149's negative cell read on raw TTFT, re-read after the wait by T159 (CONFIRMS on
# both models): no cell reads negative any more.
# 10-14 (the user): busy and overloaded both run B = 4 (vLLM: 3.5-3.8 running), so the CPU-load and GPU-hit cells MERGE across the
# two loads -- one cell, mean [95 % interval] over four sessions (neither term has a per-request timer, so no P90;
# results/notes/slide4_pooled_cells_2026-10-14.md, tools/slide4_pooled_cells.py) -- and a fifth column, B = 8 with up to 32
# offered, the batch held full: T160 fills it (the cells read "T160" until its arms bank).
CPU_CELLS = (("3-5", "saves 220-222"), ("3-8", "saves 220-223"))   # superseded on slide 4 by CPU_TIMED (10-15)
# 10-15 20:00 (T164, Llama-2, both sessions): the CPU load per request on our corrected copy -- (mean, P90, max) us per token at idle,
# light, busy, overloaded (results/notes/t164_result_2026-10-15.md); the batch of 8 in B8_CELLS["cpu"]. The row is timed like the others.
CPU_TIMED = ((22.77, 22.79, 26.22), (22.75, 22.80, 25.95), (22.58, 22.62, 25.83), (22.58, 22.63, 25.72))
CPU_MERGED = ("21 [13, 30], both loads", "saves 240-264, four sessions")
# 10-16 21:36 (T166, Llama-2, both sessions): the SSD load per request on our corrected copy, the page cache evicted (the device
# served every byte) -- busy and overloaded here, the batch of 8 in B8_CELLS["ssd"]. 10-18 03:51 (T173, both sessions): idle and
# light on our copy too (results/notes/t173_result_2026-10-18.md); they were T145's and T144's, on LMCache's copy (220, 322).
SSD_TIMED = ((231, 404, 509), (332, 510, 663), (688, 1510, 2186), (692, 1528, 2296))
GPU_CELLS = (("≤ 6.68", "saves 253-254"), ("≤ 6.68", "saves 232-254"))
GPU_MERGED = ("22 [18, 26], both loads", "saves 251-256, four sessions")
# 10-14 (the user: "let's update the decision time"): the busy cell came from T144's arms (the page-cache evictor running) and the
# overloaded one from T136's, different sessions, so busy read slower; both now from T146's rule arms, both loads in the same four
# sessions (results/notes/decision_time_same_sessions_2026-10-14.md). Idle and light stay the 10-09 deck's (T145, T144).
DEC_CELLS = (F9.FIVE_DEC[0], F9.FIVE_DEC[1], (5.84, 9.38, 25.63), (5.85, 9.00, 26.76))   # ms per request: mean, P90, max
STATES_04 = (("idle", "one in flight, 15 s apart"), ("light", "one in flight, 8 s apart"), ("busy load", "up to 8 offered, B = 4"),
             ("overloaded", "up to 32 offered, B = 4"), ("batch of 8", "up to 32 offered, B = 8"))
B8 = ("T160", "B = 8, running")         # a fifth-column cell until its T160 part banks
# 10-14 21:30: T160's Llama-2 CPU part banked, both sessions (results/notes/t160_result_2026-10-14.md): recompute and decision
# (mean, P90, max per request over the two arms), the CPU load mean [95 %] (price minus saving). None = still running.
# 10-15: T160's SSD part (the two B = 8 arms) fills the last cell.
B8_CELLS = {"rec": (339, 351, 362), "ssd": (702, 1521, 2257), "cpu": (22.63, 22.72, 26.47),      # cpu: T164; ssd: T166 (10-16)
            "gpu": ("84 [77, 90]", "saves 254-255"),         # 23:10: T160's Llama-2 GPU part, both sessions
            "dec": (4.77, 6.14, 9.80)}


def fig_04(out):
    s = Svg("Slide §4: the five terms, roofline and measured -- recompute, SSD load, CPU load, GPU hit and decision time per request, "
            "from idle to overloaded and at a batch of 8, mean, P90 and the worst request, beside each term's idle roofline floor; every measured cell a value")
    shead(s, 4, "The five terms, roofline and measured: from idle to overloaded",
          "Llama-2-7B on two RTX 3090s, hits of 3,328 / 6,656 tokens. Cell: mean / P90 per request; below, mean over floor and the worst.")
    XT, XF, XS, CW = 40, 200, 292, 144
    xs = [XS + k * CW for k in range(5)]
    y = 140
    fit(s, XF, y + 4, "floor, idle", 12, right=XS - 6, fill=INK, weight="bold")
    for x, (name, sub_) in zip(xs, STATES_04):
        fit(s, x, y + 4, name, 13, right=x + CW - 8, fill=INK, weight="bold")
        fit(s, x, y + 22, sub_, 10, right=x + CW - 6, fill=MUTED)
    s.line(XT, y + 34, xs[-1] + CW - 10, y + 34, GRID, 1)

    def row_label(y0, name, unit):
        fit(s, XT, y0, name, 14, right=XF - 8, fill=INK, weight="bold")
        fit(s, XT, y0 + 18, unit, 11, right=XF - 8, fill=MUTED)

    def cells(y0, vals, floor, fmt):
        for x, (mean, p90, worst) in zip(xs, vals):
            fit(s, x, y0, fmt(mean) + " / " + fmt(p90), 14, right=x + CW - 8, fill=INK, weight="bold")
            fit(s, x, y0 + 18, (f"{mean / floor:.1f}x" if floor else "") + (" · " if floor else "") + "max " + fmt(worst), 11,
                right=x + CW - 8, fill=MUTED)

    def measured_cells(y0, cs, merged):
        for x, (main, sub) in zip(xs, cs):
            fit(s, x, y0, main, 14, right=x + CW - 8, fill=INK, weight="bold")
            fit(s, x, y0 + 18, sub, 10, right=x + CW - 6, fill=MUTED)
        x0, x1 = xs[2], xs[3] + CW - 8                    # one cell across busy and overloaded
        s.rect(x0 - 6, y0 - 17, x1 - x0 + 10, 42, _blend(BLUE, 0.07))
        fit(s, x0, y0, merged[0], 14, right=x1, fill=INK, weight="bold")
        fit(s, x0, y0 + 18, merged[1], 10, right=x1, fill=MUTED)

    def pending(y0, key=None, floor=None, fmt=None):
        v, x = B8_CELLS.get(key), xs[4]
        if v is None:
            fit(s, x, y0, B8[0], 14, right=x + CW - 8, fill=MUTED, weight="bold")
            fit(s, x, y0 + 18, B8[1], 10, right=x + CW - 6, fill=MUTED)
        elif isinstance(v[0], str):                       # a cost cell: mean [95 %] and the saving
            fit(s, x, y0, v[0], 14, right=x + CW - 8, fill=INK, weight="bold")
            fit(s, x, y0 + 18, v[1], 10, right=x + CW - 6, fill=MUTED)
        else:                                             # a timed cell: mean / P90, then over the floor and the worst
            fit(s, x, y0, fmt(v[0]) + " / " + fmt(v[1]), 14, right=x + CW - 8, fill=INK, weight="bold")
            fit(s, x, y0 + 18, (f"{v[0] / floor:.1f}x · " if floor else "") + "max " + fmt(v[2]), 11, right=x + CW - 8, fill=MUTED)

    r = y + 62
    row_label(r, "recompute", "us per token")
    fit(s, XF, r, f"{F9.FIVE_FLOOR['rec']}", 14, right=XS - 6, fill=INK); fit(s, XF, r + 18, "105.0 + 38.9", 11, right=XS - 6, fill=MUTED)
    cells(r, F9.FIVE_REC, F9.FIVE_FLOOR["rec"], lambda v: f"{v:,}"); pending(r, "rec", F9.FIVE_FLOOR["rec"], lambda v: f"{v:,}")
    r += 58
    row_label(r, "SSD load", "us per token")
    fit(s, XF, r, f"{F9.FIVE_FLOOR['ssd']}", 14, right=XS - 6, fill=INK)
    cells(r, SSD_TIMED, F9.FIVE_FLOOR["ssd"], lambda v: f"{v:,}"); pending(r, "ssd", F9.FIVE_FLOOR["ssd"], lambda v: f"{v:,}")
    r += 58
    row_label(r, "CPU load", "us per token")
    fit(s, XF, r, f"{F9.FIVE_FLOOR['cpu']}", 14, right=XS - 6, fill=INK)
    cells(r, CPU_TIMED, F9.FIVE_FLOOR["cpu"], lambda v: f"{v:.2f}"); pending(r, "cpu", F9.FIVE_FLOOR["cpu"], lambda v: f"{v:.2f}")
    r += 58
    row_label(r, "GPU hit", "us per cached token")
    g = F9.FIVE_FLOOR["gpu"]
    fit(s, XF, r, f"{g[0]} + {g[1]}", 14, right=XS - 6, fill=INK); fit(s, XF, r + 18, "HBM + attention", 11, right=XS - 6, fill=MUTED)
    measured_cells(r, GPU_CELLS, GPU_MERGED); pending(r, "gpu")
    r += 58
    row_label(r, "decision", "ms per request")
    fit(s, XF, r, "none", 14, right=XS - 6, fill=INK); fit(s, XF, r + 18, "host-side work", 11, right=XS - 6, fill=MUTED)
    cells(r, DEC_CELLS, None, lambda v: f"{v:.2f}"); pending(r, "dec", None, lambda v: f"{v:.2f}")
    for x, lk in zip(xs, F9.FIVE_LOOKUP):
        if lk:
            fit(s, x, r + 36, f"LMCache alone {lk}", 11, right=x + CW - 8, fill=MUTED)
    r += 72
    s.line(XT, r - 22, xs[-1] + CW - 10, r - 22, GRID, 1)
    col_lines(s, [XT, XF] + xs, 132, r - 22)
    fit(s, XT, r, "The SSD row read the device for every byte: idle and light on ours; busy, overloaded and B = 8 on ours.",
        11, right=1000, fill=MUTED)
    para(s, XT, r + 24, ["Verdicts, per row: recompute CONFIRMS (follows the batch, B = 8 against B = 4; with the drive idle it reads 278 / 298, as with loads); CPU load CONFIRMS",
                         "at every load (saves 208-246 us per token against recomputing); GPU hit CONFIRMS at every load (a hit saves time, far below recompute); SSD load and",
                         "decision: measured on the correct copy, no bar (the SSD load follows the drive, not the GPU: 231 to 332 us per token from idle to light, the GPU equally idle)."]
         + wrap("CPU load: per request. GPU hit: the price minus the saving below it, after each request's wait, mean [95 % interval] over four sessions (busy and "
                "overloaded run the same batch of 4); no per-request clock, so no P90. Decision busy and overloaded: the rule arms, both loads in "
                "the same four sessions. Batch of 8: 6.4-6.7 requests ran on average (3.5-3.8 at B = 4). Qwen2.5's SSD line: long hits, ours; its full table: slide §30; Llama-3's: slide §32.", 12, 1196),
         size=12, lh=18, right=1240, fill=INK)
    card(s, 1024, 120, 216, 415, F9.QWEN_C, tint=0.06)
    label(s, 1040, 146, "QWEN2.5, ONE GPU", MUTED, size=10, right=1234)
    para(s, 1040, 170, ["busy load / overloaded,", "mean / P90 per request", "",
                        "recompute 260 / 306-309", "  1.3x its floor of 196.0", "",
                        # 10-18 06:55: the SSD load on our copy, long hits at B = 4, both sessions (results/notes/t173_result_2026-10-18.md)
                        "SSD load 21.0 / 23.4, max 35.1,", "  overloaded 21.2 / 24.1, max 36.5;", "  2.2x its floor of 9.4", "",
                        # 10-14: T146's rule arms, both loads in the same sessions (results/notes/decision_time_same_sessions_2026-10-14.md)
                        "decision 4.22 / 6.30 ms", "  overloaded 4.36 / 6.47 ms", "",
                        # 10-16 02:47: the CPU load timed per request on the fixed copy (T164, both sessions; results/notes/t164_result_2026-10-15.md)
                        "CPU load 5.93 / 6.07, max 9.01,", "  overloaded 5.95 / 6.07, max 9.08;", "  1.4x its floor of 4.26",
                        # 10-14: one GPU-hit cell for busy and overloaded (results/notes/slide4_pooled_cells_2026-10-14.md)
                        "GPU hit 34 idle,", "  15 [12, 19] busy and overloaded",
                        "",
                        # 10-15 00:46: T160's Qwen2.5 CPU part, both sessions (results/notes/t160_result_2026-10-14.md)
                        "batch of 8: recompute", "  309 / 323, 1.6x its floor,", "  CPU load 5.94 / 6.07,",
                        "  decision 3.36 / 4.67 ms,", "  GPU hit 50 [43, 57]"], size=11, lh=15, right=1234)   # 02:21: the Qwen GPU part
    para(s, 40, 640, ["The SSD load moves most: its mean goes from 2.7x its floor with the drive idle to 8.0x at the busy load, its P90 to 17.6x.",
                      "Recompute moves with the batch: 1.5x its floor at one in flight, 1.9x at B = 4, 2.4x at B = 8. The decision averages 2.82 ms idle and 5.84 ms loaded, worst 26.76."],
         size=13, lh=18, right=1240, fill=INK)
    footer(s, 700, "Five terms, idle to overloaded, every one measured: the SSD load moves most; the CPU load stays near its floor, the GPU hit far below recompute.", 15, fill=INK)
    write(s, out)


# ====================================================================== 5: propositions 1 and 2 -- the experiments, indexed
def fig_05(out):
    s = Svg("Slide §5: propositions 1 and 2 as experiments we ran -- for each, the tasks, what they tested, where, and the slide "
            "that carries the figure; the verdicts in one line each")
    shead(s, 5, "Propositions 1 and 2: the experiments we ran",
          "Each proposition is a prediction of the model; each line is a registered experiment that tested it. The figures follow, one per slide.")
    cols = ((40, BLUE, "PROPOSITION 1: THE BREAK-EVEN LENGTH MOVES",
             [("T130, T125", "the recompute price per token follows the batch, not the offered load; on the A100 it is cheaper and still follows the batch", "slide §6"),
              ("T144, T145, T136", "load against recompute per token across the state of one drive, a coin deciding each hit: idle, light, busy", "slide §7"),
              ("T136, T137, T142, T143", "load minus recompute by hit length at the busy load, three models; on Qwen2.5 with every load read from the device", "slide §8")],
             "Found: the crossing moves with the drive's state, and its sign differs between models: Llama-2 recomputes its hits, Qwen2.5 loads them. No fixed length is right across states."),
            (650, GREEN, "PROPOSITION 2: WHETHER TO CHECK AND DECIDE",
             [("T118, T131, T133", "the rule against LMCache's fixed threshold (K = 4096), five Llama-2 sessions; Qwen2.5 ties; the decision's own cost per request", "slide §9"),
              ("T133, T139, T97", "the rule on three workloads: two-document prompts, conversations and the production trace, busy and overloaded", "slide §10"),
              ("T146, T167", "the rule beside the best fixed policy (never load), both models; re-run on our copy with LMCache as shipped beside it (T167)", "slides §11, §25"),
              ("T155, T168", "the rule on a drive whose state changes: a second writer half of each arm, Qwen2.5, against both fixed policies; re-run on our copy (T168)", "slides §22, §27")],
             "Found: deciding beats the fixed threshold where the paths are far apart and ties where they are close; on a dedicated drive it ties the best fixed policy, on a shared one it beats both."))
    for x0, c, title, rows, found in cols:
        card(s, x0, 120, 590, 470, c, tint=0.05)
        label(s, x0 + 18, 148, title, MUTED, size=10, right=x0 + 580)
        y = 184
        for tasks, what, where in rows:
            fit(s, x0 + 18, y, tasks, 14, right=x0 + 440, fill=INK, weight="bold")
            fit(s, x0 + 572, y, where, 12, left=x0 + 450, anchor="end", fill=c, weight="bold")
            para(s, x0 + 18, y + 22, wrap(what, 12, 556), size=12, lh=18, right=x0 + 582)
            y += 86
        s.line(x0 + 18, y - 6, x0 + 572, y - 6, GRID, 0.8)
        para(s, x0 + 18, y + 20, wrap(found, 12, 556), size=12, lh=18, right=x0 + 582, fill=INK)
    para(s, 40, 626, wrap("Every experiment was registered before it ran, with its pass and fail conditions; every figure's numbers are in its banked note. "
                          "What one load costs the others (T92, T151), the prefetch during the wait (T150, T152, T154) and how much of the load is done during the wait, measured on both models (T165, T169; slide §26) "
                          "follow.", 12, 1196),
         size=12, lh=18, right=1240)
    takeaway(s, "Two propositions, each tested by registered experiments on two models: the crossing moves with the state, and deciding pays where the gap is.")
    write(s, out)


# ====================================================================== 6-10: the 10-09 deck's appendix figures under this header
def _reused(n, stem9):
    """The 10-09 figure drawn by its own function, with this deck's header: fig_1009's functions resolve `shead` in their module's
    globals at call time, so it is swapped for the call and restored after. Data, text and sources are the 10-09 deck's."""
    fn9 = dict(F9.FIGURES)[stem9 + ".svg"]

    def fig(out):
        real = F9.shead

        def shead9(s, _k, title, sub):
            shead(s, n, title, sub)
        F9.shead = shead9
        try:
            fn9(out)
        finally:
            F9.shead = real
    return fig


# ====================================================================== 11: never-load beside the rule (T146)
# results/notes/t146_never_load_beside_rule_2026-10-08.md: four sessions (w1, w2 forward; w3, w4 reverse), 32 arms VALID.
T146_ROWS = (("Llama-2-7B", "busy load", ("+6", "+28", "+13", "-16"), "a tie, four of four (within 30 ms; margin 300)"),
             ("Llama-2-7B", "overloaded", ("-51", "-253", "+445", "-342"), "INCONCLUSIVE: one session past the margin"),
             ("Qwen2.5-7B", "busy load", ("-3,055", "-3,054", "-3,085", "-3,062"), "CONFIRMS: never-load is wrong, ten times the margin"),
             ("Qwen2.5-7B", "overloaded", ("-17,489", "-17,377", "-17,340", "-17,363"), "reported, not judged"))


def fig_11(out):
    s = Svg("Slide §11: the rule beside the best fixed policy (never load), four sessions on two models -- rule minus never-load, mean "
            "TTFT per request; a tie on Llama-2 at the busy load, three seconds faster on Qwen2.5; inconclusive on Llama-2 overloaded")
    shead(s, 11, "The rule beside the best fixed policy: never load, four sessions, two models",
          "T146. Rule minus never-load, mean TTFT per request, ms. Never-load: LMCache's own threshold at the context, so no hit reaches it.")
    cols = ((40, "MODEL"), (240, "REQUEST LOAD"), (400, "W1"), (520, "W2"), (640, "W3"), (760, "W4"), (880, "VERDICT (REGISTERED)"))
    for x, name in cols:
        label(s, x, 126, name, MUTED, size=10, right=1240)
    s.line(40, 136, 1240, 136, GRID, 1)
    col_lines(s, [c[0] for c in cols], 114, 166 + (len(T146_ROWS) - 1) * 50 + 22)
    for i, (model, load, vals, verdict) in enumerate(T146_ROWS):
        y = 166 + i * 50
        fit(s, 40, y, model, 15, right=236, fill=INK, weight="bold"); fit(s, 240, y, load, 14, right=396, fill=INK)
        for x, v in zip((400, 520, 640, 760), vals):
            fit(s, x, y, v, 15, right=x + 112, fill=INK, weight="bold" if not v.startswith("+") else "normal")
        fit(s, 880, y, verdict, 12, right=1240, fill=INK)
        s.line(40, y + 22, 1240, y + 22, GRID, 0.8)
    fit(s, 40, 384, "Busy: up to 8 offered; overloaded: up to 32. B = 4, 1,000 requests per arm, hits of 3,328 / 6,656 tokens, disk on, timers on. T167 re-runs busy on three models: slide §25.",
        11, right=1240, fill=MUTED)
    boxes = (("What the rule did", "Llama-2: it recomputed almost every hit it priced; the few it loaded under overload paid or saved seconds each. Qwen2.5: it loaded every hit it priced. The same rule, no change between models: what differs is the measured state it reads.", BLUE),
             ("What it says for proposition 2", "Where loading never pays (Llama-2, this drive) deciding costs nothing the rule does not recover: a tie within tens of ms. Where loading always pays (Qwen2.5) the rule finds it, and never-load loses three seconds per request. One rule, both answers.", GREEN),
             ("The open edge", "Llama-2 overloaded: three sessions inside the margin, one at +445 ms from the rule's few loads there -- a gamble it does not price: what one load costs the others. T92 and T151 measured it within one arm: slide §14.", RED))
    for k, (name, text, c) in enumerate(boxes):
        x0 = 40 + k * 404
        card(s, x0, 412, 392, 150, c, tint=0.06)
        fit(s, x0 + 18, 440, name, 14, right=x0 + 380, fill=INK, weight="bold")
        para(s, x0 + 18, 464, wrap(text, 11, 360), size=11, lh=17, right=x0 + 384)
    para(s, 40, 600, wrap("Never-load is the best FIXED policy on Llama-2 on this drive (the coin: recompute is faster or ties in every state); on Qwen2.5 it is "
                          "the worst (loading wins at every length). A fixed policy is right on one model; the rule is within the margin on one and ten times past "
                          "it on the other.", 12, 1196), size=12, lh=18, right=1240)
    takeaway(s, "One rule, two models: it ties never-load where loading never pays and beats it by three seconds where loading always pays.")
    write(s, out)


# ====================================================================== 12: the model, with the line as a window
# The 09-30 model slide (fig_0930.fig_02, shown 10-09 with T_GPU as (HBM read + attention) x n_GPU) redrawn with ONE addition
# (the user, 10-09 16:30): the wait in line before admission, W_q, as a WINDOW. Both paths pay it, so it is not a sixth term;
# a load started at arrival pays only what sticks out past it, so the visible SSD cost becomes max(0, T_SSD - W_q); at light
# load W_q = 0 and the model is the 10-09 one. The third assumption (the paths add) becomes the window rule, and a fifth says
# the wait is read live under the policy (loads shorten the waits they rely on). Still no measured number on this slide.
MODEL_ASSUMPTIONS = [
    "the tier's wait and rate are known at the hit, from the loads that just finished -- a recent average, not the worst case",
    "the price per token is known from the engine's own steps, read only from requests large enough to price",
    "the load may start at arrival: what fits inside the wait, W_q, is off the path -- an upper bound, since waiting reads share the drive (measured on slide §26)",
    "the wait in line is read live, under the policy itself: loads shorten the waits they rely on, so a baseline wait would mislead",
    "both decisions are taken on the scheduler side, where the batch, the waiting reads and the line are known",
]


def fig_12(out):
    s = Svg("Slide §12: the model with the line as a window -- the prompt split by where its parts sit, the cut, the wait in line "
            "before admission that both paths pay and a load started at arrival can hide in, the two paths, the equations with the "
            "visible SSD cost, the five assumptions; schematic, no measured number")
    shead(s, 12, "The model: two paths, two decisions, and loading during the wait",
          "Decision 1 at arrival: start the load into CPU memory if it fits the wait. Decision 2 at admission: load what is left, or recompute.")
    label(s, 40, 104, "ONE REQUEST'S PROMPT, N TOKENS: THE THREE CHOICES", MUTED, size=11, right=700)
    SEGX = [(300, 450, "already on the GPU"), (450, 630, "cached in CPU memory"), (630, 830, "cached on the SSD"), (830, 1000, "not cached")]
    centered(s, 245, 126, "cut =", 12, 196, 294, fill=INK, weight="bold")
    for x0, x1, name in SEGX:
        centered(s, (x0 + x1) / 2, 126, name, 12, x0 + 2, x1 - 2, fill=MUTED, weight="bold")
    RH, RG, RY0 = 24, 6, 134
    for k, (name, cells) in enumerate(P.CUT_ROWS):
        y0 = RY0 + k * (RH + RG)
        fit(s, 40, y0 + 17, name, 13, right=194, fill=INK, weight="bold")
        centered(s, 245, y0 + 17, P.CUT_VALUES[k], 13, 196, 294, fill=INK, weight="bold")
        for (x0, x1, _), cell in zip(SEGX, cells):
            col = {"used as it is": P.SLATE, "load": RED, "recompute": BLUE}[cell]
            P.stage(s, x0, x1, y0, y0 + RH, cell, col, size=12, tint=0.16 if cell != "used as it is" else 0.08, sw=1.2)
        cut_x = SEGX[k][1]
        s.line(cut_x, y0 - 3, cut_x, y0 + RH + 3, INK, 3.5)
    para(s, 1016, RY0 + 12, P.CUT_DEF, size=12, lh=16, right=1240, fill=INK)

    # ---- B. the line as a window, then the decision, then the two paths (time runs left to right)
    DY = 240
    LY, RY, H = DY + 4, DY + 68, 38
    rrect(s, 40, LY - 4, 276, RY + H + 4 - (LY - 4), _blend(P.PURPLE, 0.08), stroke=P.PURPLE, sw=1.5, rx=8)
    centered(s, 178, LY + 16, "in line before admission:  W_q", 13, 44, 312, fill=P.PURPLE, weight="bold")
    centered(s, 178, LY + 34, "both paths pay it; it cancels in the choice", 11, 44, 312, fill=MUTED)
    # on the load lane, inside the window: a load started at arrival (dashed: the pilot, T150)
    bx0, bx1, by0, by1 = 52, 304, RY - 2, RY + H + 2
    for (x0, y0, x1, y1) in ((bx0, by0, bx1, by0), (bx0, by1, bx1, by1), (bx0, by0, bx0, by1), (bx1, by0, bx1, by1)):
        s.dashed(x0, y0, x1, y1, RED, 1.5, dash=5, gap=4)
    centered(s, 178, RY + 15, "decision 1, at arrival: start the read?", 11, 54, 302, fill=RED, weight="bold")
    centered(s, 178, RY + 31, "if it fits W_q: read into CPU memory", 11, 54, 302, fill=RED)
    P.diamond(s, 362, DY + 46, GREEN, r=14)
    centered(s, 362, DY + 84, "decision 2", 11, 324, 400, fill=GREEN, weight="bold")
    centered(s, 362, DY + 100, "costs t_dec", 11, 320, 404, fill=GREEN)
    s.line(376, DY + 46, 392, DY + 46, GREEN, 2)
    s.line(392, LY + H / 2, 392, RY + H / 2, GREEN, 2)
    P.arrow_h(s, 392, 408, LY + H / 2, GREEN, width=2, size=6)
    P.arrow_h(s, 392, 408, RY + H / 2, GREEN, width=2, size=6)
    fit(s, 412, LY - 8, "The load path: the tier's state -- only what sticks out past W_q is on the path", 12, right=980, fill=RED, weight="bold")
    P.stage(s, 412, 612, LY, LY + H, "waiting reads on the tier:  W", P.PURPLE, size=12)
    P.arrow_h(s, 614, 628, LY + H / 2, MUTED, width=2, size=6)
    P.stage(s, 630, 850, LY, LY + H, "move the bytes:  bytes / R", RED, size=12)
    P.arrow_h(s, 852, 866, LY + H / 2, MUTED, width=2, size=6)
    P.stage(s, 868, 980, LY, LY + H, "into GPU memory", P.SLATE, size=11)
    fit(s, 412, RY - 8, "The recompute path: token length and GPU load", 12, right=980, fill=BLUE, weight="bold")
    P.stage(s, 412, 980, RY, RY + H, "prefill on the GPU:  price per token p(B, G)  times the tokens not loaded", BLUE, size=12)
    P.stage(s, 1030, 1150, LY + 24, RY + 18, "first token", GREEN, size=14, weight="bold")
    P.arrow_h(s, 982, 1028, LY + H / 2, MUTED, width=2, size=6)
    P.arrow_h(s, 982, 1028, RY + H / 2, MUTED, width=2, size=6)

    # ---- C. the equations: the five terms, and the visible SSD cost under the window
    EY = 356
    rrect(s, 40, EY, 1200, 206, "#ffffff", stroke=GRID, sw=1.2, rx=8)
    rows = [("T_CPU(cut)  =  W_C + bytes_C(cut) / R_C", "if cut > zero;  zero otherwise", "wait in line + transfer time", P.AMBER),
            ("T_SSD(cut)  =  W_S + t0 + bytes_S(cut) / R_S", "if cut > n_C;  zero otherwise", "wait in line + a read's fixed cost + transfer time", RED),   # 10-30: t0, as slide 6 and the code price it
            ("T_SSD seen(cut)  =  max(0, T_SSD(cut) \u2212 W_q)", "when decision 1 started the read", "the read left after the wait; inside W_q it costs this request nothing; W_q = 0 at light load", P.PURPLE),
            ("T_rec(cut)  =  p(B, G)  \u00b7  (N  \u2212  n_GPU  \u2212  cut)", "", "prefill time per token, under the current batch B and GPU memory G", BLUE),
            ("T_GPU  =  (HBM read + attention)  \u00b7  n_GPU", "", "tokens already on the GPU: read their KV, attend over them; same for every cut", P.SLATE),
            ("t_dec  =  t_lookup + t_price", "", "lookup round trip plus pricing the three cuts; under load the lookup runs inside W_q", GREEN)]
    for k, (eq, cond, why, c) in enumerate(rows):
        y = EY + 24 + k * 22
        fit(s, 60, y, eq, 14, right=470, fill=c, weight="bold")
        if cond:
            fit(s, 478, y, cond, 12, right=690, fill=c)
        fit(s, 700, y, why, 11, right=1228, fill=MUTED)
    s.line(60, EY + 148, 1220, EY + 148, GRID, 1)
    defs = list(P.MODEL_DEFS[:5]) + ["W_q: the wait in line before admission, read per request from the scheduler"]
    for k, (a, b) in enumerate(zip(defs[0::2], defs[1::2])):
        dy = EY + 164 + k * 16
        fit(s, 60, dy, a, 11, right=636, fill=MUTED)
        fit(s, 650, dy, b, 11, right=1228, fill=MUTED)

    # ---- D. the assumptions, in plain words (five: the window replaces "the paths add"; the live wait is new)
    AY = 576
    label(s, 40, AY, "WHAT THE MODEL ASSUMES", MUTED, size=11, right=400)
    for i, a in enumerate(MODEL_ASSUMPTIONS):
        ay = AY + 19 + i * 16
        s.circle(52, ay - 5, 3, INK)
        fit(s, 64, ay, a, 12, right=1240, fill=INK)
    # 10-17 (the user: "keep slide 12 pure modelling, remove the measured line"): the window stated as the model's assumption;
    # T165 measures it on slide 26
    takeaway(s, "Token length and GPU load sit on the recompute path; the tier's state on the load path; a load can run during the wait, measured on slide §26.")
    write(s, out)


# ====================================================================== 13: the prefetch pilot, measured (T150)
# One row per session and load. Values from results/notes/t150_result_2026-10-11.md: mean TTFT per arm, ms; the two differences
# as the per-request mean joined by request id with its naive interval. Session h2's row is filled when it banks.
T150_ROWS = (("h1", "busy", "7,602", "7,543", "8,222", "+620 [+467, +772]", "-59 [-108, -10]"),
             ("h1", "overloaded", "42,088", "41,948", "49,459", "+7,379 [+6,702, +8,056]", "-141 [-394, +113]"),
             ("h2", "busy", "7,640", "7,537", "8,304", "+664 [+497, +831]", "-103 [-138, -68]"),
             ("h2", "overloaded", "42,377", "42,265", "49,777", "+7,400 [+6,587, +8,214]", "-130 [-315, +54]"))
T150_VERDICT = "REFUTES. Busy load: rule + prefetch is +620 and +664 ms slower than never-load (bar \u2212300), both sessions; the overloaded rows carry no bar."
T150_CARDS = (("What the prefetch did", "Busy: 230 and 225 GB moved from the SSD into the CPU tier while requests waited (sessions h1, h2); the device read 441 and 444 GB against 1.7 GB in the rule arm beside it; 104 of 402 and 100 of 413 prefetched requests reached admission with the hit CPU-resident (26 %, 24 %), the rest still on disk or evicted. Overloaded: 272 and 295.5 GB moved, 549 and 597 GB read, 229 of 506 and 240 of 528 CPU-resident (45 %)."),
              ("Where the cost lands", "The median barely moves (busy P50 -95 and -278 ms); the tail does (busy P95 +5,024 and +5,605 ms, overloaded +23,834 and +32,865). The wait in line grows, 5.03 to 5.57 s and 5.07 to 5.65 s busy, 39.5 to 46.6 s and 39.8 to 46.8 s overloaded: the prefetch's reads sit in the drive's queue beside everyone's stores, and the hits it makes resident are then loaded, a CPU hop per request that never-load does not pay."),
              ("What it says for the wait", "The lookup fits inside the wait (11 ms against 5 s): the wait the model slide counts on exists. The LOAD inside it is not free: it pays on the drive's queue and on the batch, and both land on everyone. A second pilot would prefetch only when the predicted wait exceeds the transfer time, budget its reads by the drive's queue and promote in admission order. The next two pilots (T152, T154) did; both lost as well."))


def fig_13(out):
    s = Svg("Slide §13: prefetch during the wait, the pilot (T150) -- the rule + prefetch against never-load and the rule alone, mean TTFT per "
            "request on Llama-2 at the busy and overloaded loads, two sessions; REFUTES: the blind prefetch costs 620-664 ms busy and 7.4 s overloaded")
    shead(s, 13, "The prefetch pilot: rule + prefetch beside never-load and the rule alone",
          "T150. Llama-2-7B on two RTX 3090s. Mean TTFT per request, ms; the CPU tier 24 GB per rank in every arm; every SSD load read from the device.")
    cols = ((40, "SESSION"), (130, "REQ. LOAD"), (260, "NEVER-LOAD"), (400, "THE RULE"), (540, "RULE + PREFETCH"), (720, "PREFETCH \u2212 NEVER-LOAD"), (1000, "RULE \u2212 NEVER-LOAD"))
    for x, name in cols:
        label(s, x, 126, name, MUTED, size=10, right=1240)
    s.line(40, 136, 1240, 136, GRID, 1)
    col_lines(s, [c[0] for c in cols], 114, 164 + (len(T150_ROWS) - 1) * 40 + 18)
    for i, (sess, load, ln, lz, lp, dpf, drule) in enumerate(T150_ROWS):
        y = 164 + i * 40
        fit(s, 40, y, sess, 15, right=126, fill=INK, weight="bold"); fit(s, 130, y, load, 14, right=256, fill=INK)
        fit(s, 260, y, ln, 15, right=396, fill=INK); fit(s, 400, y, lz, 15, right=536, fill=INK); fit(s, 540, y, lp, 15, right=716, fill=INK)
        fit(s, 720, y, dpf, 15, right=996, fill=RED if dpf.startswith("+") else GREEN if dpf.startswith("-") else MUTED, weight="bold")
        fit(s, 1000, y, drule, 14, right=1240, fill=INK)
        s.line(40, y + 18, 1240, y + 18, GRID, 0.8)
    fit(s, 40, 334, "Busy load: bursts of up to 8 offered; overloaded: up to 32. B = 4, 1,000 requests per arm, hiloc4800L, disk tier on; the differences are per-request means joined by id, with a naive interval.",
        11, right=1240, fill=MUTED)
    fit(s, 40, 350, "The bar, registered before the run: CONFIRMS if prefetch \u2212 never-load < \u2212300 ms at the busy load in every valid session; REFUTES if \u2265 \u2212300 ms in every one; else INCONCLUSIVE.",
        11, right=1240, fill=MUTED)
    fit(s, 40, 370, "Verdict: " + T150_VERDICT, 13, right=1240, fill=INK, weight="bold")
    for k, (name, text) in enumerate(T150_CARDS):
        x0 = 40 + k * 404
        card(s, x0, 384, 392, 196, (RED, AMBER, BLUE)[k], tint=0.06)
        fit(s, x0 + 18, 412, name, 14, right=x0 + 380, fill=INK, weight="bold")
        para(s, x0 + 18, 436, wrap(text, 11, 360), size=11, lh=17, right=x0 + 384)
    para(s, 40, 606, wrap("The rule alone ties never-load, as in T146 (-59 and -103 ms busy). Adding a blind prefetch inside the wait makes the arm slower, and more so "
                          "the heavier the load: +620 and +664 ms at the busy load, +7,379 and +7,400 ms overloaded, almost all of it in the tail. Everything "
                          "replicates between the sessions; what the pilot measured is the cost of a load that nobody priced.", 12, 1196), size=12, lh=18, right=1240)
    takeaway(s, "The lookup fits inside the wait; a blind load inside it does not: its reads and the hits it enables slow everyone, so the tail pays.")
    write(s, out)


# ====================================================================== 14-16: proposition 3 and the closed caveats (10-12)
P3_ROWS = (("Llama-2-7B", "T151, 3,000 req", "u1", "+2,395 ms", "[-2,151, +2,182]", "+130 ms", "CONFIRMS, above the null"),      # 10-23 (the user): a verdict on every row
           ("Llama-2-7B", "T151, 3,000 req", "u2", "+3,092 ms", "[-2,332, +2,116]", "+175 ms", "CONFIRMS, above the null"),
           ("Llama-2-7B", "T92, 1,000 req", "y1", "+4,528 ms", "[-3,635, +3,264]", "+260 ms", "INCONCLUSIVE, above the null"),
           ("Llama-2-7B", "T92, 1,000 req", "y2", "+2,353 ms", "[-3,790, +3,414]", "+149 ms", "INCONCLUSIVE, inside the null"),
           ("Qwen2.5-7B", "T92, 1,000 req", "y1", "-1,946 ms", "[-3,023, +2,806]", "-84 ms", "no bar, measured"),
           ("Qwen2.5-7B", "T92, 1,000 req", "y2", "-2,005 ms", "[-2,840, +2,535]", "-92 ms", "no bar, measured"))


def _table(s, cols, rows, y0, dy, colour_col=None):
    for x, name in cols:
        label(s, x, y0 - 30, name, MUTED, size=10, right=1240)
    s.line(40, y0 - 20, 1240, y0 - 20, GRID, 1)
    col_lines(s, [c[0] for c in cols], y0 - 42, y0 + (len(rows) - 1) * dy + 14)
    for i, row in enumerate(rows):
        y = y0 + i * dy
        for k, ((x, _n), v) in enumerate(zip(cols, row)):
            right = cols[k + 1][0] - 6 if k + 1 < len(cols) else 1240
            colour = INK
            if k == colour_col:
                colour = RED if v.startswith("+") else GREEN if v.startswith("-") else INK
            fit(s, x, y, v, 14 if k else 13, right=right, fill=colour, weight="bold" if k in (0, colour_col) else "normal")
        s.line(40, y + 14, 1240, y + 14, GRID, 0.8)


def fig_14(out):
    s = Svg("Slide §14: proposition 3 measured -- what one load costs the requests behind it, within one arm, on two models (T92, T151); "
            "CONFIRMS on Llama-2, the opposite sign on Qwen2.5")
    shead(s, 14, "A load costs the requests behind it: measured within one arm, two models",
          "T92 and T151. The coin's share of loads alternates by blocks of 50 requests (P 0.9 / 0.1); E = recomputed requests' mean TTFT, high minus low blocks.")
    cols = ((40, "MODEL"), (190, "TEST"), (360, "SESSION"), (450, "E"), (600, "NULL, 2.5-97.5 %"), (820, "PER EXTRA LOAD"), (980, "AGAINST THE NULL"))
    _table(s, cols, P3_ROWS, 150, 34, colour_col=3)
    fit(s, 40, 360, "Anchor load: bursts of up to 8 offered, B = 4, every load read from the device. Null: the same E under 2,000 relabellings of whole blocks.",
        11, right=1240, fill=MUTED)
    fit(s, 40, 384, "Verdict, registered: T151 CONFIRMS on Llama-2 -- above the null's 97.5th percentile in both sessions. T92 alone was INCONCLUSIVE (one of two).",
        13, right=1240, fill=INK, weight="bold")
    cards = (("How it is measured", "Inside one arm the coin loads 90 % of the hits in one block of 50 requests and 10 % in the next. The requests the coin recomputes "
              "sit among many loads, then among few; their TTFT difference is what the others' loads cost them. Drift and waiting shared by a block are in the null."),
             ("Why the two models differ", "The sign follows the load's own value. On Llama-2 a long hit loads slower than it recomputes, so each extra load stalls "
              "the steps the others wait on: +130 to +175 ms per load (T151). On Qwen2.5 a load is faster than the recompute it replaces: the others gain."),
             ("The loaded requests pay too", "On Llama-2 a load among many loads is slower than among few: +1,501 and +214 ms (T151). That part is the drive's "
              "queue -- the one shared resource only a load uses, and the one the price term (next slide) charges."))
    for k, (name, text) in enumerate(cards):
        x0 = 40 + k * 404
        card(s, x0, 410, 392, 200, (RED, BLUE, AMBER)[k], tint=0.06)
        fit(s, x0 + 18, 438, name, 14, right=x0 + 380, fill=INK, weight="bold")
        para(s, x0 + 18, 462, wrap(text, 11, 360), size=11, lh=17, right=x0 + 384)
    para(s, 40, 638, wrap("3,000 requests per arm (60 blocks) instead of 1,000: the power check on T92's own data found the noise between blocks larger than "
                          "within them, so more blocks close the gap and a thinner share does not; the null narrowed from about 7 s to 4.3 s as predicted.", 12, 1196),
         size=12, lh=18, right=1240)
    takeaway(s, "A load is not free for the others: on Llama-2 each extra load costs every request behind it +130 to +175 ms.")
    write(s, out)


REPLAY_ROWS = (("Llama-2-7B", "96", "42,338", "291", "0.69 %"), ("Qwen2.5-7B", "98", "37,301", "0", "0.00 %"))


def fig_15(out):
    s = Svg("Slide §15: the price of a load for the others inside the rule -- the model says the GPU-side externality is the request's own time "
            "times the same exposure on both paths, so only the drive's queue can move a decision; the offline replay flips 0.69 % on Llama-2 and none on Qwen2.5")
    shead(s, 15, "The price for the others: what the model says, and what it would change",
          "T153. LMCache 0.5.4's load is blocking: a request admitted with a load holds its first step, and every request in that step waits with it.")
    EY = 120
    rrect(s, 40, EY, 1200, 168, "#ffffff", stroke=GRID, sw=1.2, rx=8)
    rows = [("total(load)  =  T_load (1 + k)  +  the drive term", "k requests exposed: the batch and the line", RED),
            ("total(recompute)  =  T_rec (1 + k)", "the same k: the GPU-side cost to others flips no decision", BLUE),
            ("ext(load)  =  s x lambda_L x (W_S + s),   s = SSD bytes / R_S", "the loads that arrive while it is queued or served wait s longer", P.PURPLE),
            ("lambda_L = the scheduler's own SSD loads per second, last 60 s", "measured in-run; zero when nobody else loads", MUTED)]
    for k, (eq, why, c) in enumerate(rows):
        y = EY + 34 + k * 36
        fit(s, 60, y, eq, 15, right=640, fill=c, weight="bold")
        fit(s, 660, y, why, 12, right=1228, fill=MUTED)
    label(s, 40, 330, "THE OFFLINE REPLAY: EVERY BANKED DECISION RE-PRICED WITH THE TERM", MUTED, size=11, right=1240)
    cols = ((40, "MODEL"), (260, "ARMS"), (400, "DECISIONS WITH AN SSD PART"), (720, "FLIPPED"), (880, "SHARE"))
    _table(s, cols, REPLAY_ROWS, 386, 36)
    fit(s, 40, 470, "194 banked arms, lambda_L from each arm's own SSD loads. The largest share in one arm is 9.6 % (66 of 690); every other arm is at or under 3 %.",
        11, right=1240, fill=MUTED)
    fit(s, 40, 484, "No bar registered: an offline replay of banked decisions, reported, not judged; the pair that would test it is not queued.", 11, right=1240, fill=MUTED)   # 10-23 (the user)
    cards = (("What the model explains", "T92's sign on both models, from the own-cost difference alone: where a load is slower than the recompute it "
              "replaces, the others wait longer (Llama-2); where it is faster, they wait less (Qwen2.5)."),
             ("Why so little flips", "On Llama-2 the rule already recomputes almost every hit (9 SSD loads in 1,000 requests in T150's rule arms), so "
              "the drive is quiet. On Qwen2.5 the KV is a ninth of Llama-2's per token and the term grows with s squared."),
             ("What it costs to test it", "A GPU pair, the rule against the rule + the term, is expected to tie: about eleven engine hours to confirm "
              "a predicted null. The code is built and tested behind its own flag; the pair is not queued."))
    for k, (name, text) in enumerate(cards):
        x0 = 40 + k * 404
        card(s, x0, 496, 392, 150, (BLUE, AMBER, P.SLATE)[k], tint=0.06)
        fit(s, x0 + 18, 524, name, 14, right=x0 + 380, fill=INK, weight="bold")
        para(s, x0 + 18, 548, wrap(text, 11, 360), size=11, lh=17, right=x0 + 384)
    takeaway(s, "The others' cost is real, and on this drive the rule's own-cost choice already minimises it: the drive term moves under 1 % of decisions.")
    write(s, out)


def fig_16(out):
    s = Svg("Slide §16: two caveats closed -- the cool-down floor (T99) moves the measured time by less than 100 ms, and LMCache 0.5.4's eviction "
            "crash is theirs, reproduced with their classes alone (T73)")
    shead(s, 16, "Two caveats closed: the cool-down floor and the eviction crash",
          "T99 and T73. Each was a footnote on every result since September; both are now measured.")
    # T99
    card(s, 40, 120, 592, 470, BLUE, tint=0.05)
    fit(s, 60, 150, "T99: does a longer cool-down move the result?", 16, right=620, fill=INK, weight="bold")
    para(s, 60, 178, wrap("The same rule arm after the standard 1,200 s cool-down and after 3,600 s; Llama-2, the busy load, 1,000 requests; two sessions, "
                          "the order reversed in the second.", 12, 540), size=12, lh=18, right=620)
    cols = ((60, "SESSION"), (150, "START TEMP"), (290, "LONG - STANDARD"), (480, "PER REQUEST"))
    for k, (x, name) in enumerate(cols):
        label(s, x, 262, name, MUTED, size=10, right=(cols[k + 1][0] - 8) if k + 1 < len(cols) else 620)
    for i, (sess, temp, d, pr) in enumerate((("q1", "44 vs 45 C", "-41 ms", "[-86, +3]"), ("q2", "44 vs 48 C", "+65 ms", "[+36, +94]"))):
        y = 296 + i * 34
        fit(s, 60, y, sess, 14, right=146, fill=INK, weight="bold"); fit(s, 150, y, temp, 13, right=286, fill=INK)
        fit(s, 290, y, d, 15, right=476, fill=INK, weight="bold"); fit(s, 480, y, pr, 13, right=620, fill=INK)
    col_lines(s, [c[0] for c in cols], 250, 340)
    fit(s, 60, 384, "CONFIRMS: under 100 ms both sessions, opposite signs.", 13, right=620, fill=INK, weight="bold")
    para(s, 60, 412, wrap("The tier-temperature WARN carried by every pair since 09-05 is immaterial at the spreads measured here. Caveat: on a cool evening "
                          "the two caps separated the start temperature by only 1 and 4 C, under the 5-7 C the WARN was raised for.", 12, 540),
         size=12, lh=18, right=620)
    # T73
    card(s, 648, 120, 592, 470, AMBER, tint=0.05)
    fit(s, 668, 150, "T73: whose defect is the eviction crash?", 16, right=1228, fill=INK, weight="bold")
    para(s, 668, 178, wrap("LMCache 0.5.4's. Its disk backend re-stores a chunk it already holds, and that write is not serialised with its own eviction, "
                           "so a key can stay in its dict with the file gone; the next eviction's os.remove kills the worker.", 12, 540),
         size=12, lh=18, right=1228)
    facts = ("Reproduced with LMCache's classes alone, none of our code loaded, no GPU: the forced interleaving raises FileNotFoundError from its own remove().",
             "The natural race, 20 s and four threads: 24 and 23 missing files per 4,184 and 4,463 evictions; none when re-stores are refused.",
             "Across 481 serve logs: 2 crashes before our guard (09-07), 0 counted events in 251 gated arms; the count was never printed in 197 plain arms.",
             "Our guard turns the dead worker into a counted no-op in every arm since 09-08; a one-line change makes it print its count at exit in every arm.")
    y = 270
    for f in facts:
        lines = wrap(f, 12, 520)
        s.circle(674, y - 5, 3, INK)
        para(s, 686, y, lines, size=12, lh=18, right=1228)
        y += 18 * len(lines) + 12
    takeaway(s, "Neither caveat moves a result: the cool-down floor is under 100 ms, and the crash is LMCache's, guarded in every arm since 09-08.")
    write(s, out)


# ====================================================================== 17: the prefetch pilot 2, measured (T152)
# Values from results/notes/t152_result_2026-10-12.md: mean TTFT per arm, ms; the differences as per-request means joined by id.
T152_ROWS = (("r1", "busy", "7,695", "7,691", "8,227", "+533 [+358, +707]", "-4 [-40, +32]"),
             ("r1", "overloaded", "42,875", "43,183", "50,509", "+7,634 [+6,884, +8,384]", "+308 [+85, +531]"),
             ("r2", "busy", "7,755", "7,791", "8,457", "+702 [+561, +843]", "+35 [-0, +71]"),
             ("r2", "overloaded", "43,233", "42,907", "53,708", "+10,475 [+9,564, +11,386]", "-326 [-537, -115]"))
T152_VERDICT = "REFUTES. Busy load: rule + levers is +533 and +702 ms slower than never-load (bar \u2212300), both sessions; the overloaded rows carry no bar."
T152_CARDS = (("What the levers did", "The predictor works: busy wait predicted 7.52 s against 7.27 s actual (r1) and 7.92 against 7.55 s (r2), a mean absolute error of 1.88 and 1.78 s. The fit cut little: 65 and 171 hits trimmed, 33 and 62 with nothing that fit, and the arms still promoted 238.2 and 196.8 GB, against T150's 230 and 225 GB. A 5 to 8 s wait carries a whole hit at the drive's read rate."),
              ("Where the cost lands", "The wait in line grows: busy 5.10 to 5.60 s and 5.14 to 5.79 s, overloaded 40.22 to 47.40 s and 40.56 to 50.49 s. The median improves (busy P50 -413 and -211 ms) and the tail pays (P95 +5,358 and +4,894 ms). The rule then loads what the prefetch made resident: 145 and 221 CPU-part decisions against 21 in the rule's own arm."),
              ("What it says", "The wait can be predicted to within about 2 s at the busy load, and a load can be done during the wait. Moving the hit inside it still costs more than it saves on this drive, with or without the levers: the cost is the drive's queue and the CPU hop, not late promotions. Pilot 3 (T154) priced the fit at the rate the promotions realize and halved the pinned share; it lost as well."))


def fig_17(out):
    s = Svg("Slide §17: prefetch during the wait, pilot 2 with the three levers (T152) -- the rule + levers against never-load and the rule alone, "
            "mean TTFT per request on Llama-2 at the busy and overloaded loads, two sessions; REFUTES: the levers do not move the cost")
    shead(s, 17, "Prefetch pilot 2: three levers, and the cost does not move",
          "T152. Llama-2-7B on two RTX 3090s. Mean TTFT per request, ms; the CPU tier 24 GB per rank in every arm; every SSD load read from the device.")
    cols = ((40, "SESSION"), (130, "REQ. LOAD"), (260, "NEVER-LOAD"), (400, "THE RULE"), (540, "RULE + LEVERS"), (720, "LEVERS \u2212 NEVER-LOAD"), (1000, "RULE \u2212 NEVER-LOAD"))
    for x, name in cols:
        label(s, x, 126, name, MUTED, size=10, right=1240)
    s.line(40, 136, 1240, 136, GRID, 1)
    col_lines(s, [c[0] for c in cols], 114, 164 + (len(T152_ROWS) - 1) * 40 + 18)
    for i, (sess, load, ln, lz, lv, dlv, drule) in enumerate(T152_ROWS):
        y = 164 + i * 40
        fit(s, 40, y, sess, 15, right=126, fill=INK, weight="bold"); fit(s, 130, y, load, 14, right=256, fill=INK)
        fit(s, 260, y, ln, 15, right=396, fill=INK); fit(s, 400, y, lz, 15, right=536, fill=INK); fit(s, 540, y, lv, 15, right=716, fill=INK)
        fit(s, 720, y, dlv, 15, right=996, fill=RED if dlv.startswith("+") else GREEN if dlv.startswith("-") else MUTED, weight="bold")
        fit(s, 1000, y, drule, 14, right=1240, fill=INK)
        s.line(40, y + 18, 1240, y + 18, GRID, 0.8)
    fit(s, 40, 334, "Busy load: bursts of up to 8 offered; overloaded: up to 32. B = 4, 1,000 requests per arm, hiloc4800L, disk tier on; the differences are per-request means joined by id, with a naive interval.",
        11, right=1240, fill=MUTED)
    fit(s, 40, 350, "The bar, registered before the run: CONFIRMS if rule + levers \u2212 never-load < \u2212300 ms at the busy load in every valid session; REFUTES if \u2265 \u2212300 ms in every one; else INCONCLUSIVE.",
        11, right=1240, fill=MUTED)
    fit(s, 40, 370, "Verdict: " + T152_VERDICT, 13, right=1240, fill=INK, weight="bold")
    for k, (name, text) in enumerate(T152_CARDS):
        x0 = 40 + k * 404
        card(s, x0, 384, 392, 196, (BLUE, RED, AMBER)[k], tint=0.06)
        fit(s, x0 + 18, 412, name, 14, right=x0 + 380, fill=INK, weight="bold")
        para(s, x0 + 18, 436, wrap(text, 11, 360), size=11, lh=17, right=x0 + 384)
    para(s, 40, 606, wrap("The rule alone ties never-load at the busy load again (-4 and +35 ms). The three levers made the wait predictable and the prefetch "
                          "no cheaper: +533 and +702 ms busy, +7,634 and +10,475 ms overloaded, almost all of it in the tail, as with T150's blind prefetch.",
                          12, 1196), size=12, lh=18, right=1240)
    takeaway(s, "Predicting the wait is not the problem: a load inside it pays the drive's queue and the CPU hop, and the tail pays for both.")
    write(s, out)


# ====================================================================== 18: the prefetch pilot 3, one session (T154)
# Values from results/notes/t154_result_2026-10-12.md (both sessions; the user, 10-12: a slide per result as it banks).
T154_ROWS = (("i1", "7,715", "7,743", "8,604", "+888 [+707, +1,070]", "+27 [-8, +63]"),
             ("i2", "7,734", "7,747", "8,009", "+276 [+131, +420]", "+14 [-33, +61]"))
T154_VERDICT = "REFUTES. Busy load: rule + prefetch v3 is +888 and +276 ms slower than never-load (bar \u2212300); i2 is the closest any prefetch arm has come."
T154_CARDS = (("What changed", "The fit prices each promotion at the rate the promotions realize (2,734 and 1,791 MB/s), and half the CPU tier's pinned share (0.25, not 0.5). Pricing at the realized rate did not cut the volume: 192.9 and 190.2 GB promoted, about T152's 196.8 to 238.2 GB; the device read 359.7 and 371.2 GB."),
              ("After the wait", "Each prefetched request now carries its wait. From admission to first token, those the rule loaded took 3,141 and 2,613 ms; those it recomputed took 2,555 and 2,449 ms: loading was slower by 586 and 164 ms. Not a clean comparison: the rule chose which to load. With a coin, T156 found the CPU hop cheap under load, so the gap came from which requests were loaded."),
              ("What it says", "Three prefetch pilots, all slower than never-load at the busy load: T150 +620 / +664, T152 +533 / +702, T154 +888 / +276 ms. The wait is predictable (error 1.61 to 2.02 s) and a load can be done during the wait; moving the hit inside it does not pay on this drive. With a coin, T156 found the CPU hop cheap: the loss is the drive's queue."))


def fig_18(out):
    s = Svg("Slide §18: prefetch during the wait, pilot 3 with the realized drive rate (T154) -- rule + prefetch v3 against never-load and "
            "the rule alone, mean TTFT per request on Llama-2 at the busy load, two sessions; REFUTES")
    shead(s, 18, "Prefetch pilot 3: priced at the realized rate, still slower",
          "T154. Llama-2-7B on two RTX 3090s, the busy load. Mean TTFT per request, ms; the CPU tier 24 GB per rank in every arm.")
    cols = ((40, "SESSION"), (170, "NEVER-LOAD"), (330, "THE RULE"), (490, "RULE + PREFETCH V3"), (720, "V3 \u2212 NEVER-LOAD"), (1000, "RULE \u2212 NEVER-LOAD"))
    for x, name in cols:
        label(s, x, 126, name, MUTED, size=10, right=1240)
    s.line(40, 136, 1240, 136, GRID, 1)
    col_lines(s, [c[0] for c in cols], 114, 164 + (len(T154_ROWS) - 1) * 40 + 18)
    for i, (sess, ln, lz, lw, dlw, drule) in enumerate(T154_ROWS):
        y = 164 + i * 40
        fit(s, 40, y, sess, 15, right=166, fill=INK, weight="bold")
        fit(s, 170, y, ln, 15, right=326, fill=INK if ln[0].isdigit() else MUTED); fit(s, 330, y, lz, 15, right=486, fill=INK if lz[0].isdigit() else MUTED)
        fit(s, 490, y, lw, 15, right=716, fill=INK if lw[0].isdigit() else MUTED)
        fit(s, 720, y, dlw, 15, right=996, fill=RED if dlw.startswith("+") else MUTED, weight="bold")
        fit(s, 1000, y, drule, 14, right=1240, fill=INK if drule[0] in "+-" else MUTED)
        s.line(40, y + 18, 1240, y + 18, GRID, 0.8)
    fit(s, 40, 254, "Busy load: bursts of up to 8 offered. B = 4, 1,000 requests per arm, hiloc4800L, disk tier on, every SSD load read from the device; differences are per-request means joined by id.",
        11, right=1240, fill=MUTED)
    fit(s, 40, 270, "The bar, registered before the run: CONFIRMS if rule + prefetch v3 \u2212 never-load < \u2212300 ms in every valid session (two); REFUTES if \u2265 \u2212300 ms in every one.",
        11, right=1240, fill=MUTED)
    fit(s, 40, 292, "Verdict: " + T154_VERDICT, 13, right=1240, fill=INK, weight="bold")
    for k, (name, text) in enumerate(T154_CARDS):
        x0 = 40 + k * 404
        card(s, x0, 316, 392, 236, (BLUE, RED, AMBER)[k], tint=0.06)
        fit(s, x0 + 18, 344, name, 14, right=x0 + 380, fill=INK, weight="bold")
        para(s, x0 + 18, 368, wrap(text, 11, 360), size=11, lh=17, right=x0 + 384)
    para(s, 40, 590, wrap("The rule alone ties never-load again (+27 and +14 ms). Pricing the fit at the realized rate did not shrink what the prefetch "
                          "moves; the two sessions differ by 612 ms, both above the bar, and the loaded prefetched hits are slower than the recomputed ones in both.",
                          12, 1196), size=12, lh=18, right=1240)
    takeaway(s, "Three pilots, one direction: moving the hit inside the wait does not pay, and in pilot 3 the loaded hits are slower even after it.")
    write(s, out)


# ====================================================================== 19: the supporting claims, gaps closed in text (T157)
# From docs/paper/supporting_claims_text_2026-10-12.md: per claim the gap a reviewer would raise and what the text now does.
T157_ROWS = (("C5", "The LMCache baseline", "One LMCache version on one consumer drive past 90% wear: the drive, not LMCache, may have made the disk tier slow.",
              "Two drive probes at the working footprint pass against the drive's first probe: 1.27 and 1.31 against 1.24 GB/s, at 93% wear. LMCache 0.5.4 named; the eviction-crash guard disclosed."),
             ("C4", "Capture is not TTFT", "Shown offline, on captured traces only.",
              "Live cases cited: LMCache's disk tier served 45 % of prompt tokens and ran 4,710 ms slower than cpu-only; the prefetch pilots loaded more and ran slower."),
             ("C3", "Six train/serve gaps", "LPC names one of the six, uncredited; T74, the sharpest instance tried, failed its own test.",
              "Six gaps kept. LPC credited for the timing gap, its limitation sentence quoted verbatim. T74 reported as a failed seventh instance; none of the six rests on it."),
             ("C9", "Measurement traps", "The list kept growing, and some entries cost only time, not a result.",
              "Eight traps kept, each with the answer it got wrong, the check that catches it, and its test. The min-of-two-runs oracle kept as a method."),
             ("C1", "Methodology on real hardware", "One box, and a CPU power-state effect that may not carry to other machines.",
              "One box plus one calibration: the power state named and pinned in every arm; the A100 prices a prefill token 2.64-2.68x cheaper and still follows the batch."),
             ("C10", "The decision's own time", "The worst decision took 25.48-38.75 ms, past the bound registered for it.",
              "Under load it is paid inside the wait: a request waits about 5 s before admission, and a lookup at arrival took 11 to 20.1 ms at worst."))


def fig_19(out):
    s = Svg("Slide §19: the supporting claims, gaps closed in text (T157) -- per claim, the gap a reviewer would raise and what the paper's "
            "text now does about it; every number traced to a banked note by a test")
    shead(s, 19, "The supporting claims: each gap closed in text, every number traced",
          "T157, writing only. docs/paper/supporting_claims_text_2026-10-12.md; a test checks every number against the note it cites.")
    cols = ((40, "CLAIM"), (270, "THE GAP A REVIEWER WOULD RAISE"), (640, "WHAT THE TEXT NOW DOES"))
    for x, name in cols:
        label(s, x, 126, name, MUTED, size=10, right=1240)
    s.line(40, 136, 1240, 136, GRID, 1)
    y = 150
    for cid, name, gap, does in T157_ROWS:
        fit(s, 40, y + 18, cid, 16, right=96, fill=INK, weight="bold")
        nl = wrap(name, 13, 166, bold=True)
        para(s, 96, y + 18, nl, size=13, lh=18, right=264)
        gl = wrap(gap, 13, 356); dl = wrap(does, 13, 590)
        para(s, 270, y + 18, gl, size=13, lh=18, right=630)
        para(s, 640, y + 18, dl, size=13, lh=18, right=1240)
        h = max(len(gl), len(dl), len(nl), 2) * 18 + 18
        s.line(40, y + h, 1240, y + h, GRID, 0.8)
        y += h
    col_lines(s, [c[0] for c in cols], 114, y)
    takeaway(s, "Five supporting claims now rest on cited, banked numbers; C10's tie and its CPU-load term were closed since, by T155 and T156.")
    write(s, out)


# ====================================================================== 20: a co-tenant writer flips the drive (T155 step a)
# Values from results/notes/t155a_probe_result_2026-10-12.md: median load rate of a Qwen2.5 hit per writer phase, log scale.
T155A_ROWS = (("no writer", 4501, "4,501"), ("writer 249 MB/s", 4047, "4,047"), ("writer 499 MB/s", 3504, "3,504"),
              ("writer at full speed, 1,012 MB/s", 39, "39"), ("no writer, after", 4525, "4,525"))
T155A_CARDS = (("The probe", "No engine. Qwen2.5 hits of 18 chunks (264 MB) read the way LMCache 0.5.4 reads them, 4 threads, each hit's files dropped from the page cache first, 40 loads per phase. A second process writes 8 MiB files to the same drive at 249, 499 MB/s or full speed."),
               ("What it found", "A cliff, not a slope. Half the drive's write speed costs the reads about a fifth; full speed cuts them more than a hundredfold, to 39 MB/s, and they recover when the writer stops. At 4,501 MB/s a hit loads in about 60 ms against about 1.25 s to recompute; at 39 MB/s it takes about 6.8 s."),
               ("What it means", "On a shared drive the faster path for the same Qwen2.5 hit flips with the drive's state, so no fixed policy is right throughout. Llama-2's own writes, about 1 GB/s, sit on the same cliff. The GPU run that followed (T155 step b) showed the rule beating both fixed policies."))


def fig_20(out):
    import math
    s = Svg("Slide §20: a co-tenant writer on the tier's drive (T155 step a, no engine) -- the median rate of a Qwen2.5 hit's load per writer "
            "phase against the 220 MB/s at which recomputing wins; PASS: at full write speed the loads fall to 39 MB/s")
    shead(s, 20, "A second writer on the drive flips the faster path",
          "T155 step a. The tier's own drive (94 % of rated wear), no engine; median load rate of a Qwen2.5 hit, MB/s, log scale.")
    x0, x1 = 330, 1000
    def xv(v):
        return x0 + (x1 - x0) * (math.log10(v) - 1) / 3.0
    for tick, txt in ((10, "10"), (100, "100"), (1000, "1,000"), (10000, "10,000")):
        s.line(xv(tick), 140, xv(tick), 400, GRID, 0.8)
        fit(s, xv(tick), 418, txt, 11, anchor="middle", fill=MUTED)
    for i, (name, v, txt) in enumerate(T155A_ROWS):
        y = 160 + i * 48
        fit(s, 40, y + 22, name, 14, right=x0 - 12, fill=INK, weight="bold" if v < 220 else None)
        s.rect(x0, y, xv(v) - x0, 32, RED if v < 220 else BLUE, 0.85)
        fit(s, xv(v) + 10, y + 22, txt + " MB/s", 14, right=1180, fill=RED if v < 220 else INK, weight="bold")
    fx = xv(220)
    s.line(fx, 140, fx, 400, RED, 2)
    fit(s, fx + 6, 150, "220 MB/s: below it, recomputing is faster", 11, right=1240, fill=RED)
    fit(s, 40, 442, "Verdict: PASS. The no-writer median is above twice the flip rate, and at full write speed it falls below it; the drive recovers once the writer stops.",
        13, right=1240, fill=INK, weight="bold")
    for k, (name, text) in enumerate(T155A_CARDS):
        xc = 40 + k * 404
        card(s, xc, 462, 392, 180, (BLUE, RED, AMBER)[k], tint=0.06)
        fit(s, xc + 18, 488, name, 14, right=xc + 380, fill=INK, weight="bold")
        para(s, xc + 18, 512, wrap(text, 11, 360), size=11, lh=17, right=xc + 384)
    takeaway(s, "On a shared drive the same hit is fast to load or slower than recomputing, depending on the drive's state at the hit.")
    write(s, out)


# ====================================================================== 21: the CPU-load term under load, after the wait (T156)
# Values from results/notes/t156_result_2026-10-13.md; the rows still running read "running" and are filled as each session banks.
T156_ROWS = (("Llama-2, k1", "busy", "+240 [+223, +257]", "267 / 267", "31", "+195 [+79, +311]"),
             ("Llama-2, k1", "overloaded", "+253 [+237, +269]", "269 / 264", "22", "+5 [-537, +547]"),
             ("Llama-2, k2", "busy", "+249 [+232, +265]", "272 / 262", "23", "+300 [+180, +419]"),
             ("Llama-2, k2", "overloaded", "+264 [+248, +281]", "274 / 256", "10", "+302 [-246, +851]"),
             ("Qwen2.5, k1", "busy", "+249 [+239, +259]", "339 / 313", "21", "+213 [+147, +279]"),
             ("Qwen2.5, k1", "overloaded", "+241 [+232, +250]", "342 / 312", "26", "+19 [-266, +305]"),
             ("Qwen2.5, k2", "busy", "+248 [+238, +258]", "334 / 319", "21", "+257 [+191, +324]"),
             ("Qwen2.5, k2", "overloaded", "+251 [+241, +260]", "334 / 319", "20", "+218 [-69, +505]"))
T156_VERDICT = "CONFIRMS on Llama-2 and Qwen2.5, busy and overloaded, in all four sessions: a CPU load saves 240 to 264 us per token against recomputing."
T156_CARDS = (("What changed", "Each decision line now carries the request's wait in line up to its admission (admit_ms, on 534 of 534 lines). The saving of a CPU load is read on TTFT minus that wait. The coin loads half of the CPU-resident hits, so the two sides are alike."),
              ("What it found", "With the wait removed the overloaded interval spans 32 us per token instead of 1,084. A CPU-resident hit loads for 10 to 31 us per token against 267 to 275 to recompute it, busy and overloaded, on both models. T149's slower loaded side at overload (472 to 582) was the wait's noise."),
              ("What it says", "The rule's price for the CPU tier holds under load. The slower loaded requests of the prefetch pilot (T154) came from which requests were loaded, not from the CPU hop: the prefetch's losses sit on the drive's queue."))


def fig_21(out):
    s = Svg("Slide §21: the CPU-load term under load, read after the wait (T156) -- what loading a CPU-resident hit saves per token against "
            "recomputing it, with each request's wait in line removed; four sessions on two models, CONFIRMS")
    shead(s, 21, "Loading from the CPU tier stays cheap under load",
          "T156. Every hit CPU-resident, a coin loads half of them; the saving per token read on TTFT minus each request's wait.")
    cols = ((40, "SESSION"), (230, "REQUEST LOAD"), (400, "SAVED PER TOKEN"), (690, "LOADED / RECOMP."), (880, "CPU LOAD"), (1040, "RAW, T149'S WAY"))
    for x, name in cols:
        label(s, x, 126, name, MUTED, size=10, right=1240)
    s.line(40, 136, 1240, 136, GRID, 1)
    col_lines(s, [c[0] for c in cols], 114, 158 + (len(T156_ROWS) - 1) * 28 + 11)
    for i, (sess, load, g, n, tc, raw) in enumerate(T156_ROWS):
        y = 158 + i * 28
        fit(s, 40, y, sess, 13, right=226, fill=INK, weight="bold"); fit(s, 230, y, load, 13, right=396, fill=INK)
        fit(s, 400, y, g, 14, right=686, fill=GREEN if g.startswith("+") else MUTED, weight="bold")
        fit(s, 690, y, n, 13, right=876, fill=INK); fit(s, 880, y, (tc + " us") if tc else "", 13, right=1036, fill=INK); fit(s, 1040, y, raw, 12, right=1240, fill=MUTED)
        s.line(40, y + 11, 1240, y + 11, GRID, 0.8)
    fit(s, 40, 384, "Saved per token: recompute minus load, us, after each request's wait, 95 % interval. CPU load: the arm's recompute price (267 to 275) minus the saving. Raw: the same on TTFT, wait included.",
        11, right=1240, fill=MUTED)
    fit(s, 40, 400, "The bar, registered before the run: CONFIRMS if the saving's interval lies wholly above 0 in every valid session (two per model); REFUTES if wholly below.",
        11, right=1240, fill=MUTED)
    fit(s, 40, 422, T156_VERDICT, 13, right=1240, fill=INK, weight="bold")
    for k, (name, text) in enumerate(T156_CARDS):
        xc = 40 + k * 404
        card(s, xc, 438, 392, 196, (BLUE, GREEN, AMBER)[k], tint=0.06)
        fit(s, xc + 18, 464, name, 14, right=xc + 380, fill=INK, weight="bold")
        para(s, xc + 18, 488, wrap(text, 11, 360), size=11, lh=17, right=xc + 384)
    fit(s, 40, 652, "Timed per request (T164, slide §4): 22.6 to 22.8 us per token on Llama-2, 5.9 on Qwen2.5.",
        11, right=1240, fill=MUTED)   # 10-17, the deck pass
    takeaway(s, "The CPU hop is cheap even overloaded, on both models: the rule's CPU price holds, and T149's open cells are closed.")
    write(s, out)


# ====================================================================== 22: the rule on a drive whose state changes (T155 step b)
# Values from results/notes/t155b_result_2026-10-13.md; session o4's rows read "running" until it banks.
T155B_ROWS = (("o3", "never-load", "6,159", "7,322", "6,740"),
              ("o3", "always-load (as shipped)", "19,497", "4,444", "11,970"),
              ("o3", "the rule + probe", "6,273", "4,617", "5,444"),
              ("o4", "never-load", "6,184", "7,373", "6,779"),
              ("o4", "always-load (as shipped)", "19,590", "4,450", "12,012"),
              ("o4", "the rule + probe", "6,206", "4,625", "5,413"))
T155B_VERDICT = "CONFIRMS: the rule is 1,297 and 1,366 ms ahead of the better fixed policy (bar \u2212300), 6,544 and 6,627 ms ahead of LMCache as shipped."
T155B_CARDS = (("The design", "Qwen2.5, the busy load, the page cache evicted. A second writer at full speed runs on the tier's drive for requests 250 to 499 and 750 to 999 of every arm, the quiet drive between. Three arms: never-load, always-load (LMCache as shipped), the rule with a one-chunk probe."),
               ("No fixed policy is right", "On the quiet drive always-load is 2,878 ms faster than never-load; with the writer on it is 13,338 ms slower, because each slow load blocks the engine. Never-load is the better fixed policy over the arm (6,740 against 11,970 ms)."),
               ("The rule follows the drive", "With the writer on it lands next to never-load (6,273 against 6,159 ms): 259 recompute, 130 CPU part, 38 probes. On the quiet drive it lands next to always-load (4,617 against 4,444): 170 load all, 140 CPU part. The probe brings it back after each writer phase."))


def fig_22(out):
    s = Svg("Slide §22: the rule against both fixed policies on a drive whose state changes (T155 step b) -- mean TTFT per arm in the "
            "writer's phases and the quiet ones, Qwen2.5 at the busy load; two sessions, CONFIRMS")
    shead(s, 22, "On a shared drive, the rule beats both fixed policies",
          "T155 step b. Qwen2.5 on one RTX 3090, a second writer on the tier's drive half of each arm. Mean TTFT per request, ms.")
    cols = ((40, "SESSION"), (150, "ARM"), (470, "WRITER ON"), (700, "QUIET DRIVE"), (930, "WHOLE ARM"))
    for x, name in cols:
        label(s, x, 126, name, MUTED, size=10, right=1240)
    s.line(40, 136, 1240, 136, GRID, 1)
    col_lines(s, [c[0] for c in cols], 114, 160 + (len(T155B_ROWS) - 1) * 34 + 13)
    for i, (sess, arm, on, off, whole) in enumerate(T155B_ROWS):
        y = 160 + i * 34
        rule = arm.startswith("the rule")
        fit(s, 40, y, sess, 15, right=146, fill=INK, weight="bold"); fit(s, 150, y, arm, 15, right=466, fill=INK, weight="bold" if rule else None)
        for x, v, r in ((470, on, 696), (700, off, 926), (930, whole, 1240)):
            fit(s, x, y, v, 15, right=r, fill=(GREEN if rule else INK) if v and v[0].isdigit() else MUTED, weight="bold" if rule else None)
        s.line(40, y + 13, 1240, y + 13, GRID, 0.8)
    fit(s, 40, 380, "The rule minus never-load, per request joined by id: -1,294 [-1,475, -1,114] and -1,363 [-1,539, -1,186] ms; minus always-load: -6,544 and -6,627 ms.",
        12, right=1240, fill=INK)
    fit(s, 40, 398, "The bar, registered before the run: CONFIRMS if the rule minus the better fixed policy < \u2212300 ms in every valid session (two); REFUTES if \u2265 \u2212300 in every one.",
        11, right=1240, fill=MUTED)
    fit(s, 40, 420, T155B_VERDICT, 13, right=1240, fill=INK, weight="bold")
    for k, (name, text) in enumerate(T155B_CARDS):
        xc = 40 + k * 404
        card(s, xc, 440, 392, 196, (BLUE, AMBER, GREEN)[k], tint=0.06)
        fit(s, xc + 18, 466, name, 14, right=xc + 380, fill=INK, weight="bold")
        para(s, xc + 18, 490, wrap(text, 11, 360), size=11, lh=17, right=xc + 384)
    fit(s, 40, 656, "T168 re-runs the design: slide §27.", 11, right=1240, fill=MUTED)   # 10-17
    takeaway(s, "Where the drive's state changes, reading it at the hit beats both fixed policies: the faster path in each phase.")
    write(s, out)


# ====================================================================== 23: the GPU-hit term under load, after the wait (T158, T159)
# Values from results/notes/t158_result_2026-10-13.md (overloaded) and results/notes/t159_result_2026-10-14.md (busy, 10-14).
T158_ROWS = (("Llama-2, a9", "busy", "+251 [+243, +259]", "270 / 230", "21", "+214 [+146, +283]"),
             ("Llama-2, b9", "busy", "+251 [+244, +259]", "270 / 230", "21", "+211 [+143, +280]"),
             ("Llama-2, a7", "overloaded", "+251 [+243, +259]", "270 / 230", "26", "+164 [-130, +458]"),
             ("Llama-2, a8", "overloaded", "+256 [+248, +264]", "270 / 230", "21", "+195 [-103, +494]"),
             ("Qwen2.5, a9", "busy", "+243 [+236, +249]", "270 / 230", "17", "+207 [+145, +268]"),
             ("Qwen2.5, b9", "busy", "+242 [+235, +249]", "270 / 230", "18", "+203 [+141, +265]"),
             ("Qwen2.5, a7", "overloaded", "+247 [+238, +255]", "270 / 230", "13", "+191 [-72, +453]"),
             ("Qwen2.5, a8", "overloaded", "+248 [+240, +256]", "270 / 230", "12", "+194 [-70, +457]"))
T158_VERDICT = "CONFIRMS on Llama-2 and Qwen2.5, busy and overloaded, eight sessions: a GPU-cache hit saves 242 to 256 us per cached token, after the wait."
T158_CARDS = (("What changed", "The GPU-hit arms do not run the rule, so an accounting-only admit log prints each request's wait at its admission and changes nothing (every line carried a real wait: median about 5 s busy, 16,373 ms overloaded). Hit twins against miss twins are read on TTFT minus that wait."),
              ("What it found", "With the wait removed each interval spans 13 to 17 us per cached token; on raw TTFT, 123 to 137 busy and over 500 overloaded. Busy and overloaded read alike: 251 to 256 on Llama-2, 242 to 248 on Qwen2.5. T149's negative busy cell (saves 326 to 330, above the price) was the wait's noise: here the raw reading sits below the after-wait value."),
              ("What it closes", "Slide §4's last negative cell. With T156 (the CPU load busy and overloaded), every CPU-load and GPU-hit cell under load is read after the wait on both models: the GPU hit costs 12 to 26 us per token, the CPU load 5.9 to 22.8 (T164, timed), against 260 to 277."))


def fig_23(out):
    s = Svg("Slide §23: the GPU-hit term under load, read after the wait (T158 overloaded, T159 busy) -- what a hit in vLLM's own prefix cache saves "
            "per cached token against recomputing it, with each request's wait in line removed; eight sessions on two models, CONFIRMS")
    shead(s, 23, "A GPU-cache hit stays cheap, busy and overloaded",
          "T158, T159. Never-load, the prefix cache on, a coin in the prompt (half the twins hit); the saving read on TTFT minus each request's wait.")
    cols = ((40, "SESSION"), (230, "REQUEST LOAD"), (400, "SAVED PER CACHED TOKEN"), (690, "HIT / MISS TWINS"), (880, "GPU HIT"), (1040, "RAW, T149'S WAY"))
    for x, name in cols:
        label(s, x, 126, name, MUTED, size=10, right=1240)
    s.line(40, 136, 1240, 136, GRID, 1)
    col_lines(s, [c[0] for c in cols], 114, 158 + (len(T158_ROWS) - 1) * 28 + 11)
    for i, (sess, load, g, n, tc, raw) in enumerate(T158_ROWS):
        y = 158 + i * 28
        fit(s, 40, y, sess, 13, right=226, fill=INK, weight="bold"); fit(s, 230, y, load, 13, right=396, fill=INK)
        fit(s, 400, y, g, 14, right=686, fill=GREEN if g.startswith("+") else MUTED, weight="bold")
        fit(s, 690, y, n, 13, right=876, fill=INK); fit(s, 880, y, (tc + " us") if tc else "", 13, right=1036, fill=INK); fit(s, 1040, y, raw, 12, right=1240, fill=MUTED)
        s.line(40, y + 11, 1240, y + 11, GRID, 0.8)
    fit(s, 40, 384, "Saved per cached token: miss minus hit twins, us, after each request's wait, 95 % interval. GPU hit: the recompute price (272 / 277 Llama-2, 260 Qwen2.5) minus the saving. Raw: on TTFT, wait included.",
        11, right=1240, fill=MUTED)
    fit(s, 40, 400, "The bar, registered before each run: CONFIRMS if the saving's interval lies wholly above 0 in every valid session (two per model and load); REFUTES if wholly below.",
        11, right=1240, fill=MUTED)
    fit(s, 40, 422, T158_VERDICT, 13, right=1240, fill=INK, weight="bold")
    for k, (name, text) in enumerate(T158_CARDS):
        xc = 40 + k * 404
        card(s, xc, 438, 392, 196, (BLUE, GREEN, AMBER)[k], tint=0.06)
        fit(s, xc + 18, 464, name, 14, right=xc + 380, fill=INK, weight="bold")
        para(s, xc + 18, 488, wrap(text, 11, 360), size=11, lh=17, right=xc + 384)
    takeaway(s, "A GPU-cache hit saves about 250 us per cached token busy and overloaded, on both models: no cell of the five-term table reads negative.")
    write(s, out)


# ====================================================================== 24: LMCache's CPU-tier load returns wrong KV (T161 step a, T162, T163)
# Values from results/notes/t161a_copy_probe_2026-10-15.md (the copy), results/notes/t162_result_2026-10-15.md (the answer) and
# docs/notes/fused_copy_fix_2026-10-15.md (our copy); T163's end-to-end row reads "running" until it banks.
T161A_ROWS = (("split (the old layout)", "13.15-13.28", "10 of 10: CORRECT"),                   # 10-23 (the user): a verdict on every row
              ("fused, as vLLM 0.27.1 serves", "25.79-26.76", "0 of 80: BROKEN"),
              ("fused, the HND order", "25.67-26.72", "0 of 20: BROKEN"),
              ("a plain pinned copy (the link)", "13.45-13.47", "--, not checked"))
# model, LMCache's own copy (T162), our copy (T163), vLLM's GPU-cache hit (the control): median identical tokens; exact answers
T162_ROWS = (("Qwen2.5", "0; 0 of 16", "32; 11 of 16", "32; 13 of 16"),
             ("Llama-2", "0; 0 of 16", "32; 16 of 16", "32; 16 of 16"))
T162_SAMPLE = ('recomputed: " A sword  Question: What is the name of the first animated film?"',
               'loaded:      " the 300-g-F1e. This-g, the subject to, the subject to..."')
T163_STATUS = "CORRECT on both models"          # 10-15 12:10: the answer check with our copy (results/notes/fused_copy_fix_result_2026-10-15.md)
T24_CARDS = (("What it means for our numbers", "Time to first token does not depend on the KV's values, so our timings stand; only the copy was understated, about 2x. A correct copy costs 5.9 us per token on Qwen2.5 and 22.7 per Llama-2 rank, timed (T164), against 260-340 to recompute: no load-or-recompute decision changes. On the SSD tier the disk read (688 to 702 us per token, T166) dominates."),
             ("LMCache as shipped", "On this stack LMCache 0.5.4 serves a wrong answer for every hit it loads from its CPU tier, and the SSD path ends in the same copy. vLLM 0.27.1 uses the fused layout in every main attention backend. vLLM's own GPU prefix cache is not affected: its hits return the recomputed answers."),
             ("Our copy (T163)", "A plain torch copy for both fused layouts, installed by our hook behind a flag: every byte verified on both layouts in the probe, at 74-87 % of the link. The answer check with it: " + T163_STATUS + " -- the loaded answers are the recomputed ones (16 of 16 exact on Llama-2). Every later run carries it."))


def fig_24(out):
    s = Svg("Slide §24: LMCache 0.5.4's copy from its CPU tier into vLLM 0.27.1's fused KV layout does not restore the KV -- the copy "
            "probe on one idle GPU and the answer check in serving on two models; our own copy, checked")
    shead(s, 24, "LMCache's CPU-tier load returns wrong KV on vLLM 0.27.1",
          "T161 step a: the copy on one idle GPU. T162, T163: the answer in serving with LMCache's copy and ours. LMCache 0.5.4, vLLM 0.27.1.")
    label(s, 40, 132, "THE COPY, ONE IDLE GPU", MUTED, size=10, right=600)
    for x, name in ((40, "LAYOUT"), (300, "GB/S"), (450, "VERIFIED")):
        label(s, x, 156, name, MUTED, size=10, right=600)
    s.line(40, 164, 600, 164, GRID, 1)
    col_lines(s, [40, 300, 450], 144, 186 + (len(T161A_ROWS) - 1) * 28 + 11)
    for i, (lay, gbps, ver) in enumerate(T161A_ROWS):
        y = 186 + i * 28
        bad = ver.startswith("0 ")
        fit(s, 40, y, lay, 13, right=296, fill=INK, weight="bold" if bad else None)
        fit(s, 300, y, gbps, 14, right=446, fill=RED if bad else INK, weight="bold")
        fit(s, 450, y, ver, 14, right=600, fill=RED if bad else (GREEN if ver != "--" else MUTED), weight="bold")
        s.line(40, y + 11, 600, y + 11, GRID, 0.8)
    fit(s, 40, 312, "The link (PCIe gen4, 8 lanes) carries at most 15.75 GB/s:", 11, right=640, fill=MUTED)
    fit(s, 40, 328, "the fused copy ends in half the time a full copy needs.", 11, right=640, fill=MUTED)
    label(s, 680, 132, "THE ANSWER IN SERVING", MUTED, size=10, right=1240)
    for x, name in ((680, "MODEL"), (800, "LMCACHE"), (950, "OUR COPY"), (1100, "GPU CACHE")):
        label(s, x, 156, name, MUTED, size=10, right=1240)
    s.line(680, 164, 1240, 164, GRID, 1)
    col_lines(s, [680, 800, 950, 1100], 144, 186 + (len(T162_ROWS) - 1) * 28 + 11)
    for i, (m, theirs, ours, ctrl) in enumerate(T162_ROWS):
        y = 186 + i * 28
        fit(s, 680, y, m, 13, right=796, fill=INK, weight="bold")
        fit(s, 800, y, theirs, 13, right=946, fill=RED, weight="bold")
        fit(s, 950, y, ours, 13, right=1096, fill=GREEN, weight="bold")
        fit(s, 1100, y, ctrl, 13, right=1240, fill=INK)
        s.line(680, y + 11, 1240, y + 11, GRID, 0.8)
    fit(s, 680, 258, "Loaded hit against recomputed: identical leading tokens (median, of 32); exact answers (of 16).", 11, right=1240, fill=MUTED)
    fit(s, 680, 282, "Llama-2, prompt 2:", 11, right=1240, fill=MUTED)
    fit(s, 680, 298, T162_SAMPLE[0], 11, right=1240, fill=INK)
    fit(s, 680, 314, T162_SAMPLE[1], 11, right=1240, fill=RED)
    fit(s, 40, 352, "Verdict (T162, registered): BROKEN on both models -- a hit loaded from LMCache's CPU tier does not give the recomputed answer; our copy (T163, registered): CORRECT on both.",
        13, right=1240, fill=INK, weight="bold")
    for k, (name, text) in enumerate(T24_CARDS):
        xc = 40 + k * 404
        card(s, xc, 372, 392, 196, (AMBER, RED, BLUE)[k], tint=0.06)
        fit(s, xc + 18, 398, name, 14, right=xc + 380, fill=INK, weight="bold")
        para(s, xc + 18, 422, wrap(text, 11, 360), size=11, lh=17, right=xc + 384)
    takeaway(s, "LMCache's loads were wrong on this stack; our timings stand (the copy was understated about 2x), and with our copy loads are right.")
    write(s, out)


# ====================================================================== 25: the rule on the correct copy (T167)
# results/notes/t167_result_2026-10-16.md: sessions e6, f6 on both models (12 arms VALID). Rule minus the policy, mean TTFT, ms.
T167_ROWS = (("Llama-2-7B", "rule - never-load", "+30", "+20", "CONFIRMS: matches the best fixed policy", "T146: +6, +28, +13, -16"),
             ("Llama-2-7B", "rule - LMCache as shipped", "-3,042", "-3,293", "BEATS: ten times the margin", "T118: -3,141"),
             ("Qwen2.5-7B", "rule - never-load", "-3,023", "-2,997", "CONFIRMS: never-load is the wrong policy", "T146: -3,054 to -3,085"),
             ("Qwen2.5-7B", "rule - LMCache as shipped", "+17", "+14", "TIES: within the margin", "T118: +6 (a tie)"))
# 10-20 13:09 (T177, results/notes/t177_result_2026-10-20.md): Llama-3 on Llama-2's two GPUs, sessions g9 / h9, busy and overloaded, 12 arms valid.
T177_ROWS = (("Llama-3-8B", "rule - never-load (busy)", "-2,596", "-2,641", "BEATS: never-load is the wrong policy", "T142: loading faster there too"),
             ("Llama-3-8B", "rule - as shipped (busy)", "+65", "+45", "TIES: within the margin", "--"),
             ("Llama-3-8B", "rule - never-load (overloaded)", "-14,862", "-14,590", "BEATS: fifty times the margin", "--"),
             ("Llama-3-8B", "rule - as shipped (overloaded)", "-65", "-45", "TIES: within the margin", "--"))
# 10-20 22:15 (the user: "just provide real numbers, not relative" and "add them already so i can have a picture"): the three arms'
# mean TTFT per model and load, the mean of two runs (results/notes/t177_result_2026-10-20.md, "Two-run means for slide 5"); the
# overloaded rows are T183's (registered 10-20): Llama-2's banked 10-21 16:21, Qwen2.5's 20:36 (T183R, two sessions each).
RULE_ROWS = (("Llama-2-7B", "busy", "7.74", "7.76", "10.93", "CONFIRMS: ties never-load (the better policy), beats always-load", "T167"),
             ("Llama-2-7B", "overloaded", "42.58", "42.81", "64.02", "INCONCLUSIVE: ties never-load in one run of two, beats always-load", "T183"),
             ("Llama-2-7B", "overloaded, 2nd", "42.25", "42.60", "64.02 (above)", "CONFIRMS: within 1 % of never-load in both runs (+299 / +387 ms)", "T189"),   # 10-24 (the user: "one cell is not run, why?"): T183's always-load, not re-run   # 10-24 00:21: the re-run under the 1 % bar
             ("Llama-2-7B", "trace replay", "2.70", "2.88", "3.53", "CONFIRMS: ties never-load (the better policy), beats always-load", "T194"),   # 10-25 21:55: T194's fixed rule (T190's row: 2.69 / 3.16 / 3.44, REFUTES)
             ("Qwen2.5-7B", "busy", "6.73", "3.72", "3.71", "CONFIRMS: ties always-load (the better policy), beats never-load", "T167"),
             ("Qwen2.5-7B", "overloaded", "38.09", "21.14", "21.10", "CONFIRMS: ties always-load (the better policy), beats never-load", "T183"),
             ("Qwen2.5-7B", "trace replay", "3.68", "2.54", "2.52", "CONFIRMS: ties always-load (the better policy), beats never-load", "T182"),   # 10-22 04:49: the Mooncake trace, open-loop
             ("Llama-3-8B", "busy", "7.29", "4.67", "4.62", "CONFIRMS: ties always-load (the better policy), beats never-load", "T177"),
             ("Llama-3-8B", "overloaded", "40.13", "25.41", "25.46", "CONFIRMS: ties always-load (the better policy), beats never-load", "T177"),
             ("Llama-3-8B", "trace replay", "3.31", "2.38", "2.38", "CONFIRMS: ties always-load (the better policy), beats never-load", "T190"))   # 10-24 19:05
RP25 = 27                                                                                 # 10-21: nine rows, a 30 px pitch; 10-24: ten rows, 27 px
T167_P95 = ("Loads: busy = up to 8 requests offered at once, overloaded = up to 32 (the GPU batch 4 in both), trace replay = the Mooncake conversation trace at its own arrivals; hits of 3,328 / 6,656 tokens.",   # 10-23 (the user): the experiment, on the slide
            "Each cell the mean of two independent runs, the second in reverse order (the runs agree within 2.5 %); 1,000 requests per arm, the trace 1,500; every arm valid. Always-load = LMCache as shipped.",
            "Llama-2 overloaded: +437 / +24 ms against +300 (one run of two ties); re-run with a 1 % bar +299 / +387 ms, CONFIRMS. Llama-2 trace: the fixed rule (0.47 s behind before the fix).")
T167_CARDS = (("What the rule did", "Llama-2: of 564 priced hits it recomputed 540 at the busy load; 546-549 of 562-563 overloaded. Qwen2.5: all "
               "loaded, 774 priced busy, 736-740 overloaded. Llama-3: 757-762 priced, 580-590 loaded whole, 170-174 CPU parts, 0-5 recomputed: "
               "the load (68-72 us per token) is far below recompute, so the rule loads nearly all.", BLUE),
              ("LMCache as shipped", "It loads every hit. On Llama-2 the loads queue on the drive (slide §4): 10.8 and 11.1 s against the rule's 7.8 "
               "at the busy load, 63.9 and 64.1 s against 42.9 and 42.7 overloaded. On Qwen2.5 and Llama-3, where a load costs a fraction of "
               "recompute, it is the better fixed policy at both loads, and the rule ties it within 65 ms.", RED),
              ("Three models, one rule", "Which fixed policy is better differs by model -- never-load on Llama-2, as shipped on Llama-3 and Qwen2.5 -- "
               "and does not flip with the load on any of the three. The rule reads the drive at the hit, ties the better one within 65 ms "
               "(Llama-2 overloaded: +24 / +437 ms; Llama-2 under the trace, its CPU part counted past the GPU's prefix: 0.18 s) and beats "
               "the worse by 0.65 to 21.4 s.", AMBER))


def fig_25(out):
    s = Svg("Slide §25: the rule against never-load and against LMCache as shipped -- Llama-2 and Qwen2.5 at the busy "
            "load (T167) and at the overloaded load (T183), Qwen2.5 under the Mooncake trace at its own arrivals (T182), Llama-3 at the busy and the "
            "overloaded load (T177): on each model the rule ties the better fixed policy and beats the other, in both sessions; Llama-2 overloaded "
            "ties it in one session of two under the +300 ms bar and in both under the 1 % bar (T189)")
    shead(s, 25, "Time to first token: the rule compared to LMCache as shipped and to never-load",
          "Per model and load, three arms on the same 1,000 requests in one session: never-load, the rule, LMCache as shipped. Mean TTFT, seconds.")
    label(s, 270, 100, "MEAN TIME TO FIRST TOKEN, SECONDS", MUTED, size=10, right=756)   # 10-21 (the user): the unit on the table
    mark = len(s.parts); new_legend(s, 780, 100, 1240)                                  # 10-25: the new results' highlight
    cols = ((40, 156, "MODEL", ""), (160, 266, "LOAD", "requests offered"), (270, 416, "NEVER-LOAD", "LMCache, loading off"), (420, 566, "THE RULE", "ours"),
            (570, 756, "ALWAYS-LOAD", "LMCache as shipped"), (760, 1240, "VERDICT (REGISTERED)", "bar: within 300 ms of the better fixed policy, 300 ms ahead of the worse"))   # 10-20 (the user): say where LMCache as shipped is
    two_row_header(s, cols, 164 + (len(RULE_ROWS) - 1) * RP25 + 14)
    y_end = 164 + (len(RULE_ROWS) - 1) * RP25 + 14
    s.line(270, 106, 756, 106, GRID, 1.2)                                                   # 10-21 (the user): the unit spans the three value columns
    for x in (264, 754):
        s.line(x, 92, x, y_end, GRID, 2.4)
    for i, (model, load, nl, rule, shipped, verdict, task) in enumerate(RULE_ROWS):
        y = 164 + i * RP25
        if task in NEW_TASKS:
            new_band(s, mark, 40, 1240, y - 13, y + 14)
        pending = nl == "--"
        fit(s, 40, y, model, 14, right=156, fill=INK, weight="bold"); fit(s, 160, y, load, 13, right=266, fill=INK)
        fit(s, 270, y, nl, 15, right=416, fill=MUTED if pending else INK)
        fit(s, 420, y, rule, 15, right=566, fill=MUTED if pending else GREEN, weight=None if pending else "bold")
        fit(s, 570, y, shipped, 15 if "(" not in shipped else 12, right=756, fill=MUTED if (pending or "(" in shipped) else INK)   # a cross-reference in muted text
        fit(s, 760, y, verdict, 12, right=1240, fill=MUTED if pending else INK, weight=None if pending else "bold")
        s.line(40, y + 14, 1240, y + 14, GRID, 0.8)
    fit(s, 40, 430, T167_P95[0], 11, right=1240, fill=MUTED); fit(s, 40, 446, T167_P95[1], 11, right=1240, fill=MUTED); fit(s, 40, 462, T167_P95[2], 11, right=1240, fill=MUTED)
    for k, (name, text, c) in enumerate(T167_CARDS):
        x0 = 40 + k * 404
        card(s, x0, 478, 392, 150, c, tint=0.06)
        fit(s, x0 + 18, 502, name, 14, right=x0 + 380, fill=INK, weight="bold")
        para(s, x0 + 18, 524, wrap(text, 11, 360), size=11, lh=16, right=x0 + 384)
    para(s, 40, 644, wrap("Never-load: no hit loads. As shipped: every hit loaded. The rule: each row with the fix its test needed (the trace row: "
                          "the CPU part counted past the GPU's prefix). Every fix at once (two rows re-run): Qwen2.5 unchanged; Llama-2's trace row "
                          "0.38 s behind never-load, past its bar: the probe's short reads inflated the drive's rate; with the rate from a line over whole loads, 0.11 s, within it.", 11, 1196), size=11, lh=15, right=1240)   # 10-28: T201 (REFUTES); 10-29: T204 (no probe, 0.14 s); 10-30: T205 (the slope, 0.11 s)
    takeaway(s, "The rule ties the better fixed policy in every row and beats the other; one setting, every fix and the probe, holds on both rows re-run.")   # 10-30: T205 (was "... the probe kept to a shared drive.")
    write(s, out)


# ====================================================================== 26: the window, measured (T165 Llama-2, T169 Qwen2.5)
# results/notes/t165_result_2026-10-17.md (a5, b5) and t169_result_2026-10-17.md (g7, h7); per request joined by id, us per hit token.
# 10-21 (the user: "why do we have two columns for each model? ... just use direct measurement data"): one column per model, each cell
# the MEAN of the two sessions, measured quantities only; the notes carry the per-session values beside each mean ("Two-session
# means for slide 8" in results/notes/t165_result_2026-10-17.md, t169_result_2026-10-17.md, t179_result_2026-10-20.md).
W8_MODELS = (("Llama-2-7B", "two sessions"), ("Qwen2.5-7B", "two sessions"), ("Llama-3-8B", "two sessions"))
# 10-23 (the user, "ok" to the cut): slide §26 keeps the three columns that carry the point (the share hidden, the hits fully loaded,
# the TTFT at admission against at arrival); the SSD load per hit token and the wait, the inputs behind them, moved to appendix §3.
W8_COLS = ((40, 176, "MODEL", ""), (180, 480, "LOAD DONE IN THE WAIT", "share: 1 - left at admission / whole"), (484, 784, "HITS FULLY LOADED", "in CPU memory before admission, share"),
           (788, 1010, "LOAD AT ADMISSION", "as LMCache does"), (1014, 1240, "LOAD AT ARRIVAL", "in the wait: the preload"))
W8_MAIN, W8_APPX = (2, 3, 5, 6), (0, 1, 4)          # the W8_ROWS on slide §26; the W8_ROWS on appendix §3
W8_APPX_COLS = ((40, 236, "MODEL", ""), (240, 536, "LOAD AT ADMISSION", "the whole SSD load, us per hit token, mean / P90"),
                (540, 836, "LOAD LEFT AT ARRIVAL", "started in the wait: what is left, us per hit token"), (840, 1240, "WAIT BEFORE ADMISSION", "ms, mean / P90"))
W8_ROWS = (("SSD load if started at admission", "us per hit token, mean / P90", "627 / 1,429", "21 / 24", "93 / 164"),
           ("SSD load left if started at arrival", "us per hit token, mean / P90", "494 / 1,397", "9 / 21", "25 / 68"),
           ("share of the load hidden by the wait", "1 - left / whole", "22 %", "55 %", "74 %"),
           ("hits fully loaded before admission", "started at arrival, share of hits", "44 %", "78 %", "77 %"),
           ("wait before admission", "ms, mean / P90", "7,314 / 15,133", "2,355 / 4,449", "2,536 / 4,645"),
           ("mean TTFT, load at admission", "seconds", "10.88", "3.78", "4.80"),
           ("mean TTFT, load started at arrival", "seconds", "9.79", "3.69", "4.03"))
T165_CARDS = (("Llama-2: a fifth done in the wait", "Starting every request's load at arrival puts all the queued requests' reads on the drive at once: "
               "a load does not run alone during its wait (slide §4: the SSD load 8.0x its floor at the busy load). Only 44 % of the "
               "prefetched hits were wholly in CPU memory at admission; the requests still saw 78 % of the load. The preload cut the "
               "mean TTFT from 10.88 to 9.79 s.", RED),
              ("Qwen2.5: half done in the wait, little gain", "With a KV about 9x smaller per token, 78 % of the prefetched hits were in "
               "CPU memory at admission and 55 % of the load was done during the wait. But the whole SSD load costs 21 us per hit token here: "
               "the preload cut the mean TTFT from 3.78 to 3.69 s.", AMBER),
              ("Llama-3: three quarters done, and it pays", "With 128 KB per token the preloads do not congest the drive (0.5 running "
               "ahead at arrival against Llama-2's 6-7): 77 % of the prefetched hits were in CPU memory at admission and 74 % of "
               "the load was done during the wait. The preload cut the mean TTFT from 4.80 to 4.03 s (16 %).", GREEN))


def fig_26(out):
    s = Svg("Slide §26: the window on slide §12, measured on three models (T165 Llama-2, T169 Qwen2.5, T179 Llama-3) -- a load started "
            "when the request arrives still costs 77-80 % of the whole load at admission on Llama-2, about half on Qwen2.5 and a quarter "
            "on Llama-3; the model's max(0, T_SSD - W_q) is optimistic on all three")
    shead(s, 26, "Preload in the wait vs load at admission: a fifth to three quarters done",   # 10-29 (the read-through): was "... hidden"
          "Llama-2 a fifth, Qwen2.5 half, Llama-3 three quarters. Every hit loaded; the only difference: the load starts at admission or at arrival, in the wait.")
    # 10-21 (the user): models as rows, as the other tables; the columns in three groups, thicker lines between them
    # 10-23 (the user, "ok"): the three columns that carry the point; the inputs behind them on appendix §3
    for x, r, name in ((180, 480, "DONE DURING THE WAIT"), (484, 784, "IN PLACE AT ADMISSION"), (788, 1240, "MEAN TTFT, SECONDS")):
        label(s, x, 100, name, MUTED, size=10, right=r); s.line(x, 106, r - 2, 106, GRID, 1.2)
    cols = W8_COLS
    y_end = 166 + (len(W8_MODELS) - 1) * 48 + 24
    two_row_header(s, cols, y_end)
    for x in (174, 478, 782):
        s.line(x, 92, x, y_end, GRID, 2.4)
    for i, (model, sub) in enumerate(W8_MODELS):
        y = 166 + i * 48
        fit(s, 40, y, model, 15, right=176, fill=INK, weight="bold"); fit(s, 40, y + 18, sub, 10, right=176, fill=MUTED)
        for (x, r, _n, _u), row in zip(cols[1:], (W8_ROWS[k] for k in W8_MAIN)):
            key = row[0].startswith("share of the load hidden")
            fit(s, x, y, row[2 + i], 14 if key else 13, right=r, fill=RED if key else INK, weight="bold" if key else None)
        s.line(40, y + 24, 1240, y + 24, GRID, 0.8)
    fit(s, 40, y_end + 34, "Verdict: the bar was three quarters of the load done during the wait; measured, a fifth to three quarters, set by the KV per token: REFUTES on Llama-2, INCONCLUSIVE on Qwen2.5 and Llama-3.",
        11, right=1240, fill=INK, weight="bold")
    fit(s, 40, y_end + 50, "The formula max(0, T_SSD - W_q) was optimistic on all three (REFUTES on Llama-2 and Qwen2.5, INCONCLUSIVE on Llama-3): preloads share the drive, so the rule measures its rate instead.",
        11, right=1240, fill=INK, weight="bold")
    # 10-23 (the user: "we improved ttft compare to lmcache. so why it's still refutes?"): the gain was measured, never a registered bar
    fit(s, 40, y_end + 66, "The TTFT with every hit preloaded, against loading at admission as LMCache does: lower on all three models (measured; no bar was registered on it).",
        11, right=1240, fill=INK, weight="bold")
    fit(s, 40, y_end + 82, _resolve("What followed: the rule measures instead of predicting; the preload as the rule's own choice, and its re-pricing, are on slide §39; the gain as the wait grows, slide §47."),
        11, right=1240, fill=MUTED)                                                              # 10-23 (the user): "are we going to do anything about it?"
    for k, (name, text, c) in enumerate(T165_CARDS):
        x0 = 40 + k * 404
        card(s, x0, y_end + 102, 392, 610 - (y_end + 102), c, tint=0.06)
        fit(s, x0 + 18, y_end + 128, name, 14, right=x0 + 380, fill=INK, weight="bold")
        para(s, x0 + 18, y_end + 152, wrap(text, 11, 360), size=11, lh=17, right=x0 + 384)
    para(s, 40, 640, wrap(_resolve("Both arms of each model load every hit (the coin pinned at 1) and differ only in when the SSD read starts: at admission or at "
                                   "arrival (the prefetch). Two sessions per model, 487 to 535 requests joined, every arm valid; each cell is the mean of the "
                                   "two sessions (the notes carry both). The SSD load per hit token and the wait behind these shares: appendix §3."), 12, 1196),
         size=12, lh=18, right=1240)
    takeaway(s, "A fifth of a Llama-2 load done during the wait, half on Qwen2.5, three quarters on Llama-3: it pays only where the preloads leave the tiers room.")   # 11-01: T211 (the user: "highlight in green if you change anything")
    write(s, out)


# ====================================================================== 27: the shared drive, on the correct copy (T168)
# results/notes/t168_result_2026-10-17.md: sessions o5, o6 (6 arms VALID). Mean TTFT per request, ms.
# 10-21 (the user: "why do we have two runs data here? can we just leave one?"): one row per policy, each cell the MEAN of the two
# runs; the per-run values stay in the notes ("Two-run means for slide 6" in results/notes/t168_result_2026-10-17.md and
# t178_result_2026-10-20.md) and in T168_RUNS / T178_RUNS, which the tests read.
T168_RUNS = (("o5", "never-load", "6,132", "7,317", "6,724"), ("o5", "always-load (as shipped)", "18,936", "4,551", "11,744"),
             ("o5", "the rule + probe", "6,107", "4,613", "5,360"), ("o6", "never-load", "6,137", "7,321", "6,729"),
             ("o6", "always-load (as shipped)", "19,520", "4,539", "12,029"), ("o6", "the rule + probe", "6,216", "4,689", "5,452"))
T178_RUNS = (("i9", "never-load", "6,793", "7,781", "7,289"), ("i9", "always-load (as shipped)", "23,339", "4,964", "14,124"),
             ("i9", "the rule + probe", "6,876", "6,641", "6,758"), ("j9", "never-load", "6,829", "7,820", "7,326"),
             ("j9", "always-load (as shipped)", "23,286", "4,928", "14,079"), ("j9", "the rule + probe", "6,952", "6,616", "6,783"))
T168_MEAN_MS = (("never-load", "6,135", "7,319", "6,727"),
             ("always-load (as shipped)", "19,228", "4,545", "11,887"),
             ("the rule + probe", "6,162", "4,651", "5,406"))
T178_MEAN_MS = (("never-load", "6,811", "7,801", "7,308"),
             ("always-load (as shipped)", "23,313", "4,946", "14,102"),
             ("the rule + probe", "6,914", "6,629", "6,771"))
# 10-21 (the user: "do we need to show in ms here?"): the slide shows SECONDS, as slide 5; the ms means stay for the tests' arithmetic.
T168_MEAN = (("never-load", "6.14", "7.32", "6.73"),
             ("always-load (as shipped)", "19.23", "4.55", "11.89"),
             ("the rule + probe", "6.16", "4.65", "5.41"))
T178_MEAN = (("never-load", "6.81", "7.80", "7.31"),
             ("always-load (as shipped)", "23.31", "4.95", "14.10"),
             ("the rule + probe", "6.91", "6.63", "6.77"))
T168_AGREE = "4.0 %"                                                     # the largest gap between the two runs, any cell (10-22: 3.3, Llama-2's rule, writer on; 10-25: 4.0, T192's rule, quiet)
T168_VERDICT = "Qwen2.5, CONFIRMS: the rule is 1.32 s a request ahead of the better fixed policy and 6.48 s ahead of LMCache as shipped (the bar, 300 ms, met in both runs)."
T178_VERDICT = "Llama-3, CONFIRMS: the rule is 0.54 s a request ahead of the better fixed policy and 7.34 s ahead of LMCache as shipped (the bar, 300 ms, met in both runs)."
# 10-26 04:45 (results/notes/t195_result_2026-10-26.md): Llama-3's block is T195's -- the read priced as a fixed cost plus its bytes; T178's
# block stays in T178_* and its note.
T195_RUNS = (("c3", "never-load", "6,758", "7,729", "7,246"), ("c3", "always-load (as shipped)", "23,332", "4,928", "14,102"),
             ("c3", "the rule + probe", "6,839", "5,360", "6,097"), ("d3", "never-load", "6,757", "7,758", "7,259"),
             ("d3", "always-load (as shipped)", "23,470", "4,943", "14,179"), ("d3", "the rule + probe", "6,868", "5,416", "6,140"))
T195_MEAN_MS = (("never-load", "6,758", "7,744", "7,253"),
                ("always-load (as shipped)", "23,401", "4,936", "14,141"),
                ("the rule + probe", "6,854", "5,388", "6,119"))
T195_MEAN = (("never-load", "6.76", "7.74", "7.25"),
             ("always-load (as shipped)", "23.40", "4.94", "14.14"),
             ("the rule + probe", "6.85", "5.39", "6.12"))
T195_VERDICT = "Llama-3, CONFIRMS: 1.13 s ahead of the better fixed policy, 8.02 s ahead of as shipped; quiet half 0.45 s behind always-load (bar REFUTES; a drive-keyed probe: 0.37 / 0.86 s)."   # 10-31 (the user: "fill them now"): T206's probe keyed on the drive's busy signal (was "(was 1.7 s; that bar REFUTES)")
FILLED_1031["the_shared_drive"] = {T195_VERDICT}
# 10-22 17:30 (T184, sessions a0 / b0; results/notes/t184_result_2026-10-22.md, "Two-run means for slide 13"): Llama-2 measured.
T184_RUNS = (("a0", "never-load", "6,895", "8,307", "7,601"), ("a0", "always-load (as shipped)", "42,111", "11,314", "26,712"),
             ("a0", "the rule + probe", "9,662", "8,703", "9,183"), ("b0", "never-load", "6,792", "8,324", "7,558"),
             ("b0", "always-load (as shipped)", "41,533", "11,453", "26,493"), ("b0", "the rule + probe", "9,349", "8,588", "8,969"))
T184_MEAN_MS = (("never-load", "6,844", "8,316", "7,580"),
                ("always-load (as shipped)", "41,822", "11,384", "26,603"),
                ("the rule + probe", "9,506", "8,646", "9,076"))
T184_MEAN = (("never-load", "6.84", "8.32", "7.58"),
             ("always-load (as shipped)", "41.82", "11.38", "26.60"),
             ("the rule + probe", "9.51", "8.65", "9.08"))
T184_VERDICT = ("Llama-2, bar (1) REFUTES, bar (2) CONFIRMS: the rule is 1.5 s a request behind never-load, the better fixed policy, and 17.5 s "
                "ahead of LMCache as shipped (both runs; the bar 300 ms).")
# 10-25 06:19 (results/notes/t192_result_2026-10-25.md): Llama-2's block is T192's -- the probe priced from the last read -- for never-load and
# the rule; always-load is T184's (not re-run), labelled under the model name. T184's own block (the 15 s probe) stays in T184_* and its note.
T192_RUNS = (("a2", "never-load", "7,043", "8,411", "7,727"), ("a0", "always-load (as shipped)", "42,111", "11,314", "26,712"),
             ("a2", "the rule + probe", "7,276", "8,680", "7,978"), ("b2", "never-load", "7,012", "8,370", "7,691"),
             ("b0", "always-load (as shipped)", "41,533", "11,453", "26,493"), ("b2", "the rule + probe", "7,165", "8,344", "7,755"))
T192_MEAN_MS = (("never-load", "7,028", "8,391", "7,709"),
                ("always-load (as shipped)", "41,822", "11,384", "26,603"),
                ("the rule + probe", "7,221", "8,512", "7,867"))
T192_MEAN = (("never-load", "7.03", "8.39", "7.71"),
             ("always-load (as shipped)", "41.82", "11.38", "26.60"),
             ("the rule + probe", "7.22", "8.51", "7.87"))
T192_VERDICT = ("Llama-2, CONFIRMS both, with the probe priced from its last read: the rule is 0.16 s from never-load, the better fixed policy, "
                "and 18.7 s ahead of LMCache as shipped (both runs).")
SHARED_NEW = {"Llama-2-7B", "Llama-3-8B"}                                    # 10-25: T192's block; 10-26: T195's (the highlight)
T168_BLOCKS = (("Qwen2.5-7B", "one GPU", T168_MEAN), ("Llama-3-8B", "two GPUs", T195_MEAN), ("Llama-2-7B", "two GPUs", T192_MEAN))   # 10-26: Llama-3 is T195's
POLICY_LABEL = {"never-load": "never-load (LMCache, loading off)", "always-load (as shipped)": "always-load (LMCache as shipped)", "the rule + probe": "the rule"}
T168_CARDS = (("No fixed policy is right everywhere", "On the quiet drive always-load is 2.8 s faster than never-load on Qwen2.5 and Llama-3; "
               "while the other job writes it is 13.1 s and 16.6 s slower, because each slow load blocks the engine. On Llama-2 (512 KB per token) "
               "never-load is the better policy in both phases: always-load is 34.8 s slower while the job writes and 3.0 s slower on the quiet "
               "drive. The better fixed policy flips with the drive on two models, and with the model on the third.", AMBER),
              ("The rule follows the drive", "While the other job writes it recomputes on all three models and lands next to never-load on Qwen2.5 "
               "(6.16 against 6.14 s) and Llama-3 (6.85 against 6.76); on Llama-2 it lands 0.19 s behind (7.22 against 7.03), 34.6 s ahead "
               "of always-load. On the quiet drive Qwen2.5's lands next to always-load (4.65 against 4.55), Llama-3's 0.45 s behind it (5.39 against 4.94), "
               "Llama-2's next to never-load (8.51 against 8.39), recomputing 228-230 of about 255 priced hits.", GREEN),   # 10-25: Llama-2 is T192's
              ("Where the rule pays for measuring", "A probe loads one chunk to read the drive's rate: 256 tokens, 32 MB on Llama-3, 128 MB on Llama-2 "
               "(512 KB per token). On the saturated drive a Llama-2 probe takes seconds, and LMCache's blocking read holds the engine meanwhile. "
               "With a probe every 15 s (48-52 per half) the rule was 1.5 s behind never-load; priced from the held average, 0.86 s; priced "
               "from its last read, the interval rose to five minutes under the writer, 15-17 probes a run instead of 90-95: 0.16 s, CONFIRMS.", GREEN))   # 10-22: T184; 10-24: T191; 10-25: T192 (no task ids on a main slide)


SHARED_PHASES = (("other job writing (250-499, 750-999)", 1), ("drive quiet (0-249, 500-749)", 2), ("whole run (all 1,000)", 3))   # 10-23 (the user): slide 12's shape
SHARED_READINGS = {("Qwen2.5-7B", 1): "the rule recomputes: next to never-load, the better here",
                   ("Qwen2.5-7B", 2): "the rule loads: next to always-load, the better here",
                   ("Qwen2.5-7B", 3): "CONFIRMS: beats both, 1.32 s ahead of the better",
                   ("Llama-3-8B", 1): "the rule recomputes: next to never-load, the better here",
                   ("Llama-3-8B", 2): "the rule loads again: 0.45 s behind always-load",
                   ("Llama-3-8B", 3): "CONFIRMS: beats both, 1.13 s ahead of the better",
                   ("Llama-2-7B", 1): "the rule recomputes: 0.19 s behind never-load",
                   ("Llama-2-7B", 2): "the rule next to never-load, the better on this model",
                   ("Llama-2-7B", 3): "CONFIRMS both: 0.16 s from never-load"}


def fig_27(out):
    s = Svg("Slide §27: the rule against both fixed policies while another job writes to the same SSD, on Qwen2.5 (T168), Llama-3 (T178) and "
            "Llama-2 (T192; always-load T184's) -- mean TTFT per policy while the other job writes, while the drive is quiet, and over the whole run; "
            "each cell the mean of two runs; the rule beats LMCache as shipped on all three and never-load on two; on Llama-2 it is 0.16 s from "
            "never-load once the probe is priced from its last read (15 s probes: 1.5 s behind)")
    shead(s, 27, "Another job on the SSD: the rule ties or beats the better policy on all three",
          "Our writer saturates the SSD in two phases of each run, as another job would. Mean TTFT per request, seconds; Qwen2.5 on one GPU, the others on two.")
    cols = ((40, 146, "MODEL", ""), (150, 396, "PHASE OF THE RUN", "which requests"), (400, 546, "NEVER-LOAD", "LMCache, loading off"),
            (550, 676, "THE RULE", "ours"), (680, 866, "ALWAYS-LOAD", "LMCache as shipped"), (870, 1240, "READING, VERDICT", "the verdict (registered) is on the whole run"))   # 10-23 (the user): slide 12's shape
    n_rows = len(T168_BLOCKS) * len(SHARED_PHASES)
    y_end = 160 + (n_rows - 1) * 28 + 10
    mark = len(s.parts); new_legend(s, 40, 100, 600)                                    # 10-25: the new results' highlight
    two_row_header(s, cols, y_end)
    i = 0
    for model, sub, rows in T168_BLOCKS:
        by = {arm: (on, off, whole) for arm, on, off, whole in rows}
        nl, al, ru = by["never-load"], by["always-load (as shipped)"], by["the rule + probe"]
        for k, (phase, idx) in enumerate(SHARED_PHASES):
            y = 160 + i * 28
            whole = idx == 3
            if model in SHARED_NEW:
                new_band(s, mark, 40, 1240, y - 18, y + 10)
            if k == 0:
                fit(s, 40, y, model, 13, right=146, fill=INK, weight="bold")
            if k == 1:
                fit(s, 40, y, sub, 10, right=146, fill=MUTED)
            fit(s, 150, y, phase, 11, right=396, fill=INK, weight="bold" if whole else None)
            for x, v, r, c, w in ((400, nl[idx - 1], 546, INK, None), (550, ru[idx - 1], 676, GREEN, "bold"), (680, al[idx - 1], 866, INK, None)):
                fit(s, x, y, v, 14, right=r, fill=c, weight=w)
            fit(s, 870, y, SHARED_READINGS[(model, idx)], 11, right=1240, fill=INK if whole else MUTED, weight="bold" if whole else None)
            s.line(40, y + 10, 1240, y + 10, GRID, 1.0 if k == len(SHARED_PHASES) - 1 else 0.5)
            i += 1
    fit(s, 40, y_end + 26, "Each cell: the mean of two runs of 1,000 requests (forward and reverse order); the runs agree within " + T168_AGREE + ".", 11, right=1240, fill=INK)
    fit(s, 40, y_end + 42, "The other job writes to the SSD at full speed during requests 250-499 and 750-999 of every run; the SSD then serves a load at about 39 MB/s, so a hit loaded from the drive takes seconds.", 11, right=1240, fill=INK)
    fit(s, 40, y_end + 58, "Bar: within 300 ms of the better policy in both runs. Llama-2's always-load: the first runs'. Llama-3's rule prices a read as a fixed cost plus bytes.", 10, right=1240, fill=MUTED)
    fit(s, 40, y_end + 78, T168_VERDICT, 12, right=1240, fill=INK, weight="bold")
    new_band(s, mark, 36, 1244, y_end + 82, y_end + 101)                                   # 10-26: T195's verdict line, new
    fit(s, 40, y_end + 96, T195_VERDICT, 12, right=1240, fill=INK, weight="bold")                        # 10-26: T195 (was T178_VERDICT)
    new_band(s, mark, 36, 1244, y_end + 100, y_end + 119)                                  # 10-25: T192's verdict line, new
    fit(s, 40, y_end + 114, T192_VERDICT, 12, right=1240, fill=INK, weight="bold")                       # 10-22: T184; 10-25: T192
    for k, (name, text, c) in enumerate(T168_CARDS):
        xc = 40 + k * 404
        card(s, xc, y_end + 130, 392, 668 - (y_end + 130), c, tint=0.06)
        fit(s, xc + 18, y_end + 150, name, 12, right=xc + 380, fill=INK, weight="bold")
        para(s, xc + 18, y_end + 166, wrap(text, 10, 360), size=10, lh=12, right=xc + 384)
    takeaway(s, "Another job on the SSD: the rule beats as shipped on all three models, beats never-load on two, and ties it on Llama-2 once the probe is priced.")
    write(s, out)


# ====================================================================== 28: the window's mechanism, read offline (T171, T172)
# results/notes/t171_t172_result_2026-10-17.md, on T165's (Llama-2 a5, b5) and T169's (Qwen2.5 g7) banked arms; us per hit token.
T172_SPLIT = (("Llama-2 a5", "236", "59.3", "298", "843.6", "592.7"), ("Llama-2 b5", "244", "61.9", "291", "848.1", "598.4"),
              ("Qwen2.5 g7", "378", "6.1", "109", "20.7", "20.5"),
              ("Llama-3 k9", "403", "7.5", "112", "82.4", "108.1"), ("Llama-3 m9", "404", "7.4", "111", "87.3", "74.6"))   # 10-20: T179
# 10-21 (the user: "why we have two runs results for each model, is it really necessary?"): one row per model, the mean of the two
# sessions (Qwen2.5's cost split was read in one session, g7); the notes carry the per-session values beside each mean
# ("Two-session means for slide 9" in results/notes/t171_t172_result_2026-10-17.md and t179_result_2026-10-20.md).
T172_MEAN = (("Llama-2-7B", '240', '60.6', '295', '845.9', '595.6'), ("Qwen2.5-7B", '378', '6.1', '109', '20.7', '20.5'),
             ("Llama-3-8B", '404', '7.5', '112', '84.9', '91.4'))
T171_MEAN = (("Llama-2-7B", '302 of 566', '24', '501'), ("Qwen2.5-7B", '109 of 773', '9', '4'),
             ("Llama-3-8B", '119 of 775', '23', '41'))
T171_ROWS = (("Llama-2 a5", "305 of 565", "25", "484"), ("Llama-2 b5", "298 of 566", "22", "518"),
             ("Qwen2.5 g7", "110 of 773", "9", "4"), ("Qwen2.5 h7", "108 of 773", "8", "3"),
             ("Llama-3 k9", "119 of 775", "24", "50"), ("Llama-3 m9", "119 of 775", "21", "32"))                            # 10-20: T179
T17X_CARDS = (("One preload at a time", "The preload runs one promotion per worker: a Llama-2 request found 6 to 7 preloads still "
               "running ahead of it at arrival (up to 16), each reading 0.61-0.67 GB/s beside the engine's stores. Rebuilt from the logs, "
               "this queue predicts the readiness the decision lines record for 97-100 % of requests.", BLUE),
              ("Unfinished, it costs more", "A Llama-2 request admitted while its preload is unfinished pays 845.9 us per token, 1.4x "
               "a load with no preload (595.6): its own load and its preload read the same hit at once. On Llama-3 (84.9 against "
               "91.4) it does not: 0.5 preloads ahead at arrival. The queue explains about a third of the gap on Llama-2, 93 and 43 % on Llama-3.", RED),
              ("What it opened, and closed", "Not admitting a request while its preload is unfinished. On Llama-2 that case leaves room: the "
               "upper bound is 501 ms against the 300 ms bar; on Qwen2.5, 4 ms; on Llama-3, 41 ms: closed there. We built the defer "
               "and ran its pilot: no gain on Llama-2, every preload variant 0.12-0.41 s behind never-load (slide §3). "
               "The room is real but a deferral lasts until a GPU slot frees, seconds, not the fraction the preload needs.", GREEN))


def fig_28(out):
    s = Svg("Slide §28: the window's mechanism, read offline from T165's, T169's and T179's arms (T171, T172) -- a preload that finishes "
            "before admission hides 91-92 % of a load on Llama-2 and Llama-3, an unfinished one costs 1.4x no preload on Llama-2 only; the "
            "room left for not admitting unfinished requests is up to 484-518 ms on Llama-2, 3-4 ms on Qwen2.5, 32-50 ms on Llama-3")
    shead(s, 28, "From the logs: a hit's cost, preload finished or not; the room for reordering",
          "Read offline from the banked arms of the three models; busy load, every hit loaded, the page cache evicted.")
    label(s, 40, 118, "A HIT'S COST AT ADMISSION, US PER HIT TOKEN", MUTED, size=10, right=640)
    for x, r, name in ((180, 366, "PRELOAD DONE"), (370, 556, "PRELOAD NOT DONE"), (560, 640, "NONE")):   # 10-21 (the user): the pairs named
        label(s, x, 136, name, MUTED, size=9, right=r); s.line(x, 141, r - 2, 141, GRID, 1.2)
    for x, name in ((40, "MODEL"), (180, "HITS"), (270, "COST"), (370, "HITS"), (480, "COST"), (560, "COST")):
        label(s, x, 155, name, MUTED, size=9, right=x + 160)
    s.line(40, 162, 640, 162, GRID, 1)
    y_end = 180 + (len(T172_MEAN) - 1) * 28 + 10
    col_lines(s, [40, 180, 270, 370, 480, 560], 128, y_end)
    for x in (174, 364, 554):
        s.line(x, 128, x, y_end, GRID, 2.4)
    for i, (model, nd, cd, nn, cn, ct) in enumerate(T172_MEAN):                   # 10-21: one row per model, the two sessions' mean
        y = 180 + i * 28
        fit(s, 40, y, model, 13, right=176, fill=INK, weight="bold")
        fit(s, 180, y, nd, 13, right=266, fill=INK); fit(s, 270, y, cd, 14, right=366, fill=GREEN, weight="bold")
        fit(s, 370, y, nn, 13, right=476, fill=INK); fit(s, 480, y, cn, 14, right=556, fill=RED, weight="bold")
        fit(s, 560, y, ct, 13, right=640, fill=INK)
        s.line(40, y + 10, 640, y + 10, GRID, 0.6)
    fit(s, 40, y_end + 24, "Done / not done: the preload had / had not finished at admission (hits, cost in us per hit token).", 11, right=640, fill=MUTED)
    fit(s, 40, y_end + 40, "None: the same hits loaded with no preload. The mean of two sessions (Qwen2.5's split: one session).", 11, right=640, fill=MUTED)
    label(s, 680, 118, "THE ROOM FOR REORDERING", MUTED, size=10, right=1240)
    for x, r, name in ((820, 1146, "OF THE ADMISSIONS"), (1150, 1240, "THE ROOM")):
        label(s, x, 136, name, MUTED, size=9, right=r); s.line(x, 141, r - 2, 141, GRID, 1.2)
    for x, name in ((680, "MODEL"), (820, "NOT READY"), (990, "READY WAITING"), (1150, "UB, MS")):
        label(s, x, 155, name, MUTED, size=9, right=1240)
    s.line(680, 162, 1240, 162, GRID, 1)
    col_lines(s, [680, 820, 990, 1150], 128, y_end)
    for x in (814, 1144):
        s.line(x, 128, x, y_end, GRID, 2.4)
    for i, (model, nr, opp, ub) in enumerate(T171_MEAN):                            # 10-21: one row per model, the two sessions' mean
        y = 180 + i * 28
        fit(s, 680, y, model, 13, right=816, fill=INK, weight="bold")
        fit(s, 820, y, nr, 13, right=986, fill=INK); fit(s, 990, y, opp, 13, right=1146, fill=INK)
        fit(s, 1150, y, ub, 14, right=1240, fill=GREEN if int(ub) >= 300 else MUTED, weight="bold")
        s.line(680, y + 10, 1240, y + 10, GRID, 0.6)
    fit(s, 680, y_end + 24, "Not ready: the hit partly on the drive at admission (of the admissions).", 11, right=1240, fill=MUTED)
    fit(s, 680, y_end + 40, "UB: what admitting a ready request instead could save, at most; the mean of two sessions.", 11, right=1240, fill=MUTED)
    fit(s, 40, y_end + 64, "The room (registered: UB >= 300 ms in both sessions): OPEN on Llama-2 (501 ms; both sessions above the bar), CLOSED on Qwen2.5 (4 ms) and on Llama-3 (41 ms).",
        12, right=1240, fill=INK, weight="bold")
    fit(s, 40, y_end + 82, "The cost split (registered: SEEN - PRED_Q within +/- 0.10 x T_SSD): REFUTES on Llama-2 and Qwen2.5 (the queue explains about a third of the gap), INCONCLUSIVE on Llama-3 (93 and 43 %).",
        12, right=1240, fill=INK, weight="bold")
    for k, (name, text, c) in enumerate(T17X_CARDS):
        x0 = 40 + k * 404
        card(s, x0, y_end + 100, 392, 610 - (y_end + 100), c, tint=0.06)
        fit(s, x0 + 18, y_end + 124, name, 14, right=x0 + 380, fill=INK, weight="bold")
        para(s, x0 + 18, y_end + 146, wrap(_resolve(text), 11, 360), size=11, lh=16, right=x0 + 384)
    para(s, 40, 626, wrap("No GPU, no drive writes: every number is read from the banked logs of the three models' arms (one promotion line per preload, one "
                          "decision line per admission, LMCache's own load lines). Registered before any number was computed.", 12, 1196),
         size=12, lh=18, right=1240)
    takeaway(s, "A finished preload saves 91-92 % of a load; an unfinished one costs more only on Llama-2, whose preloads crowd the drive; reordering did not help.")   # 10-29: was "... hides 91-92 % ..."
    write(s, out)


# ====================================================================== 29: where we stand, what runs next, what we need (the closing slide)
# A draft for the user's review (10-17); rewritten 10-19 (the user: "don't need to leave any questions before the meeting. only ...
# additional infra or something like that which we can't resolve by ourselves"): the next runs are decided and queued; the one ask
# is hardware. Attribution: only "use the waiting queue to preload" is Prof. Du's (10-09); the defer decision is our extension.
T170_STATUS = "built and smoke-tested; its pilot ran 10-21 beside SGLang's two stop policies: no gain on Llama-2"   # 10-21
CLOSE_CARDS = (("Where we stand", "One rule, reading the drive's state at the hit, ties the better fixed policy on "
                "each model at the busy and overloaded loads and under the trace, and beats the other (slide §25). On a shared drive it beats LMCache as shipped on "
                "three models, by 6.5 to 18.7 s a request, and never-load on two; on Llama-2 it ties never-load once the probe is priced (slide §27). Three models by one method (slide §31): on the same two GPUs the faster path flips "
                "with the KV bytes per token, Llama-2 recomputing where Llama-3 and Qwen2.5 load. Every cell of the five-term tables is "
                "measured (slide §4 and the ones after it).", GREEN),
               ("What ran, what runs next", "Your suggestion: preload in the waiting queue. Our extension: defer a request while its preload "
                "finishes, decided from the measured rate and the bytes left. The defer: " + T170_STATUS
                + " (SGLang defers on a fixed timeout; ours reads the drive). Every preload variant there "
                "stays behind never-load (slide §3), so the defer is closed. The preload as the rule's own choice: 0.61 s a request on "
                "Llama-3, 2.6-3.2 s as the wait grows (slide §47), 0.04 s on Qwen2.5; the timing choice ties it on Llama-3, and on "
                "Llama-2 a gate on its last 8 preloads ties the rule alone at the busy load (slide §39) and loses with the preload at longer waits "
                "(slide §47): the pinned preloads take the CPU memory the stores need; a check on the store path's waits did not remove the loss (slide §47). Last: the drive's rate from a line over whole loads, which a short probe read cannot inflate (slide §25).", BLUE),   # 10-29 (the read-through): no task ids; T205 registered
               ("What we need: hardware beyond this box", ("The tier drive is a consumer NVMe past its rated wear, and the A100 pod has "
                "no local disk, so the drive-tier experiments cannot be replicated on datacenter hardware.",
                "A server with a datacenter NVMe, or a GPU with direct storage access, would show the decision moving with the hardware: "
                "the SSD load would approach its floor and the crossing would move. Everything else is decided and runs here."), AMBER))
# 10-21 (the user: "add those experiments into the current slide but just say the results are coming"): the queue, in order.
# 10-21 10:09: T181's result (results/notes/t181_result_2026-10-21.md), the mean of sessions p9 and q9, seconds; against never-load.
# 10-24 00:25 (the user): T189 banked (slide 12); "t191 and t187 are more important than t190 so put them first"; the searching time last
# 10-24 05:51: T191 banked (slide 14, REFUTES both bars)
# 10-24 13:19: T187 banked (slide 18)
# 10-25 02:06: T190 banked (slide 12: Llama-3 CONFIRMS, Llama-2 REFUTES)
# 10-25 06:19: T192 banked (slide 14, CONFIRMS both)
# 10-25 09:28: T188 banked (slide 13, both cells)
# 10-25 14:03: T193 banked (slide 18); T194 and T195 registered (the user: "yeah go for it")
# 10-26 00:56: T194 banked (slide 12); T196-T198 registered (the user: "All three" -- part 2 made stronger)
# 10-26 04:45: T195 banked (slide 14)
# 10-26 11:57: T196 banked (its own slide after 18)
QUEUE_COMING = ()   # 10-30 00:31: T205 banked (the overall bar CONFIRMS); every registered run has banked. Was (("T205", "the drive's rate from the fit's slope, every fix and the probe: the Llama-2 trace; Llama-3 beside another job", POS[25], "Fri 10-30"),)


def fig_29(out):
    s = Svg("Slide §29: the closing slide -- where the results stand on correct loads, the runs decided and queued (the six tasks "
            "still to bank, in order, with the slide each fills), and the one thing we need: hardware beyond this box")
    shead(s, 29, "Where we stand, what runs next, and what we need",
          "The results; the runs decided for this week; the one ask we cannot settle on our side.")
    ch, fs, lh = (316, 12, 19) if QUEUE_COMING else (540, 14, 22)         # 10-30: no queue, the cards take the room (the user: the empty half)
    for k, (name, text, c) in enumerate(CLOSE_CARDS):
        x0 = 40 + k * 404
        card(s, x0, 116, 392, ch, c, tint=0.06)
        fit(s, x0 + 18, 142, name, 14, right=x0 + 380, fill=INK, weight="bold")
        y = 166
        for t in ((text,) if isinstance(text, str) else text):           # the questions: one paragraph each
            lines = wrap(_resolve(t), fs, 356)
            para(s, x0 + 18, y, lines, size=fs, lh=lh, right=x0 + 384)
            y += lh * len(lines) + 14
        assert y - 14 - lh <= 116 + ch - 8, (name, y)                       # 10-29: the last baseline stays inside the card (the text ran into the queue once)
    if not QUEUE_COMING:
        takeaway(s, "The rule ties the better policy in every row; the defer gives no gain; the preload pays where loading pays. Our ask: hardware.")
        write(s, out); return
    # 10-22 (the user): the T181 table left the slide (A1 carries it); the queue alone, full width
    label(s, 40, 448, "RESULTS COMING: THE QUEUE, IN ORDER, WITH THE SLIDE EACH FILLS", MUTED, size=10, right=1240)   # 10-21 (the user): the queue on the slides
    s.line(40, 458, 1240, 458, GRID, 1)
    for x, name, r in ((40, "TASK", 116), (120, "WHAT IT RUNS", 996), (1000, "SLIDE", 1076), (1080, "ENDS ABOUT", 1240)):
        label(s, x, 478, name, MUTED, size=9, right=r)
    col_lines(s, [40, 120, 1000, 1080], 468, 484 + (max(len(QUEUE_COMING), 1) - 1) * 24 + 8)
    for i, (task, what, slide, when) in enumerate(QUEUE_COMING):
        y = 500 + i * 24
        fit(s, 40, y, task, 12, right=116, fill=INK, weight="bold"); fit(s, 120, y, what, 12, right=996, fill=INK)
        fit(s, 1000, y, slide, 12, right=1076, fill=INK); fit(s, 1080, y, when, 12, right=1240, fill=MUTED)
        s.line(40, y + 8, 1240, y + 8, GRID, 0.6)
    takeaway(s, "The rule ties the better policy in every row; the defer gives no gain; the preload pays where loading pays. Our ask: hardware.")
    write(s, out)


# ====================================================================== 4.1 (id 30): slide 4 for Qwen2.5 (10-18)
# results/notes/slide4_1_qwen_cells_2026-10-18.md: every cell with its arms or note; the SSD load not measured at one in flight or B = 8.
Q_FLOOR = {"rec": 196.0, "ssd": 9.4, "cpu": 4.26}
Q_REC = ((219, 222, 233), (219, 222, 232), (260, 306, 359), (260, 309, 350), (309, 323, 335))
Q_SSD = ((20.6, 21.3, 24.8), (20.5, 21.1, 24.0), (21.0, 23.4, 35.1), (21.2, 24.1, 36.5), (21.0, 23.4, 40.7))   # 10-18: T174 idle / light / B = 8, T173 B = 4
Q_CPU = ((5.95, 5.97, 9.25), (5.95, 5.97, 9.24), (5.93, 6.07, 9.01), (5.95, 6.07, 9.08), (5.94, 6.07, 9.06))
Q_GPU = (("34", "saves 224"), ("34", "saves 224"), None, None, ("50 [43, 57]", "saves 257-261"))
Q_GPU_MERGED = ("15 [12, 19], both loads", "saves 242-248, four sessions")
Q_DEC = ((1.79, 2.12, 2.53), (1.78, 2.08, 2.31), (4.22, 6.30, 23.50), (4.36, 6.47, 30.09), (3.36, 4.67, 10.62))


def fig_30(out):
    s = Svg("Slide §30: the five terms for Qwen2.5, as slide §4 shows them for Llama-2 -- recompute, SSD load, CPU load, GPU hit and "
            "decision time per request from idle to overloaded and at a batch of 8, beside each term's floor; the SSD load at one "
            "request in flight and at B = 8 not measured")
    shead(s, 30, "The five terms on Qwen2.5: every load path far below recompute",
          "Qwen2.5-7B on one RTX 3090, hits of 3,328 / 6,656 tokens. Cell: mean / P90 per request; below, mean over floor and the worst.")
    XT, XF, XS, CW = 40, 200, 300, 186
    xs = [XS + k * CW for k in range(5)]
    y = 140
    fit(s, XF, y + 4, "floor, idle", 12, right=XS - 6, fill=INK, weight="bold")
    for x, (name, sub_) in zip(xs, STATES_04):
        fit(s, x, y + 4, name, 13, right=x + CW - 8, fill=INK, weight="bold")
        fit(s, x, y + 22, sub_, 10, right=x + CW - 6, fill=MUTED)
    s.line(XT, y + 34, xs[-1] + CW - 10, y + 34, GRID, 1)

    def row_label(y0, name, unit):
        fit(s, XT, y0, name, 14, right=XF - 8, fill=INK, weight="bold")
        fit(s, XT, y0 + 18, unit, 11, right=XF - 8, fill=MUTED)

    def cells(y0, vals, floor, fmt):
        for x, v in zip(xs, vals):
            if v is None:
                fit(s, x, y0, "not measured", 13, right=x + CW - 8, fill=MUTED)
                continue
            mean, p90, worst = v
            fit(s, x, y0, fmt(mean) + " / " + fmt(p90), 14, right=x + CW - 8, fill=INK, weight="bold")
            fit(s, x, y0 + 18, (f"{mean / floor:.1f}x · " if floor else "") + "max " + fmt(worst), 11, right=x + CW - 8, fill=MUTED)

    r = y + 62
    row_label(r, "recompute", "us per token")
    fit(s, XF, r, f"{Q_FLOOR['rec']}", 14, right=XS - 6, fill=INK)
    cells(r, Q_REC, Q_FLOOR["rec"], lambda v: f"{v:,}")
    r += 58
    row_label(r, "SSD load", "us per token")
    fit(s, XF, r, f"{Q_FLOOR['ssd']}", 14, right=XS - 6, fill=INK)
    cells(r, Q_SSD, Q_FLOOR["ssd"], lambda v: f"{v:.1f}")
    r += 58
    row_label(r, "CPU load", "us per token")
    fit(s, XF, r, f"{Q_FLOOR['cpu']}", 14, right=XS - 6, fill=INK)
    cells(r, Q_CPU, Q_FLOOR["cpu"], lambda v: f"{v:.2f}")
    r += 58
    row_label(r, "GPU hit", "us per cached token")
    fit(s, XF, r, "0.06 + 9.8", 14, right=XS - 6, fill=INK); fit(s, XF, r + 18, "HBM + attention", 11, right=XS - 6, fill=MUTED)
    for x, c in zip(xs, Q_GPU):
        if c:
            fit(s, x, r, c[0], 14, right=x + CW - 8, fill=INK, weight="bold"); fit(s, x, r + 18, c[1], 10, right=x + CW - 6, fill=MUTED)
    x0, x1 = xs[2], xs[3] + CW - 8                       # one cell across busy and overloaded, as on slide §4
    s.rect(x0 - 6, r - 17, x1 - x0 + 10, 42, _blend(F9.QWEN_C, 0.07))
    fit(s, x0, r, Q_GPU_MERGED[0], 14, right=x1, fill=INK, weight="bold"); fit(s, x0, r + 18, Q_GPU_MERGED[1], 10, right=x1, fill=MUTED)
    r += 58
    row_label(r, "decision", "ms per request")
    fit(s, XF, r, "none", 14, right=XS - 6, fill=INK); fit(s, XF, r + 18, "host-side work", 11, right=XS - 6, fill=MUTED)
    cells(r, Q_DEC, None, lambda v: f"{v:.2f}")
    r += 50
    s.line(XT, r - 22, xs[-1] + CW - 10, r - 22, GRID, 1)
    col_lines(s, [XT, XF] + xs, 132, r - 22)
    para(s, XT, r, wrap("Recompute: the price the rule measured at each decision, as on slide §4. "
                        "SSD load: long hits, every load from the drive. CPU load: timed per request. GPU hit: the price minus "
                        "the saving below it, after each request's wait. Decision: the round trip and the rule's arithmetic.", 12, 1196),
         size=12, lh=18, right=1240, fill=INK)
    para(s, XT, r + 96, ["The SSD load costs about 21 us per token against about 260 to recompute: on Qwen2.5 loading from the drive is about twelve times cheaper",
                         "(on Llama-2 it costs more: slide §4). Recompute 1.1x its floor at one in flight, 1.3x at B = 4, 1.6x at B = 8; the CPU load 1.4x everywhere.",
                         "Verdicts, per row: recompute CONFIRMS (follows the batch at B = 8); CPU load and GPU hit CONFIRMS busy, overloaded and B = 8 (each far",
                         "below recompute), idle and light measured, no bar; SSD load and decision: measured on the correct copy, no bar."],
         size=13, lh=18, right=1240, fill=INK)
    takeaway(s, "On Qwen2.5 every way of loading a hit costs far less than recomputing it, at every load; on a quiet drive the rule loads every hit.")
    write(s, out)


# ====================================================================== A3 (id 32): slide 4 for Llama-3-8B (10-20, T176 complete)
# results/notes/t176_result_2026-10-19.md, "The five terms on Llama-3 -- the slide": 28 arms, two sessions (e9 forward, f9 reverse).
L3_FLOOR = {"rec": 151.1, "ssd": 21.5, "cpu": 4.87}
L3_REC = ((213.3, 220.0, 223.0), (213.6, 220.0, 223.0), (262.0, 281.0, 306.0), (258.6, 275.0, 304.0), (325.1, 344.0, 373.0))
L3_SSD = ((34.9, 33.0, 137.0), (32.3, 32.5, 66.2), (68.1, 148.7, 199.9), (62.3, 138.2, 200.9), (71.9, 152.1, 194.8))
L3_CPU = ((6.72, 6.75, 10.20), (6.73, 6.78, 10.12), (6.68, 6.78, 10.08), (6.68, 6.80, 10.01), (6.68, 6.77, 9.91))
L3_GPU = (("\u2264 6.47", "saves 241-242"), ("\u2264 6.47", "saves 241-242"), ("6 [-1, 13]", "saves 249-263"),
          ("4 [-3, 11]", "saves 248-262"), ("72 [66, 78]", "saves 247-260"))
L3_GPU_MERGED = ("5 [0, 10], both loads", "saves 250-260, four arms")      # 10-22 (the user): one cell across busy and overloaded, as the other models
L3_DEC = ((3.17, 4.09, 5.71), (3.16, 4.02, 6.79), (6.04, 9.04, 21.68), (5.93, 8.79, 21.12), (6.81, 10.11, 21.30))


def fig_32(out):
    s = Svg("Slide §32: the five terms for Llama-3-8B, as slide §4 shows them for Llama-2 and slide §30 for Qwen2.5 -- recompute, SSD "
            "load, CPU load, GPU hit and decision time per request from idle to overloaded and at a batch of 8, beside each term's floor; "
            "every cell measured (28 arms)")
    shead(s, 32, "The five terms on Llama-3: every load path below recompute, on Llama-2's two GPUs",
          "Llama-3-8B on two RTX 3090s, hits of 3,328 / 6,656 tokens. Cell: mean / P90 per request; below, mean over floor and the worst.")
    XT, XF, XS, CW = 40, 200, 300, 186
    xs = [XS + k * CW for k in range(5)]
    y = 140
    fit(s, XF, y + 4, "floor, idle", 12, right=XS - 6, fill=INK, weight="bold")
    for x, (name, sub_) in zip(xs, STATES_04):
        fit(s, x, y + 4, name, 13, right=x + CW - 8, fill=INK, weight="bold")
        fit(s, x, y + 22, sub_, 10, right=x + CW - 6, fill=MUTED)
    s.line(XT, y + 34, xs[-1] + CW - 10, y + 34, GRID, 1)

    def row_label(y0, name, unit):
        fit(s, XT, y0, name, 14, right=XF - 8, fill=INK, weight="bold")
        fit(s, XT, y0 + 18, unit, 11, right=XF - 8, fill=MUTED)

    def cells(y0, vals, floor, fmt):
        for x, (mean, p90, worst) in zip(xs, vals):
            fit(s, x, y0, fmt(mean) + " / " + fmt(p90), 14, right=x + CW - 8, fill=INK, weight="bold")
            fit(s, x, y0 + 18, (f"{mean / floor:.1f}x · " if floor else "") + "max " + fmt(worst), 11, right=x + CW - 8, fill=MUTED)

    r = y + 62
    row_label(r, "recompute", "us per token")
    fit(s, XF, r, f"{L3_FLOOR['rec']}", 14, right=XS - 6, fill=INK); fit(s, XF, r + 18, "112.2 + 38.9", 11, right=XS - 6, fill=MUTED)
    cells(r, L3_REC, L3_FLOOR["rec"], lambda v: f"{v:,}")
    r += 58
    row_label(r, "SSD load", "us per token")
    fit(s, XF, r, f"{L3_FLOOR['ssd']}", 14, right=XS - 6, fill=INK)
    cells(r, L3_SSD, L3_FLOOR["ssd"], lambda v: f"{v:.1f}")
    r += 58
    row_label(r, "CPU load", "us per token")
    fit(s, XF, r, f"{L3_FLOOR['cpu']}", 14, right=XS - 6, fill=INK)
    cells(r, L3_CPU, L3_FLOOR["cpu"], lambda v: f"{v:.2f}")
    r += 58
    row_label(r, "GPU hit", "us per cached token")
    fit(s, XF, r, "0.07 + 6.4", 14, right=XS - 6, fill=INK); fit(s, XF, r + 18, "HBM + attention", 11, right=XS - 6, fill=MUTED)
    for k in (0, 1, 4):
        x, c = xs[k], L3_GPU[k]
        fit(s, x, r, c[0], 14, right=x + CW - 8, fill=INK, weight="bold"); fit(s, x, r + 18, c[1], 10, right=x + CW - 6, fill=MUTED)
    x0, x1 = xs[2], xs[3] + CW - 8                                                   # one cell across busy and overloaded (T176 pooled)
    s.rect(x0 - 6, r - 17, x1 - x0 + 10, 42, _blend(BLUE, 0.07))
    fit(s, x0, r, L3_GPU_MERGED[0], 14, right=x1, fill=INK, weight="bold"); fit(s, x0, r + 18, L3_GPU_MERGED[1], 10, right=x1, fill=MUTED)
    r += 58
    row_label(r, "decision", "ms per request")
    fit(s, XF, r, "none", 14, right=XS - 6, fill=INK); fit(s, XF, r + 18, "host-side work", 11, right=XS - 6, fill=MUTED)
    cells(r, L3_DEC, None, lambda v: f"{v:.2f}")
    r += 50
    s.line(XT, r - 22, xs[-1] + CW - 10, r - 22, GRID, 1)
    col_lines(s, [XT, XF] + xs, 132, r - 22)
    para(s, XT, r, wrap("Every cell from 28 arms in two sessions, slide §4's methods on Llama-3: recompute, the price the rule "
                        "measured at each decision; SSD load, the coin at 0.5 per hit, the page cache evicted, every load from the drive; "
                        "CPU load, timed per request on CPU-resident twins; GPU hit, the price minus the saving after each request's wait, "
                        "mean [95 %] over two sessions; decision, the round trip and the rule's arithmetic. Floors from the roofline tool "
                        "with the box's measured ceilings (131,072 B of KV per token, a quarter of Llama-2's). Idle's SSD mean sits above its P90: 8 of its "
                        "168 loads, late in each arm, ran at 62-137 us per token; the other 160 average 32.", 12, 1196),
         size=12, lh=18, right=1240, fill=INK)
    para(s, XT, r + 96, ["The SSD load costs 32-72 us per token against 213-325 to recompute: on Llama-3 loading from the drive is 3 to 7x cheaper at every",
                         "column (on Llama-2 the loaded columns favour recompute: slide §4). Recompute 1.4x its floor at one in flight, 1.7x at B = 4, 2.2x at B = 8;",
                         "the SSD load 1.5x to 3.3x; the CPU load 1.4x everywhere; the GPU hit at most 72 (the batch of 8).",
                         _resolve("Verdicts: every cell a measurement on the correct copy, no bar registered on this table; Llama-3's bars are on slides §31, §25, §27 and §26.")],
         size=13, lh=18, right=1240, fill=INK)
    takeaway(s, "On Llama-3, as on Qwen2.5 and unlike Llama-2, every way of loading a hit costs less than recomputing it at every load.")
    write(s, out)


# ====================================================================== 4.3 (id 31): three models, two paths (10-18, T175)
# results/notes/t175_result_2026-10-18.md, its "three models, one method" table: the busy load, the same kind of arms, the same reader.
M3_ROWS = (("Llama-2-7B", "2 (TP = 2)", "512 KB", ("688 / 1,510", "max 2,186", "8.0x of 85.9"), ("275 / 309", "max 392", "1.9x of 144"),
            ("+1,029 [+294, +1,764]", "+1,785 [+1,039, +2,531]"), "recompute, by 1.0-1.8 s", RED),
           ("Llama-3-8B", "2 (TP = 2)", "128 KB", ("68.1 / 148.7", "max 199.9", "3.2x of 21.5"), ("262 / 281", "max 306", "1.7x of 151.1"),
            ("-1,136 [-1,510, -762]", "-1,031 [-1,420, -642]"), "load, by 1.0-1.1 s", GREEN),
           ("Qwen2.5-7B", "1 (TP = 1)", "57 KB", ("21.0 / 23.4", "max 35.1", "2.2x of 9.4"), ("258 / 274", "max 304", "1.3x of 196.0"),
            ("-1,262 [-1,630, -895]", "-1,214 [-1,580, -847]"), "load, by 1.2-1.3 s", GREEN))   # 10-22 (the user): T180's row (one hit in ten loading, REFUTES) left the table; its finding stays in the drive card and the footnote
M3_CARDS = (("What flips it: the bytes, not the GPUs", "Llama-2 and Llama-3 share the two GPUs, the GPU cache, the drive and the load; "
             "Llama-3's KV per token is a quarter of Llama-2's, and the faster path flips from recompute to load. Qwen2.5's flip (one GPU) "
             "is therefore not a GPU-count effect.", BLUE),
            ("What the drive does", "Per token the SSD load reads 688, 68 and 21 us for 512, 128 and 57 KB: about 10x between Llama-2 and "
             "Llama-3 for 4x the bytes, because Llama-2's two ranks congest the drive at the busy load (8.0x its floor) where Llama-3's "
             "(3.2x) and Qwen2.5's (2.2x) do not. With one hit in ten loading the drive is no quieter, 873 us per token: LMCache's "
             "stores of every request's KV (2.2 TB per arm) keep it busy whatever the loads do, and recompute still wins there by 1.5-2.6 s.", AMBER),
            ("What it means for the rule", "No fixed policy is right across models: never-load is the better one on Llama-2, loading on "
             "Llama-3 and Qwen2.5 (on a quiet drive). A rule that reads the drive at the hit should land on the better policy for each "
             "model without being told the model; the next slide tests it against both fixed policies (slide §25), and slide §27 on a shared drive.", GREEN))


def fig_31(out):
    s = Svg("Slide §31: three models, two paths -- the SSD load against recompute per token at the busy load on Llama-2, Llama-3 and "
            "Qwen2.5, from the same kind of arms read by the same code, with the per-request difference loaded minus recomputed in two "
            "sessions each; the faster path flips with the model's KV bytes per token, on the same two GPUs; the drive card carries the few-loads run: Llama-2 "
            "with one hit in ten loading, the drive no quieter (873 us per token, the stores keep it busy), recompute still wins by 1.5-2.6 s")
    shead(s, 31, "Three models, two paths: which one is faster depends on the model",
          "Busy load, B = 4, 1,000 requests, the coin at 0.5 per hit, the page cache evicted; two sessions per model.")
    cols = ((40, 176, "MODEL", ""), (180, 276, "GPUS", ""), (280, 396, "KV / TOKEN", "KB stored"), (400, 596, "SSD LOAD", "us / token, mean / P90"),
            (600, 756, "RECOMPUTE", "us / token, mean / P90"), (760, 1046, "LOADED - RECOMPUTED", "ms / request, session 1 / 2"),
            (1050, 1240, "FASTER PATH", "and by how much"))   # 10-20 (the user): two header rows that keep the units, a line between the columns
    two_row_header(s, cols, 166 + (len(M3_ROWS) - 1) * 60 + 34)
    (xm, rm), (xg, rg), (xk, rk), (xs, rs), (xr, rr), (xd, rd), (xw, rw) = [(c[0], c[1]) for c in cols]
    for i, (model, gpus, kv, ssd, rec, d, win, c) in enumerate(M3_ROWS):
        y = 166 + i * 60
        pending = ssd[0] == "--"
        fit(s, xm, y, model, 15, right=rm, fill=INK, weight="bold"); fit(s, xg, y, gpus, 13, right=rg, fill=INK); fit(s, xk, y, kv, 13, right=rk, fill=INK)
        fit(s, xs, y, ssd[0], 15, right=rs, fill=MUTED if pending else INK, weight="bold")
        fit(s, xs, y + 18, ssd[1] if pending else ssd[1] + " · " + ssd[2], 11, right=rs, fill=MUTED)
        fit(s, xr, y, rec[0], 15, right=rr, fill=MUTED if pending else INK, weight="bold")
        fit(s, xr, y + 18, rec[1] + " \u00b7 " + rec[2], 11, right=rr, fill=MUTED)                   # 10-23 (the user): the max and the floor multiple, as the SSD column
        fit(s, xd, y, d[0], 13, right=rd, fill=c, weight="bold"); fit(s, xd, y + 18, d[1], 13, right=rd, fill=c, weight="bold")
        fit(s, xw, y, win, 14, right=rw, fill=c, weight="bold")
        s.line(40, y + 34, 1240, y + 34, GRID, 0.8)
    fit(s, 40, 392, "SSD load: LMCache's own per-request load from the drive, hits with no CPU part. Recompute: the rule's price at each decision. Floors: KV bytes over the drive's sequential read.",
        11, right=1240, fill=MUTED)
    fit(s, 40, 406, "d: mean TTFT, loaded minus recomputed, on hits with SSD chunks, 95 % interval; the bar: wholly below zero in both sessions = loading faster.",
        11, right=1240, fill=MUTED)
    fit(s, 40, 420, "Verdicts, per row: Llama-2 measured, no bar (with one hit in ten loading, REFUTES loading); Llama-3 CONFIRMS, both sessions; Qwen2.5 measured, no bar.",
        11, right=1240, fill=MUTED)                                                              # 10-23 (the user): a verdict on every row
    for k, (name, text, c) in enumerate(M3_CARDS):
        x0 = 40 + k * 404
        card(s, x0, 428, 392, 206, c, tint=0.06)
        fit(s, x0 + 18, 454, name, 14, right=x0 + 380, fill=INK, weight="bold")
        para(s, x0 + 18, 478, wrap(_resolve(text), 11, 360), size=11, lh=17, right=x0 + 384)
    takeaway(s, "Same drive, same load, same two GPUs: the faster path flips with the model's KV bytes per token. The rule reads the state, not the model.")
    write(s, out)


# ====================================================================== 33: where and when the rule decides -- one rule, two moments (10-21)
# The user, 10-21: "i like the slide ... where and when the decision is taken. can we make something like that considering we have a new
# decision point now?" and "are you sure we need two decision points? can we do it using one?" -- two moments, one rule.
DEC1 = ("Should a cached prefix be loaded while its request waits?",      # 10-23 (the user): the question form
        ["Reads: the expected wait (the queue's length and its drain rate), the drive's measured rate, the preloads already queued on the drive.",
         "Yes: the hit's SSD chunks move into CPU memory while the request waits; the GPU is untouched. No: nothing moves.",
         "Where: the scheduler process, at the lookup (LMCache's own lookup, 0.6-1.2 ms per request).",
         "Cheap and reversible: a wrong yes costs drive reads, never GPU time; the second decision corrects it.",
         "T185 banked: always yes where loading pays gained 0.61 s on Llama-3 and 0.04 s on Qwen2.5; T186 banked: yes only if it fits the wait ties that on Llama-3 and Qwen2.5, refuses too little on Llama-2."], AMBER)
DEC2 = ("When is it faster to recompute a cached prefix than to load it?",   # the user's own question (the 10-09 report)
        ["Reads: the bytes still on the SSD and in CPU memory, the drive's rate from the loads that just finished, the recompute price from the batch.",
         "Load if its cost is below recompute, else recompute: the final choice, on whatever the first one left.",
         "Where: the scheduler, at LMCache's own threshold; the pricing of three cuts, 2.7-3.2 ms idle, 4.4-6.3 ms under load (slide §2).",
         "Banked: it ties the better fixed policy in every row and beats the other (slide §25); on a shared drive it ties or beats both (slide §27)."], GREEN)
TWO_CARDS = (("Why two moments, not one", "The early action, moving bytes off the SSD, exists only at arrival: decided at admission the wait is spent. "
              "The final choice is best taken at admission, when what the preload moved, the drive's rate and the batch are facts, not forecasts.", SLATE),
             ("One rule; if they disagree, the second wins", "Both moments ask the same question with the same measured inputs, so they cannot "
              "disagree on price, only on the forecast of the wait. A preload the second decision does not use is stopped at admission (the pilot's "
              "stop arm), so it does not compete on the drive; the first counts the preloads already queued, so the yeses cannot starve the "
              "loads of admitted requests (what one load costs the others: slide §14).", BLUE),
             ("Why a gate at arrival at all", "Always starting the load is T185's design and pays where the drive keeps up (Llama-3: 0.77 s a request, "
              "slide §26). On Llama-2 the preloads crowd the drive and every always-start pilot lost; the no must come from the measured state (T186).", RED))


def fig_33(out):
    from fig_0903 import arrow_h, arrow_v
    s = Svg("Slide §33: where and when the rule decides -- two lanes as on the user's 10-09 slide: vLLM's scheduler (arrival, the waiting "
            "queue, next in line, the GPU prefix match, the lookup, the decision, joins the running queue, the first token) and the GPU workers "
            "with LMCache (the preload during the wait, check the cache, load the chosen part, recompute + prefill); two decision diamonds "
            "on the scheduler's lane, and the data each reads drawn as arrows from where it is measured: the waiting queue's length and drain "
            "rate (the expected wait) into decision 1, the running queue's price per token into decision 2, the GPU's own match, and the "
            "workers' record of the cache (the hit's chunks per tier, the tiers' rates, the finished-load wait, the preloads queued) into both; "
            "what comes out: start the preload, the cut; the words are slide §34")
    shead(s, 33, "Where and when the rule decides: one rule, two moments",
          "vLLM's scheduler and the GPU workers with LMCache; the arrows into each diamond are the data it reads, from where it is measured. The words: slide §34.")
    L1, L2, H, H2 = 168, 350, 44, 58
    # the two lane bands first, so every arrow and its head is drawn over them (the user, 10-21: 'some arrows are not visible')
    rrect(s, 40, L1 - 12, 1200, H + 24, _blend(SLATE, 0.04), stroke=GRID, sw=0.8, rx=10)
    label(s, 1040, L1 - 17, "vLLM SCHEDULER", MUTED, size=9, right=1236)
    rrect(s, 40, L2 - 12, 1200, H2 + 24, _blend(AMBER, 0.04), stroke=GRID, sw=0.8, rx=10)
    label(s, 1000, L2 - 17, "GPU WORKERS", MUTED, size=9, right=1130)
    # the two things the scheduler knows by itself, above the lane
    for x0, x1, xa, t1, t2, c in ((52, 330, 158, "THE WAITING QUEUE: length, drain rate", "give the expected wait of a new request", AMBER),
                                  (598, 898, 748, "THE RUNNING QUEUE: the batch", "its own steps give the price per token p", BLUE)):   # 10-23 (the user): both decisions' inputs above the lane
        rrect(s, x0, 100, x1 - x0, 40, _blend(c, 0.08), stroke=c, sw=1.2, rx=8)
        centered(s, (x0 + x1) / 2, 117, t1, 11, x0 + 6, x1 - 6, fill=INK, weight="bold")
        centered(s, (x0 + x1) / 2, 132, t2, 10, x0 + 6, x1 - 6, fill=MUTED)
        arrow_v(s, xa, 140, L1 - 2, c, width=1.8, size=6)
    fit(s, 166, L1 - 14, "the expected wait", 9, right=330, fill=AMBER)                          # 10-23 (the user): each arrow names its data
    fit(s, 756, L1 - 14, "p, the price per token", 9, right=900, fill=BLUE)
    # lane 1: the scheduler
    boxes = (("arrival", 52, 124, SLATE), ("waiting queue", 192, 318, AMBER), ("next in line", 334, 436, SLATE), ("GPU prefix match", 452, 596, BLUE),
             ("lookup", 612, 694, GREEN), ("joins the running queue", 802, 990, BLUE), ("first token", 1116, 1228, SLATE))   # 10-23: lookup asks the cache (green); the first token ends both paths (gray)
    for name, x0, x1, c in boxes:
        rrect(s, x0, L1, x1 - x0, H, _blend(c, 0.10), stroke=c, sw=1.5, rx=8)
        centered(s, (x0 + x1) / 2, L1 + 27, name, 12, x0 + 4, x1 - 4, fill=INK, weight="bold")
    for xd, c in ((158, AMBER), (748, GREEN)):
        P.diamond(s, xd, L1 + 22, c, r=14)
    for x0, x1 in ((124, 142), (174, 192), (318, 334), (436, 452), (596, 612), (694, 732), (764, 802), (990, 1116)):
        arrow_h(s, x0, x1, L1 + 22, INK, width=1.8, size=6)
    # the decisions' names and the data they read, between the lanes; the arrows: what feeds each diamond and what comes out
    YB = L1 + H + 16                                                                                # just under the scheduler's lane
    s.line(438, L2 - 2, 438, YB, AMBER, 1.4)                                                       # the workers' record -> decision 1
    arrow_h(s, 438, 176, YB, AMBER, width=1.4, size=6)
    arrow_v(s, 158, L1 + 36, L2 - 2, AMBER, width=1.8, size=6)                                    # decision 1 -> the preload
    fit(s, 50, L2 - 50, "yes: start", 10, right=150, fill=AMBER, weight="bold")
    fit(s, 50, L2 - 37, "the read", 10, right=150, fill=AMBER, weight="bold")
    fit(s, 200, YB + 14, "the record: chunks per tier, drive rate, preloads queued", 10, right=520, fill=AMBER)
    fit(s, 200, YB + 36, "decision 1, at arrival:", 11, right=430, fill=INK, weight="bold")
    fit(s, 200, YB + 50, "start the hit's load now?", 11, right=430, fill=INK, weight="bold")
    para(s, 200, YB + 65, wrap("reads the expected wait (above) and the workers' record (left)", 10, 226), size=10, lh=13, right=430, fill=MUTED)
    s.line(524, L1 + H, 524, YB, BLUE, 1.4); arrow_h(s, 524, 732, YB, BLUE, width=1.4, size=6)   # the GPU's own match -> decision 2
    fit(s, 532, YB + 13, "tokens already on the GPU", 10, right=730, fill=BLUE)
    arrow_v(s, 682, L1 + H + 2, L2 - 2, GREEN, width=1.8, size=6)                                  # the lookup asks the worker (the user, 10-23)
    fit(s, 532, YB + 27, "the hit's keys to check", 10, right=676, fill=GREEN)
    arrow_v(s, 740, L2 - 2, L1 + 38, GREEN, width=1.8, size=6)                                     # the workers' record -> decision 2
    fit(s, 748, YB - 4, "the record: the hit's split,", 10, right=975, fill=GREEN)
    fit(s, 748, YB + 10, "the tiers' rates, the wait", 10, right=975, fill=GREEN)
    fit(s, 762, YB + 36, "decision 2, at admission:", 11, right=975, fill=INK, weight="bold")
    fit(s, 762, YB + 50, "load what is left, or recompute?", 11, right=975, fill=INK, weight="bold")
    para(s, 762, YB + 65, wrap("reads p (above), the GPU's match (left), the workers' record (below)", 10, 212), size=10, lh=13, right=975, fill=MUTED)
    arrow_v(s, 985, L1 + H + 2, L2 - 2, GREEN, width=1.8, size=6)                                  # decision 2 -> the cut
    fit(s, 993, L2 - 46, "the cut: the tokens to load", 10, right=1160, fill=GREEN, weight="bold")
    arrow_v(s, 1150, L2 - 2, L1 + H + 2, INK, width=1.8, size=6)                                   # prefill -> the first token
    # lane 2: the GPU workers with LMCache
    boxes2 = (("preload, during the wait", ("the hit's SSD chunks into CPU memory;", "the GPU is untouched"), 52, 318, AMBER),
              ("check the cache", ("chunks per tier; the tiers' rates; the finished-load wait;", "the preloads queued: one record per worker, in shared memory"), 436, 790, GREEN),
              ("load the chosen part", ("LMCache's own partial load:", "exactly the cut, nothing more"), 802, 990, GREEN),
              ("recompute + prefill", ("the tokens not loaded", "at the batch's price"), 1064, 1236, BLUE))
    for name, sub, x0, x1, c in boxes2:
        rrect(s, x0, L2, x1 - x0, H2, _blend(c, 0.10), stroke=c, sw=1.5, rx=8)
        centered(s, (x0 + x1) / 2, L2 + 19, name, 12, x0 + 4, x1 - 4, fill=INK, weight="bold")
        centered(s, (x0 + x1) / 2, L2 + 35, sub[0], 9, x0 + 4, x1 - 4, fill=MUTED)
        centered(s, (x0 + x1) / 2, L2 + 48, sub[1], 9, x0 + 4, x1 - 4, fill=MUTED)
    arrow_h(s, 990, 1064, L2 + H2 / 2, INK, width=1.8, size=6)
    # the colours, named (the user, 10-23: "what orange blue gray green color symbolize here?")
    for k, (c, txt) in enumerate(((AMBER, "decision 1 and the wait: the preload"), (BLUE, "the GPU's own path: vLLM's steps, the recompute"),
                                  (GREEN, "decision 2 and the cache: the workers' record, the load"), (SLATE, "a step with nothing to decide"))):
        x = 40 + k * 300
        rrect(s, x, L2 + H2 + 18, 11, 11, _blend(c, 0.35), stroke=c, sw=1.2, rx=2)
        fit(s, x + 17, L2 + H2 + 28, txt, 9, right=x + 296, fill=MUTED)
    # what each box is, one line each, as on the 10-09 slide
    y0 = L2 + H2 + 58                                                                              # 10-23: below the legend line
    label(s, 40, y0, "ON THE SCHEDULER'S LANE", MUTED, size=9, right=600)
    para(s, 40, y0 + 18, wrap("arrival: the request reaches the engine; decision 1 reads the expected wait and the workers' record and may start the hit's "
                              "load. waiting queue: waits for GPU memory, seconds under load (slide §1). next in line, GPU prefix match: vLLM's own block "
                              "hashes, the tokens already on the GPU. lookup: LMCache's index on the worker answers which chunks are cached (its cost: slide §2). "
                              "decision 2: prices the three cuts from p and the tiers' state (slide §2). joins the running queue: the chosen part loads, "
                              "the rest is prefilled, the first token follows.", 12, 580), size=12, lh=18, right=620)
    label(s, 660, y0, "ON THE GPU WORKERS' LANE", MUTED, size=9, right=1240)
    para(s, 660, y0 + 18, wrap("check the cache: as LMCache's index answers the lookup, the worker publishes the hit's chunks per tier, each tier's "
                               "measured rate (bytes per second over its recent reads), the finished-load wait (how long completed loads waited in the "
                               "drive's queue) and the preloads it still has queued: one record per worker in shared memory, read once per decision, "
                               "stale after 60 s. preload: the SSD chunks move into CPU memory while the request waits. load the chosen part: LMCache's "
                               "own partial load, exactly the cut. recompute + prefill: the tokens not loaded, at the batch's price.", 12, 580), size=12, lh=18, right=1240)
    takeaway(s, "Both decisions run in the scheduler on measured data: the queues it sees, the GPU's own match, and the workers' record of the tiers.")
    write(s, out)


def fig_34(out):
    s = Svg("Slide §34: the two decisions in words -- for each: what it reads, what yes/no or load/recompute does, where it runs and what it "
            "costs, what is banked and what runs this week; then why two moments and one rule, why they cannot conflict, why a gate at "
            "arrival at all; the flow is slide §33")
    shead(s, 34, "The two decisions in words: inputs, place, cost; why two moments, one rule",
          "The companion to slide §33 (the flow). Decision 1 at arrival, decision 2 at admission; both in the scheduler process, from the same measured state.")
    for (title, lines, c), x0, x1, n in ((DEC1, 40, 620, "decision 1, at arrival"), (DEC2, 660, 1240, "decision 2, at admission")):
        y0 = 108
        card(s, x0, y0, x1 - x0, 250, c, tint=0.06)
        fit(s, x0 + 18, y0 + 22, n.upper(), 11, right=x1 - 12, fill=c, weight="bold")
        fit(s, x0 + 18, y0 + 44, title, 13, right=x1 - 12, fill=INK, weight="bold")
        y = y0 + 66
        for t in lines:
            ls = wrap(_resolve(t), 11, x1 - x0 - 36)
            para(s, x0 + 18, y, ls, size=11, lh=15, right=x1 - 12)
            y += 15 * len(ls) + 4
    for k, (name, text, c) in enumerate(TWO_CARDS):
        x0 = 40 + k * 404
        card(s, x0, 376, 392, 196, c, tint=0.06)
        fit(s, x0 + 18, 400, name, 13, right=x0 + 380, fill=INK, weight="bold")
        para(s, x0 + 18, 420, wrap(_resolve(text), 11, 360), size=11, lh=15, right=x0 + 384)
    takeaway(s, "Both moments ask one question from the same measured state; the first is cheap and reversible, the second is final and checks it.")
    write(s, out)


# ====================================================================== 35: what is new, and the experiment that shows it (10-21, the user)
# "we need a slide that list our technical novelty and we should show experiments that they work" -> three parts, prose, no table.
NEW_PARTS = (("The rule reads the state at the hit and decides per hit whether to load or recompute, so it follows the drive and the GPU when they change.",   # 10-30 (the user): "use the drive and GPU heading"
              "At every hit the rule reads two things: how fast the drive is delivering right now, measured on the loads that just finished, and what "
              "a token costs to recompute right now, measured on the batch the GPU is serving. It prices the three choices (load nothing, load the CPU "
              "part, load all that is cached) and takes the cheapest. The model's name is not an input: a model matters only through how many bytes its "
              "KV cache puts on the drive, which is why the same two GPUs load for one model and recompute for another. Because the drive's rate is read "
              "again at every hit, a change in the drive, such as another job writing to it, changes the rule's choice with it; the one cost is the probe "
              "reads that keep the rate current when no loads are running. Tested across states, three models at four loads against LMCache's two fixed "
              "policies (slides §31, §25) with the decision's own cost counted (slide §2), and through a change, another job writing to the SSD (slide §27).", BLUE),
             ("The rule loads a request's cache while the request waits in the queue, and only where loading pays.",   # 10-27 (the user): "can we rephrase it to make more clear?"
              "Under load a request waits seconds in the queue before the GPU admits it. If the rule starts the hit's SSD read the moment the request "
              "arrives, the read runs during that wait: whatever has reached CPU memory by admission costs the request nothing more, and only the part "
              "still missing adds to its time to first token. How much of the read is done by admission depends on two things: how many bytes the model's "
              "KV cache needs per token (a longer read leaves more undone) and how busy the drive is (many waiting requests reading at once slow each other). So "
              "the rule starts the read only when the expected wait and the drive's measured rate say it will pay; otherwise nothing is read before admission. "
              "Tested on three models: how much of the load is done during the wait (slide §26), the preload as the rule's own choice and the timing choice (slide §39), "
              "and how the gain grows with the wait (slide §47).", AMBER))   # 10-29 (the read-through): slide 19 named


def fig_35(out):
    s = Svg("Slide §35: what is new -- one rule in two parts (10-23: parts 1 and 2 merged), stated as theory with the slides that test it (no result before its slide; the user, "
            "10-23); the experiments behind each: the rule reads the state at the hit (T167 / T177 / T183, T175, the decision "
            "cost); it follows a changing state (T168 / T178); it uses the wait only where loading pays (T165 / T169 / T179, T181, T185 / T186)")
    shead(s, 35, "What is new: one rule, in two parts",
          "Under each part: what the rule does and why, and the slides that test it. The results come with those slides, not before.")
    y = 118
    for k, (claim, evidence, c) in enumerate(NEW_PARTS):
        ev = wrap(_resolve(evidence), 14, 1140)
        h = 58 + 23 * len(ev)
        card(s, 40, y, 1200, h, c, tint=0.05)
        fit(s, 62, y + 32, f"{k + 1}.  " + claim, 15, right=1228, fill=INK, weight="bold")   # 10-30: 15 px (was 17), the part 1 heading longer
        para(s, 62, y + 60, ev, size=14, lh=23, right=1228)
        y += h + 18
    takeaway(s, "One rule, measured in-run: it reads the state at the hit, follows the state when it changes, and uses the wait where that state says loading pays.")
    write(s, out)


# ====================================================================== 36-38: one slide per part of what is new, before its experiments (10-21, the user)
PART_FOLLOWS = {36: (0, [44, 4, 30, 32, 31, 25, 2, 27]), 38: (1, [1, 26, 39, 47])}   # 10-26: + 47          # 10-23 (the user): parts 1 and 2 merged; 37 retired
PART_TITLES = ("Part 1: the rule reads the state at the hit, decides per hit, and follows it",
               "Part 2: load the cache while the request waits, where loading pays")
PART_TAKEAWAYS = ("The rule prices each hit from measured state; the slides that follow show its inputs, its result on three models, and how it follows a change.",
                  "Whatever loads during the wait no longer adds to the first token; the slides that follow measure how much on three models, and where it pays.")


def _part_visual_1(s, x0, y0):
    """Three measured inputs -> the rule prices three cuts -> the cheaper path; what it chose on each model."""
    from fig_0903 import arrow_h
    ins = (("the drive's rate", "from the loads that just finished", AMBER), ("the recompute price", "from the batch's own steps", BLUE),
           ("the hit's chunks per tier", "CPU memory, the SSD", GREEN))
    for k, (name, sub, c) in enumerate(ins):
        y = y0 + k * 60
        rrect(s, x0, y, 236, 48, _blend(c, 0.10), stroke=c, sw=1.5, rx=8)
        fit(s, x0 + 12, y + 20, name, 12, right=x0 + 228, fill=INK, weight="bold")
        fit(s, x0 + 12, y + 38, sub, 10, right=x0 + 228, fill=MUTED)
        s.line(x0 + 238, y + 24, x0 + 270, y + 24, c, 1.6)
    s.line(x0 + 270, y0 + 24, x0 + 270, y0 + 144, INK, 1.6)
    arrow_h(s, x0 + 270, x0 + 318, y0 + 84, INK, width=1.6, size=6)
    P.diamond(s, x0 + 336, y0 + 84, GREEN, r=16)
    fit(s, x0 + 322, y0 + 118, "price three cuts", 9, left=x0 + 276, right=x0 + 368, anchor="middle", fill=GREEN, weight="bold")
    s.line(x0 + 352, y0 + 84, x0 + 372, y0 + 84, INK, 1.6); s.line(x0 + 372, y0 + 44, x0 + 372, y0 + 124, INK, 1.6)
    for yy, name, sub, c in ((y0 + 44, "load", "the cached part, at the drive's measured rate", RED), (y0 + 124, "recompute", "at the batch's price per token", BLUE)):
        arrow_h(s, x0 + 372, x0 + 390, yy, c, width=1.6, size=6)
        rrect(s, x0 + 392, yy - 20, 300, 40, _blend(c, 0.10), stroke=c, sw=1.5, rx=8)
        fit(s, x0 + 404, yy - 3, name, 12, right=x0 + 684, fill=INK, weight="bold")
        fit(s, x0 + 404, yy + 13, sub, 10, right=x0 + 684, fill=MUTED)
    fit(s, x0 + 392, y0 + 166, "the cheaper path per hit: no fixed threshold, no model name", 10, right=x0 + 700, fill=MUTED)
    label(s, x0 + 720, y0 + 6, "THE STATE, AND WHAT THE RULE CHOOSES", MUTED, size=9, right=x0 + 1100)
    for k, (state, what, c, where) in enumerate((("load costs more than recompute", "recompute", BLUE, "a heavy KV per token, or a slow or crowded drive"),
                                                 ("load costs a fraction of recompute", "load", RED, "a light KV per token on a quiet drive"),
                                                 ("load costs about what recompute costs", "near tie", SLATE, "either path; little is at stake in the choice"),
                                                 ("the drive's rate drops mid-run", "it follows", GREEN, "another job writes; re-read at every hit"))):
        y = y0 + 26 + k * 40
        rrect(s, x0 + 720, y, 330, 36, _blend(c, 0.08), stroke=c, sw=1.2, rx=6)
        fit(s, x0 + 730, y + 16, state, 11, right=x0 + 975, fill=INK)
        fit(s, x0 + 730, y + 30, where, 9, right=x0 + 975, fill=MUTED)
        fit(s, x0 + 1040, y + 23, what, 11, left=x0 + 978, anchor="end", fill=c, weight="bold")
    fit(s, x0 + 720, y0 + 200, "The model is never an input: only its KV bytes reach the rule.", 10, right=x0 + 1100, fill=MUTED)
    fit(s, x0 + 720, y0 + 214, _resolve("Which model lands where: slides §4 to §31; the change: slide §27."), 10, right=x0 + 1100, fill=MUTED)


def _part_visual_3(s, x0, y0):
    """Three rows on one time axis (the user, 10-23): the request; ours, with the read started at arrival; LMCache as shipped, with
    the read started at admission. Then what decides how much of the read the wait hides."""
    XL, XA, XP = x0 + 230, x0 + 620, 60
    for x, name, c in ((XL, "arrival", SLATE), (XA, "admission", BLUE)):
        s.line(x, y0, x, y0 + 126, c, 1.2)
        fit(s, x + 4, y0 + 9, name, 9, right=x + 120, fill=c, weight="bold")
    # the first row is the timeline every policy shares; the three policies below differ only after arrival (10-23, the user)
    rows = (("the request", ((XL, XA, AMBER, "waiting in the queue: seconds under load (W_q), the same under every policy"),), None),
            ("never-load: recompute after the wait", ((XA, XA + 340, BLUE, "recompute the cached part and prefill the rest"),), XA + 340),
            ("as shipped: read from admission", ((XA, XA + 240, RED, "the whole read, after the wait"), (XA + 240, XA + 240 + XP, BLUE, "prefill")), XA + 240 + XP),
            ("ours: read from arrival", ((XL, XA, GREEN, "the hit's SSD read, started by decision 1: in the wait, no cost to this request"),
                                        (XA, XA + 90, RED, "what is left"), (XA + 90, XA + 90 + XP, BLUE, "prefill")), XA + 90 + XP))   # 10-23 (the user): ours last
    for k, (name, bars_, xf) in enumerate(rows):
        y = y0 + 14 + k * 28
        fit(s, x0, y + 14, name, 10, right=XL - 8, fill=INK, weight="bold" if k == 3 else None)
        for a, b, c, txt in bars_:
            rrect(s, a, y, b - a, 20, _blend(c, 0.18), stroke=c, sw=1.2, rx=4)
            fit(s, (a + b) / 2, y + 14, txt, 9, left=a + 3, right=b - 3, anchor="middle", fill=INK)
        if xf is not None:
            P.diamond(s, xf + 9, y + 10, GREEN, r=6)
            fit(s, xf + 19, y + 14, "first token", 9, right=xf + 100, fill=GREEN, weight="bold")
    fit(s, x0, y0 + 138, "Where loading pays the first tokens come in this order: ours, as shipped, never-load. The gap between ours and as shipped is the part of the load done during the wait; decision 2 prices only what is left (red).",
        10, right=x0 + 1200, fill=MUTED)
    # 10-30 (the user: "still not clear, what this figure wants to show?" -> "yes, redraw it that way"): three reads started at
    # arrival on the timeline's own axis, the arrival and admission lines carried down; green is done before admission (free), red is
    # still on the SSD at admission (paid). Was (10-23): one bar per read, its share done in the wait, and a sentence why.
    label(s, x0, y0 + 160, "THREE READS STARTED AT ARRIVAL: GREEN IS DONE BEFORE ADMISSION (FREE), RED IS STILL ON THE SSD AT ADMISSION (PAID)",
          MUTED, size=9, right=x0 + 1200)
    for x in (XL, XA):
        s.dashed(x, y0 + 164, x, y0 + 238, _blend(BLUE if x == XA else SLATE, 0.6), 1.0)
    reads = (("a small hit, a quiet drive", ((XL, XL + 150, GREEN, "the read: done before admission"),), "no SSD read left: only the fast copy to the GPU", GREEN),   # 10-30 (the user): was "nothing left to pay"
             ("a large hit (heavy KV per token)", ((XL, XA, GREEN, "done during the wait"), (XA, XA + 170, RED, "the rest: read at admission")), "decision 1 does not start it", RED),   # 10-30 (the user): was "the request waits for it"
             ("the small hit, a busy drive", ((XL, XA, GREEN, "the same read, slowed by other reads or another job's writes"),
                                              (XA, XA + 430, RED, "most of it still on the SSD at admission")), "the request waits", RED))
    for i, (name, segs, after, ac) in enumerate(reads):
        y = y0 + 170 + i * 24
        fit(s, x0, y + 13, name, 10, right=XL - 8, fill=INK, weight="bold")
        for a, b, c, txt in segs:
            rrect(s, a, y, b - a, 17, _blend(c, 0.18), stroke=c, sw=1.2, rx=4)
            fit(s, (a + b) / 2, y + 12, txt, 9, left=a + 3, right=b - 3, anchor="middle", fill=INK)
        xe = segs[-1][1] + 8
        fit(s, xe, y + 13, after, 9, right=(XA - 6) if xe < XA else x0 + 1200, fill=ac, weight="bold")
    fit(s, x0, y0 + 260, "Decision 1 starts the read at arrival only when the whole read is predicted to finish before admission, as in the first row; "
        "otherwise the hit is left to admission, where decision 2 prices it.", 10, right=x0 + 1200, fill=INK)


PART_VISUALS = (_part_visual_1, _part_visual_3)
VISUAL_H = (250, 286)                                                             # 10-30: part 2's three reads drawn on the time axis need 36 px more


def _fig_part(n, out):
    k, ids = PART_FOLLOWS[n]
    claim, evidence, c = NEW_PARTS[k]
    s = Svg(f"Slide §{n}: part {k + 1} of 2 of what is new (slide §35): the claim, its evidence, a small flow of the idea, and the experiment "
            "slides that follow it; the experiment slides are unchanged")
    shead(s, n, PART_TITLES[k], f"Part {k + 1} of 2 of what is new (slide §35). The slides that follow are its experiments.")
    ev = wrap(_resolve(evidence), 13, 1140)
    h = 62 + 21 * len(ev)
    card(s, 40, 112, 1200, h, c, tint=0.05)
    fit(s, 62, 140, claim, 15, right=1228, fill=INK, weight="bold")   # 10-30: 15 px (was 16), as slide 2's
    para(s, 62, 166, ev, size=13, lh=21, right=1228)
    y = 112 + h + 30
    PART_VISUALS[k](s, 40, y)
    yl = y + VISUAL_H[k]
    label(s, 40, yl, "THE SLIDES THAT FOLLOW", MUTED, size=9, right=400)
    from fig_0903 import _adv
    x, yy = 40, yl + 20
    for i in ids:
        txt = f"{POS[i]}  {SLIDES[i][1]}"
        w = _adv(txt, 11)
        if x + w > 1240:                                                           # 10-22: part 1 lists seven slides -- a second line
            x, yy = 40, yy + 18
        fit(s, x, yy, txt, 11, right=1240, fill=INK)
        x += w + 28
    takeaway(s, PART_TAKEAWAYS[k])
    write(s, out)


def fig_36(out):
    _fig_part(36, out)


def fig_38(out):
    _fig_part(38, out)


# ====================================================================== 39: the wait, used by the rule -- T185 and T186 (10-22, the user)
# 10-24 13:19: T187's column (the timing choice re-priced at the rate a promotion completes, whole hits only) and its verdict line
# 10-30 (the user: "maybe just show rule preload and timing as it's shown on slide 21?" -> "cool, let's make two slides consistent then"):
# the rule alone, the plain preload, the gated timing choice (T193's gate on T187's fit, as first registered: the last 20), as slide 21;
# the earlier versions of the timing choice (the reads' rate, T186; end to end, T187) move into each row's lines and the card. Was:
# + TIMING where it fits / + TIMING end to end / gated / PRELOADED. The "--" cells are T207's (Qwen2.5) and T208's (Llama-3, up to 8).
WAIT_USED_ROWS = (("Llama-2-7B", "busy", "10.93", "7.64", "8.44", "7.84",                              # 11-01: as shipped (slide 14's sessions); T186's rule and preload; T193's gated mean
                   "plain preload +0.80 s vs the rule alone; the timing choice before its gate +0.32 to +1.40 s",
                   "gated: -0.05/+0.30 s vs the rule (1) INCONCLUSIVE; 0.81/0.81 of its preloads finish (2) CONFIRMS",
                   "gated on the last 8: -0.01/-0.12 s vs the rule, CONFIRMS"),                                # 10-28 16:26: T202
                  ("Qwen2.5-7B", "busy", "3.72", "3.73", "3.69", "3.70",                                # 11-01: as shipped (its own sessions); T185's halves; 10-31: T207's gated mean
                   "plain preload REFUTES, as expected: -0.04/-0.04 s vs the rule; little to gain",
                   "the timing choice before its gate: a tie, +0.02/+0.00 s vs the preload",
                   "gated: -0.07/-0.05 s vs the rule (1) CONFIRMS; 1.00/1.00 of its preloads finish (2) CONFIRMS"),   # 10-31: T207
                  ("Llama-3-8B", "busy", "4.57", "4.68", "4.07", "4.29",                                # 11-01: as shipped (its own sessions); T185's halves; 10-31: the gated mean at up to 8 (T208 n7, T209 p7)
                   "plain preload CONFIRMS both: -0.66/-0.56 s vs the rule",
                   "the timing choice before its gate: +0.02/-0.01 s, end to end +0.05/-0.04 s vs the preload",
                   "gated (CPU room 0.5): -0.53/-0.42 s vs the rule, 0.96/0.95 of its preloads finish (two clean runs)"),   # 10-31: T208 (T209 adds a second clean run)
                  ("Llama-3-8B", "another job on the SSD", "14.14", "6.59", "5.74", "6.30",            # 11-01: as shipped (slide 16's sessions); 10-26 17:15: T197, the whole run
                   "job writing: gated choice -0.01/-0.05 s vs the rule (1) CONFIRMS",
                   "quiet: -1.00/-0.08 s (2) INCONCLUSIVE; gated on the last 8: -0.90/-0.68 s, CONFIRMS",   # 10-28 16:26: T202
                   "beside, the plain preload: +0.03/-0.13 s job writing, -1.88/-1.40 s quiet"),
                  ("Llama-3-8B", "the Mooncake trace", "2.38", "2.40", "2.35", "2.39",                 # 11-01: as shipped (slide 14's sessions); 10-26 23:01: T198
                   "the trace: gated choice -0.00/-0.03 s vs the rule (1) CONFIRMS",
                   "plain preload -0.06/-0.05 s (2) REFUTES, as expected: the wait is 1.2 s",
                   "the gate refused 52/34 of the 133/134 hits it weighed"))
FILLED_1031["the_wait_used"] = {"decision 2 alone", "decision 1, every hit, no check", "decision 1, gated", "10.93", "3.72", "4.57", "14.14", "2.38", "LMCache as shipped loads every hit at admission: Qwen2.5's and Llama-3's busy rows from their own sessions, the other rows from slides 14's and 16's; hits in CPU memory at admission: 97 % and 100 %.", "3.70", "4.29", "gated: -0.07/-0.05 s vs the rule (1) CONFIRMS; 1.00/1.00 of its preloads finish (2) CONFIRMS", "gated (CPU room 0.5): -0.53/-0.42 s vs the rule, 0.96/0.95 of its preloads finish (two clean runs)", "The gated choice beside its own rule-alone arms: Llama-2 7.72, Qwen2.5 3.77, Llama-3 busy 4.77 s; another job, the trace: the rows' own runs. The gate counts the last 20."}   # 10-31 (the user: "fill them now"; "highlight with green")
WAIT_USED_CARDS = (("What the plain preload tests", "The preload as the rule's own choice where loading pays (Llama-3, Qwen2.5): the rule + the preload at arrival beside "
                    "the rule alone, never-load and as shipped, in one session. Bars: preload - rule < -300 ms in both sessions; preload - the better fixed "
                    "policy < -300 ms. Expected: Llama-3 CONFIRMS (0.77 s a request with every hit preloaded), Qwen2.5 REFUTES (0.09 s to gain). Both held: 0.61 s gained on Llama-3, 0.04 s on Qwen2.5.", GREEN),
                   ("What the timing choice tests", "The timing choice: start a hit's preload only where the measured wait and the drive's rate say it will finish. "
                    "First priced at the reads' rate (bars: within +300 ms of the better of the rule alone and the plain preload; a preloaded share below "
                    "0.25 on Llama-2 and above 0.60 on Llama-3): Llama-3 CONFIRMS, Llama-2 REFUTES as expected, Qwen2.5 a tie. "
                    "Re-priced at the rate a promotion completes: Llama-3 CONFIRMS both (0.97 of started preloads finish), Llama-2 REFUTES "
                    "both (+1.4 s; 0.31-0.37 finish), as a promotion running nearly alone (2.9-7.7 GB/s with the page cache) never said no. "
                    "Then gated on measured outcomes: 0.81 finish, 0.13 s behind the rule alone (one run of two within the bar); deciding from the last 8, "
                    "within it in both runs.", AMBER),
                   ("Why it is one rule", "The timing choice reads the same state as the admission decision: the drive's rate, the queue, the bytes, with no model name in it. "
                    "What it did not read until now is the CPU tier it pins: on Llama-2 at longer waits it said yes and lost (slide §47). Slide §33 shows the two moments; slide §34 the words; "
                    "slide §26 how much is done during the wait when every hit is preloaded. With another job writing to the SSD (Llama-3) the gated choice costs "
                    "nothing while it writes; deciding from its last 8 preloads instead of 20 it takes the quiet-drive gain in both runs. Under the "
                    "Mooncake trace (Llama-3) the wait is 1.2 s: the gated choice cost nothing and the plain preload gained 0.05 s, as registered -- a "
                    "short wait leaves little time to load in.", BLUE))


WU_PITCH = 46                                                                 # 10-25: three verdict lines on the Llama-2 row (T193)


def fig_39(out):
    s = Svg("Slide §39: the wait, used by the rule -- the preload as the rule's own choice (T185, Llama-3 and Qwen2.5) and the timing choice "
            "(T186, three models): per model the mean time to first token with the rule alone, with the preload at arrival, with the timing "
            "choice, and the share of hits the timing choice preloads; the registered bars; the cells fill as the tasks bank")
    shead(s, 39, "The wait, used: the plain preload and the timing choice",
          "LMCache as shipped, the rule alone, the plain preload, the gated timing choice; Llama-3 also with another job and under the trace. Two runs each, s.")   # 10-30: as slide §47; 11-01: as shipped
    label(s, 180, 100, "MEAN TIME TO FIRST TOKEN, SECONDS", MUTED, size=10, right=662); s.line(180, 106, 660, 106, GRID, 1.2)
    mark = len(s.parts); new_legend(s, 820, 100, 1240)                                  # 10-25: the new results' highlight
    cols = ((40, 176, "MODEL", ""), (180, 294, "AS SHIPPED", "LMCache"), (298, 394, "RULE", "decision 2 alone"), (398, 558, "+ PRELOAD", "decision 1, every hit, no check"),
            (562, 662, "+ TIMING", "decision 1, gated"), (666, 1240, "VERDICTS (REGISTERED)", ""))   # 11-01 (the user): the decisions' numbers in the labels   # 10-30 (the user): slide §47's columns; 11-01: + LMCache as shipped
    y_end = 164 + (len(WAIT_USED_ROWS) - 1) * WU_PITCH + 33
    two_row_header(s, cols, y_end)
    for x in (174, 664):
        s.line(x, 92, x, y_end, GRID, 2.4)
    for i, (model, load, ship, z, pp, gated, verdict, verdict2, verdict3) in enumerate(WAIT_USED_ROWS):
        y = 164 + i * WU_PITCH
        if load != "busy":                                                               # 10-26: T197's and T198's rows, every cell new
            new_band(s, mark, 40, 1240, y - 16, y + 33)
        elif gated != "--" and gated not in FILLED_1031.get("the_wait_used", ()):       # 10-25: T193's cell and lines, banked since Saturday (10-31's fills: green)
            new_band(s, mark, 560, 664, y - 16, y + 33); new_band(s, mark, 664, 1240, y + 2, y + 31)
        fit(s, 40, y, model, 14, right=176, fill=INK, weight="bold")
        if load != "busy":
            fit(s, 40, y + 14, load, 10, right=176, fill=MUTED)
        for x, val, r in ((180, ship, 294), (298, z, 394), (398, pp, 558), (562, gated, 662)):
            fit(s, x, y, val, 15, right=r, fill=MUTED if val == "--" else INK, weight=None if val == "--" else "bold")   # measured cells in ink
        for k, line in enumerate((verdict, verdict2, verdict3)):
            if line:
                fit(s, 670, y + 13 * k, line, 10, right=1240, fill=MUTED if line.endswith("not yet measured") else INK)
        s.line(40, y + 33, 1240, y + 33, GRID, 0.8)
    dy = y_end - 292                                                                 # 10-26: the rows below the table move with T197's and T198's rows
    ct = 361 + dy; ch = min(236, 654 - ct)                                           # the cards end clear of the takeaway's rule
    fit(s, 40, 312 + dy, "LMCache as shipped loads every hit at admission: Qwen2.5's and Llama-3's busy rows from their own sessions, the other rows from slides 14's and 16's; hits in CPU memory at admission: 97 % and 100 %.", 11, right=1240, fill=MUTED)   # 11-01: was the controls beside slide 14's (now the as-shipped column)
    fit(s, 40, 328 + dy, "The gated choice beside its own rule-alone arms: Llama-2 7.72, Qwen2.5 3.77, Llama-3 busy 4.77 s; another job, the trace: the rows' own runs. The gate counts the last 20.", 11, right=1240, fill=MUTED)   # 10-30; 10-31: T207's and T208's own rule arms
    # 10-23 (the user: "move slide 19 to appendix"): its one number the main deck keeps, the reason the timing choice exists
    fit(s, 40, 344 + dy, _resolve("On Llama-2 an unfinished preload costs more than none (845.9 against 595.6 us per hit token, appendix §28); a finished, pinned one starves the stores; a waits check did not stop it (slide §47)."), 11, right=1240, fill=MUTED)   # 11-01
    for k, (name, text, c) in enumerate(WAIT_USED_CARDS):
        x0 = 40 + k * 404
        lines = wrap(_resolve(text), 10, 360)
        assert 46 + (len(lines) - 1) * 14 + 4 <= ch, (name, len(lines), ch)          # the card's text stays inside the card
        card(s, x0, ct, 392, ch, c, tint=0.06)
        fit(s, x0 + 18, ct + 24, name, 14, right=x0 + 380, fill=INK, weight="bold")
        para(s, x0 + 18, ct + 46, lines, size=10, lh=14, right=x0 + 384)
    takeaway(s, _resolve("The preload pays on Llama-3 and loses on Llama-2; the timing choice keeps the gain, avoids the loss here, loses with it at longer waits (slide §47)."))   # 11-01: T211 (the user: "ok to 1 and 2")   # 11-01 (the user: "we must show some benefit of using it")   # 10-29 (the read-through): Qwen2.5 is where loading pays (slide 12), so not "where it does not"
    write(s, out)


# ====================================================================== 47: the gain follows the wait (T196, Llama-3 at three loads)
# 10-26 11:57 (results/notes/t196_result_2026-10-26.md): the user, offered three runs to make part 2 stronger: "All three". Each cell
# the mean of two runs; the wait is the rule-alone arms' mean queue wait (vLLM's histogram); up to 8 is T185's busy load.
# 11-01 (the user): LMCache as shipped beside (up to 8: its own sessions; 16 and 32: not run), and ONE up-to-32 row -- T199's, whose timing
# choice has the plain preload's CPU room like the up-to-8 and up-to-16 rows (T196's quarter-room run stays in the card)
GAIN_ROWS = (("up to 8", "Llama-3-8B", "2.82", "4.57", "4.68", "4.07", "0.61", "4.29", "0.48", "CONFIRMS: the preload; the timing choice -0.53 / -0.42 s (two clean runs)"),   # 10-31: T208's timing (n7's own pair; T209 adds a run)
             ("up to 16", "Llama-3-8B", "9.62", "12.09", "11.49", "9.75", "1.74", "9.92", "1.86", "CONFIRMS: -2.00 / -1.49 s the preload; -1.64 / -2.08 s the timing choice"),   # 10-31: T208
             ("up to 32", "Llama-3-8B", "23.26", "26.26", "25.08", "21.91", "3.16", "22.01", "3.07", "CONFIRMS: -3.65 / -2.48 s the timing choice; +0.11 / +0.09 s vs the preload"),   # 10-27 03:29: T199
             ('up to 16', 'Llama-2-7B', '16.75', '29.54', '19.33', '23.42', '-4.09', '22.68', '-3.35', 'REFUTES: +2.68 / +4.02 s the timing choice; the preload +3.92 / +4.26 s'),   # 11-01 22:xx: T211 banked (the user: "add t211 results into slide 21 please"; "ok to 1 and 2")
             ('up to 16', 'Llama-2 + room', '16.80', '--', '19.39', 'n/a', 'n/a', '21.85', '-2.46', 'REFUTES: +2.40 / +2.53 s vs the rule; the store path waited 83 / 99 times'),   # 11-02: T212 (the user: "ok build it"; "the result of t212 must be in slides 20 or 21?" -> here): the CPU-room check beside its own rule-alone run
             ('up to 32', 'Llama-2-7B', '39.86', '64.50', '42.48', '49.38', '-6.90', '51.09', '-8.62', 'REFUTES: +8.46 / +8.78 s the timing choice; the preload +6.90 s (two-run means)'))   # 11-01: T211; its up-to-32 preload arm was not run (the gated choice preloaded 0.91 of its hits there)
FILLED_1031.setdefault('the_model_with_the_window', set()).add(_resolve('the read left after the wait; inside W_q it costs this request nothing; W_q = 0 at light load'))   # 11-01 (the user): green on every change
FILLED_1031.setdefault('part_2', set()).add(_resolve("the hit's SSD read, started by decision 1: in the wait, no cost to this request"))   # 11-01 (the user): green on every change
FILLED_1031.setdefault('the_window_measured', set()).add(_resolve('A fifth of a Llama-2 load done during the wait, half on Qwen2.5, three quarters on Llama-3: it pays only where the preloads leave the tiers room.'))   # 11-01 (the user): green on every change
FILLED_1031.setdefault('the_wait_used', set()).add(_resolve('The preload pays on Llama-3 and loses on Llama-2; the timing choice keeps the gain, avoids the loss here, loses with it at longer waits (slide §47).'))   # 11-01 (the user): green on every change
FILLED_1031.setdefault('the_wait_used', set()).add(_resolve('Why the timing choice: on Llama-2 an unfinished preload costs more than none (845.9 against 595.6 us per hit token, appendix §28); a finished one, pinned, starves the stores (slide §47).'))   # 11-01 (the user): green on every change
FILLED_1031.setdefault("the_wait_used", set()).add(_resolve(next(c[1] for c in WAIT_USED_CARDS if c[0] == "Why it is one rule")))   # 11-01: reworded
FILLED_1031.setdefault("next_steps_and_questions", set()).add(_resolve(next(c[1] for c in CLOSE_CARDS if c[0] == "Where we stand")))   # 11-01: reworded
FILLED_1031.setdefault('the_gain_follows_the_wait', set()).add(_resolve('Llama-2 + room'))   # 11-02: T212 (the user): green on every change
FILLED_1031.setdefault('the_gain_follows_the_wait', set()).add(_resolve('16.80'))   # 11-02: T212 (the user): green on every change
FILLED_1031.setdefault('the_gain_follows_the_wait', set()).add(_resolve('19.39'))   # 11-02: T212 (the user): green on every change
FILLED_1031.setdefault('the_gain_follows_the_wait', set()).add(_resolve('21.85'))   # 11-02: T212 (the user): green on every change
FILLED_1031.setdefault('the_gain_follows_the_wait', set()).add(_resolve('-2.46'))   # 11-02: T212 (the user): green on every change
FILLED_1031.setdefault('the_gain_follows_the_wait', set()).add(_resolve('REFUTES: +2.40 / +2.53 s vs the rule; the store path waited 83 / 99 times'))   # 11-02: T212 (the user): green on every change
FILLED_1031.setdefault('the_gain_follows_the_wait', set()).add(_resolve("Llama-2 + room: the timing choice with one more line, no preload within 30 s of LMCache's store path waiting for room in the CPU tier; beside its own rule-alone run."))   # 11-02: T212 (the user): green on every change
FILLED_1031.setdefault('the_wait_used', set()).add(_resolve('On Llama-2 an unfinished preload costs more than none (845.9 against 595.6 us per hit token, appendix §28); a finished, pinned one starves the stores; a waits check did not stop it (slide §47).'))   # 11-02: T212 (the user): green on every change
FILLED_1031.setdefault("the_gain_follows_the_wait", set()).add('12.09')   # 11-02: T210
FILLED_1031.setdefault("the_gain_follows_the_wait", set()).add('26.26')   # 11-02: T210
FILLED_1031["the_gain_follows_the_wait"] = {'16.75', '19.33', '23.42', '-4.09', '22.68', '-3.35', 'REFUTES: +2.68 / +4.02 s the timing choice; the preload +3.92 / +4.26 s', '39.86', '42.48', '51.09', '-8.62', 'REFUTES: +8.46 / +8.78 s the timing choice; the preload +6.90 s (two-run means)', 'The longer the wait, the more of the load is done in it: on Llama-3 the gain grows from 0.61 to 3.16 s as the wait grows; on Llama-2 it loses.', 'Bars, both runs: on Llama-3 the preload beats the rule alone by over 300 ms at 16 and 32, the timing choice at 8, 16 and 32; on Llama-2 both lose (the preload at 32 by 6.9 s; the choice preloaded 0.91).', "Two GPUs, B = 4, 1,000 requests per run, our copy; up to 8 is slide 20's busy load; the wait: the rule-alone runs' mean queue time. Gain = the rule alone minus the arm, in its runs; a loss is red.", "decision 2 alone", "decision 1, every hit, no check", "decision 1, gated", "4.57", "4.29", "0.48", "9.92", "1.86", "CONFIRMS: the preload; the timing choice -0.53 / -0.42 s (two clean runs)", "CONFIRMS: -2.00 / -1.49 s the preload; -1.64 / -2.08 s the timing choice", "Llama-3-8B on two GPUs, B = 4, 1,000 requests per run, our copy; the wait: the rule-alone runs' mean queue time. Gain = the rule alone minus the arm, in the runs that measured it.", "Bars, both runs: the preload beats the rule alone by more than 300 ms at 16 and 32, so does the timing choice at 8, 16 and 32; the gain at 32 exceeds 16."}   # 10-31 (the user)
FILLED_1031.setdefault("the_gain_follows_the_wait", set()).add('REFUTES: +8.46 / +8.78 s the timing choice; the preload +6.90 s (two-run means)')   # 11-02: T213, the preload at 32 ran (after the assignment, or it is wiped)
FILLED_1031.setdefault("the_gain_follows_the_wait", set()).add('29.54')   # 11-02: T213 (after the assignment, or it is wiped)
FILLED_1031.setdefault("the_gain_follows_the_wait", set()).add('64.50')   # 11-02: T213 (after the assignment, or it is wiped)
FILLED_1031.setdefault("the_gain_follows_the_wait", set()).add('49.38')   # 11-02: T213 (after the assignment, or it is wiped)
FILLED_1031.setdefault("the_gain_follows_the_wait", set()).add('-6.90')   # 11-02: T213 (after the assignment, or it is wiped)
FILLED_1031.setdefault("the_gain_follows_the_wait", set()).add('n/a')   # 11-02: T213 (after the assignment, or it is wiped)
FILLED_1031.setdefault("the_gain_follows_the_wait", set()).add('12.09')   # 11-02: T213 (after the assignment, or it is wiped)
FILLED_1031.setdefault("the_gain_follows_the_wait", set()).add('26.26')   # 11-02: T213 (after the assignment, or it is wiped)
FILLED_1031.setdefault("the_gain_follows_the_wait", set()).add('Llama-2 + room')   # 11-02: T213 (after the assignment, or it is wiped)
FILLED_1031.setdefault("the_gain_follows_the_wait", set()).add('16.80')   # 11-02: T213 (after the assignment, or it is wiped)
FILLED_1031.setdefault("the_gain_follows_the_wait", set()).add('19.39')   # 11-02: T213 (after the assignment, or it is wiped)
FILLED_1031.setdefault("the_gain_follows_the_wait", set()).add('21.85')   # 11-02: T213 (after the assignment, or it is wiped)
FILLED_1031.setdefault("the_gain_follows_the_wait", set()).add('-2.46')   # 11-02: T213 (after the assignment, or it is wiped)
FILLED_1031.setdefault("the_gain_follows_the_wait", set()).add('REFUTES: +2.40 / +2.53 s vs the rule; the store path waited 83 / 99 times')   # 11-02: T213 (after the assignment, or it is wiped)
FILLED_1031.setdefault("the_gain_follows_the_wait", set()).add("Llama-2 + room: the timing choice with one more line, no preload within 30 s of LMCache's store path waiting for room in the CPU tier; beside its own rule-alone run.")   # 11-02: T213 (after the assignment, or it is wiped)
GAIN_CARDS = (("How much the wait covers", "At up to 8 offered, three quarters of a hit's load is done during the wait (2.8 s; slide §26). At up to 16 and "
               "32 it is longer than any load: a preload started at arrival finishes before admission, and 73-77 % of the preloaded requests "
               "were admitted with the whole hit already in CPU memory.", GREEN),
              ("Why the gain keeps growing", "LMCache's load at admission blocks the engine, so a load moved into the wait also frees engine "
               "time for the requests behind it: the queue drains faster, and at up to 32 the gain (3.16 s) is more than a single hit's load. "
               "The gain grew from up to 16 to up to 32 in both runs (bar 4, CONFIRMS).", BLUE),
              ("Where the timing choice stands", "Where the wait is long it says yes: 99 % of the hits it weighed were preloaded and every "
               "started preload was done at admission. Given the plain preload's CPU room it took 3.07 of its 3.16 s at up to 32, within "
               "0.11 s in both runs (an earlier run with a quarter of that room took 1.58 of 2.56 s: 125-128 preloads found no room), "
               "1.86 of 1.74 s at up to 16 and 0.48 of 0.61 s at up to 8. On Llama-2 it says yes too and loses: it watches the drive and the preloads' "
               "finishing, not the CPU memory the pins take from the stores.", AMBER))   # 11-01: T211   # 11-01: one up-to-32 row


def fig_47(out):
    s = Svg("Slide §47: the gain follows the wait -- the plain preload and the gated timing choice on Llama-3 at up to 8 (T185), 16 and 32 "
            "(T196) requests offered: the mean wait before admission, the mean TTFT with the rule alone, with the preload, with the timing "
            "choice, the gains, the registered verdicts")
    shead(s, 47, "The gain follows the wait: the preload at longer waits on two models",   # 11-01 (the user): T211's Llama-2 rows
          "The longer requests wait in the queue, the more of each load is done before admission. Every cell the mean of two runs, seconds.")
    for x, r, name in ((182, 768, "MEAN TIME TO FIRST TOKEN, SECONDS"),):
        label(s, x, 100, name, MUTED, size=10, right=r); s.line(x, 106, r - 2, 106, GRID, 1.2)
    mark = len(s.parts); new_legend(s, 780, 100, 1240)
    cols = ((40, 122, "LOAD", "requests offered"), (126, 178, "WAIT", "mean, s"), (182, 296, "AS SHIPPED", "LMCache"), (300, 384, "RULE", "decision 2 alone"),
            (388, 548, "+ PRELOAD", "decision 1, every hit, no check"), (552, 608, "GAIN", ""), (612, 708, "+ TIMING", "decision 1, gated"), (712, 768, "GAIN", ""),
            (772, 1240, "VERDICT (REGISTERED)", "per request, both runs"))   # 11-01: + LMCache as shipped; the decisions' numbers in the labels
    y_end = 164 + (len(GAIN_ROWS) - 1) * 34 + 16
    two_row_header(s, cols, y_end)
    for x in (124, 180, 770):
        s.line(x, 92, x, y_end, GRID, 2.4)
    for i, (load, sub, w, ship, z, pv, g, o, go, verdict) in enumerate(GAIN_ROWS):
        y = 164 + i * 34
        if load != "up to 8" and sub == "Llama-3-8B":                                     # 10-26: T196's rows, new
            new_band(s, mark, 40, 1240, y - 18, y + 16)
        fit(s, 40, y, load, 14, right=122, fill=INK, weight="bold"); fit(s, 40, y + 13, sub, 10, right=122, fill=MUTED)
        for x, v, r, c, wgt in ((126, w, 178, INK, None), (182, ship, 296, INK, None), (300, z, 384, INK, None), (388, pv, 548, INK, None),
                                (552, g, 608, GREEN, "bold"), (612, o, 708, INK, None), (712, go, 768, GREEN, "bold")):
            if c is GREEN and v.startswith("-"):
                c = RED                                                                       # 11-01: a loss (T211, Llama-2) is red
            fit(s, x, y, v, 15, right=r, fill=MUTED if v in ("--", "n/a") else c, weight=None if v in ("--", "n/a") else wgt)   # 11-02: n/a, the room row has no preload arm
        fit(s, 772, y, verdict, 11 if not verdict.startswith("running") else 10, right=1240, fill=MUTED if verdict.startswith("running") else INK, weight="bold")
        s.line(40, y + 16, 1240, y + 16, GRID, 0.8)
    fit(s, 40, y_end + 24, "Two GPUs, B = 4, 1,000 requests per run, our copy; up to 8 is slide §39's busy load; the wait: the rule-alone runs' mean queue time. Gain = the rule alone minus the arm, in its runs; a loss is red.", 11, right=1240, fill=INK)   # 11-01
    fit(s, 40, y_end + 40, "Bars, both runs: on Llama-3 the preload beats the rule alone by over 300 ms at 16 and 32, the timing choice at 8, 16 and 32; on Llama-2 both lose (the preload at 32 by 6.9 s; the choice preloaded 0.91).", 11, right=1240, fill=MUTED)
    fit(s, 40, y_end + 56, "Llama-2 + room: the timing choice with one more line, no preload within 30 s of LMCache's store path waiting for room in the CPU tier; beside its own rule-alone run.", 11, right=1240, fill=MUTED)   # 11-02: T212
    for k, (name, text, c) in enumerate(GAIN_CARDS):
        x0 = 40 + k * 404
        card(s, x0, y_end + 72, 392, 212, c, tint=0.06)   # 11-02: a sixth row and a third footnote line: the cards 8 px lower, 8 px shorter
        fit(s, x0 + 18, y_end + 96, name, 14, right=x0 + 380, fill=INK, weight="bold")
        para(s, x0 + 18, y_end + 118, wrap(_resolve(text), 11, 360), size=11, lh=16, right=x0 + 384)
    takeaway(s, "The longer the wait, the more of the load is done in it: on Llama-3 the gain grows from 0.61 to 3.16 s as the wait grows; on Llama-2 it loses.")   # 11-01: T199's up-to-32 row; T211's Llama-2 rows (<= 150 chars)
    write(s, out)


# ====================================================================== 40: the problem with current systems (10-22, the user)
PROBLEMS = (("Load or recompute is decided once, but which is faster keeps changing",   # 10-27 (the user): "what answer? not clear statement"
             "LMCache as shipped loads every hit. Its own paper says the loading delay \"may even surpass the prefill delay\" and that loading "
             "\"should be adaptive\"; it measures the crossover (at 32 Gbps loading pays only above 256K tokens of context) and ships one static knob, a "
             "token count, no adaptive rule (its code gained an empty slot for one on 10-14, a release candidate that serves every lookup). Mooncake "
             "(FAST'25) prices load-or-recompute from estimates fitted offline, over DRAM, not from the drive at "
             "the hit; MTDS classifies hits from nominal bandwidth; a HotStorage'26 policy splits restore and recompute, in simulation only. None "
             "reads the drive's state at the hit. Yet which of the two is faster is not fixed in time: "
             "an SSD's read rate drops when another job writes to it or when many loads queue on it, and recomputing takes longer when the GPU is "
             "busy with more requests at once (a larger batch), each within minutes. A policy chosen for a quiet drive keeps loading after loads have become slower than recomputing; one "
             "chosen for a busy drive keeps recomputing after the drive is quiet again. Today's systems set the policy once, per model or per "
             "installation, or from estimates fitted offline, and never re-read the drive while they run.", RED),
            ("The wait is left unused, or used without asking whether it pays",
             "Under load a request waits seconds before admission, time in which its hit could be loaded. Mooncake, and LMCache by default, leave "
             "it unused; LMCache's opt-in eager prefetch starts every hit's read when the request is queued, with no check that it finishes. SGLang "
             "HiCache starts the prefetch but stops it on a fixed timer (its default) or at admission (best_effort), without reading the drive; PEEK "
             "and SAE-Cache prefetch on the GPU only. TempoKV (Samsung, Sep 2026) times the staging from the expected wait and a measured staging "
             "rate, to save memory, and always loads. None decides whether the read pays at all, against recomputing, so where it does not, the "
             "preloads only crowd the drive.", BLUE))   # 10-27 sweep (the user: "ok")


def fig_40(out):
    s = Svg("Slide §40: the problem -- a hit in a lower tier can be loaded or recomputed and which is faster moves with the drive and the "
            "batch; today's systems decide it once (LMCache as shipped loads every hit with one static knob; Mooncake prices from offline "
            "estimates over DRAM; MTDS from nominal bandwidth), cannot follow a drive whose state changes (a second writer flips the better "
            "policy), and leave the wait before admission unused, start every preload unasked (LMCache's opt-in eager prefetch), cut it short by a "
            "fixed timer (SGLang HiCache) or time it only to save memory (TempoKV); what is missing: one rule that "
            "reads the drive and the batch at the hit, in-run, follows them, and uses the wait only where it pays")
    shead(s, 40, "The problem: load or recompute a cached hit? Today's systems decide it once",
          "When is it faster to recompute a cached prefix than to load it? Should one be loaded while its request waits? Today's systems decide both once.")
    for k, (name, text, c) in enumerate(PROBLEMS):
        x0 = 40 + k * 608                                                              # 10-23 (the user): two problems, one per question
        card(s, x0, 112, 592, 356, c, tint=0.06)
        fit(s, x0 + 18, 138, f"{k + 1}.  " + name, 13, right=x0 + 580, fill=INK, weight="bold")
        para(s, x0 + 18, 162, wrap(_resolve(text), 11, 560), size=11, lh=16, right=x0 + 584)
    rrect(s, 40, 486, 1200, 100, _blend(GREEN, 0.08), stroke=GREEN, sw=1.5, rx=8)
    fit(s, 58, 512, "WHAT IS MISSING, AND WHAT THE NEXT SLIDES ADD", 12, right=1222, fill=INK, weight="bold")
    para(s, 58, 536, wrap(_resolve("One rule that measures, at each hit, how fast the drive is reading and how long recomputing takes on the GPU right now, decides per hit with no fixed threshold and no "
                                   "model name, follows the drive when it changes, and uses the wait before admission only where the measured state says it pays. "
                                   "Slide §35 names the two parts; slide §33 shows where and when the rule decides; slide §12 the model."), 12, 1160),
         size=12, lh=18, right=1222)
    takeaway(s, "Today's systems decide load or recompute once; which is faster moves with the drive and the batch. The next slide: the rule that reads both.")
    write(s, out)


# ====================================================================== 41 / 42: the preface, 0a and 0b (10-22, the user: "present to people who never heard about it")
def _tokens(s, x, y, n, col, tint=0.12, pitch=38, w=30, h=26, text=None, size=9):
    """A row of n token squares (or KV slabs) from x; returns the x after the last one."""
    for k in range(n):
        xk = x + k * pitch
        rrect(s, xk, y, w, h, _blend(col, tint), stroke=col, sw=1.2, rx=5)
        if text:
            centered(s, xk + w / 2, y + h / 2 + 3, text, size, xk, xk + w, fill=INK, weight="bold")
    return x + (n - 1) * pitch + w


def fig_41(out):
    from fig_0903 import arrow_h
    s = Svg("Slide 0a: the words, first -- a request's life in an LLM server (it arrives, waits in the queue if the GPU is busy, the "
            "prefill reads the whole prompt at once and writes its KV cache and gives the first token, the decode gives one token per step "
            "reading that cache), the time to first token bracketed as the wait plus the prefill; the prefill as a picture: the prompt's "
            "tokens go through one pass on the GPU and out come one KV slab per token and the first token; what it costs, as schematic bars "
            "(GPU time growing with the prompt and with the GPU's load); decode for contrast, one token per step")
    shead(s, 41, "The words, first: a request's life, the prefill, and the time to first token",
          "For readers new to LLM serving. The prefill is the step this deck is about; the next slide has the KV cache and the hit.")
    # ---- 1. one request, left to right
    label(s, 40, 112, "ONE REQUEST, FROM ARRIVAL TO ITS LAST TOKEN", MUTED, size=10, right=700); s.line(40, 118, 1240, 118, GRID, 1.2)
    Y, H = 134, 50
    boxes = (("the prompt arrives", 40, 196, SLATE, "a question, a document, a chat so far, cut into tokens (word pieces)"),
             ("waits in the queue", 228, 392, AMBER, "only while the GPU is busy with other requests"),
             ("PREFILL", 424, 700, BLUE, "reads the whole prompt at once; writes its KV cache; gives the first token"),
             ("DECODE", 732, 1040, GREEN, "one token per step until the answer ends; each step reads the KV cache"),
             ("the answer is done", 1072, 1240, SLATE, "its KV cache is kept, if there is room, for the next request that starts the same way"))
    for name, x0, x1, c, sub in boxes:
        rrect(s, x0, Y, x1 - x0, H, _blend(c, 0.10), stroke=c, sw=1.5, rx=8)
        centered(s, (x0 + x1) / 2, Y + 30, name, 13, x0 + 4, x1 - 4, fill=INK, weight="bold")
        para(s, x0 + 2, Y + H + 18, wrap(sub, 10, x1 - x0 - 4), size=10, lh=13, right=x1, fill=MUTED)
    for (_, _, xa, _, _), (_, xb, _, _, _) in zip(boxes, boxes[1:]):
        arrow_h(s, xa + 3, xb - 3, Y + H / 2, MUTED, width=1.8, size=6)
    yb = 244                                                                        # the time to first token, bracketed under the band
    s.line(40, yb, 700, yb, INK, 1.6); s.line(40, yb - 6, 40, yb + 6, INK, 1.6); s.line(700, yb - 6, 700, yb + 6, INK, 1.6)
    fit(s, 40, yb + 20, "TIME TO FIRST TOKEN (TTFT)", 11, right=700, fill=INK, weight="bold")
    fit(s, 40, yb + 35, "= the wait + the prefill. The number every result in this deck reports.", 10, right=700, fill=INK, weight="bold")
    # ---- 2. the prefill, as a picture
    label(s, 40, 298, "THE PREFILL, AS A PICTURE: ONE PASS OVER THE WHOLE PROMPT", MUTED, size=10, right=1240); s.line(40, 304, 1240, 304, GRID, 1.2)
    xe = _tokens(s, 40, 322, 8, SLATE)
    fit(s, 40, 368, "IN: the prompt, every token", 10, right=380, fill=MUTED)
    arrow_h(s, xe + 8, 396, 335, INK, width=2, size=7)
    rrect(s, 400, 312, 300, 46, _blend(BLUE, 0.10), stroke=BLUE, sw=1.5, rx=8)
    centered(s, 550, 331, "PREFILL: one pass on the GPU", 12, 404, 696, fill=INK, weight="bold")
    centered(s, 550, 348, "all the tokens read at once, together", 10, 404, 696, fill=MUTED)
    arrow_h(s, 704, 740, 335, INK, width=2, size=7)
    xe = _tokens(s, 744, 324, 8, BLUE, tint=0.16, h=22, text="K V")
    fit(s, 744, 368, "OUT: the KV cache, one slab per token", 10, right=1050, fill=MUTED)
    fit(s, xe + 12, 341, "+", 18, right=xe + 40, fill=INK, weight="bold")
    rrect(s, xe + 42, 322, 30, 26, _blend(GREEN, 0.25), stroke=GREEN, sw=1.5, rx=5)
    fit(s, xe + 80, 332, "the first token", 11, right=1240, fill=INK, weight="bold"); fit(s, xe + 80, 346, "of the answer", 10, right=1240, fill=MUTED)
    # what it costs: schematic bars
    label(s, 40, 398, "WHAT IT COSTS: GPU TIME, GROWING WITH THE PROMPT AND THE GPU'S LOAD (SCHEMATIC)", MUTED, size=10, right=1240); s.line(40, 404, 1240, 404, GRID, 1.2)
    for i, (name, w, c) in enumerate((("a short prompt, the GPU otherwise idle", 140, SLATE), ("a long prompt, the GPU otherwise idle", 440, BLUE),
                                      ("the same long prompt, the GPU busy with other requests", 640, RED))):
        y = 418 + i * 24
        fit(s, 40, y + 13, name, 10, right=350, fill=MUTED)
        s.rect(360, y, w, 16, _blend(c, 0.45))
        s.line(360, 414, 360, 490, GRID, 1)
    fit(s, 360, 503, "The bars are schematic: the recompute price is measured on each model in the slides that follow. It is the time the rule prices as \"recompute\".", 10, right=1240, fill=INK)
    # ---- 3. decode, for contrast
    label(s, 40, 528, "DECODE, FOR CONTRAST: ONE TOKEN PER STEP, EACH STEP READING THE KV CACHE", MUTED, size=10, right=1240); s.line(40, 534, 1240, 534, GRID, 1.2)
    rrect(s, 40, 548, 200, 50, _blend(BLUE, 0.10), stroke=BLUE, sw=1.5, rx=8)
    centered(s, 140, 569, "the KV cache", 12, 44, 236, fill=INK, weight="bold"); centered(s, 140, 585, "grows by one slab per step", 10, 44, 236, fill=MUTED)
    xs = (290, 520, 750, 980)
    for k, x in enumerate(xs):
        rrect(s, x, 548, 150, 50, _blend(GREEN, 0.10), stroke=GREEN, sw=1.5, rx=8)
        centered(s, x + 75, 569, ("a step", "a step", "a step", "the last step")[k], 12, x + 4, x + 146, fill=INK, weight="bold")
        centered(s, x + 75, 585, ("one token", "one token", "one token", "the answer ends")[k], 10, x + 4, x + 146, fill=MUTED)
    arrow_h(s, 244, 286, 573, MUTED, width=1.8, size=6)
    for xa, xb in zip(xs, xs[1:]):
        arrow_h(s, xa + 154, xb - 4, 573, MUTED, width=1.8, size=6)
    fit(s, 40, 622, "Each step reads the whole KV cache instead of the prompt, which is why the cache is kept at all; the time between steps is not a claim in this deck.", 10, right=1240, fill=MUTED)
    takeaway(s, "One pass over the whole prompt: the prefill's GPU time grows with the prompt and the GPU's load, and it is where the TTFT goes.")
    write(s, out)


def fig_42(out):
    from fig_0903 import arrow_h
    s = Svg("Slide 0b: the words, second -- the KV cache (keys and values for every token read, large: 512 / 128 / 57 KB per token on the "
            "three models, and reusable), where it can live (GPU memory, CPU memory, the SSD: fastest and smallest to biggest and slowest); "
            "a hit as a picture: a new request whose first tokens the server has read before (their KV cache exists on a tier) and whose "
            "last tokens are new; the load lane (copy the cached part's KV cache back, prefill the new tokens only) and the recompute lane "
            "(prefill the whole prompt again), each with its cost; neither is always faster")
    shead(s, 42, "The words, second: the KV cache, where it lives, and what a hit is",
          "What the prefill leaves behind, the three tiers it can live on, and the two ways to serve a hit: the choice this deck is about.")
    # ---- 1. the KV cache, and where it can live
    label(s, 40, 112, "THE KV CACHE: WHAT THE PREFILL LEAVES BEHIND", MUTED, size=10, right=600); s.line(40, 118, 640, 118, GRID, 1.2)
    label(s, 660, 112, "WHERE IT CAN LIVE", MUTED, size=10, right=1240); s.line(660, 118, 1240, 118, GRID, 1.2)
    _tokens(s, 40, 134, 6, SLATE)
    _tokens(s, 40, 168, 6, BLUE, tint=0.16, h=22, text="K V")
    fit(s, 40, 208, "prompt tokens", 10, right=270, fill=MUTED); fit(s, 40, 222, "their KV cache, per layer", 10, right=270, fill=MUTED)
    para(s, 290, 142, wrap("For every token it has read, the model keeps keys and values on every layer, so later tokens can look back "
                           "at it. That store is the KV cache. It is large: Llama-2-7B keeps 512 KB per token, Llama-3-8B 128 KB, Qwen2.5-7B "
                           "57 KB, so a long prompt's cache runs to gigabytes. And it is reusable: the same text again needs the same cache.",
                           11, 340), size=11, lh=15, right=640)
    tiers = (("GPU memory", 660, 840, GREEN, "fastest, smallest: the model's working space"),
             ("CPU memory", 866, 1046, AMBER, "bigger, slower: across the PCIe bus"),
             ("SSD", 1072, 1240, RED, "biggest, slowest: the drive"))
    for name, x0, x1, c, sub in tiers:
        rrect(s, x0, 134, x1 - x0, 46, _blend(c, 0.10), stroke=c, sw=1.5, rx=8)
        centered(s, (x0 + x1) / 2, 162, name, 13, x0 + 4, x1 - 4, fill=INK, weight="bold")
        para(s, x0 + 2, 198, wrap(sub, 10, x1 - x0 - 4), size=10, lh=13, right=x1, fill=MUTED)
    for (_, _, xa, _, _), (_, xb, _, _, _) in zip(tiers, tiers[1:]):
        arrow_h(s, xa + 3, xb - 3, 157, MUTED, width=1.8, size=6)
    fit(s, 660, 230, "A cache is copied outward to make room on the GPU; vLLM keeps the GPU tier, LMCache the CPU and SSD tiers.", 10, right=1240, fill=MUTED)
    # ---- 2. a hit, as a picture
    label(s, 40, 266, "A HIT, AS A PICTURE: THE SAME TEXT AGAIN, THEN SOMETHING NEW", MUTED, size=10, right=1240); s.line(40, 272, 1240, 272, GRID, 1.2)
    xe = _tokens(s, 40, 288, 7, BLUE, tint=0.16, pitch=44, w=36, h=30)
    _tokens(s, xe + 10, 288, 3, AMBER, tint=0.18, pitch=44, w=36, h=30)
    fit(s, 40, 338, "a new request's prompt", 10, right=400, fill=MUTED)
    rrect(s, 540, 292, 14, 14, _blend(BLUE, 0.16), stroke=BLUE, sw=1.2, rx=3)
    fit(s, 562, 303, "seen before (the same system prompt or document, the earlier turns of a chat): the KV cache of these tokens exists on a tier", 10, right=1240, fill=INK)
    rrect(s, 540, 312, 14, 14, _blend(AMBER, 0.18), stroke=AMBER, sw=1.2, rx=3)
    fit(s, 562, 323, "new: never read before; these need a prefill whatever happens", 10, right=1240, fill=INK)
    lanes = (("LOAD", BLUE, 368, (("copy the seen part's KV cache back onto the GPU, from its tier", 130, 560), ("prefill the new tokens only", 596, 820)),
              "costs the copy: the tier's speed, and how busy that tier is right now (other loads, another job writing to the drive)"),
             ("RECOMPUTE", RED, 454, (("prefill the whole prompt again: the seen part and the new tokens, as if nothing were saved", 130, 820),),
              "costs GPU time: the prompt's length, and how busy the GPU is right now (the batch it already serves)"))
    for name, c, y, steps, cost in lanes:
        fit(s, 40, y + 34, name, 13, right=126, fill=c, weight="bold")
        for text, x0, x1 in steps:
            rrect(s, x0, y, x1 - x0, 58, _blend(c, 0.10), stroke=c, sw=1.5, rx=8)
            para(s, x0 + 12, y + 26, wrap(text, 11, x1 - x0 - 24), size=11, lh=15, right=x1 - 4)
        for (_, _, xa), (_, xb, _) in zip(steps, steps[1:]):
            arrow_h(s, xa + 3, xb - 3, y + 29, MUTED, width=1.8, size=6)
        arrow_h(s, steps[-1][2] + 3, 852, y + 29, MUTED, width=1.8, size=6)
        rrect(s, 856, y, 110, 58, _blend(GREEN, 0.18), stroke=GREEN, sw=1.5, rx=8)
        centered(s, 911, y + 33, "first token", 12, 858, 964, fill=INK, weight="bold")
        para(s, 990, y + 14, wrap(cost, 10, 246), size=10, lh=13, right=1240, fill=MUTED)
    # ---- 3. the choice
    s.line(40, 540, 1240, 540, GRID, 1.2)
    para(s, 40, 562, wrap(_resolve("Neither lane is always the faster one: the copy depends on the tier and its load, the recompute on the GPU and its load, "
                                   "and both change from minute to minute. If the seen part is still in GPU memory there is nothing to copy; the choice "
                                   "is real when it sits in CPU memory or on the SSD. Which lane is faster, for this hit, right now, is what the deck "
                                   "is about: slide \u00a740 states the problem, slide \u00a735 what we add."), 11, 1200), size=11, lh=16, right=1240)
    takeaway(s, "A hit lets the server skip a prefill: load the saved KV cache, or recompute it. Which is faster, and when, is what the deck measures.")
    write(s, out)


# ====================================================================== 43: the experiment setup, before part 1 (10-22, the user: "check slide 7 from ... 10092026.pptx")
SETUP_CARDS = (("HARDWARE", SLATE, ("two RTX 3090 GPUs, 24 GB each, PCIe gen4 x8, no NVLink",
                                    "CPU memory as the second tier: 24 GB per GPU rank",
                                    "the SSD tier: a Crucial P5 Plus, 1 TB, a consumer NVMe",
                                    "an A100 40 GB pod, used once to check the GPU side; its drive tier cannot move there (no local disk)")),
               ("SOFTWARE", BLUE, ("vLLM 0.27.1 with LMCache 0.5.4: CPU memory and the SSD as tiers; our corrected copy in every arm",
                                   "the rule runs inside vLLM's scheduler: at each hit it reads the GPU batch's recompute price and the tiers' measured rates and waits, and decides per hit",
                                   "compared against LMCache's two fixed policies: never-load (its threshold at the context) and always-load (as shipped)")),
               ("MODELS", GREEN, ("Llama-2-7B on both GPUs: 512 KB of KV per token",
                                  "Llama-3-8B on the same two GPUs: 128 KB (grouped-query attention)",
                                  "Qwen2.5-7B on one GPU: 57 KB",
                                  "the same prompts, re-tokenized per model")),
               ("WORKLOAD", AMBER, ("cached hits of 3,328 and 6,656 tokens; a coin, or the rule, decides each",
                                    "four loads: idle (one in flight, 15 s apart), light (one in flight, 8 s apart), busy (bursts up to 8), overloaded (bursts up to 32); the GPU batch is 4 throughout",
                                    "1,000 requests per arm; the Mooncake conversation trace, 1,500 requests at its own arrivals, as the open-loop check",
                                    "another job writing to the SSD in two phases of an arm, for the runs where the drive's state changes")))
SETUP_JUDGED = ("Every comparison runs in two sessions, forward and reverse order, and its bar is registered before the run; the verdict is "
                "CONFIRMS, REFUTES or INCONCLUSIVE. Every arm is banked with its code and environment. On the shared-drive runs (slide §27) the page cache is kept evicted, so an SSD "
                "load reads the device. The metric is the mean time to first token per request, in seconds on the slides.")


def fig_43(out):
    s = Svg("Slide \u00a743: the experiment setup, before the results -- hardware (two RTX 3090s, CPU memory as the second tier, a "
            "consumer NVMe as the SSD tier, an A100 pod for the GPU side), software (vLLM with LMCache as tiers, our corrected copy, the "
            "rule inside vLLM's scheduler against LMCache's two fixed policies), the three models with their KV per token, the workload "
            "(the hits, the four loads, the requests per arm, the trace, the other job on the SSD), and how a result is judged")
    shead(s, 43, "Experiment setup: two GPUs, one SSD, three models, four loads",
          "What every result in this deck was measured on, and how a result is judged.")
    for k, (name, c, lines) in enumerate(SETUP_CARDS):
        x0, y0 = 40 + (k % 2) * 608, 104 + (k // 2) * 226
        card(s, x0, y0, 592, 212, c, tint=0.05)
        label(s, x0 + 20, y0 + 24, name, c, size=11, right=x0 + 580)
        y = y0 + 48
        for line in lines:
            wrapped = wrap(line, 12, 540)
            s.circle(x0 + 24, y - 4, 2.6, c)
            para(s, x0 + 34, y, wrapped, size=12, lh=16, right=x0 + 584)
            y += 16 * len(wrapped) + 6
    label(s, 40, 572, "HOW A RESULT IS JUDGED", MUTED, size=10, right=400); s.line(40, 578, 1240, 578, GRID, 1.2)
    para(s, 40, 598, wrap(SETUP_JUDGED, 12, 1200), size=12, lh=17, right=1240)
    takeaway(s, "Three models, four loads, one drive shared with another job: every number that follows was measured here, under a bar set before the run.")
    write(s, out)


# ====================================================================== 44: the floors of the five terms, before the roofline (10-22, the user: "check slide 8 from ... 10092026.pptx")
# results/notes/roofline_2026-09-30.md (the ceilings measured 09-30, Llama-2's and Qwen2.5's floors), five_terms_estimates_2026-10-07.md
# (the GPU hit's two parts), t176_result_2026-10-19.md (Llama-3's floors), slide4_1_qwen_cells_2026-10-18.md (Qwen2.5's CPU and GPU-hit floors).
FLOOR_ROWS = (("recompute", "us per token", "144", "105.0 + 38.9",
               "14.70 GFLOP per token (the linear weights, two FLOPs each, plus attention over the hit) over the two GPUs' measured 70 TFLOPS each "
               "= 105.0 us; plus the tensor-parallel all-reduce, twice a layer over 32 layers, 8 KiB each, over the 13.47 GB/s link = 38.9 us",
               ("151.1", "112.2 + 38.9: 15.70 GFLOP per token"), ("196.0", "13.72 GFLOP per token; one GPU, no all-reduce")),
              ("SSD load", "us per token", "85.9", "",
               "524,288 B of KV per token (2 x 32 layers x 4,096 x 2 B) over the drive's measured sequential read, 6.11 GB/s",
               ("21.5", "131,072 B per token, a quarter"), ("9.4", "57,344 B per token, a ninth")),
              ("CPU load", "us per token", "19.5", "",
               "each GPU holds half the KV: 524,288 / 2 B per token over its own host-to-GPU link, 13.47 GB/s measured (15.75 peak)",
               ("4.87", "131,072 B over two links"), ("4.26", "57,344 B over one link")),
              ("GPU hit", "us per cached token", "6.68", "0.28 + 6.4",
               "the half on each GPU read from HBM at 936 GB/s = 0.28 us; plus the attention of the uncached tail over the cached tokens, "
               "4 x 4,096 x 32 layers = 524,288 FLOPs per pair of tokens, over the two GPUs = 6.4 us",
               ("6.47", "0.07 + 6.4: the same layers and hidden size"), ("0.06 + 9.8", "more layers over the hit")),
              ("decision", "ms per request", "none", "",
               "no formula: a round trip to LMCache's index plus the pricing of three cuts, on the host; no peak rate to divide by, so it is "
               "only measured, in ms per request",
               ("none", ""), ("none", "")))
FLOOR_CEILINGS = ("Ceilings measured on this box: GEMM 70 TFLOPS per GPU (vendor 71), HBM 936 GB/s, pinned host-to-GPU 13.47 GB/s per link "
                  "(gen4 x8: 15.75), the SSD's sequential read 6.11 GB/s (vendor 6.6). These floors are the first column of the next three slides.")


def fig_44(out):
    s = Svg("Slide \u00a744: the floors of the five terms -- what each term costs on idle hardware and how it is computed: recompute from "
            "the FLOPs per token over the GPUs' measured rate plus the tensor-parallel all-reduce; the SSD and CPU loads from the KV bytes per "
            "token over the tier's measured rate; the GPU hit from the HBM read plus the tail's attention; the decision has no formula. "
            "Llama-2-7B worked out, Llama-3-8B's and Qwen2.5-7B's floors beside it; the ceilings measured on this box")
    shead(s, 44, "The floors: what each term costs on idle hardware, and how it is computed",
          "Loads: bytes per token over the tier's measured rate; recompute: FLOPs per token over the GPUs' rate. Llama-2 worked out.")
    cols = ((40, 166, "TERM", ""), (170, 276, "FLOOR", "Llama-2-7B"), (280, 846, "HOW IT IS COMPUTED", "Llama-2-7B, two GPUs: 524,288 B of KV per token, 14.70 GFLOP per token"),
            (850, 1040, "LLAMA-3-8B", "two GPUs"), (1044, 1240, "QWEN2.5-7B", "one GPU"))
    heights = (64, 46, 46, 64, 46)
    y_end = 160 + sum(heights) - 10
    two_row_header(s, cols, y_end)
    y = 160
    for (term, unit, floor, parts, how, l3, qw), h in zip(FLOOR_ROWS, heights):
        fit(s, 40, y, term, 13, right=166, fill=INK, weight="bold"); fit(s, 40, y + 15, unit, 10, right=166, fill=MUTED)
        fit(s, 170, y, floor, 14, right=276, fill=INK, weight="bold")
        if parts:
            fit(s, 170, y + 15, parts, 10, right=276, fill=MUTED)
        para(s, 280, y, wrap(how, 11, 556), size=11, lh=14, right=846)
        for x, (v, note), r in ((850, l3, 1040), (1044, qw, 1240)):
            fit(s, x, y, v, 14, right=r, fill=INK, weight="bold")
            if note:
                para(s, x, y + 15, wrap(note, 10, r - x - 4), size=10, lh=12, right=r, fill=MUTED)
        s.line(40, y + h - 20, 1240, y + h - 20, GRID, 0.6)
        y += h
    para(s, 40, y_end + 30, wrap(FLOOR_CEILINGS, 11, 1200), size=11, lh=16, right=1240)
    takeaway(s, "On idle hardware every way of loading is far below recomputing, on all three models; the next slides measure how far each term moves under load.")
    write(s, out)


# ====================================================================== 45 (A22): the two decisions, priced, as pictures (10-22, the user: "slide 10 is great")
TERM_COLORS = (("t_dec", SLATE), ("T_GPU", GREEN), ("T_CPU(cut)", AMBER), ("T_SSD(cut)", RED), ("T_rec(cut)", BLUE))
CUT_BARS = (("load nothing (cut = 0)", (24, 34, 0, 0, 560), ""),                          # schematic lengths, as on the 10-09 slide
            ("load the CPU part (cut = n_C)", (24, 34, 118, 0, 332), "smallest if nothing was started at arrival"),
            ("load all cached (cut = n_C + n_S)", (24, 34, 118, 382, 100), ""),
            ("the same hit, its read started at arrival", (24, 34, 178, 90, 100), "smallest now: chosen"))   # 10-22 (the user): T_SSD seen reused -- the wait moved
# part of the SSD read into CPU memory (T_CPU grows a little), what is left on the drive at admission is T_SSD seen, and the cut flips to loading all
ARRIVAL_BARS = (("the preload fits the wait: start it now", 560, (120, 300), True),
                ("it does not fit: do not start it", 300, (120, 380), False))


def _bar(s, x, y, parts, h=24):
    for w, (_, c) in zip(parts, TERM_COLORS):
        if w:
            s.rect(x, y, w, h, _blend(c, 0.55)); s.line(x, y, x, y + h, "#ffffff", 1)
            x += w
    return x


def fig_45(out):
    from fig_0903 import arrow_h
    s = Svg("Slide \u00a745 (A22): the two decisions, priced, as pictures -- decision 2 at admission: the time to first token for each of "
            "the three cuts (load nothing, load the CPU part, load all cached) as a stacked bar of the five terms, the smallest taken; "
            "decision 1 at arrival: the preload's expected time (the preloads queued ahead plus this hit's bytes over the drive's measured "
            "rate) against the expected wait (the queue's length over its drain rate), started only where it fits; both from the measured state")
    shead(s, 45, "The two decisions, priced: the three sums at admission, the fit at arrival",
          "Decision 2 as the 10-09 deck drew it: three cuts as sums of the five terms, the smallest taken. Decision 1 in the same picture.")
    # ---- decision 2, at admission
    label(s, 40, 100, "DECISION 2, AT ADMISSION: WHEN IS IT FASTER TO RECOMPUTE THAN TO LOAD? THE THREE CUTS PRICED", MUTED, size=10, right=1240); s.line(40, 106, 1240, 106, GRID, 1.2)
    fit(s, 40, 130, "TTFT(cut) = t_dec + T_GPU + T_CPU(cut) + T_SSD(cut) + T_rec(cut)", 14, right=1240, fill=INK, weight="bold")
    steps = (("decide", SLATE), ("match the GPU part", GREEN), ("load from CPU memory", AMBER), ("load from the SSD", RED), ("recompute the rest", BLUE))
    x = 40
    for k, (name, c) in enumerate(steps):
        w = 150 if k else 90
        rrect(s, x, 146, w, 30, _blend(c, 0.12), stroke=c, sw=1.2, rx=7)
        centered(s, x + w / 2, 165, name, 11, x + 4, x + w - 4, fill=INK)
        if k < len(steps) - 1:
            arrow_h(s, x + w + 4, x + w + 30, 161, MUTED, width=1.6, size=6)
        x += w + 34
    label(s, 40, 200, "THE THREE SUMS AT ONE MOMENT, AND THE SAME HIT WHEN DECISION 1 STARTED ITS READ (SCHEMATIC)", MUTED, size=9, right=1000)
    for k, (name, parts, marker) in enumerate(CUT_BARS):
        y = 212 + k * 34
        chosen = marker.startswith("smallest now")
        fit(s, 40, y + 16, name, 11, right=330, fill=INK, weight="bold" if chosen else None)
        x1 = _bar(s, 340, y, parts, h=22)
        if chosen:
            for (ax, ay, bx, by) in ((336, y - 4, x1 + 8, y - 4), (336, y + 26, x1 + 8, y + 26), (336, y - 4, 336, y + 26), (x1 + 8, y - 4, x1 + 8, y + 26)):
                s.line(ax, ay, bx, by, INK, 1.5)                                     # an outline, not a filled shape (the pptx builder has no "none" fill)
            xs = 340 + sum(parts[:3])                                                # the red part: T_SSD seen, what the wait left on the drive
            fit(s, xs, y + 34, "T_SSD seen: what the wait left on the drive", 9, right=xs + 300, fill=RED)
        if marker:
            fit(s, x1 + 16, y + 16, marker, 11, right=1240, fill=INK, weight="bold" if chosen else None)
    x = 340
    for name, c in TERM_COLORS:
        s.rect(x, 358, 14, 12, _blend(c, 0.55)); fit(s, x + 20, 369, name, 10, right=x + 150, fill=MUTED); x += 150
    fit(s, 40, 392, "Each term is priced from the state measured at that moment: the batch's recompute price, the tiers' rates and waits, the hit's chunks per tier; ties within 10 % load less.", 11, right=1240, fill=INK)
    # ---- decision 1, at arrival
    label(s, 40, 416, "DECISION 1, AT ARRIVAL: SHOULD A CACHED PREFIX BE LOADED WHILE ITS REQUEST WAITS?", MUTED, size=10, right=1240); s.line(40, 422, 1240, 422, GRID, 1.2)
    fit(s, 40, 444, "start if   (the preloads queued ahead  +  this hit's bytes / the drive's measured rate)   <   the expected wait  (the queue's length / its drain rate)", 13, right=1240, fill=INK, weight="bold")
    for k, (name, wait_w, (ahead, mine), fits) in enumerate(ARRIVAL_BARS):
        y = 458 + k * 56
        fit(s, 40, y + 17, name, 11, right=330, fill=INK, weight="bold" if fits else None)
        rrect(s, 340, y, wait_w, 20, _blend(SLATE, 0.10), stroke=SLATE, sw=1.2, rx=4)
        fit(s, 348, y + 14, "the expected wait", 10, right=340 + wait_w - 4, fill=MUTED)
        s.rect(340, y + 26, ahead, 20, _blend(AMBER, 0.55)); s.rect(340 + ahead, y + 26, mine, 20, _blend(RED, 0.55))
        fit(s, 348, y + 40, "queued ahead", 10, right=340 + ahead - 2, fill=INK); fit(s, 348 + ahead, y + 40, "this hit's read at the measured rate", 10, right=340 + ahead + mine - 2, fill=INK)
        s.line(340 + wait_w, y - 4, 340 + wait_w, y + 50, INK, 1.2)
        verdict = "yes: in CPU memory at admission" if fits else "no: decision 2 prices the whole hit"
        fit(s, 340 + max(wait_w, ahead + mine) + 16, y + 30, verdict, 10, right=1240, fill=GREEN if fits else RED, weight="bold")
    fit(s, 40, 584, "What the read has not finished by admission is T_SSD seen, the red part above: decision 2 prices only that, from the hit's chunks per tier at admission, never from a forecast.", 11, right=1240, fill=INK)
    fit(s, 40, 604, _resolve("Measured (slide \u00a726): of a Llama-2 load of 627 us per hit token, 494 are left at admission when the read started at arrival; on Qwen2.5 9 of 21; on Llama-3 25 of 93."), 11, right=1240, fill=INK)
    fit(s, 40, 626, "Both read the same measured state; the model never enters. Where loading pays, the preload is the rule's own choice (T185); the fit above is the timing choice (T186).", 11, right=1240, fill=MUTED)
    takeaway(s, "One rule, two moments: start a load at arrival only where it fits the wait; at admission price the three cuts, take the smallest.")
    write(s, out)


# ====================================================================== 46 (0c): the words, third -- the waiting queue (10-23, the user)
def fig_46(out):
    from fig_0903 import arrow_h
    s = Svg("Slide 0c: the words, third -- the waiting queue: where a request waits when the GPU's batch is full (arrivals, the queue "
            "in arrival order, admission when a slot frees, the batch of four); the expected wait as the queue's length over its drain "
            "rate; how long the wait is, measured (none at one in flight; seconds at the busy load, most of the time to first token "
            "when overloaded); and why it is a window: a hit's read started at arrival can finish inside it, so at admission the hit "
            "is in CPU memory -- unless many waiting requests' reads share one drive and slow each other")
    shead(s, 46, "The words, third: the waiting queue, and what the rule can do with it",
          "What a request does between arrival and admission, how long that is under load, and what the rule can do with the time.")
    # ---- 1. the queue, as a picture
    label(s, 40, 112, "THE QUEUE: WHERE A REQUEST WAITS WHEN THE GPU'S BATCH IS FULL", MUTED, size=10, right=900); s.line(40, 118, 1240, 118, GRID, 1.2)
    Y, H = 148, 36
    for k in range(2):                                                                # arriving
        rrect(s, 40 + k * 46, Y, 38, H, _blend(SLATE, 0.10), stroke=SLATE, sw=1.2, rx=6)
    fit(s, 40, Y + H + 18, "arriving", 10, right=160, fill=MUTED)
    arrow_h(s, 134, 176, Y + H / 2, MUTED, width=1.8, size=6)
    for k in range(5):                                                                # waiting, in arrival order
        x = 182 + k * 56
        c = AMBER if k == 4 else SLATE
        rrect(s, x, Y, 48, H, _blend(c, 0.14 if k == 4 else 0.08), stroke=c, sw=1.4, rx=6)
    fit(s, 182, Y + H + 18, "THE WAITING QUEUE, in arrival order", 10, right=470, fill=INK, weight="bold")
    fit(s, 406, Y + H + 32, "next in line", 9, right=470, fill=AMBER)
    arrow_h(s, 464, 520, Y + H / 2, MUTED, width=1.8, size=6)
    fit(s, 400, Y - 10, "admission: a slot frees", 9, right=524, fill=MUTED)
    rrect(s, 526, Y - 22, 300, H + 44, _blend(GREEN, 0.06), stroke=GREEN, sw=1.5, rx=10)
    fit(s, 538, Y - 6, "THE GPU: the batch, B = 4", 10, right=820, fill=INK, weight="bold")
    for k in range(4):
        x = 538 + k * 70
        rrect(s, x, Y + 2, 60, H - 4, _blend(GREEN, 0.16), stroke=GREEN, sw=1.2, rx=5)
        centered(s, x + 30, Y + 22, "running", 9, x, x + 60, fill=INK)
    fit(s, 538, Y + H + 32, "prefill or decode, one step for all four", 9, right=830, fill=MUTED)
    arrow_h(s, 830, 872, Y + H / 2, MUTED, width=1.8, size=6)
    fit(s, 878, Y + H / 2 + 4, "answers", 10, right=950, fill=MUTED)
    para(s, 960, Y - 4, wrap("The expected wait of a new request is the queue's length over its drain rate (requests admitted per second). Both are "
                             "read from the scheduler at arrival, so the wait can be known before it is paid.", 11, 276), size=11, lh=15, right=1240)
    # ---- 2. how long, measured
    label(s, 40, 256, "HOW LONG THE WAIT IS, BY LOAD", MUTED, size=10, right=600); s.line(40, 262, 1240, 262, GRID, 1.2)
    lines = (("idle and light: no wait", "one request in flight at a time; the queue is empty", SLATE),
             ("busy load: seconds", _resolve("more arrive than the batch finishes: the queue fills and a request waits seconds, a large part of its TTFT (measured on slide \u00a71)"), AMBER),
             ("overloaded: most of the TTFT", "the queue is long and the wait is nearly all of the time to first token; the load is what decides, not the model", RED))
    for k, (name, text, c) in enumerate(lines):
        y = 280 + k * 40
        rrect(s, 40, y, 330, 30, _blend(c, 0.10), stroke=c, sw=1.2, rx=7)
        centered(s, 205, y + 19, name, 11, 44, 366, fill=INK, weight="bold")
        fit(s, 386, y + 19, text, 11, right=1240, fill=INK)
    # ---- 3. why it is a window
    label(s, 40, 412, "SHOULD A CACHED PREFIX BE LOADED WHILE ITS REQUEST WAITS?", MUTED, size=10, right=900); s.line(40, 418, 1240, 418, GRID, 1.2)
    cases = (("yes: the read fits the wait", 560, 360, SLATE, GREEN, "done before admission: the hit is in CPU memory"),
             ("no: the wait is short, or the drive is crowded", 300, 420, SLATE, RED, "not done by admission: it only added load to the drive"))
    for k, (name, wait_w, read_w, cw, cv, verdict) in enumerate(cases):
        yw = 440 + k * 64
        fit(s, 40, yw + 15, name, 11, right=330, fill=INK, weight="bold")
        rrect(s, 340, yw, wait_w, 20, _blend(cw, 0.10), stroke=cw, sw=1.2, rx=4)
        fit(s, 348, yw + 14, "the expected wait", 10, right=340 + wait_w - 4, fill=MUTED)
        s.rect(340, yw + 26, read_w, 20, _blend(cv, 0.45))
        fit(s, 348, yw + 40, "the hit's SSD read at the drive's measured rate", 10, right=340 + read_w - 2, fill=INK)
        s.line(340 + wait_w, yw - 6, 340 + wait_w, yw + 52, INK, 1.2)
        fit(s, 340 + max(wait_w, read_w) + 14, yw + 32, verdict, 10, right=1240, fill=cv, weight="bold")
    fit(s, 346, 428, "arrival", 9, right=420, fill=INK)
    para(s, 40, 582, wrap(_resolve("The answer is yes when the expected wait is longer than the read and the drive keeps up, no otherwise: many waiting requests "
                                   "share one drive, and their reads slow each other, so how much of a load is done during the wait depends on the model's bytes per "
                                   "token and on the drive's load (measured on slide \u00a726)."), 11, 1200), size=11, lh=16, right=1240)
    para(s, 40, 632, wrap(_resolve("The rule answers it at arrival, from the expected wait and the drive's measured rate; at admission it decides what to do "
                                   "with what is left (slide \u00a733)."), 11, 1200), size=11, lh=16, right=1240)
    takeaway(s, "Under load a request waits seconds before admission; its cached prefix can be read in that time, when the read fits and the drive keeps up.")
    write(s, out)


# ====================================================================== 48, 49: the two decisions as pseudocode (10-29, the user, after the lab
# rehearsal: "two decision algorithm might be represented as pseudocode ... a separate slide for each ... as clear as possible ... before any
# experiment ... theoretical support but based on our experiments without mentioning any results or tasks"). Each step is the code as it runs
# (lmcache_hook/rlkv_prefetch.py, rlkv_sched_rule.py); the settings are settings, no measured number, no verdict.
KEYWORDS = ("if", "for", "return", "start", "else")


def _code(s, x, y, txt, size=13, fill=INK, right=1240):
    """One line of pseudocode in the deck's own face: its leading spaces become indentation (24 px a level), a line that opens with a
    keyword is bold. Returns the x where the line ends (fit()'s own estimate)."""
    from fig_0903 import _adv
    lead = len(txt) - len(txt.lstrip(" ")); txt = txt.lstrip(" ")
    x = x + 24 * (lead // 4)
    bold = txt.split()[:1] and txt.split()[0].rstrip(":") in KEYWORDS
    fit(s, x, y, txt, size, right=right, fill=fill, weight="bold" if bold else "normal")
    return x + _adv(txt, size, bool(bold))


# Algorithm 1 and 2: (code, comment) per line; a line's code is indented by its own spaces, "" = a blank line.
ALGO_1 = ("Decision 1, at arrival: start the hit's SSD read now, or leave it to admission?",   # 10-30 (the user): "or leave the drive alone sounds weird"
          "Taken once per request as it arrives, by the scheduler, from the measured state; a yes moves bytes between two tiers of our cache and nothing else.",
          ("Input:  request req at arrival; the scheduler's queue; the measured W_S, R_pre, B_q and outcomes",   # 10-31 (the user): one name per value
           "Output: a read of req's SSD chunks into CPU memory that runs while req waits -- or nothing"),
          (("if a GPU slot is free and no request waits ahead of req:", "req is admitted at once: no wait to use"),
           ("    return nothing", ""),
           ("W_q = (requests ahead of req + 1) / admissions per second over the last 60 s", "req's predicted wait in the queue (Little's law)"),   # was "wait"
           ("chunks = the chunks of req's prompt that are on the SSD", "one LMCache lookup"),
           ("if chunks is empty:  return nothing", ""),
           ("T_read = W_S + (B_q + bytes(chunks)) / R_pre", "predicted time until this read is done"),   # was "ahead": the bytes queued, not the requests
           ("if T_read > 0.8 x W_q:  return nothing", "must finish within 0.8 of the wait: the whole hit or nothing"),
           ("done = share of the last 8 started reads in CPU memory by their admission", "measured, not predicted"),
           ("test = req is one of every 8 requests (picked by its id)", "a test always tries, so the measuring never stops"),   # 10-30 (the user): "line 9 is not clear at all"
           ("if done < 0.8 and req is not a test:  return nothing", "fewer than 0.8 of recent reads finished in time"),
           ("queue the read of chunks into CPU memory, deadline = arrival + W_q", "if its turn comes after the deadline, it is dropped"),   # was "due at arrival + wait"
           ("return the read", "at admission, decision 2 prices what is not yet in CPU memory")),
          (("W_q", "req's predicted wait in the queue (line 3), the W_q of slide §38's timeline"),
           ("W_S", "how long recent SSD loads waited on the drive before their bytes moved, measured by the workers"),
           ("R_pre", "how fast recent preloads finished, end to end: their bytes over their whole time; before four have, half the drive's read rate"),
           ("B_q", "the bytes of the preloads already queued on the drive, ahead of this one"),
           ("outcomes", "at each admission the worker records whether that request's read was done; the queue: vLLM's scheduler; the chunks: LMCache's index"),
           ("fixed values", "margin 0.8; done at least 0.8; done counted over the last 8 reads (the runs on slides §39 and §47 counted the last 20); one test in 8 requests")),   # 10-31 (the user): "apply both"
          "one lookup per request that will wait (LMCache's own; its time is measured on slide §2); the read runs while the request waits anyway.",
          "Start the read only where the measured wait and the measured drive say it will be done by admission, and stop when recent preloads have not been.")   # 10-30 (the user)
ALGO_2 = ("Decision 2, at admission: what to load, what to recompute?",   # 10-30 (the user): "use option 1" (was "load what is cached, or recompute it?")
          "Taken once per request at LMCache's lookup, by the scheduler, from the measured state; the final choice, on whatever decision 1 left on each tier.",
          ("Input:  the hit's chunks per tier beyond the GPU's prefix n_GPU; p; R_C; R_S, W_S, t0 (the workers' record)",
           "Output: cut, the cached tokens LMCache loads; the rest is prefilled"),
          (("n_C, n_S = the hit's chunks in CPU memory and on the SSD, after the n_GPU tokens already on the GPU", "256 tokens a chunk; the GPU's part is never loaded"),   # 10-30 (the user): "option 1"
           ("cuts = { 0,  n_C,  n_C + n_S }", "load nothing | the CPU part | all that is cached"),
           ("for each cut in cuts:", ""),
           ("    T_load = 0", ""),
           ("    if cut > 0:    T_load = T_load + bytes_C / R_C", "the CPU part, at the host link at most"),
           ("    if cut > n_C:  T_load = T_load + W_S + t0 + bytes_S / R_S", "the SSD part: its wait, a read's fixed cost, the bytes"),
           ("    T_rec  = p x (cached tokens beyond cut)", "what is not loaded is recomputed; tokens past the hit cancel"),
           ("    T(cut) = T_load + T_rec", ""),
           ("best = the cut with the least T", ""),
           ("for each other cut whose T is within a tenth of the larger of the two:", "the two prices are a tie"),   # 10-30 (the user): "10 row in slide 6 is not clear"; "the larger of the two" (the code's max)
           ("    if it loads fewer tokens:  best = that cut", "a tie goes to the smaller load"),
           ("interval = 100 x one chunk's read at the last read's rate, at least 15 s and at most 300 s", ""),   # 10-30 (the user): no "clamp"; computed before it is used
           ("if best reads nothing from the SSD and the hit has SSD chunks and no SSD read has finished within interval:", "the drive's rate is out of date"),   # 10-30 (the user): "line 12 and 13 not very clear"
           ("    best = the CPU part + the hit's first SSD chunk (256 tokens)", "a probe: one small read keeps the rate measured"),
           ("return best", "LMCache loads exactly these tokens")),
          (("p", "the recompute price per token, from the batch's own last steps (vLLM's scheduler)"),
           ("R_C", "the CPU-to-GPU rate from the copies that just finished, never above the host link"),
           ("R_S, W_S, t0", "the drive's rate from the reads that just finished, its finished-load wait, a read's fixed cost; stale after 60 s"),
           ("n_GPU", "the prompt's tokens vLLM already holds (its prefix match): counted out first, whichever cut")),
          "LMCache's lookup plus this arithmetic, milliseconds per request (measured on slide §2); no model name, no threshold set in advance.",
          "Three cuts priced from what is measured now; the cheapest wins, a tie loads less, and a probe keeps the drive measured.")


def _algo_slide(out, n, spec, note_x=760):
    title, sub, head, lines, legend, cost, take = spec
    s = Svg(f"Slide §{n}: {title} -- the decision as pseudocode: numbered lines, if / for / return, a comment per line, the inputs and "
            "where each is measured; the code as it runs, no measured number, no verdict")
    shead(s, n, title, sub)
    label(s, 40, 104, f"ALGORITHM {n - 47}", MUTED, size=10, right=300)
    s.line(40, 110, 1240, 110, GRID, 1)
    y = 130
    for h in head:
        fit(s, 40, y, h, 12, right=1240, fill=MUTED); y += 17
    y += 6
    for k, (code, note) in enumerate(lines, 1):
        fit(s, 40, y, f"{k}", 13, right=66, fill=GREEN, weight="bold")
        x_end = _code(s, 70, y, code, 13)
        if note:
            fit(s, max(note_x, x_end + 16), y, "-- " + note, 11, right=1240, fill=MUTED)
        y += 21
    y_code = y
    s.line(40, y_code - 6, 1240, y_code - 6, GRID, 0.8)
    label(s, 40, y_code + 12, "WHERE EACH INPUT COMES FROM", MUTED, size=10, right=600)
    y = y_code + 30
    for name, what in legend:
        fit(s, 40, y, name, 12, right=150, fill=INK, weight="bold")
        ls = wrap(what, 11, 1070); para(s, 156, y, ls, size=11, lh=14, right=1240)
        y += 14 * len(ls) + 4
    assert y <= 660, (n, y)                                                          # the legend stays above the cost line
    fit(s, 40, 666, "COST", 11, right=110, fill=MUTED, weight="bold"); para(s, 116, 666, wrap(_resolve(cost), 12, 1110), size=12, lh=16, right=1240)
    takeaway(s, take)
    write(s, out)


def fig_48(out):
    _algo_slide(out, 48, ALGO_1, note_x=700)   # 10-30: the comment column further left, line 9's comment is long


def fig_49(out):
    _algo_slide(out, 49, ALGO_2)


FIGURES = ([(SLIDES[1][0] + ".svg", fig_01), (SLIDES[2][0] + ".svg", fig_02), (SLIDES[3][0] + ".svg", fig_03), (SLIDES[4][0] + ".svg", fig_04),
            (SLIDES[5][0] + ".svg", fig_05)] + [(SLIDES[n][0] + ".svg", _reused(n, stem9)) for n, stem9 in REUSED.items()]
           + [(SLIDES[11][0] + ".svg", fig_11), (SLIDES[12][0] + ".svg", fig_12), (SLIDES[13][0] + ".svg", fig_13), (SLIDES[14][0] + ".svg", fig_14),
              (SLIDES[15][0] + ".svg", fig_15), (SLIDES[16][0] + ".svg", fig_16), (SLIDES[17][0] + ".svg", fig_17), (SLIDES[18][0] + ".svg", fig_18), (SLIDES[19][0] + ".svg", fig_19), (SLIDES[20][0] + ".svg", fig_20), (SLIDES[21][0] + ".svg", fig_21), (SLIDES[22][0] + ".svg", fig_22), (SLIDES[23][0] + ".svg", fig_23),
              (SLIDES[24][0] + ".svg", fig_24), (SLIDES[25][0] + ".svg", fig_25), (SLIDES[26][0] + ".svg", fig_26), (SLIDES[27][0] + ".svg", fig_27),
              (SLIDES[28][0] + ".svg", fig_28), (SLIDES[29][0] + ".svg", fig_29), (SLIDES[30][0] + ".svg", fig_30), (SLIDES[31][0] + ".svg", fig_31),
              (SLIDES[32][0] + ".svg", fig_32), (SLIDES[33][0] + ".svg", fig_33), (SLIDES[34][0] + ".svg", fig_34), (SLIDES[35][0] + ".svg", fig_35), (SLIDES[36][0] + ".svg", fig_36), (SLIDES[38][0] + ".svg", fig_38), (SLIDES[39][0] + ".svg", fig_39), (SLIDES[47][0] + ".svg", fig_47), (SLIDES[48][0] + ".svg", fig_48), (SLIDES[49][0] + ".svg", fig_49), (SLIDES[40][0] + ".svg", fig_40), (SLIDES[41][0] + ".svg", fig_41), (SLIDES[42][0] + ".svg", fig_42), (SLIDES[43][0] + ".svg", fig_43), (SLIDES[44][0] + ".svg", fig_44), (SLIDES[45][0] + ".svg", fig_45), (SLIDES[46][0] + ".svg", fig_46)])
FIGURES = sorted(FIGURES, key=lambda nf: nf[0])                 # 10-17: written in display order (ORDER)
NEW = [SLIDES[n][0] for n in SLIDES]
ID_OF_STEM = {SLIDES[i][0]: i for i in SLIDES}


def fingerprint(flat, n):
    """sha1 of a slide's flattened text without its header line (the meeting, its place, its date, the NEW THIS WEEK tag):
    what UPDATED[n] dates. tests/test_fig_1019.py recomputes it from the drawn slide."""
    import hashlib
    body = flat.replace(re.sub(r"\s+", " ", header_line(n)), "").replace("NEW THIS WEEK", "")
    return hashlib.sha1(re.sub(r"\s+", " ", body).strip().encode()).hexdigest()[:10]


def main(argv):
    deck = argv[1] if len(argv) > 1 else DECK
    os.makedirs(os.path.join(deck, "svg"), exist_ok=True)
    for name, fn in FIGURES:
        fn(os.path.join(deck, "svg", name))
        print("wrote", os.path.join(deck, "svg", name))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
