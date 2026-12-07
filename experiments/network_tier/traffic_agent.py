#!/usr/bin/env python3
"""The competing traffic's agent for the twin topology (T280, 12-07). Standard library only.

In the three-switch topology (experiments/network_tier/setup_twin_topology.sh) the competing flows run between two namespaces,
ndx2 -> ndx1, so that they cross ONLY the middle link. Entering a namespace needs root, and an experiment's runner is not root.
So the root setup starts this agent once, as the user, INSIDE ndx2; afterwards the runner steers it with one small control file:

    off                          no competing flow
    on <flows>                   <flows> parallel TCP flows towards the server, until told otherwise
    onoff <flows> <on_s> <off_s> the same flows for <on_s> seconds, nothing for <off_s> seconds, repeating (starts with "on")

    echo "on 8" > /dev/shm/rlkv_twin_traffic.cmd.tmp && mv /dev/shm/rlkv_twin_traffic.cmd.tmp /dev/shm/rlkv_twin_traffic.cmd

The agent reads the file every --poll seconds and starts or stops ONE client (iperf3 -c <server> -P <flows>; --client replaces
the command, tests supply a fake). A command takes effect when the file's TEXT changes; the file's modification time is only a
heartbeat: a command other than "off" whose file has not been written or touched for --stale-s seconds is treated as "off" (its
writer died), so a dead runner cannot leave the link loaded. A missing or unreadable file, or a text that is not one of the three
commands, is "off" too (the status says why).

It writes two files beside the control file:
    <status>          one JSON object, replaced atomically every second and at every switch: {"t", "agent_pid", "cmd", "mode",
                      "state": "on" | "off", "flows", "client_pid", "n_switches", "last_switch_t", "note"}
    <status>.events   one JSON line for EVERY switch of the traffic, appended: {"t": <epoch when the client was started, or when
                      it had gone>, "state": "on" | "off", "flows", "cmd", "why": "command" | "cycle" | "stale" | "died" | "restart" |
                      "exit"}; a new command that switches nothing (off -> off, or on N -> onoff N ...) leaves a line too, with
                      the state unchanged and why = "command-only", so a reader knows which command each stretch belongs to
A client that dies while it should run is restarted (why = "died" for the off, then a new "on"), at most once every 2 s.
SIGTERM / SIGINT: the client is stopped, the last event and status are written, exit 0.

    python3 experiments/network_tier/traffic_agent.py --server 10.78.0.3 --port 5301 [--cores 40-43]
"""
import argparse
import json
import os
import shlex
import signal
import subprocess
import sys
import time

CMD_DEFAULT = "/dev/shm/rlkv_twin_traffic.cmd"
STATUS_DEFAULT = "/dev/shm/rlkv_twin_traffic.status"
CLIENT_DEFAULT = "iperf3 -c {server} -p {port} -P {flows} -t 86400"
MAX_FLOWS = 64


def parse_command(text):
    """'off' -> ('off',); 'on 8' -> ('on', 8); 'onoff 8 20 20' -> ('onoff', 8, 20.0, 20.0). Anything else raises ValueError."""
    parts = (text or "").split()
    if parts == ["off"]:
        return ("off",)
    if len(parts) == 2 and parts[0] == "on":
        flows = int(parts[1])
        if not 1 <= flows <= MAX_FLOWS:
            raise ValueError("flows must be 1..%d, not %d" % (MAX_FLOWS, flows))
        return ("on", flows)
    if len(parts) == 4 and parts[0] == "onoff":
        flows, on_s, off_s = int(parts[1]), float(parts[2]), float(parts[3])
        if not 1 <= flows <= MAX_FLOWS:
            raise ValueError("flows must be 1..%d, not %d" % (MAX_FLOWS, flows))
        if on_s <= 0 or off_s <= 0:
            raise ValueError("on_s and off_s must be positive")
        return ("onoff", flows, on_s, off_s)
    raise ValueError("not a command: %r (off | on <flows> | onoff <flows> <on_s> <off_s>)" % (text or "").strip()[:80])


def wanted(cmd, since, now):
    """Should the client run now? `since` is when this command was first seen (the on-off cycle starts there, with "on")."""
    if cmd[0] == "on":
        return True
    if cmd[0] == "onoff":
        return ((now - since) % (cmd[2] + cmd[3])) < cmd[2]
    return False


def write_atomic(path, obj):
    tmp = "%s.%d.tmp" % (path, os.getpid())
    with open(tmp, "w") as fh:
        json.dump(obj, fh)
    os.replace(tmp, path)


