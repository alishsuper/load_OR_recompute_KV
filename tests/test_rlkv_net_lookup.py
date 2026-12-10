"""T284 (12-10), the hook and the server: the lookup on the remote tier in one round trip -- lmcache_hook/rlkv_net_lookup.py, its
wiring in lmcache_hook/rlkv_prefetch.py, and the batched existence query of experiments/network_tier/kv_server.py.

Pinned here, and why:
  * INERT WHEN UNSET: without the three switches the stats line has the keys of every arm before, in their order (the same
    fingerprint the remote preload's test pins), no banner names the lookup, and RemoteBackend.batched_contains is not wrapped;
    each switch adds only its own counters, after every older one;
  * THE SERVER'S QUERY (a real server on localhost, the memory store and the disk store): EXISTS answers which keys are stored, in
    the order asked; it moves no EXIST counter and no LRU position; its connection takes more queries; a line that is not a list
    of key strings is refused and the connection lives; CLEAR / STATS / PING are answered as before, and STATS carries the
    query's counters only once one was served; kv_server_ctl.py `exists` tells a server with the query from one without;
  * THE SAME ANSWER (LMCache 0.5.4's real LMCacheEngine.lookup, StorageManager and RemoteBackend against that server): for a
    prefix fully present, partly present (LMCache stops at the first miss, also when later keys exist), absent, and behind a CPU
    part, the batched lookup returns the hit LMCache's own per-key path returns and pins the same keys under the same backend --
    with ONE exchange where the per-key path sends one EXIST a key;
  * THE FALLBACK: a dead control port, a server without the query, a reply that does not fit the question and a timeout each
    close the connection and are answered by LMCache's own path, counted; the batched path then rests RETRY_S (a lookup in that
    time is a fallback without another try) and is tried again after it;
  * WHICH LOOKUP: the arrival lookup (its id starts rlkvpf:) under RLKV_PREFETCH_NET_BATCH_LOOKUP, the admission-time lookup under
    RLKV_SCHED_NET_BATCH_LOOKUP, each alone; a contains outside a lookup is never batched;
  * THE SKIP: no arrival lookup only when the path reads busy AND the wait, one chunk's bytes and the busy rate are all known AND
    one chunk does not fit FIT_FRAC of the wait; quiet, an unreadable flag or anything unknown sends the lookup as before; the
    twin's rate is the fresh record's left bandwidth over the workers, the self flag's its last slow sample held, else F x the
    quiet rate; the chunk's size comes from the rule's side channel; a skipped request is not counted as sent.
Nothing here starts an engine or touches a GPU; the servers run on localhost with temporary directories."""
import json
import os
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HOOK = os.path.join(REPO, "lmcache_hook")
sys.path.insert(0, HOOK); sys.path.insert(0, os.path.join(REPO, "tests")); sys.path.insert(0, os.path.join(REPO, "tools"))
import _paths  # noqa: E402,F401
import test_rlkv_prefetch as T  # noqa: E402
import test_network_preload_hook as TN  # noqa: E402
import test_network_tier_kv_server as KV  # noqa: E402
import rlkv_net_lookup as NL  # noqa: E402

P, S = T.P, T.S
LM, HAVE_LM = T.LM, T.HAVE_LM
ENV = {k: v for k, v in os.environ.items() if not k.startswith(("GIT_", "RLKV_"))}
BL_KEYS = tuple("pf_net_bl_" + k for k in NL.BATCH_KEYS)
ABL_KEYS = tuple("pf_net_abl_" + k for k in NL.BATCH_KEYS)
BASE = {"RLKV_PREFETCH_AT_ARRIVAL": "1", "RLKV_SCHED_NET_TIER": "1", "RLKV_PREFETCH_NET": "1"}


# ============================================================================================ inert when unset
class InertWhenUnset(unittest.TestCase):
    FP = ("import hashlib, json, rlkv_prefetch as P\nprint(json.dumps([len(P.stats), hashlib.md5(','.join(P.stats).encode()).hexdigest(), "
          "[k for k in P.stats if k.startswith(('pf_net_bl_', 'pf_net_abl_', 'pf_net_lskip'))], P.NET_BATCH_ON, P.NET_SCHED_BATCH_ON, P.NET_LSKIP, P.NET_BL]))")

    def run_py(self, env, code):
        e = dict(ENV); e.update(env)
        r = subprocess.run([sys.executable, "-c", "import sys; sys.path.insert(0, %r)\n" % HOOK + code], capture_output=True, text=True, env=e, timeout=120)
        self.assertEqual(r.returncode, 0, r.stderr[-800:])
        return json.loads(r.stdout)

    def test_unset_the_stats_line_is_the_one_of_every_arm_before(self):
        for env in ({}, {"RLKV_PREFETCH_AT_ARRIVAL": "1", "RLKV_SCHED_RULE": "1"}):
            n, md5, keys, a, b, c, d = self.run_py(env, self.FP)
            self.assertEqual((n, md5), TN.KEYS_BEFORE, env); self.assertEqual((keys, a, b, c, d), ([], False, False, False, False))
        n, md5, keys, a, b, c, d = self.run_py(BASE, self.FP)                    # the remote preload alone: its keys, none of ours
        self.assertEqual(n, TN.KEYS_BEFORE[0] + len(TN.NET_KEYS)); self.assertEqual((keys, a, b, c, d), ([], False, False, False, False))

    def test_this_process_imported_it_unset(self):
        self.assertFalse(NL.BATCH or NL.SCHED_BATCH or NL.SKIP)
        self.assertFalse(P.NET_BL or P.NET_LSKIP)
        self.assertEqual([k for k in P.stats if k.startswith(("pf_net_bl_", "pf_net_abl_", "pf_net_lskip"))], [])

    def test_each_switch_adds_only_its_own_counters_after_every_older_one(self):
        n0 = TN.KEYS_BEFORE[0] + len(TN.NET_KEYS)
        n, _, keys, a, b, c, d = self.run_py(dict(BASE, RLKV_PREFETCH_NET_BATCH_LOOKUP="1"), self.FP)
        self.assertEqual((tuple(keys), n, a, b, c, d), (BL_KEYS, n0 + len(BL_KEYS), True, False, False, True))
        n, _, keys, a, b, c, d = self.run_py(dict(BASE, RLKV_SCHED_NET_BATCH_LOOKUP="1"), self.FP)
        self.assertEqual((tuple(keys), n, a, b, c, d), (ABL_KEYS, n0 + len(ABL_KEYS), False, True, False, True))
        n, _, keys, a, b, c, d = self.run_py(dict(BASE, RLKV_PREFETCH_NET_LOOKUP_SKIP="1"), self.FP)
        self.assertEqual((tuple(keys), n, a, b, c, d), (NL.SKIP_KEYS, n0 + len(NL.SKIP_KEYS), False, False, True, False))
        n, _, keys, a, b, c, d = self.run_py(dict(BASE, RLKV_PREFETCH_NET_BATCH_LOOKUP="1", RLKV_SCHED_NET_BATCH_LOOKUP="1",
                                                  RLKV_PREFETCH_NET_LOOKUP_SKIP="1"), self.FP)
        self.assertEqual(tuple(keys), BL_KEYS + ABL_KEYS + NL.SKIP_KEYS)
        code = "import rlkv_prefetch as P\nimport json; print(json.dumps([list(P.stats)[-%d:], P.stats['pf_net_bl_on'], P.NET_BATCH_ON]))" % len(BL_KEYS)
        last, on, act = self.run_py({"RLKV_PREFETCH_AT_ARRIVAL": "1", "RLKV_PREFETCH_NET_BATCH_LOOKUP": "1"}, code)
        self.assertEqual((tuple(last), on, act), (BL_KEYS, 0, False), "set without the remote preload: counted as not on, never active")

    def test_every_variable_is_named_in_the_module_the_docs_and_the_stamp(self):
        with open(os.path.join(HOOK, "rlkv_net_lookup.py")) as fh:
            src = fh.read()
        with open(os.path.join(HOOK, "README.md")) as fh:
            doc = fh.read()
        with open(os.path.join(REPO, "tools", "run", "provenance.py")) as fh:
            prov = fh.read()
        for v in ("RLKV_PREFETCH_NET_BATCH_LOOKUP", "RLKV_SCHED_NET_BATCH_LOOKUP", "RLKV_PREFETCH_NET_LOOKUP_SKIP",
                  "RLKV_PREFETCH_NET_BATCH_TIMEOUT_MS", "RLKV_PREFETCH_NET_BATCH_ADDR"):
            self.assertIn('"%s"' % v, src, v); self.assertIn(v, doc, v); self.assertIn('"%s"' % v, prov, v + " is not stamped on a banked arm")

    def test_the_module_never_sleeps_spins_or_starts_a_thread(self):
        with open(os.path.join(HOOK, "rlkv_net_lookup.py")) as fh:
            code = "\n".join(l for l in fh.read().split('"""', 2)[2].splitlines() if not l.lstrip().startswith("#"))
        for word in ("time.sleep(", "threading.Thread(", "while True", "asyncio"):
            self.assertNotIn(word, code, word)


