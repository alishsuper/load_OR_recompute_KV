#!/usr/bin/env python3
"""T282 -- THE DRIVE GUARD FOR A CACHE SERVER'S DISK STORE (12-09): the in-arm watch of the drive behind kv_server.py --disk-dir.

tools/guards/drive_keeper.sh watches a LOCAL LMCache disk tier's reads. When the remote cache is held on a drive behind the cache
server (experiments/network_tier/run_network_cache_on_a_drive.sh), the engine reads no file: the server does. This guard reads
what the server counts (its STATS, every --interval seconds; one STATS a sample, so `slowest_read_ms` covers exactly the interval
-- it must be the store's ONLY reader of STATS while it runs) and the device's own counters (/sys/block/<dev>/stat of the drive
under the store's directory), writes one CSV row a sample, and STOPS THE ARM on any of (the user, 12-09: "if it has any issue,
just stop the experiment"):

  1. an error: the store counted a read, a write or a write-out error since the guard started;
  2. slow reads: the slowest device read of one chunk in a sample above SLOW_READ_MS (500) in SLOW_K (3) of the last SLOW_N (5)
     samples. One chunk is ~17 MB and its read took 14-17 ms on the quiet drive (the store's measurement, 12-09), so 500 ms is
     ~30 times that; one slow sample is not an abort (a read of a chunk whose pages are still being written out waits for that
     write), three of five consecutive samples (15 of 25 s) is a drive that stays slow;
  3. the write backlog: the server's `drop_pending_bytes` (stored objects not yet written out to the device) above BACKLOG_BYTES
     (4 GB: ~240 chunks) AND larger than in the sample before for BACKLOG_M (6) samples in a row (30 s): the stores outrun the drive;
  4. no room: `put_no_room` moved (a store found the whole cap held by objects still being written);
  5. the server: its store is no longer the drive, or it gave no STATS for SILENT_S (900 s: longer than emptying a full store).

On a stop: logs/DRIVE_HOLD (the launch gate and every runner's cell loop refuse while it exists; a person removes it after
looking) and logs/ARM_ALERT with the reason and the last samples, logs/.effect_fail_<arm> (the runners' no-retry marker) and
logs/.substrate_void_<arm> (VOID by substrate, not FAIL by treatment); the arm's CLIENT is ended by pid (never a pattern kill),
so the runner's own stop path takes the engine down. Nothing is restarted. The guard keeps sampling after a stop and ends any
client of this arm that appears (an abort before the client started must not let the arm run).
logs/KV_DRIVE_GUARD_HOLD: while it exists the guard records and says what it would have done, and stops nothing.
--watch-only (12-15, the pilot of the network run with the cache server's drive busy, docs/notes/network_busy_cache_drive_2026-12-15.md):
the same for THIS guard alone, from its start, for the busy drive's own signs (rules 2 and 3 below: slow reads, a growing backlog) --
every sample recorded, a sample that would have stopped the arm marked STOP in the CSV's verdict and said in the log, nothing stopped
(a busy drive is that pilot's treatment; it measures what the guard would do). Anything else still stops the arm as without it: an error,
no room under the cap, a store not on the drive, the cache server silent.

    kv_drive_guard.py ARM --dir STORE_DIR [--host 10.78.0.2 --port 65433 --interval 5] [--watch-only]     # until SIGTERM
    kv_drive_guard.py --summary ARM                                                     # the arm's CSV in one JSON line
Thresholds: RLKV_KV_GUARD_SLOW_READ_MS, _SLOW_K, _SLOW_N, _BACKLOG_BYTES, _BACKLOG_M, _SILENT_S. Standard library only."""
import argparse
import csv
import json
import os
import signal
import statistics as st
import sys
import time

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(REPO, "experiments", "network_tier"))
import kv_server_ctl  # noqa: E402 -- the control client: one STATS a sample, and its `rates` between two of them

COLUMNS = ("t", "ok", "get_mb_s", "put_mb_s", "dev_read_mb_s", "dev_write_mb_s", "slowest_read_ms", "slowest_write_ms",
           "drop_pending_bytes", "put_no_room", "read_errors", "write_errors", "drop_errors", "srv_read_mb_s", "srv_write_mb_s",
           "dev_read_await_ms", "dev_write_await_ms", "disk_bytes", "files", "verdict")
