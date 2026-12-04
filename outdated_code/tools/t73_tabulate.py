#!/usr/bin/env python3
"""T73 -- the eviction crash across every banked arm's serve log: who could have hit it, who counted it, who died of it.

Per arm (logs/serve_lmcache_<arm>.log) the reader records
  banner      our crash guard's banner ("LMCACHE EVICTION CRASH GUARD ACTIVE"), i.e. the arm ran with the guard (every arm since 09-08)
  stats       whether the gate's "RLKV-LMCACHE gate stats:" line exists -- the ONLY place the guard's count is printed (the stats
              thread starts in install(), which only a gated arm runs; a plain-LMCache arm with the guard alone prints no count)
  evict_missing_file   the count on the last stats line (absent on the line = 0; None when there is no stats line: UNKNOWN)
  skip_present         put_skip_existing_on on the last stats line (1 = our T54 patch refused re-stores; 0 = upstream's re-store path)
  store_wrapper        admit_offers present: our store-admission wrapper sat on submit_put_task (it changes the interleaving)
  crash       the real traceback, "FileNotFoundError: [Errno 2]" -- NOT the word FileNotFoundError, which the guard's banner carries
  tp2         a Worker_TP1 line: two ranks, two backends, two LRUs in lockstep
Nothing here reads an arm's TTFT. The banner's own sentence mentions FileNotFoundError; a naive grep counts every guarded arm
as a crash (the trap the first pass fell into, 10-11).
"""
import glob
import json
import os
import re
import sys
import time

BANNER = "LMCACHE EVICTION CRASH GUARD ACTIVE"
STATS = "RLKV-LMCACHE gate stats:"
FINAL = re.compile(r"RLKV: crash guard final evict_missing_file=(\d+)")     # T73: the guard's own exit line, printed in EVERY guarded arm
CRASH = re.compile(r"FileNotFoundError: \[Errno 2\]")


def classify_text(text):
    last = None
    for line in text.splitlines():
        if STATS in line:
            last = line
    out = {"banner": BANNER in text, "stats": last is not None, "crash": bool(CRASH.search(text)), "tp2": "Worker_TP1" in text,
           "evict_missing_file": None, "skip_present": None, "store_wrapper": None, "final_line": False}
    finals = FINAL.findall(text)
    if finals:                                       # the guard's exit line (one per worker process): the sum over the ranks
        out["final_line"] = True
        out["evict_missing_file"] = sum(int(v) for v in finals)
    if last is not None:
        m = re.search(r"evict_missing_file=(\d+)", last)
        if not finals:
            out["evict_missing_file"] = int(m.group(1)) if m else 0
        m = re.search(r"put_skip_existing_on=(\d)", last)
        out["skip_present"] = int(m.group(1)) if m else None
        out["store_wrapper"] = "admit_offers=" in last
    return out


def classify_file(path):
    with open(path, errors="replace") as fh:
        row = classify_text(fh.read())
    row["arm"] = os.path.basename(path)[len("serve_lmcache_"):-len(".log")]
    row["date"] = time.strftime("%m-%d", time.localtime(os.path.getmtime(path)))
    return row


def tabulate(paths):
    rows = [classify_file(p) for p in sorted(paths)]
    guarded = [r for r in rows if r["banner"]]
    counted = [r for r in guarded if r["stats"] or r["final_line"]]
    summary = {"serve_logs": len(rows), "guarded": len(guarded), "unguarded": len(rows) - len(guarded),
               "crashed": sorted(r["arm"] for r in rows if r["crash"]),
               "counted": len(counted), "counted_nonzero": sorted((r["arm"], r["evict_missing_file"]) for r in counted if r["evict_missing_file"]),
               "counted_events_total": sum(r["evict_missing_file"] for r in counted),
               "counted_restore_path_upstream": sum(1 for r in counted if r["skip_present"] == 0),
               "counted_restore_refused": sum(1 for r in counted if r["skip_present"] == 1),
               "counted_store_wrapper_on": sum(1 for r in counted if r["store_wrapper"]),
               "guarded_uncounted": len(guarded) - len(counted),
               "guarded_uncounted_tp2": sum(1 for r in guarded if not r["stats"] and r["tp2"]),
               "tp2": sum(1 for r in rows if r["tp2"])}
    return rows, summary


def render(summary):
    s = summary
    lines = ["| class | arms | what it says |", "|---|---|---|",
             f"| serve logs read | {s['serve_logs']} | every LMCache arm with a serve log in logs/ |",
             f"| crashed (the traceback) | {len(s['crashed'])} | {', '.join(s['crashed']) or 'none'}: plain LMCache before the guard |",
             f"| guarded, count printed | {s['counted']} | the gate's stats line or, from T73 on, the guard's own exit line carries the count |",
             f"| ... of which the count is non-zero | {len(s['counted_nonzero'])} | {s['counted_nonzero'] or 'none'}; events in all: {s['counted_events_total']} |",
             f"| ... on upstream's re-store path | {s['counted_restore_path_upstream']} | put_skip_existing_on=0: the same store path that crashed c9/c10 |",
             f"| ... with our store wrapper on the path | {s['counted_store_wrapper_on']} | admission takes disk_lock before each store: the interleaving differs from plain LMCache |",
             f"| guarded, count NEVER printed | {s['guarded_uncounted']} | plain LMCache + the guard alone (no gate, no stats thread): the count is UNKNOWN; {s['guarded_uncounted_tp2']} at TP=2 |",
             f"| unguarded | {s['unguarded']} | before 09-08 or a vLLM-tier arm |"]
    return "\n".join(lines)


def main(argv):
    root = argv[1] if len(argv) > 1 else "logs"
    rows, summary = tabulate(glob.glob(os.path.join(root, "serve_lmcache_lm_*.log")))
    print(render(summary))
    if "--json" in argv:
        print(json.dumps({"summary": summary, "rows": rows}, indent=1, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
