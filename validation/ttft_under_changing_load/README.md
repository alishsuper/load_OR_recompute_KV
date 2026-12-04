# TTFT under changing load, three models: checking the published table

The table is slide 56 of the 11-23 deck (presented 11-30; the deck itself is not in this repository). Task IDs: T262, T265,
T266, T269 (`docs/NAMES.md`).

![the published table, slide 56](published_table.png)

## Rebuild the table (one command, standard library only)
```
python3 validation/ttft_under_changing_load/rebuild_table.py
```
It recomputes all 105 cells (7 policies x 3 models x 5 columns) from the per-request result files and compares each with the
slide's own table (`published_table.csv`, read cell by cell from the slide's .pptx). Expected last line:
`105 of 105 cells match the published table`. `tests/test_rebuild_table.py` runs the same check in the test suite.

## The data behind each cell
Each policy ran in two sessions per model (one with the arms in forward order, one in reverse), 2,000 requests each. Every
request's TTFT is in `results/prefetch_ceiling/<session><model><arm>_s16b4.json` (`results`: index, TTFT, end-to-end
latency, output tokens; `summary.provenance`: commit, switches, hardware). How the file names decode: `results/README.md`.

| model | arms s, x, q, n | arms h, e, a |
|---|---|---|
| Llama-3.1-8B | `lm_dx1v*`, `lm_dx2v*` | `lm_dw1v*`, `lm_dw2v*` |
| Qwen3-8B | `lm_dn4w*`, `lm_dn5w*` | same sessions |
| Mistral-7B | `lm_dn7m*`, `lm_dn8m*` | same sessions |

Arms: `s` decision 1 + decision 2 (ours), `x` decision 1 (ours), `q` decision 1 + preload, `n` always recompute, `h` load +
preload (CachedAttention-style), `e` offline estimate (Mooncake-style), `a` always load (LMCache). Llama-3.1-8B's s, x, q, n
come from the run after the no-probe fix (T269), its h, e, a from the run before it (T266); always recompute ran in both
(24.15 s and 24.22 s), which is what joins them.

**The method.** A cell is the mean of the two sessions' mean TTFTs. "Whole run" averages all of a session's requests; a
condition column averages the requests served while that condition held: the other jobs change every 200 requests in the
order quiet, SSD busy, CPU busy, both busy, quiet, CPU busy, SSD busy, quiet, both busy, quiet. So each condition column
covers 400 (SSD busy, CPU busy, both busy) or 600 (quiet) requests per session.

**Failed requests.** 5 of the 84,000 requests failed mid-run ("Server disconnected": the client lost the connection) and have no
TTFT; they are left out of the means and the script lists them (one each in `lm_dx1vx`, `lm_dx2vq`, `lm_dx2vn`, `lm_dn4wh`,
`lm_dn5wx`).

## Run logs and per-request decisions
The engine's log of every arm (42 logs, ~1.2 GB unpacked) is published as the release
[`ttft-under-changing-load`](https://github.com/alishsuper/load_OR_recompute_KV/releases/tag/ttft-under-changing-load) of this
repository (too large for the tree; `run_logs/README.md` lists its files). From a log, `extract_logs.py` writes every decision as CSV rows that join to the
result file by request index:
```
gh release download ttft-under-changing-load -D release/     # or download the files from the release page
zstd -dc release/serve_logs.tar.zst | tar -xf -              # -> logs/serve_lmcache_<arm>.log, 42 files
python3 validation/ttft_under_changing_load/extract_logs.py logs/serve_lmcache_lm_dx1vs_s16b4.log --out decisions/
```
- `decisions.csv` -- decision 1 for each request at admission: how many cached tokens it loaded (`cut`) and from where
  (`class`), the two prices it compared (`t_load_ms`, `t_rec_ms`), the measured inputs (`p_us` the GPU's recompute price a
  token; `rC_mbps`, `rS_mbps` the CPU and SSD rates; `waitS_ms` the SSD's wait) and where the hit was (`hC` / `hS` chunks in
  CPU memory / on the SSD);
- `preloads.csv` -- decision 2's lookup at arrival (the hit, the queue ahead, the predicted wait);
- `promotions.csv` -- each preload a GPU's worker carried out (chunks, bytes, milliseconds);
- `admits.csv` -- each admission attempt and the request's wait in line.

The extracted CSVs of all 42 arms are in the release too (`decisions.tar.zst`; `decisions/README.md`).

What ran (runners, launchers, the exact settings of every arm): `experiments/ttft_under_changing_load/README.md`,
`config/arms_ttft_under_changing_load.md`.
