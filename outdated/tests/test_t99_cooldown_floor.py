"""T99 (2026-10-09): the cool-down floor -- its runner, its launcher and its reader.

Pinned, and why:
  * the runner's machinery is T150's VERBATIM except the task's name and ONE line: the cool-down call takes its cap from COOLCAP
    (the treatment is the cap, nothing else may differ between the two arms);
  * two arms per session, the same rule arm at the busy load, caps 1200 s and 3600 s, the order reversed on alternate sessions;
    the CPU tier is 16 GB per rank (the arm of record, T118 / T146), not T150's 24;
  * the launcher waits on T150's FINISHED marker, merges t99 there, refuses a merged runner without the cap, runs the task's
    tests on the merged tree before the gate, and runs q1 forward then q2 reverse;
  * the reader's verdict is the registration's: |long - standard| < 100 ms in every valid session (two at least) is CONFIRMS
    (the WARN immaterial); the same sign past 100 ms in every session is MATERIAL with the stated correction; else INCONCLUSIVE;
    the start temperature is read from the START line's nvme field cool_down.sh reads, the cap from the cell line.
"""
import os
import re
import subprocess
import sys
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
import t99_analysis as A  # noqa: E402

R, L, R150 = "scripts/t99_cooldown_floor.sh", "scripts/gated_t99_launch.sh", "scripts/t150_prefetch_pilot.sh"
NOTE = "docs/notes/t99_cooldown_floor_2026-10-09.md"


def read(rel):
    p = os.path.join(REPO, rel)
    if os.path.exists(p):
        with open(p) as fh:
            return fh.read()
    r = subprocess.run(["git", "show", f"t150:{rel}"], capture_output=True, text=True, cwd=REPO)   # before T150 merges
    assert r.returncode == 0, rel
    return r.stdout


def mach(text):
    a = text.index('Q=0\nsay "waiting for 5 quiet minutes (no engine)"\n')
    return text[a:text.index("\nphase_$PHASE\n", a)]


class TheRunner(unittest.TestCase):
    def test_the_machinery_is_t150s_verbatim_except_the_task_name_and_the_cap_line(self):
        ours = mach(read(R)).replace("rlkv-t99-", "rlkv-t150-")
        ours = ours.replace('  tools/cool_down.sh auto "${COOLCAP:-1200}" "$LOG"          # T99: the cap is the treatment (1200 s standard, 3600 s long)\n',
                            '  tools/cool_down.sh auto 1200 "$LOG"\n')
        self.assertEqual(ours, mach(read(R150)))
        self.assertIn('tools/cool_down.sh auto "${COOLCAP:-1200}" "$LOG"', mach(read(R)))

    def test_two_arms_one_rule_env_two_caps_and_the_tier_of_record(self):
        t = read(R)
        self.assertIn("LM_CPU_GB=16; LM_REQS=1000; LM_MEM_MAX=120G; LM_PORT=8056; SERVE_CMD=serve", t)
        self.assertIn('LIST="${LMP}lz_s8b4|4|stoch_a|hiloc4800L|1000|1200 ${LMP}lzl_s8b4|4|stoch_a|hiloc4800L|1000|3600"', t)
        self.assertIn('ENV_Z="$TIMERS_ENV $MEASURE_ENV_L $RULE_ENV"', t)
        self.assertIn("run_cell() { MNS=$2; SCHED=$3; WORKLOAD=$PWD/data/workload/$4/requests.jsonl; LM_REQS=$6; COOLCAP=$7", t)
        self.assertIn('say "cell $1: B=$2 load=$3 workload=$4 requests=$6 cool-down cap=$7 s"', t)
        self.assertIn("[ \"$ORDER\" = reverse ] && LIST=$(echo $LIST | tr ' ' '\\n' | tac | tr '\\n' ' ')", t)
        self.assertIn('case "$PHASE" in llama) ;; *)', t)
        self.assertNotIn("PREFETCH", t); self.assertNotIn("MINRET_ENV", t)
        self.assertIn('tools/t99_analysis.py "$LMP"', t); self.assertIn('echo "=== T99 COMPLETE $PHASE $SUFFIX ($ARMS) ===" >> $LOG', t)

    def test_the_scripts_parse(self):
        for rel in (R, L):
            r = subprocess.run(["bash", "-n", os.path.join(REPO, rel)], capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stderr)


