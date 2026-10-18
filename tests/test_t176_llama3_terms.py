"""T176 (10-18) -- Llama-3's five terms at every column. Part A's runner is T175's verbatim but the named lines; parts B and C's is
T164's verbatim but the named lines (llama3 only, its arm letter, both terms, the twins, the fix in every arm); Llama-3's twin
workloads have Llama-2's structure; the reader reproduces Llama-2's banked cells by the same code; the launcher waits for T175 and
runs nothing unless T175's answer check reads CORRECT; the registration precedes every arm."""
import difflib
import json
import os
import subprocess
import sys
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
sys.path.insert(0, os.path.join(REPO, "tests"))
import t176_analysis as T  # noqa: E402
import registration_order as RO  # noqa: E402

RA, RT, L = "scripts/t176_llama3_ssd.sh", "scripts/t176_llama3_terms.sh", "scripts/gated_t176_launch.sh"
NOTE = "docs/notes/t176_llama3_five_terms_2026-10-18.md"
ARMS = [f"results/prefetch_ceiling/lm_{s}{c}.json" for s in ("e9", "f9")
        for c in ("t_s0b4", "t_s1b4", "t_s32b4", "t_s32b8") + tuple(f"t{k}_{st}" for k in "cg" for st in ("s0b4", "s1b4", "s8b4", "s32b4", "s32b8"))]


def _read(p):
    with open(os.path.join(REPO, p)) as fh:
        return fh.read()


def _added(ours, ours_usage, theirs, theirs_usage):
    def body(text, usage):
        lines = text.split("\n")
        return lines[next(i for i, l in enumerate(lines) if l.startswith(usage)) + 1:]
    return [l[2:] for l in difflib.ndiff(body(_read(theirs), theirs_usage), body(_read(ours), ours_usage)) if l.startswith("+ ")]


def _named(added, named):
    return sorted(next(i for i, n in enumerate(named) if l.startswith(n)) for l in added) == list(range(len(named)))


class TheRunners(unittest.TestCase):
    def test_part_a_is_t175s_but_the_named_lines(self):
        added = _added(RA, "#   usage: scripts/t176_llama3_ssd.sh", "scripts/t175_llama3_ssd.sh", "#   usage: scripts/t175_llama3_ssd.sh")
        named = ("PHASE=${1:?llama3}; SUFFIX=${2:?suffix, e.g. e9}", "LOG=logs/t176_ssd_", "for S in light_p15 light_p8 stoch_a_w32; do",
                 'say "T176 part A', "    nohup systemd-run --user --scope --quiet --unit=rlkv-t176-", 'LIST="${LMP}t_s0b4|4|light_p15|hiloc4800T3L|400',
                 ".venv/bin/python3 tools/t176_analysis.py", 'echo "=== T176 SSD COMPLETE')
        self.assertTrue(_named(added, named), added)
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, RA)]).returncode, 0)

    def test_parts_b_and_c_are_t164s_but_the_named_lines(self):
        added = _added(RT, "#   usage: scripts/t176_llama3_terms.sh", "scripts/t164_cpu_row_fixed.sh", "#   usage: scripts/t164_cpu_row_fixed.sh")
        named = ("PHASE=${1:?llama3}", 'case "$PHASE" in llama3)', 'case "$TERM" in cpu|gpu)', "P=t; T=${TERM:0:1}", "LOG=logs/t176_terms_",
                 'mkdir "$LOCK"', "phase_llama3() { MODEL=$PWD/models/llama-3-8b-hf; TP=2; KV_BYTES=4294967296; LM_DISK_GB=200; "
                 "WORKLOAD=$PWD/data/workload/hiloc4800T3L/requests.jsonl; }", "WLG=hiloc4800T3G; WLH50=hiloc4800T3Gh50; WLH10=hiloc4800T3Gh10",
                 'say "T176 parts B and C', "    nohup systemd-run --user --scope --quiet --unit=rlkv-t176-",
                 'if [ "$TERM" = gpu ]; then ENV_ARMS="$TIMERS_ENV $MINRET_ENV RLKV_ADMIT_LOG=1 RLKV_FUSED_COPY_FIX=1"',
                 'if [ "$TERM" = cpu ]; then N1=150; N2=500; else N1=400; N2=1000; fi', 'LIST="${LMP}${P}${T}_s0b4|4|light_p15|$PCF|$N1|$WA|0.5',
                 ".venv/bin/python3 tools/t176_analysis.py", 'echo "=== T176 TERMS COMPLETE')
        self.assertTrue(_named(added, named), added)
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, RT)]).returncode, 0)

    def test_a_wrong_phase_or_term_is_refused_before_anything_runs(self):
        for argv, msg in (([RA, "llama", "zz", "1"], "phase must be llama3"), ([RT, "qwen", "cpu", "zz", "1"], "phase must be llama3"),
                          ([RT, "llama3", "ssd", "zz", "1"], "the term is cpu or gpu")):
            r = subprocess.run(["bash", os.path.join(REPO, argv[0])] + argv[1:], capture_output=True, text=True, cwd=REPO)
            self.assertEqual(r.returncode, 2, argv); self.assertIn(msg, r.stdout)


