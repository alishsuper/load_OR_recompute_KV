#!/usr/bin/env python3
"""T118 -- the first run of the scheduler-side rule: read the ten arms, and read V SPLIT BY DECISION CLASS, never the mean alone.

    tools/t118_analysis.py lm_z1 --phase llama          (the runner calls this at the end of each session)
    tools/t118_analysis.py lm_z1 --phase qwen

THE CRITERION, and why it is not the mean. T68 (09-11) lost 1,008 ms not on the requests the learner acted on but on the ones
it did not: acting on a measured room moves the state the room was measured in. So a rule can be right for every request it
touches and still lose in the aggregate. This reads, for every request the rule arm served, WHAT THE RULE DECIDED for it
(the per-lookup RLKV-DEC line the scheduler wrote, keyed by the request id) and its TTFT (the client's feed, keyed by the same
id), and compares each request with the SAME request in the control arms under the same load -- the workload is deterministic
per id, so the K arm and the shipped arm served the same prompt. The gain on the requests the rule ACTED on (recompute or the
CPU prefix instead of LMCache's full load) and the loss on the requests it did NOT act on are two numbers, reported side by
side; their difference is the externality this run measures and T92 will price.

WHAT ELSE IT READS: the rule's counters (decisions, classes, ties, split_missing, the estimated p, the cost of deciding),
the worker's measure-mode counters (finished-load samples; worker decisions, which must be 0), the K arm's threshold, the CPU
counter that T117 moved onto the real read path, and validity as T115 judges it.

The registration prints before any number. A prediction that cannot be judged says NOT MEASURABLE and why; an arm whose
per-request join has fewer distinct ids than results is INVALID (T89), and a repeated id is not a degenerate join (09-23).
"""
from __future__ import annotations

import argparse
import json
import os
import re
import statistics as st
import sys

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # 12-04: the tool sits in outdated_code/tools/
sys.path.insert(0, os.path.join(REPO, "tools"))
from t115_analysis import _counter, _prefilled  # noqa: E402

ROOT = REPO
LOADS = ("s8b4", "s32b4")
LOAD_NAME = {"s8b4": "8 offered / B=4 (the anchor load)", "s32b4": "32 offered / B=4 (deep waiting)"}
FAMILY = {"llama": (("l0", "LMCache as shipped"), ("lk", "K=4096"), ("lz", "the scheduler-side rule")),
          "qwen": (("q0", "LMCache as shipped"), ("qz", "the scheduler-side rule"))}
BAND_MS = 300.0
DEC_BAR_MS = 10.0
P_BAND = {"llama": (341.0, 427.0), "qwen": (150.0, 700.0)}     # llama: T114's measured range at these loads; qwen: sanity only
ACTED = ("recompute", "cpu")                                     # the rule changed what LMCache would have loaded
RID_RE = re.compile(r"rlkv\d{6}")
# 09-25: the scheduler's line carries the process prefix "(EngineCore pid=N) " in the serve log, so an anchored ^RLKV-DEC matched
# nothing and (b) read "no per-request join" on the first real session. Anchored at the marker, not at the line start.
DEC_RE = re.compile(r"RLKV-DEC req=(\S+) L=(\d+) gpu=(\d+) hits=(\d+) hC=(\d+) hS=(\d+) p_us=(\d+) .*?class=(\w+) tie=([01]) "
                    r"t_load_ms=(\d+) t_rec_ms=(\d+) rtt_us=(\d+) rule_us=(\d+)", re.M)

REGISTRATION = """(T118) FIRST RUN OF THE SCHEDULER-SIDE RULE -- LMCache as shipped / K=4096 (Llama) / the rule with the GPU's state, both
  models, under the two loads that bracket the banked configuration; ties load LESS; the externality is UNPRICED in this run and
  MEASURED by it (user, 09-23). VALID as T115 AND the rule arm's effect gate shows sched_decisions > 0, sched_split_missing < 5 %
  and sched_p_us within 150-700; INVALID on a degenerate join, a hitless arm, a drive-keeper ABORT, Errno 28, a worker that decided
  under the rule (measure mode must decide nothing), or a control that decided.
  REGISTERED PREDICTIONS (a failed one is a finding, not a failed task):
    (a) the rule ties or beats K=4096 on the mean under BOTH loads (rule - K <= +300 ms), and its gain, if any, is in the tail;
    (b) per request, the gain on the requests the rule ACTED on exceeds the loss on the requests it did NOT act on at the
        anchor load; at the deep-waiting load it may not -- that would be the externality measured, and T92's reason;
    (c) deciding costs under 10 ms end to end in every rule arm (round trip + arithmetic + side channel), and the p the rule
        read lands in T114's measured range (341-427 us/token on Llama);
    (d) the CPU counter moves on every arm now that the wrap sits on the read path 0.5.4 uses (T114's anchor: 0).
  THE CRITERION IS V SPLIT BY DECISION CLASS, by request id against the same request in the controls -- never the mean alone."""


