"""T290 (2026-12-23): the sweep over the number of clients -- experiments/client_count_sweep/run_client_count_sweep.sh, its launcher,
the two new schedules (data/sched/stoch_a_w4.json, stoch_a_w8.json) and the registration.

Pinned: the runner is its donor (the T276 runner) but for the named changes; the level is the fourth word and sets the schedule,
the arm tag and the declared offered load; five arms a level in the order s x e a n, each with its registered environment; the
T500's constants and the reading job are refused if changed; the launcher holds on T290_GO, runs 8, 4, 32 and passes the level;
the schedules follow the 16- and 32-client ones' rule (same seed, segments, pauses, order; only the clients differ). Nothing here
reads a file a run creates, and no test names a session of the sweep as free (the fixtures use lm_zx)."""
import json
import os
import re
import subprocess
import tempfile
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
def read(*p, mode="r"):
    with open(os.path.join(REPO, *p), mode) as fh:
        return fh.read()


D = os.path.join(REPO, "experiments", "client_count_sweep")
RUNNER_PATH = os.path.join(D, "run_client_count_sweep.sh")
RUN = read("experiments", "client_count_sweep", "run_client_count_sweep.sh")
LAUNCH = read("experiments", "client_count_sweep", "launch_client_count_sweep.sh")
DONOR = read("experiments", "cpu_tier_rate_live", "run_cpu_tier_rate_live.sh")
LDONOR = read("experiments", "cpu_tier_rate_live", "launch_cpu_tier_rate_live.sh")
NOTE = read("docs", "notes", "client_count_sweep_2026-12-23.md")
SCHED = os.path.join(REPO, "data", "sched")


def code(text):
    return [l for l in text.splitlines() if l.strip() and not l.lstrip().startswith("#")]


def sched(tag):
    with open(os.path.join(SCHED, f"stoch_a{tag}.json")) as fh:
        return json.load(fh)


class TheRunnerIsItsDonorButForTheNamedChanges(unittest.TestCase):
    def test_both_parse(self):
        for f in ("run_client_count_sweep.sh", "launch_client_count_sweep.sh"):
            self.assertEqual(subprocess.run(["bash", "-n", os.path.join(D, f)]).returncode, 0, f)
            self.assertTrue(os.access(os.path.join(D, f), os.X_OK), f)

    def test_every_other_donor_line_is_kept(self):
        mine = set(code(RUN))
        missing = [l for l in code(DONOR) if l not in mine]
        changed = ("PHASE=${1:?llama31}; SUFFIX=", "case \"$PHASE\" in llama31) ;;", "LOG=logs/t276_cpu_live_", "mkdir \"$LOCK\"",
                   "for S in stoch_a stoch_a_w16 stoch_a_w32; do", "case \"$PHASE\" in llama31) OFF_C=", "say \"T276 the CPU tier's rate measured live",
                   "say \"OTHER USER'S WORK", "touch logs/T276_HOLD", "case \"${RLKV_T276_ARMS:-s u}\" in", "for K in S U W; do",
                   "case $K in N) E=\"$ENV_N\";; X) E=\"$ENV_X\";;", "case $K in N) WANT=\"0 0\";; X|Q|S|U|W) WANT=\"1 1\";; esac",
                   "say \"  T276: arm $K -- cpu-live banner", "say \"T260/T261/T267/T276 preflight PASSED", "LIST=",
                   "[ \"$T276_ARMS\" = \"s w\" ] && LIST=", "[ -f logs/T276_HOLD ]", "*e_s16b4)", "*x_s16b4|*j_s16b4|", "*vn_s16b4)", "*va_s16b4)",
                   "for ARM in $ARMS; do SL=logs/serve_lmcache_${ARM}.log   # T276-3", "say \"  T276 $ARM: cpu-live banner=",
                   "tools/analysis/analyze_cpu_tier_rate_live.py", "echo \"=== T276 COMPLETE",
                   # 12-30: a refused start sets the hold and the alert, and the cell loop records that it stopped (as T292-5;
                   # tests/test_refused_start_stops_the_two_older_launchers.py)
                   "say \"PREFLIGHT FAILED for $ARM\"", "say \"$1 ABORTING: could not free the GPUs\"", "ARMS=\"\"",
                   "[ -f logs/DRIVE_HOLD ] && { say")
        unexplained = [l for l in missing if not any(c in l for c in changed)]
        self.assertEqual(unexplained, [], "lines of the donor changed without being named here")
        self.assertLessEqual(len(missing), 30, "the runner is a copy with named changes, not a rewrite")

    def test_the_header_names_each_change(self):
        for k in range(1, 7):
            self.assertIn(f"(T290-{k})", RUN.split("\nPHASE=${1:?llama31}")[0], f"the header does not name change T290-{k}")
            self.assertIn(f"T290-{k}", RUN.split("\nPHASE=${1:?llama31}")[1], f"change T290-{k} is not marked where it is made")


