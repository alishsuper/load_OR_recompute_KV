"""T219 (11-03) -- decision 1 against all three baselines on a shared drive (slide 16's setting + the estimate). The runner is T216's verbatim but the named lines; the reader's bars; the launcher waits for T220; the
registration precedes every arm."""
import difflib
import os
import subprocess
import sys
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
sys.path.insert(0, os.path.join(REPO, "tests"))
import t219_analysis as T  # noqa: E402
import registration_order as RO  # noqa: E402

R, L, NOTE = "scripts/t219_shared_all.sh", "scripts/gated_t219_launch.sh", "docs/notes/t219_shared_all_2026-11-03.md"
ARMS = [f"results/prefetch_ceiling/lm_{s}{m}{k}_s8b4.json" for s in ("u8", "v8") for m in "tq" for k in "naez"]
NAMED = ('case "$PHASE" in llama|qwen|llama3) ;; *) echo "phase must be llama, qwen or llama3 (T219', "LOG=logs/t219_shared_all_", 'mkdir "$LOCK"',
         'case "$PHASE" in llama3) OFF_C=', 'OFF_ENV="RLKV_SCHED_OFFLINE=1', "OFF_BANNER=$(", 'say "  T219: offline-estimate banner', 'say "T219 ',
         "ENV_E=", 'LIST="', "    nohup systemd-run --user --scope --quiet --unit=rlkv-t219-", '  case "$KIND" in N) E="$ENV_N";;',
         '    *e_s8b4) say "    OFFLINE-ESTIMATE RULE (T219)', ".venv/bin/python3 tools/t219_analysis.py", 'echo "=== T219 COMPLETE', 'case "$PHASE" in llama) P=l; WL=hiloc4800L;; qwen) P=q; WL=hiloc4800;; llama3) P=t; WL=hiloc4800T3L;; esac   # T219')


def _read(p):
    with open(os.path.join(REPO, p)) as fh:
        return fh.read()


def _body(text):
    lines = text.split("\n")
    return lines[next(i for i, l in enumerate(lines) if l.startswith("#   usage: scripts/")) + 1:]


class T219(unittest.TestCase):
    def test_the_runner_is_t216s_but_the_named_lines(self):
        added = [l[2:] for l in difflib.ndiff(_body(_read("scripts/t216_shared_up16.sh")), _body(_read(R))) if l.startswith("+ ")]
        hit = [next((i for i, n in enumerate(NAMED) if l.startswith(n)), None) for l in added]
        self.assertNotIn(None, hit, [l for l, h in zip(added, hit) if h is None])
        self.assertEqual(sorted(set(hit)), list(range(len(NAMED))))
        t = _read(R)
        self.assertIn('LIST="${LMP}${P}n_s8b4|4|stoch_a|${WL}|1000|N ${LMP}${P}a_s8b4|4|stoch_a|${WL}|1000|A ${LMP}${P}e_s8b4|4|stoch_a|${WL}|1000|E ${LMP}${P}z_s8b4|4|stoch_a|${WL}|1000|Z"', t)
        self.assertIn('ENV_E="$TIMERS_ENV $MEASURE_ENV_L $RULE_ENV $FIX_ENV $OFF_ENV"', t); self.assertIn('E) E="$ENV_E";;', t)
        self.assertIn('llama3) OFF_C="RLKV_SCHED_OFFLINE_P_US=250 RLKV_SCHED_OFFLINE_RS_MBPS=2355";; qwen) OFF_C="RLKV_SCHED_OFFLINE_P_US=270 RLKV_SCHED_OFFLINE_RS_MBPS=2809";;', t)
        self.assertIn("COTENANT_PH=250; COTENANT_MAX_GB=1500", t); self.assertIn("LM_CPU_GB=24; LM_REQS=1000", t)
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, R)]).returncode, 0)
        self.assertTrue(os.access(os.path.join(REPO, R), os.X_OK))

    def test_the_reading(self):
        self.assertTrue(T.REGISTRATION.startswith("2026-11-03, before any arm ran"))
        self.assertEqual((T.STATE, T.PREFIXES, T.KINDS), ('s8b4', ('lm_u8', 'lm_v8'), ('n', 'a', 'e', 'z'))); self.assertEqual(T.BAND, 300)
        self.assertEqual([m[0] for m in T.MODELS], ["t", "q"])
        out = []
        v = T.report(("lm_zq", "lm_zr"), out=out.append)
        self.assertEqual(sorted(v), ["Llama-3-8B", "Qwen2.5-7B"])
        self.assertEqual(sum("PENDING --" in l for l in out), 4)

    def test_the_slide_data(self):
        """16_2 (11-04) reads cells(): per model the runs and the verdict; a banked pair carries every field the slide reads."""
        d = T.cells(("lm_zq", "lm_zr"))
        self.assertEqual(sorted(d), ["Llama-3-8B", "Qwen2.5-7B"])
        for c in d.values():
            self.assertEqual((c["runs"], c["n_runs"], c["verdict"]), ([None, None], 0, "PENDING"))
        if not os.path.exists(os.path.join(REPO, "results", "prefetch_ceiling", "lm_v8tn_s8b4.json")):
            return
        c = T.cells()["Llama-3-8B"]
        self.assertEqual((c["n_runs"], c["verdict"]), (2, "CONFIRMS"))                                   # banked 11-04 13:52
        for r in c["runs"]:
            for f in ("ttft_s", "d", "classes", "writer_gb", "queue_wait_s"):
                self.assertIn(f, r, f)
            self.assertLess(r["d"]["whole"]["n"][0], -300); self.assertEqual(sorted(r["d"]), ["quiet", "whole", "writing"])
            self.assertEqual(r["classes"]["e"].get("recompute", 0), 0)                                    # the estimate loads every hit

    def test_the_launcher_and_the_registration(self):
        t = _read(L)
        self.assertIn("PRED=T220; PREDLOG=logs/t220_launch.log", t); self.assertIn('until grep -qE "=== $PRED (FINISHED|NOT RUN)" "$PREDLOG"', t)
        self.assertIn("RUNNER=scripts/t219_shared_all.sh", t); self.assertIn("RLKV_T219_SESSIONS:-llama3 u8 forward|llama3 v8 reverse|qwen u8 forward|qwen v8 reverse", t); self.assertIn("logs/T219_HOLD", t); self.assertNotIn("git merge", t)
        for a in ARMS:
            self.assertIn(os.path.basename(a)[:-5], t)
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, L)]).returncode, 0)
        n = _read(NOTE)
        for s in ("u8 (forward)", "v8 (reverse)", "always keep three baselines", "-300", "Llama-2 is not run"):
            self.assertIn(s, n, s)
        self.assertEqual(RO.banked_before(NOTE, ARMS), []); self.assertEqual(RO.banked_before(L, ARMS), [])


if __name__ == "__main__":
    unittest.main()
