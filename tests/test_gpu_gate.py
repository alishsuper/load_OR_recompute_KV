"""The GPU gate: refuse a launch onto a GPU that is not ours alone, and VOID an arm that a stranger joins (09-19).

WHY THIS EXISTS. The box was assumed exclusive since 08-10. It is not: `carina` has systemd linger enabled, so her
session is rebuilt at every boot and runs a Gradio face-swap app on 0.0.0.0:7860 with no auth and lazy-loaded models.
Measured 09-19: 217 MB RSS and ZERO GPU memory while idle. Nobody needs to log in for it to start allocating, and
`last` records nothing when they do.

The states below are the MEASURED ones: idle on this machine is 38 MiB on gpu0 and 15 MiB on gpu1 (the desktop's
Xorg/gnome-shell, which are graphics contexts and never appear in --query-compute-apps), and a serving arm is
~23.7 GB at 100% on both GPUs.
"""
import os
import subprocess
import sys
import tempfile
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
import _paths  # noqa: E402,F401 -- every tools/* subfolder on sys.path (12-04)
import gpu_gate as gg  # noqa: E402
import gpu_preflight as gp  # noqa: E402

TOOL = os.path.join(REPO, "tools", "guards", "gpu_gate.py")
KEEPER = os.path.join(REPO, "tools", "guards", "gpu_keeper.sh")

IDLE_GPUS = "0, 38, 0, 36, Enabled\n1, 15, 0, 32, Enabled\n"      # measured 09-19 20:03, nothing running
ARM_GPUS = "0, 23716, 100, 82, Enabled\n1, 23693, 100, 72, Enabled\n"  # measured while T58's arm served
MINE = os.getuid()
THEIRS = MINE + 1


def smi(gpus=IDLE_GPUS, procs=""):
    d = tempfile.mkdtemp()
    p = os.path.join(d, "smi.txt")
    open(p, "w").write(gpus + "---PROCS---\n" + procs)
    return p


def launch(path):
    gpus, _ = gp.read_state(path)
    procs, ok = gg.read_procs(path)
    return gg.launch_verdict(gpus, procs, ok)


class TheLaunchGate(unittest.TestCase):
    def test_the_measured_idle_state_launches(self):
        v, lines = launch(smi())
        self.assertEqual(v, "LAUNCH", "\n".join(lines))

    def test_the_desktop_graphics_contexts_never_count(self):
        """Xorg and gnome-shell hold 38 and 15 MiB permanently. A gate that fired on those would be switched off in
        a day, which is why the bar sits above them and why compute-apps (type C) is the ownership source."""
        v, _ = launch(smi(IDLE_GPUS, procs=""))
        self.assertEqual(v, "LAUNCH")

    def test_another_users_process_refuses_and_says_do_not_kill_it(self):
        v, lines = launch(smi(IDLE_GPUS, f"9001, 4200, {THEIRS}\n"))
        joined = "\n".join(lines)
        self.assertEqual(v, "REFUSE")
        self.assertIn("another user", joined)
        self.assertIn("9001", joined, "a guard that will not name the pid cannot be acted on")
        self.assertIn("do NOT kill", joined, "their job is not ours to end on a shared box")

    def test_our_own_unreaped_engine_refuses_and_says_reap_by_pid(self):
        v, lines = launch(smi(ARM_GPUS, f"307888, 23716, {MINE}\n"))
        joined = "\n".join(lines)
        self.assertEqual(v, "REFUSE")
        self.assertIn("307888", joined)
        self.assertIn("BY PID", joined, "the 09-06 rule: never a pattern kill")

    def test_it_fails_closed_when_nvidia_smi_does_not_answer(self):
        v, lines = gg.launch_verdict(None, [], False)
        self.assertEqual(v, "REFUSE")
        self.assertIn("blind", "\n".join(lines))

    def test_a_hold_file_refuses_until_a_human_looks(self):
        v, lines = gg.launch_verdict(None, [], True, hold=True)
        self.assertEqual(v, "REFUSE")
        self.assertIn("GPU_HOLD", "\n".join(lines))

    def test_the_cli_consults_the_hold_path_rather_than_only_the_flag(self):
        self.assertIn('os.path.exists(os.path.join(REPO, HOLD))', open(TOOL).read())

    def test_memory_held_with_no_process_still_refuses(self):
        """An orphaned allocation names no pid and breaks the next engine anyway (09-08)."""
        v, lines = launch(smi("0, 9000, 0, 45, Enabled\n1, 15, 0, 40, Enabled\n"))
        self.assertEqual(v, "REFUSE")
        self.assertIn("not released", "\n".join(lines))

    def test_both_gpus_are_judged_because_every_arm_is_tp2(self):
        """hw_etiquette asked about gpu0 alone; anything landing on gpu1 was invisible to all six runners."""
        v, lines = launch(smi("0, 38, 0, 36, Enabled\n1, 20000, 90, 70, Enabled\n"))
        self.assertEqual(v, "REFUSE")
        self.assertIn("gpu1", "\n".join(lines))