DEFAULTS = {"SLOW_READ_MS": 500.0, "SLOW_K": 3, "SLOW_N": 5, "BACKLOG_BYTES": 4e9, "BACKLOG_M": 6, "SILENT_S": 900.0}
CUMULATIVE = ("read_errors", "write_errors", "drop_errors", "put_no_room")
CLIENT = "bench_cl" + "ient.py"          # assembled: this file must not read as a client to any detector


def thresholds(env=None):
    """The rule's numbers: the defaults above, each overridable by RLKV_KV_GUARD_<NAME>."""
    env = os.environ if env is None else env
    out = {}
    for k, v in DEFAULTS.items():
        raw = env.get("RLKV_KV_GUARD_" + k)
        out[k] = type(v)(float(raw)) if raw not in (None, "") else v
    if not (1 <= out["SLOW_K"] <= out["SLOW_N"]) or out["BACKLOG_M"] < 1 or out["SLOW_READ_MS"] <= 0 or out["SILENT_S"] <= 0:
        raise ValueError(f"the guard's thresholds make no rule: {out}")
    return out


class Rule:
    """The stop rule on a sequence of samples. feed(sample) returns the reason to stop (a string) or None.
    A sample: {"t", "ok"} and, when the server answered, "store", "slowest_read_ms", "drop_pending_bytes" and the server's
    cumulative counters read_errors / write_errors / drop_errors / put_no_room (the rule takes them from its first sample on)."""

    def __init__(self, th=None):
        self.th = dict(DEFAULTS, **(th or {}))
        self.base = None            # the cumulative counters at the first answered sample
        self.slow = []              # the last SLOW_N answered samples: was the slowest read above the threshold
        self.backlog = []           # the last BACKLOG_M + 1 answered samples' backlog
        self.silent_since = None

    def feed(self, s):
        th = self.th
        self.kind = "other"         # 12-15: what a returned reason is -- "slow", "backlog" (a busy drive's own signs) or "other"
        if not s.get("ok"):
            if self.silent_since is None:
                self.silent_since = s["t"]
            gone = s["t"] - self.silent_since
            if gone >= th["SILENT_S"]:
                return f"the cache server gave no STATS for {gone:.0f} s (limit {th['SILENT_S']:.0f} s)"
            return None
        self.silent_since = None
        if s.get("store") != "disk":
            return f"the cache server's store is '{s.get('store', 'memory')}', not the drive"
        if self.base is None:
            self.base = {k: int(s.get(k, 0)) for k in CUMULATIVE}
        d = {k: int(s.get(k, 0)) - self.base[k] for k in CUMULATIVE}
        if d["read_errors"] or d["write_errors"] or d["drop_errors"]:
            return (f"the store counted {d['read_errors']} read, {d['write_errors']} write and {d['drop_errors']} write-out error(s) "
                    f"since the guard started ({s.get('last_error') or 'no message'})")
        if d["put_no_room"]:
            return f"{d['put_no_room']} store(s) found no room under the cap (put_no_room): the objects being written hold it all"
        self.slow = (self.slow + [float(s.get("slowest_read_ms") or 0.0) > th["SLOW_READ_MS"]])[-th["SLOW_N"]:]
        if sum(self.slow) >= th["SLOW_K"]:
            self.kind = "slow"
            return (f"the slowest read of a chunk was above {th['SLOW_READ_MS']:.0f} ms in {sum(self.slow)} of the last "
                    f"{len(self.slow)} samples (now {float(s.get('slowest_read_ms') or 0.0):.0f} ms)")
        self.backlog = (self.backlog + [int(s.get("drop_pending_bytes") or 0)])[-(th["BACKLOG_M"] + 1):]
        b = self.backlog
        if len(b) == th["BACKLOG_M"] + 1 and b[-1] > th["BACKLOG_BYTES"] and all(b[i + 1] > b[i] for i in range(len(b) - 1)):
            self.kind = "backlog"
            return (f"the write backlog grew in {th['BACKLOG_M']} samples in a row to {b[-1] / 1e9:.1f} GB "
                    f"(limit {th['BACKLOG_BYTES'] / 1e9:.1f} GB): the stores outrun the drive")
        return None


