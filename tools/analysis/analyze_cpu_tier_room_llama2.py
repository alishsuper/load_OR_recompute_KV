#!/usr/bin/env python3
"""T212 -- the CPU tier's room on Llama-2: the rule alone beside the gated timing choice (pin 0.5) with the CPU-room check, at up to 16
offered (where T211's gated choice lost 2.68 s a request).

    tools/analysis/analyze_cpu_tier_room_llama2.py lm_x7 lm_y7

REGISTERED 2026-11-01, before any arm ran (docs/notes/t212_cpu_room_2026-11-01.md).

  T211's runner at up to 16 only (scripts/t212_cpu_room.sh): Llama-2-7B TP=2, B = 4, 1,000 requests of hiloc4800L, our copy; per session
  z the rule alone and c the rule + the gated timing choice with the plain preload's pin (T199's env) + the CPU-room check
  (RLKV_PREFETCH_CPU_ROOM=1, hold 30 s: no preload while LMCache's store path waited for room in the CPU tier within the last 30 s).
  Sessions x7 (forward) and y7 (reverse). Per request joined by id, ms.
  (1) "The loss is removed": CONFIRMS if (c - z) < +300 ms in both sessions; REFUTES if >= +300 in both; else INCONCLUSIVE.
      (T211's gated choice: w - z = +2,675 ms in v7; the plain preload p - z = +3,924 ms.)
  (2) "The store path stops waiting": CONFIRMS if LMCache's "No eviction candidates found in local cpu backend" lines in the c arm's serve
      log number fewer than 100 in both sessions (T211's gated arm: 500; its rule-alone arm: 0); REFUTES if >= 100 in both; else INCONCLUSIVE.
  Reported beside, never judged: whether c GAINS (c - z < -300); T211's p - z and w - z at up to 16 from its banked arms; the hook's
  own counts (store-path waits seen, preloads refused for a recent one); LMCache's "store only N chunks" lines; the gate's and the fit's
  counters; the mean queue wait per arm; the cells for slide 21's Llama-2 up-to-16 row as two-run means.
  Expectation, stated before the run: (1) CONFIRMS, a tie within the band (the loaded hits' own service did not change in T211, so
  removing the loss is all there is to gain here); (2) CONFIRMS. Fails if (1) REFUTES: the hold is too short, or the waits are not the
  mechanism. Nothing here changes the Llama-3 rows: their gated arms had 0 waits, so the new line never fires there.
  VALID per arm: T167's checks and the arm's banners (z the rule; c + the preload, the outcome gate and the CPU-room banner).
"""
import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

