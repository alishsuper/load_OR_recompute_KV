#!/usr/bin/env python3
"""EFFECT GATE (2026-09-06): verify-by-effect at minute five, not at the end of the arm.

Every lost hour this week had the same shape -- an arm ran cleanly to its end and only then turned out to have measured
nothing: LMCache serving zero hits (hash seed), the LMCache hook on the wrong code path (twice), the wait rule converging
to never-fetch, the drive filling at request 451. This tool reads the live serve log of ONE arm and checks that the arm's
treatment is visibly acting by the time N requests have been served. Runners call it at the 300 and 1,500 request
milestones and abort the arm (without retrying) on FAIL; tools/guards/effect_keeper.sh calls it from outside any runner and
raises an ALERT.

  effect_gate.py ARM --at N      exit 0 = PASS, 2 = FAIL, 3 = no serve log for ARM

What must have moved by N (the arm's kind is read from the serve log's banners; the model from its config line):
  every vLLM-tier arm  : a 'RLKV-SSD tier=' stats line; store_failed == 0; no fatal/ENOSPC lines
  fetching arms        : loads > 0 (bypass arms: loads == 0)
  fixed / adaptive gate: banner; at N >= 1500 fetch_gate_deferred > 0 (the fill phase seldom congests before that)
  wait rule (mode wait): banner; wait_decisions > 0; a measured prefill cost and service rate; at N >= 1500 on Llama-2 a
                         deferral share between 5% and 95% (never-fetch and always-fetch are both failures there); on
                         Qwen only decisions > 0 (its idle tier legitimately yields ~0% deferrals)
  lmcache guard        : EVERY lmcache arm must carry the eviction crash guard, gated or not (T49 c9/c10 died without it)
  lmcache admission    : the admission banner; admit_declined > 0 and admit_stored > 0 (T54: both ways, or it is not a policy)
  restricted policy    : the T68 banner; the policy EVALUATED (decisions > 0) and still a policy rather
                         than a constant (inverted share 20-90% at 1500) -- outside that the fitted
                         quintiles no longer split the live run
  priced admission     : the PRICED banner; the criterion EVALUATED (decisions > 0, cold share < 50% at 1500,
                         a populated P(reuse|k) bucket, theta measured) -- T55, so a constant cannot wear a price's name
  alpha arm (T56)      : an arm named *_a05_* / *_a00_* must show its BACKLOG ALPHA banner at 300; *_a10_* must not
  flip arm (T37b)      : the wait checks + the counterfactual banner; wait_flipped > 0 at 300, flip share 8-35% at 1500,
                         and the decision log joinable to the client rows (rlkv<index>, i.e. RLKV_TTFT_FEED was set)
  mtds rule            : banner; mtds_decisions > 0 and a measured prefill cost
  ttft learner (hybrid): banner + floor banner; ttft_updates > 0 (the client's feed is flowing)
  store admission      : banner; at N >= 1500 store_declined_admission > 0
  offered load (T290)  : an arm whose runner declared at most as many clients as running slots (logs/.offered_load_<arm>) and
                         whose own counters agree (arrivals counted, at most 10% sent a lookup) is not asked for preloads:
                         no request waits by construction, so a zero in the preload's counters is a NOTE
  LMCache arms         : 'LMCache hit tokens' lines with a positive total by N >= 300 (the baseline must serve hits);
                         no 'EngineCore encountered a fatal' line; hook arms: gate_calls > 0 (max across processes);
                         hook wait arms: wait_decisions > 0 and wait_svc_mbps > 0
"""
import os
import re
import sys
import time


_RLKV_ID = re.compile(r"rlkv\d{6}")


P_BAND_SHARED = (100, 2000)   # 11-05 (the user's go): an arm with another job writing beside it (logs/cotenant_<arm>.log), see shared_host()
P_BAND = (100, 1000)     # us/token: the band a rule arm's prefill-cost estimate must sit in (floor 150 until 10-01; ceiling 700 until 10-04)


def rank_latch_split(text, grace_s=60.0):
    """T102b: the worker processes whose LAST stats line still says admit_gate_latched=0 more than grace_s after some peer's
    line first said 1. Only processes that see store offers count (APIServer / EngineCore import the hook and report zeros).
    The grace covers the stats period: a peer adopts within a second, but its next line may be 30 s away."""
    import datetime as _dt
    first_latched = None; last = {}
    for line in text.splitlines():
        if "gate stats:" not in line:
            continue
        kv = dict(re.findall(r"\b(\w+)=(\d+)", line))
        if int(kv.get("admit_offers", 0)) <= 0:
            continue
        m = re.search(r"\((\w+) pid=(\d+)\)", line); who = f"{m.group(1)}:{m.group(2)}" if m else "main"
        t = re.search(r"(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d)", line)
        ts = _dt.datetime.strptime(t.group(1), "%Y-%m-%d %H:%M:%S").timestamp() if t else 0.0
        lat = bool(int(kv.get("admit_gate_latched", 0)))
        if lat and first_latched is None:
            first_latched = ts
        last[who] = (ts, lat)
    if first_latched is None:
        return []
    return sorted(w for w, (ts, lat) in last.items() if not lat and ts - first_latched > grace_s)


def _max_counter(text, key):
    vals = [int(x) for x in re.findall(r"\b%s=(\d+)" % re.escape(key), text)]
    return max(vals) if vals else None


def dec_fields(text, *keys):
    """11-28 (T274): (gpu, hC, hS, <each key's value or "">) for every RLKV-DEC line -- each key read anywhere on its line, so a field
    another fix appends in between (decision 2's " pf=1", T274's " hCe=") never hides it."""
    out = []
    for line in re.findall(r"RLKV-DEC req=\S+ [^\n]*", text):
        m = re.search(r" gpu=(\d+) hits=\d+ hC=(\d+) hS=(\d+) ", line)
        if not m:
            continue
        extra = []
        for k in keys:
            v = re.search(r" %s=(\d+)(?= |$)" % k, line)
            extra.append(v.group(1) if v else "")
        out.append(m.groups() + tuple(extra))
    return out


def _last_tier_line(text):
    m = None
    for m in re.finditer(r"RLKV-SSD tier=.*", text):
        pass
    return m.group(0) if m else None


HOST_STATE = "logs/host_state.csv"


def host_profile_by_effect(arm, marker=None, csv_path=None, now=None, grace_s=60):
    """T114b (09-23). An arm that declares a host power profile -- logs/.host_profile_<arm>, written by the runner before the
    engine starts as 'profile=<p> start=<epoch>' and closed with 'end=<epoch>' -- is judged by EFFECT: every logs/host_state.csv
    row from grace_s after that start to the end (or now) must read that profile. The failure this guards is 08-28 21:24:51,
    when the profile keeper re-pinned `performance` in the same second the runner set power-saver and the treatment arm ran as
    a second control. Keyed on the marker (a property of the arm), never on its name. None when the arm declares nothing;
    otherwise [(kind, message)] with kind in ok / fail / note. Too few rows is a FAIL, not a pass: a sampler that is not
    running verifies nothing."""
    marker = marker or f"logs/.host_profile_{arm}"
    if not os.path.exists(marker):
        return None
    txt = open(marker, errors="replace").read()
    m = re.search(r"profile=(\S+) start=(\d+)", txt)
    if not m:
        return [("fail", f"host profile marker {marker} is unreadable: {txt[:80]!r}")]
    want, start = m.group(1), int(m.group(2))
    e = re.search(r"end=(\d+)", txt)
    end = int(e.group(1)) if e else int(now if now is not None else time.time())
    rows = []
    try:
        with open(csv_path or HOST_STATE) as fh:
            hdr = fh.readline().strip().split(",")
            ti, pi, mi = hdr.index("t"), hdr.index("profile"), hdr.index("cpu_mhz_mean")
            for line in fh:
                f = line.rstrip("\n").split(",")
                if len(f) <= max(ti, pi, mi):
                    continue
                try:
                    t = int(f[ti])
                except ValueError:
                    continue
                if start + grace_s <= t <= end:
                    rows.append((t, f[pi], f[mi]))
    except (OSError, ValueError) as exc:
        return [("fail", f"host profile by effect: cannot read {csv_path or HOST_STATE} ({exc}) -- a guard that cannot read is a guard that passes")]
    if len(rows) < 2:
        return [("fail", f"host profile by effect: {len(rows)} host_state row(s) inside the arm (need >= 2) -- the sampler is not "
                         f"running, so {want!r} is asserted, not verified")]
    wrong = [(t, prof) for t, prof, _ in rows if prof != want]
    out = []
    if wrong:
        out.append(("fail", f"host profile by effect: {len(wrong)} of {len(rows)} rows read {wrong[0][1]!r}, not {want!r} (first at "
                            f"{wrong[0][0]}) -- the keeper or another hand changed the profile mid-arm; the arm is a second control"))
    else:
        out.append(("ok", f"host profile by effect: all {len(rows)} host_state rows inside the arm read {want!r}"))
    mhz = []
    for _, _, x in rows:
        try:
            mhz.append(float(x))
        except ValueError:
            pass
    if mhz:
        out.append(("note", f"cpu_mhz_mean over the arm: mean {sum(mhz) / len(mhz):,.0f}, min {min(mhz):,.0f}, max {max(mhz):,.0f} "
                            f"({len(mhz)} samples)"))
    return out


def shared_host(arm):
    """True when another job writes to the SSD beside this arm (its co-tenant driver's log exists) -- the property the shared-host
    ceiling keys on, never the arm's name (T220/T221's runners and their successors write it)."""
    return os.path.exists(os.path.join("logs", f"cotenant_{arm}.log"))


def cpu_busy_phases(arm):
    """T289: True when the arm's other-job driver was given a schedule with a CPU-busy phase (the letters c, x) -- read from the
    driver's own start line (logs/cotenant_<arm>.log), never from the arm's name."""
    try:
        with open(os.path.join("logs", f"cotenant_{arm}.log"), errors="replace") as fh:
            m = re.search(r"DRIVER START schedule=(\S+)", fh.read())
    except OSError:
        return False
    return bool(m) and any(x in ("c", "x") for x in m.group(1).split(","))


FEW_WAIT_SHARE = 0.10   # T290: "few requests wait" = at most a tenth of the arrivals were sent a lookup (the 2-client stretches of lm_cn1vs / lm_cn2vs: 3-4 %)


def offered_load(arm, marker=None):
    """T290 (12-23, the sweep over the number of clients). (peak clients, running slots) as the arm's runner DECLARED them before
    its engine started -- logs/.offered_load_<arm>, one line 'peak=<n> slots=<n> ...' -- or None when the arm declares nothing or
    the line cannot be read. Keyed on the declaration (a property of the arm), never on its name."""
    try:
        with open(marker or os.path.join("logs", f".offered_load_{arm}"), errors="replace") as fh:
            m = re.search(r"\bpeak=(\d+) slots=(\d+)\b", fh.read())
    except OSError:
        return None
    return (int(m.group(1)), int(m.group(2))) if m else None


def few_wait_by_design(arm, text):
    """T290: (peak, slots, arrivals, lookups sent) when no request waits BY CONSTRUCTION -- and only then. The preload is asked for
    a request that will wait (every running slot taken, or a request ahead of it: rlkv_prefetch.will_wait); with no more clients
    than running slots an arrival finds a free slot, so the preload's counters stay at zero for a treatment that has nothing to
    act on. Two conditions, both needed: (a) the runner declared a peak of clients that does not exceed the slots, and (b) the
    arm's own counters agree -- the arrival hook counted arrivals (it is installed and alive) and at most FEW_WAIT_SHARE of them
    were sent a lookup. A declaration the counters contradict, an inert hook (no arrival counted) or no declaration: None, and the
    arm is judged as every preload arm is."""
    d = offered_load(arm)
    if not d or d[0] > d[1]:
        return None
    arr = _max_counter(text, "pf_arrivals") or 0; sent = _max_counter(text, "pf_sent") or 0
    if arr <= 0 or sent > FEW_WAIT_SHARE * arr:
        return None
    return d + (arr, sent)


def judge(arm, text, n, lmcache=False):
    """The serve-log judgement, then (T114b, 09-23) the host profile by effect -- a wrapper, so that every early return of the
    body (the stock arm's, the pre-LMCache arms') is covered and a control arm is held to its declared profile exactly as the
    treatment arm is."""
    verdict, lines = _judge(arm, text, n, lmcache)
    bad = verdict != "PASS"
    for kind, msg in (host_profile_by_effect(arm) or []):
        lines.append(f"  {'PASS' if kind == 'ok' else 'FAIL' if kind == 'fail' else 'NOTE'}  {msg}")
        bad = bad or kind == "fail"
    return ("FAIL" if bad else "PASS"), lines


