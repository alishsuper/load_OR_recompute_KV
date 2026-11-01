# Stage C is wired to stage B's log (smoke test, 2026-09-10 01:45)

Run against the LIVE PARTIAL log while stage B is still going, so that a format mismatch
would be found now rather than at breakfast. This is the same argument that caught the
missing join key yesterday, applied to the consumer instead of the producer.

    tools/t66_stage_c.py logs/admit_decisions_wadmit_w7l.jsonl --out <scratch> --reps 20

    2,772 store decisions, 546 flipped (19.7%), 587 later loaded (21.2%)

## What this establishes
- Stage C PARSES stage B's rows, JOINS store to load by key, and computes rewards. The
  producer and the consumer agree on the format. This was the real risk.
- The refusal path works: no candidate cleared the bar, and it declined to write
  results/sim/t65_policy.json. T65's runner aborts before any engine when that file is
  absent, so the gate holds end to end without anyone watching it.
- It was run to a SCRATCH output. results/sim/t65_policy.json is still absent, which is
  the correct state: a bogus policy file there would send T65 to the GPU on nothing.

## What this does NOT establish -- do not quote these numbers
Ran on ~23% of the eventual decisions (2,772 of an expected ~12,000) with reps=20 instead
of the registered 1,000, and no cross-fitting worth the name at that size. The morning run
on the complete log is the result; this is a wiring check.

## One preliminary signal worth watching (not a finding)
`touch>=2 & gap<=128,000` returned EXACTLY the rule's value with a zero-width interval:
on this workload that predicate never disagrees with the rule, because the gap is under
128,000 essentially always. The 32,000 variant moves the estimate by +0.0008 with an
interval of +/-0.0045. If that holds on the full log, the honest reading is that the gap
term does not bind on this workload -- which is a result for C6's lever survey (action
granularity), not a defect in stage A's policy.
