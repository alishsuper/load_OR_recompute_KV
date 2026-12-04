"""T257 (K3): the rate variant of decision 2 on the Kingston, Llama-3.1-8B -- T254's runner with ONE named change (the arm list:
x q j s), its own names, launcher, reader and registration. Built 11-15, held for the user's word and a time window.

These tests must survive the run itself: nothing here pins a queue status beyond its allowed words, the absence of the run's own
result files, or the absence of logs/T257_GO.
"""
import json
import os
import re
import subprocess
import sys
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
import analyze_heavy_writer_second_ssd as K  # noqa: E402
import t257_analysis as T  # noqa: E402

RUNNER = os.path.join(REPO, "scripts", "t257_kingston_rate_variant_llama31.sh")
LAUNCH = os.path.join(REPO, "scripts", "gated_t257_launch.sh")
BASE = os.path.join(REPO, "scripts", "t254_second_ssd_llama31.sh")
NOTE = os.path.join(REPO, "docs", "notes", "t257_kingston_rate_variant_2026-11-15.md")


def _read(p):
    with open(p, errors="ignore") as fh:
        return fh.read()


def _code(text):
    """The lines that are not comments, with trailing comments and spaces cut."""
    return [ln.rstrip() for ln in text.split("\n") if ln.strip() and not ln.lstrip().startswith("#")]


BACK = (("t257_kingston_rate_variant", "t254_second_ssd"), ("T257_GO", "T254_GO"), ("T257 REFUSED", "T254 REFUSED"), ("RLKV_T257_WINDOW", "RLKV_T254_WINDOW"),
        ("another t257 chain", "another t254 chain"), ("T257_HOLD", "T254_HOLD"), ("T257_LOW_SPACE", "T254_LOW_SPACE"), (".t257_ct_pid_", ".t254_ct_pid_"),
        (".t257_window_closed", ".t254_window_closed"), ("rlkv-t257-", "rlkv-t254-"), ("=== T257 ", "=== T254 "), ("tools/t257_analysis.py", "tools/analyze_heavy_writer_second_ssd.py"),
        ("(T257 is registered on Llama-3.1-8B only)", "(T254 is registered on Llama-3.1-8B only)"))


