#!/usr/bin/env python3
"""T206 -- the probe keyed on the drive's own counters: every fix and the probe, on Llama-3 and on Llama-2 beside another job writing.

    tools/t206_analysis.py --all                      # both cells, the registered prefixes, the overall verdict
    tools/t206_analysis.py --cell shared3 lm_z6       # one cell (a runner's own reading at its session's end)

REGISTERED 2026-10-30, before any arm ran (docs/notes/t206_dev_probe_2026-10-30.md).

  The rule arm's one setting on both cells: RLKV_SCHED_CPU_BEYOND_GPU=1 RLKV_SCHED_READ_AFFINE=1 RLKV_SCHED_PROBE_S=15
  RLKV_SCHED_READ_SLOPE=1 RLKV_SCHED_READ_AFFINE_N=24 RLKV_SCHED_DEVICE=<the tier device>: the probe keyed on /proc/diskstats'
  utilization (no probe while the device is busy, one at once when it goes quiet after the rule's last disk sample, the flat 15 s
  otherwise); the priced interval (T191 / T192) retired. Two cells, each its base design's runner, arms and bars, two sessions:
    shared3  Llama-3 with another job writing (T195's / T178's design; z6 / b7): never-load, LMCache as shipped, the rule
    sharedl  Llama-2 with another job writing (T192's design; c7 / d7): never-load, the rule
  Judged by the base design's own registered bars, unchanged:
    shared3 T195's (1) quiet half: the rule - always-load <= +300 ms in both (T195 +432 / +473; T205 +1,006 / +1,008); (2) writer on:
            the rule - never-load <= +300 ms in both (T195 +81 / +112; T205 -297 / -313); (3) T178's d < -300 ms in both.
    sharedl T192's (1) the writer-on loss <= the quiet loss + 300 ms in both (T192 CONFIRMS); (2) d = the rule - never-load <= +500 ms
            in both (T192 0.16 s).
  "The device-keyed probe closes the quiet half and keeps the rest" (overall): CONFIRMS if shared3 (1), (2), (3) and sharedl (1), (2)
  all CONFIRM; REFUTES if any REFUTES; INCONCLUSIVE otherwise. Slide 14's Llama-3 block takes T206's numbers only if shared3 (1)
  CONFIRMS; otherwise T195's stay and T206 is a line in the note (as T200, T203 and T205 were).
  Reported beside, never judged: the recovery after the first writer phase (the first whole load after the stop, as the recovery replay
  read it) and the sampler's counters (samples, busy samples, transitions, probes withheld while busy, probes sent on the device going
  quiet) from the rule arm's log.
"""
import argparse
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import analyze_rule_llama3_busy_overloaded as T7  # noqa: E402  (verdict)
import t192_analysis as T192  # noqa: E402
import t195_analysis as T195  # noqa: E402
import t205_recovery_replay as RR  # noqa: E402

REGISTRATION = __doc__.split("REGISTERED", 1)[1].strip()
BAND = 300.0
CELLS = {"shared3": ("lm_z6", "lm_b7"), "sharedl": ("lm_c7", "lm_d7")}
RULE_ARM = {"shared3": "{}tz_s8b4", "sharedl": "{}lz_s8b4"}
PRIMARY = {"shared3": ("1", "2", "3"), "sharedl": ("1", "2")}


def counters(arm, root=None):
    """The rule arm's sampler and probe counters (the largest value of each: they only grow, and other processes print their own zeros
    after the deciding one's -- 10-31, z6's first reading said 0 samples beside 129 RLKV-DEV lines) and its recovery after the first
    writer phase; None when absent."""
    sp = os.path.join(root or os.getcwd(), "logs", f"serve_lmcache_{arm}.log")
    cp = os.path.join(root or os.getcwd(), "logs", f"cotenant_{arm}.log")
    if not os.path.exists(sp):
        return None
    text = open(sp, errors="replace").read()
    last = {}
    for k in ("sched_dev_samples", "sched_dev_busy_samples", "sched_dev_transitions", "sched_probe_dev_held", "sched_probe_dev_trig", "sched_probe"):
        v = re.findall(r"\b%s=(\d+)" % k, text)
        last[k] = max(int(x) for x in v) if v else None
    out = {"counters": last, "dev_lines": len(re.findall(r"RLKV-DEV dev=\S+ util=", text)), "recovery_s": None, "decisions_in": None}
    if os.path.exists(cp):
        decs, _stats, phases = RR.parse(open(sp, errors="replace"), open(cp))
        try:
            off, on = RR.quiet_window(phases)
            fw = RR.first_whole_load(decs, off, on)
            if fw:
                out["recovery_s"], out["decisions_in"] = fw
        except StopIteration:
            pass
    return out


