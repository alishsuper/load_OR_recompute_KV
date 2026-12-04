"""T215 (11-02) -- the offline-estimate rule, after Mooncake's Algorithm 1, beside the rule alone on the three models of slide 14 at up to
8 and 32. The rule's offline mode is off by default and, on, prices the three cuts from the constants while logging the measured terms;
the runner is T213's verbatim but the named lines (three models, the load, the constants, the two cells, the names, the reading); the
reader judges Llama-2 against +300 ms and the other two models as a tie; the launcher takes four-field sessions; the registration precedes
every arm."""
import difflib
import os
import subprocess
import sys
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
def _here_or_outdated(*parts):          # 11-24: the notes and runners of finished tasks moved under outdated_code/, same paths below it
    p = os.path.join(REPO, *parts)
    return p if os.path.exists(p) else os.path.join(REPO, "outdated_code", *parts)
sys.path.insert(0, os.path.join(REPO, "tools"))
import _paths  # noqa: E402,F401 -- every tools/* subfolder on sys.path (12-04)
sys.path.insert(0, os.path.join(REPO, "tests"))
sys.path.append(os.path.join(REPO, "outdated_code", "tools"))   # 12-04: t215_analysis is retired there; this test ran alone only after another test had added the path
sys.path.insert(0, os.path.join(REPO, "lmcache_hook"))
import rlkv_sched_rule as S  # noqa: E402
import t215_analysis as T  # noqa: E402
import registration_order as RO  # noqa: E402

R, L, NOTE = "scripts/t215_offline_estimate.sh", "scripts/gated_t215_launch.sh", "docs/notes/t215_offline_estimate_2026-11-02.md"
ARMS = [f"results/prefetch_ceiling/lm_{s}{m}{k}_s{ld}b4.json" for s, ld in (("e8", 8), ("f8", 8), ("g8", 32), ("h8", 32)) for m in "lqt" for k in "ze"]
NAMED = ("PHASE=${1:?llama|qwen|llama3}", 'case "$PHASE" in llama|qwen|llama3)', 'case "$LOAD" in 8|32)', "LOG=logs/t215_", 'mkdir "$LOCK"',
         "for S in stoch_a stoch_a_w32; do", 'case "$PHASE-$LOAD" in', "  llama-8)", "  llama-32)", "  qwen-8)", "  qwen-32)", "  llama3-8)", "  llama3-32)",
         "esac", 'OFF_ENV="RLKV_SCHED_OFFLINE=1', "OFF_BANNER=$(", "NOOFF=$(", 'say "  T215: offline-estimate banner', 'say "T215 the offline-estimate rule',
         "    nohup systemd-run --user --scope --quiet --unit=rlkv-t215-", 'case "$PHASE" in llama) P=l;; qwen) P=q;; llama3) P=t;; esac',
         'SCHED=stoch_a; [ "$LOAD" = 32 ]', 'LIST="${LMP}${P}z_s${LOAD}b4|4|${SCHED}|Z ${LMP}${P}e_s${LOAD}b4|4|${SCHED}|E"',
         '    E) run_cell "$ARM" "$MB" "$LD" "$RULE_ENV_P $OFF_ENV"', '    *e_*) say "    OFFLINE-ESTIMATE RULE (T215)',
         ".venv/bin/python3 tools/t215_analysis.py", 'echo "=== T215 COMPLETE')
CONSTS = {"llama-8": (282, 2530), "llama-32": (277, 3307), "qwen-8": (268, 11786), "qwen-32": (271, 9458), "llama3-8": (251, 3503), "llama3-32": (238, 3461)}


def _read(p):
    with open(_here_or_outdated(p)) as fh:
        return fh.read()


def _body(text):
    lines = text.split("\n")
    return lines[next(i for i, l in enumerate(lines) if l.startswith("#   usage: scripts/")) + 1:]