class TheRunner(unittest.TestCase):
    def setUp(self):
        self.s = _read(RUNNER)

    def test_bash_parses_both_scripts(self):
        for p in (RUNNER, LAUNCH):
            self.assertEqual(subprocess.run(["bash", "-n", p], capture_output=True).returncode, 0, p)

    def test_four_arms_in_order_and_no_fifth(self):
        line = next(ln for ln in self.s.split("\n") if ln.startswith("LIST="))
        cells = re.findall(r"\$\{LMP\}\$\{P\}([a-z])_s16b4\|4\|stoch_a_w16\|\$\{WL\}\|1000\|([A-Z])", line)
        self.assertEqual(cells, [("x", "X"), ("q", "Q"), ("j", "J"), ("s", "S")])

    def test_it_is_t254s_runner_outside_the_arm_list(self):
        base = set(_code(_read(BASE)))
        mine = "\n".join(_code(self.s))
        for a, b in BACK:
            mine = mine.replace(a, b)
        extra = [ln for ln in mine.split("\n") if ln not in base]
        # the arm list, the banner line that names the arms, the estimate's empty env (its comment differs), and nothing else
        self.assertEqual(len(extra), 3, extra)
        self.assertTrue(any(ln.startswith("LIST=") for ln in extra))
        self.assertTrue(any(ln.startswith('say "T257 the rate variant on the second SSD, the Kingston (x q j s)') for ln in extra))
        self.assertTrue(any(ln.startswith('ENV_E=""') for ln in extra))

    def test_the_estimate_and_its_constant_are_not_run(self):
        code = "\n".join(_code(self.s))
        self.assertNotIn("K2_OFFC", code)
        self.assertNotIn('"$KIND" = E', code)
        self.assertNotIn("--offc", code)

    def test_every_kingston_guard_is_kept(self):
        for needle in ("K2_ROOT=/home/alisher/kingston_tier; K2_MIN_FREE_GB=100", "k2_safe()", "k2_clear()", "k2_guard()", "k2_ref()", "k2_thermal()",
                       "= kingston ]", "sudo -n /usr/sbin/fstrim -v /", "K2 THERMAL $ARM before", "K2 THERMAL $ARM after", "lsblk -no PKNAME",
                       "-ge 650 ]", "K2_ARM_MIN"):
            self.assertIn(needle, self.s, needle)
        code = "\n".join(_code(self.s))
        self.assertNotIn("rm -rf", code)
        self.assertNotIn("/mnt/tier/ssd_tier", code.replace('"$(findmnt -no TARGET --target "$K2_ROOT")" != /mnt/tier', ""))

    def test_the_throughput_rules_preflight_proves_arm_s(self):
        self.assertIn("PREFETCH RATE RULE ACTIVE window_s=20 stale_s=60 min_reads=2", self.s)
        self.assertRegex(self.s, r'S_ON=\$\(env \$RULE_ENV \$NOW_ENV \$F2_ENV \$RR_ENV')
        self.assertRegex(self.s, r'\[ "\$\{S_ON:-0\}" -ge 1 \] && \[ "\$\{S_BAD:-0\}" = 0 \]')
        self.assertIn('ENV_S="$ENV_Z $NOW_ENV $F2_ENV $RR_ENV"', self.s)
        self.assertIn('S) E="$ENV_S";;', self.s)

    def test_the_names_are_its_own(self):
        code = "\n".join(_code(self.s))
        for old in ("T254_GO", "T254_HOLD", "RLKV_T254_WINDOW", "t254_second_ssd", "rlkv-t254-", "=== T254", ".t254_"):
            self.assertNotIn(old, code, old)
        self.assertIn("LOG=logs/t257_kingston_rate_variant_${SUFFIX}${PHASE}_chain.log", self.s)

    def test_it_refuses_before_it_touches_anything(self):
        # without the go file: refused for the user's word; with it (after the user's go) and no window: refused for the window.
        env = {k: v for k, v in os.environ.items() if k != "RLKV_T257_WINDOW"}
        lock = os.path.join(REPO, "logs", ".t257_kingston_rate_variant_zzllama31.lock")
        r = subprocess.run(["bash", RUNNER, "llama31", "zz"], capture_output=True, text=True, cwd=REPO, env=env)
        self.assertEqual(r.returncode, 3, r.stdout + r.stderr)
        self.assertIn("T257 REFUSED", r.stdout)
        self.assertFalse(os.path.exists(lock))
        self.assertFalse(os.path.exists(os.path.join(REPO, "logs", "t257_kingston_rate_variant_zzllama31_chain.log")))

    def test_only_llama31_is_accepted(self):
        r = subprocess.run(["bash", RUNNER, "qwen", "zz"], capture_output=True, text=True, cwd=REPO)
        self.assertEqual(r.returncode, 2)


class TheLauncher(unittest.TestCase):
    def setUp(self):
        self.s = _read(LAUNCH)

    def test_nothing_goes_before_it_and_it_holds_for_the_users_word(self):
        code = "\n".join(_code(self.s))
        self.assertNotIn("PRED", code)
        self.assertNotRegex(code, r"=== T2(?!57)\d\d ")
        self.assertIn("[ -f logs/T257_GO ] || touch logs/T257_HOLD", self.s)
        self.assertIn('[ -f logs/T257_GO ] || stop "logs/T257_GO is absent', self.s)

    def test_the_window_the_space_and_the_drives_health(self):
        self.assertIn('[ "$(window 60)" = BAD ] && stop', self.s)
        self.assertIn("-ge 650 ]", self.s)
        self.assertIn('[ "$KCW" = 0 ] || stop', self.s)
        self.assertIn("= kingston ] || stop", self.s)
        self.assertGreaterEqual(self.s.count('[ "$(window 60)" = OPEN ]'), 3)

    def test_it_deletes_nothing_and_touches_no_other_task(self):
        code = "\n".join(_code(self.s))
        self.assertNotRegex(code, r"\brm -rf\b|-delete\b|k2_clear")
        self.assertEqual(sorted(set(re.findall(r"logs/(T\d+)_(?:HOLD|GO)", code))), ["T257"])
        self.assertEqual(sorted(set(re.findall(r"scripts/(t\d+[a-z0-9_]*\.sh)", code))), ["t257_kingston_rate_variant_llama31.sh"])

    def test_the_session_and_its_names(self):
        self.assertIn("llama31 o2 forward", self.s)
        self.assertIn("for A in $(for K in x q j s; do echo lm_o2v${K}_s16b4; done); do", self.s)
        self.assertEqual(T.SESSIONS, ("lm_o2",))

    def test_no_script_waits_for_its_marker_and_no_auto_start_list_names_it(self):
        for f in os.listdir(os.path.join(REPO, "scripts")):
            if f.endswith(".sh") and f not in ("gated_t257_launch.sh", "t257_kingston_rate_variant_llama31.sh"):
                self.assertNotIn("=== T257", _read(os.path.join(REPO, "scripts", f)), f)
        self.assertNotIn("t257", _read(os.path.join(REPO, "tools", "launcher_watchdog.sh")).lower())
        self.assertNotEqual(os.path.basename(LAUNCH), "t257_launch.sh")


