"""experiments/network_tier/kv_server.py speaks LMCache 0.5.4's lm:// protocol and adds an LRU cap, CLEAR and STATS (12-05).

Run against a real server process on localhost (no GPU, no root): the raw protocol (PUT, GET, EXIST, HEALTH as LMCache's own server
answers them), LMCache's own lm:// client (LMCServerConnector, the connector RemoteBackend uses for remote_url = lm://...) storing
and reading chunks through it, the LRU eviction past the cap, and the control port (kv_server_ctl.py stats / clear).
"""
import json
import os
import socket
import subprocess
import sys
import time
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LM = os.path.join(REPO, ".venv_lmcache", "bin", "python3")
HAVE_LM = os.path.exists(LM)
SERVER = os.path.join(REPO, "experiments", "network_tier", "kv_server.py")
CTL = os.path.join(REPO, "experiments", "network_tier", "kv_server_ctl.py")
ENV = dict({k: v for k, v in os.environ.items() if not k.startswith("GIT_")}, CUDA_VISIBLE_DEVICES="")

CHECK = r'''
import asyncio, json, socket, sys
import torch
from lmcache.utils import CacheEngineKey
from lmcache.v1.memory_management import MemoryFormat
from lmcache.v1.protocol import ClientCommand, ClientMetaMessage, ServerMetaMessage, ServerReturnCode
from lmcache.v1.storage_backend.connector.lm_connector import LMCServerConnector

port = int(sys.argv[1]); out = {}
EMPTY = torch.Size([0, 0, 0, 0]); MB = 1 << 20
s = socket.create_connection(("127.0.0.1", port))

def recv_all(n):
    b = bytearray(n); v = memoryview(b); got = 0
    while got < n:
        k = s.recv_into(v[got:], n - got)
        if not k: raise EOFError
        got += k
    return bytes(b)

def key(i): return CacheEngineKey("nettier", 2, 0, i, torch.bfloat16)
def put(i, blob): s.sendall(ClientMetaMessage(ClientCommand.PUT, key(i), len(blob), MemoryFormat(1), torch.bfloat16, torch.Size([len(blob) // 2])).serialize()); s.sendall(blob)
def cmd(c, i):
    s.sendall(ClientMetaMessage(c, key(i), 0, MemoryFormat(1), torch.float16, EMPTY).serialize())
    return ServerMetaMessage.deserialize(recv_all(ServerMetaMessage.packlength()))

blobs = {i: bytes([i]) * MB for i in range(3)}         # three 1 MiB chunks; the server's cap is 2.5 MiB
for i in range(3): put(i, blobs[i])
out["health"] = cmd(ClientCommand.HEALTH, 0).code == ServerReturnCode.SUCCESS
out["exist0_evicted"] = cmd(ClientCommand.EXIST, 0).code == ServerReturnCode.FAIL
out["exist2"] = cmd(ClientCommand.EXIST, 2).code == ServerReturnCode.SUCCESS
m = cmd(ClientCommand.GET, 2); out["get2_ok"] = m.code == ServerReturnCode.SUCCESS and recv_all(m.length) == blobs[2]
out["get0_fail"] = cmd(ClientCommand.GET, 0).code == ServerReturnCode.FAIL
put(3, bytes([3]) * MB)                                  # 1 was least recently used (2 was just read): 1 goes, 2 stays
out["lru_kept2"] = cmd(ClientCommand.EXIST, 2).code == ServerReturnCode.SUCCESS
out["lru_evicted1"] = cmd(ClientCommand.EXIST, 1).code == ServerReturnCode.FAIL

class Cfg: extra_config = None; use_layerwise = False
class Meta:
    use_mla = False; chunk_size = 256
    def get_shapes(self): return [torch.Size([2, 4, 256, 128])]
    def get_dtypes(self): return [torch.bfloat16]
    def get_num_groups(self): return 1
class Obj:
    def __init__(self, shape, dtype, fmt, data=None):
        n = 2 * int(torch.Size(shape).numel()); self.byte_array = bytearray(data if data is not None else n)
        self.shape, self.dtype, self.fmt = torch.Size(shape), dtype, fmt
    def get_shape(self): return self.shape
    def get_dtype(self): return self.dtype
    def get_memory_format(self): return self.fmt
class CPU:
    config = Cfg(); metadata = Meta()
    def allocate(self, shape, dtype, fmt): return Obj(shape, dtype, fmt)

loop = asyncio.new_event_loop()
conn = LMCServerConnector("127.0.0.1", port, loop, CPU())
shape = torch.Size([2, 4, 256, 128]); payload = bytes(range(256)) * (2 * shape.numel() // 256)
k = CacheEngineKey("nettier", 2, 1, 42, torch.bfloat16)
loop.run_until_complete(conn.put(k, Obj(shape, torch.bfloat16, MemoryFormat.KV_2LTD, payload)))
out["conn_exists"] = loop.run_until_complete(conn.exists(k))
got = loop.run_until_complete(conn.get(k))
out["conn_get_same"] = got is not None and bytes(got.byte_array) == payload and got.get_shape() == shape
out["conn_missing_none"] = loop.run_until_complete(conn.get(CacheEngineKey("nettier", 2, 1, 43, torch.bfloat16))) is None
loop.run_until_complete(conn.close())
print("RESULT " + json.dumps(out))
'''


