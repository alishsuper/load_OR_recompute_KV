#!/usr/bin/env python3
"""T242 -- the clock writer on Llama-3.1-8B: is the plain preload still punished on a busy drive once decision 1 runs at the current
rate, and does a gate remove it?

REGISTERED 2026-11-11 (docs/notes/t242_clock_writer_2026-11-11.md), before any arm ran. The user: "ok, start the build now".

T241's runner and setting (Llama-3.1-8B TP=2, hiloc4800, up to 16 offered, 1,000 requests, B = 4, CPU tier 4 GB per rank) with ONE
change: the other job is tied to the clock. Counted from the arm's first completed request it writes, NOT paced, during two windows
of 360 s starting at +300 s and +900 s -- the same seconds of a busy drive for every arm (T241: the same 430 GB took 252-460 s).
Two sessions (forward, reverse), six arms: n always-recompute; a always-load; x decision 1 at the current rate; q = x + the plain
preload; j = x + the drive gate, 2 GB pinned (T241's j); s = x + the throughput rule, 2 GB pinned (T240's s).
Why (the logs, ~/rlkv_ops/options/report.md): in ten old sessions the plain preload cost +0.44 to +1.52 engine-seconds a request while
the writer ran and the drive gate removed it, 10 of 10 -- with the OLD decision 1. In T241 (the fix, one session, an unequal writer)
it cost nothing (2.34 against 2.32 s). Which one holds decides whether a gate has anything to remove.
MEASURES. Engine time = client TTFT - the admission wait of the rule's decision line (arms x q j s; hit requests). A request is
"under the writer" in an arm when its index lies between that arm's COTENANT ON and OFF feed counts. Differences are per request
joined by id; W = the requests under the writer in BOTH arms compared.
THE PREDICTIONS (each read per session; +- is the 25-request block standard error):
A the plain preload is punished while the writer runs: q - x engine time on W >= +0.30 s  (old sessions +0.44 to +1.52; T241 +0.02).
B a gate removes it: j - q or s - q engine time on W <= -0.30 s.
C goal 1 (TTFT, whole run): j or s is at least 0.5 s ahead of q AND not behind x.
D goal 2 (TTFT, whole run): x - n <= -1.0 s and x - a <= -1.0 s  (T241: -3.07 and -6.24).
E the writer is equal: every arm two whole windows, each 360 s +- 5 s, starting at +300 s and +900 s +- 5 s.
THE OUTCOME over the sessions given:
PUNISHED if A holds in every session; NOT PUNISHED if q - x on W <= +0.10 s in every session; else UNCLEAR.
With PUNISHED: GATE REMOVES IT if B holds for the same gate in every session.
GOAL 1 HAS ROOM if C holds for the same gate in every session; GOAL 2 HOLDS if D holds in every session.
NOT READABLE while an arm a prediction needs is missing or did not run as registered (banners, pinned bytes, the writer's windows).
Expected by the author before the run: NOT PUNISHED about 60 %, GOAL 2 HOLDS; one session cannot show an effect under ~0.5-1 s of TTFT.
AMENDED 2026-11-13, before any arm ran (the user: "consider this as a final run"): three sessions (k5 forward, m5 reverse, t4 forward)
and a seventh arm e, the offline estimate (after Mooncake; T245's constants for this setting: p 243 us, R_S 2,198 MB/s). The
predictions A-E and their outcome lines are unchanged and read over the sessions given. Added, and not part of those lines:
F goal 2 against the estimate (TTFT, whole run): x - e <= -1.0 s in every session AND pooled over the sessions (each one weight)
more than two standard errors below zero -> BEATS THE ESTIMATE; else NOT SHOWN AGAINST THE ESTIMATE.
"""
import argparse
import os
import re
import statistics
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import analyze_decision1_current_rate as A  # noqa: E402
import analyze_heavy_writer_llama31 as H  # noqa: E402

REPO = A.REPO
REGISTRATION = __doc__.split("REGISTERED", 1)[1].strip()
KINDS = ("n", "a", "e", "x", "q", "j", "s")
NAMES = {"n": "always-recompute", "a": "always-load", "e": "the offline estimate", "x": "decision 1, current rate", "q": "x + plain preload", "j": "x + drive gate, 2 GB pinned",
         "s": "x + throughput rule, 2 GB pinned"}
