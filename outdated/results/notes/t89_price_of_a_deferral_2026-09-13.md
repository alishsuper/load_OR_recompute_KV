# T89: the price of a deferral -- CONVEX, ~1 s near the rule, T90's gate OPEN (2026-09-13 04:56)

Four arms of the SAME wait rule, Crucial, Llama-2 TP2, conc 8, 4,800 requests each, ONE session, every verdict PASS,
every effect gate PASS. A seeded dose forces a share of the rule's FETCH decisions to defer; the price of a deferral is the
undecided requests' extra TTFT (paired on request index against the control) times their count, over the forced deferrals.

    t89_x00_d1l  control   mean 5,658  deferral 52.0%
    t89_x05_d1l  +5 dose   mean 5,753  deferral 56.1% (+4.1 pts, 148 forced)   DELTA_und  +79 +/- 52 over 2,101   PRICE 1.12 s
    t89_x10_d1l  +10 dose  mean 5,748  deferral 58.9% (+6.9 pts, 313 forced)   DELTA_und +147 +/- 53 over 2,141   PRICE 1.00 s
    t89_x20_d1l  +20 dose  mean 5,903  deferral 65.4% (+13.4 pts, 711 forced)  DELTA_und +617 +/- 55 over 2,161   PRICE 1.88 s
    banked learners for scale: T80 (+20 pts) 4.48 s, T68 (+44 pts) 4.35 s per excess deferral

    VALID (shares monotone, steps >= 2 points, every dosed arm joinable). PRICE(+5)/PRICE(+20) = 0.60 -> CONVEX (the
    registered boundary is exactly 0.60: honest but not strong). T90 GATE OPEN (1.12 s < 3.0 s). The registered prediction
    (LINEAR, gate closed) was WRONG and stands recorded.

## Reading
1. THE EXTERNALITY IS SMALL NEAR THE RULE AND STEEPENS WITH EXCESS: ~1 s per deferral at +4..+7 points, ~1.9 s at +13,
   ~4.4 s at the learners' +20/+44. Queueing on the recompute side is convex, as queueing usually is. This is why every
   learner lost: not because the residual was empty (the +5 and +10 arms show a deferral costs others little there) but
   because each learner deferred its way onto the steep part of the curve.
2. THE PER-REQUEST GAIN STILL EXCEEDS THE PRICE NEAR THE RULE. T80's strata were worth +5.1 / +4.4 / +2.6 s to their own
   requests; against ~1 s all three clear, against ~1.9 s two do. A learner that charges the price and stays near the rule
   has room in principle. T90 tests exactly that -- and its first 3,000 requests already show the catch: with a 1.0 s bar
   every T80 stratum still clears, so the learner defers 77% (T80: 73%) and sits at ~+25 points, where the price is not
   1 s but ~4 s. The bar must be the MARGINAL price at the excess the learner creates, not the price near the rule; a
   fixed bar read from one arm cannot do that. Whatever T90 lands, this is the sentence.
3. THE DOSE'S OWN COST is visible too: the priced requests pay for their forced deferrals (+95 / +90 / +245 ms on the whole
   arm), i.e. a forced deferral costs its own request roughly the recompute it would have avoided, ~0.5-1 s on average.
4. PAIRING: check_pairing FAILs one_variable with four differing stamps (RLKV_TTFT_FEED, RLKV_WAIT_DECISION_LOG,
   RLKV_WAIT_FORCE_DEFER_FRAC, RLKV_WAIT_FORCE_DEFER_SEED). ADJUDICATED to WARN: the log path differs per arm by design,
   the feed is never read by the wait rule (only _ttft_defers/_cost_defers use its EMA, verified at source 09-12) and
   was absent on the control only because the first session dropped it; frac + seed are ONE mechanism. Substrate,
   completeness and temperature PASS.
5. WHAT HAPPENED ON THE WAY: the first +5 arm was stopped at 21:00 (its decision log carried no rlkv request ids because
   the feed was off; the estimand was not computable), fixed (ab463c5) and re-run; the launcher then aborted on the
   pruned t89 branch and the runner was started directly (fixed, 210a5a8). ~1.5 h lost, no data reused from the bad arm.

## For the register and the deck
C6: the externality is now a measured CURVE, not a constant -- 1.0-1.1 s per deferral within 7 points of the rule, 1.9 s
at 13, ~4.4 s at 20+. Nobody in the corpus prices it. Slide 13's line: "a learner must clear the marginal price of the
excess it creates; near the rule that price is ~1 s and rises to ~4 s within 20 points". C10: the backlog term in the
rule is this curve's first derivative at the rule's operating point, measured.
