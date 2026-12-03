#!/usr/bin/env python3
"""T217 -- A: mixed hit lengths in one run, Llama-3 at up to 8: never-load, the rule alone, LMCache as shipped, the offline-estimate rule.

    tools/t217_analysis.py lm_k8 lm_m8

REGISTERED 2026-11-03, before any arm ran (docs/notes/t217_mixed_hits_2026-11-03.md).

  T215's runner on the mixed-length workload (scripts/t217_mixed_hits.sh): Llama-3-8B TP=2, B = 4, 1,000 requests of hiloc4800T3M (the
  same request sequence as hiloc4800T3L, each document cut to its own seeded budget of 132-3,232 tokens, so a cached prefix is 264-6,464
  tokens long), our copy, up to 8 offered (stoch_a); per session n never-load (LMCache's own threshold above the context), z the rule
  alone (every term measured at the hit), a LMCache as shipped (every hit loaded at admission), e the offline-estimate rule after Mooncake's
  Algorithm 1 (T215's mode, Llama-3's constants at up to 8; added 11-03 before any arm ran). Sessions k8 (forward) and m8 (reverse).
  Per request joined by id, ms.
  (1) "The rule beats both fixed policies in one run": CONFIRMS if (z - n) < -300 ms AND (z - a) < -300 ms in both sessions; REFUTES if
      in both sessions either (z - n) >= -300 or (z - a) >= -300; else INCONCLUSIVE.
  (2) "The rule beats the offline estimate": CONFIRMS if (z - e) < -300 ms in both sessions; REFUTES if >= -300 in both; else INCONCLUSIVE.
  Reported beside, never judged: the rule's decisions by hit-length bin (under 1,024 / 1,024-2,560 / 2,560-4,096 / over 4,096 tokens
  beyond the GPU's prefix) and, per bin, the paired differences against each fixed policy -- where the rule recomputed and where it
  loaded, and which fixed policy lost there; the two prices the rule saw per bin; the per-request oracle.
  Expectation, stated before the run: (1) CONFIRMS -- a hit under ~1,000 tokens prefills faster than the drive's 0.2 s wait plus its
  read (the rule recomputes it; always-load loses there), a hit over ~2,000 loads faster than it prefills (the rule loads it; never-load
  loses there); the mix has both. Fails if (1) REFUTES: the break-even is not inside the run (every hit still loads, as on hiloc4800T3L),
  or the rule's own cost at the hit eats the gain. (2) CONFIRMS: with no queue term the estimate prices even a 264-token hit at ~65 ms
  against ~66 ms of prefill and loads nearly every hit, as as shipped does.
  VALID per arm: T167's checks and the arm's banners (z the rule; n no rule, the threshold at the context; a no rule, the threshold 0).
"""
import argparse
import os
import re
import statistics as st
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import decision_breakdown as DB  # noqa: E402
import analyze_rule_llama3_busy_overloaded as T7  # noqa: E402
import analyze_preload_conversation_trace as T98  # noqa: E402  (queue_wait_s)

REGISTRATION = __doc__.split("REGISTERED", 1)[1].strip()
LETTER = "t"
STATE = "s8b4"
PREFIXES = ("lm_k8", "lm_m8")
KINDS = ("n", "z", "a", "e")
NAME = {"n": "never-load", "z": "the rule alone", "a": "LMCache as shipped", "e": "the offline estimate"}
BAND = T7.BAND
BINS = ((0, 1024, "under 1,024"), (1024, 2560, "1,024-2,560"), (2560, 4096, "2,560-4,096"), (4096, 10 ** 9, "over 4,096"))
BANNERS = {"z": ("SCHED RULE ACTIVE",), "n": (), "a": (), "e": ("SCHED RULE ACTIVE", "SCHED OFFLINE ESTIMATE ACTIVE")}


def rid_index(rid):
    m = re.search(r"rlkv(\d+)", rid)
    return int(m.group(1)) if m else None


def paired_sub(a, b, keep):
    """T7.K.paired over the ids `keep` accepts (by request index)."""
    fa = {r: v for r, v in a["feed"].items() if keep(rid_index(r))}
    fb = {r: v for r, v in b["feed"].items() if keep(rid_index(r))}
    return T7.K.paired({"feed": fa}, {"feed": fb})


