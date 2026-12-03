#!/usr/bin/env python3
"""T192 -- the probe priced from the LAST disk read, on Llama-2 with another job writing to the same SSD: T191's design, never-load
against the rule + the probe priced from the rate of the worker's last disk read (RLKV_SCHED_PROBE_DUTY=100, RLKV_SCHED_PROBE_MAX_S=300,
RLKV_SCHED_PROBE_LAST=1), judged by T191's two bars, stated before the run.

    tools/t192_analysis.py lm_a2 lm_b2

REGISTERED 2026-10-24, before any arm ran (docs/notes/t192_probe_last_2026-10-24.md).

  Per session, two arms (scripts/t192_probe_last.sh): never-load (ln) and the rule + the probe priced from the last read (lz); the
  busy load, 1,000 requests, the page cache evicted, the co-tenant writer at full speed on completions 250-499 and 750-999,
  RLKV_FUSED_COPY_FIX=1 in both. T191 (10-24) priced the interval from the held disk rate, an EMA that one slow probe moves by a tenth:
  the interval sat at its 15 s floor until request ~380 and never reached the 300 s cap, 68-73 probes a run, the loss halved from
  T184's but past +500 ms. Priced from the last read, one slow probe (128 MB at 39 MB/s) spaces the next to the 300 s cap.
  The loss in a half = the rule's mean TTFT minus never-load's over that half (by completion index, T155b's phases), ms.
  (1) "The probe's price is gone": CONFIRMS if (writer-on loss) <= (quiet loss) + 300 ms in both sessions; REFUTES if > in both;
      INCONCLUSIVE otherwise. T191 read 1,363 against 329 (w0) and 1,515 against 223 (x0): REFUTES there.
  (2) "The rule sits next to never-load": CONFIRMS if d = the rule - never-load, per request joined by id over the whole arm,
      <= +500 ms in both sessions; REFUTES if > +500 in both; INCONCLUSIVE otherwise. T191: +846 / +869.
  Reported, not judged: the probes per arm (T191: 73 / 68) and the pricings that used the last read; the rule's decisions per phase;
  the rule's requests by decision class in the writer's halves; the writer's bytes; the device's reads.
  Expectation, stated before the run: (1) CONFIRMS and (2) CONFIRMS -- the probes under the writer fall from about 30 a run to about
  four (one per writer phase, then one 300 s later), and the writer-on loss to about the quiet one. A surprise would be the loss
  staying with few probes: then the blocking read of the CPU parts, not the probe, is the cost, and the rule must not load them
  under a writer either.
  VALID per arm: T167's checks (>= 900 answers, the fix's banner, never-load at 8,192) AND T155b's (the writer ran in both of its
  phases, the device served the loads); the rule arm must carry the priced-probe banner AND the last-read banner.
"""
import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import t155_analysis as T5  # noqa: E402  (read_arm, the phases, the writer, T155b's validity)
import analyze_rule_on_fixed_copy as K  # noqa: E402  (paired: the per-request difference with its interval)
import analyze_rule_llama3_busy_overloaded as T7  # noqa: E402  (verdict)
import t191_analysis as T1  # noqa: E402  (by_class; T191's design, read the same way)

REGISTRATION = __doc__.split("REGISTERED", 1)[1].strip()
STATE = "s8b4"
LETTER = "l"
ARMS = (("ln", "never-load"), ("lz", "the rule + last-read probe"))
BAND_HALF = 300.0      # bar (1): the writer-on loss may exceed the quiet loss by this much
BAND_D = 500.0         # bar (2): the whole-arm d against never-load
T191 = {"w0": (1363, 329, 846), "x0": (1515, 223, 869)}   # writer-on loss, quiet loss, whole-arm d, ms (results/notes/t191_result_2026-10-24.md)
T184 = T1.T184


def last_banner(arm, root=None):
    """The rule arm must have printed both banners: the priced probe (T191) and the pricing from the last read (T192)."""
    p = os.path.join(root or ".", "logs", f"serve_lmcache_{arm}.log")
    try:
        with open(p, errors="replace") as fh:
            text = fh.read()
    except OSError:
        return False
    return "SCHED PROBE PRICED duty" in text and "SCHED PROBE PRICED FROM THE LAST READ" in text


