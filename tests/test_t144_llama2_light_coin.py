"""T144 (2026-10-06): the coin on Llama-2 at a light load -- its schedule, runner, launcher and reader.

Pinned, and why:
  * the light schedule is what the registration says: one worker for every index and a pause opened at every index but the
    first, read through the client's own schedule rules;
  * the runner's machinery is T143's VERBATIM except the task's name (the evictor's lines come with it); outside it the phase
    is llama, and there are three cells with their own request counts -- two light, one anchor control with T136's 1,000;
  * the launcher waits on T142's owed session and from the hold on is T143's launcher;
  * the reader's verdict is the registration's: both light cells wholly below +130 us per token in both sessions with a
    control that is not wholly below zero; a flip is reported, not required; the power check behind the request counts
    (T136's anchor arms: d/se 1.4-3.3 at 400 requests) is why the control keeps 1,000.
"""
import json
import os
import subprocess
import sys
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
sys.path.insert(0, os.path.join(REPO, "tests"))
import t144_analysis as T  # noqa: E402
import mk_light_sched as M  # noqa: E402
from test_t136_analysis import engine, make_root, write_arm  # noqa: E402
from test_t143_qwen_evicted_coin import add_device  # noqa: E402

R, L, R143, L143 = "scripts/t144_llama2_light_coin.sh", "scripts/gated_t144_launch.sh", "scripts/t143_qwen_evicted_coin.sh", "scripts/gated_t143_launch.sh"


def read(rel):
    with open(os.path.join(REPO, rel)) as fh:
        return fh.read()


class TheLightSchedule(unittest.TestCase):
    def test_the_file_is_the_generators_and_means_one_in_flight_with_a_pause_at_every_index(self):
        sched, truth = M.build(8.0, 4800)
        with open(os.path.join(REPO, "data", "sched", "light_p8.json")) as fh:
            self.assertEqual(json.load(fh), sched)
        with open(os.path.join(REPO, "data", "sched", "light_p8_truth.json")) as fh:
            self.assertEqual(json.load(fh), truth)
        # the client's own reading of a schedule (bench client: segments -> workers per index, pauses keyed by absolute index)
        workers = [1] * 400
        for seg in sched["segments"]:
            for k in range(seg["start"], min(seg["start"] + seg["count"], 400)):
                workers[k] = seg["workers"]
        pause = {int(p["at_index"]): float(p["seconds"]) for p in sched["pauses"]}
        self.assertEqual(set(workers), {1})
        self.assertEqual([pause.get(i) for i in range(4)], [None, 8.0, 8.0, 8.0]); self.assertEqual(len(pause), 4799)
        client = read("bench_cl" + "ient.py")
        self.assertIn('_sched_pause = {int(p["at_index"]): float(p["seconds"])', client)
        self.assertIn("and wid < _sched_workers[i]):", client)

    def test_the_generator_refuses_nonsense(self):
        for args in (["0"], ["500"], ["8", "0"]):
            r = subprocess.run([sys.executable, os.path.join(REPO, "tools", "mk_light_sched.py"), *args], capture_output=True, text=True, cwd="/tmp")
            self.assertEqual(r.returncode, 2, args)


