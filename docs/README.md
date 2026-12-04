# docs

| path | what |
|---|---|
| `notes/` | the registration of every experiment, written BEFORE its first run (the question, the arms, the bars that decide it, the predictions), with amendments dated and appended; also design notes and the formal problem statement |
| `meetings/` | notes and transcripts of the meetings with the professors |
| `NAMES.md` | the map between the descriptive names used in the repository and the task numbers (T262, ...) used in logs, notes and `data/task_queue.json` |
| `analysis/` | related work (`RELATED_WORK.md`, the prior-art sweeps and reference notes) and what drives each load |
| `proposal/` | the methodology proposal (09-14) and its outlines |
| `paper/` | supporting claims text for the write-up |

**Slides.** The group's meeting decks are not in this repository (`slides/` is not in git). They are drawn by slide scripts kept
outside the repository, which use this repository's drawing library (`tools/figures/fig_1109.py`) and readers (`tools/analyze_*.py
--json`) and render with `tools/figures/render_deck.sh <deck folder> <slide name>` (svg to png + pptx). Where a README or note names a
slide, the result behind it is in `results/notes/`, and slide 56's table can be checked from `validation/`.
