# T96 — Qwen beyond the page cache: the tier still helps with its reads on the device

**Banked Sun 2026-09-20 01:14** (Crucial, LMCache 0.5.4, Qwen2.5-7B TP1, disk 1 x 400 GB, conc 8, 1,000 requests per rung, ONE
session, three arm verdicts PASS, every effect gate PASS, drive and GPU keepers watching; runner `scripts/t96_qwen_pagecache.sh`,
analysis `tools/t96_analysis.py`, chain log `logs/t96_qwen_pagecache_chain.log`).

## Why it ran

Every Qwen result (T53, T84, T87) carried one caveat: *the device saw ~0 GB of reads*. The engine's systemd scope was capped at
120 GB and the host page cache grew from ~46 GB to ~166 GB inside each disk arm, so every hit was served from RAM and the "SSD
tier" was host memory. The two-model figure (the tier COSTS +3,373 ms on Llama-2 and HELPS −2,388 ms on Qwen: the sign is KV bytes
per token) was therefore confounded with "Qwen's hot set fits in RAM". T96 is T53's three rungs with the scope held to
`MemoryHigh=44G` / `MemoryMax=56G`, the same ceiling on every rung.

## The bound, as measured (not as planned)

The engine's own footprint was far smaller than budgeted: **anon 2.8 GB + shmem 16.0 GB** (LMCache's pinned CPU pool) at startup on
all three rungs, so the startup check passed with room to spare. Through the disk arm the scope's `file` sat at **40.5–40.7 GB**, i.e.
**~24.6 GB of true page cache** (file minus shmem) against T53's ~120 GB, with **34,230 `high` events** by the end of the arm —
the ceiling was reclaiming continuously. Host `Cached` ended the disk arms at ~90 GB (T53: ~166 GB).

## Result (verbatim from the analysis; second minus first, NEGATIVE = second faster)

    (T96) QWEN BEYOND THE PAGE CACHE (Crucial, LMCache 0.5.4, 1,000 requests each, same session, engine scope MemoryHigh 44G).
      second minus first; NEGATIVE = second faster. Registered: VALID iff device reads >= 50% of the disk-attributable load;
      t1 < 0 -> the tier's sign is KV size (the two-model figure stands); t1 > 0 -> it was the page cache (a working-set story).
      Reference, cross-session, cache unbounded (T53): cpu-only 6,068 / disk 3,677 / disk+rule 3,657 ms; device reads ~0 GB.
      lm_pc1_cpuonly        (cpu-only    ) mean ttft   6051 ms  device read    0.0 GB / wrote    0.0 GB  hit 1.05 M tokens, loaded 0.83 M
      lm_pc1_disk           (+disk       ) mean ttft   3706 ms  device read  120.2 GB / wrote  173.0 GB  hit 3.60 M tokens, loaded 3.38 M
      lm_pc1_disk_wait      (+disk +RULE ) mean ttft   3728 ms  device read  117.4 GB / wrote  172.9 GB  hit 3.60 M tokens, loaded 3.38 M
      t1 cpu-only -> +disk              -2340 +/- 56   t=-41.5 n=998
      t2 disk -> +WAIT RULE               +19 +/- 11   t= +1.7 n=997
      t3 cpu-only -> disk + RULE        -2315 +/- 57   t=-40.9 n=997
      VALIDITY: the disk arm loaded 3.38 M tokens vs 0.83 M in cpu-only -> 146.4 GB attributable to the disk tier; the device read 120.2 GB = 82%
      the wait rule declined 0 of 627 disk hits (0%) with reads on the device (T53, cache unbounded: 0%)
      VERDICT: VALID (82% of the disk-attributable load came off the device) and t1 < 0: the tier STILL HELPS on Qwen with its reads on the device. The sign is the model's KV bytes per token; the two-model figure stands.

## Reading

* **VALID by the registered rule**: the disk arm loaded 3.38 M tokens against 0.83 M in cpu-only, so 146.4 GB is attributable to the
  disk tier, and the device read **120.2 GB = 82 %** of it (T53's disk arm: 19.7 GB; T87's: 20 GB, ~10 %).
* **The tier still helps with its reads on the device: t1 = −2,340 ± 56 ms (t −41.5)**, against −2,388 ± 60 with the cache unbounded
  (T53). The sign on Qwen is the model's KV bytes per token, not the host's RAM. **The two-model figure stands** and the page-cache
  caveat on every Qwen number can now cite this run.
* **The rule is still silent and still free**: 0 of 627 priced hits declined, t2 = +19 ± 11 (ns). With reads on the device its price
  still says every hit pays (last decision: wait 100 ms vs recompute 1,597 ms), which is the correct answer on a 56 KB/token model.
* Device writes 173.0 GB (T53: 169.8): the ceiling did not change the write volume.

## Caveats, stated

* All three pairs carry `PAIRING WARN — code_version e62f069, but the tree was dirty`. The dirt was UNTRACKED files only: each rung's
  own banked result file was still uncommitted when the next rung started (the session that would have committed them between arms was
  disconnected from 23:25), plus, for a minute before the first rung, an agent's stray note that was moved out. No tracked file differed
  and check 9 (serving-path files) passed. The arms are reproducible from e62f069.
* The ceiling also throttles writeback (dirty pages count against it), so it changes the store path as well as the read path — what a
  host with less RAM would see. Write volume was unchanged; store failures 0.
* ~24.6 GB of cache is more than the 12–16 GB planned (the footprint estimate was conservative). 82 % off the device clears the
  registered 50 % bar; a tighter ceiling (MemoryHigh ~32G) would push it higher and is a one-line change if a reviewer asks.
* One workload (hiloc4800), one session, one drive.