# ============================================================================================ the pure parts
class TheAddressAndThePrefix(unittest.TestCase):
    def test_the_control_port_is_the_remote_urls_port_plus_one_unless_named(self):
        self.assertEqual(NL.ctl_addr("lm://10.78.0.2:65432"), ("10.78.0.2", 65433))
        self.assertEqual(NL.ctl_addr("lm://10.78.0.2:65432/", ""), ("10.78.0.2", 65433))
        self.assertEqual(NL.ctl_addr("lm://10.78.0.2:65432", "127.0.0.1:7001"), ("127.0.0.1", 7001))
        for bad in ("", None, "redis://h:1", "lm://nohost", "lm://h:port"):
            self.assertIsNone(NL.ctl_addr(bad), bad)
        self.assertEqual(NL.ctl_addr("lm://h:5", "garbage"), ("h", 6), "an unreadable override falls back to the URL")

    def test_the_hit_is_the_keys_before_the_first_miss(self):
        for found, n in (([], 0), ([True] * 13, 13), ([False] * 13, 0), ([True, True, False, True], 2), ([False, True, True], 0)):
            self.assertEqual(NL.prefix(found), n, found)


class TheSkipTest(unittest.TestCase):
    def test_only_a_busy_path_with_everything_known_and_no_fit_skips(self):
        yes, no = (lambda: True), (lambda: False)
        self.assertEqual(NL.skip_lookup(False, 6.0, 16e6, 1e6, no), (True, "skip"))
        self.assertEqual(NL.skip_lookup(False, 6.0, 16e6, 25e6, yes), (False, "fits"))
        self.assertEqual(NL.skip_lookup(True, 6.0, 16e6, 1e6, no), (False, "quiet"))
        for q, pred, chunk, rate in ((None, 6.0, 16e6, 1e6), (False, None, 16e6, 1e6), (False, 6.0, None, 1e6), (False, 6.0, 16e6, None),
                                     (False, 0, 16e6, 1e6)):
            self.assertEqual(NL.skip_lookup(q, pred, chunk, rate, self.fail), (False, "no_est"), (q, pred, chunk, rate))


# ============================================================================================ the client and the fallback
class LineServer:
    """A control port that answers every line with reply(line) (bytes, or None = say nothing); counts connections and lines."""
    def __init__(self, reply):
        self.reply, self.lines, self.conns = reply, [], 0
        self.sock = socket.socket(); self.sock.bind(("127.0.0.1", 0)); self.sock.listen(8); self.port = self.sock.getsockname()[1]
        self.stop = False
        threading.Thread(target=self.accept, daemon=True).start()

    def accept(self):
        while not self.stop:
            try:
                c, _ = self.sock.accept()
            except OSError:
                return
            self.conns += 1
            threading.Thread(target=self.serve, args=(c,), daemon=True).start()

    def serve(self, c):
        f = c.makefile("rwb")
        try:
            for line in f:
                self.lines.append(line.decode().strip())
                out = self.reply(self.lines[-1])
                if out is None:
                    continue
                if out == b"":
                    break
                f.write(out); f.flush()
        except OSError:
            pass
        finally:
            c.close()

    def close(self):
        self.stop = True; self.sock.close()


def good(line):
    names = json.loads(line.split(" ", 1)[1])
    return (json.dumps({"ok": True, "n": len(names), "found": "".join("1" if n.startswith("y") else "0" for n in names)}) + "\n").encode()


class K(str):
    """A key as the hook sees one: to_string() and with_new_worker_id()."""
    def to_string(self):
        return str(self)

    def with_new_worker_id(self, w):
        return K(str(self) + "@w%d" % w)


class Backend:
    connection = object(); config = None; _mla_worker_id_as0_mode = False


class TheClient(unittest.TestCase):
    def server(self, reply):
        s = LineServer(reply); self.addCleanup(s.close)
        return s

    def test_one_line_out_one_line_back_on_one_kept_connection(self):
        s = self.server(good); c = NL.Client(("127.0.0.1", s.port), 2.0); self.addCleanup(c.close)
        self.assertEqual(c.exists(["y1", "y2", "n3", "y4"]), [True, True, False, True])
        self.assertEqual(c.exists([]), []); self.assertEqual(c.exists(["n"]), [False])
        self.assertEqual(s.conns, 1, "the connection is kept between lookups")
        self.assertEqual(s.lines[0], 'EXISTS ["y1","y2","n3","y4"]')

    def test_anything_but_an_answer_to_this_query_raises_and_the_next_call_reconnects(self):
        replies = [b'{"ok": false, "error": "unknown command"}\n', b'{"ok": true, "n": 1, "found": "1"}\n', b'{"ok": true, "n": 2, "found": "1x"}\n',
                   b"not json\n", b""]
        s = self.server(lambda line: replies.pop(0) if replies else good(line))
        c = NL.Client(("127.0.0.1", s.port), 2.0); self.addCleanup(c.close)
        for _ in range(5):
            with self.assertRaises(Exception):
                c.exists(["y1", "y2"])
            self.assertIsNone(c.sock, "a failed exchange closes the connection: no stale reply can answer the next question")
        self.assertEqual(c.exists(["y1", "n2"]), [True, False]); self.assertEqual(s.conns, 6)

    def test_a_silent_server_costs_the_timeout_and_no_more(self):
        s = self.server(lambda line: None); c = NL.Client(("127.0.0.1", s.port), 0.15); self.addCleanup(c.close)
        t0 = time.monotonic()
        with self.assertRaises(OSError):
            c.exists(["y1"])
        self.assertLess(time.monotonic() - t0, 1.0); self.assertIsNone(c.sock)

    def test_a_dead_port_raises_at_once(self):
        a = socket.socket(); a.bind(("127.0.0.1", 0)); port = a.getsockname()[1]; a.close()
        with self.assertRaises(OSError):
            NL.Client(("127.0.0.1", port), 0.5).exists(["y1"])


