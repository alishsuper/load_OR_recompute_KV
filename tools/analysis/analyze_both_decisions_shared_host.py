#!/usr/bin/env python3
"""T220 -- P: decision 1 + decision 2 against every baseline on a shared host: Llama-3 at up to 16, the CPU tier 4 GB per rank, another job
writing to the SSD for half the run; six arms in one session.

    tools/analysis/analyze_both_decisions_shared_host.py lm_s8 [lm_t8]
    tools/analysis/analyze_both_decisions_shared_host.py --json slides/11162026/data/t220.json      # the slide's data (decision_2_P)

REGISTERED 2026-11-03, before any arm ran (docs/notes/t220_shared_tight_2026-11-03.md).

  D's runner (T216) with the 4 GB tier and six arms (scripts/t220_shared_tight.sh): Llama-3-8B TP=2 on hiloc4800T3L (Qwen2.5 TP=1 on
  hiloc4800 in a later session if the pilot passes), B = 4, 1,000 requests, our copy, up to 16 offered (stoch_a_w16), the page cache
  evicted, the other job writing to the SSD unpaced on completions 250-499 and 750-999. Arms: n never-load (LMCache always-recompute), a
  LMCache as shipped (always-load), e the offline estimate after Mooncake (RLKV_SCHED_OFFLINE=1, constants from the quiet halves of slide
  16's runs), z the rule alone, p the rule + the plain preload, g the rule + the gated timing choice (window 8); every rule arm with the
  one-chunk probe. Session s8 (forward) tonight is the pilot; t8 (reverse) the second run. Per request joined by id, ms; phases by index.
  (1) "On a shared host the plain preload hurts while the other job writes": CONFIRMS if (p - z) over the writing phases > +300 ms in both
      sessions; REFUTES if <= +300 in both; else INCONCLUSIVE.
  (2) "Decision 1 + decision 2 is the best of all six over the run": CONFIRMS if (g - x) < -300 ms for every x in n, a, e, z, p, over the
      whole run, in both sessions; REFUTES if in both sessions some x has (g - x) >= -300; else INCONCLUSIVE.
  With one session banked each bar reads PENDING and the session's own answer is printed (the pilot's reading).
  Reported beside: every pair per phase (quiet / writing / whole); the gate's counters; LMCache's store-path waits per arm (the
  mechanism: pinned preloads starving the stores); the writer's bytes; the mean queue wait per arm.
  Expectation, stated before the run: (1) CONFIRMS -- unfinished preloads stay pinned in a 2 GB budget of a 4 GB tier while the writer
  holds the drive, the stores wait (T211's mechanism on Llama-2); (2) CONFIRMS narrowly -- the gate refuses under the writer and keeps
  T214's 0.7 s quiet-drive gain at 16. Fails if (1) REFUTES (no store waits: the plain preload costs nothing, as at 8 with 24 GB).
"""
import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

