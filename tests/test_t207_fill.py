"""T207 (10-30) -- the empty cells of the wait-used table: Qwen2.5 at the full rate, Llama-3 with another job writing and Llama-3 under
the trace at the reads' rate. Each runner is its base verbatim but the named lines (the names, the timing env and its preflight, the
cells, the reading); the reader reads each base's bars and no overall bar; the launcher waits for T206 and runs six sessions; the
registration precedes every arm."""
import difflib
import os
import subprocess
import sys
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
sys.path.insert(0, os.path.join(REPO, "tests"))
import t207_analysis as T  # noqa: E402
import registration_order as RO  # noqa: E402

BASES = {"qwen": "t187_fit_full", "shared3": "t197_shared_preload", "trace": "t198_trace_preload"}
L, NOTE = "scripts/gated_t207_launch.sh", "docs/notes/t207_fill_2026-10-30.md"
ARMS = ([f"results/prefetch_ceiling/lm_{s}q{k}_s8b4.json" for s in ("e7", "f7") for k in "zf"]
        + [f"results/prefetch_ceiling/lm_{s}t{k}_s8b4.json" for s in ("i7", "j7") for k in "zv"]
        + [f"results/prefetch_ceiling/lm_{s}t{k}_mc.json" for s in ("k7", "m7") for k in "zv"])
V3 = ('V3_ENV="RLKV_PREFETCH_AT_ARRIVAL=1 RLKV_PREFETCH_PIN_FRAC=0.25 RLKV_PREFETCH_TTL_S=120 RLKV_PREFETCH_MIN_AHEAD=1 RLKV_PREFETCH_LEVERS=1 '
      'RLKV_PREFETCH_FIT_FRAC=0.8 RLKV_PREFETCH_PARALLEL=2 RLKV_PREFETCH_RATE_WINDOW_S=60 RLKV_PREFETCH_RATE=realized RLKV_PREFETCH_REAL_MIN=4 '
      'RLKV_PREFETCH_REAL_BOOT=0.5"')
COMMON = ('case "$PHASE" in', "LOG=logs/t207_fill_", 'mkdir "$LOCK"', 'say "T207', "    nohup systemd-run --user --scope --quiet --unit=rlkv-t207-",
          ".venv/bin/python3 tools/t207_analysis.py --cell", 'echo "=== T207 COMPLETE')
V3_LINES = (V3, "V3B=$(env $RULE_ENV $V3_ENV", 'LEV_BANNER=$(echo "$V3B"', 'say "  T207: levers banner', '[ "${LEV_BANNER:-0}" -ge 1 ] && [ "${REAL_BANNER:-0}" -ge 1 ] && [ "${V3_GATE:-0}" = 0 ] || PRE_OK=0')
NAMED = {"qwen": COMMON + ("PHASE=${1:?qwen}", "P=q   # T207"),
         "shared3": COMMON + V3_LINES + ('ENV_N="$TIMERS_ENV $MINRET_ENV $FIX_ENV"; ENV_A=', 'LIST="${LMP}tz_s8b4|4|stoch_a|hiloc4800T3L|1000|Z ${LMP}tv_s8b4|4|stoch_a|hiloc4800T3L|1000|V"   # T207',
                                         '  case "$KIND" in N)', "    *tv_*) say"),
         "trace": COMMON + V3_LINES + ('LIST="${LMP}${P}z_mc|4|trace|Z ${LMP}${P}v_mc|4|trace|V"   # T207', '    V) run_cell "$ARM" "$MB" "$LD" "$RULE_ENV_P $V3_ENV"', "    *v_*) say")}


def _read(p):
    with open(os.path.join(REPO, p)) as fh:
        return fh.read()


def _body(text):
    lines = text.split("\n")
    return lines[next(i for i, l in enumerate(lines) if l.startswith("#   usage: scripts/")) + 1:]