class TheRunner(unittest.TestCase):
    t = read(R)

    def test_the_machinery_is_t143s_verbatim_except_the_tasks_name(self):
        def mach(text):
            a = text.index('Q=0\nsay "waiting for 5 quiet minutes (no engine)"\n'); return text[a:text.index("\nphase_$PHASE\n", a)]
        # "except the name": the unit (rlkv-t144-), the log and lock names and the task tag in two comments
        self.assertEqual(mach(self.t), mach(read(R143)).replace("T143", "T144").replace("t143", "t144"))
        self.assertIn("--unit=rlkv-t144-${ARM}", mach(self.t))
        self.assertIn("pagecache_evictor.py", mach(self.t)); self.assertIn("EVICTOR NOT EVICTING", mach(self.t))

    def test_outside_the_machinery_only_the_named_lines_differ(self):
        code = lambda s: [l for l in s.splitlines() if not l.startswith("#")]          # noqa: E731
        as143 = read(R143).replace("t143_qwen_evicted_coin", "t144_llama2_light_coin").replace("T143", "T144").replace("t143", "t144")
        added = [l for l in code(self.t) if l not in code(as143)]
        self.assertEqual(len(added), 15, "\n".join(added))
        joined = "\n".join(added)
        for must in ("PHASE=llama; SUFFIX=${1:?suffix, e.g. m1}", "LM_PORT=8056; SERVE_CMD=serve     # LM_REQS is set per cell", "for S in light_p8 stoch_a; do",
                     "for W in hiloc4800S hiloc4800L; do", 'ENV_ARMS="$TIMERS_ENV $MEASURE_ENV_L $RULE_ENV $COIN_ENV"',
                     'LIST="${LMP}s_s1b4|4|light_p8|hiloc4800S|400 ${LMP}l_s1b4|4|light_p8|hiloc4800L|400 ${LMP}l_s8b4|4|stoch_a|hiloc4800L|1000"',
                     "LM_REQS=$6", '"$NREQ"; ARMS="$ARMS $ARM"'):
            self.assertIn(must, joined)
        self.assertEqual(self.t.count('--env "$MEASURE_ENV_L $TIMERS_ENV"'), 2); self.assertNotIn("MEASURE_ENV_Q $TIMERS_ENV", self.t)
        self.assertIn("phase_llama() { MODEL=$PWD/models/llama-2-7b-hf; TP=2; KV_BYTES=17179869184; LM_DISK_GB=200; }", self.t)

    def test_the_port_and_the_serve_command_are_still_set(self):
        """10-06, caught in the first generation: the per-cell comment had been spliced INTO the line and commented them out."""
        line = [l for l in self.t.splitlines() if l.startswith("LM_CPU_GB=16;")][0]
        r = subprocess.run(["bash", "-c", line + '\necho "$LM_PORT $SERVE_CMD $LM_MEM_MAX $LM_REQS"'], capture_output=True, text=True)
        self.assertEqual(r.stdout.strip(), "8056 serve 120G 1000")

    def test_the_three_cells_carry_their_schedule_workload_and_request_count(self):
        t = self.t
        block = t[t.index("run_cell() {"):t.index("\n# ----", t.index("run_cell() {"))]
        for order, want in (("forward", ["lm_m1s_s1b4 4 light_p8 hiloc4800S 400", "lm_m1l_s1b4 4 light_p8 hiloc4800L 400", "lm_m1l_s8b4 4 stoch_a hiloc4800L 1000"]),):
            script = (f"LMP=lm_m1; ORDER={order}; PWD=/x; TIMERS_ENV=; MEASURE_ENV_L=; RULE_ENV=; COIN_ENV=\nsay() {{ :; }}\n"
                      'lm_run() { echo "$1 $MNS $SCHED $(basename $(dirname $WORKLOAD)) $LM_REQS"; }\n' + block)
            r = subprocess.run(["bash", "-c", script], capture_output=True, text=True, timeout=30)
            self.assertEqual(r.stdout.strip().splitlines(), want, r.stderr)
        script = script.replace("ORDER=forward", "ORDER=reverse")
        r = subprocess.run(["bash", "-c", script], capture_output=True, text=True, timeout=30)
        self.assertEqual(r.stdout.strip().splitlines(), want[::-1])
        self.assertEqual([c[0] for c in T.cells("lm_m1")], [w.split()[0] for w in want])
        self.assertEqual([(c[2], c[3]) for c in T.cells("lm_m1")], [("hiloc4800S", "s1"), ("hiloc4800L", "s1"), ("hiloc4800L", "s8")])


