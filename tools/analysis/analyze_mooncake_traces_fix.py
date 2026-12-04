#!/usr/bin/env python3
"""T277 -- the step 23 fix test (registered 2026-12-04 in docs/notes/mooncake_traces_fix_test_2026-12-04.md, before any arm). Kimi's
Mooncake CONVERSATION trace on Llama-3.1-8B under slide 56's load (ten co-tenant phases of 200: q s c b q c s q b q), the 32k window,
ONE session (lm_tf1, the user's choice 12-04), three arms in this order: s (slide 56's full system, as in step 23), b (s +
RLKV_SCHED_CPU_BEYOND_GPU=1 + RLKV_SCHED_KEEP_DECLINE=1), n (always recompute). a and e are not run: on this trace they were 11-12 s
behind s in step 23.

The bars (TTFT per request joined by index; the 25-request block bootstrap standard error, as tools/analysis/analyze_mooncake_traces.py):
  B1  busy phases (SSD busy + both busy): b - s < 0 beyond two SE -> MET; NOT MET otherwise.
  B2  calm phases (quiet + CPU busy): b - s not above two SE -> MET; NOT MET (worse) otherwise.
  B3  the whole run, b against n: LEADS if b - n < 0 beyond two SE, FOLLOWS if within two SE, BEHIND otherwise.
MECHANISM, checked before any bar is read (NOT READ if one fails): on b, sched_beyond_gpu > 0 (the counts moved); no 'cpu' decision
whose CPU part lies under the GPU's prefix with SSD chunks beyond it (class=cpu, hCb = 0, hSb > 0); no declined request loaded anyway
(class=recompute, then a GPU-0 'Retrieved N' with N > 0); s carries neither fix banner. Described beside: the same counts on s (step
23 had 73 under-prefix 'cpu' decisions a chat session and 1-2 declined-then-loaded requests), sched_decline_kept, s - n.
NOT READ also: an arm failing T263's checks (banners, switches, the other jobs against the schedule), its writer stopped by itself,
the arms at different windows, or the drive throttled during an arm. RUNNING: an arm missing.

    tools/analysis/analyze_mooncake_traces_fix.py [--json FILE]          the registered session(s)
    tools/analysis/analyze_mooncake_traces_fix.py --session PREFIX        one session (the runner's end line)
"""
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

