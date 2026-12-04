"""T177 / T178 / T179 (10-18) -- the main comparisons on Llama-3. Each runner is its parent's verbatim but the named lines (T167's,
T168's, T165's: Llama-3 only, its arm letter t, the cells, the names); each refuses another phase; each reader reproduces its
parent's banked values by the same code; each launcher waits for its predecessor, runs nothing unless T175's answer check reads
CORRECT, then gates; the registration precedes every arm."""
import difflib
import os
import subprocess
import sys
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
sys.path.insert(0, os.path.join(REPO, "tests"))
import registration_order as RO  # noqa: E402

NOTE = "docs/notes/t177_t179_llama3_2026-10-18.md"
TASKS = {
    "T177": ("scripts/t177_llama3_rule.sh", "scripts/t167_rule_fixed.sh",
             [f"lm_{s}t{k}_{st}" for s in ("g9", "h9") for k in "nza" for st in ("s8b4", "s32b4")], "T176", ("g9", "h9")),
    "T178": ("scripts/t178_llama3_cotenant.sh", "scripts/t168_cotenant_fixed.sh",
             [f"lm_{s}t{k}_s8b4" for s in ("i9", "j9") for k in "naz"], "T177", ("i9", "j9")),
    "T179": ("scripts/t179_llama3_queue.sh", "scripts/t165_ssd_seen.sh",
             [f"lm_{s}t{k}_s8b4" for s in ("k9", "m9") for k in "af"], "T178", ("k9", "m9")),
}


def _read(p):
    with open(os.path.join(REPO, p)) as fh:
        return fh.read()


def _added(ours, theirs):
    def body(path):
        lines = _read(path).split("\n")
        return lines[next(i for i, l in enumerate(lines) if l.startswith("#   usage: ")) + 1:]
    return [l[2:] for l in difflib.ndiff(body(theirs), body(ours)) if l.startswith("+ ")]


class TheRunners(unittest.TestCase):
    def test_t177_is_t167s_but_the_named_lines(self):
        added = _added(*TASKS["T177"][:2])
        named = ("PHASE=${1:?llama3}", 'case "$PHASE" in llama3)', "LOG=logs/t177_rule_", 'mkdir "$LOCK"',
                 "phase_llama3() { MODEL=$PWD/models/llama-3-8b-hf; TP=2; KV_BYTES=4294967296; LM_DISK_GB=200; WORKLOAD=$PWD/data/workload/hiloc4800T3L",
                 'say "T177 ', "    nohup systemd-run --user --scope --quiet --unit=rlkv-t177-", "P=t", 'LIST="${LMP}${P}n_s8b4|4|stoch_a|N',
                 ".venv/bin/python3 tools/analyze_rule_llama3_busy_overloaded.py", 'echo "=== T177 COMPLETE')
        self.assertEqual(sorted(next(i for i, n in enumerate(named) if l.startswith(n)) for l in added), list(range(len(named))), added)
        self.assertIn("${LMP}${P}z_s32b4|4|stoch_a_w32|Z", "\n".join(added))

    def test_t178_is_t168s_but_the_named_lines(self):
        added = _added(*TASKS["T178"][:2])
        named = ("PHASE=${1:?llama3}", 'case "$PHASE" in llama3)', "LOG=logs/t178_cotenant_", 'mkdir "$LOCK"', "PREFILL_US_L=300",
                 "phase_llama3() {", 'MEASURE_ENV_L="RLKV_LMCACHE_GATE_BYTES', '[ -s "data/workload/hiloc4800T3L/requests.jsonl" ]',
                 '.venv/bin/python3 tools/treatment_preflight.py --lmcache --env "$MEASURE_ENV_L', 'say "T178 ',
                 "    nohup systemd-run --user --scope --quiet --unit=rlkv-t178-", 'ENV_N="$TIMERS_ENV $MINRET_ENV $FIX_ENV"',
                 'LIST="${LMP}tn_s8b4|4|stoch_a|hiloc4800T3L|1000|N', "    *ta_*) say", "    *tz_*) say", "    *tn_*) say",
                 ".venv/bin/python3 tools/t178_analysis.py", 'echo "=== T178 COMPLETE')
        hit = [next((i for i, n in enumerate(named) if l.startswith(n)), None) for l in added]
        self.assertNotIn(None, hit, added)
        self.assertEqual(sorted(set(hit)), list(range(len(named))), added)       # two preflight lines share one name
        body = _read(TASKS["T178"][0])
        for keep in ("tools/cotenant_phases.sh", "COTENANT_PH=250; COTENANT_MAX_GB=1500", 'PROBE_ENV="RLKV_SCHED_PROBE_S=15"', "pagecache_evictor.py"):
            self.assertIn(keep, body, keep)

    def test_t179_is_t165s_but_the_named_lines(self):
        added = _added(*TASKS["T179"][:2])
        named = ("PHASE=${1:?llama3}", 'case "$PHASE" in llama3)', "LOG=logs/t179_queue_", 'mkdir "$LOCK"', "phase_llama3() {",
                 '[ -s "data/workload/hiloc4800T3L/requests.jsonl" ]', 'say "T179 ', "    nohup systemd-run --user --scope --quiet --unit=rlkv-t179-",
                 'LIST="${LMP}ta_s8b4|4|stoch_a|hiloc4800T3L|1000|A ${LMP}tf_s8b4', "    *tf_*) say", "    *ta_*) say",
                 ".venv/bin/python3 tools/t179_analysis.py", 'echo "=== T179 COMPLETE')
        self.assertEqual(sorted(next(i for i, n in enumerate(named) if l.startswith(n)) for l in added), list(range(len(named))), added)

    def test_each_runner_parses_and_refuses_another_phase(self):
        for task, (runner, *_rest) in TASKS.items():
            self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, runner)]).returncode, 0, task)
            r = subprocess.run(["bash", os.path.join(REPO, runner), "llama", "zz"], capture_output=True, text=True, cwd=REPO)
            self.assertEqual(r.returncode, 2, task); self.assertIn("phase must be llama3", r.stdout, task)