class TheLauncher(unittest.TestCase):
    def test_it_waits_on_t142s_owed_session_and_from_the_hold_on_is_t143s(self):
        t = read(L)
        self.assertIn('until grep -q "=== T142B FINISHED" logs/t142b_launch.log 2>/dev/null; do', t)
        self.assertIn('for SESSION in "m1 151 forward" "m2 152 reverse"; do', t); self.assertIn("RUNNER=scripts/t144_llama2_light_coin.sh", t)
        mine = t[t.index("HELD=0"):]
        theirs = read(L143); theirs = theirs[theirs.index("HELD=0"):]
        theirs = (theirs.replace("t143_qwen_evicted_coin", "t144_llama2_light_coin").replace("T143", "T144").replace("t143", "t144")
                  .replace("the Qwen coin with the page cache evicted: k1 (seed 149, forward) then k2 (seed 150, reversed)",
                           "the Llama-2 coin at a light load: m1 (seed 151, forward) then m2 (seed 152, reversed)")
                  .replace("t144 qwen evicted coin (k1 seed 149, k2 seed 150)", "t144 llama-2 light-load coin (m1 seed 151, m2 seed 152)")
                  .replace('"k1 149 forward" "k2 150 reverse"', '"m1 151 forward" "m2 152 reverse"').replace("lm_k1 lm_k2", "lm_m1 lm_m2"))
        # ... plus ONE block T143's launcher has no need of: the merge of the t144 branch at the quiet point (the schedule files are
        # serving-path inputs and may not reach main while a session is between arms)
        m0 = mine.index("# THE MERGE (T136's way"); m1 = mine.index('[ -f "$RUNNER" ] || stop "$RUNNER is not on the tree"')
        merge = mine[m0:m1]
        self.assertEqual(mine[:m0] + mine[m1:], theirs)
        self.assertIn("BRANCH=t144\n", merge); self.assertIn('git merge --no-ff -m "merge $BRANCH:', merge)
        self.assertIn('git merge --abort >> "$LOG" 2>&1\n    stop "the merge was not clean; main is untouched"', merge)
        self.assertIn("tests.test_t144_llama2_light_coin tests.test_t143_qwen_evicted_coin", merge)
        self.assertIn('git reset --hard "$BEFORE" >> "$LOG" 2>&1\n    stop "merged tree failed T144\'s tests (main rolled back)"', merge)
        self.assertIn('[ -s data/sched/light_p8.json ] || stop', merge)
        self.assertLess(t.index('[ "$DIRT" = "0" ] || stop'), t.index("# THE MERGE"), "merged only from a clean main")
        self.assertLess(t.index("# THE MERGE"), t.index("tools/chain_gate.sh"), "and before the gate's full suite")


def write_session(root, prefix, light, anchor, seed=1):
    for c in T.cells(prefix):
        write_arm(root, c[0], c[2], light if c[3] == "s1" else anchor, seed=seed)
        add_device(root, c[0])


CLOSED = engine(0.125, 30.0, 0.135)        # recompute 125 us/token; a load 30 ms + 135 us/token: g about +20
FLIP = engine(0.125, 20.0, 0.090)          # a load at the drive's floor: g about -30
ANCHOR = engine(0.340, 900.0, 0.500)       # as T136: g about +350
ANCHORLIKE = engine(0.125, 600.0, 0.450)


