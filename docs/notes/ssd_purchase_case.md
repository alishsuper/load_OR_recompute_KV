# The tier SSD: evidence, options, and a recommendation
*Written 2026-09-01 03:00 for the advisor / lab purchase decision. Every number below is from a test in this
repository and can be re-run in 40 minutes.*

## 1. What broke

Since 08-30 midday, every Llama-2 (MHA) experiment on this machine has failed: the tier's per-lookup wait climbs
monotonically through an arm (3.3 → 9.4 → 14.9 s/lookup) until the pairing guard aborts it. Nine arms were lost.
GQA experiments (Qwen, Llama-3) are unaffected — they write ~10× less to the tier.

## 2. What we eliminated, by measurement

| hypothesis | test | verdict |
|---|---|---|
| our serving-path code | ran the arm with the code at `e610477` (the commit under which six consecutive fast arms ran) | **eliminated** — old code ran *slower* (19.93 vs 9.35 at 1,200) |
| accumulated host state | warm reboot, then a full **cold power cycle** (PSU off) | **eliminated** — collapse identical after both |
| temperature | arms cold-started at 37 °C; a per-arm cool-down added | **eliminated** — cold starts collapse the same |
| CPU / memory / other tenants | governor, clocks, PSI, swap, `ps`, GPU tenants, journal | **eliminated** — all normal, no kernel faults |
| bulk PCIe/memory contention | 12.5 GB/s of GPU↔CPU copies beside the drive | **eliminated** — drive held 3.6–6.0 GB/s |
| the host in general | the same arm with the tier on the **other drive** | **eliminated** — flat (11.83 → 12.77 → 12.27 → 11.94) |

## 3. What we found: the drive degrades at the tier's working footprint

The tier's exact I/O pattern (32 threads, 8 MB O_DIRECT create/read/unlink, **400 GB** footprint — the tier's own
size), run **alone, with no GPU and no engine**, on the same drive with byte-identical parameters, three days apart:

| metric | 08-29 | 09-01 | change |
|---|---|---|---|
| mixed throughput, mean | 3.31 GB/s | **2.48 GB/s** | −25% |
| **p25 (the floor)** | 3.15 | **1.22** | **−61%** |
| p75 (the peak) | 3.67 | 3.86 | unchanged |
| read-op latency, mean | 74 ms | **242 ms** | 3.3× |
| time in deep stalls (≤ 1.0 GB/s) | 3% | **21%** | 7× |

