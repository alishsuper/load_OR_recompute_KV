"""Shared by the registration tests (10-13). "Registered before any arm ran" is a statement about ORDER, not about absence: once the
task runs, its arm files exist, and a test that asserted their absence turned red at the next chain gate (T155b's gate, 10-13 06:21:
test_t156_cpu_term and test_t155_t156_launchers, after T156 had banked). An arm violates the order only if it was banked no later
than the registration (or launcher) file was first committed. Not a test module (no test_ prefix)."""
import os
import subprocess
import time

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _env():
    return {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}   # the hook exports GIT_DIR / GIT_INDEX_FILE


def first_added(rel):
    """Unix time of the first commit that added `rel` (any ref), or None if no commit has it yet."""
    try:
        out = subprocess.run(["git", "log", "--all", "--diff-filter=A", "--format=%ct", "--", rel], cwd=REPO, env=_env(),
                             capture_output=True, text=True, timeout=60).stdout.split()
    except (OSError, subprocess.SubprocessError):
        return None
    return int(out[-1]) if out else None


def banked_before(ref_rel, arm_rels):
    """The arm files (repo-relative) that exist and were banked no later than ref_rel was first committed. An uncommitted
    ref (a commit in progress) counts as now; an uncommitted arm file counts at its mtime."""
    ref = first_added(ref_rel) or time.time()
    bad = []
    for a in arm_rels:
        p = os.path.join(REPO, a)
        if not os.path.exists(p):
            continue
        t = first_added(a) or os.path.getmtime(p)
        if t <= ref:
            bad.append(a)
    return bad
