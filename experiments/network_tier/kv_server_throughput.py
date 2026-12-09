"""How fast is a running kv_server.py? PUT then GET objects of one size from N client connections; MB/s (1e6 bytes) of each.

For the disk store (kv_server.py --disk-dir): is the server, the drive or the link the bottleneck? Run it against the server
where it will run, on the drive it will use, before a session. Raw lm:// protocol over plain sockets, one thread a connection,
every object read back and compared byte for byte. Between the PUTs and the GETs it waits until the server has written everything out
(`drop_pending` 0 in STATS), so the GETs are timed against a settled drive. Needs LMCache's Python (the protocol module):

    .venv_lmcache/bin/python3 experiments/network_tier/kv_server_throughput.py --host 127.0.0.1 --port 65432 --mb 16 --objects 64 --clients 2

It leaves its objects in the server (keys of model "kvthroughput"); CLEAR the server afterwards. Prints one JSON line.
"""
import argparse
import json
import os
import socket
import sys
import threading
import time

import torch
from lmcache.utils import CacheEngineKey
from lmcache.v1.memory_management import MemoryFormat
from lmcache.v1.protocol import ClientCommand, ClientMetaMessage, ServerMetaMessage, ServerReturnCode

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import kv_server_ctl  # noqa: E402

EMPTY = torch.Size([0, 0, 0, 0])


def recv_into(sock, view):
    got = 0
    while got < len(view):
        k = sock.recv_into(view[got:])
        if not k:
            raise EOFError("the server closed the connection")
        got += k


def key(client, i):
    return CacheEngineKey("kvthroughput", 1, client, i, torch.bfloat16)


def client(host, port, cid, blobs, phase, out, start):
    s = socket.create_connection((host, port)); s.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
    head = bytearray(ServerMetaMessage.packlength()); body = bytearray(max(len(b) for b in blobs)); bad = 0
    start.wait()
    t0 = time.perf_counter()
    for i, blob in enumerate(blobs):
        if phase == "put":
            s.sendall(ClientMetaMessage(ClientCommand.PUT, key(cid, i), len(blob), MemoryFormat(1), torch.bfloat16,
                                        torch.Size([len(blob)])).serialize())
            s.sendall(blob)
        else:
            s.sendall(ClientMetaMessage(ClientCommand.GET, key(cid, i), 0, MemoryFormat(1), torch.float16, EMPTY).serialize())
            recv_into(s, memoryview(head))
            m = ServerMetaMessage.deserialize(bytes(head))
            if m.code != ServerReturnCode.SUCCESS or m.length != len(blob):
                bad += 1
                continue
            v = memoryview(body)[:m.length]
            recv_into(s, v)
            if body != blob:                  # all objects are one size, so the whole buffer is the object (a memcmp)
                bad += 1
    if phase == "put":      # a PUT has no reply: an EXIST on the same connection is answered after every PUT before it is stored
        s.sendall(ClientMetaMessage(ClientCommand.EXIST, key(cid, len(blobs) - 1), 0, MemoryFormat(1), torch.float16, EMPTY).serialize())
        recv_into(s, memoryview(head))
    out[cid] = (time.perf_counter() - t0, bad)
    s.close()


def run(host, port, clients, blobs, phase):
    out, start = {}, threading.Event()
    ts = [threading.Thread(target=client, args=(host, port, c, blobs, phase, out, start)) for c in range(clients)]
    for t in ts:
        t.start()
    t0 = time.perf_counter(); start.set()
    for t in ts:
        t.join()
    wall = time.perf_counter() - t0
    total = clients * sum(len(b) for b in blobs)
    return {"mb_s": round(total / 1e6 / wall, 1), "seconds": round(wall, 3), "bad": sum(b for _, b in out.values()) + clients - len(out)}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=65432)
    ap.add_argument("--ctl-port", type=int, default=0, help="default: port + 1")
    ap.add_argument("--mb", type=float, default=16.0, help="object size, MiB")
    ap.add_argument("--objects", type=int, default=64, help="objects per client")
    ap.add_argument("--clients", type=int, default=1)
    ap.add_argument("--settle-s", type=float, default=120.0, help="longest wait for the server's write-out before the GETs")
    a = ap.parse_args(argv)
    ctl = a.ctl_port or a.port + 1
    n = int(a.mb * (1 << 20))
    blobs = [os.urandom(n) for _ in range(min(a.objects, 8))]         # 8 different random objects, cycled
    blobs = [blobs[i % len(blobs)] for i in range(a.objects)]
    s0 = kv_server_ctl.call("stats", a.host, ctl)
    put = run(a.host, a.port, a.clients, blobs, "put")
    t0 = time.time(); settle = None; slow_w = 0.0
    while time.time() - t0 < a.settle_s:
        st = kv_server_ctl.call("stats", a.host, ctl)
        slow_w = max(slow_w, st.get("slowest_write_ms", 0.0))       # STATS resets the slowest read / write: keep the largest seen
        if not st.get("drop_pending"):
            settle = round(time.time() - t0, 2)
            break
        time.sleep(0.05)
    get = run(a.host, a.port, a.clients, blobs, "get")
    s1 = kv_server_ctl.call("stats", a.host, ctl)
    out = {"object_bytes": n, "objects_per_client": a.objects, "clients": a.clients, "put": put, "get": get,
           "write_out_settled_s": settle, "store": s1.get("store", "memory"), "bypass": s1.get("bypass"),
           "evictions": s1["evictions"] - s0["evictions"]}
    if s1.get("store") == "disk":
        rs = s1["read_seconds"] - s0["read_seconds"]
        out.update(disk_read_mb_s_per_request=round((s1["read_bytes"] - s0["read_bytes"]) / 1e6 / rs, 1) if rs > 0 else None,
                   slowest_read_ms=s1["slowest_read_ms"], slowest_write_ms=max(slow_w, s1["slowest_write_ms"]),
                   read_errors=s1["read_errors"], write_errors=s1["write_errors"])
    print(json.dumps(out))
    return 0 if not (put["bad"] or get["bad"]) else 1


if __name__ == "__main__":
    sys.exit(main())
