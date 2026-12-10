"""Control client for kv_server.py: empty the remote KV store or read its counters, from any process or namespace that reaches
its control port. Standard library only (no LMCache, no torch), so a runner can call it with any Python.

    python3 experiments/network_tier/kv_server_ctl.py stats --host 10.77.0.2 --port 65433
    python3 experiments/network_tier/kv_server_ctl.py clear --host 10.77.0.2 --port 65433
    python3 experiments/network_tier/kv_server_ctl.py rates --host 10.77.0.2 --port 65433 --interval 5

Prints the server's JSON reply; exits 1 if the server cannot be reached or answers not ok. With the server's disk store
(kv_server.py --disk-dir) the reply to `stats` also carries the drive's counters -- files, disk_bytes, evictions, read / write
count, bytes and seconds, the slowest read and write since the previous STATS, the page-cache bypass mode -- and `rates` reads
STATS twice, --interval seconds apart, and prints what moved in between as MB/s (1e6 bytes): GETs out, PUTs in, and for the disk
store the drive's reads and writes, the slowest of each, and the write-out backlog. `clear` waits up to 300 s by default (a disk
store unlinks every file before it answers); the others 5 s.

    python3 experiments/network_tier/kv_server_ctl.py exists --host 10.78.0.2 --port 65433

`exists` (12-10) asks whether the server answers the batched existence query (`EXISTS <a JSON list of key strings>`, here the
empty list): ok with n = 0 from a server that has it, not ok (exit 1) from one started before it had -- a runner's check before an
arm whose arrival lookups use the query.
"""
import argparse
import json
import socket
import sys
import time


def call(cmd, host, port, timeout=5.0):
    """Send one command (CLEAR | STATS | PING); return the decoded JSON reply."""
    line = "EXISTS []" if cmd.upper() == "EXISTS" else cmd.upper()
    with socket.create_connection((host, port), timeout=timeout) as s:
        s.sendall((line + "\n").encode())
        buf = b""
        while not buf.endswith(b"\n"):
            chunk = s.recv(65536)
            if not chunk:
                break
            buf += chunk
    return json.loads(buf.decode() or "{}")


def rates(s0, s1, dt):
    """What moved between two STATS replies dt seconds apart, as MB/s (1e6 bytes); the disk store's fields only if it has them."""
    if not (s0.get("ok") and s1.get("ok")) or dt <= 0:
        return {"ok": False, "error": "no two good STATS replies", "first": s0, "second": s1}

    def mbps(k):
        return round((s1.get(k, 0) - s0.get(k, 0)) / 1e6 / dt, 1)

    out = {"ok": True, "interval_s": round(dt, 3), "get_mb_s": mbps("bytes_out"), "put_mb_s": mbps("bytes_in"),
           "gets": s1["gets"] - s0["gets"], "puts": s1["puts"] - s0["puts"], "evictions": s1["evictions"] - s0["evictions"],
           "keys": s1["keys"], "bytes": s1["bytes"]}
    if s1.get("store") == "disk":
        rs, ws = s1["read_seconds"] - s0["read_seconds"], s1["write_seconds"] - s0["write_seconds"]
        rb, wb = s1["read_bytes"] - s0["read_bytes"], s1["write_bytes"] - s0["write_bytes"]
        out.update(disk_read_mb_s=mbps("read_bytes"), disk_write_mb_s=mbps("write_bytes"),
                   disk_read_mb_s_per_request=round(rb / 1e6 / rs, 1) if rs > 0 else None,
                   disk_write_mb_s_per_request=round(wb / 1e6 / ws, 1) if ws > 0 else None,
                   slowest_read_ms=s1["slowest_read_ms"], slowest_write_ms=s1["slowest_write_ms"],
                   read_errors=s1["read_errors"] - s0["read_errors"], write_errors=s1["write_errors"] - s0["write_errors"],
                   disk_bytes=s1["disk_bytes"], files=s1["files"], drop_pending_bytes=s1["drop_pending_bytes"], bypass=s1["bypass"])
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("cmd", choices=("clear", "stats", "ping", "rates", "exists"))
    ap.add_argument("--host", default="10.77.0.2")
    ap.add_argument("--port", type=int, default=65433, help="the server's control port (its data port + 1 by default)")
    ap.add_argument("--timeout", type=float, default=0.0, help="seconds to wait for the reply (default: 300 for clear, else 5)")
    ap.add_argument("--interval", type=float, default=5.0, help="rates: seconds between the two STATS")
    a = ap.parse_args(argv)
    timeout = a.timeout or (300.0 if a.cmd == "clear" else 5.0)
    try:
        if a.cmd == "rates":
            s0 = call("stats", a.host, a.port, timeout); t0 = time.time()
            time.sleep(max(0.0, a.interval))
            s1 = call("stats", a.host, a.port, timeout)
            out = rates(s0, s1, time.time() - t0)
        else:
            out = call(a.cmd, a.host, a.port, timeout)
    except (OSError, ValueError) as e:
        print(json.dumps({"ok": False, "error": repr(e)}))
        return 1
    print(json.dumps(out))
    return 0 if out.get("ok") else 1


if __name__ == "__main__":
    sys.exit(main())
