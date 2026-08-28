# HANDOFF — 08-31 deck (figure session)

Read `OUTLINE.md` first: six slides, 15 minutes, proposal shape. Reuse figures from
`../08282026/svg` for slides 1–3 (with the wording edits in `../08282026/HANDOFF.md`, sections
"Revision needed after 08-28 12:35" and "17:10"). New figures needed:
- slide 4: four bars — oracle 1,944 · learned policy 1,147 (59%) · fixed gate 497 (26%) · [adaptive
  rule, weekend] — source `docs/notes/experiment_ledger.md` 2026-08-28 16:50 and
  `tools/gate_learnability.py`;
- slide 5: one diagram of the controller (measured context → learner → fetch / recompute → outcome
  feeds back), no numbers;
- slide 2 (optional panel): drive await vs lookup wait per arm from
  `../08282026/data/sar_await_by_arm.csv`, two clusters.
Every figure lives in this folder as svg + png, numbered in slide order, with render.sh and an
index (meeting-folder rule). The experiment session refreshes the numbers in OUTLINE.md as the
weekend arms land; do not change numbers by hand.
