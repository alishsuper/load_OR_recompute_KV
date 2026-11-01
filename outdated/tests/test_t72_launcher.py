"""T72: T56's alpha sweep on Qwen, under its own registration (2026-09-10).

T56 asked whether one constant recovers T37b's 2,548 ms on Llama and got a registered NO. Stage 1 then found
that Llama's lane-4 headroom is CONTEXT-shaped (6 of 10 buckets favour flipping, positive mass 51%) while
Qwen's is UNIFORM (10 of 10, 100%). If that diagnostic means anything, the sweep that failed on Llama must
succeed on Qwen -- and if it does not, the diagnostic is impeached, which also undercuts the reason T68
targets Llama. That symmetry is why this is registered before it runs.

scripts/t56_backlog_alpha.sh refuses non-llama on purpose: its question was about a SATURATED tier, and the
light load is a different question, not a re-run. The guard stays; T72 is the door.
"""
import os
import re
import subprocess
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RUNNER = os.path.join(REPO, "scripts", "t56_backlog_alpha.sh")
LAUNCHER = os.path.join(REPO, "scripts", "t72_launch.sh")


def src(p):
    with open(p, encoding="utf-8") as fh:
        return fh.read()


class TheGuardStaysAndThisIsTheDoor(unittest.TestCase):
    def test_bare_qwen_is_still_refused(self):
        p = subprocess.run(["bash", RUNNER, "qwen"], capture_output=True, text=True, cwd=REPO,
                           env={k: v for k, v in os.environ.items() if k != "RLKV_T72"}, timeout=120)
        self.assertEqual(p.returncode, 2, p.stdout + p.stderr)
        self.assertIn("T72", p.stdout + p.stderr, "the refusal must name what to run instead")

    def test_the_guard_precedes_every_side_effect(self):
        """Why running the refusal above is safe: nothing has happened by the time it exits."""
        body = src(RUNNER)
        guard = body.index('[ "$MODEL" = llama ] || [ "${RLKV_T72:-0}" = 1 ]')
        for later in ("LOCK=", 'mkdir "$LOCK"', "LOG=logs/t56", ": > $LOG", "rm -rf"):
            if later in body:
                self.assertGreater(body.index(later), guard,
                                   f"{later!r} happens before the model guard, so a refused qwen run would "
                                   f"already have taken the lock or cleared the tier")

    def test_llama_is_unaffected(self):
        guard = re.search(r'^\[ "\$MODEL" = llama \].*$', src(RUNNER), re.M).group(0)
        self.assertTrue(guard.startswith('[ "$MODEL" = llama ] ||'),
                        "llama must satisfy the guard on its own: " + guard)

    def test_the_launcher_is_the_only_door(self):
        self.assertIn("export RLKV_T72=1", src(LAUNCHER))
        self.assertRegex(src(LAUNCHER), r"exec bash scripts/t56_backlog_alpha\.sh qwen")
        d = os.path.join(REPO, "scripts")
        setters = [n for n in os.listdir(d)
                   if n.endswith(".sh") and n != "t72_launch.sh" and "RLKV_T72=1" in src(os.path.join(d, n))]
        self.assertEqual(setters, [], f"RLKV_T72 is set outside the launcher: {setters}")

    def test_it_writes_where_a_watcher_looks(self):
        """A launcher that can refuse must refuse into the runner's chain log, not its own or /dev/null."""
        body = src(LAUNCHER)
        self.assertIn("LOG=logs/t56_backlog_alpha_${SUFFIX}_chain.log", body)
        self.assertIn("=== T72 NOT RUN", body)
        self.assertIn("=== T72 FINISHED", body)

    def test_it_parses(self):
        for f in (RUNNER, LAUNCHER):
            self.assertEqual(subprocess.run(["bash", "-n", f]).returncode, 0, f)


class ThePredictionIsRecordedBeforeItRuns(unittest.TestCase):
    def test_the_launcher_states_what_stage_1_predicts(self):
        """If the sweep succeeds here after failing on Llama, that is only evidence because it was predicted."""
        body = src(LAUNCHER).lower()
        self.assertIn("all ten buckets", body, "the launcher does not record Qwen's uniform half of the prediction")
        self.assertIn("6 buckets to 4", body, "the launcher does not record Llama's context half")
        self.assertIn("uniform", body)
        self.assertIn("context", body)

    def test_it_records_that_a_failure_would_undercut_our_own_diagnostic(self):
        """A negative here is not just a fact about the rule: it impeaches stage 1, and so the reason T68
        targets Llama. The launcher has to say that, or a tired reader takes the failure at face value."""
        body = src(LAUNCHER).lower()
        self.assertIn("undercut the reason t68 targets llama", body)
        self.assertIn("check on our own instrument", body)


if __name__ == "__main__":
    unittest.main()
