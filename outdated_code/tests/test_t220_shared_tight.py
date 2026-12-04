"""T220 (11-03) -- decision 1 + decision 2 against every baseline on a shared host (Llama-3 at 16, 4 GB tier, the writer). The runner is T216's verbatim but the named lines; the reader's bars; the launcher waits for T216; the
registration precedes every arm."""
import difflib
import os
import subprocess
import sys
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
sys.path.insert(0, os.path.join(REPO, "tests"))
import analyze_both_decisions_shared_host as T  # noqa: E402
import registration_order as RO  # noqa: E402

R, L, NOTE = "scripts/t220_shared_tight.sh", "scripts/gated_t220_launch.sh", "docs/notes/t220_shared_tight_2026-11-03.md"
ARMS = [f"results/prefetch_ceiling/lm_{s}t{k}_s16b4.json" for s in ("s8", "t8") for k in "naezpg"]
NAMED = ('case "$PHASE" in llama|qwen|llama3) ;; *) echo "phase must be llama, qwen or llama3 (T220', "LOG=logs/t220_shared_tight_", 'mkdir "$LOCK"', "LM_CPU_GB=4;",
         'case "$PHASE" in llama3) OFF_C=', 'OFF_ENV="RLKV_SCHED_OFFLINE=1', "OFF_BANNER=$(", 'say "  T220: offline-estimate banner', 'say "T220 ',
         "ENV_E=", 'LIST="', "    nohup systemd-run --user --scope --quiet --unit=rlkv-t220-", '  case "$KIND" in N) E="$ENV_N";;',
         '    *e_s16b4) say "    OFFLINE-ESTIMATE RULE (T220)', ".venv/bin/python3 tools/analyze_both_decisions_shared_host.py", 'echo "=== T220 COMPLETE')


def _read(p):
    with open(os.path.join(REPO, p)) as fh:
        return fh.read()


def _body(text):
    lines = text.split("\n")
    return lines[next(i for i, l in enumerate(lines) if l.startswith("#   usage: scripts/")) + 1:]


class T220(unittest.TestCase):
    def test_the_runner_is_t216s_but_the_named_lines(self):
        added = [l[2:] for l in difflib.ndiff(_body(_read("scripts/t216_shared_up16.sh")), _body(_read(R))) if l.startswith("+ ")]
        hit = [next((i for i, n in enumerate(NAMED) if l.startswith(n)), None) for l in added]
        self.assertNotIn(None, hit, [l for l, h in zip(added, hit) if h is None])
        self.assertEqual(sorted(set(hit)), list(range(len(NAMED))))
        t = _read(R)
        self.assertIn('LIST="${LMP}${P}n_s16b4|4|stoch_a_w16|${WL}|1000|N ${LMP}${P}a_s16b4|4|stoch_a_w16|${WL}|1000|A ${LMP}${P}e_s16b4|4|stoch_a_w16|${WL}|1000|E ${LMP}${P}z_s16b4|4|stoch_a_w16|${WL}|1000|Z ${LMP}${P}p_s16b4|4|stoch_a_w16|${WL}|1000|P ${LMP}${P}g_s16b4|4|stoch_a_w16|${WL}|1000|G"', t)
        self.assertIn('ENV_E="$TIMERS_ENV $MEASURE_ENV_L $RULE_ENV $FIX_ENV $OFF_ENV"', t); self.assertIn('E) E="$ENV_E";;', t)
        self.assertIn('llama3) OFF_C="RLKV_SCHED_OFFLINE_P_US=250 RLKV_SCHED_OFFLINE_RS_MBPS=2355";; qwen) OFF_C="RLKV_SCHED_OFFLINE_P_US=270 RLKV_SCHED_OFFLINE_RS_MBPS=2809";;', t)
        self.assertIn("COTENANT_PH=250; COTENANT_MAX_GB=1500", t); self.assertIn("LM_CPU_GB=4; LM_REQS=1000", t)
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, R)]).returncode, 0)
        self.assertTrue(os.access(os.path.join(REPO, R), os.X_OK))

    def test_the_reading(self):
        self.assertTrue(T.REGISTRATION.startswith("2026-11-03, before any arm ran"))
        self.assertEqual((T.STATE, T.PREFIXES, T.KINDS), ('s16b4', ('lm_s8', 'lm_t8'), ('n', 'a', 'e', 'z', 'p', 'g'))); self.assertEqual(T.BAND, 300)
        self.assertEqual([m[0] for m in T.MODELS], ["t", "q"])
        out = []
        v = T.report(("lm_zq", "lm_zr"), out=out.append)
        self.assertEqual(sorted(v), ["Llama-3-8B", "Qwen2.5-7B"])
        self.assertEqual(sum("PENDING --" in l for l in out), 4)

    def test_the_slide_data(self):
        """decision_2_P (11-04) reads cells(): per model the runs, the verdicts; a banked session carries every field the slide reads."""
        d = T.cells(("lm_zq", "lm_zr"))
        self.assertEqual(sorted(d), ["Llama-3-8B", "Qwen2.5-7B"])
        for c in d.values():
            self.assertEqual((c["runs"], c["n_runs"], c["preload_hurts_writing"], c["gated_best_of_six"]), ([None, None], 0, "PENDING", "PENDING"))
        if not os.path.exists(os.path.join(REPO, "results", "prefetch_ceiling", "lm_s8tg_s16b4.json")):
            return
        r = T.cells(("lm_s8",))["Llama-3-8B"]["runs"][0]
        for f in ("ttft_s", "store_waits", "queue_wait_s", "writer_gb", "decode_ms", "promote_gb", "d", "gate"):
            self.assertIn(f, r, f)
        self.assertAlmostEqual(r["ttft_s"]["z"]["whole"], 16.66, delta=0.01); self.assertEqual(r["store_waits"]["p"], 2661)   # the pilot as reported 11-04
        self.assertGreater(r["decode_ms"]["p"]["writing"], r["decode_ms"]["z"]["writing"]); self.assertGreater(r["promote_gb"]["p"], r["promote_gb"]["g"])
        self.assertEqual(sorted(r["d"]), ["quiet", "whole", "writing"]); self.assertEqual(len(r["d"]["whole"]["gz"]), 3)

    def test_the_launcher_and_the_registration(self):
        t = _read(L)
        self.assertIn("PRED=T216; PREDLOG=logs/t216_launch.log", t); self.assertIn('until grep -qE "=== $PRED (FINISHED|NOT RUN)" "$PREDLOG"', t)
        self.assertIn("RUNNER=scripts/t220_shared_tight.sh", t); self.assertIn("RLKV_T220_SESSIONS:-llama3 s8 forward", t); self.assertIn("logs/T220_HOLD", t); self.assertNotIn("git merge", t)
        for a in ARMS:
            self.assertIn(os.path.basename(a)[:-5], t)
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, L)]).returncode, 0)
        n = _read(NOTE)
        for s in ("s8 (forward)", "4 GB per rank", "always keep three baselines", "+300", "store-path waits", "D'"):
            self.assertIn(s, n, s)
        self.assertEqual(RO.banked_before(NOTE, ARMS), []); self.assertEqual(RO.banked_before(L, ARMS), [])


if __name__ == "__main__":
    unittest.main()
