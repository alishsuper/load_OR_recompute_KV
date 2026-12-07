"""The path's state from a network twin (12-07, T280: step 29's stage 2, first piece -- NDTwin's REST API as the source of the
link's busy flag when the congestion sits on a middle link the GPU host's own counters cannot see).

Pinned here:
  * the poller (experiments/network_tier/twin_poller.py): the path's hops picked from a graph answer built from the API's field
    names, the smallest left bandwidth and the largest utilisation, a hop that is down, a missing hop, a hop without capacity, an
    unreadable answer; the atomic write; a fake API on localhost (good, gone, not JSON, too slow); the reader's staleness rule;
    --once; the loop's last record on SIGTERM;
  * the hook's pure pieces: twin_read (missing / not ok / stale / garbage = absent; parsed only when the file changed), twin_step
    (busy at once, quiet after n quiet records), twin_busy (a path that is down is busy), twin_rate (the smaller of the held rate
    and the path's left bandwidth a worker; never over a fresh sample of our own), twin_workers;
  * the switch OFF: no counter, no banner, no field on the decision line, the state file never opened;
  * the switch ON: the sampler steps the flag from the file (one step a NEW record), falls back to the interface's counters when
    the file is absent and counts it; the decision line carries twin=1|0|-; mode rate prices at the smaller rate;
  * the install's banners (on the real LMCache classes), the stamp, the effect gate's checks under the banner.
"""
import contextlib
import http.server
import io
import json
import os
import signal
import subprocess
import sys
import tempfile
import threading
import time
import types
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HOOK = os.path.join(REPO, "lmcache_hook")
sys.path.insert(0, HOOK)
sys.path.insert(0, os.path.join(REPO, "tools"))
sys.path.insert(0, os.path.join(REPO, "experiments", "network_tier"))
import _paths  # noqa: E402,F401
os.environ.setdefault("RLKV_SCHED_DIR", tempfile.mkdtemp())
import rlkv_sched_rule as S  # noqa: E402
import effect_gate  # noqa: E402
import twin_poller as P  # noqa: E402

POLLER = os.path.join(REPO, "experiments", "network_tier", "twin_poller.py")
LM = os.path.join(REPO, ".venv_lmcache", "bin", "python3")
HAVE_LM = os.path.exists(LM)
GBIT = 1e9


def slurp(path):
    with open(path) as fh:
        return fh.read()


def load(path):
    return json.loads(slurp(path))


def spit(path, text):
    with open(path, "w") as fh:
        fh.write(text)


def edge(src, dst, cap, use, up=True, left=True):
    """One directed edge as GET /ndt/get_graph_data returns it (the fields of NDTwin's API document and the 12-07 check)."""
    e = {"src_dpid": src, "src_interface": 1, "dst_dpid": dst, "dst_interface": 2, "is_enabled": True, "is_up": up,
         "link_bandwidth_bps": int(cap), "link_bandwidth_usage_bps": int(use),
         "link_bandwidth_utilization_percent": 100.0 * use / cap if cap else 0.0, "flow_set": []}
    if left:
        e["left_link_bandwidth_bps"] = int(cap - use)
    return e


def graph(mid_use=9.6 * GBIT, mid_up=True):
    """The 12-07 topology: gpu -- s1 -- s2 == s3 -- cache, 10 Gbit/s on s2 <-> s3, 40 on the rest; hosts hang off dpid 0."""
    return {"nodes": [{"dpid": 1}, {"dpid": 2}, {"dpid": 3}], "edges": [
        edge(1, 2, 40 * GBIT, 0.01 * GBIT), edge(2, 1, 40 * GBIT, 1.0 * GBIT),
        edge(2, 3, 10 * GBIT, 0.01 * GBIT), edge(3, 2, 10 * GBIT, mid_use, up=mid_up),
        edge(3, 0, 40 * GBIT, 0.0), edge(0, 3, 40 * GBIT, 2.0 * GBIT), edge(1, 0, 40 * GBIT, 1.0 * GBIT)]}


class FakeApi:
    """A stdlib HTTP server on a free localhost port; `body` is what GET /ndt/get_graph_data answers, `delay` how late."""

    def __init__(self, body, delay=0.0):
        self.body, self.delay = body, delay
        outer = self

        class H(http.server.BaseHTTPRequestHandler):
            def do_GET(self):  # noqa: N802
                if outer.delay:
                    time.sleep(outer.delay)
                b = outer.body if isinstance(outer.body, bytes) else json.dumps(outer.body).encode()
                code = 200 if self.path == P.GRAPH_PATH else 404
                try:
                    self.send_response(code); self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)
                except OSError:
                    pass

            def log_message(self, *a):  # noqa: ARG002
                pass
        self.srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.srv.daemon_threads = True
        self.url = "http://127.0.0.1:%d" % self.srv.server_address[1]
        self.th = threading.Thread(target=self.srv.serve_forever, daemon=True); self.th.start()

    def close(self):
        self.srv.shutdown(); self.srv.server_close(); self.th.join(5)


