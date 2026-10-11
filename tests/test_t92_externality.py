"""T92 (2026-10-08): what one load costs the others, within one arm -- the hook's blocks, the runner, the launcher, the reader.

Pinned, and why:
  * the runner's machinery is T145's VERBATIM except the task's name: the only new thing in the arm is the coin's alternating
    share, carried by one env variable, so the measurement rides a machine that has banked 40 coin arms;
  * two phases (Llama-2, Qwen2.5) x two loads, every load from the device, the blocks env with the session's seed, and the
    preflight asks for the blocks banner;
  * the launcher waits on T148's FINISHED marker, merges t92ext there and refuses to start if the merged hook carries no blocks;
  * the reader drops the wash-in, contrasts only the recomputed requests, builds the null by relabelling WHOLE blocks, and judges
    Llama-2's anchor load as registered.
"""
import os
import re
import subprocess
import sys
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
import t92_analysis as A  # noqa: E402

R, L, R145 = "scripts/t92_externality_blocks.sh", "scripts/gated_t92_launch.sh", "scripts/t145_llama2_idle_coin.sh"


def read(rel):
    with open(os.path.join(REPO, rel)) as fh:
        return fh.read()


def mach(text):
    a = text.index('Q=0\nsay "waiting for 5 quiet minutes (no engine)"\n')
    return text[a:text.index("\nphase_$PHASE\n", a)]


class TheRunner(unittest.TestCase):
    def test_the_machinery_is_t145s_verbatim_except_the_task_name(self):
        self.assertEqual(mach(read(R)).replace("rlkv-t92-", "rlkv-t145-"), mach(read(R145)))

    def test_two_phases_two_loads_the_blocks_env_and_the_evictor(self):
        t = read(R)
        self.assertIn('COIN_ENV="RLKV_SCHED_COIN=0.5 RLKV_SCHED_COIN_SEED=$SEED RLKV_SCHED_COIN_BLOCKS=50:0.9:0.1"', t)
        self.assertIn('LIST="${LMP}lx_s8b4|4|stoch_a|hiloc4800L|1000 ${LMP}lx_s32b4|4|stoch_a_w32|hiloc4800L|1000"; ENV_ARMS="$TIMERS_ENV $MEASURE_ENV_L $RULE_ENV $COIN_ENV"', t)
        self.assertIn('LIST="${LMP}qx_s8b4|4|stoch_a|hiloc4800|1000 ${LMP}qx_s32b4|4|stoch_a_w32|hiloc4800|1000"; ENV_ARMS="$TIMERS_ENV $MEASURE_ENV_Q $RULE_ENV $COIN_ENV"', t)
        self.assertIn('BLOCKS_BANNER=$(echo "$BANNERS" | grep -c "SCHED COIN BLOCKS ACTIVE block=50 p_high=0.90 p_low=0.10")', t)
        self.assertIn('[ "${BLOCKS_BANNER:-0}" -ge 1 ] || PRE_OK=0', t)
        self.assertIn("tools/pagecache_evictor.py", t); self.assertIn('  lm_run "$1" 1 "$5"; }', t)

    def test_reverse_order_and_the_scripts_parse(self):
        t = read(R)
        a = t.index('if [ "$PHASE" = qwen ]; then\n  LIST='); b = t.index('say "cell order', a)
        script = 'LMP=lm_y2; PHASE=qwen; ORDER=reverse\n' + t[a:b] + 'for C in $LIST; do echo "${C%%|*}"; done\n'
        out = subprocess.run(["bash", "-c", script], capture_output=True, text=True).stdout.split()
        self.assertEqual(out, ["lm_y2qx_s32b4", "lm_y2qx_s8b4"])
        for rel in (R, L):
            self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, rel)]).returncode, 0, rel)


class TheLauncher(unittest.TestCase):
    def test_it_waits_on_t148_merges_t92ext_and_runs_four_seeded_halves(self):
        t = read(L)
        self.assertIn('until grep -q "=== T148 FINISHED" logs/t148_launch.log 2>/dev/null; do', t)
        self.assertIn("BRANCH=t92ext\n", t); self.assertIn("RUNNER=scripts/t92_externality_blocks.sh", t)
        self.assertIn('for SESSION in "y1 171 llama forward" "y1 171 qwen forward" "y2 172 llama reverse" "y2 172 qwen reverse"; do', t)
        self.assertIn('bash "$RUNNER" "$PH" "$SFX" "$SEED" "$ORDER"; RC=$?', t)
        self.assertIn('grep -q "SCHED COIN BLOCKS" lmcache_hook/rlkv_sched_rule.py || stop', t)
        self.assertIn("tests.test_t92_externality tests.test_sched_rule", t); self.assertIn("=== T92 FINISHED", t)
        self.assertLess(t.index("# THE MERGE"), t.index("tools/chain_gate.sh"))


