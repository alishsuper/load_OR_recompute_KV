"""T253 (11-15): RV, the rate variant of decision 2 beside the heavy writer on Llama-3.1-8B. The runner is T241's outside the named
lines (seven arms n a e x q j s, the estimate's constants, the names); the writer is T241's, unchanged; the launcher waits for a NEW
T247 marker and holds itself for the user's word; the reader pools three sessions with the registered bars, reads an arm only if it
passed its checks, and reaches each registered outcome line; the queue carries T253 and T252, both held."""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools")); sys.path.insert(0, os.path.join(REPO, "tests"))
import t253_analysis as V  # noqa: E402
from test_analyze_heavy_writer_llama31 import LOG, RULE, SERVE, decisions, preloads  # noqa: E402


def _read(*p):
    with open(os.path.join(REPO, *p)) as fh:
        return fh.read()


RUN, T241, T242 = _read("scripts", "t253_rate_variant_llama31.sh"), _read("scripts", "t241_heavy_writer_llama31.sh"), _read("scripts", "t242_clock_writer_llama31.sh")
LAUNCH = _read("scripts", "gated_t253_launch.sh")
SFX = ("f4", "u4", "v4")
SESS = "llama31 f4 forward|llama31 u4 reverse|llama31 v4 forward"
NAMED = r'rlkv-t2(41|53)-\$\{ARM\}|^LIST="|OFF_C="RLKV|tools/t2(41|53)_analysis\.py|=== T2(41|53) COMPLETE|^say "T2(41|53) the '


def line_of(text, start):
    got = [x for x in text.split("\n") if x.startswith(start)]
    assert len(got) == 1, (start, len(got))
    return got[0]


