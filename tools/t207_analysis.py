#!/usr/bin/env python3
"""T207 -- the empty cells of the wait-used table (slide 20): the timing choice where it never ran.

    tools/t207_analysis.py --all                      # the three cells, the registered prefixes
    tools/t207_analysis.py --cell trace lm_k7         # one cell (a runner's own reading at its session's end)

REGISTERED 2026-10-30, before any arm ran (docs/notes/t207_fill_2026-10-30.md).

  Three cells, each its base design's runner, two arms (the rule alone and the one arm the table lacks), two sessions:
    qwen     Qwen2.5-7B, the busy load (T187's design; e7 / f7): z the rule alone, f + the timing choice at the full promotion rate,
             whole hits (T187's env)
    shared3  Llama-3-8B, another job writing to the SSD on completions 250-499 and 750-999 (T197's design, T195's read fix off as
             T197 ran; i7 / j7): z the rule alone, v + the timing choice at the reads' rate (T186's v3 env)
    trace    Llama-3-8B under the Mooncake conversation trace (T198's design; k7 / m7): z the rule alone, v + T186's timing choice
  Judged by the base design's own registered bars, unchanged, ms:
    qwen    (1) per request, f - z <= +300 in both (CONFIRMS), > +300 in both (REFUTES); (2) of the preloaded hits, the share wholly in
            CPU memory at admission >= 0.80 in both (CONFIRMS), < 0.60 in both (REFUTES).
    shared3 per phase means, as T197: (1) writer on, v - z <= +300 in both; (2) quiet, v - z < -300 in both (REFUTES >= -300 in both).
    trace   per request, as T198: (1) v - z <= +300 in both; (2) v - z < -300 in both (REFUTES >= -300 in both).
  INCONCLUSIVE otherwise. No overall bar: the task fills cells, each cell's bars stand alone.
  Expectation, stated before the run: qwen (1) (2) CONFIRMS -- a tie: T186's timing choice there preloaded every hit it weighed and
  0.99-1.00 of them were in CPU memory at admission, at 13 GB/s from the page cache. shared3 (1) CONFIRMS, (2) CONFIRMS or
  INCONCLUSIVE: while the job writes the reads' rate falls to 8-14 MB/s and the fit refuses; on the quiet drive it should take most of
  the plain preload's 1.4-1.9 s (T197), unless the 60-s rate window lags the writer's stop. trace (1) CONFIRMS, (2) REFUTES, as T198's
  plain preload (the wait is 1.2 s; -0.05 / -0.06 s).
  Reported beside, never judged: each arm's mean, the timing choice's counters and its preloaded share (1 - refused / weighed, as T186
  and T187 read it); and, from the logs T197 and T198 left (no run), the gated choice's share: the fit's, and the share started after the
  outcome gate's refusals.
"""
import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import effect_gate as EG  # noqa: E402  (_max_counter)
import t155_analysis as T155  # noqa: E402  (read_arm, problems, phase_means)
import t177_analysis as T7  # noqa: E402  (arm; paired; verdict)
import t186_analysis as T86  # noqa: E402  (the timing choice's counters at the reads' rate)
import t181_analysis as T81  # noqa: E402  (resident_share)
import t187_analysis as T87  # noqa: E402  (the fit's counters, the full-rate banners, resident_verdict)
import t193_analysis as T93  # noqa: E402  (the gate's counters)

REGISTRATION = __doc__.split("REGISTERED", 1)[1].strip()
BAND = 300.0
CELLS = {"qwen": ("lm_e7", "lm_f7"), "shared3": ("lm_i7", "lm_j7"), "trace": ("lm_k7", "lm_m7")}
GATED = {"shared3": ("lm_i4", "lm_j4", "{}to_s8b4"), "trace": ("lm_k4", "lm_m4", "{}to_mc")}   # T197's and T198's gated arms
V_BANNERS = ("SCHED RULE ACTIVE", "PREFETCH AT ARRIVAL ACTIVE", "PREFETCH LEVERS ACTIVE", "PREFETCH REALIZED RATE ACTIVE")
PF = ("pf_sent", "pf_promoted_keys", "pf_admit_cpu_only", "pf_no_room")
F_BANNERS = {"z": ("SCHED RULE ACTIVE",), "f": T87.BANNERS["f"]}                # T187's, read here: its module's dicts stay as its tests pin them


