# The drive probes of 2026-10-11 and 2026-10-12: both PASS against the drive's own baseline (banked 2026-10-12, T157)

Why this note exists. The probe's numbers lived only in `logs/drive_probe.log`. C5's text (T157,
`docs/paper/supporting_claims_text_2026-10-12.md`) cites these two runs to answer "the drive, not LMCache, made the disk tier
slow", so they are banked here: what the probe is, each run's lines quoted from the log, the verdicts, and the drive's wear at the
time. Nothing was run for this note; every line below is copied from a log or from the shipped tool's reading of a banked csv.

## What the probe is

The tier drive: crucial CT1000P5PSSD8, serial `22333AE0D6F7`, rated 600 TBW (`docs/notes/drive_case_2026-09-22.md`). The probe
is `tools/drive_probe.sh` (T105). Its header, verbatim:

> DRIVE PROBE (T105, 2026-09-14): the tier's own I/O pattern at the tier's own footprint, no engine.
>
> The purchase case (docs/notes/ssd_purchase_case.md) found the Kingston's collapse only at the 400 GB working
> footprint -- every 20-100 GB probe measured the SLC cache and said the drive was fine. This runs tools/tier_replay.py
> (32-thread 8 MB O_DIRECT create/read/unlink, the pattern of bounded_fs_tier.py) to a FOOTPRINT of 400 GB and then
> DURATION seconds of mixed steady state, and asks tools/drive_gate.py to judge the csv against this SERIAL's baseline.
> The first probe on a drive becomes its baseline.

It refuses to start while any engine or GPU tenant runs, and it empties the two scratch tier directories first, so the probe
measures the drive at its 400 GB working footprint and not on top of an arm's residue.

The rule (`tools/drive_gate.py`, `probe_verdict`): the reading is the 25th percentile (p25) of the mixed read plus write
throughput over the steady 10 s windows (`tools/tier_replay.py`, `analyze`). A probe passes iff its p25 is at least 60 % of the
baseline's p25 AND its share of slow windows (at or under 1.0 GB/s) is at most max(10 %, 2x the baseline's share).

The baseline is the drive's FIRST probe, not its factory day 0: `tools/drive_gate.py` says so in its docstring ("the Crucial
never had a day-0 number"). Its line in the log (2026-09-20 16:36:51):

    drive probe 22333AE0D6F7: PASS -- BASELINE recorded: p25 1.24 GB/s, mean 1.25, slow share 0% over 34 windows

Both runs below were asked for by the launch gate (`logs/chain_gate.log`): on 2026-10-11 before T99 ("probe required (latest
busy day 11 at 40% >= 40%)"), on 2026-10-12 before T154 ("PROBE required: two busy days 11/12 at 37%/38% >= 30%").

## Run 1: 2026-10-11 18:32 (logs/drive_probe.log lines 1136-1201)