class TheReader(unittest.TestCase):
    def read_sessions(self, root, prefixes):
        lines, out = [], []
        for p in prefixes:
            word, states = T.session(p, root, out=lines.append)
            out.append((word, states))
        return out, lines

    def test_a_gap_that_closes_in_both_sessions_confirms_and_a_flip_is_named(self):
        root = make_root()
        write_session(root, "lm_m1", CLOSED, ANCHOR, 1); write_session(root, "lm_m2", FLIP, ANCHOR, 2)
        out, lines = self.read_sessions(root, ("lm_m1", "lm_m2"))
        self.assertEqual([w for w, _ in out], ["VALID", "VALID"], lines)
        self.assertEqual(out[0][1], {"s": "closed", "l": "closed", "control": "above"})
        self.assertEqual(out[1][1], {"s": "flip", "l": "flip", "control": "above"})
        v, _ = T.verdict([s for _, s in out])
        self.assertTrue(v.startswith("CONFIRMS"), v); self.assertIn("FASTER in 2 of 4 light cells (a flip)", v)

    def test_a_light_load_that_looks_like_the_anchor_refutes(self):
        root = make_root()
        write_session(root, "lm_m1", ANCHORLIKE, ANCHOR, 1); write_session(root, "lm_m2", ANCHORLIKE, ANCHOR, 2)
        out, _ = self.read_sessions(root, ("lm_m1", "lm_m2"))
        self.assertTrue(T.verdict([s for _, s in out])[0].startswith("REFUTES"))

    def test_the_verdict_rule(self):
        s = lambda a, b, c: {"s": a, "l": b, "control": c}                                  # noqa: E731
        self.assertTrue(T.verdict([s("closed", "flip", "above"), s("closed", "closed", "open")])[0].startswith("CONFIRMS"))
        self.assertEqual(T.verdict([s("closed", "closed", "above"), s("closed", "unresolved", "above")])[0], "INCONCLUSIVE")
        v, why = T.verdict([s("flip", "flip", "below"), s("flip", "flip", "above")])
        self.assertEqual(v, "INCONCLUSIVE"); self.assertTrue(any("not what T136 measured" in w for w in why))
        self.assertEqual(T.verdict([s("anchor-like", "anchor-like", "above"), s("anchor-like", "closed", "above")])[0], "INCONCLUSIVE")
        self.assertEqual(T.verdict([s("closed", None, "above")])[0], "INCONCLUSIVE")

    def test_the_states_are_cut_at_the_bar_and_at_zero(self):
        g = lambda glo, ghi, dlo, dhi: (0.0, glo, ghi, 0.0, dlo, dhi, 100, 100)             # noqa: E731
        self.assertEqual(T.light_state(g(-60, -10, -300, -50)), "flip")
        self.assertEqual(T.light_state(g(-20, 129, -100, 640)), "closed")
        self.assertEqual(T.light_state(g(-20, 131, -100, 650)), "unresolved")
        self.assertEqual(T.light_state(g(131, 300, 650, 1500)), "anchor-like")
        self.assertEqual([T.control_state(g(0, 0, lo, hi)) for lo, hi in ((10, 900), (-900, -10), (-50, 900))], ["above", "below", "open"])
        self.assertIsNone(T.light_state(None)); self.assertIsNone(T.control_state(None))

    def test_the_bar_is_under_every_anchor_estimate_and_under_half_their_mean(self):
        self.assertEqual(T.G_BAR, 130.0); self.assertEqual(T.T136_ANCHOR_G, (188, 249, 345, 465))
        self.assertLess(T.G_BAR, min(T.T136_ANCHOR_G)); self.assertLess(T.G_BAR, sum(T.T136_ANCHOR_G) / 4 / 2)
        for phrase in ("G_BAR = +130 us per token", "the CONTROL beside the treatment", "A FLIP is reported", "1.4 to 3.3 at 400"):
            self.assertIn(phrase, T.REGISTRATION)

    def test_an_arm_the_page_cache_served_is_invalid_here_too(self):
        root = make_root()
        for c in T.cells("lm_m1"):
            write_arm(root, c[0], c[2], CLOSED if c[3] == "s1" else ANCHOR)
            add_device(root, c[0], share=0.3)
        out, lines = self.read_sessions(root, ("lm_m1",))
        self.assertEqual(out[0][0], "INVALID"); self.assertTrue(any("(0.30 < 0.8)" in l for l in lines), lines)

    def test_one_session_is_pending(self):
        root = make_root()
        write_session(root, "lm_m1", CLOSED, ANCHOR)
        r = subprocess.run([sys.executable, os.path.join(REPO, "tools", "t144_analysis.py"), "lm_m1", "--root", root], capture_output=True, text=True, timeout=120)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue(r.stdout.startswith("(T144) REGISTERED 2026-10-06, before any arm ran"))
        self.assertIn("VERDICT: PENDING (one session; the verdict needs both)", r.stdout)


if __name__ == "__main__":
    unittest.main()