# ------------------------------------------------------------------------------------------------------- reading
def feed(arm):
    """{rid: ttft_s}, FIRST row per id (a real feed logs a third of its ids twice)."""
    p = os.path.join(ROOT, "logs", f"ttft_feed_{arm}.jsonl")
    out = {}
    if not os.path.exists(p):
        return out
    with open(p) as fh:
        for line in fh:
            try:
                r = json.loads(line)
                out.setdefault(r["rid"], float(r["ttft"]))
            except (ValueError, KeyError, TypeError):
                continue
    return out


def decisions(text):
    """{rid: {class, tie, L, hits, hC, hS, p_us, t_load_ms, t_rec_ms, rtt_us, rule_us}} from the scheduler's per-lookup lines."""
    out = {}
    for m in DEC_RE.finditer(text):
        rid = RID_RE.search(m.group(1))
        if not rid:
            continue
        out[rid.group(0)] = {"class": m.group(8), "tie": m.group(9) == "1", "L": int(m.group(2)), "hits": int(m.group(4)),
                             "hC": int(m.group(5)), "hS": int(m.group(6)), "p_us": int(m.group(7)),
                             "t_load_ms": int(m.group(10)), "t_rec_ms": int(m.group(11)),
                             "rtt_us": int(m.group(12)), "rule_us": int(m.group(13))}
    return out


def read_arm(arm):
    r = {"arm": arm, "banked": False}
    p = os.path.join(ROOT, "results", "prefetch_ceiling", arm + ".json")
    if os.path.exists(p):
        with open(p) as fh:
            r["summary"] = json.load(fh)["summary"]
        r["banked"] = bool(r["summary"].get("n_ok"))
    sl = os.path.join(ROOT, "logs", f"serve_lmcache_{arm}.log")
    text = ""
    if os.path.exists(sl):
        with open(sl, errors="replace") as fh:
            text = fh.read()
    r["rule_on"] = "SCHED RULE ACTIVE" in text
    r["rule_inert"] = "SCHED RULE INERT" in text
    r["measure_on"] = "MEASURE MODE ACTIVE" in text
    r["timed"] = "TERM TIMERS ACTIVE" in text
    r["enospc"] = text.count("Errno 28")
    r["sched"] = {k: _counter(text, "sched_" + k) for k in ("decisions", "recompute", "cut_cpu", "load_all", "tie", "split_missing",
                                                              "p_us", "p_step_us", "rule_us_max", "rtt_us_max", "b_used")}
    r["worker_decisions"] = _counter(text, "wait_decisions")
    r["fin_samples"] = _counter(text, "wait_fin_samples")
    r["cpu_reads"] = _counter(text, "term_cpu_reads")
    r["lookups"] = _counter(text, "term_lookup_calls")
    m = re.findall(r"'min_retrieve_tokens': (\d+)", text)
    r["min_retrieve"] = max(int(x) for x in m) if m else None
    r["hits_lines"] = len(re.findall(r"LMCache hit tokens: [1-9]", text))
    r["dec"] = decisions(text) if r["rule_on"] else {}
    r["feed"] = feed(arm)
    r["void"] = os.path.exists(os.path.join(ROOT, "logs", f".substrate_void_{arm}"))
    return r


