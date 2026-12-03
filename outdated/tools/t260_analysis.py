#!/usr/bin/env python3
"""T260 (registered 2026-11-16, docs/notes/busy_cpu_fix_2026-11-16.md): the busy CPU again, with the CPU fix, Llama-3.1-8B.
T256's setting, workload, other job and checks unchanged (tools/analyze_busy_cpu.py does the CPU-load checks and the per-arm reading);
six arms, one session (lm_b2): n always recompute, a always load, h always load + preload (CachedAttention-style), e the offline
estimate, x decision 1, s decision 1 + decision 2's rate variant. The fix (lmcache_hook/rlkv_sched_rule.py, T260): (A) the fast
split on every arm that runs the scheduler hook (h e x s); (B) the quiet-drive pricing on decision 1's arms (x s).

REGISTERED before the run (TTFT per request joined by id, +- the 25-request block standard error; busy = requests 250-499 and
750-999):
  R1, DECISION 1 (T256's bar, unchanged): HOLDS if x is not behind the better of n and a by more than two standard errors on the
     whole run and on the busy requests; ADAPTS as T256; LOSES otherwise.
  R2, THE RATE VARIANT AGAINST CACHEDATTENTION-STYLE: BEHIND if s - h is more than two standard errors above zero on the whole run
     or on the busy requests; AHEAD if it is more than two below zero on the whole run (and not BEHIND); LEVEL otherwise.
  NOT READ: T256's checks; or the fix's switches not as registered (fast split on h e x s only, quiet-drive pricing on x s only);
     or, in x or s, fewer than 80 % of the busy requests' decisions made with the drive read as quiet (the fix did not act).
Described beside (no bar): x - a and s - h against T256's (+0.82 +- 0.18 and +0.58 +- 0.21); the hook's own time and LMCache's
lookup per phase (T256: median 21-25 ms and 87-108 ms on the busy requests); the decisions repriced; s - x, s - a, e - a, h - a.

    tools/t260_analysis.py [prefix] [--json FILE] [--workers N]
"""
import json
import os
import re
import statistics
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import analyze_busy_cpu as B  # noqa: E402

TH, A, REPO = B.TH, B.A, B.REPO
SESSION = "lm_b2"
KINDS = ("n", "a", "h", "e", "x", "s")
PAIRS = (("x", "n"), ("x", "a"), ("x", "e"), ("x", "h"), ("s", "x"), ("s", "h"), ("s", "a"), ("e", "a"), ("h", "a"))
NAMES = B.NAMES
FAST = "SCHED FAST SPLIT ACTIVE keep=32"
DEVQ = "SCHED DEVICE QUIET PRICING ACTIVE"
WANT = {"n": (0, 0), "a": (0, 0), "h": (1, 0), "e": (1, 0), "x": (1, 1), "s": (1, 1)}
QUIET_MIN = 0.80
T256 = {"xa": (0.82, 0.18), "sh": (0.58, 0.21), "rule_busy_ms": {"h": 25.1, "e": 21.9, "x": 21.1, "s": 24.2}}   # T256's medians, from its RLKV-DEC lines
_DEC = re.compile(r"RLKV-DEC req=cmpl-rlkv(\d+)-\S+ .*?rtt_us=(\d+) rule_us=(\d+)([^\n]*)")


def _use():
    """analyze_busy_cpu reads its module globals at call time: point them at this run's arms and pairs."""
    B.KINDS = KINDS
    B.PAIRS = PAIRS


def hook_time(serve):
    """Per phase from the decision lines: decisions, LMCache's lookup and the hook's own time (medians, ms), and the share of the
    decisions that carried devq=1 among those that carried devq at all (None when none did)."""
    rows = [(int(i), int(rt), int(ru), rest) for i, rt, ru, rest in _DEC.findall(serve or "")]
    out = {}
    for nm, sel in (("busy", B.busy), ("quiet", B.quiet)):
        v = [r for r in rows if sel(r[0])]
        dq = [r for r in v if " devq=" in r[3]]
        med = lambda xs: (statistics.median(xs) / 1e3 if xs else None)  # noqa: E731
        out[nm] = {"decisions": len(v), "lookup_ms": med([r[1] for r in v]), "rule_ms": med([r[2] for r in v]),
                   "devq_quiet_share": (sum(1 for r in dq if " devq=1" in r[3]) / len(dq)) if dq else None}
    return out


def session(prefix=SESSION, root=REPO, workers=None):
    _use()
    s = B.session(prefix, root, workers)
    for k, v in s.items():
        serve = A._text(os.path.join(root, "logs", f"serve_lmcache_{v['arm']}.log")) or ""
        got = (int(FAST in serve), int(DEVQ in serve and "DEVICE QUIET PRICING NOT ACTIVE" not in serve))
        if got != WANT[k]:
            v["bad"].append(f"fast split {'on' if got[0] else 'off'}, quiet-drive pricing {'on' if got[1] else 'off'}; registered "
                            f"{'on' if WANT[k][0] else 'off'} / {'on' if WANT[k][1] else 'off'}")
        v["hook"] = hook_time(serve) if k in "hexs" else None
        v["repriced"] = TH.counter(serve, "sched_devq_repriced") if k in "xs" else None
        if k in "xs":
            q = v["hook"]["busy"]["devq_quiet_share"]
            if q is None or q < QUIET_MIN:
                v["bad"].append(f"the drive read quiet on {'no' if q is None else '%.0f %%' % (100 * q)} of the busy requests' decisions "
                                f"(registered: at least {100 * QUIET_MIN:.0f} %; the fix did not act)")
    return s