class TheInArmVerdict(unittest.TestCase):
    def test_our_own_serving_engine_is_never_aborted(self):
        """THE false positive that would matter: mid-arm our engine holds 23.7 GB at 100% on both GPUs, and that IS
        the arm. A rule that read memory or utilisation here would void every arm it watched."""
        procs, ok = gg.read_procs(smi(ARM_GPUS, f"307888, 23716, {MINE}\n307889, 23693, {MINE}\n"))
        v, detail = gg.arm_verdict("t105_a1", procs, ok)
        self.assertEqual(v, "OK", detail)

    def test_a_foreign_process_voids_the_arm_by_substrate(self):
        procs, ok = gg.read_procs(smi(ARM_GPUS, f"307888, 23716, {MINE}\n9001, 400, {THEIRS}\n"))
        v, detail = gg.arm_verdict("t105_a1", procs, ok)
        self.assertEqual(v, "ABORT")
        self.assertIn("VOID BY SUBSTRATE", detail)
        self.assertIn("not FAIL", detail, "the arm's rule was never given a fair machine; it is not evidence either way")

    def test_there_is_no_warm_up_a_stranger_at_minute_one_counts(self):
        """Unlike the drive gate's slope rules, which need ten minutes before they mean anything."""
        procs, ok = gg.read_procs(smi(ARM_GPUS, f"9001, 400, {THEIRS}\n"))
        self.assertEqual(gg.arm_verdict("a", procs, ok)[0], "ABORT")
        self.assertNotIn("warmup", open(TOOL).read().lower().replace("no warm-up", ""))

    def test_a_pid_it_cannot_attribute_is_watched_never_aborted(self):
        """A process that exits between the two nvidia-smi calls is our own transient. A guard that voids arms on
        those gets switched off, and then it guards nothing."""
        procs, ok = gg.read_procs(smi(ARM_GPUS, "999999999, 400\n"), )
        v, detail = gg.arm_verdict("a", procs, ok)
        self.assertEqual(v, "WATCH", detail)

    def test_a_failed_query_is_an_error_not_an_abort(self):
        v, _ = gg.arm_verdict("a", [], False)
        self.assertEqual(v, "ERROR")

    def test_ownership_keys_on_the_uid_not_on_any_name(self):
        """The 09-06 exemption rule: the deferral band killed T56 and then T68 because guards keyed on arm names."""
        foreign, ours, unknown = gg.split_ownership([(1, 10, THEIRS), (2, 20, MINE), (3, 30, None)], MINE)
        self.assertEqual(([p for p, _, _ in foreign], [p for p, _, _ in ours], [p for p, _, _ in unknown]),
                         ([1], [2], [3]))


