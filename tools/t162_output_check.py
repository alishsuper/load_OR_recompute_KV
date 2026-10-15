#!/usr/bin/env python3
"""T162 -- does a hit loaded from LMCache's CPU tier give the same answer as recomputing it? (registered 2026-10-15)

    tools/t162_output_check.py send --base URL --model M --workload W --out OUT.json [--n 16] [--max-tokens 32]
    tools/t162_output_check.py compare --lmcache A.json --gpucache B.json [--name qwen]

Why: T161 step a found LMCache 0.5.4's CPU-to-GPU copy into vLLM's fused KV layout (NL_X_NB_BS_NH_CS, the layout our serving
runs use) finishing at 2x the PCIe link's capacity and not restoring the source KV in a standalone probe, while the split layout
verified at link speed (results/notes/t161a_copy_probe_2026-10-15.md). TTFT never looks at the answer; this does.

send: each of the first --n distinct prompts of the workload is sent TWICE in a row, one request in flight, greedy (temperature
0), --max-tokens tokens, logprobs=1 so the generated tokens come back as a list. On the LMCache engine (vLLM's prefix cache off)
the first send recomputes and stores, the second loads the prefix from the CPU tier. On the control engine (no LMCache, vLLM's
prefix cache on) the second send is a GPU-cache hit -- correct by construction -- so its agreement with the first send is the
floor of numeric noise.

compare: per prompt, the leading run of identical tokens (second send against first) and exact agreement; the verdict is the
registered one (docs/notes/t162_output_check_2026-10-15.md):
  BROKEN   the LMCache engine's median leading match <= 4 tokens while the control's >= 16;
  CORRECT  the LMCache engine's median leading match >= 16 and its exact-match share >= the control's - 0.25;
  UNCLEAR  otherwise.
"""
import argparse
import json
import statistics as st
import sys
import time
import urllib.request

MAX_TOKENS = 32
BROKEN_AT, CORRECT_AT, EXACT_SLACK = 4, 16, 0.25


def prompts(workload, n):
    """The first n prompts with distinct document sets (no two share a cached prefix)."""
    out, seen = [], set()
    with open(workload) as fh:
        for line in fh:
            r = json.loads(line)
            k = r.get("prefix_key") or tuple(r.get("doc_ids", []))
            if k in seen:
                continue
            seen.add(k)
            out.append(r["prompt"])
            if len(out) == n:
                break
    return out


def complete(base, model, prompt, max_tokens, req_id):
    body = json.dumps({"model": model, "prompt": prompt, "max_tokens": max_tokens, "temperature": 0.0, "logprobs": 1}).encode()
    req = urllib.request.Request(f"{base}/v1/completions", data=body, method="POST",
                                 headers={"Content-Type": "application/json", "X-Request-Id": req_id})
    t0 = time.perf_counter()
    with urllib.request.urlopen(req, timeout=600) as resp:
        out = json.loads(resp.read())
    ch = out["choices"][0]
    return {"text": ch["text"], "tokens": (ch.get("logprobs") or {}).get("tokens") or [], "s": time.perf_counter() - t0,
            "prompt_tokens": out.get("usage", {}).get("prompt_tokens")}


def send(a):
    ps = prompts(a.workload, a.n)
    rows = []
    for i, p in enumerate(ps):
        first = complete(a.base, a.model, p, a.max_tokens, f"t162-{a.label}-{i:02d}-first")
        second = complete(a.base, a.model, p, a.max_tokens, f"t162-{a.label}-{i:02d}-second")
        rows.append({"i": i, "first": first, "second": second})
        print(f"  prompt {i:2d} ({first['prompt_tokens']} tokens): first {first['s']:.2f} s, second {second['s']:.2f} s, "
              f"leading match {lead(first['tokens'], second['tokens'])}/{len(first['tokens'])}", flush=True)
    with open(a.out, "w") as fh:
        json.dump({"label": a.label, "model": a.model, "base": a.base, "max_tokens": a.max_tokens, "rows": rows}, fh, indent=1)
    return 0


def lead(x, y):
    n = 0
    for a, b in zip(x, y):
        if a != b:
            break
        n += 1
    return n


def stats(doc):
    leads = [lead(r["first"]["tokens"], r["second"]["tokens"]) for r in doc["rows"]]
    exact = [r["first"]["tokens"] == r["second"]["tokens"] and len(r["first"]["tokens"]) > 0 for r in doc["rows"]]
    return {"n": len(leads), "median_lead": st.median(leads) if leads else None, "leads": leads,
            "exact_share": sum(exact) / len(exact) if exact else None}


def verdict(a, b):
    if a["median_lead"] is None or b["median_lead"] is None:
        return "PENDING"
    if a["median_lead"] <= BROKEN_AT and b["median_lead"] >= CORRECT_AT:
        return "BROKEN -- a hit loaded from LMCache's CPU tier does not give the recomputed answer"
    if a["median_lead"] >= CORRECT_AT and a["exact_share"] >= b["exact_share"] - EXACT_SLACK:
        return "CORRECT -- a hit loaded from LMCache's CPU tier gives the recomputed answer"
    return "UNCLEAR"


def compare(a_):
    with open(a_.lmcache) as fh:
        A = json.load(fh)
    with open(a_.gpucache) as fh:
        B = json.load(fh)
    sa, sb = stats(A), stats(B)
    print(f"T162 ({a_.name}): second send against first, leading identical tokens of {A['max_tokens']}")
    print(f"  LMCache CPU-tier load : median {sa['median_lead']}, exact {sa['exact_share']:.2f} of {sa['n']}; {sa['leads']}")
    print(f"  vLLM GPU-cache hit    : median {sb['median_lead']}, exact {sb['exact_share']:.2f} of {sb['n']}; {sb['leads']}")
    print(f"  first sends, LMCache engine vs control (both recompute): "
          f"{[lead(x['first']['tokens'], y['first']['tokens']) for x, y in zip(A['rows'], B['rows'])]}")
    for r in A["rows"][:3]:
        print(f"  e.g. prompt {r['i']}: recomputed {r['first']['text'][:70]!r}")
        print(f"                loaded     {r['second']['text'][:70]!r}")
    print(f"VERDICT ({a_.name}): {verdict(sa, sb)}")
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("send")
    s.add_argument("--base", required=True); s.add_argument("--model", required=True); s.add_argument("--workload", required=True)
    s.add_argument("--out", required=True); s.add_argument("--label", required=True)
    s.add_argument("--n", type=int, default=16); s.add_argument("--max-tokens", type=int, default=MAX_TOKENS)
    c = sub.add_parser("compare")
    c.add_argument("--lmcache", required=True); c.add_argument("--gpucache", required=True); c.add_argument("--name", default="")
    a = ap.parse_args(argv)
    return send(a) if a.cmd == "send" else compare(a)


if __name__ == "__main__":
    sys.exit(main())