def _judge(arm, text, n, lmcache=False):
    lines, bad = [], []
    def ok(msg): lines.append(f"  PASS  {msg}")
    def fail(msg): lines.append(f"  FAIL  {msg}"); bad.append(msg)
    # 09-10: a NOTE records something worth seeing that is not a verdict -- a degenerate price on this
    # substrate is a real answer, not a broken arm, and must not abort it.
    def note(msg): lines.append(f"  NOTE  {msg}")
    # 10-01 (T133): the count stops at the RUNNER's own shutdown. T132 added a check on the FINISHED arm, which reads the log after
    # the teardown; vLLM raises EngineDeadError in the API server while SIGTERM tears the engine down, and that line refused
    # lm_z5lk_s8b4 (1,000 requests OK, every in-run check PASS). The 08-28 smoke hit the same thing (tests/test_llama3_pair.py).
    # A real death logs its fatal line BEFORE any shutdown, so it is still counted.
    cut = text.find("[shutdown] API server: shutdown triggered")
    live = text if cut < 0 else text[:cut]
    pat = r"Errno 28|No space left|EngineCore encountered a fatal|EngineDeadError|CUDA error|OutOfMemory"
    fatal = len([l for l in live.splitlines() if "import_utils.py" not in l and re.search(pat, l)])
    (fail if fatal else ok)(f"fatal/ENOSPC lines: {fatal}")
    if cut >= 0:
        after = len([l for l in text[cut:].splitlines() if "import_utils.py" not in l and re.search(pat, l)])
        if after:
            note(f"{after} fatal-pattern line(s) after the runner's shutdown began -- the teardown's own, not counted")
    model = "qwen" if re.search(r"model'?\s*[:=]\s*'[^']*qwen", text, re.I) else ("llama" if re.search(r"model'?\s*[:=]\s*'[^']*llama", text, re.I) else "unknown")
    # 10-04 (user's go): "no disk load YET" is not "the read path is not wrapped". T140's 1,062-token Qwen arms keep their first
    # ~300 requests' KV inside the 16 GB CPU tier, so at the 300-request check no load had touched the SSD: wait_fin_samples=0 and
    # r_s=0 -- and the keeper alerted on six arms that then PASSED at the end and banked. One such alert, on disk at a launcher's
    # quiet point, skipped T140's second session and refused T97 twice (GPU idle 06:35-09:27 on 10-04). While the arm is still
    # RUNNING and the level stamps say every load so far came from the CPU tier, there is nothing to sample: a NOTE, judged at the
    # end. At the END (the runner's shutdown line is in the log) the same reading is still a FAIL -- T140's 600-token arms never
    # read the SSD at all and stay refused. A disk load WITH no sample is the 09-24 defect and fails at once, as before.
    ended = cut >= 0
    disk_loads = (_max_counter(text, "term_load_disk") or 0) + (_max_counter(text, "term_load_mixed") or 0)
    cpu_loads = _max_counter(text, "term_load_cpu_only") or 0
    no_disk_load_yet = ("TERM TIMERS ACTIVE" in text) and not ended and disk_loads == 0
    # 10-09 03:10 (T148 x1, both arms refused at their END for wait_fin_samples=0): an arm with NO disk tier configured
    # ('local_disk': None) can never sample a finished disk load -- every hit is CPU-resident by design, not by accident (T140's
    # q6 cells had a disk tier and never reached it; these have none). Keyed on the property, at any point of the arm.
    # 12-05 (T279, the network tier): a network arm has no local disk on purpose -- its "disk slot" is the remote backend -- so it is
    # NOT a no-disk-tier arm: its loads over the link must be sampled like disk loads (keyed on the banner).
    no_disk_tier = "'local_disk': None" in text and "SCHED NET TIER ACTIVE" not in text
    pending = f" -- no load has read the SSD yet ({cpu_loads} load(s), all from the CPU tier): nothing to sample; judged at the end of the arm"
    # 12-08 (T281, the preload from the remote tier): an arm whose preload moved every waiting hit into CPU memory before its
    # admission may END without one admission-time load from the remote tier -- that is the treatment acting, not an unwrapped read
    # path. Keyed on the property: the preload's banner, chunks it fetched from the remote source, and NO load that touched the
    # remote tier (a remote load WITH no sample is still the 09-24 defect and fails).
    net_preload_only = ("PREFETCH NET ACTIVE" in text) and (_max_counter(text, "pf_net_keys") or 0) > 0 and disk_loads == 0
    if "STOCK VLLM ARM" in text:
        # T81 (09-11): native vLLM, GPU prefix cache only. Its treatment is the ABSENCE of every tier -- no kv-transfer
        # connector, no LMCache, no RLKV hook -- so the gate checks that nothing is there, and that it is serving. The
        # banner is written by the runner into the serve log before the engine starts, so this keys on the property
        # (what the arm IS), not on its name.
        (ok if "RLKV-SSD tier=" not in text else fail)("stock arm carries no RLKV tier stats line (one present = our connector loaded)")
        (ok if "LMCache hit tokens" not in text and "RLKV-LMCACHE" not in text else fail)("stock arm carries no LMCache lines")
        (ok if "kv_connector" not in text and "OffloadingConnector" not in text else fail)("stock arm carries no kv-transfer connector")
        served = len(re.findall(r"200 OK", text))
        (ok if served >= min(n, 1) else fail)(f"stock arm serving: {served} completed requests by {n}")
        return ("PASS" if not bad else "FAIL"), lines
    if lmcache:
        hits = [int(x) for x in re.findall(r"LMCache hit tokens: (\d+)", text)]
        if n >= 300:
            (ok if sum(hits) > 0 else fail)(f"lmcache hits by {n} requests: {sum(hits):,} tokens over {len(hits)} request lines (0 = the baseline serves nothing)")
        # T60 (09-08): EVERY hook check below is conditional on the hook's own banner, so an ABSENT hook fires
        # nothing and the arm passes. That is how T49 c9 and c10 both reached request ~892 and died: the eviction
        # guard was written, contract-tested on the real class, and never installed in the ungated baseline --
        # sitecustomize calls install() only when an arm sets a gate cap, and a baseline sets none. 0 RLKV lines in
        # both crashed arms, 372 in the gated arm beside them, and nothing anywhere asked. The crash guard is
        # unconditional now, so its absence is a defect in every LMCache arm, and the baseline -- the arm with no
        # other banner to check, and the only arm that has ever crashed -- is exactly the one this catches.
        (ok if "EVICTION CRASH GUARD ACTIVE" in text else fail)(
            "lmcache eviction crash guard installed (absent = the arm can die mid-run during eviction, as c9 and c10 did)")
        # The condition was `"RLKV: LMCACHE" in text`, which the crash-guard banner also satisfies -- so an ungated
        # baseline would be asked for gate_calls it can never have. Key on the GATE's own banner (risk 12: a guard that
        # reads the wrong thing), caught by the tests below before it ever ran.
        if "LMCACHE CONGESTION GATE ACTIVE" in text or "LMCACHE WAIT RULE ACTIVE" in text:
            calls = _max_counter(text, "gate_calls") or 0
            # 10-09 01:55 (T148 x1, CPU-only arm): the congestion gate sits on LMCache's DISK path; with no disk tier configured
            # ('local_disk': None) it has nothing to gate and gate_calls stays 0 while the CPU reads run (term_cpu_reads > 0).
            # Key the expectation on the property, not on the arm: a disk tier present -> the hook must act.
            if "'local_disk': None" in text:
                ok(f"lmcache hook: no disk tier ('local_disk': None) -- the congestion gate sits on the disk path and has nothing to "
                   f"gate; gate_calls={calls} expected 0; CPU reads {_max_counter(text, 'term_cpu_reads') or 0}")
            else:
                (ok if calls > 0 else fail)(f"lmcache hook acting: gate_calls={calls} (max across processes)")
            if "LMCACHE WAIT RULE ACTIVE" in text:
                wd = _max_counter(text, "wait_decisions") or 0; svc = _max_counter(text, "wait_svc_mbps") or 0
                (ok if wd > 0 else fail)(f"lmcache wait rule deciding: wait_decisions={wd} (0 = the rule sits on a path LMCache does not call)")
                (ok if svc > 0 else fail)(f"lmcache wait rule measured service rate: {svc} MB/s")
            if "LMCACHE MTDS RULE ACTIVE" in text:
                # T82: MTDS's Eq. 9 is EXPECTED to be a constant (always-fetch or never-fetch), so there is no band on its
                # decline share -- the checks are that it decided, and that its measured variant had a rate to decide with.
                md = _max_counter(text, "mtds_decisions") or 0
                (ok if md > 0 else fail)(f"lmcache mtds rule deciding: mtds_decisions={md} (0 = the rule sits on a path LMCache does not call)")
                if "measured per-read service rate" in text:
                    bw = _max_counter(text, "mtds_bw_mbps") or 0
                    (ok if bw > 0 else fail)(f"lmcache mtds rule (measured) had a bandwidth: mtds_bw_mbps={bw}")
                dfr = _max_counter(text, "mtds_defer") or 0; fch = _max_counter(text, "mtds_fetch") or 0
                note(f"lmcache mtds rule declined {dfr:,} of {dfr + fch:,} hits ({(100.0 * dfr / max(dfr + fch, 1)):.0f}%) -- a constant is the registered expectation")
        # T108 (09-20): LMCache's OWN token threshold (`min_retrieve_tokens`, the professors' token-size rule as shipped). The
        # arm is keyed on LMCache's config line, not on the arm's name (the 09-06 rule). Its two failures are the two ends of
        # the knob: a K that never skips is always-fetch under a new name, a K that skips every hit is never-fetch under one.
        kconf = [int(x) for x in re.findall(r"'min_retrieve_tokens': (\d+)", text)]
        if kconf and max(kconf) > 0:
            k = max(kconf)
            skipped = len(re.findall(r"but need to load: \d+ < min_retrieve \d+", text))
            loaded = sum(1 for x in re.findall(r"LMCache hit tokens: \d+, need to load: (\d+)", text) if int(x) > 0)
            ctx = [int(x) for x in re.findall(r"max_model_len['\"]?[=:] ?(\d+)", text)]
            never = bool(ctx) and k >= max(ctx)        # T110: no hit can reach the context length, so this K is NEVER-LOAD by design
            if never and n >= 300:
                (ok if skipped > 0 else fail)(f"min_retrieve_tokens={k} >= the context ({max(ctx)}): a NEVER-LOAD arm -- skipped {skipped} hit(s) by {n} requests")
                (ok if loaded == 0 else fail)(f"min_retrieve_tokens={k}: a never-load arm loads nothing -- {loaded} hit(s) loaded"
                                              + ("" if loaded == 0 else " -- it LOADED: the threshold is not above every hit, this is not the never-load bound"))
            elif n >= 300:
                (ok if skipped > 0 else fail)(f"min_retrieve_tokens={k}: the threshold fires -- skipped {skipped} hit(s) by {n} requests"
                                              + ("" if skipped > 0 else " -- it never skipped: this arm is always-fetch under a new name"))
                (ok if loaded > 0 else fail)(f"min_retrieve_tokens={k}: it still loads -- {loaded} hit(s) loaded"
                                             + ("" if loaded > 0 else " -- it skipped EVERY hit: this arm is never-fetch under a new name"))
            else:
                note(f"min_retrieve_tokens={k}: skipped {skipped}, loaded {loaded} so far (judged from 300 requests)")
        # T147 (10-08): vLLM's own GPU prefix cache is the treatment. Keyed on vLLM's config line (enable_prefix_caching=True /
        # False), never on the arm's name: an ON arm must have served some prefix tokens from the cache by 300 requests and an OFF
        # arm must report none -- vLLM prints its own "Prefix cache hit rate" with every stats line.
        pcm = re.findall(r"enable_prefix_caching=(True|False)", text)
        if pcm and n >= 300:
            rates = re.findall(r"Prefix cache hit rate: ([0-9.]+)%", text)
            last = float(rates[-1]) if rates else None
            if pcm[0] == "True":
                (ok if last is not None and last > 0 else fail)(f"GPU prefix cache ON (vLLM's config): hit rate {last}% by {n} requests"
                                                                + ("" if last is not None and last > 0 else " -- the cache served nothing, or vLLM reported no rate"))
            else:
                (ok if last is not None and last == 0 else fail)(f"GPU prefix cache OFF (vLLM's config): hit rate {last}% by {n} requests"
                                                                 + ("" if last is not None and last == 0 else " -- an OFF arm must report 0.0%, or it is not off"))
        # T109 (09-20): the bounded probe and the skip-existing put, keyed on their banners. The probe's failure mode is T107's:
        # a rule that declines and never re-measures. It can only be judged once the rule HAS been declining for a while.
        if "LMCACHE WAIT RULE PROBE INERT" in text:
            fail("the probe is INERT: RLKV_LMCACHE_WAIT_PROBE_STALE_S is set without the wait rule -- the arm is not the treatment it is named for")
        if "LMCACHE WAIT RULE PROBE ACTIVE" in text:
            pr = _max_counter(text, "wait_probe") or 0; dfr = _max_counter(text, "wait_defer") or 0
            age = _max_counter(text, "wait_rate_age_s") or 0; win = _max_counter(text, "wait_probe_stale_s") or 0
            if n >= 600 and dfr >= 20:
                (ok if pr > 0 else fail)(f"the rule declines ({dfr}) and the probe fires: wait_probe={pr}"
                                         + ("" if pr > 0 else " -- a declining rule that never re-measures is T107 again"))
            else:
                note(f"probe armed (window {win} s): wait_probe={pr}, wait_defer={dfr}, held rate {age} s old (judged from 600 requests, once it declines)")
        # T110 (09-21): the wait measured from FINISHED loads. Its failure mode is silent: if LMCacheEngine.retrieve is never timed the
        # arm prices bytes in flight -- T108's rule -- under this arm's name. Keyed on the banner, judged from 300 requests.
        if "FINISHED-LOAD WAIT INERT" in text:
            fail("the finished-load wait is INERT: RLKV_LMCACHE_WAIT_FINISHED=1 without the wait rule or without a timed retrieve -- the arm is T108's rule under a new name")
        if "FINISHED-LOAD WAIT ACTIVE" in text:
            fs = _max_counter(text, "wait_fin_samples") or 0; fp = _max_counter(text, "wait_fin_priced") or 0
            fw = _max_counter(text, "wait_fin_wait_ms") or 0; nd = _max_counter(text, "wait_fin_no_disk") or 0; ov = _max_counter(text, "wait_fin_overlap") or 0
            if n >= 300:
                if fs == 0 and no_disk_tier:
                    ok(f"whole loads are timed: wait_fin_samples=0 -- no disk tier ('local_disk': None): the finished-load wait samples "
                       f"disk loads and has nothing to sample; {cpu_loads} load(s) from the CPU tier")
                elif fs == 0 and no_disk_load_yet:
                    note(f"whole loads are timed: wait_fin_samples=0{pending}")
                elif fs == 0 and net_preload_only:
                    ok(f"whole loads are timed: wait_fin_samples=0 -- no load read the remote tier at admission: the preload had moved "
                       f"every such hit into CPU memory ({_max_counter(text, 'pf_net_keys')} chunk(s) fetched while waiting; {cpu_loads} "
                       f"load(s) from the CPU tier)")
                else:
                    (ok if fs > 0 else fail)(f"whole loads are timed: wait_fin_samples={fs}"
                                             + ("" if fs > 0 else " -- no finished load was ever sampled: the arm prices bytes in flight under this name"))
            note(f"finished-load wait: {fs} sample(s), highest EMA {fw} ms, priced {fp} hit(s) with it; {nd} load(s) without disk bytes, {ov} overlapping")
        if "TERM TIMERS INERT" in text:
            fail("term timers are INERT: RLKV_TERM_TIMERS=1 was set but nothing was wrapped -- the arm measures no level and no "
                 "decision time, and its level columns would be silently empty")
        if "TERM TIMERS ACTIVE" in text:
            # T113. The failure mode is the familiar one: a treatment that is present but measures nothing, so the arm looks
            # banked and its table is blank. Judged from 300 requests, like every other counter here.
            cr = _max_counter(text, "term_cpu_reads") or 0
            lc = _max_counter(text, "term_lookup_calls") or 0
            lu = _max_counter(text, "term_lookup_us") or 0
            lx = _max_counter(text, "term_lookup_us_max") or 0
            dk = _max_counter(text, "term_load_disk") or 0
            cp = _max_counter(text, "term_load_cpu_only") or 0
            mx = _max_counter(text, "term_load_mixed") or 0
            if n >= 300:
                (ok if lc > 0 else fail)(f"the decision time is being measured: term_lookup_calls={lc}"
                                         + ("" if lc > 0 else " -- the lookup client was never wrapped, so t_dec is empty"))
            note(f"levels stamped per load: {dk} disk, {cp} cpu-only, {mx} mixed; CPU reads {cr:,}")
            note(f"t_dec (scheduler round trip): {lc:,} lookups, mean {(lu / lc / 1000.0) if lc else 0:.2f} ms, max {lx / 1000.0:.2f} ms")
        if "SCHED RULE INERT" in text:
            fail("the scheduler-side rule is INERT: RLKV_SCHED_RULE=1 was set but nothing was wrapped -- the arm decides nothing "
                 "under this name")
        sd = _max_counter(text, "sched_decisions") or 0
        if "SCHED RULE ACTIVE" in text:
            # T117. Same failure mode as every treatment here: present but not acting. Judged from 300 requests.
            sm = _max_counter(text, "sched_split_missing") or 0
            sp = _max_counter(text, "sched_p_us") or 0
            sr = _max_counter(text, "sched_recompute") or 0; sc = _max_counter(text, "sched_cut_cpu") or 0
            sa = _max_counter(text, "sched_load_all") or 0; st = _max_counter(text, "sched_tie") or 0
            ru = _max_counter(text, "sched_rule_us_max") or 0; rt = _max_counter(text, "sched_rtt_us_max") or 0
            if n >= 300:
                (ok if sd > 0 else fail)(f"the scheduler-side rule is deciding: sched_decisions={sd}"
                                         + ("" if sd > 0 else " -- no lookup reached a decision; the arm is LMCache as shipped under the rule's name"))
                if sd > 0:
                    (ok if sm <= 0.05 * sd else fail)(f"the tier split reached the scheduler: {sm} of {sd} lookups had no fresh record"
                                                       + ("" if sm <= 0.05 * sd else " -- the side channel is stale or missing; the rule is falling back on most requests"))
                    rs = _max_counter(text, "sched_r_s_mbps") or 0; rc = _max_counter(text, "sched_r_c_mbps") or 0
                    if rs == 0 and rc == 0 and no_disk_tier:
                        # 10-09 03:12 (T148 x1): no disk tier -> no disk read to time (r_s) and the CPU read path carries no service-rate
                        # timer on this stack (the rule prices CPU loads at the link rate; the CPU wait is unmeasured, slide 9's NOT YET);
                        # a coin arm on CPU-resident hits reads 0 / 0 by design. A disk tier present keeps the 09-24 smoke check.
                        ok(f"the workers measured a service rate for the rule: r_s=0 MB/s r_c=0 MB/s -- no disk tier ('local_disk': None), "
                           f"nothing to time on the disk path and no CPU-path rate timer on this stack; {cpu_loads} CPU-tier load(s)")
                    elif rs == 0 and rc == 0 and no_disk_load_yet:
                        note(f"the workers measured a service rate for the rule: r_s=0 MB/s r_c=0 MB/s{pending}")
                    else:
                        (ok if (rs > 0 or rc > 0) else fail)(f"the workers measured a service rate for the rule: r_s={rs} MB/s r_c={rc} MB/s"
                                                              + ("" if (rs > 0 or rc > 0) else " -- 0 = the read path was not wrapped and every decision took the cold-fetch escape (09-24 smoke)"))
                    # 10-01 (user's go): the floor is 100, not 150. The roofline puts an idle Llama-2 prefill at 105-144 us/token, and
                    # T136's short-prompt arm read 148 at 300 requests (223 by 600) -- a true price, alerted as a broken estimator.
                    # Every broken estimate seen so far read 0, 40, 2,346 or 8,642: all still outside 100-700.
                    # 10-04 (user's go): the ceiling is 1,000, not 700. On T97's production-shaped trace (short, mixed-length prompts: the
                    # per-step overhead weighs more per token) the estimate sits at 620-760 -- 637 and 659 in the two rule arms that banked,
                    # 745 and 759 in the two the gate ended -- and T139's conversation arms had already read 435-569. A true price of a
                    # workload class, not a broken estimator: every broken value above is still outside 100-1,000.
                    # 11-05 (the user's go): with another job writing beside the arm the ceiling is 2,000. T221's gated arm read 1,047 at
                    # 900 requests in the writer's phase on a 4 GB tier (P's first run 287-329): the engine's steps stall under the writer
                    # and the step-loop estimate carries the stalls -- the price a prefill has right then. 2,346 and 8,642 stay outside.
                    band = P_BAND_SHARED if shared_host(arm) else P_BAND
                    (ok if band[0] <= sp <= band[1] else fail)(f"the engine's prefill cost is being read: sched_p_us={sp}" + (" (shared host)" if band is P_BAND_SHARED else "")
                                                        + ("" if band[0] <= sp <= band[1] else f" -- outside {band[0]}-{band[1]:,} us/token; the step-loop estimate is not the cost T114 measured (341-427 on Llama)"))
                    (ok if "LMCACHE MEASURE MODE ACTIVE" in text or "LMCACHE WAIT RULE ACTIVE" in text else fail)(
                        "the worker measures the finished-load wait under the rule (measure mode)"
                        + ("" if ("LMCACHE MEASURE MODE ACTIVE" in text or "LMCACHE WAIT RULE ACTIVE" in text)
                           else " -- no measure-mode banner: the load would be priced as bytes/rate only, T108's form that lost by 2,248 ms"))
                    if "SCHED COIN MODE ACTIVE" in text:
                        # T136: a coin arm is a measurement of BOTH paths; one that stopped flipping measures one path only
                        cl = _max_counter(text, "sched_coin_load") or 0; cn = _max_counter(text, "sched_coin_rec") or 0
                        m = re.search(r"SCHED COIN MODE ACTIVE p_load=([0-9.]+)", text)
                        pl = float(m.group(1)) if m else 0.5
                        share = cl / float(cl + cn) if cl + cn else 0.0
                        blocks = "SCHED COIN BLOCKS ACTIVE" in text
                        # T92 (10-08): with the share alternating by block the arm-wide share is not the set one; the check is per block
                        # T165 (10-16): a coin PINNED to one side (p_load 1.0: every hit loaded; 0.0: every hit recomputed) measures one
                        # path by design -- its first arm ended here at 300 requests for "one side is missing". Keyed on the banner's set
                        # value, never the arm name: a pinned coin must take its side on every decision and never the other.
                        pinned = not blocks and pl in (0.0, 1.0)
                        if pinned:
                            side, other = (cl, cn) if pl == 1.0 else (cn, cl)
                            good = side > 0 and other == 0
                            (ok if good else fail)(f"the coin is pinned (set {pl:.2f}): {cl} loaded / {cn} recomputed"
                                                   + ("" if good else " -- a pinned coin took the other side, or decided nothing"))
                        else:
                            good = cl > 0 and cn > 0 and (blocks or cl + cn < 40 or abs(share - pl) <= 0.15)
                            (ok if good else fail)(f"the coin is flipping: {cl} loaded / {cn} recomputed (load share {share:.2f}, "
                                                   + (f"blocks: judged per block below)" if blocks else f"set {pl:.2f}, band +/- 0.15 from 40 flips)")
                                                   + ("" if good else " -- one side is missing or the share is off: the arm cannot compare the two paths"))
                        if blocks:
                            hl, hr = _max_counter(text, "sched_coin_h_load") or 0, _max_counter(text, "sched_coin_h_rec") or 0
                            ll, lr = _max_counter(text, "sched_coin_l_load") or 0, _max_counter(text, "sched_coin_l_rec") or 0
                            hs = hl / float(hl + hr) if hl + hr else 0.0; ls = ll / float(ll + lr) if ll + lr else 0.0
                            both = n < 300 or (hl > 0 and hr > 0 and ll > 0 and lr > 0 and hs > ls)
                            (ok if both else fail)(f"the coin's share alternates by block: high blocks {hl} loaded / {hr} recomputed (share {hs:.2f}), "
                                                   f"low blocks {ll} / {lr} (share {ls:.2f})"
                                                   + ("" if both else " -- a block has a side missing or the shares do not alternate: no within-arm contrast"))
                        # T156 (10-12): the decision line carries the request's wait in line up to the decision (admit_ms, LAST on the
                        # line); a coin arm's CPU term is read on TTFT minus it. Judged where the lines carry the field (code before T156
                        # does not print it): a wait of -1 means vLLM's arrival time never reached the rule -- nothing to subtract.
                        aw = [int(x) for x in re.findall(r"RLKV-DEC .* admit_ms=(-?\d+)$", text, re.M)]
                        if aw:
                            known = [x for x in aw if x >= 0]
                            med = sorted(known)[len(known) // 2] if known else -1
                            good = len(known) >= 0.95 * len(aw) and 0 <= med <= 600000
                            (ok if good else fail)(f"the decision line carries the wait in line: {len(known)} of {len(aw)} lines read admit_ms >= 0, "
                                                   f"median {med:,} ms"
                                                   + ("" if good else " -- the arrival time is not reaching the rule, or the clock is wrong: "
                                                      "T156's after-the-wait reading has nothing to subtract"))
            if "SCHED OFFLINE ESTIMATE ACTIVE" in text:
                # T215 (11-02): the offline-estimate rule prices EVERY decision from the constants in its banner, never from the live
                # terms: the counter must equal the decisions, and every decision line must carry the banner's p_us and the off=1
                # suffix with the measured terms it set aside. A line priced at the live EMA is the rule under the estimate's name.
                od = _max_counter(text, "sched_offline_decisions") or 0
                mb = re.search(r"SCHED OFFLINE ESTIMATE ACTIVE p_us=([0-9.]+)", text)
                p0 = int(float(mb.group(1))) if mb else None
                dec_p = [int(x) for x in re.findall(r"RLKV-DEC .* p_us=(\d+) ", text)]
                offs = len(re.findall(r"RLKV-DEC .* off=1 mp_us=", text))
                good = n < 300 or (sd > 0 and od == sd and p0 is not None and dec_p and all(x == p0 for x in dec_p) and offs == len(dec_p))
                (ok if good else fail)(f"the offline estimate prices every decision from its constants: {od} of {sd} decisions, p_us {p0} on "
                                       f"{sum(1 for x in dec_p if x == p0)} of {len(dec_p)} lines, {offs} with the measured terms logged beside"
                                       + ("" if good else " -- a decision was priced from the live terms, or the measured terms are not logged: "
                                          "the arm is not the offline-estimate rule"))
            note(f"decisions: {sr} recompute, {sc} cpu-prefix, {sa} load-all, {st} tie(s); rule arithmetic max {ru / 1000.0:.2f} ms, round trip max {rt / 1000.0:.2f} ms")
            if "SCHED PROBE ACTIVE" in text:
                # T155b: the one-chunk probe keeps a declining rule measuring the drive; reported, not judged (a quiet drive needs none)
                note(f"probes: {_max_counter(text, 'sched_probe') or 0} one-chunk disk probe(s) (RLKV_SCHED_PROBE_S)")
            if "SCHED CURRENT RATE ACTIVE" in text and n >= 300:
                # T239: decision 1 at the drive's current rate. By 300 requests the worker has read the drive (loads, probes, preloads)
                # and those reads must have reached the window (sched_now_reads); none means the worker publishes the old EMA under the
                # treatment's name. The probes' chunks are reported: one each while the drive is slow, more when a read says faster.
                heard = _max_counter(text, "sched_now_reads"); npr = _max_counter(text, "sched_probe") or 0; nch = _max_counter(text, "sched_probe_chunks")
                if heard is None or nch is None:
                    fail("decision 1's current rate is named but its counters never appeared: the arm prices at the old average")
                else:
                    # 12-03 (T275 tt2 s, the tool-agent trace: 3 loads by 300 requests, all from the CPU tier): no drive read YET is
                    # the 10-04 case -- a NOTE while the arm runs and no load has read the SSD, judged at the end (still a FAIL there).
                    (ok if heard > 0 else (note if no_disk_load_yet else fail))(
                        f"decision 1's current rate: {heard} drive read(s) heard, {npr} probe(s) reading {nch} chunk(s)"
                        + ("" if heard > 0 else (pending if no_disk_load_yet else " -- no drive read reached the window")))
            # T276 (step 21, 12-03): the CPU tier's rate measured live. Under its banner the H2D timer must be installed, every load
            # from CPU memory to the GPU timed (RLKV-H2D lines / sched_h2d_samples) and decision 1 must price with it (rC > 0 on its
            # decision lines). Before any load at all there is nothing to time: the 10-04 rule -- a NOTE while the arm runs, judged at
            # the end. A timer acting without the banner is the treatment under a control's name.
            h2d_lines = len(re.findall(r"RLKV-H2D bytes=\d+", text)); h2d_n = max(h2d_lines, _max_counter(text, "sched_h2d_samples") or 0)
            rc_dec = len(re.findall(r"RLKV-DEC [^\n]*rC_mbps=[1-9]", text))
            if "SCHED CPU LIVE ACTIVE" in text and n >= 300:
                no_load_yet = ("TERM TIMERS ACTIVE" in text) and not ended and (disk_loads + cpu_loads) == 0
                (ok if "H2D TIMER ACTIVE" in text else fail)("the CPU tier's rate live: the H2D timer is installed (RLKV H2D TIMER ACTIVE)"
                                                             + ("" if "H2D TIMER ACTIVE" in text else " -- absent: nothing times the loads"))
                if h2d_n == 0 and no_load_yet:
                    note("the CPU tier's rate live: 0 load(s) timed -- no load has reached the GPU yet: nothing to time; judged at the end of the arm")
                else:
                    (ok if h2d_n > 0 else fail)(f"the CPU tier's rate live: {h2d_n} load(s) timed from CPU memory to the GPU"
                                                + ("" if h2d_n > 0 else " -- loads ran and none was timed"))
                    (ok if rc_dec > 0 or h2d_n == 0 else fail)(f"decision 1 prices the CPU part at the measured rate: {rc_dec} decision(s) with rC > 0"
                                                              + ("" if rc_dec > 0 or h2d_n == 0 else " -- loads were timed but no decision used the rate"))
            elif h2d_lines > 0:
                fail(f"a CONTROL arm shows {h2d_lines} RLKV-H2D line(s): the CPU tier's rate is measured under a control's name")
            if "SCHED PROBE PRICED" in text:
                # T191: the probe priced -- how many probes the pricing withheld and the last interval it set; reported, not judged
                note(f"priced probe: {_max_counter(text, 'sched_probe_held') or 0} probe(s) withheld by the pricing, the last interval "
                     f"{_max_counter(text, 'sched_probe_iv_s') or 0} s (RLKV_SCHED_PROBE_DUTY / _MAX_S)")
            if "SCHED PROBE PRICED FROM THE LAST READ" in text:
                # T192: the interval priced from the last disk read. Once two probes have gone out a disk read is held, so the pricing
                # must have used it; none means the worker never published r_s_last_bps -- the arm is T191's, not the treatment.
                npr = _max_counter(text, 'sched_probe') or 0; nlast = _max_counter(text, 'sched_probe_last') or 0
                if npr >= 2:
                    (ok if nlast > 0 else fail)(f"the probe is priced from the last read: {nlast} pricing(s) used it after {npr} probe(s), "
                                                f"the last read {_max_counter(text, 'sched_probe_last_mbps') or 0} MB/s")
                else:
                    note(f"probe priced from the last read: {npr} probe(s) so far -- judged once two have gone out")
            if "SCHED PROBE KEYED ON THE DEVICE" in text:
                # T206: the probe keyed on the drive's own counters. The sampler must be alive in the deciding process (RLKV-DEV lines)
                # and must have read the device (samples > 0); the probe's held / triggered counts are reported, not judged (a run with
                # no other job never sees the device busy).
                ndev = len(re.findall(r"RLKV-DEV dev=\S+ util=", text)); nsmp = _max_counter(text, "sched_dev_samples") or 0
                (ok if ndev >= 1 and nsmp >= 1 else fail)(f"the device sampler is alive: {ndev} RLKV-DEV line(s), {nsmp} sample(s), busy on "
                                                           f"{_max_counter(text, 'sched_dev_busy_samples') or 0}, {_max_counter(text, 'sched_dev_transitions') or 0} transition(s)"
                                                           + ("" if ndev >= 1 and nsmp >= 1 else " -- RLKV_SCHED_DEVICE names a device /proc/diskstats does not list, or the sampler never started"))
                note(f"device-keyed probe: {_max_counter(text, 'sched_probe_dev_held') or 0} probe(s) withheld while busy, "
                     f"{_max_counter(text, 'sched_probe_dev_trig') or 0} sent on the device going quiet")
            if "SCHED CPU PART COUNTED BEYOND THE GPU PREFIX" in text:
                # T194: the CPU part counted beyond the GPU's prefix. Every decision line must carry the adjusted counts, and every
                # line whose GPU prefix covers a whole chunk of a counted hit must show them moved; otherwise the arm prices the cuts as
                # every arm before T194 did and reports itself as the fix.
                # 10-27 (T201): with T195's fix on too, " t0S_ms=N" sits between hSb and admit_ms -- the pattern allows it (T201's c6qz was
                # stopped at 300 requests by this check reading 0 of 243 lines while 13 CPU chunks had moved)
                # 11-28 (T274): read hCb / hSb ANYWHERE on the line -- decision 2's " pf=1" (and T274's hCe / hSe) sit between them and
                # admit_ms, so the old adjacent pattern read 0 lines carrying them and would have failed a full-system arm with T194 on
                dl = dec_fields(text, "hCb", "hSb")
                carry = [d for d in dl if d[3] != ""]
                should = [d for d in carry if int(d[0]) // 256 > 0 and (int(d[1]) + int(d[2])) > 0]
                moved = [d for d in should if (int(d[3]), int(d[4])) != (int(d[1]), int(d[2]))]
                if len(dl) >= 20:
                    (ok if len(carry) >= 0.95 * len(dl) and len(moved) == len(should) else fail)(
                        f"the CPU part is counted beyond the GPU prefix: {len(carry)} of {len(dl)} decision lines carry hCb / hSb; "
                        f"{len(moved)} of {len(should)} with a GPU-covered chunk moved; {_max_counter(text, 'sched_beyond_gpu_cpu_chunks') or 0} "
                        f"CPU chunk(s) taken off the CPU count")
                else:
                    note(f"CPU part beyond the GPU prefix: {len(dl)} decision line(s) so far -- judged from 20")
            if "SCHED NET TIER ACTIVE" in text:
                # T279 (12-05): the network tier -- the KV cache on another machine behind a shared link (LMCache's lm:// remote backend).
                # Keyed on the banner: LMCache has a remote backend; its chunks reach the rule's split; its reads are timed into the rule's
                # rate and the gate's finished-load wait; the link's sampler is alive when the busy flag is on. Before any remote load a
                # zero is a NOTE (the 10-04 rule: judged at the end); at the end it FAILS.
                rc = _max_counter(text, "sched_net_remote_chunks") or 0; nr = _max_counter(text, "sched_net_reads") or 0
                gr = _max_counter(text, "net_reads") or 0
                (ok if re.search(r"remote_url'?\s*[:=]\s*'lm://", text) else fail)(
                    "LMCache has the remote backend the arm is named for (remote_url lm://...)")
                if n >= 300 or ended:
                    (ok if rc > 0 else (fail if ended else note))(f"the remote tier's chunks reach the rule's split: {rc} counted"
                                                                  + ("" if rc > 0 else " -- none yet"))
                    if nr == 0 and net_preload_only:
                        note(f"the remote tier's reads are timed into the rule's rate: 0 admission-time read(s) -- the preload fetched "
                             f"{_max_counter(text, 'pf_net_keys')} chunk(s) while the requests waited, each heard by the rule's current rate")
                    else:
                        (ok if nr > 0 else (fail if ended else note))(f"the remote tier's reads are timed into the rule's rate: {nr} read(s), "
                                                                      f"{(_max_counter(text, 'sched_net_bytes') or 0) / 1e9:.1f} GB")
                    if "RLKV-LMCACHE gate stats" in text:
                        (ok if "LMCACHE GATE NET TIER ACTIVE" in text else fail)(
                            "the gate times the remote reads into the finished-load wait" + ("" if "LMCACHE GATE NET TIER ACTIVE" in text
                                                                                            else " -- remote loads would yield no wait sample"))
                        note(f"the gate's remote reads: {gr}")
                if "busy flag the rule's own remote reads" in text:
                    note("the link's busy flag is stepped from the rule's own remote reads (no sampler)")
                if "busy flag /sys/class/net/" in text:
                    (ok if "RLKV-DEVQ dev=net:" in text else (fail if (n >= 300 or ended) else note))(
                        "the link's busy flag is sampled (RLKV-DEVQ dev=net:...)")
            if "SCHED NET TWIN ACTIVE" in text:
                # T280 (12-07): the busy flag's source is a network twin's state file (experiments/network_tier/twin_poller.py). Keyed
                # on the banner: the twin was read (a fresh record stepped the flag at least once) and the windows that fell back to the
                # interface's counters (file missing, not ok or stale) are a minority. No record read is a NOTE while the arm runs (the
                # sampler starts at the first decision) and a FAIL at the end: the arm was the stage-1 arm under the twin's name.
                tr = _max_counter(text, "sched_net_twin_reads") or 0; ts = _max_counter(text, "sched_net_twin_stale") or 0
                tb = _max_counter(text, "sched_net_twin_busy") or 0; te = _max_counter(text, "sched_net_twin_errors") or 0
                (ok if tr > 0 else (fail if ended else note))(
                    f"the twin's state file is read into the link's busy flag: {tr} record(s), {tb} busy"
                    + ("" if tr > 0 else " -- none yet (is the poller running and RLKV_SCHED_NET_TWIN its --out file?)"))
                if tr > 0 or ts > 0:
                    minority = ts < tr
                    (ok if minority else (fail if ended else note))(
                        f"the twin's fallbacks to the interface's counters are a minority: {ts} window(s) against {tr} record(s) read"
                        + ("" if minority else " -- the flag came mostly from the counters, not the twin"))
                if te:
                    note(f"the twin's reader caught {te} error(s) (each one read as an absent record)")
                if "SCHED NET TWIN ACTIVE mode=rate" in text:
                    note(f"twin mode rate: {_max_counter(text, 'sched_net_twin_priced') or 0} decision(s) priced at the path's left bandwidth")
            # T289 (12-12): the slower of the twin's view and the host's own rate, keyed on its banner. An arm that announces it must
            # COUNT it and, by the end of a run with CPU-busy phases (the driver's schedule), must have priced at least one remote
            # part at the host's own rate, or it was the arm without the switch under its name; in a run without such phases a
            # zero is what the registration expects (a NOTE). How many choices it changed is the treatment's effect, noted.
            if "SCHED NET TWIN AND OWN RATE ACTIVE" in text:
                (ok if "SCHED NET TWIN ACTIVE" in text else fail)("the host's own rate rides on the twin's banner")
                ow = {k: _max_counter(text, "sched_net_own_" + k) for k in ("checks", "none", "used", "changed", "last_mbps")}
                if ow["checks"] is None or ow["used"] is None:
                    fail("the counters of the host's own rate (sched_net_own_checks, sched_net_own_used) are not in the stats line -- the "
                         "switch is announced but nothing counts what it did")
                elif n >= 300 or ended:
                    cpu_run = cpu_busy_phases(arm)
                    msg = (f"the host's own rate: {ow['checks']} remote part(s) priced while the path read quiet, {ow['used']} of them at the "
                           f"host's own rate (last {ow['last_mbps'] or 0} MB/s), {ow['none']} without a fresh one; the choice changed "
                           f"{ow['changed']} time(s); decision 2's gate priced {_max_counter(text, 'pf_net_gate_ownq_priced') or 0} arrival(s) at it")
                    if ow["used"] > 0:
                        ok(msg)
                    elif cpu_run:
                        (fail if ended else note)(msg + (" -- never used in a run with CPU-busy phases: the arm is its control under the own rate's name"
                                                         if ended else " -- not used yet; judged at the end of the arm (its schedule has CPU-busy phases)"))
                    else:
                        note(msg + " -- none in a run without CPU-busy phases, as expected")
            elif "SCHED NET TWIN AND OWN RATE NOT ACTIVE" in text:
                fail("the host's own rate is NOT ACTIVE: RLKV_SCHED_NET_TWIN_OWN without the twin active or without the worker's current "
                     "rate -- the arm is not the treatment it is named for")
            elif (_max_counter(text, "sched_net_own_used") or 0) > 0:
                fail(f"an arm without the banner of the host's own rate shows sched_net_own_used={_max_counter(text, 'sched_net_own_used')}: "
                     f"the own rate priced a decision in an arm that is not named for it")
            # 12-17: the rule's own busy flag beside the twin's, keyed on its banner: it must ride on the twin, its counters must be there,
            # and by the end its flag must have been fed; in a run with CPU-busy phases it must have called at least one path busy that
            # the twin read quiet, or the arm was its control under another name.
            if "SCHED NET TWIN OR OWN FLAG ACTIVE" in text:
                (ok if "SCHED NET TWIN ACTIVE" in text else fail)("the two busy flags ride on the twin's banner")
                ei = {k: _max_counter(text, "sched_net_either_" + k) for k in ("samples", "slow", "flips", "own_busy", "probes")}
                if ei["samples"] is None or ei["own_busy"] is None:
                    fail("the counters of the two busy flags (sched_net_either_samples, sched_net_either_own_busy) are not in the stats line")
                elif n >= 300 or ended:
                    msg = (f"the rule's own busy flag beside the twin's: {ei['samples']} sample(s), {ei['slow']} slow, {ei['flips']} flip(s); "
                           f"{ei['own_busy']} decision(s) priced as busy while the twin read quiet; {ei['probes']} probe(s) sent while it read busy")
                    if ei["samples"] > 0 and (ei["own_busy"] > 0 or not cpu_busy_phases(arm)):
                        ok(msg)
                    else:
                        (fail if ended else note)(msg + (" -- never used: the arm is its control under the two flags' name" if ended else " -- not used yet; judged at the end of the arm"))
            elif "SCHED NET TWIN OR OWN FLAG NOT ACTIVE" in text:
                fail("the two busy flags are NOT ACTIVE: RLKV_SCHED_NET_TWIN_OR_SELF without the twin or the worker's current rate, or beside the own rate's switch")
            if "SCHED NET SELF FLAG ACTIVE" in text:
                # T281 (12-08): the busy flag from the rule's OWN remote reads (the smarter blind rule). Keyed on the banner: the
                # flag must have been fed (a new sample stepped it) -- none while the arm runs is a NOTE (no remote read yet), none
                # at the end a FAIL: the arm was the rule with a flag that never moved. It must not also read the twin.
                c = {k: (_max_counter(text, "sched_net_self_" + k) or 0) for k in ("samples", "slow", "streaks", "flips", "probes")}
                (fail if "SCHED NET TWIN ACTIVE" in text else ok)("the self flag is the flag's only source (no twin beside it)")
                if n >= 300 or ended:
                    (ok if c["samples"] > 0 else (fail if ended else note))(
                        f"the rule's own remote reads feed its busy flag: {c['samples']} sample(s), {c['slow']} slow in {c['streaks']} "
                        f"streak(s), {c['flips']} flip(s), {c['probes']} probe(s) sent while it read busy"
                        + ("" if c["samples"] > 0 else " -- no sample yet"))
            elif "SCHED NET SELF FLAG NOT ACTIVE" in text:
                fail("the self flag is NOT ACTIVE: RLKV_SCHED_NET_SELF_FLAG without the network tier / DEVQ, or beside the twin -- the arm is not the treatment it is named for")
            if "SCHED KEEP DECLINE ACTIVE" in text:
                # T277 (12-04): a declined request stays declined when vLLM asks again (LMCache's lookup cache answered the repeat and the
                # hit loaded in full -- step 23's request 318, 39.9 s). The property, keyed on the banner: no request whose LAST decision was
                # recompute is loaded (a GPU-0 "Retrieved N" with N > 0). The kept and re-looked counts are the treatment's effect, noted.
                last, got = {}, {}
                for m in re.finditer(r"RLKV-DEC req=cmpl-rlkv(\d+)-\S+ .*?class=(\w+)", text):
                    last[m.group(1)] = m.group(2)
                for m in re.finditer(r"Worker_TP0 .*?\[req_id=cmpl-rlkv(\d+)-\S+\] Retrieved (\d+) out of", text):
                    got[m.group(1)] = got.get(m.group(1), 0) + int(m.group(2))
                leaked = sorted(r for r, c in last.items() if c == "recompute" and got.get(r, 0) > 0)
                (ok if not leaked else fail)(f"a declined request stays declined: {len(leaked)} of {sum(1 for c in last.values() if c == 'recompute')} "
                                             f"declined request(s) loaded anyway" + (f" ({', '.join(leaked[:3])})" if leaked else ""))
                note(f"kept declines: {_max_counter(text, 'sched_decline_kept') or 0} repeat ask(s) answered from the lookup cache and kept "
                     f"declined, {_max_counter(text, 'sched_decline_relooked') or 0} looked up afresh")
            if "SCHED CPU PART COUNTED ON EVERY RANK" in text:
                # T274: the CPU part counted on every rank. Every decision line must carry the every-rank counts from both ranks (a line
                # read from one rank alone cannot count on "every" rank); they never show more CPU chunks than the one rank's count nor
                # change the hit's chunk total -- else the arm prices the one-rank split, as every arm before T274 did, under the
                # treatment's name. How often another rank lowered the count is the treatment's effect, reported, not judged (a run
                # whose preloads always land on both ranks moves nothing).
                dl = dec_fields(text, "hCe", "hSe", "ranks")
                carry = [d for d in dl if d[3] != ""]
                both = [d for d in carry if int(d[5]) >= 2]
                bad = [d for d in carry if int(d[3]) > int(d[1]) or int(d[3]) + int(d[4]) != int(d[1]) + int(d[2])]
                moved = [d for d in carry if int(d[3]) < int(d[1])]
                if len(dl) >= 20:
                    (ok if len(carry) >= 0.95 * len(dl) and len(both) >= 0.95 * len(carry) and not bad else fail)(
                        f"the CPU part is counted on every rank: {len(carry)} of {len(dl)} decision lines carry hCe / hSe, {len(both)} of them "
                        f"from two or more ranks; {len(bad)} with more CPU chunks than the one rank's count or another chunk total")
                    note(f"every-rank split: another rank lowered the CPU count on {len(moved)} of {len(carry)} decision lines; "
                         f"{_max_counter(text, 'sched_every_rank_cpu_chunks') or 0} CPU chunk(s) moved to the disk count")
                else:
                    note(f"CPU part on every rank: {len(dl)} decision line(s) so far -- judged from 20")
            if "SCHED READ PRICED AS A FIXED COST PLUS BYTES" in text:
                # T195: the read as a fixed cost plus bytes. The decision lines carry the published fixed cost; once 20 whole-hit loads
                # have read the disk (sizes spanning the fit's 1.5x), the worker must have accepted a fit and published a t0 > 0 -- else the
                # arm prices reads as bytes / time, as every arm before T195 did, under the treatment's name.
                # 10-26 (T201): count only the whole-hit loads that read the DISK (hS > 0, or hSb > 0 where the counts were moved) -- a model
                # whose hits sit in CPU memory (Qwen2.5) loads whole without a disk read and gives the fit nothing to fit; and judge the
                # fit by having RUN (accepted or rejected for a narrow size span), not by its outcome
                t0s = [int(x) for x in re.findall(r"RLKV-DEC req=\S+ .*? t0S_ms=(\d+)", text)]
                disk_all = 0
                for m in re.finditer(r"RLKV-DEC req=\S+ .*? hS=(\d+) .*?class=all .*?(?: hSb=(\d+))?(?: t0S_ms=\d+)? admit_ms=", text):
                    if int(m.group(2) if m.group(2) is not None else m.group(1)) > 0:
                        disk_all += 1
                fits, rejects = _max_counter(text, 'sched_read_fits') or 0, _max_counter(text, 'sched_read_fit_rejects') or 0
                if disk_all >= 20:
                    (ok if fits + rejects > 0 else fail)(
                        f"the read is priced as a fixed cost plus bytes: {fits} accepted fit(s), {rejects} rejected; t0 on the decision lines up to "
                        f"{max(t0s) if t0s else 0} ms after {disk_all} whole-hit load(s) from the disk")
                else:
                    note(f"read as a fixed cost plus bytes: {disk_all} whole-hit load(s) from the disk so far -- judged from 20")
            # T132: the estimator's floor and its per-request samples, so a jump is attributable
            note(f"prefill-cost samples: {_max_counter(text, 'sched_p_reqs') or 0} priced, {_max_counter(text, 'sched_p_small_skipped') or 0} "
                 f"too small to price, largest single sample {_max_counter(text, 'sched_p_sample_max_us') or 0} us/token")
            note(f"CPU part priced at the host-to-GPU link rate (no measured CPU rate) on "
                 f"{_max_counter(text, 'sched_r_c_fallback') or 0} decision(s)")
        elif sd > 0:
            fail(f"a CONTROL arm shows sched_decisions={sd}: the scheduler-side rule is acting under a control's name")
        # T158 (10-13): the accounting-only admit log -- an arm that carries it is read after the wait; lines reading -1 (or none)
        # mean vLLM's arrival time never reached the hook and there is nothing to subtract.
        if "ADMIT LOG ACTIVE" in text:
            aw = [int(x) for x in re.findall(r"RLKV-ADMIT req=\S+ admit_ms=(-?\d+)", text)]
            known = [x for x in aw if x >= 0]
            med = sorted(known)[len(known) // 2] if known else -1
            good = bool(aw) and len(known) >= 0.95 * len(aw) and 0 <= med <= 600000
            (ok if good else fail)(f"the admit log carries the wait in line: {len(known)} of {len(aw)} lines read admit_ms >= 0, median {med:,} ms"
                                   + ("" if good else " -- nothing to subtract; T158's after-the-wait reading needs it"))
        # T150 (10-09): prefetch during the wait, keyed on its banner. The failure mode is every treatment's: present but not
        # acting. Under load the scheduler must have looked up at arrival, the workers must have promoted disk chunks into the
        # CPU tier, and a prefetched request must have been admitted with its hit CPU-resident. A control that carries prefetch
        # counters is the treatment under a control's name; the prefetch without the rule is LMCache's always-load (INERT).
        pf_sent = _max_counter(text, "pf_sent") or 0; pf_prom = _max_counter(text, "pf_promoted_keys") or 0
        pf_cpu = _max_counter(text, "pf_admit_cpu_only") or 0
        if "PREFETCH AT ARRIVAL ACTIVE" in text:
            (ok if "SCHED RULE ACTIVE" in text else fail)("the prefetch rides on the rule's banner (the rule prices the promoted hit at admission)")
            # T290 (12-23): with no more clients than running slots no request waits, and the preload is asked for waiting requests
            # only -- its five "is it acting" checks below read a zero as a NOTE when the runner declared such a load AND the arm's
            # own counters agree (few_wait_by_design). Without the declaration, or with it contradicted, nothing changes.
            fw = few_wait_by_design(arm, text)
            by_design = "" if fw is None else (f" -- at most {fw[0]} client(s) for {fw[1]} running slot(s), declared by the runner: {fw[2] - fw[3]} of "
                                               f"{fw[2]} arrivals were sent no lookup; a preload has nothing to act on (not judged)")
            dl = offered_load(arm)
            if fw is not None:
                note(f"the offered load: at most {fw[0]} client(s) for {fw[1]} running slot(s) (logs/.offered_load_{arm}); {fw[3]} of {fw[2]} arrivals were sent a lookup")
            elif dl and dl[0] <= dl[1] and n >= 300:
                note(f"the offered load is declared as at most {dl[0]} client(s) for {dl[1]} slot(s), but {pf_sent} of {_max_counter(text, 'pf_arrivals') or 0} "
                     f"arrivals were sent a lookup (more than {FEW_WAIT_SHARE:.0%}, or no arrival counted): judged as every preload arm")
            if n >= 300:
                (ok if pf_sent > 0 else (note if fw else fail))(f"the scheduler looked up at arrival: pf_sent={pf_sent} (skipped, no wait: {_max_counter(text, 'pf_skipped_idle') or 0})"
                                              + ("" if pf_sent > 0 else (by_design if fw else " -- no request waited or the arrival hook is inert")))
                # 12-03 20:53 (T275 tt1 s, the effect keeper): under the throughput rule a promotion can only follow a STARTED preload;
                # with every weighed hit refused for a named reason (no rate yet: no drive read) there is nothing to move. While the arm
                # runs that is a NOTE judged at the end; a started preload with nothing moved, or an arm ENDED with none, still FAILS.
                rr_started = _max_counter(text, "pf_rr_started") or 0
                none_started_yet = ("PREFETCH RATE RULE ACTIVE" in text) and rr_started == 0 and not ended
                # 12-08 (T281): the same for the remote preload behind the twin gate -- a gate that has refused every start so far has
                # moved nothing and no preloaded hit can have reached an admission; a NOTE while the arm runs, judged at the end.
                net_none_yet = ("PREFETCH NET TWIN GATE ACTIVE" in text or "PREFETCH NET SELF GATE ACTIVE" in text) and (_max_counter(text, "pf_net_started") or 0) == 0 and not ended
                none_started_yet = none_started_yet or net_none_yet
                started_note = (" -- no preload started yet (every weighed hit refused for a named reason: see the throughput rule's"
                                " line); judged at the end of the arm")
                (ok if pf_prom > 0 else (note if (fw or no_disk_load_yet or none_started_yet) else fail))(   # 12-03: no SSD load / no start yet; T290: no wait by design
                    f"the workers promoted disk chunks into the CPU tier: pf_promoted_keys={pf_prom} "
                    f"(no room {_max_counter(text, 'pf_no_room') or 0}, stale {_max_counter(text, 'pf_stale') or 0})"
                    + ("" if pf_prom > 0 else by_design if fw else (pending if no_disk_load_yet else (started_note if none_started_yet
                                                                               else " -- nothing moved; the arm is the rule under the prefetch's name"))))
                (ok if pf_cpu > 0 else (note if (fw or net_none_yet) else fail))(
                    f"prefetched requests admitted with a CPU-resident hit: pf_admit_cpu_only={pf_cpu} "
                    f"(mixed {_max_counter(text, 'pf_admit_mixed') or 0}, still on disk {_max_counter(text, 'pf_admit_disk_only') or 0})"
                    + ("" if pf_cpu > 0 else (by_design if fw else " -- no promotion reached an admission")))
            if "PREFETCH NET ACTIVE" in text:
                # T281 (12-08): the preload from the REMOTE tier, keyed on its banner. It must have STARTED preloads and moved bytes from
                # the remote source (pf_net_started, pf_net_bytes); behind the twin gate a zero is a NOTE while the arm runs (the gate may
                # have refused every start so far) and a FAIL at the end. The guard's counters are noted: a promoter that never met a
                # foreground operation is plausible only on an idle connection.
                c = {k: (_max_counter(text, "pf_net_" + k) or 0) for k in (
                    "started", "bytes", "keys", "ms", "queued", "done", "partial", "fail", "stale", "admit_done", "admit_loading",
                    "admit_queued", "yields", "yield_max_ms", "yield_timeouts", "fg_ops")}
                twin_gated = "PREFETCH NET TWIN GATE ACTIVE" in text
                self_gated = "PREFETCH NET SELF GATE ACTIVE" in text      # 12-09: the deadline gate without the twin (arm d)
                gated = twin_gated or self_gated
                (ok if "SCHED NET TIER ACTIVE" in text else fail)("the remote preload rides on the network tier's banner (the rule prices the remote slot)")
                if n >= 300 or ended:
                    moved = c["started"] > 0 and c["bytes"] > 0
                    (ok if moved else (note if (gated and not ended) else fail))(
                        f"preloads from the remote tier: {c['started']} started, {c['bytes'] / 1e9:.2f} GB in {c['keys']} chunk(s) over "
                        f"{c['ms'] / 1000.0:.1f} s (queued {c['queued']}, whole {c['done']}, partial {c['partial']}, a chunk did not come {c['fail']})"
                        + ("" if moved else ((" -- none started yet behind the twin gate; judged at the end of the arm" if twin_gated else
                                              " -- none started yet behind the gate without the twin; judged at the end of the arm") if (gated and not ended)
                                             else " -- nothing fetched from the remote source; the arm is the rule under the preload's name")))
                    note(f"remote preloads at their requests' admission: finished before {c['admit_done']}, in flight {c['admit_loading']}, "
                         f"not started {c['admit_queued']} (admitted before the promoter reached them: {c['stale']}); the guard: "
                         f"{c['fg_ops']} foreground operation(s) on the connection, the promoter waited {c['yields']} time(s), longest "
                         f"{c['yield_max_ms']} ms, gave up waiting {c['yield_timeouts']} time(s)")
                if twin_gated:
                    # The gate: consulted at every waiting arrival (pf_net_gate_checks). Once the path HAS been busy (the twin's records
                    # read busy for half a minute: sched_net_twin_busy >= 30), the gate must have read busy at an arrival; in skip mode
                    # that is a refusal (pf_net_gate_skip / _drop > 0). In deadline mode a refusal is NOT required: a preload that fits
                    # its request's wait on the busy path is the treatment acting, so the refusals and the fits are a NOTE.
                    g = {k: (_max_counter(text, "pf_net_gate_" + k) or 0) for k in (
                        "checks", "quiet", "busy", "fallback", "skip", "drop", "no_wait", "no_rate", "blind", "fit", "fit_busy", "left_priced")}
                    deadline = "PREFETCH NET TWIN GATE ACTIVE mode=deadline" in text or "PREFETCH NET TWIN GATE ACTIVE mode=fit" in text   # T285: fit weighs every arrival like deadline
                    busy_seen = (_max_counter(text, "sched_net_twin_busy") or 0) >= 30
                    (ok if "SCHED NET TWIN ACTIVE" in text else fail)("the twin gate rides on the twin's banner (its flag is decision 1's)")
                    if n >= 300 or ended:
                        (ok if g["checks"] > 0 else fail)(
                            f"the twin gate is consulted at arrival: pf_net_gate_checks={g['checks']} (quiet {g['quiet']}, busy {g['busy']}, "
                            f"the flag from the interface's counters {g['fallback']})" + ("" if g["checks"] > 0 else " -- the gate is not on the arrival path"))
                        if busy_seen and deadline:
                            (ok if g["busy"] > 0 else fail)(
                                f"the deadline gate weighed arrivals on a busy path: {g['busy']} (the twin read busy in "
                                f"{_max_counter(text, 'sched_net_twin_busy')} record(s))" + ("" if g["busy"] > 0 else " -- the gate never saw the busy path"))
                        elif busy_seen:
                            refused = g["skip"] + g["drop"]
                            (ok if refused > 0 else fail)(
                                f"the skip gate refused preloads on the busy path: {g['skip']} at arrival, {g['drop']} at their start"
                                + ("" if refused > 0 else " -- the path was busy and nothing was refused; the arm is the ungated preload"))
                        if deadline:
                            note(f"deadline gate: fits {g['fit']} ({g['fit_busy']} on a busy path), does not fit {g['skip']}, dropped at the start "
                                 f"{g['drop']}, no wait estimate {g['no_wait']}, no rate {g['no_rate']}, before any chunk was measured {g['blind']}, "
                                 f"priced at the twin's left bandwidth {g['left_priced']}")
                elif "PREFETCH NET TWIN GATE NOT ACTIVE" in text:
                    fail("the twin gate is NOT ACTIVE: RLKV_PREFETCH_NET_TWIN_GATE without the twin or with an unknown mode -- the arm is the ungated preload under the gate's name")
                if "GATE ACTIVE mode=fit" in text:
                    # T285 (12-10): decision 2 fetches what fits, keyed on either gate's banner in fit mode. The scheduler must have
                    # computed the number at arrival (pf_net_fit_checks) and the workers must have RECEIVED one: with every preload
                    # "blind" (no number in the id) the workers' books never reached the scheduler and the arm is the ungated preload
                    # under the fit's name. Once the path has read busy at 50 waiting arrivals (the gate's own flag, pf_net_gate_busy)
                    # a preload must have been CUT to a prefix -- none is a NOTE below that, a FAIL above it, and at the arm's end a
                    # FAIL from 20: the arm would be the all-or-nothing gate or the ungated preload. The preloads started are the
                    # check above this one.
                    f = {k: (_max_counter(text, "pf_net_fit_" + k) or 0) for k in (
                        "checks", "sent_none", "sent_zero", "cut", "asked", "kept", "whole", "none", "blind", "recut", "recut_keys")}
                    fbusy = _max_counter(text, "pf_net_gate_busy") or 0
                    if n >= 300 or ended:
                        (ok if f["checks"] > 0 else fail)(
                            f"the fit is computed at arrival, once for every worker: pf_net_fit_checks={f['checks']} (no number sent, no chunk "
                            f"measured yet: {f['sent_none']}; zero sent: {f['sent_zero']})" + ("" if f["checks"] > 0 else " -- the fit is not on the arrival path"))
                        numbered = f["whole"] + f["cut"] + f["none"]
                        (ok if numbered > 0 else fail)(
                            f"the workers received the scheduler's number: {numbered} hit(s) (kept whole {f['whole']}, cut to a prefix {f['cut']}, "
                            f"nothing fits {f['none']}; without a number {f['blind']})"
                            + ("" if numbered > 0 else " -- every preload ran without a number: the workers' books did not reach the scheduler, the arm is the ungated preload"))
                        need = 20 if ended else 50
                        (ok if f["cut"] > 0 else (fail if fbusy >= need else note))(
                            f"preloads cut to a prefix: {f['cut']} ({f['kept']} of {f['asked']} chunks kept); nothing fits {f['none']}; cut again at "
                            f"their start {f['recut']} ({f['recut_keys']} chunk(s) fewer); the path read busy at {fbusy} waiting arrival(s)"
                            + ("" if f["cut"] > 0 else (" -- the path was busy and no hit was cut: the arm is not the fit" if fbusy >= need
                                                         else " -- the path has not been busy for long yet; judged once it has")))
                if self_gated:
                    # T281 (12-09), arm d: the deadline gate on the host's own measurements, keyed on its banner. It rides on the self
                    # flag's banner and must read no twin; it must have been consulted at arrival (pf_net_gate_checks, the scheduler's)
                    # and the workers must have weighed at least one hit (fit, refused, or let through before any chunk was measured)
                    # -- none while the arm runs is a NOTE, none at its end a FAIL: the arm was the ungated preload (arm c) under the
                    # gate's name. A refusal is NOT required (a preload that fits its wait is the treatment acting); the rates it
                    # priced at are noted by their source.
                    g = {k: (_max_counter(text, "pf_net_gate_" + k) or 0) for k in (
                        "checks", "quiet", "busy", "skip", "drop", "no_wait", "no_rate", "blind", "fit", "fit_busy", "own_priced",
                        "quiet_priced", "held_priced", "floor_priced")}
                    alone = "SCHED NET SELF FLAG ACTIVE" in text and "SCHED NET TWIN ACTIVE" not in text and not twin_gated
                    (ok if alone else fail)("the gate without the twin rides on the self flag's banner and reads no twin (the path's state is the rule's own)")
                    if n >= 300 or ended:
                        (ok if g["checks"] > 0 else fail)(
                            f"the gate without the twin is consulted at arrival: pf_net_gate_checks={g['checks']} (the self flag read quiet "
                            f"{g['quiet']}, busy {g['busy']})" + ("" if g["checks"] > 0 else " -- the gate is not on the arrival path"))
                        weighed = g["fit"] + g["skip"] + g["blind"] + g["no_rate"]
                        (ok if weighed > 0 else (fail if ended else note))(
                            f"the workers weighed hits against their predicted waits: {weighed} (fits {g['fit']}, {g['fit_busy']} of them on a "
                            f"busy path; does not fit {g['skip']}; before any chunk was measured {g['blind']}; no rate {g['no_rate']})"
                            + ("" if weighed > 0 else " -- no hit weighed" + ("" if ended else " yet; judged at the end of the arm")))
                        note(f"the gate without the twin priced at: the worker's own fresh rate {g['own_priced']}, the quiet rate "
                             f"{g['quiet_priced']}, the last slow read held {g['held_priced']}, the slow threshold {g['floor_priced']}; "
                             f"dropped at the start {g['drop']}, no wait estimate {g['no_wait']}")
                elif "PREFETCH NET SELF GATE NOT ACTIVE" in text:
                    fail("the gate without the twin is NOT ACTIVE: RLKV_PREFETCH_NET_SELF_GATE without the self flag, beside the twin or its gate, "
                         "or with an unknown mode -- the arm is the ungated preload under the gate's name")
            elif "PREFETCH NET NOT ACTIVE" in text:
                fail("the remote preload is NOT ACTIVE: RLKV_PREFETCH_NET=1 without the network tier -- the arm is not the treatment it is named for")
            # T284 (12-10): the lookup on the remote tier in one round trip, keyed on its banners. An arm that announces the batched
            # lookup must have ANSWERED lookups that way (pf_net_bl_lookups; the admission-time switch: pf_net_abl_lookups) and must
            # report its fallbacks: with a cache server that does not know the query every lookup falls back to LMCache's per-key
            # path and the arm is its twin under the fix's name. More fallbacks than batched lookups fails the arm at its end. The
            # skip must have been consulted (pf_net_lskip_checks); how often it skipped is noted, not required (a quiet path, or a
            # wait every chunk fits, skips nothing).
            for bname, bp, bwhat in (("PREFETCH NET BATCH LOOKUP", "pf_net_bl_", "arrival"), ("SCHED NET BATCH LOOKUP", "pf_net_abl_", "admission-time")):
                if bname + " ACTIVE" in text:
                    (ok if "PREFETCH NET ACTIVE" in text else fail)(f"the {bwhat} lookup's batched query rides on the remote preload's banner")
                    if n >= 300 or ended:
                        b = {k: _max_counter(text, bp + k) for k in ("lookups", "keys", "found", "us", "us_max", "fallbacks", "errors")}
                        if b["fallbacks"] is None or b["lookups"] is None:
                            fail(f"the {bwhat} lookup's counters ({bp}lookups, {bp}fallbacks) are not in the stats line -- the switch is announced "
                                 f"but nothing counts what it did")
                        else:
                            mean_ms = (b["us"] or 0) / b["lookups"] / 1000.0 if b["lookups"] else 0.0
                            (ok if b["lookups"] > 0 else fail)(
                                f"the {bwhat} lookup's remote part is answered in one exchange: {bp}lookups={b['lookups']} ({b['keys'] or 0} key(s) "
                                f"asked, {b['found'] or 0} found; the exchange mean {mean_ms:.2f} ms, longest {(b['us_max'] or 0) / 1000.0:.1f} ms); "
                                f"fallbacks to LMCache's per-key path: {b['fallbacks']} ({b['errors'] or 0} failed exchange(s))"
                                + ("" if b["lookups"] > 0 else " -- NO lookup was answered by the batched query: is the cache server one that "
                                   "answers EXISTS on its control port, and is the port reachable from the workers? the arm is its twin under the fix's name"))
                            if b["lookups"] > 0 and b["fallbacks"] > b["lookups"]:
                                (fail if ended else note)(f"more {bwhat} lookups fell back ({b['fallbacks']}) than were answered in one exchange "
                                                          f"({b['lookups']}) -- the arm is mostly its twin" + ("" if ended else "; judged at the end of the arm"))
                elif bname + " NOT ACTIVE" in text:
                    fail(f"the {bwhat} lookup's batched query is NOT ACTIVE: its switch without the remote preload -- the arm is not the treatment it is named for")
            if "PREFETCH NET LOOKUP SKIP ACTIVE" in text:
                (ok if "PREFETCH NET ACTIVE" in text else fail)("the lookup skip rides on the remote preload's banner")
                sk = {k: _max_counter(text, "pf_net_lskip" + k) for k in ("_checks", "s", "_quiet", "_fits", "_no_est")}
                if sk["_checks"] is None or sk["s"] is None:
                    fail("the lookup skip's counters (pf_net_lskip_checks, pf_net_lskips) are not in the stats line -- the switch is announced but nothing counts what it did")
                elif n >= 300 or ended:
                    (ok if sk["_checks"] > 0 else fail)(
                        f"the lookup skip is consulted at arrival: pf_net_lskip_checks={sk['_checks']} (the path read quiet {sk['_quiet'] or 0}; busy and "
                        f"one chunk fits {sk['_fits'] or 0}; busy with the wait, the chunk's size or the rate unknown {sk['_no_est'] or 0}); no lookup "
                        f"sent pf_net_lskips={sk['s']}" + ("" if sk["_checks"] > 0 else " -- never consulted: the arm is its twin under the skip's name"))
            elif "PREFETCH NET LOOKUP SKIP NOT ACTIVE" in text:
                fail("the lookup skip is NOT ACTIVE: RLKV_PREFETCH_NET_LOOKUP_SKIP without the remote preload or without a source of the path's "
                     "state (the twin's switch or the self flag) -- the arm is not the treatment it is named for")
            # T286 (12-11): the remote fetch waits for pinned room, keyed on its banner. An arm that announces the wait must COUNT its
            # waits, and by its end must have waited at least once: stage 4's always-preload runs found the pinned budget full
            # 208-340 times a run, and an arm that never found it full is always preload under the wait's name (a NOTE while the
            # arm runs: the budget fills in the quiet and on-off phases). With the wait on, a fetch ends for room only by the wait's
            # cap: more such ends (pf_no_room) than capped waits means a fetch ended without waiting.
            if "PREFETCH NET ROOM WAIT ACTIVE" in text:
                (ok if "PREFETCH NET ACTIVE" in text else fail)("the wait for pinned room rides on the remote preload's banner")
                rw = {k: _max_counter(text, "pf_net_room_" + k) for k in ("waits", "got", "admitted", "timeouts", "wait_ms", "wait_max_ms", "fetches", "done")}
                if rw["waits"] is None or rw["timeouts"] is None:
                    fail("the counters of the wait for pinned room (pf_net_room_waits, pf_net_room_timeouts) are not in the stats line -- the "
                         "switch is announced but nothing counts what it did")
                elif n >= 300 or ended:
                    no_room = _max_counter(text, "pf_no_room") or 0
                    msg = (f"remote fetches wait for pinned room: pf_net_room_waits={rw['waits']} (room returned {rw['got'] or 0}, ended by the "
                           f"request's own admission {rw['admitted'] or 0}, by the cap {rw['timeouts']}; {(rw['wait_ms'] or 0) / 1000.0:.1f} s waited, "
                           f"longest {(rw['wait_max_ms'] or 0) / 1000.0:.1f} s); fetches that waited {rw['fetches'] or 0}, of them finished whole "
                           f"{rw['done'] or 0}; fetches ended for room pf_no_room={no_room}")
                    if rw["waits"] > 0:
                        ok(msg)
                    else:
                        (fail if ended else note)(msg + (" -- the pinned budget was never found full: the arm is always preload under the wait's name"
                                                         if ended else " -- the pinned budget has not been found full yet; judged at the end of the arm"))
                    if no_room > rw["timeouts"]:
                        fail(f"pf_no_room={no_room} exceeds the waits ended by the cap ({rw['timeouts']}): a fetch ended for room without waiting -- "
                             f"the wait is not in the fetch's path")
            elif "PREFETCH NET ROOM WAIT NOT ACTIVE" in text:
                fail("the wait for pinned room is NOT ACTIVE: RLKV_PREFETCH_NET_ROOM_WAIT without the remote preload -- the arm is not the "
                     "treatment it is named for")
            elif (_max_counter(text, "pf_net_room_waits") or 0) > 0:
                fail(f"an arm without the banner of the wait for pinned room shows pf_net_room_waits={_max_counter(text, 'pf_net_room_waits')}: "
                     f"the wait ran in an arm that is not named for it")
            # T288 (12-11): the fit's tail, keyed on its banner. An arm that announces it must COUNT its tails and, by its end, must have
            # queued at least one (a fit that never cut a hit has none: a NOTE while the arm runs); a tail that ran must have fetched
            # a chunk by the end, or the arm is the fit without its tail under the tail's name. It acts only with the gate in fit mode.
            if "PREFETCH NET FIT TAIL ACTIVE" in text:
                (ok if "PREFETCH NET ACTIVE" in text and "GATE ACTIVE mode=fit" in text else fail)(
                    "the fit's tail rides on the remote preload's banner and on the gate's in fit mode")
                tl = {k: _max_counter(text, "pf_net_tail_" + k) for k in ("queued", "started", "keys", "bytes", "ms", "stale", "gap", "end_done",
                                                                        "end_admitted", "end_no_room", "end_preempted", "end_fail")}
                if tl["queued"] is None or tl["keys"] is None:
                    fail("the counters of the fit's tail (pf_net_tail_queued, pf_net_tail_keys) are not in the stats line -- the switch is "
                         "announced but nothing counts what it did")
                elif n >= 300 or ended:
                    msg = (f"the fit's tails (one worker's): pf_net_tail_queued={tl['queued']}, taken up {tl['started'] or 0} time(s), "
                           f"{tl['keys']} chunk(s) fetched ({(tl['bytes'] or 0) / 1e9:.1f} GB in {(tl['ms'] or 0) / 1000.0:.1f} s); the turns ended: the "
                           f"hit's last chunk {tl['end_done'] or 0}, admitted {tl['end_admitted'] or 0}, no pinned room {tl['end_no_room'] or 0}, a "
                           f"first-pass preload came {tl['end_preempted'] or 0}, a chunk did not come {tl['end_fail'] or 0}; its request admitted "
                           f"or dropped before its turn {tl['stale'] or 0}")
                    if tl["queued"] > 0 and (tl["keys"] > 0 or not (tl["started"] or 0)):
                        ok(msg)
                    elif tl["queued"] > 0:
                        (fail if ended else note)(msg + (" -- every tail that ran fetched nothing: the arm is the fit without its tail" if ended else
                                                         " -- the tails that ran have fetched nothing yet; judged at the end of the arm"))
                    else:
                        (fail if ended else note)(msg + (" -- the fit cut no hit, so no tail was queued: the arm is always preload under the tail's name"
                                                         if ended else " -- no tail queued yet; judged at the end of the arm"))
            elif "PREFETCH NET FIT TAIL NOT ACTIVE" in text:
                fail("the fit's tail is NOT ACTIVE: RLKV_PREFETCH_NET_FIT_TAIL without the remote preload or without its gate in fit mode -- "
                     "the arm is not the treatment it is named for")
            elif (_max_counter(text, "pf_net_tail_queued") or 0) > 0 or (_max_counter(text, "pf_net_tail_started") or 0) > 0:
                fail(f"an arm without the banner of the fit's tail shows pf_net_tail_queued={_max_counter(text, 'pf_net_tail_queued') or 0}, "
                     f"pf_net_tail_started={_max_counter(text, 'pf_net_tail_started') or 0}: the tail ran in an arm that is not named for it")
            if "PREFETCH LEVERS ACTIVE" in text:
                # T152: the three levers act through two counters the plain prefetch never moves -- the scheduler's admission rate
                # (no rate, no lookup) and the worker's fit of each hit to its predicted wait. Present but not acting = T150 renamed.
                seen = _max_counter(text, "pf_admits_seen") or 0; fit = _max_counter(text, "pf_fit_checked") or 0
                if n >= 300:
                    (ok if seen > 0 else fail)(f"the levers' admission rate is fed: pf_admits_seen={seen} (arrivals with no rate yet: "
                                               f"{_max_counter(text, 'pf_no_rate') or 0})" + ("" if seen > 0 else " -- the schedule wrap is inert"))
                    # 12-31 (T292, Mistral on the agent trace: lm_ttm1ms and lm_ttm1mb were ended at 300 requests): the worker weighs a hit
                    # only after its lookup at arrival found one of the hit's chunks on the SSD (after_prefetch_lookup returns before the
                    # fit when the hit has no disk key). While the arm is still RUNNING, the workers have answered lookups and none has
                    # found a chunk on the SSD, there is nothing to weigh: a NOTE, judged at the next check point and at the end. At the
                    # END the same reading is still a FAIL, and so is an arm whose workers never answered a lookup at all.
                    lk, dk = _max_counter(text, "pf_lookups") or 0, _max_counter(text, "pf_disk_keys") or 0
                    nothing_on_ssd_yet = (not ended) and lk > 0 and dk == 0
                    (ok if fit > 0 else (note if (fw or nothing_on_ssd_yet) else fail))(f"the levers fit each hit to its predicted wait: pf_fit_checked={fit} (nothing fits "
                                              f"{_max_counter(text, 'pf_skip_no_fit') or 0}, trimmed {_max_counter(text, 'pf_trimmed') or 0}, "
                                              f"late {_max_counter(text, 'pf_skip_late') or 0}, no drive rate {_max_counter(text, 'pf_skip_no_rate') or 0})"
                                              + ("" if fit > 0 else (by_design if fw else (
                                                  f" -- {lk} lookup(s) at arrival, none found a chunk on the SSD yet (pf_disk_keys=0): nothing to weigh; "
                                                  "judged at the next check point and at the end of the arm" if nothing_on_ssd_yet
                                                  else " -- the worker never weighed a hit; the arm is not the levers"))))
                pn = _max_counter(text, "pf_pred_n") or 0
                if pn:
                    note(f"the wait predictor at admission: predicted {(_max_counter(text, 'pf_pred_ms_sum') or 0) / pn / 1000.0:.2f} s, "
                         f"actual {(_max_counter(text, 'pf_actual_ms_sum') or 0) / pn / 1000.0:.2f} s, mean absolute error "
                         f"{(_max_counter(text, 'pf_abs_err_ms_sum') or 0) / pn / 1000.0:.2f} s over {pn}; promoters {_max_counter(text, 'pf_parallel') or 1}, "
                         f"backlog max {(_max_counter(text, 'pf_backlog_max_bytes') or 0) / 1e9:.1f} GB")
            if "PREFETCH REALIZED RATE ACTIVE" in text:
                # T154: the fit must be priced at the rate the promotions realize; before any promotion completes it cannot be.
                rs = _max_counter(text, "pf_real_samples") or 0
                if n >= 300:
                    (ok if rs > 0 else fail)(f"the realized drive rate is measured: pf_real_samples={rs}, {_max_counter(text, 'pf_real_mbps') or 0} MB/s"
                                             + ("" if rs > 0 else " -- no promotion completed; the fit ran on its bootstrap rate only"))
            if "PREFETCH FULL RATE ACTIVE" in text:
                # T187: the fit must be priced at the rate the promotions complete; before any promotion completes it cannot be.
                fs = _max_counter(text, "pf_full_samples") or 0
                if n >= 300:
                    no_promo_yet = (not ended) and (_max_counter(text, "pf_promoted_keys") or 0) == 0   # 12-03 20:53: needs a promotion first
                    (ok if fs > 0 else (note if (fw or no_disk_load_yet or no_promo_yet) else fail))(   # 12-03: no SSD load / no promotion yet; T290
                        f"the full promotion rate is measured: pf_full_samples={fs}, {_max_counter(text, 'pf_full_mbps') or 0} MB/s"
                        + ("" if fs > 0 else by_design if fw else (pending if no_disk_load_yet else (" -- no promotion has completed yet; judged at the end of the arm"
                                                                                if no_promo_yet else " -- no promotion completed; the fit ran on its bootstrap rate only"))))
            if "PREFETCH WHOLE HIT ACTIVE" in text and n >= 300:
                note(f"the whole-hit fit: refused as a prefix {_max_counter(text, 'pf_skip_partial') or 0} of {_max_counter(text, 'pf_fit_checked') or 0} weighed")
            if "PREFETCH OUTCOME GATE ACTIVE" in text and n >= 300:
                # T193: started preloads that reached their admission must have been recorded, or the gate never sees an outcome
                done, late = _max_counter(text, "pf_outcome_done") or 0, _max_counter(text, "pf_outcome_late") or 0
                adm = (_max_counter(text, "pf_unpinned_at_admission") or 0) + (_max_counter(text, "pf_stale") or 0)
                if adm >= 3:
                    (ok if done + late > 0 else fail)(
                        f"the outcome gate records started preloads at admission: {done} done, {late} not done, "
                        f"{_max_counter(text, 'pf_skip_outcome') or 0} refused, {_max_counter(text, 'pf_outcome_explore') or 0} explored"
                        + ("" if done + late > 0 else " -- admissions of started preloads went unrecorded; the arm is T187's, not the gate"))
                else:
                    note(f"the outcome gate: {adm} admission(s) of started preloads so far -- judged once three have been admitted")
            if "PREFETCH CPU ROOM ACTIVE" in text and n >= 300:
                # T212: the CPU tier's room. A run whose store path never waited refuses nothing -- that is the design -- so the counters
                # must be PRESENT (the worker's wrap installed), not non-zero; a refusal with no wait recorded is the hook misfiring.
                stalls, skips = _max_counter(text, "pf_cpu_stalls"), _max_counter(text, "pf_skip_cpu_room")
                if stalls is None or skips is None:
                    fail("the CPU-room check is named but its counters never appeared: the arm runs the gated choice under the room check's name")
                else:
                    misfire = skips > 0 and stalls == 0                    # never shadow the gate's own `bad` list
                    (fail if misfire else ok)(f"the CPU tier's room: {stalls} store-path wait(s) for room counted, {skips} preload(s) refused for a recent one"
                                              + (" -- refusals with no wait recorded" if misfire else ""))
            if "PREFETCH DRIVE GATE ACTIVE" in text and n >= 300:
                # T224: the drive gate. A run whose drive never got busy refuses nothing -- the design -- so its counters must be PRESENT
                # and it must have LOOKED (pf_drive_checks > 0 once preloads were weighed); a refusal with no look is the hook misfiring.
                looks, skips, drops = (_max_counter(text, c) for c in ("pf_drive_checks", "pf_skip_drive", "pf_drop_drive"))
                if looks is None or skips is None or drops is None:
                    fail("the drive gate is named but its counters never appeared: the arm runs the gated choice under the drive gate's name")
                else:
                    misfire = (skips + drops) > 0 and looks == 0
                    (fail if misfire else ok)(f"the drive gate: {looks} look(s) at the drive, {skips} preload(s) refused, {drops} dropped at dequeue"
                                              + (" -- refusals with no look recorded" if misfire else ""))
            if "PREFETCH DRIVE GATE v2 ACTIVE" in text and n >= 300:
                # E2 (T233): the counters must be PRESENT; an abandon with no look is the hook misfiring
                ab, inf, looks = (_max_counter(text, c) for c in ("pf_abandon_drive", "pf_skip_inflight", "pf_drive_checks"))
                if ab is None or inf is None:
                    fail("the drive gate v2 is named but its counters never appeared: the arm runs E under E2's name")
                else:
                    misfire = ab > 0 and (looks or 0) == 0
                    (fail if misfire else ok)(f"the drive gate v2: {ab} promotion(s) abandoned at a batch, {inf} preload(s) refused for bytes in flight"
                                              + (" -- abandons with no look recorded" if misfire else ""))
            if "PREFETCH RATE RULE ACTIVE" in text and n >= 300:
                # T239: decision 2's throughput rule. Its counters must be PRESENT and it must have WEIGHED the hits it was offered
                # (pf_rr_checks > 0 once lookups found disk chunks); every weighed hit ends started or refused for a named reason.
                c = {k: _max_counter(text, k) for k in ("pf_rr_checks", "pf_rr_started", "pf_rr_skip_pay", "pf_rr_skip_fit", "pf_rr_skip_headroom", "pf_rr_no_rate", "pf_rr_abandon", "pf_rr_reads")}
                if any(v is None for v in c.values()):
                    fail("the throughput rule is named but its counters never appeared: the arm runs the plain preload under the rule's name")
                else:
                    disk = _max_counter(text, "pf_disk_keys") or 0
                    silent = disk > 0 and c["pf_rr_checks"] == 0
                    (fail if silent else ok)(f"the throughput rule: {c['pf_rr_checks']} hit(s) weighed, {c['pf_rr_started']} started, refused "
                                             f"{c['pf_rr_skip_pay']} (does not pay) / {c['pf_rr_skip_fit']} (does not fit) / {c['pf_rr_skip_headroom']} "
                                             f"(headroom) / {c['pf_rr_no_rate']} (no rate), {c['pf_rr_abandon']} abandoned in flight, {c['pf_rr_reads']} read(s) heard"
                                             + (" -- disk hits offered and none weighed" if silent else ""))
            note(f"prefetch: lookups at arrival {pf_sent}, lookup time max {(_max_counter(text, 'pf_lookup_us_max') or 0) / 1000.0:.2f} ms, "
                 f"promoted {(_max_counter(text, 'pf_promote_bytes') or 0) / 1e9:.1f} GB, expired {_max_counter(text, 'pf_expired') or 0}, "
                 f"errors {_max_counter(text, 'pf_errors') or 0}")
            if "stop_at_admission=1" in text and n >= 300:
                # T170: a preload read in batches must have been stopped at some admission, or the arm is T150's read renamed
                stp = _max_counter(text, "pf_stopped") or 0
                (ok if stp > 0 else fail)(f"preloads stopped at admission: pf_stopped={stp} ({_max_counter(text, 'pf_stopped_keys') or 0} chunks not read)"
                                          + ("" if stp > 0 else " -- no admission stopped a preload; the arm is not the stop it is named for"))
            if "PREFETCH JUST IN TIME ACTIVE" in text:
                # T283 (12-09, step 26b): the preload started just in time, keyed on its banner. Present but not acting is the preload at
                # arrival under the new name: by 300 requests some accepted preload must have been HELD (pf_jit_delayed > 0) and some
                # preload must have been done at its request's admission (pf_jit_done_at_adm > 0). While the arm runs and nothing has
                # been accepted yet (the throughput rule refused every hit so far) or released yet, that is a NOTE judged at the end.
                j = {k: (_max_counter(text, "pf_jit_" + k) or 0) for k in (
                    "delayed", "at_once", "never", "released", "gone", "done_at_adm", "late_at_adm", "delay_ms_sum", "delay_ms_max")}
                if n >= 300:
                    acc = j["delayed"] + j["at_once"]
                    waiting = (not ended) and acc == 0
                    (ok if j["delayed"] > 0 else (note if waiting else fail))(
                        f"preloads are held until their just-in-time start: pf_jit_delayed={j['delayed']} (started at once {j['at_once']}, "
                        f"never started: admitted first {j['never']}; mean delay {j['delay_ms_sum'] / max(1, j['delayed']) / 1000.0:.1f} s, "
                        f"longest {j['delay_ms_max'] / 1000.0:.1f} s)"
                        + ("" if j["delayed"] > 0 else (" -- no preload accepted yet; judged at the end of the arm" if waiting
                                                        else " -- nothing was held; the arm is the preload at arrival under the new name")))
                    not_due = (not ended) and j["released"] == 0 and j["at_once"] == 0
                    (ok if j["done_at_adm"] > 0 else (note if (waiting or not_due) else fail))(
                        f"preloads finished before their request's admission: pf_jit_done_at_adm={j['done_at_adm']} (not finished at "
                        f"admission {j['late_at_adm']}; released to the promoters {j['released']}, dropped at release {j['gone']})"
                        + ("" if j["done_at_adm"] > 0 else (" -- no held preload has reached its start yet; judged at the end of the arm"
                                                            if (waiting or not_due) else " -- every start came too late for its admission")))
            elif "PREFETCH JUST IN TIME NOT ACTIVE" in text:
                fail("the just-in-time start is NOT ACTIVE: RLKV_PREFETCH_JIT=1 without the levers, or beside the outcome gate, the defer "
                     "or the remote preload -- the arm is the preload at arrival under the new name")
            elif (_max_counter(text, "pf_jit_delayed") or 0) > 0:
                fail(f"an arm without the just-in-time banner shows pf_jit_delayed={_max_counter(text, 'pf_jit_delayed')}: the delayed start "
                     "is acting under the arrival-time preload's name")
            if "PREFETCH PINNED MEMORY ACCOUNTING ACTIVE" in text:
                # T283: accounting only. The budget the stats line carries must be the banner's (one tier size an arm), and once bytes
                # have been pinned and released the integral must have moved.
                bm = re.search(r"PINNED MEMORY ACCOUNTING ACTIVE budget_bytes=(\d+)", text)
                bud = _max_counter(text, "pf_budget_bytes")
                (ok if (bm and bud is not None and int(bm.group(1)) == bud) else fail)(
                    f"the pinned budget in the stats is the banner's: pf_budget_bytes={bud} (banner {bm.group(1) if bm else '?'})")
                if n >= 300:
                    mbs = _max_counter(text, "pf_pin_mbs") or 0; unp = _max_counter(text, "pf_unpinned_at_admission") or 0
                    (ok if (mbs > 0 or unp == 0) else fail)(
                        f"the pinned memory is integrated over time: pf_pin_mbs={mbs} MB x s (with the buffers in flight "
                        f"{_max_counter(text, 'pf_hold_mbs') or 0}; peak pinned {(_max_counter(text, 'pf_pin_peak_bytes') or 0) / 2 ** 30:.2f} GiB; "
                        f"{unp} preload(s) unpinned at admission)" + ("" if (mbs > 0 or unp == 0) else " -- preloads were pinned and the integral never moved"))
            if "PREFETCH DEFER ACTIVE" in text:
                # T170: the defer must have been consulted at admission and must have deferred, or the arm is the preload renamed
                dc, dr = _max_counter(text, "df_checked") or 0, _max_counter(text, "df_deferred_reqs") or 0
                ends = ", ".join(f"{w} {_max_counter(text, 'df_end_' + w) or 0}" for w in ("none", "ready", "bar", "cap", "timeout", "no_estimate", "no_record"))
                if n >= 300:
                    (ok if dc > 0 else fail)(f"the defer is consulted at admission: df_checked={dc}"
                                             + ("" if dc > 0 else " -- no prefetched request reached the admission wrap"))
                    if "PREFETCH DEFER ACTIVE mode=timeout" in text:
                        # 10-21 (T181 q9's lt arm, ended at 300 requests with 0 deferred of 159 consulted, 117 past the timeout): SGLang's
                        # fixed timeout seldom defers at B = 4, where most waits already exceed it at admission. The rule acting is
                        # "resolved an admission" (deferred it, or admitted it past the timeout), not "deferred".
                        past = _max_counter(text, "df_end_timeout") or 0
                        (ok if dr + past > 0 else fail)(f"the fixed timeout resolved admissions: deferred {dr}, past the timeout at admission {past}; ended: {ends}"
                                                        + ("" if dr + past > 0 else " -- nothing resolved; the arm is the preload under the timeout's name"))
                    else:
                        (ok if dr > 0 else fail)(f"the defer deferred: df_deferred_reqs={dr}, attempts {_max_counter(text, 'df_defer_steps') or 0}; ended: {ends}"
                                                 + ("" if dr > 0 else " -- nothing deferred; the arm is the preload under the defer's name"))
                dm = _max_counter(text, "df_defer_ms_max") or 0
                note(f"defer: longest {dm / 1000.0:.2f} s, total {(_max_counter(text, 'df_defer_ms_sum') or 0) / 1000.0:.1f} s, errors {_max_counter(text, 'df_errors') or 0}")
            elif "PREFETCH DEFER INERT" in text:
                fail("the defer is INERT: RLKV_PREFETCH_DEFER without the rule and the preload -- the arm is not the treatment it is named for")
        elif "PREFETCH AT ARRIVAL INERT" in text:
            fail("the prefetch is INERT: RLKV_PREFETCH_AT_ARRIVAL=1 without the rule, or nothing wrapped -- the arm is not the treatment it is named for")
        elif pf_sent > 0 or pf_prom > 0:
            fail(f"a CONTROL arm shows prefetch counters (pf_sent={pf_sent}, pf_promoted_keys={pf_prom}): the prefetch is acting under a control's name")
        if "PREFETCH DEFER ACTIVE" not in text and (_max_counter(text, "df_deferred_reqs") or 0) > 0:
            fail(f"an arm without the defer's banner shows df_deferred_reqs={_max_counter(text, 'df_deferred_reqs')}: the defer is acting under another name")
        if "LMCACHE SKIP-EXISTING PUT ACTIVE" in text:
            note(f"skip-existing put: {_max_counter(text, 'put_skip_existing') or 0} re-offered chunk(s) NOT written again")
        if "LMCACHE GATED ADMISSION INERT" in text:
            fail("gated admission is INERT: the arm set RLKV_LMCACHE_ADMIT_GATED=1 without the wait rule that supplies its samples -- it is store-all under a treatment's name")
        if "LMCACHE GATED ADMISSION ACTIVE" in text:
            # T102. The failure this arm can have is not a wrong answer, it is NO answer: a gate that never sees a priced
            # hit cannot latch, and then the arm is plain disk under a treatment's name. What it may NOT be failed for is
            # staying open -- on Qwen every read wins, so never latching IS the treatment acting (the 09-06 rule:
            # key the check on what the arm is FOR). Once it does latch, the counter must actually decline.
            off = _max_counter(text, "admit_offers") or 0; sh = _max_counter(text, "admit_gate_shadow") or 0
            lose = _max_counter(text, "admit_gate_lose") or 0; lat = _max_counter(text, "admit_gate_latched") or 0
            (ok if "LMCACHE WAIT RULE ACTIVE" in text else fail)("gated admission rides on the wait rule's banner (its samples come from there)")
            (ok if off > 0 else fail)(f"gated admission sees offers: admit_offers={off} (0 = the hook missed the store path)")
            if n >= 300:
                (ok if sh > 0 else fail)(f"the read-vs-recompute sign is being sampled: admit_gate_shadow={sh} (0 = no priced disk hit by {n}; the gate cannot decide)")
            if lat:
                dec = _max_counter(text, "admit_declined") or 0; at = _max_counter(text, "admit_gate_latched_at") or 0
                sa = _max_counter(text, "admit_gate_shadow_after") or 0; la = _max_counter(text, "admit_gate_lose_after") or 0
                (ok if dec > 0 else fail)(f"latched at sample {at} and the counter declines: admit_declined={dec} (0 after a latch = admission never took effect)")
                # T102b (09-20): under TP > 1 the counters above are maxima over ranks -- and rank 1 latched while rank 0
                # never did, writing every block for chunks the engine serves only when both hold them. One latch per engine.
                behind = rank_latch_split(text)
                (fail if behind else ok)("every rank that sees store offers is latched" + (
                    f" -- NOT: {', '.join(behind)} still open 60 s after a peer latched (the unlatched rank writes every block, for nothing)" if behind else ""))
                share = (100.0 * la / sa) if sa else 0.0
                if share >= 50.0:
                    note(f"gate LATCHED at priced hit {at}; after the latch {la} of {sa} priced hits STILL lose ({share:.0f}%): the rule's held "
                         "rate is refreshed only by the reads it allows, so a rule that declines stops measuring (wait_svc_mbps frozen?)")
                else:
                    note(f"gate LATCHED at priced hit {at} ({lose} of {sh} lost before it); after the latch {la} of {sa} lose "
                         f"({share:.0f}%) -- the fall is admission's own footprint, and why the latch is one-way")
            else:
                note(f"gate OPEN at {n}: {lose} of {sh} priced hits lose ({(100.0 * lose / sh if sh else 0):.0f}%) -- reads win, so every offer is "
                     "stored; on a substrate where reads win this is the treatment acting, not a fault")
        return ("PASS" if not bad else "FAIL"), lines
    st_line = _last_tier_line(text)
    if st_line is None:
        fail("no 'RLKV-SSD tier=' stats line yet -- the tier never reported"); return "FAIL", lines
    st = dict(kv.split("=", 1) for kv in st_line.split() if "=" in kv)
    sf = int(st.get("store_failed", "0") or 0); (fail if sf else ok)(f"store_failed={sf}")
    loads = int(st.get("loads", "0") or 0)
    bypass = "RLKV_TIER_READ_BYPASS" in text or "read_bypass" in text or "bypass" in arm
    if bypass:
        (ok if loads == 0 else fail)(f"bypass arm: loads={loads} (must be 0)")
    else:
        (ok if loads > 0 else fail)(f"fetch arm: loads={loads} (must be > 0)")
    wait_b = "WAIT-VS-RECOMPUTE GATE ACTIVE" in text; mtds_b = "MTDS NOMINAL-BANDWIDTH RULE ACTIVE" in text
    ttft_b = "TTFT-REWARD BANDIT ACTIVE" in text; adapt_b = "ADAPTIVE FETCH GATE ACTIVE" in text
    fixed_b = "CONGESTION-GATED FETCH ACTIVE" in text; admit_b = "STORE ADMISSION ACTIVE" in text
    if ttft_b:
        up = int(st.get("ttft_updates", "0") or 0)
        (ok if up > 0 else fail)(f"ttft learner rewarded: ttft_updates={up} (0 = the client's feed is not reaching the tier)")
        if "TTFT LEARNER FLOOR = WAIT RULE" in text:
            wd = int(st.get("wait_decisions", "0") or 0); (ok if wd > 0 else fail)(f"wait floor pricing: wait_decisions={wd}")
    elif wait_b:
        wd = int(st.get("wait_decisions", "0") or 0); (ok if wd > 0 else fail)(f"wait rule deciding: wait_decisions={wd}")
        (ok if "wait_prefill_us_per_token" in st else fail)(f"wait rule measured prefill: {st.get('wait_prefill_us_per_token', 'MISSING')} us/token")
        (ok if "wait_svc_mbps" in st else fail)(f"wait rule measured service rate: {st.get('wait_svc_mbps', 'MISSING')} MB/s")
        if n >= 1500 and model == "llama":
            d = int(st.get("wait_defer", "0") or 0); f = int(st.get("wait_fetch", "0") or 0); share = d / max(d + f, 1)
            # 09-08 16:00: this band killed T56's alpha-0 arm at request 1,500 with a 98% deferral share -- and a 98%
            # share is what alpha 0 IS. The band exists to catch a rule that has silently COLLAPSED to a constant, which
            # is a defect; here the collapse was the treatment, and T56's own analysis already carried a registered WATCH
            # for exactly it. Two guards with opposite intentions, and the gate won, discarding the arm that was to test
            # whether never-fetch actually wins live. The band is therefore keyed to what the arm is FOR: an arm that
            # sweeps the coefficient to zero must defer nearly always, and is checked for that instead.
            am = re.search(r"_a(\d{2})_", arm)
            swept_to_zero = bool(am) and int(am.group(1)) == 0
            # 09-10 21:28: THE SAME TRAP, A SECOND TIME. This band killed T68's policy arm at request 3,300 on a
            # 95% deferral share -- after PASSING at 300, 1,500, 2,100 and 2,700 -- while every treatment check
            # passed: the policy was deciding (1,574 decisions) and was still a policy, not a constant (82%
            # inverted, inside its own 20-90% band). The restricted policy INVERTS the rule in the three lowest
            # margin quintiles, and inverting a fetch into a defer is what raises this share. The share is the
            # treatment's signature, not the rule collapsing, and the rule's own share is no longer the rule's
            # doing once a policy is overriding it. The band is keyed to what the arm is FOR, exactly as the
            # alpha-0 exemption above was; the policy's own band is what guards this arm against collapse.
            policy_arm = "RESTRICTED WAIT POLICY ACTIVE" in text
            if swept_to_zero:
                (ok if share >= 0.90 else fail)(
                    f"alpha-0 arm defers nearly always at {n}: {share:.0%} (>= 90%; this arm IS the never-fetch constant, "
                    "so a MIDDLING share would mean the coefficient never took effect)")
            elif policy_arm:
                note(f"wait rule deferral share on Llama-2 at {n}: {share:.0%} -- NOT banded on a policy arm: the "
                     "restricted policy inverts the rule in the low-margin quintiles, so a high share is the "
                     "treatment acting, and this arm's collapse check is the inverted share below")
            else:
                (ok if 0.05 <= share <= 0.95 else fail)(f"wait rule deferral share on Llama-2 at {n}: {share:.0%} (5%..95%; outside = never-fetch or always-fetch)")
        if "RANDOMISED COUNTERFACTUAL ACTIVE" in text:   # T37b: the flip switch must be flipping, at roughly its registered share
            fl = int(st.get("wait_flipped", "0") or 0); (ok if fl > 0 else fail)(f"counterfactual flipping: wait_flipped={fl} (0 = the switch is inert)")
            if n >= 1500:
                fs = fl / max(wd, 1); (ok if 0.08 <= fs <= 0.35 else fail)(f"flip share at {n}: {fs:.0%} of decisions (registered 20%; 8%..35%)")
            # 09-07: w7 produced 2,700 decisions and 521 flips that NOTHING could join -- the client stamps
            # X-Request-Id = rlkv<index> only when RLKV_TTFT_FEED is set, and without it every req_id is a vLLM hash.
            # An unjoinable decision log is a dead arm: the bound needs the realised TTFT of each decided request.
            dl = os.path.join("logs", f"wait_decisions_{arm}.jsonl")
            if os.path.exists(dl):
                seen = joinable = 0
                with open(dl, errors="replace") as fh:
                    for line in fh:
                        if not line.strip():
                            continue
                        seen += 1
                        if _RLKV_ID.search(line):
                            joinable += 1
                        if seen >= 500:
                            break
                (ok if joinable else fail)(f"decision log joinable: {joinable} of the first {seen} rows carry rlkv<index> "
                                          f"(0 = the client never stamped X-Request-Id -- set RLKV_TTFT_FEED)")
            else:
                fail(f"decision log missing: {dl} (the bound has no input)")
        # T56 (09-07 23:15): a swept-alpha arm must PROVE the coefficient reached the engine at minute five, not at the
        # end of a ten-hour session. The arm name carries the value: wait_a05_* -> 0.50, wait_a00_* -> 0.00, while
        # wait_a10_* is the shipped default and prints no banner by design.
        am = re.search(r"_a(\d{2})_", arm)
        if am:
            want = f"{int(am.group(1)) / 10:.2f}"
            any_banner = "WAIT RULE BACKLOG ALPHA" in text
            if want == "1.00":
                (ok if not any_banner else fail)("alpha 1.00 arm carries no alpha banner (the shipped default prints none)")
            else:
                (ok if f"BACKLOG ALPHA = {want}" in text else fail)(
                    f"backlog alpha reached the engine: 'BACKLOG ALPHA = {want}' in the serve log")
    elif mtds_b:
        md = int(st.get("mtds_decisions", "0") or 0); (ok if md > 0 else fail)(f"mtds rule deciding: mtds_decisions={md}")
        (ok if "wait_prefill_us_per_token" in st else fail)(f"mtds rule measured T_saved: {st.get('wait_prefill_us_per_token', 'MISSING')} us/token")
    elif adapt_b or fixed_b:
        if n >= 1500:
            d = int(st.get("fetch_gate_deferred", "0") or 0); (ok if d > 0 else fail)(f"gate acted by {n}: fetch_gate_deferred={d}")
        else:
            ok(f"gate banner present ({'adaptive' if adapt_b else 'fixed'}); deferrals judged at 1500")
        if adapt_b:
            (ok if "fetch_gate_cap_updates" in st else fail)(f"adaptive cap updating: {st.get('fetch_gate_cap_updates', 'MISSING')} updates")
    if "LMCACHE STORE ADMISSION ACTIVE" in text:      # T54: the write-side rule must decide BOTH ways, not just one
        dec = int(st.get("admit_declined", "0") or 0); sto = int(st.get("admit_stored", "0") or 0)
        (ok if dec > 0 else fail)(f"lmcache admission declining: admit_declined={dec} (0 = the hook missed the store path)")
        (ok if sto > 0 else fail)(f"lmcache admission storing: admit_stored={sto} (0 = it declines everything -- not a policy)")
    if admit_b and n >= 1500:
        d = int(st.get("store_declined_admission", "0") or 0); (ok if d > 0 else fail)(f"admission acted by {n}: store_declined_admission={d}")
    if "RESTRICTED WAIT POLICY ACTIVE" in text:
        # T68. The policy inverts the rule inside its fitted margin buckets and follows it outside them, so the
        # failure that matters is a policy that is really a CONSTANT: if the live margin distribution differs from
        # the one stage 1 fitted, the quintile cut points stop splitting the run and the policy inverts nearly
        # everything or nearly nothing. Either way it is no longer a context policy, and the pair answers a
        # different question than the one registered.
        dec = int(st.get("wait_policy_decisions", "0") or 0)
        inv = int(st.get("wait_policy_inverted", "0") or 0)
        (ok if dec > 0 else fail)(f"restricted policy deciding: wait_policy_decisions={dec} (0 = it never ran)")
        online = "T80 ONLINE" in text
        if online:
            # T80. The learner's failures are different from T68's: it can be BLIND (the client's TTFT feed never
            # reaches it, so it runs the rule under a policy's name), it can stop EXPLORING (then its estimates are
            # confounded like every off-policy reward on this system), or it can have no estimates at all. What it
            # may NOT be failed for is inverting nearly everything or nearly nothing: a learner that finds the rule
            # wrong everywhere (Qwen's shape) or right everywhere is doing its job, so the share is a NOTE here.
            rw = int(st.get("wait_policy_rewards", "0") or 0)
            (ok if rw > 0 else fail)(f"online policy rewarded: wait_policy_rewards={rw} (0 = the client's TTFT feed is not "
                                     "reaching the learner; it would run the rule under a policy's name)")
            if n >= 1500 and dec > 0:
                ex = int(st.get("wait_policy_explored", "0") or 0); wu = int(st.get("wait_policy_warmup", "0") or 0)
                post = max(dec - wu, 0); ex_share = ex / post if post else 0.0
                (ok if 0.05 <= ex_share <= 0.40 else fail)(
                    f"online policy exploring: {ex:,} of {post:,} post-warm-up decisions ({ex_share:.0%}; registered "
                    "5-40% around eps=20% -- below it the estimates are confounded, above it the coin is the policy)")
                strata = len(set(re.findall(r"wait_policy_online_q(\d)_est_milli=-?\d+", text)))
                (ok if strata >= 3 else fail)(f"online policy has an estimate in {strata} of 5 quintiles by {n} (>= 3)")
                note(f"online policy inverted {inv:,} of {dec:,} decisions ({inv / dec:.0%}) -- NOT banded: the share is "
                     "what the learner found, and the T68 band would fail it for finding a constant")
        elif n >= 1500 and dec > 0:
            share = inv / dec
            (ok if 0.20 <= share <= 0.90 else fail)(
                f"restricted policy is a POLICY not a constant: inverted {inv:,} of {dec:,} decisions "
                f"({share:.0%}); it was fitted to invert 3 of 5 margin quintiles, so outside 20-90% the live "
                "margin distribution no longer matches the fit and the cut points are not splitting this run")
    if "EXCESS BUDGET ACTIVE" in text:
        # T91. The budget's job is to keep the learner's excess near B; report both, band neither (the estimand is V).
        ex = int(st.get("wait_policy_excess_milli", "0") or 0); bar = int(st.get("wait_policy_bar_milli", "0") or 0)
        note(f"excess budget at {n}: the learner's excess deferral is {ex / 10:.1f} points, its self-priced bar {bar:,} ms (reported, not banded)")
    if "FORCED DEFERRAL DOSE ACTIVE" in text:
        # T89. The dose's whole purpose is to move the deferral share by a known amount; an arm whose counter never
        # moves is the control wearing a dose's name, and that is the only failure this arm can have. The realised
        # share is REPORTED, not banded -- it is the independent variable.
        fd = int(st.get("wait_forced_defer", "0") or 0)
        (ok if fd > 0 else fail)(f"forced deferral dose acting: wait_forced_defer={fd} (0 = the dose never fired)")
        d = int(st.get("wait_defer", "0") or 0); f = int(st.get("wait_fetch", "0") or 0)
        if d + f:
            note(f"dosed deferral share at {n}: {d / (d + f):.0%} ({fd:,} of the deferrals were forced) -- the independent variable")
    if "PRICED STORE ADMISSION ACTIVE" in text:
        # T55. The failure this arm can have is not a wrong threshold, it is running a CONSTANT under a price's
        # name: a cold start that never warms admits everything, a degenerate margin declines everything, and
        # both look like a policy from outside. So check that the price was actually EVALUATED, not merely
        # configured -- the distinction T58's measured arm never had anyone check, and it ran twice.
        dec = int(st.get("admit_price_decisions", "0") or 0)
        cold = int(st.get("admit_price_cold", "0") or 0)
        bkts = int(st.get("admit_price_buckets", "0") or 0)
        (ok if dec > 0 else fail)(f"priced admission deciding: admit_price_decisions={dec} (0 = the criterion never ran)")
        if n >= 1500:
            share = cold / max(dec, 1)
            (ok if share < 0.5 else fail)(
                f"priced admission left the cold start: {cold:,} of {dec:,} decisions cold ({share:.0%}); "
                "above 50% at this point the arm is admitting everything by default, not by price")
            (ok if bkts > 0 else fail)(
                f"P(reuse|k) estimated: {bkts} bucket(s) over the sample floor (0 = every decision is a cold start)")
            th = int(st.get("admit_price_theta_milli", "0") or 0)
            (ok if th > 0 else fail)(
                f"theta measured: {th / 1000:.3f} = write/(recompute-read) (0 = the prices were never measured)")
            ag = int(st.get("admit_price_agree", "0") or 0); dg = int(st.get("admit_price_disagree", "0") or 0)
            share = dg / max(ag + dg, 1)
            (ok if share >= 0.10 else fail)(
                f"priced vs the counter disagree on {dg:,} of {ag + dg:,} decisions ({share:.1%}); T55 is "
                "INCONCLUSIVE below 10% -- the same blocks admitted by both makes the pair an A/A")
            deg = int(st.get("admit_price_degenerate", "0") or 0)
            if deg:
                note(f"priced admission found the margin degenerate on {deg:,} decisions "
                     "(read >= recompute: on this substrate the price says do not write the tier at all)")
    return ("PASS" if not bad else "FAIL"), lines


def main(argv):
    if len(argv) < 2:
        print(__doc__); return 3
    arm = argv[1]; n = 0
    if "--at" in argv:
        n = int(argv[argv.index("--at") + 1])
    for path, lm in ((f"logs/serve_standard_lru_{arm}.log", False), (f"logs/serve_lmcache_{arm}.log", True)):
        if os.path.exists(path):
            text = open(path, errors="replace").read()
            verdict, lines = judge(arm, text, n, lmcache=lm)
            print(f"EFFECT GATE {arm} at {n} requests: {verdict}")
            print("\n".join(lines))
            return 0 if verdict == "PASS" else 2
    print(f"EFFECT GATE {arm}: no serve log"); return 3


if __name__ == "__main__":
    sys.exit(main(sys.argv))
