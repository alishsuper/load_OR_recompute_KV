#!/usr/bin/env python3
"""Is anyone ELSE on the GPU? Refuse the launch, and VOID the live arm. (2026-09-19)

WHY, AND WHAT WAS ACTUALLY MISSING. The box is not exclusively ours after all. `carina` has systemd LINGER enabled,
so her user session survives logout and is rebuilt at every boot; it runs a Gradio 4.19.2 app ("Group Photo Face
Swap", `app.py --include-video --port 7860`) bound to 0.0.0.0 with no auth gate. Measured 09-19: 217 MB RSS and ZERO
GPU memory while idle -- the models are lazy-loaded, so the app costs nothing until someone opens the page, and then
it allocates. Nobody has to log in for that to happen and nothing in `last` records it.

The four holes that let that reach an arm, all confirmed by reading the code on 09-19:
  1. tools/run/post_reboot_check.sh saw foreign compute processes and said WARN, and chain_gate.sh treats a WARN as a
     pass -- so "nobody else computing" was checked and never enforced. That WARN is DELIBERATE and stays
     (tests/test_post_reboot_check.py, 09-08: on a shared box another user's process is a reason to ask, not for a
     diagnostic to veto unilaterally). It now names whose. The refusal it declined to make is what lives here,
     where it can be overridden on purpose instead of by editing a guard.
  2. hw_etiquette.check_gpu asked about GPU_INDEX (0) ALONE, while every serving arm here runs --tensor-parallel-size
     2. Anything landing on GPU 1 was invisible to the six runners that call it.
  3. tools/run/gpu_preflight.py does check both GPUs, the memory floor and orphaned allocations -- and NO runner and no
     gate called it. Only status_snapshot.sh, which reports and never refuses.
  4. Nothing watched mid-arm at all. tools/run/gpu_mem_trace.sh sampled every second and `head -1` threw GPU 1 away, and
     no keeper ever read the file. A foreign process arriving at minute 40 of a three-hour arm was invisible.

WHAT THIS JUDGES, AND WHY THE TWO HALVES DIFFER.

--launch: nothing of ours should be on either GPU yet, so ANY compute process refuses. A foreign one is someone
else's work (do not kill it, and do not race it); one of ours is an engine that was not reaped (reap it BY PID).
The memory/utilisation bars come from gpu_preflight.py -- imported, not re-derived, so there is one definition of
"the GPU is free" and one place the measured numbers live.

--arm: our own engine IS the arm and holds ~23.7 GB at 100% on both GPUs, so memory and utilisation say nothing
here. The only signal that survives is OWNERSHIP: a compute process belonging to another uid, at any moment, on
either GPU. There is NO warm-up, unlike the drive gate's slope rules -- a foreign kernel does not become harmless
after ten minutes, it contends for SMs and moves TTFT, which is the number the whole project measures. The verdict
is VOID BY SUBSTRATE, not FAIL by treatment: the arm's rule was never given a fair machine, so it is not evidence
about the rule either way.

WHAT IT REFUSES TO DO. It never kills a foreign process -- that is someone else's job on a shared box, and the
09-06 split-literal rule exists because pattern kills here have hit the wrong thing before. It never aborts on a
query that failed or a pid it cannot attribute (a process that exited between the two nvidia-smi calls): a guard
that voids arms on its own transients gets switched off. Those are WATCH lines and a judge-error rc, never an ABORT.

Exit: 0 ok/watch, 1 refuse (--launch), 2 abort (--arm). Mirrors tools/guards/drive_gate.py so tools/guards/gpu_keeper.sh can be
tools/guards/drive_keeper.sh's twin.
"""
from __future__ import annotations

import argparse
import os
import pwd
import subprocess
import sys

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(REPO, "tools"))
import _paths  # noqa: E402,F401 -- every tools/* subfolder on sys.path (12-04)
import gpu_preflight as gp  # noqa: E402  -- one definition of the memory/utilisation bars

HOLD = os.path.join("logs", "GPU_HOLD")


def _user(uid):
    """A uid alone does not tell the human whose job they are about to stand on."""
    if uid is None:
        return "unknown"
    try:
        return pwd.getpwuid(uid).pw_name
    except (KeyError, TypeError):
        return f"uid {uid}"


def owner_uid(pid, proc_dir="/proc"):
    """The uid that owns PID, or None when it is gone (it exited between the two nvidia-smi queries) -- /proc/<pid>
    is world-readable and stat'able for every user, which is what makes ownership cheap enough to ask every 60 s."""
    try:
        return os.stat(os.path.join(proc_dir, str(pid))).st_uid
    except OSError:
        return None


def read_procs(smi_file=None, proc_dir="/proc"):
    """([(pid, mem_mib, uid)], ok). ok is False when nvidia-smi could not be asked -- the caller decides whether that
    refuses (a launch) or is merely logged (a live arm).

    Graphics contexts are deliberately NOT here: --query-compute-apps lists type C only, so the desktop's permanent
    Xorg/gnome-shell (38 MiB on gpu0, 15 MiB on gpu1, measured 09-19) can never raise a false alarm.
    """
    if smi_file:
        with open(smi_file) as fh:
            _, _, proc_txt = fh.read().partition("---PROCS---")
    else:
        try:
            r = subprocess.run(["nvidia-smi", "--query-compute-apps=pid,used_memory",
                                "--format=csv,noheader,nounits"],
                               capture_output=True, text=True, timeout=30)
        except (OSError, subprocess.SubprocessError):
            return [], False
        if r.returncode != 0:
            return [], False
        proc_txt = r.stdout
    procs = []
    for line in (proc_txt or "").strip().splitlines():
        parts = [p.strip() for p in line.split(",") if p.strip()]
        if not parts or not parts[0].isdigit():
            continue
        pid = int(parts[0])
        mem = int(float(parts[1])) if len(parts) > 1 and parts[1].replace(".", "").isdigit() else 0
        # A canned state may carry the uid as a third field; the live path asks /proc.
        uid = int(parts[2]) if len(parts) > 2 and parts[2].isdigit() else owner_uid(pid, proc_dir)
        procs.append((pid, mem, uid))
    return procs, True