class TheFallback(unittest.TestCase):
    def setUp(self):
        self.stats = {"pf_net_bl_" + k: 0 for k in NL.BATCH_KEYS}; self.lock = threading.Lock(); self.said = []
        self.saved = dict(NL._state); NL._state.update(down_until=0.0, said=0)
        self.addCleanup(lambda: NL._state.update(self.saved))
        self.real_calls = []

    def real(self, backend, keys, pin):
        self.real_calls.append((list(keys), pin))
        return 7

    def ask(self, keys, client, backend=None, now=None):
        return NL.contains_prefix(backend or Backend(), keys, True, self.real, "arrival", self.stats, self.lock, self.said.append, client, now)

    def test_the_batched_answer_is_the_prefix_and_is_counted(self):
        s = LineServer(good); self.addCleanup(s.close); c = NL.Client(("127.0.0.1", s.port), 2.0); self.addCleanup(c.close)
        self.assertEqual(self.ask([K("y1"), K("y2"), K("n3"), K("y4")], c), 2)
        self.assertEqual(self.real_calls, [])
        st = self.stats
        self.assertEqual((st["pf_net_bl_lookups"], st["pf_net_bl_keys"], st["pf_net_bl_found"], st["pf_net_bl_hits"], st["pf_net_bl_fallbacks"]), (1, 4, 3, 2, 0))
        self.assertGreater(st["pf_net_bl_us"], 0); self.assertEqual(st["pf_net_bl_us_max"], st["pf_net_bl_us"])

    def test_the_keys_are_sent_as_lmcaches_contains_would_send_them(self):
        s = LineServer(good); self.addCleanup(s.close); c = NL.Client(("127.0.0.1", s.port), 2.0); self.addCleanup(c.close)
        b = Backend(); b._mla_worker_id_as0_mode = True
        self.ask([K("y1")], c, b)
        self.assertEqual(s.lines[-1], 'EXISTS ["y1@w0"]')

    def test_an_error_is_answered_by_lmcaches_own_path_and_the_batched_path_rests(self):
        class Boom:
            n = 0

            def exists(self, names):
                self.n += 1
                raise ConnectionError("no control port")
        c = Boom(); keys = [K("y1"), K("y2")]
        self.assertEqual(self.ask(keys, c), 7); self.assertEqual(self.real_calls, [(keys, True)])
        self.assertEqual((self.stats["pf_net_bl_fallbacks"], self.stats["pf_net_bl_errors"], self.stats["pf_net_bl_lookups"]), (1, 1, 0))
        self.assertEqual(len(self.said), 1); self.assertIn("go LMCache's per-key way", self.said[0])
        self.assertEqual(self.ask(keys, c), 7)                            # inside the rest: no second try, a fallback all the same
        self.assertEqual((c.n, self.stats["pf_net_bl_fallbacks"], self.stats["pf_net_bl_errors"]), (1, 2, 1))
        NL._state["down_until"] = time.monotonic() - 0.01                 # the rest is over: tried again
        self.ask(keys, c)
        self.assertEqual((c.n, self.stats["pf_net_bl_errors"]), (2, 2))

    def test_after_the_rest_a_server_that_is_back_answers_again(self):
        s = LineServer(good); self.addCleanup(s.close); c = NL.Client(("127.0.0.1", s.port), 2.0); self.addCleanup(c.close)
        NL._state["down_until"] = time.monotonic() - 1.0
        self.assertEqual(self.ask([K("y1")], c), 1); self.assertEqual(self.stats["pf_net_bl_lookups"], 1)

    def test_no_connection_or_no_keys_is_lmcaches_own_answer_uncounted(self):
        b = Backend(); b.connection = None
        self.assertEqual(self.ask([K("y1")], None, b), 7); self.assertEqual(self.ask([], None), 7)
        self.assertEqual(sum(self.stats.values()), 0)

    def test_the_resting_time_is_bounded(self):
        self.assertEqual(NL.RETRY_S, 5.0); self.assertLessEqual(NL.TIMEOUT_S, 1.0)


# ============================================================================================ the skip at arrival
class SkipOn(unittest.TestCase):
    """rlkv_prefetch with the lookup skip switched on for one test: its counters added and removed, the flag's source set."""
    SRC = "twin"

    def setUp(self):
        T.reset()
        self.saved = (P.NET, P.NET_ON, P.NET_LSKIP, dict(P._lskip), P.net_lskip_state, P.net_lskip_chunk, P.admission_rate, P.net_gate_flag,
                      P.net_self_flag, dict(P._net))
        P.NET = P.NET_ON = P.NET_LSKIP = True
        P._lskip.update(src=self.SRC, chunk=None, chunk_t=None); P._net["mode"] = ""
        with P._lock:
            for k in TN.NET_KEYS + NL.SKIP_KEYS:
                P.stats[k] = 0
        P.admission_rate = lambda *a, **k: 0.5                             # sched(4, 4, 3): two ahead -> a predicted wait of 6 s
        self.addCleanup(self.restore)

    def restore(self):
        (P.NET, P.NET_ON, P.NET_LSKIP, ls, P.net_lskip_state, P.net_lskip_chunk, P.admission_rate, P.net_gate_flag, P.net_self_flag, net) = self.saved
        P._lskip.clear(); P._lskip.update(ls); P._net.clear(); P._net.update(net)
        with P._lock:
            for k in TN.NET_KEYS + NL.SKIP_KEYS:
                P.stats.pop(k, None)
            P._sent.clear()

    def arrive(self, rid="r1", running=4, waiting=3):
        client = T.FakeClient()
        return P.at_arrival(T.sched(running, 4, waiting, client), T.req(rid)), client