def r2(d_whole, d_busy):
    """The rate variant against CachedAttention-style from (mean, se) of s - h on the whole run and on the busy requests."""
    if d_whole is None or d_busy is None:
        return "NOT READ"
    if d_whole[0] > 2 * d_whole[1] or d_busy[0] > 2 * d_busy[1]:
        return "BEHIND"
    if d_whole[0] < -2 * d_whole[1]:
        return "AHEAD"
    return "LEVEL"


def reading(s):
    _use()
    r = B.reading(s)
    r["r2"] = "RUNNING"
    if all(k in s for k in KINDS):
        if s["s"]["bad"] or s["h"]["bad"]:
            r["r2"] = "NOT READ"
        else:
            d = r["pairs"].get("sh") or {}
            r["r2"] = r2(d.get("whole"), d.get("busy"))
    return r


def report(prefix=SESSION, root=REPO, out=print, workers=None):
    out("T260: the busy CPU again with the CPU fix, Llama-3.1-8B (registered 11-16; TTFT per request, s; busy = requests 250-499 and 750-999)")
    pm = lambda v: "--" if v is None else f"{v[0]:+.2f} +- {v[1]:.2f}"  # noqa: E731
    f = lambda v, d=2: "--" if v is None else f"{v:.{d}f}"  # noqa: E731
    s = session(prefix, root, workers); r = reading(s)
    for k in KINDS:
        if k not in s:
            out(f"  {k} {NAMES[k]}: not run yet"); continue
        v = s[k]; c = v["cpu"]
        out(f"  {k} {NAMES[k]}: whole {v['whole']:.2f}  busy {f(v['busy'])}  quiet {f(v['quiet'])}" + (" (NOT READ: " + "; ".join(v["bad"]) + ")" if v["bad"] else "")
            + f" | the other job: {c['starts']} start(s), {f(c['gb_s'], 0)} GB/s copied, CPU {f(c['util_busy'], 0)} % while it ran"
            + (f" | preloads {v['pre']['preloads']} (completed {v['pre']['completed']}), started / done on the busy requests "
               f"{v['pre']['by_phase']['busy'][0]} / {v['pre']['by_phase']['busy'][1]}" if v["pre"] else ""))
        if v.get("hook"):
            h = v["hook"]
            out(f"      the hook: busy {h['busy']['decisions']} decisions, lookup {f(h['busy']['lookup_ms'], 1)} ms, own {f(h['busy']['rule_ms'], 1)} ms"
                + (f" (T256: {T256['rule_busy_ms'][k]} ms)" if T256["rule_busy_ms"].get(k) else "")
                + f"; quiet lookup {f(h['quiet']['lookup_ms'], 1)} ms, own {f(h['quiet']['rule_ms'], 1)} ms"
                + (f"; drive read quiet on {f(100 * h['busy']['devq_quiet_share'], 0)} % of the busy decisions, repriced {v['repriced']}" if k in "xs" and h["busy"]["devq_quiet_share"] is not None else ""))
    if "x" in s:
        for nm in ("quiet", "busy"):
            d = s["x"]["dec"][nm]
            out(f"  decision 1, {nm} requests: hits {d['hits']}, loaded {d['loaded']} ({f(d['loaded_share'], 0)} %), recomputed {d['recomputed']}; medians: SSD {f(d['rs_mbps'], 0)} MB/s, "
                f"wait {f(d['wait_ms'], 0)} ms, p {f(d['p_us'], 0)} us")
    for key, v in r["pairs"].items():
        out(f"  {key[0]} - {key[1]}: whole {pm(v['whole'])}   busy {pm(v['busy'])}   quiet {pm(v['quiet'])}")
    for key, (m, se) in (("xa", T256["xa"]), ("sh", T256["sh"])):
        if key in r["pairs"]:
            out(f"  {key[0]} - {key[1]} beside T256 (no fix): whole now {pm(r['pairs'][key]['whole'])}, then {m:+.2f} +- {se:.2f}")
    for nm, d in r["behind"].items():
        out(f"  {nm}: the better fixed policy is {NAMES[r['best'][nm]]}; x - it {pm(d)}")
    out(f"  R1 DECISION 1: {r['outcome']}" + (f" (loaded share quiet {f(r['shares'][0], 0)} %, busy {f(r['shares'][1], 0)} %)" if r["shares"] else ""))
    out(f"  R2 THE RATE VARIANT AGAINST CACHEDATTENTION-STYLE: {r['r2']}")
    return s, r


def to_json(s, r):
    j = B.to_json(s, r)
    j.update({"r2": r["r2"], "kinds": KINDS, "t256": T256})
    return j


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    w = None
    if "--workers" in argv:
        i = argv.index("--workers"); w = int(argv[i + 1]); del argv[i:i + 2]
    jf = None
    if "--json" in argv:
        i = argv.index("--json"); jf = argv[i + 1]; del argv[i:i + 2]
    s, r = report(argv[0] if argv else SESSION, workers=w)
    if jf:
        with open(jf, "w") as fh:
            json.dump(to_json(s, r), fh, indent=1, default=str)
    return 0


if __name__ == "__main__":
    sys.exit(main())
