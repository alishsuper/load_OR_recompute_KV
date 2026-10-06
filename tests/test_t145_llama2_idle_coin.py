"""T145 (2026-10-06): the Llama-2 coin with the drive idle between requests -- T144's long-hit light cell at 15 s, paired
with its 8 s twin by coin seed.

Pinned, and why:
  * the schedule is the generator's with a 15 s pause at every index;
  * the runner's machinery is T144's VERBATIM except the task's name; outside it there is ONE cell (l hits, light_p15, 400);
  * the launcher waits on T144, merges the t145 branch at that marker (the schedule file is a serving-path input) and runs the
    cell once with each of T144's seeds -- so each arm loads exactly the requests its 8 s twin loaded (a coin session is one
    draw: T141's pilot read two draws as eight agreements);
  * the reader's verdict is the registration's: the PAIRED contrast (15 s minus 8 s, loaded minus recomputed, request by
    request) wholly below zero in both pairs confirms; whether the 15 s cell ties or flips is reported, not judged.
"""
import json
import os
import subprocess
import sys
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
sys.path.insert(0, os.path.join(REPO, "tests"))
import t145_analysis as T  # noqa: E402
import mk_light_sched as M  # noqa: E402
from test_t136_analysis import engine, make_root, write_arm  # noqa: E402
from test_t143_qwen_evicted_coin import add_device  # noqa: E402

R, L, R144, L144 = "scripts/t145_llama2_idle_coin.sh", "scripts/gated_t145_launch.sh", "scripts/t144_llama2_light_coin.sh", "scripts/gated_t144_launch.sh"
RENAME = (("t144_llama2_light_coin", "t145_llama2_idle_coin"), ("T144", "T145"), ("t144", "t145"))


def read(rel):
    with open(os.path.join(REPO, rel)) as fh:
        return fh.read()


def renamed(text):
    for a, b in RENAME:
        text = text.replace(a, b)
    return text


class TheSchedule(unittest.TestCase):
    def test_it_is_the_generators_with_fifteen_seconds(self):
        sched, truth = M.build(15.0, 4800)
        with open(os.path.join(REPO, "data", "sched", "light_p15.json")) as fh:
            self.assertEqual(json.load(fh), sched)
        with open(os.path.join(REPO, "data", "sched", "light_p15_truth.json")) as fh:
            self.assertEqual(json.load(fh), truth)
        self.assertEqual({p["seconds"] for p in sched["pauses"]}, {15.0}); self.assertEqual(sched["segments"][0]["workers"], 1)


class TheRunner(unittest.TestCase):
    t = read(R)

    def test_the_machinery_is_t144s_verbatim_except_the_tasks_name(self):
        def mach(text):
            a = text.index('Q=0\nsay "waiting for 5 quiet minutes (no engine)"\n'); return text[a:text.index("\nphase_$PHASE\n", a)]
        self.assertEqual(mach(self.t), renamed(mach(read(R144))))
        self.assertIn("--unit=rlkv-t145-${ARM}", mach(self.t)); self.assertIn("pagecache_evictor.py", mach(self.t))

    def test_outside_the_machinery_there_is_one_cell_and_its_schedule(self):
        code = lambda s: [l for l in s.splitlines() if not l.startswith("#")]          # noqa: E731
        added = [l for l in code(self.t) if l not in code(renamed(read(R144)))]
        self.assertEqual(len(added), 8, "\n".join(added))
        joined = "\n".join(added)
        for must in ("SUFFIX=${1:?suffix, e.g. n1}", "LM_PORT=8056; SERVE_CMD=serve     # LM_REQS is set per cell below (400)", "for S in light_p15; do",
                     "for W in hiloc4800L; do", 'LIST="${LMP}l_s0b4|4|light_p15|hiloc4800L|400"'):
            self.assertIn(must, joined)
        t = self.t
        block = t[t.index("run_cell() {"):t.index("\n# ----", t.index("run_cell() {"))]
        script = ("LMP=lm_n1; ORDER=forward; PWD=/x; TIMERS_ENV=; MEASURE_ENV_L=; RULE_ENV=; COIN_ENV=\nsay() { :; }\n"
                  'lm_run() { echo "$1 $MNS $SCHED $(basename $(dirname $WORKLOAD)) $LM_REQS"; }\n' + block)
        r = subprocess.run(["bash", "-c", script], capture_output=True, text=True, timeout=30)
        self.assertEqual(r.stdout.strip().splitlines(), ["lm_n1l_s0b4 4 light_p15 hiloc4800L 400"], r.stderr)
        self.assertEqual(T.idle_cell("lm_n1"), ("lm_n1l_s0b4", "l", "hiloc4800L", "s0", 4))
        line = [l for l in t.splitlines() if l.startswith("LM_CPU_GB=16;")][0]
        r = subprocess.run(["bash", "-c", line + '\necho "$LM_PORT $SERVE_CMD"'], capture_output=True, text=True)
        self.assertEqual(r.stdout.strip(), "8056 serve")


