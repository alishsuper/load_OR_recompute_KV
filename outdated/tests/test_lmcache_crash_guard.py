"""The guard must be installed in the arm that CRASHES, not only in the arms that carry our experiment (2026-09-08).

T49 c9 and c10 both died at request ~892 of 1,000: LMCache 0.5.4's LocalDiskBackend.remove raised FileNotFoundError
during eviction and took the worker, the engine and 108 requests with it. A guard was written on 09-07 and contract-
tested on the real class, and it still could not fire -- it lived inside install(), and sitecustomize calls install()
only when the arm sets RLKV_LMCACHE_GATE_BYTES. The plain-disk BASELINE sets none by design, so the guard was imported
into that process and never applied. Banner counts prove it: 0 RLKV lines in lm_c9_disk and lm_c10_disk, 372 in
lm_c9_disk_wait beside them.

The first test below is the one that would have caught it: with NO RLKV variable set at all, is the guard installed?
"""
import importlib
import os
import subprocess
import sys
import types
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HOOK = os.path.join(REPO, "lmcache_hook")
sys.path.insert(0, HOOK)


def fake_lmcache(remove_impl):
    """A stand-in for lmcache.v1.storage_backend.local_disk_backend with a real class to patch."""
    class LocalDiskBackend:
        pass
    LocalDiskBackend.remove = remove_impl
    mod = types.ModuleType("lmcache.v1.storage_backend.local_disk_backend")
    mod.LocalDiskBackend = LocalDiskBackend
    for name, m in (("lmcache", types.ModuleType("lmcache")),
                    ("lmcache.v1", types.ModuleType("lmcache.v1")),
                    ("lmcache.v1.storage_backend", types.ModuleType("lmcache.v1.storage_backend"))):
        sys.modules[name] = m
    sys.modules["lmcache.v1.storage_backend.local_disk_backend"] = mod
    return LocalDiskBackend


class Installed(unittest.TestCase):
    def setUp(self):
        for k in list(os.environ):
            if k.startswith("RLKV_LMCACHE"):
                del os.environ[k]
        for k in [m for m in sys.modules if m.startswith("lmcache") or m == "rlkv_lmcache_gate"]:
            del sys.modules[k]

    def test_the_guard_installs_with_no_rlkv_variable_set_at_all(self):
        """THE regression: this is the baseline arm's environment, and the arm that crashes."""
        calls = []
        cls = fake_lmcache(lambda self, key, force=True: calls.append(key))
        g = importlib.import_module("rlkv_lmcache_gate")
        self.assertTrue(g.install_crash_guard(), "the baseline must be guarded")
        self.assertTrue(cls.__dict__.get("_rlkv_crash_guard"))
        self.assertIsNot(cls.remove, None)

    def test_a_missing_file_is_swallowed_and_counted_not_raised(self):
        def boom(self, key, force=True):
            raise FileNotFoundError(2, "No such file or directory", "/mnt/tier/lmcache_disk/x@half.pt")
        cls = fake_lmcache(boom)
        g = importlib.import_module("rlkv_lmcache_gate")
        g.install_crash_guard()
        before = g.stats.get("evict_missing_file", 0)
        self.assertIs(cls.remove(object(), "k"), False, "a finished eviction reports 'nothing removed', it does not raise")
        self.assertEqual(g.stats.get("evict_missing_file", 0), before + 1, "the count is the measurement of the bug's rate")

    def test_any_other_error_still_propagates(self):
        def boom(self, key, force=True):
            raise PermissionError("read-only file system")
        cls = fake_lmcache(boom)
        g = importlib.import_module("rlkv_lmcache_gate")
        g.install_crash_guard()
        with self.assertRaises(PermissionError):
            cls.remove(object(), "k")

    def test_installing_twice_does_not_double_wrap(self):
        seen = []
        cls = fake_lmcache(lambda self, key, force=True: seen.append(1))
        g = importlib.import_module("rlkv_lmcache_gate")
        self.assertTrue(g.install_crash_guard())
        first = cls.remove
        self.assertTrue(g.install_crash_guard())
        self.assertIs(cls.remove, first, "a second call must be a no-op, not another layer")

    def test_no_lmcache_in_this_venv_is_false_not_an_exception(self):
        """The vLLM-tier arms run a venv with no lmcache at all; sitecustomize must stay silent there."""
        for k in [m for m in sys.modules if m.startswith("lmcache")]:
            del sys.modules[k]
        sys.modules["lmcache"] = None                     # force the import to fail
        g = importlib.import_module("rlkv_lmcache_gate")
        try:
            self.assertFalse(g.install_crash_guard())
        finally:
            del sys.modules["lmcache"]

    def test_the_banner_names_it_as_the_only_change_to_a_baseline(self):
        src = open(os.path.join(HOOK, "rlkv_lmcache_gate.py")).read()
        self.assertIn("EVICTION CRASH GUARD ACTIVE", src)
        self.assertIn("ONLY", src)
        self.assertIn("evict_missing_file", src)