# ------------------------------------------------------------------------------------------------------------ the poller
class ThePollersRecord(unittest.TestCase):
    def test_parse_path(self):
        self.assertEqual(P.parse_path("3-2,2-1"), [(3, 2), (2, 1)])
        self.assertEqual(P.parse_path(" 3-2 , 2-1 ,"), [(3, 2), (2, 1)])
        for bad in ("", "3", "3-x", "a-b", ","):
            with self.assertRaises(ValueError, msg=bad):
                P.parse_path(bad)

    def test_the_worst_hop_sets_the_path(self):
        rec = P.path_state(graph(), [(3, 2), (2, 1)], 1000.0, period_s=1.0, poll_ms=1.74)
        self.assertTrue(rec["ok"]); self.assertEqual(rec["t"], 1000.0)
        self.assertEqual([(h["src"], h["dst"]) for h in rec["hops"]], [(3, 2), (2, 1)])
        self.assertEqual(rec["hops"][0], {"src": 3, "dst": 2, "capacity_bps": 10 * GBIT, "usage_bps": 9.6 * GBIT,
                                          "left_bps": 0.4 * GBIT, "up": True})
        self.assertEqual(rec["path_left_bps"], 0.4 * GBIT)             # min(0.4, 39) Gbit/s left
        self.assertAlmostEqual(rec["path_util"], 0.96)                 # max(0.96, 0.025)
        self.assertTrue(rec["path_up"]); self.assertIn("age_note", rec); self.assertEqual(rec["period_s"], 1.0)
        self.assertLess(len(json.dumps(rec)), 700, "a small file: the hook parses it on the decision path")

    def test_min_and_max_can_come_from_different_hops(self):
        g = {"edges": [edge(3, 2, 10 * GBIT, 6 * GBIT), edge(2, 1, 1 * GBIT, 0.5 * GBIT)]}
        rec = P.path_state(g, [(3, 2), (2, 1)], 1.0)
        self.assertEqual(rec["path_left_bps"], 0.5 * GBIT)             # the 1 Gbit/s hop has the least left
        self.assertAlmostEqual(rec["path_util"], 0.6)                  # the 10 Gbit/s hop is the most used

    def test_the_direction_matters_and_a_quiet_path_reads_quiet(self):
        rec = P.path_state(graph(), [(1, 2), (2, 3)], 1.0)             # the other way: nearly idle
        self.assertAlmostEqual(rec["path_util"], 0.001); self.assertEqual(rec["path_left_bps"], 9.99 * GBIT)

    def test_usage_over_capacity_is_clamped_and_left_is_derived_when_missing(self):
        g = {"edges": [edge(3, 2, 10 * GBIT, 9 * GBIT, left=False), edge(2, 1, 10 * GBIT, 11 * GBIT, left=False)]}
        rec = P.path_state(g, [(3, 2), (2, 1)], 1.0)
        self.assertEqual(rec["path_util"], 1.0); self.assertEqual(rec["path_left_bps"], 0.0)
        self.assertEqual(rec["hops"][0]["left_bps"], 1 * GBIT)

    def test_a_hop_that_is_down(self):
        rec = P.path_state(graph(mid_up=False), [(3, 2), (2, 1)], 1.0)
        self.assertTrue(rec["ok"]); self.assertFalse(rec["path_up"]); self.assertFalse(rec["hops"][0]["up"])

    def test_what_is_not_a_usable_answer(self):
        for g, why in ((graph(), "no edge src_dpid 3 -> dst_dpid 9"), ({"nodes": []}, "no list of edges"), ([1, 2], "unreadable"),
                       ({"edges": [edge(3, 9, 0, 0)]}, "no capacity"), ({"edges": [{"src_dpid": 3, "dst_dpid": 9}]}, "unreadable"),
                       ({"edges": [dict(edge(3, 9, 1, 0), link_bandwidth_usage_bps="x")]}, "unreadable")):
            rec = P.path_state(g, [(3, 9)], 5.0)
            self.assertIs(rec["ok"], False, g); self.assertIn(why, rec["error"]); self.assertEqual(rec["t"], 5.0)
            self.assertNotIn("path_util", rec)

    def test_the_write_is_atomic(self):
        d = tempfile.mkdtemp(); out = os.path.join(d, "twin.json")
        P.write_atomic(out, {"t": 1.0, "ok": True, "path_util": 0.1})
        ino = os.stat(out).st_ino
        P.write_atomic(out, {"t": 2.0, "ok": True, "path_util": 0.9})
        self.assertEqual(os.listdir(d), ["twin.json"], "no temporary file left behind")
        self.assertEqual(load(out)["t"], 2.0)
        self.assertNotEqual(os.stat(out).st_ino, ino, "renamed over, not rewritten in place: a reader never sees half a record")
        src = slurp(POLLER)
        self.assertIn("os.replace(tmp, path)", src)

    def test_the_readers_staleness_rule(self):
        d = tempfile.mkdtemp(); out = os.path.join(d, "twin.json")
        self.assertIsNone(P.read_state(out, now=100.0))
        P.write_atomic(out, {"t": 100.0, "ok": True, "path_util": 0.2})
        self.assertEqual(P.read_state(out, now=102.9, stale_s=3.0)["path_util"], 0.2)
        self.assertIsNone(P.read_state(out, now=103.1, stale_s=3.0), "older than three periods = absent")
        self.assertIsNone(P.read_state(out, now=90.0, stale_s=3.0), "a record from the future is refused too")
        P.write_atomic(out, {"t": 100.0, "ok": False, "error": "x"})
        self.assertIsNone(P.read_state(out, now=100.0))
        spit(out, "{half")
        self.assertIsNone(P.read_state(out, now=100.0))

    def test_standard_library_only(self):
        src = slurp(POLLER)
        imports = sorted({l.split()[1].split(".")[0] for l in src.splitlines() if l.lstrip().startswith(("import ", "from "))})
        self.assertEqual([m for m in imports if m not in ("argparse", "json", "os", "signal", "sys", "time", "urllib", "http",
                                                          "tempfile", "threading")], [])