def device_banner(arm, root=None):
    """T206's rule arm on sharedl carries its own probe banner; T192's priced-probe banners were retired from it by design (10-31: T192's
    reader marked both rule arms INVALID for lacking them)."""
    p = os.path.join(root or ".", "logs", f"serve_lmcache_{arm}.log")
    try:
        with open(p, errors="replace") as fh:
            return "SCHED PROBE KEYED ON THE DEVICE" in fh.read()
    except OSError:
        return False


def beside(name, prefixes, root=None, out=print):
    for p in prefixes:
        arm = RULE_ARM[name].format(p)
        c = counters(arm, root)
        if c:
            k = c["counters"]
            out(f"  beside, {arm}: device sampled {k['sched_dev_samples']}x ({k['sched_dev_busy_samples']} busy, {k['sched_dev_transitions']} transition(s), "
                f"{c['dev_lines']} RLKV-DEV lines); probes {k['sched_probe']}: {k['sched_probe_dev_held']} withheld while busy, {k['sched_probe_dev_trig']} sent on quiet; "
                f"first whole load after the writer's first stop: " + (f"+{c['recovery_s']} s, {c['decisions_in']} decisions in" if c["recovery_s"] is not None else "none / unknown"))


def cell(name, prefixes, root=None, out=print):
    """The cell's base reading and its registered verdicts, {bar: verdict}."""
    out(f"\n######## T206, cell {name}: {', '.join(prefixes)}")
    if name == "shared3":
        res = [T195.session(p, root, out) for p in prefixes]
        qs, ws, ds = [r[0] for r in res], [r[1] for r in res], [r[2] for r in res]
        v = {"1": T195.verdict(qs, lambda d: d <= BAND, lambda d: d > BAND), "2": T195.verdict(ws, lambda d: d <= BAND, lambda d: d > BAND),
             "3": T195.verdict(ds, lambda d: d < -BAND, lambda d: d >= -BAND)}
    elif name == "sharedl":
        saved = T192.last_banner                                                   # T192's bars and reader, T206's banner as the validity check
        T192.last_banner = device_banner
        try:
            b1, b2 = T192.report(prefixes, root, out)
        finally:
            T192.last_banner = saved
        v = {"1": T7.verdict(b1, lambda x: x <= T192.BAND_HALF, lambda x: x > T192.BAND_HALF),
             "2": T7.verdict(b2, lambda x: x <= T192.BAND_D, lambda x: x > T192.BAND_D)}
    else:
        raise ValueError(name)
    beside(name, prefixes, root, out)
    out(f"T206 {name}: " + ", ".join(f"({k}) {x}" for k, x in v.items()))
    return v


def overall(vs):
    xs = [vs[c][k] for c, ks in PRIMARY.items() for k in ks]
    if any(x == "REFUTES" for x in xs):
        return "REFUTES"
    if all(x == "CONFIRMS" for x in xs):
        return "CONFIRMS"
    if any(x == "PENDING" for x in xs):
        return "PENDING"
    return "INCONCLUSIVE"


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("prefixes", nargs="*")
    ap.add_argument("--cell", choices=sorted(CELLS))
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--root", default=None)
    a = ap.parse_args(argv)
    print("T206 REGISTERED " + REGISTRATION.splitlines()[0])
    if a.cell and not a.all:
        cell(a.cell, a.prefixes or CELLS[a.cell], a.root)
        return 0
    vs = {c: cell(c, p, a.root) for c, p in CELLS.items()}
    print(f"\nVERDICT (the device-keyed probe closes the quiet half and keeps the rest: shared3 (1) (2) (3), sharedl (1) (2)): {overall(vs)}")
    print(f"  slide 14's Llama-3 block takes T206's numbers only if shared3 (1) CONFIRMS: {vs['shared3']['1']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
