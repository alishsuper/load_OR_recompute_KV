# Risk 5 — generalization: the five steps, with cost

*Written 2026-08-27 17:50. Risk 5 as recorded on 08-26: "single machine, consumer GPUs, one
pair of models." It cannot be fixed on one box; it can be turned from one machine / one model
pair into a claim with several independent legs. Ordered by value per GPU-hour. Times are
wall-clock on the 2× RTX 3090 box unless stated; every arm is ~2.5 h for 4,800 closed-loop
requests, ~2 h for 2,400 open-loop, ~45 min for a 1,000-request short arm, plus ~5 min engine
start and a ~25% chance of one init-hang retry per start (`llama-tp2-init-hang`).*

| # | step | what it buys | GPU / wall time | cost outside GPU | when |
|---|---|---|---|---|---|
| **1** | **Same-family architecture pair: Llama-3-8B (GQA, 8 KV heads) beside Llama-2-7B (MHA, 32).** Keep vs bypass, 4,800 each, same session. | Removes the "you measured a model-family difference, not an attention difference" objection — the strongest single addition to R1. Third model for goal 3. | download ~20 min (running, on `/mnt/tier`) · smoke arm 200 req **~30 min** · keep **~2.5 h** · bypass **~2.5 h** → **~6 h**; +2.5 h if the warming arm (R2) is added | new tokenizer (128k vocab) and 8k context: the workload must be re-tokenized once (CPU, ~15 min); config block for the new model | **Sat 08-29**, after the closed-loop gate pairs |
| **2** | **Context-length sweep** — prefix length ×0.5 / ×1 / ×2 (×1 = the banked runs), tier on vs off, open loop. | Bytes-per-request is the axis real deployments differ on; gives the crossover as a function of a quantity a reader can compute for their own workload, with *real* bytes on the *real* path (unlike the synthetic PCIe dose). | workload generation (CPU) **~30 min**; per model: 2 new lengths × 2 arms × ~2 h = **~8 h**; both models **~16 h** | none | **Sun 08-30** Llama only (8 h); Qwen the following week |
| **3** | **The conditional statement** — claim the *sign* under a stated condition: κ (bytes/token ÷ bandwidth vs prefill rate) *and* secondary-tier lookup wait exceeding recompute time; our numbers as one measured instance. Extend the κ model with the wait term. | Makes the claim generalizable without claiming a number; explains why pure-bandwidth estimators (MTDS, CacheTune) miss it. | **0 GPU**; ~half a day of analysis + writing once tonight's A/B names the host variable | — | writing week (after 08-31) |
| **4** | **One pair per model on datacenter hardware** (cloud A100/H100 + local NVMe): keep vs bypass, both models. | The only true "does it travel" test. Faster PCIe + faster drive may *not* flip Llama — which would locate the crossover in hardware terms, also a result. | setup (image, vLLM 0.26, models, workload) **~2 h**; 4 arms at ~1.5 h on A100 **~6 h** → **~8 h instance time ≈ $20–40** at $2–4/h; ~1 day wall | needs the advisor's OK to spend; a cloud account | **week of 09-01**, raised as a decision at Monday's meeting |
| **5** | **Real SSD-bandwidth throttle** via cgroup `io.max` on the engine's cgroup (device-level, not synthetic bytes): 3 throttle levels on Llama, keep arm only (the bypass arm does not read the SSD, so its baseline holds). | Emulates slower storage on our own box; moves the axis we now know matters (lookup wait) in a controlled way. | cgroup delegation once (root, **~30 min**); 3 arms × 2.5 h **~7.5 h** | needs root once (`sudo` rule for `cgcreate`/`io.max` write) | after 1 and 2; lower priority because it moves a known axis rather than a new one |

**Totals:** steps 1 + 2 (Llama) fit the weekend: ~14 h of GPU across Sat/Sun around the
closed-loop gate pairs. Step 3 is free. Step 4 is ~$40 and one day, pending approval. Step 5
is a full night if wanted.

**Bring-up notes for step 1 (do before Saturday, no GPU):** `RLKV_MODEL=$PWD/models/llama-3-8b-hf`
(symlink to `/mnt/tier/models/llama-3-8b-hf`); check `hw_etiquette.py` KV sizing for 8 KV heads
(block bytes drop 4×: 8.4 → 2.1 MB); re-tokenize `hiloc4800L` prompt lengths for the 128k
vocabulary; the engine args block otherwise identical to `belady_v4_pair.sh`. Pre-register
before the pair: tier value on Llama-3-8B is expected to land on the GQA side (tier PAYS, as on
Qwen); falsifier: tier costs at t < −2 ⇒ the architecture attribution fails and R1 becomes a
model-pair observation.


*Added 08-27 19:50 (not a risk-5 item, queued beside these): `scripts/ol375_pair.sh` — gate value at 0.375 req/s, open loop, full + gated (~4 h), Sunday on `touch logs/OL375_GO`. Pins the gate's zero crossing between 0.35 and 0.40 for the utilisation threshold in the operating rule.*
