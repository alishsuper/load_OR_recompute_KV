#!/usr/bin/env python3
"""The breakdown behind slide 20 (the wait, used: as shipped, the rule alone, the plain preload, the gated timing choice at the busy
load) -- what Prof. Du asked for on 11-02: the queue wait that the slide did not show, each request's time split into the wait before
admission and the service after it, what the preload moved and what it cost, and where the bottleneck is (the drive, the CPU tier,
the host). Per arm from its own logs; the preload arms paired per request with the rule-alone arm of the same session.

    tools/wait_breakdown.py [--json out.json]

No bar: a reading.
"""
import argparse
import json
import os
import re
import statistics as st
import sys

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # 12-04: the tool sits in outdated_code/tools/
sys.path.insert(0, os.path.join(REPO, "tools"))
import decision_breakdown as DB  # noqa: E402
import effect_gate as EG  # noqa: E402
import analyze_preload_conversation_trace as T98  # noqa: E402

CELLS = [
    ("Llama-2-7B", dict(ship=["lm_e6la_s8b4", "lm_f6la_s8b4"], rule=["lm_g0lz_s8b4", "lm_h0lz_s8b4"], preload=["lm_g0lp_s8b4", "lm_h0lp_s8b4"],
                        gated=["lm_m6lg_s8b4", "lm_n6lg_s8b4"], gated_rule=["lm_m6lz_s8b4", "lm_n6lz_s8b4"])),   # T202's last-8 gate, 7.69 (the 11-02 deck showed T193's 7.84: d2/e2 lo; the user, 11-02: "fix it")
    ("Qwen2.5-7B", dict(ship=["lm_e6qa_s8b4", "lm_f6qa_s8b4"], rule=["lm_e0qz_s8b4", "lm_f0qz_s8b4"], preload=["lm_e0qp_s8b4", "lm_f0qp_s8b4"],
                        gated=["lm_e7qo_s8b4", "lm_f7qo_s8b4"], gated_rule=["lm_e7qz_s8b4", "lm_f7qz_s8b4"])),
    ("Llama-3-8B", dict(ship=["lm_c0ta_s8b4", "lm_d0ta_s8b4"], rule=["lm_c0tz_s8b4", "lm_d0tz_s8b4"], preload=["lm_c0tp_s8b4", "lm_d0tp_s8b4"],
                        gated=["lm_n7tw_s8b4", "lm_p7tw_s8b4"], gated_rule=["lm_n7tz_s8b4", "lm_p7tz_s8b4"])),
]
# slide 17's cells (the preload on Llama-3 at bursts of up to 8, 16 and 32; the user, 11-03: "create slide 17_1"): per load, the arms behind
# the presented cells -- as shipped (T185 c0/d0; T210 r7/u7), the rule alone and the plain preload (T185 c0/d0; T196 g4/h4 at 16; T199 q5/r5
# at 32), the gated choice with its own rule-alone arm (T208/T209 n7/p7 at 8; T208 n7/o7 at 16; T199 q5/r5 at 32). Two-run means reproduce
# the slide: 4.57/4.68/4.07/4.29, 12.09/11.49/9.75/9.92, 26.26/25.08/21.91/22.01.
CELLS_17 = [
    ("up to 8", dict(ship=["lm_c0ta_s8b4", "lm_d0ta_s8b4"], rule=["lm_c0tz_s8b4", "lm_d0tz_s8b4"], preload=["lm_c0tp_s8b4", "lm_d0tp_s8b4"],
                     gated=["lm_n7tw_s8b4", "lm_p7tw_s8b4"], gated_rule=["lm_n7tz_s8b4", "lm_p7tz_s8b4"])),
    ("up to 16", dict(ship=["lm_r7ta_s16b4", "lm_u7ta_s16b4"], rule=["lm_g4tz_s16b4", "lm_h4tz_s16b4"], preload=["lm_g4tp_s16b4", "lm_h4tp_s16b4"],
                      gated=["lm_n7tw_s16b4", "lm_o7tw_s16b4"], gated_rule=["lm_n7tz_s16b4", "lm_o7tz_s16b4"])),
    ("up to 32", dict(ship=["lm_r7ta_s32b4", "lm_u7ta_s32b4"], rule=["lm_q5tz_s32b4", "lm_r5tz_s32b4"], preload=["lm_q5tp_s32b4", "lm_r5tp_s32b4"],
                      gated=["lm_q5tw_s32b4", "lm_r5tw_s32b4"], gated_rule=["lm_q5tz_s32b4", "lm_r5tz_s32b4"])),
]
PF = ("pf_sent", "pf_promoted_keys", "pf_promote_bytes", "pf_admit_cpu_only", "pf_admit_mixed", "pf_admit_disk_only", "pf_no_room",
      "pf_fit_checked", "pf_skip_no_fit", "pf_skip_outcome", "pf_outcome_done", "pf_outcome_late")