def load_session(prefix, root=None):
    arms = {k: T7.arm(prefix, k, STATE, root, LETTER) for k in KINDS}
    for k, a in arms.items():
        if a["summary"] is None:
            continue
        t = T7.K._text(a["arm"], root)
        a["bad"] += [f"{b} missing" for b in BANNERS[k] if b not in t]
        if k in ("n", "a") and "SCHED RULE ACTIVE" in t:
            a["bad"].append("a fixed-policy arm ran the rule")
        a["wait_s"] = T98.queue_wait_s(a["arm"], root)
    bad = [f"{x['arm']}: {'; '.join(x['bad'])}" for x in arms.values() if x["bad"]]
    if bad:
        return {"bad": bad, "arms": arms}
    zn, za, ze = T7.K.paired(arms["z"], arms["n"]), T7.K.paired(arms["z"], arms["a"]), T7.K.paired(arms["z"], arms["e"])
    if zn is None or za is None or ze is None:
        return {"bad": ["fewer than 30 requests joined"], "arms": arms}
    dec, _ = DB.decisions(arms["z"]["arm"], root or DB.REPO)
    tok = {rid_index("rlkv" + r[4:]) if r.startswith("rlkv") else rid_index(r): d["hits"] - d["gpu"] for r, d in dec.items()}
    bins = []
    for lo, hi, name in BINS:
        ids = {i for i, t in tok.items() if lo <= t < hi}
        keep = lambda i, ids=ids: i in ids  # noqa: E731
        cls = {}
        for r, d in dec.items():
            i = rid_index(r)
            if i in ids:
                cls[d["cls"]] = cls.get(d["cls"], 0) + 1
        bins.append(dict(name=name, n=len(ids), classes=cls, zn=paired_sub(arms["z"], arms["n"], keep), za=paired_sub(arms["z"], arms["a"], keep), ze=paired_sub(arms["z"], arms["e"], keep),
                         t_load=st.mean(d["tl"] for r, d in dec.items() if rid_index(r) in ids and d["cls"] != "recompute") if any(rid_index(r) in ids and d["cls"] != "recompute" for r, d in dec.items()) else None,
                         t_rec=st.mean(d["tr"] for r, d in dec.items() if rid_index(r) in ids and d["cls"] == "recompute") if any(rid_index(r) in ids and d["cls"] == "recompute" for r, d in dec.items()) else None))
    fn, fa, fz = arms["n"]["feed"], arms["a"]["feed"], arms["z"]["feed"]
    common = [r for r in fz if r in fn and r in fa]
    oracle = st.mean(min(fn[r], fa[r]) for r in common) * 1e3 if common else None
    return dict(bad=[], arms=arms, zn=zn, za=za, ze=ze, bins=bins, oracle=oracle, means={k: arms[k]["summary"]["ttft_mean"] * 1e3 for k in KINDS})


def report(prefixes=PREFIXES, root=None, out=print):
    out(f"T217 REGISTRATION: {REGISTRATION.splitlines()[0]}")
    beats, est, ms = [], [], []
    for pfx in prefixes:
        s = load_session(pfx, root)
        if s["bad"]:
            out(f"  {pfx}: PENDING -- {'; '.join(s['bad'])}"); beats.append(None); est.append(None); continue
        m, a = s["means"], s["arms"]
        out(f"  {pfx}: mean TTFT " + " | ".join(f"{k} {m[k]:,.0f}" for k in KINDS) + f" ms; oracle {s['oracle']:,.0f}; mean queue wait "
            + (", ".join(f"{k} {a[k]['wait_s']:.2f} s" for k in KINDS if a[k]["wait_s"] is not None) or "no snapshot"))
        out(f"    z - n {s['zn'][0]:+,.0f} [{s['zn'][1]:+,.0f}, {s['zn'][2]:+,.0f}]; z - a {s['za'][0]:+,.0f} [{s['za'][1]:+,.0f}, {s['za'][2]:+,.0f}]; z - e {s['ze'][0]:+,.0f} [{s['ze'][1]:+,.0f}, {s['ze'][2]:+,.0f}] (n {s['zn'][3]})")
        for b in s["bins"]:
            cl = ", ".join(f"{k} {v}" for k, v in sorted(b["classes"].items())) or "none"
            zn = f"{b['zn'][0]:+,.0f}" if b["zn"] else "--"; za = f"{b['za'][0]:+,.0f}" if b["za"] else "--"; ze = f"{b['ze'][0]:+,.0f}" if b["ze"] else "--"
            out(f"    hits {b['name']:>12s} tokens: {b['n']:3d}; the rule {cl}; z - n {zn}, z - a {za}, z - e {ze} ms; priced load {b['t_load'] and round(b['t_load'])} / recompute {b['t_rec'] and round(b['t_rec'])} ms")
        beats.append((s["zn"][0], s["za"][0])); est.append(s["ze"][0]); ms.append(m)
    if ms and len(ms) == len(prefixes):
        mean = {k: sum(x[k] for x in ms) / len(ms) / 1e3 for k in KINDS}
        out(f"  cells (two-run means, s): never-load {mean['n']:.2f} | the rule {mean['z']:.2f} | as shipped {mean['a']:.2f} | the offline estimate {mean['e']:.2f}")
    v = T7.verdict(beats, lambda b: b[0] < -BAND and b[1] < -BAND, lambda b: b[0] >= -BAND or b[1] >= -BAND)
    out(f"VERDICT (1, Llama-3, up to 8, mixed hit lengths) the rule beats both fixed policies (z - n < -{BAND:.0f} and z - a < -{BAND:.0f} in both): {v}")
    v2 = T7.verdict(est, lambda d: d < -BAND, lambda d: d >= -BAND)
    out(f"VERDICT (2, Llama-3, up to 8, mixed hit lengths) the rule beats the offline estimate (z - e < -{BAND:.0f} in both): {v2}")
    return {"beats_both": v, "beats_estimate": v2}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("prefixes", nargs="*")
    ap.add_argument("--root", default=None)
    a = ap.parse_args(argv)
    report(tuple(a.prefixes) or PREFIXES, a.root)
    return 0


if __name__ == "__main__":
    sys.exit(main())
