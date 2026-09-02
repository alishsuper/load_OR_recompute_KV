"""A generated runner is not a reviewed runner.

09-02 00:30, both caught before an engine started, in copies generated an hour earlier:

  (1) T27's LOG and LOCK kept the ORIGINAL variable-based names (logs/nogate_adaptive_${M}_chain.log)
      because the generator's regex matched only literal paths. chain_v16 waited on a file that would
      never exist -- it would have hung for its full 12 h timeout and never run T26.

  (2) WORSE: the per-model `case` re-set ABS_LIMIT=12.8 for llama2, silently overriding the 20 set
      thirty lines above. The runner would have judged Crucial arms against the KINGSTON's guard.
      T31 read 12.77 at the 1,200 milestone, so healthy arms would have aborted about half the time.

Defect (2) is why these tests read the EFFECTIVE value by executing the config block, not the text:
the text already said ABS_LIMIT=20 and was wrong.
"""
import re
import subprocess
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
CHAIN = (REPO / "scripts" / "chain_v16.sh").read_text()


def effective(script, var):
    """Execute the runner's variable assignments and read the value it ENDS UP with.

    Deliberately not a text search: on 09-02 the text already said ABS_LIMIT=20 thirty lines above
    a per-model `case` that set it back to 12.8. Only evaluation catches an override.

    Takes a syntactically complete slice -- the standalone assignments plus the whole `case ... esac`
    -- rather than stripping lines out of the header, which leaves unbalanced blocks.
    """
    src = (REPO / "scripts" / script).read_text()
    lines = src.splitlines()
    keep = ["M=llama2", "PWD=" + str(REPO)]
    in_case = False
    for ln in lines:
        st = ln.strip()
        # only the MULTI-LINE model case, not the one-line argument validation on line 18
        if st == 'case "$M" in':
            in_case = True
        if in_case:
            keep.append(ln)
            if st == "esac":
                in_case = False
            continue
        # T39 (09-02): runners now `export TIER_DIR=...` so subprocesses see the tier; the extractor must
        # keep the exported form too, or every Crucial runner reads back as having no tier at all.
        if re.match(rf"^(export\s+)?{var}=", st) or re.match(r"^(export\s+)?(TIER_DIR|ABS_LIMIT|REF_WAIT|REL_LIMIT)=", st):
            keep.append(re.sub(r"\s+#.*$", "", ln))
    body = "\n".join(keep) + f'\necho "__{var}=${{{var}:-}}"'
    r = subprocess.run(["bash", "-c", body], cwd=REPO, capture_output=True, text=True,
                       stdin=subprocess.DEVNULL, timeout=20,
                       env={"PATH": "/usr/bin:/bin:/sbin:/usr/sbin", "PWD": str(REPO), "HOME": "/tmp"})
    m = re.search(rf"__{var}=(\S*)", r.stdout)
    return m.group(1) if m else None


class TestGuardIsActuallyRescaled(unittest.TestCase):
    def test_t27_effective_abs_limit_is_20_not_12_8(self):
        v = effective("t27_nogate_rule_crucial.sh", "ABS_LIMIT")
        self.assertEqual(v, "20",
                         "T27's EFFECTIVE guard must be the Crucial's 20. It read 12.8 on 09-02 "
                         "because the per-model case overrode the value set above.")

    def test_t26_effective_abs_limit_is_20(self):
        self.assertEqual(effective("t26_cost_learner_crucial.sh", "ABS_LIMIT"), "20")

    def test_the_kingston_originals_are_untouched(self):
        """The Kingston-era runners are the record of what produced the banked arms."""
        self.assertEqual(effective("nogate_adaptive_pair.sh", "ABS_LIMIT"), "12.8")

    def test_effective_tier_dir_is_the_crucial(self):
        for s in ("t27_nogate_rule_crucial.sh", "t26_cost_learner_crucial.sh"):
            self.assertEqual(effective(s, "TIER_DIR"), "/mnt/tier/ssd_tier", s)


class TestChainWatchesWhatTheRunnerWrites(unittest.TestCase):
    """THE INVARIANT THAT BROKE. Every step's runner must write the log the chain waits on."""

    def steps(self):
        return re.findall(r"^step (scripts/\S+)\s+(logs/\S+)", CHAIN, re.M)

    def test_there_are_steps_to_check(self):
        self.assertGreaterEqual(len(self.steps()), 2)

    def test_each_runner_writes_the_log_the_chain_waits_on(self):
        for script, waited in self.steps():
            src = (REPO / script).read_text()
            m = re.search(r"^LOG=(\S+)", src, re.M)
            self.assertIsNotNone(m, f"{script} has no LOG=")
            self.assertEqual(m.group(1), waited,
                             f"{script} writes {m.group(1)} but chain_v16 waits on {waited} — "
                             "the chain would hang until its timeout")

    def test_no_runner_writes_a_variable_log_path(self):
        """A ${VAR} in the path is what defeated the generator and the chain."""
        for script, _ in self.steps():
            log = re.search(r"^LOG=(\S+)", (REPO / script).read_text(), re.M).group(1)
            self.assertNotIn("$", log, f"{script}'s LOG contains a variable: {log}")

    def test_locks_do_not_collide_with_the_kingston_originals(self):
        for script, _ in self.steps():
            src = (REPO / script).read_text()
            lock = re.search(r"^LOCK=(\S+)", src, re.M).group(1)
            self.assertIn("crucial", lock.lower(),
                          f"{script}'s LOCK {lock} could collide with the original runner's")


if __name__ == "__main__":
    unittest.main()