class TheSkipAtArrival(SkipOn):
    def test_busy_and_not_one_chunk_fits_no_lookup_is_sent(self):
        P.net_lskip_state = lambda src, now: (False, 1e6, "left"); P.net_lskip_chunk = lambda now: 16 * 2 ** 20
        out, client = self.arrive()                                       # 16 MiB at 1 MB/s = 16.8 s against 0.8 x 6 s
        self.assertIsNone(out); self.assertEqual(client.calls, []); self.assertNotIn("r1", P._sent)
        st = P.stats
        self.assertEqual((st["pf_net_lskip_checks"], st["pf_net_lskips"], st["pf_net_lskip_rate_mbps"], st["pf_sent"]), (1, 1, 1, 0))
        self.assertEqual(P.pf_note("r1", 0, 13), "", "a skipped request carries no pf=1 at its decision")

    def test_busy_but_one_chunk_fits_the_lookup_goes_out_unchanged(self):
        P.net_lskip_state = lambda src, now: (False, 25e6, "left"); P.net_lskip_chunk = lambda now: 16 * 2 ** 20
        out, client = self.arrive()                                       # 0.67 s against 4.8 s
        self.assertEqual(client.calls[0][1], "rlkvpf:r1", "the id carries nothing of the skip: the worker sees the lookup of every arm before")
        self.assertEqual((P.stats["pf_net_lskip_fits"], P.stats["pf_net_lskips"], P.stats["pf_sent"]), (1, 0, 1))

    def test_the_fit_is_the_gates_one_chunk_against_fit_frac_of_the_wait(self):
        P.net_lskip_chunk = lambda now: 16e6                              # the boundary: 16e6 / rate = 0.8 x 6 s at rate 3.33 MB/s
        P.net_lskip_state = lambda src, now: (False, 3.4e6, "left")
        self.assertEqual(len(self.arrive("r1")[1].calls), 1)
        P.net_lskip_state = lambda src, now: (False, 3.2e6, "left")
        self.assertEqual(len(self.arrive("r2")[1].calls), 0)
        self.assertTrue(P.net_fits(1, 16e6, 3.4e6, 6.0, 0)); self.assertFalse(P.net_fits(1, 16e6, 3.2e6, 6.0, 0))

    def test_quiet_sends_the_lookup_and_reads_no_chunk_size(self):
        P.net_lskip_state = lambda src, now: (True, None, "quiet"); P.net_lskip_chunk = lambda now: self.fail("no chunk size is needed on a quiet path")
        self.assertEqual(len(self.arrive()[1].calls), 1)
        self.assertEqual((P.stats["pf_net_lskip_quiet"], P.stats["pf_net_lskips"]), (1, 0))

    def test_anything_unknown_sends_the_lookup(self):
        for state, chunk, rate in (((False, None, "none"), 16e6, None), ((False, 1e6, "left"), None, 0.5), ((False, 1e6, "left"), 16e6, None)):
            P.net_lskip_state = lambda src, now, s=state: s; P.net_lskip_chunk = lambda now, c=chunk: c
            P.admission_rate = lambda *a, r=rate, **k: r
            self.assertEqual(len(self.arrive("r%s" % id(state))[1].calls), 1, (state, chunk, rate))
        self.assertEqual((P.stats["pf_net_lskip_no_est"], P.stats["pf_net_lskips"]), (3, 0))

    def test_a_state_that_cannot_be_read_skips_nothing_and_never_breaks_an_arrival(self):
        def boom(src, now):
            raise OSError("no flag")
        P.net_lskip_state = boom
        self.assertEqual(len(self.arrive()[1].calls), 1); self.assertEqual(P.stats["pf_errors"], 1)

    def test_an_idle_engine_is_not_even_asked(self):
        P.net_lskip_state = lambda src, now: self.fail("the skip was consulted for a request that does not wait")
        self.arrive(running=1, waiting=1)
        self.assertEqual(P.stats["pf_net_lskip_checks"], 0)

    def test_without_a_source_of_the_paths_state_it_never_acts(self):
        P._lskip["src"] = ""
        P.net_lskip_state = lambda src, now: self.fail("no source, no check")
        self.assertEqual(len(self.arrive()[1].calls), 1); self.assertEqual(P.stats["pf_net_lskip_checks"], 0)


class TheSkipsInputs(TN.TW.Live):
    """net_lskip_src / net_lskip_state / net_lskip_chunk on the rule's real state (decision 1's flag, the twin's file, the side channel)."""

    def setUp(self):
        super().setUp()
        self.p = (P.NET_ON, P.NET_LSKIP, dict(P._lskip), S.NET_SELF_ON, S.DEVQ_RS_MBPS, S.NET_SELF_FRAC)
        P.NET_ON = P.NET_LSKIP = True; P._lskip.update(src=None, chunk=None, chunk_t=None)
        S.DEVQ_RS_MBPS = 540.0
        self.addCleanup(self.back)

    def back(self):
        P.NET_ON, P.NET_LSKIP, ls, S.NET_SELF_ON, S.DEVQ_RS_MBPS, S.NET_SELF_FRAC = self.p
        P._lskip.clear(); P._lskip.update(ls)

    def test_the_source_is_the_twin_when_active_else_the_self_flag_else_none(self):
        for twin, self_on, want in ((True, False, "twin"), (False, True, "self"), (True, True, "twin"), (False, False, "")):
            S.NET_TWIN_ON, S.NET_SELF_ON = twin, self_on; P._lskip["src"] = None
            self.assertEqual(P.net_lskip_src(), want)
        S.NET_TWIN_ON = True; P._lskip["src"] = None; P.NET_LSKIP = False
        self.assertEqual(P.net_lskip_src(), "", "the switch unset (or the remote preload not active): no source")

    def test_the_twins_busy_rate_is_the_left_bandwidth_over_the_workers_never_above_the_quiet_rate(self):
        now = time.time()
        self.put(TN.rec(0.96, 400e6, now))                                # 400 Mbit/s left, one worker listed -> 50 MB/s
        quiet, rate, src = P.net_lskip_state("twin", now)
        self.assertEqual((quiet, src), (False, "left")); self.assertAlmostEqual(rate, 400e6 / 8 / S.twin_workers(now))
        self.put(TN.rec(0.96, 9e9, now + 1))
        self.assertEqual(P.net_lskip_state("twin", now + 1)[1], 540e6)
        for i in range(3):                                                # three quiet records open the flag (decision 1's hysteresis)
            self.put(TN.rec(0.02, 9e9, now + 2 + i)); out = P.net_lskip_state("twin", now + 2 + i)
        self.assertEqual(out, (True, None, "quiet"))

    def test_the_twins_flag_without_a_fresh_record_gives_no_rate(self):
        now = time.time(); S._devq["quiet"] = False
        os.path.exists(self.f) and os.unlink(self.f)
        quiet, rate, src = P.net_lskip_state("twin", now)
        self.assertEqual((quiet, rate), (False, None), "the interface's flag says busy; nothing prices the path: the lookup is sent")

    def test_the_self_flags_busy_rate_is_its_last_slow_sample_held_else_f_times_the_quiet_rate(self):
        S.NET_SELF_FRAC = 0.5
        S._devq.update(quiet=False, util=0.2)                             # the last sample the flag judged: 0.2 x 540 = 108 MB/s
        quiet, rate, src = P.net_lskip_state("self", time.time())
        self.assertEqual((quiet, src), (False, "held")); self.assertAlmostEqual(rate, 108e6)
        S._devq.update(quiet=False, util=None)
        self.assertEqual(P.net_lskip_state("self", time.time()), (False, 270e6, "floor"))
        S._devq.update(quiet=True)
        self.assertEqual(P.net_lskip_state("self", time.time()), (True, None, "quiet"))

    def put(self, rec):
        tmp = self.f + ".tmp"
        with open(tmp, "w") as fh:
            json.dump(rec, fh)
        os.replace(tmp, self.f)

    def test_one_chunks_bytes_come_from_the_side_channel_and_the_last_known_is_kept(self):
        now = time.time()
        self.assertIsNone(P.net_lskip_chunk(now), "no rank has published: unknown, and unknown skips nothing")
        for rank, b in ((0, 16.1e6), (1, 16.4e6)):
            with open(os.path.join(S.DIR, "rlkv_sched.%s.rank%d.json" % (S.KEY, rank)), "w") as fh:
                json.dump({"bytes_per_chunk": b, "lookups": {}}, fh)
        self.assertIsNone(P.net_lskip_chunk(now + 1), "re-read only every LSKIP_CHUNK_S")
        self.assertEqual(P.net_lskip_chunk(now + P.LSKIP_CHUNK_S + 1), int(16.4e6))
        for rank in (0, 1):
            os.unlink(os.path.join(S.DIR, "rlkv_sched.%s.rank%d.json" % (S.KEY, rank)))
        S._split_names.update({"t": None, "names": None})
        self.assertEqual(P.net_lskip_chunk(now + 3 * P.LSKIP_CHUNK_S), int(16.4e6))


