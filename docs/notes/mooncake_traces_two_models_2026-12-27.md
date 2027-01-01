# Kimi's Mooncake traces on Qwen3-8B and Mistral-7B, in the current setting (T292) -- REGISTRATION

**Status: BINDING since 2026-12-28, before any session's first arm (the user, 12-27: arms s b e a n; one session a model and trace; no new Llama-3.1-8B session).**
No session arm has run. The two measuring steps ran on 12-27/28 (section 4); they are not results. The pilots run next; they are
not results either, and they gate the sessions: a session starts only if its model's pilot shows the four things of section 4,
and otherwise a dated amendment to this note precedes any session. The draft of 12-27 said the status would change after the
pilot; it changes before it because the user decided the three open points on 12-27 and asked for the sessions to follow the
pilots without a stop. Nothing in sections 5 to 8 was written with a pilot's or a session's number in hand.

Words: *the preload* is the read of a waiting request's SSD part into CPU memory before its admission; *load or recompute* is the
choice made at admission; *never load* recomputes every prefix. The repository's code and older notes number the two decisions; this
note does not.

## 1. The question

On Llama-3.1-8B, with Kimi's public Mooncake traces (multi-turn chat and tool-agent) under a load that changes within the run, our
rule was the fastest policy over the run and far ahead of always load and of the offline estimate. Does that hold on two more
models, Qwen3-8B and Mistral-7B, in the setting the latest runs use?

## 2. The case (no engine time: the earlier results at their source, and the workloads' manifests)

**The traces on Llama-3.1-8B (T275; `docs/notes/mooncake_traces_chat_and_agents_2026-11-30.md`, section 7; re-read 12-27 with
`tools/analysis/analyze_mooncake_traces.py --session`).** Setting: the earlier tier SSD, the SSD-busy job a writer, up to 16
clients, 4 running slots, a 4 GB CPU tier a GPU, 2,000 requests in ten phases of 200 (q s c b q c s q b q), the 32k window. Two
sessions a trace, pooled; TTFT per request, seconds:

| trace | s | e | a | n | s - n, whole run | s - a, whole run (a session) |
|---|---|---|---|---|---|---|
| chat | 41.01 | 53.52 | 52.87 | 41.62 | -0.61 +- 0.34 | -11.62 +- 1.74, -12.09 +- 1.79 |
| tool-agent | 19.29 | 23.04 | 22.95 | 19.83 | -0.54 +- 0.23 | -3.50 +- 0.64, -3.82 +- 0.71 |

The registered reading there: s FOLLOWS the best baseline (n) on both traces. s was behind n while the SSD was busy (chat +3.37,
tool-agent +0.49) and ahead of it while quiet or CPU-busy.

**Run-to-run spread of those sessions (the bars of section 6 rest on it).** s - n over the whole run, a session at a time: chat
-0.56 +- 0.43 and -0.66 +- 0.41 (the two sessions differ by 0.10 s); tool-agent -0.73 +- 0.26 and -0.34 +- 0.35 (they differ by
0.39 s). Both differences are inside two of the sessions' combined 25-request block standard errors (1.19 s and 0.87 s). So the
block standard error covers the run-to-run spread seen, and a bar of two standard errors is not narrower than that spread.

**The fix test in the current setting (T277, session lm_tf2; `docs/notes/mooncake_traces_fix_test_2026-12-04.md`).** The chat
trace on Llama-3.1-8B, on the T500 with the reading SSD-busy job, arms s, b, n: b - s -0.55 +- 0.35 over the whole run, -3.63 +-
0.96 while the SSD is busy, +0.93 +- 0.89 while both are busy; b - n -1.92 +- 0.34; s - n -1.37 +- 0.47. Its formal status:
not formally read; see the fix-test note. It is the only trace session in the current setting, and it is one session of one trace.

