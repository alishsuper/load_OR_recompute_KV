#!/usr/bin/env python3
"""T149 -- the CPU-load and GPU-hit terms at every state, both models: what a hit's load from LMCache's CPU tier, and a hit in
vLLM's own GPU prefix cache, save per token against recomputing the same tokens -- idle, light, busy, overloaded, on Llama-2
and Qwen2.5, with a control that holds under load.

    tools/t149_analysis.py lm_z1 --phase llama --term gpu            (one session: PENDING)
    tools/t149_analysis.py lm_z1 lm_z2 --phase llama|qwen --term gpu|cpu   (the registered verdict, per state)

REGISTERED 2026-10-09, before any arm ran (docs/notes/t149_terms_all_states_2026-10-09.md).

  gpu term, per arm (<prefix><p>g_<state>): the twins workload with a coin IN THE PROMPT -- a hit twin repeats its original's
    document prefix exactly (vLLM's GPU cache serves it), a miss twin carries MISS_PREFACE (no block matches; it is prefilled
    whole). Hit twins against miss twins, same arm, same queue: d = mean TTFT(miss) - mean TTFT(hit), ms (interval from the two
    sides' variances); g = d / mean shared prefix tokens of the hit twins, us per cached token = what the GPU hit SAVED.
  cpu term, per arm (<prefix><p>c_<state>): every twin an exact CPU-resident hit (disk=0, prefix cache OFF); the scheduler's
    coin loads a share of them: T148's reading on CPU-only hits, loaded against recomputed, same arm: g in us per token.
  Per (model, term, state): CONFIRMS "the term costs far less than recomputing" if g's interval is wholly above 150 in every
    valid session (two at least); REFUTES if wholly below 100 in every valid session; INCONCLUSIVE otherwise. The implied term
    = p - g, with p the recompute price per token at that state (the five-terms note; the cpu arm's own mean price where the
    scheduler prices).
  VALID, gpu arm: banked; never-load (min_retrieve_tokens = 8192, nothing loaded); vLLM's config says enable_prefix_caching=True
    and reports a hit rate above 0; at least MIN_SIDE hit twins and MIN_SIDE miss twins joined to the TTFT feed.
  VALID, cpu arm: T136's coin validity; every hit CPU-only (no hit with an SSD part); enable_prefix_caching=False with a hit rate
    of 0.0 %; at least MIN_SIDE CPU-only hits per coin side.
"""
import argparse
import json
import os
import re
import statistics as st
import sys

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # 12-04: the tool sits in outdated_code/tools/
sys.path.insert(0, os.path.join(REPO, "tools"))
import t118_analysis as T   # noqa: E402  (read_arm: feed, summary, min_retrieve)
import t146_analysis as N   # noqa: E402  (never_load_counts, NEVER_K)
import t136_analysis as A   # noqa: E402  (read_arm for coin arms, validity)
import t148_analysis as C   # noqa: E402  (cpu_rows, saving, prefix_cache, ssd_hits)

STATES = (("s0b4", "idle"), ("s1b4", "light"), ("s8b4", "busy"), ("s32b4", "overloaded"))
MIN_SIDE, MIN_SESSIONS = 15, 2
G_CONFIRM, G_REFUTE = 150.0, 100.0
# the recompute price per token at each state, for the implied term (the five-terms note; Qwen's one-in-flight price from T143)
P_US = {"llama": {"idle": 222.0, "light": 223.0, "busy": 272.0, "overloaded": 277.0},
        "qwen": {"idle": 258.0, "light": 258.0, "busy": 260.0, "overloaded": 260.0}}
REGISTRATION = __doc__.split("REGISTERED", 1)[1].strip()


def workload_for(phase, term, state):
    if term == "cpu":
        return "hiloc4800LG" if phase == "llama" else "hiloc4800QG"
    small = state in ("s8b4", "s32b4")
    return ("hiloc4800LGh10" if small else "hiloc4800LGh50") if phase == "llama" else ("hiloc4800QGh10" if small else "hiloc4800QGh50")


def arm_name(prefix, phase, term, state):
    return f"{prefix}{phase[0]}{term[0]}_{state}"


def rid(index):
    return f"rlkv{index:06d}"