class ThePollerAgainstAnApi(unittest.TestCase):
    def test_a_good_answer_and_the_api_gone(self):
        api = FakeApi(graph())
        try:
            t0 = time.time()
            rec = P.poll_once(api.url, [(3, 2), (2, 1)], 2.0, period_s=1.0)
            self.assertTrue(rec["ok"]); self.assertAlmostEqual(rec["path_util"], 0.96); self.assertGreaterEqual(rec["t"], t0)
            self.assertIn("poll_ms", rec)
            miss = P.poll_once(api.url, [(7, 8)], 2.0)
            self.assertIs(miss["ok"], False)
        finally:
            api.close()
        gone = P.poll_once(api.url, [(3, 2)], 0.5)
        self.assertIs(gone["ok"], False); self.assertIn("API:", gone["error"]); self.assertGreater(gone["t"], 0)

    def test_not_json_and_too_slow(self):
        api = FakeApi(b"<html>busy</html>")
        try:
            rec = P.poll_once(api.url, [(3, 2)], 2.0)
            self.assertIs(rec["ok"], False); self.assertIn("API:", rec["error"])
            api.body = graph(); api.delay = 1.0
            t0 = time.monotonic()
            rec = P.poll_once(api.url, [(3, 2)], 0.2)
            self.assertIs(rec["ok"], False); self.assertLess(time.monotonic() - t0, 0.9, "the timeout bounds the call")
        finally:
            api.close()

    def test_once_writes_the_file_and_says_ok_or_not(self):
        d = tempfile.mkdtemp(); out = os.path.join(d, "twin.json")
        api = FakeApi(graph())
        try:
            self.assertEqual(P.main(["--api", api.url, "--path", "3-2,2-1", "--out", out, "--once"]), 0)
            rec = load(out); self.assertTrue(rec["ok"]); self.assertEqual(rec["path_left_bps"], 0.4 * GBIT)
        finally:
            api.close()
        self.assertEqual(P.main(["--api", api.url, "--path", "3-2,2-1", "--out", out, "--once", "--timeout", "0.3"]), 1)
        rec = load(out)
        self.assertIs(rec["ok"], False, "an ok record does not outlive the API: the next poll replaces it")

    def test_the_selftest_passes(self):
        r = subprocess.run([sys.executable, POLLER, "--selftest"], capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr[-500:]); self.assertIn("PASS", r.stdout)

    def test_bad_arguments_are_refused(self):
        for args in ([], ["--path", "3-2"], ["--out", "/tmp/x"], ["--path", "3", "--out", "/tmp/x"],
                     ["--path", "3-2", "--out", "/tmp/x", "--period", "0"]):
            r = subprocess.run([sys.executable, POLLER] + args, capture_output=True, text=True, timeout=60)
            self.assertEqual(r.returncode, 2, args)

    def test_the_loop_follows_the_api_and_ends_with_a_not_ok_record(self):
        d = tempfile.mkdtemp(); out = os.path.join(d, "twin.json"); log = os.path.join(d, "twin.jsonl")
        api = FakeApi(graph(mid_use=1 * GBIT))
        p = subprocess.Popen([sys.executable, POLLER, "--api", api.url, "--path", "3-2,2-1", "--out", out, "--period", "0.1",
                              "--log", log], stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        try:
            def wait_for(cond, what):
                end = time.time() + 20
                while time.time() < end:
                    try:
                        rec = load(out)
                        if cond(rec):
                            return rec
                    except (OSError, ValueError):
                        pass
                    time.sleep(0.02)
                self.fail("the state file never showed " + what)
            wait_for(lambda r: r.get("ok") and abs(r["path_util"] - 0.1) < 1e-6, "the quiet link")
            api.body = graph(mid_use=9.6 * GBIT)
            rec = wait_for(lambda r: r.get("ok") and r["path_util"] > 0.9, "the busy link")
            self.assertLess(time.time() - rec["t"], 3.0)
            api.close()
            wait_for(lambda r: r.get("ok") is False and "API" in r.get("error", ""), "the API's failure")
            p.send_signal(signal.SIGTERM)
            self.assertEqual(p.wait(timeout=20), 0)
            last = load(out)
            self.assertIs(last["ok"], False); self.assertIn("stopped", last["error"])
            self.assertEqual(os.listdir(d).count("twin.json"), 1); self.assertEqual(sorted(os.listdir(d)), ["twin.json", "twin.jsonl"])
            rows = [json.loads(l) for l in slurp(log).splitlines()]
            self.assertTrue(any(r.get("ok") for r in rows) and any(not r.get("ok") for r in rows))
        finally:
            if p.poll() is None:
                p.kill(); p.wait(10)
            p.stderr.close()
            with contextlib.suppress(Exception):
                api.close()


# ------------------------------------------------------------------------------------------------- the hook's pure pieces
def rec_ok(t, util, left=None, up=True):
    return {"t": t, "ok": True, "hops": [], "path_left_bps": (1.0 - util) * 10 * GBIT if left is None else left, "path_util": util,
            "path_up": up}


class TheHooksReader(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp(); self.f = os.path.join(self.d, "twin.json")

    def test_absent_in_every_way(self):
        c = {}
        self.assertIsNone(S.twin_read(self.f, c, 100.0, 3.0), "missing")
        P.write_atomic(self.f, {"t": 100.0, "ok": False, "error": "x"})
        self.assertIsNone(S.twin_read(self.f, c, 100.0, 3.0), "ok = false")
        P.write_atomic(self.f, rec_ok(100.0, 0.9))
        self.assertIsNone(S.twin_read(self.f, c, 103.5, 3.0), "stale")
        self.assertIsNone(S.twin_read(self.f, c, 90.0, 3.0), "from the future")
        for junk in ("{half", "[1, 2]", '{"ok": true}', '{"ok": true, "t": "x", "path_util": 0.1}', '{"ok": true, "t": 100.0}',
                     '{"ok": true, "t": 100.0, "path_util": NaN}', '{"ok": 1, "t": 100.0, "path_util": 0.9}', ""):
            spit(self.f, junk)
            self.assertIsNone(S.twin_read(self.f, {}, 100.0, 3.0), junk)
        self.assertIsNone(S.twin_read(self.d, {}, 100.0, 3.0), "a directory")

    def test_fresh_and_the_same_poller_rule(self):
        P.write_atomic(self.f, rec_ok(100.0, 0.9))
        for now in (100.0, 102.9, 103.1, 97.5, 90.0):
            mine = S.twin_read(self.f, {}, now, 3.0); theirs = P.read_state(self.f, now=now, stale_s=3.0)
            self.assertEqual(mine is None, theirs is None, now)
        self.assertEqual(S.twin_read(self.f, {}, 101.0, 3.0)["path_util"], 0.9)
        self.assertEqual(S.NET_TWIN_STALE_S, 3.0)

    def test_parsed_only_when_the_file_changed(self):
        P.write_atomic(self.f, rec_ok(100.0, 0.9))
        c = {}
        a = S.twin_read(self.f, c, 100.5, 3.0)
        real_open = S.open if hasattr(S, "open") else None
        S.open = lambda *a, **k: self.fail("the unchanged file was opened again")
        try:
            b = S.twin_read(self.f, c, 101.0, 3.0)
            self.assertIs(a, b)
            self.assertIsNone(S.twin_read(self.f, c, 104.0, 3.0), "the cached record still goes stale")
        finally:
            if real_open is None:
                del S.open
            else:
                S.open = real_open
        P.write_atomic(self.f, rec_ok(104.0, 0.1))
        self.assertEqual(S.twin_read(self.f, c, 104.0, 3.0)["path_util"], 0.1)
        os.remove(self.f)
        self.assertIsNone(S.twin_read(self.f, c, 104.0, 3.0)); self.assertIsNone(c["rec"])

    def test_busy(self):
        self.assertTrue(S.twin_busy(rec_ok(1, 0.5), 0.5)); self.assertFalse(S.twin_busy(rec_ok(1, 0.49), 0.5))
        self.assertTrue(S.twin_busy(rec_ok(1, 0.0, up=False), 0.5), "a path that is down is not a quiet path")
        self.assertEqual(S.NET_TWIN_UTIL, 0.5)

    def test_the_flags_hysteresis_is_the_links(self):
        st = {"prev": None, "quiet": False, "run": 0, "lat_ms": None, "util": None, "busy_since": None}
        for i in range(2):
            S.twin_step(st, rec_ok(100.0 + i, 0.1), util_at=0.5, n_quiet=3)
        self.assertFalse(st["quiet"], "starts busy; two quiet records are not enough")
        S.twin_step(st, rec_ok(102.0, 0.1), util_at=0.5, n_quiet=3)
        self.assertTrue(st["quiet"])
        r = S.twin_step(st, rec_ok(103.0, 0.96), util_at=0.5, n_quiet=3)
        self.assertEqual(r, (None, 0.96)); self.assertFalse(st["quiet"]); self.assertEqual(st["busy_since"], 103.0)   # busy at once
        S.twin_step(st, rec_ok(104.0, 0.1), util_at=0.5, n_quiet=3); S.twin_step(st, rec_ok(105.0, 0.1), util_at=0.5, n_quiet=3)
        self.assertFalse(st["quiet"])
        S.twin_step(st, rec_ok(106.0, 0.7), util_at=0.5, n_quiet=3)    # busy again: the quiet run starts over
        self.assertEqual(st["run"], 0); self.assertEqual(st["busy_since"], 103.0, "the spell began at 103, not at 106")
        for i in range(3):
            S.twin_step(st, rec_ok(107.0 + i, 0.2), util_at=0.5, n_quiet=3)
        self.assertTrue(st["quiet"]); self.assertEqual(st["util"], 0.2)

    def test_the_rate_is_the_smaller_one(self):
        now = 1000.0
        stale = {"r_s_bps": 600e6, "s_ts": now - 120.0, "wait_s_s": 0.05}
        got, moved = S.twin_rate(stale, 0.4 * GBIT, 2, now, 60.0)      # 0.4 Gbit/s left / 8 / 2 workers = 25 MB/s a worker
        self.assertTrue(moved); self.assertEqual(got["r_s_bps"], 25e6); self.assertEqual(got["wait_s_s"], 0.05)
        self.assertEqual(stale["r_s_bps"], 600e6, "a copy: the caller's record is not edited")
        got, moved = S.twin_rate(stale, 20 * GBIT, 2, now, 60.0)       # the path has more left than we ever measured: our own rate
        self.assertFalse(moved); self.assertEqual(got["r_s_bps"], 600e6)
        fresh = {"r_s_bps": 600e6, "s_ts": now - 5.0}
        self.assertEqual(S.twin_rate(fresh, 0.4 * GBIT, 2, now, 60.0), (fresh, False), "a fresh sample of our own stands")
        got, moved = S.twin_rate({"r_s_bps": 0, "s_ts": None}, 0.4 * GBIT, 2, now, 60.0)
        self.assertTrue(moved); self.assertEqual(got["r_s_bps"], 25e6, "no rate of our own: the path's")
        self.assertEqual(S.twin_rate(stale, 0, 2, now, 60.0)[0]["r_s_bps"], 1.0, "nothing left: priced out, never a zero rate")
        self.assertEqual(S.twin_rate(stale, None, 2, now, 60.0), (stale, False), "no left bandwidth in the record: nothing moves")
        self.assertEqual(S.twin_rate(stale, 0.8 * GBIT, 4, now, 60.0)[0]["r_s_bps"], 25e6)

    def test_off_by_default(self):
        self.assertEqual(S.NET_TWIN, ""); self.assertFalse(S.NET_TWIN_ON); self.assertEqual(S.NET_TWIN_MODE, "flag")
        self.assertEqual([k for k in S.stats if "twin" in k], [], "no counter joins the stats line without the switch")


# ------------------------------------------------------------------------------------------ the sampler and the decision
class Live(unittest.TestCase):
    """The module's state saved and restored around each test; the flag's sampler thread never started (started = True)."""
    NAMES = ("DIR", "KEY", "STALE_S", "CPU_EVERY_RANK", "CPU_BEYOND_GPU", "DEVQ", "DEVQ_DEV", "DEVQ_NOPROBE", "DEVQ_ONSET", "NET_TWIN",
             "NET_TWIN_ON", "NET_TWIN_MODE", "NET_DEV", "NET_TIER", "_gate_wait_s", "_pf_note", "net_bytes", "PROBE_S")
    DICTS = ("_rates", "_rates_ts", "_lookups", "_split_names", "_devq", "_devq_held", "_p", "_stash", "stats", "_twin")

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.saved = {n: getattr(S, n) for n in self.NAMES}; self.saved_d = {n: dict(getattr(S, n)) for n in self.DICTS}
        self.addCleanup(self.restore)
        self.f = os.path.join(self.tmp.name, "twin.json")
        S.DIR, S.KEY, S.STALE_S = self.tmp.name, "t280", 60.0
        S._split_names.update({"t": None, "names": None}); S._lookups.clear()
        S._rates.update({"C": 20e9, "S": 600e6, "bytes_per_chunk": 18.4e6}); S._rates_ts["S"] = time.time()
        S._gate_wait_s = lambda: 0.0; S._pf_note = None; S._p["ema_us"] = 308.0; S.PROBE_S = 0
        S.NET_TIER, S.NET_DEV, S.DEVQ, S.DEVQ_DEV = True, "kvnet0", True, "net:kvnet0"
        S.DEVQ_NOPROBE = False; S.DEVQ_ONSET = False; S.CPU_EVERY_RANK = False; S.CPU_BEYOND_GPU = False
        S._devq.update({"prev": None, "quiet": False, "run": 0, "lat_ms": None, "util": None, "started": True, "last_log": time.time(),
                        "busy_since": None})
        S._twin.update({"key": None, "rec": None, "t": None})
        self.counters = [0, 0]
        S.net_bytes = lambda iface, root=None: tuple(self.counters)
        self.twin(True)

    def restore(self):
        for n, v in self.saved.items():
            setattr(S, n, v)
        for n, v in self.saved_d.items():
            d = getattr(S, n); d.clear(); d.update(v)

    def twin(self, on, mode="flag"):
        S.NET_TWIN, S.NET_TWIN_ON, S.NET_TWIN_MODE = (self.f if on else ""), on, mode
        for k in ("reads", "busy", "stale", "priced", "errors"):
            if on:
                S.stats["sched_net_twin_" + k] = 0
            else:
                S.stats.pop("sched_net_twin_" + k, None)

    def write(self, t, util, **k):
        P.write_atomic(self.f, rec_ok(t, util, **k))

    def sample(self, now, link_util=0.0):
        """One window of the sampler at `now`; the interface carried link_util of 10 Gbit/s since the last one."""
        self.counters[0] += int(link_util * 10e9 / 8)                 # windows here are one second apart
        with contextlib.redirect_stdout(io.StringIO()) as out:
            S._devq_sample_once(now)
        return [l for l in out.getvalue().splitlines() if l.startswith("RLKV-DEVQ")]

    def two_ranks(self, lid, r0, r1):
        S._lookups[lid] = list(r0) + [time.time()]; S.publish("0")
        S._lookups[lid] = list(r1) + [time.time()]; S.publish("1")

    def decide(self, lid, hits=3328):
        S._stash["adapter"] = types.SimpleNamespace(config=types.SimpleNamespace(min_retrieve_tokens=0))
        S._stash["num_computed"] = 0; S._stash["arrival"] = None
        client = types.SimpleNamespace(reqs_status={}, lookup=lambda token_ids, lookup_id, request_configs=None: hits)
        with contextlib.redirect_stdout(io.StringIO()) as out:
            S._decide_at_lookup(client, client.lookup, list(range(hits + 107)), lid)
        return [l for l in out.getvalue().splitlines() if l.startswith("RLKV-DEC ")][0]


class TheSampler(Live):
    def test_the_flag_follows_the_file_one_step_a_new_record(self):
        t = 5000.0
        self.write(t, 0.96); lines = self.sample(t + 0.1)
        self.assertFalse(S._devq["quiet"]); self.assertEqual(S.stats["sched_net_twin_reads"], 1); self.assertEqual(S.stats["sched_net_twin_busy"], 1)
        self.assertEqual(lines, [], "busy from the start: no change, no line inside the log period")
        for i in (1, 2):
            self.write(t + i, 0.05); self.sample(t + i + 0.1)
        self.assertFalse(S._devq["quiet"], "two quiet records are not enough")
        for j in range(3):                                            # the same record read again and again is ONE reading
            self.sample(t + 2.2 + 0.1 * j)
        self.assertFalse(S._devq["quiet"]); self.assertEqual(S.stats["sched_net_twin_reads"], 3)
        self.write(t + 3, 0.05); lines = self.sample(t + 3.1)
        self.assertTrue(S._devq["quiet"])
        self.assertEqual(lines, ["RLKV-DEVQ dev=net:kvnet0 lat_ms=- util=0.05 quiet=1 src=twin"])
        self.write(t + 4, 0.96); lines = self.sample(t + 4.1, link_util=0.0)     # the middle link fills; our interface stays idle
        self.assertFalse(S._devq["quiet"], "busy at once")
        self.assertEqual(lines, ["RLKV-DEVQ dev=net:kvnet0 lat_ms=- util=0.96 quiet=0 src=twin"])
        self.assertEqual(S._devq["busy_since"], t + 4)
        self.assertEqual((S.stats["sched_net_twin_reads"], S.stats["sched_net_twin_busy"], S.stats["sched_net_twin_stale"]), (5, 2, 0))
        self.assertEqual(S.stats["sched_devq_transitions"] - self.saved_d["stats"]["sched_devq_transitions"], 2)
        self.assertEqual(S.stats["sched_net_twin_errors"], 0)

    def test_the_path_down_reads_busy(self):
        t = 5000.0
        for i in range(3):
            self.write(t + i, 0.0); self.sample(t + i + 0.1)
        self.assertTrue(S._devq["quiet"])
        self.write(t + 3, 0.0, up=False); self.sample(t + 3.1)
        self.assertFalse(S._devq["quiet"])

    def test_an_absent_file_falls_back_to_the_counters_and_is_counted(self):
        t = 5000.0
        for i in range(3):                                            # no file at all: stage 1's flag, from the interface
            self.sample(t + i, link_util=0.1)
        self.assertEqual(S.stats["sched_net_twin_stale"], 3); self.assertEqual(S.stats["sched_net_twin_reads"], 0)
        self.sample(t + 3, link_util=0.1)
        self.assertTrue(S._devq["quiet"], "three quiet windows of the counters (the first sample opens the window)")
        lines = self.sample(t + 4, link_util=0.8)
        self.assertFalse(S._devq["quiet"]); self.assertEqual(lines, ["RLKV-DEVQ dev=net:kvnet0 lat_ms=- util=0.80 quiet=0"])
        self.assertEqual(S.stats["sched_net_twin_stale"], 5)

    def test_not_ok_and_stale_fall_back_too_and_the_twin_takes_over_again(self):
        t = 5000.0
        for i in range(3):
            self.write(t + i, 0.05); self.sample(t + i + 0.1, link_util=0.1)
        self.assertTrue(S._devq["quiet"]); self.assertEqual(S.stats["sched_net_twin_stale"], 0)
        P.write_atomic(self.f, {"t": t + 3, "ok": False, "error": "API: timeout"})
        lines = self.sample(t + 3.1, link_util=0.8)                   # the counters' window was kept current under the twin
        self.assertEqual(S.stats["sched_net_twin_stale"], 1)
        self.assertFalse(S._devq["quiet"], "the fallback's first window already reads the interface")
        self.assertEqual(lines, ["RLKV-DEVQ dev=net:kvnet0 lat_ms=- util=0.80 quiet=0"])
        self.write(t + 4, 0.05)                                       # an ok record again ...
        self.sample(t + 4.1, link_util=0.8)
        self.assertEqual(S.stats["sched_net_twin_stale"], 1); self.assertEqual(S.stats["sched_net_twin_reads"], 4)
        self.sample(t + 9.0, link_util=0.1)                           # ... that the poller never replaced: stale after 3 s
        self.assertEqual(S.stats["sched_net_twin_stale"], 2)
        self.assertEqual(S.stats["sched_net_twin_reads"], 4, "a stale record is not a reading")

    def test_a_dead_twin_cannot_freeze_the_flag(self):
        t = 5000.0
        self.write(t, 0.96); self.sample(t + 0.1)
        self.assertFalse(S._devq["quiet"])
        for i in range(1, 6):                                         # the poller died with a busy record on disk
            self.sample(t + 3.5 + i, link_util=0.01)
        self.assertTrue(S._devq["quiet"], "the counters clear the flag once the record is stale")

    def test_nothing_raises_out_of_the_reader(self):
        real = S.twin_read
        S.twin_read = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("boom"))
        try:
            self.assertIsNone(S._twin_apply(5000.0))
            self.sample(5000.0, link_util=0.1); self.sample(5001.0, link_util=0.1)
        finally:
            S.twin_read = real
        self.assertEqual(S.stats["sched_net_twin_errors"], 3); self.assertEqual(S.stats["sched_net_twin_stale"], 2)
        self.assertEqual(S._devq["util"], 0.1, "the counters stepped the flag")

    def test_switch_off_the_file_is_never_touched(self):
        self.write(5000.0, 0.96)
        self.twin(False); S.NET_TWIN = self.f                         # even with the path set, not ON = not read
        real = (S.twin_read, S._twin_apply)
        S.twin_read = S._twin_apply = lambda *a, **k: self.fail("the twin was read with the switch off")
        try:
            for i in range(4):
                self.sample(5000.0 + i, link_util=0.1)
            self.assertTrue(S._devq["quiet"])
            lines = self.sample(5004.0, link_util=0.8)
        finally:
            S.twin_read, S._twin_apply = real
        self.assertEqual(lines, ["RLKV-DEVQ dev=net:kvnet0 lat_ms=- util=0.80 quiet=0"])
        self.assertEqual([k for k in S.stats if "twin" in k], [])


class TheDecision(Live):
    def line(self, lid):
        self.two_ranks(lid, (3328, 0, 13), (3328, 0, 13))
        return self.decide(lid)

    def test_switch_off_the_line_and_the_stats_are_as_before(self):
        self.twin(False)
        self.write(time.time(), 0.96)
        before = dict(S.stats)
        line = self.line("rlkv000001")
        self.assertRegex(line, r"^RLKV-DEC req=rlkv000001 L=3435 gpu=0 hits=3328 hC=0 hS=13 p_us=308 rC_mbps=20000 rS_mbps=600 "
                               r"waitS_ms=0 cut=\d+ class=\w+ tie=\d t_load_ms=\d+ t_rec_ms=\d+ rtt_us=\d+ rule_us=\d+ devq=0 admit_ms=-1$")
        self.assertNotIn("twin", line)
        self.assertEqual(sorted(S.stats), sorted(before)); self.assertEqual([k for k in S.stats if "twin" in k], [])
        self.assertNotIn("twin", S.stats_line())

    def test_flag_mode_marks_the_line_and_moves_no_price(self):
        self.twin(False); off = self.line("rlkv000002")
        self.twin(True)
        self.write(time.time(), 0.96, left=0.4 * GBIT)
        S._rates_ts["S"] = time.time() - 120.0                        # our own sample is old: mode flag must still not price
        on = self.line("rlkv000003")
        self.assertIn(" devq=0 twin=1 admit_ms=", on)
        self.assertIn(" rS_mbps=600 ", on); self.assertEqual(S.stats["sched_net_twin_priced"], 0)
        strip = lambda l: " ".join(w for w in l.split() if not w.startswith(("req=", "rtt_us=", "rule_us=", "twin=")))  # noqa: E731
        self.assertEqual(strip(on), strip(off), "the same decision and prices; only the mark is new")
        self.assertEqual(S.stats["sched_net_twin_reads"], 1, "the decision read the new record into the flag itself")

    def test_the_mark_follows_the_record(self):
        for i in range(3):                                            # three quiet records, each seen by a decision
            self.write(time.time() - 0.3 + 0.1 * i, 0.05)
            line = self.line("rlkv00001%d" % i)
        self.assertIn(" devq=1 twin=0 ", line, "quiet after three quiet records; the quiet link's price applies")
        self.write(time.time(), 0.96)
        self.assertIn(" devq=0 twin=1 ", self.line("rlkv000020"), "busy at once, at the very decision that reads the record")
        os.remove(self.f)
        self.assertIn(" devq=0 twin=- ", self.line("rlkv000021"), "absent: the flag holds until the counters' next window")
        P.write_atomic(self.f, {"t": time.time(), "ok": False, "error": "x"})
        self.assertIn(" twin=- ", self.line("rlkv000022"))
        self.write(time.time() - 10.0, 0.96)
        self.assertIn(" twin=- ", self.line("rlkv000023"))
        self.assertEqual(S.stats["sched_net_twin_errors"], 0)

    def test_rate_mode_prices_at_the_smaller_rate_only_without_a_fresh_sample(self):
        self.twin(True, mode="rate")
        self.write(time.time(), 0.96, left=0.4 * GBIT)                # 0.4 Gbit/s left / 8 / 2 rank files = 25 MB/s a worker
        line = self.line("rlkv000030")                                # our own sample is fresh (setUp): it stands
        self.assertIn(" rS_mbps=600 ", line); self.assertIn(" twin=1 ", line); self.assertEqual(S.stats["sched_net_twin_priced"], 0)
        S._rates_ts["S"] = time.time() - 120.0
        line = self.line("rlkv000031")
        self.assertIn(" rS_mbps=25 ", line); self.assertIn(" devq=0 twin=1 ", line); self.assertEqual(S.stats["sched_net_twin_priced"], 1)
        self.assertIn("class=recompute", line, "13 chunks at 25 MB/s a worker cost more than recomputing 3,328 tokens")
        self.write(time.time(), 0.96, left=20 * GBIT)                 # more left than we measured: our own held rate
        self.assertIn(" rS_mbps=600 ", self.line("rlkv000032")); self.assertEqual(S.stats["sched_net_twin_priced"], 1)
        for i in range(3):                                            # the twin reads quiet: mode rate adds nothing
            self.write(time.time() - 0.3 + 0.1 * i, 0.05, left=0.1 * GBIT)
            line = self.line("rlkv00004%d" % i)
        self.assertIn(" twin=0 ", line); self.assertNotIn(" rS_mbps=6 ", line); self.assertEqual(S.stats["sched_net_twin_priced"], 1)

    def test_the_workers_are_the_ranks_on_the_side_channel(self):
        self.assertEqual(S.twin_workers(time.time()), S.NET_TWIN_WORKERS_DEFAULT); self.assertEqual(S.NET_TWIN_WORKERS_DEFAULT, 2)
        S.publish("0")
        self.assertEqual(S.twin_workers(time.time()), 1)
        S.publish("1"); S.publish("2"); S.publish("3")
        self.assertEqual(S.twin_workers(time.time()), 4)

    def test_a_broken_reader_leaves_a_decision(self):
        real = S.twin_busy
        self.write(time.time(), 0.96)
        S._twin_apply()                                               # read while the reader works
        S.twin_busy = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("boom"))
        try:
            line = self.line("rlkv000050")
        finally:
            S.twin_busy = real
        self.assertIn(" twin=- ", line); self.assertRegex(line, r"class=\w+"); self.assertGreaterEqual(S.stats["sched_net_twin_errors"], 1)