def probe_counters(arm, root=None):
    """(probes, pricings from the last read, the last interval s) -- the largest value each counter reached in the serve log."""
    p = os.path.join(root or ".", "logs", f"serve_lmcache_{arm}.log")
    best = {"sched_probe": 0, "sched_probe_last": 0, "sched_probe_iv_s": 0}
    try:
        with open(p, errors="replace") as fh:
            for line in fh:
                if "RLKV-SCHED " not in line:
                    continue
                for k in best:
                    i = line.find(f" {k}=")
                    if i >= 0:
                        v = line[i + len(k) + 2:].split(" ", 1)[0].strip()
                        if v.isdigit():
                            best[k] = max(best[k], int(v))
    except OSError:
        pass
    return best["sched_probe"], best["sched_probe_last"], best["sched_probe_iv_s"]


def session(prefix, root=None, out=print):
    rs = {k: T5.read_arm(f"{prefix}{k}_{STATE}", root) for k, _ in ARMS}
    bad = {k: T5.problems("q" + k[1:], rs[k], require_fix=True) for k, _ in ARMS}
    if rs["lz"]["banked"] and not last_banner(f"{prefix}lz_{STATE}", root):
        bad["lz"] = bad["lz"] + ["the priced-probe or the last-read banner is absent"]
    out(f"\n== {prefix}")
    for k, name in ARMS:
        r = rs[k]
        if not r["banked"]:
            out(f"  {prefix}{k}_{STATE}  {name}: not banked"); continue
        on, off, n_on, n_off = T5.phase_means(r)
        extra = ""
        if k == "lz":
            npr, nlast, iv = probe_counters(f"{prefix}lz_{STATE}", root)
            extra = f" | probes {r['probes']} (stats {npr}), priced from the last read {nlast} time(s), the last interval {iv} s"
        out(f"  {prefix}{k}_{STATE}  {name:26s} mean {r['mean']:>9,.0f} ms | writer on {on or 0:>9,.0f} (n {n_on}) | quiet {off or 0:>9,.0f} "
            f"(n {n_off}) | device read {r['dev_gb'] or 0:.1f} GB | co-tenant {r['ct_on']} phase(s) {r['ct_gb']:.0f} GB"
            + extra + (f" | INVALID: {'; '.join(bad[k])}" if bad[k] else ""))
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
    cls_on = T1.by_class(z, True)
    out("  writer on, the rule's requests by class: " + " | ".join(f"{c}: {m:,.0f} ms (n {k})" for c, (m, k) in cls_on.items())
        + f"; never-load {on_n:,.0f}")
    out(f"  loss, writer on {loss_on:+,.0f} ms | quiet {loss_off:+,.0f} ms (bar 1: writer-on loss <= quiet loss + {BAND_HALF:.0f})")
    out(f"  d = the rule - never-load {d[0]:+,.0f} [{d[1]:+,.0f}, {d[2]:+,.0f}] ms (per request, n {d[3]}; bar 2: <= +{BAND_D:.0f})")
    return dict(loss_on=loss_on, loss_off=loss_off, d=d, probes=z["probes"], dec=dp)


def report(prefixes, root=None, out=print):
    out(f"T192 REGISTRATION: {REGISTRATION.splitlines()[0]}")
    b1, b2 = [], []
    for p in prefixes:
        s = session(p, root, out)
        if s is None:
            b1.append(None); b2.append(None); continue
        b1.append(s["loss_on"] - s["loss_off"]); b2.append(s["d"][0])
    out(f"\nVERDICT (1, Llama-2, the probe priced from the last read) the probe's price is gone: "
        f"{T7.verdict(b1, lambda x: x <= BAND_HALF, lambda x: x > BAND_HALF)}")
    out(f"VERDICT (2, Llama-2, the probe priced from the last read) the rule sits next to never-load: "
        f"{T7.verdict(b2, lambda x: x <= BAND_D, lambda x: x > BAND_D)}")
    out("T191, the same design priced from the held average: " + "; ".join(f"{k} writer-on loss {a:+,} / quiet {b:+,} / d {c:+,}" for k, (a, b, c) in T191.items()) + " ms")
    out("T184, the fixed 15 s interval: " + "; ".join(f"{k} writer-on loss {a:+,} / quiet {b:+,} / d {c:+,}" for k, (a, b, c) in T184.items()) + " ms")
    return b1, b2


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("prefixes", nargs="+")
    ap.add_argument("--root", default=None)
    a = ap.parse_args(argv)
    report(a.prefixes, a.root)


if __name__ == "__main__":
    main()