def twins_of(workload, root=None):
    """{rid: (shared_prefix_tokens, hit)} for the twin rows of a workload file."""
    p = os.path.join(root or REPO, "data", "workload", workload, "requests.jsonl")
    out = {}
    with open(p) as fh:
        for i, line in enumerate(fh):
            r = json.loads(line)
            if "gpu_twin_of" in r:
                out[rid(i)] = (int(r["shared_prefix_tokens"]), bool(r.get("twin_hit", True)))
    return out


def twin_sides(feed, twins):
    """(hit twins' TTFT ms, miss twins' TTFT ms, mean shared tokens of the hit twins) from a feed {rid: ttft_s}."""
    hit = [feed[r] * 1e3 for r, (_, h) in twins.items() if h and r in feed]
    miss = [feed[r] * 1e3 for r, (_, h) in twins.items() if not h and r in feed]
    shared = st.mean(s for r, (s, h) in twins.items() if h and r in feed) if hit else 0.0
    return hit, miss, shared


def saving_g(hit, miss, shared):
    """(g, g_lo, g_hi, d, d_lo, d_hi, n_hit, n_miss) with g in us per cached token, or None under MIN_SIDE a side."""
    if len(hit) < MIN_SIDE or len(miss) < MIN_SIDE or shared <= 0:
        return None
    d = st.mean(miss) - st.mean(hit)
    se = (st.variance(miss) / len(miss) + st.variance(hit) / len(hit)) ** 0.5
    lo, hi = d - 1.96 * se, d + 1.96 * se
    return 1000.0 * d / shared, 1000.0 * lo / shared, 1000.0 * hi / shared, d, lo, hi, len(hit), len(miss)


def state_word(g):
    """'confirms' / 'refutes' / 'open' / None from a (g, lo, hi, ...) tuple."""
    if g is None:
        return None
    if g[1] > G_CONFIRM:
        return "confirms"
    if g[2] < G_REFUTE:
        return "refutes"
    return "open"


def verdict(words, term, state_name):
    """words: the state's word per VALID session."""
    what = "a GPU hit" if term == "gpu" else "a CPU load"
    unit = "us per cached token" if term == "gpu" else "us per token"
    if len(words) < MIN_SESSIONS or any(w is None for w in words):
        return f"PENDING (needs {MIN_SESSIONS} valid sessions with the cell resolved; has {len([w for w in words if w])})"
    if all(w == "confirms" for w in words):
        return f"CONFIRMS -- {what} costs far less than recomputing it at the {state_name} state (saves more than {G_CONFIRM:.0f} {unit}, every session)"
    if all(w == "refutes" for w in words):
        return f"REFUTES -- {what} saves less than {G_REFUTE:.0f} {unit} at the {state_name} state in every session"
    return "INCONCLUSIVE"


def _serve_text(arm, root=None):
    p = os.path.join(root or REPO, "logs", f"serve_lmcache_{arm}.log")
    return open(p, errors="replace").read() if os.path.exists(p) else ""


def mean_price(text):
    v = [int(x) for x in re.findall(r"RLKV-DEC req=\S+ L=\d+ gpu=\d+ hits=\d+ hC=\d+ hS=\d+ p_us=(\d+)", text)]
    return st.mean(v) if v else None


def gpu_cell(prefix, phase, state, root=None):
    arm = arm_name(prefix, phase, "gpu", state)
    r = T.read_arm(arm)
    bad = []
    if not r["banked"]:
        return arm, None, ["not banked"], None
    text = _serve_text(arm, root)
    if r["min_retrieve"] != N.NEVER_K:
        bad.append(f"min_retrieve_tokens={r['min_retrieve']} (want {N.NEVER_K})")
    skipped, loaded = N.never_load_counts(text)
    if loaded:
        bad.append(f"LOADED {loaded} hit(s): not never-load")
    pc, hit_rate = C.prefix_cache(text)
    if pc is not True:
        bad.append(f"vLLM logged enable_prefix_caching={pc}, the gpu arm needs True")
    if not hit_rate:
        bad.append(f"vLLM reported no prefix-cache hit (rate {hit_rate})")
    tw = twins_of(workload_for(phase, "gpu", state), root)
    hit, miss, shared = twin_sides(r["feed"], tw)
    g = saving_g(hit, miss, shared)
    if g is None:
        bad.append(f"fewer than {MIN_SIDE} twins joined on a side ({len(hit)} hit / {len(miss)} miss)")
    return arm, r, bad, (g, shared, hit_rate)