# ------------------------------------------------------------------------------------------------------- judging
def validity(rows, p_band=(150, 700)):
    """p_band: the band the rule arm's prefill-cost estimate must sit in. T118's five sessions were judged at 150-700; the
    effect gate's floor is 100 since 10-01 and its ceiling 1,000 since 10-04 (the user's go, both), and a later task passes
    --p-floor 100 / --p-ceil 1000 so the two agree."""
    bad = []
    for r in rows.values():
        if not r["banked"]:
            bad.append(f"{r['arm']} not banked"); continue
        n_ok = r["summary"].get("n_ok") or 0
        if r["hits_lines"] == 0:
            bad.append(f"{r['arm']} served no hits")
        if not r["timed"]:
            bad.append(f"{r['arm']} timers absent")
        if r["enospc"]:
            bad.append(f"{r['arm']} has {r['enospc']} Errno 28 line(s)")
        if r["void"]:
            bad.append(f"{r['arm']} VOIDED by substrate")
        if r["feed"] and abs(len(r["feed"]) - n_ok) > 0.05 * max(n_ok, 1):
            bad.append(f"{r['arm']} feed has {len(r['feed'])} distinct ids vs n_ok {n_ok}: the join degenerated (T89)")
        fam = r["arm"].rsplit("_", 1)[0][-2:]
        if fam.endswith("z"):
            if r["rule_inert"] or not r["rule_on"]:
                bad.append(f"{r['arm']} rule {'INERT' if r['rule_inert'] else 'absent'}")
            if not r["measure_on"]:
                bad.append(f"{r['arm']} workers not in measure mode (the load would be priced as bytes/rate, T108's form)")
            if r["worker_decisions"]:
                bad.append(f"{r['arm']} the WORKER decided {r['worker_decisions']} time(s) under the rule")
            s = r["sched"]
            if s["decisions"] == 0:
                bad.append(f"{r['arm']} sched_decisions=0")
            elif s["split_missing"] > 0.05 * s["decisions"]:
                bad.append(f"{r['arm']} split missing on {s['split_missing']} of {s['decisions']} lookups")
            if not p_band[0] <= s["p_us"] <= p_band[1]:
                bad.append(f"{r['arm']} sched_p_us={s['p_us']} outside {p_band[0]}-{p_band[1]}")
        else:
            if r["rule_on"] or r["sched"]["decisions"]:
                bad.append(f"{r['arm']} is a control and the rule acted in it")
            if fam.endswith("k") and r["min_retrieve"] != 4096:
                bad.append(f"{r['arm']} K arm reads min_retrieve_tokens={r['min_retrieve']}")
    return ("VALID", "every arm banked with hits, timers on, joins intact, the rule acting only where named") if not bad \
        else ("INVALID", "; ".join(bad))


def split_v(rule, ctrl):
    """Per request: TTFT(control) - TTFT(rule), in ms, grouped by the rule's decision class for that request.
    Positive = the rule was faster. Only ids present in both feeds AND in the rule's decision log are compared."""
    groups = {}
    for rid, cls in ((rid, d["class"]) for rid, d in rule["dec"].items()):
        if rid in rule["feed"] and rid in ctrl["feed"]:
            groups.setdefault(cls, []).append((ctrl["feed"][rid] - rule["feed"][rid]) * 1e3)
    return groups


def gain_loss(groups):
    """(gain on acted requests in ms x n, loss on unacted requests in ms x n) -- totals, not means, so 10 wins of 2 s and 900
    losses of 30 ms are compared as what they are."""
    acted = [v for c, vs in groups.items() if c in ACTED for v in vs]
    unacted = [v for c, vs in groups.items() if c not in ACTED for v in vs]
    return (sum(acted), len(acted)), (-sum(unacted), len(unacted))


def predictions(rows, phase):
    out = []
    fams = {f: n for f, n in FAMILY[phase]}
    rule_f = "lz" if phase == "llama" else "qz"
    ctrl_f = "lk" if phase == "llama" else "q0"
    # (a)
    parts, ok, meas = [], True, True
    for load in LOADS:
        rl, ct = rows.get(f"{rule_f}_{load}"), rows.get(f"{ctrl_f}_{load}")
        if not (rl and ct and rl["banked"] and ct["banked"]):
            meas = False; parts.append(f"{load}: pair not banked"); continue
        dm = (rl["summary"]["ttft_mean"] - ct["summary"]["ttft_mean"]) * 1e3
        d95 = (rl["summary"]["ttft_p95"] - ct["summary"]["ttft_p95"]) * 1e3
        d50 = (rl["summary"]["ttft_p50"] - ct["summary"]["ttft_p50"]) * 1e3
        ok = ok and dm <= BAND_MS
        parts.append(f"{load}: rule - {fams[ctrl_f]} mean {dm:+,.0f} ms, P50 {d50:+,.0f}, P95 {d95:+,.0f}")
    out.append(("a", "NOT MEASURABLE" if not meas else ("MET" if ok else "NOT MET"), "; ".join(parts)))
    # (b)
    parts, meas, met_anchor = [], True, None
    for load in LOADS:
        rl, ct = rows.get(f"{rule_f}_{load}"), rows.get(f"{ctrl_f}_{load}")
        if not (rl and ct and rl["banked"] and ct["banked"] and rl["dec"] and rl["feed"] and ct["feed"]):
            meas = False; parts.append(f"{load}: no per-request join"); continue
        g = split_v(rl, ct)
        (gs, gn), (ls, ln) = gain_loss(g)
        if gn + ln == 0:
            meas = False; parts.append(f"{load}: no id joined across the pair"); continue
        by = ", ".join(f"{c}: n={len(v)} mean {st.mean(v):+,.0f} ms" for c, v in sorted(g.items()))
        parts.append(f"{load}: gain on acted {gs / 1e3:+,.1f} s over {gn} req, loss on unacted {ls / 1e3:+,.1f} s over {ln} req [{by}]")
        if load == "s8b4":
            met_anchor = gs > ls
    if not meas or met_anchor is None:
        out.append(("b", "NOT MEASURABLE", "; ".join(parts)))
    else:
        out.append(("b", "MET" if met_anchor else "NOT MET", "; ".join(parts) + "  (judged at the anchor load; the deep load is reported)"))
    # (c)
    rl_arms = [r for r in rows.values() if r["banked"] and r["rule_on"]]
    if not rl_arms:
        out.append(("c", "NOT MEASURABLE", "no rule arm banked"))
    else:
        worst = max(r["sched"]["rule_us_max"] + r["sched"]["rtt_us_max"] for r in rl_arms) / 1e3
        ps = {r["arm"].split("_", 1)[1]: r["sched"]["p_us"] for r in rl_arms}
        lo, hi = P_BAND[phase]
        in_band = all(lo <= p <= hi for p in ps.values())
        out.append(("c", "MET" if worst < DEC_BAR_MS and in_band else "NOT MET",
                    f"worst decision end to end {worst:.2f} ms against {DEC_BAR_MS:.0f}; p read {ps} against {lo:.0f}-{hi:.0f}"))
    # (d)
    banked = [r for r in rows.values() if r["banked"]]
    if not banked:
        out.append(("d", "NOT MEASURABLE", "nothing banked"))
    else:
        zero = [r["arm"] for r in banked if r["cpu_reads"] == 0]
        out.append(("d", "MET" if not zero else "NOT MET", "CPU reads " + ", ".join(f"{r['arm'].split('_', 1)[1]}={r['cpu_reads']:,}" for r in banked)))
    return out


