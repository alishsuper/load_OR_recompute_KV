#!/usr/bin/env python3
"""T92 -- what one load costs the others, within one arm: proposition 3's test.

    tools/t92_analysis.py lm_y1 --phase llama              (one session: PENDING)
    tools/t92_analysis.py lm_y1 lm_y2 --phase llama|qwen   (the registered verdict per model)

REGISTERED 2026-10-08, before any arm ran (docs/notes/t92_externality_within_arm_2026-10-08.md).

Why. T138 read the externality off the coin arms between requests (a neighbour's load adds +307 [+183, +432] ms to a request
  on Llama-2 at the anchor load, B=4; -154 on Qwen2.5), and T146 showed its symptom (the rule's few deep-waiting loads on
  Llama-2 cost or save seconds each). Neither is a within-arm, registered measurement. Here the coin's share of loads ALTERNATES
  by request index in blocks of BLOCK requests (P(load) 0.9 in even blocks, 0.1 in odd ones; RLKV_SCHED_COIN_BLOCKS). The
  requests the coin RECOMPUTES sit among many loads in one block and few in the next, inside one arm and one drive state.

  Per arm, on the recomputed requests (class coin_rec) after a WASH_IN of requests at the start of every block (the previous
  block's loads are still in flight): E = mean TTFT(high-share blocks) - mean TTFT(low-share blocks), ms. Null: the same
  statistic under PERMS relabellings of whole blocks (which blocks are "high" is shuffled, the request-to-block map kept), so
  drift within the arm and the per-block correlation of waiting are in the null. Reported with E: its percentile in the null,
  the null's 2.5th and 97.5th percentiles, the loads per block (high / low), the loaded requests' own E (a load among many
  loads vs among few: the drive's contention), and E per extra neighbour load (E over the difference in loads per block).
  LLAMA-2: CONFIRMS "a load costs the requests behind it" if at the ANCHOR load E > 0 and above the null's 97.5th percentile in
    every valid session (two at least). REFUTES it if E <= 0 or inside the null there in every valid session. INCONCLUSIVE
    otherwise. Deep waiting is reported, not judged (the queue's own state is in the gap there).
  QWEN2.5: reported, not judged -- the prediction is E <= 0 (a neighbour's load frees the GPU; T138: -154 and -133 ms).
  VALID per arm: T136's coin validity (banked, the rule and coin banners, measure mode, the worker deciding nothing, a fresh
    split, p in the band, both coin sides, the feed joined) AND the blocks banner with all four per-block counters > 0 and the
    high share above the low share AND the evictor evicted with the device share >= 0.8 (T143) AND at least MIN_PER_SIDE
    recomputed requests on each block type after the wash-in.
"""
from __future__ import annotations

import argparse
import os
import random
import re
import statistics as st
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
import t136_analysis as A  # noqa: E402
import t143_analysis as D  # noqa: E402  (evictor_evicted, device_share)

BLOCK, WASH_IN, PERMS = 50, 10, 2000
LOADS = ("s8", "s32")
ANCHOR = "s8"
# 10-11 (the user: "t92, lower is okay"): the floor was 40 at registration (10-08) and every session came out INVALID on it alone --
# a block that loads 90 % of its hits leaves about 25 recomputed requests, so the floor and the share contradicted each other.
# Lowered to 20 AFTER the eight arms were banked; the note says so, and the verdict is read under the moved floor.
MIN_PER_SIDE, MIN_SESSIONS = 20, 2
WORKLOAD = {"llama": "hiloc4800L", "qwen": "hiloc4800"}
FAM = {"llama": "lx", "qwen": "qx"}
BLK_RE = re.compile(r"RLKV-DEC req=\S*?(rlkv\d{6})\S* .*?class=(coin_load|coin_rec) .*? blk=([HL])")
RID = re.compile(r"rlkv(\d{6})")

REGISTRATION = __doc__.split("REGISTERED", 1)[1].strip()