GATES = ("j", "s")
CLOCK_ON, CLOCK_SECS, CLOCK_TOL = (300, 900), 360, 5
A_PUNISHED, A_NOT, B_REMOVES, C_AHEAD, D_AHEAD = 0.30, 0.10, -0.30, -0.5, -1.0
PINNED = {"q": 2 << 30, "j": 2 << 30, "s": 2 << 30}
BANNERS = dict(H.BANNERS)
BANNERS["s"] = (H.RULE + ("PREFETCH RATE RULE ACTIVE",), ("PREFETCH DRIVE GATE ACTIVE", "PREFETCH OUTCOME GATE ACTIVE"))
BANNERS["e"] = (("SCHED RULE ACTIVE", "SCHED OFFLINE ESTIMATE ACTIVE"), ("SCHED CURRENT RATE ACTIVE", "SCHED PROBE ACTIVE", "PREFETCH AT ARRIVAL ACTIVE"))   # T245's
MIN_RETRIEVE = H.MIN_RETRIEVE
_ON = re.compile(r"COTENANT ON at feed (\d+) \(writer pid \d+; clock: window (\d+) at \+(\d+) s for (\d+) s")
_END = re.compile(r"WINDOW END at feed (\d+) after (\d+) s")
_DEC = re.compile(r"RLKV-DEC req=cmpl-rlkv(\d+)-\S+ .*?hits=(\d+) .*admit_ms=(\d+)")


def writer(cotenant_text):
    """The clock writer of one arm against the registration: its windows [(on feed, off feed, start s, seconds)], GB a window, ok / why."""
    t = cotenant_text or ""
    on = [(int(f), int(k), int(at), int(s)) for f, k, at, s in _ON.findall(t)]; end = [(int(f), int(s)) for f, s in _END.findall(t)]
    gb = [int(b) / 1e9 for b in re.findall(r"^DONE (\d+) ", t, re.M)]
    why = []
    if len(on) != len(CLOCK_ON) or len(end) != len(CLOCK_ON):
        why.append(f"{len(on)} writer starts and {len(end)} whole windows (want {len(CLOCK_ON)} and {len(CLOCK_ON)})")
    if "WINDOW CUT" in t:
        why.append("a window was cut by the arm's end")
    if "STOPPED BY ITSELF" in t:
        why.append("a writer stopped by its byte guard")
    for (f, k, at, s), want in zip(on, CLOCK_ON):
        if abs(at - want) > CLOCK_TOL or s != CLOCK_SECS:
            why.append(f"window {k} started at +{at} s for {s} s (want +{want} s for {CLOCK_SECS} s)")
    for f, s in end:
        if abs(s - CLOCK_SECS) > CLOCK_TOL:
            why.append(f"a window ran {s} s (want {CLOCK_SECS} +- {CLOCK_TOL})")
    wins = [(o[0], e[0], o[2], e[1]) for o, e in zip(on, end)]
    return {"ok": not why, "why": "; ".join(why), "windows": wins, "gb": gb}


def under(windows):
    return lambda i: any(lo <= i < hi for lo, hi, _, _ in windows)


def engine(serve_text, by):
    """{request index: engine seconds} for the hit requests the rule decided: client TTFT - the decision line's admission wait."""
    out = {}
    for i, hits, adm in _DEC.findall(serve_text or ""):
        i = int(i)
        if int(hits) > 0 and i in by:
            out[i] = by[i] - int(adm) / 1e3
    return out


