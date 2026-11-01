# T90: the congestion-priced bandit -- FAIL (-695 +/- 60): a fixed bar does not bound the excess, and the price at +28 points is 4.3 s (2026-09-13 10:15)

Pair t90_rule_p1l / t90_priced_p1l, Crucial, Llama-2 TP2, conc 8, 4,800 requests each, same session, both verdicts PASS,
every effect gate PASS, the price and lock banners on the learner only. The learner is T80's with two changes: an inversion
that ADDS a deferral must clear T89's measured price (the +10 arm's 1,004 ms), and exploration drops to 5% once a stratum
estimates.

    t90_rule_p1l     (rule)     5,670 ms   decisions 2,700  defer 1,403 / fetch 1,297 (52%)   loads 311,130
    t90_priced_p1l   (learner)  6,365 ms   decisions 2,631  defer 2,114 / fetch   517 (80%)   loads 123,682  inverted 1,394 (53%)  explored 163 (6%)
    V = rule - learner = -695 +/- 60 ms, t = -11.7  ->  FAIL CONDITION MET (T80: -511; the prediction was NULL: WRONG)
    final estimates (followed - inverted): q0 +4,535  q1 +5,134  q2 +2,208  q3 -1,357  q4 -5,149 -- the same shape as T80

## Where it went (rule - learner per request, joined on the decision log)

    inverted, greedy      n=1,303    +561 ms each    +731 s     its own choices still pay (T80: +1,230 each)
    inverted, explored    n=   89    -340 ms each     -30 s     exploration cost, now small
    followed, greedy      n=1,154    -464 ms each    -535 s     followed the rule and STILL lost: the queue it stands in is the learner's
    followed, explored    n=   73  -3,750 ms each    -274 s
    no priced decision    n=2,181  -1,481 ms each  -3,230 s     THE FOOTPRINT, larger than T80's (-1,063 each, -2,319 s)

    excess deferrals: 2,114 - 0.52 x 2,631 = ~746  ->  price 3,230 s / 746 = 4.3 s per excess deferral at +28 points

## Reading
1. THE FIX WORKED ON THE TERM IT TARGETED AND NOT ON THE ONE THAT MATTERS. Locked exploration cut the exploration cost from
   -1,413 s (T80) to -304 s. But the fixed 1.0 s bar constrained nothing: every stratum T80 found is worth 2.2-5.1 s to its own
   request, all clear 1.0 s, so the learner inverted 53% and deferred 80% -- MORE excess than T80 (+28 vs +20 points) -- and
   paid the price at THAT excess, 4.3 s per deferral, not the 1.0 s it was charged.
2. THE PRICE CURVE NOW HAS SIX POINTS AND SATURATES: +4 -> 1.1 s, +7 -> 1.0, +13 -> 1.9 (T89); +20 -> 4.5 (T80), +28 -> 4.3
   (T90), +44 -> 4.35 (T68). Roughly flat ~1 s within 10 points of the rule, rising to ~4.4 s by +20 and flat after. This is
   the figure for the RL slide.
3. THE MECHANISM, FINAL FORM: a learner on this decision must bound the EXCESS DEFERRAL it creates, not the per-stratum gain.
   A bar on gain (T90) or a bar of zero (T80) both let the learner buy every positive stratum and walk onto the steep part.
   The design that could still pay is a BUDGETED residual: invert the best strata only up to ~+7-10 points of excess, where
   the price is ~1 s and the gains are 2-5 s. Not run; the arithmetic (T89 + T80's strata) says +100-300 ms is the most it
   could net. That is the proposal's shape for Monday, with its feasible region measured.
4. THE FOLLOWED REQUESTS LOST TOO (-464 ms each): under the learner's regime even a request that got the rule's own
   decision waits in a longer recompute queue. The footprint is not only on the undecided.

## For the register
C6: seven learners, seven losses or ties, and now a measured convex price curve that explains all seven with one mechanism.
The sentence: "the room near the rule is real (~1 s per deferral against 2-5 s gains) and every learner that has run left
it; a learner must budget its excess, and the most a budgeted one could net is a few hundred ms". Novelty 3 stays a
proposal with a measured feasible region; novelties 1 and 2 carry the result.
