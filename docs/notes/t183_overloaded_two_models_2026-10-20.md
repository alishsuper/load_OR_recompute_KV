# T183: the rule against the fixed policies at the overloaded load, Llama-2 and Qwen2.5 (registered 2026-10-20, before any arm ran)

## Why

Slide 5 compares the rule with LMCache's two fixed policies (never-load, as shipped). T167 ran that comparison at the busy load on
Llama-2 and Qwen2.5; T177 ran it at the busy and the overloaded load on Llama-3 -- so the slide reads two rows for Llama-2, two for
Qwen2.5 and four for Llama-3. The user, 10-20: "why we have 4 llama-3 and 2 qwen-2.5 and 2 llama-2.7?" -> "register T183". This
fills the overloaded cells for the two models with T167's own arms at T177's load, so the table reads 4 / 4 / 4 and the finding "the
better fixed policy does not flip from busy to overloaded" (T177, Llama-3) is tested on all three models.

## The design: `scripts/t183_overloaded.sh <llama|qwen> <suffix> [order]`

T167's runner verbatim except the named lines: the overloaded load (stoch_a_w32: up to 32 offered, B = 4), 1,000 requests per arm,
disk on, the page cache not evicted (as T167 and T177), RLKV_FUSED_COPY_FIX=1 in every arm. Three arms per session:

| arm | treatment |
|---|---|
| `<sfx>{l,q}n_s32b4` | never-load (LMCache's threshold at the context, 8,192) |
| `<sfx>{l,q}z_s32b4` | the scheduler-side rule (T117), measure mode, the timers |
| `<sfx>{l,q}a_s32b4` | LMCache as shipped (loads every hit) |

Four sessions: Llama-2 d9 (cells forward) and l9 (reverse), Qwen2.5 t9 (forward) and z9 (reverse) -- names no file carries.
Launcher `scripts/gated_t183_launch.sh`, after T181's FINISHED marker (the 10-20 reorder: T179 -> T181 -> T183 -> T180 -> T182).

## What is read (fixed now) -- `tools/t183_analysis.py --phase llama lm_d9 lm_l9` and `--phase qwen lm_t9 lm_z9`

T177's bars at the overloaded load, per model. Per request joined by id, ms, 95 % interval; the better fixed policy in a session is
the one with the lower mean TTFT.
- **(1) The rule matches the better fixed policy:** CONFIRMS if (the rule - the better) <= +300 ms in both sessions; REFUTES if
  > +300 ms in both; INCONCLUSIVE otherwise.
- **(2) The rule beats the worse fixed policy:** CONFIRMS if (the rule - the worse) < -300 ms in both sessions; REFUTES if >= -300 in
  both; INCONCLUSIVE otherwise.
- **Reported, not judged:** the better fixed policy per session against T167's at the busy load (Llama-2 never-load, Qwen2.5 as
  shipped) -- a FLIP if it differs in both sessions; the P95s.

**Valid per arm:** T167's checks (>= 900 answers, the fix's banner, never-load at 8,192, as shipped without the rule). A session with
an invalid arm is not read.

**Expectation, stated before the run:** Llama-2, where the drive congests under load (slide 1: the SSD load 8.1x its floor
overloaded), never-load should stay the better fixed policy and the rule should tie it, beating as shipped by seconds ((1) and (2)
CONFIRMS, no flip). Qwen2.5, where the load stays cheap (2.2x its floor), as shipped should stay the better policy and the rule should
tie it ((1) CONFIRMS) and beat never-load ((2) CONFIRMS, no flip). A flip on either model would be the finding.

## Cost

About 9 hours after T181's gate: twelve arms (Llama-2 about 25-30 min each, Qwen2.5 about 20) with their 20-minute cool-downs.
Drive writes about 15 TB (LMCache stores every hit: about 2.2 TB per Llama-2 arm, 0.3 per Qwen2.5 arm), on a drive at 105 % of its
rated wear with no faults (the user: run on, report any SSD issue at once). Llama-2 on both GPUs, Qwen2.5 on one.