def cpu_cell(prefix, phase, state, root=None):
    arm = arm_name(prefix, phase, "cpu", state)
    # 10-09 23:35: t136_analysis.read_arm takes the runner's CELL (arm, length label, workload, load, B), as t148_analysis.cells()
    # builds it -- the first session's reader crashed on a bare arm name ("too many values to unpack").
    r = A.read_arm((arm, "c", workload_for(phase, "cpu", state), state, 4), root)
    bad = []
    if not r["banked"]:
        return arm, None, ["not banked"], None
    word, why = A.validity([r])
    if word != "VALID":
        bad.append(why)
    text = _serve_text(arm, root)
    pc, hit_rate = C.prefix_cache(text)
    if pc is not False or (hit_rate or 0) > 0:
        bad.append(f"vLLM logged enable_prefix_caching={pc} with hit rate {hit_rate}: the cpu arm needs the GPU cache OFF")
    if C.ssd_hits(r):
        bad.append(f"{C.ssd_hits(r)} hit(s) with an SSD part: not CPU-only")
    rows = C.cpu_rows(r)
    x = C.saving(rows)
    if x is None:
        bad.append(f"fewer than {C.MIN_SIDE} CPU-only hits on a coin side ({sum(1 for h, _, _ in rows if h)} loaded / {sum(1 for h, _, _ in rows if not h)} recomputed)")
    return arm, r, bad, (x, mean_price(text))


def session_report(prefix, phase, term, root=None, out=print):
    """-> {state: word or None} for this session (None where the cell is invalid or unresolved)."""
    words = {}
    out(f"\n== {prefix} ({phase}, {term} term)")
    for state, name in STATES:
        if term == "gpu":
            arm, r, bad, x = gpu_cell(prefix, phase, state, root)
        else:
            arm, r, bad, x = cpu_cell(prefix, phase, state, root)
        if r is None:
            out(f"  {arm:<16} {name:<11} -- not banked --"); words[state] = None; continue
        s = r["summary"]
        line = f"  {arm:<16} {name:<11} n_ok {s['n_ok']:>4}  TTFT mean {s['ttft_mean'] * 1e3:>8,.0f}  P95 {s['ttft_p95'] * 1e3:>8,.0f} ms"
        p = P_US[phase][name]
        if term == "gpu":
            g, shared, hit_rate = x
            if g:
                line += (f"  | hit twins save g = {g[0]:+,.0f} [{g[1]:+,.0f}, {g[2]:+,.0f}] us per cached token ({g[6]} hit / {g[7]} miss; shared {shared:,.0f}; "
                         f"d {g[3]:+,.0f} [{g[4]:+,.0f}, {g[5]:+,.0f}] ms); implied T_GPU = {p - g[0]:,.0f} vs the 6.68 floor; vLLM hit rate {hit_rate}%")
            w = state_word(g)
        else:
            xx, pm = x
            if xx:
                pp = pm or p
                line += (f"  | CPU-only hits: loaded saves g = {xx[0]:+,.0f} [{xx[1]:+,.0f}, {xx[2]:+,.0f}] us per token ({xx[6]} loaded / {xx[7]} recomputed; "
                         f"{xx[8]:,.0f} tokens; d {xx[3]:+,.0f} [{xx[4]:+,.0f}, {xx[5]:+,.0f}] ms); price p {pp:,.0f}; implied T_CPU = {pp - xx[0]:,.0f} vs the 19.5 floor")
            w = state_word(xx)
        if bad:
            line += "\n     INVALID: " + "; ".join(bad); w = None
        else:
            line += f"   -> {w}"
        out(line); words[state] = w
    return words


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("prefixes", nargs="+")
    ap.add_argument("--phase", required=True, choices=("llama", "qwen"))
    ap.add_argument("--term", required=True, choices=("gpu", "cpu"))
    ap.add_argument("--root", default=None)
    a = ap.parse_args(argv)
    print("T149 -- registered reading (printed before any number):\n  " + REGISTRATION.replace("\n", "\n  "))
    per_state = {s: [] for s, _ in STATES}
    for pre in a.prefixes:
        words = session_report(pre, a.phase, a.term, a.root)
        for s, _ in STATES:
            per_state[s].append(words.get(s))
    print(f"\nVERDICT per state ({a.phase}, {a.term} term):")
    for s, name in STATES:
        print(f"  {name:<11} {verdict(per_state[s], a.term, name)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