# ============================================================================================ the real server, the real classes
SERVER_CHECK = r'''
import json, socket, sys
import torch
from lmcache.utils import CacheEngineKey
from lmcache.v1.memory_management import MemoryFormat
from lmcache.v1.protocol import ClientCommand, ClientMetaMessage, ServerMetaMessage, ServerReturnCode
port = int(sys.argv[1]); out = {}; EMPTY = torch.Size([0, 0, 0, 0])
s = socket.create_connection(("127.0.0.1", port))
def key(i): return CacheEngineKey("nettier", 2, 0, i, torch.bfloat16)
def put(i):
    blob = bytes([i]) * 4096
    s.sendall(ClientMetaMessage(ClientCommand.PUT, key(i), len(blob), MemoryFormat(1), torch.bfloat16, torch.Size([2048])).serialize()); s.sendall(blob)
def exist(i):
    s.sendall(ClientMetaMessage(ClientCommand.EXIST, key(i), 0, MemoryFormat(1), torch.float16, EMPTY).serialize())
    b = b""
    while len(b) < ServerMetaMessage.packlength(): b += s.recv(ServerMetaMessage.packlength() - len(b))
    return ServerMetaMessage.deserialize(b).code == ServerReturnCode.SUCCESS
def ctl(line, c=None):
    c = c or socket.create_connection(("127.0.0.1", port + 1)); c.sendall((line + "\n").encode()); b = b""
    while not b.endswith(b"\n"):
        part = c.recv(65536)
        if not part: break
        b += part
    return json.loads(b.decode() or "null"), c
out["stats_keys_before"] = sorted(ctl("STATS")[0])
for i in (1, 2, 3, 5): put(i)
out["exist_ok"] = exist(5)                                   # the PUTs are in (the data connection answers in order)
s0 = ctl("STATS")[0]
names = [key(i).to_string() for i in (1, 2, 3, 4, 5, 6)]
r1, c = ctl("EXISTS " + json.dumps(names)); out["found"] = r1
out["again_same_conn"] = ctl("EXISTS " + json.dumps(names[3:]), c)[0]
out["empty"] = ctl("exists []", c)[0]
out["bad"] = [ctl(x, c)[0].get("ok") for x in ('EXISTS {"a": 1}', "EXISTS [1, 2]", "EXISTS not-json", 'EXISTS ["no-at-signs"]')]
out["after_bad"] = ctl("EXISTS " + json.dumps(names[:1]), c)[0]
out["then_stats_closes"] = ctl("STATS", c)[0].get("ok")
try:
    c.settimeout(5); out["closed_after"] = c.recv(10) == b""
except OSError:
    out["closed_after"] = True
s1 = ctl("STATS")[0]
out["exists_moved"] = s1["exists"] - s0["exists"]; out["batch"] = [s1.get("batch_exists"), s1.get("batch_keys"), s1.get("batch_hits")]
out["new_stats_keys"] = sorted(set(s1) - set(out["stats_keys_before"]))
out["ping"] = ctl("PING")[0]; out["unknown"] = ctl("EXISTS")[0]
out["store"] = s1.get("store", "memory")
print("RESULT " + json.dumps(out))
'''

