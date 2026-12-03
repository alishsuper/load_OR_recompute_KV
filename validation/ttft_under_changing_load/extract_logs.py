"""Extract every per-request decision from the engine's log of one arm into CSV files a reader can open next to the result file.

    python3 validation/ttft_under_changing_load/extract_logs.py SERVE_LOG [SERVE_LOG ...] --out DIR

For a log logs/serve_lmcache_<arm>.log it writes DIR/<arm>/:
  decisions.csv   one row per decision 1 (RLKV-DEC): at admission, how much of the request's cached prefix to load (cut) and
                  from where -- the prices it compared (t_load_ms, t_rec_ms), the measured inputs (p_us: the GPU's recompute
                  price per token; rC_mbps / rS_mbps: the CPU and SSD rates; waitS_ms: the SSD's wait) and the request's hit
                  (hits tokens; hC / hS: chunks in CPU memory / on the SSD);
  preloads.csv    one row per decision 2 lookup at arrival (RLKV-PF): the hit found, the queue ahead, the predicted wait;
  promotions.csv  one row per preload a worker carried out (RLKV-PF-W): chunks read from the SSD, bytes, milliseconds, per GPU rank;
  admits.csv      one row per admission attempt (RLKV-ADMIT): the request's wait in line.
Every row carries `index`, the client's request number (the client names request i "rlkv<i, 6 digits>"), which is the
`index` of the same request in results/prefetch_ceiling/<arm>.json -- so each decision joins to its TTFT. A request can
have more than one row (an admission retried after preemption); `seq` keeps the log's order. Standard library only; the logs
are read line by line (each is ~30 MB).
"""
import argparse
import csv
import os
import re
import sys

KINDS = (("RLKV-DEC ", "decisions"), ("RLKV-PF-W req=", "promotions"), ("RLKV-PF req=", "preloads"), ("RLKV-ADMIT ", "admits"))
INDEX = re.compile(r"rlkv(\d{6})")
PROC = re.compile(r"^\((\w+)(?: pid=\d+)?\)")
KV = re.compile(r"(\w+)=(\S+)")


def parse_line(line):
    """(kind, row) for a decision line, else None. The row: the key=value fields after the tag, the client index, the process."""
    for tag, kind in KINDS:
        at = line.find(tag)
        if at < 0:
            continue
        if kind == "preloads" and line.find("RLKV-PF-W", at) == at:
            continue
        row = dict(KV.findall(line[at + len(tag.split()[0]):]))
        if "req" not in row:
            return None                              # a warning line that shares the tag ("promote failed ...")
        m = INDEX.search(row["req"])
        row["index"] = int(m.group(1)) if m else ""
        p = PROC.match(line)
        row["process"] = p.group(1) if p else ""
        return kind, row
    return None


def extract(log_path, out_dir):
    arm = os.path.basename(log_path)
    arm = arm[len("serve_lmcache_"):] if arm.startswith("serve_lmcache_") else arm
    arm = arm.split(".log")[0]
    rows = {kind: [] for _, kind in KINDS}
    with open(log_path, errors="replace") as f:
        for seq, line in enumerate(f):
            got = parse_line(line)
            if got:
                kind, row = got
                row["seq"] = seq
                rows[kind].append(row)
    dest = os.path.join(out_dir, arm)
    os.makedirs(dest, exist_ok=True)
    counts = {}
    for kind, rs in rows.items():
        lead = ["index", "seq", "process", "req"]
        rest = []
        for r in rs:
            for k in r:
                if k not in lead and k not in rest:
                    rest.append(k)
        with open(os.path.join(dest, kind + ".csv"), "w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=lead + rest, restval="")
            w.writeheader()
            w.writerows(rs)
        counts[kind] = len(rs)
    return arm, counts


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("logs", nargs="+")
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    for p in a.logs:
        arm, counts = extract(p, a.out)
        print(arm, " ".join(f"{k}={v}" for k, v in counts.items()))
    return 0


if __name__ == "__main__":
    sys.exit(main())