def session(prefix, root=REPO):
    out = {}
    for k in KINDS:
        arm = A.arm_name(prefix, k); by = A.ttft_by_index(arm, root)
        if by is None:
            continue
        serve = A._text(os.path.join(root, "logs", f"serve_lmcache_{arm}.log")) or ""
        w = writer(A._text(os.path.join(root, "logs", f"cotenant_{arm}.log")))
        bad = [] if w["ok"] else [f"the writer: {w['why']}"]
        want, never = BANNERS[k]
        bad += [f"{b} missing" for b in want if b not in serve] + [f"{b} present" for b in never if b in serve]
        if k in PINNED and H.counter(serve, "pf_pinned_bytes") != PINNED[k]:
            bad.append(f"pinned {H.counter(serve, 'pf_pinned_bytes')} bytes, registered {PINNED[k]}")
        if k in MIN_RETRIEVE:
            mr = sorted({int(x) for x in re.findall(r"'min_retrieve_tokens': (\d+)", serve)})
            if mr != [MIN_RETRIEVE[k]]:
                bad.append(f"min_retrieve_tokens {mr}, registered {MIN_RETRIEVE[k]}")
        u = under(w["windows"]); eng = engine(serve, by) if k not in "nae" else {}
        mean = lambda v: statistics.mean(v) if v else None  # noqa: E731
        out[k] = {"arm": arm, "by": by, "eng": eng, "under": u, "writer": w, "bad": bad, "whole": statistics.mean(by.values()),
                  "busy": mean([t for i, t in by.items() if u(i)]), "quiet": mean([t for i, t in by.items() if not u(i)]),
                  "n_busy": sum(1 for i in by if u(i)), "eng_busy": mean([t for i, t in eng.items() if u(i)]), "eng_quiet": mean([t for i, t in eng.items() if not u(i)]),
                  "promote_gb": (H.counter(serve, "pf_promote_bytes") or 0) / 1e9, "host": H.host(arm, root)}
    return out


def diffs(s):
    """Every registered difference of one session: {name: (mean, se) or None}."""
    d = {}
    def both(a, b):
        return lambda i: s[a]["under"](i) and s[b]["under"](i)
    def has(*ks):
        return all(k in s and not s[k]["bad"] for k in ks)
    d["A"] = H.paired(s["q"]["eng"], s["x"]["eng"], both("q", "x")) if has("q", "x") else None
    for g in GATES:
        d[f"B_{g}"] = H.paired(s[g]["eng"], s["q"]["eng"], both(g, "q")) if has(g, "q") else None
        d[f"C_{g}q"] = H.paired(s[g]["by"], s["q"]["by"]) if has(g, "q") else None
        d[f"C_{g}x"] = H.paired(s[g]["by"], s["x"]["by"]) if has(g, "x") else None
    d["D_n"] = H.paired(s["x"]["by"], s["n"]["by"]) if has("x", "n") else None
    d["D_a"] = H.paired(s["x"]["by"], s["a"]["by"]) if has("x", "a") else None
    d["qx"] = H.paired(s["q"]["by"], s["x"]["by"]) if has("q", "x") else None
    d["F_e"] = H.paired(s["x"]["by"], s["e"]["by"]) if has("x", "e") else None      # 11-13: against the estimate
    return d


def outcome(ds):
    """The registered outcome over the sessions' differences (a list of diffs() results)."""
    v = lambda name: [d.get(name) for d in ds]  # noqa: E731
    out = []
    a = v("A")
    if any(x is None for x in a):
        out.append("NOT READABLE (A)")
    elif all(x[0] >= A_PUNISHED for x in a):
        gate = [g for g in GATES if all(x is not None and x[0] <= B_REMOVES for x in v(f"B_{g}"))]
        out.append("PUNISHED"); out.append("GATE REMOVES IT: " + ", ".join(gate) if gate else "NO GATE REMOVES IT")
    elif all(x[0] <= A_NOT for x in a):
        out.append("NOT PUNISHED")
    else:
        out.append("UNCLEAR")
    room = [g for g in GATES if all(q is not None and x is not None and q[0] <= C_AHEAD and x[0] <= 0 for q, x in zip(v(f"C_{g}q"), v(f"C_{g}x")))]
    if any(x is None for g in GATES for x in v(f"C_{g}q") + v(f"C_{g}x")):
        out.append("NOT READABLE (goal 1)")
    else:
        out.append("GOAL 1 HAS ROOM: " + ", ".join(room) if room else "GOAL 1: NO ROOM SHOWN")
    dn, da = v("D_n"), v("D_a")
    if any(x is None for x in dn + da):
        out.append("NOT READABLE (goal 2)")
    else:
        out.append("GOAL 2 HOLDS" if all(x[0] <= D_AHEAD for x in dn + da) else "GOAL 2 NOT SHOWN")
    return out


def reading(prefixes, root=REPO):
    ss = {p: session(p, root) for p in prefixes}
    bad = [f"{s[k]['arm']}: {b}" for s in ss.values() for k in KINDS if k in s for b in s[k]["bad"]]
    missing = [A.arm_name(p, k) for p, s in ss.items() for k in KINDS if k not in s]
    ds = {p: diffs(s) if all(k in s for k in ("x", "q")) else {} for p, s in ss.items()}
    return {"sessions": ss, "bad": bad, "missing": missing, "diffs": ds, "outcome": outcome(list(ds.values())) + [estimate_line(list(ds.values()))]}