E2E = r'''
import json, os, socket, statistics, sys, time, types, logging, traceback
logging.disable(logging.CRITICAL)
import torch
from lmcache.utils import CacheEngineKey
from lmcache.v1.cache_engine import LMCacheEngine
from lmcache.v1.config import LMCacheEngineConfig
from lmcache.v1.metadata import LMCacheMetadata
from lmcache.v1.event_manager import EventManager
from lmcache.v1.pin_monitor import PinMonitor
from lmcache.v1.storage_backend.storage_manager import StorageManager
from lmcache.v1.storage_backend.remote_backend import RemoteBackend
out = {}; port = int(sys.argv[1]); timing = int(sys.argv[2])
def server_stats():
    c = socket.create_connection(("127.0.0.1", port + 1)); c.sendall(b"STATS\n"); b = b""
    while not b.endswith(b"\n"): b += c.recv(65536)
    c.close(); return json.loads(b)
try:
    cfg = LMCacheEngineConfig.from_env()
    meta = LMCacheMetadata(model_name="nettier", world_size=1, local_world_size=1, worker_id=0, local_worker_id=0,
                           kv_dtype=torch.bfloat16, kv_shape=(4, 2, 256, 4, 64))
    sm = StorageManager(cfg, meta, EventManager()); PinMonitor.GetOrCreate(cfg)
    cpu = sm.storage_backends["LocalCPUBackend"]; remote = sm.storage_backends["RemoteBackend"]
    import rlkv_sched_rule as S, rlkv_prefetch as P, rlkv_net_lookup as NL
    S.install_sched_rule(); out["installed"] = P.install_prefetch()
    out["wrapped"] = RemoteBackend.batched_contains.__module__
    P._start_net_promoter = lambda: None                              # the lookups are the subject: nothing is fetched here
    def key(i): return CacheEngineKey("nettier", 1, 0, i, torch.bfloat16)
    def store(i, where):
        o = cpu.allocate(torch.Size([4, 2, 256, 64]), torch.bfloat16, busy_loop=False)
        if where == "remote":
            remote.submit_put_task(key(i), o).result(30)
        else:
            cpu.submit_put_task(key(i), o)
        o.ref_count_down()
    # four prefixes of 13 keys: all on the server | 5, a miss, then 7 more | none | the first missing, the rest there
    # and a fifth: 3 in CPU memory in front of 10 on the server
    sets = {"full": list(range(100, 113)), "part": list(range(200, 213)), "none": list(range(300, 313)), "first_missing": list(range(400, 413)),
            "behind_cpu": list(range(500, 513))}
    for i in sets["full"]: store(i, "remote")
    for i in sets["part"]:
        if i != 205: store(i, "remote")
    for i in sets["first_missing"][1:]: store(i, "remote")
    for i in sets["behind_cpu"][:3]: store(i, "cpu")
    for i in sets["behind_cpu"][3:]: store(i, "remote")
    for _ in range(200):
        if not remote.put_tasks: break
        time.sleep(0.05)
    class TDB:
        def process_tokens(self, tokens=None, hashes=None, offsets=None, request_configs=None, **kw):
            for j, h in enumerate(hashes):
                yield j * 256, (j + 1) * 256, key(h)
    eng = types.SimpleNamespace(is_healthy=lambda: True, storage_manager=sm, retrieve_locations=None, token_database=TDB(), use_layerwise=False,
                                lookup_pins={}, stats_monitor=types.SimpleNamespace(on_lookup_request=lambda n: None, on_lookup_finished=lambda s, r: None))
    eng.lookup_unpin = lambda lid: eng.lookup_pins.pop(lid, None)
    def look(name, lid):
        s0 = server_stats()
        hits = LMCacheEngine.lookup(eng, hashes=sets[name], offsets=[256] * 13, lookup_id=lid, pin=True)
        pins = {str(k): sorted(x.chunk_hash for x in v) for k, v in dict(eng.lookup_pins.get(lid) or {}).items()}
        eng.lookup_pins.pop(lid, None); P._pending.clear()
        s1 = server_stats()
        return {"hits": hits, "pins": pins, "exists": s1["exists"] - s0["exists"], "batch": s1.get("batch_exists", 0) - s0.get("batch_exists", 0),
                "batch_keys": s1.get("batch_keys", 0) - s0.get("batch_keys", 0)}
    out["arrival"] = {n: look(n, "rlkvpf:req-" + n) for n in sets}
    out["admission"] = {n: look(n, "cmpl-" + n) for n in sets}
    out["outside_a_lookup"] = [remote.batched_contains([key(i) for i in sets["full"]], False), NL.kind()]
    out["stats"] = {k: v for k, v in P.stats.items() if k.startswith(("pf_net_bl_", "pf_net_abl_")) or k in ("pf_errors", "pf_lookups", "pf_net_lookups", "pf_net_fg_ops")}
    if timing:
        def run(lid_fmt, n=200):
            ts = []
            for j in range(n):
                t0 = time.perf_counter(); LMCacheEngine.lookup(eng, hashes=sets["full"], offsets=[256] * 13, lookup_id=lid_fmt % j, pin=True)
                ts.append((time.perf_counter() - t0) * 1e3); eng.lookup_pins.clear(); P._pending.clear()
            ts.sort(); return {"mean_ms": round(statistics.mean(ts), 3), "median_ms": round(ts[len(ts) // 2], 3), "max_ms": round(ts[-1], 3)}
        b0 = dict(P.stats)
        out["timing"] = {"batched_13_keys": run("rlkvpf:t-%d"), "per_key_13_keys": run("cmpl-t-%d"), "store": server_stats().get("store", "memory")}
        n = P.stats["pf_net_bl_lookups"] - b0["pf_net_bl_lookups"]
        out["timing"]["exchange_mean_ms"] = round((P.stats["pf_net_bl_us"] - b0["pf_net_bl_us"]) / max(n, 1) / 1e3, 3)
        out["timing"]["exchange_max_ms"] = round(P.stats["pf_net_bl_us_max"] / 1e3, 3)
except Exception:
    out["_error"] = traceback.format_exc()[-2500:]
print("RESULT " + json.dumps(out)); sys.stdout.flush(); os._exit(0)
'''


def start_server(args):
    port = KV.free_pair()
    proc = subprocess.Popen([LM, KV.SERVER, "--host", "127.0.0.1", "--port", str(port)] + args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=KV.ENV)
    for _ in range(300):
        try:
            if KV.ctl("ping", port)[0] == 0:
                break
        except (ValueError, IndexError):
            pass
        time.sleep(0.2)
    return port, proc


def run_lm(code, args, env=None, timeout=300):
    r = subprocess.run([LM, "-c", code] + [str(a) for a in args], capture_output=True, text=True, timeout=timeout, env=env or KV.ENV, cwd=REPO)
    line = [x for x in r.stdout.splitlines() if x.startswith("RESULT ")]
    return json.loads(line[-1][7:]) if line else {"_error": (r.stdout + r.stderr)[-2500:]}


def e2e_env(port, **extra):
    return dict(ENV, CUDA_VISIBLE_DEVICES="", PYTHONPATH=HOOK, PYTHONHASHSEED="0", LMCACHE_LOCAL_CPU="True", LMCACHE_MAX_LOCAL_CPU_SIZE="1",
                LMCACHE_REMOTE_URL="lm://127.0.0.1:%d" % port, LMCACHE_REMOTE_SERDE="naive", RLKV_SCHED_RULE="1", RLKV_SCHED_NET_TIER="1",
                RLKV_SCHED_RATE_NOW="1", RLKV_PREFETCH_AT_ARRIVAL="1", RLKV_PREFETCH_NET="1", RLKV_SCHED_DIR=tempfile.mkdtemp(),
                RLKV_SCHED_KEY="e2e", RLKV_SCHED_STATS_PERIOD_S="0", **extra)


WANT_HITS = {"full": 13 * 256, "part": 5 * 256, "none": 0, "first_missing": 0, "behind_cpu": 13 * 256}
PER_KEY_EXISTS = {"full": 13, "part": 6, "none": 1, "first_missing": 1, "behind_cpu": 10}     # LMCache stops at the first miss


