"""T146 (2026-10-07): never-load beside the rule -- its runner, its launcher and its reader.

Pinned, and why:
  * the runner's machinery is T118's VERBATIM except the unit name: the rule arm must be the arm of T118's five sessions, or
    "the rule against never-load" would compare a different rule;
  * the never-load arm is LMCache's own threshold AT the context (8192 = --max-model-len), so no hit can reach it and the
    effect gate judges it as a never-load arm (skips hits, loads none); nothing of ours decides in it;
  * four arms per session and model, control beside treatment per load, in an order that reverses on alternate sessions;
  * the launcher has no predecessor and no merge, honours its hold before EVERY session, and keeps T145's gate responder;
  * the reader's verdict is the registration's: Llama-2 within +300 ms of never-load at both loads in every valid session;
    Qwen2.5 more than 300 ms faster than never-load at the anchor load in every valid session; two valid sessions at least.
"""
import os
import re
import subprocess
import sys
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
import t146_analysis as A  # noqa: E402

R, L, R118 = "scripts/t146_never_load.sh", "scripts/gated_t146_launch.sh", "scripts/t118_sched_rule.sh"


def read(rel):
    with open(os.path.join(REPO, rel)) as fh:
        return fh.read()


def mach(text):
    a = text.index('Q=0\nsay "waiting for 5 quiet minutes (no engine)"\n')
    return text[a:text.index("\nphase_$PHASE\n", a)]


class TheRunner(unittest.TestCase):
    def test_the_machinery_is_t118s_verbatim_except_the_unit_name(self):
        ours, theirs = mach(read(R)), mach(read(R118))
        self.assertEqual(ours.replace("rlkv-t146-", "rlkv-t118-"), theirs)

    def test_the_setup_is_t118s_except_the_threshold_and_the_names(self):
        def setup(text):
            a = text.index("mkdir \"$LOCK\""); return text[a:text.index('Q=0\nsay "waiting for 5 quiet minutes')]
        ours = (setup(read(R)).replace("t146", "t118")
                .replace("K_TOKENS=8192              # NEVER LOAD: the context (--max-model-len 8192); no hit reaches it (T110's never-load bound)",
                         "K_TOKENS=4096              # the one threshold that splits this workload's hits: 3,328 (one document) < K < 6,656 (two)"))
        ours = re.sub(r'say "T146 never-load beside the rule \| phase=\$PHASE order=\$ORDER \| [^\n]*', "SAY", ours)
        theirs = re.sub(r'say "T118 scheduler-side rule \| phase=\$PHASE \| [^\n]*', "SAY", setup(read(R118)))
        self.assertEqual(ours, theirs)

    def test_the_never_load_threshold_is_the_context(self):
        t = read(R)
        self.assertIn("K_TOKENS=8192 ", t)
        self.assertIn('MINRET_ENV="LMCACHE_MIN_RETRIEVE_TOKENS=$K_TOKENS"', t)
        self.assertIn("--max-model-len 8192", t)
        self.assertEqual(A.NEVER_K, 8192)

    def test_four_arms_control_beside_treatment_per_load(self):
        t = read(R)
        self.assertIn('LIST="${LMP}${P}n_s8b4|4|stoch_a|N ${LMP}${P}z_s8b4|4|stoch_a|Z ${LMP}${P}n_s32b4|4|stoch_a_w32|N ${LMP}${P}z_s32b4|4|stoch_a_w32|Z"', t)
        self.assertIn('if [ "$KIND" = N ]; then run_cell "$ARM" "$MB" "$LD" "$TIMERS_ENV $MINRET_ENV"; else run_cell "$ARM" "$MB" "$LD" "$RULE_ENV_P"', t)
        self.assertIn('if [ "$PHASE" = qwen ]; then RULE_ENV_P="$TIMERS_ENV $MEASURE_ENV_Q $RULE_ENV"; else RULE_ENV_P="$TIMERS_ENV $MEASURE_ENV_L $RULE_ENV"; fi', t)

    def test_reverse_order_reverses_the_cells(self):
        t = read(R)
        a = t.index('LIST="${LMP}'); b = t.index('say "cell order', a)
        script = 'LMP=lm_w2; P=l; ORDER=reverse\n' + t[a:b] + 'for C in $LIST; do echo "${C%%|*}"; done\n'
        out = subprocess.run(["bash", "-c", script], capture_output=True, text=True).stdout.split()
        self.assertEqual(out, ["lm_w2lz_s32b4", "lm_w2ln_s32b4", "lm_w2lz_s8b4", "lm_w2ln_s8b4"])

    def test_the_runner_parses(self):
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, R)]).returncode, 0)
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, L)]).returncode, 0)