class TheRunner(unittest.TestCase):
    def test_it_is_t241s_outside_the_named_lines(self):
        def body(t):
            return t[t.index("export TIER_DIR="):].split("\n")
        def same(t):
            return [x for x in body(t) if not re.search(NAMED, x)]
        self.assertEqual(same(RUN), same(T241), "the runner departs from T241's outside the named lines")
        self.assertEqual(len(body(RUN)), len(body(T241))); self.assertEqual(len(body(RUN)) - len(same(RUN)), 6)   # six lines differ, one for one
        head = lambda t: [x for x in t[:t.index("export TIER_DIR=")].split("\n") if not x.startswith("#") and "t241" not in x and "t253" not in x]  # noqa: E731
        self.assertEqual(head(RUN), head(T241))
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, "scripts", "t253_rate_variant_llama31.sh")]).returncode, 0)
        self.assertNotIn("T253", T241); self.assertNotIn("t253", T241)
        self.assertIn("LOG=logs/t253_rate_variant_${SUFFIX}${PHASE}_chain.log; LOCK=logs/.t253_rate_variant_${SUFFIX}${PHASE}.lock", RUN)
        self.assertIn("# PRE-REGISTERED in docs/notes/t253_rate_variant_2026-11-15.md.", RUN)

    def test_the_seven_arms_in_order_as_t242_listed_them(self):
        line = line_of(RUN, 'LIST="').split("   #")[0]
        self.assertEqual(re.findall(r"\|1000\|([A-Z])", line), list("NAEXQJS"))
        self.assertEqual(re.findall(r"\$\{LMP\}\$\{P\}([a-z])_s16b4\|4\|stoch_a_w16\|\$\{WL\}\|1000\|", line), list("naexqjs"))
        self.assertEqual(line, line_of(T242, 'LIST="').split("   #")[0])
        for k in "NAEXQJS":
            self.assertIn(f'{k}) E="$ENV_{k}";;', RUN)
        self.assertEqual(V.KINDS, tuple("naexqjs")); self.assertEqual(V.LETTER, "v")
        self.assertIn("llama31) P=v; WL=hiloc4800T3L;; esac", RUN)

    def test_the_estimate_runs_on_t245s_constants_and_s_as_t242_ran_it(self):
        self.assertIn('llama31) OFF_C="RLKV_SCHED_OFFLINE_P_US=243 RLKV_SCHED_OFFLINE_RS_MBPS=2198";;', RUN)
        self.assertEqual(line_of(RUN, 'case "$PHASE" in llama3) OFF_C='), line_of(T242, 'case "$PHASE" in llama3) OFF_C='))
        self.assertEqual(line_of(RUN, 'case "$PHASE" in llama3) OFF_C=').replace("P_US=243 RLKV_SCHED_OFFLINE_RS_MBPS=2198", "P_US=250 RLKV_SCHED_OFFLINE_RS_MBPS=2355", 1)
                         .count("RLKV_SCHED_OFFLINE_P_US=250 RLKV_SCHED_OFFLINE_RS_MBPS=2355"), 2)                 # llama3's and (restored) llama31's: only llama31's moved
        for start in ('ENV_E="$TIMERS_ENV $MEASURE_ENV_L $RULE_ENV $FIX_ENV $OFF_ENV"', 'ENV_Q="$ENV_X $PREFETCH_ENV"; ENV_S="$ENV_Z $NOW_ENV $F2_ENV $RR_ENV"',
                      'F2_ENV="${F_ENV/RLKV_PREFETCH_PIN_FRAC=0.25/RLKV_PREFETCH_PIN_FRAC=0.5}"', 'RR_ENV="RLKV_PREFETCH_RATE_RULE=1 RLKV_PREFETCH_READ_BATCH=4"',
                      'NOW_ENV="RLKV_SCHED_RATE_NOW=1 RLKV_SCHED_PROBE_BUDGET_MS=150"', 'ENV_J="$ENV_Z $G2_ENV $DRIVE_ENV $NOW_ENV"', 'OFF_ENV="RLKV_SCHED_OFFLINE=1 $OFF_C '):
            self.assertEqual(line_of(RUN, start), line_of(T242, start), start)

    def test_the_preflight_and_the_per_arm_checks_of_e_and_s_are_kept(self):
        for start in ("OFF_BANNER=$(env $RULE_ENV $OFF_ENV", 'say "  T220: offline-estimate banner under its env', "S_ON=$(env $RULE_ENV $NOW_ENV $F2_ENV $RR_ENV", "S_BAD=$(env $RULE_ENV $NOW_ENV $F2_ENV $RR_ENV",
                      '[ "${S_ON:-0}" -ge 1 ] && [ "${S_BAD:-0}" = 0 ] && [ "${Q_ON:-0}" -ge 1 ]', "    *e_s16b4) say ", "    *x_s16b4|*j_s16b4|*k_s16b4|*r_s16b4|*q_s16b4|*s_s16b4) say "):
            self.assertEqual(line_of(RUN, start), line_of(T242, start), start)
        self.assertIn("offline=$(wstat sched_offline_decisions \"$SL\") (MUST equal decisions)", line_of(RUN, "    *e_s16b4) say "))
        self.assertIn("rate-rule banner=$(grep -c 'PREFETCH RATE RULE ACTIVE' \"$SL\" 2>/dev/null)", line_of(RUN, "    *x_s16b4|*j_s16b4|"))

    def test_the_writer_is_t241s_unchanged(self):
        for start in ("COTENANT_PH=250; COTENANT_MAX_GB=430; COTENANT_FOOT_GB=100", "COTENANT_RATE=max; COTENANT_MODE=fixed ",
                      '[ "$COTENANT_RATE" = max ] && [ "$COTENANT_MAX_GB" = 430 ] && [ "$COTENANT_MODE" = fixed ] ||', "  bash tools/cotenant_phases.sh ",
                      "  local CT_FULL; CT_FULL=$(awk -v cap=", '  if [ "${CT_ON:-0}" -ne 2 ] || [ "${CT_FULL:-0}" -ne 2 ]; then'):
            self.assertEqual(line_of(RUN, start), line_of(T241, start), start)
        self.assertNotIn("CLOCK_ON", RUN); self.assertNotIn("COTENANT_MODE=clock", RUN); self.assertNotIn("WINDOW END", RUN)
        self.assertIn('$COTENANT_PH $COTENANT_MAX_GB $COTENANT_RATE $COTENANT_MODE &', RUN)
        self.assertEqual((V.TH.CAP_GB, V.TH.CAP_TOL), (430, 0.02))
        r = subprocess.run(["bash", os.path.join(REPO, "scripts", "t253_rate_variant_llama31.sh"), "mistral", "zz", "forward"], capture_output=True, text=True)
        self.assertEqual(r.returncode, 2); self.assertIn("phase must be", r.stdout)


