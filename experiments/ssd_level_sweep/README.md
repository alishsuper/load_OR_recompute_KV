# T294 -- the sweep over how busy the SSD is

**What it tests.** Every changing-load run since 12-16 had one strength of the other job on the SSD: a job reading with 128
threads in the SSD-busy phases. Beside it a load from the SSD is slower than recomputing, so never load leads always load there;
with no other job a load is faster, so always load leads. Here the same run (Llama-3.1-8B, the RAG workload, 2,000 requests, up
to 16 clients, ten phases q s c b q c s q b q, the T500) is repeated with the reading job at three other levels. The questions:
at which strength does loading stop paying, and does load-or-recompute switch from loading to recomputing there?

**Runner** `run_ssd_level_sweep.sh <llama31> <suffix> <forward|reverse> <threads>` -- the client-count sweep's runner (T290) with
four named changes (its header): the number of clients fixed at 16; the reading job's threads as the fourth word (4, 8, 16, 32,
48, 64, 80, 96, 112 or 128), exported as `RLKV_COTENANT_READ_THREADS` and refused if the environment says otherwise; four arms in the
order s e a n (both decisions, the offline estimate, always load, never load); its own names. No hook change. The schedule check
at every check point and at the end of an arm compares the other-job driver's start line with the level, and reads the reading
job's lowest rate a start from the runner (`RLKV_COTENANT_READ_MIN_MBPS`: beside the CPU job the job is slower with fewer threads).
**Launcher** `launch_ssd_level_sweep.sh` (go marker `logs/T294_GO`; waits for any other launcher and a quiet machine; wants the
registration BINDING). It has no default sessions: `RLKV_T294_SESSIONS="llama31 sl064 forward 64"` names them, the suffix being
`sl` and the threads in three digits. A refused start stops everything: the runner reads `logs/T294_HOLD`, `logs/ARM_ALERT`,
`logs/GPU_HOLD` and `logs/DRIVE_HOLD` before every arm, stops there and exits 3.
**Sessions** three, about 6 h each (forward: s e a n). The first is lm_sl064. Each next one runs at the middle, on the grid of
16 threads, of the highest level where recomputing does not pay and the lowest where it does (the registration's section 4; the
reader prints it). The 128-thread level is not re-run: the reader shows the 12-25 session (lm_k16) beside the sweep's levels.

**Registration** `docs/notes/ssd_level_sweep_2027-01-01.md` (readings L1 to L4 and the crossing; the bars are the client-count
sweep's). **Reader** `tools/analysis/analyze_ssd_level_sweep.py` (`--session PREFIX [THREADS]`, `--json FILE`).
**Tests** `tests/test_run_ssd_level_sweep.py`.

Status 01-01: run, three sessions (lm_sl064, lm_sl032, lm_sl016), twelve arms. While the SSD is busy recomputing pays at 64 and 32
reading threads and loading pays at 16; load-or-recompute recomputes at 64 and 32 and loads at 16. The result is section 8 of the
registration. A fourth session, or a level under 16 threads, is not part of the task.
