"""4A analysis: per-regime paired deltas and regret vs the clairvoyant.

Usage: analyze_4a.py BASE.json ARM.json [ARM2.json ...] --truth TRUTH.json

Every arm must share BASE's schedule seed (identical offered load); the
paired per-index delta is then policy effect + noise, nothing else. Regime
labels come from the generator's truth sidecar -- analysis-only input,
no policy ever saw it.

Output per arm: mean delta overall and per regime, warm counts/costs from
the sidecar if present, and (once a clair arm is included) the regret table:
    regret(arm, regime) = mean_delta(clair, regime) - mean_delta(arm, regime)
with the minimax row = max over regimes. The 4A headline is whether any
adaptive arm's minimax regret undercuts every fixed rule's.
"""
import json
import math
import statistics as st
import sys


def load(path):
    rows = json.load(open(path))["results"]
    return {r["index"]: r["ttft"] for r in rows
            if r.get("error") is None and r.get("ttft") is not None}


def main(argv):
    if "--truth" not in argv:
        sys.exit("need --truth TRUTH.json (regime labels from generator)")
    ti = argv.index("--truth")
    truth = json.load(open(argv[ti + 1]))
    paths = [a for a in argv[:ti] + argv[ti + 2:]]
    base_path, arm_paths = paths[0], paths[1:]

    base = load(base_path)
    regimes = sorted(set(truth) - {None})
    table = {}   # arm -> {regime -> (mean_ms, n)}

    for path in arm_paths:
        cur = load(path)
        common = sorted(set(base) & set(cur))
        deltas = {i: 1000.0 * (base[i] - cur[i]) for i in common}
        overall = st.mean(deltas.values())
        se = st.stdev(deltas.values()) / math.sqrt(len(deltas))
        tag = path.rsplit("/", 1)[-1].removesuffix(".json")
        print(f"\n=== {tag}: n={len(common)} overall {overall:+.0f}ms "
              f"(se {se:.0f})")
        table[tag] = {}
        for rg in regimes:
            ds = [d for i, d in deltas.items() if truth[i] == rg]
            if len(ds) < 2:
                continue
            m = st.mean(ds)
            table[tag][rg] = (m, len(ds))
            print(f"  {rg:<6} {m:+7.0f}ms  (n={len(ds)}, "
                  f"se {st.stdev(ds)/math.sqrt(len(ds)):.0f})")

    clair = next((t for t in table if t.startswith("clair")
                  or "_clair" in t), None)
    if clair:
        print(f"\n=== regret vs {clair} (ms; minimax = worst regime) ===")
        for tag, per in table.items():
            if tag == clair:
                continue
            regs = {rg: table[clair][rg][0] - per[rg][0]
                    for rg in per if rg in table[clair]}
            if regs:
                worst = max(regs, key=regs.get)
                cells = "  ".join(f"{rg}={v:+.0f}" for rg, v in regs.items())
                print(f"{tag:<28} {cells}  minimax={regs[worst]:+.0f} "
                      f"({worst})")


if __name__ == "__main__":
    main(sys.argv[1:])