def arm_facts(arm):
    p = os.path.join(REPO, "results", "prefetch_ceiling", f"{arm}.json")
    if not os.path.exists(p):
        return None
    d = json.load(open(p)); r = d["results"]
    tt = {f"rlkv{x['index']:06d}": x["ttft"] * 1e3 for x in r if x.get("ttft") is not None and not x.get("error")}
    dec_ms = [(x["e2el"] - x["ttft"]) / max(x["output_tokens"], 1) * 1e3 for x in r if x.get("ttft") and x.get("e2el") and x.get("output_tokens")]
    span = max(x["scheduled_at"] + x["e2el"] for x in r if x.get("e2el")) - min(x["scheduled_at"] for x in r)
    text = open(os.path.join(REPO, "logs", f"serve_lmcache_{arm}.log"), errors="replace").read() if os.path.exists(os.path.join(REPO, "logs", f"serve_lmcache_{arm}.log")) else ""
    dec, _ = DB.decisions(arm)
    wait = T98.queue_wait_s(arm, REPO)
    if wait is None and dec:
        adm = [x["admit"] for x in dec.values() if x["admit"] >= 0]
        wait = st.mean(adm) / 1e3 if adm else None
    dr = os.path.join(REPO, "logs", f"device_reads_{arm}.json")
    dev = json.load(open(dr)) if os.path.exists(dr) else {}
    return dict(arm=arm, ttft=tt, mean=st.mean(tt.values()), wait_s=wait, span_s=span, decode_ms=st.mean(dec_ms) if dec_ms else None,
                read_gb=dev.get("bytes_read", 0) / 1e9, write_gb=dev.get("bytes_written", 0) / 1e9,
                waits=text.count("No eviction candidates found in local cpu backend"), cuts=text.count("under pressure so choosing to store only"),
                pf={k: EG._max_counter(text, k) or 0 for k in PF}, dec=dec)


def classes(dec, tt_arm, tt_ref):
    """Per request of the preload-style arm: its class at admission (from the decision line's note and tier split), the paired difference
    in TTFT and its split into queue wait (admit_ms) and service against the reference arm of the same session."""
    out = {}
    for rid, t in tt_arm.items():
        if rid not in tt_ref:
            continue
        d = dec.get(rid)
        if d is None:
            key = "no hit"
        elif d["hS"] == 0 and d["cls"] in ("cpu", "all"):
            key = "whole hit in CPU memory, loaded"
        elif d["cls"] == "recompute":
            key = "hit, recomputed"
        else:
            key = "hit, part loaded"
        out.setdefault(key, []).append(t - tt_ref[rid])
    return {k: (len(v), st.mean(v)) for k, v in out.items()}


