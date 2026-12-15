#!/usr/bin/env python3
"""T280 -- the network tier with a twin (experiments/network_tier/run_twin_network.sh; registration
docs/notes/twin_network_2026-12-07.md, a DRAFT until the pilot).

The cache is three switches away and the competing traffic is on the MIDDLE link only. Arms: w decision 1 + the network tier with
its own view (blind), t the same + the twin's state file, r t in rate mode, o the oracle (the middle link's true counters),
n always recompute, a always load, e the offline estimate. Phase letters: q quiet, t the middle link steadily busy, o the middle
link switching on and off.

  --stamp SERVE_LOG OUT  (the runner, during an arm) follow the engine's log and copy every RLKV-DEC / RLKV-DEVQ line to OUT with
                         the time it appeared in front ("<epoch> <line>"): the hook's lines carry no clock of their own
  --effect-live ARM      during an arm: every t / o phase reached so far has its "TWINNET ON|ONOFF ... phase K" line, and the
                         traffic agent took every command; exit 1 otherwise (the runner ends the arm, no retry)
  --effect ARM           at the arm's end: the same, and the middle link carried the traffic (median rx >= MIN_BUSY_MBPS while
                         the agent's client ran; in an on-off phase the agent switched both ways), and -- arms t and r -- the
                         twin's poller answered (>= 90 % of its records ok)
  --pilot PREFIX         the pilot's summary (arms a w t o r): mean TTFT per phase type; the middle link's and the host's own
                         port's rate by traffic state (is the host blind?); the twin's figure against the true counters; the
                         quiet path's priced rate (-> RLKV_T280_QUIET_MBPS); per arm the share of decisions taken AGAINST the
                         middle link's state and the reaction delay after each switch
  --session P [P ...]    the registered reading, pooled over the named sessions, per phase type and the whole run:
                         R1  t - w  : HELPS if < -2 SE, LEVEL within 2 SE, HURTS if > +2 SE
                         R2  t - the best of n / a / e : LEADS / FOLLOWS / BEHIND (same bar)
                         R3  t - o (described; the oracle is not a deployable arm), and o - w beside it
                         (per request by index, 25-request block bootstrap SE), then the reaction delays; --json FILE writes it
Phase of a request = its index // phase_reqs into the arm's schedule (the driver switches on completions). The reaction delay
after a switch of the middle link = the time until the arm's first decision on a hit with a remote part that FOLLOWS the new
state (busy: the remote part is not loaded; quiet: the hit is loaded whole); "floor" = the time until the first such hit
arrived at all, which no rule can beat. Standard library only."""
import json
import os
import random
import re
import statistics as st
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import analyze_network_tier as S1  # noqa: E402 -- stage 1's reader: the TTFT, feed and server-stats loaders

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
MIN_BUSY_MBPS = 600.0          # the middle link while the competing client runs (10 Gbit/s = 1,250 MB/s)
MIN_TWIN_OK = 0.90
BLOCK = 25
ARMS = ("w", "t", "r", "o", "n", "a", "e")
BASELINES = ("n", "a", "e")
NAME = {"q": "quiet", "t": "steady busy", "o": "on-off", "whole": "whole run"}
START = re.compile(r"DRIVER START schedule=(\S+) phase_reqs=(\d+)")
TW_ON = re.compile(r"TWINNET (ON|ONOFF) at feed \d+ phase (\d+)")
DEC = re.compile(r"^(\d+\.\d+) .*?RLKV-DEC req=cmpl-rlkv(\d+)-\S+ .*?hits=(\d+) hC=(\d+) hS=(\d+) .*?rS_mbps=(\d+) .*?class=(\w+)")
DEVQ_F = re.compile(r" devq=(\d)")
KIND = re.compile(r"v([a-z])_s16b4$")


def lg(root, name):
    return os.path.join(root or REPO, "logs", name)


def schedule_of(arm, root=None):
    """(the schedule's letters, the phase length in requests, the driver's log) -- (None, 200, text) without a DRIVER START."""
    try:
        with open(lg(root, f"cotenant_{arm}.log"), errors="replace") as fh:
            txt = fh.read()
    except OSError:
        return None, 200, ""
    m = START.search(txt)
    return (m.group(1).split(","), int(m.group(2)), txt) if m else (None, 200, txt)


