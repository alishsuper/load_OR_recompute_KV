#!/usr/bin/env python3
"""A LIGHT load for bench_client's index-locked schedule (T144, 2026-10-06): one request in flight, a pause opened at every index.

    tools/mk_light_sched.py PAUSE_S [N=4800] [TAG=light_p<PAUSE_S>]   ->  data/sched/<TAG>.json and <TAG>_truth.json

Every schedule so far (mk_stoch_sched.py) varies the number of requests in flight between 1 and 8 / 16 / 32; none leaves the
tier's drive idle when a load arrives. This one does: one worker for every index, and a pause of PAUSE_S seconds at every
index. The client opens the pause for index i as soon as the cursor reaches i -- that is, when request i-1 has been ISSUED
(a polling worker finds it within 0.3 s) -- and the single worker claims i when it has finished i-1 AND the pause is over.
So requests are issued max(the previous request's duration, PAUSE_S + ~0.3 s) apart: with 8 s, a request that took 2 s
leaves the engine and the drive about 6 s to store what it computed before the next one starts.

The schedule is a pure function of the request index, like the stochastic ones (per-index pairing across arms survives).
"""
import json
import os
import sys


def build(pause_s, n):
    return ({"seed": 0, "n": n, "pause_s_every_index": pause_s,
             "segments": [{"start": 0, "count": n, "workers": 1, "regime": "light"}],
             "pauses": [{"at_index": i, "seconds": pause_s} for i in range(1, n)],
             "regimes": {"light": {"workers": 1, "count": [n, n], "weight": 1.0}}, "pause_p": 1.0, "pause_s": [pause_s, pause_s]},
            ["light"] * n)


def main(argv):
    if len(argv) < 2:
        print(__doc__); return 2
    pause_s = float(argv[1]); n = int(argv[2]) if len(argv) > 2 else 4800
    tag = argv[3] if len(argv) > 3 else "light_p%g" % pause_s
    if not (0 < pause_s <= 120 and n > 0):
        print("PAUSE_S must be within (0, 120] seconds and N positive"); return 2
    sched, truth = build(pause_s, n)
    os.makedirs("data/sched", exist_ok=True)
    with open(f"data/sched/{tag}.json", "w") as fh:
        json.dump(sched, fh)
    with open(f"data/sched/{tag}_truth.json", "w") as fh:
        json.dump(truth, fh)
    print(f"data/sched/{tag}.json: {n} indices, one in flight, a pause of {pause_s:g} s opened at every index")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
