# T150 -- prefetch during the wait, the pilot (registered 2026-10-09 11:30, before any arm ran)

**Why.** Prof. Du's point at the 10-09 meeting: under load a request sits in vLLM's waiting queue before admission; check the
cache and start the load during that wait, so the load's cost hides behind the wait before it is compared with recompute. The
offline reading of every banked arm (results/notes/waiting_time_reading_2026-10-09.md) says the wait is there to use: at the
busy load a Llama-2 request waits 5.1 s on average before admission (P50 6.6, P90 9.3), two thirds of its 7.7 s TTFT, and three
requests in four wait longer than their hit's whole SSD load (4.36 s); overloaded, 40 s and 96 %. Today nothing uses it: the
lookup runs at admission and the rule, pricing the SSD hop on the critical path, recomputes most hits on Llama-2 -- the best
fixed policy there is never to load (T146). The user's priorities for the next meeting (10-09): the waiting queue is priority two,
"design + pilot".

**The treatment** (lmcache_hook/rlkv_prefetch.py; tests/test_rlkv_prefetch.py pins every contract on the real 0.5.4 / 0.27.1
classes). At ARRIVAL (a wrap of vLLM's `Scheduler.add_request`, after the request is enqueued), when the request will not be
admitted at the next step -- the running set is full (B = 4) or another request waits ahead of it -- the scheduler sends one
lookup through LMCache's own client (the same blocking round trip admission uses) under the id `rlkvpf:<request id>`, then clears
that id's status, so admission's own lookup still runs and the rule sees the post-promotion split. On the worker, the prefetch
lookup pins the hit's chunks; the DISK keys go to one promotion thread, which allocates a CPU buffer per chunk (never spinning:
no room = stop), reads the chunk from the tier file (the device, under the evictor), inserts it into the CPU hot cache the way the
storage manager's own disk-to-CPU promotion does on a retrieve, and PINS it until the request's admission lookup, where the wrap
unpins first (a memory object's pin is a boolean; LMCache pins again right after). Pinned bytes are capped at half the CPU tier;
a promoted hit nobody admitted within 120 s is released. At admission the rule prices the hit as it always does; a CPU-resident hit
costs the CPU hop (T148: 7 us per token, 0.047 s for a 6,656-token hit) and loads. The decision line carries `pf=1` for a
prefetched request. Nothing is reordered, delayed or dropped; the GPU holds nothing early; the searching time at arrival is
counted (`pf_lookup_us`). Default off; the install refuses without the rule (a prefetch nobody prices is LMCache's always-load).

**Design.**
* Llama-2-7B (TP = 2), hiloc4800L (the 6,656-token hits of T118 / T146), B = 4, 1,000 requests per arm, disk tier on
  (200 GB per rank), every load read from the device (tools/pagecache_evictor.py for the whole arm, T92's machinery).
* Three arms per load, control beside treatment: `ln` never-load (LMCACHE_MIN_RETRIEVE_TOKENS = 8192, the context; T146's arm),
  `lz` the rule (T117, the arm of T118 / T146), `lp` the rule + prefetch at arrival (RLKV_PREFETCH_AT_ARRIVAL=1,
  RLKV_PREFETCH_PIN_FRAC=0.5, RLKV_PREFETCH_TTL_S=120, RLKV_PREFETCH_MIN_AHEAD=1).
* Two loads: busy (stoch_a, bursts up to 8 offered) -- judged; overloaded (stoch_a_w32, up to 32) -- reported.
* The CPU tier is 24 GB per rank in ALL THREE arms (T146: 16 GB). A prefetched hit must survive the store traffic until admission,
  and the pinned chunks sit within half the tier; one setting across the three arms keeps each pair different in one thing. The
  rule and never-load arms are therefore NOT numerically T146's (reported beside T146, never pooled with it).
* Sessions h1 (cells forward) and h2 (cells reverse): 12 arms, about 11 engine hours. Runner `scripts/t150_prefetch_pilot.sh
  llama <h1|h2> [forward|reverse]` (T92's machinery verbatim except the task's name; tests/test_t150_prefetch_pilot.py).
  Launcher `scripts/gated_t150_launch.sh` waits on "=== T149 FINISHED", merges branch t150 at the quiet point, runs the task's
  tests on the merged tree and the chain gate, then the two sessions.

**Reader.** `tools/t150_analysis.py lm_h1 lm_h2`: per load and session, d = mean TTFT(rule + prefetch) - mean TTFT(never-load),
ms, from the arm summaries; beside it the same against the rule alone, P50 and P95, the per-request difference joined by id with
a naive interval, the rule's decision mix per arm, the prefetch's counters (lookups at arrival, chunks and bytes promoted, no-room,
the share of prefetched requests admitted with a CPU-resident hit, the prefetched decisions that loaded), the device's bytes and
vLLM's own mean wait in line per arm.

**Passes if.** CONFIRMS "prefetch during the wait beats the best fixed policy on Llama-2 at the busy load" when d < -300 ms
(T118's tie margin) at the busy load in EVERY valid session, two at least. **Fails if.** REFUTES when d >= -300 ms at the busy load
in every valid session. INCONCLUSIVE otherwise. The overloaded load and the comparison with the rule alone are reported, not
judged.

**Valid per session.** T118's validity on the never-load and rule arms (banked with hits, timers on, no Errno 28, the feed joined,
the rule acting only where named with its p in the effect gate's band 100-1,000); each never-load arm read min_retrieve_tokens =
8192, skipped hits and loaded none (T146); each prefetch arm carries the prefetch banner under the rule's, sent lookups at arrival,
promoted chunks, admitted at least one prefetched request CPU-resident, erred on at most 5 % of arrivals; no prefetch line in any
other arm. The effect gate checks the prefetch arm at 300 requests and at the end (tools/effect_gate.py, keyed on the banner);
tools/arm_verdict.py voids a prefetch arm that moved nothing.

**What it does not measure.** The externality of the prefetch's reads on the other requests (T92's question; the drive's queue
is reported through the device's bytes and the rule's r_s); the equilibrium wait (a prefetch that shortens the waits it relies
on; Qwen's rule arms halve the wait); the prefetch at light load (there is no wait: the arrival hook skips, by design, and the
light cells of T145 / T148 already say the one-in-flight decision); the GPU-side prefetch (into GPU memory before admission; not
built -- Prof. Du's caveat on holding GPU memory too early). A CONFIRMS here is the pilot's result on one model, one workload
and one drive; the design slide says so.

**Expected (written before the run).** At the busy load the rule recomputes most hits (T146: ~97 %); with the hit CPU-resident
the rule's price for loading falls from the SSD hop (4.36 s) to the CPU hop (0.047 s), so most prefetched hits load, and each
loaded hit saves about its recompute (1.81 s at the busy price) minus the hop. If three hits in four are prefetched in time, the
mean TTFT should fall by several hundred ms against never-load; the risk is the tier (a promoted hit evicted or not fitting
under the pinned-bytes cap) and the drive (prefetch reads queue with the stores). Overloaded, the wait is 40 s and every hit
should be CPU-resident at admission; the drive's queue may then dominate.

**Reported beside the verdict.** The share of prefetched requests whose hit was CPU-resident at admission; the bytes promoted and
the device's bytes read per arm; vLLM's mean wait in line per arm; the lookup time at arrival (max); the pinned-bytes cap's
no-room count.

**Addendum 2026-10-11 07:15 -- the sessions are h1 / h2, not p1 / p2.** The first launch (06:14, after T149's marker) named its
sessions p1 and p2; T97's production-trace sessions had used those names on 10-04, so when the runner reached the rule cell
`tools/arm_banked.sh` found `lm_p1lz_s8b4.json` already banked on this drive and SKIPPED the cell: the session's control would
have been another task's arm on another workload, and the reader would not have known. The launcher and runner were stopped
in the cool-down before the prefetch arm (nothing lost but the never-load arm of 06:40-07:12, which stays banked under its old
name and is set aside), the sessions renamed, and a check added to the launcher: every planned arm file must be absent before
the gate. Relaunched 07:20; the registered design is unchanged.