class TheOfflineMode(unittest.TestCase):
    def test_off_by_default(self):
        self.assertFalse(S.OFFLINE); self.assertEqual(S.OFFLINE_WS_MS, 0.0); self.assertEqual(S.OFFLINE_T0_MS, 60.0); self.assertEqual(S.OFFLINE_RC_MBPS, 0.0)
        self.assertIn("sched_offline_on", S.stats); self.assertIn("sched_offline_decisions", S.stats); self.assertEqual(S.stats["sched_offline_on"], 0)

    def test_the_constants_replace_the_measured_terms_and_the_measured_terms_are_logged(self):
        p, rc, rs, ws, t0, note = S.offline_terms(290, 9.0e9, 2.4e9, 1.33, 0.19, consts=(282, 2530, 0, 60, 0))
        self.assertEqual((p, rc, rs, ws, t0), (282.0, 0.0, 2.53e9, 0.0, 0.06))
        self.assertEqual(note, " off=1 mp_us=290 mrS_mbps=2400 mwaitS_ms=1330 mt0S_ms=190")
        self.assertEqual(S.cpu_rate(rc), S.H2D_BPS)                                              # r_c 0 -> the host link, never free

    def test_a_llama2_hit_loads_under_the_constants_and_recomputes_under_the_measured_wait(self):
        bpc = 256 * 256 * 1024                                                                   # Llama-2: 256 KB a token a rank
        cut, cls, _, t_load, t_rec = S.decide(4370, 0, 18, 256, bpc, 282, 0, 2530e6, 0.0, t0_s=0.06)
        self.assertEqual(cls, "all"); self.assertLess(t_load, 282e-6 * 4370); self.assertEqual(t_rec, 0.0)   # 0.51 s against 1.23 s of prefill
        cut, cls, _, t_load, t_rec = S.decide(4370, 0, 18, 256, bpc, 282, 0, 2530e6, 1.33, t0_s=0.19)
        self.assertEqual(cls, "recompute")                                                       # the queue wait at the hit decides
        cut, cls, _, _, _ = S.decide(4370, 0, 18, 256, 64 * 256 * 1024, 251, 0, 3503e6, 0.0, t0_s=0.06)   # Llama-3 under the constants
        self.assertEqual(cls, "all")