# ---------------------------------------------------------------------------------------------- the device under the store
def device_stat_path(directory, sys_root="/sys"):
    """/sys/block/<disk>/stat of the whole disk that holds `directory` (a partition's parent), or None if it cannot be resolved."""
    try:
        dev = os.stat(directory).st_dev
        node = os.path.realpath(os.path.join(sys_root, "dev", "block", f"{os.major(dev)}:{os.minor(dev)}"))
    except OSError:
        return None
    if os.path.exists(os.path.join(node, "partition")):
        node = os.path.dirname(node)
    p = os.path.join(node, "stat")
    return p if os.path.exists(p) else None


def device_counters(stat_path):
    """(reads, read bytes, ms reading, writes, written bytes, ms writing) from a block device's stat file; None if unreadable."""
    try:
        with open(stat_path) as fh:
            f = fh.read().split()
        return int(f[0]), int(f[2]) * 512, int(f[3]), int(f[4]), int(f[6]) * 512, int(f[7])
    except (OSError, ValueError, IndexError, TypeError):
        return None


def device_rates(c0, c1, dt):
    """MB/s (1e6 bytes) read and written and the mean ms a read / a write between two readings of the counters."""
    if not c0 or not c1 or dt <= 0:
        return {"dev_read_mb_s": "", "dev_write_mb_s": "", "dev_read_await_ms": "", "dev_write_await_ms": ""}
    rd, wr = c1[0] - c0[0], c1[3] - c0[3]
    return {"dev_read_mb_s": round((c1[1] - c0[1]) / 1e6 / dt, 1), "dev_write_mb_s": round((c1[4] - c0[4]) / 1e6 / dt, 1),
            "dev_read_await_ms": round((c1[2] - c0[2]) / rd, 2) if rd > 0 else "",
            "dev_write_await_ms": round((c1[5] - c0[5]) / wr, 2) if wr > 0 else ""}


# ---------------------------------------------------------------------------------------------- one sample, one row
def row_of(t, s0, s1, dt, dev):
    """The CSV row for the sample at time t: s1 this sample's STATS (or a failed reply), s0 the one before (or None)."""
    row = {k: "" for k in COLUMNS}
    row.update(t=round(t, 1), ok=int(bool(s1.get("ok"))), **dev)
    if not s1.get("ok"):
        return row
    for k in ("slowest_read_ms", "slowest_write_ms", "drop_pending_bytes", "disk_bytes", "files") + CUMULATIVE:
        row[k] = s1.get(k, "")
    if s0 and s0.get("ok"):
        r = kv_server_ctl.rates(s0, s1, dt)
        if r.get("ok"):
            row.update(get_mb_s=r["get_mb_s"], put_mb_s=r["put_mb_s"], srv_read_mb_s=r.get("disk_read_mb_s", ""),
                       srv_write_mb_s=r.get("disk_write_mb_s", ""))
    return row


def paths(arm, root=None):
    logs = os.path.join(root or REPO, "logs")
    return {"csv": os.path.join(logs, f"kv_drive_guard_{arm}.csv"), "log": os.path.join(logs, "kv_drive_guard.log"),
            "abort": os.path.join(logs, f"kv_drive_guard_{arm}.abort"), "hold": os.path.join(logs, "KV_DRIVE_GUARD_HOLD"),
            "drive_hold": os.path.join(logs, "DRIVE_HOLD"), "alert": os.path.join(logs, "ARM_ALERT"),
            "effect_fail": os.path.join(logs, f".effect_fail_{arm}"), "void": os.path.join(logs, f".substrate_void_{arm}")}


def client_pids(arm, proc="/proc"):
    """The pids of THIS arm's client: a process whose command line names the client and the arm's result file."""
    out = []
    want = f"prefetch_ceiling/{arm}.json"
    for name in os.listdir(proc):
        if not name.isdigit() or int(name) == os.getpid():
            continue
        try:
            with open(os.path.join(proc, name, "cmdline"), "rb") as fh:
                cmd = fh.read().replace(b"\0", b" ").decode(errors="replace")
        except OSError:
            continue
        if CLIENT in cmd and want in cmd:
            out.append(int(name))
    return out


