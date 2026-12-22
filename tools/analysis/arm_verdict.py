#!/usr/bin/env python3
"""Per-arm health verdict from the arm's OWN logs -- run at bank time and before any analysis.

Born 2026-09-03 after a night in which every check passed while the experiment was wrong:
  * belady_rec_c4 ran five hours on a full drive (ENOSPC two minutes in, every tier store failed,
    store_failed=1.77M, resident 28 GB of 400) and banked a plausible TTFT series;
  * every adaptive arm since 08-28 sat on its 256 MB fallback at 55-63% of decisions (empty 2 s
    rate window), so "the adaptive rule" was the constant more than half the time -- the verify
    step only asked whether the cap had moved at all.
An arm is VOID when any invariant fails; the numbers are printed either way so the reader sees
them every time, not once a week.

Usage: tools/analysis/arm_verdict.py ARM [--serve LOG] [--results JSON] [--device-reads JSON] [--lmcache]
Exit 0 = PASS (NOTEs allowed), 2 = VOID, 3 = logs missing.
"""
import argparse
import json
import os
import re
import sys

TIER_LINE = re.compile(r"RLKV-SSD tier=\S+ (.*)")
ENOSPC = re.compile(r"Errno 28|No space left on device", re.I)
FALLBACK_SHARE_LIMIT = 0.05     # adaptive arms: fallbacks / cap decisions
RESIDENT_FLOOR = 0.90           # a tiered vLLM arm must fill its tier (bypass included: it still stores)
INERT_GATE_CAP_BYTES = 1_000_000_000_000   # 1 TB: larger than the 916 GB tier, so a cap at or above it can never bind


def parse_last_tier_line(text):
    last = None
    for m in TIER_LINE.finditer(text):
        last = m.group(1)
    if last is None:
        return None
    out = {}
    for kv in last.split():
        if "=" not in kv:
            continue
        k, v = kv.split("=", 1)
        out[k] = v
    return out


def _few_wait(arm, serve_text):
    """T290: the effect gate's reading of an arm whose offered load leaves no request waiting (tools/guards/effect_gate.py); None
    when the gate is not importable -- then the three counters are required, as before."""
    try:
        sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        import _paths  # noqa: F401 -- every tools/* subfolder on sys.path
        import effect_gate
        return effect_gate.few_wait_by_design(arm, serve_text)
    except Exception:  # noqa: BLE001
        return None


def cap_samples(text):
    return [int(x) for x in re.findall(r"RLKV-SSD tier=.*?fetch_gate_cap_bytes=(\d+)", text)]


