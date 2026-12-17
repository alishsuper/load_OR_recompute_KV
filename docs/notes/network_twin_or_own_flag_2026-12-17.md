# The network tier: the path is busy when the twin OR the host's own loads say so -- REGISTRATION

**Status: BINDING (2026-12-17; the user asked for the fix and its run the same night). One session, lm_wh1 forward, arms eb l sb w n a on the CPU-busy schedule. No arm had run when this line was written.**

## 1. The question
In lm_wg1 the two decisions using the twin, on top of the host's own rate (eo), were 2.03 +- 0.48 s slower than the same decisions on
the host's own measurements alone (l), all of it in the phases with the CPU busy
(`docs/notes/network_cpu_busy_phases_2026-12-11.md`, the third session's result). The twin reads the link free there, and eo then prices
the path as quiet. **Does treating the path as busy when EITHER source says so repair that, and is the twin then worth anything beside
the host's own loads?**

## 2. The change
`RLKV_SCHED_NET_TWIN_OR_SELF=1` (off by default; needs the twin active and the worker's current rate; refused beside
`RLKV_SCHED_NET_TWIN_OWN`). The rule's own busy flag, stepped from its remote reads exactly as in arm l (busy after 2 reads in a row
below 270 MB/s a worker, quiet on one at or above it), stands beside the twin's.
1. **Decision 1:** the path is quiet only when both flags are. Busy by either: the published rate and the measured wait are the price.
2. **Decision 2:** the worker's own fresh rate, as in l; with no fresh read and a busy twin, the link's left bandwidth.
3. The bounded probe stays withheld while the twin reads busy, and is allowed while only the own flag does (it is how that flag clears).

## 3. Arms, in this order (the user's: the four policies first, the two baselines last)
| arm | policy |
|---|---|
| eb | decision 1 + decision 2, both using the twin, with the change |
| l | decision 1 + decision 2 on the host's own measurements, no twin |
| sb | decision 1 using the twin, with the change + always preload |
| w | decision 1 on the host's own measurements + always preload |
| n | always recompute |
| a | always load (LMCache as shipped) |

The schedule and setup of the CPU-busy note's section 4, 2,000 requests an arm.

## 4. The readings
Per request by index, the 25-request block bootstrap, whole run: HELPS below -2 SE, HURTS above +2 SE, LEVEL otherwise.
- **eb - l** (the twin's worth beside the host's own loads). "The change repairs the loss" **fails if** eb - l HURTS.
  "Using the twin is better than ours" **fails if** eb - l is not below -2 SE.
- **eb - sb** and **eb - w** (against always preload), **eb - n** and **eb - a** (the baselines). "Better than X" is said of X only
  below -2 SE; a lower mean without that is reported as level.
- By phase type: described. Every arm that ran is reported whatever it reads; no arm is added, dropped or repeated on its result.
- Expected: eb - l LEVEL. In the CPU-busy phases both arms now act on the same loads; the twin can lead only where the link turns busy
  before the own loads show it. A lead is possible, not predicted.
- **Limits:** one session in one order; the change was chosen after lm_wg1 was read, on the same schedule; lm_wg1 and its result are
  reported with this one.
- The check of the middle link's median (600 MB/s) is unchanged; a run whose only miss is that one is kept and named, the same for
  every arm (the user's rule of lm_wg1, set here before any arm).
