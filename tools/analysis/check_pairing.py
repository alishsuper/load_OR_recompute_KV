"""Pairing-validity gate: is a paired comparison between two arms trustworthy?

Born 2026-08-21 from the traversal-divergence discovery: two arms that walk the
same indices at different wall-clock speeds compare different engine states,
and heavy-tailed stalls (the 600s deferral family) drive exactly that. Every
paired analysis should pass this gate BEFORE its delta is quoted.

Checks:
  1. index/prefix alignment   (pairing is by index; keys must match)
  2. error rates per arm      (errors are excluded rows AND stall events)
  3. stall census             (inter-issue gaps >stall_s; total stall time)
  4. traversal divergence     (wall-time gap at matched quantile indices)
  5. COMPARABILITY            (added 2026-08-27) — when the arms ran, under what code,
     and whether more than one variable differs between them.

Check 5 exists because checks 1-4 all PASSED on `belady_rec_v4` vs `bypass_v4c` for four
days, while those arms were 14 h apart inside a post-outage window in which an identical
config later re-measured 3,710 ms faster. Two of the week's five claim reversals came from
comparing arms across time, and nothing here looked. Alignment is not comparability.

Usage: PYTHONPATH=. python tools/analysis/check_pairing.py A.json B.json [--max-div-min 30]
Levels: FAIL (verdict FAIL) · WARN (verdict WARN) · NOTE (informational, verdict
unchanged — used where the RECORD is incomplete rather than the comparison defective).
Exit: 0 PASS/WARN, 2 FAIL.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import re
import sys
from datetime import datetime, timedelta


def _rows(path: str):
    return json.load(open(path))["results"]


def _prov(path):
    """Provenance if the arm carries it; otherwise fall back to file mtime, flagged as
    inferred. mtime is NOT reliable: a salvaged partial (trough_low2) had a post-outage
    mtime over pre-outage data, which put it in the wrong era."""
    try:
        s = json.load(open(path))["summary"]
    except Exception:
        return {}, "unreadable"
    p = s.get("provenance") or {}
    if p.get("epoch"):
        # 12-13: tools/run/rebuild_provenance.py rebuilt the stamps of the arms whose start stamp failed to import
        # (12-05 .. 12-12). Their fields are real, but every report must say they were rebuilt, never "stamped".
        return p, ("rebuilt" if p.get("stamped_at") == "rebuilt" else "stamped")
    import os
    return {"epoch": os.path.getmtime(path), "config": {}}, "inferred-from-mtime"


# Files whose change makes two arms different experiments. Docs, slides, tests, runner
# scripts and analysis tools do not: they never execute inside the engine or the client.
SERVING_PATH_PREFIXES = ("run_baseline.sh", "bench_client.py", "bounded_fs_tier.py", "rlkv_engine_ext.py",
                         "warm_policy.py", "tier_tracker.py", "learned_policy.py", "pcie_dose.py",
                         "pcie_hook/", "lmcache_hook/", "hw_etiquette.py", "data/sched/")
# data/workload/ is deliberately NOT listed: a change to the workload an arm actually used shows
# up as prefix mismatches in check 1 (alignment); adding a new workload dir is not a change.


def _is_serving_path(f):
    return any(f == p or f.startswith(p) for p in SERVING_PATH_PREFIXES)


def _git_changed_files(a, b):
    """Files changed between two commits, or None if git cannot answer (unknown sha)."""
    import subprocess
    try:
        out = subprocess.run(["git", "diff", "--name-only", a, b], cwd=os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
                             capture_output=True, text=True, timeout=30)
    except Exception:
        return None
    if out.returncode != 0:
        return None
    return [l.strip() for l in out.stdout.splitlines() if l.strip()]


sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # tools/ (12-04: tools/ is in subfolders)
import _paths  # noqa: E402,F401 -- every tools/* subfolder on sys.path
import drive_ident  # noqa: E402  -- one mapping, shared with arm_banked.sh

_SUBSTRATE_PATH = "data/arm_substrate.json"


def _tier_of(path):
    """(drive_name, device, temp_c) for an arm. Falls back to data/arm_substrate.json for
    arms banked before 2026-09-01 19:30, which carry no tier stamp."""
    prov, _ = _prov(path)
    t = prov.get("tier") or {}
    dev = t.get("device")
    temp = t.get("temp_c")
    if dev:
        # 09-09: this was `"crucial" if "nvme1" in base else "kingston"`, the mapping from before the 09-08 23:50
        # reboot swapped the kernel names. Left alone it would have filed every arm banked after that reboot as a
        # KINGSTON arm, so a clean Crucial pair would fail the substrate check as cross-drive -- and a genuine
        # cross-drive pair could pass. A recorded device name only means something against the boot it was written
        # on, so the arm's own epoch decides.
        name = drive_ident.drive_of_tier(t, prov.get("epoch"))
        if name:
            return name, dev, temp
    arm = os.path.basename(path)[:-5] if path.endswith(".json") else os.path.basename(path)
    try:
        reg = json.load(open(_SUBSTRATE_PATH))
        return (("crucial" if arm in reg.get("crucial", []) else reg.get("default", "kingston")),
                None, None)
    except Exception:
        return None, None, None


def check_tier_device(path_a, path_b, flag):
    """The two arms must have run on the SAME physical drive.

    09-02: there was no such check. Provenance stamped the drive from 09-01 19:30 and NOTHING
    compared it, so a Kingston-vs-Crucial pair passed all 13 checks and reported a clean delta.
    On this hardware that delta would carry ~7 s/lookup of drive and attribute it to the policy:
    the same config reads 12.8 s/lookup on the Kingston and 5.1 on the Crucial. The user's
    standing requirement is a clear separation between the two SSDs; this is where it is enforced.
    """
    da, deva, _ = _tier_of(path_a)
    db, devb, _ = _tier_of(path_b)
    if da is None or db is None:
        flag("tier_device", "NOTE", "tier unresolvable on one side — not checked")
        return
    if da != db:
        flag("tier_device", "FAIL",
             f"arms ran on DIFFERENT drives: {da} ({deva or 'from arm_substrate'}) vs "
             f"{db} ({devb or 'from arm_substrate'}) — not a pair; the delta is the drive")
        return
    src = "stamped" if (deva and devb) else "from arm_substrate.json"
    flag("tier_device", "PASS", f"both arms on {da} ({src})")


def check_tier_temp(path_a, path_b, flag, max_delta_c=2.0):
    """Both arms should START from the same thermal state — the cool-down's whole purpose.

    09-02: cool_down.sh logged 'starting anyway' into the runner log where no gate read it, so
    T27's pair started 45 C vs 49 C and passed everything. Not retroactive: arms banked before
    T32 recorded the Kingston's idle temperature regardless of which drive the tier was on.
    """
    _, _, ta = _tier_of(path_a)
    _, _, tb = _tier_of(path_b)
    if ta is None or tb is None:
        flag("tier_temp", "NOTE",
             "no tier temperature stamped on one side — arms predate T32; cool-down not verifiable")
        return
    d = abs(ta - tb)
    flag("tier_temp", "WARN" if d > max_delta_c else "PASS",
         f"arms started at {ta} C vs {tb} C ({d:.0f} C apart, limit {max_delta_c:.0f})"
         + (" — the cool-down did not equalise the arms" if d > max_delta_c else ""))



# 09-03 (T34a): the keep-vs-fixed-gate pair FAILed one_variable "by the letter" -- the gate arm sets
# RLKV_FETCH_GATE_BYTES and RLKV_FETCH_GATE_MODE=fixed, and "fixed" is the default. Two rules:
#  (1) a key whose value is its documented default is the same as the key being absent;
#  (2) the keys of ONE treatment (a gate is bytes + mode + estimator knobs) count as one variable.
# Two UNRELATED keys still FAIL.
_CONFIG_DEFAULTS = {
    "RLKV_FETCH_GATE_MODE": "fixed", "RLKV_FETCH_GATE_ADAPTIVE": "0", "RLKV_FETCH_GATE_HOLD": "1",
    "RLKV_LMCACHE_GATE_MODE": "fixed", "RLKV_LMCACHE_GATE_HOLD": "1",
    "RLKV_STORE_ADMIT_SEEN": "0", "RLKV_TIER_READ_BYPASS": "0", "RLKV_FETCH_GATE_BYTES": "0", "RLKV_LMCACHE_GATE_BYTES": "0",
    "RLKV_WARM_POLICY": "none", "RLKV_WARM_ONLINE": "0", "RLKV_WARM_EVERY": "0",
}
_TREATMENTS = {
    "fetch gate": ("RLKV_FETCH_GATE_BYTES", "RLKV_FETCH_GATE_MODE", "RLKV_FETCH_GATE_ADAPTIVE", "RLKV_FETCH_GATE_HOLD",
                   "RLKV_FETCH_GATE_WAIT_S", "RLKV_FETCH_GATE_WINDOW_S"),
    "lmcache gate": ("RLKV_LMCACHE_GATE_BYTES", "RLKV_LMCACHE_GATE_MODE", "RLKV_LMCACHE_GATE_HOLD", "RLKV_LMCACHE_GATE_WAIT_S", "RLKV_LMCACHE_GATE_WINDOW_S"),
    "store admission": ("RLKV_STORE_ADMIT_SEEN", "RLKV_STORE_ADMIT_TRACK",
                        "RLKV_STORE_ADMIT_PRICE", "RLKV_STORE_ADMIT_PRICE_MIN_N"),   # T55: the priced form
    "warming": ("RLKV_WARM_POLICY", "RLKV_WARM_ONLINE", "RLKV_WARM_LEAD", "RLKV_WARM_PRIORITY", "RLKV_WARM_TROUGH_ONLY",
                "RLKV_WARM_EVERY", "RLKV_WARM_INDICES", "RLKV_WARM_ONLINE_COOLDOWN_S", "RLKV_WARM_ONLINE_GAP_S"),
}


def _normalise_config(cfg):
    return {k: v for k, v in (cfg or {}).items() if _CONFIG_DEFAULTS.get(k) != str(v)}


def _treatment_of(key):
    for name, keys in _TREATMENTS.items():
        if key in keys:
            return name
    return key


def check_comparability(path_a, path_b, flag, max_gap_h=12.0, diff_fn=None):
    """Same session, same code, one variable — the three things checks 1-4 never looked at."""
    pa, sa = _prov(path_a)
    pb, sb = _prov(path_b)

    if "unreadable" in (sa, sb):
        flag("comparability", "NOTE", "could not read summaries for provenance")
        return

    gap_h = abs(pa.get("epoch", 0) - pb.get("epoch", 0)) / 3600.0
    src = "stamped" if sa == sb == "stamped" else f"{sa}/{sb}"
    if gap_h > max_gap_h:
        flag("age_gap", "FAIL",
             f"arms banked {gap_h:.1f} h apart (limit {max_gap_h:.0f} h, {src}) — "
             f"an identical config drifted 3,710 ms over 4 days on 08-27; re-run the control "
             f"in the same session rather than comparing across time")
    else:
        flag("age_gap", "PASS", f"{gap_h:.1f} h apart ({src})")

    ga, gb = pa.get("git_sha"), pb.get("git_sha")
    rebuilt = " (rebuilt stamp)" if "rebuilt" in (sa, sb) else ""
    if ga and gb:
        if ga != gb:
            # Two commits are only a different EXPERIMENT if a serving-path file differs
            # between them. ol44_full vs ol44_gated (08-27 21:08) were stamped 1836712 vs
            # 091de10 because docs, runners and tests were committed between their bank
            # times; that is not a config difference and must not FAIL a clean pair.
            changed = (diff_fn or _git_changed_files)(ga, gb)
            if changed is None:
                flag("code_version", "WARN", f"different commits {ga} vs {gb} and git could not diff them")
            else:
                hit = sorted(f for f in changed if _is_serving_path(f))
                if hit:
                    flag("code_version", "FAIL", f"serving-path files differ between {ga} and {gb}: {', '.join(hit[:6])}{rebuilt}")
                else:
                    flag("code_version", "NOTE", f"commits differ ({ga} vs {gb}) but only in non-serving files ({len(changed)}){rebuilt}")
        # `is True`: a rebuilt stamp leaves git_dirty out when the evidence cannot settle it, and nothing but a real True
        # may read as a dirty tree
        elif pa.get("git_dirty") is True or pb.get("git_dirty") is True:
            flag("code_version", "WARN", f"{ga}, but the tree was dirty — not reproducible{rebuilt}")
        elif rebuilt and ("git_dirty" not in pa or "git_dirty" not in pb):
            flag("code_version", "NOTE", f"{ga}, but the tree's state at the start is not known on a rebuilt stamp")
        else:
            flag("code_version", "PASS", ga + rebuilt)
    else:
        flag("code_version", "NOTE", "no git SHA recorded (arm predates provenance stamping)")

    ca, cb = pa.get("config") or {}, pb.get("config") or {}
    if bool(ca) != bool(cb):
        # First seen 08-27 17:56 on ol40_full (unstamped) vs ol40_gated (the first arm banked
        # with a provenance stamp): an empty config against a full one is not "10 config
        # differences", it is one side having no record. Report, do not fail.
        flag("one_variable", "NOTE", "only one arm carries a config stamp; cannot compare")
    elif ca or cb:
        na, nb = _normalise_config(ca), _normalise_config(cb)
        diff = sorted(k for k in set(na) | set(nb) if na.get(k) != nb.get(k))
        groups = sorted({_treatment_of(k) for k in diff})
        if len(groups) > 1:
            flag("one_variable", "FAIL",
                 f"{len(groups)} treatments differ, not 1: {', '.join(groups)} (keys: {', '.join(diff)})")
        elif groups:
            flag("one_variable", "PASS", f"exactly one treatment differs: {groups[0]} ({', '.join(diff)})")
        else:
            flag("one_variable", "WARN", "configs identical — is this an A/A pair?")
    else:
        flag("one_variable", "NOTE", "no config recorded (arm predates provenance stamping)")


# ---------------------------------------------------------------------------------------------
# Checks 6-8: the run WINDOW, not the file. Written for the back-catalogue audit of 08-27,
# when `last -x reboot` showed FOUR boots in the experiment period, not the one we knew about.
# ---------------------------------------------------------------------------------------------
_EVENTS_PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
                            "data", "system_events.json")


def load_events(path=_EVENTS_PATH):
    """[(datetime, kind, unclean, note)], sorted. Missing file => no events (never crash)."""
    try:
        raw = json.load(open(path))
    except Exception:
        return [], 24.0
    ev = [(datetime.strptime(e["at"], "%Y-%m-%d %H:%M"), e["kind"], bool(e.get("unclean")),
           e.get("note", "")) for e in raw.get("events", [])]
    return sorted(ev), float(raw.get("suspect_hours_after_unclean", 24))


def run_window(path):
    """(start, end) as local datetimes. bench_client's started_at is RELATIVE (t=0 at first
    request), so the file mtime is the only absolute clock; the window is mtime - duration_s."""
    try:
        s = json.load(open(path))["summary"]
    except Exception:
        return None
    end = datetime.fromtimestamp(os.path.getmtime(path))
    return end - timedelta(seconds=float(s.get("duration_s") or 0)), end


def check_system_events(path_a, path_b, flag, events=None):
    """A reboot inside a pair's span means the two arms ran on different substrates. A
    reboot inside ONE arm's window means the arm itself was salvaged across it."""
    if events is None:
        events, suspect_h = load_events()
    else:
        events, suspect_h = events, 24.0
    wa, wb = run_window(path_a), run_window(path_b)
    if not wa or not wb or not events:
        flag("system_events", "NOTE", "no window or no event list")
        return
    lo, hi = min(wa[0], wb[0]), max(wa[1], wb[1])
    inside = [(t, k) for t, k, _, _ in events if lo < t < hi]
    crossing = [(t, k, tag) for tag, w in (("A", wa), ("B", wb))
                for t, k, _, _ in events if w[0] < t < w[1]]
    if crossing:
        t, k, tag = crossing[0]
        flag("system_events", "FAIL",
             f"arm {tag}'s own run window contains a {k} at {t:%m-%d %H:%M} — salvaged partial?")
    elif inside:
        t, k = inside[0]
        flag("system_events", "FAIL",
             f"pair straddles a {k} at {t:%m-%d %H:%M}: the arms ran on different substrates")
    else:
        # both arms after the same unclean event and within the suspect window
        recent = [t for t, k, unclean, _ in events if unclean and t < lo
                  and (lo - t).total_seconds() < suspect_h * 3600]
        if recent:
            flag("system_events", "WARN",
                 f"both arms within {suspect_h:.0f} h of an unclean shutdown at "
                 f"{recent[-1]:%m-%d %H:%M} — I/O may still be degraded")
        else:
            flag("system_events", "PASS", "no reboot inside the pair's span")