sys.path.insert(1, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # tools/ (12-04: tools/ is in subfolders)

import _paths  # noqa: E402,F401 -- every tools/* subfolder on sys.path
import effect_gate as EG  # noqa: E402
import analyze_rule_llama3_busy_overloaded as T7  # noqa: E402
import analyze_timing_choice_full_rate as T87  # noqa: E402
import analyze_outcome_gate as T93  # noqa: E402
import analyze_preload_conversation_trace as T98  # noqa: E402  (queue_wait_s)

REGISTRATION = __doc__.split("REGISTERED", 1)[1].strip()
LETTER = "l"
PREFIXES = ("lm_x7", "lm_y7")
LOADS = (("s16b4", "up to 16 offered", ("z", "c")),)
NAME = {"z": "the rule alone", "c": "+ the gated timing choice, pin 0.5, with the CPU-room check"}
BAND = T7.BAND
WAITS_BAR = 100                                   # LMCache's store-path waits in the c arm: fewer than this in both sessions
T211_PREFIXES = ("lm_v7", "lm_w7")                # T211's arms at up to 16: p and w beside z, reported beside
BANNERS = {"z": ("SCHED RULE ACTIVE",),
           "c": ("SCHED RULE ACTIVE", "PREFETCH AT ARRIVAL ACTIVE", "PREFETCH OUTCOME GATE ACTIVE", "PREFETCH CPU ROOM ACTIVE")}
PF = ("pf_sent", "pf_promoted_keys", "pf_admit_cpu_only", "pf_no_room", "pf_cpu_stalls", "pf_skip_cpu_room")
WAIT_LINE = "No eviction candidates found in local cpu backend"
CUT_LINE = "under pressure so choosing to store only"


def lmcache_waits(arm, root=None):
    """(store-path waits for room, stores cut short) -- LMCache's own warning lines in the arm's serve log."""
    t = T7.K._text(arm, root)
    return t.count(WAIT_LINE), t.count(CUT_LINE)


def load_session(prefix, state, kinds, root=None):
    arms = {k: T7.arm(prefix, k, state, root, LETTER) for k in kinds}
    for k, a in arms.items():
        if a["summary"] is None:
            continue
        t = T7.K._text(a["arm"], root)
        a["bad"] += [f"{b} missing" for b in BANNERS[k] if b not in t]
        a["waits"], a["cuts"] = lmcache_waits(a["arm"], root)
        if k == "c":
            a["pf"] = {c: EG._max_counter(t, c) or 0 for c in PF}
            a["counters"] = T87.counters(t); a["gate"] = T93.gate_counters(t)
        a["wait_s"] = T98.queue_wait_s(a["arm"], root)
    bad = [f"{x['arm']}: {'; '.join(x['bad'])}" for x in arms.values() if x["bad"]]
    if bad:
        return {"bad": bad, "arms": arms}
    d = T7.K.paired(arms[kinds[-1]], arms["z"])
    if d is None:
        return {"bad": ["fewer than 30 requests joined"], "arms": arms}
    return dict(bad=[], arms=arms, d=d, means={k: arms[k]["summary"]["ttft_mean"] * 1e3 for k in kinds})


def t211_beside(state, root=None, out=print):
    """T211's p - z and w - z at this load, from its banked arms (two sessions when both are)."""
    for pfx in T211_PREFIXES:
        arms = {k: T7.arm(pfx, k, state, root, LETTER) for k in ("z", "p", "w")}
        if any(a["summary"] is None for a in arms.values()):
            out(f"  T211 {pfx}: not banked (or not all three arms)"); continue
        dp, dw = T7.K.paired(arms["p"], arms["z"]), T7.K.paired(arms["w"], arms["z"])
        if dp is None or dw is None:
            out(f"  T211 {pfx}: fewer than 30 requests joined"); continue
        wz, ww = lmcache_waits(arms["z"]["arm"], root)[0], lmcache_waits(arms["w"]["arm"], root)[0]
        out(f"  T211 {pfx}: plain preload p - z {dp[0]:+,.0f} ms; gated choice w - z {dw[0]:+,.0f} ms; store-path waits z {wz}, w {ww}")


def report(prefixes=PREFIXES, root=None, out=print):
    out(f"T212 REGISTRATION: {REGISTRATION.splitlines()[0]}")
    verdicts = {}
    for state, name, kinds in LOADS:
        out(f"\n######## {name} ({state}), Llama-2")
        ds, waits, ms, qw = [], [], [], []
        for pfx in prefixes:
            s = load_session(pfx, state, kinds, root)
            if s["bad"]:
                out(f"  {pfx}: INVALID or not banked -- {'; '.join(s['bad'])}"); ds.append(None); waits.append(None); continue
            m, a = s["means"], s["arms"]
            out(f"  {pfx}: mean TTFT " + " | ".join(f"{k} {m[k]:,.0f}" for k in kinds) + " ms; mean queue wait "
                + (", ".join(f"{k} {a[k]['wait_s']:.2f} s" for k in kinds if a[k]["wait_s"] is not None) or "no snapshot"))
            out(f"    c - z {s['d'][0]:+,.0f} [{s['d'][1]:+,.0f}, {s['d'][2]:+,.0f}] (n {s['d'][3]})"
                + ("  -- a GAIN beyond the band" if s["d"][0] < -BAND else ""))
            out(f"    LMCache's store-path waits for room: z {a['z']['waits']}, c {a['c']['waits']}; stores cut short: z {a['z']['cuts']}, c {a['c']['cuts']}")
            p, c, g = a["c"]["pf"], a["c"]["counters"], a["c"]["gate"]
            out(f"    the hook: {p['pf_cpu_stalls']} wait(s) counted, {p['pf_skip_cpu_room']} preload(s) refused for a recent one; no room {p['pf_no_room']}; "
                f"the choice preloaded {c['share'] if c['share'] is None else round(c['share'], 2)} of {c['pf_fit_checked']} weighed, refused by the fit "
                f"{c['pf_skip_no_fit']}, by the gate {g['pf_skip_outcome']}; done at admission {g['pf_outcome_done']} / {g['pf_outcome_done'] + g['pf_outcome_late']}")
            ds.append(s["d"][0]); waits.append(a["c"]["waits"]); ms.append(m)
            if a["z"]["wait_s"] is not None:
                qw.append(a["z"]["wait_s"])
        if ms and len(ms) == len(prefixes):
            mean = {k: sum(x[k] for x in ms) / len(ms) / 1e3 for k in kinds}
            out(f"  slide 21's Llama-2 {name} row with the CPU-room choice (two-run means, s): wait {sum(qw) / len(qw) if qw else float('nan'):.2f} | "
                f"rule {mean['z']:.2f} | + timing (CPU room) {mean['c']:.2f} | gain {mean['z'] - mean['c']:+.2f}")
        v1 = T7.verdict(ds, lambda d: d < BAND, lambda d: d >= BAND)
        v2 = T7.verdict(waits, lambda w: w < WAITS_BAR, lambda w: w >= WAITS_BAR)
        verdicts[state] = {"loss": v1, "waits": v2}
        out(f"VERDICT (1, {name}, Llama-2) the loss is removed (c - z < +{BAND:.0f} in both): {v1}")
        out(f"VERDICT (2, {name}, Llama-2) the store path stops waiting (LMCache's waits in c < {WAITS_BAR} in both): {v2}")
        out("  beside, T211 at the same load:")
        t211_beside(state, root, out)
    return verdicts


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("prefixes", nargs="*")
    ap.add_argument("--root", default=None)
    a = ap.parse_args(argv)
    report(tuple(a.prefixes) or PREFIXES, a.root)
    return 0


if __name__ == "__main__":
    sys.exit(main())
