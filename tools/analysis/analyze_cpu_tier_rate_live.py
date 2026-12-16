#!/usr/bin/env python3
"""T276 -- step 21 (registered 2026-12-03 in docs/notes/cpu_tier_rate_live_2026-12-03.md, before any arm): THE CPU TIER'S RATE MEASURED
LIVE on Llama-3.1-8B, slide 56's setting (hiloc4800T3L, 2,000 requests, ten co-tenant phases q s c b q c s q b q). Two arms a
session: s, slide 56's full system, prices the CPU part at the link's 13.47 GB/s; u = s + RLKV_SCHED_CPU_LIVE=1 prices it at the
measured rate of loads from CPU memory to the GPU and charges the SSD part that stage too. TWO sessions (lm_cl1 forward, lm_cl2
reverse), fixed before any data; a third (lm_cl3) only on a technical trigger.

The registered readings:
  (1) PRICE: on loads served whole from CPU memory (hS = 0, not recomputed), the priced CPU-part time over the measured one (LMCache's
      own per-load line on GPU 0, joined by request id) -- the median ratio per phase. CONFIRMS if u's median is within 1/1.5..1.5 in
      every phase; s is reported beside it (slide 56's logs: 17-20x too cheap with the CPU busy).
  (2) TTFT: u - s pooled over the sessions (TTFT per request joined by index; the 25-request block bootstrap SE). LEVEL if within two
      SE (the expected outcome: "the price is now right", not a gain); BETTER / WORSE beyond.
Described beside: the decisions u's measured rate changed (u's own decision lines re-priced at the link's rate with
rlkv_sched_rule.decide); the H2D timer's split per phase (queueing on the CPU vs the stream's wait); per phase the TTFT means.
NOT READ: an arm missing its registered banners (u: CPU LIVE + H2D TIMER; s: neither), or failing T263's co-tenant checks.

    tools/analysis/analyze_cpu_tier_rate_live.py [--json FILE]          every registered session
    tools/analysis/analyze_cpu_tier_rate_live.py --session PREFIX       one session (the runner's end line)
    ... --arm w       arm w in u's place (12-16, the note's section 7: u + RLKV_SCHED_CPU_LIVE_NOW=1; sessions lm_cn1 lm_cn2, same bars)
"""
import json
import os
import random
import re
import statistics
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(1, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # tools/ (12-04: tools/ is in subfolders)
import _paths  # noqa: E402,F401 -- every tools/* subfolder on sys.path
import analyze_changing_load_pilot as R  # noqa: E402

A, REPO = R.A, R.REPO
LETTER, STATE = "v", "s16b4"
SESSIONS = ("lm_cl1", "lm_cl2", "lm_cl3")
KINDS = ("s", "u")
LIVE, TIMER, NOW = "SCHED CPU LIVE ACTIVE", "H2D TIMER ACTIVE", "SCHED CPU LIVE NOW ACTIVE"
TREAT = "u"                                               # the treated arm; --arm w reads section 7's


def treat(k):
    """Read arm k ('u' or 'w') as the treated arm, with its registered sessions."""
    global TREAT, KINDS, SESSIONS
    TREAT, KINDS = k, ("s", k)
    SESSIONS = {"u": ("lm_cl1", "lm_cl2", "lm_cl3"), "w": ("lm_cn1", "lm_cn2", "lm_cn3")}[k]


LINK_BPS, CHUNK, BPC = 13.47e9, 256, 256 * 65536          # Llama-3.1-8B at TP 2: 64 KiB of KV a token a GPU
_DEC = re.compile(r"RLKV-DEC req=cmpl-rlkv(\d+)-\S+ L=\d+ gpu=(\d+) hits=(\d+) hC=(\d+) hS=(\d+) p_us=(\d+) rC_mbps=(\d+) "
                  r"rS_mbps=(\d+) waitS_ms=(\d+) cut=\d+ class=(\w+)")
_RET = re.compile(r"Worker_TP0.*\[req_id=cmpl-rlkv(\d+)-[^\]]*\] Retrieved (\d+) out of \d+ required tokens.*?size: ([\d.]+) gb, "
                  r"cost ([\d.]+) ms")
_H2D = re.compile(r"RLKV-H2D bytes=(\d+) chunks=\d+ launch_ms=([\d.]+) sync_ms=([\d.]+)")


def arm(prefix, k):
    return f"{prefix}{LETTER}{k}_{STATE}"


def phase(i):
    return R.cond_of(i)


def serve_text(a, root=REPO):
    return A._text(os.path.join(root, "logs", f"serve_lmcache_{a}.log")) or ""


def price_ratios(serve):
    """{phase: [priced / measured]} over loads served whole from CPU memory; priced at rC (the decision line's) or the link."""
    dec, ret = {}, {}
    for line in serve.splitlines():
        m = _DEC.search(line)
        if m and m.group(1) not in dec:
            dec[m.group(1)] = m.groups(); continue
        m = _RET.search(line)
        if m and m.group(1) not in ret:
            ret[m.group(1)] = (int(m.group(2)), float(m.group(3)), float(m.group(4)))
    out = {c: [] for c in "qscb"}
    for rid, g in dec.items():
        hc, hs, rc, cls = int(g[3]), int(g[4]), int(g[6]), g[9]
        if hs != 0 or cls == "recompute" or rid not in ret or hc == 0:
            continue
        tok, gib, ms = ret[rid]
        if ms <= 0:
            continue
        priced_ms = gib * 2 ** 30 / (rc * 1e6 if rc > 0 else LINK_BPS) * 1e3
        out[phase(int(rid))].append(priced_ms / ms)
    return out


def changed_decisions(serve):
    """{phase: (differing, weighed)} over u's decision lines: each priced twice by rlkv_sched_rule.decide from the same logged inputs --
    at the link's rate without the SSD part's CPU-to-GPU stage (s's pricing) and at the logged measured rate with it (u's) -- so the
    count is what the measured rate alone changed (the live rule's other adjustments are the same on both sides)."""
    sys.path.insert(0, os.path.join(REPO, "lmcache_hook"))
    os.environ.setdefault("RLKV_SCHED_DIR", "/tmp")
    import rlkv_sched_rule as S  # noqa: E402
    out = {c: [0, 0] for c in "qscb"}; seen = set()
    for line in serve.splitlines():
        m = _DEC.search(line)
        if not m or m.group(1) in seen:
            continue
        seen.add(m.group(1))
        rid, gpu, hits, hc, hs, p_us, rc, rs, ws, cls = m.groups()
        gpu, hits = int(gpu), int(hits)
        if cls not in ("all", "cpu", "recompute") or hits - gpu <= 0:
            continue
        h_c, h_s = S.beyond_gpu(int(hc), int(hs), gpu, CHUNK)
        old = S.CPU_LIVE
        try:                     # the same logged inputs priced twice -- the measured rate is the only difference
            S.CPU_LIVE = False
            at_link = S.decide(hits - gpu, h_c, h_s, CHUNK, BPC, int(p_us), 0, int(rs) * 1e6, int(ws) / 1e3)[1]
            S.CPU_LIVE = True
            at_rate = S.decide(hits - gpu, h_c, h_s, CHUNK, BPC, int(p_us), int(rc) * 1e6, int(rs) * 1e6, int(ws) / 1e3)[1]
        finally:
            S.CPU_LIVE = old
        c = out[phase(int(rid))]; c[1] += 1; c[0] += int(at_link != at_rate)
    return out


def h2d_split(serve):
    """{phase: (queueing ms median, wait ms median, GB/s median)} -- an RLKV-H2D line takes the phase of the last decision before it."""
    by = {c: [] for c in "qscb"}; last = 0
    for line in serve.splitlines():
        m = _DEC.search(line)
        if m:
            last = int(m.group(1)); continue
        m = _H2D.search(line)
        if m:
            b, lq, sw = int(m.group(1)), float(m.group(2)), float(m.group(3))
            if b > 0 and lq + sw > 0:
                by[phase(last)].append((lq, sw, b / (lq + sw) / 1e6))
    med = lambda v, j: statistics.median(x[j] for x in v) if v else None  # noqa: E731
    return {c: (med(v, 0), med(v, 1), med(v, 2), len(v)) for c, v in by.items()}


def session(prefix, root=REPO):
    out = {}
    for k in KINDS:
        a = arm(prefix, k)
        by = A.ttft_by_index(a, root)
        if by is None:
            continue
        serve = serve_text(a, root)
        bad = []
        if k == TREAT and not (LIVE in serve and TIMER in serve):
            bad.append("the CPU-live / H2D-timer banners missing")
        if (NOW in serve) != (k == "w"):
            bad.append("the rate over the last window: " + ("banner missing" if k == "w" else "present on an arm without it"))
        if k == "s" and (LIVE in serve or TIMER in serve or "RLKV-H2D bytes=" in serve):
            bad.append("the CPU-live treatment present on the control")
        oj = R.other_jobs(A._text(os.path.join(root, "logs", f"cotenant_{a}.log")), A._text(os.path.join(root, "logs", f"cpu_busy_{a}.csv")))
        bad += oj["bad"]
        m = lambda sel: (lambda v: statistics.mean(v) if v else None)([t for i, t in by.items() if sel(i)])  # noqa: E731
        out[k] = {"arm": a, "by": by, "n": len(by), "whole": statistics.mean(by.values()),
                  "cond": {c: m(lambda i, c=c: phase(i) == c) for c in "qscb"}, "bad": bad,
                  "ratios": price_ratios(serve), "changed": changed_decisions(serve) if k == TREAT else None,
                  "h2d": h2d_split(serve) if k == TREAT else None}
    return out


def pooled(sessions, sel=lambda i: True, blk=25, n=400, seed=276):
    """(mean of u - s over every session's joined requests, block-bootstrap SE over the sessions' 25-request blocks); None if < 30."""
    blocks, alld = [], []
    for s in sessions:
        if TREAT not in s or "s" not in s:
            continue
        d = {i: s[TREAT]["by"][i] - s["s"]["by"][i] for i in s[TREAT]["by"] if i in s["s"]["by"] and sel(i)}
        alld += list(d.values())
        blocks += [x for x in ([d[i] for i in range(st, st + blk) if i in d] for st in range(0, R.NREQ, blk)) if x]
    if len(alld) < 30:
        return None
    rng = random.Random(seed)
    bs = [statistics.mean(v for bl in rng.choices(blocks, k=len(blocks)) for v in bl) for _ in range(n)]
    return statistics.mean(alld), statistics.stdev(bs)


def reading(prefixes=None, root=REPO):
    prefixes = list(prefixes or [p for p in SESSIONS if A.ttft_by_index(arm(p, "s"), root) or A.ttft_by_index(arm(p, TREAT), root)])
    ss = [session(p, root) for p in prefixes]
    r = {"sessions": prefixes, "have": [sorted(s) for s in ss], "not_read": [f"{v['arm']}: {b}" for s in ss for v in s.values() for b in v["bad"]]}
    ratio = {k: {c: (lambda v: statistics.median(v) if v else None)([x for s in ss if k in s for x in s[k]["ratios"][c]]) for c in "qscb"} for k in KINDS}
    r["ratio"] = ratio
    r["ttft"] = {"whole": pooled(ss), **{c: pooled(ss, lambda i, c=c: phase(i) == c) for c in "qscb"}}
    ch = {c: [0, 0] for c in "qscb"}
    for s in ss:
        if TREAT in s:
            for c in "qscb":
                ch[c][0] += s[TREAT]["changed"][c][0]; ch[c][1] += s[TREAT]["changed"][c][1]
    r["changed"] = ch
    r["h2d"] = [s[TREAT]["h2d"] for s in ss if TREAT in s]
    complete = len(ss) >= 2 and all(all(k in s for k in KINDS) for s in ss[:2])
    if not complete:
        r["p1"] = r["p2"] = "RUNNING"
    elif r["not_read"]:
        r["p1"] = r["p2"] = "NOT READ"
    else:
        u = [ratio[TREAT][c] for c in "qscb"]
        r["p1"] = "CONFIRMS" if all(x is not None and 1 / 1.5 <= x <= 1.5 for x in u) else "REFUTES"
        d = r["ttft"]["whole"]
        r["p2"] = "INCONCLUSIVE" if d is None else ("LEVEL" if abs(d[0]) <= 2 * d[1] else ("BETTER" if d[0] < 0 else "WORSE"))
    return r


def report(prefixes=None, root=REPO, out=print):
    r = reading(prefixes, root)
    f = lambda v: "--" if v is None else f"{v:.2f}"  # noqa: E731
    u = TREAT
    if u == "w":
        out("step 21b (registered 12-16, the note's section 7): w = u + the CPU tier's rate over the last 20 s of loads")
    out("T276 step 21: the CPU tier's rate measured live, Llama-3.1-8B (registered 12-03; s = slide 56's full system, u = s + CPU_LIVE)")
    out(f"  sessions {' '.join(r['sessions']) or '--'}; arms banked a session: {r['have']}")
    out("  (1) priced / measured CPU-part time, median per phase (whole loads from CPU memory): "
        + " | ".join(f"{R.COND[c]}: s {f(r['ratio']['s'][c])}, {u} {f(r['ratio'][u][c])}" for c in "qscb"))
    pm = lambda v: "--" if v is None else f"{v[0]:+.2f} +- {v[1]:.2f}"  # noqa: E731
    out(f"  (2) TTFT {u} - s (s): whole " + pm(r["ttft"]["whole"]) + " | " + "  ".join(f"{R.COND[c]} {pm(r['ttft'][c])}" for c in "qscb"))
    out(f"  decisions {u}'s measured rate changed (of weighed): " + "  ".join(f"{R.COND[c]} {r['changed'][c][0]}/{r['changed'][c][1]}" for c in "qscb"))
    for i, h in enumerate(r["h2d"]):
        out(f"  H2D timer, session {i + 1}: " + "  ".join(f"{R.COND[c]} queue {f(h[c][0])} ms / wait {f(h[c][1])} ms / {f(h[c][2])} GB/s (n {h[c][3]})" for c in "qscb"))
    for nr in r["not_read"]:
        out("  NOT READ " + nr)
    out(f"  PREDICTION 1 (the price within 1.5x in every phase): {r['p1']}")
    out(f"  PREDICTION 2 (TTFT level with s): {r['p2']}")
    return r


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if "--arm" in argv:
        treat(argv[argv.index("--arm") + 1])
    if "--session" in argv:
        report([argv[argv.index("--session") + 1]]); return 0
    r = report()
    if "--json" in argv:
        with open(argv[argv.index("--json") + 1], "w") as fh:
            json.dump({k: v for k, v in r.items()}, fh, indent=1, default=str)
    return 0


if __name__ == "__main__":
    sys.exit(main())