def fingerprint(path):
    """What the summary lets us recover about the config without a provenance stamp: model,
    KV cache bytes, concurrency, request count. Caught the CONFOUNDED_capacity102400 pair."""
    try:
        s = json.load(open(path))["summary"]
    except Exception:
        return {}
    fp = {"concurrency": s.get("concurrency"), "n_requests": s.get("n_requests")}
    for k in s.get("kv_offload") or {}:
        if "model_name=" in k and "model" not in fp:
            fp["model"] = k.split('model_name="')[1].split('"')[0].rsplit("/", 1)[-1]
        if "cache_config_info" in k:
            fp["kv_cache_bytes"] = k.split('kv_cache_memory_bytes="')[1].split('"')[0]
            fp["num_gpu_blocks"] = k.split('num_gpu_blocks="')[1].split('"')[0]
    return {k: v for k, v in fp.items() if v is not None}


def check_fingerprint(path_a, path_b, flag):
    fa, fb = fingerprint(path_a), fingerprint(path_b)
    both = sorted(set(fa) & set(fb))
    diff = [f"{k}: {fa[k]} vs {fb[k]}" for k in both if fa[k] != fb[k]]
    if diff:
        flag("fingerprint", "FAIL", "recoverable config differs — " + "; ".join(diff))
    elif both:
        flag("fingerprint", "PASS", ", ".join(f"{k}={fa[k]}" for k in both))
    else:
        flag("fingerprint", "NOTE", "nothing recoverable from either summary")