# T151 (10-11): the magnitude run reads the anchor cell only (--loads s8); its arms carry 3,000 requests. Nothing else moves.
T151 = ("T151 (registered 2026-10-11, docs/notes/t151_t92_magnitude_2026-10-11.md): T92's statistic, null and bar on Llama-2's ANCHOR\n"
        "  cell only, two new sessions (u1, u2), 3,000 requests per arm (60 blocks of 50) at the same 0.9 / 0.1 share. CONFIRMS if E > 0 and\n"
        "  above the null's 97.5th percentile in both sessions; REFUTES if E <= 0 or inside the null in both; INCONCLUSIVE otherwise.")


def cells(prefix, phase, loads=LOADS):
    return [(f"{prefix}{FAM[phase]}_{ld}b4", "x", WORKLOAD[phase], ld, 4) for ld in loads]


def index_of(rid):
    m = RID.search(rid)
    return int(m.group(1)) if m else None


def rows(r, text, block=BLOCK, wash_in=WASH_IN):
    """[(rid, block number, 'H'|'L', loaded?, ttft_ms)] for the coin's requests past the wash-in, joined to the feed by id."""
    blk = {m.group(1): m.group(3) for m in BLK_RE.finditer(text)}
    out = []
    for rid, d in r["dec"].items():
        t = r["feed"].get(rid); i = index_of(rid)
        if t is None or i is None or rid not in blk:
            continue
        if i % block < wash_in:
            continue
        out.append((rid, i // block, blk[rid], d["heads"], t * 1e3))
    return out


def contrast(rows_, loaded=False):
    """E = mean TTFT in H blocks - mean TTFT in L blocks, over the recomputed (or loaded) requests; None under MIN_PER_SIDE."""
    sel = [x for x in rows_ if x[3] == loaded]
    h = [x[4] for x in sel if x[2] == "H"]; l = [x[4] for x in sel if x[2] == "L"]
    if len(h) < MIN_PER_SIDE or len(l) < MIN_PER_SIDE:
        return None
    return st.mean(h) - st.mean(l), len(h), len(l)


def null(rows_, loaded=False, perms=PERMS, seed=92):
    """The contrast under relabellings of whole blocks: returns the sorted list of permuted E values."""
    sel = [x for x in rows_ if x[3] == loaded]
    blocks = sorted({x[1] for x in sel})
    labels = {b: next(x[2] for x in sel if x[1] == b) for b in blocks}
    by_block = {b: [x[4] for x in sel if x[1] == b] for b in blocks}
    rng = random.Random(seed)
    out = []
    labs = [labels[b] for b in blocks]
    for _ in range(perms):
        rng.shuffle(labs)
        h = [v for b, lab in zip(blocks, labs) if lab == "H" for v in by_block[b]]
        l = [v for b, lab in zip(blocks, labs) if lab == "L" for v in by_block[b]]
        if h and l:
            out.append(st.mean(h) - st.mean(l))
    return sorted(out)


def percentile_of(value, dist):
    return sum(1 for x in dist if x < value) / len(dist) if dist else None


def loads_per_block(rows_):
    """(mean loads per H block, mean loads per L block) over the coin's requests past the wash-in."""
    h = {}; l = {}
    for _rid, b, lab, loaded, _t in rows_:
        (h if lab == "H" else l).setdefault(b, 0)
        if loaded:
            (h if lab == "H" else l)[b] += 1
    return (st.mean(h.values()) if h else 0.0), (st.mean(l.values()) if l else 0.0)


def state(e, dist):
    """'confirms' (E > 0 above the null's 97.5th percentile) / 'refutes' (E <= 0 or inside the null) / None."""
    if e is None or not dist:
        return None
    hi = dist[min(len(dist) - 1, int(0.975 * len(dist)))]
    return "confirms" if e[0] > 0 and e[0] > hi else "refutes"


def verdict(states):
    if len(states) < MIN_SESSIONS or any(s is None for s in states):
        return f"PENDING (a verdict needs {MIN_SESSIONS} valid sessions with the anchor cell resolved; has {len([s for s in states if s])})"
    if all(s == "confirms" for s in states):
        return "CONFIRMS -- a load costs the requests behind it on Llama-2 (the recomputed requests are slower in the high-share blocks, above the null, every session)"
    if all(s == "refutes" for s in states):
        return "REFUTES -- no within-arm cost of the others' loads on Llama-2 at the anchor load (E <= 0 or inside the null, every session)"
    return "INCONCLUSIVE"


def session(prefix, phase, root=None, out=print, loads=LOADS):
    arms = [A.read_arm(c, root) for c in cells(prefix, phase, loads)]
    _, bad = A.validity(arms)
    anchor_state = None
    for r in arms:
        if not r["banked"]:
            continue
        p = os.path.join(root or A.ROOT, "logs", f"serve_lmcache_{r['arm']}.log")
        text = open(p, errors="replace").read() if os.path.exists(p) else ""
        if "SCHED COIN BLOCKS ACTIVE" not in text:
            bad.append(f"{r['arm']}: no blocks banner -- the share did not alternate")
        c = {k: A._counter(text, "sched_coin_" + k) for k in ("h_load", "h_rec", "l_load", "l_rec")}
        if not all(c.values()):
            bad.append(f"{r['arm']}: a block type has a side missing {c}")
        elif c["h_load"] / (c["h_load"] + c["h_rec"]) <= c["l_load"] / (c["l_load"] + c["l_rec"]):
            bad.append(f"{r['arm']}: the shares do not alternate {c}")
        if not D.evictor_evicted(r["arm"], root):
            bad.append(f"{r['arm']}: the page-cache evictor did not run or evicted nothing")
        ds = D.device_share(r, root)
        if ds is None or ds[2] < D.DEVICE_SHARE_FLOOR:
            bad.append(f"{r['arm']}: the device share is {'unknown' if ds is None else f'{ds[2]:.2f} < {D.DEVICE_SHARE_FLOOR}'}")
        rw = rows(r, text)
        e = contrast(rw); el = contrast(rw, loaded=True)
        if e is None:
            bad.append(f"{r['arm']}: fewer than {MIN_PER_SIDE} recomputed requests on a block type after the wash-in")
            out(f"  {r['arm']:<14} {r['load']:<4} -- too few recomputed requests per block type --"); continue
        dist = null(rw)
        lh, ll = loads_per_block(rw)
        pct = percentile_of(e[0], dist)
        lo, hi = dist[int(0.025 * len(dist))], dist[min(len(dist) - 1, int(0.975 * len(dist)))]
        st_ = state(e, dist)
        per_load = e[0] / (lh - ll) if lh > ll else float("nan")
        out(f"  {r['arm']:<14} {'anchor' if r['load'] == ANCHOR else 'deep  '} p {r['sched']['p_us']:>4}  E (recomputed, high - low blocks) {e[0]:+,.0f} ms ({e[1]}/{e[2]}), "
            f"null [{lo:+,.0f}, {hi:+,.0f}], percentile {pct:.3f}; loads per block {lh:.0f} / {ll:.0f} -> {per_load:+,.0f} ms per extra neighbour load"
            + ("" if el is None else f"; loaded requests' E {el[0]:+,.0f} ms ({el[1]}/{el[2]})")
            + (f"   -> {st_}" if r["load"] == ANCHOR else "   [deep waiting: reported]"))
        if r["load"] == ANCHOR:
            anchor_state = st_
    word = "VALID" if not bad else "INVALID"
    out(f"== {prefix} ({phase}): {word}" + ("" if not bad else "\n   " + "\n   ".join(bad)))
    return word, anchor_state


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("prefixes", nargs="+")
    ap.add_argument("--phase", required=True, choices=("llama", "qwen"))
    ap.add_argument("--root", default=None)
    ap.add_argument("--loads", default=",".join(LOADS), help="comma list of the loads to read (T151: s8, the anchor only)")
    a = ap.parse_args(argv)
    loads = tuple(x for x in a.loads.replace(" ", ",").split(",") if x)
    assert set(loads) <= set(LOADS) and ANCHOR in loads, f"--loads must name the anchor and only {LOADS}"
    print("(T92) REGISTERED " + REGISTRATION + "\n")
    if loads != LOADS:
        print(T151 + "\n")
    states = []
    for p in a.prefixes:
        word, s = session(p, a.phase, a.root, loads=loads)
        if word == "VALID":
            states.append(s)
        else:
            print(f"   -> {p} is left out of the verdict")
    if a.phase == "llama":
        print(f"\nVERDICT (llama): {verdict(states)}")
    else:
        print("\nQWEN2.5: reported, not judged (the registration judges Llama-2's anchor load)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
