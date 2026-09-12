"""T89's analysis: the price of a deferral, from four banked arms of the same rule at four doses (2026-09-11).

Called by scripts/t89_deferral_price.sh after every arm banked; also runnable by hand on the banked files. Prints the
registration BEFORE any number, then per dosed arm: the realised deferral share and excess, DELTA_all (paired on the
common indices), DELTA_und (over the requests with NO priced decision -- the ones that only ever pay the externality),
and PRICE = DELTA_und x n_und / forced deferrals, in seconds per excess deferral. Writes results/sim/t89_price.json,
which scripts/t90_launch.sh reads for the gate -- the price is MEASURED here and never typed anywhere.
"""
import json
import math
import os
import re
import statistics as st
import sys

_RID = re.compile(r"rlkv\d{6}")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def rows(a, root=ROOT):
    d = json.load(open(os.path.join(root, f"results/prefetch_ceiling/{a}.json")))["results"]
    return {r["index"]: r["ttft"] for r in d if not r.get("error") and r.get("ttft") is not None}


def priced_ids(a, root=ROOT):
    P = set()
    try:
        for line in open(os.path.join(root, f"logs/wait_decisions_{a}.jsonl")):
            line = line.strip()
            if not line:
                continue
            row = json.loads(line); m = _RID.search(str(row.get("req_id") or ""))
            if m and row.get("margin") is not None and row.get("sticky", True):
                P.add(int(m.group(0)[4:]))
    except OSError:
        pass
    return P


def counters(a, root=ROOT):
    txt = open(os.path.join(root, f"logs/serve_standard_lru_{a}.log"), errors="replace").read()
    mx = lambda k: max([int(x) for x in re.findall(r"\b%s=(\d+)" % k, txt)] or [0])   # noqa: E731
    return mx("wait_defer"), mx("wait_fetch"), mx("wait_forced_defer")