class Cli(unittest.TestCase):
    """12-30: every --launch call here names its own hold file. Before that the tool read the live logs/GPU_HOLD, so
    test_exit_codes was red whenever the GPU keeper had stopped a run for another user's work -- and the launch gate, which
    runs the whole suite, then refused a launch for a reason that had nothing to do with the code."""

    def run_tool(self, args):
        return subprocess.run([sys.executable, TOOL] + args, capture_output=True, text=True, timeout=120)

    def test_exit_codes(self):
        no_hold = ["--hold-file", os.path.join(tempfile.mkdtemp(), "GPU_HOLD")]   # a path that does not exist

        def rc(args):
            return self.run_tool(args).returncode
        self.assertEqual(rc(["--launch", "--smi-file", smi()] + no_hold), 0)
        self.assertEqual(rc(["--launch", "--smi-file", smi(IDLE_GPUS, f"9001, 400, {THEIRS}\n")] + no_hold), 1)
        self.assertEqual(rc(["--arm", "a", "--smi-file", smi(ARM_GPUS, f"9001, 400, {THEIRS}\n")]), 2,
                         "the keeper keys on rc=2, exactly as it does for the drive gate")
        self.assertEqual(rc(["--arm", "a", "--smi-file", smi(ARM_GPUS, f"307888, 23716, {MINE}\n")]), 0)

    def test_the_named_hold_file_decides_and_the_live_one_is_not_read(self):
        d = tempfile.mkdtemp()
        present, absent = os.path.join(d, "GPU_HOLD"), os.path.join(d, "no_such_hold")
        open(present, "w").write("GPU_ABORT a test\n")
        r = self.run_tool(["--launch", "--smi-file", smi(), "--hold-file", present])
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn("GPU_HOLD", r.stdout)
        r = self.run_tool(["--launch", "--smi-file", smi(), "--hold-file", absent])
        self.assertEqual(r.returncode, 0, "idle GPUs and no hold at the named path: LAUNCH, whatever logs/GPU_HOLD holds\n" + r.stdout)

    def test_no_launch_call_of_this_file_reads_the_live_hold(self):
        """A --launch call without --hold-file reads logs/GPU_HOLD of the working repository."""
        src = open(os.path.abspath(__file__)).read()
        calls = [l for l in src.splitlines() if '"--launch"' in l and "[" in l and "calls = " not in l]
        self.assertGreaterEqual(len(calls), 4)
        for l in calls:
            self.assertTrue("no_hold" in l or '"--hold-file"' in l, l.strip())

    def test_without_the_option_the_live_hold_is_still_the_one_read(self):
        src = open(TOOL).read()
        self.assertIn('os.path.exists(args.hold_file) if args.hold_file else os.path.exists(os.path.join(REPO, HOLD))', src)
        self.assertIn('ap.add_argument("--hold-file", default=None', src)
        for caller in ("tools/guards/chain_gate.sh", "tools/guards/gpu_keeper.sh"):
            self.assertNotIn("--hold-file", open(os.path.join(REPO, caller)).read(), caller + " reads the live hold")


class TheKeeper(unittest.TestCase):
    B = open(KEEPER).read()

    def test_syntax(self):
        self.assertEqual(subprocess.run(["bash", "-n", KEEPER]).returncode, 0)
        self.assertTrue(os.access(KEEPER, os.X_OK))

    def test_it_never_writes_the_literals_that_match_its_own_command_line(self):
        """09-06: a pattern kill carrying these literals matched the command that was running it."""
        code = "\n".join(l for l in self.B.splitlines() if not l.lstrip().startswith("#"))
        self.assertNotIn("vllm serve", code)
        self.assertNotIn("bench_client", code)
        self.assertIn("V='vllm '", code)
        self.assertIn("B='bench_cl'", code)

    def test_it_ends_the_client_by_pid_and_never_the_engine(self):
        self.assertIn('for p in $(pgrep -f "${B}ient.py"); do kill -TERM "$p"', self.B)
        self.assertNotIn("kill -9", self.B)
        self.assertNotIn('kill -TERM "$(pgrep -f "${V}serve")', self.B)

    def test_it_writes_all_four_markers(self):
        for marker in ("logs/ARM_ALERT", "logs/GPU_HOLD", 'logs/.effect_fail_${A}', 'logs/.substrate_void_${A}'):
            self.assertIn(marker, self.B, marker)

    def test_it_honours_a_hold_file_and_never_re_judges_a_voided_arm(self):
        self.assertIn("logs/GPU_KEEPER_HOLD", self.B, "a keeper that cannot be held gets killed instead (08-28)")
        self.assertIn('[ ! -f "logs/.substrate_void_${A}" ]', self.B)

    def test_it_only_judges_while_an_engine_and_a_client_are_both_alive(self):
        self.assertIn('pgrep -f "${V}serve"', self.B)
        self.assertIn('pgrep -f "${B}ient.py"', self.B)


