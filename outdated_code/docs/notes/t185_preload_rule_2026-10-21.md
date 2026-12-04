# T185: the preload as the rule's choice, on Llama-3 and Qwen2.5 (registered 2026-10-21, before any arm ran)

The user, 10-21: "are we already testing this idea?" -> on Llama-2 only, where it lost (T150, T152, T154; T181 for the defer) ->
"ok, register T185 after T184". The preload at arrival (T150's: when a request arrives, its hit's SSD chunks are promoted into
the CPU tier while it waits; at admission the rule prices what is left) was never run as the rule's choice on the two models where
loading is the better path (slide 4). T179 measured the preload with every hit loaded on Llama-3: 4.03 s mean TTFT at the busy
load, where T177 read 4.62 s for LMCache as shipped and 4.67 s for the rule on the same workload -- a hint across two tasks,
not a registered comparison. T169 measured 3.69 against 3.78 s on Qwen2.5.

## The design

`scripts/t185_preload_rule.sh llama3|qwen <suffix> [order]` -- T177's runner VERBATIM except the named lines (tests/test_t185_preload_rule.py
diffs it): the phases (llama3 and qwen, T167's lines), the preload env and its preflight (T150's, as T179's tf arm ran it), the
cells, the names. Four arms per session at the busy load (stoch_a, up to 8 offered, B = 4), 1,000 requests, RLKV_FUSED_COPY_FIX=1
in every arm; the arm letter is the model's (t Llama-3, q Qwen2.5):

| arm | policy | env |
|---|---|---|
| `<sfx><p>n_s8b4` | never-load: LMCache's own threshold at the context (LMCACHE_MIN_RETRIEVE_TOKENS=8192) | nothing of ours decides |
| `<sfx><p>z_s8b4` | the rule, deciding at admission from the measured rates (T117's scheduler-side rule) | T167's env |
| `<sfx><p>a_s8b4` | always-load: LMCache as shipped, every hit loaded at admission | no rule |
| `<sfx><p>p_s8b4` | the rule + T150's preload at arrival: the hit's SSD chunks promoted into the CPU tier during the wait, the rule prices what is left at admission | T167's env + RLKV_PREFETCH_AT_ARRIVAL=1 (pin 0.5, TTL 120 s, min ahead 1) |

Sessions: Llama-3 c0 (cells forward) and d0 (reverse); Qwen2.5 e0 (forward) and f0 (reverse); names unused on this drive (the
launcher checks). Launcher `scripts/gated_t185_launch.sh`: after T184's FINISHED marker, the quiet point, the chain gate (the full
suite) with its responder, then the four sessions; honours logs/T185_HOLD and logs/T185_RESUME. Reader
`tools/t185_analysis.py --phase llama3 lm_c0 lm_d0` and `--phase qwen lm_e0 lm_f0`.

## The bars, set before the run

Per request joined by id, ms, per model.

* **(1) The preload is the rule's gain:** CONFIRMS if TTFT(p) - TTFT(z) < -300 ms in both sessions; REFUTES if >= -300 ms in both;
  INCONCLUSIVE otherwise. The preload is compared with the rule beside it, in the same session, never with T177's rule.
* **(2) The rule with the preload beats the better fixed policy:** CONFIRMS if TTFT(p) - min(TTFT(n), TTFT(a)) < -300 ms in both
  sessions; REFUTES if >= -300 in both; INCONCLUSIVE otherwise.

**Expectation, stated before the run.** Llama-3: CONFIRMS on both (T179's hint is about -0.6 s a request; three quarters of a
load hidden; 77 % of the preloaded hits wholly in CPU memory at admission). Qwen2.5: REFUTES on both -- its whole SSD load is about
80 ms for a 4,000-token hit (21 us per token), under the 300 ms bar however well the preload works (T169: -85 / -94 ms); the Qwen2.5
sessions measure the preload's cost where it cannot pay. A surprise would be the preload LOSING to the rule on Llama-3 (the early
loads crowding the drive, as on Llama-2 at 512 KB per token).

## Validity, per arm

T167's checks (>= 900 answers, the fix's banner, never-load at 8,192, as shipped without the rule) and, for p, the rule's banner AND
the preload's banner in the serve log; the effect gate's checks for a preload arm (lookups at arrival, promotions, admissions with a
CPU-resident hit). An arm the effect gate stops is void; a session with a void arm is INVALID.

## Reported, not judged

Every arm's mean and P95; the ladder z - n, a - n, p - z, p - a per session; the share of the preloaded hits wholly in CPU memory
at admission; the preload's promotions; the rule's decisions (loaded / recomputed) in z and p. For the deck: slide 5 gains a
"the rule + preload" column on Llama-3 and Qwen2.5; slide 7's first card gets its number; the closing slide's queue drops the row.

## Cost

Sixteen arms of 25-45 minutes with their cool-downs: about 14 h after T184 (Thu 10-22 about 09:50 to Fri 10-23 about 00:00).
Drive writes: LMCache stores every hit's KV in every arm (about 0.6 TB per Llama-3 arm, 0.3 per Qwen2.5 arm; about 7 TB in all),
on a drive at 107 % of its rated wear with no faults; the user, 10-15 and 10-18: run on, report any SSD issue at once.
