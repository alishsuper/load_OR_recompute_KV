# T155 step a: the co-tenant probe (registered 2026-10-12, before it ran)

No engine, no GPU. Tools: `tools/cotenant_probe.sh` (guards, then the run) and `tools/cotenant_probe.py` (the probe, the
writer, the verdict). Tests: `tests/test_cotenant_probe.py`. Built on branch `t155`; nothing here touches the serving path.

## The question

Can a second writer on the tier SSD (a co-tenant) slow the reads of an LMCache disk hit for Qwen2.5-7B below the rate at
which recomputing the hit would be faster?

If it cannot, then on Qwen2.5 loading a disk hit always beats recomputing it, whatever else shares the drive, and the
fetch-or-recompute rule (C10) has nothing to decide there. If it can, a GPU run on Qwen2.5 with a co-tenant writer is
where the rule can show what it is worth.

## The flip rate

* One Qwen2.5-7B token's KV: K and V, 28 layers, 4 KV heads, head size 128, 2 bytes = 2 x 28 x 4 x 128 x 2 = **57,344 B**.
* Recomputing one token under load costs about **260 us** (measured).
* A load of N tokens takes N x 57,344 B / r at a read rate r; recomputing them takes N x 260 us. Loading wins while
  r > 57,344 B / 260 us = **220.6 MB/s**. That is the FLIP rate, registered as **220 MB/s** (a parameter of the verdict,
  printed in the log header). It does not depend on the hit's length.

## What LMCache 0.5.4 does when it loads a disk hit (and so what the probe's reader does)

From the installed package (`.venv_lmcache/.../lmcache/v1/storage_backend/local_disk_backend.py` unless named):

* The live path is `LMCacheEngine.retrieve` -> `StorageManager.batched_get` -> `LocalDiskBackend.batched_get_blocking`
  (line 452). It hands all of a hit's chunk files to one thread pool of `disk_io_threads` workers (line 167, default
  `_DEFAULT_THREAD_COUNT = 4` at line 38) with `self._read_thread_pool.map(...)` (line 486).
* Each chunk file is read whole, in one call, through the page cache: `read_file` (line 743), the non-O_DIRECT branch at
  lines 755 to 756, `with open(path, "rb") as f: f.readinto(buffer)`. O_DIRECT is used only if `extra_config` sets
  `use_odirect`; no runner passes an `extra_config`.
* A chunk file is the raw KV bytes with no header: `write_file` (line 722) writes `memory_obj.byte_array`, whose length is
  the logical size (`memory_management.py` lines 867 to 872), with a buffered `open(path, "wb").write`.
* Chunk size 256 tokens (`config.py` line 90; no runner sets `LMCACHE_CHUNK_SIZE`, the runners only read it in their
  preflight). So one Qwen2.5 chunk file is 256 x 57,344 = **14,680,064 B (14 MiB)**.
* Only full chunks are stored (`save_unfull_chunk` defaults to False, `config.py` line 385; `token_database.py` lines 347
  to 353). The hit of a 4,800-token prompt is therefore **18 files, 264.2 MB** (4,608 tokens), not the 275 MB the whole
  prompt's KV would take.
* The retrieve is blocking: one request's load finishes before the next starts. Inside one load the 18 files are read by
  the 4 threads at once, so "one load at a time" is right and "one file at a time" would not be.

The probe copies exactly this: one load at a time, 4 threads, one `open()` + `readinto()` per 14 MiB file into staging
buffers allocated and touched once. `tests/test_cotenant_probe.py` checks these lines against the installed LMCache, so an
upgrade that changes them turns a test red before the probe measures the wrong thing.

## Design

* **Read set.** 40 hits of 18 chunk files each (10.6 GB), written the way LMCache writes them (buffered), fsynced, and
  dropped from the page cache. Every file has its own first page of random bytes.
* **The co-tenant.** A separate process (so it never shares the reader's interpreter lock) writing 8 MiB files with O_DIRECT
  from 4 threads: create, write, close, and unlink the oldest once its files pass 100 GB. One shared schedule paces the
  threads to a target rate; at "max" it is not paced. It stops on SIGTERM, when its parent dies, or at its byte budget, and
  removes its own files.
* **Phases.** Writer rate 0 (no writer), 250 MB/s, 500 MB/s, max, then 0 again (the after-control, reported and not
  judged). Each phase: start the writer, wait 30 s, then 40 loads (each hit once, in a seeded order), then stop the writer.
  A phase stops early after 240 s of loads.
* **One load.** Drop the hit's 18 files from the page cache (posix_fadvise DONTNEED) and ask the kernel again (mincore)
  that none of their pages is left; read the 18 files in LMCache's pattern; record the wall time, the rate (264.2 MB / wall
  time), and the device share: how much of the load `/proc/self/io` says the device served (1.0 means every byte came from
  the drive). Drop the files again.
* **Per phase, one log line:** the writer's achieved rate during the loads, the median, p25 and p75 load rate in MB/s, the
  share of loads below the flip rate, the median device share. The JSON keeps every load.
* **Also recorded:** the drive temperatures from `logs/nvme_temp.csv` before and after each phase, the writer's bytes and
  errors per phase, the total written.

