#!/usr/bin/env python3
"""T202 -- the outcome gate that forgets faster: the window of started preloads it reads, 20 -> 8, on the two cells where the gate
matters -- Llama-3 with another job writing to the SSD (where T197's gate re-opened late) and Llama-2 at the busy load (where T193's gate
holds the timing choice's loss).

    tools/t202_analysis.py --all                       # both cells, the registered prefixes, every bar
    tools/t202_analysis.py --cell shared3 lm_j6        # one cell (a runner's own reading at its session's end)

REGISTERED 2026-10-26, before any arm ran (docs/notes/t202_fast_gate_2026-10-26.md).

  One change against T197 / T193: RLKV_PREFETCH_OUTCOME_N=8 (was 20; the target 0.8 and the exploration slot, one request in eight,
  unchanged), so re-opening needs 7 of the last 8 started preloads done. Two cells, two arms each, two sessions:
    shared3  Llama-3, T197's design (another job writing at full speed on completions 250-499 and 750-999): the rule alone (tz) and
             the rule + the gated timing choice, window 8 (tg). Sessions j6 (forward) / k6 (reverse).
    busyl    Llama-2 at the busy load, T193's design: the rule (lz) and the rule + the gated timing choice, window 8 (lg). Sessions
             m6 (forward) / n6 (reverse).
  Means of TTFT per phase for shared3 (T155b's phases); per request joined by id for busyl. ms.
  (1) "No cost while the job writes" (shared3): writer on, g - z <= +300 in both sessions -> CONFIRMS; > +300 in both -> REFUTES.
  (2) "The quiet-drive gain, both runs" (shared3): quiet, g - z < -300 in both -> CONFIRMS; >= -300 in both -> REFUTES. (T197 with the
      window of 20: -998 / -83, INCONCLUSIVE.)
  (3) "The protection kept" (busyl): g - z per request <= +300 in both -> CONFIRMS; > +300 in both -> REFUTES. (T193 with 20: -51 / +302.)
  Each otherwise INCONCLUSIVE. Overall ("the faster gate keeps the gain and the protection"): CONFIRMS if (1), (2) and (3) all CONFIRM;
  REFUTES if (2) or (3) REFUTES; INCONCLUSIVE otherwise.
  Reported beside, never judged: the gate's refusals and explorations, the done share at admission, T197's and T193's readings.
  VALID per arm: shared3 T155b's conditions and the copy fix's banner (as T197); busyl T167's checks (as T193); the rule's banner; for
  the g arms the preload's, the levers', the full-rate, the whole-hit banners and the gate's banner with window=8.
"""
import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import effect_gate as EG  # noqa: E402  (_max_counter)
import t155_analysis as T155  # noqa: E402  (read_arm, problems, phase_means)
import analyze_rule_llama3_busy_overloaded as T7  # noqa: E402  (arm, paired, verdict)
import analyze_timing_choice_full_rate as T87  # noqa: E402  (the fit's counters)
import analyze_outcome_gate as T93  # noqa: E402  (the gate's counters)

REGISTRATION = __doc__.split("REGISTERED", 1)[1].strip()
BAND = 300.0
CELLS = {"shared3": ("lm_j6", "lm_k6"), "busyl": ("lm_m6", "lm_n6")}
GATE8 = "PREFETCH OUTCOME GATE ACTIVE target=0.80 window=8 explore=1/8"
G_BANNERS = ("SCHED RULE ACTIVE", "PREFETCH AT ARRIVAL ACTIVE", "PREFETCH LEVERS ACTIVE", "PREFETCH FULL RATE ACTIVE", "PREFETCH WHOLE HIT ACTIVE", GATE8)
T197_O_MINUS_Z = {"writer on": (-5, -46), "quiet": (-998, -83)}      # results/notes/t197_result_2026-10-26.md
T193_O_MINUS_Z = (-51, 302)                                          # results/notes/t193_result_2026-10-25.md


def _serve(arm, root=None):
    p = os.path.join(root or os.getcwd(), "logs", f"serve_lmcache_{arm}.log")
    return open(p, errors="replace").read() if os.path.exists(p) else ""


def _gate_line(text):
    g, c = T93.gate_counters(text), T87.counters(text)
    share = "" if g["done_share"] is None else f" ({g['done_share']:.2f})"
    return (f"the gate refused {g['pf_skip_outcome']}, explored {g['pf_outcome_explore']}; started preloads done at admission "
            f"{g['pf_outcome_done']} / {g['pf_outcome_done'] + g['pf_outcome_late']}{share}; the fit weighed {c['pf_fit_checked']}")