# ---------------------------------------------------------------------------------- the install, the stamp, the effect gate
INSTALL = r'''
import json, os, sys, logging
logging.disable(logging.CRITICAL)
import rlkv_sched_rule as S
ok = S.install_sched_rule()
print(S.stats_line())
print(json.dumps({"installed": ok, "on": S.NET_TWIN_ON, "mode": S.NET_TWIN_MODE, "twin_keys": sorted(k for k in S.stats if "twin" in k),
                  "devq_dev": S.DEVQ_DEV, "keys": list(S.stats)}))
'''


def _run_lm(code, env):
    e = {k: v for k, v in os.environ.items() if not k.startswith("RLKV_")}
    e.update(env); e.pop("PYTHONPATH", None); e["CUDA_VISIBLE_DEVICES"] = ""
    e.setdefault("RLKV_SCHED_DIR", tempfile.mkdtemp())
    code = "import sys; sys.path.insert(0, %r)\n" % HOOK + code
    return subprocess.run([LM, "-c", code], capture_output=True, text=True, timeout=240, cwd=REPO, env=e)


@unittest.skipUnless(HAVE_LM, "needs .venv_lmcache")
class TheInstall(unittest.TestCase):
    NET = {"RLKV_SCHED_RULE": "1", "RLKV_SCHED_KEY": "t", "RLKV_SCHED_STATS_PERIOD_S": "0", "RLKV_SCHED_NET_TIER": "1",
           "RLKV_SCHED_NET_DEV": "kvnet0", "RLKV_SCHED_DEVQ": "1"}

    def run_it(self, env):
        r = _run_lm(INSTALL, env)
        self.assertEqual(r.returncode, 0, r.stderr[-800:])
        return json.loads(r.stdout.strip().split("\n")[-1]), r.stdout + r.stderr

    def test_unset_the_network_arm_is_exactly_stage_ones(self):
        d, text = self.run_it(dict(self.NET))
        self.assertFalse(d["on"]); self.assertEqual(d["twin_keys"], []); self.assertNotIn("NET TWIN", text)
        self.assertNotIn("twin", [l for l in text.splitlines() if l.startswith("RLKV-SCHED ")][0])
        d2, _ = self.run_it(dict(self.NET, RLKV_SCHED_NET_TWIN="/dev/shm/x.json"))
        self.assertEqual([k for k in d2["keys"] if "twin" not in k], d["keys"], "the counters before it keep their order")

    def test_set_it_announces_itself(self):
        d, text = self.run_it(dict(self.NET, RLKV_SCHED_NET_TWIN="/dev/shm/rlkv_twin_t.json"))
        self.assertTrue(d["on"]); self.assertEqual(d["mode"], "flag"); self.assertEqual(d["devq_dev"], "net:kvnet0")
        self.assertIn("RLKV: SCHED NET TWIN ACTIVE mode=flag file=/dev/shm/rlkv_twin_t.json", text)
        self.assertEqual(d["twin_keys"], ["sched_net_twin_busy", "sched_net_twin_errors", "sched_net_twin_priced", "sched_net_twin_reads",
                                          "sched_net_twin_stale"])
        d, text = self.run_it(dict(self.NET, RLKV_SCHED_NET_TWIN="/dev/shm/x.json", RLKV_SCHED_NET_TWIN_MODE="rate"))
        self.assertIn("RLKV: SCHED NET TWIN ACTIVE mode=rate file=/dev/shm/x.json", text); self.assertIn("path_left_bps / 8", text)

    def test_set_without_what_it_needs_it_says_not_active(self):
        for env in ({k: v for k, v in self.NET.items() if k != "RLKV_SCHED_NET_DEV"}, {k: v for k, v in self.NET.items() if k != "RLKV_SCHED_DEVQ"},
                    {k: v for k, v in self.NET.items() if k != "RLKV_SCHED_NET_TIER"}, dict(self.NET, RLKV_SCHED_NET_TWIN_MODE="price")):
            d, text = self.run_it(dict(env, RLKV_SCHED_NET_TWIN="/dev/shm/x.json"))
            self.assertFalse(d["on"], env); self.assertIn("SCHED NET TWIN NOT ACTIVE", text); self.assertNotIn("SCHED NET TWIN ACTIVE", text)