sys.path.insert(1, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # tools/ (12-04: tools/ is in subfolders)

import _paths  # noqa: E402,F401 -- every tools/* subfolder on sys.path
import effect_gate as EG  # noqa: E402
import analyze_rule_llama3_busy_overloaded as T7  # noqa: E402
import analyze_outcome_gate as T93  # noqa: E402
import analyze_preload_conversation_trace as T98  # noqa: E402  (queue_wait_s)
import analyze_cpu_tier_room_llama2 as T12  # noqa: E402  (lmcache_waits)
import analyze_shared_ssd_three_models as T16  # noqa: E402  (phase_of, paired_phase, writer_gb)

REGISTRATION = __doc__.split("REGISTERED", 1)[1].strip()
MODELS = (("t", "Llama-3-8B"), ("q", "Qwen2.5-7B"))
STATE = "s16b4"
PREFIXES = ("lm_s8", "lm_t8")
KINDS = ("n", "a", "e", "z", "p", "g")
NAME = {"n": "never-load (always-recompute)", "a": "as shipped (always-load)", "e": "the estimate (after Mooncake)", "z": "decision 1",
        "p": "decision 1 + preload", "g": "decision 1 + decision 2"}
BAND = T7.BAND
BANNERS = {"n": (), "a": (), "e": ("SCHED RULE ACTIVE", "SCHED OFFLINE ESTIMATE ACTIVE"), "z": ("SCHED RULE ACTIVE", "SCHED PROBE ACTIVE"),
           "p": ("SCHED RULE ACTIVE", "PREFETCH AT ARRIVAL ACTIVE"), "g": ("SCHED RULE ACTIVE", "PREFETCH AT ARRIVAL ACTIVE", "PREFETCH OUTCOME GATE ACTIVE target=0.80 window=8")}
TIER_GB = 4


def load_session(prefix, letter, root=None):
    arms = {k: T7.arm(prefix, k, STATE, root, letter) for k in KINDS}
    for k, a in arms.items():
        if a["summary"] is None:
            continue
        t = T7.K._text(a["arm"], root)
        a["bad"] += [f"{b} missing" for b in BANNERS[k] if b not in t]
        if k in ("n", "a") and "SCHED RULE ACTIVE" in t:
            a["bad"].append("a fixed-policy arm ran the rule")
        if f"'max_local_cpu_size': {TIER_GB}.0" not in t:
            a["bad"].append(f"the CPU tier is not {TIER_GB} GB")
        a["waits"], a["cuts"] = T12.lmcache_waits(a["arm"], root)
        a["writer_gb"] = T16.writer_gb(a["arm"], root)
        a["wait_s"] = T98.queue_wait_s(a["arm"], root)
        if k == "g":
            a["gate"] = T93.gate_counters(t); a["pf"] = {c: EG._max_counter(t, c) or 0 for c in T16.PF}
    bad = [f"{x['arm']}: {'; '.join(x['bad'])}" for x in arms.values() if x["bad"]]
    if bad:
        return {"bad": bad, "arms": arms}
    d = {}
    for ph in ("quiet", "writing", "whole"):
        d[ph] = {f"{k}{r}": T16.paired_phase(arms[k], arms[r], ph) for k, r in (("p", "z"), ("g", "n"), ("g", "a"), ("g", "e"), ("g", "z"), ("g", "p"), ("z", "n"), ("z", "a"), ("z", "e"))}
        if any(v is None for v in d[ph].values()):
            return {"bad": [f"fewer than 30 requests joined in the {ph} phase"], "arms": arms}
    return dict(bad=[], arms=arms, d=d, means={k: arms[k]["summary"]["ttft_mean"] * 1e3 for k in KINDS})


def report(prefixes=PREFIXES, root=None, out=print):
    out(f"T220 REGISTRATION: {REGISTRATION.splitlines()[0]}")
    verdicts = {}
    for letter, model in MODELS:
        out(f"\n######## {model}, up to 16 offered, CPU tier {TIER_GB} GB, the writer on for requests 250-499 and 750-999")
        hurts, best, ms = [], [], []
        for pfx in prefixes:
            s = load_session(pfx, letter, root)
            if s["bad"]:
                out(f"  {pfx}: PENDING -- {'; '.join(s['bad'])}"); hurts.append(None); best.append(None); continue
            m, a, d = s["means"], s["arms"], s["d"]
            out(f"  {pfx}: mean TTFT " + " | ".join(f"{k} {m[k]:,.0f}" for k in KINDS) + " ms")
            out("    store-path waits: " + ", ".join(f"{k} {a[k]['waits']}" for k in KINDS) + "; the writer wrote " + ", ".join(f"{k} {a[k]['writer_gb']:.0f} GB" for k in KINDS if a[k]["writer_gb"] is not None))
            for ph in ("quiet", "writing", "whole"):
                x = d[ph]
                out(f"    {ph:8s}: " + "; ".join(f"{key[0]} - {key[1]} {v[0]:+,.0f}" for key, v in x.items()))
            g = a["g"]
            out(f"    the gate (g): refused {g['pf']['pf_skip_outcome']}, done at admission {g['pf']['pf_outcome_done']} / {g['pf']['pf_outcome_done'] + g['pf']['pf_outcome_late']}")
            h = d["writing"]["pz"][0]; b = [d["whole"][f"g{x}"][0] for x in ("n", "a", "e", "z", "p")]
            out(f"    this session: (1) p - z while writing {h:+,.0f} ms -> {'holds' if h > BAND else 'fails'}; (2) g against n / a / e / z / p over the run "
                + " / ".join(f"{v:+,.0f}" for v in b) + f" ms -> {'holds' if all(v < -BAND for v in b) else 'fails'}")
            hurts.append(h); best.append(b); ms.append(m)
        if ms and len(ms) == len(prefixes):
            mean = {k: sum(x[k] for x in ms) / len(ms) / 1e3 for k in KINDS}
            out("  cells (two-run means, s): " + " | ".join(f"{NAME[k]} {mean[k]:.2f}" for k in KINDS))
        v1 = T7.verdict(hurts, lambda h: h > BAND, lambda h: h <= BAND)
        v2 = T7.verdict(best, lambda b: all(v < -BAND for v in b), lambda b: any(v >= -BAND for v in b))
        out(f"VERDICT (1, {model}) the plain preload hurts while the other job writes (p - z > +{BAND:.0f} in both): {v1}")
        out(f"VERDICT (2, {model}) decision 1 + decision 2 best of all six over the run (g - x < -{BAND:.0f} for every x, both): {v2}")
        verdicts[model] = {"preload_hurts_writing": v1, "gated_best_of_six": v2}
    return verdicts


def _decode_ms(arm, root=None):
    """Mean decode time per output token (ms) per phase, from the arm's banked result file; the engine's speed while the job writes."""
    import json
    p = os.path.join(root or T7.K.REPO, "results", "prefetch_ceiling", f"{arm}.json")
    if not os.path.exists(p):
        return None
    out = {}
    for x in json.load(open(p))["results"]:
        if x.get("ttft") and x.get("e2el") and x.get("output_tokens") and not x.get("error"):
            v = (x["e2el"] - x["ttft"]) / max(x["output_tokens"], 1) * 1e3
            for ph in ("whole", T16.phase_of(f"rlkv{x['index']:06d}")):
                out.setdefault(ph, []).append(v)
    return {ph: sum(v) / len(v) for ph, v in out.items() if ph in ("whole", "writing", "quiet")}


def _phase_mean_s(a, phase):
    v = [x for r, x in a["feed"].items() if phase == "whole" or T16.phase_of(r) == phase]
    return sum(v) / len(v) if v else None


def cells(prefixes=PREFIXES, root=None):
    """The slide's data (decision_2_P, 11-04): per model, per session, every arm's mean TTFT over the run and per phase (s), its store-path
    waits, mean queue wait and the writer's bytes; the paired differences (ms) and the gate's counters; the two verdicts as report() reads them."""
    verdicts = report(prefixes, root, out=lambda *_: None)
    d = {}
    for letter, model in MODELS:
        runs = []
        for pfx in prefixes:
            s = load_session(pfx, letter, root)
            if s["bad"]:
                runs.append(None); continue
            a = s["arms"]
            runs.append(dict(prefix=pfx,
                             ttft_s={k: {ph: _phase_mean_s(a[k], ph) for ph in ("whole", "writing", "quiet")} for k in KINDS},
                             store_waits={k: a[k]["waits"] for k in KINDS}, queue_wait_s={k: a[k]["wait_s"] for k in KINDS},
                             writer_gb={k: a[k]["writer_gb"] for k in KINDS}, decode_ms={k: _decode_ms(a[k]["arm"], root) for k in KINDS},
                             promote_gb={k: (EG._max_counter(T7.K._text(a[k]["arm"], root), "pf_promote_bytes") or 0) / 1e9 for k in KINDS},
                             d={ph: {key: list(v[:3]) for key, v in x.items()} for ph, x in s["d"].items()},
                             gate=dict(refused=a["g"]["pf"]["pf_skip_outcome"], done=a["g"]["pf"]["pf_outcome_done"],
                                       late=a["g"]["pf"]["pf_outcome_late"])))
        d[model] = dict(runs=runs, n_runs=sum(r is not None for r in runs), **verdicts[model])
    return d


def dump(path, prefixes=PREFIXES, root=None):
    import json
    with open(path, "w") as fh:
        json.dump(cells(prefixes, root), fh, indent=1)
    return path


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("prefixes", nargs="*")
    ap.add_argument("--root", default=None)
    ap.add_argument("--json", default=None, help="write the slide's data (decision_2_P) here instead of printing the report")
    a = ap.parse_args(argv)
    if a.json:
        dump(a.json, tuple(a.prefixes) or PREFIXES, a.root); print("wrote", a.json); return 0
    report(tuple(a.prefixes) or PREFIXES, a.root)
    return 0


if __name__ == "__main__":
    sys.exit(main())
