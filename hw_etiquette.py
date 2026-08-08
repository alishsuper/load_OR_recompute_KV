"""
Shared-hardware pre-flight and mid-run check. See rl-kv-cache-tiering-spec.md,
"Shared-Hardware Etiquette" — this is a mandatory precondition before any
script in this project touches GPU 0, pins DRAM, or writes SSD-tier data.

Stdlib-only by design (no psutil/torch dependency) so it can run before the
project venv even has vLLM installed, and so it stays cheap to call
repeatedly during long RL training runs.
"""
from __future__ import annotations

import contextlib
import glob
import logging
import os
import shutil
import subprocess
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

from config.hw_scope import (
    DISK_FREE_FLOOR_BYTES,
    DRAM_SAFETY_MARGIN_BYTES,
    DRAM_THROTTLE_FRACTION,
    DRAM_TIER_CEILING_FRACTION,
    GPU_INDEX,
)

LOG_PATH = Path(__file__).parent / "logs" / "hw_etiquette.log"
LOG_PATH.parent.mkdir(exist_ok=True)

logger = logging.getLogger("hw_etiquette")
logger.setLevel(logging.INFO)
if not logger.handlers:
    handler = logging.FileHandler(LOG_PATH)
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    logger.addHandler(handler)
    logger.addHandler(logging.StreamHandler())


class EtiquetteViolation(RuntimeError):
    """Raised when a hard abort condition is hit (e.g. foreign GPU process)."""


@dataclass
class CheckResult:
    verdict: str  # "pass" | "throttle" | "abort"
    detail: str
    dram_budget_bytes: int | None = None


# ---- GPU ---------------------------------------------------------------

def _run(cmd: list[str]) -> str:
    return subprocess.run(cmd, capture_output=True, text=True, check=True).stdout


def check_gpu(gpu_index: int = GPU_INDEX) -> CheckResult:
    try:
        out = _run([
            "nvidia-smi",
            f"--id={gpu_index}",
            "--query-compute-apps=pid,used_memory",
            "--format=csv,noheader,nounits",
        ])
    except (subprocess.CalledProcessError, FileNotFoundError) as e:
        return CheckResult("abort", f"could not query nvidia-smi: {e}")

    my_uid = os.getuid()
    foreign = []
    for line in out.strip().splitlines():
        if not line.strip():
            continue
        pid_str, mem_str = (p.strip() for p in line.split(","))
        try:
            owner_uid = os.stat(f"/proc/{pid_str}").st_uid
        except FileNotFoundError:
            continue  # process exited between query and stat
        if owner_uid != my_uid:
            foreign.append((pid_str, mem_str, owner_uid))

    if foreign:
        detail = f"GPU {gpu_index} has foreign process(es): {foreign}"
        return CheckResult("abort", detail)
    return CheckResult("pass", f"GPU {gpu_index} clear of foreign processes")


# ---- DRAM ----------------------------------------------------------------

def _read_meminfo() -> dict[str, int]:
    info = {}
    with open("/proc/meminfo") as f:
        for line in f:
            key, val = line.split(":", 1)
            info[key] = int(val.strip().split()[0]) * 1024  # kB -> bytes
    return info


def check_dram() -> CheckResult:
    info = _read_meminfo()
    total = info["MemTotal"]
    available = info["MemAvailable"]

    ceiling = int(total * DRAM_TIER_CEILING_FRACTION)
    budget = min(ceiling, available - DRAM_SAFETY_MARGIN_BYTES)

    # What this machine would grant with nobody else on it. Throttle compares
    # against THIS, not against `ceiling`: once DRAM_TIER_CEILING_FRACTION is
    # 1.0 the ceiling is MemTotal, so `budget < ceiling` is true whenever any
    # process anywhere holds a single byte, and the check would throttle
    # permanently while telling us nothing.
    idle_budget = min(ceiling, total - DRAM_SAFETY_MARGIN_BYTES)

    if budget <= 0:
        return CheckResult(
            "abort",
            f"no safe DRAM budget: available={available/1e9:.1f}GB, "
            f"safety_margin={DRAM_SAFETY_MARGIN_BYTES/1e9:.1f}GB",
            dram_budget_bytes=0,
        )
    if budget < idle_budget * DRAM_THROTTLE_FRACTION:
        return CheckResult(
            "throttle",
            f"DRAM budget shrunk below idle capacity: {budget/1e9:.1f}GB "
            f"(idle would allow {idle_budget/1e9:.1f}GB) — another process "
            f"is using memory",
            dram_budget_bytes=budget,
        )
    return CheckResult(
        "pass", f"DRAM budget {budget/1e9:.1f}GB", dram_budget_bytes=budget
    )


# ---- CPU -------------------------------------------------------------

def check_cpu(load_threshold_frac: float = 0.5) -> CheckResult:
    load1, _, _ = os.getloadavg()
    ncpu = os.cpu_count() or 1
    frac = load1 / ncpu
    if frac > load_threshold_frac:
        return CheckResult(
            "throttle",
            f"load1={load1:.2f} across {ncpu} threads ({frac:.0%}) — "
            "run CPU-heavy steps under nice/cpuset",
        )
    return CheckResult("pass", f"load1={load1:.2f} across {ncpu} threads ({frac:.0%})")