def _rows(n_blocks=20, per=50, e=800.0, seed=1):
    """Synthetic coin requests: recomputed requests' TTFT 5,000 ms + noise, plus `e` in H blocks; loaded requests 4,000."""
    import random
    rng = random.Random(seed); out = []
    for i in range(n_blocks * per):
        b = i // per; lab = "H" if b % 2 == 0 else "L"
        loaded = rng.random() < (0.9 if lab == "H" else 0.1)
        t = (4000.0 if loaded else 5000.0 + (e if lab == "H" else 0.0)) + rng.gauss(0, 300)
        out.append((f"rlkv{i:06d}", b, lab, loaded, t))
    return out


class TheReader(unittest.TestCase):
    def test_rows_drop_the_wash_in_and_carry_the_block_label(self):
        text = "".join(f"RLKV-DEC req=cmpl-rlkv{i:06d}-0-x L=6767 gpu=0 hits=3328 hC=0 hS=13 p_us=300 class={'coin_load' if i % 3 else 'coin_rec'} tie=0 rtt_us=1 rule_us=1 would=all pr_load_ms=1 pr_rec_ms=2 blk={'H' if (i // 50) % 2 == 0 else 'L'}\n" for i in range(120))
        r = {"dec": {f"rlkv{i:06d}": {"heads": bool(i % 3)} for i in range(120)}, "feed": {f"rlkv{i:06d}": 1.0 + i / 1000 for i in range(120)}}
        rw = A.rows(r, text)
        idx = sorted(A.index_of(x[0]) for x in rw)
        self.assertEqual(idx[0], 10, "the first 10 of block 0 are the wash-in"); self.assertNotIn(50, idx); self.assertIn(60, idx)
        self.assertEqual({x[2] for x in rw if x[1] == 0}, {"H"}); self.assertEqual({x[2] for x in rw if x[1] == 1}, {"L"})
        self.assertEqual(len(rw), 120 - 3 * 10)

    def test_the_contrast_is_on_recomputed_requests_and_the_null_relabels_whole_blocks(self):
        rw = _rows(e=800.0)
        e = A.contrast(rw)
        self.assertAlmostEqual(e[0], 800.0, delta=150.0); self.assertGreaterEqual(min(e[1], e[2]), A.MIN_PER_SIDE)
        dist = A.null(rw, perms=400)
        self.assertEqual(A.state(e, dist), "confirms")
        self.assertLess(dist[int(0.975 * len(dist))], 800.0)
        flat = _rows(e=0.0, seed=3)        # a no-effect draw inside the null (seed 2 lands in the null's 2.5 % tail: the null works)
        self.assertEqual(A.state(A.contrast(flat), A.null(flat, perms=400)), "refutes")
        lh, ll = A.loads_per_block(rw); self.assertGreater(lh, 30); self.assertLess(ll, 12)
        el = A.contrast(rw, loaded=True); self.assertAlmostEqual(el[0], 0.0, delta=250.0)

    def test_the_verdict_and_the_cells_are_the_registrations(self):
        self.assertTrue(A.verdict(["confirms", "confirms"]).startswith("CONFIRMS"))
        self.assertTrue(A.verdict(["refutes", "refutes"]).startswith("REFUTES"))
        self.assertTrue(A.verdict(["confirms", "refutes"]).startswith("INCONCLUSIVE"))
        self.assertTrue(A.verdict(["confirms"]).startswith("PENDING")); self.assertTrue(A.verdict(["confirms", None]).startswith("PENDING"))
        self.assertEqual(A.cells("lm_y1", "llama"), [("lm_y1lx_s8b4", "x", "hiloc4800L", "s8", 4), ("lm_y1lx_s32b4", "x", "hiloc4800L", "s32", 4)])
        self.assertEqual(A.cells("lm_y1", "qwen")[0][0], "lm_y1qx_s8b4")
        # 10-11: MIN_PER_SIDE 40 -> 20 after the run (the user: "lower is okay"); the other constants are the registered ones
        self.assertEqual((A.BLOCK, A.WASH_IN, A.MIN_PER_SIDE, A.MIN_SESSIONS), (50, 10, 20, 2))
        note = re.sub(r"\s+", " ", read("docs/notes/t92_externality_within_arm_2026-10-08.md"))
        for s_ in ("above the null's 97.5th percentile", "relabellings of whole blocks", "two at least", "RLKV_SCHED_COIN_BLOCKS=50:0.9:0.1"):
            self.assertIn(s_, note)
        self.assertIn("docs/notes/t92_externality_within_arm_2026-10-08.md", A.REGISTRATION)


if __name__ == "__main__":
    unittest.main()