class T215(unittest.TestCase):
    def test_the_runner_is_t213s_but_the_named_lines(self):
        added = [l[2:] for l in difflib.ndiff(_body(_read("scripts/t213_llama2_cells.sh")), _body(_read(R))) if l.startswith("+ ")]
        hit = [next((i for i, n in enumerate(NAMED) if l.startswith(n)), None) for l in added]
        self.assertNotIn(None, hit, [l for l, h in zip(added, hit) if h is None])
        self.assertEqual(sorted(set(hit)), list(range(len(NAMED))))
        t = _read(R)
        for cell, (p, rs) in CONSTS.items():
            self.assertIn(f'  {cell})'.ljust(13) + f'OFF_C="RLKV_SCHED_OFFLINE_P_US={p} RLKV_SCHED_OFFLINE_RS_MBPS={rs}";;', t, cell)
        self.assertIn('OFF_ENV="RLKV_SCHED_OFFLINE=1 $OFF_C RLKV_SCHED_OFFLINE_WS_MS=0 RLKV_SCHED_OFFLINE_T0_MS=60 RLKV_SCHED_OFFLINE_RC_MBPS=0"', t)
        self.assertIn('    E) run_cell "$ARM" "$MB" "$LD" "$RULE_ENV_P $OFF_ENV"; RULE_ARMS="$RULE_ARMS $ARM";;', t)
        self.assertIn('    *) run_cell "$ARM" "$MB" "$LD" "$RULE_ENV_P"; RULE_ARMS="$RULE_ARMS $ARM";;', t)                    # the rule alone: Z
        self.assertEqual(subprocess.run(["bash", "-n", _here_or_outdated(R)]).returncode, 0)
        self.assertTrue(os.access(_here_or_outdated(R), os.X_OK))

    def test_the_reading(self):
        self.assertTrue(T.REGISTRATION.startswith("2026-11-02, before any arm ran"))
        self.assertEqual([m[0] for m in T.MODELS], ["l", "q", "t"]); self.assertEqual([(l[0], l[2]) for l in T.LOADS], [("s8b4", ("lm_e8", "lm_f8")), ("s32b4", ("lm_g8", "lm_h8"))])
        self.assertEqual(T.BANNERS["e"], ("SCHED RULE ACTIVE", "SCHED OFFLINE ESTIMATE ACTIVE")); self.assertEqual(T.BAND, 300)
        dec = T.decisions("(EngineCore pid=7) RLKV-DEC req=rlkv1 L=5000 gpu=0 hits=4370 hC=0 hS=18 p_us=282 rC_mbps=0 rS_mbps=2530 waitS_ms=0 cut=4370 class=all tie=0 "
                          "t_load_ms=512 t_rec_ms=0 rtt_us=500 rule_us=100 off=1 mp_us=280 mrS_mbps=2500 mwaitS_ms=1300 mt0S_ms=190 admit_ms=1200\n"
                          "RLKV-DEC req=rlkv2 L=5000 gpu=0 hits=4370 hC=0 hS=18 p_us=282 rC_mbps=0 rS_mbps=2530 waitS_ms=0 cut=0 class=recompute tie=0 "
                          "t_load_ms=0 t_rec_ms=1232 rtt_us=500 rule_us=100 admit_ms=1200\n")
        self.assertEqual(dec, {"classes": {"all": 1, "recompute": 1}, "n": 2, "load_ms": 512.0, "mwait_ms": 1300.0})
        out = []
        self.assertEqual(T.report(("lm_zq", "lm_zr"), out=out.append), {})
        self.assertEqual(sum("PENDING" in l for l in out), 0)                                     # unknown prefixes: no session of any load
        out = []
        T.report(("lm_e8",), out=out.append)
        self.assertEqual(sum(("PENDING" in l) or ("mean TTFT" in l) for l in out), 3)          # one busy session, three models: each read or PENDING (the test survives its own run)

    def test_the_launcher_and_the_registration(self):
        t = _read(L)
        self.assertIn('until grep -qE "=== T213 (FINISHED|NOT RUN)" logs/t213_launch.log', t); self.assertIn("RUNNER=scripts/t215_offline_estimate.sh", t)
        self.assertIn("RLKV_T215_SESSIONS:-llama e8 forward 8|llama3 e8 forward 8|qwen e8 forward 8|llama f8 reverse 8|", t)
        self.assertIn("|qwen h8 reverse 32}", t); self.assertIn('LOAD=$4', t); self.assertIn('bash "$RUNNER" "$PHASE" "$SFX" "$ORDER" "$LOAD"', t)
        self.assertIn("logs/T215_HOLD", t); self.assertNotIn("git merge", t); self.assertIn("for S in stoch_a stoch_a_w32; do", t)
        self.assertIn("for W in hiloc4800L hiloc4800 hiloc4800T3L; do", t); self.assertIn('grep -q "SCHED OFFLINE ESTIMATE ACTIVE" lmcache_hook/rlkv_sched_rule.py', t)
        for a in ARMS:
            self.assertIn(os.path.basename(a)[:-5], t)
        self.assertEqual(subprocess.run(["bash", "-n", _here_or_outdated(L)]).returncode, 0)
        n = _read(NOTE)
        for s in ('"put this on slide 30"', "e8", "f8", "g8", "h8", "RLKV_SCHED_OFFLINE=1", "+300", "never \"Mooncake\"", "no queue term", "60 ms"):
            self.assertIn(s, n, s)
        self.assertEqual(RO.banked_before(NOTE, ARMS), []); self.assertEqual(RO.banked_before(L, ARMS), [])


if __name__ == "__main__":
    unittest.main()