def split_ownership(procs, my_uid=None):
    """(foreign, ours, unattributable). Ownership is a PROPERTY of the process, never a name on a list: the 09-06
    exemption rule burned T56 and T68 by keying guards on arm names instead."""
    me = os.getuid() if my_uid is None else my_uid
    foreign, ours, unknown = [], [], []
    for pid, mem, uid in procs:
        if uid is None:
            unknown.append((pid, mem, uid))
        elif uid == me:
            ours.append((pid, mem, uid))
        else:
            foreign.append((pid, mem, uid))
    return foreign, ours, unknown


def _describe(procs):
    return ", ".join(f"pid {p} ({_user(u)}, {m} MiB)" for p, m, u in procs)


# ------------------------------------------------------------------------------------ the launch verdict
def launch_verdict(gpus, procs, ok, hold=False, my_uid=None):
    """(verdict, lines). LAUNCH or REFUSE. Fails CLOSED: an nvidia-smi that did not answer is a refusal, because the
    alternative is starting a three-hour arm blind."""
    out = []
    if hold:
        return "REFUSE", [f"{HOLD} present -- a human must look at what was on the GPU, then remove it"]
    if not ok:
        return "REFUSE", ["nvidia-smi did not answer -- do not start an engine blind; check the driver"]
    foreign, ours, unknown = split_ownership(procs, my_uid)
    verdict = "LAUNCH"
    if foreign:
        verdict = "REFUSE"
        out.append(f"REFUSE  another user is computing on the GPU: {_describe(foreign)}")
        out.append("        do NOT kill it -- it is not ours. Wait, or ask them. An arm sharing SMs measures their "
                   "job as much as our rule.")
    if ours:
        verdict = "REFUSE"
        out.append(f"REFUSE  our own compute process(es) still hold the GPU: {_describe(ours)}")
        out.append("        an engine was not fully reaped. Reap it BY PID (never a pattern kill) and re-check.")
    if unknown:
        out.append(f"WATCH   {len(unknown)} compute process(es) could not be attributed (they exited mid-query): "
                   f"{_describe(unknown)}")
    # The memory/utilisation/persistence bars, from the tool that owns them. Both GPUs: every arm here is TP=2.
    gp_ok, gp_lines = gp.check(gpus, [str(p) for p, _, _ in procs])
    out.extend(gp_lines)
    if not gp_ok:
        verdict = "REFUSE"
    return verdict, out


# ------------------------------------------------------------------------------------ the in-arm verdict
def arm_verdict(arm, procs, ok, my_uid=None):
    """(verdict, detail) for a LIVE arm. ABORT only on a foreign process; our own engine is the arm itself."""
    if not ok:
        return "ERROR", ("nvidia-smi did not answer -- logged, not judged: a guard that voids arms on its own "
                         "transients gets switched off, and then it guards nothing")
    foreign, ours, unknown = split_ownership(procs, my_uid)
    if foreign:
        return "ABORT", (f"another user's process is on the GPU DURING {arm}: {_describe(foreign)} -- the arm shares "
                         f"SMs with it, so its TTFT is not a measurement of our rule. VOID BY SUBSTRATE, not FAIL: "
                         f"re-run it on a quiet machine before reading anything into it.")
    if unknown:
        return "WATCH", (f"{len(unknown)} compute process(es) could not be attributed: {_describe(unknown)} "
                         f"(they exited mid-query; never an abort on a transient of our own making)")
    return "OK", f"{len(ours)} compute process(es), all ours ({_describe(ours) or 'none'})"


def run_launch(args):
    gpus, _ = gp.read_state(args.smi_file)
    procs, ok = read_procs(args.smi_file, args.proc_dir)
    # 12-30: --hold-file names another hold path (tests only). Without it the live logs/GPU_HOLD is read, as before.
    hold = os.path.exists(args.hold_file) if args.hold_file else os.path.exists(os.path.join(REPO, HOLD))
    verdict, lines = launch_verdict(gpus, procs, ok, hold=hold)
    for l in lines:
        print("  " + l)
    print(f"gpu gate: {verdict}")
    return 0 if verdict == "LAUNCH" else 1


def run_arm(args):
    procs, ok = read_procs(args.smi_file, args.proc_dir)
    verdict, detail = arm_verdict(args.arm, procs, ok)
    print(f"{verdict} {args.arm}: {detail}")
    return {"ABORT": 2, "ERROR": 1}.get(verdict, 0)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--launch", action="store_true")
    ap.add_argument("--arm")
    ap.add_argument("--smi-file", default=None,
                    help="canned state (tests): the gpu block, ---PROCS---, then 'pid, mem_mib[, uid]' lines")
    ap.add_argument("--proc-dir", default="/proc", help="where ownership is resolved (tests point this elsewhere)")
    ap.add_argument("--hold-file", default=None,
                    help="the hold file --launch reads instead of logs/GPU_HOLD (tests point this elsewhere, so a test "
                         "never reads the live hold)")
    a = ap.parse_args(argv)
    if a.arm:
        return run_arm(a)
    return run_launch(a)


if __name__ == "__main__":
    sys.exit(main())