class Agent:
    def __init__(self, cmd_file, status_file, events_file, client, server, port, cores="", poll=0.2, stale_s=30.0):
        self.cmd_file, self.status_file, self.events_file = cmd_file, status_file, events_file
        self.client, self.server, self.port, self.cores = client, server, port, cores
        self.poll, self.stale_s = poll, stale_s
        self.text = None            # the control file's text as last applied
        self.cmd = ("off",)
        self.cmd_text = "off"       # the command in force, as written in the file ("off" when the file is absent, bad or stale)
        self.since = 0.0
        self.note = "no command yet"
        self.proc = None
        self.flows = 0
        self.n_switches = 0
        self.last_switch_t = None
        self.backoff_until = 0.0    # no restart before this (monotonic) after the client died or failed to start
        self.stop_now = False

    # ---- the client
    def argv(self, flows):
        a = shlex.split(self.client.format(server=self.server, port=self.port, flows=flows))
        return (["taskset", "-c", self.cores] + a) if self.cores else a

    def event(self, state, why, switch=True):
        t = time.time()
        if switch:
            self.n_switches += 1; self.last_switch_t = t
        with open(self.events_file, "a") as fh:
            fh.write(json.dumps({"t": round(t, 3), "state": state, "flows": self.flows, "cmd": self.cmd_text,
                                 "why": why}) + "\n")
        self.status()

    def start(self, flows, why):
        self.flows = flows
        try:
            self.proc = subprocess.Popen(self.argv(flows), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                         stderr=subprocess.DEVNULL, start_new_session=True)
        except OSError as exc:
            self.proc = None; self.note = "the client did not start: %r" % (exc,)
            self.backoff_until = time.monotonic() + 2.0
            return
        self.event("on", why)

    def stop(self, why):
        p, self.proc = self.proc, None
        if p is None:
            return
        for sig, wait in ((signal.SIGTERM, 2.0), (signal.SIGKILL, 2.0)):
            if p.poll() is not None:
                break
            try:
                os.killpg(p.pid, sig)
            except OSError:
                pass
            try:
                p.wait(timeout=wait)
            except subprocess.TimeoutExpired:
                pass
        self.event("off", why)

    # ---- the control file
    def read_command(self, now):
        """(command tuple, text, note): the file's command, or off with the reason."""
        try:
            st = os.stat(self.cmd_file)
            with open(self.cmd_file) as fh:
                text = fh.read(200).strip()
        except OSError:
            return ("off",), None, "no control file"
        try:
            cmd = parse_command(text)
        except ValueError as exc:
            return ("off",), text, "bad command: %s" % exc
        if cmd[0] != "off" and now - st.st_mtime > self.stale_s:
            return ("off",), text + " (stale)", "the command is older than %.0f s (its writer is gone): off" % self.stale_s
        return cmd, text, ""

    def status(self):
        alive = self.proc is not None and self.proc.poll() is None
        write_atomic(self.status_file, {
            "t": round(time.time(), 3), "agent_pid": os.getpid(), "cmd": self.cmd_text, "mode": self.cmd[0],
            "state": "on" if alive else "off", "flows": self.flows if alive else 0, "client_pid": self.proc.pid if alive else None,
            "n_switches": self.n_switches, "last_switch_t": self.last_switch_t, "note": self.note})

    def step(self):
        now = time.time()
        cmd, text, note = self.read_command(now)
        new, before = text != self.text, self.n_switches
        why = "cycle" if self.cmd[0] == "onoff" else "restart"
        if text != self.text:                                   # a new command (or the same one gone stale / come back)
            self.text, self.cmd, self.since, self.note = text, cmd, now, note
            self.cmd_text = " ".join(text.split()) if (text and not note) else "off"
            why = "stale" if "(stale)" in (text or "") else "command"
            self.backoff_until = 0.0
            if self.proc is not None and (cmd[0] == "off" or cmd[1] != self.flows):
                self.stop(why)
            self.status()
        if self.proc is not None and self.proc.poll() is not None:     # the client died by itself
            self.proc.wait(); self.proc = None; self.backoff_until = time.monotonic() + 2.0; self.event("off", "died")
        want = wanted(self.cmd, self.since, now)
        if want and self.proc is None:
            if time.monotonic() >= self.backoff_until:
                self.start(self.cmd[1], why)
        elif not want and self.proc is not None:
            self.stop(why)
        if new and self.n_switches == before:                   # a new command that switched nothing: a marker for the readers
            self.event("on" if self.proc is not None else "off", "command-only", switch=False)

    def run(self):
        def on_signal(signum, frame):  # noqa: ARG001
            self.stop_now = True
        signal.signal(signal.SIGTERM, on_signal); signal.signal(signal.SIGINT, on_signal)
        last_status = 0.0
        while not self.stop_now:
            self.step()
            if time.monotonic() - last_status >= 1.0:
                self.status(); last_status = time.monotonic()
            time.sleep(self.poll)
        self.stop("exit")
        self.cmd = ("off",); self.cmd_text = "off"; self.note = "the agent stopped"
        self.status()
        return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--cmd-file", default=CMD_DEFAULT, help="the control file (default %(default)s)")
    ap.add_argument("--status-file", default=STATUS_DEFAULT, help="the status file; its events go to <status>.events")
    ap.add_argument("--server", default="10.78.0.3", help="the iperf3 server's address (ndx1)")
    ap.add_argument("--port", type=int, default=5301)
    ap.add_argument("--client", default=CLIENT_DEFAULT, help="the client's command; {server} {port} {flows} are filled in")
    ap.add_argument("--cores", default="", help="pin the client with taskset -c (e.g. 40-43); empty = no pinning")
    ap.add_argument("--poll", type=float, default=0.2, help="seconds between reads of the control file")
    ap.add_argument("--stale-s", type=float, default=30.0, help="a command not written or touched for this long is 'off'")
    a = ap.parse_args(argv)
    if a.poll <= 0 or a.stale_s <= 0:
        ap.error("--poll and --stale-s must be positive")
    return Agent(a.cmd_file, a.status_file, a.status_file + ".events", a.client, a.server, a.port, a.cores, a.poll, a.stale_s).run()


if __name__ == "__main__":
    sys.exit(main())