class SiteCustomize(unittest.TestCase):
    BODY = open(os.path.join(HOOK, "sitecustomize.py")).read()

    def test_the_crash_guard_is_unconditional_and_the_gate_is_not(self):
        gi = self.BODY.index("install_crash_guard()")
        cond = self.BODY.index('RLKV_LMCACHE_GATE_BYTES')
        self.assertLess(gi, cond, "the crash guard must be installed BEFORE and OUTSIDE the gate condition")
        self.assertIn("rlkv_lmcache_gate.install()", self.BODY)

    def test_neither_install_may_raise_into_the_engine(self):
        """Every install is wrapped, and every wrap reports. 09-22: a THIRD install joined (the T113 term timers), so the
        count moved from 2 to 3 -- the invariant is one try/except and one print per install, never a fixed number."""
        import re
        # 09-23: a FOURTH install joined (T117's scheduler-side rule, its own module), and this still said "3" -- the
        # docstring above already knew better. Count every rlkv_*.install*() call, whichever module it lives in.
        installs = len(re.findall(r"rlkv_\w+\.install\w*\(", self.BODY))
        self.assertGreaterEqual(installs, 3, "crash guard, term timers, gate -- and any later install")
        self.assertEqual(self.BODY.count("except Exception as exc:"), installs, "one try/except per install")
        self.assertEqual(self.BODY.count("print("), installs, "one report per install")

    def test_it_runs_end_to_end_in_a_baseline_environment(self):
        """A real subprocess with a bare environment: sitecustomize must install the guard and print its banner."""
        env = {k: v for k, v in os.environ.items() if not k.startswith("RLKV_LMCACHE")}
        env["PYTHONPATH"] = HOOK
        code = (
            "import sys, types\n"
            "class LDB: pass\n"
            "LDB.remove = lambda self, key, force=True: None\n"
            "m = types.ModuleType('lmcache.v1.storage_backend.local_disk_backend'); m.LocalDiskBackend = LDB\n"
            "for n in ('lmcache','lmcache.v1','lmcache.v1.storage_backend'): sys.modules[n] = types.ModuleType(n)\n"
            "sys.modules['lmcache.v1.storage_backend.local_disk_backend'] = m\n"
            "import rlkv_lmcache_gate as g\n"
            "print('GUARDED', g.install_crash_guard(), LDB.__dict__.get('_rlkv_crash_guard'))\n")
        r = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True, timeout=120)
        self.assertIn("GUARDED True True", r.stdout, r.stdout + r.stderr)


class ExitLine(unittest.TestCase):
    """T73 (10-11): the guard prints its count ONCE AT EXIT in every guarded process. Before this the count reached a serve log
    only on the gate's stats line, so a plain-LMCache arm (the arm that crashes) banked with the count unknown: 197 of them."""

    def setUp(self):
        for k in list(os.environ):
            if k.startswith("RLKV_LMCACHE"):
                del os.environ[k]
        for k in [m for m in sys.modules if m.startswith("lmcache") or m == "rlkv_lmcache_gate"]:
            del sys.modules[k]

    def _install_capturing_atexit(self, remove_impl):
        import atexit
        cls = fake_lmcache(remove_impl)
        g = importlib.import_module("rlkv_lmcache_gate")
        captured = []
        real = atexit.register
        atexit.register = lambda fn, *a, **k: captured.append(fn)
        try:
            self.assertTrue(g.install_crash_guard())
        finally:
            atexit.register = real
        self.assertEqual(len(captured), 1, "exactly one exit hook from the guard")
        return cls, g, captured[0]

    def _run(self, fn):
        import contextlib
        import io
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            fn()
        return buf.getvalue()

    def test_the_exit_line_reports_zero_when_nothing_was_swallowed(self):
        cls, g, hook = self._install_capturing_atexit(lambda self, key, force=True: True)
        self.assertIn("RLKV: crash guard final evict_missing_file=0", self._run(hook))

    def test_the_exit_line_carries_the_count_after_a_swallowed_missing_file(self):
        def boom(self, key, force=True):
            raise FileNotFoundError(2, "No such file or directory", "/mnt/tier/lmcache_disk/x.pt")
        cls, g, hook = self._install_capturing_atexit(boom)
        before = g.stats.get("evict_missing_file", 0)
        cls.remove(object(), "k"); cls.remove(object(), "k2")
        self.assertIn(f"RLKV: crash guard final evict_missing_file={before + 2}", self._run(hook))

    def test_the_tabulation_reads_the_exit_line(self):
        """The line's format is a contract with tools/t73_tabulate.py: one per worker process, summed over the ranks."""
        sys.path.insert(0, os.path.join(REPO, "tools"))
        import t73_tabulate as T
        text = ("RLKV: LMCACHE EVICTION CRASH GUARD ACTIVE (... upstream 0.5.4 raises FileNotFoundError there and kills the worker).\n"
                "(Worker_TP0 pid=1) RLKV: crash guard final evict_missing_file=2\n"
                "(Worker_TP1 pid=2) RLKV: crash guard final evict_missing_file=1\n")
        row = T.classify_text(text)
        self.assertTrue(row["final_line"]); self.assertEqual(row["evict_missing_file"], 3)
        self.assertFalse(row["crash"], "the banner's sentence is not a traceback"); self.assertTrue(row["tp2"])


if __name__ == "__main__":
    unittest.main()