The start (the last arm's residue cleared first, then the probe at its footprint):

    10-11 18:32:02 clearing 398G of scratch residue first (no engine is alive): the probe's footprint is its own, never the residue plus it
    clear_dir: /mnt/tier/ssd_tier emptied (0 entries removed)
    clear_dir: /mnt/tier/lmcache_disk emptied (6349 entries removed)
    10-11 18:32:04 tier before the probe: 15G used, 855G free (scratch cleared)
    10-11 18:32:04 probe start: crucial serial 22333AE0D6F7 on /dev/nvme1n1, footprint 400 GB, steady 600 s -> logs/drive_probe/22333AE0D6F7_1791714724.csv

The fill to 400 GB (first and last fill lines), then the first and last steady windows:

    18:32:14 files=3737 29.9GB r=0MB/s w=2966MB/s r_lat 0.0/0.0ms w_lat 64.2/241.0ms
    18:36:04 files=48642 389.14GB r=0MB/s w=1391MB/s r_lat 0.0/0.0ms w_lat 138.6/316.8ms
    18:36:14 files=50000 400.0GB r=131MB/s w=1263MB/s r_lat 144.8/240.7ms w_lat 136.6/303.4ms
    18:42:04 files=50000 400.0GB r=657MB/s w=621MB/s r_lat 149.2/310.0ms w_lat 150.9/310.4ms

The verdict line:

    drive probe 22333AE0D6F7: PASS -- p25 1.27 vs baseline 1.24 GB/s (floor 60%); slow share 0% vs baseline 0% (ceiling 10%); 36 windows

## Run 2: 2026-10-12 16:58 (logs/drive_probe.log lines 1202-1267)

    10-12 16:58:16 clearing 398G of scratch residue first (no engine is alive): the probe's footprint is its own, never the residue plus it
    clear_dir: /mnt/tier/ssd_tier emptied (0 entries removed)
    clear_dir: /mnt/tier/lmcache_disk emptied (6344 entries removed)
    10-12 16:58:18 tier before the probe: 15G used, 855G free (scratch cleared)
    10-12 16:58:18 probe start: crucial serial 22333AE0D6F7 on /dev/nvme1n1, footprint 400 GB, steady 600 s -> logs/drive_probe/22333AE0D6F7_1791795498.csv

First and last fill lines, first and last steady windows:

    16:58:28 files=3484 27.87GB r=0MB/s w=2787MB/s r_lat 0.0/0.0ms w_lat 68.1/283.5ms
    17:02:08 files=49368 394.94GB r=0MB/s w=1273MB/s r_lat 0.0/0.0ms w_lat 148.6/693.3ms
    17:02:18 files=50000 400.0GB r=451MB/s w=985MB/s r_lat 132.8/751.3ms w_lat 136.9/677.9ms
    17:08:18 files=50000 400.0GB r=688MB/s w=641MB/s r_lat 144.0/389.1ms w_lat 145.1/397.5ms

The verdict line:

    drive probe 22333AE0D6F7: PASS -- p25 1.31 vs baseline 1.24 GB/s (floor 60%); slow share 0% vs baseline 0% (ceiling 10%); 37 windows

## The three csvs read by the shipped tool

`.venv/bin/python3 tools/tier_replay.py --analyze <csv>`, the first two lines of its output for each. (The tool prints a third
line, the registration of T22's 08-29 hypothesis about level switching; it is not the probe's rule and is left out.)

    baseline, 2026-09-20 (logs/drive_probe/baseline_22333AE0D6F7.csv)
    TIER REPLAY: 34 steady windows; mixed throughput mean 1.25 GB/s, p25 1.24, p75 1.27; read op latency mean 151 ms
      fast (>= 1.3 GB/s): 6%   slow (<= 1.0 GB/s): 0%

    run 1, 2026-10-11 (logs/drive_probe/22333AE0D6F7_1791714724.csv)
    TIER REPLAY: 36 steady windows; mixed throughput mean 1.29 GB/s, p25 1.27, p75 1.30; read op latency mean 148 ms
      fast (>= 1.3 GB/s): 25%   slow (<= 1.0 GB/s): 0%

    run 2, 2026-10-12 (logs/drive_probe/22333AE0D6F7_1791795498.csv)
    TIER REPLAY: 37 steady windows; mixed throughput mean 1.32 GB/s, p25 1.31, p75 1.33; read op latency mean 143 ms
      fast (>= 1.3 GB/s): 81%   slow (<= 1.0 GB/s): 0%

## Verdicts

| run | p25 GB/s | baseline p25 | floor (60 %) | slow windows | ceiling | windows | SMART wear at the gate | verdict |
|---|---|---|---|---|---|---|---|---|
| 2026-10-12 16:58 | 1.31 | 1.24 | 0.74 | 0 % | 10 % | 37 | 93 % | **PASS** |
| 2026-10-11 18:32 | 1.27 | 1.24 | 0.74 | 0 % | 10 % | 36 | 89 % | **PASS** |

At its 400 GB working footprint, with the tier's own I/O pattern, the drive delivered on 2026-10-11 and on 2026-10-12 what it
delivered at its first probe on 2026-09-20.

## The drive's wear around the runs

The launch gate prints the drive's SMART line beside each probe (`logs/chain_gate.log`): "SMART: used 89% spare 99% (threshold 5%)
media_errors 0 critical_warning 0" at the 2026-10-11 run, and "SMART: used 93% spare 99% (threshold 5%) media_errors 0
critical_warning 0" at the 2026-10-12 run. The 6-hourly archive (`logs/nvme_smart/22333AE0D6F7.csv`, `tools/smart_archiver.sh`)
reads `percentage_used` 58 % at its first row (2026-09-22 23:15), 89 % at 2026-10-11 17:25, 90 % at 2026-10-11 23:25 and 92 % at
2026-10-12 11:25, with `available_spare` 99 (threshold 5), `media_errors` 0 and `critical_warning` 0 in every row. The probe
therefore says that the drive's throughput at the working footprint did not fall while its wear counter rose from 58 % to 93 %.

## The probe's record, every run in the log

| started | verdict | p25 GB/s (baseline 1.24) | slow windows | windows |
|---|---|---|---|---|
| 2026-09-20 16:36 | BASELINE | 1.24 | 0 % | 34 |
| 2026-09-22 00:06 | PASS | 1.24 | 0 % | 36 |
| 2026-09-24 11:01 | FAIL (slow share) | 1.24 | 14 % | 22 |
| 2026-09-25 04:09 | PASS | 1.25 | 0 % | 36 |
| 2026-09-27 07:14 | PASS | 1.25 | 0 % | 37 |
| 2026-09-27 23:42 | PASS | 1.28 | 0 % | 47 |
| 2026-09-30 15:37 | PASS | 1.25 | 3 % | 36 |
| 2026-10-01 09:02 | PASS | 1.27 | 3 % | 31 |
| 2026-10-02 12:59 | PASS | 1.26 | 0 % | 36 |
| 2026-10-03 09:33 | PASS | 1.21 | 0 % | 42 |
| 2026-10-04 03:28 | PASS | 1.28 | 0 % | 44 |
| 2026-10-04 22:08 | FAIL, VOID | 0.88 | 57 % | 21 |
| 2026-10-05 11:25 | PASS | 1.25 | 0 % | 37 |
| 2026-10-06 01:15 | PASS | 1.24 | 0 % | 35 |
| 2026-10-06 18:26 | PASS | 1.33 | 0 % | 46 |
| 2026-10-07 13:22 | PASS | 1.25 | 0 % | 34 |
| 2026-10-08 15:52 | PASS | 1.23 | 0 % | 37 |
| 2026-10-09 12:46 | PASS | 1.29 | 0 % | 43 |
| **2026-10-11 18:32** | **PASS** | **1.27** | **0 %** | **36** |
| **2026-10-12 16:58** | **PASS** | **1.31** | **0 %** | **37** |

After the baseline, 19 probes: 17 PASS, 1 FAIL and 1 FAIL that is VOID.

The two failures, as recorded. 2026-09-24: p25 held at the baseline's 1.24 GB/s and the slow-window share (3 of 22 windows, 14 %)
broke the 10 % ceiling, after two days of about 8 TB of writes with no TRIM; the re-probe after TRIM and an idle period passed on
2026-09-25 (`docs/notes/drive_case_2026-09-22.md`, sections 6 and 7). 2026-10-04 22:08: the probe ran on top of 361 GB of LMCache
residue, with the tier 85 % full, and is VOID by the user's decision of 2026-10-05 (`data/drive_probe_voided.json`); since then
the probe clears the residue before every run.

## What this supports, and what it does not

* It supports: at the working footprint, with the tier's own I/O pattern, the drive was not slower on 2026-10-11 or on 2026-10-12
  than at its first probe, at 89 % and 93 % wear. Wear did not slow it between 2026-09-20 and 2026-10-12.
* It does not by itself cover the LMCache tier-cost arms that ran before the baseline existed (T44 and T46 on 2026-09-05 and
  2026-09-06, T49c11, T76 and T53 up to 2026-09-11). Those arms ran on the same drive at lower wear; the argument for them is the
  model dependence on the same drive (C5's text: the tier costs Llama-2 and helps Qwen2.5, also with Qwen's reads on the device,
  T96), not these probes.
* "Day-0 baseline" in the 10-12 gap text means this first probe; the drive has no factory-fresh reading.
