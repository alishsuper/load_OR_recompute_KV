#!/usr/bin/env python3
"""The 'summary' magic word: five tables from the data files (key experiments, queue, claims, risks, ten closest works).
Read-only. Columns follow each file's `_render` note: table 2 has no '#' column and a START column beside ETA."""
import json
import re
import sys


def cut(s, n):
    """One markdown cell: collapse whitespace, ESCAPE PIPES, then truncate.

    09-07 23:45: six cells carried a bare "|" -- absolute-value bars (|fixed minus adaptive| <= 100 ms, T33/T34a/T46/
    T47qwen) and a conditional probability (P(reuse | k), T55). Markdown reads each as a column delimiter, so those rows
    rendered with the wrong number of columns and their text landed under the wrong headings. Every cell escapes now.
    """
    s = " ".join(str(s or "").split()).replace("|", "\\|")
    return s if len(s) <= n else s[: n - 1] + "…"


PLAIN = (("FALSIFIER TRIPPED", "FAIL CONDITION MET"), ("FALSIFIERS", "FAILS IF"), ("FALSIFIER", "FAILS IF"),
         ("falsifiers", "fail conditions"), ("falsifier", "fail condition"))   # user 09-04: plain words in the summary


def plain(text):
    for a, b in PLAIN:
        text = text.replace(a, b)
    return text


_SLOT = re.compile(r"\b(\d{2})-(\d{2})\b(?:[^0-9\n]{0,20}?~?(\d{1,2}):(\d{2}))?")

RETIRED_PREFIXES = ("CANCELLED", "DESCOPED", "RETIRED", "SUPERSEDED", "WITHDRAWN")

def is_retired_or_done(t):
    # 09-08: the status column was split into a short STATE plus a notes field, and the short states are lower case.
    # Matching upper-case prefixes would have quietly let every retired task back into the queue.
    st = str(t.get("status", "")).strip().lower()
    return (st.startswith("done") or t.get("cancelled") or t.get("priority") == "retired"
            or st.startswith(tuple(k.lower() for k in RETIRED_PREFIXES)))


def is_live(t):
    """One definition of "live", shared with tests/test_task_queue_rules.py. It drifted once: the tests knew only
    "done" and `cancelled`, so a RETIRED task stayed in their idea of the queue and blew up on RANK["retired"], while
    the table had already dropped it. Two notions of which rows are real is one too many."""
    return not is_retired_or_done(t) and "order" in t


def _run_order_key(t):
    """Sort the queue by WHEN IT RUNS, not by a hand-kept order field (user, 09-08). A queue you read to find out
    what happens next should be in that order.

    Read the cell the way the user reads it: the FIRST date in START, plus a time if one is attached to that same
    date. That means a START cell must LEAD with its next action -- T66 used to open "Stage A DONE Tue 09-08" while
    its next action was Thursday, and sorted two days early. The fix belongs in the cell, not in a cleverer parser,
    because a row whose text disagrees with its position is wrong on the page even when the sort is 'right'.
    Undated tasks -- blocked, or conditional on another result -- sort last: they are not in the sequence yet."""
    m = _SLOT.search(str(t.get("start") or ""))
    if not m:
        return (9, 99, 99, 9999, float(t.get("order", 99)))
    hh, mm = m.group(3), m.group(4)
    return (0, int(m.group(1)), int(m.group(2)),
            int(hh) * 60 + int(mm) if hh is not None else 0, float(t.get("order", 99)))


_sort_key_for_test = _run_order_key   # named for tests: the run-order contract is worth asserting directly


