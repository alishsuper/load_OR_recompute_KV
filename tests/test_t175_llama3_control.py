"""T175 (10-18) -- the Llama-3 control, clean. The runner is T173's verbatim but the named lines (Llama-3 only, one cell); the answer
check gains a llama3 phase (T142's model, TP=2, 4 GiB of KV per GPU, its own workload) and its reading refuses a log whose LMCache
engine carried no fix banner; the verdict words; the launcher runs the answer check after the gate and no timing arm unless it reads
CORRECT; the registration precedes the arms."""
import difflib
import os
import subprocess
import sys
import tempfile
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
sys.path.insert(0, os.path.join(REPO, "tests"))
import t175_analysis as T  # noqa: E402
import registration_order as RO  # noqa: E402

R, R173, L = "scripts/t175_llama3_ssd.sh", "scripts/t173_ssd_rest.sh", "scripts/gated_t175_launch.sh"
NOTE = "docs/notes/t175_llama3_control_2026-10-18.md"
ARMS = ["results/prefetch_ceiling/lm_u9t_s8b4.json", "results/prefetch_ceiling/lm_v9t_s8b4.json"]


def _read(p):
    with open(os.path.join(REPO, p)) as fh:
        return fh.read()


def _body(text, usage):
    lines = text.split("\n")
    return lines[next(i for i, l in enumerate(lines) if l.startswith(usage)) + 1:]


class TheRunnerAndTheCheck(unittest.TestCase):
    def test_t173s_machinery_but_the_named_lines(self):
        ours = _body(_read(R), "#   usage: scripts/t175_llama3_ssd.sh")
        theirs = _body(_read(R173), "#   usage: scripts/t173_ssd_rest.sh")
        added = [l[2:] for l in difflib.ndiff(theirs, ours) if l.startswith("+ ")]
        named = ("PHASE=${1:?llama3}", 'case "$PHASE" in llama3)', "LOG=logs/t175_ssd_", "for S in stoch_a; do", "for W in hiloc4800T3L; do",
                 "phase_llama3() { MODEL=$PWD/models/llama-3-8b-hf; TP=2; KV_BYTES=4294967296; LM_DISK_GB=200; }", 'say "T175 ',
                 "    nohup systemd-run --user --scope --quiet --unit=rlkv-t175-", 'LIST="${LMP}t_s8b4|4|stoch_a|hiloc4800T3L|1000"',
                 ".venv/bin/python3 tools/t175_analysis.py", 'echo "=== T175 COMPLETE')
        self.assertEqual(sorted(next(i for i, n in enumerate(named) if l.startswith(n)) for l in added), list(range(len(named))), added)
        body = "\n".join(ours)
        for keep in ("pagecache_evictor.py", "EVICTOR NOT EVICTING", "FUSED COPY FIX NOT ACTIVE", "RLKV_SCHED_COIN=0.5", "RLKV_TTFT_FEED"):
            self.assertIn(keep, body, keep)
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, R)]).returncode, 0)
        r = subprocess.run(["bash", os.path.join(REPO, R), "llama", "zz", "1"], capture_output=True, text=True, cwd=REPO)
        self.assertEqual(r.returncode, 2); self.assertIn("phase must be llama3", r.stdout)

    def test_the_answer_check_runs_llama3_as_t142_ran_it(self):
        s = _read("scripts/t162_output_check.sh")
        self.assertIn("llama3) MODEL=$PWD/models/llama-3-8b-hf; TP=2; KV_BYTES=4294967296; GPUS=0,1; WL=data/workload/hiloc4800T3L/requests.jsonl;;", s)
        self.assertIn("phase_llama3() { MODEL=$PWD/models/llama-3-8b-hf; TP=2; KV_BYTES=4294967296; LM_DISK_GB=200; }", _read("scripts/t142_llama3_coin.sh"))
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, "scripts/t162_output_check.sh")]).returncode, 0)


