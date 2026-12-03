#!/usr/bin/env python3
"""T215 -- the offline-estimate rule, after Mooncake's Algorithm 1, beside the rule alone on the three models of slide 14 at up to 8 and 32.

    tools/t215_analysis.py                      # every session: lm_e8 lm_f8 (up to 8), lm_g8 lm_h8 (up to 32)
    tools/t215_analysis.py lm_e8                # one session (the runner calls it this way)

REGISTERED 2026-11-02, before any arm ran (docs/notes/t215_offline_estimate_2026-11-02.md).

  T213's runner with three models and one load a session (scripts/t215_offline_estimate.sh): B = 4, 1,000 requests, our copy; Llama-2-7B
  TP=2 on hiloc4800L, Qwen2.5-7B TP=1 on hiloc4800, Llama-3-8B TP=2 on hiloc4800T3L; per session z the rule alone (every term measured at
  the hit) and e the offline-estimate rule (RLKV_SCHED_OFFLINE=1: the same three cuts priced from constants fitted before the run -- p and
  R_S the two-run means of the banked rule runs of the same cell, W_S = 0 as Mooncake's transfer estimate has no queue term, t0 = 60 ms,
  R_C = the host link; the measured terms logged beside each decision, never used). Sessions e8 (forward) and f8 (reverse) at up to 8,
  g8 (forward) and h8 (reverse) at up to 32, three models each. Per request joined by id, ms; d = e - z.
  (1) "On Llama-2 the estimate loads where the state at the hit says recompute, and pays": CONFIRMS if d > +300 ms in both sessions at a
      load; REFUTES if d <= +300 in both; else INCONCLUSIVE. Judged per load.
  (2) "On Llama-3 and Qwen2.5 the estimate is right, and ties the rule": CONFIRMS if |d| <= 300 ms in both sessions at a load; REFUTES if
      |d| > 300 in both; else INCONCLUSIVE. Judged per model and load.
  Reported beside, never judged: each arm's decisions by class (recompute / cpu / all), the estimate arm's mean priced load time against
  the mean queue wait the worker measured at the same hits (the term the estimate cannot see), the two means, the queue wait per arm.
  Expectation, stated before the run: (1) CONFIRMS at both loads (the estimate loads every hit; as shipped sits +3.2 s at 8 and +21.5 s at
  32 behind the rule on slide 14); (2) CONFIRMS on both models at both loads (every hit loads under both rules there). Fails if (1) REFUTES
  (the queue wait is not what separates the two rules on Llama-2) or (2) REFUTES (the constants mis-price a cell the live terms price right).
  VALID per arm: T167's checks and the arm's banners (z the rule; e the rule + the offline-estimate banner, every decision priced from the
  constants -- the effect gate's check).
"""
import argparse
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import analyze_rule_llama3_busy_overloaded as T7  # noqa: E402
import analyze_preload_conversation_trace as T98  # noqa: E402  (queue_wait_s)

REGISTRATION = __doc__.split("REGISTERED", 1)[1].strip()
MODELS = (("l", "Llama-2-7B"), ("q", "Qwen2.5-7B"), ("t", "Llama-3-8B"))
LOADS = (("s8b4", "up to 8 offered", ("lm_e8", "lm_f8")), ("s32b4", "up to 32 offered", ("lm_g8", "lm_h8")))
NAME = {"z": "the rule alone", "e": "the offline-estimate rule"}
BAND = T7.BAND
BANNERS = {"z": ("SCHED RULE ACTIVE",), "e": ("SCHED RULE ACTIVE", "SCHED OFFLINE ESTIMATE ACTIVE")}
_DEC = re.compile(r"RLKV-DEC .* waitS_ms=(-?\d+) .* class=(\w+) .* t_load_ms=(\d+) t_rec_ms=(\d+) ")   # the serve log prefixes each line "(EngineCore pid=N) "
_OFF = re.compile(r" off=1 mp_us=\d+ mrS_mbps=\d+ mwaitS_ms=(\d+) mt0S_ms=\d+")


def decisions(text):
    """Per arm: decisions by class; the mean priced load time of the loads; the mean measured queue wait beside them (off=1 lines)."""
    cls, loads, mwait = {}, [], []
    for line in text.splitlines():
        m = _DEC.search(line)
        if m is None:
            continue
        c = m.group(2); cls[c] = cls.get(c, 0) + 1
        if c in ("all", "cpu"):
            loads.append(int(m.group(3)))
        o = _OFF.search(line)
        if o is not None:
            mwait.append(int(o.group(1)))
    return {"classes": cls, "n": sum(cls.values()), "load_ms": (sum(loads) / len(loads)) if loads else None,
            "mwait_ms": (sum(mwait) / len(mwait)) if mwait else None}


def load_session(prefix, state, letter, root=None):
    arms = {k: T7.arm(prefix, k, state, root, letter) for k in ("z", "e")}
    for k, a in arms.items():
        if a["summary"] is None:
            continue
        t = T7.K._text(a["arm"], root)
        a["bad"] += [f"{b} missing" for b in BANNERS[k] if b not in t]
        if k == "z" and "SCHED OFFLINE ESTIMATE ACTIVE" in t:
            a["bad"].append("the rule-alone arm ran the offline estimate")
        a["dec"] = decisions(t)
        a["wait_s"] = T98.queue_wait_s(a["arm"], root)
    bad = [f"{x['arm']}: {'; '.join(x['bad'])}" for x in arms.values() if x["bad"]]
    if bad:
        return {"bad": bad, "arms": arms}
    d = T7.K.paired(arms["e"], arms["z"])
    if d is None:
        return {"bad": ["fewer than 30 requests joined"], "arms": arms}
    return dict(bad=[], arms=arms, d=d, means={k: arms[k]["summary"]["ttft_mean"] * 1e3 for k in ("z", "e")})


