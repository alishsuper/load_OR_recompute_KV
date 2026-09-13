# T88: the third session of the Llama anchor -- parity replicates, and so does the +630 ms native gap (2026-09-13 13:17)

T81's runner verbatim under suffix n2: native vLLM / LMCache cpu-only / LMCache disk + wait rule + admission, Crucial,
LMCache 0.5.4 at 2 x 200 GB, Llama-2 TP2, 1,000 requests per arm, ONE session, all three verdicts PASS, every gate PASS.

    lm_n2_stock      native vLLM                 7,005 ms
    lm_n2_cpuonly    LMCache cpu-only            7,631 ms     native -> cpu-only  +626 +/- 21  (T81: +641 +/- 19)
    lm_n2_both       LMCache disk + both         7,587 ms     cpu-only -> both     -44 +/- 62  (T76: +20 +/- 63; T81: -291 +/- 61)
                                                              native -> both      +583 +/- 64  (T81: +350 +/- 62)
    VERDICT: VALID, EXPECTED -- parity replicates.

## The three sessions of cpu-only -> both (paired on request index, n = 1,000 each)

    T76 (09-11 05:38)   +20 +/- 63
    T81 (09-11 21:40)  -291 +/- 61
    T88 (09-13 13:17)   -44 +/- 62
    naive pool          -105 +/- 36, but T81 does not overlap the other two: report the three, not a point

## Reading
1. PARITY IS THE REPLICATED RESULT: two of three sessions sit within 50 ms of zero; T81's -291 is the outlier, not the
   rule. The deck says "with both mechanisms the disk tier costs nothing against LMCache's own cpu-only (three
   sessions: +20, -44, -291)" and never a single number.
2. THE NATIVE ANCHOR REPLICATES TO 15 ms: LMCache's CPU tier is +626 / +641 ms worse than native vLLM on Llama in two
   sessions. Beside Qwen's -649 (T84) the two-model figure is settled.
3. THE BOTH ARM'S OWN VARIANCE is the session: 7,644 / 7,312 / 7,587 at the same configuration, budget and hit volume.
   Whatever moved T81's both arm by ~300 ms moved nothing else in that session (its cpu-only was 7,604). Recorded as a
   caveat on the parity claim, not explained.

## For the register
C11: parity in three sessions (two at zero, one at -291). C5: the native anchor +626/+641 (Llama) vs -649 (Qwen).