@unittest.skipUnless(os.path.exists(os.path.join(REPO, "logs", "ttft_feed_lm_e6lz_s8b4.jsonl")), "the banked Llama-2 / Qwen2.5 logs are not on this tree")
class TheReadersReproduceTheirParents(unittest.TestCase):
    def test_t177_reads_t167s_session_e6(self):
        import analyze_rule_llama3_busy_overloaded as A
        s = A.load_session("lm_e6", "s8b4", letter="l")
        self.assertEqual(s["better"], "never-load")
        self.assertEqual([round(x) for x in s["d_n"][:3]], [30, -8, 68]); self.assertEqual(round(s["d_a"][0]), -3042)

    def test_t178_and_t179_reuse_t155b_and_t171(self):
        import t155_analysis as T, t171_t172_analysis as Q
        self.assertEqual(T.problems("qz", T.read_arm("lm_o5qz_s8b4"), True), [])
        a = Q.read_arm("lm_a5", "llama"); self.assertEqual(round(Q.t171(a)[1]), 484)


class TheLaunchers(unittest.TestCase):
    def test_after_the_predecessor_the_answer_check_then_the_gate_then_two_sessions(self):
        for task, (runner, _p, arms, prev, sfx) in TASKS.items():
            t = _read(f"scripts/gated_{task.lower()}_launch.sh")
            i = [t.index(x) for x in (f'until grep -qE "=== {prev} (FINISHED|NOT RUN)" logs/{prev.lower()}_launch.log',
                                      '[ "$AC" = CORRECT ] || stop', 'tools/chain_gate.sh "$RUNNER"', "for SESSION in")]
            self.assertEqual(i, sorted(i), task)
            self.assertIn(f'for SESSION in "llama3 {sfx[0]} forward" "llama3 {sfx[1]} reverse"; do', t)
            self.assertIn(f"RUNNER={runner}", t); self.assertIn('bash "$RUNNER" "$PHASE" "$SFX" "$ORDER"', t)
            self.assertIn(f"for A in {' '.join(arms)}; do", t)
            self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, f"scripts/gated_{task.lower()}_launch.sh")]).returncode, 0, task)

    def test_the_registration_precedes_every_arm(self):
        n = _read(NOTE)
        for s in ("Every task here runs only if T175's answer check on Llama-3 reads CORRECT", "+30 [-8, +68]", "(484 ms)",
                  "T168's verdict and bar unchanged", "T165's bars unchanged", "about 28 TB in all"):
            self.assertIn(s, n, s)
        arms = [f"results/prefetch_ceiling/{a}.json" for v in TASKS.values() for a in v[2]]
        self.assertEqual(RO.banked_before(NOTE, arms), [])
        for task in TASKS:
            self.assertEqual(RO.banked_before(f"scripts/gated_{task.lower()}_launch.sh", arms), [], task)


if __name__ == "__main__":
    unittest.main()