def _r(x):
    return None if x is None else round(x, 2)


def _text(arm, root=None):
    p = os.path.join(root or os.getcwd(), "logs", f"serve_lmcache_{arm}.log")
    if not os.path.exists(p):
        return ""
    with open(p, errors="replace") as fh:
        return fh.read()


def _v_line(c, out):
    out(f"    the timing choice: weighed {c['pf_fit_checked']}, refused {c['pf_skip_no_fit']}, late {c['pf_skip_late']}, no rate {c['pf_skip_no_rate']}; "
        f"share preloaded {_r(c['share'])}; reads' rate {c['pf_real_mbps']} MB/s over {c['pf_real_samples']}")


def qwen(prefixes, root=None, out=print):
    d1, res, shares = [], [], []
    for pfx in prefixes:
        arms = {k: T7.arm(pfx, k, "s8b4", root, "q") for k in ("z", "f")}
        for k, a in arms.items():
            if a["summary"] is not None:
                t = T7.K._text(a["arm"], root)
                a["bad"] += [f"{b} missing" for b in F_BANNERS[k] if b not in t]
                if k == "f":
                    a["counters"] = T87.counters(t); a["resident"] = T81.resident_share(t)
        bad = [f"{x['arm']}: {'; '.join(x['bad'])}" for x in arms.values() if x["bad"]]
        d = None if bad else T7.K.paired(arms["f"], arms["z"])
        if bad or d is None:
            out(f"  {pfx}: INVALID or not banked -- {'; '.join(bad) or 'fewer than 30 requests joined'}"); d1.append(None); res.append(None); shares.append(None)
            continue
        m, c, rf = {k: arms[k]["summary"]["ttft_mean"] * 1e3 for k in arms}, arms["f"]["counters"], arms["f"]["resident"]
        out(f"  {pfx}: mean TTFT z {m['z']:,.0f} | f {m['f']:,.0f} ms; per request f - z {d[0]:+,.0f} [{d[1]:+,.0f}, {d[2]:+,.0f}] (n {d[3]})")
        out(f"    the timing choice at the full rate: weighed {c['pf_fit_checked']}, refused {c['pf_skip_no_fit']}, partial {c['pf_skip_partial']}, late "
            f"{c['pf_skip_late']}, no rate {c['pf_skip_no_rate']}; share preloaded {_r(c['share'])}; full rate {c['pf_full_mbps']} MB/s over "
            f"{c['pf_full_samples']}; wholly in CPU memory at admission {_r(rf)}")
        d1.append(d[0]); res.append(rf); shares.append(c["share"])
    return {"1": T7.verdict(d1, lambda d: d <= BAND, lambda d: d > BAND), "2": T87.resident_verdict(res)}, shares


def shared3(prefixes, root=None, out=print):
    ws, qs, shares = [], [], []
    for pfx in prefixes:
        rs = {k: T155.read_arm(f"{pfx}{k}_s8b4", root) for k in ("tz", "tv")}
        bad = []
        for k, r in rs.items():
            b = T155.problems("qz", r, require_fix=True)
            if r["banked"] and k == "tv":
                t = _text(f"{pfx}tv_s8b4", root)
                b += [f"{x} missing" for x in V_BANNERS if x not in t]
                r["counters"] = T86.counters(t)
            bad += [f"{pfx}{k}: {x}" for x in b]
        if bad:
            out(f"  {pfx}: INVALID or not banked -- {'; '.join(bad)}"); ws.append(None); qs.append(None); shares.append(None)
            continue
        (zon, zoff, n_on, n_off), (von, voff, _, _) = T155.phase_means(rs["tz"]), T155.phase_means(rs["tv"])
        out(f"  {pfx}: mean TTFT z {rs['tz']['mean']:,.0f} | v {rs['tv']['mean']:,.0f} ms; writer on z {zon:,.0f} | v {von:,.0f} (n {n_on}); "
            f"quiet z {zoff:,.0f} | v {voff:,.0f} (n {n_off}); co-tenant {rs['tv']['ct_on']} phase(s) {rs['tv']['ct_gb']:.0f} GB")
        out(f"    (1) writer on, v - z {von - zon:+,.0f} ms (bar +{BAND:.0f}); (2) quiet, v - z {voff - zoff:+,.0f} ms (bar -{BAND:.0f})")
        _v_line(rs["tv"]["counters"], out)
        ws.append(von - zon); qs.append(voff - zoff); shares.append(rs["tv"]["counters"]["share"])
    return {"1": T7.verdict(ws, lambda d: d <= BAND, lambda d: d > BAND), "2": T7.verdict(qs, lambda d: d < -BAND, lambda d: d >= -BAND)}, shares