class TheLauncher(unittest.TestCase):
    def test_it_waits_on_t144_merges_its_branch_and_uses_t144s_seeds(self):
        t = read(L)
        self.assertIn('until grep -q "=== T144 FINISHED" logs/t144_launch.log 2>/dev/null; do', t)
        self.assertIn("BRANCH=t145\n", t); self.assertIn("[ -s data/sched/light_p15.json ] || stop", t)
        self.assertIn('for SESSION in "n1 151 forward" "n2 152 forward"; do', t)
        self.assertEqual([(a, b, s) for a, b, s in T.PAIRS], [("lm_n1", "lm_m1", 151), ("lm_n2", "lm_m2", 152)])
        self.assertIn('for SESSION in "m1 151 forward" "m2 152 reverse"; do', read(L144), "the twins' seeds")
        self.assertLess(t.index("# THE MERGE"), t.index("tools/chain_gate.sh"))

    def test_from_the_hold_on_it_is_t144s_launcher_with_the_names_changed(self):
        mine = read(L); mine = mine[mine.index("HELD=0"):]
        theirs = read(L144); theirs = renamed(theirs[theirs.index("HELD=0"):])
        for a, b in (("until T142's owed session\n# has written its marker", "until T144\n# has written its marker"),
                     ("the coin on Llama-2 at a light load (T145), merged by its launcher at T142's completion marker",
                      "the Llama-2 coin with the drive idle between requests (T145), merged by its launcher at T144's completion marker"),
                     ("tests.test_t145_llama2_idle_coin tests.test_t143_qwen_evicted_coin", "tests.test_t145_llama2_idle_coin tests.test_t144_llama2_light_coin tests.test_t143_qwen_evicted_coin"),
                     ("data/sched/light_p8.json", "data/sched/light_p15.json"),
                     ("the Llama-2 coin at a light load: m1 (seed 151, forward) then m2 (seed 152, reversed)", "the Llama-2 coin with the drive idle between requests: n1 (seed 151) then n2 (seed 152)"),
                     ("t145 llama-2 light-load coin (m1 seed 151, m2 seed 152)", "t145 llama-2 idle-drive coin (n1 seed 151, n2 seed 152)"),
                     ('"m1 151 forward" "m2 152 reverse"', '"n1 151 forward" "n2 152 forward"'),
                     ('say "both sessions: tools/t145_analysis.py lm_m1 lm_m2"', 'say "both pairs: tools/t145_analysis.py"'),
                     ("tools/t145_analysis.py lm_m1 lm_m2 >>", "tools/t145_analysis.py >>")):
            self.assertIn(a, theirs, a); theirs = theirs.replace(a, b)
        self.assertEqual(mine, theirs)


LIGHT8 = engine(0.233, 400.0, 0.250)       # the 8 s twin: a load waits 400 ms behind the previous store
IDLE15 = engine(0.233, 30.0, 0.150)        # 15 s: the drive is idle -- the wait is gone and a token loads faster