def main(width=150):
    q = json.load(open("data/task_queue.json")); c = json.load(open("data/claims_context.json"))["claims"]
    r = json.load(open("data/risk_register.json"))["risks"]; w = json.load(open("data/related_top10.json"))["works"]
    out = []
    out.append("### 1. Key experiments and proofs (banked)")
    out.append("| task | passes if / fails if | result |"); out.append("|---|---|---|")
    for t in q["tasks"]:
        # 09-10: this matched status == "done" EXACTLY while is_live() uses startswith("done"), so a task marked
        # "done -- registered FAIL: ..." dropped out of table 1 AND table 2 -- three of the day's results (T74,
        # T75, T77) were absent from the summary the user asked for. One notion of done, the same one is_live uses.
        if str(t.get("status", "")).strip().lower().startswith("done") and t.get("result") and not t.get("cancelled"):
            # 09-08: the two halves were joined and THEN truncated at 170, so any task with a long passes_if lost its
            # fails_if entirely -- T49's row showed no fail condition at all. Truncate each half separately: a
            # registration that shows only what would confirm it is exactly the shape this table exists to prevent.
            cond = (f"passes if {cut(t.get('passes_if') or '?', 95)}"
                    f" / fails if {cut(t.get('fails_if') or '?', 95)}")
            out.append(f"| {t['id']} {cut(t.get('title',''), 60)} | {cond} | {cut(t['result'], width)} |")
    out.append(""); out.append("### 2. Task queue (P1 → P2 → P3; confirmed parallel exceptions above)")
    out.append("| id | pri | status | task | START | ETA | claim | risk |"); out.append("|---|---|---|---|---|---|---|---|")
    # USER 09-07: a cancelled task (T51, the deck for the cancelled 09-11 meeting) shows in NEITHER table.
    # 09-08: the filter knew only "done" and CANCELLED, so a RETIRED task (T45) and a DESCOPED one (T47llama) kept
    # appearing as live work in the queue. A task that will not run must not occupy a row that implies it will.
    live = [t for t in q["tasks"] if is_live(t)]

    for t in sorted(live, key=_run_order_key):
        # 09-08: status is a short STATE now and `notes` carries the history. The queue shows the state; the notes
        # are read from the register when a row needs explaining, and are not flattened into an unreadable cell.
        out.append(f"| {t['id']} | {t.get('priority','')} | {cut(t.get('status',''), 60)} | {cut(t.get('title',''), 70)} | {cut(t.get('start',''), 46)} | {cut(t.get('eta_end',''), 34)} | {cut(','.join(t.get('claims',[]) or []), 12)} | {cut(','.join(str(x) for x in (t.get('risks',[]) or [])), 10)} |")
    out.append(""); out.append("### 3. Claims register (sorted by weight in the paper; withdrawn last)")
    out.append("| rank | nov | id | role | claim | vs related work (what we improve / fix / do better) | status | gap |"); out.append("|---|---|---|---|---|---|---|---|")
    # USER 09-07: order by paper_rank (how much the claim carries the paper), withdrawn claims at the bottom.
    # novelty_rank stays as its own column: the two orders differ on purpose (C7 novelty 2 -> bottom; C5 novelty 10 -> paper 4).
    for k, v in sorted(c.items(), key=lambda kv: (kv[1].get("status_code") == "WITHDRAWN", kv[1].get("paper_rank", 99))):
        out.append(f"| {v.get('paper_rank','')} | {v.get('novelty_rank','')} | {k} | {cut(v.get('role',''), 22)} | {cut(v.get('claim',''), 60)} | {cut(v.get('improves',''), width)} | {cut(v.get('status_code',''), 60)} | {cut(v.get('gap',''), 70)} |")
    out.append(""); out.append("### 4. Risk register (P1 first, then P2, P3, closed; by id within a priority -- user, 09-11)")
    out.append("| id | pri | risk | state |"); out.append("|---|---|---|---|")
    _PRI = {"P1": 0, "P2": 1, "P3": 2}
    for x in sorted(r, key=lambda x: (_PRI.get(str(x.get("priority", "")).strip(), 9), int(str(x.get("id", "0")) or 0))):
        out.append(f"| {x['id']} | {x.get('priority','')} | {cut(x.get('risk',''), 70)} | {cut(x.get('state',''), 110)} |")
    out.append(""); out.append("### 5. The ten closest works (no public code except where marked)")
    out.append("| # | work | venue | tiers | our delta |"); out.append("|---|---|---|---|---|")
    for x in w:
        code = " + code" if x.get("code") and not str(x.get("code")).lower().startswith(("none", "not")) else ""
        pr = "✓" if x.get("peer_reviewed") else "⚠"
        out.append(f"| {x['rank']} | {cut(x['name'], 45)} | {pr} {cut(x.get('cite',''), 40)}{code} | {cut(x.get('tiers',''), 50)} | {cut(x.get('delta',''), 120)} |")
    return plain("\n".join(out))


if __name__ == "__main__":
    print(main(int(sys.argv[1]) if len(sys.argv) > 1 else 150))
    sys.exit(0)


