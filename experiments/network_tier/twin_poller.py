#!/usr/bin/env python3
"""The path's state from NDTwin, as one small file the hook can read (T280, 12-07). Standard library only.

NDTwin (a network digital twin) answers `GET <api>/ndt/get_graph_data` with every directed link of the topology and its load
(fields read here: src_dpid, dst_dpid, link_bandwidth_bps, link_bandwidth_usage_bps, left_link_bandwidth_bps, is_up; checked on
12-07 against the middle link's byte counters: within 1 %, about 0.4 s late). It has no "state of a path" endpoint, so this
poller takes OUR path as a list of directed switch hops, reads the graph every --period seconds, and writes the worst hop:

    python3 experiments/network_tier/twin_poller.py --path 3-2,2-1 --out /dev/shm/rlkv_twin_<key>.json
    python3 experiments/network_tier/twin_poller.py --path 3-2,2-1 --out /tmp/x.json --once     # one poll; exit 1 if not ok
    python3 experiments/network_tier/twin_poller.py --selftest                                  # a fake API on localhost

"3-2,2-1" is dpid 3 -> 2 -> 1: the direction a fetch travels (cache -> GPU host). The file (written to a temporary name and
renamed, so a reader never sees half of it):

    {"t": <epoch of the answer>, "ok": true, "hops": [{"src": 3, "dst": 2, "capacity_bps": .., "usage_bps": .., "left_bps": ..,
     "up": true}, ..], "path_left_bps": <the smallest left over the hops>, "path_util": <the largest usage / capacity>,
     "path_up": <every hop up>, "period_s": 1.0, "poll_ms": 1.7, "age_note": "..."}

and on any API error, timeout, unreadable answer or a hop missing from the graph:

    {"t": <epoch>, "ok": false, "error": "..."}

so an ok record is replaced within one period of the API failing. A poller that died leaves its last file behind: a reader must
treat a record older than its own limit (the hook: RLKV_SCHED_NET_TWIN_STALE_S, 3 s = 3 periods) as absent -- `read_state` below
is that rule, and lmcache_hook/rlkv_sched_rule.py applies the same one. On SIGTERM / SIGINT the poller writes ok=false and exits.

usage_bps is ALL traffic on the hop, ours included, and "left" is not the rate a new load would get (N competing TCP flows read
about full whether N is 4 or 16): the file is a busy flag and a ceiling, not a price.
"""
import argparse
import json
import os
import signal
import sys
import time
import urllib.request

API_DEFAULT = "http://127.0.0.1:8000"
GRAPH_PATH = "/ndt/get_graph_data"
AGE_NOTE = "t = when the API answered; NDTwin's own figure is about 0.4 s behind the link; older than 3 periods = absent"


def parse_path(text):
    """'3-2,2-1' -> [(3, 2), (2, 1)]. Raises ValueError on anything else (an empty path, a hop that is not 'int-int')."""
    hops = []
    for part in (text or "").split(","):
        part = part.strip()
        if not part:
            continue
        a, sep, b = part.partition("-")
        if not sep:
            raise ValueError("hop %r is not SRC-DST" % part)
        hops.append((int(a), int(b)))
    if not hops:
        raise ValueError("the path has no hops")
    return hops