def write_pair(root, k, e15, e8, seed, idle_share=0.95):
    for arm, wl, e, share in ((T.idle_cell(f"lm_n{k}")[0], "hiloc4800L", e15, idle_share), (T.light_cell(f"lm_m{k}")[0], "hiloc4800L", e8, 0.95)):
        write_arm(root, arm, wl, e, seed=seed)
        add_device(root, arm, share=share)


class TheReader(unittest.TestCase):
    def run_tool(self, root):
        return subprocess.run([sys.executable, os.path.join(REPO, "tools", "t145_analysis.py"), "--root", root], capture_output=True, text=True, timeout=180)

    def test_a_gap_that_falls_in_both_pairs_confirms_and_the_cells_state_is_reported(self):
        root = make_root()
        write_pair(root, 1, IDLE15, LIGHT8, 151); write_pair(root, 2, IDLE15, LIGHT8, 152)
        r = self.run_tool(root)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue(r.stdout.startswith("(T145) REGISTERED 2026-10-06, before any arm ran"))
        self.assertIn("VERDICT: CONFIRMS -- the gap left at 8 s was the drive still storing", r.stdout)
        self.assertEqual(r.stdout.count("-> below"), 2); self.assertIn(": flip", r.stdout)

    def test_the_same_arm_twice_does_not_confirm(self):
        root = make_root()
        write_pair(root, 1, LIGHT8, LIGHT8, 151); write_pair(root, 2, LIGHT8, LIGHT8, 152)
        r = self.run_tool(root)
        self.assertIn("VERDICT: REFUTES -- 15 s between requests does not move the long-hit gap", r.stdout)

    def test_one_pair_is_pending_and_a_page_cache_served_arm_is_not_judged(self):
        root = make_root()
        write_pair(root, 1, IDLE15, LIGHT8, 151)
        self.assertIn("VERDICT: PENDING (the verdict needs both pairs)", self.run_tool(root).stdout)
        write_pair(root, 2, IDLE15, LIGHT8, 152, idle_share=0.3)
        out = self.run_tool(root).stdout
        self.assertIn("NOT JUDGED -- an arm is INVALID", out); self.assertIn("device share 0.30 < 0.8", out)

    def test_the_pairing_is_request_by_request_on_the_same_coin_side(self):
        root = make_root()
        write_pair(root, 1, IDLE15, LIGHT8, 151)
        import t136_analysis as A
        r15, r8 = A.read_arm(T.idle_cell("lm_n1"), root), A.read_arm(T.light_cell("lm_m1"), root)
        a, b = T.ssd_by_rid(r15), T.ssd_by_rid(r8)
        self.assertEqual(set(a), set(b)); self.assertTrue(all(a[k][0] == b[k][0] and a[k][2] == b[k][2] for k in a), "one seed: one draw")
        x = T.paired(r15, r8)
        self.assertLess(x[2], 0); self.assertEqual(T.pair_state(x), "below"); self.assertEqual(x[4] + x[5], len(a))
        self.assertIsNone(T.paired(r15, {"dec": {}, "feed": {}}))

    def test_the_states_and_the_rule(self):
        g = lambda dlo, dhi: (0.0, 0.0, 0.0, 0.0, dlo, dhi, 100, 100)                       # noqa: E731
        self.assertEqual([T.idle_state(g(-300, -20)), T.idle_state(g(-80, 60)), T.idle_state(g(40, 300)), T.idle_state(None)], ["flip", "tie", "above", None])
        self.assertTrue(T.verdict(["below", "below"]).startswith("CONFIRMS")); self.assertTrue(T.verdict(["not below", "not below"]).startswith("REFUTES"))
        self.assertEqual(T.verdict(["below", "not below"]), "INCONCLUSIVE"); self.assertEqual(T.verdict(["below", None]), "INCONCLUSIVE")
        self.assertEqual(T.MIN_PAIRED, 30)
        for phrase in ("A coin session is one draw", "paired contrast", "wholly below zero", "a FLIP", "a TIE"):
            self.assertIn(phrase, T.REGISTRATION)


if __name__ == "__main__":
    unittest.main()