def phase(i, sched, ph):
    k = i // ph
    return sched[k] if sched and k < len(sched) else "q"


# ---------------------------------------------------------------------------------------------- the runner's stamper
def stamp(src, out, poll=0.1, stop=lambda: False):
    """Follow `src` (waiting for it, restarting if it is truncated) and append every decision / flag line to `out` with the
    time it was read in front. Runs until killed (or stop() is true: tests)."""
    pos, buf = 0, b""
    with open(out, "a") as fo:
        while not stop():
            try:
                size = os.path.getsize(src)
            except OSError:
                time.sleep(poll); continue
            if size < pos:
                pos, buf = 0, b""
            if size > pos:
                with open(src, "rb") as fh:
                    fh.seek(pos); chunk = fh.read(size - pos); pos += len(chunk)
                now = time.time()
                buf += chunk
                *lines, buf = buf.split(b"\n")
                for ln in lines:
                    if b"RLKV-DEC " in ln or b"RLKV-DEVQ " in ln:
                        fo.write("%.3f %s\n" % (now, ln.decode("utf-8", "replace")))
                fo.flush()
            else:
                time.sleep(poll)
    return 0


# ---------------------------------------------------------------------------------------------- the arm's side logs
def traffic_events(arm, root=None):
    """The traffic agent's switches during the arm: [{'t', 'state': 'on' | 'off', 'cmd', ...}] in time order."""
    out = []
    try:
        with open(lg(root, f"twin_traffic_{arm}.jsonl")) as fh:
            for ln in fh:
                try:
                    d = json.loads(ln)
                except ValueError:
                    continue
                if isinstance(d, dict) and d.get("state") in ("on", "off") and "t" in d:
                    out.append(d)
    except OSError:
        pass
    return sorted(out, key=lambda d: d["t"])


def switches(events):
    """Only the lines where the traffic really changed (the agent also logs a command that switched nothing)."""
    out, cur = [], "off"
    for ev in events:
        if ev["state"] != cur:
            out.append(ev); cur = ev["state"]
    return out


def traffic_kind(ev):
    """The traffic state a line leads into: 'steady' (on under the command on N), 'on' / 'off' (the halves of an on-off
    command), 'quiet' (off under any other command)."""
    onoff = str(ev.get("cmd", "")).startswith("onoff")
    if ev["state"] == "on":
        return "on" if onoff else "steady"
    return "off" if onoff else "quiet"


def state_at(events, t):
    """The traffic state at time t ('quiet' before the first switch)."""
    cur = "quiet"
    for ev in events:
        if ev["t"] > t:
            break
        cur = traffic_kind(ev)
    return cur


def mid_rates(arm, root=None):
    """[(t0, t1, the middle link's rx MB/s, the host's own port's rx MB/s)] per 1-s sample of the true counters."""
    try:
        with open(lg(root, f"twin_mid_bytes_{arm}.csv")) as fh:
            rows = [ln.strip().split(",") for ln in fh if ln[:1].isdigit()]
    except OSError:
        return []
    out = []
    for a, b in zip(rows, rows[1:]):
        try:
            t0, t1 = float(a[0]), float(b[0])
            if t1 > t0:
                out.append((t0, t1, (int(b[1]) - int(a[1])) / (t1 - t0) / 1e6, (int(b[3]) - int(a[3])) / (t1 - t0) / 1e6))
        except (ValueError, IndexError):
            continue
    return out


def rates_by_state(arm, root=None):
    """{'quiet' | 'steady' | 'on' | 'off': {'mid': [MB/s], 'own': [MB/s]}}; a sample across a switch is dropped."""
    ev = traffic_events(arm, root)
    out = {k: {"mid": [], "own": []} for k in ("quiet", "steady", "on", "off")}
    for t0, t1, mid, own in mid_rates(arm, root):
        if any(t0 < e["t"] <= t1 for e in ev):
            continue
        k = state_at(ev, t0)
        out[k]["mid"].append(mid); out[k]["own"].append(own)
    return out