# ---- Disk ------------------------------------------------------------

def check_disk(path: str = "/") -> CheckResult:
    free = shutil.disk_usage(path).free
    if free < DISK_FREE_FLOOR_BYTES:
        return CheckResult(
            "abort",
            f"free disk {free/1e9:.1f}GB below floor "
            f"{DISK_FREE_FLOOR_BYTES/1e9:.1f}GB on {path}",
        )
    return CheckResult("pass", f"free disk {free/1e9:.1f}GB on {path}")


def check_shm() -> CheckResult:
    """/dev/shm is a shared tmpfs carved out of RAM, and vLLM's offloading
    allocates GBs of it per engine. A killed engine leaks its region, and a
    full /dev/shm makes EVERY subsequent engine die at startup with
    "OSError: [Errno 14] Bad address" -- for us and for every other user on
    the box, since tmpfs consumption is real RAM.
    """
    usage = shutil.disk_usage("/dev/shm")
    free_frac = usage.free / usage.total if usage.total else 1.0
    leaked = len(glob.glob("/dev/shm/vllm_offload_*.mmap"))
    detail = (f"/dev/shm {usage.free/1e9:.1f}GB free of {usage.total/1e9:.1f}GB "
              f"({free_frac:.0%}), {leaked} vllm mmap file(s)")
    if free_frac < 0.10:
        return CheckResult(
            "abort",
            detail + " -- engines will fail to start. Stop all vLLM processes "
                     "and `rm -f /dev/shm/vllm_offload_*.mmap`.")
    if leaked > 2:
        return CheckResult("throttle", detail + " -- likely leaked from killed engines")
    return CheckResult("pass", detail)


# ---- Aggregate preflight ------------------------------------------------

@dataclass
class PreflightReport:
    gpu: CheckResult
    dram: CheckResult
    cpu: CheckResult
    disk: CheckResult
    shm: CheckResult

    @property
    def dram_budget_bytes(self) -> int:
        return self.dram.dram_budget_bytes or 0

    @property
    def should_abort(self) -> bool:
        return any(c.verdict == "abort"
                   for c in (self.gpu, self.dram, self.cpu, self.disk, self.shm))

    @property
    def should_throttle(self) -> bool:
        return any(c.verdict == "throttle"
                   for c in (self.gpu, self.dram, self.cpu, self.disk, self.shm))


def preflight(gpu_index: int = GPU_INDEX, raise_on_abort: bool = True) -> PreflightReport:
    report = PreflightReport(
        gpu=check_gpu(gpu_index),
        dram=check_dram(),
        cpu=check_cpu(),
        disk=check_disk(),
        shm=check_shm(),
    )
    for name, check in (
        ("gpu", report.gpu),
        ("dram", report.dram),
        ("cpu", report.cpu),
        ("disk", report.disk),
        ("shm", report.shm),
    ):
        logger.info("%s: %s — %s", name, check.verdict, check.detail)

    if report.should_abort and raise_on_abort:
        failing = [
            f"{n}: {c.detail}"
            for n, c in (("gpu", report.gpu), ("dram", report.dram),
                         ("cpu", report.cpu), ("disk", report.disk),
                         ("shm", report.shm))
            if c.verdict == "abort"
        ]
        raise EtiquetteViolation("; ".join(failing))
    return report


# ---- Long-running mid-run monitor --------------------------------------

class EtiquetteMonitor:
    """
    Background re-checker for long RL training runs. Use as a context
    manager; `.report` is updated every `interval_seconds` and
    `.should_pause` flips true on an abort-grade condition so the caller's
    training loop can check it between steps and pause/checkpoint.
    """

    def __init__(self, interval_seconds: float = 60.0, gpu_index: int = GPU_INDEX):
        self.interval_seconds = interval_seconds
        self.gpu_index = gpu_index
        self.report: PreflightReport | None = None
        self.should_pause = False
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def _loop(self) -> None:
        while not self._stop.is_set():
            try:
                self.report = preflight(self.gpu_index, raise_on_abort=False)
                self.should_pause = self.report.should_abort
            except Exception:
                logger.exception("etiquette monitor check failed")
            self._stop.wait(self.interval_seconds)

    def __enter__(self) -> "EtiquetteMonitor":
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()
        return self

    def __exit__(self, *exc) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=5)


if __name__ == "__main__":
    result = preflight(raise_on_abort=False)
    print(f"GPU:  {result.gpu.verdict:8s} {result.gpu.detail}")
    print(f"DRAM: {result.dram.verdict:8s} {result.dram.detail}")
    print(f"CPU:  {result.cpu.verdict:8s} {result.cpu.detail}")
    print(f"Disk: {result.disk.verdict:8s} {result.disk.detail}")
    print(f"SHM:  {result.shm.verdict:8s} {result.shm.detail}")
    if result.should_abort:
        raise SystemExit(1)
