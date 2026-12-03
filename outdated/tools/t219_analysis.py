#!/usr/bin/env python3
"""T219 -- decision 1 against all three baselines on a shared drive: slide 16's setting with the offline estimate added, all four arms in
the same sessions, Llama-3 and Qwen2.5 at up to 8.

    tools/t219_analysis.py lm_u8 lm_v8
    tools/t219_analysis.py --json slides/11162026/data/t219.json      # the slide's data (16_2)

REGISTERED 2026-11-03, before any arm ran (docs/notes/t219_shared_all_2026-11-03.md).

  D's runner (T216) at up to 8 with the 24 GB tier and four arms (scripts/t219_shared_all.sh): Llama-3-8B TP=2 on hiloc4800T3L and
  Qwen2.5-7B TP=1 on hiloc4800, B = 4, 1,000 requests, our copy, up to 8 offered (stoch_a), the page cache evicted, the other job writing
  to the SSD unpaced on completions 250-499 and 750-999. Arms: n never-load (LMCache always-recompute), a LMCache as shipped (always-load),
  e the offline estimate after Mooncake (RLKV_SCHED_OFFLINE=1, constants from the quiet halves of slide 16's runs), z the rule alone with
  its one-chunk probe. Sessions u8 (forward) and v8 (reverse) per model. Per request joined by id, ms; phases by request index.
  (1) "Decision 1 beats all three baselines over the run": CONFIRMS if (z - x) < -300 ms for every x in n, a, e over the whole run in
      both sessions; REFUTES if in both sessions some x has (z - x) >= -300; else INCONCLUSIVE. Judged per model.
  Reported beside: every pair per phase (quiet / writing / whole); the estimate's decisions; the writer's bytes; the queue wait per arm.
  Expectation, stated before the run: (1) CONFIRMS on both models -- slide 16 had the rule 1.3 s (Qwen2.5) and 1.1 s (Llama-3) ahead of
  both LMCache policies over the run; the estimate, with no queue term, loads every hit like always-load and loses with it while the job
  writes. Fails if (1) REFUTES (the estimate's constants happen to fit the whole run, or the slide-16 margins do not repeat).
"""
import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import analyze_rule_llama3_busy_overloaded as T7  # noqa: E402
import t215_analysis as T15  # noqa: E402  (decisions by class)
import analyze_preload_conversation_trace as T98  # noqa: E402  (queue_wait_s)
import analyze_shared_ssd_three_models as T16  # noqa: E402  (phase_of, paired_phase, writer_gb)

REGISTRATION = __doc__.split("REGISTERED", 1)[1].strip()
MODELS = (("t", "Llama-3-8B"), ("q", "Qwen2.5-7B"))
SLIDE_MODELS = MODELS + (("l", "Llama-2-7B"),)   # 11-04: T223 runs Llama-2 with this runner (its own registration and bars) for slide 16_2
STATE = "s8b4"
PREFIXES = ("lm_u8", "lm_v8")
KINDS = ("n", "a", "e", "z")
NAME = {"n": "never-load (always-recompute)", "a": "as shipped (always-load)", "e": "the estimate (after Mooncake)", "z": "decision 1"}
BAND = T7.BAND
BANNERS = {"n": (), "a": (), "e": ("SCHED RULE ACTIVE", "SCHED OFFLINE ESTIMATE ACTIVE"), "z": ("SCHED RULE ACTIVE", "SCHED PROBE ACTIVE")}


def load_session(prefix, letter, root=None):
    arms = {k: T7.arm(prefix, k, STATE, root, letter) for k in KINDS}
    for k, a in arms.items():
        if a["summary"] is None:
            continue
        t = T7.K._text(a["arm"], root)
        a["bad"] += [f"{b} missing" for b in BANNERS[k] if b not in t]
        if k in ("n", "a") and "SCHED RULE ACTIVE" in t:
            a["bad"].append("a fixed-policy arm ran the rule")
        a["dec"] = T15.decisions(t) if k in ("z", "e") else None
        a["writer_gb"] = T16.writer_gb(a["arm"], root)
        a["wait_s"] = T98.queue_wait_s(a["arm"], root)
    bad = [f"{x['arm']}: {'; '.join(x['bad'])}" for x in arms.values() if x["bad"]]
    if bad:
        return {"bad": bad, "arms": arms}
    d = {}
    for ph in ("quiet", "writing", "whole"):
        d[ph] = {x: T16.paired_phase(arms["z"], arms[x], ph) for x in ("n", "a", "e")}
        if any(v is None for v in d[ph].values()):
            return {"bad": [f"fewer than 30 requests joined in the {ph} phase"], "arms": arms}
    return dict(bad=[], arms=arms, d=d, means={k: arms[k]["summary"]["ttft_mean"] * 1e3 for k in KINDS})