def report(out=print, json_path=None, cells=None, what="the busy load (up to 8)"):
    res = {}
    for model, arms in (cells or CELLS):
        out(f"\n######## {model}, {what}")
        facts = {k: [arm_facts(a) for a in v] for k, v in arms.items()}
        res[model] = {}
        for k in ("ship", "rule", "preload", "gated"):
            fs = [f for f in facts[k] if f]
            if not fs:
                out(f"  {k}: no arms"); continue
            m = st.mean(f["mean"] for f in fs); w = [f["wait_s"] for f in fs if f["wait_s"] is not None]
            wait = st.mean(w) if w else None
            line = (f"  {k:8s} TTFT {m:7,.0f} ms | queue wait {('%.2f s' % wait) if wait is not None else '--':>7} | after admission {('%.2f s' % (m / 1e3 - wait)) if wait is not None else '--':>7} "
                    f"| span {st.mean(f['span_s'] for f in fs):,.0f} s | decode {st.mean(f['decode_ms'] for f in fs if f['decode_ms']):.0f} ms/tok | drive read {st.mean(f['read_gb'] for f in fs):.0f} GB, "
                    f"wrote {st.mean(f['write_gb'] for f in fs):,.0f} GB | store waits {'/'.join(str(f['waits']) for f in fs)}")
            if k in ("preload", "gated"):
                pf = fs[0]["pf"]
                line += (f" | preloads: sent {'/'.join(str(f['pf']['pf_sent']) for f in fs)}, promoted {st.mean(f['pf']['pf_promote_bytes'] for f in fs) / 1e9:.0f} GB, "
                         f"whole in CPU at admission {'/'.join(str(f['pf']['pf_admit_cpu_only']) for f in fs)}, mixed {'/'.join(str(f['pf']['pf_admit_mixed']) for f in fs)}, "
                         f"still on disk {'/'.join(str(f['pf']['pf_admit_disk_only']) for f in fs)}, no room {'/'.join(str(f['pf']['pf_no_room']) for f in fs)}")
                if k == "gated":
                    line += (f"; the gate: weighed {'/'.join(str(f['pf']['pf_fit_checked']) for f in fs)}, refused by the fit {'/'.join(str(f['pf']['pf_skip_no_fit']) for f in fs)}, "
                             f"by the outcome gate {'/'.join(str(f['pf']['pf_skip_outcome']) for f in fs)}, done at admission {'/'.join(str(f['pf']['pf_outcome_done']) for f in fs)}/{'/'.join(str(f['pf']['pf_outcome_done'] + f['pf']['pf_outcome_late']) for f in fs)}")
            out(line)
            res[model][k] = dict(ttft_ms=m, wait_s=wait, span_s=st.mean(f["span_s"] for f in fs), decode_ms=st.mean(f["decode_ms"] for f in fs if f["decode_ms"]),
                                 read_gb=st.mean(f["read_gb"] for f in fs), waits=[f["waits"] for f in fs], pf=fs[0]["pf"] if k in ("preload", "gated") else None)
        # paired per request, by class: the preload vs the rule of its own session; the gated choice vs its own rule-alone arm
        for k, refk in (("preload", "rule"), ("gated", "gated_rule")):
            pairs = [(f, g) for f, g in zip(facts[k], facts[refk]) if f and g]
            if not pairs:
                continue
            out(f"    {k} - {refk.replace('_', ' ')} per request, by the request's class in the {k} arm (n, mean d TTFT ms; two sessions):")
            agg = {}
            for f, g in pairs:
                for key, (n, dm) in classes(f["dec"], f["ttft"], g["ttft"]).items():
                    agg.setdefault(key, []).append((n, dm))
            for key, v in sorted(agg.items(), key=lambda kv: -sum(n for n, _ in kv[1])):
                out(f"      {key:34s} " + " | ".join(f"n={n:4d} {dm:+7,.0f}" for n, dm in v))
            res[model][f"{k}_by_class"] = {key: v for key, v in agg.items()}
    if json_path:
        json.dump(res, open(json_path, "w"), indent=1)
    return res


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", default=None)
    ap.add_argument("--loads", action="store_true", help="slide 17's cells: Llama-3 at up to 8, 16 and 32 (CELLS_17) instead of the three models at up to 8")
    a = ap.parse_args(argv)
    if a.loads:
        report(json_path=a.json, cells=CELLS_17, what="Llama-3-8B")
    else:
        report(json_path=a.json)
    return 0


if __name__ == "__main__":
    sys.exit(main())