**The four new workloads** (`tools/run/trace_workload.py --n 2000 --start 1000 --order spread --max-tokens 32000`, verified with
`--verify`; manifests in `data/workload/`): `mcconv2000sp32q`, `mctool2000sp32q` (Qwen3-8B's tokenizer), `mcconv2000sp32m`,
`mctool2000sp32m` (Mistral-7B's). The same trace window and the same block structure as Llama-3.1-8B's `...32t`: 2,000 requests,
spread order (at least 131,072 tokens and 65,536 new tokens between a request and its session source), 512-token blocks; chat
26,352 distinct blocks, every request starting with the shared block, 188 over-window requests left out; tool-agent 13,567
distinct blocks, 41.5 % starting with the shared block, 94 left out. Only the tokenizer that cuts our text differs.

**The models.** Qwen3-8B: a 40,960-token window, 147,456 bytes of prefix KV cache per token (Llama-3.1-8B and Mistral-7B:
131,072). Mistral-7B-Instruct-v0.3: a 32,768-token window, exactly the serving window. Neither was served at this window here
before (their RAG runs used 8,192).

## 3. What changes against T275

The runner is T275's with named changes (`experiments/mooncake_traces_chat_and_agents/run_mooncake_traces_two_models.sh`, T292-1
to T292-6): the model is an argument (its phase line, its arm letter, its tokenizer's workloads); the setting is fixed to the
current one (the T500, the reading SSD-busy job at 128 threads, busy at 5 ms a read); the model's two constants on this SSD come
from a table in the runner (Llama-3.1-8B: 243 us a token, 2,733 MB/s; Qwen3-8B: 270 and 2,765; Mistral-7B: 267 and 2,636, from the measuring steps of
section 4; a model without values is refused by every mode but the measuring one); the arms are selected from s, b, e, a, n; a start that is refused stops the session and the
launcher. Everything else -- arm environments, banners' preflight, the effect gate, the arm verdict, the other jobs' check -- is
the donor's.

## 4. The measuring step and the pilot (before any session; never results)

**The measuring step** (`RLKV_T292_MODE=rate`, a model at a time). One arm, x, 280 requests of the model's RAG workload
(`hiloc4800` for Qwen3-8B, `hiloc4800MiL` for Mistral-7B), no other job, served at the sessions' 32k window. The same procedure
gave Llama-3.1-8B's values on this SSD. The RAG workload and not the trace: the reading takes the medians over the first 250
requests and needs 30 decisions and 10 measured reads there; the trace in the spread order reuses little that early (T275's
pilot: 34 decisions in 400 requests). It must show: a last line with two values (the median recompute price in us a token, the
median quiet read rate in MB/s); a price inside the effect gate's band. The two values go into the runner's table in a commit
before the pilot. Open point for the user: for Llama-3.1-8B the table keeps the model's earlier price (243) although the same
step's median read 256; whether Qwen3-8B and Mistral-7B take the step's median or their earlier 267 is decided with the values in hand.

**Done 12-27/28.** Qwen3-8B (`lm_rtq1wx_s16b4`): 270 us a token, 2,765 MB/s. Mistral-7B (`lm_rtm1mx_s16b4`): 267 us a token,
2,636 MB/s. Both arms: 280 requests, no client error. The table takes the step's medians for both models (for Mistral-7B the
median equals its earlier price; for Qwen3-8B it is 3 us above it).

**The pilot** (`RLKV_T292_MODE=pilot`, a model at a time, the chat trace). Arms s and n, 600 requests each, three phases of 200
(q s q). It must show: the model serves the trace at the 32k window with no request refused for length and no out-of-memory
abort; every banner check, the effect gate and the other jobs' check pass on both arms; arm s makes decisions with an SSD part
and loads some of them; the time an arm takes (for the hours of section 5). No number of a pilot is a result or enters a reading.

**Amendment, 2026-12-28 (before any session's first arm; the user's word of 12-28).** The first pilot (Qwen3-8B, `lm_tcqp1`)
was ended in its arm s by the drive gate's low-throughput rule, about 590 requests into its 600, in the last quiet phase: the arm's own
stores of new prefixes (about 450 MB/s on this trace) kept the tier SSD utilised while it moved under the rule's bar. Up to
there the model served the trace at the 32k window, no request was refused for length, no out-of-memory abort, and every
banner check and the effect gate passed. The trace stores new prefixes at this rate in every arm alike, so for the trace arms
of this task (modes pilot and full; not the measuring step) that rule judges only the utilised samples that move at least
as many bytes by reads as by writes (`tools/guards/drive_gate.py`, `reads_only`; the runner writes the arm's mark, T292-7).
What this gives up: slow reads under a larger write stream are not seen by this rule. Loads compete with the arm's own stores
in every arm; that is part of what is measured. The pilots are run again under new names (`lm_tcqp2`, then `lm_tcmp1`);
`lm_tcqp1` is not a result and enters no reading. Sections 5 to 8 are unchanged.

## 5. Arms and sessions (open where a decision is open)

**Decided (the user, 12-27):** both forms of ours, so the arms of a session are s b e a n; one session a model and trace,
forward: Qwen3-8B chat `lm_tcq1`, tool-agent `lm_ttq1`; Mistral-7B chat `lm_tcm1`, tool-agent `lm_ttm1` (20 arms, about 40 h);
no new Llama-3.1-8B session -- option (i) below. The table and the two points under it are kept as they were written.

Arm n runs in every session. Times: a chat arm about 2.3 h, a tool-agent arm about 1.7 h (Llama-3.1-8B's; the pilot corrects them).

| open decision | option | arms a session | GPU time, both models, one session a trace |
|---|---|---|---|
| which arm is ours | s (as the main run) | s e a n | about 32 h |
| | b (s + the two fixes) | b e a n | about 32 h |
| | both | s b e a n | about 40 h |

- **One or two sessions a trace.** Two (forward, reverse) doubles the hours above: about 64 h, or 80 h with both arms. One
  session reads against its own block standard error only; a second lets the technical trigger of section 6 be checked.
- **The Llama-3.1-8B comparator on this SSD.** (i) None new: T275's sessions (the earlier SSD, the writer) and lm_tf2 (current
  setting, chat only, s b n) are cited with their settings. (ii) One session a trace on Llama-3.1-8B in the current setting with
  the chosen arms: about 16 h (four arms) or 20 h (five).
- Before the sessions: the measuring step about 0.7 h a model, the pilot about 2 h a model.

Session names proposed (unused: no result file, no log, no mention): Qwen3-8B chat lm_tcq1 / lm_tcq2, tool-agent lm_ttq1 /
lm_ttq2; Mistral-7B lm_tcm1 / lm_tcm2, lm_ttm1 / lm_ttm2; Llama-3.1-8B lm_tcv1 / lm_tcv2, lm_ttv1 / lm_ttv2; pilots lm_tcqp1,
lm_tcmp1; measuring steps lm_rtq1, lm_rtm1. The first session of a trace runs forward, the second reverse.

## 6. The readings (`tools/analysis/analyze_mooncake_traces_two_models.py`; a model and a trace at a time, pooled over its sessions)

TTFT per request, joined by index within a session; +- the 25-request block standard error over all the sessions' blocks. The bar
is two standard errors (section 2: not narrower than the run-to-run spread of T275's sessions).

- **T1, ours over the whole run** -- for each of s and b that ran, against the best baseline that ran (by pooled mean): **LEADS**
  if ours - best < 0 beyond the bar, **FOLLOWS** within it, **BEHIND** beyond it the other way. T1 fails if BEHIND.
- **T2, the two fixes where the SSD is busy** (only if s and b both run) -- b - s over the SSD-busy and both-busy phases: **MET**
  if < 0 beyond the bar; NOT MET otherwise.
- **T3, the two fixes where it is calm** (only if s and b both run) -- b - s over the quiet and CPU-busy phases: **MET** if not
  above the bar. T3 fails if b is slower there beyond the bar.
- **NOT READ**: an arm failed one of the main run's checks (banners, switches, the other jobs against the schedule, the SSD-busy
  job not the reading one), ours lacks the no-probe banner, a fix banner on an arm other than b or missing on b, or the arms of
  a session ran at different windows. **RUNNING**: an arm missing.
- **A further session** only on a technical trigger, never on who won: an arm NOT READ, or two sessions whose ours - best differ
  by more than two of their combined standard errors.
- Described beside, not read: the means per condition, ours against each baseline per condition, the settled requests alone.

## 7. Expected (written before any arm)

- Qwen3-8B: probably the same direction as Llama-3.1-8B -- ours well ahead of always load and of the offline estimate, near never
  load over the whole run -- with smaller gains: its prefix KV cache is 12.5 % larger per token, so each load reads more, and in
  its RAG runs under the changing load ours read level with the best baseline, not ahead. T1 expected FOLLOWS or LEADS; BEHIND is possible where the SSD is busy
  for long.
- Mistral-7B: no evidence either way on the traces. Its window equals the serving window, so the longest requests leave the
  least room; the pilot shows whether that matters.
- The fixes (if b runs): on lm_tf2 they helped while the SSD was busy and not while both were busy; one session, not formally
  read. No expectation is registered beyond "T3 holds".

## 8. Limits

- One box, two GPUs, three models at most; the traces carry Kimi's prefix structure with our text, not Kimi's prompts.
- T275's sessions and these differ in the tier SSD and in the SSD-busy job (a writer there, a reader here); a model-to-model
  comparison is clean only against a Llama-3.1-8B session in the current setting (section 5).
- The constants of the offline estimate are measured on the RAG workload and used on the traces, as on Llama-3.1-8B.
- With one session a trace the technical trigger between sessions cannot be checked.
- A pilot's numbers are not results.

## Amendment 2027-01-01 (the user, 01-01: the run check below is changed and the session runs again)

- **What happened (12-31 15:40):** in the Mistral-7B tool-agent session `lm_ttm1` the arms s and b were each ended at the
  300-request check of the run ("the levers fit each hit to its predicted wait: pf_fit_checked=0"), and the launcher stopped. No
  arm of that session is saved; its two started arms are not results and are not read.
- **The cause, read from the serving logs:** on this trace and model no chunk had left CPU memory for the SSD by request 300 (the
  workers had answered 270 lookups at arrival and found no chunk on the SSD; the first hit with a part on the SSD came at about
  request 298), so there was no hit to weigh. On Qwen3-8B the first such hit came at about request 175 and the check passed.
- **The change (`tools/guards/effect_gate.py`, `tests/test_effect_gate_nothing_on_the_ssd_yet.py`):** while an arm is running, its
  workers have answered lookups and none has found a chunk on the SSD, the check is a NOTE, judged again at the 1,500-request check
  and at the end of the arm; at the end the same reading still FAILS, and so does an arm whose workers never answered a lookup. No
  serving-path file and no reading of section 6 changes.
- **The session:** Mistral-7B on the tool-agent trace runs once more under the unused name `lm_ttm2`, forward, arms s b e a n,
  everything else as registered in section 5. `tools/analysis/analyze_mooncake_traces_two_models.py` reads `lm_ttm2` for this
  model and trace. The three saved sessions (`lm_tcq1`, `lm_ttq1`, `lm_tcm1`) are unchanged.
- **Limit added:** the arms of this fourth session run under the changed check, the fifteen saved arms ran under the earlier one;
  the check decides only whether an arm is ended early, not what is measured.