def estimate_line(ds):
    """F (amended 11-13): decision 1 against the estimate over the sessions given."""
    v = [d["F_e"] for d in ds if d and d.get("F_e")]
    if not v or len(v) < len(ds):
        return "AGAINST THE ESTIMATE: NOT READABLE"
    mu = sum(a for a, _ in v) / len(v); se = sum(b ** 2 for _, b in v) ** 0.5 / len(v)
    ok = all(a <= D_AHEAD for a, _ in v) and mu < -2 * se
    return ("BEATS THE ESTIMATE" if ok else "NOT SHOWN AGAINST THE ESTIMATE") + f" (x - e pooled {mu:+.2f} +- {se:.2f} over {len(v)} session(s))"


def report(prefixes, root=REPO, out=print):
    out("T242 -- the clock writer. REGISTERED " + REGISTRATION.split("\n")[0])
    for line in REGISTRATION.split("\n")[1:]:
        out("  " + line.strip())
    r = reading(prefixes, root)
    f = lambda x: "    --" if x is None else f"{x:6.2f}"  # noqa: E731
    g = lambda x: "      --     " if x is None else f"{x[0]:+6.2f} +- {x[1]:.2f}"  # noqa: E731
    for p in prefixes:
        s = r["sessions"][p]
        out(""); out(f"  {p}: arm                              whole   writer on  (requests)  writer off | engine: on    off | windows: start s, seconds; GB | preloaded")
        for k in KINDS:
            if k not in s:
                out(f"  {k} {NAMES[k]:33}      --"); continue
            x = s[k]; w = x["writer"]
            out(f"  {k} {NAMES[k]:33} {x['whole']:6.2f}   {f(x['busy'])}     ({x['n_busy']:4d})     {f(x['quiet'])} |      {f(x['eng_busy'])} {f(x['eng_quiet'])} | "
                + " / ".join(f"+{at}, {sec}" for _, _, at, sec in w["windows"]) + "; " + " / ".join(f"{b:.0f}" for b in w["gb"]) + (f" | {x['promote_gb']:.0f} GB" if x["promote_gb"] else ""))
        for k in KINDS:
            h = s.get(k, {}).get("host")
            if h:
                out(f"  host during {s[k]['arm']}: GPU {h['temp_c']:.0f} C, {h['clock_mhz']:.0f} MHz; other users' CPU at most {h['others_cpu_max']:.0f} %; "
                    f"foreign GPU memory at most {h['foreign_gpu_mib_max']:.0f} MiB ({h['samples']} samples)")
        d = r["diffs"][p]
        if d:
            out(f"  A  q - x engine, writer on in both: {g(d['A'])}   (punished at >= +{A_PUNISHED:.2f}; not at <= +{A_NOT:.2f})")
            for k in GATES:
                out(f"  B  {k} - q engine, writer on in both: {g(d[f'B_{k}'])}   (removes it at <= {B_REMOVES:.2f})")
                out(f"  C  {k} - q TTFT whole {g(d[f'C_{k}q'])}; {k} - x TTFT whole {g(d[f'C_{k}x'])}   (room at <= {C_AHEAD:.1f} and <= 0)")
            out(f"  D  x - n TTFT whole {g(d['D_n'])}; x - a TTFT whole {g(d['D_a'])}   (holds at <= {D_AHEAD:.1f} each);  q - x TTFT whole {g(d['qx'])}")
            out(f"  F  x - e TTFT whole {g(d['F_e'])}   (the estimate; <= {D_AHEAD:.1f} in every session and pooled beyond two standard errors)")
    if r["missing"]:
        out("not banked: " + " ".join(r["missing"]))
    if r["bad"]:
        out("NOT READ -- an arm did not run as registered:"); [out("  " + b) for b in r["bad"]]
    out("")
    for o in r["outcome"]:
        out("OUTCOME: " + o)
    return r


def main(argv=None):
    ap = argparse.ArgumentParser(); ap.add_argument("prefixes", nargs="*", default=["lm_k5", "lm_m5", "lm_t4"])
    report(ap.parse_args(argv).prefixes)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
