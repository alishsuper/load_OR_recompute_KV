"""Every script finds the repository root at its own depth (12-04).

The 12-03 reorganization moved files one folder deeper (tools/ -> outdated_code/tools/, scripts/ -> outdated_code/scripts/, the launchers
into experiments/<what>/). A file that finds the root as "the folder above mine" then finds the wrong folder: on 12-04 the full
suite went red because outdated_code/tools/decision_breakdown.py looked for logs/ under outdated_code/ and read nothing, so slide 14's
figure averaged an empty list. Pinned: (1) every tracked Python or shell file outside outdated_code/ that computes the root from its
own path climbs exactly as many folders as it sits deep; (2) every retired module a live test still imports from outdated_code/tools
does too. outdated_code/tests and older archived scripts are left as archived (nothing runs them).
"""
import os
import re
import subprocess
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PY_ROOT = re.compile(r'^\s*(REPO|ROOT|MAIN)\s*=\s*(os\.path\.dirname\(.*__file__.*)$')
SH_ROOT = re.compile(r'(MAIN|REPO|ROOT)=\$\(cd "\$\(dirname "\$0"\)((?:/\.\.)*)"')


def tracked(*patterns):
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}   # memory: git env leaks into tests
    out = subprocess.run(["git", "ls-files", *patterns], cwd=REPO, capture_output=True, text=True, env=env).stdout
    return [f for f in out.split() if os.path.isfile(os.path.join(REPO, f))]


def mismatches(rel):
    """(line, climbs, needed) for each root computation in REPO/rel that climbs the wrong number of folders."""
    depth = rel.count("/")
    bad = []
    with open(os.path.join(REPO, rel), errors="replace") as fh:
        for i, line in enumerate(fh, 1):
            m = PY_ROOT.match(line)
            if m and m.group(2).count("os.path.dirname(") != depth + 1:
                bad.append((i, m.group(2).count("os.path.dirname(") - 1, depth))
            m = SH_ROOT.search(line)
            if m and m.group(2).count("/..") != depth:
                bad.append((i, m.group(2).count("/.."), depth))
    return bad


class LiveFilesFindTheRoot(unittest.TestCase):
    def test_every_live_script_climbs_to_the_root(self):
        bad = {f: b for f in tracked("*.py", "*.sh") if not f.startswith("outdated_code/") for b in [mismatches(f)] if b}
        self.assertEqual(bad, {}, "file -> [(line, folders climbed, folders deep)]")

    def test_the_experiment_launchers_are_two_deep_and_climb_two(self):
        launchers = [f for f in tracked("experiments/*.sh") if os.path.basename(f).startswith("launch_")]
        self.assertTrue(launchers)
        for f in launchers:
            self.assertEqual(f.count("/"), 2, f)
            self.assertEqual(mismatches(f), [], f)


class RetiredModulesTheTestsStillImport(unittest.TestCase):
    def test_they_find_the_root_not_outdated(self):
        retired = {os.path.basename(f)[:-3] for f in tracked("outdated_code/tools/*.py")}
        used = set()
        for t in tracked("tests/*.py"):
            with open(os.path.join(REPO, t), errors="replace") as fh:
                text = fh.read()
            if "outdated_code" not in text:
                continue
            used |= {m for m in re.findall(r'^\s*(?:import|from)\s+(\w+)', text, re.M) if m in retired}
        self.assertIn("decision_breakdown", used)          # the 12-04 case
        bad = {m: mismatches(f"outdated_code/tools/{m}.py") for m in sorted(used)}
        self.assertEqual({m: b for m, b in bad.items() if b}, {})

    def test_the_decision_breakdown_reads_the_real_logs_folder(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location("db_root_check", os.path.join(REPO, "outdated_code", "tools", "decision_breakdown.py"))
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        self.assertEqual(os.path.realpath(mod.REPO), os.path.realpath(REPO))


if __name__ == "__main__":
    unittest.main()
