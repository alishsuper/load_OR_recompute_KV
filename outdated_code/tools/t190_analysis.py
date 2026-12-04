#!/usr/bin/env python3
"""T190 -- the rule against never-load and LMCache as shipped on Llama-3 and Llama-2, under the Mooncake conversation trace.

    tools/t190_analysis.py --phase llama3 lm_r0 lm_v0
    tools/t190_analysis.py --phase llama  lm_t0 lm_u0

REGISTERED 2026-10-21, before any arm ran (docs/notes/t190_trace_two_models_2026-10-21.md).

  T182's reading on the two other models: per session, three arms (scripts/t190_trace_two_models.sh): never-load (n), the rule (z),
  LMCache as shipped (a); the trace re-tokenized for the serving model (mcconv1500t on Llama-3, mcconv1500l on Llama-2), 1,500
  requests replayed open-loop at the trace's arrivals x the manifest's time scale (a mean offered rate of 0.9 requests/s on Llama-3,
  0.55 on Llama-2: each model's busy-load throughput), B = 4, disk on, our copy. Per request joined by id, ms. The BETTER fixed
  policy in a session is the one with the lower mean TTFT.
  (1) "The rule matches the better fixed policy": CONFIRMS if (the rule - the better) <= +300 ms in both sessions; REFUTES if
      > +300 ms in both; INCONCLUSIVE otherwise.
  (2) "The rule beats the worse fixed policy": CONFIRMS if (the rule - the worse) < -300 ms in both sessions; REFUTES if >= -300 in
      both; INCONCLUSIVE otherwise.
  Reported: the better fixed policy per session against the busy-load one (Llama-3: as shipped, T177; Llama-2: never-load, T167),
  the P95s, the rule's decisions. VALID per arm: T182's checks (>= 1,350 answers of 1,500, the fix's banner, never-load at 8,192,
  as shipped without the rule, not stopped by its effect gate).
"""
import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import t182_analysis as T2  # noqa: E402  (the trace reading; its LETTER is set per phase below)

REGISTRATION = __doc__.split("REGISTERED", 1)[1].strip()
LETTER = {"llama3": "t", "llama": "l"}
BUSY_BETTER = {"llama3": "as shipped", "llama": "never-load"}      # T177 / T167 at the busy load, our synthetic workload


def report(prefixes, phase, root=None, out=print):
    out(f"T190 REGISTRATION: {REGISTRATION.splitlines()[0]}")
    out(f"######## {phase}: the trace on {'Llama-3' if phase == 'llama3' else 'Llama-2'} (arms {LETTER[phase]}n / {LETTER[phase]}z / {LETTER[phase]}a, state mc)")
    T2.LETTER = LETTER[phase]
    res = T2.report(prefixes, root, out)
    out(f"The better fixed policy at the busy load on our workload ({BUSY_BETTER[phase]}; T177 / T167) is reported beside the trace's, never judged.")
    return res


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("prefixes", nargs="+")
    ap.add_argument("--phase", choices=("llama3", "llama"), required=True)
    ap.add_argument("--root", default=None)
    a = ap.parse_args(argv)
    report(a.prefixes, a.phase, a.root)
    return 0


if __name__ == "__main__":
    sys.exit(main())
