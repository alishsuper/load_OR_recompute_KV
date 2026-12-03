#!/usr/bin/env python3
"""T197 -- the wait used on a shared drive: the rule alone, + the plain preload, + the gated timing choice, Llama-3 (T178's design).

    tools/t197_analysis.py lm_i4 lm_j4

REGISTERED 2026-10-26, before any arm ran (docs/notes/t197_shared_preload_2026-10-26.md).

  Per session, three arms (scripts/t197_shared_preload.sh = T195's runner but the named lines), each the rule + its one-chunk probe:
  z the rule alone, p + the plain preload at arrival (T185's), o + the gated timing choice (T193's); Llama-3-8B TP=2, the busy load,
  1,000 requests, hiloc4800T3L, the page cache evicted, the co-tenant writer at full speed on completions 250-499 and 750-999, our
  copy in every arm; T195's read fix in every rule arm when T195 CONFIRMED its bars 1 and 2 (the launcher's word, in its log). Sessions
  i4 (forward) and j4 (reverse). Means of TTFT per phase, ms ("writer on" = completions 250-499 + 750-999, "quiet" = the rest).
  (1) "The choice does not preload into a saturated drive": CONFIRMS if (o - z) with the writer on <= +300 ms in both sessions;
      REFUTES if > +300 in both; INCONCLUSIVE otherwise.
  (2) "... and preloads on the quiet drive": CONFIRMS if (o - z) on the quiet drive < -300 ms in both sessions; REFUTES if >= -300 in
      both; INCONCLUSIVE otherwise.
  Reported beside, never judged: (p - z) per phase (the plain preload, which never says no), the whole-run means, the timing choice's
  share preloaded and its gate, the preload's counters. VALID per arm: T155b's conditions (the writer's two phases, >= 50 GB) and the
  copy fix's banner; the rule and probe banners in every arm; the preload's banner in p and o, the outcome gate's in o.
"""
import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import effect_gate as EG  # noqa: E402  (_max_counter)
import t155_analysis as T155  # noqa: E402  (read_arm, problems, phase_means)
import analyze_timing_choice_full_rate as T87  # noqa: E402  (the fit's counters)
import analyze_outcome_gate as T93  # noqa: E402  (the gate's counters)

REGISTRATION = __doc__.split("REGISTERED", 1)[1].strip()
ARMS = (("tz", "the rule alone"), ("tp", "+ the plain preload"), ("to", "+ the gated timing choice"))
BAND = 300.0
EXTRA = {"tp": ("PREFETCH AT ARRIVAL ACTIVE",), "to": ("PREFETCH AT ARRIVAL ACTIVE", "PREFETCH OUTCOME GATE ACTIVE")}
PF = ("pf_sent", "pf_promoted_keys", "pf_admit_cpu_only", "pf_no_room")


def verdict(ds, ok, bad):
    ds = list(ds)
    if len(ds) < 2 or any(d is None for d in ds):
        return "PENDING"
    if all(ok(d) for d in ds):
        return "CONFIRMS"
    if all(bad(d) for d in ds):
        return "REFUTES"
    return "INCONCLUSIVE"


def _serve(arm, root=None):
    p = os.path.join(root or os.getcwd(), "logs", f"serve_lmcache_{arm}.log")
    return open(p, errors="replace").read() if os.path.exists(p) else ""


def session(prefix, root=None, out=print):
    rs = {k: T155.read_arm(f"{prefix}{k}_s8b4", root) for k, _ in ARMS}
    bad = {}
    for k, _ in ARMS:
        b = T155.problems("qz", rs[k], require_fix=True)
        if rs[k]["banked"]:
            text = _serve(f"{prefix}{k}_s8b4", root)
            b += [f"{x} missing" for x in EXTRA.get(k, ()) if x not in text]
            if k in ("tp", "to"):
                rs[k]["pf"] = {c: EG._max_counter(text, c) or 0 for c in PF}
            if k == "to":
                rs[k]["counters"] = T87.counters(text); rs[k]["gate"] = T93.gate_counters(text)
        bad[k] = b
    valid = not any(bad.values())
    out(f"\n== {prefix}: {'VALID' if valid else 'INVALID'}")
    for k, name in ARMS:
        r = rs[k]
        if not r["banked"]:
            out(f"  {prefix}{k}_s8b4  {name}: not banked"); continue
        on, off, n_on, n_off = T155.phase_means(r)
        out(f"  {prefix}{k}_s8b4  {name:26s} mean {r['mean']:>8,.0f} ms | writer on {on or 0:>8,.0f} (n {n_on}) | quiet {off or 0:>8,.0f} (n {n_off}) | "
            f"device read {r['dev_gb'] or 0:.1f} GB | co-tenant {r['ct_on']} phase(s) {r['ct_gb']:.0f} GB" + (f" | INVALID: {'; '.join(bad[k])}" if bad[k] else ""))
    if not valid:
        return None, None
    (zon, zoff, _, _), (pon, poff, _, _), (oon, ooff, _, _) = (T155.phase_means(rs[k]) for k, _ in ARMS)
    w, q = oon - zon, ooff - zoff
    out(f"  (1) writer on, o - z: {w:+,.0f} ms (bar +{BAND:.0f}); (2) quiet, o - z: {q:+,.0f} ms (bar -{BAND:.0f})")
    out(f"  beside: the plain preload p - z, writer on {pon - zon:+,.0f} ms, quiet {poff - zoff:+,.0f} ms; preload counters p {rs['tp']['pf']}, o {rs['to']['pf']}")
    c, g = rs["to"]["counters"], rs["to"]["gate"]
    out(f"  the timing choice: share preloaded {c['share'] if c['share'] is None else round(c['share'], 2)} of {c['pf_fit_checked']} weighed; "
        f"the gate refused {g['pf_skip_outcome']}, done at admission {g['pf_outcome_done']} / {g['pf_outcome_done'] + g['pf_outcome_late']}")
    return w, q


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("prefixes", nargs="+")
    ap.add_argument("--root", default=None)
    a = ap.parse_args(argv)
    print("T197 REGISTERED " + REGISTRATION.splitlines()[0])
    res = [session(p, a.root) for p in a.prefixes]
    print(f"\nVERDICT (1) the choice does not preload into a saturated drive (writer on, o - z <= +{BAND:.0f} in both): "
          f"{verdict([r[0] for r in res], lambda d: d <= BAND, lambda d: d > BAND)}")
    print(f"VERDICT (2) ... and preloads on the quiet drive (quiet, o - z < -{BAND:.0f} in both): "
          f"{verdict([r[1] for r in res], lambda d: d < -BAND, lambda d: d >= -BAND)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
