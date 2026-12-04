"""tools/guards/arm_file_keeper.sh (2026-09-22): commit a banked arm file inside the cool-down, so the next arm stamps a clean tree.

Provenance is stamped at ARM START. On 09-22 two arms of T124 were stamped `git_dirty: True` -- arm 2 because two analysis
subagents had files loose in the repo, arm 4 because arm 3's own result file sat untracked through the cool-down. Neither touched
the serving path, so neither result moved; what was lost was the stamp, on banked arms, for no scientific reason.

The keeper must be narrow enough to be safe while an engine runs. Pinned here:
  * it commits ONLY untracked results/prefetch_ceiling/<arm>.json, and only when a chain log says that arm banked;
  * if ANYTHING else in the tree is dirty it does nothing at all -- it can never sweep up work in progress or a serving-path edit;
  * a `.partial.json` is never committed, and neither is a result whose BANKED line has not been written yet;
  * it honours a hold marker, like every other keeper here.
"""
import os
import re
import subprocess
import tempfile
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
KEEPER = os.path.join(REPO, "tools", "guards", "arm_file_keeper.sh")


def read():
    with open(KEEPER) as fh:
        return fh.read()


def run_once(tmp, files, chain_lines, extra_dirty=None, hold=False):
    """One pass of the keeper's body in a throwaway git repo. Returns (committed paths, log text)."""
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}     # the hook exports GIT_DIR into the suite
    sh = lambda *a: subprocess.run(a, cwd=tmp, env=env, capture_output=True, text=True)
    sh("git", "init", "-q", "-b", "main")
    sh("git", "config", "user.email", "t@t"); sh("git", "config", "user.name", "t")
    os.makedirs(os.path.join(tmp, "results", "prefetch_ceiling"), exist_ok=True)
    os.makedirs(os.path.join(tmp, "logs"), exist_ok=True)
    for _s in ("tools", "tools/analysis", "tools/cotenants", "tools/drive", "tools/figures", "tools/guards", "tools/hooks", "tools/run"):   # 12-04: tools/ in subfolders
        os.makedirs(os.path.join(tmp, _s), exist_ok=True)
    open(os.path.join(tmp, "seed"), "w").write("x")
    open(os.path.join(tmp, ".gitignore"), "w").write("logs/\n")               # as in the real repo: logs/ is gitignored
    open(os.path.join(tmp, "results", "prefetch_ceiling", ".gitkeep"), "w").write("")
    open(os.path.join(tmp, "tools", ".gitkeep"), "w").write("")
    sh("git", "add", "-A"); sh("git", "commit", "-qm", "seed")
    for f in files:
        open(os.path.join(tmp, "results", "prefetch_ceiling", f), "w").write("{}")
    open(os.path.join(tmp, "logs", "t999_chain.log"), "w").write("\n".join(chain_lines) + "\n")
    if extra_dirty:
        open(os.path.join(tmp, extra_dirty), "w").write("dirty")
    if hold:
        open(os.path.join(tmp, "logs", "ARM_FILE_KEEPER_HOLD"), "w").write("")
    # run the loop body once: period 1, then kill after a couple of passes
    import shutil
    shutil.copy(KEEPER, os.path.join(tmp, "tools", "guards", "arm_file_keeper.sh"))
    sh("git", "add", "tools/guards/arm_file_keeper.sh"); sh("git", "commit", "-qm", "the keeper itself")
    p = subprocess.Popen(["bash", "tools/guards/arm_file_keeper.sh", "1"], cwd=tmp, env=env,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        subprocess.run(["sleep", "3"])
    finally:
        p.terminate(); p.wait(timeout=10)
    tracked = sh("git", "ls-files").stdout.split()
    log = ""
    lp = os.path.join(tmp, "logs", "arm_file_keeper.log")
    if os.path.exists(lp):
        log = open(lp).read()
    return tracked, log


class TheKeeper(unittest.TestCase):
    def test_it_commits_a_banked_arm_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            tracked, log = run_once(tmp, ["lm_x1.json"], ["12:00:00   BANKED lm_x1"])
            self.assertIn("results/prefetch_ceiling/lm_x1.json", tracked, log)

    def test_it_will_not_commit_a_file_whose_arm_has_not_banked(self):
        with tempfile.TemporaryDirectory() as tmp:
            tracked, log = run_once(tmp, ["lm_x1.json"], ["12:00:00 === lm_x1 START"])
            self.assertNotIn("results/prefetch_ceiling/lm_x1.json", tracked)
            self.assertIn("no BANKED line yet", log)

    def test_any_other_dirt_in_the_tree_stops_it_entirely(self):
        """The safety property: it can never sweep up work in progress, or a serving-path edit."""
        with tempfile.TemporaryDirectory() as tmp:
            tracked, log = run_once(tmp, ["lm_x1.json"], ["12:00:00   BANKED lm_x1"], extra_dirty="seed")
            self.assertNotIn("results/prefetch_ceiling/lm_x1.json", tracked)
            self.assertIn("standing by", log)

    def test_a_partial_file_is_never_committed(self):
        with tempfile.TemporaryDirectory() as tmp:
            tracked, _ = run_once(tmp, ["lm_x1.json.partial.json"], ["12:00:00   BANKED lm_x1.json.partial"])
            self.assertEqual([t for t in tracked if "partial" in t], [])

    def test_it_honours_a_hold_marker(self):
        with tempfile.TemporaryDirectory() as tmp:
            tracked, _ = run_once(tmp, ["lm_x1.json"], ["12:00:00   BANKED lm_x1"], hold=True)
            self.assertNotIn("results/prefetch_ceiling/lm_x1.json", tracked)


class ItNeverSweepsUpSomeoneElsesStagedFile(unittest.TestCase):
    """10-02 23:27: a session staged data/task_queue.json in the same second as the keeper's commit -- after the keeper's
    status read had found the tree clean -- and the keeper's whole-index commit carried it under "arm file(s) banked"
    (19030e4). The race is reproduced with a `git` on PATH that stages another file at the keeper's own `git add`."""

    def test_a_file_staged_during_its_commit_stays_staged_and_out_of_its_commit(self):
        with tempfile.TemporaryDirectory() as tmp:
            env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
            real = subprocess.run(["which", "git"], capture_output=True, text=True).stdout.strip()
            sh = lambda *a: subprocess.run(a, cwd=tmp, env=env, capture_output=True, text=True)
            sh("git", "init", "-q", "-b", "main")
            sh("git", "config", "user.email", "t@t"); sh("git", "config", "user.name", "t")
            for d in ("results/prefetch_ceiling", "logs", "tools", "tools/analysis", "tools/cotenants", "tools/drive", "tools/figures", "tools/guards", "tools/hooks", "tools/run", "bin"):
                os.makedirs(os.path.join(tmp, d), exist_ok=True)
            open(os.path.join(tmp, "queue.json"), "w").write("old")
            open(os.path.join(tmp, ".gitignore"), "w").write("logs/\nbin/\n.raced\n")
            import shutil
            shutil.copy(KEEPER, os.path.join(tmp, "tools", "guards", "arm_file_keeper.sh"))
            sh("git", "add", "-A"); sh("git", "commit", "-qm", "seed")
            # the racing session: at the keeper's first `git add`, another file is edited and staged
            wrapper = os.path.join(tmp, "bin", "git")
            open(wrapper, "w").write('#!/bin/bash\nif [ "$1" = add ] && [ ! -f .raced ]; then touch .raced; echo new > queue.json; '
                                     + real + ' add queue.json; fi\nexec ' + real + ' "$@"\n')
            os.chmod(wrapper, 0o755)
            open(os.path.join(tmp, "results", "prefetch_ceiling", "lm_x1.json"), "w").write("{}")
            open(os.path.join(tmp, "logs", "t999_chain.log"), "w").write("12:00:00   BANKED lm_x1\n")
            p = subprocess.Popen(["bash", "tools/guards/arm_file_keeper.sh", "1"], cwd=tmp, stdout=subprocess.DEVNULL,
                                 stderr=subprocess.DEVNULL, env=dict(env, PATH=os.path.join(tmp, "bin") + ":" + env["PATH"]))
            try:
                subprocess.run(["sleep", "3"])
            finally:
                p.terminate(); p.wait(timeout=10)
            self.assertTrue(os.path.exists(os.path.join(tmp, ".raced")), "the race was not exercised")
            in_commit = sh("git", "show", "--name-only", "--format=", "HEAD").stdout.split()
            self.assertEqual(in_commit, ["results/prefetch_ceiling/lm_x1.json"], "the keeper's commit holds only its own file")
            self.assertEqual(sh("git", "diff", "--cached", "--name-only").stdout.split(), ["queue.json"],
                             "the other session's file is still staged, for its own commit")

    def test_the_commit_and_the_reset_are_limited_to_its_own_paths(self):
        t = read()
        self.assertIn('<noreply@anthropic.com>" -- $TO_ADD >>"$LOG" 2>&1; then', t)
        self.assertIn("git reset -q -- $TO_ADD", t)
        self.assertNotRegex(t, r"git reset -q 2>")


class ItsShape(unittest.TestCase):
    def test_it_only_ever_adds_paths_under_results_prefetch_ceiling(self):
        t = read()
        self.assertRegex(t, r"sed -n 's/\^\?\? \\\(results\\/prefetch_ceiling")
        self.assertNotIn("git add -A", t)
        self.assertNotIn("git add .", t)

    def test_it_names_no_engine_or_client_in_full(self):
        t = read()
        for word in ("vllm" + " serve", "bench_" + "client"):
            self.assertNotIn(word, t)

    def test_it_parses_and_is_not_named_like_a_runner(self):
        self.assertEqual(subprocess.run(["bash", "-n", KEEPER]).returncode, 0)
        self.assertIsNone(re.match(r"t[0-9]", os.path.basename(KEEPER)))

    def test_keepers_up_starts_it(self):
        with open(os.path.join(REPO, "scripts", "keepers_up.sh")) as fh:
            self.assertIn("arm_file_keeper", fh.read())


if __name__ == "__main__":
    unittest.main()
