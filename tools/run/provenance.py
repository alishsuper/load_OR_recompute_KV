"""Provenance stamp for a banked arm — what was compared, when, under what code.

WHY THIS EXISTS. Five claims reversed this week. NONE was a code bug; the software computed
exactly what it was asked. Two of the largest reversals — claim 2's apparent falsification and
claim 1's magnitude — came from comparing arms banked days apart under different code, which
nothing in the pipeline checked or even recorded.

Before this, a banked arm carried n_ok, durations and percentiles and nothing else. Provenance
was inferred from FILE MTIME, which already lied once: `trough_low2`'s file was written
post-outage (08-23 19:39) while its data was recorded pre-outage, so mtime placed it in the
wrong comparability era.

Stamping at bank time makes the comparison machine-checkable instead of remembered. Everything
here is best-effort and never raises: a provenance failure must not lose an arm that took three
hours to run.
"""
import json
import os
import re
import socket
import subprocess
import time


def _run(cmd, default=""):
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=10,
                              cwd=os.path.dirname(os.path.abspath(__file__)) + "/../..").stdout.strip() or default
    except Exception:
        return default


def _nvidia_driver(path="/proc/driver/nvidia/version"):
    """The loaded NVIDIA kernel module's version, e.g. '595.99.02'; 'unavailable' when no module is loaded."""
    try:
        m = re.search(r"Kernel Module(?: for \S+)?\s+(\d+\.\d+(?:\.\d+)?)", open(path).read())
        return m.group(1) if m else "unknown"
    except Exception:
        return "unavailable"


def _tier_temp_c(device):
    """Composite temperature of the tier's own drive, from logs/nvme_temp.csv.

    The column is chosen by DEVICE, never by a hard-coded index: every Crucial arm banked
    before today recorded the Kingston's idle temperature because the field was pinned to 2.
    """
    if not device:
        return None
    try:
        m = re.match(r"(nvme\d+)", os.path.basename(device))   # nvme1n1 / nvme0n1p2 -> nvme1 / nvme0
        if not m:
            return None
        base = m.group(1)
        path = os.environ.get("NVME_TEMP_CSV", "logs/nvme_temp.csv")
        # T42 (09-03): the client stamps 1-4 min after the runner's START, while the drive is already
        # heating, so equal cool-downs read 44 vs 56 C. When the runner exports RLKV_TEMP_STAMP_EPOCH
        # (taken right before the engine launch), use the sample nearest that instant; else the last row.
        want = os.environ.get("RLKV_TEMP_STAMP_EPOCH")
        want = int(float(want)) if want else None
        with open(path) as f:
            head = f.readline().strip().split(",")
            last = None; best = None; best_d = None
            for line in f:
                if not line.strip():
                    continue
                row = line.strip().split(",")
                last = row
                if want is not None:
                    try:
                        d = abs(int(float(row[0])) - want)
                    except (ValueError, IndexError):
                        continue
                    if best_d is None or d < best_d:
                        best, best_d = row, d
        if want is not None and best is not None and best_d is not None and best_d <= 600:
            last = best
        if not last:
            return None
        for i, name in enumerate(head):
            if name.startswith(base) and name.endswith("Composite"):
                return int(last[i])
    except Exception:
        return None
    return None


def _tier_identity(path):
    """Which physical disk the tier sat on. Best-effort; never raises."""
    out = {"dir": path}
    try:
        out["dir"] = os.path.abspath(path)
        probe = out["dir"]
        while probe and not os.path.exists(probe):      # the dir may not exist yet at stamp time
            probe = os.path.dirname(probe)
        src = _run(["findmnt", "-no", "SOURCE", "--target", probe])
        if src:
            out["device"] = src
            base = os.path.basename(src)
            for cand in (base, base.rstrip("0123456789").rstrip("p")):
                model = _run(["cat", f"/sys/class/block/{cand}/device/model"]) or \
                        _run(["lsblk", "-ndo", "MODEL", src])
                if model:
                    out["model"] = model.strip()
                    break
            # 09-09: stamp the SERIAL and the resolved drive NAME too. Until now the only durable identifier
            # here was the kernel device path, and the 09-08 23:50 reboot proved that is not one: the Crucial
            # went nvme1n1 -> nvme0n1 and the Kingston took the old name, so every consumer that read a device
            # path had to know which boot wrote it. A serial and a name need no such archaeology.
            serial = _run(["lsblk", "-ndo", "SERIAL", src])
            if serial:
                out["serial"] = serial.strip()
        drive = _run(["bash", os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "drive", "tier_ident.sh"), path])
        for line in (drive or "").splitlines():
            if line.startswith("TIER_DRIVE=") and line.split("=", 1)[1].strip():
                out["drive"] = line.split("=", 1)[1].strip()
        mnt = _run(["findmnt", "-no", "TARGET,OPTIONS", "--target", probe])
        if mnt:
            out["mount"] = mnt
        # 09-02 (T32): stamp THIS drive's temperature. The cool-down measured it and logged
        # "starting anyway" into the runner log, where no gate ever read it -- so a pair whose
        # arms started 4 C apart (T27: 45 vs 49) passed every check. Fourth instance of the same
        # class: measured, logged, never stamped. check_pairing compares this across the arms.
        t = _tier_temp_c(out.get("device"))
        if t is not None:
            out["temp_c"] = t
            out["temp_stamp"] = "at_runner_start" if os.environ.get("RLKV_TEMP_STAMP_EPOCH") else "at_client_init"
    except Exception as e:
        out["error"] = repr(e)
    return out

