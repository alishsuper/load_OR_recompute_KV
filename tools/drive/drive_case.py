#!/usr/bin/env python3
"""THE DRIVE CASE: one page, generated from the logs, that answers "can we still use this drive?" (T120, 2026-09-22).

WHY IT EXISTS. The user may buy a replacement tier SSD whenever the old one is finished -- there is no budget blocker -- but the
advisor has to be shown that it IS finished (09-21: "we don't have a blocker to buy a new crucial. but I must prove to my advisor
that we can't use the old one anymore"). Two failure modes are equally bad: replacing a working drive, and discovering on the day
that the evidence was never collected. So the STOP RULE is written down first and evaluated second -- a rule agreed in advance is
a proof; a rule written after the drive dies is an argument.

WHAT THE RULE IS NOT. It is not "the drive passed its rated TBW". Endurance ratings are warranty terms, not failure predictions,
and this project has already watched a drive at 9 % of its rating collapse at the working footprint (the Kingston, 08-30) while
the current one sits at 99 % of its rating and is as fast as the day it was installed. The trigger is the SLOPE of what the drive
DOES under our own I/O, cross-checked against counters it reports itself. TBW appears here as a supporting fact and never fires
alone. Writes are never rationed to protect the drive: the drive exists to be spent (user, 09-20, repeated 09-21).

WHAT IT READS (all of it already on disk, nothing new is measured here):
  logs/nvme_smart/<serial>.csv    the drive's own counters, archived by tools/drive/smart_archiver.sh every 6 h, keyed by serial
  logs/drive_probe/*<serial>*.csv the 400 GB working-footprint replay -- byte-identical parameters every time, so the series
                                  is comparable; baseline_<serial>.csv is the first one ever run on the drive
  sar, via tools/drive/drive_health.py  the per-day share of BUSY samples whose await exceeded 200 ms (rotates after 7 days -- which
                                  is why the SMART archive exists at all)
  logs/.substrate_void_*          arms the in-arm drive keeper voided BY SUBSTRATE: the consequence for the research
  data/arm_substrate.json         model, serial and rating, by drive; identity is model+serial, never the kernel device name

Usage:  tools/drive/drive_case.py [--drive crucial] [--out logs/drive_case_<date>.md] [--quiet]
Exit 0 whatever the verdict -- this reports, it never gates. tools/guards/drive_gate.py is what refuses a launch.
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import glob
import json
import os
import sys

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(REPO, "tools"))
import _paths  # noqa: E402,F401 -- every tools/* subfolder on sys.path (12-04)

SMART_DIR = os.path.join(REPO, "logs", "nvme_smart")
PROBE_DIR = os.path.join(REPO, "logs", "drive_probe")

# The stop rule, as proposed to the user on 09-21 (handout section 7). Changing a number here changes the published rule, so
# each one carries where it came from.
HARD = {
    "critical_warning": ("!= 0", lambda v: v != 0),
    "media_errors": ("> 0", lambda v: v > 0),
    "spare": ("<= 10 %", lambda v: v <= 10),
    "pct_used": (">= 100 %", lambda v: v >= 100),
}
PERF_FAILS_NEEDED = 2          # two probe failures, >= 12 h apart, the second after TRIM and an idle period
PERF_GAP_S = 12 * 3600
VOIDS_NEEDED = 2               # arms voided by the in-arm drive keeper: the research is blocked, not just a benchmark


# --------------------------------------------------------------------------------------------------- reading what exists
def drive_record(name):
    with open(os.path.join(REPO, "data", "arm_substrate.json")) as fh:
        reg = json.load(fh)["drives"]
    if name not in reg:
        raise SystemExit("unknown drive %r; the registry knows %s" % (name, ", ".join(sorted(reg))))
    return reg[name]


def smart_series(serial):
    """Every archived SMART row for this serial, oldest first. Numeric fields as ints/floats, missing ones as None."""
    path = os.path.join(SMART_DIR, "%s.csv" % serial)
    if not os.path.exists(path):
        return []
    rows = []
    with open(path) as fh:
        for r in csv.DictReader(fh):
            out = {"iso": r.get("iso", ""), "t": int(float(r["t"])), "dev": r.get("dev", "")}
            for k in ("pct_used", "spare", "spare_thresh", "media_errors", "critical_warning",
                      "unsafe_shutdowns", "power_on_hours", "data_units_written", "temp_c"):
                v = r.get(k, "")
                out[k] = int(v) if v not in ("", None) else None
            out["tb_written"] = float(r["tb_written"]) if r.get("tb_written") else None
            rows.append(out)
    return sorted(rows, key=lambda r: r["t"])


VOIDED = os.path.join(REPO, "data", "drive_probe_voided.json")


def voided_probes(path=None):
    """{csv basename: reason} -- probes kept on record but not counted by the rule (10-05, the user's word): a probe is
    voided only when it did not measure the registered condition, never because it failed. A missing file voids nothing."""
    try:
        with open(path or VOIDED) as fh:
            return {k: (v.get("why") or "no reason given") for k, v in json.load(fh).get("probes", {}).items()}
    except (OSError, ValueError):
        return {}


def probe_series(serial):
    """Every probe ever run on this drive, oldest first, analysed against its own baseline."""
    import tier_replay as tr
    voided = voided_probes()
    base_path = os.path.join(PROBE_DIR, "baseline_%s.csv" % serial)
    base = tr.analyze(base_path) if os.path.exists(base_path) else None
    out = []
    for p in sorted(glob.glob(os.path.join(PROBE_DIR, "%s_*.csv" % serial))):
        try:
            t = int(os.path.basename(p).rsplit("_", 1)[1].split(".")[0])
        except (IndexError, ValueError):
            t = int(os.path.getmtime(p))
        try:
            r = tr.analyze(p)
        except Exception as exc:                                      # a truncated probe must not sink the page
            out.append({"t": t, "path": p, "error": str(exc)})
            continue
        if not r.get("n"):
            out.append({"t": t, "path": p, "error": "no steady windows"})
            continue
        rec = {"t": t, "path": p, "p25": r["p25_gbps"], "mean": r["mean_gbps"], "p75": r["p75_gbps"],
               "slow": r["slow_share"], "n": r["n"], "passed": None, "is_baseline": False,
               "void": voided.get(os.path.basename(p))}
        if base:
            import drive_gate as dg
            rec["passed"] = (r["p25_gbps"] >= dg.PROBE_P25_FLOOR * base["p25_gbps"]
                             and r["slow_share"] <= max(dg.PROBE_STALL_CEIL, 2.0 * base["slow_share"]))
            rec["is_baseline"] = abs(r["p25_gbps"] - base["p25_gbps"]) < 1e-9 and r["n"] == base["n"]
        out.append(rec)
    return out, base


def voided_arms():
    """Arms the in-arm drive keeper ended BY SUBSTRATE. The marker is written beside the arm, so it survives the log."""
    return sorted(os.path.basename(p)[len(".substrate_void_"):]
                  for p in glob.glob(os.path.join(REPO, "logs", ".substrate_void_*")))


def slow_fractions(days=7):
    """The tier's per-day slow-sample share, via the gate's OWN resolver.

    Not re-derived here on purpose. sar labels a device by today's name table and the kernel swapped nvme0/nvme1 on 09-08 and
    again on 09-14, so asking for "nvme0n1" over a week of history silently mixes two drives. drive_gate.tier_days() already
    reads the tier as whichever name was BUSY that day; a second implementation of that would be a second thing to get wrong."""
    try:
        import drive_gate as dg
        import drive_ident as di
        now = di.tier_now()                      # 12-16: only the drive the tier is on now, from the moment it moved there
        return dg.tier_days(days=days, dev=os.path.basename(now["device"]) or None, since=now["since"])
    except Exception:
        return []


# ------------------------------------------------------------------------------------------------------- the verdict
def verdict(smart, probes, voids, rating_tb):
    """(state, headline, findings). Pure: everything it judges is passed in, so the rule can be tested without a drive.

    REPLACE -- a hard counter tripped, or the performance tier fired.  WATCH -- something is moving but nothing has fired.
    KEEP    -- no tier fired: by the user's own rule a working drive is not replaced."""
    f = {"hard": [], "performance": None, "consequence": None, "supporting": None}
    # Sorted HERE and not left to the caller: the counters are judged at their LATEST value, and a page that judged a drive on
    # whichever row happened to be last in a list would be wrong silently, in the direction of keeping a failed drive.
    smart = sorted(smart, key=lambda r: r.get("t", 0))
    probes = sorted(probes, key=lambda r: r.get("t", 0))
    latest = smart[-1] if smart else None

    if latest:
        for field, (text, trips) in HARD.items():
            v = latest.get(field)
            if v is None:
                f["hard"].append((field, None, text, None))
            else:
                f["hard"].append((field, v, text, bool(trips(v))))

    # a VOIDED probe did not measure the registered condition (data/drive_probe_voided.json): on record, never counted
    fails = [p for p in probes if p.get("passed") is False and not p.get("void")]
    # 11-03: the rule is "fails twice ... the second after TRIM and an idle period" -- a failure the drive recovered from (a PASS
    # after it) is a transient, not the first of two. The tier fires only when the LAST two counted probes both failed, >= 12 h apart.
    # (Before 11-03 any two failures counted: 09-24 and 10-30 each passed again within hours, and the page printed FIRED.)
    counted = [p for p in probes if not p.get("void") and p.get("passed") is not None]
    last_two = counted[-2:]
    if (len(last_two) == 2 and all(p.get("passed") is False for p in last_two)
            and (last_two[-1]["t"] - last_two[-2]["t"]) >= PERF_GAP_S):
        f["performance"] = (True, "the last two probes both failed, %.1f h apart" % ((last_two[-1]["t"] - last_two[-2]["t"]) / 3600.0))
    elif fails:
        f["performance"] = (False, "%d probe failure(s), each passed again afterwards -- the rule needs the last %d to fail, >= 12 h apart, the second after TRIM and idle"
                            % (len(fails), PERF_FAILS_NEEDED))
    else:
        ok = [p for p in probes if p.get("passed") is not False and "error" not in p]
        f["performance"] = (False, "no probe has failed (%d probe(s) on record)" % len(ok))

    f["consequence"] = (len(voids) >= VOIDS_NEEDED,
                        "%d arm(s) voided by substrate (rule: %d)" % (len(voids), VOIDS_NEEDED))

    if latest and latest.get("tb_written") is not None and rating_tb:
        tb = latest["tb_written"]
        f["supporting"] = (tb >= rating_tb, "%.2f TB written of a %d TBW rating (%.0f %%)"
                           % (tb, rating_tb, 100.0 * tb / rating_tb))

    hard_trip = [x for x in f["hard"] if x[3]]
    if hard_trip:
        return "REPLACE", "a hard counter has tripped: " + ", ".join("%s = %s" % (x[0], x[1]) for x in hard_trip), f
    if f["performance"][0]:
        return "REPLACE", "the drive fails its own working-footprint probe: " + f["performance"][1], f
    watch = []
    if f["consequence"][0]:
        watch.append(f["consequence"][1])
    if f["supporting"] and f["supporting"][0]:
        watch.append(f["supporting"][1])
    if [p for p in probes if p.get("passed") is False]:
        watch.append(f["performance"][1])
    if watch:
        return "WATCH", "; ".join(watch), f
    return "KEEP", "no tier of the stop rule has fired: the drive is working, and a working drive is not replaced", f


# --------------------------------------------------------------------------------------------------------- the page
def burn(smart):
    """(TB/day, days of record) from the archived series -- the SLOPE, which is the only thing a single reading cannot give."""
    pts = [r for r in smart if r.get("tb_written") is not None]
    if len(pts) < 2:
        return None, 0.0
    span_d = (pts[-1]["t"] - pts[0]["t"]) / 86400.0
    if span_d <= 0:
        return None, 0.0
    return (pts[-1]["tb_written"] - pts[0]["tb_written"]) / span_d, span_d


def render(name, rec, smart, probes, base, voids, fracs, state, headline, f):
    serial, rating = rec.get("serial", "?"), rec.get("tbw")
    today = dt.date.today().isoformat()
    L = ["# The tier drive: is it finished? (%s, generated by `tools/drive/drive_case.py`)" % today, "",
         "*Drive: %s %s, serial `%s`, rated %s TBW. Every number below comes from a log in this repository and the page can"
         % (name, rec.get("model", "?"), serial, rating),
         "be regenerated in a second. Nothing here is measured at generation time.*", "",
         "## Verdict: **%s**" % state, "", headline, ""]

    L += ["## 1. The stop rule, and where the drive stands against it", "",
          "*Proposed 2026-09-21, before any tier fired. A rule agreed in advance is a proof; a rule written afterwards is an"
          " argument.*", "",
          "| tier | condition | today |", "|---|---|---|"]
    hard_cells = []
    for field, v, text, trip in f["hard"]:
        hard_cells.append("%s %s%s" % (field, "?" if v is None else v, " **TRIPPED**" if trip else ""))
    L.append("| HARD — any one | `critical_warning` ≠ 0, `media_errors` > 0, `available_spare` ≤ 10 %%, `percentage_used`"
             " ≥ 100 %% | %s |" % (", ".join(hard_cells) if hard_cells else "no SMART archived yet"))
    L.append("| PERFORMANCE — the likely one | the 400 GB footprint probe FAILS twice, ≥ 12 h apart, the second after TRIM and"
             " an idle period | %s%s |" % ("**FIRED** — " if f["performance"][0] else "", f["performance"][1]))
    L.append("| CONSEQUENCE — supports the above | ≥ 2 arms VOIDED by the in-arm drive keeper | %s%s |"
             % ("**FIRED** — " if f["consequence"][0] else "", f["consequence"][1]))
    if f["supporting"]:
        L.append("| SUPPORTING FACT — never a trigger alone | past the rated endurance | %s |" % f["supporting"][1])
    L += ["", "The endurance rating is deliberately the weakest line. This project has already watched a drive collapse at the"
              " working footprint",
          "at 9 % of its rating (the Kingston, 08-30), so the rating predicts neither failure nor survival: it is a warranty"
          " term. What fires", "the rule is the slope of what the drive DOES.", ""]

    L += ["## 2. What the drive says about itself", ""]
    if smart:
        L += ["| when | % used | spare (thr) | media err | crit warn | unsafe shutdowns | TB written | temp |",
              "|---|---|---|---|---|---|---|---|"]
        shown = smart if len(smart) <= 8 else [smart[0]] + smart[-6:]
        if len(smart) > 8:
            L.append("| … %d earlier row(s) … | | | | | | | |" % (len(smart) - 7))
        for r in shown:
            L.append("| %s | %s | %s (%s) | %s | %s | %s | %s | %s |"
                     % (r["iso"][:16].replace("T", " "), r["pct_used"], r["spare"], r["spare_thresh"],
                        r["media_errors"], r["critical_warning"], r["unsafe_shutdowns"],
                        "%.2f" % r["tb_written"] if r["tb_written"] is not None else "?",
                        "%s °C" % r["temp_c"] if r["temp_c"] is not None else "?"))
        rate, span = burn(smart)
        L.append("")
        if rate is not None and span >= 1.0:
            L.append("Written at **%.1f TB/day** over the %.1f days on record." % (rate, span))
            if rating and smart[-1]["tb_written"] is not None and rate > 0:
                left = rating - smart[-1]["tb_written"]
                L.append("That is %.1f TB from the %d TBW rating, i.e. about %.1f day(s) — which changes nothing on its own"
                         " (see tier SUPPORTING above)." % (left, rating, max(left, 0) / rate))
        else:
            L.append("*Not enough archived rows yet to state a slope. `tools/drive/smart_archiver.sh` samples every 6 h; a rate needs"
                     " a day, a trend needs a week.*")
        if smart[-1].get("power_on_hours") and smart[-1].get("tb_written"):
            mbps = smart[-1]["tb_written"] * 1e6 / max(smart[-1]["power_on_hours"] * 3600.0, 1)
            if mbps > 400:
                L += ["", "**One counter on this drive is not trustworthy.** It reports %.2f TB written against %d power-on"
                      " hours, i.e. %.0f MB/s"
                      % (smart[-1]["tb_written"], smart[-1]["power_on_hours"], mbps),
                      "sustained for every hour it has ever been powered. One of those two counters is wrong on this model, so"
                      " no argument here rests", "on a ratio taken at a single instant — only on slopes of the same counter"
                      " over days."]
    else:
        L.append("*No SMART archived yet for this serial. `tools/drive/smart_archiver.sh` writes `logs/nvme_smart/%s.csv`.*" % serial)

    L += ["", "## 3. What the drive DOES: the 400 GB working-footprint probe", "",
          "*The tier's own I/O pattern — 32 threads, 8 MB O_DIRECT create/read/unlink over a 400 GB footprint, the tier's own"
          " size — run alone,*", "*with no GPU and no engine, byte-identical every time. This is the test that caught the"
          " Kingston.*", ""]
    if probes:
        L += ["| when | p25 GB/s | mean | p75 | slow windows | windows | verdict |", "|---|---|---|---|---|---|---|"]
        for p in probes:
            when = dt.datetime.fromtimestamp(p["t"]).strftime("%Y-%m-%d %H:%M")
            if "error" in p:
                L.append("| %s | — | — | — | — | — | unreadable: %s |" % (when, p["error"]))
                continue
            v = "BASELINE" if p["is_baseline"] else ("PASS" if p["passed"] else "**FAIL**" if p["passed"] is False else "—")
            if p.get("void"):
                v = "VOID (%s)" % v.strip("*").lower()
            L.append("| %s | %.2f | %.2f | %.2f | %.0f %% | %d | %s |"
                     % (when, p["p25"], p["mean"], p["p75"], 100 * p["slow"], p["n"], v))
        for p in probes:
            if p.get("void"):
                L += ["", "*VOID, %s — kept on record, not counted by the rule: %s*"
                      % (dt.datetime.fromtimestamp(p["t"]).strftime("%Y-%m-%d %H:%M"), p["void"])]
        if base:
            L += ["", "Baseline p25 **%.2f GB/s**; a probe passes at ≥ 60 %% of it (%.2f GB/s) with ≤ max(10 %%, 2×%.0f %%)"
                  " slow windows." % (base["p25_gbps"], 0.6 * base["p25_gbps"], 100 * base["slow_share"])]
        if len(probes) < 3:
            L += ["", "*Only %d probe(s) on record: the series is short because probes run when the gate asks for one. A line"
                  " persuades where a point does not.*" % len(probes)]
    else:
        L.append("*No probe on record for this serial.*")

    L += ["", "## 4. Consequences for the research", ""]
    L.append("Arms voided by substrate: **%d**%s." % (len(voids), (" — " + ", ".join(voids)) if voids else ""))
    if fracs:
        L += ["", "Per-day share of BUSY samples with await > 200 ms, read as whichever kernel name the tier wore that day"
              " (sysstat keeps", "seven days and rotates — which is the other reason the SMART archive exists):", ""]
        L.append(" | ".join("**%s** %.0f %% of %d busy (%.0f MB/s)" % (d, pct, n, mb) for d, n, pct, mb in fracs))
        L += ["", "*This is the amber light, and it is answered by a probe, not by reading it: a fraction rises with how hard"
              " we drive the tier*", "*as much as with the drive's health. The gate asks for a probe at 40 % on the latest busy"
              " day, or 30 % on two.*"]
    L += ["", "## 5. If it is replaced", "",
          "A 2 TB part (the 09-09 note). Nothing is bought while the drive passes its probe, and writes are never rationed to"
          " postpone that day:", "the drive exists to be spent. The one question this page answers is WHEN TO STOP, and today"
          " the answer is above.", ""]
    return "\n".join(L) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--drive", default="crucial", help="key in data/arm_substrate.json (default: crucial, the tier)")
    ap.add_argument("--out", default=None, help="write the page here (default: stdout)")
    ap.add_argument("--quiet", action="store_true", help="print only the verdict line")
    a = ap.parse_args(argv)

    rec = drive_record(a.drive)
    serial = rec["serial"]
    smart = smart_series(serial)
    probes, base = probe_series(serial)
    voids = voided_arms()
    fracs = slow_fractions()
    state, headline, f = verdict(smart, probes, voids, rec.get("tbw"))

    if a.quiet:
        print("drive case %s (%s): %s -- %s" % (a.drive, serial, state, headline))
        return 0
    page = render(a.drive, rec, smart, probes, base, voids, fracs, state, headline, f)
    if a.out:
        with open(a.out, "w") as fh:
            fh.write(page)
        print("drive case %s (%s): %s -- %s\nwritten to %s" % (a.drive, serial, state, headline, a.out))
    else:
        sys.stdout.write(page)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
