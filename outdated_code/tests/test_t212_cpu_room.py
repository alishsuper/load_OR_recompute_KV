"""T212 (11-01) -- the CPU tier's room on Llama-2 (T211's loss at up to 16 removed). The runner is T211's verbatim but the named lines
(one schedule, the new env and its preflight, two cells, the names, the reading); the reader judges the loss removed and the store path's
waits per session and reports T211 beside; the launcher waits for T211 and runs two sessions; T210 now waits behind T212; the hook's
flag rides only on the c arm's env; the registration precedes every arm."""
import difflib
import os
import subprocess
import sys
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
sys.path.insert(0, os.path.join(REPO, "tests"))
import analyze_cpu_tier_room_llama2 as T  # noqa: E402
import registration_order as RO  # noqa: E402

R, L, NOTE = "scripts/t212_cpu_room.sh", "scripts/gated_t212_launch.sh", "docs/notes/t212_cpu_room_2026-11-01.md"
ARMS = [f"results/prefetch_ceiling/lm_{s}l{k}_s16b4.json" for s in ("x7", "y7") for k in "zc"]
NAMED = ("LOG=logs/t212_", 'mkdir "$LOCK"', 'C_ENV="$W_ENV RLKV_PREFETCH_CPU_ROOM=1', "for S in stoch_a_w16; do   # T212", "CR_BANNER=$(env",
         "NOCR=$(env", 'say "  T212:', '[ "${CR_BANNER:-0}" -ge 1 ]', 'say "T212 the CPU',
         "    nohup systemd-run --user --scope --quiet --unit=rlkv-t212-", 'LIST="${LMP}${P}z_s16b4|4|stoch_a_w16|Z ${LMP}${P}c_s16b4',
         '    C) run_cell "$ARM" "$MB" "$LD" "$RULE_ENV_P $C_ENV"', '    *c_*) say "    RULE + THE GATED TIMING CHOICE + THE CPU ROOM (T212)',
         ".venv/bin/python3 tools/analyze_cpu_tier_room_llama2.py", 'echo "=== T212 COMPLETE')


def _read(p):
    with open(os.path.join(REPO, p)) as fh:
        return fh.read()


def _body(text):
    lines = text.split("\n")
    return lines[next(i for i, l in enumerate(lines) if l.startswith("#   usage: scripts/")) + 1:]


class T212(unittest.TestCase):
    def test_the_runner_is_t211s_but_the_named_lines(self):
        added = [l[2:] for l in difflib.ndiff(_body(_read("scripts/t211_llama2_load.sh")), _body(_read(R))) if l.startswith("+ ")]
        hit = [next((i for i, n in enumerate(NAMED) if l.startswith(n)), None) for l in added]
        self.assertNotIn(None, hit, [l for l, h in zip(added, hit) if h is None])
        self.assertEqual(sorted(set(hit)), list(range(len(NAMED))))
        t = _read(R)
        self.assertIn('C_ENV="$W_ENV RLKV_PREFETCH_CPU_ROOM=1 RLKV_PREFETCH_CPU_ROOM_HOLD_S=30"', t)                     # the one new env, on W's
        self.assertIn('LIST="${LMP}${P}z_s16b4|4|stoch_a_w16|Z ${LMP}${P}c_s16b4|4|stoch_a_w16|C"', t)
        self.assertIn('    C) run_cell "$ARM" "$MB" "$LD" "$RULE_ENV_P $C_ENV"', t)
        self.assertIn('W_ENV="${O_ENV/RLKV_PREFETCH_PIN_FRAC=0.25/RLKV_PREFETCH_PIN_FRAC=0.5}"', t)                       # T199's env, kept
        w_env = next(l for l in t.split("\n") if l.startswith("W_ENV="))
        self.assertNotIn("CPU_ROOM", w_env, "the room check rides on the c arm only")
        self.assertNotIn("s32b4", t.split("LIST=", 1)[1].split("\n")[0])                                                 # up to 16 only
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, R)]).returncode, 0)
        self.assertTrue(os.access(os.path.join(REPO, R), os.X_OK))

    def test_the_two_bars_and_t211_beside(self):
        self.assertTrue(T.REGISTRATION.startswith("2026-11-01, before any arm ran"))
        self.assertEqual([(s, k) for s, _, k in T.LOADS], [("s16b4", ("z", "c"))]); self.assertEqual((T.LETTER, T.BAND, T.WAITS_BAR), ("l", 300.0, 100))
        self.assertEqual(T.BANNERS["c"][-1], "PREFETCH CPU ROOM ACTIVE")
        out = []
        self.assertEqual(T.report(("lm_zq", "lm_zr"), out=out.append), {"s16b4": {"loss": "PENDING", "waits": "PENDING"}})
        self.assertTrue(any("T211" in l for l in out), out)
        self.assertEqual(T.lmcache_waits("lm_no_such_arm"), (0, 0))

    def test_the_launcher_the_queue_order_and_the_registration(self):
        t = _read(L)
        self.assertIn('until grep -qE "=== T211 (FINISHED|NOT RUN)" logs/t211_launch.log', t); self.assertIn("RUNNER=scripts/t212_cpu_room.sh", t)
        self.assertIn('for SESSION in "llama x7 forward" "llama y7 reverse"; do', t); self.assertIn("logs/T212_HOLD", t); self.assertNotIn("git merge", t)
        self.assertIn('"PREFETCH CPU ROOM ACTIVE"', t)
        for a in ARMS:
            self.assertIn(os.path.basename(a)[:-5], t)
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, L)]).returncode, 0)
        self.assertIn('until grep -qE "=== T212 (FINISHED|NOT RUN)" logs/t212_launch.log', _read("scripts/gated_t210_launch.sh"))   # T210 behind T212
        n = _read(NOTE)
        for s in ('"ok build it"', "x7 (forward) and y7 (reverse)", "Expectation, stated before the run", "Fails if", "T210", "500", "RLKV_PREFETCH_CPU_ROOM=1"):
            self.assertIn(s, n, s)
        self.assertEqual(RO.banked_before(NOTE, ARMS), []); self.assertEqual(RO.banked_before(L, ARMS), [])


if __name__ == "__main__":
    unittest.main()
