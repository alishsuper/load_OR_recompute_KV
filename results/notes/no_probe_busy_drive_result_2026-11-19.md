# T267 result (NP, step 17): no probe while the drive reads busy -- G1 HELPS and G2 NO COST; the full system is level with always recompute where the SSD is busy

Registered 11-18 (docs/notes/no_probe_busy_drive_2026-11-18.md). Run 11-19 00:15 (gate) to 04:52: one session (lm_np1, forward), three arms
of 2,000 requests on T266's setting (ten phases of 200, q s c b q c s q b q, the writer on for the whole busy phase), Llama-3.1-8B, the
Crucial. All three ARM VERDICT PASS; no writer stopped by itself; the drive did not throttle (T1 406 s, T2 0); no alert, no other user.
Read: `tools/analysis/analyze_no_probe_busy_drive.py`.

## 1. TTFT per request, s
| arm | whole run | quiet | CPU busy | SSD busy | both busy | SSD busy or both | busy phases, s |
|---|---|---|---|---|---|---|---|
| t the full system + the fix | **19.97** | **10.24** | **22.60** | 20.74 | **36.03** | **28.39** | 337, 591, 341, 606 |
| s the full system as it is (the control) | 21.29 | 10.40 | 23.09 | 22.91 | 39.68 | 31.29 | 358, 641, 388, 682 |
| n always recompute | 24.23 | 16.87 | 29.74 | **20.74 / 21.08** | 36.58 | 28.83 | 337, 598, 345, 601 |

## 2. The bars (+- the 25-request block standard error; one session)
- **G1, where the SSD is busy: HELPS.** t - s **-2.91 +- 0.30 s** over the 800 SSD-busy and both-busy requests (SSD busy -2.16 +- 0.41,
  both busy -3.65 +- 0.34).
- **G2, elsewhere: NO COST.** t - s **-0.27 +- 0.07 s** over the 1,200 quiet and CPU-busy requests (quiet -0.16 +- 0.06, CPU busy -0.49 +- 0.19).
- Whole run t - s -1.32 +- 0.19 s. Registered expectation: G1 HELPS about 65 % (about -1.5 s), G2 NO COST about 85 %.

## 3. Against always recompute
t - n where the SSD is busy **-0.45 +- 0.24 s** (SSD busy -0.34 +- 0.29, both busy -0.55 +- 0.40): level, within two standard errors --
the gap of +2.46 +- 0.39 s that the control still shows (s - n) is gone. Elsewhere t - n -6.80 +- 0.51; whole run -4.26 +- 0.48.
The control reproduces T266 (s 21.29 against 21.03 / 21.08; n 24.23 against 24.26 / 24.19).

## 4. The mechanism
- t sent **no probe** in the whole run; 654 due probes were withheld while the flag read busy and 575 decisions were priced at the busy
  spell's held rate. s sent 105 probes, all while the flag read busy (37 SSD busy, 65 both busy).
- Whole loads in the busy phases: t 4, s 7 -- the held rate kept the EMA from sending loads to the busy drive.
- t's busy phases took as long as n's (337 / 591 / 341 / 606 s against 337 / 598 / 345 / 601); s's took 21-76 s longer.
- Elsewhere t was also slightly faster: s's 3 probes on a quiet flag and the first requests after a busy phase.

## 5. What follows (pre-agreed with the user, 11-18: "yes, proceed that way")
G1 HELPS and G2 NO COST with every check passed: T269 (step 16d) starts -- s, x, q with the fix and n as the control, two sessions,
the bridge to T266's h, a, e through n. One session, one model: T269 is the result for the table.