def check_complete(path_a, path_b, flag, expected=None):
    """An arm that stopped early is a different experiment: Llama's tier sign flips at n=600
    (tools/power_check.py), and a partial has no tail."""
    for tag, p in (("A", path_a), ("B", path_b)):
        try:
            s = json.load(open(p))["summary"]
        except Exception:
            continue
        n, want = s.get("n_ok", 0) + s.get("n_failed", 0), expected or s.get("n_requests") or 0
        if want and n < want:
            flag(f"complete_{tag}", "WARN" if n >= 0.8 * want else "FAIL",
                 f"{n}/{want} requests — arm stopped early")
        else:
            flag(f"complete_{tag}", "PASS", f"{n}/{want}")


def lookup_wait(path):
    """Mean secondary-tier lookup wait (s) from the banked summary's kv_offload counters;
    None when the arm has no lookups (no SSD tier) or no counters were banked."""
    try:
        k = json.load(open(path))["summary"].get("kv_offload") or {}
    except Exception:
        return None
    def v(name):
        exact = f"kv_offload_{name}"
        if exact in k:
            return k[exact]
        return next((val for key, val in k.items() if name in key and "bucket" not in key), 0.0)
    n = v("lookup_async_delay_seconds_count")
    return v("lookup_async_delay_seconds_sum") / n if n else None