def table(rows, phase, out):
    print(f"\n{phase}, disk on, timers on; per-request V by decision class against the same request in the control.", file=out)
    print("  arm         family                  load                                n_ok  TTFT mean    P50    P95 | decisions  rec  cpu  all  tie  miss | p_us  rule_max  rtt_max (ms) | worker dec  fin | CPU reads", file=out)
    for fam, fname in FAMILY[phase]:
        for load in LOADS:
            r = rows.get(f"{fam}_{load}")
            tag = f"{fam}_{load}"
            if not r or not r["banked"]:
                print(f"  {tag:11} {fname:23} {LOAD_NAME[load]:35} -- not banked --", file=out); continue
            s, c = r["summary"], r["sched"]
            print(f"  {tag:11} {fname:23} {LOAD_NAME[load]:35} {s['n_ok']:5} {s['ttft_mean'] * 1e3:9,.0f} {s['ttft_p50'] * 1e3:6,.0f} {s['ttft_p95'] * 1e3:6,.0f} | "
                  f"{c['decisions']:9} {c['recompute']:4} {c['cut_cpu']:4} {c['load_all']:4} {c['tie']:4} {c['split_missing']:5} | "
                  f"{c['p_us']:4} {c['rule_us_max'] / 1e3:8.2f} {c['rtt_us_max'] / 1e3:8.2f} | {r['worker_decisions']:10} {r['fin_samples']:4} | {r['cpu_reads']:,}", file=out)
            if r["rule_on"] and r["dec"]:
                flips = sum(1 for a, b in zip(list(r["dec"].values()), list(r["dec"].values())[1:]) if (a["class"] in ACTED) != (b["class"] in ACTED))
                print(f"    per-lookup log: {len(r['dec'])} decisions joined by id; flip rate {flips / max(1, len(r['dec']) - 1):.0%}; "
                      f"mean rtt {st.mean(d['rtt_us'] for d in r['dec'].values()) / 1e3:.2f} ms, mean rule {st.mean(d['rule_us'] for d in r['dec'].values()) / 1e3:.2f} ms", file=out)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("prefix"); ap.add_argument("--phase", required=True, choices=("llama", "qwen"))
    ap.add_argument("--p-floor", type=int, default=150, help="lower end of the validity band on sched_p_us (T118: 150; T139 on: 100, the effect gate's)")
    ap.add_argument("--p-ceil", type=int, default=700, help="upper end of the validity band on sched_p_us (T118, T139: 700; T97 sessions 3-4 on: 1000, the effect gate's since 10-04)")
    a = ap.parse_args(argv)
    out = sys.stdout
    print(REGISTRATION, file=out)
    rows = {f"{fam}_{load}": read_arm(f"{a.prefix}{fam}_{load}") for fam, _ in FAMILY[a.phase] for load in LOADS}
    table(rows, a.phase, out)
    v, why = validity(rows, (a.p_floor, a.p_ceil))
    print(f"\nvalidity: {v} -- {why}", file=out)
    for letter, verdict, detail in predictions(rows, a.phase):
        print(f"  prediction ({letter}): {verdict} -- {detail}", file=out)
    print(f"\narms banked: {sum(1 for r in rows.values() if r['banked'])} of {len(rows)}", file=out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
