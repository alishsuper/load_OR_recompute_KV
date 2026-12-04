# The plan for the eight days to the 10-02 meeting (written Wed 2026-09-23, 10:00)

**The goal, in the user's words (09-23):** by the meeting, *a proposal for the fetch-or-recompute decision under heavy load on
GPU, CPU or SSD: measure the fetch time from each tier and the recompute time, decide on the fastest -- and price in the time the
decision itself takes, because finding the hit's tokens is an index search.*

**What that is in the model's terms.** For one request with a hit, `TTFT(cut) = W + t_dec + T_GPU + T_CPU + T_SSD + T_rec`,
minimised over the cut. `T_GPU` is vLLM's own prefix hit and is never a decided option; the decision is over the remainder: load
from CPU, load from SSD, or recompute. `t_dec` is the index search -- the lookup round trip -- and it is a measured term, not a
constant. Every term is measured against load, average and tail, none is ever "free".

## Where the terms stand this morning

| term | source | state on 09-23 10:00 |
|---|---|---|
| `W` waiting | vLLM's queue histogram | measured, both models (T123, T114): the largest term at load, 39,939 of 42,534 ms at 32 offered |
| `t_dec` decision | our timer on the lookup round trip | measured in-run (T114): 0.82-0.96 ms mean, rises with B, worst 0.96 against a 10 ms bar; **against prompt length: not yet** (aggregate counters) |
| `T_GPU` | vLLM's own hit | counted per request in the serve log; never decided |
| `T_CPU` | LMCache's own load timing (Qwen) | measured in the pilot: 7.8 ms median, flat in load, ~1 % of recompute; our T113 counter for it is INERT (wrong wrap target) |
| `T_SSD` | LMCache's own load timing, disk on | **today: T115**, six arms under two loads; typed by construction on Llama, a blend on Qwen |
| `T_rec` recompute | vLLM's prefill histogram / tokens prefilled | measured (T114): `p` = 341-427 us/token WITH GPU load; the rule's constant 300 is 14-42 % low |

Two instrumentation limits found 09-23 that the proposal must state and T117 must close: no per-load wall split exists (the hook
keeps an EMA and the last wall), and the CPU-level counter wraps a method 0.5.4's read path does not call.

## Day by day

| day | on the engine | off the engine | needs you |
|---|---|---|---|
| **Wed 09-23** | T114 qwen half finishes ~12:50 -> at its marker the T114 stamping fix commits, the hold is released -> **T115 runs ~13:00-19:00** (the SSD term: Qwen as shipped x2, Llama K=4096 x2 beside the corrected rule x2, at the two loads) | T115's analysis (done, e5c2dab); T117's DESIGN NOTE this evening | check the T116 figure; read T117's design tomorrow morning |
| **Thu 09-24** | daytime: **T125**, the A100 twin of T114 (Qwen only) ported on branch `a100`, hard stop 18:00, the launcher pasted by the user in the evening (docs/notes/a100_twin_plan_2026-09-23.md); **night: T114b** (host-CPU term: the anchor arm under the power-saver profile, 2.5 h; profile keeper HELD for it) | **T117 build, day 1** on a side branch: the scheduler-side rule at the `min_retrieve_tokens` line pricing all five terms; `p` read from the engine; `t_dec` logged PER LOOKUP with the token count and the tier that answered; the CPU wrap moved to `batched_get_non_blocking`; a per-load wall line. Its effect-gate counters first. | the design's go |
| **Fri 09-25** | evening: **T117 smoke** on a live engine (30 min, every counter must move); the slot is otherwise held for any T115 arm that has to be re-run | **T117 build, day 2**: contract tests per monkeypatch, tests on the real classes, the runner + launcher for T118, full suite on the branch | -- |
| **Sat 09-26** | **T118 launches 20:00**: LMCache as shipped / K=4096 / the scheduler-side rule with the GPU's state, both models, at T115's two loads (~3.5 h + gate) | T117 merged at Friday's marker; T118's analysis written in the morning so the arms are read the moment they bank | -- |
| **Sun 09-27** | T118 continues if the qwen half slipped; otherwise a re-run of anything voided | read T118; the T118 note; decide what the deck's last slide carries; T120's probe rhythm into the drive gate (small, off-engine) | -- |
| **Mon 09-28** | free (keep-busy: a T118 replicate if Sat's arms were noisy) | **T119 deck, day 1**: outline; the five-term table figure (T114's 2x2 + T115's SSD column) | figure proposals before they are drawn |
| **Tue 09-29** | free | deck day 2: the decision slide (T116, drawn), the rule-under-load slide (T118's result, or its design if T118 slipped) | figure checks |
| **Wed 09-30** | free | deck day 3; from today the proposal document may be updated (no proposal before Wed, user 09-23) | a dry run of the deck with you |
| **Thu 10-01** | buffer for one re-run | **deck finished 18:00**; the folder self-contained (svg + png + pptx, index, render.sh) | final check |
| **Fri 10-02** | -- | **the meeting** | -- |

## What the deck will be able to say on 10-02

1. **The model has five measured terms**, each against load, average and tail (their 09-21 ask) -- with the table.
2. **The recompute side is not a constant**: `p` moves 341 -> 427 us/token with GPU load; the rule that priced it at 300 was
   14-42 % low. This is the professors' Q3 answered with a number.
3. **The decision costs ~1 ms and rises with GPU load** -- measured in-run where the literature asserts it negligible (Mooncake);
   priced as a function of prompt length once T117 banks (the index-search point).
4. **The SSD term is the one whose TAIL moves with load** (T115, if prediction (a) holds) -- the reason a decision made from the
   drive alone is wrong under load, and a decision made from the GPU alone is wrong under a slow drive.
5. **Where and when**: T116's figure -- today inside a worker, proposed on the scheduler side, one decision per engine.
6. **The proposal**: decide on the scheduler side, pricing all five terms from what the running engine measures -- and its first
   run (T118), if it banks by Monday; otherwise its design and T115's column, with T118 as the next result.

## Risks, plainly

* **T117 is a multi-day serving-path build on a three-day window.** If it slips, the deck still carries 1-5 and the measured
  proposal; the rule's first run becomes the follow-up. Nothing else moves to protect it.
* **T115 tonight can void** (a drive-keeper ABORT, an Errno 28, a frozen rule arm). The analysis refuses rather than reads such
  an arm; Friday's slot is the re-run.
* **The box is shared** (09-19). Every launch gates on the GPU being ours; a lost night is reported, not hidden.
* **The drive** is at 99 % of its rating and passes its probe; the case says KEEP and is regenerated by `tools/drive_case.py`.
  Nothing is rationed for it.
* **The A100** is calibration (the GPU term and `t_dec` on a second GPU class), on your track, not on the critical path.

## What I need from you, and when

* Today: the T116 figure check; tomorrow morning: T117's design (I will not build a serving-path change unread).
* Mon-Wed: figure proposals answered as they come; Wed: a dry run.
* Anything above you would cut or reorder -- the plan is written to be edited.
