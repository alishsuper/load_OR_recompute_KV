# HANDOFF — 08-31 deck (figure session) — v2, Saturday 19:10

Read `OUTLINE.md` (six slides, 15 min) and take every number from `NUMBERS.md` / `data/*.csv` — never
retype from chat. Meeting-folder rule: every figure lives here as svg + png, numbered in slide order,
with `render.sh` and an index; reuse from `../08282026/svg` only by copying into this folder. The
experiment session refreshes numbers Sunday ~17:00; figures marked [Sun] get one more data row then.

## Figure list, in slide order
| # | figure | status | source / notes |
|---|---|---|---|
| 01 | architecture with the decision point on the SSD-hit path | reuse `04a_architecture` | no numbers |
| 02 | tier value by model — three bars ordered by KV heads (Qwen 4, Llama-3 8, Llama-2 32), error bars, t on each | update `tier_value_by_model` | `data/tier_value_by_model.csv`; caption "three 7B-class models, two signs, one variable — KV heads" |
| 02b | (optional panel) drive await vs lookup wait per arm, two clusters + the Llama-3 point (queue 35 / 7 ms) | new/update | `data/sar_await_by_arm.csv` + NUMBERS.md |
| 03 | the gate ladder — bars: no gate 6.92 · fixed 5.96 · adaptive 5.85 · fetch-delay bandit 6.84 · [Sun: TTFT learner]; deltas vs the previous step with ± and t; p99 as a small marker | new (replaces `gate_results`) | `data/gate_ladder.csv` |
| 03b | inset: adaptive vs fixed by segment — fill −270 / 600–2,400 +278 / 2,400–4,800 +340 | new | NUMBERS.md slide 3 |
| 03c | (optional) open-loop `gate_vs_load` — keep from 08282026 | reuse | — |
| 04 | learnability — four bars: oracle 1,944 · learned 1,147 (59%) · adaptive rule (~38%, online) · constant 497 (26%) | new | `data/learnability.csv` |
| 05 | controller diagram: measured context → learner → fetch / recompute → measured TTFT feeds back; the adaptive rule drawn as the default path with the learner as a guarded override (the T24 floor) | new, no numbers | — |
| B1 | risk-1 mechanism: replay throughput vs time, shaded "DRAM-only engine running" (min 0–143), flat 0.85 → 3.9 GB/s; reference line 3.3 (alone) | new | `data/tier_replay_v3_phases.csv` (steady = r_ops > 0; mixed = read+write MB/s / 1000) |
| B2 | methodology / pairing gate | reuse `A1_methodology` | add "check 9: substrate (per-lookup wait ratio)" |
| B3 | LMCache set | reuse (08282026 numbers) | −108 / −195 / −303 |
| B5 | bandit diagnostic: defer share 52% vs ~3%, SSD reads 24 vs 427 MB/s, p50 / p99 both arms | new, small | NUMBERS.md slide 5 |

Wording rules for every caption: "fail condition met / not met" (not "falsifier"); never "beats PCR" or a
TTFT win over PEEK; the controller results are Llama-2 (MHA) results, scoped so.

## History of incremental notes (superseded by the table above; kept for provenance)
## 08-29 08:20 — Llama-3-8B pair banked: third bar for `tier_value_by_model`
Add Llama-3-8B (GQA, 8 KV heads) to the tier-value-by-model figure: **+1,496 ± 28 ms (t=54),
n=4,792**, keep 3.894 s vs bypass 5.389 s TTFT; source `results/prefetch_ceiling/belady_rec_l3.json`
/ `bypass_l3.json`. Order the bars by KV heads (Qwen 4 → Llama-3 8 → Llama-2 32) so the sign change
reads as a geometry axis. Slide-2 caption: "three 7B-class models, two signs, one variable — KV heads".
For the sar panel, the Llama-3 keep arm ran the drive at queue 35 / 7 ms await; Llama-2 arms
1,500+ / 120–230 ms (numbers in the ledger entry 08-29 08:20).

## 08-29 11:25 — adaptive pair banked (slide 5 / slide 3 figure `gate_results`)
Add a third bar or row to the closed-loop gate figure: **fixed 256 MB gate 6.088 s → adaptive cap
5.847 s (+241 ± 68 ms, t=3.5), p99 20.7 → 18.0, thr +6.4%**; source `results/prefetch_ceiling/gated_g11.json`
/ `adaptive_g11.json`. A per-segment inset is worth it: fill −270 ms, 600–2,400 +278, 2,400–4,800 +340
(the learned-controller argument in one picture: the hand rule loses where the state changes fastest).

## 08-29 16:05 — bandit pair banked (slide 5): add the bandit bar, keep it honest
Closed-loop gate figure, fourth bar: **fetch-delay bandit 6.844 s (−887 ± 68 vs the adaptive rule's 5.957)**,
with p99 14.3 vs 22.3 shown beside it (the bar loses on the mean, wins on the tail). Source
`results/prefetch_ceiling/adaptive_g12.json` / `bandit_g12.json`. If a small diagnostic panel fits: the
bandit deferred 52% of SSD hits vs the rule's ~3% (`gate_deferred` 1,936 of ~62k), SSD reads 24 vs 427 MB/s.
Sunday's TTFT-reward bandit (`ttft_g13`) would be the fifth bar if it lands before the deck freezes.

## 08-29 18:50 — risk-1 mechanism panel (backup slide / risk register): T22 v3
One line chart from `data/tier_replay_v3_phases.csv` (columns t, read_MBps, write_MBps; steady windows
= r_ops > 0): mixed GB/s vs minutes, with a shaded band "DRAM-only engine running" (minute 0–143) — the
drive sits flat at 0.85 GB/s under an engine that sends it nothing, and climbs to 3.9 GB/s within minutes
of the engine stopping. Caption: "the slow state is the engine's own data movement starving the NVMe
path — reproduced without any SSD traffic from the engine". Reference line at 3.3 GB/s (the drive alone,
T22 v2) if it fits.
