# START HERE — Monday 08-31 deck, handed over Sun 08-30 14:45

**What this folder is.** The 5-slide, 15-minute proposal deck (`OUTLINE.md` v4), its numbers (`NUMBERS.md`, the
single source), the plotting inputs (`data/*.csv`), the figure generator (`tools/fig_0831.py` → `svg/`, `render.sh`
→ `png/`, index in `README.md`), and the figure notes (`HANDOFF.md`, newest section last).

**What is final.** Every number in `NUMBERS.md` except the four marked PENDING (see its "Status" section). All
figures regenerate with one command: `.venv/bin/python tools/fig_0831.py && slides/08312026/render.sh`
(gate: `.venv/bin/python -m unittest tests.test_fig_0831`).

**What still lands (chain v11, watched by the experiment session):** T25 Llama-3 (~18:30) · T28 Qwen (~22:00) ·
T26 cost-reward learner (~02:30) · T27 Llama-2 headline (~07:00). The experiment session will drop each result into
`NUMBERS.md` / the csvs and append a dated line to `HANDOFF.md`; the ladder's learner row fills itself from the result
files. Nothing else in this folder will be touched by the experiment session without a note in `HANDOFF.md`.

**Four wording rules (every caption, every slide).** "fail condition met / not met", never "falsifier" ·
never "beats PCR" or a TTFT win over PEEK · the controller results are Llama-2 (MHA) results, scoped so ·
a number not yet banked is "running" with its pre-registered outcome, never a guess.

**The story in five lines** is in `NUMBERS.md` (risk 6). The slide-5 ask is the A100 window *after Thursday*.

**What changed in this refresh (v3 → v4).** Slide 3: the slow-state result (the rule ties the constant; its
least-measured term). Slide 4 left: the T9 ranges (constant 26–49%, rule 49–55%, hindsight 59%, learners 4–5%).
Slide 4 right: T26 running with the measured-cost reward; the zero-constant rule (T30) as the advisor's line.
Slide 5: what banked, tonight's runs, the week (T29, T30), Thursday noon, the A100 after Thursday. Backup: B9
slow-state pair (`data/slow_state_pair.csv`), B10 stock-tier control, B4 risk register (text in NUMBERS.md).