sys.path.insert(1, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # tools/ (12-04: tools/ is in subfolders)

import _paths  # noqa: E402,F401 -- every tools/* subfolder on sys.path
import analyze_changing_load as T  # noqa: E402
import analyze_mooncake_traces as M  # noqa: E402

R, A, REPO, COND = T.R, T.A, T.REPO, T.COND
KINDS = ("s", "b", "n")
SESSIONS = ("lm_tf1", "lm_tf2")                # one registered; a second only on a technical trigger (an arm NOT READ, throttled)
FIX_BANNERS = ("SCHED CPU PART COUNTED BEYOND THE GPU PREFIX", "SCHED KEEP DECLINE ACTIVE")
BUSY, CALM = ("s", "b"), ("q", "c")
CHUNK = 256
_DEC = re.compile(r"RLKV-DEC req=cmpl-rlkv(\d+)-\S+ L=\d+ gpu=(\d+) hits=\d+ hC=(\d+) hS=(\d+) .*?class=(\w+)([^\n]*)")
_RET = re.compile(r"Worker_TP0 .*?\[req_id=cmpl-rlkv(\d+)-\S+\] Retrieved (\d+) out of")
_HB = re.compile(r" hCb=(\d+) hSb=(\d+)")
_CTR = lambda name: re.compile(r"\b%s=(\d+)" % name)  # noqa: E731


def counter(text, name):
    v = [int(x) for x in _CTR(name).findall(text or "")]
    return max(v) if v else 0


def mechanism(serve):
    """The decision-level counts the bars rest on, from one arm's engine log."""
    first, under_raw, under_fixed = {}, 0, 0
    for m in _DEC.finditer(serve or ""):
        rid, gpu, hc, hs, cls, rest = m.group(1), int(m.group(2)), int(m.group(3)), int(m.group(4)), m.group(5), m.group(6)
        first.setdefault(rid, cls)
        if cls != "cpu":
            continue
        if hs > 0 and hc * CHUNK <= gpu:           # step 23's defect on the raw counts: the CPU part lies under the GPU's prefix
            under_raw += 1
        hb = _HB.search(rest)
        if hb and int(hb.group(1)) == 0 and int(hb.group(2)) > 0:
            under_fixed += 1                       # the same, on the counts the fixed rule priced
    loaded = {}
    for m in _RET.finditer(serve or ""):
        loaded[m.group(1)] = loaded.get(m.group(1), 0) + int(m.group(2))
    declined_loaded = sorted(r for r, c in first.items() if c == "recompute" and loaded.get(r, 0) > 0)
    return {"decisions": len(first), "under_prefix_cpu_raw": under_raw, "under_prefix_cpu_fixed": under_fixed,
            "declined_then_loaded": declined_loaded, "sched_beyond_gpu": counter(serve, "sched_beyond_gpu"),
            "sched_decline_kept": counter(serve, "sched_decline_kept"), "keep_lines": (serve or "").count("RLKV-KEEP req=")}


def verdicts(busy, calm, whole_n):
    """The registered bars on (mean, SE) pairs: B1 busy b - s, B2 calm b - s, B3 whole-run b - n."""
    return {"B1": "NOT READ" if busy is None else ("MET" if busy[0] < -2 * busy[1] else "NOT MET"),
            "B2": "NOT READ" if calm is None else ("MET" if calm[0] <= 2 * calm[1] else "NOT MET (worse)"),
            "B3": "NOT READ" if whole_n is None else ("LEADS" if whole_n[0] < -2 * whole_n[1] else
                                                      ("FOLLOWS" if abs(whole_n[0]) <= 2 * whole_n[1] else "BEHIND"))}


def throttled(prefix, root=REPO):
    t = A._text(os.path.join(root, "logs", f"t277_tracefix_{prefix[3:]}conv_chain.log")) or ""
    out = []
    for arm, b1, b2, a1, a2 in re.findall(r"=== (\S+) START .*?thermal_before: t1=(\d+) t2=(\d+).*?\1 client exit .*?thermal_after: t1=(\d+) t2=(\d+)", t, re.S):
        if int(a1) > int(b1) or int(a2) > int(b2):
            out.append(f"{arm}: the drive throttled ({int(a1) - int(b1)} s T1, {int(a2) - int(b2)} s T2)")
    return out


def one_session(prefix, root=REPO):
    """T263's per-arm reading for s, b and n (b checked as s plus the two fix banners), with the window, writer and banner checks."""
    keep = (A.LETTER, R.KINDS, dict(R.WANT), dict(R.TH.BANNERS))
    want_s, never_s = R.B.S_BANNERS
    A.LETTER = M.LETTER; R.KINDS = KINDS; R.WANT["b"] = R.WANT["s"]
    R.TH.BANNERS["b"] = (tuple(want_s) + FIX_BANNERS, tuple(x for x in never_s if x not in FIX_BANNERS))
    try:
        s = {k: v for k, v in R.session(prefix, root).items() if k in KINDS}
    finally:
        A.LETTER, R.KINDS = keep[0], keep[1]
        R.WANT.clear(); R.WANT.update(keep[2]); R.TH.BANNERS.clear(); R.TH.BANNERS.update(keep[3])
    wins = {k: M.window_of(v["arm"], root) for k, v in s.items()}
    for k, v in s.items():
        serve = A._text(os.path.join(root, "logs", f"serve_lmcache_{v['arm']}.log")) or ""
        cot = A._text(os.path.join(root, "logs", f"cotenant_{v['arm']}.log")) or ""
        if T.CAPPED in cot:
            v["bad"].append("the writer stopped by itself inside a phase (its cap)")
        if k in ("s", "b") and M.NOPROBE not in serve:
            v["bad"].append(f"the no-probe banner is missing on {k}")
        if k != "b" and any(b in serve for b in FIX_BANNERS):
            v["bad"].append(f"a fix banner on {k}")
        if len(set(wins.values())) > 1:
            v["bad"].append(f"the session's arms ran at different windows {sorted(set(map(str, wins.values())))}")
        v["window"] = wins[k]
        v["mech"] = mechanism(serve) if k in ("s", "b") else None
    return s


def reading(prefixes=None, root=REPO):
    prefixes = list(prefixes or [p for p in SESSIONS if any(A.ttft_by_index(f"{p}{M.LETTER}{k}_s16b4", root) for k in KINDS)] or SESSIONS[:1])
    ss = [one_session(p, root) for p in prefixes]
    r = {"sessions": prefixes, "have": [sorted(s) for s in ss], "verdict": {"B1": "RUNNING", "B2": "RUNNING", "B3": "RUNNING"},
         "means": {}, "cond": {}, "pairs": {}, "mech": {}, "not_read": [f"{v['arm']}: {'; '.join(v['bad'])}" for s in ss for v in s.values() if v["bad"]]}
    for k in KINDS:
        v = [s[k]["whole"] for s in ss if k in s]
        if v:
            r["means"][k] = sum(v) / len(v)
            r["cond"][k] = {c: (lambda x: sum(x) / len(x) if x else None)([s[k]["cond"][c] for s in ss if k in s and s[k]["cond"][c] is not None]) for c in "qscb"}
    for k in ("s", "b"):
        ms = [s[k]["mech"] for s in ss if k in s]
        if ms:
            r["mech"][k] = {"under_prefix_cpu_raw": sum(m["under_prefix_cpu_raw"] for m in ms), "under_prefix_cpu_fixed": sum(m["under_prefix_cpu_fixed"] for m in ms),
                            "declined_then_loaded": [x for m in ms for x in m["declined_then_loaded"]], "sched_beyond_gpu": sum(m["sched_beyond_gpu"] for m in ms),
                            "sched_decline_kept": sum(m["sched_decline_kept"] for m in ms), "keep_lines": sum(m["keep_lines"] for m in ms)}
    busy = lambda i: R.cond_of(i) in BUSY  # noqa: E731
    calm = lambda i: R.cond_of(i) in CALM  # noqa: E731
    r["pairs"] = {"bs_busy": T.pooled_pair(ss, "b", "s", busy), "bs_calm": T.pooled_pair(ss, "b", "s", calm),
                  "bn_whole": T.pooled_pair(ss, "b", "n"), "sn_whole": T.pooled_pair(ss, "s", "n"), "bs_whole": T.pooled_pair(ss, "b", "s"),
                  **{"bs_" + c: T.pooled_pair(ss, "b", "s", lambda i, c=c: R.cond_of(i) == c) for c in "qscb"}}
    if not ss or not all(all(k in s for k in KINDS) for s in ss):
        return r
    mb = r["mech"].get("b", {})
    if not mb.get("sched_beyond_gpu"):
        r["not_read"].append("b: sched_beyond_gpu = 0 -- the beyond-GPU counts never moved a decision")
    if mb.get("under_prefix_cpu_fixed"):
        r["not_read"].append(f"b: {mb['under_prefix_cpu_fixed']} 'cpu' decision(s) with no CPU part beyond the GPU and SSD chunks beyond it")
    if mb.get("declined_then_loaded"):
        r["not_read"].append(f"b: declined request(s) loaded anyway: {mb['declined_then_loaded'][:5]}")
    r["not_read"] += [x for p in prefixes for x in throttled(p, root)]
    if r["not_read"]:
        r["verdict"] = {k: "NOT READ" for k in r["verdict"]}
        return r
    r["verdict"] = verdicts(r["pairs"]["bs_busy"], r["pairs"]["bs_calm"], r["pairs"]["bn_whole"])
    return r


def report(prefixes=None, root=REPO, out=print):
    r = reading(prefixes, root)
    f = lambda v: "--" if v is None else f"{v:.2f}"  # noqa: E731
    pm = lambda v: "--" if v is None else f"{v[0]:+.2f} +- {v[1]:.2f}"  # noqa: E731
    out("T277 the step 23 fix test: the Mooncake conversation trace on Llama-3.1-8B (registered 12-04; s full system, b = s + beyond-GPU counts "
        "+ kept declines, n always recompute; TTFT per request, s)")
    out(f"  sessions {' '.join(r['sessions'])}; arms banked a session: {r['have']}")
    for k in KINDS:
        if k in r["means"]:
            out(f"    {k}: whole {f(r['means'][k])} | " + "  ".join(f"{COND[c]} {f(r['cond'][k][c])}" for c in "qscb"))
    p = r["pairs"]
    out(f"  b - s: whole {pm(p['bs_whole'])} | busy (SSD + both) {pm(p['bs_busy'])} | calm (quiet + CPU) {pm(p['bs_calm'])} | "
        + "  ".join(f"{COND[c]} {pm(p['bs_' + c])}" for c in "qscb"))
    out(f"  b - n whole {pm(p['bn_whole'])}; s - n whole {pm(p['sn_whole'])}")
    for k in ("s", "b"):
        m = r["mech"].get(k)
        if m:
            out(f"  mechanism {k}: under-prefix 'cpu' decisions raw {m['under_prefix_cpu_raw']}, on the priced counts {m['under_prefix_cpu_fixed']}; "
                f"declined then loaded {len(m['declined_then_loaded'])}; sched_beyond_gpu {m['sched_beyond_gpu']}; "
                f"sched_decline_kept {m['sched_decline_kept']} ({m['keep_lines']} RLKV-KEEP lines)")
    for nr in r["not_read"]:
        out("  NOT READ " + nr)
    out(f"  B1 (busy: b faster than s): {r['verdict']['B1']}")
    out(f"  B2 (calm: b not slower than s): {r['verdict']['B2']}")
    out(f"  B3 (whole run, b against always recompute): {r['verdict']['B3']}")
    return r


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if "--session" in argv:
        report([argv[argv.index("--session") + 1]]); return 0
    r = report()
    if "--json" in argv:
        with open(argv[argv.index("--json") + 1], "w") as fh:
            json.dump(r, fh, indent=1, default=str)
    return 0


if __name__ == "__main__":
    sys.exit(main())