def free_pair():
    for _ in range(50):
        a = socket.socket(); a.bind(("127.0.0.1", 0)); p = a.getsockname()[1]
        b = socket.socket()
        try:
            b.bind(("127.0.0.1", p + 1))
        except OSError:
            a.close(); b.close(); continue
        a.close(); b.close()
        return p
    raise RuntimeError("no free port pair")


def ctl(cmd, port):
    r = subprocess.run([sys.executable, CTL, cmd, "--host", "127.0.0.1", "--port", str(port + 1)], capture_output=True, text=True,
                       timeout=30, env=ENV)
    return r.returncode, json.loads(r.stdout.strip().splitlines()[-1])


@unittest.skipUnless(HAVE_LM, "needs .venv_lmcache (LMCache's protocol module)")
class AgainstARealServer(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.port = free_pair()
        cls.proc = subprocess.Popen([LM, SERVER, "--host", "127.0.0.1", "--port", str(cls.port), "--cap-gb", str(2.5 * (1 << 20) / 1e9)],
                                    stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, env=ENV)
        for _ in range(200):
            try:
                rc, _out = ctl("ping", cls.port)
                if rc == 0:
                    break
            except (ValueError, IndexError):
                pass
            time.sleep(0.2)
        r = subprocess.run([LM, "-c", CHECK, str(cls.port)], capture_output=True, text=True, timeout=180, env=ENV)
        line = [x for x in r.stdout.splitlines() if x.startswith("RESULT ")]
        cls.res = json.loads(line[-1][7:]) if line else {"_error": (r.stdout + r.stderr)[-2000:]}

    @classmethod
    def tearDownClass(cls):
        cls.proc.kill(); cls.proc.wait(timeout=10)
        if cls.proc.stdout:
            cls.proc.stdout.close()

    def test_lmcaches_raw_protocol(self):
        for k in ("health", "exist2", "get2_ok", "get0_fail"):
            self.assertTrue(self.res.get(k), (k, self.res))

    def test_lru_cap_evicts_the_least_recently_used(self):
        for k in ("exist0_evicted", "lru_kept2", "lru_evicted1"):
            self.assertTrue(self.res.get(k), (k, self.res))

    def test_lmcaches_own_lm_client_stores_and_reads_through_it(self):
        for k in ("conn_exists", "conn_get_same", "conn_missing_none"):
            self.assertTrue(self.res.get(k), (k, self.res))

    def test_stats_then_clear(self):
        rc, st = ctl("stats", self.port)
        self.assertEqual(rc, 0, st)
        self.assertGreaterEqual(st["puts"], 5); self.assertGreaterEqual(st["evictions"], 2)
        self.assertGreaterEqual(st["get_hits"], 2); self.assertGreaterEqual(st["get_misses"], 2)
        self.assertLessEqual(st["bytes"], st["cap_bytes"])
        rc, cl = ctl("clear", self.port)
        self.assertEqual(rc, 0, cl); self.assertGreaterEqual(cl["cleared_keys"], 1)
        rc, st2 = ctl("stats", self.port)
        self.assertEqual((st2["keys"], st2["bytes"], st2["clears"]), (0, 0, 1))

    def test_unknown_control_command_is_refused(self):
        with socket.create_connection(("127.0.0.1", self.port + 1), timeout=5) as s:
            s.sendall(b"DROP\n"); reply = json.loads(s.makefile().readline())
        self.assertFalse(reply["ok"])


class TheControlClientNeedsNoLMCache(unittest.TestCase):
    def test_standard_library_only(self):
        with open(CTL) as fh:
            text = fh.read()
        for mod in ("torch", "lmcache"):
            self.assertNotIn(f"import {mod}", text)

    def test_unreachable_server_exits_1(self):
        p = free_pair()
        r = subprocess.run([sys.executable, CTL, "stats", "--host", "127.0.0.1", "--port", str(p)], capture_output=True, text=True,
                           timeout=30, env=ENV)
        self.assertEqual(r.returncode, 1); self.assertFalse(json.loads(r.stdout)["ok"])


if __name__ == "__main__":
    unittest.main()
