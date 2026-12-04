# T99 -- the cool-down floor (registered 2026-10-09 16:00, before any arm ran)

**Why.** Risk 8's open caveat since 09-05: the 20-minute cool-down before an arm times out at 49-54 C on later arms, so every
pair carries a tier_temp WARN whose size was never measured. The free check on 134 banked arms
(results/notes/t99_free_check_2026-10-05.md, 10-05) found that the rule-vs-K pairs start within 2 C of each other (the 5-7 C of
the 09-05 pairs is stale) and that the banked arms do not vary enough in start temperature to size the effect either way: the
forced pair "remains the only way to size it". The user, 10-09 15:50: "go with T99 after T150".

**Design.** The SAME arm twice per session: the rule at the busy load on Llama-2 -- T118 / T146's arm (hiloc4800L, B = 4, 1,000
requests, stoch_a, disk tier 200 GB per rank, timers on, the CPU tier 16 GB per rank), every load read from the device
(tools/pagecache_evictor.py, T92's machinery) -- once after the standard cool-down cap of 1,200 s (`lz`) and once after a cap of
3,600 s (`lzl`). The cool-down tool holds the minimum wait at the cap, so the long arm waits three times longer whatever the
drive reads; its start temperature and the recovery the drive gets (SLC fold, garbage collection) are the treatment. Two sessions,
q1 (standard first) and q2 (long first): 4 arms, about 2 x (2 h of arms + 80 min of cool-downs) = 6.5 engine hours.
Runner `scripts/t99_cooldown_floor.sh llama <q1|q2> [forward|reverse]` (T150's machinery verbatim except the task's name and
the cool-down line, which takes its cap from COOLCAP; tests/test_t99_cooldown_floor.py). Launcher `scripts/gated_t99_launch.sh`
waits on "=== T150 FINISHED", merges branch t99 at the quiet point, runs the task's tests on the merged tree and the chain gate,
then the two sessions.

**Reader.** `tools/t99_analysis.py lm_q1 lm_q2`: per session d = mean TTFT(long cap) - mean TTFT(standard cap), ms; beside it
the start temperature of each arm (the START line's nvme field cool_down.sh reads), the cap on the cell line, P50 / P95, the
per-request difference joined by id, the rule's decision mix, the SSD service rate and the finished-load wait it measured, the
device's bytes read.

**Passes if.** CONFIRMS "the tier_temp WARN is immaterial" when |d| < 100 ms in every valid session, two at least (the WARN is
then documented as immaterial and closed). **Material if** |d| >= 100 ms with the same sign in every valid session: the WARN
gets the stated correction d and every affected pair's note names it. INCONCLUSIVE otherwise (the sessions disagree).

**Valid per session.** T118's validity on both arms (banked with hits, timers on, no Errno 28, the feed joined, the rule acting
with its p in the band 100-1,000, measure mode on, the worker deciding nothing); each arm's START line carries a temperature; the
long arm's cell line says cool-down cap=3600 s.

**What it does not measure.** A forced start temperature (the drive settles where it settles; the cap is the lever we have);
the effect on never-load or coin arms (the rule's arm is the arm of record for the pairs that carry the claims); Qwen2.5.

**Expected (written before the run).** The free check's pair-level slope was -91 +/- 65 ms per C over the <= 2 C the pairs
differ, so a 60-minute cool-down (a few C cooler and a settled drive) should move the arm by well under 100 ms: CONFIRMS is the
expectation. If the drive's recovery matters more than its temperature, the long arm's SSD service rate will read higher and its
TTFT lower by more than 100 ms -- MATERIAL with a negative sign.
