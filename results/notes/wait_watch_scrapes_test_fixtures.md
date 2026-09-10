# The live wait_watch keeper alerts on the test suite's fixtures (2026-09-10 07:00)

## What happens
`logs/ARM_ALERT` gained WAIT_SLOW entries at 03:10 and 06:24, both reading
`model=llama-2-7b-hf wait=15.00s over 2000 lookups`. No Llama engine was running at either time --
T66 (the only Llama arm) ended at 02:59, and T61 is Qwen. Both timestamps fall inside a pre-commit
test-suite run, and both report byte-identical numbers, which no real measurement does.

`logs/wait_watch.log` names the cause outright:

    09-10 05:28:40 watching port 8070 (warn 12.8s)     <- T61's real engine
    09-10 06:24:40 watching port 8050 (warn 12.8s)     <- nothing of ours was on 8050
    09-10 06:24:40 WAIT_SLOW model=llama-2-7b-hf wait=15.00 s/lookup over 2000 lookups

## Why, and why neither side is wrong on its own
- `tests/test_wait_watch_discovery.py` binds a REAL http.server on the first free port in 8050-8100
  and serves a fake /metrics carrying llama-2-7b-hf at 2000 lookups / 15.00 s. It has to use a real
  port in that range: discovery is the thing it tests. It correctly points its OWN wait_watch
  instance at a temp WAIT_WATCH_FLAG.
- The PRODUCTION keeper (pid 3424, `wait_watch.sh 120 auto 1200 auto`) rediscovers its port every
  poll, by design -- "engines come and go, and each runner picks its own port" -- scanning
  `:80[0-9][0-9]`. It finds the fixture, cannot tell it from an engine, and writes the real
  logs/ARM_ALERT.

Each is right in isolation. Together they manufacture false production alerts, and a watcher that
cries wolf during every test run is one you stop reading -- which is worse than not having it, and is
the same class of harm as the four guards that reported healthy while doing nothing this week.

## Why the obvious fix does not work
Moving the test out of 8050-8100 defeats its purpose: `find_port()` only scans 80xx, so a fixture
outside that range would not exercise discovery at all. The real engines also live there (T62 on
8056, T61 on 8070, T66 on 8071), so the range cannot simply be split.

## The fix worth making (NOT made yet -- 07:00, deliberately deferred)
Have `find_port()` confirm the listening socket belongs to an engine process rather than to anything
that answers on the right path: `ss -ltnp` reports the owning pid for our own sockets, and the keeper
can require that pid's command line to be the engine. That keeps discovery dynamic while making a
fixture -- or any other stray server -- unable to impersonate an arm.

Deferred rather than done because it edits a keeper that is live, after a night in which I made
several errors of exactly the "looks right, is wrong" kind. It costs nothing to wait: the failure mode
is a false alert during test runs, whose signature is now documented and recognisable at a glance.