# Treatments that leave the lookup path alone, so a wait ratio between the arms is a substrate
# signal: the gate defers LOADS after the lookup (v9 keep 7.9 vs g9 gated 8.1 s/lookup, same
# state). Bypass does not qualify on MHA: bypass arms sit at 3.1-3.6 s/lookup against keep arms
# at 8.6-14.5 on the same day, because a bypassed lookup has nothing to fetch. Warming, sync/async
# and PCIe-dose treatments change the path too, in either direction.
# 08-29 11:20: the gate MODE variables (adaptive rule, bandit) change how much is deferred, as the cap
# does -- the same lookup path. They were missing from the stamp, so the adaptive pair read as an A/A.
LOOKUP_NEUTRAL_VARS = frozenset({"RLKV_FETCH_GATE_BYTES", "RLKV_FETCH_GATE_ADAPTIVE", "RLKV_FETCH_GATE_MODE"})


def _summary(path):
    try:
        return json.load(open(path)).get("summary") or {}
    except Exception:
        return {}


def _gate_cap(cfg):
    """How restrictive an arm's fetch gate is: smaller cap = more deferral. None = no gate."""
    v = cfg.get("RLKV_FETCH_GATE_BYTES")
    try:
        v = int(v)
    except (TypeError, ValueError):
        v = None
    if v is not None and v > 0:
        return v
    # a mode/adaptive gate with no explicit cap still defers; treat as restrictive but unranked
    if str(cfg.get("RLKV_FETCH_GATE_ADAPTIVE") or "") not in ("", "0") or \
       str(cfg.get("RLKV_FETCH_GATE_MODE") or "fixed") not in ("", "fixed"):
        return math.inf
    return None


