# T143 — the Qwen coin with the page cache evicted (registered 2026-10-05, before any arm ran; the user's "ok" 20:5x)

**The question.** T137's coin said that on Qwen2.5 loading a cached hit is faster than recomputing it at every hit length
(d/se between −4.3 and −11.5 at the anchor load on hits with SSD chunks). Where did those loads come from?

**What the block layer says about T137 (re-read 10-05 from `tools/device_reads.sh`'s per-arm counters and LMCache's own
"Retrieved … size" lines; `tools/t143_analysis.py lm_d1 lm_d2` prints it).**

| T137 arm (anchor, B=4) | SSD bytes the coin's loads retrieved | read from the device | share |
|---|---|---|---|
| qxs (hits 768 / 1,536) | 4.5 GB | 0.0 GB | 0.00 |
| qs (hits 1,536 / 3,328) | 23.7 GB | 0.0 GB | 0.00 |
| ql (hits 3,328 / 6,656) | 75.2 GB | 14.9 GB | 0.20 |
| ql8 (hits 3,840 / 7,936) | 94.9 GB | 25.6 GB | 0.27 |

For comparison T136's Llama-2 arms: 0.67 (xs), 0.82 (s), 0.81 (l), 0.83 (l8). The engine's memory scope (120 GB) holds most
of a Qwen arm's files (38–210 GB written per arm), so most of T137's "disk" loads were served by the page cache. (This
corrects `results/notes/load_anatomy_2026-10-05.md`, which said the device read 0.0 GB on EVERY T137 arm and that the page
cache served about three fifths of Llama-2's loads; that note mixed the xs arm's counters with the long arms' loaded bytes.)
T96 answered the same doubt at the arm level (page cache bounded by the scope: the device served 82 % and the tier still
won by 2,340 ms). T143 is the coin itself, per hit, with the loads read from the device.

**Treatment.** T137's runner and cells for two lengths — s (hits of 1,536 / 3,328 tokens, `hiloc4800QS`) and l (3,328 /
6,656, `hiloc4800`) — × load {anchor: up to 8 offered; deep waiting: up to 32} × B {4, 8}: 8 cells, 1,000 requests each,
coin P(load) = 0.5 keyed on the request. Two sessions: k1 (seed 149, forward), k2 (seed 150, reverse). The one difference:
`tools/pagecache_evictor.py` runs for the whole arm on the tier's directory (each settled file is flushed and dropped from
the page cache; a file a load read back is dropped again on the next pass). Llama-2 is NOT run: its loads were already
81–83 % device-served, and a long-hit arm writes ≈ 2.2 TB to the drive.

**Quantity.** d = mean TTFT(loaded) − mean TTFT(recomputed) on hits with SSD chunks (hS > 0), per cell; interval d ± 1.96 se.

**Prediction.** At the anchor load loading is still faster in every cell. Arithmetic: the idle drive reads 6.11 GB/s, 9.4 µs
per Qwen token (57,344 B); recomputing one costs 280–324 µs; a Qwen arm writes 0.13–0.14 GB/s, so the drive is close to
idle when a load arrives.

**Verdict (anchor cells only).**
* **CONFIRMS** "loading wins on Qwen2.5 with the loads read from the device": in both sessions at least 3 of the 4
  anchor-load cells have d wholly below zero and none has d wholly above zero.
* **REFUTES** it — T137's sign was the page cache's: in both sessions at least 2 of the 4 anchor-load cells have d wholly
  above zero.
* **INCONCLUSIVE** otherwise.
* The deep-waiting cells are tabulated and not judged. **Power check (the one T141's registration lacked):** in T137's
  banked arms of the same cells d/se on SSD hits was −4.3 to −11.5 at the anchor load, and −0.5 to −2.6 under deep waiting
  (intervals ± 800 to ± 1,550 ms). A criterion on the deep-waiting cells would be decided by noise.
* Reported, not judged: the per-token gap g against T137's g in the cell of the same name; LMCache's own retrieve cost per
  token on the loaded SSD hits (T137: 7 µs/token, memory speed).

**VALID per arm** as T136's coin arm (banked, the rule and coin banners, measure mode, the worker deciding nothing, a fresh
split, p within 100–1,000 µs/token, both coin sides present, the feed joined) AND ≥ 15 hits with SSD chunks per coin side
(T137: 195–311) AND **the loads were the device's**: the evictor ran and evicted, and the device read at least 80 % of the
SSD bytes the coin's loads retrieved. In the runner: the evictor's self-test on the tier before the session, a check by
effect at each 300-request milestone, and an arm whose evictor did not evict is not banked.

**What the evictor changes besides the page cache.** It forces each settled file out to the device (fsync and msync) instead
of leaving that to background writeback, so the same bytes are written a little earlier; it takes one niced CPU core; it
never deletes or writes into a tier file. It does not touch the engine or LMCache: no serving-path change.

**Chain.** `scripts/gated_t143_launch.sh` waits for `=== T142 FINISHED`, runs the full suite at the chain gate, then k1 and
k2 (≈ 5 h each). Reader: `tools/t143_analysis.py lm_k1 lm_k2`.
