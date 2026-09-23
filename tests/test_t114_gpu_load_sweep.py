"""T114 (2026-09-22): the GPU-load sweep -- two axes, because one is not enough.

The T123 pilot established the design constraint the hard way: `--concurrency` is not a load axis on this harness (the schedule
caps in-flight per request index, so the concurrency-16 arm duplicated the concurrency-8 arm), and offered load alone stops biting
once B is full (prefill per token rose 31 % to ~4 in flight and then flattened while the queue took everything else). So T114
varies the SCHEDULE and B together, 2x2, and this pins that shape -- plus the two things that make the arms readable: the timers
must be on and said to be on, and the per-request feed must be set or the join silently degenerates (T89).
"""
import os
import re
import subprocess
import sys
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
import t114_analysis as ta  # noqa: E402

R = "scripts/t114_gpu_load_sweep.sh"


def read(rel):
    with open(os.path.join(REPO, rel)) as fh:
        return fh.read()


class TheRunner(unittest.TestCase):
    def test_the_machinery_is_the_pilots_verbatim_except_the_named_changes(self):
        def mach(text, end):
            a = text.index('Q=0\nsay "waiting for 5 quiet minutes (no engine)"\n'); return text[a:text.index(end, a)]
        ours = mach(read(R), "\nphase_$PHASE\n#")
        theirs = mach(read("scripts/t123_gpu_load_pilot.sh"), "\nphase_$PHASE\nfor CONC in $CONCS; do")
        ours = (ours.replace("rlkv-t114-", "rlkv-t123-")
                    .replace("--concurrency $CONC_CAP ", "--concurrency $CONC ")
                    .replace("data/sched/${SCHED}.json", "data/sched/stoch_a.json"))
        # Two declared additions, both in the client's env and neither touching the machinery: the per-request feed (T89) and
        # the stamp of the 2x2's own axes. The pilot has neither -- the feed did not exist yet, and the pilot is RUNNING while
        # this is written, so it is not edited (09-07: rewriting a .sh a shell is executing kills it mid-run).
        ours = "\n".join(l for l in ours.splitlines()
                         if "RLKV_TTFT_FEED" not in l and "MAX_NUM_SEQS=" not in l) + "\n"
        # and the env prefix on the client line (09-23): the pilot's client line carries no expanded assignment, so it
        # needs none; ours does, and without `env` an expanded assignment is executed as the command (exit 127).
        ours = ours.replace("  env RLKV_SSD_DIR=", "  RLKV_SSD_DIR=")
        ours = "\n".join(l for l in ours.splitlines() if not l.strip().startswith("# `env`") and "is not an" not in l
                         and "env prefix to bash" not in l and "always went through env" not in l) + "\n"
        self.assertEqual(ours.rstrip("\n"), theirs.rstrip("\n"))

    def test_the_two_by_two_is_schedule_x_batch(self):
        t = read(R)
        for cell, sched, b in (("s8b4", "stoch_a", "4"), ("s8b8", "stoch_a", "8"),
                               ("s32b4", "stoch_a_w32", "4"), ("s32b8", "stoch_a_w32", "8")):
            self.assertRegex(t, rf"run_cell \$\{{LMP\}}_{cell}\s+{b} {sched}\b", f"cell {cell} is missing or wrong")

    def test_concurrency_is_a_cap_and_never_the_load(self):
        t = read(R)
        self.assertIn("CONC_CAP=64", t)
        self.assertIn("--concurrency $CONC_CAP", t)
        self.assertRegex(t, r"a CAP, never the load")

    def test_the_schedule_is_a_variable_and_its_absence_aborts(self):
        t = read(R)
        self.assertIn("data/sched/${SCHED}.json", t)
        self.assertIn('[ -f "data/sched/$S.json" ] ||', t)

    def test_it_refuses_to_run_before_the_timers_exist(self):
        """Every arm but one sets RLKV_TERM_TIMERS; on a tree without T113 they would all be silently untimed."""
        t = read(R)
        self.assertIn("install_term_timers", t)
        self.assertIn("T113 has not merged yet", t)

    def test_the_per_request_feed_is_set_or_the_join_degenerates(self):
        self.assertIn("RLKV_TTFT_FEED=", read(R))

    def test_the_timers_off_repeat_is_llama_only_and_carries_no_timer_env(self):
        t = read(R)
        self.assertRegex(t, r'if \[ "\$PHASE" = llama \]; then\s*\n\s*run_cell \$\{LMP\}_s8b4_notimers 4 stoch_a "\$CTRL_ENV"')
        self.assertIn('CTRL_ENV=""', t)

    def test_both_axes_of_the_2x2_are_stamped_in_the_arm(self):
        """B and TP must reach the CLIENT's environment, because that is the process that writes provenance.

        The T123 pilot banked lm_p1lm4_* and lm_p1lm8_* -- eight arms whose only difference is B -- and not one of those files
        contains the number. tools/provenance.py has looked for MAX_NUM_SEQS since the beginning and the pre-LMCache runners
        exported it; this generation of runners passes --max-num-seqs straight to vLLM, where the client never sees it. An arm
        whose treatment is recoverable only from its filename is exactly what T32 and T59 forbid."""
        t = read(R)
        client = t[t.index("RLKV_TTFT_FEED="):t.index('--out "$PWD/results')]
        for var in ("MAX_NUM_SEQS=$MNS", "TENSOR_PARALLEL=$TP"):
            self.assertIn(var, client, "%s is not in the client's env: the axis would not be stamped" % var)
        self.assertIn("MAX_NUM_SEQS", read("tools/provenance.py"),
                      "provenance.py no longer stamps MAX_NUM_SEQS; the runner's export would be inert")

    def test_the_treatment_env_reaches_the_client_that_writes_provenance(self):
        """09-23: RLKV_TERM_TIMERS reached the engine only, so a timed arm and its timers-off control stamped identically.
        The client's line must carry $EXTRA, as T115's and T118's do."""
        t = read(R)
        client = t[t.index("RLKV_TTFT_FEED="):t.index('--out "$PWD/results')]
        self.assertIn("$EXTRA", client, "the treatment env must reach the client, or the timers-on/off pair reads as A/A")

    def test_the_stamped_axis_is_the_one_the_engine_is_given(self):
        """MAX_NUM_SEQS must carry the SAME shell variable that reaches --max-num-seqs, or the stamp is a plausible lie."""
        t = read(R)
        self.assertIn("--max-num-seqs $MNS", t)
        self.assertIn("MAX_NUM_SEQS=$MNS", t)
        self.assertIn("MNS=$2", t, "run_cell must be what sets MNS, so the table's column and the stamp cannot diverge")

    def test_nothing_of_ours_decides_anything(self):
        body = read(R)[read(R).index("phase_$PHASE"):]
        for gate in ("RLKV_LMCACHE_GATE_BYTES", "RLKV_LMCACHE_GATE_MODE", "LMCACHE_MIN_RETRIEVE_TOKENS", "ADMIT"):
            self.assertNotIn(gate, body, f"{gate} would make this a policy arm, not a measurement")

    def test_the_registration_and_all_four_predictions_are_in_the_header(self):
        t = read(R)
        for s in ("PRE-REGISTERED", "(a) p rises with B", "(b) p does NOT rise", "(c) t_dec", "(d) the timers cost"):
            self.assertIn(s, t)

    def test_it_parses_and_names_no_engine_or_client_in_full(self):
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, R)]).returncode, 0)
        t = read(R)
        for word in ("vllm" + " serve", "bench_" + "client"):
            self.assertNotIn(word, t)