_ARM_LOG_PATTERNS = ("logs/serve_standard_lru_{}.log", "logs/serve_lmcache_{}.log")


def _deferred_loads(path):
    """How many loads an arm ACTUALLY declined, read from its own serve log. None when it cannot be told.

    09-08 (T41): the cap is only a PROXY for how restrictive an arm is, and it fails exactly when two arms carry the same
    cap and different gate MODES -- the runner sets RLKV_FETCH_GATE_BYTES on both arms merely to switch the gate path on.
    T41's two arms both carried 256 MB and deferred 0 of 2,785 (mtds) against 1,250 of 2,689 (wait). This reads the thing
    the cap stands in for. Counted from fetch_gate_deferred where the arm prints it, else decisions minus fetches, which
    also covers a mode that omits its defer key when the count is zero."""
    arm = os.path.basename(path)
    arm = arm[:-5] if arm.endswith(".json") else arm
    roots = ("", os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
    for root in roots:
        for pat in _ARM_LOG_PATTERNS:
            p = os.path.join(root, pat.format(arm)) if root else pat.format(arm)
            if not os.path.exists(p):
                continue
            line = None
            for l in open(p, errors="ignore"):
                if "RLKV-SSD tier=" in l:
                    line = l
            if not line:
                continue
            st = {k: int(v) for k, v in re.findall(r"(\w+)=(\d+)", line)}
            if "fetch_gate_deferred" in st:
                return st["fetch_gate_deferred"]
            dec = next((v for k, v in st.items() if k.endswith("_decisions")), None)
            fet = next((v for k, v in st.items() if k.endswith("_fetch") and "cold" not in k), None)
            if dec is not None and fet is not None:
                return max(0, dec - fet)
    return None


def _gate_explains_ratio(ca, cb, wa, wb, da=None, db=None):
    """True iff the MORE restrictive arm is the FASTER one, so deferral explains the wait gap.

    A gate defers loads; it never adds any. So it can only lower the gated arm's per-lookup wait.
    If the gated arm is instead the slower one, the gap is not the treatment and must be judged.

    Restrictiveness is ranked by the cap where the caps differ, and by the MEASURED deferrals where they do not -- see
    _deferred_loads. With no measurement available the old conservative answer stands, so this can never relax the check
    on data it cannot see."""
    ga, gb = _gate_cap(ca), _gate_cap(cb)
    if ga == gb:
        if da is None or db is None or da == db:
            return False                  # nothing separates the arms: an A/A', judge it
        return (wa < wb) if da > db else (wb < wa)
    if ga is None or gb is None:          # one arm ungated: the gated arm must be the faster one
        return (wb < wa) if ga is None else (wa < wb)
    return (wa < wb) if ga < gb else (wb < wa)   # smaller cap = more deferral = should be faster

def check_substrate(path_a, path_b, flag, warn_ratio=1.15, fail_ratio=1.3):
    """Two arms in different substrate states are not a pair. 08-28 11:35: the closed-loop
    gate pair read +5,145 ms (t=25) because the keep arm ran at 15.6 s per SSD lookup and the
    gated arm at 8.1 -- the slow state (boot 8a, power-saver arm) recurred mid-pair with the
    CPU profile pinned. Every earlier slow-state arm sat >= 1.6x above its fast twin; same-state
    twins agree within 1.1x (v9 7.9 vs g9-gated 8.1).
    Judged only when the treatment is lookup-path-neutral (LOOKUP_NEUTRAL_VARS) or the pair is
    an A/A'; otherwise the ratio is reported as a NOTE, because a treatment that changes what a
    lookup does produces the same ratio without any substrate change."""
    wa, wb = lookup_wait(path_a), lookup_wait(path_b)
    if wa is None or wb is None:
        flag("substrate", "NOTE", "lookup wait unavailable on one side (no SSD lookups or no counters) — not checked")
        return
    r = max(wa, wb) / max(min(wa, wb), 1e-9)
    ratio = f"A {wa:.1f} s/lookup vs B {wb:.1f} ({r:.2f}x)"
    (pa, ka), (pb, kb) = _prov(path_a), _prov(path_b)
    ca, cb = pa.get("config") or {}, pb.get("config") or {}
    if not (ca and cb):
        flag("substrate", "NOTE", ratio + " — arms predate config stamps; treatment vs state cannot be separated automatically")
        return
    diff = sorted(k for k in set(ca) | set(cb) if ca.get(k) != cb.get(k))
    if not set(diff) <= LOOKUP_NEUTRAL_VARS:
        flag("substrate", "NOTE", ratio + f" — treatment ({', '.join(diff)}) changes the lookup path; ratio reported, not judged")
        return
    # 08-29 09:10: in OPEN loop the gate shortens the queue and with it the wait itself (0.40 sweep:
    # full 5.3 vs gated 2.1 s/lookup, 2.5x in the same state), so a gate treatment is not
    # wait-neutral there; the ol44 pair was a false FAIL. Judged only for closed-loop pairs or
    # open-loop A/A' (no treatment).
    if diff and any(_summary(q).get("concurrency") == 0 for q in (path_a, path_b)):
        flag("substrate", "NOTE", ratio + f" — open loop: the gate ({', '.join(diff)}) changes the queue and the wait; ratio reported, not judged (the runner's per-arm limits guard the state)")
        return
    # 09-01 (T31): the "gate is wait-neutral" premise above was measured on ONE drive and does not
    # hold in general. On the Crucial the same closed-loop 256 MB gate took the wait 12.0 -> 6.5
    # (1.84x) with both arms flat and healthy at every milestone: a slower substrate keeps in-flight
    # bytes above the cap for longer, so the gate defers far more (1,154 hits) and a deferred load
    # never enters the lookup-wait accounting. The ratio was indistinguishable from the 08-28 slow-state
    # confound (15.6 vs 8.1, 1.93x) -- ratio alone cannot separate them, because separating them needs
    # each arm's expected band FOR ITS SUBSTRATE, which this function does not have.
    # Physics gives the one discrimination available here: a gate only ever DEFERS loads, so it can only
    # LOWER the gated arm's wait, never raise it. If the more restrictive arm is the faster one the ratio
    # is fully explained by the treatment -> NOTE. If it is the SLOWER one, deferral cannot explain it and
    # the state is judged as before.
    # What now guards the case this gives up: the runner's per-arm same-state guard -- built on 08-28 in
    # response to that very confound, and absent when this check was written. It judges EVERY milestone
    # against a per-substrate absolute limit and a 1.4x relative limit, and an aborted arm never banks.
    # That is strictly stronger than one end-of-run ratio: 08-28's keep arm would abort at 1,200 today.
    if diff and _gate_explains_ratio(ca, cb, wa, wb, _deferred_loads(path_a), _deferred_loads(path_b)):
        flag("substrate", "NOTE", ratio + f" — closed loop: the gate ({', '.join(diff)}) deferred loads on the faster arm, which lowers its wait by construction; ratio reported, not judged (the runner's per-arm same-state guard judges the state)")
        return
    lvl = "FAIL" if r > fail_ratio else ("WARN" if r > warn_ratio else "PASS")
    flag("substrate", lvl, ratio
         + (" — arms in different substrate states; the delta is confounded" if lvl == "FAIL" else ""))

def check_pair(path_a: str, path_b: str, max_div_min: float = 30.0,
               stall_s: float = 60.0, max_err: float = 0.05) -> dict:
    A, B = _rows(path_a), _rows(path_b)
    out: dict = {"checks": {}, "verdict": "PASS"}

    def flag(name, level, msg):
        out["checks"][name] = {"level": level, "msg": msg}
        if level == "FAIL":
            out["verdict"] = "FAIL"
        elif level == "WARN" and out["verdict"] == "PASS":
            out["verdict"] = "WARN"

    ok_a = {r["index"]: r for r in A if r.get("error") is None
            and r.get("ttft") is not None}
    ok_b = {r["index"]: r for r in B if r.get("error") is None
            and r.get("ttft") is not None}
    common = sorted(set(ok_a) & set(ok_b))
    if not common:
        flag("alignment", "FAIL", "no common ok indices")
        return out

    mism = sum(1 for i in common
               if ok_a[i].get("prefix_key") != ok_b[i].get("prefix_key"))
    flag("alignment", "FAIL" if mism else "PASS",
         f"{len(common)} common indices, {mism} prefix mismatches")

    for tag, rows, ok in (("A", A, ok_a), ("B", B, ok_b)):
        er = 1 - len(ok) / max(1, len(rows))
        flag(f"errors_{tag}", "WARN" if er > max_err else "PASS",
             f"{er:.1%} errors")

    for tag, ok in (("A", ok_a), ("B", ok_b)):
        st = sorted(r["started_at"] for r in ok.values()
                    if r.get("started_at") is not None)
        gaps = [st[k + 1] - st[k] for k in range(len(st) - 1)]
        big = [g for g in gaps if g > stall_s]
        lvl = "WARN" if sum(big) > 600 else "PASS"
        flag(f"stalls_{tag}", lvl,
             f"{len(big)} stalls>{stall_s:.0f}s totalling {sum(big)/60:.1f}min")

    divs = []
    n = len(common)
    for q in (0.25, 0.5, 0.75, 1.0):
        i = common[min(n - 1, int(q * n) - 1)]
        ta = ok_a[i].get("started_at"); tb = ok_b[i].get("started_at")
        if ta is not None and tb is not None:
            divs.append(abs(ta - tb) / 60)
    worst = max(divs) if divs else 0.0
    flag("traversal", "FAIL" if worst > max_div_min else
         ("WARN" if worst > max_div_min / 3 else "PASS"),
         f"worst wall divergence at quantile indices: {worst:.1f}min "
         f"(limit {max_div_min:.0f})")
    check_comparability(path_a, path_b, flag)
    check_system_events(path_a, path_b, flag)
    check_fingerprint(path_a, path_b, flag)
    check_complete(path_a, path_b, flag)
    check_substrate(path_a, path_b, flag)
    check_tier_device(path_a, path_b, flag)
    check_tier_temp(path_a, path_b, flag)
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("a"); ap.add_argument("b")
    ap.add_argument("--max-div-min", type=float, default=30.0)
    ap.add_argument("--stall-s", type=float, default=60.0)
    args = ap.parse_args()
    res = check_pair(args.a, args.b, args.max_div_min, args.stall_s)
    for k, v in res["checks"].items():
        print(f"  {v['level']:>4}  {k}: {v['msg']}")
    print(f"PAIRING {res['verdict']}")
    return 2 if res["verdict"] == "FAIL" else 0


if __name__ == "__main__":
    sys.exit(main())