def path_state(graph, hops, t, period_s=None, poll_ms=None):
    """The record for one answer of get_graph_data: the hops' figures, the smallest left bandwidth, the largest utilisation, and
    whether every hop is up. ok=false (with the reason) when the answer is not a graph, a hop is missing, or a hop has no capacity."""
    try:
        edges = graph.get("edges")
        if not isinstance(edges, list):
            return {"t": t, "ok": False, "error": "the answer has no list of edges"}
        by = {}
        for e in edges:
            if isinstance(e, dict):
                by.setdefault((e.get("src_dpid"), e.get("dst_dpid")), e)
        out = []
        for src, dst in hops:
            e = by.get((src, dst))
            if e is None:
                return {"t": t, "ok": False, "error": "no edge src_dpid %d -> dst_dpid %d in the answer" % (src, dst)}
            cap = float(e["link_bandwidth_bps"]); use = float(e["link_bandwidth_usage_bps"])
            if cap <= 0:
                return {"t": t, "ok": False, "error": "edge %d -> %d has no capacity (link_bandwidth_bps = %r)" % (src, dst, e["link_bandwidth_bps"])}
            left = e.get("left_link_bandwidth_bps")
            left = max(0.0, cap - use) if left is None else float(left)
            out.append({"src": src, "dst": dst, "capacity_bps": cap, "usage_bps": use, "left_bps": left, "up": bool(e.get("is_up"))})
    except (AttributeError, KeyError, TypeError, ValueError) as exc:
        return {"t": t, "ok": False, "error": "unreadable answer: %r" % (exc,)}
    rec = {"t": t, "ok": True, "hops": out,
           "path_left_bps": min(h["left_bps"] for h in out),
           "path_util": max(min(1.0, max(0.0, h["usage_bps"] / h["capacity_bps"])) for h in out),
           "path_up": all(h["up"] for h in out), "age_note": AGE_NOTE}
    if period_s is not None:
        rec["period_s"] = period_s
    if poll_ms is not None:
        rec["poll_ms"] = round(poll_ms, 2)
    return rec


def fetch_graph(api, timeout):
    """One GET of the graph: (decoded JSON, the call's duration in ms). Raises OSError / ValueError on any failure."""
    t_a = time.monotonic()
    with urllib.request.urlopen(api.rstrip("/") + GRAPH_PATH, timeout=timeout) as r:
        body = r.read()
    return json.loads(body), (time.monotonic() - t_a) * 1000.0


def write_atomic(path, rec):
    """Write the record under a temporary name in the same directory and rename it over `path`."""
    tmp = "%s.%d.tmp" % (path, os.getpid())
    with open(tmp, "w") as fh:
        json.dump(rec, fh)
    os.replace(tmp, path)


def poll_once(api, hops, timeout, period_s=None, now=time.time):
    """One poll -> one record; never raises (every failure becomes ok=false)."""
    try:
        graph, ms = fetch_graph(api, timeout)
    except Exception as exc:  # noqa: BLE001 -- URLError, a timeout, a refused connection, bad JSON: all "the twin did not answer"
        return {"t": now(), "ok": False, "error": "API: %r" % (exc,)}
    return path_state(graph, hops, now(), period_s=period_s, poll_ms=ms)


def read_state(path, now=None, stale_s=3.0):
    """The reader's rule: the record if the file is there, parses, says ok and is at most stale_s old (by its own t; a t from the
    future by more than stale_s is also refused); otherwise None. Never raises."""
    now = time.time() if now is None else now
    try:
        with open(path) as fh:
            rec = json.load(fh)
        if not isinstance(rec, dict) or rec.get("ok") is not True:
            return None
        if abs(now - float(rec["t"])) > stale_s:
            return None
        return rec
    except (OSError, ValueError, KeyError, TypeError):
        return None


def run(api, hops, out, period, timeout, log=None, once=False):
    stop = {"now": False}

    def on_signal(signum, frame):  # noqa: ARG001
        stop["now"] = True
    signal.signal(signal.SIGTERM, on_signal); signal.signal(signal.SIGINT, on_signal)
    t0 = time.monotonic(); k = 0
    rec = None
    while not stop["now"]:
        rec = poll_once(api, hops, timeout, period_s=period)
        write_atomic(out, rec)
        if log:
            with open(log, "a") as fh:
                fh.write(json.dumps(rec) + "\n")
        if once:
            return 0 if rec.get("ok") else 1
        k = max(k + 1, int((time.monotonic() - t0) / period) + 1)      # the fixed grid; a late poll skips, never bunches
        while not stop["now"]:
            left = t0 + k * period - time.monotonic()
            if left <= 0:
                break
            time.sleep(min(left, 0.2))
    write_atomic(out, {"t": time.time(), "ok": False, "error": "the poller stopped"})
    return 0


