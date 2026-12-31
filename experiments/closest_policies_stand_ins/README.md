# T293 -- stand-ins for the two closest policies, in the December setting

**What it tests.** The two works closest to ours (WicketKV and Cascade v2, `docs/RELATED_WORK.md`) have no public code. Replayed
on our saved logs, a Cascade-style policy makes the choices of our arm `h` (always load + prefetch) and a WicketKV-style policy
with a tight TTFT target is close to our arm `q` (load or recompute + prefetch without checks). Both arms ran in November only.
Here they run once in the December setting (Llama-3.1-8B, the RAG workload, 2,000 requests, up to 16 clients, ten phases
q s c b q c s q b q, the T500 with the reading SSD-busy job), with `s` (both decisions, ours) as the same-day control. The
question: does either lead ours over the whole run, or where both other jobs are busy -- the one condition where always load led
ours on 12-25?

**Runner** `run_stand_ins_december.sh <llama31> <suffix> <forward|reverse>` -- the sweep's runner (T290) at its 16-client level
with five named changes (its header): the level fixed (a fourth word is refused), the three arms s h q, the checks before the
session over the three arms' final environments, a per-arm check of the arm's kind (`t293_arm_check`) at every check point and
at the end, its own names. No hook change: every switch exists.
**Launcher** `launch_stand_ins_december.sh` (go marker `logs/T293_GO`; waits for any other launcher and a quiet machine; wants
the registration BINDING). A refused start stops everything: the runner reads `logs/T293_HOLD`, `logs/ARM_ALERT`,
`logs/GPU_HOLD` and `logs/DRIVE_HOLD` before every arm, stops there and exits 3.
**Session** lm_si1 (forward: s h q), about 5 h. Never load, always load and the offline estimate are not re-run: the reader takes
them from the 12-25 session (lm_k16), and only when today's s lies within the day-to-day range of s.

**Registration** `docs/notes/closest_policies_stand_ins_2026-12-31.md` (readings S0 to S4; the bars are fixed there from the
noise between sessions). **Reader** `tools/analysis/analyze_stand_ins_december.py` (`--session PREFIX`, `--noise`, `--json FILE`).
**Tests** `tests/test_run_stand_ins_december.py`.

Status 12-31: run (session lm_si1, three arms, each passed its checks). Over the run always load + prefetch is 6.37 +- 1.92 s behind
ours and load or recompute + prefetch without checks is level (+0.69 +- 0.84 s). Where both other jobs are busy they lead ours by
4.50 +- 0.68 and 5.90 +- 0.86 s. The table and the readings: the registration's section 8.
