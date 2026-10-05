# T142 — why session j2 did not run on 10-06 01:12, which of j1's arms it touches, and how j2 is run (2026-10-06)

**What happened.** T142's session j1 ended at 01:12:29 (8 of 8 banked). Session j2 started four seconds later and aborted:
`ABORT: /mnt/tier has only 482G free after clearing, need >= 500G`. The line before it said `cleared stale residue: tier 1G,
lmcache disk 373G` — and 373 GB was still there a minute later.

**Cause.** The runners (and `tools/drive_probe.sh`) cleared the tier with `rm -rf "$LM_DISK_DIR"/*`. A Llama-3 long-hit arm
leaves 23,868 chunk files (16.8 MB each per rank, 373 GB); their names make 2,323,966 bytes of arguments and the kernel's
limit is 2,097,152 (`getconf ARG_MAX`): `rm` is never executed ("Argument list too long"), and the runner's line ends in
`2>/dev/null || true`. Llama-2 (67 MB files, about 6,000) and Qwen (at most about 14,000 files with shorter names) stay
under the limit, which is why no earlier task met it. `tests/test_clear_dir.py` reproduces it.

**What it touched.**

| | free before the arm | state |
|---|---|---|
| lm_j1s_s8b4, s8b8, s32b4, s32b8 | 855G | clean (the short-hit arms leave about 11,600 files: the glob still works) |
| lm_j1l_s8b4 | 855G | clean |
| **lm_j1l_s8b8, lm_j1l_s32b4, lm_j1l_s32b8** | **482G** | **ran on the previous long-hit arm's 373 GB** — the per-arm check asks for 450G |
| session j2 | — | aborted at its start; nothing ran |
| the drive probe of 01:15 (T143's gate) | — | logged "388G used (scratch cleared)"; the residue was removed by hand 10 s into its fill, before its measured phase; it PASSED (p25 1.24 vs 1.24 GB/s) |

The three arms rewrote the same chunk files (the same workload: the same names): each wrote 400.5–400.6 GB against the clean
arm's 395.0 and read 128.7–137.9 GB against 135.3; their coin differences sit beside the clean arm's (anchor B=8: −1,010 ms
against the clean anchor B=4's −1,138). They are nevertheless OFF the registered substrate state ("tier + LMCache residue
cleared" before every engine) and are flagged wherever j1 is read. Whether to re-run them is the user's decision.

**What was done at once (01:15, no engine and no runner alive).** The residue was removed with `find /mnt/tier/lmcache_disk
-maxdepth 1 -type f -name '*@bfloat16.pt' -delete` so that T143, whose launcher had woken on T142's marker, would not abort
the same way.

**The fix.** `tools/clear_dir.sh` deletes with find (no argument list) and then LOOKS: it exits non-zero unless the directory
is empty, refuses anything outside /mnt/tier and any call while an engine is alive. The drive probe uses it and refuses to
probe on top of residue. **The runners are not edited now**: they are "machinery verbatim" copies of one another (their
tests diff them) and one of them is running; changing them all is owed for a moment when none runs, in one commit, with a
check after every clear.

**How j2 is run** (`scripts/gated_t142b_launch.sh`, behind T143): T142's own runner, unchanged, ONE CELL PER CALL
(`RLKV_T142_CELLS`), in its reversed order, with `tools/clear_dir.sh` on both scratch directories before each call — the
runner's own clear then finds an empty directory, and a tier that cannot be emptied stops the chain with an alert. Same
seed (144), same cells, same cool-downs; the runner truncates its chain log at each start, so each call's log is appended to
`logs/t142_llama3_coin_j2_cells.log`. Reader unchanged: `tools/t142_analysis.py lm_j1 lm_j2`.