def shared3_session(prefix, root=None, out=print):
    """(writer on g - z, quiet g - z) in ms, or (None, None) when the session is not banked or not valid."""
    rs = {k: T155.read_arm(f"{prefix}{k}_s8b4", root) for k in ("tz", "tg")}
    bad = {}
    for k in ("tz", "tg"):
        b = T155.problems("qz", rs[k], require_fix=True)
        if rs[k]["banked"]:
            text = _serve(f"{prefix}{k}_s8b4", root)
            b += [f"{x} missing" for x in (G_BANNERS if k == "tg" else ("SCHED RULE ACTIVE",)) if x not in text]
            rs[k]["text"] = text
        bad[k] = b
    valid = all(rs[k]["banked"] for k in rs) and not any(bad.values())
    out(f"\n== {prefix} (shared3): {'VALID' if valid else 'INVALID or not banked'}")
    for k, name in (("tz", "the rule alone"), ("tg", "+ the gated choice, window 8")):
        r = rs[k]
        if not r["banked"]:
            out(f"  {prefix}{k}_s8b4  {name}: not banked"); continue
        on, off, n_on, n_off = T155.phase_means(r)
        out(f"  {prefix}{k}_s8b4  {name:30s} mean {r['mean']:>8,.0f} ms | writer on {on or 0:>8,.0f} (n {n_on}) | quiet {off or 0:>8,.0f} (n {n_off}) | "
            f"device read {r['dev_gb'] or 0:.1f} GB | co-tenant {r['ct_on']} phase(s) {r['ct_gb']:.0f} GB" + (f" | INVALID: {'; '.join(bad[k])}" if bad[k] else ""))
    if not valid:
        return None, None
    (zon, zoff, _, _), (gon, goff, _, _) = T155.phase_means(rs["tz"]), T155.phase_means(rs["tg"])
    w, q = gon - zon, goff - zoff
    out(f"  (1) writer on, g - z: {w:+,.0f} ms (bar +{BAND:.0f}); (2) quiet, g - z: {q:+,.0f} ms (bar -{BAND:.0f})")
    out(f"  beside: {_gate_line(rs['tg']['text'])}")
    return w, q


def busyl_session(prefix, root=None, out=print):
    """g - z per request joined by id, ms, or None."""
    arms = {k: T7.arm(prefix, k, "s8b4", root, "l") for k in ("z", "g")}
    for k, a in arms.items():
        if a["summary"] is None:
            continue
        t = T7.K._text(a["arm"], root)
        a["bad"] += [f"{b} missing" for b in (G_BANNERS if k == "g" else ("SCHED RULE ACTIVE",)) if b not in t]
        a["text"] = t
    bad = [f"{x['arm']}: {'; '.join(x['bad'])}" for x in arms.values() if x["bad"]]
    if any(a["summary"] is None for a in arms.values()) or bad:
        out(f"\n== {prefix} (busyl): INVALID or not banked -- {'; '.join(bad) or 'not banked'}")
        return None
    d = T7.K.paired(arms["g"], arms["z"])
    if d is None:
        out(f"\n== {prefix} (busyl): INVALID -- fewer than 30 requests joined"); return None
    m = {k: arms[k]["summary"]["ttft_mean"] * 1e3 for k in arms}
    out(f"\n== {prefix} (busyl): VALID")
    out(f"  mean TTFT z {m['z']:,.0f} | g {m['g']:,.0f} ms; per request g - z {d[0]:+,.0f} [{d[1]:+,.0f}, {d[2]:+,.0f}] (n {d[3]})")
    out(f"  beside: {_gate_line(arms['g']['text'])}")
    return d[0]


def overall(v1, v2, v3):
    if "REFUTES" in (v2, v3):
        return "REFUTES"
    if (v1, v2, v3) == ("CONFIRMS",) * 3:
        return "CONFIRMS"
    if "PENDING" in (v1, v2, v3):
        return "PENDING"
    return "INCONCLUSIVE"


def report(cells, root=None, out=print):
    out("T202 REGISTERED " + REGISTRATION.splitlines()[0])
    v = {}
    if "shared3" in cells:
        res = [shared3_session(p, root, out) for p in cells["shared3"]]
        v["1"] = T7.verdict([r[0] for r in res], lambda d: d <= BAND, lambda d: d > BAND)
        v["2"] = T7.verdict([r[1] for r in res], lambda d: d < -BAND, lambda d: d >= -BAND)
        out(f"VERDICT (1) no cost while the job writes (shared3, writer on, g - z <= +{BAND:.0f} in both): {v['1']}")
        out(f"VERDICT (2) the quiet-drive gain, both runs (shared3, quiet, g - z < -{BAND:.0f} in both): {v['2']}")
        out("  T197, the window of 20: o - z " + "; ".join(f"{k} {a:+,} / {b:+,} ms" for k, (a, b) in T197_O_MINUS_Z.items()))
    if "busyl" in cells:
        ds = [busyl_session(p, root, out) for p in cells["busyl"]]
        v["3"] = T7.verdict(ds, lambda d: d <= BAND, lambda d: d > BAND)
        out(f"VERDICT (3) the protection kept (busyl, Llama-2, g - z <= +{BAND:.0f} in both): {v['3']}")
        out(f"  T193, the window of 20: o - z {T193_O_MINUS_Z[0]:+,} / {T193_O_MINUS_Z[1]:+,} ms")
    return v


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("prefixes", nargs="*")
    ap.add_argument("--cell", choices=sorted(CELLS))
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--root", default=None)
    a = ap.parse_args(argv)
    if a.cell and not a.all:
        report({a.cell: tuple(a.prefixes) or CELLS[a.cell]}, a.root)
        return 0
    v = report(CELLS, a.root)
    print(f"\nVERDICT (the faster gate keeps the gain and the protection): {overall(v['1'], v['2'], v['3'])}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