The peak is intact — the drive still bursts to 4.8 GB/s — but it now spends a fifth of its time stalled at
0.22–0.34 GB/s with read latencies past 1 second, recurring every 60–90 s once the footprint is full. This is the
known behaviour of a consumer SSD whose SLC write cache can no longer stay ahead of folding and garbage collection
at a full working set. It explains every observation: it is *progressive within an arm* (the footprint grows as
the arm runs), *invisible to short tests* (our 20–100 GB probes never reach the failing footprint), *immune to
reboots* (it is the drive's internal state), *independent of temperature*, and *absent on GQA arms and on the
second drive*.

**The drive:** KINGSTON SFYRD2000G (Fury Renegade 2 TB, consumer), **604 TB written**, **21,603 power-on hours
(2.5 years)**, 18% of rated endurance consumed, 104 error-log entries, 28 unsafe shutdowns, 0 media errors. It is
also the OS drive, and it sits in the M.2 slot between the two GPUs. Our workload adds ~5 TB per Llama-2 arm; the
final paper run alone (~40 h) will add 50–100 TB.

## 4. Options

**Option 0 — free: move the tier to the existing Crucial P5 Plus (1 TB, 80 hours, 2% used).**
Tested tonight: stable, no degradation. But it is **slower in absolute terms** (≈12 vs the Kingston's healthy
≈6 s/lookup, measured in the 08-28 drive A/B), and switching drives is a substrate boundary — every banked number
is Kingston-based, so the headline pairs would have to be re-run on it. Usable immediately; costs experiment time
instead of money.

**Option 1 — free: write less (T21, store admission).** Already planned for scientific reasons; cuts tier writes
by up to ~92%, which delays reaching the failing footprint. A mitigation, not a fix, and it changes the workload
we are studying.

**Option 2 — buy a datacenter NVMe.** The property we need is *specified sustained* write performance that does
not collapse at high fill — real over-provisioning and a DRAM-backed FTL, which consumer drives do not have.
Prices are approximate (pre-2026 knowledge, Taiwan pricing will differ) — check locally:

| drive | part number | capacity | form factor | endurance | ~USD |
|---|---|---|---|---|---|
| **Micron 7450 PRO** | **MTFDKBG1T9TFR** | 1.92 TB | M.2 **22110** | **3,650 TBW**, 1 DWPD | 230–300 |
| Micron 7450 PRO | MTFDKBA960TFR | 960 GB | M.2 **2280** | 1,700 TBW | ~254 |
| Micron 7400 PRO | MTFDKBA960TDZ | 960 GB | M.2 **2280** | 1,700 TBW | 150–200 |
| Samsung PM9A3 | MZ1L21T9HCLS | 1.92 TB | M.2 22110 or U.2 | 1 DWPD | 180–250 |
| Solidigm D7-P5520 | SSDPF2KX019T1 | 1.92 TB | U.2 (+ ~$30 adapter) | 1 DWPD | 250–300 |
| *(not recommended)* 990 Pro / SN850X / Crucial P310 | `CT…SSD8` etc. | 2 TB | M.2 2280 | 600–1,200 TBW | 150–180 — same SLC-cliff design, would reproduce the fault |

**On the headline speed — stated honestly.** The 7450 PRO's specified sequential write is 2,400 MB/s, *below* the
Kingston's healthy 3.31 GB/s mean. That is the correct trade: 2,400 MB/s is a **specified steady-state floor**,
whereas the Kingston's figure was a burst that decayed to a 1.22 GB/s p25 with 21% deep stalls. Our arms are
bounded by the floor, not the peak — the guard fires on climbing per-lookup wait, which is a floor phenomenon.
Sequential read is specified at 5,000 MB/s, and the tier is read-dominated at serving time.

**Micron part-number decoding** (the fastest way to screen a listing): `MTFDKB**A**…` = M.2 2280 ·
`MTFDKB**G**…` = M.2 22110 · `MTFDKC**C/B/E**…` = U.3 2.5in · `CT…SSD8` = **Crucial consumer, reject**.

**Board compatibility — verified 09-01, not assumed.** The host is a Gigabyte TRX40 AORUS XTREME with four M.2
slots, three of which accept type 22110 (M2M, M2Q, M2P); only M2C_SOCKET is 2280-only. Two slots are currently
occupied (Kingston `nvme0` at `21:00.0`, Crucial `nvme1` at `22:00.0`), both linked at PCIe 4.0 x4, so **two free
slots remain and the 22110 part fits without an adapter**. The board also ships with an AORUS Gen4 AIC carrier for
four more M.2 up to 22110. No U.2 adapter is required; the U.2 rows above are alternatives on availability only.

## 4b. Follow-up tests (09-01): both free options are now ruled out

| run | mean | p25 (floor) | fast ≥1.3 | slow ≤1.0 |
|---|---|---|---|---|
| Kingston 08-29 (healthy) | 3.31 | 3.15 | 97% | 3% |
| Kingston 09-01, after 3 days of arms | 2.48 | 1.22 | 72% | 21% |
| **Kingston 09-01, after 7.5 h idle** | 2.51 | 1.64 | 78% | 19% |
| **Crucial 09-01 (nearly new)** | 1.21 | 1.21 | 3% | 7% |

* **Idle time does not repair the Kingston** — 7.5 hours of complete idleness moved it from 2.48 to 2.51 GB/s.
  There is no free scheduling fix.
* **A nearly-new consumer drive is stable but slow** — the Crucial holds a flat 1.21–1.27 GB/s with no stalls
  (which is why the experiment arm on it was flat), but that is ~⅓ of the Kingston's healthy speed. Option 0
  therefore costs roughly 3× in experiment wall-clock and still requires re-running the headline pairs.

Neither consumer drive provides what the experiments need — **fast *and* stable**. That combination is precisely
what datacenter parts specify.

* **Shrinking the tier does not help either** (tested 09-01): at 200 GB the Kingston still spends 13% of its time
  in deep stalls, and at 100 GB 9% — against 3% for the *full 400 GB* when it was healthy on 08-29. The stall
  regime is present at every usable footprint; size only modulates it. Re-scoping the experiment would buy a
  milder version of the same instability and cost a substrate boundary.

## 4c. The write dose (09-01): our workload, not the drive's age — and it constrains the purchase

The obvious objection to a wear story is that the failure looked abrupt. It was not. Nine days of `sar -d`
telemetry show the drive's slow-sample fraction (await > 200 ms under load) climbing steadily — 0% on 08-25,
then 15% · 23% · 34% on 08-26/27/28 — with no event separating the last good day from the first bad one. What
stepped was the *arms*: they crossed the guard threshold, on a drive that had been sliding for a week.

The cause is the dose. Two readings of the drive's own counter, five days apart:

| | written | power-on hours |
|---|---|---|
| 08-27 16:45 | 440 TB | 21,498 |
| 09-01 13:35 | 612.53 TB | 21,616 |

**172.5 TB in 118 hours = 35 TB/day = 17.5 drive-writes per day on a 2 TB drive.** That is **71× the drive's own
lifetime average rate**, and it is **28% of every byte the drive has ever written, laid down in 4.9 days**.
Integrating `sar` write throughput over the same window gives ~178 TB independently.

So the drive did not fail of old age at 18% rated life; it was asked to absorb five days at seventy times its
design load. **This is a workload property, and it follows us to any new drive.**

| drive | rated TBW | lifetime at our current 35 TB/day |
|---|---|---|
| Micron 7450 PRO 1.92 TB | 3,650 | **104 days** |
| Micron 7450 PRO 960 GB | 1,700 | 48 days |
| Kingston FURY Renegade 2 TB (the drive that failed) | 2,000 | 57 days |
| Crucial P5 Plus 1 TB (the spare, 4.7 TB used) | 600 | **17 days** |

The 7450 PRO is specified for 1 DWPD. We are running 17.5 DWPD. **A new drive alone buys about three months,
not years.**

**What this table is and is not.** It is a *forward* endurance budget for a new drive at our write rate. It is
**not** a post-mortem of the Kingston, which did not run out of life: it has written 612.53 TB against a
2,000 TBW rating, `percentage_used` reads **18%**, `available_spare` **100%**, `media_errors` **0**. The drive
is reliable and still perfectly serviceable as an OS disk. What we destroyed was its **speed**, not its
**endurance** — two independent axes, and it failed on the one no datasheet quotes. Keep the two arguments
separate when presenting: *why this drive died* is §3 (sustained-load performance collapse at working
footprint), and *why the next one needs headroom* is this section.

**Therefore the purchase must be paired with a write-rate reduction.** The tier currently stores every block and
fetches few — that asymmetry is what generates 35 TB/day, and it is what experiment **T21 (store admission)** was
written to address: admit blocks to the SSD tier by reuse likelihood or under a rate cap, rather than storing
unconditionally. T21 moves from the next-week queue to a **precondition of the purchase**. Whatever factor it
achieves multiplies the new drive's life directly: a 5× reduction turns 104 days into 18 months.

## 5. Recommendation

**Buy the Micron 7450 PRO 1.92 TB, M.2 22110, part `MTFDKBG1T9TFR` (~$230–300)** and use it as a dedicated tier
drive, keeping the Kingston as the OS disk. The 960 GB `MTFDKBA960TFR` (M.2 2280, ~$254) is the fallback if only a
2280 slot is free, but it is not cheaper and carries less than half the endurance — at our measured write rate
(~5 TB per Llama-2 arm) its 1,700 TBW is the weaker choice. Reasons, in order of weight:

0. **With the condition in §4c.** The drive is necessary but not sufficient: without a write-rate reduction it
   is consumed in ~104 days. Buy it *and* land T21.
1. **It is the measured fault.** One reproducible 40-minute test, two dates, one drive: the floor dropped 61% and
   stall time rose 7×. Nothing else in the machine changed.
2. **The current drive is a consumed consumable.** 604 TB written, 2.5 years, 18% of rated life — and the
   experiments still to run will write another 50–100 TB to it.
3. **Scientific validity.** This paper's central claim is about *SSD-tier behaviour*. Producing those numbers on a
   worn consumer drive with a documented performance collapse is a reviewer risk; a datacenter drive with specified
   sustained performance is defensible and is what the deployments we compare against (LMCache, MTDS) actually use.
4. **A dedicated tier drive also removes a confound** we have carried all along: the tier currently shares a device
   with the operating system, so OS I/O and the tier compete.
5. **Proportionality.** ~$230 against the GPU-months already invested, and against three days lost to this fault.

Free fallback if the purchase is refused: Option 0 (tier on the Crucial) plus Option 1 (write less), accepting a
slower substrate and re-running the headline pairs.

## 6. Sourcing in Taiwan (checked 09-01)

Consumer retailers (PChome, Yahoo, Momo) do not stock these parts — their Micron/Crucial listings are all the
`CT…SSD8` consumer line. Three channels that do:

1. **青雲國際 Albatron BMD** (`albatronbmd.com.tw`) — the official Micron/Crucial brand distributor for Taiwan,
   and it lists the 7450 series directly. **This is the first call for a quote.**
2. **大聯大 WPG Holdings** (`wpgholdings.com`) — also carries the Micron line as an authorised distributor.
3. Server-parts resellers and 露天/蝦皮 listings of server pulls. If buying used, verify on arrival with
   `sudo nvme smart-log /dev/nvmeXn1`: `percentage_used` under 10% and `data_units_written` consistent with it.

Google search strings that returned real listings: `MTFDKBG1T9TFR`, `MTFDKBA960TFR`, `Micron 7450 PRO 台灣`,
`美光 7450 企業級 SSD 代理商`. Searching the bare part number works far better than any category phrase, because
the part number appears only in genuine enterprise listings.

## 7. RECOMMENDATION WITHDRAWN (2026-09-01 21:15) — no purchase is needed

This memo asked for a datacenter NVMe. **That ask is withdrawn.** Three things changed after it was
written, all of them measured rather than assumed.

**1. The spare drive covers the entire remaining plan, with a wide margin.**

| | |
|---|---|
| Crucial P5 Plus remaining rated life | **~576 TB** |
| Remaining experiment plan — T21, T27, T26, T30, T29, T24 (13 arms) | **98 TB** |
| Plus 50% headroom for re-runs and second seeds | 147 TB |
| **Margin** | **3.9×** — it outlasts the plan by 429 TB |

That is *before* T21. A 2× write reduction takes the margin to 8×, a 5× reduction to 20×.

**2. The Crucial is not merely adequate — it is a better experimental substrate than the drive it
replaced.** T31 (09-01) ran a full Llama-2 pair on it: 4,800/4,800 requests on both arms, a flat
11.4–12.8 s/lookup on the always-fetch arm and 4.95–5.31 on the gated one, and a **shorter p99 than
the Kingston ever produced** (26.40 vs 34.90). It is ~28% slower on the mean and completely stable,
which is the trade an experiment wants: slow costs wall-clock, unstable costs validity.

**3. The part is not procurable under the lab's rules.** Established by direct search, not
assumption: PChome and Coolpc price lists were parsed in full (Coolpc: 152 SSD rows, **zero**
enterprise parts; 43 Micron/Crucial rows, all consumer). The Micron 7450 PRO in M.2 and U.3, the
Kingston DC1500M and the Samsung PM9A3 were each either unavailable or quoted above what the work
justifies. Used server pulls — the one cheap route to enterprise NVMe in Taiwan — **cannot be
reimbursed by the school**, which removes the last option.

**So the constraint is availability, not specification, and the correct response to an availability
constraint is to not need the part.** T21 (store admission) is that response, and it was already on
the critical path as the write-side half of the fetch-or-recompute decision.

**If a drive is ever genuinely needed**, the procurement path is a **new part with an invoice from a
distributor** — 青雲國際 Albatron (the Micron/Crucial distributor for Taiwan) or whichever vendor
supplies the lab's A100 servers — not retail and not a marketplace. Nothing about that is urgent.

**The recommendation on specifications is unchanged and stands if the situation changes:** Micron
7450 PRO 1.92 TB (`MTFDKBG1T9TFR` M.2 22110, or `MTFDKCC1T9TFR` U.3), or an equivalent 1 DWPD
datacenter part with power-loss protection and ≥ 3,000 TBW. Sections 1–6 remain the record of why a
consumer drive failed and what the class difference is.
