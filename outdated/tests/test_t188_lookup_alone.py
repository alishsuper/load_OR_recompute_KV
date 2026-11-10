"""T188 (10-21) -- LMCache's own lookup at one in flight on Qwen2.5 and Llama-3 (slide 6's two dashes). The runner is T177's verbatim
but the named lines; the launcher waits for T189 (re-pointed from T186 on 10-21) and gates before two sessions; the registration precedes every arm; the session
names are unused; the reader is the shipped searching-time reading."""
import difflib
import os
import subprocess
import sys
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
sys.path.insert(0, os.path.join(REPO, "tests"))
import registration_order as RO  # noqa: E402
import search_time_reading as S  # noqa: E402

R, R177, L = "scripts/t188_lookup_alone.sh", "scripts/t177_llama3_rule.sh", "scripts/gated_t188_launch.sh"
NOTE = "docs/notes/t188_lookup_alone_2026-10-21.md"
ARMS = ["results/prefetch_ceiling/lm_m0qn_s1b4.json", "results/prefetch_ceiling/lm_m0tn_s1b4.json"]


def _read(p):
    with open(os.path.join(REPO, p)) as fh:
        return fh.read()


def _body(text, usage):
    lines = text.split("\n")
    return lines[next(i for i, l in enumerate(lines) if l.startswith(usage)) + 1:]


class TheRunner(unittest.TestCase):
    def test_t177s_machinery_but_the_named_lines(self):
        ours = _body(_read(R), "#   usage: scripts/t188_lookup_alone.sh")
        theirs = _body(_read(R177), "#   usage: scripts/t177_llama3_rule.sh")
        added = [l[2:] for l in difflib.ndiff(theirs, ours) if l.startswith("+ ")]
        named = ("PHASE=${1:?qwen|llama3}", 'case "$PHASE" in qwen|llama3)', "LOG=logs/t188_lookup_", 'mkdir "$LOCK"', "LM_CPU_GB=16; LM_REQS=400;",
                 "for S in light_p8; do", 'say "T188 ', "    nohup systemd-run --user --scope --quiet --unit=rlkv-t188-",
                 'P=$( [ "$PHASE" = qwen ] && echo q || echo t )', 'LIST="${LMP}${P}n_s1b4|4|light_p8|N"', 'say "the reading: ',
                 ".venv/bin/python3 tools/search_time_reading.py $ARMS", 'echo "=== T188 COMPLETE')
        hit = [next((i for i, n in enumerate(named) if l.startswith(n)), None) for l in added]
        self.assertNotIn(None, hit, [l for l, h in zip(added, hit) if h is None]); self.assertEqual(sorted(set(hit)), list(range(len(named))), added)
        body = "\n".join(ours)
        self.assertIn("phase_qwen()  { MODEL=Qwen/Qwen2.5-7B-Instruct;  TP=1;", body); self.assertIn("phase_llama3() { MODEL=$PWD/models/llama-3-8b-hf; TP=2;", body)
        self.assertNotIn("stoch_a", body)                                                   # one cell, at one in flight
        for keep in ("FUSED COPY FIX NOT ACTIVE", "RLKV_FUSED_COPY_FIX=1", "LMCACHE_MIN_RETRIEVE_TOKENS=$K_TOKENS", "tools/arm_banked.sh", "--max-model-len 8192",
                     'TIMERS_ENV="RLKV_TERM_TIMERS=1"', 'N) run_cell "$ARM" "$MB" "$LD" "$TIMERS_ENV $MINRET_ENV $FIX_ENV";;', "term_lookup_calls"):
            self.assertIn(keep, body, keep)
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, R)]).returncode, 0)
        self.assertTrue(os.path.exists(os.path.join(REPO, "data/sched/light_p8.json")))


class TheReader(unittest.TestCase):
    def test_the_shipped_reading_names_the_never_load_timers(self):
        """The cells are read by the shipped searching-time reading, which takes LMCache's lookup alone from the term timers of a never-load arm."""
        self.assertIn("term_lookup_calls", S.__doc__); self.assertIn("never-load arms", S.__doc__)
        self.assertTrue(callable(S.main))


class TheRegistrationAndTheLauncher(unittest.TestCase):
    def test_after_t189_the_gate_then_two_sessions(self):
        t = _read(L)
        self.assertIn('until grep -qE "=== T192 (FINISHED|NOT RUN)" logs/t192_launch.log', t); self.assertIn("waiting for T192's FINISHED marker", t)   # 10-24 (the user): T192 registered after T190, T188 last   # 10-24 (the user): the searching time last   # 10-21 22:00: re-pointed from T186
        self.assertLess(t.index("=== T192 (FINISHED|NOT RUN)"), t.index('tools/chain_gate.sh "$RUNNER"'))
        self.assertIn('for SESSION in "qwen m0 forward" "llama3 m0 forward"; do', t); self.assertIn('bash "$RUNNER" "$PHASE" "$SFX" "$ORDER"', t)
        self.assertIn("for W in hiloc4800 hiloc4800T3L; do", t); self.assertIn("logs/T188_HOLD", t); self.assertIn("logs/T188_RESUME", t)
        self.assertIn("RUNNER=scripts/t188_lookup_alone.sh", t); self.assertIn("logs/t188_launch.log", t)
        for a in ARMS:
            self.assertIn(os.path.basename(a)[:-5], t)
        self.assertIn("tools/search_time_reading.py lm_m0qn_s1b4 lm_m0tn_s1b4", t); self.assertIn('echo "=== T188 FINISHED', t)
        self.assertNotIn("t186_analysis", t); self.assertNotIn("g0", t)
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, L)]).returncode, 0)
        n = _read(NOTE)
        for s in ("No bar: a reading, not a test", "light_p8", "400 requests", "Sessions qwen m0 and llama3 m0", "after\nT186's FINISHED marker",
                  "Expectation, stated before the run", "Not \"ten minutes\"", "T187 is the name T186's note\nreserves"):
            self.assertIn(s, n, s)
        self.assertEqual(RO.banked_before(NOTE, ARMS), []); self.assertEqual(RO.banked_before(L, ARMS), [])


if __name__ == "__main__":
    unittest.main()