class TheStampAndTheDocs(unittest.TestCase):
    VARS = ("RLKV_SCHED_NET_TWIN", "RLKV_SCHED_NET_TWIN_STALE_S", "RLKV_SCHED_NET_TWIN_UTIL", "RLKV_SCHED_NET_TWIN_MODE")

    def test_every_variable_is_stamped_and_documented(self):
        prov = slurp(os.path.join(REPO, "tools", "run", "provenance.py"))
        conf = slurp(os.path.join(REPO, "config", "README.md"))
        hook = slurp(os.path.join(HOOK, "rlkv_sched_rule.py"))
        for v in self.VARS:
            self.assertIn('"%s"' % v, prov, v); self.assertIn('os.environ.get("%s"' % v, hook, v)
        self.assertIn("`RLKV_SCHED_NET_TWIN=<state file>`", conf)
        for tail in ("_MODE", "_UTIL", "_STALE_S"):
            self.assertIn("RLKV_SCHED_NET_TWIN" + tail, conf)
        names = slurp(os.path.join(REPO, "docs", "NAMES.md"))
        self.assertIn("| `experiments/network_tier/twin_poller.py` | T280 |", names)
        self.assertIn("| `tests/test_network_twin_rule.py` | T280 |", names)

    def test_the_decision_path_never_calls_the_api(self):
        hook = slurp(os.path.join(HOOK, "rlkv_sched_rule.py"))
        self.assertNotIn("urllib", hook); self.assertNotIn("get_graph_data", hook.split('"""', 2)[2])