def poller_records(arm, root=None):
    out = []
    try:
        with open(lg(root, f"twin_poller_{arm}.jsonl")) as fh:
            for ln in fh:
                try:
                    out.append(json.loads(ln))
                except ValueError:
                    continue
    except OSError:
        pass
    return out


def twin_by_state(arm, root=None):
    """The twin's figure for the path (the largest hop usage, MB/s) by the true traffic state, and the share of ok records."""
    ev = traffic_events(arm, root); recs = poller_records(arm, root)
    out = {k: [] for k in ("quiet", "steady", "on", "off")}
    for r in recs:
        if r.get("ok") is True and r.get("hops"):
            out[state_at(ev, r["t"])].append(max(h.get("usage_bps", 0.0) for h in r["hops"]) / 8e6)
    return out, (sum(1 for r in recs if r.get("ok") is True) / len(recs) if recs else None)


def decisions(arm, root=None):
    """The rule's decisions on hits with a remote part: [{'t', 'i', 'cls', 'rs', 'devq'}] in time order (from the stamped copy)."""
    out = []
    try:
        with open(lg(root, f"twin_decisions_{arm}.log"), errors="replace") as fh:
            for ln in fh:
                m = DEC.match(ln)
                if not m or int(m.group(5)) <= 0:
                    continue
                q = DEVQ_F.search(ln)
                out.append({"t": float(m.group(1)), "i": int(m.group(2)), "cls": m.group(7), "rs": int(m.group(6)),
                            "devq": int(q.group(1)) if q else None})
    except OSError:
        pass
    return sorted(out, key=lambda d: d["t"])


def follows(dec, busy):
    """Does a decision follow the middle link's state? Busy: the remote part is not loaded; quiet: the hit is loaded whole."""
    return (dec["cls"] != "all") if busy else (dec["cls"] == "all")