class TheLauncher(unittest.TestCase):
    def test_the_hold_is_honoured_before_every_session_and_there_is_no_merge(self):
        t = read(L)
        loop = t[t.index("for SESSION in"):]
        self.assertIn('[ -f logs/T146_HOLD ] && {', loop)
        self.assertNotIn("git merge", t)
        self.assertIn('bash "$RUNNER" "$PH" "$SFX" "$ORDER"', loop)
        self.assertIn('"w1 llama forward" "w1 qwen forward" "w2 llama reverse" "w2 qwen reverse"', t)
        self.assertIn("=== T146 FINISHED", t)

    def test_the_gate_and_its_responder_are_t145s(self):
        ours, theirs = read(L), read("scripts/gated_t145_launch.sh")
        def resp(text):
            a = text.index("# THE RESPONDER"); return text[a:text.index('say "gate passed', a)]
        self.assertEqual(resp(ours).replace("t146", "t145"), resp(theirs).replace("t146", "t145"))
        self.assertFalse(os.path.basename(L).startswith("t"), "a launcher named t<N>_*.sh reads as a live runner to the guards")


class TheReader(unittest.TestCase):
    def test_llama_verdict(self):
        self.assertTrue(A.llama_verdict([{"s8b4": 100, "s32b4": -500}, {"s8b4": 290, "s32b4": 0}])[0].startswith("CONFIRMS"))
        self.assertTrue(A.llama_verdict([{"s8b4": 400, "s32b4": -500}, {"s8b4": 350, "s32b4": 0}])[0].startswith("REFUTES"))
        self.assertTrue(A.llama_verdict([{"s8b4": 400, "s32b4": -500}, {"s8b4": 100, "s32b4": 0}])[0].startswith("INCONCLUSIVE"))
        self.assertTrue(A.llama_verdict([{"s8b4": 0, "s32b4": 0}])[0].startswith("PENDING"))
        self.assertTrue(A.llama_verdict([{"s8b4": 0}, {"s8b4": 0}])[0].startswith("PENDING"), "both loads are judged")

    def test_qwen_verdict(self):
        self.assertTrue(A.qwen_verdict([{"s8b4": -900}, {"s8b4": -301}]).startswith("CONFIRMS"))
        self.assertTrue(A.qwen_verdict([{"s8b4": -100}, {"s8b4": 50}]).startswith("REFUTES"))
        self.assertTrue(A.qwen_verdict([{"s8b4": -900}, {"s8b4": -100}]).startswith("INCONCLUSIVE"))
        self.assertTrue(A.qwen_verdict([{"s8b4": -900}]).startswith("PENDING"))

    def test_never_load_counts_read_the_effect_gates_lines(self):
        text = ("LMCache hit tokens: 0, but need to load: 0 < min_retrieve 8192\n"
                "LMCache hit tokens: 3328, but need to load: 3072 < min_retrieve 8192\n"
                "LMCache hit tokens: 6656, need to load: 6400\n")
        self.assertEqual(A.never_load_counts(text), (2, 1))
        sys.path.insert(0, os.path.join(REPO, "tools"))
        import effect_gate as E
        g = E.judge("lm_w1ln_s8b4", "'min_retrieve_tokens': 8192\nmax_model_len=8192\n" + text, 300, lmcache=True)
        self.assertIn("NEVER-LOAD", str(g))

    def test_the_registration_is_printed_and_names_the_note(self):
        self.assertIn("docs/notes/t146_never_load_beside_rule_2026-10-07.md", A.REGISTRATION)
        note = re.sub(r"\s+", " ", read("docs/notes/t146_never_load_beside_rule_2026-10-07.md"))
        for s in ("d ≤ +300 ms at both loads in every valid session", "d < −300 ms at the anchor load in every valid", "at least two valid sessions"):
            self.assertIn(s, note)


if __name__ == "__main__":
    unittest.main()