class TheRunners(unittest.TestCase):
    def test_each_is_its_base_but_the_named_lines(self):
        for cell, base in BASES.items():
            r = f"scripts/t207_fill_{cell}.sh"; named = NAMED[cell]
            added = [l[2:] for l in difflib.ndiff(_body(_read(f"scripts/{base}.sh")), _body(_read(r))) if l.startswith("+ ")]
            hit = [next((i for i, n in enumerate(named) if l.startswith(n)), None) for l in added]
            self.assertNotIn(None, hit, (cell, [l for l, h in zip(added, hit) if h is None]))
            self.assertEqual(sorted(set(hit)), list(range(len(named))), (cell, sorted(set(hit))))
            self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, r)]).returncode, 0)
            self.assertTrue(os.access(os.path.join(REPO, r), os.X_OK))

    def test_the_arms_envs(self):
        q = _read("scripts/t207_fill_qwen.sh")
        self.assertIn('LIST="${LMP}${P}z_s8b4|4|stoch_a|Z ${LMP}${P}f_s8b4|4|stoch_a|F"; fi', q)             # the base's non-Llama-3 branch: z and f
        self.assertIn("RLKV_PREFETCH_RATE=full", q); self.assertIn("RLKV_PREFETCH_WHOLE=1", q)
        self.assertIn('if [ "$PHASE" = qwen ]; then RULE_ENV_P="$TIMERS_ENV $MEASURE_ENV_Q $RULE_ENV $FIX_ENV"', q)   # Qwen2.5's prefill constant
        for c in ("shared3", "trace"):
            t = _read(f"scripts/t207_fill_{c}.sh")
            v = next(l for l in t.split("\n") if l.startswith('V3_ENV="'))
            self.assertIn("RLKV_PREFETCH_RATE=realized", v)
            for k in ("RLKV_PREFETCH_RATE=full", "RLKV_PREFETCH_WHOLE", "RLKV_PREFETCH_OUTCOME"):
                self.assertNotIn(k, v)
            self.assertEqual(v.split("   #")[0], "V3_ENV=" + _read("scripts/t186_timing_rule.sh").split("\nV3_ENV=", 1)[1].split("   #")[0])   # T186's, verbatim
        s = _read("scripts/t207_fill_shared3.sh")
        self.assertIn('ENV_V="$ENV_Z $V3_ENV"', s); self.assertIn("${RLKV_T197_AFFINE:-}", s)               # the probe and T197's read-fix switch kept


class TheReaderTheLauncherTheNote(unittest.TestCase):
    def test_the_cells_and_their_bars(self):
        self.assertTrue(T.REGISTRATION.startswith("2026-10-30, before any arm ran"))
        self.assertEqual(T.CELLS, {"qwen": ("lm_e7", "lm_f7"), "shared3": ("lm_i7", "lm_j7"), "trace": ("lm_k7", "lm_m7")})
        self.assertNotIn("qwen", T.T87.LETTER); self.assertNotIn("qwen", T.T87.KINDS)            # T187's dicts untouched: test_t187 pins them
        self.assertEqual(T.F_BANNERS["f"], T.T87.BANNERS["f"])
        out = []
        for c in T.CELLS:
            v = T.cell(c, ["lm_zq", "lm_zr"], out=out.append)
            self.assertEqual(v, {"1": "PENDING", "2": "PENDING"}, c)
        self.assertIsNone(T.gated_share("lm_zqto_s8b4"))

    def test_the_launcher_and_the_registration(self):
        t = _read(L)
        self.assertIn('until grep -qE "=== T206 (FINISHED|NOT RUN)" logs/t206_launch.log', t)
        self.assertLess(t.index("=== T206 (FINISHED|NOT RUN)"), t.index('tools/chain_gate.sh "$RUNNER"')); self.assertNotIn("git merge", t)
        self.assertIn('for SESSION in "qwen qwen e7 forward" "qwen qwen f7 reverse" "shared3 llama3 i7 forward" "shared3 llama3 j7 reverse" '
                      '"trace llama3 k7 forward" "trace llama3 m7 reverse"; do', t)
        self.assertIn("RUNNER=scripts/t207_fill_qwen.sh", t); self.assertIn("RUNNER=scripts/t207_fill_$CELL.sh", t)
        self.assertIn("logs/T207_HOLD", t); self.assertIn("logs/T207_RESUME", t); self.assertNotIn("T206_HOLD", t)
        for a in ARMS:
            self.assertIn(os.path.basename(a)[:-5], t)
        self.assertIn("tools/t207_analysis.py --all", t); self.assertIn('echo "=== T207 FINISHED', t)
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, L)]).returncode, 0)
        n = _read(NOTE)
        for s in ('"run it"', "e7 (forward) and f7 (reverse)", "i7 (forward) and j7 (reverse)", "k7 (forward) and m7 (reverse)",
                  "Expectation, stated before the run", "No overall bar", "only on the user's release"):
            self.assertIn(s, n, s)
        self.assertEqual(RO.banked_before(NOTE, ARMS), []); self.assertEqual(RO.banked_before(L, ARMS), [])


if __name__ == "__main__":
    unittest.main()
