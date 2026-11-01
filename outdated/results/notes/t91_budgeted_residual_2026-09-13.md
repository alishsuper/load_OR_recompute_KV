# T91: the budgeted residual -- FAIL (-274 +/- 60), the smallest loss of the three live learners; the budget bounded the footprint and broke the learner's own inversions (2026-09-13 18:29)

Pair t91_rule_p1l / t91_budget_p1l, Crucial, Llama-2 TP2, conc 8, 4,800 requests each, same session, both verdicts PASS,
every gate PASS, the budget and lock banners on the learner only. T80's learner + locked exploration (T90) + the self-priced
bar: a deferring inversion must clear a bar that rises while the learner's excess deferral over the rule exceeds 8 points.

    t91_rule_p1l     (rule)     5,649 ms   decisions 2,694  defer 1,410 / fetch 1,284 (52.3%)   loads 306,162
    t91_budget_p1l   (learner)  5,923 ms   decisions 2,680  defer 1,502 / fetch 1,178 (56.0%)   loads 283,408  inverted 720 (27%)  explored 163 (6%)
    V = rule - learner = -274 +/- 60 ms, t = -4.6  ->  FAIL CONDITION MET (T80 -511, T90 -695; the prediction NULL..+150 was wrong)
    final estimates (followed - inverted): q0 +3,206  q1 +4,025  q2 +2,596  q3 -4,823  q4 -9,108

## Where it went (rule - learner per request, joined on the decision log)

    inverted, greedy      n=  591    -740 ms each    -437 s     ITS OWN INVERSIONS LOST (T80 +1,230, T90 +561 each)
    inverted, explored    n=  129  -1,023 ms each    -132 s
    followed, greedy      n=1,925     -86 ms each    -166 s     nearly neutral (T90: -464 each)
    followed, explored    n=   34  -2,567 ms each     -87 s
    no priced decision    n=2,121    -233 ms each    -495 s     THE FOOTPRINT, a third of T80's (-1,063) and T90's (-1,481)

## Reading
1. THE BUDGET DID WHAT IT WAS FOR. The realised deferral share is 56.0% against the control's 52.3%: +3.7 points of excess
   (T80 +20, T90 +28). The undecided requests paid -233 ms each instead of -1,063 / -1,481. The footprint IS controllable.
2. AND IT BROKE THE LEARNER TWO WAYS, both my design.
   (a) THE WRONG EXCESS. The bar tracks (learner deferrals - the rule's own answer on the same decisions) / decisions, and
       that read +24.7 points at the end while the realised share was +3.7. The two differ because the rule's answer is
       evaluated IN THE LEARNER'S REGIME: the learner's early deferrals shorten the queue, the rule then sees short waits
       and wants to fetch more, so 'excess over the rule' inflates even though the share barely moved. The bar wound up to
       21 s on that number and froze every greedy deferring inversion after roughly decision 300.
   (b) A TIME-CONFOUNDED LEARNER. With the bar frozen, all greedy inversions sit in the fill phase and all later decisions
       follow; the within-stratum estimates (early inverted vs late followed) lost their causal footing, and the inversions
       that did happen (fill phase, cheap hits) lost -740 ms each against the control. T80's estimates were valid because
       its coin ran at 20% throughout; T91's stationarity was the casualty of the wind-up.
3. WHAT A CORRECTED DESIGN NEEDS (T93 is re-pointed to it, not to a replicate): the excess measured against the realised
   deferral share over a trailing window (the quantity T89's curve is indexed by), a bar that can release (anti-windup:
   decay toward 0 when under budget within the window, a cap at the largest stratum estimate), and exploration that stays
   stationary so the estimates remain causal. Each is a few lines; none is a new idea.
4. FOR THE DECK: three live learners, -511 / -695 / -274. The room near the rule is real (T89: ~1 s per deferral within
   10 points against 2-5 s gains); the footprint is controllable (T91); no learner yet keeps the room; the rule and
   admission carry the result. Novelty 3 stays a proposal, now with its feasible region measured and its failure modes
   named one at a time.

## Pairing
one_variable FAIL is the provenance stamping of the learner's knobs (as T80/T90): one mechanism, several stamps; adjudicated.
