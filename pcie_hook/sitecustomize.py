"""Install the PCIe byte dose in EVERY process, including vLLM's TP workers.

WHY A HOOK AND NOT A DIRECT CALL. The disk-leg instrument is installed from
BoundedFileSystemTierManager.__init__, which runs on the engine-core side. The
CPU->GPU transfer path (vllm.v1.kv_offload.cpu.gpu_worker) is built inside each
TP WORKER process, so a patch applied from the manager would never be seen by
the code that actually moves the bytes -- it would be an inert control, which is
trap #7 and has already cost this project three separate arms.

WHY A POST-IMPORT HOOK AND NOT AN IMPORT AT STARTUP. sitecustomize runs during
interpreter start-up, long before vLLM is importable; importing vllm here would
be slow at best and circular at worst. Instead this registers a meta-path finder
that lets the module load normally and patches it the instant it is loaded --
which is guaranteed to be before any transfer handler is constructed from it.

Enabled only when RLKV_PCIE_PAD_FACTOR > 1; otherwise the finder is never even
registered, so a normal run is untouched.
"""
import importlib.abc
import importlib.machinery
import importlib.util
import os
import sys

_TARGET = "vllm.v1.kv_offload.cpu.gpu_worker"


def _install_into(module):
    sys.path.insert(0, os.environ.get("RLKV_REPO", "/home/alisher/RL_KV"))
    try:
        import pcie_dose
        pcie_dose.install_pcie_dose()
    except Exception as exc:                      # never break the engine
        print(f"*** PCIe dose hook FAILED: {exc!r} ***", flush=True)


class _PatchingLoader(importlib.abc.Loader):
    def __init__(self, real):
        self._real = real

    def create_module(self, spec):
        return self._real.create_module(spec)

    def exec_module(self, module):
        self._real.exec_module(module)
        _install_into(module)


class _Finder(importlib.abc.MetaPathFinder):
    def find_spec(self, name, path=None, target=None):
        if name != _TARGET:
            return None
        # Step aside so the normal machinery resolves the real spec, then wrap it.
        sys.meta_path.remove(self)
        try:
            spec = importlib.util.find_spec(name)
        finally:
            sys.meta_path.insert(0, self)
        if spec is None or spec.loader is None:
            return None
        spec.loader = _PatchingLoader(spec.loader)
        return spec


if int(os.environ.get("RLKV_PCIE_PAD_FACTOR", "1")) > 1:
    sys.meta_path.insert(0, _Finder())