class TheLevel(unittest.TestCase):
    def test_the_fourth_word_is_the_level_and_only_four_values_pass(self):
        self.assertIn("LEVEL=${4:?level: 4, 8, 16 or 32 clients at most}", RUN)
        self.assertIn('case "$LEVEL" in 4|8|16|32) ;; *) echo "level must be 4, 8, 16 or 32', RUN)
        for bad in ("2", "12", "64", ""):
            r = subprocess.run(["bash", RUNNER_PATH, "llama31", "zx1", "forward", bad], capture_output=True, text=True, cwd=tempfile.mkdtemp(), timeout=30)
            self.assertNotEqual(r.returncode, 0, bad)
            self.assertFalse(os.path.exists(os.path.join(REPO, "logs", ".t290_client_sweep_zx1llama31.lock")), "a refused level took the lock")

    def test_the_level_sets_the_schedule_the_tag_and_the_declared_load(self):
        self.assertIn('TAG="s${LEVEL}b4"; SW="stoch_a_w${LEVEL}"', RUN)
        self.assertIn('for S in stoch_a stoch_a_w16 stoch_a_w32 "stoch_a_w$LEVEL"; do', RUN)
        self.assertIn('echo "peak=$LEVEL slots=$MNS sched=$SCHED" > "logs/.offered_load_${ARM}"', RUN)
        lines = RUN.splitlines()
        decl = next(i for i, l in enumerate(lines) if "logs/.offered_load_${ARM}\"" in l and l.lstrip().startswith("echo"))
        serve = next(i for i, l in enumerate(lines) if i > decl and "systemd-run" in l)
        self.assertLess(decl, serve, "the load is declared before the engine starts")

    def test_five_arms_per_level_in_the_registered_order(self):
        m = re.search(r'^LIST="([^"]+)"', RUN, re.M)
        cells = m.group(1).split(" ")
        self.assertEqual([c.split("|")[-1] for c in cells], ["S", "X", "E", "A", "N"])
        for level in (4, 8, 16, 32):
            names = [c.split("|")[0].replace("${LMP}${P}", "lm_zx1v").replace("${TAG}", f"s{level}b4") for c in cells]
            self.assertEqual(names, [f"lm_zx1v{k}_s{level}b4" for k in "sxean"])
        for c in cells:
            arm, b, sw, wl, n, kind = c.split("|")
            self.assertEqual((b, sw, wl, n), ("4", "${SW}", "${WL}", "2000"), c)
            self.assertTrue(arm.endswith(kind.lower() + "_${TAG}"), c)
        self.assertEqual(len(re.findall(r"^LIST=", RUN, re.M)), 1, "one arm list: the runner takes no arm selection")
        self.assertNotIn("RLKV_T276_ARMS", "\n".join(code(RUN)))


