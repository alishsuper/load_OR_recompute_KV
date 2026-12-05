"""Control client for kv_server.py: empty the remote KV store or read its counters, from any process or namespace that reaches
its control port. Standard library only (no LMCache, no torch), so a runner can call it with any Python.

    python3 experiments/network_tier/kv_server_ctl.py stats --host 10.77.0.2 --port 65433
    python3 experiments/network_tier/kv_server_ctl.py clear --host 10.77.0.2 --port 65433

Prints the server's JSON reply; exits 1 if the server cannot be reached or answers not ok.
"""
import argparse
import json
import socket
import sys


def call(cmd, host, port, timeout=5.0):
    """Send one command (CLEAR | STATS | PING); return the decoded JSON reply."""
    with socket.create_connection((host, port), timeout=timeout) as s:
        s.sendall((cmd.upper() + "\n").encode())
        buf = b""
        while not buf.endswith(b"\n"):
            chunk = s.recv(65536)
            if not chunk:
                break
            buf += chunk
    return json.loads(buf.decode() or "{}")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("cmd", choices=("clear", "stats", "ping"))
    ap.add_argument("--host", default="10.77.0.2")
    ap.add_argument("--port", type=int, default=65433, help="the server's control port (its data port + 1 by default)")
    a = ap.parse_args(argv)
    try:
        out = call(a.cmd, a.host, a.port)
    except (OSError, ValueError) as e:
        print(json.dumps({"ok": False, "error": repr(e)}))
        return 1
    print(json.dumps(out))
    return 0 if out.get("ok") else 1


if __name__ == "__main__":
    sys.exit(main())