class TheLauncher(unittest.TestCase):
    def test_it_waits_for_a_new_t247_marker(self):
        self.assertIn("PRED=T247; PREDLOG=logs/t247_launch.log; N0=$(grep -cE", LAUNCH); self.assertIn('-gt "${N0:-0}" ]; do sleep 60; done', LAUNCH)
        self.assertLess(LAUNCH.index('-gt "${N0:-0}" ]; do sleep 60; done'), LAUNCH.index("while [ -f logs/T253_HOLD ]; do"))
        self.assertLess(LAUNCH.index("while [ -f logs/T253_HOLD ]; do"), LAUNCH.index("tools/chain_gate.sh"))
        self.assertEqual(LAUNCH.count("RUNNER=scripts/t253_rate_variant_llama31.sh"), 2); self.assertIn("=== T253 FINISHED", LAUNCH)
        self.assertRegex(LAUNCH, r'(?m)^stop\(\) \{ say "ABORT: \$1"; echo "=== T253 NOT RUN: \$1 ===" >> "\$LOG"; ')
        self.assertNotIn("T247_HOLD", LAUNCH); self.assertNotIn("T249", LAUNCH); self.assertNotIn("t249", LAUNCH)
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, "scripts", "gated_t253_launch.sh")]).returncode, 0)

    def test_no_auto_start_list_names_it(self):
        code = lambda text: "\n".join(x for x in text.split("\n") if not x.lstrip().startswith("#"))  # noqa: E731
        self.assertNotIn("t253", _read("tools", "launcher_watchdog.sh").lower())
        for d in ("scripts", "tools"):
            for name in os.listdir(os.path.join(REPO, d)):
                if name.endswith(".sh") and name != "gated_t253_launch.sh":
                    self.assertNotIn("gated_t253_launch", code(_read(d, name)), f"{d}/{name} starts the held launcher")

    def test_it_holds_unless_the_go_file_exists(self):
        self.assertIn("[ -f logs/T253_GO ] || touch logs/T253_HOLD", LAUNCH)
        self.assertIn('  [ -f logs/T253_HOLD ] && { say "logs/T253_HOLD appeared before $PHASE $SFX -- stopping the chain here"; break; }', LAUNCH)
        block = LAUNCH[LAUNCH.index("HELD=0\nwhile [ -f logs/T253_HOLD ]; do"):LAUNCH.index('[ "$HELD" = 1 ] && say "hold released"')]
        self.assertEqual(block.count("sleep 60"), 1)
        script = "say() { :; }\n" + block.replace("sleep 60", "exit 7")          # a launcher that would wait exits 7 here instead
        for files, rc, left in ((("T253_HOLD",), 7, ["T253_HOLD"]), (("T253_HOLD", "T253_GO"), 0, ["T253_GO"]), ((), 0, []), (("T253_GO",), 0, ["T253_GO"])):
            d = tempfile.mkdtemp(); self.addCleanup(shutil.rmtree, d); os.makedirs(os.path.join(d, "logs"))
            for f in files:
                open(os.path.join(d, "logs", f), "w").close()
            self.assertEqual(subprocess.run(["bash", "-c", script], cwd=d).returncode, rc, files)
            self.assertEqual(sorted(os.listdir(os.path.join(d, "logs"))), left, files)

    def test_three_unused_sessions_and_the_first_look(self):
        self.assertEqual(LAUNCH.count("${RLKV_T253_SESSIONS:-" + SESS + "}"), 2)
        self.assertEqual(V.SESSIONS, tuple(f"lm_{s}" for s in SFX))
        self.assertIn("for K in n a e x q j s; do echo " + " ".join(f"lm_{s}v${{K}}_s16b4" for s in SFX), LAUNCH)
        self.assertIn('tools/t253_analysis.py --first-look "lm_$SFX" >> "$LOG" 2>&1; FL=$?', LAUNCH); self.assertIn('[ "$FL" = 3 ] && { say "FIRST LOOK after $SFX', LAUNCH)
        self.assertLess(LAUNCH.index('bash "$RUNNER" "$PHASE" "$SFX" "$ORDER"'), LAUNCH.index('--first-look "lm_$SFX"'))
        pat = "|".join([f"lm_{s}v" for s in SFX] + [f"llama31 {s} " for s in SFX])
        for other in os.listdir(os.path.join(REPO, "scripts")):
            if other.startswith("gated_") and other != "gated_t253_launch.sh":
                self.assertNotRegex(_read("scripts", other), pat, f"{other} reserves a session name")
        if not os.path.exists(os.path.join(REPO, "logs", "t253_launch.log")):
            for s in SFX:
                for k in "naexqjs":
                    self.assertFalse(os.path.exists(os.path.join(REPO, "results", "prefetch_ceiling", f"lm_{s}v{k}_s16b4.json")), "the session name is taken")