def stamp(extra_env=()):
    """Best-effort provenance. Never raises — losing a 3 h arm to a stamp bug is unacceptable."""
    p = {}
    try:
        p["wall_clock"] = time.strftime("%Y-%m-%dT%H:%M:%S%z")
        p["epoch"] = time.time()
        p["host"] = socket.gethostname()
        p["git_sha"] = _run(["git", "rev-parse", "--short", "HEAD"], "unknown")
        # A dirty tree means the banked arm cannot be reproduced from the recorded SHA.
        p["git_dirty"] = bool(_run(["git", "status", "--porcelain"], ""))
        p["kernel"] = _run(["uname", "-r"], "unknown")
        # 11-10: the reboot moved the box from kernel 7.0.0-31 + driver 595.84 (every arm banked before) to 7.0.0-42 +
        # 595.99.02 (apt upgraded the driver with the module); the kernel was stamped, the driver never was.
        p["nvidia_driver"] = _nvidia_driver()
        try:
            import vllm
            p["vllm"] = getattr(vllm, "__version__", "unknown")
        except Exception:
            p["vllm"] = "unavailable"
        # The env vars that define WHAT the arm measured. A pair differing in more than one
        # of these is not a controlled comparison.
        keys = ("RLKV_MODEL", "CONCURRENCY", "RATE", "TENSOR_PARALLEL", "MAX_NUM_SEQS",
                "KV_CACHE_BYTES", "DRAM_BYTES", "SSD_BYTES", "RLKV_TIER_READ_BYPASS",
                "RLKV_FETCH_GATE_BYTES", "RLKV_FETCH_GATE_ADAPTIVE", "RLKV_FETCH_GATE_MODE", "RLKV_FETCH_GATE_HOLD",
                "RLKV_LMCACHE_GATE_BYTES", "RLKV_LMCACHE_GATE_MODE", "RLKV_LMCACHE_GATE_HOLD",
                "RLKV_LMCACHE_MTDS_BW_MODE", "RLKV_LMCACHE_MTDS_BW_BPS",   # 09-11 T82: MTDS Eq. 9 inside the hook   # 09-03: the LMCache hook's treatment was invisible (T34a's lm3 pair read as A/A)
                "RLKV_PCIE_PAD_FACTOR", "RLKV_TIER_PAD_FACTOR",
                "RLKV_WARM_POLICY", "RLKV_WARM_ONLINE", "RLKV_WARM_LEAD", "RLKV_WARM_PRIORITY", "RLKV_WARM_TROUGH_ONLY", "RLKV_WARM_EVERY",
                "RLKV_SCHED_FILE", "RLKV_SCHED_POLICY",
                "RLKV_PYTHONPATH_PREPEND",
                # 09-01: the tier's LOCATION was never stamped, so a Kingston arm and a Crucial arm
                # were indistinguishable in provenance and check_pairing's one_variable check could
                # not see a cross-substrate pair at all. Same class of defect as the 08-29 gate-mode
                # omission (the adaptive pair read as an A/A). The tier moved drives on 09-01.
                "RLKV_SSD_DIR",
                # 09-02: THIRD time a tier variable was missing from this list. 08-29 the gate-mode
                # vars were absent and the adaptive pair read as an A/A; 09-01 RLKV_SSD_DIR was
                # absent and Kingston vs Crucial arms looked identical; 09-02 T21's admission vars
                # were absent and the pairing gate asked "is this an A/A pair?" of a pair whose
                # treatment declined 7,348 store jobs. A variable the tier READS but does not STAMP
                # is a treatment the pairing gate cannot see. tests/test_provenance_covers_tier.py
                # now enforces the invariant instead of relying on whoever adds the next feature.
                # 09-08: the FOURTH incident, and the first on the OTHER serving path. T54's treatment was
                # RLKV_LMCACHE_ADMIT_MIN_TOUCH, which declined 11,934 of 16,354 store offers -- and check_pairing
                # reported "configs identical -- is this an A/A pair?" because the LMCache hook's variables were never
                # in this list at all. The invariant test scanned bounded_fs_tier.py only, so a whole second serving
                # path (lmcache_hook/rlkv_lmcache_gate.py, 13 variables) was outside the guarantee. It is in it now.
                "RLKV_LMCACHE_GATE_CAP_MIN", "RLKV_LMCACHE_GATE_CAP_MAX", "RLKV_LMCACHE_GATE_WAIT_S",
                "RLKV_LMCACHE_GATE_WINDOW_S", "RLKV_LMCACHE_GATE_STATS_EVERY", "RLKV_LMCACHE_GATE_STATS_PERIOD_S",
                "RLKV_LMCACHE_CHUNK_TOKENS", "RLKV_LMCACHE_PREFILL_US_PER_TOKEN",
                "RLKV_LMCACHE_ADMIT_MIN_TOUCH", "RLKV_LMCACHE_ADMIT_TRACK_MAX",
                "RLKV_LMCACHE_ADMIT_GATED", "RLKV_LMCACHE_ADMIT_GATE_MIN_DECISIONS",   # 09-19 T102: the gated counter IS the treatment; unstamped, a gated pair would read as T54's
                # 09-20 T102b: where the one-per-engine latch is published and how often a peer looks. Not knobs of the treatment's
                # logic, but a pair whose arms differ in one (a latch file shared ACROSS engines, say) is not an A/A -- so stamped.
                "RLKV_LMCACHE_ADMIT_GATE_LATCH_DIR", "RLKV_LMCACHE_ADMIT_GATE_LATCH_FILE", "RLKV_LMCACHE_ADMIT_GATE_PEER_PERIOD_S",
                # 09-20 T109: the bounded probe (a change to the fetch rule itself) and the skip-existing put. Both are treatments.
                "RLKV_LMCACHE_WAIT_PROBE_STALE_S", "RLKV_LMCACHE_SKIP_EXISTING_PUT",
                # 09-21 T110: the wait measured from finished loads -- a change to what the fetch rule prices. A treatment.
                "RLKV_LMCACHE_WAIT_FINISHED",
                # T113 (09-22): accounting only, but it MUST be stamped -- a timed arm beside an untimed one differs in a
                # variable, and an unstamped variable makes the pairing gate read that pair as A/A.
                "LMCACHE_MIN_RETRIEVE_TOKENS",   # 09-23: LMCache's OWN threshold is a treatment (T108/T110/T115); it reached the engine only, so a K arm stamped like its control
                "RLKV_SCHED_NET_SELF_FLAG", "RLKV_SCHED_NET_SELF_K", "RLKV_SCHED_NET_SELF_FRAC",   # 12-08 T281: the busy flag from the rule's own remote loads
                "RLKV_SCHED_NET_TIER", "RLKV_SCHED_NET_DEV", "RLKV_SCHED_NET_CAP_GBIT", "RLKV_SCHED_NET_UTIL", "RLKV_SCHED_NET_TWIN", "RLKV_SCHED_NET_TWIN_STALE_S", "RLKV_SCHED_NET_TWIN_UTIL", "RLKV_SCHED_NET_TWIN_MODE", "RLKV_SCHED_NET_TWIN_OR_SELF", "RLKV_SCHED_NET_TWIN_OWN", "RLKV_SCHED_NET_TWIN_OWN_WINDOW_S", "RLKV_SCHED_RULE", "RLKV_SCHED_KEY", "RLKV_SCHED_DIR", "RLKV_SCHED_STALE_S", "RLKV_SCHED_TIE_FRAC", "RLKV_SCHED_P_MIN_TOKENS", "RLKV_SCHED_H2D_BPS", "RLKV_SCHED_COIN", "RLKV_SCHED_COIN_SEED", "RLKV_SCHED_COIN_BLOCKS", "RLKV_SCHED_PROBE_S", "RLKV_SCHED_PROBE_DUTY", "RLKV_SCHED_PROBE_MAX_S", "RLKV_SCHED_PROBE_LAST", "RLKV_SCHED_CPU_BEYOND_GPU", "RLKV_SCHED_KEEP_DECLINE", "RLKV_SCHED_CPU_EVERY_RANK", "RLKV_SCHED_READ_AFFINE", "RLKV_SCHED_READ_T0_MAX", "RLKV_SCHED_READ_SLOPE", "RLKV_SCHED_READ_AFFINE_N", "RLKV_SCHED_DEVICE", "RLKV_SCHED_DEV_BUSY", "RLKV_SCHED_DEV_QUIET", "RLKV_SCHED_DEV_PERIOD_S", "RLKV_ADMIT_LOG",   # 10-25 T194: the CPU part beyond the GPU prefix; T195: the read as a fixed cost plus bytes; 11-28 T274: the CPU part on every rank
                "RLKV_SCHED_STATS_PERIOD_S",   # 09-23 T117: the scheduler-side decision and its side channel
                "RLKV_SCHED_OFFLINE", "RLKV_SCHED_OFFLINE_P_US", "RLKV_SCHED_OFFLINE_RS_MBPS", "RLKV_SCHED_OFFLINE_WS_MS", "RLKV_SCHED_OFFLINE_T0_MS",
                "RLKV_SCHED_OFFLINE_RC_MBPS",   # 11-02 T215: the offline-estimate rule and its constants -- a treatment, stamped
                "RLKV_SCHED_FAST_SPLIT", "RLKV_SCHED_FAST_KEEP", "RLKV_SCHED_FAST_LIST_S",   # 11-16 T260 (A): the cheaper side channel
                "RLKV_SCHED_DEVQ", "RLKV_SCHED_DEVQ_DEV", "RLKV_SCHED_DEVQ_LAT_MS", "RLKV_SCHED_DEVQ_UTIL", "RLKV_SCHED_DEVQ_MIN_READS",
                "RLKV_SCHED_DEVQ_N", "RLKV_SCHED_DEVQ_PERIOD_S", "RLKV_SCHED_DEVQ_RS_MBPS", "RLKV_SCHED_DEVQ_WS_MS",   # 11-16 T260 (B): quiet-drive pricing
                "RLKV_SCHED_DEVQ_NOPROBE",   # 11-18 T267: no probe while the drive flag reads busy
                "RLKV_SCHED_DEVQ_ONSET",     # 11-26 T273: the SSD priced out at a busy spell's onset
                "RLKV_SCHED_CPU_LIVE",       # 12-03 T276: the CPU tier's rate measured live (the H2D timer feeding r_c_bps)
                "RLKV_SCHED_CPU_LIVE_NOW",   # 12-16: ... as the bytes over the seconds of the last window's loads
                "RLKV_ABANDON", "RLKV_ABANDON_DEV", "RLKV_ABANDON_LAT_MS", "RLKV_ABANDON_UTIL", "RLKV_ABANDON_MIN_READS",
                "RLKV_ABANDON_RSTAR_MBPS", "RLKV_ABANDON_T_MIN_S", "RLKV_ABANDON_CHECK_S", "RLKV_ABANDON_PIECE_MB",   # 11-26 T273's first design (off)
                "RLKV_TERM_TIMERS", "RLKV_TERM_TIMERS_PERIOD_S",   # 09-23: the reporter's period is read by the hook, so it is stamped
                "RLKV_HOST_PROFILE",   # 09-23 T114b: the host power profile IS the treatment; unstamped, its pair reads as an A/A
                "RLKV_STORE_ADMIT_SEEN", "RLKV_STORE_ADMIT_TRACK",
                # T55 (09-10): the PRICED criterion and its sample floor. The floor is a treatment
                # variable, not a tuning knob -- raise it and more decisions take the cold branch, which
                # is the difference between a price and a constant. Unstamped, two arms differing in it
                # read as an A/A, which is exactly what happened to T21's admission variables on 09-02.
                "RLKV_STORE_ADMIT_PRICE", "RLKV_STORE_ADMIT_PRICE_MIN_N", "RLKV_MEASURE_PREFILL",
                # 09-11: the wait-side treatments read their variables through gate_config_from_env(env), which the
                # provenance test's os.environ scanner cannot see -- so T68's pair stamped IDENTICAL configs and
                # check_pairing asked "is this an A/A pair?" of a policy that inverted 76% of its decisions.
                "RLKV_WAIT_POLICY", "RLKV_WAIT_POLICY_LIVE", "RLKV_WAIT_POLICY_WINDOW", "RLKV_WAIT_POLICY_WARMUP",
                "RLKV_WAIT_POLICY_ONLINE", "RLKV_WAIT_POLICY_EPS", "RLKV_WAIT_POLICY_NMIN", "RLKV_WAIT_POLICY_SEED",
                "RLKV_WAIT_POLICY_FORGET", "RLKV_WAIT_FLIP_FRAC", "RLKV_WAIT_FLIP_SEED", "RLKV_WAIT_BACKLOG_ALPHA",
                "RLKV_WAIT_FORCE_DEFER_FRAC", "RLKV_WAIT_FORCE_DEFER_SEED", "RLKV_WAIT_POLICY_PRICE_MS", "RLKV_WAIT_POLICY_EPS_LOCKED",
                "RLKV_WAIT_POLICY_EXCESS_BUDGET", "RLKV_WAIT_POLICY_EXCESS_ETA",   # 09-13 T91   # 09-11 T89/T90
                "RLKV_WAIT_DECISION_LOG", "RLKV_TTFT_FEED",
                "RLKV_SYNC_LOOKUP", "RLKV_EVICT_WINDOW", "RLKV_HIT_PIN_TTL_S",
                "RLKV_PREFETCH_RATE", "RLKV_PREFETCH_WHOLE",   # 10-24 T187: the full rate and the whole-hit fit, stamped (they were not)
                "RLKV_PREFETCH_OUTCOME", "RLKV_PREFETCH_OUTCOME_N", "RLKV_PREFETCH_OUTCOME_EXPLORE",   # 10-24 T193: the outcome gate
                "RLKV_PREFETCH_CPU_ROOM", "RLKV_PREFETCH_CPU_ROOM_HOLD_S", "RLKV_PREFETCH_DRIVE_MS",   # 11-04 T212 / T224: the room check, the drive gate
                "RLKV_PREFETCH_DRIVE_RECENT_N", "RLKV_PREFETCH_ABANDON", "RLKV_PREFETCH_INFLIGHT_MB",   # 11-07 T233: E2
                "RLKV_PREFETCH_NET", "RLKV_PREFETCH_NET_TWIN_GATE", "RLKV_PREFETCH_NET_SELF_GATE", "RLKV_PREFETCH_NET_YIELD_S", "RLKV_PREFETCH_NET_LINGER_MS",   # 12-08 T281: the preload from the remote tier
                "RLKV_PREFETCH_JIT", "RLKV_PREFETCH_JIT_MARGIN_S", "RLKV_PREFETCH_PIN_ACCT",   # 12-09 T283: the preload started just in time; the pinned-memory accounting
                "RLKV_PREFETCH_NET_BATCH_LOOKUP", "RLKV_SCHED_NET_BATCH_LOOKUP", "RLKV_PREFETCH_NET_LOOKUP_SKIP", "RLKV_PREFETCH_NET_BATCH_TIMEOUT_MS", "RLKV_PREFETCH_NET_BATCH_ADDR",   # 12-10 T284: the lookup on the remote tier in one round trip
                "RLKV_PREFETCH_NET_ROOM_WAIT", "RLKV_PREFETCH_NET_ROOM_WAIT_S",   # 12-11 T286: the remote fetch waits for pinned room
                "RLKV_PREFETCH_NET_FIT_TAIL",   # 12-11 T288: what the fit cut off is fetched behind every first-pass preload
                "RLKV_PREFETCH_RATE_RULE", "RLKV_PREFETCH_RR_DEVQ", "RLKV_PREFETCH_RR_WINDOW_S", "RLKV_PREFETCH_RR_STALE_S", "RLKV_PREFETCH_RR_MIN",   # 11-10 T239: the throughput rule
                "RLKV_SCHED_RATE_NOW", "RLKV_SCHED_NOW_WINDOW_S", "RLKV_SCHED_NOW_STALE_S", "RLKV_SCHED_NOW_MIN", "RLKV_SCHED_PROBE_BUDGET_MS",   # 11-10 T239: decision 1's current rate
                "RLKV_PREFETCH_READ_BATCH",   # 11-10 T239: the rule re-prices between batches (read by the hook since T170, never stamped)
                "RLKV_DECISION_LOG") + tuple(extra_env)
        p["config"] = {k: os.environ[k] for k in keys if k in os.environ}
        # The path alone is not the substrate: resolve it to a device and a model string, so an
        # arm says WHICH DISK it ran on even if the path is later remounted or renamed.
        p["tier"] = _tier_identity(os.environ.get("RLKV_SSD_DIR") or "data/ssd_tier")
    except Exception as e:
        p["error"] = repr(e)
    return p


if __name__ == "__main__":
    print(json.dumps(stamp(), indent=2))
