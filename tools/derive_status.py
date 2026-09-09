#!/usr/bin/env python3
"""What the queue's status column SHOULD say, derived from evidence instead of typed (2026-09-08).

WHY. The status column is hand-maintained and it goes stale exactly when things move fastest, which is when the table
matters most. In one afternoon: T56 read "running, arm 2 of 4" an hour after it failed; T58 read "built, awaiting merge"
while it was running; T37c read "queued, hand-started" after it had run and refused. Every one of those was found by the
user reading the table, not by me.

WHAT IT DOES. For each live task it reads the evidence -- is a runner process alive, how many arms have banked, does the
chain log carry a COMPLETE or FAILED marker, is a chain_next waiter holding it, does its script exist -- and reports the
state that follows. By default it only REPORTS, and flags where the stored status disagrees; --apply writes the derived
state in. Detection is the useful half: a tool that silently rewrites the register would replace stale text with
confident text and I would never learn which of my notes had rotted.

DELIBERATELY NOT DERIVED: `notes`. The history is written by hand because it carries reasoning no log contains.
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import re
import subprocess
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _ps():
    try:
        return subprocess.run(["ps", "-eo", "args"], capture_output=True, text=True, timeout=30).stdout
    except (OSError, subprocess.SubprocessError):
        return ""


def stem_for(task_id):
    """The runner prefix a task id maps to: T49c11 -> t49, T37b -> t37.

    09-09: this used the WHOLE lower-cased id, and the docstring claimed "the naming convention every runner
    follows". No runner follows it. Task ids carry a variant suffix (T49c11, T37b, T47qwen) while scripts are named
    for their subject (t49_capacity_matched.sh), so scripts_for() matched nothing for EVERY task, derive() returned
    None for all of them, and the tool reported "no drift (0 live tasks checked)" -- which reads as reassurance and
    means the opposite."""
    m = re.match(r"[Tt](\d+)", str(task_id))
    return f"t{m.group(1)}" if m else str(task_id).lower()


def scripts_for(task_id, task=None):
    """The task's runner: an explicit `runner` field if the record carries one, else scripts/<stem>*.sh."""
    if task and task.get("runner"):
        p = os.path.join(REPO, task["runner"])
        return [p] if os.path.exists(p) else []
    return sorted(glob.glob(os.path.join(REPO, "scripts", f"{stem_for(task_id)}[_.]*.sh"))
                  + glob.glob(os.path.join(REPO, "scripts", f"{stem_for(task_id)}.sh")))


def chain_logs_for(task_id):
    """*_chain.log first, then any other log the task writes.

    09-08: T37c had run and REFUSED, and the deriver reported "built, not yet started" because a launcher that may never
    start a runner writes logs/t37c_launch_<sfx>.log rather than a chain log. A deriver that only knows one naming
    convention is a deriver that confidently misreports every task using the other one."""
    stem = stem_for(task_id)
    chain = sorted(glob.glob(os.path.join(REPO, "logs", f"{stem}*_chain.log")),
                   key=os.path.getmtime, reverse=True)
    other = sorted((p for p in glob.glob(os.path.join(REPO, "logs", f"{stem}*.log"))
                    if not p.endswith("_chain.log")), key=os.path.getmtime, reverse=True)
    return chain + other


def arms_in(script):
    try:
        return len(re.findall(r'^run_guarded\s+"', open(script, errors="ignore").read(), re.M))
    except OSError:
        return 0


def actual_start(task_id, task=None):
    """The time a task ACTUALLY started, from the first timestamped line of its newest chain log.

    09-09: the user, reading table 2: "it was saying that t62 is running and start time is 22:30". T62 had been
    running since 19:45 -- the chain launched it the moment T49 finished, hours before the slot I had written down.
    derive_status checked the STATUS against the logs and never the SCHEDULE, so a row could say "running" and
    "starts at 22:30" in the same line and nothing objected. A schedule nobody reconciles is a schedule that
    describes a plan rather than the machine."""
    logs = chain_logs_for(task_id) if task is None else chain_logs_for(task_id)
    if task and task.get("runner"):
        pass
    for lg in logs:
        try:
            with open(lg, errors="ignore") as fh:
                for line in fh:
                    m = re.match(r"(\d{2}):(\d{2}):(\d{2})\s", line)
                    if m:
                        import datetime
                        d = datetime.date.fromtimestamp(os.path.getmtime(lg))
                        return f"{d:%a %m-%d} {m.group(1)}:{m.group(2)}"
        except OSError:
            continue
    return None