# ---------------------------------------------------------------------------------------------- the checks per arm
def effect(arm, live=False, root=None):
    """(ok, reasons): the middle link followed the schedule (and, at the end, carried the traffic; the twin answered)."""
    sched, ph, txt = schedule_of(arm, root)
    if not sched:
        return False, ["no DRIVER START line in the cotenant log"]
    reasons = []
    if "TWINNET AGENT SILENT" in txt:
        reasons.append("the traffic agent did not take a command (TWINNET AGENT SILENT)")
    if "TWINNET COMMAND NOT WRITTEN" in txt:
        reasons.append("a command could not be written to the agent's control file")
    rows = S1.feed_rows(arm, root)
    reached = min(len(sched), rows // ph + (1 if live else 0))
    seen = {int(k): kind for kind, k in TW_ON.findall(txt)}
    want = {"t": "ON", "o": "ONOFF", "x": "ON", "y": "ON"}   # 12-11: x = the middle link steadily busy and the CPU busy; 12-15: y = the link and the drive
    for k in range(reached):
        if sched[k] in want and seen.get(k) != want[sched[k]] and (not live or k < reached - 1 or rows % ph > 5):
            reasons.append(f"phase {k} ({sched[k]}) has no TWINNET {want[sched[k]]}")
    for k, kind in seen.items():
        if k >= len(sched) or want.get(sched[k]) != kind:
            reasons.append(f"TWINNET {kind} in phase {k}, which is not such a phase")
    if not live:
        by = rates_by_state(arm, root); ev = traffic_events(arm, root)
        if any(s in ("t", "x", "y") for s in sched[:reached]):
            v = by["steady"]["mid"]
            if not v or st.median(v) < MIN_BUSY_MBPS:
                reasons.append(f"the middle link carried a median {st.median(v) if v else 0:.0f} MB/s in its steady-busy phases (< {MIN_BUSY_MBPS:.0f})")
        if any(s == "o" for s in sched[:reached]):
            sw = switches(ev)
            n_on = sum(1 for e in sw if traffic_kind(e) == "on"); n_off = sum(1 for e in sw if traffic_kind(e) == "off")
            v = by["on"]["mid"]
            if n_on < 2 or n_off < 2:
                reasons.append(f"the agent switched {n_on} time(s) on and {n_off} off inside the on-off phases (< 2 each)")
            elif not v or st.median(v) < MIN_BUSY_MBPS:
                reasons.append(f"the middle link carried a median {st.median(v) if v else 0:.0f} MB/s in the on halves (< {MIN_BUSY_MBPS:.0f})")
        m = KIND.search(arm)
        if m and m.group(1) in ("t", "r"):
            _, ok_share = twin_by_state(arm, root)
            if ok_share is None or ok_share < MIN_TWIN_OK:
                reasons.append("the twin's poller answered in %s of its records (< %.0f %%)"
                               % ("none" if ok_share is None else "%.0f %%" % (100 * ok_share), 100 * MIN_TWIN_OK))
    return not reasons, reasons


# ---------------------------------------------------------------------------------------------- reaction to a switch
def reaction(arm, root=None):
    """Per direction ('busy': the middle link turned busy; 'quiet': it cleared): the switches, how many the arm reacted to before
    the next switch, the median delay to the first decision that follows the new state, the median floor (the first hit with a
    remote part at all), the decisions against the state before that, and the median delay of the busy flag where the arm has one."""
    ev = switches(traffic_events(arm, root)); dec = decisions(arm, root)
    out = {}
    if not ev or not dec:
        return out
    end = dec[-1]["t"]
    for want_busy, key in ((True, "busy"), (False, "quiet")):
        delays, floors, flags, wrong, n = [], [], [], 0, 0
        for j, e in enumerate(ev):
            if (e["state"] == "on") != want_busy:
                continue
            t0 = e["t"]; t1 = ev[j + 1]["t"] if j + 1 < len(ev) else end
            if t1 <= t0:
                continue
            n += 1
            win = [d for d in dec if t0 <= d["t"] < t1]
            if win:
                floors.append(win[0]["t"] - t0)
            first = next((d for d in win if follows(d, want_busy)), None)
            if first is not None:
                delays.append(first["t"] - t0)
            wrong += sum(1 for d in win if not follows(d, want_busy) and (first is None or d["t"] < first["t"]))
            fl = next((d for d in win if d["devq"] is not None and d["devq"] == (0 if want_busy else 1)), None)
            if fl is not None:
                flags.append(fl["t"] - t0)
        out[key] = {"switches": n, "reacted": len(delays), "delay_s": st.median(delays) if delays else None,
                    "floor_s": st.median(floors) if floors else None, "against_before": wrong,
                    "flag_reacted": len(flags), "flag_delay_s": st.median(flags) if flags else None}
    return out


def against_state(arm, root=None):
    """{'quiet' | 'steady' | 'on' | 'off': (decisions on hits with a remote part, how many went against the middle link's state)}"""
    ev = traffic_events(arm, root)
    out = {k: [0, 0] for k in ("quiet", "steady", "on", "off")}
    for d in decisions(arm, root):
        k = state_at(ev, d["t"])
        out[k][0] += 1; out[k][1] += 0 if follows(d, k in ("steady", "on")) else 1
    return {k: tuple(v) for k, v in out.items()}


# ---------------------------------------------------------------------------------------------- the readings
def load_session(p, root=None):
    sched, ph = None, 200
    for k in ARMS:
        sched, ph, _ = schedule_of(f"{p}v{k}_s16b4", root)
        if sched:
            break
    return sched, ph, {k: S1.ttft_by_index(f"{p}v{k}_s16b4", root) for k in ARMS}


def paired(data, ka, kb, sel, rng, n):
    """(mean of a - b per request by index, block-bootstrap SE, pairs) pooled over the sessions; None with under 30 pairs."""
    blocks, alld = [], []
    for sched, ph, arms in data.values():
        d = {i: arms[ka][i] - arms[kb][i] for i in arms[ka] if i in arms[kb] and sel(i, sched, ph)}
        alld += list(d.values())
        idx = sorted(d)
        for b0 in range(0, (idx[-1] + 1) if idx else 0, BLOCK):
            bl = [d[i] for i in range(b0, b0 + BLOCK) if i in d]
            if bl:
                blocks.append(bl)
    if len(alld) < 30:
        return None
    bs = [st.mean(v for bl in rng.choices(blocks, k=len(blocks)) for v in bl) for _ in range(n)]
    return st.mean(alld), st.stdev(bs), len(alld)


def verdict(d, low, mid, high):
    if d is None:
        return "RUNNING"
    dm, se, _ = d
    return low if dm < -2 * se else (mid if abs(dm) <= 2 * se else high)


def pooled(sessions, root=None, seed=0, n=2000):
    """{phase type or 'whole': {'means', 'r1': {'d', 'verdict'}, 'r2': {'best', 'd', 'verdict'}, 'r3': {'d'}, 'o_w': {'d'}}}"""
    data = {p: load_session(p, root) for p in sessions}
    rng = random.Random(seed)
    out = {}
    for key in ("q", "t", "o", "whole"):
        sel = (lambda i, s, ph: True) if key == "whole" else (lambda i, s, ph, key=key: phase(i, s, ph) == key)
        means = {}
        for k in ARMS:
            vals = [v for (s, ph, arms) in data.values() for i, v in arms[k].items() if sel(i, s, ph)]
            means[k] = st.mean(vals) if vals else None
        row = {"means": means}
        d1 = paired(data, "t", "w", sel, rng, n)
        row["r1"] = {"d": d1, "verdict": verdict(d1, "HELPS", "LEVEL", "HURTS")}
        base = {k: means[k] for k in BASELINES if means[k] is not None}
        if means["t"] is not None and len(base) == len(BASELINES):
            best = min(base, key=base.get); d2 = paired(data, "t", best, sel, rng, n)
            row["r2"] = {"best": best, "d": d2, "verdict": verdict(d2, "LEADS", "FOLLOWS", "BEHIND")}
        else:
            row["r2"] = {"best": None, "d": None, "verdict": "RUNNING"}
        row["r3"] = {"d": paired(data, "t", "o", sel, rng, n)}
        row["o_w"] = {"d": paired(data, "o", "w", sel, rng, n)}
        out[key] = row
    return out


def _f(v, p=2):
    return "--" if v is None else f"{v:.{p}f}"


def _d(d):
    return "--" if d is None else f"{d[0]:+.2f} +- {d[1]:.2f}"


def reaction_lines(arms, root=None, out=print):
    """arms: [(label, arm name)]. One line per arm and direction."""
    res = {}
    for label, arm in arms:
        r = reaction(arm, root); res[label] = r
        for key in ("busy", "quiet"):
            x = r.get(key)
            if not x:
                continue
            out(f"    {label} after the link turned {key:5s}: reacted to {x['reacted']} of {x['switches']} switches before the next one; "
                f"median delay {_f(x['delay_s'], 1)} s (floor {_f(x['floor_s'], 1)} s: the first hit with a remote part); "
                f"{x['against_before']} decision(s) against the state first; the busy flag followed in {x['flag_reacted']} "
                f"(median {_f(x['flag_delay_s'], 1)} s)")
    return res


def report(sessions, root=None, out=print, n=2000):
    r = pooled(sessions, root, n=n)
    out(f"T280 the network tier with a twin, sessions {' '.join(sessions)} (w own view; t + the twin; o the oracle; n always recompute; "
        f"a always load; e the estimate)")
    for key, row in r.items():
        m = row["means"]
        out(f"  {NAME[key]:11s}: " + "  ".join(f"{k} {_f(m[k])}" for k in ARMS if m[k] is not None))
        out(f"               R1 t - w {_d(row['r1']['d'])} -> {row['r1']['verdict']}"
            + (" (registered)" if key in ("t", "o") else " (described)")
            + f" | R2 t - best ({row['r2']['best']}) {_d(row['r2']['d'])} -> {row['r2']['verdict']}"
            + f" | R3 t - o {_d(row['r3']['d'])}; o - w {_d(row['o_w']['d'])}")
    out("  reaction to the middle link's switches (per session):")
    react = {}
    for p in sessions:
        react[p] = reaction_lines([(f"{p} {k}", f"{p}v{k}_s16b4") for k in ("w", "t", "o", "r")], root, out)
    return {"readings": r, "reaction": react}


def pilot(prefix, root=None, out=print):
    out(f"T280 PILOT {prefix} (a always load; w own view; t + the twin; o the oracle; r the twin in rate mode)")
    res = {}
    for k in ("a", "w", "t", "o", "r"):
        arm = f"{prefix}v{k}_s16b4"
        sched, ph, _ = schedule_of(arm, root)
        t = S1.ttft_by_index(arm, root)
        if not t and not sched:
            continue
        per = {c: [v for i, v in t.items() if phase(i, sched, ph) == c] for c in ("q", "t", "o")}
        by = rates_by_state(arm, root); tw, ok_share = twin_by_state(arm, root)
        med = lambda v: st.median(v) if v else None  # noqa: E731
        row = {"requests": len(t), "ttft": {c: (st.mean(v) if v else None) for c, v in per.items()},
               "mid_mbps": {c: med(v["mid"]) for c, v in by.items()}, "own_mbps": {c: med(v["own"]) for c, v in by.items()},
               "twin_mbps": {c: med(v) for c, v in tw.items()}, "twin_ok_share": ok_share}
        out(f"  {k}: {row['requests']} requests; mean TTFT quiet {_f(row['ttft']['q'])} s, steady busy {_f(row['ttft']['t'])} s, on-off {_f(row['ttft']['o'])} s")
        out(f"     the middle link (true rx, median MB/s): quiet {_f(row['mid_mbps']['quiet'], 0)}, steady busy {_f(row['mid_mbps']['steady'], 0)}, "
            f"on halves {_f(row['mid_mbps']['on'], 0)}, off halves {_f(row['mid_mbps']['off'], 0)} | the host's own port: "
            f"{_f(row['own_mbps']['quiet'], 0)} / {_f(row['own_mbps']['steady'], 0)} / {_f(row['own_mbps']['on'], 0)} / {_f(row['own_mbps']['off'], 0)}")
        out(f"     the twin's figure for the path (median MB/s): {_f(row['twin_mbps']['quiet'], 0)} / {_f(row['twin_mbps']['steady'], 0)} / "
            f"{_f(row['twin_mbps']['on'], 0)} / {_f(row['twin_mbps']['off'], 0)}; its records ok: "
            f"{_f(None if ok_share is None else 100 * ok_share, 0)} %")
        if k != "a":
            ag = against_state(arm, root); row["against_state"] = ag
            rs = [d["rs"] for d in decisions(arm, root) if d["rs"] > 0 and phase(d["i"], sched, ph) == "q"]
            row["priced_quiet_mbps"] = med(rs)
            out("     decisions on hits with a remote part, AGAINST the middle link's state / all: "
                + ", ".join(f"{c} {ag[c][1]}/{ag[c][0]}" for c in ("quiet", "steady", "on", "off"))
                + f"; the quiet path's priced rate (median rS_mbps) {_f(row['priced_quiet_mbps'], 0)} MB/s"
                + (" -> RLKV_T280_QUIET_MBPS" if k == "w" else ""))
            row["reaction"] = reaction_lines([(k, arm)], root, out).get(k)
        res[k] = row
    out("  the bars bind only if the blind rule w reacts late or wrongly when the middle link changes (a real share of its decisions "
        "against the state in the busy and on-off phases, a reaction delay well above the floor) while the oracle o does not -- "
        "otherwise there is nothing for the twin to add, and that is the pilot's finding")
    return res


def main(argv=None):
    a = list(sys.argv[1:] if argv is None else argv)
    if a[:1] == ["--stamp"] and len(a) >= 3:
        return stamp(a[1], a[2])
    if a[:1] in (["--effect"], ["--effect-live"]) and len(a) >= 2:
        ok, why = effect(a[1], live=a[0] == "--effect-live")
        print(f"T280 EFFECT {a[1]}: {'OK' if ok else 'FAIL'}" + ("" if ok else " -- " + "; ".join(why)))
        return 0 if ok else 1
    js = a[a.index("--json") + 1] if "--json" in a and a.index("--json") + 1 < len(a) else None
    if a[:1] == ["--pilot"] and len(a) >= 2:
        r = pilot(a[1])
        if js:
            with open(js, "w") as fh:
                json.dump(r, fh, indent=1, default=str)
        return 0
    if a[:1] == ["--session"] and len(a) >= 2:
        names = [x for x in a[1:] if not x.startswith("--") and x != js]
        r = report(names)
        if js:
            with open(js, "w") as fh:
                json.dump(r, fh, indent=1, default=str)
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main())