class TheLaunchGateIsActuallyWired(unittest.TestCase):
    """gpu_preflight.py has existed since 09-08 and no runner or gate ever called it. A guard nothing calls is not a
    guard, and that is the failure this whole change is about."""
    GATE = open(os.path.join(REPO, "tools", "guards", "chain_gate.sh")).read()
    KEEPERS = open(os.path.join(REPO, "scripts", "keepers_up.sh")).read()

    def test_the_chain_gate_calls_the_gpu_gate(self):
        self.assertIn("tools/guards/gpu_gate.py --launch", self.GATE)

    def test_the_chain_gate_refuses_while_the_keeper_is_down(self):
        self.assertIn(r"pgrep -f '^bash tools/guards/gpu_keeper\.sh'", self.GATE)
        self.assertIn("GPU_KEEPER_DOWN", self.GATE)

    def test_the_keeper_is_armed_at_boot_with_an_anchored_pattern(self):
        self.assertIn(r"start '^bash tools/guards/gpu_keeper\.sh'", self.KEEPERS)
        self.assertIn("bash tools/guards/gpu_keeper.sh 30", self.KEEPERS)

    def test_the_skip_switch_exists_for_the_space_logic_tests_only(self):
        self.assertIn("RLKV_GATE_SKIP_GPU", self.GATE)

    def test_the_real_gate_actually_refuses_when_the_gpu_gate_says_no(self):
        """By effect, not by grep: the REAL chain_gate.sh in test_drive_gate's sandbox, with the GPU half stubbed to
        a refusal. A wiring test that only greps for a string passes a gate whose block is unreachable."""
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        from test_drive_gate import run_gate
        rc, out, _ = run_gate(0, gpu_rc=1)
        self.assertEqual(rc, 1, out)
        self.assertIn("REFUSE: gpu gate", out)

    def test_the_real_gate_passes_when_the_gpu_is_ours_alone(self):
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        from test_drive_gate import run_gate
        rc, out, _ = run_gate(0, gpu_rc=0)
        self.assertEqual(rc, 0, out)
        self.assertIn("GATE PASSED", out)

    def test_the_division_of_labour_with_post_reboot_check(self):
        """09-08 decided post_reboot_check.sh must NOT veto on another user's process -- it is also a hand-run
        diagnostic. That decision stands; it only names them now. The veto lives here, at the launch gate, where
        removing logs/GPU_HOLD or RLKV_GATE_SKIP_GPU=1 is a deliberate act rather than an edit to a guard.

        RE-LITIGATED 09-19 and UPHELD by the user, with the carina finding in hand and after the coverage was
        checked end to end: a chain launch refuses at chain_gate 2c, each of the six runners that call
        hw_etiquette.py directly aborts on a foreign uid (verified against carina's live pid, not a mock), and
        gpu_keeper.sh voids mid-arm. Every path that can start an engine already refuses, so a FAIL here would add
        no protection and would only stop the box answering a question while someone else is on the GPU. Revisit
        ONLY if a launch path appears that calls neither chain_gate.sh nor hw_etiquette.py."""
        prc = open(os.path.join(REPO, "tools", "run", "post_reboot_check.sh")).read()
        self.assertIn("check whose before launching", prc, "the 09-08 wording is pinned by its own test")
        seg = prc[prc.index("# 3. nobody else is computing"):prc.index("# 4. host memory")]
        self.assertNotIn("bad ", seg, "a foreign process must not turn this diagnostic into a refusal")
        self.assertIn("id -nu", seg, "it could not say whose; now it can")
        self.assertIn("gpu_gate.py --launch refuses", seg, "the reader must be told where the refusal actually is")

    def test_the_trace_records_both_gpus(self):
        """`head -1` threw gpu1 away for every TP=2 arm ever run."""
        t = open(os.path.join(REPO, "tools", "run", "gpu_mem_trace.sh")).read()
        code = "\n".join(l for l in t.splitlines() if not l.lstrip().startswith("#"))
        self.assertNotIn("head -1", code)


if __name__ == "__main__":
    unittest.main()
