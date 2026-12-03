#!/usr/bin/env python3
"""T191 -- the probe priced, on Llama-2 with another job writing to the same SSD: T184's design, never-load against the rule + the
priced probe (RLKV_SCHED_PROBE_DUTY=100, RLKV_SCHED_PROBE_MAX_S=300), judged by two bars stated before the run.

    tools/t191_analysis.py lm_w0 lm_x0

REGISTERED 2026-10-22, before any arm ran (docs/notes/t191_probe_priced_2026-10-22.md).

  Per session, two arms (scripts/t191_probe_priced.sh): never-load (ln) and the rule + the priced probe (lz); the busy load,
  1,000 requests, the page cache evicted, the co-tenant writer at full speed on completions 250-499 and 750-999,
  RLKV_FUSED_COPY_FIX=1 in both. T184 (10-22) found the rule 1.5 s a request behind never-load on this design, the loss in the
  writer's halves (2.6-2.8 s against 0.3-0.4 s in the quiet halves) and in the probes: 128 MB a chunk on a drive serving 39 MB/s,
  LMCache's blocking read holding the engine. The pricing spaces the probes out where a chunk is expensive.
  The loss in a half = the rule's mean TTFT minus never-load's over that half (by completion index, T155b's phases), ms.
  (1) "The probe's price is gone": CONFIRMS if (writer-on loss) <= (quiet loss) + 300 ms in both sessions; REFUTES if > in both;
      INCONCLUSIVE otherwise. T184 read 2,767 against 396 (a0) and 2,557 against 264 (b0): REFUTES there.
  (2) "The rule sits next to never-load": CONFIRMS if d = the rule - never-load, per request joined by id over the whole arm,
      <= +500 ms in both sessions; REFUTES if > +500 in both; INCONCLUSIVE otherwise. T184: +1,582 / +1,411. 500 ms, not T184's
      300: the quiet halves' 0.3-0.4 s (the rule's own CPU-part loads and probes on a quiet drive) stay, and they are its choices.
  Reported, not judged: the probes per arm (T184: 95 / 90) and the probes the pricing withheld; the rule's decisions per phase;
  the rule's requests by decision class in the writer's halves; the writer's bytes; the device's reads.
  Expectation, stated before the run: (1) CONFIRMS (the probes fall to about one per five minutes under the writer); (2) CONFIRMS.
  A surprise would be the loss staying with few probes (then the blocking read of the CPU parts, not the probe, is the cost).
  VALID per arm: T167's checks (>= 900 answers, the fix's banner, never-load at 8,192) AND T155b's (the writer ran in both of its
  phases, the device served the loads); the rule arm must carry the priced-probe banner.
"""
import argparse
import os
import statistics as st
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import t155_analysis as T5  # noqa: E402  (read_arm, the phases, the writer, T155b's validity)
import analyze_rule_on_fixed_copy as K  # noqa: E402  (paired: the per-request difference with its interval)
import analyze_rule_llama3_busy_overloaded as T7  # noqa: E402  (verdict)

REGISTRATION = __doc__.split("REGISTERED", 1)[1].strip()
STATE = "s8b4"
LETTER = "l"
ARMS = (("ln", "never-load"), ("lz", "the rule + priced probe"))
BAND_HALF = 300.0      # bar (1): the writer-on loss may exceed the quiet loss by this much
BAND_D = 500.0         # bar (2): the whole-arm d against never-load
T184 = {"a0": (2767, 396, 1582), "b0": (2557, 264, 1411)}   # writer-on loss, quiet loss, whole-arm d, ms (results/notes/t184_result_2026-10-22.md)


def priced_banner(arm, root=None):
    """The rule arm must have printed the priced-probe banner (RLKV: SCHED PROBE PRICED)."""
    p = os.path.join(root or ".", "logs", f"serve_lmcache_{arm}.log")
    try:
        with open(p, errors="replace") as fh:
            return "SCHED PROBE PRICED" in fh.read()
    except OSError:
        return False


def by_class(z, want_on):
    """The rule's requests by decision class in one phase: {cls: (mean ms, n)}."""
    idx = {rid: i for i, (rid, _) in enumerate(z["feed"])}
    tz = dict(z["feed"]); by = {}
    for rid, cls in z["dec"].items():
        if rid in idx and T5.writer_on(idx[rid]) == want_on:
            by.setdefault(cls, []).append(tz[rid])
    return {c: (st.mean(v), len(v)) for c, v in sorted(by.items())}