class TheArmsEnvironments(unittest.TestCase):
    def test_each_arm_is_the_latest_runs(self):
        c = "\n".join(code(RUN))
        self.assertIn('ENV_N="$TIMERS_ENV $MINRET_ENV $FIX_ENV"; ENV_A="$TIMERS_ENV $FIX_ENV"', c)                       # never load / as shipped
        self.assertIn('ENV_E="$TIMERS_ENV $MEASURE_ENV_L $RULE_ENV $FIX_ENV $OFF_ENV"', c)                              # the estimate, no probe
        self.assertIn('ENV_X="$ENV_Z $NOW_ENV"', c)
        self.assertIn('ENV_S="$ENV_Z $NOW_ENV $F2_ENV $RR_ENV"', c)
        self.assertIn('ENV_X="$ENV_X $FAST_ENV $DEVQ_ENV"; ENV_S="$ENV_S $FAST_ENV $DEVQ_ENV RLKV_PREFETCH_RR_DEVQ=1"', c)
        self.assertIn('NP_ENV="RLKV_SCHED_DEVQ_NOPROBE=1"; ENV_S="$ENV_S $NP_ENV"; ENV_X="$ENV_X $NP_ENV"', c)
        for k in "NAEXS":
            self.assertRegex(c, r'case "\$KIND" in[^\n]*\b%s\) E="\$ENV_%s"' % (k, k), k)

    def test_the_preflight_covers_the_five_arms_with_their_switches(self):
        self.assertIn("for K in N A E X S; do", RUN)
        self.assertIn('case $K in N) E="$ENV_N";; A) E="$ENV_A";; E) E="$ENV_E";; X) E="$ENV_X";; S) E="$ENV_S";; esac', RUN)
        self.assertIn('case $K in N|A) WANT="0 0";; E) WANT="1 0";; X|S) WANT="1 1";; esac', RUN)
        self.assertIn('*) [ "${CL:-0}" = 0 ] && [ "${HT:-0}" = 0 ]', RUN)                # T276's treatment on no arm

    def test_the_t500s_constants_and_the_reading_job_are_refused_if_changed(self):
        self.assertIn('llama31) OFF_C="RLKV_SCHED_OFFLINE_P_US=243 RLKV_SCHED_OFFLINE_RS_MBPS=2733"; DEVQ_RS=2733;;', RUN)
        self.assertIn('[ "$OFF_C" = "RLKV_SCHED_OFFLINE_P_US=243 RLKV_SCHED_OFFLINE_RS_MBPS=2733" ] && [ "$DEVQ_RS" = 2733 ] && [ "$DEVQ_LAT" = 5 ] || {', RUN)
        self.assertIn('[ "${RLKV_COTENANT_SSD_JOB:-reads}" = reads ] && [ "${RLKV_COTENANT_READ_THREADS:-128}" = 128 ] || {', RUN)
        self.assertIn("export RLKV_COTENANT_SSD_JOB=reads", RUN)

    def test_its_own_names_and_the_drive_hold(self):
        self.assertIn("LOG=logs/t290_client_sweep_${SUFFIX}${PHASE}_chain.log; LOCK=logs/.t290_client_sweep_${SUFFIX}${PHASE}.lock", RUN)
        self.assertIn("[ -f logs/T290_HOLD ]", RUN); self.assertNotIn("T276_HOLD", "\n".join(code(RUN)))
        self.assertIn('tools/analysis/analyze_client_count_sweep.py --session "$LMP" "$LEVEL"', RUN)
        self.assertIn("=== T290 COMPLETE $PHASE $SUFFIX up to $LEVEL clients", RUN)
        for pat in ("*e_${TAG})", "*x_${TAG}|*s_${TAG})", "*vn_${TAG})", "*va_${TAG})"):
            self.assertIn(pat, RUN)
        self.assertIn("logs/DRIVE_HOLD", RUN)


class TheLauncher(unittest.TestCase):
    def test_held_until_the_users_word(self):
        self.assertIn("[ -f logs/T290_GO ] || touch logs/T290_HOLD", LAUNCH)
        self.assertIn('[ -f logs/T290_GO ] || stop "logs/T290_GO is absent', LAUNCH)
        self.assertNotIn("T276_GO", LAUNCH)
        self.assertNotRegex(LAUNCH, r"touch logs/T290_GO|> *logs/T290_GO")

    def test_levels_in_the_registered_order_and_the_level_is_passed(self):
        self.assertIn("SESSIONS_STR=${RLKV_T290_SESSIONS:-llama31 k08 forward 8|llama31 k04 forward 4|llama31 k32 forward 32}", LAUNCH)
        self.assertIn('bash "$RUNNER" "$S_PHASE" "$SFX" "$S_ORDER" "$S_LEVEL"; RC=$?', LAUNCH)
        self.assertIn("RUNNER=experiments/client_count_sweep/run_client_count_sweep.sh", LAUNCH)
        self.assertIn("case \"$S_LEVEL\" in 4|8|16|32) ;;", LAUNCH)
        self.assertIn("for A in $(for K in $ARMS_STR; do echo lm_${SFX}v${K}_s${S_LEVEL}b4; done); do", LAUNCH)
        self.assertIn('ARMS_STR="s x e a n"', LAUNCH)

    def test_the_house_checks_are_kept(self):
        for s in ("others() {", "while others; do sleep 60; done", '[ -f logs/ARM_ALERT ]  && stop', '[ -f logs/DRIVE_HOLD ] && stop',
                  '= t500 ] || stop "/mnt/tier is not the T500', "main's tree is dirty", 'tools/guards/chain_gate.sh "$RUNNER"',
                  'grep -q "^CHAIN_SUITE_RED" logs/ARM_ALERT', "if [ -f logs/DRIVE_HOLD ]; then say", "if [ -f logs/ARM_ALERT ]; then say",
                  "for S in stoch_a stoch_a_w4 stoch_a_w8 stoch_a_w16 stoch_a_w32; do", "def few_wait_by_design(", 'grep -q "lm_k08" "$NOTE"',
                  "Co-Authored-By: Claude Fable 5.2 <noreply@anthropic.com>"):
            self.assertIn(s, LAUNCH)
        kept = [l for l in code(LDONOR) if l in set(code(LAUNCH))]
        self.assertGreaterEqual(len(kept), 30, "the launcher keeps its donor's checks line for line where no name changes")

    def test_no_process_literal_that_matches_itself(self):
        self.assertIn("V='vllm '", LAUNCH)
        self.assertIn("launch_client_count_swee[p]", LAUNCH)
        self.assertNotIn("launch_client_count_sweep.sh'", LAUNCH)

    def test_the_watchdog_does_not_know_it(self):
        with open(os.path.join(REPO, "tools", "guards", "launcher_watchdog.sh")) as fh:
            self.assertNotIn("client_count_sweep", fh.read())