class TheAnalysis(unittest.TestCase):
    def rows(self, p8b4=300.0, p8b8=340.0, p32b4=302.0, dec_ms=(0.5, 0.6, 2.0, 3.0)):
        out = {}
        for c, p, d in zip(ta.CELLS, (p8b4, p8b8, p32b4, 360.0), dec_ms):
            out[c] = {"arm": f"x_{c}", "summary": {"ttft_mean": 2.0, "ttft_p95": 3.0, "n_ok": 1000},
                      "p_exp_us": p, "lookups": 1000, "lookup_us": int(d * 1000 * 1000),
                      "timed": True, "inert": False, "feed_rows": 1000}
        return out

    def test_prediction_a_reads_the_batch_axis_and_b_the_offered_axis(self):
        v = dict((l, (x, d)) for l, x, d in ta.judge(self.rows(), None, "llama"))
        self.assertEqual(v["a"][0], "MET")          # 300 -> 340 with B
        self.assertEqual(v["b"][0], "MET")          # 300 -> 302 with offered load: inside 10 %
        v = dict((l, (x, d)) for l, x, d in ta.judge(self.rows(p8b8=290.0, p32b4=400.0), None, "llama"))
        self.assertEqual(v["a"][0], "NOT MET")
        self.assertEqual(v["b"][0], "NOT MET")

    def test_prediction_c_fails_a_slow_decision_and_flags_one_that_does_not_grow(self):
        v = dict((l, (x, d)) for l, x, d in ta.judge(self.rows(dec_ms=(0.5, 0.6, 2.0, 30.0)), None, "llama"))
        self.assertEqual(v["c"][0], "NOT MET", "30 ms is past the bar the method needs")
        v = dict((l, (x, d)) for l, x, d in ta.judge(self.rows(dec_ms=(3.0, 0.6, 2.0, 1.0)), None, "llama"))
        self.assertEqual(v["c"][0], "PARTLY")
        self.assertIn("did NOT grow with load", v["c"][1])

    def test_prediction_d_needs_the_timers_off_arm_and_says_so_when_absent(self):
        v = dict((l, (x, d)) for l, x, d in ta.judge(self.rows(), None, "llama"))
        self.assertEqual(v["d"][0], "NOT MEASURABLE")
        off = {"summary": {"ttft_mean": 2.05, "ttft_p95": 3.0, "n_ok": 1000}}
        v = dict((l, (x, d)) for l, x, d in ta.judge(self.rows(), off, "llama"))
        self.assertEqual(v["d"][0], "MET")          # 50 ms, inside the band
        off["summary"]["ttft_mean"] = 2.5
        v = dict((l, (x, d)) for l, x, d in ta.judge(self.rows(), off, "llama"))
        self.assertEqual(v["d"][0], "NOT MET")      # 500 ms

    def test_the_registration_prints_before_any_number(self):
        import contextlib, io
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            ta.main(["lm_nothing", "--phase", "llama"])
        out = buf.getvalue()
        self.assertLess(out.index("REGISTERED PREDICTIONS"), out.index("cell "))
        self.assertIn("cells banked: 0 of 4", out)