class _Store:
    """The same checks for the memory store and the disk store (a real server each, on localhost)."""
    ARGS = None

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.port, cls.proc = start_server(cls.server_args())
        cls.srv = run_lm(SERVER_CHECK, [cls.port])
        cls.one = run_lm(E2E, [cls.port, 1], e2e_env(cls.port, RLKV_PREFETCH_NET_BATCH_LOOKUP="1"))
        cls.both = run_lm(E2E, [cls.port, 0], e2e_env(cls.port, RLKV_PREFETCH_NET_BATCH_LOOKUP="1", RLKV_SCHED_NET_BATCH_LOOKUP="1"))
        cls.adm = run_lm(E2E, [cls.port, 0], e2e_env(cls.port, RLKV_SCHED_NET_BATCH_LOOKUP="1"))
        cls.off = run_lm(E2E, [cls.port, 0], e2e_env(cls.port))
        a = socket.socket(); a.bind(("127.0.0.1", 0)); dead = a.getsockname()[1]; a.close()
        cls.dead = run_lm(E2E, [cls.port, 0], e2e_env(cls.port, RLKV_PREFETCH_NET_BATCH_LOOKUP="1", RLKV_PREFETCH_NET_BATCH_ADDR="127.0.0.1:%d" % dead))
        if cls.one.get("timing"):
            print("\nT284 one lookup of 13 keys against a localhost server (%s store): %s" % (cls.one["timing"].get("store"), json.dumps(cls.one["timing"])),
                  file=sys.stderr)

    @classmethod
    def tearDownClass(cls):
        cls.proc.kill(); cls.proc.wait(timeout=10); cls.tmp.cleanup()

    # ---- the server's query
    def test_the_query_answers_which_keys_are_stored_in_the_order_asked(self):
        r = self.srv; self.assertNotIn("_error", r, r.get("_error")); self.assertTrue(r["exist_ok"])
        self.assertEqual(r["found"], {"ok": True, "n": 6, "found": "111010"})
        self.assertEqual(r["again_same_conn"], {"ok": True, "n": 3, "found": "010"}, "the connection takes more queries")
        self.assertEqual(r["empty"], {"ok": True, "n": 0, "found": ""})

    def test_a_line_that_is_not_a_list_of_key_strings_is_refused_and_the_connection_lives(self):
        self.assertEqual(self.srv["bad"], [False] * 4); self.assertEqual(self.srv["after_bad"], {"ok": True, "n": 1, "found": "1"})

    def test_it_moves_no_exist_counter_and_stats_carries_its_own_only_once_served(self):
        r = self.srv
        self.assertEqual(r["exists_moved"], 0); self.assertEqual(r["batch"], [4, 10, 6])
        self.assertEqual(r["new_stats_keys"], ["batch_exists", "batch_hits", "batch_keys"])
        self.assertNotIn("batch_exists", r["stats_keys_before"], "STATS is unchanged until a batched query was served")

    def test_the_old_commands_are_answered_as_before(self):
        r = self.srv
        self.assertTrue(r["then_stats_closes"]); self.assertTrue(r["closed_after"], "a command that is not EXISTS ends its connection, as always")
        self.assertEqual(r["ping"], {"ok": True}); self.assertFalse(r["unknown"]["ok"]); self.assertIn("CLEAR, STATS, PING", r["unknown"]["error"])

    def test_the_control_client_tells_a_server_with_the_query(self):
        rc, out = KV.ctl("exists", self.port)
        self.assertEqual((rc, out), (0, {"ok": True, "n": 0, "found": ""}))

    # ---- the same answer on LMCache's real classes
    def test_it_ran_on_the_real_classes(self):
        for r in (self.one, self.both, self.adm, self.off, self.dead):
            self.assertNotIn("_error", r, r.get("_error")); self.assertTrue(r["installed"])
        self.assertEqual(self.one["wrapped"], "rlkv_prefetch"); self.assertEqual(self.adm["wrapped"], "rlkv_prefetch")
        self.assertEqual(self.off["wrapped"], "lmcache.v1.storage_backend.remote_backend", "unset: RemoteBackend.batched_contains is LMCache's own")

    def test_the_arrival_lookup_returns_what_lmcaches_per_key_path_returns(self):
        arr, adm = self.one["arrival"], self.one["admission"]            # arrival batched, admission LMCache's own: side by side
        for name, want in WANT_HITS.items():
            self.assertEqual(adm[name]["hits"], want, name); self.assertEqual(arr[name]["hits"], adm[name]["hits"], name)
            self.assertEqual(arr[name]["pins"], adm[name]["pins"], "the same keys pinned under the same backend: " + name)
        self.assertEqual(sorted(arr["behind_cpu"]["pins"]), ["LocalCPUBackend", "RemoteBackend"])
        self.assertEqual(len(arr["part"]["pins"]["RemoteBackend"]), 5); self.assertEqual(arr["none"]["pins"], {})

    def test_one_exchange_where_the_per_key_path_sends_one_exist_a_key(self):
        arr, adm = self.one["arrival"], self.one["admission"]
        for name in WANT_HITS:
            self.assertEqual((arr[name]["exists"], arr[name]["batch"]), (0, 1), name)
            self.assertEqual(arr[name]["batch_keys"], 10 if name == "behind_cpu" else 13, name)
            self.assertEqual((adm[name]["exists"], adm[name]["batch"]), (PER_KEY_EXISTS[name], 0), name)
        st = self.one["stats"]
        self.assertEqual((st["pf_net_bl_on"], st["pf_net_bl_fallbacks"], st["pf_net_bl_errors"], st["pf_errors"]), (1, 0, 0, 0))
        self.assertGreaterEqual(st["pf_net_bl_lookups"], 5)
        self.assertNotIn("pf_net_abl_lookups", st, "the admission switch is unset: its counters are not in the line")

    def test_each_switch_batches_its_own_lookup_and_only_that(self):
        both, adm, off = self.both, self.adm, self.off
        for name, want in WANT_HITS.items():
            for r in (both, adm, off):
                self.assertEqual((r["arrival"][name]["hits"], r["admission"][name]["hits"]), (want, want), name)
            self.assertEqual((both["arrival"][name]["batch"], both["admission"][name]["batch"]), (1, 1), name)
            self.assertEqual((both["arrival"][name]["exists"], both["admission"][name]["exists"]), (0, 0), name)
            self.assertEqual((adm["arrival"][name]["batch"], adm["admission"][name]["batch"]), (0, 1), name)
            self.assertEqual(adm["arrival"][name]["exists"], PER_KEY_EXISTS[name], name)
            self.assertEqual((off["arrival"][name]["batch"], off["admission"][name]["batch"]), (0, 0), name)
            self.assertEqual(both["arrival"][name]["pins"], off["arrival"][name]["pins"], name)
            self.assertEqual(both["admission"][name]["pins"], off["admission"][name]["pins"], name)
        self.assertEqual(both["stats"]["pf_net_abl_lookups"], 5); self.assertEqual(adm["stats"]["pf_net_abl_lookups"], 5)
        self.assertNotIn("pf_net_bl_lookups", adm["stats"]); self.assertEqual([k for k in off["stats"] if "bl_" in k], [])

    def test_a_contains_outside_a_lookup_is_never_batched(self):
        self.assertEqual(self.both["outside_a_lookup"], [13, None])

    def test_a_dead_control_port_is_answered_by_lmcaches_own_path_and_counted(self):
        r = self.dead
        for name, want in WANT_HITS.items():
            self.assertEqual(r["arrival"][name]["hits"], want, name); self.assertEqual(r["arrival"][name]["pins"], self.off["arrival"][name]["pins"], name)
            self.assertEqual((r["arrival"][name]["exists"], r["arrival"][name]["batch"]), (PER_KEY_EXISTS[name], 0), name)
        st = r["stats"]
        self.assertEqual((st["pf_net_bl_lookups"], st["pf_net_bl_fallbacks"], st["pf_net_bl_errors"]), (0, 5, 1),
                         "one failed try, then the rest: every lookup a fallback, one error")

    def test_a_batched_lookup_of_13_keys_is_fast_on_an_idle_path(self):
        t = self.one["timing"]
        self.assertLess(t["batched_13_keys"]["median_ms"], 20.0, t); self.assertLess(t["exchange_mean_ms"], 20.0, t)


@unittest.skipUnless(HAVE_LM, "no lmcache venv")
class OnTheMemoryStore(_Store, unittest.TestCase):
    @classmethod
    def server_args(cls):
        return ["--cap-gb", "0.5"]

    def test_it_is_the_memory_store(self):
        self.assertEqual(self.srv["store"], "memory")


