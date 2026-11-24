# T155 step a, the co-tenant probe: PASS (2026-10-12 22:58 to 23:05, no engine)

Registration: `docs/notes/t155a_cotenant_probe_2026-10-12.md` (branch t155, merged at T154's end). Tool:
`tools/cotenant_probe.sh` (log `logs/t155a_cotenant_probe.log`, result `logs/t155a_cotenant_probe.json`, run
t155a_20261012_225800_3367051). The Crucial tier drive (serial 22333AE0D6F7) at 94 % of its rated wear, scratch emptied first.

**The question.** Can a second writer on the tier's SSD (a co-tenant) slow an LMCache disk hit's load for Qwen2.5-7B below the
rate at which recomputing it is faster? Qwen2.5's KV is 57,344 B per token and its recompute price under load about 260 us per
token, so the flip rate is about 220 MB/s per load.

**How a load is read.** As LMCache 0.5.4 does (batched_get_blocking): 4 threads, one buffered open() and readinto() per chunk
file; a chunk is 256 tokens x 57,344 B = 14,680,064 B with no header; a 4,800-token hit is 18 full chunks. 40 hits, each read
once per phase with its files dropped from the page cache first (device share 1.00 in every phase).

**The writer.** A separate process, 4 threads writing 8 MiB files with O_DIRECT, paced to 250 or 500 MB/s or unpaced (max).

## Result

| phase | writer during the loads | loads | median load rate | p25 / p75 | below the flip rate |
|---|---|---|---|---|---|
| 0 | 0 MB/s | 40 | 4,501 MB/s | 4,454 / 4,546 | 0 % |
| 250 | 249 MB/s | 40 | 4,047 MB/s | 3,903 / 4,121 | 0 % |
| 500 | 499 MB/s | 40 | 3,504 MB/s | 3,323 / 3,574 | 0 % |
| max | 1,012 MB/s | 36 (time cap) | 39 MB/s | 38 / 40 | 100 % |
| 0, after | 0 MB/s | 40 | 4,525 MB/s | 4,467 / 4,578 | 0 % |

**VERDICT: PASS.** (A) the no-writer median, 4,501 MB/s, is above twice the flip rate (440 MB/s); (B) at the unpaced writer the
median falls to 39 MB/s, below the flip rate. After the writer stopped the drive recovered (4,525 MB/s). Writes: 413.0 GB.

## What it says

* **A cliff, not a slope.** A writer at half the drive's sustained write speed costs the reads about a fifth (4,501 to 3,504
  MB/s); a writer at its full speed (about 1,012 MB/s) cuts them more than a hundredfold, to 39 MB/s. The faster path for a
  Qwen2.5 hit flips with the drive's state: at 4,501 MB/s a 4,800-token load takes about 60 ms against about 1.25 s to recompute;
  at 39 MB/s it takes about 6.8 s.
* **The same cliff explains Llama-2.** Llama-2's own write stream at the anchor load is about 1 GB/s (T144), the rate at which
  this drive's reads collapse; that is why loading loses there and ties when the drive is idle (T144, T145).
* **Step b is worth building:** a GPU run on Qwen2.5 with the writer switched on and off inside each arm, never-load,
  LMCache's always-load and the rule. Its design must keep the rule measuring through the off phases (a rule whose rate froze
  low would stay never-load, the trap of T108), and must evict the page cache (on Qwen the page cache served most loads, T137).
