"""T221 (11-04) -- P': P's second run (T220's t8) + decision 2 with the CPU-room check. The runner is T220's verbatim but the named lines; the
reader's bars; the launcher waits for T219 (B); the registration precedes every arm."""
import difflib
import os
import subprocess
import sys
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
sys.path.insert(0, os.path.join(REPO, "tests"))
import t221_analysis as T  # noqa: E402
import registration_order as RO  # noqa: E402

R, L, NOTE = "scripts/t221_shared_room.sh", "scripts/gated_t221_launch.sh", "docs/notes/t221_shared_room_2026-11-04.md"
ARMS = [f"results/prefetch_ceiling/lm_t8t{k}_s16b4.json" for k in "naezpgc"]
NAMED = ('case "$PHASE" in llama|qwen|llama3) ;; *) echo "phase must be llama, qwen or llama3 (T221', "LOG=logs/t221_shared_room_", 'mkdir "$LOCK"',
         'ROOM_ENV="RLKV_PREFETCH_CPU_ROOM=1 RLKV_PREFETCH_CPU_ROOM_HOLD_S=30"', "CR_ON=$(", "CR_OFF=$(", 'say "  T221: cpu-room banner', 'say "T221 ',
         "    nohup systemd-run --user --scope --quiet --unit=rlkv-t221-", 'ENV_C="$ENV_G $ROOM_ENV"', 'LIST="', '  case "$KIND" in N) E="$ENV_N";;',
         '    *c_s16b4) say "    G + THE CPU-ROOM CHECK (T221)', ".venv/bin/python3 tools/t221_analysis.py", 'echo "=== T221 COMPLETE')


def _read(p):
    with open(os.path.join(REPO, p)) as fh:
        return fh.read()


def _body(text):
    lines = text.split("\n")
    return lines[next(i for i, l in enumerate(lines) if l.startswith("#   usage: scripts/")) + 1:]


class T221(unittest.TestCase):
    def test_the_runner_is_t220s_but_the_named_lines(self):
        diff = list(difflib.ndiff(_body(_read("scripts/t220_shared_tight.sh")), _body(_read(R))))
        added = [l[2:] for l in diff if l.startswith("+ ")]
        hit = [next((i for i, n in enumerate(NAMED) if l.startswith(n)), None) for l in added]
        self.assertNotIn(None, hit, [l for l, h in zip(added, hit) if h is None])
        self.assertEqual(sorted(set(hit)), list(range(len(NAMED))))
        removed = [l[2:] for l in diff if l.startswith("- ")]
        self.assertEqual(len(removed), len(added) - 6, removed)      # six lines are new (the room env, its two banners, its say, ENV_C, the c check); the rest replace one each
        t = _read(R)
        self.assertIn('${LMP}${P}g_s16b4|4|stoch_a_w16|${WL}|1000|G ${LMP}${P}c_s16b4|4|stoch_a_w16|${WL}|1000|C"', t)
        self.assertIn('C) E="$ENV_C";;', t); self.assertIn("LM_CPU_GB=4; LM_REQS=1000", t); self.assertIn("COTENANT_PH=250; COTENANT_MAX_GB=1500", t)
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, R)]).returncode, 0)
        self.assertTrue(os.access(os.path.join(REPO, R), os.X_OK))

    def test_the_reading(self):
        self.assertTrue(T.REGISTRATION.startswith("2026-11-04, before any arm ran"))
        self.assertEqual((T.STATE, T.PREFIXES, T.KINDS), ("s16b4", ("lm_t8",), ("n", "a", "e", "z", "p", "g", "c"))); self.assertEqual(T.BAND, 300)
        self.assertEqual((T.bar1(299), T.bar1(1000), T.bar1(600)), ("CONFIRMS", "REFUTES", "INCONCLUSIVE"))
        ok = dict(n=-900, a=-20000, e=-20000, p=-700, z=-1, g=-1)
        self.assertEqual(T.bar2(ok), "CONFIRMS"); self.assertEqual(T.bar2(dict(ok, z=300)), "REFUTES"); self.assertEqual(T.bar2(dict(ok, z=100)), "INCONCLUSIVE")
        self.assertEqual(T.bar2(dict(ok, p=-299)), "INCONCLUSIVE")
        out = []
        v = T.report(("lm_zq",), out=out.append)
        self.assertEqual(v, {"lm_zq": {"room_stops_the_writer_loss": "PENDING", "ranks_first_of_seven": "PENDING"}})
        self.assertEqual(sum("PENDING --" in l for l in out), 1)

    def test_the_launcher_and_the_registration(self):
        t = _read(L)
        self.assertIn("PRED=T219; PREDLOG=logs/t219_launch.log", t); self.assertIn('until grep -qE "=== $PRED (FINISHED|NOT RUN)" "$PREDLOG"', t)
        self.assertIn("RUNNER=scripts/t221_shared_room.sh", t); self.assertIn("RLKV_T221_SESSIONS:-llama3 t8 reverse", t); self.assertIn("logs/T221_HOLD", t)
        self.assertIn("tools/analyze_both_decisions_shared_host.py lm_s8 lm_t8", t); self.assertIn("=== T221 FINISHED", t); self.assertNotIn("git merge", t)
        for a in ARMS:
            self.assertIn(os.path.basename(a)[:-5], t)
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, L)]).returncode, 0)
        self.assertIn('"scripts/gated_t221_launch.sh|logs/t221_launch.log|=== T221 FINISHED"', _read("tools/launcher_watchdog.sh"))
        n = _read(NOTE)
        for s in ("t8 (reverse)", "RLKV_PREFETCH_CPU_ROOM=1", "0.15 s", "+1,000", "T220's second run", "Fails if"):
            self.assertIn(s, n, s)
        self.assertEqual(RO.banked_before(NOTE, ARMS), []); self.assertEqual(RO.banked_before(L, ARMS), [])


if __name__ == "__main__":
    unittest.main()
