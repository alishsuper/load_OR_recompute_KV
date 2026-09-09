#!/usr/bin/env python3
"""Run the suite across processes, because the serial one costs 5.5 minutes on every commit (2026-09-09).

WHY. The pre-commit hook runs all 1,678 tests before every commit, and on 09-09 that was about twenty-five commits
-- over two hours of waiting, which dwarfs every other cost in the workflow. The gate itself earns its keep (a tier
fixture sat red since T21 when only touched modules ran, and the full suite caught three real bugs on 09-09 alone),
so the answer is to make it fast rather than to weaken it.

THE UNIT IS THE FILE. 71 of the 156 test files touch shared paths -- logs/, results/, fixed /tmp names -- so methods
within a file may share fixtures and must stay together. Files that genuinely collide go in SERIAL_FIRST and run
one at a time before the pool starts; that list is derived by comparing a parallel run against a serial one, not
guessed.

TRUSTWORTHINESS IS THE WHOLE POINT. A fast suite that misses a failure is worse than a slow one, so this reports the
same pass/fail verdict as `unittest discover` or it is a defect: --verify runs both and refuses to differ.
"""
from __future__ import annotations

import argparse
import concurrent.futures as cf
import os
import re
import subprocess
import sys
import time

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PY = os.path.join(REPO, ".venv", "bin", "python3")

# Files that must not share the machine with another test file. Empty until measured -- see --verify.
SERIAL_FIRST: list[str] = []

_COUNT = re.compile(r"^Ran (\d+) tests?", re.M)


def modules():
    names = []
    for f in sorted(os.listdir(os.path.join(REPO, "tests"))):
        if f.startswith("test_") and f.endswith(".py"):
            names.append("tests." + f[:-3])
    return names


def run_one(mod):
    t0 = time.time()
    # Invoke it the way `discover -s tests` does. Four files import helper modules that live in tests/ (rl_env2,
    # rl_train, ...), which discover puts on sys.path and `-m unittest tests.test_x` does not -- my first version
    # reported them as failures and I briefly took that for a suite that had been hiding them. It had not.
    env = dict(os.environ, PYTHONPATH=os.path.join(REPO, "tests") + os.pathsep + os.environ.get("PYTHONPATH", ""))
    p = subprocess.run([PY, "-W", "ignore", "-m", "unittest", "-q", mod],
                       cwd=REPO, capture_output=True, text=True, env=env)
    out = p.stdout + p.stderr
    m = _COUNT.search(out)
    return {"mod": mod, "rc": p.returncode, "n": int(m.group(1)) if m else 0,
            "secs": time.time() - t0, "out": out}


def run_all(jobs):
    mods = modules()
    serial = [m for m in mods if m in SERIAL_FIRST]
    pooled = [m for m in mods if m not in SERIAL_FIRST]
    results = [run_one(m) for m in serial]
    with cf.ThreadPoolExecutor(max_workers=jobs) as ex:
        results.extend(ex.map(run_one, pooled))
    return results


def report(results, elapsed, jobs):
    total = sum(r["n"] for r in results)
    bad = [r for r in results if r["rc"] != 0]
    for r in bad:
        print(f"--- {r['mod']} ---")
        for line in r["out"].splitlines():
            if line.startswith(("FAIL:", "ERROR:", "AssertionError")):
                print("  " + line[:160])
    slow = sorted(results, key=lambda r: -r["secs"])[:3]
    print(f"Ran {total} tests in {elapsed:.1f}s across {jobs} jobs "
          f"({len(results)} files; slowest: " + ", ".join(f"{r['mod'].split('.')[-1]} {r['secs']:.0f}s" for r in slow) + ")")
    print("OK" if not bad else f"FAILED ({len(bad)} file(s): {', '.join(r['mod'] for r in bad)})")
    return 0 if not bad else 1


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--jobs", type=int, default=max(2, min(12, (os.cpu_count() or 4) // 4)))
    ap.add_argument("--verify", action="store_true",
                    help="also run the serial suite and refuse to differ from it")
    a = ap.parse_args()

    t0 = time.time()
    results = run_all(a.jobs)
    rc = report(results, time.time() - t0, a.jobs)

    if a.verify:
        print("\nverifying against the serial runner...")
        t1 = time.time()
        p = subprocess.run([PY, "-W", "ignore", "-m", "unittest", "discover", "-s", "tests", "-q"],
                           cwd=REPO, capture_output=True, text=True)
        serial_rc = 0 if p.returncode == 0 else 1
        m = _COUNT.search(p.stdout + p.stderr)
        serial_n = int(m.group(1)) if m else -1
        par_n = sum(r["n"] for r in results)
        print(f"  serial: {serial_n} tests, rc={serial_rc}, {time.time()-t1:.1f}s")
        print(f"  parallel: {par_n} tests, rc={rc}")
        if serial_rc != rc or serial_n != par_n:
            print("  MISMATCH -- the parallel runner is NOT trustworthy and must not gate commits.")
            print("  A file that passes serially and fails in the pool belongs in SERIAL_FIRST.")
            return 2
        print("  agree.")
    return rc


if __name__ == "__main__":
    sys.exit(main())