def derive(task, ps_out):
    """The state the evidence supports, or None when nothing is known and the stored text should stand."""
    tid = str(task.get("id", ""))
    stored = str(task.get("status") or "").strip().lower()
    if stored.startswith(("done", "retired", "cancelled", "descoped", "superseded", "blocked")):
        return None                                    # terminal or externally blocked: evidence cannot improve on it

    scripts = scripts_for(tid, task)
    running = [s for s in scripts if f"bash {os.path.relpath(s, REPO)}" in ps_out
               or os.path.relpath(s, REPO) in ps_out and "chain_next" not in ps_out.split(os.path.relpath(s, REPO))[0][-80:]]
    logs = chain_logs_for(tid)

    if logs:
        text = open(logs[0], errors="ignore").read()
        banked = len(re.findall(r"^\s*\d\d:\d\d:\d\d\s+BANKED ", text, re.M))
        total = max((arms_in(s) for s in scripts), default=0)
        if running:
            return f"running, arm {min(banked + 1, total or banked + 1)} of {total}" if total else "running"
        if re.search(rf"=== {tid.upper()} COMPLETE", text):
            return "done"
        if re.search(rf"=== {tid.upper()} NOT RUN", text, re.I):
            return "ran and refused (see notes for why)"
        if re.search(rf"=== {tid.upper()} FAILED", text):
            return (f"{banked} of {total} arms banked; run FAILED" if total else "run FAILED")
        return f"started, {banked} arm(s) banked, no marker yet"

    if running:
        return "running"
    waiting = re.search(rf"chain_next\.sh (\S+) \S+ [^\n]*scripts/{tid.lower()}\S*\.sh", ps_out)
    if waiting:
        return f"chained, waiting on {os.path.basename(waiting.group(1))}"
    if scripts:
        return "built, not yet started"
    return None                                        # no script, no log: a planned task; leave the stored text alone


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true", help="write the derived state into the register")
    ap.add_argument("--quiet", action="store_true", help="print only disagreements (for the hourly report)")
    a = ap.parse_args()
    path = os.path.join(REPO, "data", "task_queue.json")
    q = json.load(open(path))
    ps_out = _ps()
    drift, checked = [], 0
    for t in q["tasks"]:
        d = derive(t, ps_out)
        if d is None:
            continue
        checked += 1
        stored = str(t.get("status") or "").strip()
        if d.lower() != stored.lower():
            drift.append((t["id"], stored, d))
            if a.apply:
                t["status"] = d
        elif not a.quiet:
            print(f"  ok    {t['id']:<9}{stored}")
    for tid, stored, d in drift:
        print(f"  DRIFT {tid:<9}stored '{stored}'  ->  evidence says '{d}'")

    # SCHEDULE drift: a task the evidence calls running, whose recorded start disagrees with its log.
    for t in q["tasks"]:
        if not str(t.get("status", "")).lower().startswith("running"):
            continue
        got = actual_start(t["id"], t)
        if got and t.get("start") and got[-5:] != str(t["start"])[-5:]:
            print(f"  SCHED {t['id']:<9}start says '{t['start']}'  ->  its log started at '{got}'")
            if a.apply:
                t["start"] = got
                drift.append((t["id"], "start", got))
    if checked == 0:
        # 09-09: this printed "no drift (0 live tasks checked)" for months, which reads as a clean bill of health and
        # actually means the tool looked at nothing. A monitor that examines nothing must not report success.
        #
        # 09-10: but "examined nothing" has TWO causes and only one of them is a defect. After the night of 09-09/10
        # every task that owned a runner finished, and what remains is queued, blocked, or waiting on a build -- so
        # there is genuinely nothing to check, and failing there makes the tool cry wolf on a correct queue. The way
        # to tell the two apart without trusting the thing under suspicion is to point the SAME mapping at the tasks
        # that already ran: if it still resolves their runners and logs, stem_for() works and the queue is quiet; if
        # it cannot find even those, the mapping has drifted and this tool is lying exactly as it did before 09-09.
        done = [t for t in q["tasks"]
                if str(t.get("status") or "").strip().lower().startswith(("done", "retired"))]
        resolved = [str(t.get("id", "")) for t in done
                    if scripts_for(str(t.get("id", "")), t) or chain_logs_for(str(t.get("id", "")))]
        live = [str(t.get("id", "")) for t in q["tasks"]
                if not str(t.get("status") or "").strip().lower().startswith(
                    ("done", "retired", "cancelled", "descoped", "superseded"))]
        if done and not resolved:
            print("derive_status: EXAMINED NOTHING, and the same mapping finds no runner or log for ANY of the "
                  f"{len(done)} completed tasks either -- stem_for() has drifted. Check it against the names in "
                  "scripts/ and logs/.")
            return 1
        print(f"queue status: nothing to check -- none of the {len(live)} live tasks owns a runner or a log yet "
              f"(queued, blocked, or awaiting a build). The mapping is sound: {len(resolved)} completed tasks "
              "still resolve to their runners.")
        return 0
    if not drift:
        print(f"queue status: no drift ({checked} live tasks checked against the logs)")
    if a.apply and drift:
        json.dump(q, open(path, "w"), indent=1)
        print(f"applied {len(drift)} correction(s)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