class TheTwins(unittest.TestCase):
    def test_llama3s_twins_have_llama2s_structure(self):
        for name, share, hit, miss in (("hiloc4800T3G", 1.0, 500, 0), ("hiloc4800T3Gh50", 0.5, 270, 230), ("hiloc4800T3Gh10", 0.1, 50, 450)):
            m = json.loads(_read(f"data/workload/{name}/manifest.json"))
            self.assertEqual((m["derived_from"], m["serving_model_tokenizer"], m["pairs"], m["n_requests"]),
                             ("hiloc4800T3L", "models/llama-3-8b-hf", 500, 1000), name)
            self.assertEqual((m["twin_hit_share"], m["twin_coin_seed"], m["n_hit_twins"], m["n_miss_twins"]), (share, 149, hit, miss), name)
        m2 = json.loads(_read("data/workload/hiloc4800LGh50/manifest.json"))
        self.assertEqual((m2["n_hit_twins"], m2["n_miss_twins"]), (270, 230))


class TheReader(unittest.TestCase):
    def test_the_columns_and_the_busy_ssd_column_from_t175(self):
        self.assertEqual([s for s, _ in T.STATES], ["s0b4", "s1b4", "s8b4", "s32b4", "s32b8"])
        self.assertEqual(T.BUSY_FROM_T175, ("lm_u9", "lm_v9")); self.assertAlmostEqual(T.cpu_floor_us(), 4.16, places=2)

    @unittest.skipUnless(os.path.exists(os.path.join(REPO, "logs", "serve_lmcache_lm_a7lg_s32b4.log")), "Llama-2's banked logs not on this tree")
    def test_the_same_code_reproduces_llama2s_banked_cells(self):
        v = []
        for p in ("lm_s7", "lm_t7"):
            v += T.cpu_cell(p, "s0b4", letter="l")[1]
        s = T.S.summary(v)
        self.assertEqual((round(s[0], 2), round(s[1], 2), round(s[2], 2)), (22.77, 22.79, 26.22))   # T164's idle cell
        arm, bad, sides = T.gpu_cell("lm_a7", "s32b4", letter="l", workload="hiloc4800LGh50")
        self.assertEqual(bad, [])
        self.assertEqual([round(x) for x in T.X.saving_g(*sides)[:3]], [251, 243, 259])               # T158's a7


class TheRegistrationAndTheLauncher(unittest.TestCase):
    def test_after_t175_the_answer_check_then_the_gate_then_six_sessions(self):
        t = _read(L)
        i = [t.index(x) for x in ('until grep -qE "=== T175 (FINISHED|NOT RUN)" logs/t175_launch.log', '[ "$AC" = CORRECT ] || stop',
                                  'tools/chain_gate.sh "$RUNNER"', 'for SESSION in')]
        self.assertEqual(i, sorted(i))
        self.assertIn('for SESSION in "ssd e9 661 forward" "ssd f9 662 reverse" "cpu e9 661 forward" "cpu f9 662 reverse" '
                      '"gpu e9 661 forward" "gpu f9 662 reverse"; do', t)
        self.assertIn('bash "$RUNNER_T" "$PHASE" "$PART" "$SFX" "$SEED" "$ORDER"', t)
        self.assertIn("tools/t176_analysis.py lm_e9 lm_f9", t)
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, L)]).returncode, 0)
        n = _read(NOTE)
        for s in ("T176 runs only if T175's answer check reads CORRECT", "e9 (seed 661", "f9 (662", "(22.77 / 22.79, max 26.22)",
                  "(+251 [+243, +259])", "hiloc4800T3Gh50 (270 hit / 230 miss)"):
            self.assertIn(s, n, s)
        self.assertEqual(len(ARMS), 28)
        self.assertEqual(RO.banked_before(NOTE, ARMS), []); self.assertEqual(RO.banked_before(L, ARMS), [])


if __name__ == "__main__":
    unittest.main()
