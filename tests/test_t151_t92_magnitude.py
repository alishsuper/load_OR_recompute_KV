"""T151 -- T92's magnitude run: the runner's two overrides keep T92 intact when unset and give one anchor cell of 3,000 requests
when set; the reader reads the anchor only; the launcher waits for T99, lands T73's exit line, merges t151 and runs u1 / u2."""
import os
import subprocess
import sys
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
import t92_analysis as A  # noqa: E402

R, L = "scripts/t92_externality_blocks.sh", "scripts/gated_t151_launch.sh"


def read(rel):
    with open(os.path.join(REPO, rel)) as fh:
        return fh.read()


def cell_list(phase, order, env=None):
    t = read(R)
    a = t.index('if [ "$PHASE" = qwen ]; then\n  LIST='); b = t.index('say "cell order', a)
    script = f"LMP=lm_u1; PHASE={phase}; ORDER={order}\n" + t[a:b] + 'for C in $LIST; do echo "$C"; done\n'
    e = {k: v for k, v in os.environ.items() if not k.startswith("T92_")}
    e.update(env or {})
    return subprocess.run(["bash", "-c", script], capture_output=True, text=True, env=e).stdout.split()


class TheRunner(unittest.TestCase):
    def test_unset_overrides_leave_t92_as_registered(self):
        self.assertEqual(cell_list("llama", "forward"), ["lm_u1lx_s8b4|4|stoch_a|hiloc4800L|1000", "lm_u1lx_s32b4|4|stoch_a_w32|hiloc4800L|1000"])
        self.assertEqual(cell_list("qwen", "reverse"), ["lm_u1qx_s32b4|4|stoch_a_w32|hiloc4800|1000", "lm_u1qx_s8b4|4|stoch_a|hiloc4800|1000"])

    def test_t151_overrides_give_one_anchor_cell_of_3000_requests(self):
        self.assertEqual(cell_list("llama", "forward", {"T92_LOADS": "s8", "T92_REQS": "3000"}), ["lm_u1lx_s8b4|4|stoch_a|hiloc4800L|3000"])
        self.assertEqual(cell_list("llama", "reverse", {"T92_LOADS": "s8", "T92_REQS": "3000"}), ["lm_u1lx_s8b4|4|stoch_a|hiloc4800L|3000"])

    def test_the_share_and_the_analysis_follow_the_overrides(self):
        t = read(R)
        self.assertIn("RLKV_SCHED_COIN_BLOCKS=50:0.9:0.1", t, "T151 keeps T92's share: the power check found 0.8/0.2 the worst design")
        self.assertIn("requests per arm: ${T92_REQS:-1000}", t)
        self.assertIn('tools/t92_analysis.py "$LMP" --phase "$PHASE" --loads "$(echo ${T92_LOADS:-s8 s32} | tr \' \' \',\')"', t)

    def test_the_workload_and_the_schedule_hold_3000_requests(self):
        import json
        with open(os.path.join(REPO, "data", "sched", "stoch_a.json")) as fh:
            self.assertGreaterEqual(json.load(fh)["n"], 3000)
        p = os.path.join(REPO, "data", "workload", "hiloc4800L", "requests.jsonl")
        if os.path.exists(p):
            with open(p) as fh:
                self.assertGreaterEqual(sum(1 for _ in fh), 3000)


class TheReader(unittest.TestCase):
    def test_loads_default_to_both_and_t151_reads_the_anchor_only(self):
        self.assertEqual([c[0] for c in A.cells("lm_u1", "llama")], ["lm_u1lx_s8b4", "lm_u1lx_s32b4"])
        self.assertEqual([c[0] for c in A.cells("lm_u1", "llama", ("s8",))], ["lm_u1lx_s8b4"])

    def test_the_cli_refuses_a_load_list_without_the_anchor(self):
        with self.assertRaises(AssertionError):
            A.main(["lm_u1", "--phase", "llama", "--loads", "s32"])

    def test_the_registration_is_printed_and_t92s_constants_hold(self):
        self.assertIn("3,000 requests per arm", A.T151); self.assertIn("ANCHOR", A.T151)
        self.assertEqual((A.BLOCK, A.WASH_IN, A.MIN_PER_SIDE, A.MIN_SESSIONS, A.PERMS), (50, 10, 20, 2, 2000))


class TheLauncher(unittest.TestCase):
    def test_it_waits_for_t99_lands_t73_merges_t151_and_runs_u1_u2(self):
        t = read(L)
        self.assertIn('until grep -q "=== T99 FINISHED" logs/t99_launch.log 2>/dev/null; do', t)
        self.assertIn("BRANCH=t151\n", t); self.assertIn("RUNNER=scripts/t92_externality_blocks.sh", t)
        self.assertIn('for SESSION in "u1 181" "u2 182"; do', t)
        self.assertIn('T92_LOADS=s8 T92_REQS=3000 bash "$RUNNER" llama "$SFX" "$SEED" forward; RC=$?', t)
        self.assertIn("tools/t92_analysis.py lm_u1 lm_u2 --phase llama --loads s8", t)
        self.assertIn("=== T151 FINISHED", t)
        self.assertLess(t.index("gap_t73_exitline.sh"), t.index('git merge --no-ff -m "merge $BRANCH'), "T73's exit line lands first")
        self.assertLess(t.index('git merge --no-ff -m "merge $BRANCH'), t.index('tools/chain_gate.sh "$RUNNER"'))

    def test_it_refuses_session_names_already_banked(self):
        t = read(L)
        self.assertIn("for A in lm_u1lx_s8b4 lm_u2lx_s8b4; do", t)
        self.assertIn('[ -f "results/prefetch_ceiling/$A.json" ] && [ ! -f logs/T151_RESUME ] && stop', t)

    def test_its_name_does_not_read_as_a_runner_and_it_parses(self):
        import re
        self.assertIsNone(re.search(r"scripts/t[0-9][0-9a-z_]*\.sh", L))
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, L)]).returncode, 0)


if __name__ == "__main__":
    unittest.main()