def trace(prefixes, root=None, out=print):
    ds, shares = [], []
    for pfx in prefixes:
        arms = {k: T7.arm(pfx, k, "mc", root, "t") for k in ("z", "v")}
        for k, a in arms.items():
            if a["summary"] is not None:
                t = T7.K._text(a["arm"], root)
                a["bad"] += [f"{b} missing" for b in (V_BANNERS if k == "v" else V_BANNERS[:1]) if b not in t]
                if k == "v":
                    a["counters"] = T86.counters(t); a["pf"] = {c: EG._max_counter(t, c) or 0 for c in PF}
        bad = [f"{x['arm']}: {'; '.join(x['bad'])}" for x in arms.values() if x["bad"]]
        d = None if bad else T7.K.paired(arms["v"], arms["z"])
        if bad or d is None:
            out(f"  {pfx}: INVALID or not banked -- {'; '.join(bad) or 'fewer than 30 requests joined'}"); ds.append(None); shares.append(None)
            continue
        m = {k: arms[k]["summary"]["ttft_mean"] * 1e3 for k in arms}
        out(f"  {pfx}: mean TTFT z {m['z']:,.0f} | v {m['v']:,.0f} ms; per request v - z {d[0]:+,.0f} [{d[1]:+,.0f}, {d[2]:+,.0f}] (n {d[3]}); preload {arms['v']['pf']}")
        _v_line(arms["v"]["counters"], out)
        ds.append(d[0]); shares.append(arms["v"]["counters"]["share"])
    return {"1": T7.verdict(ds, lambda d: d <= BAND, lambda d: d > BAND), "2": T7.verdict(ds, lambda d: d < -BAND, lambda d: d >= -BAND)}, shares


def gated_share(arm, root=None):
    """The gated choice's share from a T197 / T198 log: the fit's (as T187 reads it) and the share started after the gate's refusals."""
    t = _text(arm, root)
    if not t:
        return None
    c, g = T87.counters(t), T93.gate_counters(t)
    w = c["pf_fit_checked"]
    if not w:
        return None
    return {"weighed": w, "fit": c["share"], "refused_by_gate": g["pf_skip_outcome"], "started": c["share"] - g["pf_skip_outcome"] / w}


def beside(name, root=None, out=print):
    if name not in GATED:
        return
    a, b, fmt = GATED[name]
    for p in (a, b):
        s = gated_share(fmt.format(p), root)
        out(f"  beside (no run), the gated choice in {fmt.format(p)}: " + ("no log" if s is None else
            f"weighed {s['weighed']}, the fit's share {_r(s['fit'])}, the gate refused {s['refused_by_gate']}, started {_r(s['started'])}"))


READERS = {"qwen": qwen, "shared3": shared3, "trace": trace}


def cell(name, prefixes, root=None, out=print):
    out(f"\n######## T207, cell {name}: {', '.join(prefixes)}")
    v, shares = READERS[name](prefixes, root, out)
    beside(name, root, out)
    out(f"T207 {name}: " + ", ".join(f"({k}) {x}" for k, x in v.items()) + f"; share preloaded {[_r(s) for s in shares]}")
    return v


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("prefixes", nargs="*")
    ap.add_argument("--cell", choices=sorted(CELLS))
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--root", default=None)
    a = ap.parse_args(argv)
    print("T207 REGISTERED " + REGISTRATION.splitlines()[0])
    if a.cell and not a.all:
        cell(a.cell, a.prefixes or CELLS[a.cell], a.root)
        return 0
    for c, p in CELLS.items():
        cell(c, p, a.root)
    return 0


if __name__ == "__main__":
    sys.exit(main())
