# MTDS Eq. 9: what we implemented, and what we did not (T58 fidelity check, 2026-09-08)

Registered gate on T58: no arm runs until our implementation of their rule is checked line by line against the paper,
and until what we did NOT implement is written down. Every quotation below was grepped in the PDF text (memory
`quotes-verified-at-source`, prompted by a fabricated Cake quote).

Source: MTDS — Selective KV Cache Loader, China Telecom, *Complex & Intelligent Systems* 2026,
notes in `docs/analysis/reference_notes/mtds-s40747-2026.md`.

## The rule

Paper, Eq. 9: choose Policy #3 (recompute) when `T_s <= V_hL / B_w` — the compute time saved by loading is no greater
than the time to transfer the bytes.

Ours, `bounded_fs_tier.py:_mtds_defers`:

    load_s  = tokens * bytes_per_token / B_w
    saved_s = tokens * c                      # c = the prefill cost per token, measured in-run
    defer   = load_s >= saved_s

Same inequality, same terms, same direction. FIDELITY: PASS on the decision itself.

## The three substitutions, all ours, none theirs

1. **B_w is THEIR PCIe bandwidth; we apply it to an SSD.** Eq. 9's `B_w` is *"the PCIe transfer bandwidth"*, the
   Selective Loader's world is DRAM -> GPU (*"the loader invokes the load engine from the KV cache database in DRAM
   ... and transfers the KV cache via PCIe"*), and the SSD appears only as the eviction sink (*"KV cache entries with
   low utilization need to be evicted to SSD"*). **No SSD bandwidth, SSD read time or SSD hit enters their cost model
   anywhere in the paper.** Running their cold-start model against a tier they do not model is OUR extension of it, and
   every sentence we write must say so.

2. **We chose the most charitable constant available.** Default `RLKV_MTDS_BW_BPS = 3.5e9`, the tier drive's spec
   sequential read — not the PCIe figure their equation actually names (~25 GB/s), which would make their rule fetch
   even more often and lose by more. We are not beating them with an unfavourable number.

3. **`c` is measured, not assumed.** Their T_s is analytical; we give their side the same in-run prefill cost our own
   rule uses, so the only difference between the arms is the transfer term.

## What we did NOT implement, and therefore do not claim to have beaten

Their selective loader as a system: the DRAM KV database, Policy #1 (full-match DRAM hits), the utilization-based
eviction to SSD, and the runtime policy their cold-start model hands off to. T41 and T58 compare a DECISION RULE, and
the claim must always read "their published decision rule, reimplemented in our tier", never "MTDS" or "their system".

## What T58 adds, and why it is required rather than optional

T41 ran their rule at its nominal constant and it deferred 0 of 2,785 decisions, losing by 2,233 +/- 95 ms. A reviewer
can answer that in one line: you beat a badly chosen constant, not a bad design — especially given substitution 1, since
a constant meant for PCIe is obviously wrong for an SSD. T58 removes that answer by giving their functional form the
same measured per-load service rate our own rule computes. The three arms then decompose the gap exactly:

    nominal -> measured   the cost of the wrong CONSTANT
    measured -> ours      the cost of the wrong FORM (no queue term, no pricing of the wait)

Either outcome is publishable. If their measured form still loses, the gap is structural and T41's headline stands at
full strength. If it ties us, the honest contribution is the measurement rather than our rule's shape, and we say that.
