# What makes the T500 busy: the job of the SSD-busy phases (calibration, 2026-12-16, no engine)

The tier drive is the Crucial T500 2 TB since 2026-12-16 13:01. The SSD-busy phases of the dynamic runs need another job beside which a load
is no longer worth it: under the break-even rate, 270 MB/s for Llama-3.1-8B. Each row is the local tier's load (one hit of 13 files of
16 MiB, 4 threads, one buffered read a file as LMCache does, dropped from the page cache before) repeated beside the job.

## 1. The writer (`cotenant_probe.py writer`, not paced; 300-360 s a level)
| writers | our loads, median MB/s | under 270 MB/s | the job writes, MB/s |
|---|---|---|---|
| 0 | 3,707 | 0 % | 0 |
| 1 | 2,565 | 2 % | 4,232 |
| 2 | 2,504 | 20 % | 3,934 |
| 3 | 1,131 | 19 % | 2,838 |
| 1, 1,000 GB of other data on the drive | 2,762 | 2 % | 2,803 |
| 2, 1,000 GB of other data on the drive | 2,449 | 9 % | 3,951 |

No level holds the loads under the break-even: they fall under it only after about 700-900 GB of writes, and not steadily. After the
400 GB write test before it, the drive read at 300-510 MB/s for about 75 s and was back at its quiet rate after 120 s.

## 2. A job that reads (`read_cotenant.py`: random 1 MiB direct reads from 64 GB of its own; 75 s a level)
| job | our loads, median MB/s | p10-p90 | under 270 MB/s | the job moves, MB/s | the drive's mean read, ms |
|---|---|---|---|---|---|
| none (first) | 5,068 | 4,884-5,272 | 0 % | 0 | 0.15 |
| 16 threads | 402 | 360-419 | 0 % | 4,584 read | 2.9 |
| 32 threads | 339 | 212-419 | 23 % | 4,643 read | 6.3 |
| 64 threads | 176 | 88-269 | 89 % | 4,763 read | 12.9 |
| **128 threads** | **34** | 24-78 | 100 % | 4,859 read | 26.6 |
| 16 threads of synced 64 KiB writes | 230 | 194-285 | 85 % | 188 written | 4.0 |
| 64 threads of synced 64 KiB writes | 199 | 178-217 | 100 % | 230 written | 4.7 |
| none (last) | 5,074 | 4,898-5,279 | 0 % | 0 | 0.15 |

## 3. The choice: 128 reading threads
- A load beside it reads 34 MB/s, the level of the SSD-busy phases of the earlier dynamic runs (14-34 MB/s in the traces' logs).
- It is steady, and the drive is back at its quiet rate as soon as it stops.
- What it stands for: a backup, or another job loading a data set or a model. Not tested here: a neighbour that writes.
- It is the level for the LOCAL tier's loads. The cache server reads a chunk in one large request and needs 512 threads for the same
  effect (`docs/notes/network_busy_cache_drive_2026-12-15.md`, section 10).
- **Not comparable** with the dynamic runs up to 12-16, whose SSD-busy job was the writer, on another drive. Every arm is read against
  the arms of its own session.

Set by `RLKV_COTENANT_SSD_JOB=reads` (`RLKV_T282_SSD_JOB=reads` on the network runner); the writer stays the default. The drive counts as
busy at a mean read of 5 ms or more: 26.6 ms here against 0.15 ms quiet, so that threshold stays.