def judge(arm, serve_text, results=None, device=None, lmcache=False):
    """Return (verdict, lines). verdict in {'PASS', 'VOID'}."""
    lines, void = [], []

    def note(msg):
        lines.append(f"  NOTE  {msg}")

    def ok(msg):
        lines.append(f"  PASS  {msg}")

    def bad(msg):
        lines.append(f"  VOID  {msg}"); void.append(msg)

    n_enospc = sum(1 for ln in serve_text.splitlines() if ENOSPC.search(ln))
    (bad if n_enospc else ok)(f"enospc: {n_enospc} out-of-space error line(s) in the serve log")

    stock = "STOCK VLLM ARM" in serve_text
    if stock:
        # T81 (09-11): native vLLM. Valid iff nothing tiered loaded and the client completed; keyed on the banner the
        # runner writes into the serve log, never on the arm's name.
        (ok if "RLKV-SSD tier=" not in serve_text else bad)("stock arm: no RLKV tier stats line")
        (ok if "LMCache hit tokens" not in serve_text and "RLKV-LMCACHE" not in serve_text else bad)("stock arm: no LMCache lines")
        (ok if "kv_connector" not in serve_text and "OffloadingConnector" not in serve_text else bad)("stock arm: no kv-transfer connector")
        served = len(re.findall(r"200 OK", serve_text))
        (ok if served > 0 else bad)(f"stock arm served {served} requests")
    elif lmcache:
        # 09-04 13:10 FINDING: every LMCache arm ever banked (Kingston and Crucial, 0.5.3 and 0.5.4) served ZERO hit tokens.
        # LMCache falls back to Python's builtin hash for its chunk keys, which is randomised per process unless
        # PYTHONHASHSEED is set; vLLM's scheduler process computes the lookup hashes and the workers compute the store
        # keys, so no lookup could ever match. The runners now export PYTHONHASHSEED=0; this invariant makes a hitless
        # LMCache arm VOID so the failure can never bank silently again.
        hit_tokens = [int(x) for x in re.findall(r"LMCache hit tokens: (\d+)", serve_text)]
        total_tokens = [int(x) for x in re.findall(r"Total tokens (\d+),", serve_text)]
        n_hit = sum(1 for h in hit_tokens if h > 0)
        if "Using builtin hash without PYTHONHASHSEED" in serve_text:
            bad("lmcache hashing: 'Using builtin hash without PYTHONHASHSEED set' -- chunk keys differ between the scheduler and the workers; every lookup misses")
        if not hit_tokens:
            bad("lmcache hits: no 'LMCache hit tokens' request lines in the serve log -- the adapter never looked up")
        else:
            share = sum(hit_tokens) / max(sum(total_tokens), 1)
            (ok if sum(hit_tokens) > 0 else bad)(
                f"lmcache hits: {n_hit} of {len(hit_tokens)} requests hit, {sum(hit_tokens):,} of {sum(total_tokens):,} prompt tokens served by LMCache ({share:.1%}); "
                "0 = the baseline served nothing (PYTHONHASHSEED unset? see 09-04)")
        fixed_b = len(re.findall(r"RLKV: LMCACHE CONGESTION GATE ACTIVE", serve_text))
        adapt_b = len(re.findall(r"RLKV: LMCACHE ADAPTIVE GATE ACTIVE", serve_text))
        wait_b = len(re.findall(r"RLKV: LMCACHE WAIT RULE ACTIVE", serve_text))
        mtds_b = len(re.findall(r"RLKV: LMCACHE MTDS RULE ACTIVE", serve_text))
        measure_b = len(re.findall(r"RLKV: LMCACHE MEASURE MODE ACTIVE", serve_text))   # T117: the workers measure, the scheduler decides
        note(f"lmcache arm: fixed-gate banner lines={fixed_b}, adaptive banner lines={adapt_b}")
        # T150 (10-09): a prefetch arm (its banner) must have promoted chunks and admitted a prefetched request CPU-resident, or it
        # is the rule under the prefetch's name; an arm without the banner that carries prefetch counters is the treatment under a
        # control's name. Keyed on the banner, never on the arm's name.
        def _pf(key):
            v = [int(x) for x in re.findall(r"\b%s=(\d+)" % key, serve_text)]
            return max(v) if v else 0
        pf_b = "PREFETCH AT ARRIVAL ACTIVE" in serve_text
        pf_sent, pf_prom, pf_cpu = _pf("pf_sent"), _pf("pf_promoted_keys"), _pf("pf_admit_cpu_only")
        if pf_b:
            # T290 (12-23): with no more clients than running slots no request waits, and the preload is asked for waiting requests
            # only. The same two conditions as the effect gate's (effect_gate.few_wait_by_design): the runner's declaration
            # (logs/.offered_load_<arm>) AND the arm's own counters. Otherwise all three must be > 0, as before.
            fw = _few_wait(arm, serve_text)
            if fw is not None and not (pf_sent > 0 and pf_prom > 0 and pf_cpu > 0):
                ok(f"prefetch during the wait: lookups at arrival {pf_sent}, promoted chunks {pf_prom}, prefetched requests admitted CPU-resident {pf_cpu} "
                   f"-- at most {fw[0]} client(s) for {fw[1]} running slot(s), declared by the runner: {fw[2] - fw[3]} of {fw[2]} arrivals were sent "
                   "no lookup; no request waits by construction, so the three are not required")
            else:
                (ok if pf_sent > 0 and pf_prom > 0 and pf_cpu > 0 else bad)(
                    f"prefetch during the wait: lookups at arrival {pf_sent}, promoted chunks {pf_prom}, prefetched requests admitted CPU-resident {pf_cpu} "
                    "(all three must be > 0: the prefetch must have moved bytes and reached an admission)")
            (ok if "SCHED RULE ACTIVE" in serve_text else bad)("prefetch under the rule's banner (the rule prices the promoted hit)")
        elif "PREFETCH AT ARRIVAL INERT" in serve_text or pf_sent or pf_prom:
            bad(f"prefetch: INERT banner or counters (pf_sent={pf_sent}, pf_promoted_keys={pf_prom}) in an arm without the ACTIVE banner")
        # T170 (10-17): the defer -- consulted and deferring under its banner; its counters without the banner are the treatment renamed
        df_b, df_c, df_r = "PREFETCH DEFER ACTIVE" in serve_text, _pf("df_checked"), _pf("df_deferred_reqs")
        if df_b:
            (ok if df_c > 0 and df_r > 0 else bad)(f"the defer: consulted {df_c} times, deferred {df_r} request(s) (both must be > 0)")
            (ok if pf_b else bad)("the defer under the preload's banner (there is a preload to wait for)")
        elif "PREFETCH DEFER INERT" in serve_text or df_r:
            bad(f"the defer: INERT banner or counters (df_deferred_reqs={df_r}) in an arm without the ACTIVE banner")
        last = None
        # 09-05: every process (workers AND the scheduler) prints its own 'gate stats' line and the scheduler's final line is
        # all zeros (lookups run in the workers), so the LAST line under-reported l6 as 'gate_deferred=0'. Aggregate the
        # maximum of each counter across all lines instead.
        agg: dict = {}
        for m in re.finditer(r"RLKV-LMCACHE gate stats: (.*)", serve_text):
            for kv in m.group(1).split():
                if "=" not in kv:
                    continue
                k, v = kv.split("=", 1)
                try:
                    iv = int(v)
                except ValueError:
                    agg[k] = v; continue
                agg[k] = max(int(agg.get(k, 0) or 0), iv) if str(agg.get(k, "0")).lstrip("-").isdigit() else iv
        last = " ".join(f"{k}={v}" for k, v in agg.items()) if agg else None
        if fixed_b or adapt_b:
            if last is None:
                (bad if adapt_b else note)("lmcache gate: banner present but no 'RLKV-LMCACHE gate stats:' line -- "
                                           + ("the rule's cap cannot be verified" if adapt_b else "the fixed gate acted (banner); its effect shows in TTFT (hook reported every 2,000 calls before 09-03 22:30)"))
            else:
                gs = dict(kv.split("=", 1) for kv in last.split() if "=" in kv)
                if adapt_b:
                    ups = int(gs.get("gate_cap_updates", "0") or 0); fbs = int(gs.get("gate_fallbacks", "0") or 0)
                    share_fb = fbs / max(ups + fbs, 1)
                    (ok if ups and share_fb < FALLBACK_SHARE_LIMIT else bad)(
                        f"lmcache rule estimator: cap decisions={ups + fbs}, fallbacks={fbs} ({share_fb:.1%}, limit {FALLBACK_SHARE_LIMIT:.0%}), held={gs.get('gate_rate_held', '?')}")
                    mn, mx = gs.get("gate_cap_min"), gs.get("gate_cap_max")
                    (ok if mn and mx and mn != mx else bad)(f"lmcache rule cap moved: min={mn} max={mx}")
                d = int(gs.get("gate_deferred", "0") or 0)
                if wait_b:
                    # T46: the wait rule may legitimately decline nothing (unqueued reads faster than recompute) -- it must have DECIDED
                    wd = int(gs.get("wait_decisions", "0") or 0); cold = int(gs.get("wait_cold_fetch", "0") or 0)
                    (ok if wd > 0 else bad)(f"lmcache wait rule decided: wait_decisions={wd} (defer={gs.get('wait_defer', '0')}, fetch={gs.get('wait_fetch', '0')}; declines MAY be 0)")
                    (ok if gs.get("wait_svc_mbps", "0") not in ("0", "") else bad)(f"lmcache wait rule measured service rate: {gs.get('wait_svc_mbps', '0')} MB/s per read")
                    (ok if cold / max(wd, 1) < FALLBACK_SHARE_LIMIT else bad)(f"lmcache wait rule cold-start fetches: {cold} of {wd}")
                elif measure_b:
                    # T117 (09-24, the live smoke's sixth pass banked VOID on this line): in measure mode the worker's gate declines
                    # NOTHING by design -- the decision is the scheduler's, at the lookup -- so gate_deferred=0 is its designed outcome.
                    # Judge the arm on the scheduler-side rule: it decided, the workers gave it a measured rate, and finished loads
                    # were sampled. The counters live on the RLKV-SCHED lines (max across processes, like the gate stats).
                    def sc(key):
                        vals = [int(x) for x in re.findall(rf"\b{key}=(\d+)", serve_text)]
                        return max(vals) if vals else 0
                    sd, rs, rc = sc("sched_decisions"), sc("sched_r_s_mbps"), sc("sched_r_c_mbps")
                    fin = int(gs.get("wait_fin_samples", "0") or 0)
                    (ok if sd > 0 else bad)(f"scheduler-side rule decided: sched_decisions={sd} (recompute={sc('sched_recompute')}, cpu-cut={sc('sched_cut_cpu')}, "
                                            f"load-all={sc('sched_load_all')}, ties={sc('sched_tie')}); 0 = the rule sat on a path the scheduler does not call")
                    # 10-09 03:20 (T148 x1, both arms VOID at their bank step): the disk timer r_s and the finished-load samples read
                    # DISK loads, and this stack carries no CPU-path rate timer (the rule prices CPU loads at the link rate). An arm
                    # with no disk tier configured ('local_disk': None) reads 0 / 0 / 0 by design while every hit is served from the
                    # CPU tier. Keyed on the property; a disk tier present keeps the 09-24 smoke checks.
                    if "'local_disk': None" in serve_text:
                        cpu_loads = sc("term_load_cpu_only")
                        ok(f"the workers measured a service rate for the rule: r_s={rs} MB/s r_c={rc} MB/s -- no disk tier ('local_disk': None): "
                           f"nothing to time on the disk path, no CPU-path rate timer on this stack; {cpu_loads} CPU-tier load(s)")
                        ok(f"measure mode sampled finished loads: wait_fin_samples={fin} -- no disk tier: the finished-load wait samples disk loads")
                    else:
                        (ok if (rs > 0 or rc > 0) else bad)(f"the workers measured a service rate for the rule: r_s={rs} MB/s r_c={rc} MB/s (0 = every decision took the cold-fetch escape)")
                        (ok if fin > 0 else bad)(f"measure mode sampled finished loads: wait_fin_samples={fin}")
                    note(f"measure mode: the worker's gate declines nothing by design (gate_deferred={d}); the decision is the scheduler's")
                elif mtds_b:
                    # T82: MTDS Eq. 9 -- a constant is its EXPECTED live behaviour, so declines may be 0 or all; it must have DECIDED
                    md = int(gs.get("mtds_decisions", "0") or 0); cold = int(gs.get("mtds_cold_fetch", "0") or 0)
                    (ok if md > 0 else bad)(f"lmcache mtds rule decided: mtds_decisions={md} (defer={gs.get('mtds_defer', '0')}, fetch={gs.get('mtds_fetch', '0')}; a constant either way is the point)")
                    (ok if cold / max(md, 1) < FALLBACK_SHARE_LIMIT else bad)(f"lmcache mtds rule cold-start fetches: {cold} of {md}")
                    note(f"lmcache mtds last decision: load {gs.get('mtds_last_load_ms', '?')} ms at {gs.get('mtds_bw_mbps', '?')} MB/s vs saved {gs.get('mtds_last_saved_ms', '?')} ms")
                else:
                    cap = int(gs.get("gate_cap_bytes", "0") or 0)
                    if cap >= INERT_GATE_CAP_BYTES:
                        # T62 (09-09): an INERT cap, and gate_deferred=0 is its DESIGNED outcome rather than a
                        # failure. sitecustomize.py installs the LMCache hook only when RLKV_LMCACHE_GATE_BYTES is
                        # set, so an arm that needs the hook but must carry NO wait or gate rule -- T62 prices store
                        # admission alone, and a gate acting in either arm would answer a different question -- sets
                        # a cap it can never reach. Judge it the way the T46 branch above judges the wait rule: on
                        # whether the hook RAN, not on whether it acted. Without this, T62's own requirement
                        # ("gate_deferred plain=0 admit=0, BOTH must be 0") voids every arm it can ever produce.
                        calls = int(gs.get("gate_calls", "0") or 0)
                        (ok if calls > 0 else bad)(
                            f"lmcache hook ran under an inert cap: gate_calls={calls}, gate_deferred={d} "
                            f"(cap {cap / 1e12:.2f} TB cannot bind on a 916 GB tier; 0 calls = the hook never "
                            f"installed, which is the failure this arm can actually have)")
                    else:
                        (ok if d > 0 else bad)(f"lmcache gate acted: gate_deferred={d} (must be > 0)")
    else:
        st = parse_last_tier_line(serve_text)
        if st is None:
            bad("tier: no 'RLKV-SSD tier=' stats line -- the tier never reported")
        else:
            sf = int(st.get("store_failed", "0") or 0)
            (bad if sf else ok)(f"store_failed={sf} (healthy arms: 0; backpressure declines and ENOSPC both land here)")
            res = st.get("resident", "0/0")
            try:
                have, cap = (int(x) for x in res.split("/"))
                share = have / cap if cap else 0.0
            except ValueError:
                have, cap, share = 0, 0, 0.0
            peak = int(st.get("resident_peak", "0") or 0)
            fill = max(share, (peak / cap) if cap else 0.0)
            (ok if fill >= RESIDENT_FLOOR else bad)(f"tier fill: resident {res} (peak {peak}) = {fill:.0%} of capacity (floor {RESIDENT_FLOOR:.0%})")
            loads = int(st.get("loads", "0") or 0)
            bypass = "read_bypass" in serve_text and "RLKV_TIER_READ_BYPASS" in serve_text or "bypass" in arm
            if bypass:
                (ok if loads == 0 else bad)(f"bypass arm: loads={loads} (must be 0)")
            else:
                (ok if loads > 0 else bad)(f"fetch arm: loads={loads} (must be > 0)")
            adaptive = "ADAPTIVE FETCH GATE ACTIVE" in serve_text
            fixed = "CONGESTION-GATED FETCH ACTIVE" in serve_text
            wait = "WAIT-VS-RECOMPUTE GATE ACTIVE" in serve_text
            mtds = "MTDS NOMINAL-BANDWIDTH RULE ACTIVE" in serve_text
            if mtds:
                # T41 (09-04): the MTDS comparison arm decides with no congestion input; it is EXPECTED to fetch nearly always.
                dec = int(st.get("mtds_decisions", "0") or 0); cold = int(st.get("mtds_cold_fetch", "0") or 0)
                (ok if dec > 0 else bad)(f"mtds rule decided: mtds_decisions={dec} (defer={st.get('mtds_defer', '0')}, fetch={st.get('mtds_fetch', '0')}; deferrals may be 0 -- that is the point)")
                (ok if "wait_prefill_us_per_token" in st else bad)(f"mtds rule measured T_saved: {st.get('wait_prefill_us_per_token', 'MISSING')} us/token")
                share_cold = cold / max(dec, 1)
                (ok if share_cold < FALLBACK_SHARE_LIMIT else bad)(f"mtds rule cold-start fetches: {cold} of {dec} ({share_cold:.1%}, limit {FALLBACK_SHARE_LIMIT:.0%})")
                note(f"mtds last decision: load {st.get('mtds_last_load_ms', '?')} ms (nominal) vs saved {st.get('mtds_last_saved_ms', '?')} ms")
            if wait:
                # T30 (09-04): the zero-constant rule. It is allowed to never defer (an idle tier: Qwen), so the invariants are
                # that it DECIDED from measurements: decisions > 0, a measured prefill estimate and a measured service rate
                # present, and cold-start (no-estimate) fetches a small share of the decisions.
                dec = int(st.get("wait_decisions", "0") or 0); cold = int(st.get("wait_cold_fetch", "0") or 0)
                wd = int(st.get("wait_defer", "0") or 0); wf = int(st.get("wait_fetch", "0") or 0)
                (ok if dec > 0 else bad)(f"wait rule decided: wait_decisions={dec} (defer={wd}, fetch={wf}; deferrals MAY be 0 on an idle tier)")
                (ok if "wait_prefill_us_per_token" in st else bad)(f"wait rule measured prefill: {st.get('wait_prefill_us_per_token', 'MISSING')} us/token (from PREFILL_DONE; needs the scheduler-side hooks)")
                (ok if "wait_svc_mbps" in st else bad)(f"wait rule measured service rate: {st.get('wait_svc_mbps', 'MISSING')} MB/s per load (capacity, not demand)")
                share_cold = cold / max(dec, 1)
                (ok if share_cold < FALLBACK_SHARE_LIMIT else bad)(f"wait rule cold-start fetches: {cold} of {dec} decisions ({share_cold:.1%}, limit {FALLBACK_SHARE_LIMIT:.0%})")
                note(f"wait rule last decision: wait {st.get('wait_last_wait_ms', '?')} ms vs recompute {st.get('wait_last_recompute_ms', '?')} ms; fetch_gate_deferred={st.get('fetch_gate_deferred', '0')}")
            if adaptive:
                caps = cap_samples(serve_text)
                ups = int(st.get("fetch_gate_cap_updates", "0") or 0)
                fbs = int(st.get("fetch_gate_fallbacks", "0") or 0)
                held = int(st.get("fetch_gate_rate_held", "0") or 0)
                if "fetch_gate_fallbacks" in st:          # 09-03 counters: every cap decision is either measured or a fallback
                    share_fb = fbs / max(ups + fbs, 1)
                    (ok if share_fb < FALLBACK_SHARE_LIMIT else bad)(
                        f"adaptive estimator: cap decisions={ups + fbs}, fallbacks={fbs} ({share_fb:.1%}, limit {FALLBACK_SHARE_LIMIT:.0%}), held={held}")
                elif caps:                                # 08-28 counters never counted fallbacks: read the cap samples instead
                    at_fb = sum(1 for c in caps if c == 268435456) / len(caps)
                    (ok if at_fb < FALLBACK_SHARE_LIMIT else bad)(
                        f"adaptive estimator (old counters): {at_fb:.0%} of {len(caps)} cap samples sit at the 256 MB fallback (limit {FALLBACK_SHARE_LIMIT:.0%})")
                else:
                    bad("adaptive arm: no cap samples in the stats lines")
                mn, mx = st.get("fetch_gate_cap_min"), st.get("fetch_gate_cap_max")
                (ok if mn and mx and mn != mx else bad)(f"adaptive cap moved: min={mn} max={mx}")
                if caps:
                    caps_mb = sorted(c / 2**20 for c in caps)
                    med = caps_mb[len(caps_mb) // 2]
                    note(f"cap distribution: median {med:.0f} MB, p10 {caps_mb[len(caps_mb)//10]:.0f}, p90 {caps_mb[(9*len(caps_mb))//10]:.0f}, n={len(caps_mb)}")
            if fixed and not adaptive and not wait and not mtds:
                d = int(st.get("fetch_gate_deferred", "0") or 0)
                (ok if d > 0 else bad)(f"fixed gate acted: fetch_gate_deferred={d} (must be > 0)")
    if device is not None:
        rb = int(device.get("bytes_read", 0)); wb = int(device.get("bytes_written", 0))
        if stock:
            note(f"device: read {rb/1e9:.1f} GB, wrote {wb/1e9:.1f} GB (a stock arm has no tier; any traffic is the model load and the OS)")
        elif lmcache:
            # 09-06 audit: the page-cache reading applies ONLY when the device read nothing (and lm3's 0 GB was the absence of
            # hits, not the page cache); with reads the device serves ~93% of the backend's bytes (risk 9), so say that instead.
            if rb == 0:
                note(f"device: read 0.0 GB, wrote {wb/1e9:.1f} GB (0 GB read = no disk traffic: either every hit came from the page cache or no hit was served -- check hit tokens; a finding, not a fault)")
            else:
                note(f"device: read {rb/1e9:.1f} GB, wrote {wb/1e9:.1f} GB (device-served disk hits; the page cache serves only the remainder, ~7% on T44 l7)")
        else:
            if "bypass" in arm:
                note(f"device: read {rb/1e9:.1f} GB, wrote {wb/1e9:.1f} GB (bypass never reads)")
            else:
                (ok if rb > 0 else bad)(f"device: read {rb/1e9:.1f} GB, wrote {wb/1e9:.1f} GB (a fetch arm must read the device)")
    if results is not None:
        rows = results.get("results", [])
        n = len(rows); errs = sum(1 for r in rows if r.get("error"))
        (ok if n and errs / max(n, 1) < 0.01 else bad)(f"client: {n} rows, {errs} errors")
    verdict = "VOID" if void else "PASS"
    return verdict, lines


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("arm")
    ap.add_argument("--serve")
    ap.add_argument("--results")
    ap.add_argument("--device-reads")
    ap.add_argument("--lmcache", action="store_true")
    a = ap.parse_args(argv)
    serve = a.serve or (f"logs/serve_lmcache_{a.arm}.log" if a.lmcache else f"logs/serve_standard_lru_{a.arm}.log")
    if not os.path.exists(serve):
        print(f"ARM VERDICT {a.arm}: MISSING serve log {serve}"); return 3
    text = open(serve, errors="replace").read()
    res = None
    rp = a.results or f"results/prefetch_ceiling/{a.arm}.json"
    if os.path.exists(rp):
        try:
            res = json.load(open(rp))
        except Exception:
            res = None
    dev = None
    dp = a.device_reads or f"logs/device_reads_{a.arm}.json"
    if os.path.exists(dp):
        try:
            dev = json.load(open(dp))
        except Exception:
            dev = None
    verdict, lines = judge(a.arm, text, res, dev, a.lmcache)
    print(f"ARM VERDICT {a.arm}: {verdict}")
    for ln in lines:
        print(ln)
    return 0 if verdict == "PASS" else 2


if __name__ == "__main__":
    sys.exit(main())
