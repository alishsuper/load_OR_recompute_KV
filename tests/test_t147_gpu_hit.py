"""T147 (2026-10-08): the GPU-hit term measured -- its runner, its launcher and its reader.

Pinned, and why:
  * the runner's machinery is T146's VERBATIM except the unit name and the one token $VLLM_EXTRA on the engine line, so the two
    arms of a pair differ in exactly the prefix-caching flag: nothing else may move between them;
  * both arms run LMCache at its never-load bound (K=8192) with no disk tier, on the twins workload; two loads, on then off;
  * the launcher waits on T146's FINISHED marker, merges the t147 branch there (T145's pattern) and refuses to start without
    the workload file; its gate responder is T145's;
  * the reader pairs a twin with itself across the two arms by request id, divides by the twin's own shared prefix, and judges the
    light load only as registered (150 / 100 us per cached token, two valid sessions at least).
"""
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
import t147_analysis as A  # noqa: E402

R, L, R146, L145 = "scripts/t147_gpu_hit.sh", "scripts/gated_t147_launch.sh", "scripts/t146_never_load.sh", "scripts/gated_t145_launch.sh"


def read(rel):
    with open(os.path.join(REPO, rel)) as fh:
        return fh.read()


def mach(text):
    a = text.index('Q=0\nsay "waiting for 5 quiet minutes (no engine)"\n')
    return text[a:text.index("\nphase_$PHASE\n", a)]


class TheRunner(unittest.TestCase):
    def test_the_machinery_is_t146s_verbatim_except_the_unit_name_and_the_vllm_flag_token(self):
        ours, theirs = mach(read(R)), mach(read(R146))
        self.assertEqual(ours.replace("rlkv-t147-", "rlkv-t146-").replace(" $VLLM_EXTRA > \"$SL\"", " > \"$SL\""), theirs)
        self.assertEqual(ours.count("$VLLM_EXTRA"), 1, "the flag token appears once, on the engine line")

    def test_both_arms_are_never_load_with_no_disk_and_differ_in_the_prefix_cache_flag_only(self):
        t = read(R)
        self.assertIn("K_TOKENS=8192 ", t)
        self.assertIn('LIST="${LMP}lg1_s1b4|4|light_p8|--enable-prefix-caching|400 ${LMP}lg0_s1b4|4|light_p8|--no-enable-prefix-caching|400 '
                      '${LMP}lg1_s8b4|4|stoch_a|--enable-prefix-caching|1000 ${LMP}lg0_s8b4|4|stoch_a|--no-enable-prefix-caching|1000"', t)
        self.assertIn('run_cell "$ARM" "$MB" "$LD" "$TIMERS_ENV $MINRET_ENV" "$PC" "$NREQ"', t)
        self.assertIn('  lm_run "$1" 0 "$4"; }', t, "disk=0: the drive is neither read nor written")
        self.assertIn("WORKLOAD=$PWD/data/workload/hiloc4800LG/requests.jsonl", t)
        self.assertNotIn("RULE_ENV_P", t); self.assertNotIn("*z_*)", t)

    def test_reverse_order_reverses_the_cells(self):
        t = read(R)
        a = t.index('LIST="${LMP}'); b = t.index('say "cell order', a)
        script = 'LMP=lm_v2; ORDER=reverse\n' + t[a:b] + 'for C in $LIST; do echo "${C%%|*}"; done\n'
        out = subprocess.run(["bash", "-c", script], capture_output=True, text=True).stdout.split()
        self.assertEqual(out, ["lm_v2lg0_s8b4", "lm_v2lg1_s8b4", "lm_v2lg0_s1b4", "lm_v2lg1_s1b4"])

    def test_the_scripts_parse(self):
        for rel in (R, L):
            self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, rel)]).returncode, 0, rel)


