"""T169 (10-17) -- T_SSD seen on Qwen2.5. The runner is T165's verbatim but the named lines (the model's lines and the names); the
reader is T165's with --phase qwen (T165's own reading unchanged); the registration precedes every arm; the launcher waits for T168."""
import difflib
import os
import subprocess
import sys
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
sys.path.insert(0, os.path.join(REPO, "tests"))
import t165_analysis as T165  # noqa: E402
import t169_analysis as T  # noqa: E402
import registration_order as RO  # noqa: E402

R, R165, L = "scripts/t169_ssd_seen_qwen.sh", "scripts/t165_ssd_seen.sh", "scripts/gated_t169_launch.sh"
NOTE = "docs/notes/t169_ssd_seen_qwen_2026-10-17.md"
ARMS = [f"results/prefetch_ceiling/lm_{s}q{k}_s8b4.json" for s in ("g7", "h7") for k in ("a", "f")]


def _read(p):
    with open(os.path.join(REPO, p)) as fh:
        return fh.read()


def _body(text, usage):
    lines = text.split("\n")
    return lines[next(i for i, l in enumerate(lines) if l.startswith(usage)) + 1:]


class TheRunner(unittest.TestCase):
    def test_t165s_machinery_but_the_named_lines(self):
        ours = _body(_read(R), "#   usage: scripts/t169_ssd_seen_qwen.sh")
        theirs = _body(_read(R165), "#   usage: scripts/t165_ssd_seen.sh")
        d = list(difflib.ndiff(theirs, ours))
        removed = [l[2:] for l in d if l.startswith("- ")]
        added = [l[2:] for l in d if l.startswith("+ ")]
        self.assertEqual(len(removed), 17, removed)
        self.assertEqual(len(added), 17, added)
        self.assertIn("phase_qwen()  { MODEL=Qwen/Qwen2.5-7B-Instruct;  TP=1; KV_BYTES=3758096384;  LM_DISK_GB=400; }", added)
        self.assertIn('LIST="${LMP}qa_s8b4|4|stoch_a|hiloc4800|1000|A ${LMP}qf_s8b4|4|stoch_a|hiloc4800|1000|F"', added)
        body = "\n".join(ours)
        for keep in ('PREFETCH_ENV="RLKV_PREFETCH_AT_ARRIVAL=1 RLKV_PREFETCH_PIN_FRAC=0.5 RLKV_PREFETCH_TTL_S=120 RLKV_PREFETCH_MIN_AHEAD=1"',
                     'LOAD_ALL_ENV="RLKV_SCHED_COIN=1.0', "RLKV_FUSED_COPY_FIX=1", "pagecache_evictor.py", "RLKV FUSED COPY FIX ACTIVE"):
            self.assertIn(keep, body, keep)
        for gone in ("llama", "hiloc4800L", "MEASURE_ENV_L", "PREFILL_US_L"):
            self.assertNotIn(gone, body, gone)
        self.assertIn('echo "=== T169 COMPLETE $PHASE $SUFFIX ($ARMS) ===" >> $LOG', body)
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, R)]).returncode, 0)


class TheReader(unittest.TestCase):
    def test_the_phase_picks_the_arm_letter(self):
        self.assertIn("2026-10-17", T.REGISTRATION)
        self.assertEqual(T165.rows("lm_zz_nonexistent", phase="qwen"), [])

    @unittest.skipUnless(os.path.exists(os.path.join(REPO, "logs", "serve_lmcache_lm_a5lf_s8b4.log")), "T165's logs not on this tree")
    def test_t165s_reading_is_unchanged(self):
        s = T165.session("lm_a5")
        self.assertEqual(round(s["seen"][0] / s["t_ssd"][0], 2), 0.80)              # T165's note: a5 ratio 0.80
        self.assertEqual(T165.session("lm_a5", phase="llama")["n"], s["n"])


class TheRegistrationAndTheLauncher(unittest.TestCase):
    def test_the_note_before_any_arm_and_the_launcher_after_t168(self):
        n = _read(NOTE)
        for s in ("at most 0.25 x", "at least 0.75 x", "+/- 0.10 x", "g7 (cells forward) and h7 (reverse)", "RLKV_FUSED_COPY_FIX=1",
                  "119.7 GB", "0.80 and 0.77"):
            self.assertIn(s, n, s)
        t = _read(L)
        self.assertIn('until grep -qE "^=== T168 (FINISHED|NOT RUN)" logs/t168_launch.log 2>/dev/null; do sleep 60; done', t)
        self.assertLess(t.index("=== T168 (FINISHED|NOT RUN)"), t.index("chain_gate.sh"))
        self.assertIn('for SESSION in "g7 forward" "h7 reverse"; do', t)
        self.assertIn('bash "$RUNNER" qwen "$SFX" "$ORDER"', t)
        self.assertIn('echo "=== T169 FINISHED (worst runner exit $RC_ALL) ===" >> "$LOG"', t)
        for a in ARMS:
            self.assertIn(os.path.basename(a)[:-5], t)
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, L)]).returncode, 0)
        self.assertEqual(RO.banked_before(NOTE, ARMS), []); self.assertEqual(RO.banked_before(L, ARMS), [])


if __name__ == "__main__":
    unittest.main()
