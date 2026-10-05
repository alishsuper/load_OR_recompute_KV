# The anatomy of one load — where a loaded hit's time goes (2026-10-05, off-GPU, banked coin arms, EXPLORATORY)

**Why.** The objection a reviewer will raise: "you measured LMCache's implementation, not a property of tiered KV caches."
For every coin-LOADED hit in T136 (Llama-2) and T137 (Qwen2.5) the serve log holds LMCache's own line — `Retrieved N tokens …
size S gb, cost C ms`, per rank — the decision line, and the TTFT feed. Script: `results/notes/scripts/load_anatomy.py`.
Long hits only (3,328–7,936 tokens), per hit token.

> **CORRECTED 2026-10-05 21:45 (the same day).** The first version of this note said the device read 0.0 GB on every T137
> arm and that the page cache served about three fifths of Llama-2's loads. Both were wrong: it had set the xs arm's device
> counters (97.8 GB read, 362 GB written) against the long arms' loaded bytes. Per arm, the share of the SSD bytes the coin's
> loads retrieved that the DEVICE served (the block layer's counters over LMCache's own "Retrieved … size" times each hit's
> SSD share; anchor load, B=4, session 1; `tools/t143_analysis.py lm_d1 lm_d2` prints Qwen's):
>
> | hits (tokens) | Qwen2.5 (T137) | Llama-2 (T136) |
> |---|---|---|
> | 768 / 1,536 | 0.00 (0.0 of 4.5 GB) | 0.67 (97.8 of 145.4 GB) |
> | 1,536 / 3,328 | 0.00 (0.0 of 23.7 GB) | 0.82 (274.4 of 335.9 GB) |
> | 3,328 / 6,656 | 0.20 (14.9 of 75.2 GB) | 0.81 (484.2 of 595.9 GB) |
> | 3,840 / 7,936 | 0.27 (25.6 of 94.9 GB) | 0.83 (526.4 of 630.5 GB) |
>
> So the page cache served ALL of Qwen's short-hit loads and 73–80 % of its long-hit loads (the device 0–27 %); on Llama-2
> it served 17–33 % and the device the rest. A long-hit Llama-2 arm writes 2,228–2,849 GB to the drive (≈ 1 GB/s for the
> whole arm), not 362. Sections 1–3 and the claims below are rewritten accordingly; the tables of costs are unchanged.
> T143 (registered 10-05) repeats the Qwen coin with the tier's files evicted from the page cache.

## The table (µs per hit token; means over both sessions' arms)

| model, load, B | recompute price p | drive's idle floor | LMCache's retrieve: mean (p50 / p90) | what the request paid: p + g (g = the coin's gap) |
|---|---|---|---|---|
| Llama-2, anchor, B=4 | 320 | 85.8 | 656 (380 / 1,556) | 684 (g +363) |
| Llama-2, anchor, B=8 | 469 | 85.8 | 654 (363 / 1,592) | 801 (g +332) |
| Llama-2, deep, B=4 | 351 | 85.8 | 666 (351 / 1,583) | 609 (g +258) |
| Llama-2, deep, B=8 | 500 | 85.8 | 662 (347 / 1,600) | 729 (g +228) |
| Qwen2.5, anchor, B=4 | 280 | 9.4 | 8 (7 / 17) | 30 (g −250) |
| Qwen2.5, anchor, B=8 | 321 | 9.4 | 8 (7 / 17) | 70 (g −251) |
| Qwen2.5, deep, B=4 | 278 | 9.4 | 8 (7 / 17) | 27 (g −251) |
| Qwen2.5, deep, B=8 | 324 | 9.4 | 8 (7 / 17) | 36 (g −289) |

The drive's idle floor is KV bytes per token over its measured read ceiling (6.11 GB/s, the roofline note).

## What it shows

**1. On Qwen2.5 the page cache served most of the coin's loads.** On the short-hit arms the arm verdicts say
`device: read 0.0 GB` (38–89 GB written per arm: the engine's 120 GB memory scope holds all of it); on the long-hit arms the
device served 20–27 % of the SSD bytes loaded (172–210 GB written per arm). LMCache's retrieve costs 7–8 µs per token — the
idle drive's own floor is 9.4, so memory and the idle device are close here — and the request pays about 30–70 µs per token
for a loaded hit against 280–324 to recompute. **T137's and T140's "loading wins at every length on Qwen" is, for the most
part, a result about loads from memory.** That the sign holds on the device is T96's result, at the arm level: with the page
cache bounded (MemoryHigh 44 G) the device served 82 % of the tier's bytes and the tier still won by 2,340 ms on 6,800-token
prompts.

**2. On Llama-2 a load is one of two things.** The retrieve cost is not one number with a tail; it is two populations:

| arm | p10 | p25 | p50 | p75 | p90 | share slower than 500 µs/token |
|---|---|---|---|---|---|---|
| lm_c1l_s8b4 | 49 | 174 | 339 | 1,182 | 1,559 | 37 % |
| lm_c2l_s8b4 | 50 | 162 | 292 | 1,036 | 1,594 | 39–44 % |
| lm_c1l_s32b4 | 49 | 177 | 327 | 1,229 | 1,640 | 37–39 % |

The fastest tenth runs at ≈ 5 GB/s per rank — more than the drive's ceiling of 6.11 GB/s can give two ranks at once: those
are the page cache, which served 17–19 % of the SSD bytes on these arms. The rest came from the device, at anything from
≈ 170 µs per token (the drive momentarily free) to 1,000–1,600 (0.16–0.3 GB/s per rank). **That is not the drive's idle
ceiling and it is not mainly software: it is the drive under the tier's own traffic.** Every request stores its new KV —
≈ 1 GB/s of writes through a long-hit arm (2,228 GB in 2,252 s on lm_c1l_s8b4) — and the footprint probe —
the same drive, the tier's own I/O pattern, no engine — reads ≈ 0.6 GB/s in total beside ≈ 0.6 GB/s of writes in its steady
state. 524,288 B per token over 0.6 GB/s is ≈ 870 µs per token.

**3. So the Llama-2 result is the mean of a mixture** — of loads that found the drive free (or, for about a fifth of the
bytes, the page cache) and loads that queued behind the arm's own writes. The first kind tie or beat the recompute price
(p50 ≈ 300–380 against p = 320–350 at B=4); the second cost three to five times it. The mean (≈ 660) is above p, which is what the coin
measured (+238 to +363 µs per token). The rule's history says the same thing from the other side: priced with bytes over a
rate it lost (T108); priced with the measured wait of finished loads it tied and won (T110, T118).

**4. Beyond LMCache's own retrieve the request pays little:** the difference between what the request paid and the retrieve's
mean is −58 to +147 µs per token on Llama-2 and 19–62 on Qwen — small against the retrieve itself on Llama-2, and the whole of
the (small) cost on Qwen.

## What it means for the claims

* "You measured LMCache's implementation": for the most part, no. The expensive loads are the drive's mixed read/write rate at
  the tier's footprint — a property of any tier that stores what it serves — and the cheap ones are the drive when it is free, or the page cache. What IS
  the stack's is the blocking retrieve on the engine's step and the page cache being an unaccounted fourth tier.
* **The page cache is a tier nobody configured.** Its size is the engine's memory scope minus the engine. It served all of
  Qwen's short-hit loads, 73–80 % of its long-hit loads and 17–33 % of Llama-2's in these arms. A result stated for "the SSD tier" must say how much of it was
  the device (the arm verdict's `device: read` line does).
* **My sentence of this morning — "one effective load rate of about 0.8 GB/s reproduces both models" — matched the two means by
  accident.** Qwen's loads run at ≈ 7 GB/s, mostly from memory; Llama-2's are a mixture whose mean is ≈ 0.8 GB/s. T142's registered
  predictions (loading faster at the anchor load on Llama-3, a per-token gap between the two models) stand as registered, but
  the 164 µs/token figure is the mixture's mean under the assumption that Llama-3's arms split like Llama-2's; an arm that
  writes ≈ 214 GB will be more memory-served than one that writes ≈ 414 GB. The device-read share per arm is read with it.
* **T141 (the A100 pod) as built would measure memory, not the disk:** an 80 GB tier fits the pod's 128 GiB memory limit. The
  disk arithmetic (51 / 102 / 154 µs per token) only applies if the tier's files leave the page cache. The sessions wait for a
  page-cache evictor on the tier's files; the one-cell smoke is still a valid plumbing check.

## Caveats

The device's share is measured per arm (the block layer's counters); WHICH loads the page cache served is inferred from the
spread of retrieve cost, not observed per load. The probe's mixed-load rate is from the probe, not from inside an arm. Exploratory; not registered.