def report(prefixes=PREFIXES, root=None, out=print):
    out(f"T219 REGISTRATION: {REGISTRATION.splitlines()[0]}")
    verdicts = {}
    for letter, model in MODELS:
        out(f"\n######## {model}, up to 8 offered, the writer on for requests 250-499 and 750-999")
        beats, ms = [], []
        for pfx in prefixes:
            s = load_session(pfx, letter, root)
            if s["bad"]:
                out(f"  {pfx}: PENDING -- {'; '.join(s['bad'])}"); beats.append(None); continue
            m, a, d = s["means"], s["arms"], s["d"]
            out(f"  {pfx}: mean TTFT " + " | ".join(f"{k} {m[k]:,.0f}" for k in KINDS) + " ms; the writer wrote "
                + ", ".join(f"{k} {a[k]['writer_gb']:.0f} GB" for k in KINDS if a[k]["writer_gb"] is not None))
            for ph in ("quiet", "writing", "whole"):
                out(f"    {ph:8s}: " + "; ".join(f"z - {x} {d[ph][x][0]:+,.0f} [{d[ph][x][1]:+,.0f}, {d[ph][x][2]:+,.0f}]" for x in ("n", "a", "e")))
            cl = lambda dd: ", ".join(f"{k} {v}" for k, v in sorted(dd["classes"].items())) or "none"  # noqa: E731
            out(f"    decisions: the rule {cl(a['z']['dec'])}; the estimate {cl(a['e']['dec'])}")
            beats.append([d["whole"][x][0] for x in ("n", "a", "e")]); ms.append(m)
        if ms and len(ms) == len(prefixes):
            mean = {k: sum(x[k] for x in ms) / len(ms) / 1e3 for k in KINDS}
            out("  cells (two-run means, s): " + " | ".join(f"{NAME[k]} {mean[k]:.2f}" for k in KINDS))
        v = T7.verdict(beats, lambda b: all(x < -BAND for x in b), lambda b: any(x >= -BAND for x in b))
        out(f"VERDICT (1, {model}) decision 1 beats all three baselines over the run (z - x < -{BAND:.0f} for n, a, e in both): {v}")
        verdicts[model] = v
    return verdicts


def _phase_mean_s(a, phase):
    v = [x for r, x in a["feed"].items() if phase == "whole" or T16.phase_of(r) == phase]
    return sum(v) / len(v) if v else None


def cells(prefixes=PREFIXES, root=None, models=MODELS):
    """The slide's data (16_2, 11-04): per model, per session, every arm's mean TTFT over the run and per phase (s), decision 1 paired per
    request against each baseline per phase (ms: mean, low, high), the decisions of the rule and the estimate by class, the writer's
    bytes and the queue wait per arm; the verdict as report() reads it."""
    verdicts = report(prefixes, root, out=lambda *_: None)
    if any(m == "Llama-2-7B" for _, m in models):
        import t223_analysis as T23                   # T223's own bars for Llama-2: a tie with the best baseline, a beat of the other two
        v = T23.verdicts(prefixes, root)
        verdicts["Llama-2-7B"] = ("PENDING" if v["tie"] == "PENDING" else
                                  "TIES THE BEST" if (v["tie"], v["beats_other_two"]) == ("CONFIRMS", "CONFIRMS") else f"{v['tie']} / {v['beats_other_two']}")
    if any(m == "Gemma-3-4B" for _, m in models):
        import t234_analysis as T34                   # T234's bars for Gemma-3-4B (11-07): the same two as T223's
        v = T34.verdicts(prefixes, root)
        verdicts["Gemma-3-4B"] = ("PENDING" if v["tie"] == "PENDING" else
                                  "TIES THE BEST" if (v["tie"], v["beats_other_two"]) == ("CONFIRMS", "CONFIRMS") else f"{v['tie']} / {v['beats_other_two']}")
    d = {}
    for letter, model in models:
        runs = []
        for pfx in prefixes:
            s = load_session(pfx, letter, root)
            if s["bad"]:
                runs.append(None); continue
            a = s["arms"]
            runs.append(dict(prefix=pfx, ttft_s={k: {ph: _phase_mean_s(a[k], ph) for ph in ("whole", "writing", "quiet")} for k in KINDS},
                             d={ph: {x: list(v[:3]) for x, v in xs.items()} for ph, xs in s["d"].items()},
                             classes={k: dict(a[k]["dec"]["classes"]) for k in ("z", "e")},
                             writer_gb={k: a[k]["writer_gb"] for k in KINDS}, queue_wait_s={k: a[k]["wait_s"] for k in KINDS}))
        d[model] = dict(runs=runs, n_runs=sum(r is not None for r in runs), verdict=verdicts[model])
    return d


def dump(path, prefixes=PREFIXES, root=None):
    import json
    with open(path, "w") as fh:
        json.dump(cells(prefixes, root, SLIDE_MODELS), fh, indent=1)
    return path


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("prefixes", nargs="*")
    ap.add_argument("--root", default=None)
    ap.add_argument("--json", default=None, help="write the slide's data (16_2) here instead of printing the report")
    a = ap.parse_args(argv)
    if a.json:
        dump(a.json, tuple(a.prefixes) or PREFIXES, a.root); print("wrote", a.json); return 0
    report(tuple(a.prefixes) or PREFIXES, a.root)
    return 0


if __name__ == "__main__":
    sys.exit(main())