class TheReading(unittest.TestCase):
    def _log(self, text):
        d = tempfile.mkdtemp(); os.makedirs(os.path.join(d, "logs"))
        with open(os.path.join(d, T.CHECK_LOG), "w") as fh:
            fh.write(text)
        return d

    def test_the_answer_check_needs_the_fix_in_engine_a_and_a_verdict(self):
        ok = ("x [t162 llama3] sends (lmcache) exit 0; LMCache Retrieved lines with tokens: 36; fused-copy fix banners: 5\n"
              "x [t162 llama3] sends (gpucache) exit 0; LMCache Retrieved lines with tokens: 0; fused-copy fix banners: 0\n"
              "VERDICT (llama3_fix): CORRECT -- a hit loaded from LMCache's CPU tier gives the recomputed answer\n")
        self.assertEqual(T.answer_check(self._log(ok))[0], "CORRECT")
        self.assertEqual(T.answer_check(self._log(ok.replace("banners: 5", "banners: 0")))[0], "INVALID")
        self.assertEqual(T.answer_check(self._log(ok.replace("CORRECT --", "BROKEN --")))[0], "BROKEN")
        self.assertEqual(T.answer_check(tempfile.mkdtemp())[0], "MISSING")

    @unittest.skipUnless(os.path.exists(os.path.join(REPO, "logs", "t162_llama_fix.log")), "T163's logs not on this tree")
    def test_on_t163s_own_logs(self):
        self.assertEqual(T.answer_check(log="logs/t162_llama_fix.log")[0], "CORRECT")
        self.assertEqual(T.answer_check(log="logs/t162_llama.log")[0], "INVALID")       # T162 ran LMCache's own copy

    def test_the_verdict_words(self):
        below, above, open_ = {"d": -500, "lo": -800, "hi": -200}, {"d": 900, "lo": 300, "hi": 1500}, {"d": -50, "lo": -400, "hi": 300}
        self.assertEqual(T.word([below, below]), "CONFIRMS"); self.assertEqual(T.word([above, above]), "REFUTES")
        self.assertEqual(T.word([below, open_]), "INCONCLUSIVE"); self.assertEqual(T.word([below]), "PENDING")
        self.assertEqual(T.word([below, None]), "PENDING")

    @unittest.skipUnless(os.path.exists(os.path.join(REPO, "logs", "serve_lmcache_lm_c5l_s8b4.log")), "T166's logs not on this tree")
    def test_the_llama2_contrast_is_the_registered_one(self):
        d = T.measure("lm_c5l_s8b4", "hiloc4800L")
        self.assertEqual((round(d["d"]), round(d["lo"]), round(d["hi"]), round(d["g"])), (1029, 294, 1764, 268))


class TheRegistrationAndTheLauncher(unittest.TestCase):
    def test_after_t174_the_gate_then_the_answer_check_then_the_arms(self):
        t = _read(L)
        i = [t.index(x) for x in ('until grep -qE "=== T174 (FINISHED|NOT RUN)" logs/t174_launch.log', 'tools/chain_gate.sh "$RUNNER"',
                                  "bash scripts/t162_output_check.sh llama3 fix", '[ "$AC" = CORRECT ] || stop', 'for SESSION in')]
        self.assertEqual(i, sorted(i))
        self.assertIn('for SESSION in "llama3 u9 651 forward" "llama3 v9 652 forward"; do', t)
        self.assertIn("for A in lm_u9t_s8b4 lm_v9t_s8b4; do", t); self.assertIn("tools/t175_analysis.py lm_u9 lm_v9", t)
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, L)]).returncode, 0)
        n = _read(NOTE)
        for s in ("+1,029 [+294, +1,764] ms, g +268", "+1,785 [+1,039, +2,531] ms, g +465", "Not CORRECT: the launcher runs no timing arm",
                  "u9 (seed 651)", "v9 (seed 652)"):
            self.assertIn(s, n, s)
        self.assertEqual(RO.banked_before(NOTE, ARMS), []); self.assertEqual(RO.banked_before(L, ARMS), [])


if __name__ == "__main__":
    unittest.main()