class TheEffectGate(unittest.TestCase):
    BASE = ("RLKV: TERM TIMERS ACTIVE\nRLKV: SCHED RULE ACTIVE -- x\nRLKV: LMCACHE MEASURE MODE ACTIVE (x)\n"
            "{'local_disk': None, 'remote_url': 'lm://10.77.0.2:65432'}\n"
            "RLKV: SCHED NET TIER ACTIVE -- the remote backend (RemoteBackend) is priced in the disk slot ... busy flag "
            "/sys/class/net/kvnet0 (util >= 0.50 of 10 Gbit/s busy at once, 3 quiet windows to clear) (T279)\n"
            "RLKV: LMCACHE GATE NET TIER ACTIVE -- the remote backend's reads are timed (x) (T279)\n")
    TWIN = "RLKV: SCHED NET TWIN ACTIVE mode=flag file=/dev/shm/rlkv_twin_x.json -- the link's busy flag is read from the twin's state file (T280)\n"
    SHUT = "(APIServer pid=1) INFO [launcher.py:112] [shutdown] API server: shutdown triggered\n"
    DEVQ = "RLKV-DEVQ dev=net:kvnet0 lat_ms=- util=0.96 quiet=0 src=twin\n"

    def judge(self, text, n=300):
        _, lines = effect_gate.judge("lm_nt1vt_s16b4", text, n, lmcache=True)
        return lines

    def stats(self, reads, stale, busy=0, errors=0, twin=True):
        s = "RLKV-SCHED sched_decisions=300 sched_net_remote_chunks=40 sched_net_reads=40 sched_net_bytes=671088640"
        if twin:
            s += f" sched_net_twin_reads={reads} sched_net_twin_busy={busy} sched_net_twin_stale={stale} sched_net_twin_priced=0 sched_net_twin_errors={errors}"
        return s + "\n(Worker_TP0 pid=1) RLKV-LMCACHE gate stats: gate_calls=1 net_reads=40\n"

    def twin_lines(self, lines):
        return [l for l in lines if "twin" in l]

    def test_a_working_twin_arm_passes(self):
        lines = self.judge(self.BASE + self.TWIN + self.stats(280, 4, busy=120) + self.DEVQ)
        tl = self.twin_lines(lines)
        self.assertEqual(len([l for l in tl if l.strip().startswith("PASS")]), 2, tl)
        self.assertFalse(any(l.strip().startswith("FAIL") for l in tl), tl)
        self.assertTrue(any("280 record(s), 120 busy" in l for l in tl), tl)
        self.assertTrue(any("link's busy flag is sampled" in l and l.strip().startswith("PASS") for l in lines), "the twin's line counts as the sampler's")

    def test_never_read_is_a_note_running_and_a_fail_at_the_end(self):
        running = self.twin_lines(self.judge(self.BASE + self.TWIN + self.stats(0, 250)))
        self.assertTrue(any(l.strip().startswith("NOTE") and "state file is read" in l for l in running), running)
        self.assertFalse(any(l.strip().startswith("FAIL") for l in running), running)
        ended = self.twin_lines(self.judge(self.BASE + self.TWIN + self.stats(0, 250) + self.SHUT, n=2000))
        self.assertTrue(any(l.strip().startswith("FAIL") and "state file is read" in l for l in ended), ended)

    def test_mostly_fallbacks_is_a_note_running_and_a_fail_at_the_end(self):
        running = self.twin_lines(self.judge(self.BASE + self.TWIN + self.stats(40, 250)))
        self.assertTrue(any(l.strip().startswith("NOTE") and "are a minority" in l for l in running), running)
        ended = self.twin_lines(self.judge(self.BASE + self.TWIN + self.stats(40, 250) + self.SHUT, n=2000))
        self.assertTrue(any(l.strip().startswith("FAIL") and "are a minority" in l for l in ended), ended)
        self.assertTrue(any(l.strip().startswith("PASS") and "state file is read" in l for l in ended), ended)

    def test_errors_and_the_rate_mode_are_noted(self):
        tl = self.twin_lines(self.judge(self.BASE + self.TWIN.replace("mode=flag", "mode=rate") + self.stats(280, 4, errors=2)))
        self.assertTrue(any(l.strip().startswith("NOTE") and "2 error(s)" in l for l in tl), tl)
        self.assertTrue(any("twin mode rate" in l for l in tl), tl)

    def test_keyed_on_the_banner(self):
        self.assertEqual(self.twin_lines(self.judge(self.BASE + self.stats(0, 0, twin=False))), [])
        with_ = self.judge(self.BASE + self.stats(0, 0, twin=False) + "RLKV-DEVQ dev=net:kvnet0 lat_ms=- util=0.10 quiet=1\n")
        self.assertFalse(any("twin" in l for l in with_))
        self.assertEqual(self.twin_lines(self.judge(self.BASE + "RLKV: SCHED NET TWIN NOT ACTIVE -- x\n" + self.stats(0, 0, twin=False))), [])


if __name__ == "__main__":
    unittest.main()