class TheLauncher(unittest.TestCase):
    def test_it_waits_on_t150_merges_t99_and_runs_two_sessions(self):
        t = read(L)
        self.assertIn('until grep -q "=== T150 FINISHED" logs/t150_launch.log 2>/dev/null; do', t)
        self.assertIn("BRANCH=t99\n", t); self.assertIn("RUNNER=scripts/t99_cooldown_floor.sh", t)
        self.assertIn('for SESSION in "q1 forward" "q2 reverse"; do', t)
        self.assertIn('bash "$RUNNER" llama "$SFX" "$ORDER"; RC=$?', t)
        self.assertIn("grep -q 'COOLCAP' scripts/t99_cooldown_floor.sh || stop", t)
        self.assertIn("tests.test_t99_cooldown_floor", t); self.assertIn("tools/t99_analysis.py lm_q1 lm_q2", t); self.assertIn("=== T99 FINISHED", t)
        self.assertLess(t.index("# THE MERGE"), t.index("tools/chain_gate.sh"))
        self.assertEqual(t.count("logs/T99_HOLD"), 4); self.assertNotIn("T150_HOLD", t)


class TheReader(unittest.TestCase):
    def test_the_verdict_is_the_registrations(self):
        self.assertTrue(A.verdict([-40.0, 60.0]).startswith("CONFIRMS"))
        self.assertTrue(A.verdict([-250.0, -180.0]).startswith("MATERIAL")); self.assertIn("-215 ms", A.verdict([-250.0, -180.0]))
        self.assertTrue(A.verdict([150.0, 120.0]).startswith("MATERIAL"))
        self.assertEqual(A.verdict([-250.0, 40.0]), "INCONCLUSIVE"); self.assertEqual(A.verdict([-250.0, 180.0]), "INCONCLUSIVE")
        self.assertTrue(A.verdict([-40.0]).startswith("PENDING"))
        self.assertEqual((A.BAND_MS, A.MIN_SESSIONS, A.CAPS, A.P_BAND), (100.0, 2, {"lz_s8b4": 1200, "lzl_s8b4": 3600}, (100, 1000)))

    def test_the_start_temperature_and_the_cap_are_read_from_the_chain_log(self):
        text = ("13:35:23 cell lm_q1lz_s8b4: B=4 load=stoch_a workload=hiloc4800L requests=1000 cool-down cap=1200 s\n"
                "13:35:23 === lm_q1lz_s8b4 START (lmcache 0.5.4, disk=1, tier=/mnt/tier/lmcache_disk nvme=1791524122,40,88,47,51 thermal_before: t1=406 t2=0) ===\n"
                "15:40:00 cell lm_q1lzl_s8b4: B=4 load=stoch_a workload=hiloc4800L requests=1000 cool-down cap=3600 s\n"
                "16:41:00 === lm_q1lzl_s8b4 START (lmcache 0.5.4, disk=1, tier=/mnt/tier/lmcache_disk nvme=1791535000,40,88,45,46 thermal_before: t1=406 t2=0) ===\n"
                "16:50:00 === lm_q1lzl_s8b4 START (lmcache 0.5.4, disk=1, tier=/mnt/tier/lmcache_disk nvme=1791535600,40,88,45,45 thermal_before: t1=406 t2=0) ===\n")
        self.assertEqual(A.starts(text), {"lm_q1lz_s8b4": 51, "lm_q1lzl_s8b4": 45}, "the last START of an arm wins (a retry)")
        self.assertEqual(A.caps(text), {"lm_q1lz_s8b4": 1200, "lm_q1lzl_s8b4": 3600})

    def test_the_registration_is_printed_and_names_the_note(self):
        self.assertIn("2026-10-09", A.REGISTRATION); self.assertIn(NOTE, A.REGISTRATION); self.assertIn("CONFIRMS", A.REGISTRATION); self.assertIn("MATERIAL", A.REGISTRATION)
        note = read(NOTE)
        for s in ("scripts/t99_cooldown_floor.sh", "tools/t99_analysis.py", "tests/test_t99_cooldown_floor.py", "scripts/gated_t99_launch.sh",
                  "**Passes if.**", "**Material if**", "=== T150 FINISHED", "3,600 s", "16 GB per rank"):
            self.assertIn(s, note)


if __name__ == "__main__":
    unittest.main()
