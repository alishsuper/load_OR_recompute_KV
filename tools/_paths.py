"""Every tools/<subfolder> on sys.path (12-04: tools/ was split into analysis, cotenants, drive, figures, guards, hooks, run).

A tool or a test that puts tools/ on sys.path and then imports a tool by name does `import _paths` right after; this module
puts each subfolder next to tools/ on sys.path, so `import effect_gate` finds tools/guards/effect_gate.py from anywhere and
a tool may import one in another subfolder. Standard library only; importing it twice is harmless."""
import os
import sys

_TOOLS = os.path.dirname(os.path.abspath(__file__))
_at = sys.path.index(_TOOLS) + 1 if _TOOLS in sys.path else len(sys.path)
for _d in sorted(os.listdir(_TOOLS)):
    _p = os.path.join(_TOOLS, _d)
    if os.path.isdir(_p) and not _d.startswith(("_", ".")) and _p not in sys.path:
        sys.path.insert(_at, _p)
        _at += 1
