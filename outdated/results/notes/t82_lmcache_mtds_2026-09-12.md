# T82: MTDS's Eq. 9 inside LMCache vs our wait rule -- a TIE at the measured rate; the nominal form is always-fetch (2026-09-12 02:41)

Five rungs, Crucial, LMCache 0.5.4, Llama-2 TP2, disk 2 x 200 GB, 1,000 requests each, ONE session, every verdict PASS,
every effect gate PASS. MTDS's rule (T_saved <= V / B_w, their Eq. 9) was placed in the LMCache hook at the same decision
point as our wait rule, in two forms: B_w = the paper's nominal 3.5 GB/s, and B_w = the tier's measured delivered rate.

    lm_m1_cpuonly          (cpu-only)              7,581 ms   read     0 GB   wrote     0 GB
    lm_m1_disk             (+disk)                10,751 ms   read   897 GB   wrote 2,234 GB
    lm_m1_disk_mtdsn       (+MTDS, nominal B_w)   10,762 ms   read   900 GB   wrote 2,232 GB   declined   0 of 575 hits
    lm_m1_disk_mtdsm       (+MTDS, measured B_w)   8,011 ms   read    72 GB   wrote 3,132 GB   declined 222 of 264 hits (84%)
    lm_m1_disk_wait        (+our wait rule)        8,065 ms   read    68 GB   wrote 3,146 GB   declined 85%

    t_n   disk -> MTDS nominal      +11 +/- 103   t +0.1     the paper's form is always-fetch here
    t_m   disk -> MTDS measured  -2,741 +/- 104   t -26.3    at the measured rate it recovers 86% of the tier's cost
    t_w   disk -> wait rule      -2,687 +/- 107   t -25.1    ours recovers 85% (T76 this week: -2,859 of +3,373)
    t_reg MTDS measured -> ours     +54 +/-  30   t +1.8     THE REGISTERED CONTRAST: FAIL (bar was > +500 at t > 3)

## Reading
1. THE NOMINAL FORM NEVER DECLINES. With B_w = 3.5 GB/s no chunk on this workload ever costs more to read than to
   recompute, so Eq. 9 as published is the always-fetch arm under another name (+11 +/- 103 vs plain disk). This is
   the published rule's own operating point and it is the wrong one on a saturated device.
2. AT THE MEASURED RATE IT IS OUR RULE'S TWIN. Both decline ~85% of hits, both read ~70 GB instead of ~900, both
   land within 54 +/- 30 ms of each other (t 1.8, not significant). On LMCache's path the whole contribution is
   MEASURING THE RATE; the rule's remaining term (bytes queued ahead, net of the GPU backlog) does not bind here.
   The registered verdict says it and the paper must too: on their stack, the measured rate is the contribution.
3. WHERE THE FORM DOES MATTER is our own tier (T58, same week): +925 +/- ~100 over MTDS-measured and +2,233 over
   nominal, because our tier queues loads and the queue-ahead term is live. So C10's sentence becomes:
   "the decision must be priced at the MEASURED rate (MTDS's form at its nominal rate is always-fetch); the
   congestion term on top is worth +925 ms where loads queue (our tier) and nothing where they do not (LMCache)."
4. THE PREDICTION WAS HALF WRONG, recorded: I predicted both MTDS variants would fetch every hit. The nominal one
   did; the measured one declined 84%. The measured delivered rate on this device is low enough that Eq. 9 crosses
   for most chunks -- the read IS slow here, the queue is not the only cost. Good for the paper (the decline is
   robust to the rule's form), bad for my model of the device.
5. THE TIER STILL COSTS +430-480 ms EVEN WITH 85% DECLINED (8,011 / 8,065 vs cpu-only 7,581): the 15% of hits that
   are fetched plus the write path. Admission is the other half (T76: parity at -73% writes), and T88 replicates.

## For the register
C10: the MTDS comparison is stack-dependent and must be reported as two cells. C5: disk +3,170 +/- ~105 over cpu-only
at 2 x 200 GB in this session (T76 +3,373, T49c11 similar): the matched-budget tier cost replicates.