def selftest():
    """A fake API from the standard library on a free localhost port: one good poll, the hop figures, the atomic file, a missing
    hop, and the error record once the server is gone. Touches nothing but a temporary directory."""
    import http.server
    import tempfile
    import threading
    graph = {"nodes": [], "edges": [
        {"src_dpid": 3, "dst_dpid": 2, "is_up": True, "link_bandwidth_bps": 10000000000, "link_bandwidth_usage_bps": 9600000000,
         "left_link_bandwidth_bps": 400000000},
        {"src_dpid": 2, "dst_dpid": 1, "is_up": True, "link_bandwidth_bps": 40000000000, "link_bandwidth_usage_bps": 1000000000,
         "left_link_bandwidth_bps": 39000000000}]}

    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802
            body = json.dumps(graph).encode() if self.path == GRAPH_PATH else b"{}"
            self.send_response(200); self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body)

        def log_message(self, *a):  # noqa: ARG002
            pass
    srv = http.server.HTTPServer(("127.0.0.1", 0), H)
    th = threading.Thread(target=srv.serve_forever, daemon=True); th.start()
    api = "http://127.0.0.1:%d" % srv.server_address[1]
    d = tempfile.mkdtemp(); out = os.path.join(d, "twin.json")
    try:
        rec = poll_once(api, parse_path("3-2,2-1"), 2.0, period_s=1.0)
        assert rec["ok"] and rec["path_left_bps"] == 400000000 and abs(rec["path_util"] - 0.96) < 1e-9 and rec["path_up"], rec
        write_atomic(out, rec)
        assert os.listdir(d) == ["twin.json"], os.listdir(d)
        assert read_state(out, stale_s=3.0)["path_util"] == rec["path_util"]
        assert read_state(out, now=rec["t"] + 3.5, stale_s=3.0) is None
        miss = poll_once(api, parse_path("3-9"), 2.0)
        assert miss["ok"] is False and "3 -> dst_dpid 9" in miss["error"], miss
    finally:
        srv.shutdown(); srv.server_close(); th.join(2)
    gone = poll_once(api, parse_path("3-2"), 0.5)
    assert gone["ok"] is False and "error" in gone, gone
    write_atomic(out, gone)
    assert read_state(out) is None
    print("twin_poller selftest: PASS")
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--api", default=API_DEFAULT, help="NDTwin's REST root (default %(default)s)")
    ap.add_argument("--path", help="our path as directed switch hops, e.g. 3-2,2-1 (dpid 3 -> 2 -> 1)")
    ap.add_argument("--out", help="the state file, e.g. /dev/shm/rlkv_twin_<key>.json")
    ap.add_argument("--period", type=float, default=1.0, help="seconds between polls (default 1.0)")
    ap.add_argument("--timeout", type=float, default=None, help="the API call's timeout, s (default 0.9 x period, at most 2)")
    ap.add_argument("--log", default=None, help="also append every record to this file, one JSON a line")
    ap.add_argument("--once", action="store_true", help="one poll, write the file, exit 0 if ok else 1")
    ap.add_argument("--selftest", action="store_true", help="check the poller against a fake API on localhost; touches nothing")
    a = ap.parse_args(argv)
    if a.selftest:
        return selftest()
    if not a.path or not a.out:
        ap.error("--path and --out are required")
    if a.period <= 0:
        ap.error("--period must be positive")
    try:
        hops = parse_path(a.path)
    except ValueError as exc:
        ap.error("--path: %s" % exc)
    timeout = a.timeout if a.timeout else min(2.0, 0.9 * a.period)
    return run(a.api, hops, a.out, a.period, timeout, log=a.log, once=a.once)


if __name__ == "__main__":
    sys.exit(main())
