# T71: the asymmetry is NOT explained by state sufficiency (2026-09-10)

Registered bar written 09-10 before the tool existed; the tool's docstring records the one addition made
before running (the sufficiency increment) and why. Both tests came out negative, and the second came out
in the OPPOSITE direction to the hypothesis.

## Result

  REGISTERED   WRITE AUC(all state) 0.736   FETCH AUC(all state) 0.882   diff -0.145   (bar >= +0.10)  FAILS
  SUFFICIENCY  WRITE touch 0.630 -> all 0.736  (+0.107)
               FETCH margin 0.859 -> all 0.882 (+0.023)     CONTRADICTS the hypothesis

The hypothesis was that touch is nearly sufficient for the write decision while the fetch decision needs
state no counter summarises. The fetch outcome is MORE predictable, and it is the MARGIN that is nearly
sufficient; on the write side, extra state adds a great deal.

By the registered fails_if, the asymmetry is reported as an UNEXPLAINED empirical fact. It is not dressed
in a mechanism it does not have.

## Two tensions this surfaced, which are worth more than the hypothesis was

1. WRITE: the state predicts the outcome markedly better than the counter does (+0.107 AUC), and yet stage
   C found NO policy that beats touch>=2. Both can hold if the signal is not expressible as a THRESHOLD.
   Every stage C candidate was a gap cutoff, and P(loaded | gap) is U-shaped on this log -- by gap quintile
   55.7%, 42.5%, 30.0%, 29.5%, 52.7% (terciles: 50.5%, 32.0%, 43.5%). No cutoff captures a U.
   [CORRECTED 09-10: this paragraph first read "57.4% ... 31.2% ... 50.7%". Those figures were computed by
   hand and no subset or bucketing of the log reproduces them; the U-SHAPE does survive every subset and
   bucketing tried. The numbers above come from tools/t74_lru_model.py, which is the tool to re-run.]
   So the write-side negative may indict the POLICY CLASS rather than the room, which is a materially
   different claim from "RL cannot help on writes" and should not be conflated with it in the paper.

2. FETCH: the margin ALONE reaches AUC 0.859 and everything else adds 0.023. The rule already holds the
   informative state; it uses it with a badly placed threshold. That is exactly what T37b's buckets say --
   the rule is right in the top two margin quintiles and wrong in the bottom three -- and it is a better
   motivation for T68 than the one I had this morning. The fetch-side room is a misshapen decision boundary
   over information the rule already has, not missing information.

## Limitation, stated before the run rather than after
The two AUCs are over DIFFERENT outcomes (later-loaded vs TTFT-above-median) and different sample sizes
(11,623 vs 2,699), so the absolute comparison is partly apples-to-oranges. That is a weakness of how the
registered test was written, and it is part of why the honest reading is "failed", not "reinterpreted".

## What would actually settle tension 1
A non-threshold policy class on the write side -- the logistic already fitted here reaches 0.736 -- evaluated
by stage C's estimator, which is calibrated (placebo: 0 of 12 false positives at matched interval width).
That is a few hours off-engine and needs no GPU. It is NOT queued: the write side already has a registered
negative, and reopening it should be a deliberate decision rather than a reflex.