def session(prefix, root=None, out=print):
    rs = {k: T5.read_arm(f"{prefix}{k}_{STATE}", root) for k, _ in ARMS}
    bad = {k: T5.problems("q" + k[1:], rs[k], require_fix=True) for k, _ in ARMS}
    if rs["lz"]["banked"] and not priced_banner(f"{prefix}lz_{STATE}", root):
        bad["lz"] = bad["lz"] + ["the priced-probe banner is absent"]
    out(f"\n== {prefix}")
    for k, name in ARMS:
        r = rs[k]
        if not r["banked"]:
            out(f"  {prefix}{k}_{STATE}  {name}: not banked"); continue
        on, off, n_on, n_off = T5.phase_means(r)
        out(f"  {prefix}{k}_{STATE}  {name:24s} mean {r['mean']:>9,.0f} ms | writer on {on or 0:>9,.0f} (n {n_on}) | quiet {off or 0:>9,.0f} "
            f"(n {n_off}) | device read {r['dev_gb'] or 0:.1f} GB | co-tenant {r['ct_on']} phase(s) {r['ct_gb']:.0f} GB"
            + (f" | probes {r['probes']}" if k == "lz" else "") + (f" | INVALID: {'; '.join(bad[k])}" if bad[k] else ""))
    if not all(rs[k]["banked"] for k, _ in ARMS) or any(bad.values()):
        return None
    n, z = rs["ln"], rs["lz"]
    on_n, off_n, _, _ = T5.phase_means(n); on_z, off_z, _, _ = T5.phase_means(z)
    loss_on, loss_off = on_z - on_n, off_z - off_n
    fn = {rid: t / 1e3 for rid, t in n["feed"]}; fz = {rid: t / 1e3 for rid, t in z["feed"]}   # K.paired reads seconds
    d = K.paired({"feed": fz}, {"feed": fn})
    if d is None:
        out("  fewer than 30 requests joined"); return None
    dp = T5.decisions_by_phase(z)
    out(f"  the rule's decisions, writer on: {dp['on']} | quiet: {dp['off']}")
    cls_on = by_class(z, True)
    out("  writer on, the rule's requests by class: " + " | ".join(f"{c}: {m:,.0f} ms (n {k})" for c, (m, k) in cls_on.items())
        + f"; never-load {on_n:,.0f}")
    out(f"  loss, writer on {loss_on:+,.0f} ms | quiet {loss_off:+,.0f} ms (bar 1: writer-on loss <= quiet loss + {BAND_HALF:.0f})")
    out(f"  d = the rule - never-load {d[0]:+,.0f} [{d[1]:+,.0f}, {d[2]:+,.0f}] ms (per request, n {d[3]}; bar 2: <= +{BAND_D:.0f})")
    return dict(loss_on=loss_on, loss_off=loss_off, d=d, probes=z["probes"], dec=dp)


def report(prefixes, root=None, out=print):
    out(f"T191 REGISTRATION: {REGISTRATION.splitlines()[0]}")
    b1, b2 = [], []
    for p in prefixes:
        s = session(p, root, out)
        if s is None:
            b1.append(None); b2.append(None); continue
        b1.append(s["loss_on"] - s["loss_off"]); b2.append(s["d"][0])
    out(f"\nVERDICT (1, Llama-2, the probe priced) the probe's price is gone: {T7.verdict(b1, lambda x: x <= BAND_HALF, lambda x: x > BAND_HALF)}")
    out(f"VERDICT (2, Llama-2, the probe priced) the rule sits next to never-load: {T7.verdict(b2, lambda x: x <= BAND_D, lambda x: x > BAND_D)}")
    out("T184, the same design with the fixed 15 s interval: " + "; ".join(f"{k} writer-on loss {a:+,} / quiet {b:+,} / d {c:+,}" for k, (a, b, c) in T184.items()) + " ms")
    return b1, b2


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("prefixes", nargs="+")
    ap.add_argument("--root", default=None)
    a = ap.parse_args(argv)
    report(a.prefixes, a.root)


if __name__ == "__main__":
    main()