class TheClientLineActuallyRuns(unittest.TestCase):
    """09-23 13:56: T115's first arm died twice with `client exit 127` -- command not found -- before its first request.
    $EXTRA had been put on the client line as a bare word; bash treats only LITERAL assignment words as an env prefix, and
    a word that becomes an assignment by expansion is the command name. So `RLKV_TERM_TIMERS=1` was executed as a program.
    The engine line never had this problem because it goes through `env`. This test EXECUTES the client prefix with a fake
    client and a non-empty EXTRA, which is the only kind of test that catches it."""

    def client_block(self):
        t = read(R)
        start = t.rindex("\n", 0, t.index("RLKV_SSD_DIR=$LM_DISK_DIR RLKV_SCHED_FILE")) + 1
        end = t.index("\n", t.index('--out "$PWD/results', start))
        return t[start:end]

    def test_it_goes_through_env(self):
        block = self.client_block()
        first = [l for l in block.splitlines() if not l.strip().startswith("#")][0]
        self.assertTrue(first.strip().startswith("env "), "the client line must be invoked through env:\n" + first)

    def test_the_prefix_executes_with_an_expanded_assignment(self):
        block = self.client_block()
        # replace the real client with `true`, feed it a non-empty EXTRA, and RUN it
        block = block.replace('.venv/bin/python3 "${B}ient.py"', "true")
        script = ("set -u\nLM_DISK_DIR=/tmp; PWD=/tmp; SCHED=x; ARM=a; MNS=4; TP=1; CONC_CAP=64; B=x; WORKLOAD=w; LM_PORT=1; MODEL=m; LM_REQS=1\n"
                  "EXTRA='RLKV_TERM_TIMERS=1 LMCACHE_MIN_RETRIEVE_TOKENS=4096'\n" + block + "\n")
        r = subprocess.run(["bash", "-c", script], capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, "the client prefix does not execute with an expanded assignment:\n" + r.stderr[-400:])


if __name__ == "__main__":
    unittest.main()