## The verdict (registered before the run; `verdict()` in the tool, unit-tested)

* **PASS** ("step b is worth building") if both hold:
  * **(A)** the no-writer median load rate is at least 2 x FLIP = **440 MB/s** (the drive alone is clearly on the loading
    side of the line, so a drop below it is the co-tenant's doing, not a slow drive), and
  * **(B)** at some writer rate (250, 500 or max) the median load rate is below FLIP = **220 MB/s**.
* **VOID** otherwise, and the log names the condition that failed (A, B, or both) with the numbers.
* **A phase counts only if it is valid:** at least 8 loads, a median device share of at least 0.8 (the loads were the
  drive's, not the page cache's), and its writer did not stop at the byte budget before its loads ended. An invalid
  baseline fails (A); an invalid writer phase cannot satisfy (B).
* **ERROR** if the probe could not finish: an engine or a multi-arm runner appeared, the writer died, the GPU got a
  tenant, an exception, a signal.
* **Reported, not judged:** the after-control. If its median is also below FLIP the slowdown outlived the writer, so it
  was the drive's state (its write cache full, its own clean-up) rather than the concurrent writing; a PASS then still
  stands, and step b must keep its writer phases long enough to include that state.

The last line of `logs/t155a_cotenant_probe.log` is always `=== T155a FINISHED verdict=PASS ===`,
`=== T155a FINISHED verdict=VOID ===` or `=== T155a FINISHED verdict=ERROR <why> ===`.

## Cost

* **Duration:** about 5 min typical, at most about 30 min (every phase at its 240 s cap, the writer's 120 s clean-up), plus
  however long emptying the scratch directories takes.
* **Writes:** the 10.6 GB read set plus the writers: about 0.2 TB typical; at most 1.16 TB if the max writer held 3.5 GB/s
  (above the drive's 3.0 GB/s rating) through a capped phase. A hard cap of 1.4 TB on everything the probe writes, enforced
  by the writer itself.
* **Space:** 141 GB free after the scratch directories are emptied (read set, the writer's 100 GB footprint, 30 GB margin).

`python3 tools/cotenant_probe.py plan` prints these numbers without touching anything.

## Guards (`tools/cotenant_probe.sh`)

As `tools/drive_probe.sh`, and stricter:

* refuses while an engine runs, while the GPU has compute apps, while a multi-arm runner (`scripts/tNNN*.sh`) or a gated
  launcher (`scripts/gated_tNNN*_launch.sh`) is alive (either could start an engine under the probe), and while
  `logs/DRIVE_HOLD` stands;
* refuses unless the tier is the Crucial by serial (`tools/tier_ident.sh`, against `data/arm_substrate.json`) and
  `/mnt/tier/ssd_tier` is on the `/mnt/tier` mount;
* empties `/mnt/tier/ssd_tier` and `/mnt/tier/lmcache_disk` only with `tools/clear_dir.sh`, and refuses if they are not
  empty afterwards; never touches the models directory;
* holds the trim keeper (`logs/TRIM_HOLD`) for its duration and removes the hold only if it set it;
* the probe checks for an engine or a runner before every load and stops with ERROR if one appears;
* the EXIT trap stops the probe and the writer (by their own pids, never by pattern), removes the probe directory and
  writes the FINISHED line. Every pgrep literal is split so the script's own command line cannot match.

## What PASS and VOID mean for C10

* **PASS: build step b.** A GPU run on Qwen2.5 with the co-tenant writer switched on and off in phases, three arms side by
  side: never-load, always-load, and the rule. The writer rate is the one that pushed the median below FLIP here. The
  question for step b is whether the rule declines the hits that the co-tenant made slower than recompute, and loads the
  rest, so that it beats both fixed policies when the writer is on and ties always-load when it is off.
* **VOID: no step b on Qwen2.5.** The paper states the rule's tie with the best fixed policy as the result: on Qwen2.5 a
  disk hit loads faster than it recomputes even with another writer on the drive, so always-load is the best fixed policy
  there, and the rule matching it is what a correct rule should do. If (A) failed instead (the drive alone is below
  440 MB/s with this read pattern), that is itself a finding about the drive and the read pattern, and it is reported
  before anything else is built.

## What this does not answer

* **The page cache.** The probe measures loads read from the device. In the Qwen2.5 arms most "disk" loads were served by
  the page cache (T137: device share 0.00 to 0.27; T143). A PASS says the device can be pushed below FLIP; step b must
  measure the device share of its own loads, as T143 does.
* **The co-tenant is synthetic:** large sequential O_DIRECT files, not another engine's LMCache traffic (buffered 14 MiB
  writes plus reads). It is the simplest writer that can saturate the drive; a VOID with it bounds what a gentler co-tenant
  could do at the same rates.
* **One drive:** the Crucial P5 (1 TB) on `/mnt/tier`.

## How to run (not yet run)

At a quiet point, with no engine, no runner and no gated launcher alive (after T154's sessions):

    bash tools/cotenant_probe.sh

Exit 0 PASS, 3 VOID, 1 refused or ERROR. Log: `logs/t155a_cotenant_probe.log` (appended). Result:
`logs/t155a_cotenant_probe.json` (every load, every phase, the conditions, the verdict).