class TheSchedules(unittest.TestCase):
    def test_the_same_schedule_but_for_the_clients(self):
        ref = sched("_w16")
        for tag in ("_w4", "_w8"):
            d = sched(tag)
            for k in ("seed", "n", "pauses", "pause_p", "pause_s"):
                self.assertEqual(d[k], ref[k], (tag, k))
            self.assertEqual([(s["start"], s["count"], s["regime"]) for s in d["segments"]], [(s["start"], s["count"], s["regime"]) for s in ref["segments"]], tag)
            for r in ("burst", "mid", "drain"):
                self.assertEqual({k: v for k, v in d["regimes"][r].items() if k != "workers"}, {k: v for k, v in ref["regimes"][r].items() if k != "workers"})
            self.assertTrue(all(s["workers"] == d["regimes"][s["regime"]]["workers"] for s in d["segments"]), tag)

    def test_the_clients_follow_the_rule_of_the_16_and_32_ones(self):
        """burst = the level, mid = half, drain = an eighth and at least 1 (w16: 16 / 8 / 2, w32: 32 / 16 / 4)."""
        for level in (4, 8, 16, 32):
            w = {r: v["workers"] for r, v in sched(f"_w{level}")["regimes"].items()}
            self.assertEqual(w, {"burst": level, "mid": level // 2, "drain": max(1, level // 8)}, level)

    def test_w8_is_the_base_schedule_and_the_truth_files_are_the_same(self):
        rd = lambda n: read("data", "sched", n, mode="rb")  # noqa: E731
        self.assertEqual(rd("stoch_a_w8.json"), rd("stoch_a.json"))
        for tag in ("_w4", "_w8"):
            self.assertEqual(rd(f"stoch_a{tag}_truth.json"), rd("stoch_a_w16_truth.json"), tag)

    def test_the_first_2000_requests_by_segment_kind(self):
        n = {"burst": 0, "mid": 0, "drain": 0}
        for s in sched("_w4")["segments"]:
            n[s["regime"]] += max(0, min(2000, s["start"] + s["count"]) - s["start"])
        self.assertEqual(n, {"burst": 1506, "mid": 404, "drain": 90})          # the note's section 3


class TheRegistration(unittest.TestCase):
    def test_it_names_what_the_run_needs(self):
        for s in ("registered 2026-12-23, before any arm", "lm_k08", "lm_k04", "lm_k32", "logs/T290_GO", "lm_cn1vs_s16b4", "lm_cn2vs_s16b4",
                  "**Fails if**", "2,733 MB/s", "stoch_a_w4", "8 / 4 / 1", "byte-identical to the base `stoch_a.json`", "few_wait_by_design",
                  'RLKV_T290_SESSIONS="llama31 k16 forward 16"', "The bar of a difference", "Assumed, not measured"):
            self.assertIn(s, NOTE)

    def test_its_wording(self):
        self.assertNotRegex(NOTE, r"(?i)falsif|beats PCR|\bPEEK\b")
        self.assertNotRegex(NOTE, r"(?i)\b(wear|stall|TBW|fault)")
        self.assertEqual(len(re.findall(r'"decision [12]"', NOTE)), 2, "the numbering is stated once, as a mapping")
        self.assertNotRegex(NOTE.replace('"decision 1" and "decision 2"', ""), r"(?i)decision [12]\b")

    def test_the_documents_name_it(self):
        rd = read
        self.assertIn("| `client_count_sweep/` | T290 |", rd("experiments", "README.md"))
        self.assertIn("experiments/client_count_sweep/", rd("README.md"))
        names = rd("docs", "NAMES.md")
        for f in ("experiments/client_count_sweep/run_client_count_sweep.sh", "experiments/client_count_sweep/launch_client_count_sweep.sh",
                  "tools/analysis/analyze_client_count_sweep.py", "docs/notes/client_count_sweep_2026-12-23.md", "tests/test_run_client_count_sweep.py",
                  "tests/test_analyze_client_count_sweep.py", "tests/test_effect_gate_offered_load.py"):
            self.assertIn(f"| `{f}` | T290 |", names); self.assertTrue(os.path.exists(os.path.join(REPO, f)), f)
        own = rd("experiments", "client_count_sweep", "README.md")
        for s in ("logs/T290_GO", "lm_k08", "docs/notes/client_count_sweep_2026-12-23.md", "analyze_client_count_sweep.py"):
            self.assertIn(s, own)


if __name__ == "__main__":
    unittest.main()