def end_clients(arm, say, proc="/proc", kill=os.kill):
    for pid in client_pids(arm, proc):
        try:
            kill(pid, signal.SIGTERM); say(f"{arm}: ended the client, pid {pid}")
        except OSError:
            pass


def stop_arm(arm, reason, last_rows, root=None, say=lambda m: None, proc="/proc", kill=os.kill):
    """Write the hold, the alert and the arm's markers, and end the arm's client. Restarts nothing."""
    p = paths(arm, root)
    stamp = time.strftime("%m-%d %H:%M")
    tail = "\n".join(",".join(str(r.get(k, "")) for k in COLUMNS) for r in last_rows)
    body = f"{reason}\nthe last samples ({','.join(COLUMNS)}):\n{tail}\n"
    with open(p["alert"], "w") as fh:
        fh.write(f"KV_DRIVE_ABORT {arm} {stamp} -- {reason} (see {os.path.relpath(p['csv'], root or REPO)})\n{body}")
    with open(p["drive_hold"], "a") as fh:            # appended: a hold another guard wrote keeps its own reason
        fh.write(f"KV_DRIVE_ABORT {arm} {stamp}\n{body}remove this file after looking at the drive and at the cache server "
                 f"(python3 experiments/network_tier/kv_server_ctl.py stats --host 10.78.0.2 --port 65433)\n")
    with open(p["abort"], "w") as fh:
        fh.write(json.dumps({"arm": arm, "t": time.time(), "reason": reason}) + "\n")
    for k in ("effect_fail", "void"):
        open(p[k], "a").close()
    say(f"{arm}: STOP -- {reason}; logs/DRIVE_HOLD and logs/ARM_ALERT written; nothing is restarted")
    end_clients(arm, say, proc, kill)


def watch(arm, directory, host, port, interval, root=None, th=None, stats=None, clock=time.time, sleep=time.sleep,
          stopped=lambda: False, stat_path="auto", proc="/proc", kill=os.kill, watch_only=False):
    """The loop. Returns the stop reason (or None if it was ended without one). watch_only (12-15): as under logs/KV_DRIVE_GUARD_HOLD,
    for this guard alone -- what it would have stopped is marked and said, every time, and nothing is stopped."""
    p = paths(arm, root)
    rule = Rule(th if th is not None else thresholds())
    stats = stats or (lambda: kv_server_ctl.call("stats", host, port, 5.0))
    sp = device_stat_path(directory) if stat_path == "auto" else stat_path

    def say(m):
        with open(p["log"], "a") as fh:
            fh.write(f"{time.strftime('%m-%d %H:%M:%S')} {m}\n")

    say(f"{arm}: guard started (pid {os.getpid()}) on {directory}, device counters {sp or 'NOT RESOLVED'}, every {interval:g} s, "
        f"thresholds {rule.th}" + (" -- WATCH ONLY: it stops nothing" if watch_only else ""))
    with open(p["csv"], "w", newline="") as fh:
        csv.writer(fh).writerow(COLUMNS)
    if os.path.exists(p["abort"]):
        os.remove(p["abort"])
    s0, t0, c0, reason, last, held = None, None, device_counters(sp) if sp else None, None, [], False
    while not stopped():
        t = clock()
        try:
            s1 = stats()
        except (OSError, ValueError) as e:
            s1 = {"ok": False, "error": repr(e)}
        c1 = device_counters(sp) if sp else None
        dt = (t - t0) if t0 is not None else 0.0
        row = row_of(t, s0, s1, dt, device_rates(c0, c1, dt))
        why = rule.feed(dict(s1, t=t, ok=bool(s1.get("ok")))) if reason is None else None
        row["verdict"] = "STOP" if (why or reason) else "ok"
        last = (last + [row])[-6:]
        with open(p["csv"], "a", newline="") as fh:
            csv.writer(fh).writerow([row[k] for k in COLUMNS])
        if why and watch_only and rule.kind in ("slow", "backlog"):   # 12-15: a pilot's guard -- the busy drive's signs said, not acted on;
            say(f"{arm}: watch only (--watch-only): would have stopped -- {why}; nothing is stopped")   # anything else (an error, no room,
            rule.slow, rule.backlog = [], []                                                            # the server silent) still stops
        elif why and os.path.exists(p["hold"]):
            if not held:
                say(f"{arm}: hold (logs/KV_DRIVE_GUARD_HOLD): would have stopped -- {why}; nothing is stopped")
            held, rule = True, Rule(rule.th)
        elif why:
            reason = why
            stop_arm(arm, reason, last, root, say, proc, kill)
        elif reason is not None:                         # stopped earlier: the arm must not run on
            open(p["effect_fail"], "a").close()
            end_clients(arm, say, proc, kill)
        if s1.get("ok"):
            s0, t0 = s1, t
        c0 = c1 if c1 else c0
        sleep(interval)
    say(f"{arm}: guard ended ({'STOPPED the arm: ' + reason if reason else 'no stop'}); {json.dumps(summary(arm, root))}")
    return reason


