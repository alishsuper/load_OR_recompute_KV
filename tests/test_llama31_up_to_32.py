"""T237 (H31, 11-08) -- P2's nine arms on Llama-3.1-8B at up to 32: T231's runner but the named lines (the load, the 8 GB tier, arm f = E2, the
names); T232's nine-arm reader at s32b4 / 8 GB / no pilot; the launcher after T236 with the futility check; the registration precedes every arm."""
import difflib
import os
import subprocess
import sys
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
def _here_or_outdated(*parts):          # 11-24: the retired tasks' runners moved under outdated_code/, same paths below it
    p = os.path.join(REPO, *parts)
    return p if os.path.exists(p) else os.path.join(REPO, "outdated_code", *parts)
sys.path.insert(0, os.path.join(REPO, "tools"))
import _paths  # noqa: E402,F401 -- every tools/* subfolder on sys.path (12-04)
sys.path.insert(0, os.path.join(REPO, "tests"))
import t237_analysis as T  # noqa: E402
import registration_order as RO  # noqa: E402

R, L, NOTE = "scripts/t237_llama31_at32.sh", "scripts/gated_t237_launch.sh", "docs/notes/t237_llama31_at32_2026-11-08.md"
ARMS = [f"results/prefetch_ceiling/lm_{s}v{k}_s32b4.json" for s in ("m8", "p8") for k in "naezpgcdf"]
NAMED = ('case "$PHASE" in llama|qwen|llama3|llama31) ;; *) echo "phase must be llama, qwen, llama3 or llama31 (T237', "LOG=logs/t237_llama31_at32_", 'mkdir "$LOCK"',
         "LM_CPU_GB=8;", 'say "T237 ', "ENV_F=", 'LIST="', '  case "$KIND" in', "    *e_s32b4) say", "    *p_s32b4) say", "    *g_s32b4) say", "    *c_s32b4) say",
         "    *d_s32b4) say", "    *f_s32b4) say", "    nohup systemd-run --user --scope --quiet --unit=rlkv-t237-", ".venv/bin/python3 tools/t237_analysis.py", 'echo "=== T237 COMPLETE',
         '[ "$(tools/tier_ident.sh ', 'say "substrate PRE-REGISTERED (T500)')   # 12-16: this runner follows the tier drive; the archived T231 names the drive it ran on
NEW_LINES = 2   # ENV_F and the f check line


_FLAT = __import__("re").compile(r"tools/(?:analysis|cotenants|drive|figures|guards|hooks|run)/")   # 12-04: tools/ in subfolders; archived runners keep the flat paths


def _flat(s):
    return _FLAT.sub("tools/", s)

def _read(p):
    with open(_here_or_outdated(p)) as fh:
        return _flat(fh.read())   # 12-04: compare without the tools/ subfolders


def _body(text):
    lines = text.split("\n")
    return lines[next(i for i, l in enumerate(lines) if l.startswith("#   usage: ")) + 1:]


class T237(unittest.TestCase):
    def test_the_runner_is_t231s_but_the_named_lines(self):
        diff = list(difflib.ndiff(_body(_read("scripts/t231_llama31_at16.sh")), _body(_read(R))))
        added = [l[2:] for l in diff if l.startswith("+ ")]
        hit = [next((i for i, n in enumerate(NAMED) if l.startswith(n)), None) for l in added]
        self.assertNotIn(None, hit, [l for l, h in zip(added, hit) if h is None])
        self.assertEqual(sorted(set(hit)), list(range(len(NAMED))))
        self.assertEqual(len([l for l in diff if l.startswith("- ")]), len(added) - NEW_LINES, "every named line replaces one of T231's, plus ENV_F and the f check")
        t = _read(R)
        self.assertEqual(t.count("_s32b4|4|stoch_a_w32|"), 9); self.assertNotIn("_s16b4|4|stoch_a_w16|", t); self.assertIn('F) E="$ENV_F";;', t)
        self.assertIn("phase_llama31() { MODEL=unsloth/Llama-3.1-8B-Instruct; TP=2;", t); self.assertIn("llama31) P=v; WL=hiloc4800T3L;;", t)
        self.assertIn("RLKV_PREFETCH_DRIVE_RECENT_N=3 RLKV_PREFETCH_ABANDON=1 RLKV_PREFETCH_INFLIGHT_MB=512", t); self.assertIn("COTENANT_PH=250; COTENANT_MAX_GB=1500", t)
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, R)]).returncode, 0)
        self.assertTrue(os.access(os.path.join(REPO, R), os.X_OK))

    def test_the_reading(self):
        self.assertTrue(T.REGISTRATION.startswith("2026-11-08, before any arm ran"))
        self.assertEqual((T.LETTER, T.MODEL, T.STATE, T.PILOT, T.PREFIXES, T.KINDS, T.VARIANTS, T.OTHERS, T.BAND),
                         ("v", "Llama-3.1-8B", "s32b4", (), ("lm_m8", "lm_p8"), ("n", "a", "e", "z", "p", "g", "c", "d", "f"), "gcdf", "naezp", 300))
        out = []
        v = T.report(("lm_zq", "lm_zr"), out=out.append)
        self.assertEqual(set(v.values()), {"PENDING"}); self.assertEqual(T.futility("lm_zq"), "PENDING"); self.assertIsNone(T.pilot(out=lambda *_: None))
        self.assertIn("pooled_e2", v); self.assertTrue(any(l.startswith("POOLED (registered 11-09") for l in out))

    def test_the_pooled_reading(self):
        """11-09 (registered before any arm): the fastest arm in every session AND the mean margin under -300 against every other arm."""
        self.assertEqual(T.pooled([[-700, -500], [-190, -400]]), "CONFIRMS")   # a split per-session bar, the pooled mean clears it
        self.assertEqual(T.pooled([[-700, -500], [-150, -100]]), "REFUTES")    # the mean against the second arm is -300: not under
        self.assertEqual(T.pooled([[-900, -900], [+50, -900]]), "REFUTES")     # not the fastest in the second session
        self.assertEqual(T.pooled([[-900, -900], None]), "PENDING"); self.assertEqual(T.pooled([[-900, -900]]), "PENDING")

    def test_the_launcher_and_the_registration(self):
        t = _read(L)
        self.assertIn("PRED=T236; PREDLOG=logs/t236_launch.log", t); self.assertIn("RUNNER=scripts/t237_llama31_at32.sh", t)
        self.assertIn("RLKV_T237_SESSIONS:-llama31 m8 forward|llama31 p8 reverse", t); self.assertIn('FUT=$(.venv/bin/python3 tools/t237_analysis.py --futility lm_m8', t)
        self.assertIn('[ "$FUT" = STOP ] && {', t); self.assertIn("=== T237 FINISHED", t); self.assertIn("logs/T237_HOLD", t)
        self.assertNotIn("--offc", t); self.assertNotIn("git merge", t); self.assertNotIn("lm_f5", t); self.assertNotIn("lm_g6", t)
        for a in ARMS:
            self.assertIn(os.path.basename(a)[:-5], t)
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, L)]).returncode, 0)
        self.assertIn('"scripts/gated_t237_launch.sh|logs/t237_launch.log|=== T237 FINISHED"', _read("tools/guards/launcher_watchdog.sh"))
        n = _read(NOTE)
        for s in ("m8 (forward)", "p8 (reverse)", "8 GB", "up to 32", "futility", "over-refused", "Fails if", "E2"):
            self.assertIn(s, n, s)
        self.assertEqual(RO.banked_before(NOTE, ARMS), []); self.assertEqual(RO.banked_before(L, ARMS), [])


if __name__ == "__main__":
    unittest.main()
