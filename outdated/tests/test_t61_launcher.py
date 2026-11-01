"""T61 is T37b's instrument pointed at Qwen, and it needs a door (2026-09-10).

scripts/t37b_counterfactual.sh refuses any model but llama at line 35, before it opens its log or takes its
lock. That refusal is deliberate and stays: a Qwen arm banked under T37b's name would be a result outside
T37b's registered question. T61 is that question, registered separately.

At 00:07 I told the user T61 could be chained by calling that runner with 'qwen', having read the model case
at line 33 and the full Qwen configuration at 67-81 without reading the guard between them. The 02:59 handoff
launched it, it exited 2 into a redirected stderr, and the GPU sat idle with an empty log and no alert. These
tests exist so that claim is checked by the suite rather than by my reading.

NOTE ON HOW THESE TEST: the refusal path is safe to execute -- the guard precedes the lock, the log and every
filesystem change. The ALLOWED path is asserted from source, never run: executing it starts a real runner, which
is exactly what I did while checking this by hand and it left a stale lock behind.
"""
import os
import re
import subprocess
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RUNNER = os.path.join(REPO, "scripts", "t37b_counterfactual.sh")
LAUNCHER = os.path.join(REPO, "scripts", "t61_launch.sh")
GATE = os.path.join(REPO, "tools", "chain_gate.sh")


def src(p):
    with open(p, encoding="utf-8") as fh:
        return fh.read()


class T61Launcher(unittest.TestCase):
    def test_bare_qwen_is_still_refused(self):
        """The default must not change: this is what the chain did at 02:59 and it must keep failing loudly."""
        p = subprocess.run(["bash", RUNNER, "qwen"], capture_output=True, text=True, cwd=REPO,
                           env={k: v for k, v in os.environ.items() if k != "RLKV_T61"})
        self.assertEqual(p.returncode, 2, p.stdout + p.stderr)
        self.assertIn("T61", p.stdout + p.stderr, "the refusal must name what to run instead")

    def test_the_guard_precedes_every_side_effect(self):
        """Why the test above is safe to run: nothing has happened by the time it exits."""
        body = src(RUNNER)
        guard = body.index('[ "$MODEL" = llama ] || [ "${RLKV_T61:-0}" = 1 ]')
        for later in ('LOCK=', 'mkdir "$LOCK"', 'LOG=logs/t37b', ': > $LOG', 'find "${LM_DISK_DIR:?}" -mindepth 1 -delete'):
            self.assertGreater(body.index(later), guard,
                               f"{later!r} happens before the model guard; refusing qwen would already have "
                               f"taken the lock or cleared the tier")

    def test_llama_is_unaffected_by_the_opt_in(self):
        """The registered T37b path must not require the new variable."""
        guard = re.search(r'^\[ "\$MODEL" = llama \].*$', src(RUNNER), re.M).group(0)
        self.assertTrue(guard.startswith('[ "$MODEL" = llama ] ||'),
                        "llama must satisfy the guard on its own: " + guard)

    def test_the_launcher_is_the_only_door(self):
        """RLKV_T61 must be set by the launcher, and by nothing else in scripts/."""
        self.assertIn("export RLKV_T61=1", src(LAUNCHER))
        self.assertRegex(src(LAUNCHER), r"exec bash scripts/t37b_counterfactual\.sh qwen")
        setters = []
        d = os.path.join(REPO, "scripts")
        for n in os.listdir(d):
            if n.endswith(".sh") and n != "t61_launch.sh" and "RLKV_T61=1" in src(os.path.join(d, n)):
                setters.append(n)
        self.assertEqual(setters, [], f"RLKV_T61 is set outside the launcher: {setters}")

    def test_the_gate_credits_residue_through_this_launcher(self):
        """chain_gate follows `exec bash scripts/X.sh`; T61's launcher must be reachable that way.

        Without this the gate scores the launcher at zero reclaimable and refuses T61 on a tier that has room,
        which is the failure that stopped the chain at 00:25.
        """
        self.assertIn("exec bash", src(GATE), "the gate no longer follows an exec")
        target = re.search(r"exec bash (scripts/[A-Za-z0-9_.-]+\.sh)", src(LAUNCHER)).group(1)
        self.assertTrue(os.path.exists(os.path.join(REPO, target)), target)
        self.assertIn('find "${LM_DISK_DIR:?}" -mindepth 1 -delete', src(os.path.join(REPO, target)),
                      "the launcher's exec target does not clear residue, so the gate will hold it to df")


if __name__ == "__main__":
    unittest.main()