def analyse(arms, out_path=None, root=ROOT):
    C = arms[0]; base = rows(C, root); bd, bf, _ = counters(C, root); bshare = bd / max(bd + bf, 1)
    lines = []
    p = lines.append
    p("(T89) THE PRICE OF A DEFERRAL (Crucial, Llama-2 TP2, conc 8, 4,800 requests per arm, ONE session, same rule in every arm)")
    p("  registered: VALID iff four arms bank PASS and the realised shares are monotone and >= 2 points apart.")
    p("  PRICE(arm) = DELTA_und x n_und / extra deferrals, in seconds per excess deferral. LINEAR if PRICE(+5) is")
    p("  within +/-40% of PRICE(+20); CONVEX if PRICE(+5) < 60% of PRICE(+20). T90 GATE OPEN iff PRICE(+5) < 3.0 s.")
    p("  Banked for comparison: T68 -4.35 s/deferral at +46 points, T80 -4.48 s at +20 points.")
    p("  PREDICTION, before the run: LINEAR, and the gate CLOSED.")
    p(f"  {C:<20}(control) mean {st.mean(base.values())*1000:>7.0f} ms  deferral share {bshare:.1%}  n={len(base)}")
    out = {"control": C, "control_share": bshare, "arms": []}
    for a in arms[1:]:
        r = rows(a, root); d, f, forced = counters(a, root); share = d / max(d + f, 1)
        common = sorted(set(base) & set(r))
        dall = [r[i] - base[i] for i in common]
        P = priced_ids(a, root)
        if not P:
            p(f"  {a:<20}INVALID: its decision log has no joinable rlkv request ids (the client sends X-Request-Id only with "
              "RLKV_TTFT_FEED set) -- the priced/undecided split cannot be made and no price is computed")
            out["arms"].append({"arm": a, "share": share, "excess_pts": excess * 100 if False else (share - bshare) * 100,
                                "forced": forced, "delta_all_ms": None, "delta_und_ms": None, "price_s": None, "unjoinable": True})
            continue
        und = [r[i] - base[i] for i in common if i not in P]
        m_all = st.mean(dall); se_all = st.stdev(dall) / math.sqrt(len(dall))
        m_und = st.mean(und) if und else float("nan")
        se_und = st.stdev(und) / math.sqrt(len(und)) if len(und) > 1 else float("nan")
        excess = share - bshare
        price = (m_und * len(und) / forced) if forced else float("nan")
        p(f"  {a:<20}(dose)    mean {st.mean(r.values())*1000:>7.0f} ms  deferral share {share:.1%} (+{excess*100:.1f} pts, {forced:,} forced)")
        p(f"  {'':22}DELTA_all {m_all*1000:+7.0f} +/- {se_all*1000:<4.0f}   DELTA_und {m_und*1000:+7.0f} +/- {se_und*1000:<4.0f} over {len(und):,} undecided")
        p(f"  {'':22}PRICE {price:+.2f} s per excess deferral")
        out["arms"].append({"arm": a, "share": share, "excess_pts": excess * 100, "forced": forced,
                            "delta_all_ms": m_all * 1000, "delta_und_ms": m_und * 1000, "price_s": price})
    shares = [bshare] + [x["share"] for x in out["arms"]]
    monotone = all(shares[i] < shares[i + 1] for i in range(len(shares) - 1))
    apart = all((shares[i + 1] - shares[i]) >= 0.02 for i in range(len(shares) - 1))
    joinable = not any(x.get("unjoinable") for x in out["arms"])
    p(f"  shares monotone: {monotone}; every step >= 2 points: {apart}; every dosed arm joinable: {joinable}")
    out["valid"] = bool(monotone and apart and joinable)
    if not out["valid"]:
        p("  VERDICT: INVALID -- the doses did not separate; nothing is measurable from this session")
        out["t90_gate_open"] = False
    else:
        p5, p20 = out["arms"][0]["price_s"], out["arms"][-1]["price_s"]
        ratio = p5 / p20 if p20 else float("nan")
        out["price_low_s"], out["price_high_s"], out["ratio"] = p5, p20, ratio
        shape = "LINEAR" if abs(ratio - 1) <= 0.40 else ("CONVEX" if ratio < 0.60 else "NEITHER")
        gate = abs(p5) < 3.0
        out["shape"], out["t90_gate_open"] = shape, bool(gate)
        p(f"  PRICE(+5) {p5:+.2f} s vs PRICE(+20) {p20:+.2f} s -> ratio {ratio:.2f} -> {shape}")
        if shape == "LINEAR":
            p("  VERDICT: LINEAR -- the externality is a constant per deferral. T68's and T80's -4.4 s IS the marginal")
            p("  price, every inversion must clear it, and only T80's best stratum (+5.08 s) ever could. The negative")
            p("  on novelty 3 is now quantitative: the room exists and costs more than it is worth to take.")
        elif shape == "CONVEX":
            p("  VERDICT: CONVEX -- near the rule's own operating point a deferral is cheaper than the average measured")
            p("  at large excess. A learner that stays close to the rule has room the arms at 20 and 44 points could not")
            p("  see, and T90 is justified.")
        else:
            p("  VERDICT: NEITHER -- the ratio sits between the registered bands; report the curve, claim no shape.")
        p(f"  T90 GATE: {'OPEN' if gate else 'CLOSED'} (PRICE(+5) {p5:+.2f} s against the 3.0 s bar; T80's best stratum was +5.08 s)")
    if out_path:
        json.dump(out, open(out_path, "w"), indent=1)
        p(f"  wrote {os.path.relpath(out_path, root)} (T90's launcher reads the gate from it)")
    return out, lines


if __name__ == "__main__":
    arms = sys.argv[1:5]
    if len(arms) != 4:
        sys.exit("usage: t89_price.py CONTROL DOSE5 DOSE10 DOSE20")
    _, lines = analyse(arms, os.path.join(ROOT, "results/sim/t89_price.json"))
    print("\n".join(lines))