class TheLauncher(unittest.TestCase):
    def test_it_waits_on_t146_merges_its_branch_and_needs_the_workload(self):
        t = read(L)
        self.assertIn('until grep -q "=== T146 FINISHED" logs/t146_launch.log 2>/dev/null; do', t)
        self.assertIn("BRANCH=t147\n", t)
        self.assertIn('[ -s data/workload/hiloc4800LG/requests.jsonl ] || stop', t)
        self.assertIn('[ -s data/workload/hiloc4800LG/manifest.json ] || stop', t)
        self.assertIn('for SESSION in "v1 forward" "v2 reverse"; do', t)
        self.assertLess(t.index("# THE MERGE"), t.index("tools/chain_gate.sh"))
        self.assertIn("=== T147 FINISHED", t)
        self.assertFalse(os.path.basename(L).startswith("t"))

    def test_the_gate_and_its_responder_are_t145s(self):
        def resp(text):
            a = text.index("# THE RESPONDER"); return text[a:text.index('say "gate passed', a)]
        self.assertEqual(resp(read(L)).replace("t147", "t145"), resp(read(L145)).replace("t146", "t145"))


class TheReader(unittest.TestCase):
    def test_twins_are_read_from_the_workload_file_by_index(self):
        with tempfile.TemporaryDirectory() as root:
            os.makedirs(os.path.join(root, "data", "workload", "hiloc4800LG"))
            with open(os.path.join(root, A.WORKLOAD), "w") as fh:
                fh.write(json.dumps({"prompt": "a", "query": "q"}) + "\n")
                fh.write(json.dumps({"prompt": "a2", "query": "q2", "gpu_twin_of": 0, "shared_prefix_tokens": 6750}) + "\n")
            tw, orig = A.twins(root)
            self.assertEqual(tw, {"rlkv000001": 6750}); self.assertEqual(orig, {"rlkv000000"})

    def test_a_pair_divides_by_the_twins_own_prefix_and_keeps_the_originals_as_the_control(self):
        on = {"feed": {"rlkv000000": 1.000, "rlkv000001": 0.300, "rlkv000003": 0.400}}
        off = {"feed": {"rlkv000000": 1.010, "rlkv000001": 1.800, "rlkv000003": 1.900, "rlkv000005": 2.0}}
        p = A.pair(on, off, {"rlkv000001": 6000, "rlkv000003": 7500, "rlkv000005": 6000}, {"rlkv000000"})
        self.assertEqual([round(x) for x in p["g"]], [250, 200], "us per cached token: 1,500 ms / 6,000 and 1,500 ms / 7,500")
        self.assertEqual([round(x) for x in p["d_twin"]], [1500, 1500]); self.assertEqual([round(x) for x in p["d_orig"]], [10])

    def test_prefix_cache_is_read_from_vllms_own_lines(self):
        self.assertEqual(A.prefix_cache("x enable_prefix_caching=False y\nPrefix cache hit rate: 0.0%\n"), (False, 0.0))
        self.assertEqual(A.prefix_cache("enable_prefix_caching=True\nPrefix cache hit rate: 8.3%\nPrefix cache hit rate: 49.1%\n"), (True, 49.1))
        self.assertEqual(A.prefix_cache(""), (None, None))

    def test_the_verdict_is_the_registrations(self):
        self.assertEqual(A.light_state((210.0, 180.0, 240.0, 200)), "confirms")
        self.assertEqual(A.light_state((60.0, 20.0, 95.0, 200)), "refutes")
        self.assertEqual(A.light_state((140.0, 120.0, 160.0, 200)), "open")
        self.assertTrue(A.verdict(["confirms", "confirms"]).startswith("CONFIRMS"))
        self.assertTrue(A.verdict(["refutes", "refutes"]).startswith("REFUTES"))
        self.assertTrue(A.verdict(["confirms", "open"]).startswith("INCONCLUSIVE"))
        self.assertTrue(A.verdict(["confirms"]).startswith("PENDING"))
        self.assertTrue(A.verdict(["confirms", None]).startswith("PENDING"))
        self.assertEqual((A.G_CONFIRM, A.G_REFUTE, A.MIN_SESSIONS, A.MIN_TWINS), (150.0, 100.0, 2, 100))

    def test_the_registration_names_the_note_and_the_note_carries_the_bars(self):
        self.assertIn("docs/notes/t147_gpu_hit_2026-10-08.md", A.REGISTRATION)
        note = re.sub(r"\s+", " ", read("docs/notes/t147_gpu_hit_2026-10-08.md"))
        for s in ("wholly above **150 µs per cached token**", "wholly below **100**", "two at least", "enable_prefix_caching=True"):
            self.assertIn(s, note)


if __name__ == "__main__":
    unittest.main()
