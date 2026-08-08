"""
Single source of truth for GPU scoping decisions.

Every script in this project must import GPU_INDEX (or call pin_gpu())
before touching CUDA, rather than hardcoding "0" or reading
CUDA_VISIBLE_DEVICES independently — see rl-kv-cache-tiering-spec.md,
"Shared-Hardware Etiquette" and the single-GPU scoping decision.
"""
import os
from pathlib import Path

GPU_INDEX = 0

# No system CUDA toolkit is installed (confirmed in Phase -1/0 — no
# /usr/local/cuda, no system nvcc). vLLM's pip install pulls one in as a
# dependency (nvidia-cuda-nvcc, nvidia-cudnn, etc.) under site-packages, but
# it isn't on PATH or CUDA_HOME by default. JIT compilers that shell out to
# nvcc directly (flashinfer, in Phase 0 testing) fail without this set.
_VENV_NVIDIA_CU13 = (
    Path(__file__).parent.parent / ".venv" / "lib" / "python3.12"
    / "site-packages" / "nvidia" / "cu13"
)

# Scripts in this project are invoked as `.venv/bin/python3 script.py`, not
# via `source .venv/bin/activate`, so .venv/bin (which holds ninja, pip, etc.
# -- build tools that flashinfer/torch JIT compilation shell out to by bare
# name) isn't on PATH by default. Confirmed necessary in Phase 0: flashinfer's
# JIT build failed with "FileNotFoundError: ninja" despite ninja being
# installed, purely because of this.
_VENV_BIN = Path(__file__).parent.parent / ".venv" / "bin"

# DRAM tier ceiling as a fraction of total physical DRAM. This is a ceiling,
# not a target — hw_etiquette.py computes the actual runtime budget against
# real free memory at launch/check time.
#
# Was 0.65 per the original spec; the user lifted that cap on 2026-08-07
# ("we can stop caring about 65% of ram, you can use all"). Set to 1.0 so the
# binding limit is DRAM_SAFETY_MARGIN_BYTES against genuinely available memory
# rather than an arbitrary fraction of installed memory. The safety margin is
# the part that protects the other users on this box and is NOT relaxed.
#
# Note for anyone tempted to raise the tier size because memory is now free:
# a BIGGER tier is counterproductive for the policy experiment. At >=16.8GB of
# total tier capacity LRU and Belady score identically on this workload (see
# "THE BELADY BOUND" in the spec) — headroom peaks when the tier is 10-20% of
# the working set. Grow the working set, not the tier.
DRAM_TIER_CEILING_FRACTION = 1.0

# Never pin below this much headroom for the OS + other users,
# regardless of what DRAM_TIER_CEILING_FRACTION allows. This is the etiquette
# constraint and was NOT relaxed when the 65% cap was lifted.
DRAM_SAFETY_MARGIN_BYTES = 20 * 1024 ** 3  # 20GB

# Throttle when the achievable DRAM budget falls this far below what an idle
# machine would grant — i.e. when someone else's memory use is large enough to
# matter. Needs a tolerance rather than a strict inequality: with the ceiling
# fraction at 1.0, an exact comparison trips on any byte in use by anyone.
DRAM_THROTTLE_FRACTION = 0.90

# Keep this much free on the root filesystem before writing SSD-tier
# spill data or downloading datasets.
DISK_FREE_FLOOR_BYTES = 200 * 1024 ** 3  # 200GB


def pin_gpu() -> None:
    """Restrict CUDA visibility to GPU_INDEX and point CUDA_HOME at the
    pip-installed toolkit, so nvcc-shelling JIT compilers (flashinfer, etc.)
    can find it. Call before any CUDA import."""
    os.environ["CUDA_VISIBLE_DEVICES"] = str(GPU_INDEX)
    if _VENV_NVIDIA_CU13.exists():
        os.environ.setdefault("CUDA_HOME", str(_VENV_NVIDIA_CU13))
    if _VENV_BIN.exists() and str(_VENV_BIN) not in os.environ.get("PATH", ""):
        os.environ["PATH"] = f"{_VENV_BIN}{os.pathsep}{os.environ.get('PATH', '')}"

    # flashinfer 0.6.14's bundled CCCL/libcudacxx headers are incompatible
    # with the pip-installed nvcc 13.3.73 toolkit (confirmed in Phase 0:
    # "CUDA compiler and CUDA toolkit headers are incompatible" at JIT-compile
    # time). This only affects flashinfer's optional fused sampling kernel --
    # orthogonal to KV-cache tiering, which is what this project cares about
    # -- so fall back to vLLM's plain PyTorch sampler instead of chasing a
    # flashinfer/CUDA version pin.
    os.environ.setdefault("VLLM_USE_FLASHINFER_SAMPLER", "0")

    # FileSystemTierManager's docstring: block content hashes are chained from
    # NONE_HASH, which is seeded with random bytes unless PYTHONHASHSEED is
    # fixed. Without this, the same prompt produces different block filenames
    # in each process, so a warm SSD tier can never be reused across runs --
    # which matters both for cross-run cache reuse and for restarting long RL
    # training runs against an already-populated SSD tier.
    # NOTE: must be set before the interpreter starts to affect hash(); we set
    # it here so child/worker processes spawned by vLLM inherit it.
    os.environ.setdefault("PYTHONHASHSEED", "0")