# ---------------------------------------------------------------------------------------------- the arm's CSV in a few numbers
def summary(arm, root=None):
    """{samples, answered, read_ms_median / read_ms_worst over the samples that had a read, write_ms_worst, backlog_max_bytes,
    dev_read_mb_s_max, dev_write_mb_s_max, errors, put_no_room, stopped (the reason or None)}; None without the arm's CSV."""
    p = paths(arm, root)
    try:
        with open(p["csv"], newline="") as fh:
            rows = list(csv.DictReader(fh))
    except OSError:
        return None

    def num(r, k):
        try:
            return float(r[k])
        except (KeyError, ValueError, TypeError):
            return None

    ans = [r for r in rows if r.get("ok") == "1"]
    reads = [v for v in (num(r, "slowest_read_ms") for r in ans) if v]
    col = lambda k: [v for v in (num(r, k) for r in ans) if v is not None]  # noqa: E731
    moved = lambda k: (int(col(k)[-1] - col(k)[0]) if col(k) else 0)  # noqa: E731
    stopped = None
    try:
        with open(p["abort"]) as fh:
            stopped = json.loads(fh.readline()).get("reason")
    except (OSError, ValueError):
        pass
    return {"samples": len(rows), "answered": len(ans), "read_ms_median": round(st.median(reads), 1) if reads else None,
            "read_ms_worst": max(reads) if reads else None, "write_ms_worst": max(col("slowest_write_ms"), default=None),
            "backlog_max_bytes": int(max(col("drop_pending_bytes"), default=0)),
            "dev_read_mb_s_max": max(col("dev_read_mb_s"), default=None), "dev_write_mb_s_max": max(col("dev_write_mb_s"), default=None),
            "errors": moved("read_errors") + moved("write_errors") + moved("drop_errors"), "put_no_room": moved("put_no_room"),
            "stopped": stopped}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("arm")
    ap.add_argument("--summary", action="store_true", help="print the arm's CSV as one JSON line and exit")
    ap.add_argument("--dir", default="", help="the cache server's store directory (the device is the drive under it)")
    ap.add_argument("--host", default="10.78.0.2")
    ap.add_argument("--port", type=int, default=65433)
    ap.add_argument("--interval", type=float, default=5.0)
    ap.add_argument("--root", default=None, help="the tree whose logs/ is written (default: this repository)")
    ap.add_argument("--watch-only", action="store_true", help="record and say what would have stopped the arm, stop nothing (a pilot's guard)")
    a = ap.parse_args(argv)
    if a.summary:
        s = summary(a.arm, a.root)
        print(json.dumps(s))
        return 0 if s is not None else 1
    if not a.dir or not os.path.isdir(a.dir):
        print(f"kv_drive_guard: --dir '{a.dir}' is not a directory", file=sys.stderr)
        return 2
    try:
        th = thresholds()
    except ValueError as e:
        print(f"kv_drive_guard: {e}", file=sys.stderr)
        return 2
    end = []
    signal.signal(signal.SIGTERM, lambda *_: end.append(1))
    signal.signal(signal.SIGINT, lambda *_: end.append(1))
    watch(a.arm, a.dir, a.host, a.port, a.interval, a.root, th, stopped=lambda: bool(end), watch_only=a.watch_only)
    return 0


if __name__ == "__main__":
    sys.exit(main())