def _cls(dec):
    return ", ".join(f"{k} {v}" for k, v in sorted(dec["classes"].items())) or "none"


def report(prefixes=None, root=None, out=print):
    out(f"T215 REGISTRATION: {REGISTRATION.splitlines()[0]}")
    verdicts = {}
    for state, lname, sessions in LOADS:
        sess = tuple(p for p in (prefixes or sessions) if p in sessions) if prefixes else sessions
        if not sess:
            continue
        for letter, model in MODELS:
            out(f"\n######## {model}, {lname} ({state})")
            ds, ms = [], []
            for pfx in sess:
                s = load_session(pfx, state, letter, root)
                if s["bad"]:
                    out(f"  {pfx}: PENDING -- {'; '.join(s['bad'])}"); ds.append(None); continue
                m, a = s["means"], s["arms"]
                out(f"  {pfx}: mean TTFT z {m['z']:,.0f} | e {m['e']:,.0f} ms; e - z {s['d'][0]:+,.0f} [{s['d'][1]:+,.0f}, {s['d'][2]:+,.0f}] (n {s['d'][3]}); "
                    "mean queue wait " + (", ".join(f"{k} {a[k]['wait_s']:.2f} s" for k in ("z", "e") if a[k]["wait_s"] is not None) or "no snapshot"))
                de, dz = a["e"]["dec"], a["z"]["dec"]
                out(f"    decisions: the rule {_cls(dz)}; the estimate {_cls(de)}; the estimate priced a load at "
                    + (f"{de['load_ms']:,.0f} ms" if de["load_ms"] is not None else "--") + " while the worker measured a queue wait of "
                    + (f"{de['mwait_ms']:,.0f} ms" if de["mwait_ms"] is not None else "--") + " at the same hits (the term it cannot see)")
                ds.append(s["d"][0]); ms.append(m)
            if ms and len(ms) == len(sess) == 2:
                mean = {k: sum(x[k] for x in ms) / len(ms) / 1e3 for k in ("z", "e")}
                out(f"  cells (two-run means, s): the rule {mean['z']:.2f} | the offline estimate {mean['e']:.2f} | {mean['e'] - mean['z']:+.2f}")
            if len(sess) == 2:
                if letter == "l":
                    v = T7.verdict(ds, lambda d: d > BAND, lambda d: d <= BAND)
                    out(f"VERDICT (1, {model}, {lname}) the estimate loads where the state says recompute and pays (e - z > +{BAND:.0f} in both): {v}")
                else:
                    v = T7.verdict(ds, lambda d: abs(d) <= BAND, lambda d: abs(d) > BAND)
                    out(f"VERDICT (2, {model}, {lname}) the estimate is right and ties the rule (|e - z| <= {BAND:.0f} in both): {v}")
                verdicts[(model, state)] = v
    return verdicts


def cells(root=None):
    """The slide's data (decision_1_G, 11-03; the user: "option 2 and create a new slide out of it"): per model and load, every session's
    reading (means, the paired difference, decisions by class, the estimate's priced load against the measured queue wait) and, with both
    sessions banked, the two-run means and the verdict. Sessions not banked read as None."""
    out = {}
    for state, lname, sessions in LOADS:
        for letter, model in MODELS:
            runs = []
            for pfx in sessions:
                s = load_session(pfx, state, letter, root)
                if s["bad"]:
                    runs.append(None); continue
                a = s["arms"]
                runs.append({"session": pfx, "z_ms": s["means"]["z"], "e_ms": s["means"]["e"], "d": list(s["d"]),
                             "z_classes": a["z"]["dec"]["classes"], "e_classes": a["e"]["dec"]["classes"],
                             "e_load_ms": a["e"]["dec"]["load_ms"], "e_mwait_ms": a["e"]["dec"]["mwait_ms"],
                             "z_wait_s": a["z"]["wait_s"], "e_wait_s": a["e"]["wait_s"]})
            done = [r for r in runs if r]
            ds = [r["d"][0] if r else None for r in runs]
            if letter == "l":
                v = T7.verdict(ds, lambda d: d > BAND, lambda d: d <= BAND) if len(done) == 2 else None
            else:
                v = T7.verdict(ds, lambda d: abs(d) <= BAND, lambda d: abs(d) > BAND) if len(done) == 2 else None
            out[f"{model} | {state}"] = {"model": model, "state": state, "load": lname, "runs": runs,
                                         "z_s": (sum(r["z_ms"] for r in done) / len(done) / 1e3) if done else None,
                                         "e_s": (sum(r["e_ms"] for r in done) / len(done) / 1e3) if done else None,
                                         "n_runs": len(done), "verdict": v, "bar": 1 if letter == "l" else 2}
    return out


def dump(path, root=None):
    import json
    with open(path, "w") as fh:
        json.dump(cells(root), fh, indent=1)
    return path


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("prefixes", nargs="*")
    ap.add_argument("--root", default=None)
    ap.add_argument("--json", default=None, help="write the slide's data (cells) here instead of printing the report")
    a = ap.parse_args(argv)
    if a.json:
        dump(a.json, a.root); print("wrote", a.json); return 0
    report(tuple(a.prefixes) or None, a.root)
    return 0


if __name__ == "__main__":
    sys.exit(main())