EST = "RLKV: SCHED RULE ACTIVE\nRLKV: SCHED OFFLINE ESTIMATE ACTIVE\nstats sched_decisions=60 sched_offline_decisions=60\n"
RATE = RULE + "RLKV: PREFETCH AT ARRIVAL ACTIVE\nRLKV: PREFETCH LEVERS ACTIVE\nRLKV: PREFETCH RATE RULE ACTIVE window_s=20 stale_s=60 min_reads=2 batch=4\nstats pf_pinned_bytes=2147483648 pf_promote_bytes=80000000000\n"
J = (14.1, 16.8, 12.4, 16.8)
BASE = {"n": (18.5, 18.5, 18.5, 18.5), "a": (14.7, 30.0, 12.0, 30.0), "e": (14.7, 29.0, 12.0, 29.0), "x": (14.6, 17.0, 13.5, 17.0), "q": (14.1, 19.0, 12.4, 19.0), "j": J, "s": J}
T1 = {"n": "10:10:00", "a": "10:12:00", "e": "10:12:00", "x": "10:10:00", "q": "10:12:30", "j": "10:10:30", "s": "10:10:40"}
up = lambda v, by: tuple(x + by for x in v)  # noqa: E731


class TheReading(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(); self.addCleanup(shutil.rmtree, self.root)
        os.makedirs(os.path.join(self.root, "results", "prefetch_ceiling")); os.makedirs(os.path.join(self.root, "logs"))

    def _session(self, prefix, vals=BASE, kinds="naexqjs", rate=RATE):
        for k in kinds:
            arm = f"{prefix}v{k}_s16b4"; ph = vals[k]
            res = [{"index": i, "ttft": ph[min(i // 250, 3)] + 0.2 * ((i // 25) % 2), "error": None} for i in range(1000)]
            json.dump({"summary": {"duration_s": 1300.0}, "results": res}, open(os.path.join(self.root, "results", "prefetch_ceiling", f"{arm}.json"), "w"))
            secs = (int(T1[k][3:5]) - 5) * 60 + int(T1[k][6:8])
            open(os.path.join(self.root, "logs", f"cotenant_{arm}.log"), "w").write(LOG.format(t1=T1[k], gb2=430000000000).replace("after 450 s", f"after {secs} s"))
            text = EST if k == "e" else (rate + decisions(3)) if k == "s" else SERVE[k] + ("" if k in "na" else decisions(3)) + (preloads(45.0) if k == "q" else "")
            open(os.path.join(self.root, "logs", f"serve_lmcache_{arm}.log"), "w").write(text)

    def _read(self, prefixes=V.SESSIONS):
        ss = {p: V.session(p, self.root) for p in prefixes}
        return V.reading({p: s for p, s in ss.items() if s}, want=tuple(prefixes))

    def _all(self, **change):
        for p in V.SESSIONS:
            self._session(p, vals=dict(BASE, **change))
        return self._read()

    def test_seven_arms_are_read_with_their_checks_and_the_borrowed_readers_are_restored(self):
        self._session("lm_f4"); s = V.session("lm_f4", self.root)
        self.assertEqual(sorted(s), sorted("naexqjs")); self.assertEqual(s["s"]["arm"], "lm_f4vs_s16b4"); self.assertEqual(s["e"]["arm"], "lm_f4ve_s16b4")
        self.assertFalse(any(s[k]["bad"] for k in s), {k: s[k]["bad"] for k in s})
        self.assertEqual(s["s"]["writer"]["secs"], [340, 460]); self.assertAlmostEqual(s["s"]["promote_gb"], 80.0)
        self._read()
        self.assertEqual((V.TM.LETTER, V.TM.TQ.LETTER, V.TH.A.LETTER), ("m", "w", "v"))
        self.assertEqual(V.TH.REPL_PAIRS, (("j", "q"), ("j", "x"), ("q", "x"), ("x", "n"), ("x", "a"))); self.assertEqual(V.TH.PINNED, {"q": 2 << 30, "j": 2 << 30})
        self.assertEqual(V.session("lm_zz_no_such_session", self.root), {})

    def test_level_when_s_and_j_do_not_differ(self):
        r = self._all()
        self.assertEqual((r["R1"], r["R2"], r["R3"], r["G2"], r["outcome"]), ("HOLDS", "HOLDS", "LEVEL", "HOLDS", "RATE VARIANT LEVEL"))
        self.assertEqual(sorted(r["diffs"]), sorted(x + y for x, y in V.PAIRS)); self.assertEqual(len(V.PAIRS), 9)
        self.assertAlmostEqual(r["diffs"]["sx"]["pool"][0], -0.5, places=6); self.assertAlmostEqual(r["diffs"]["sq"]["pool"][0], -1.1, places=6)
        per = r["diffs"]["sx"]["per"]; self.assertEqual(sorted(per), sorted(V.SESSIONS))
        self.assertAlmostEqual(r["diffs"]["sx"]["pool"][1], sum(v[1] ** 2 for v in per.values()) ** 0.5 / 3, places=9)      # each session one weight
        self.assertEqual(r["writer_secs"]["lm_u4"], {"q": 450 + 460, "j": 330 + 460, "s": 340 + 460}); self.assertEqual(r["not_read"], [])

    def test_leads_and_behind(self):
        r = self._all(s=up(J, -0.5))
        self.assertEqual((r["R3"], r["outcome"]), ("LEADS", "RATE VARIANT LEADS"))
        r = self._all(s=up(J, +0.3))
        self.assertEqual((r["R1"], r["R3"], r["outcome"]), ("HOLDS", "BEHIND", "KEEP THE DRIVE GATE"))

    def test_keep_the_drive_gate_when_s_is_not_ahead_of_decision_1_in_a_session(self):
        self._session("lm_f4"); self._session("lm_u4", vals=dict(BASE, x=(13.0, 16.0, 12.0, 16.0))); self._session("lm_v4")
        r = self._read()
        self.assertGreater(r["diffs"]["sx"]["per"]["lm_u4"][0], 0)
        self.assertEqual((r["R1"], r["R3"], r["outcome"]), ("FAILS", "LEVEL", "KEEP THE DRIVE GATE"))

    def test_inconclusive_when_only_the_plain_preload_bar_fails(self):
        r = self._all(q=J)
        self.assertEqual((r["R1"], r["R2"], r["R3"], r["outcome"]), ("HOLDS", "FAILS", "LEVEL", "INCONCLUSIVE"))

    def test_goal_2_is_reported_beside_the_outcome(self):
        r = self._all(e=BASE["x"])
        self.assertEqual((r["G2"], r["outcome"]), ("FAILS", "RATE VARIANT LEVEL"))

    def test_running_until_three_sessions_are_read(self):
        self._session("lm_f4"); self._session("lm_u4")
        r = self._read(); self.assertEqual(r["outcome"], "RUNNING"); self.assertIsNone(r["R1"]); self.assertIsNone(r["R3"])
        self.assertEqual(self._read(("lm_f4", "lm_u4"))["outcome"], "RUNNING")                      # two sessions named: still not the registered three
        self.assertEqual(self._read(("lm_f4",))["outcome"], "RUNNING")                               # the runner's own call, one session
        self._session("lm_v4", kinds="naexqj")
        self.assertEqual(self._read()["outcome"], "RUNNING")

    def test_an_arm_that_fails_a_check_is_not_read(self):
        self._session("lm_f4"); self._session("lm_u4")
        self._session("lm_v4", rate=RATE + "RLKV: PREFETCH DRIVE GATE ACTIVE limit_ms=500\n")
        r = self._read()
        self.assertEqual(r["outcome"], "RUNNING"); self.assertNotIn("lm_v4", r["diffs"]["sx"]["per"]); self.assertIn("lm_v4", r["diffs"]["jx"]["per"])
        self.assertEqual(r["not_read"], ["lm_v4vs_s16b4: PREFETCH DRIVE GATE ACTIVE present"])
        self._session("lm_v4", rate=RATE.replace("pf_pinned_bytes=2147483648", "pf_pinned_bytes=1073741824"))
        self.assertIn("pinned 1073741824.0 bytes, registered 2147483648", self._read()["not_read"][0])
        self._session("lm_v4", rate=RATE.replace("RLKV: PREFETCH RATE RULE ACTIVE", "RLKV: PREFETCH RATE RULE INERT"))
        self.assertIn("PREFETCH RATE RULE ACTIVE missing", self._read()["not_read"][0])
        lines = []; V.report(V.SESSIONS, self.root, out=lines.append)
        self.assertIn("OUTCOME: RUNNING", lines); self.assertTrue(any(x.startswith("NOT READ") for x in lines)); self.assertTrue(any("(NOT READ)" in x for x in lines))

    def test_the_first_look_stops_only_when_s_is_behind_decision_1_beyond_the_noise(self):
        self._session("lm_f4"); self.assertFalse(V.first_look(V.session("lm_f4", self.root)))
        self._session("lm_f4", vals=dict(BASE, s=up(BASE["x"], +1.0))); self.assertTrue(V.first_look(V.session("lm_f4", self.root)))
        self._session("lm_f4", vals=dict(BASE, s=up(BASE["x"], +1.0)), rate=RATE + "RLKV: PREFETCH OUTCOME GATE ACTIVE\n")
        self.assertFalse(V.first_look(V.session("lm_f4", self.root)))                                # an arm that is not read stops nothing
        self.assertFalse(V.first_look({}))

    def test_no_sessions_banked_reads_running(self):
        lines = []; r = V.report(("lm_zz_none_1", "lm_zz_none_2", "lm_zz_none_3"), self.root, out=lines.append)
        self.assertEqual(r["outcome"], "RUNNING"); self.assertEqual(lines[-1], "OUTCOME: RUNNING")
        self.assertTrue(lines[0].startswith("T253 -- RV")); self.assertTrue(any("R3: not readable yet" == x for x in lines))
        ap = subprocess.run([sys.executable, os.path.join(REPO, "tools", "t253_analysis.py"), "--futility", "lm_zz_no_such_session"], capture_output=True, text=True)
        self.assertEqual(ap.returncode, 0); self.assertIn("CONTINUE", ap.stdout)


class TheRegistrationAndTheQueue(unittest.TestCase):
    def test_the_registration_is_in_the_docstring_and_the_note(self):
        note = _read("docs", "notes", "t253_rate_variant_2026-11-15.md")
        for w in ("R1 ", "R2 ", "R3 ", "G2 ", "RATE VARIANT LEADS", "RATE VARIANT LEVEL", "KEEP THE DRIVE GATE", "INCONCLUSIVE", "RUNNING", "NOT READ", "LEADS", "LEVEL", "BEHIND",
                  "R1 about 85 %", "R2 about 70 %", "LEADS about 35 %", "LEVEL about 50 %", "BEHIND about 15 %"):
            self.assertIn(w, V.__doc__); self.assertIn(w.strip(), note)
        for w in ("registered 11-15 before any of its arms", "HELD", "176 %", "18 TB", "6.0 TB", "ONE session first", "Qwen3-8B", "What is not blind", "Risks named before the run",
                  "-1.45 +- 0.33", "-1.03 +- 0.62", "-0.84 +- 0.27", "-0.41 +- 0.64", "306 -> 266 -> 223", "309-313", "78-85 MB/s", "f4 (forward), u4 (reverse), v4 (forward)"):
            self.assertIn(w, note)
        res = _read("results", "notes", "t242_result_2026-11-15.md")
        for w in ("-1.45 +- 0.33", "-1.03 +- 0.62", "-0.84 +- 0.27", "-0.41 +- 0.64", "306 -> 266 -> 223", "309-313", "78-85 MB/s"):
            self.assertIn(w, res)                                                                     # the case is quoted from the result note

    def test_t252s_registration_is_on_the_tree(self):
        note = _read("docs", "notes", "t252_bg_probe_2026-11-15.md")
        self.assertNotIn("DRAFT", note); self.assertNotIn("not queued", note)
        for w in ("REGISTERED 11-15, before any arm", "t252_bg_probe", "1,944 tests OK, 6 skipped", "HELD for the user's word", "176 % wear", "RLKV_SCHED_PROBE_BG=1",
                  "Session A, open loop at 0.50 requests/s", "Session B, closed loop", "P1 ", "P2 ", "P3 ", "P4 ", "P5 ", "FIXED IN THE OPEN LOOP ONLY", "NOT THE PROBE", "REFUTED FOR DECISION 2",
                  "SCHED BG PROBE ACTIVE", "Risks named before the run"):
            self.assertIn(w, note)

    def test_the_queue_carries_both_rows(self):
        tasks = json.loads(_read("data", "task_queue.json"))["tasks"]; row = {t["id"]: t for t in tasks}
        a, b = row["T253"], row["T252"]
        for t in (a, b):
            self.assertLessEqual(len(t["status"]), 60, t["id"]); self.assertEqual(t["claims"], ["C10"]); self.assertEqual(t["priority"], "P1")
        self.assertTrue(a["title"].startswith("RV: THE RATE VARIANT OF DECISION 2 BESIDE THE HEAVY WRITER, LLAMA-3.1-8B -- "))
        self.assertTrue(b["title"].startswith("BP: DECISION 1'S TEST READ OFF THE REQUEST PATH, LLAMA-3.1-8B -- "))
        self.assertIn("docs/notes/t253_rate_variant_2026-11-15.md", a["notes"]); self.assertIn("no serving-path change", a["notes"])
        self.assertIn("docs/notes/t252_bg_probe_2026-11-15.md", b["notes"])
        self.assertTrue(a["runner"].startswith("scripts/gated_t253_launch.sh (by hand; after a NEW T247 marker; logs/T253_HOLD unless logs/T253_GO)"))
        for w in ("RATE VARIANT LEADS", "RATE VARIANT LEVEL"):
            self.assertIn(w, a["passes_if"])
        for w in ("KEEP THE DRIVE GATE", "INCONCLUSIVE"):
            self.assertIn(w, a["fails_if"])
        self.assertEqual((a["machine_hours"], b["machine_hours"]), ("18.0", "8.5"))
        if "order" in a and "order" in b and "order" in row["T250"]:         # while they are open: both before the full sweep
            self.assertLess(a["order"], row["T250"]["order"])                # (11-16, the user: "queue step 10 after step 8" -- BP may now run before RV)
            self.assertLess(b["order"], row["T250"]["order"])


if __name__ == "__main__":
    unittest.main()
