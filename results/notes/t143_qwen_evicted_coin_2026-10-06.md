# T143 — the Qwen coin with the page cache evicted: CONFIRMS (2026-10-06, two sessions, 16 arms VALID)

Registration: `docs/notes/t143_qwen_evicted_coin_2026-10-05.md` (before any arm ran). Sessions k1 (seed 149, forward,
02:04–06:42) and k2 (seed 150, reverse, 07:08–11:47), Qwen2.5-7B, one GPU, T137's s and l cells × load {anchor, deep
waiting} × B {4, 8}, with `tools/pagecache_evictor.py` keeping the tier's files out of the page cache for the whole arm.
Reader: `tools/t143_analysis.py lm_k1 lm_k2`.

## The treatment did what it is for

| | T137 (the same cells, no evictor) | T143 |
|---|---|---|
| share of the SSD bytes the coin loaded that the device served | 0.00 (s cells), 0.20 (l cells) | **1.00–1.02 in all 16 arms** |
| the tier's files resident in the page cache at the end of an arm | most of them | 0 % (0.3–0.5 GiB of 85–163 GiB) |
| LMCache's own retrieve cost on loaded SSD hits, median | 7 µs per token | 17–18 µs per token |

The evictor dropped 111 GiB per s arm and 239 GiB per l arm; it reported a file still resident after its calls on 206
passes over the 16 arms (flushed and dropped on the next pass) and none at the end of any arm. Its self-test passed on the
tier before each session. The tier was empty before every arm (855G free).

## The registered quantity: loaded − recomputed on hits with SSD chunks, ms (anchor load; 95 % interval)

| hits (tokens) | B | session k1 | session k2 | per token, k1 / k2 | T137, per token |
|---|---|---|---|---|---|
| 1,536 / 3,328 | 4 | −535 [−741, −329] | −490 [−701, −280] | −230 / −212 | −234 |
| 1,536 / 3,328 | 8 | −542 [−664, −420] | −567 [−684, −449] | −233 / −246 | −276 |
| 3,328 / 6,656 | 4 | −1,331 [−1,692, −971] | −1,026 [−1,384, −668] | −292 / −226 | −271 |
| 3,328 / 6,656 | 8 | −1,135 [−1,352, −918] | −1,036 [−1,260, −812] | −249 / −228 | −260 |

**VERDICT: CONFIRMS — loading wins on Qwen2.5 with the loads read from the device.** In both sessions all four anchor-load
cells have the interval wholly below zero (the registration asked for three of four). Over the eight anchor cells the mean
gap is **−240 µs per token** against −260 in T137's cells of the same names: reading from the device instead of memory
costs the load about 10 µs per token (17–18 against 7), which is the drive's idle read cost (9.4 µs per Qwen token at
6.11 GB/s), and leaves the result where it was.

Deep waiting, tabulated and not judged (the registration's power check): −806, −695, −2,613, −2,270 ms in k1 and −108,
−191, −603, −567 in k2 — the same sign in all eight cells, the interval clear of zero in two.

## What it means for the claims

* The objection "T137's result is the page cache's" is answered at the coin level: on Qwen2.5 the sign and, within noise,
  the size of the gap do not depend on whether a load comes from memory or from the device — on THIS drive, whose idle read
  costs a Qwen token 9.4 µs against 262–347 to recompute it.
* It is a statement about a drive that is close to idle when a load arrives: a Qwen arm writes 0.13–0.14 GB/s. Llama-2's
  arms write about 1 GB/s and its loads lose (T136); Llama-3's write about 0.27 GB/s and its loads win (T142, session j1).
  The sign follows what the tier's own traffic leaves of the drive, not the page cache.
* Slide 8 (the user's go, 10-06): the Qwen card and the paragraph cite this instead of the device share and T96.

## Not done

Llama-2 with the evictor (its loads were already 0.67–0.83 device-served; a long-hit arm writes 2.2 TB). The xs and l8
lengths. A drive that is busy for other reasons.