@unittest.skipUnless(HAVE_LM, "no lmcache venv")
class OnTheDiskStore(_Store, unittest.TestCase):
    @classmethod
    def server_args(cls):
        return ["--disk-dir", os.path.join(cls.tmp.name, "store"), "--disk-cap-gb", "0.5"]

    def test_it_is_the_disk_store(self):
        self.assertEqual(self.srv["store"], "disk")


class TheOldServerIsToldApart(unittest.TestCase):
    def test_a_server_without_the_query_answers_not_ok_and_the_control_client_exits_1(self):
        s = LineServer(lambda line: b'{"ok": false, "error": "unknown command \'EXISTS []\' (CLEAR, STATS, PING)"}\n' if line else b"")
        self.addCleanup(s.close)
        r = subprocess.run([sys.executable, KV.CTL, "exists", "--host", "127.0.0.1", "--port", str(s.port)], capture_output=True, text=True, timeout=30, env=KV.ENV)
        self.assertEqual(r.returncode, 1); self.assertEqual(s.lines, ["EXISTS []"])


# ============================================================================================ the wiring in the hook
class TheWiring(unittest.TestCase):
    with open(os.path.join(HOOK, "rlkv_prefetch.py")) as _fh:
        SRC = _fh.read()

    def test_the_workers_lookup_wrap_names_the_lookup_by_its_id_and_clears_it(self):
        i = self.SRC.index("def lookup(self, *a, **kw):"); body = self.SRC[i:self.SRC.index("LMCacheEngine.lookup = lookup", i)]
        self.assertIn('NL.set_kind(None if lid is None else ("arrival" if lid.startswith(PREFIX) else "admission"))', body)
        self.assertRegex(body, r"finally:\n\s+if NET_BL:\n\s+NL\.set_kind\(None\)\n\s+net_fg\(-1\)")

    def test_the_wrap_batches_only_the_lookup_its_switch_names(self):
        self.assertIn('if (which == "arrival" and NET_BATCH_ON) or (which == "admission" and NET_SCHED_BATCH_ON):', self.SRC)
        self.assertIn("return real_bc(self, keys, pin)", self.SRC)

    def test_the_skip_sits_after_the_gate_and_before_the_lookup_and_feeds_on_the_admission_rate(self):
        i = self.SRC.index("def at_arrival("); body = self.SRC[i:self.SRC.index("def net_lskip_src", i)]
        self.assertLess(body.index("net_gate_at_arrival("), body.index("if NET_LSKIP and net_lookup_skip("))
        self.assertLess(body.index("if NET_LSKIP and net_lookup_skip("), body.index("hits = client.lookup("))
        self.assertIn('or NET_LSKIP:', self.SRC[self.SRC.index("real_schedule = Scheduler.schedule") - 300:self.SRC.index("real_schedule = Scheduler.schedule")])

    def test_the_switches_need_the_remote_preload(self):
        for line in ("NET_BATCH_ON = NET_ON and NL.BATCH", "NET_SCHED_BATCH_ON = NET_ON and NL.SCHED_BATCH", "NET_LSKIP = NET_ON and NL.SKIP"):
            self.assertIn(line, self.SRC)


@unittest.skipUnless(HAVE_LM, "no lmcache venv")
class TheBanners(unittest.TestCase):
    def banners(self, env):
        e = dict(ENV, CUDA_VISIBLE_DEVICES="", PYTHONPATH=HOOK, LMCACHE_LOCAL_CPU="True", RLKV_SCHED_KEY="banner", RLKV_SCHED_DIR=tempfile.mkdtemp(), **env)
        r = subprocess.run([LM, "-c", "pass"], capture_output=True, text=True, timeout=300, env=e)
        return "\n".join(l for l in (r.stdout + r.stderr).splitlines() if l.startswith("RLKV: "))

    RULE = {"RLKV_SCHED_RULE": "1", "RLKV_SCHED_NET_TIER": "1", "RLKV_SCHED_DEVQ": "1", "RLKV_PREFETCH_AT_ARRIVAL": "1", "RLKV_PREFETCH_NET": "1",
            "LMCACHE_REMOTE_URL": "lm://10.9.8.7:65432"}

    def test_unset_no_banner_names_the_lookup(self):
        text = self.banners(dict(self.RULE, RLKV_SCHED_NET_SELF_FLAG="1"))
        self.assertIn("PREFETCH NET ACTIVE", text)
        for word in ("BATCH LOOKUP", "LOOKUP SKIP", "batched_contains"):
            self.assertNotIn(word, text)

    def test_a_banner_per_switch(self):
        text = self.banners(dict(self.RULE, RLKV_SCHED_NET_SELF_FLAG="1", RLKV_PREFETCH_NET_BATCH_LOOKUP="1"))
        self.assertIn("RLKV: PREFETCH NET BATCH LOOKUP ACTIVE timeout_ms=300 ctl=10.9.8.7:65433 -- the ARRIVAL lookup's", text)
        self.assertIn("RemoteBackend.batched_contains (a lookup's remote part in one exchange)", text)
        self.assertNotIn("SCHED NET BATCH LOOKUP", text); self.assertNotIn("LOOKUP SKIP", text)
        text = self.banners(dict(self.RULE, RLKV_SCHED_NET_SELF_FLAG="1", RLKV_SCHED_NET_BATCH_LOOKUP="1", RLKV_PREFETCH_NET_LOOKUP_SKIP="1",
                                 RLKV_PREFETCH_NET_BATCH_ADDR="127.0.0.1:7001", RLKV_PREFETCH_NET_BATCH_TIMEOUT_MS="120"))
        self.assertIn("RLKV: SCHED NET BATCH LOOKUP ACTIVE timeout_ms=120 ctl=127.0.0.1:7001 -- the ADMISSION-time lookup's", text)
        self.assertIn("RLKV: PREFETCH NET LOOKUP SKIP ACTIVE src=self fit_frac=0.80", text)
        self.assertNotIn("PREFETCH NET BATCH LOOKUP", text)

    def test_not_active_without_what_each_needs(self):
        text = self.banners({"RLKV_SCHED_RULE": "1", "RLKV_PREFETCH_AT_ARRIVAL": "1", "RLKV_PREFETCH_NET_BATCH_LOOKUP": "1",
                             "RLKV_SCHED_NET_BATCH_LOOKUP": "1", "RLKV_PREFETCH_NET_LOOKUP_SKIP": "1"})
        for name in ("PREFETCH NET BATCH LOOKUP", "SCHED NET BATCH LOOKUP", "PREFETCH NET LOOKUP SKIP"):
            self.assertIn("RLKV: %s NOT ACTIVE" % name, text); self.assertNotIn("RLKV: %s ACTIVE" % name, text)
        text = self.banners(dict(self.RULE, RLKV_PREFETCH_NET_LOOKUP_SKIP="1"))          # the preload on, but no source of the path's state
        self.assertIn("RLKV: PREFETCH NET LOOKUP SKIP NOT ACTIVE", text); self.assertIn("PREFETCH NET ACTIVE", text)


if __name__ == "__main__":
    unittest.main()
