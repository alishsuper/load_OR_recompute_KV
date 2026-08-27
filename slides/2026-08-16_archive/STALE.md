# Archived deck — figures as of 2026-08-16

Superseded by `../08272026/`. Kept for history, **not for reuse**: these were drawn before
substrate v4.1 and before the pivot from "learn the policy" to "gate the fetch". Several are
factually wrong about the current setup.

| figure | status | what is wrong |
|---|---|---|
| `hardware.svg` / `hardware_detailed.svg` / `hardware_slide_notes.md` | **factually stale** | Say "machine has two GPUs; experiments use one" and describe a Qwen-only setup. Every v4.1 number is **TP=2 on 2x RTX 3090**, on **both** Llama-2-7B and Qwen2.5-7B. Block geometry also changed (GPU 4,096 -> DRAM 8,320 -> SSD 51,200 blocks). |
| `related_work.svg` | **wrong axis** | Scores comparators on "learns from feedback" — the RL framing, closed by measurement on 08-24. The comparator set is now multi-tier KV caches only, and the axis is fetch-vs-recompute. |
| `rl_proposal.svg` | **superseded premise** | Draws the serve->measure->price->train->deploy loop as the contribution. It is now Act 1 of the story: the thing we priced and closed. |
| `three_problems.svg` | **superseded premise** | "Cache policies are hand-written and frozen" was the RL motivation. |
| `four_decisions.svg` | **shape holds, numbers stale** | The lane framing survives into `03_five_lanes`; the magnitudes are pre-v4. |
| `policy_comparison.svg` | **numbers stale** | Pre-v4.1 policy deltas (the +4,159 ms trough figure came off the defective substrate). |
| `conservation.svg` | **holds** | The warming conservation law is unchanged; redrawn only if claim 2 gets a slide. |
| `pcr_reproduction*.svg`, `system_vs_pcr.svg` | **holds, off-narrative** | PCR reproduction (1.87x) and ablation still stand; they are backup slides now, not deck slides. |
| `architecture.svg`, `data_pipeline.svg` | **holds** | Engine extension and workload construction are unchanged. Folded into `01_setup`. |

Authoritative numbers: `docs/meetings/meeting_2026-08-31.md`.