def _sess(whole, noise=0.0):
    """A synthetic session: per arm a TTFT per request (a fixed offset between arms; 'noise' alternates the sign per 25-request block)."""
    s = {}
    for k, w in whole.items():
        by = {i: w + (noise if (i // 25) % 2 else -noise) * (1 if k in "sj" else -1) for i in range(1000)}
        s[k] = {"arm": f"lm_o2v{k}_s16b4", "by": by, "whole": w, "bad": []}
    return s


def _even(s, secs=700, t2=0, ref=(4000, 7000)):
    return ({v["arm"]: ref for v in s.values()}, {v["arm"]: (secs - t2, t2, 1, 0) for v in s.values()})


class TheReading(unittest.TestCase):
    def test_keeps_the_preloads_gain(self):
        s = _sess({"x": 13.5, "q": 11.6, "j": 12.4, "s": 11.5})
        r = T.reading(s, *_even(s))
        self.assertEqual((r["R1"], r["R2"], r["outcome"]), ("LEVEL OR AHEAD", "AHEAD", "RATE VARIANT KEEPS THE PRELOAD'S GAIN"))

    def test_level_with_the_current_rule(self):
        s = _sess({"x": 13.5, "q": 11.6, "j": 12.4, "s": 12.4}, noise=0.5)
        r = T.reading(s, *_even(s))
        self.assertEqual((r["R2"], r["outcome"]), ("LEVEL", "LEVEL WITH THE CURRENT RULE"))

    def test_behind_the_current_rule(self):
        s = _sess({"x": 13.5, "q": 11.6, "j": 12.4, "s": 13.2})
        self.assertEqual(T.reading(s, *_even(s))["outcome"], "BEHIND")

    def test_ahead_of_the_current_rule_but_behind_the_plain_preload_is_said(self):
        s = _sess({"x": 13.5, "q": 11.6, "j": 12.9, "s": 12.2})
        r = T.reading(s, *_even(s))
        self.assertEqual((r["R1"], r["R2"]), ("BEHIND", "AHEAD"))
        self.assertEqual(r["outcome"], "AHEAD OF THE CURRENT RULE, BEHIND THE PLAIN PRELOAD")

    def test_running_until_all_four_arms(self):
        s = _sess({"x": 13.5, "q": 11.6, "j": 12.4})
        self.assertEqual(T.reading(s, *_even(s))["outcome"], "RUNNING")

    def test_an_arm_that_fails_a_check_is_not_read(self):
        s = _sess({"x": 13.5, "q": 11.6, "j": 12.4, "s": 11.5}); s["s"]["bad"].append("PREFETCH RATE RULE ACTIVE missing")
        self.assertEqual(T.reading(s, *_even(s))["outcome"], "NOT READ")

    def test_unequal_throttling_of_a_bars_pair_is_too_unstable_and_the_pairs_are_still_given(self):
        s = _sess({"x": 13.5, "q": 11.6, "j": 12.4, "s": 11.5})
        ref, th = _even(s); th["lm_o2vs_s16b4"] = (700 + K.THROTTLE_S + 1, 0, 1, 0)
        r = T.reading(s, ref, th)
        self.assertEqual(r["outcome"], "TOO UNSTABLE TO READ")
        self.assertIn("sq", r["throttle_unread"]); self.assertIn("sj", r["throttle_unread"]); self.assertNotIn("jq", r["throttle_unread"])
        self.assertIsNotNone(r["diffs"]["sq"]); self.assertIsNone(r["R1"])

    def test_t2_alone_makes_a_pair_unread(self):
        s = _sess({"x": 13.5, "q": 11.6, "j": 12.4, "s": 11.5})
        ref, th = _even(s); th["lm_o2vs_s16b4"] = (700 - K.THROTTLE_T2_S - 1, K.THROTTLE_T2_S + 1, 1, 1)
        self.assertEqual(T.reading(s, ref, th)["outcome"], "TOO UNSTABLE TO READ")

    def test_unequal_throttling_of_a_described_pair_only_does_not_stop_the_reading(self):
        s = _sess({"x": 13.5, "q": 11.6, "j": 12.4, "s": 11.5})
        ref, th = _even(s); th["lm_o2vx_s16b4"] = (2000, 0, 1, 0)
        r = T.reading(s, ref, th)
        self.assertIn("sx", r["throttle_unread"]); self.assertEqual(r["outcome"], "RATE VARIANT KEEPS THE PRELOAD'S GAIN")

    def test_a_missing_stamp_or_reference_is_not_assumed_fine(self):
        s = _sess({"x": 13.5, "q": 11.6, "j": 12.4, "s": 11.5})
        ref, th = _even(s); del th["lm_o2vq_s16b4"]
        self.assertEqual(T.reading(s, ref, th)["outcome"], "TOO UNSTABLE TO READ")
        ref, th = _even(s); del ref["lm_o2vj_s16b4"]
        self.assertEqual(T.reading(s, ref, th)["outcome"], "TOO UNSTABLE TO READ")

    def test_a_reference_that_moved_more_than_t254s_bound_is_too_unstable(self):
        s = _sess({"x": 13.5, "q": 11.6, "j": 12.4, "s": 11.5})
        ref, th = _even(s); ref["lm_o2vs_s16b4"] = (int(4000 / (K.REF_SPREAD + 0.05)), 7000)
        self.assertEqual(T.reading(s, ref, th)["outcome"], "TOO UNSTABLE TO READ")

    def test_t254s_own_session_is_too_unstable_by_these_rules(self):
        # the stamps T254's runner logged for x, q and j on 11-15 (results/notes/t254_result_2026-11-15.md, section 1)
        s = _sess({"x": 13.49, "q": 11.55, "j": 12.36, "s": 11.5})
        th = {"lm_o2vx_s16b4": (0, 829, 1, 1), "lm_o2vq_s16b4": (628, 0, 1, 0), "lm_o2vj_s16b4": (0, 691, 1, 1), "lm_o2vs_s16b4": (700, 0, 1, 0)}
        ref = {"lm_o2vx_s16b4": (3771, 7082), "lm_o2vq_s16b4": (3162, 7066), "lm_o2vj_s16b4": (3804, 7079), "lm_o2vs_s16b4": (3800, 7070)}
        self.assertEqual(T.reading(s, ref, th)["outcome"], "TOO UNSTABLE TO READ")


class TheParsers(unittest.TestCase):
    def test_the_preloads_by_phase(self):
        line = "(Worker_TP0 pid=1) RLKV-PF-W req=cmpl-rlkv%d-0 disk_keys=13 promoted=13 pinned=13 bytes=%d ms=%d\n"
        text = line % (10, 400_000_000, 400) + line % (300, 400_000_000, 2000) + line % (310, 0, 5) + "(Worker_TP1 pid=2) RLKV-PF-W req=cmpl-rlkv11-0 disk_keys=1 promoted=1 pinned=1 bytes=9 ms=9\n"
        p = T.preloads(text, lambda i: 250 <= i < 500)
        self.assertEqual(p["quiet"][0], 1); self.assertAlmostEqual(p["quiet"][2], 1000.0)
        self.assertEqual(p["writing"][0], 1); self.assertAlmostEqual(p["writing"][2], 200.0)

    def test_the_stamps_and_the_reference_are_read_from_its_own_log_in_t254s_form(self):
        import tempfile, shutil
        d = tempfile.mkdtemp(prefix="t257_log_"); self.addCleanup(shutil.rmtree, d, True)
        os.makedirs(os.path.join(d, "logs"))
        with open(T.chain_log("lm_o2", d), "w") as fh:
            fh.write("18:03:06 substrate PRE-REGISTERED (Kingston, the system disk): TIER_DIR='x' on /dev/nvme0n1p2 rw, 762G free; serial %s; window w\n" % K.SERIAL
                     + "  K2 REF lm_o2vs_s16b4: write_mbps=4000 read_mbps=7000 bytes=8589934592\n"
                     + "  K2 THERMAL lm_o2vs_s16b4 before: t1_s=100 t2_s=10 t1_n=1 t2_n=1 warn_s=237 sensor2_c=89\n"
                     + "  K2 THERMAL lm_o2vs_s16b4 after: t1_s=400 t2_s=30 t1_n=2 t2_n=2 warn_s=237 sensor2_c=89\n")
        self.assertTrue(T.chain_log("lm_o2", d).endswith("logs/t257_kingston_rate_variant_o2llama31_chain.log"))
        self.assertEqual(T.logged_serial("lm_o2", d), K.SERIAL)
        self.assertEqual(T.reference("lm_o2", d), {"lm_o2vs_s16b4": (4000, 7000)})
        self.assertEqual(T.throttling("lm_o2", d), {"lm_o2vs_s16b4": (300, 20, 1, 1)})

    def test_arm_s_is_checked_with_the_throughput_rules_banners(self):
        import t242_analysis as TC
        want, never = TC.BANNERS["s"]
        self.assertIn("PREFETCH RATE RULE ACTIVE", want)
        self.assertIn("PREFETCH DRIVE GATE ACTIVE", never); self.assertIn("PREFETCH OUTCOME GATE ACTIVE", never)
        import analyze_heavy_writer_llama31 as TH
        before = (TH.KINDS, TH.PINNED, dict(TH.BANNERS), TH.A.LETTER)
        T.session("lm_zz_no_such_session", REPO)
        self.assertEqual((TH.KINDS, TH.PINNED, dict(TH.BANNERS), TH.A.LETTER), before)        # the borrowed reader is restored


class TheRegistration(unittest.TestCase):
    def test_the_outcomes_and_the_expectation_are_in_the_docstring_and_the_note(self):
        note = _read(NOTE)
        for needle in ("RATE VARIANT KEEPS THE PRELOAD'S GAIN", "LEVEL WITH THE CURRENT RULE", "BEHIND", "TOO UNSTABLE TO READ", "567 of", "634"):
            self.assertIn(needle, T.REGISTRATION, needle)
            self.assertIn(needle, note, needle)
        self.assertIn("EXPECTED TO BE TOO UNSTABLE TO READ", T.REGISTRATION)
        self.assertIn("expected to be too unstable to read", note.lower())
        self.assertIn("lm_o2", note)

    def test_the_session_name_is_in_no_other_registration(self):
        notes = os.path.join(REPO, "docs", "notes")
        for f in os.listdir(notes):
            if f.endswith(".md") and not f.startswith("t257_"):
                self.assertNotRegex(_read(os.path.join(notes, f)), r"\blm_o2\b", f)

    def test_the_queue_row(self):
        q = json.loads(_read(os.path.join(REPO, "data", "task_queue.json")))
        rows = q["tasks"] if isinstance(q, dict) else q
        row = next(r for r in rows if r["id"] == "T257")
        self.assertLessEqual(len(row["status"]), 60)
        self.assertRegex(row["status"], r"^(held|next|running|done)")       # the test must survive its own run
        self.assertIn("scripts/t257_kingston_rate_variant_llama31.sh", row["runner"])
        self.assertIn("RATE VARIANT KEEPS THE PRELOAD'S GAIN", row["passes_if"])

    def test_the_tools_index_lists_the_reader(self):
        self.assertIn("`t257_analysis.py`", _read(os.path.join(REPO, "tools", "README.md")))


if __name__ == "__main__":
    unittest.main()
