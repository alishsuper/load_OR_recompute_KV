"""Rebuild the start stamp of arms whose stamp failed to import (12-05 .. 12-12) -- from evidence, never a guess.

THE DEFECT. bench_client.py stamps an arm at its start with tools/run/provenance.py's stamp(). From the 12-04 split of
tools/ into subfolders (f3877a3d) until b069fffe (12-12 19:30) the client's `import provenance` failed quietly, so every
arm banked in between stored only {"error": "ModuleNotFoundError(...)", "stamped_at": "start", "bank_epoch": ...}.
The measurements are fine; what the arm ran under was not written down.

WHAT THIS DOES. For each such arm it rebuilds the fields stamp() writes, each from what the run itself left behind:

  epoch / wall_clock   logs/<arm>.out: the client's "loaded N requests" line of the run that wrote this file (its "wrote"
                       line must sit within 2 s of the file's own bank_epoch). stamp() runs just before that line, so the
                       logged time is an UPPER bound; the lag is measured on true stamps (VALIDATION) and reported.
  git_sha              the main checkout's HEAD reflog (.git/logs/HEAD): the entry in force at the start. Refused when a
                       reflog entry falls inside the start's uncertainty window.
  git_dirty            logs/arm_file_keeper.log: the keeper checks `git status --porcelain -uall` every 60 s and logs a
                       line whenever the tree is not clean; no line within +-90 s of the start while the keeper was alive
                       = clean; lines on both sides of the start = dirty; anything else = unknown.
  host, kernel         the user journal's "Started rlkv-*-<arm>.scope" entry (the engine of THIS arm): _HOSTNAME, and the
                       kernel of its _BOOT_ID ("Linux version" in that boot's kernel log).
  nvidia_driver        the kernel log of that boot: the NVIDIA module's load lines; one version loaded before the arm.
  vllm                 the client interpreter's site-packages (.venv): the single vllm dist-info, unchanged since before the arm.
  config               the runner that launched the arm, AT THE ARM'S COMMIT (git show), executed as a SLICE in a sandbox
                       (the session's own RLKV_T<task>_* knobs: from the launch log, else read off chain-log lines;
                       an arm a list knob added runs as one injected cell of the kind its chain log names):
                       only assignments, tests, case/if/for and the functions built from them run; every command with a side
                       effect is dropped, PATH holds a few text tools, the client launch is replaced by a print of its
                       environment. The runner's own log lines (say) are re-rendered and must match the chain log; the
                       engine's banners in logs/serve_lmcache_<arm>.log must agree with the switches. Filtered by the key
                       list of provenance.py AT THAT COMMIT.
  tier                 what provenance._tier_identity() resolves for the client's RLKV_SSD_DIR (or its default
                       data/ssd_tier): the mount from the runner's substrate line / the boot's kernel log (one mount, no
                       remount), model and serial of that disk (same boot: the controller name cannot move), the drive name
                       from data/arm_substrate.json at the arm's commit. NOT the temperature (temp_c / temp_stamp):
                       logs/nvme_temp.csv did not reproduce it on the validated arms (8 of 14), so it is never written.
                       Without RLKV_SSD_DIR in the client's environment (the network runners) stamp() resolves its default
                       data/ssd_tier, i.e. the root filesystem's drive: that is what is written, and said in "sources".

A field that cannot be established is left out and named in "unknown"; where two sources disagree the field is left out
and the disagreement is reported. The rebuilt stamp is marked "stamped_at": "rebuilt" with "rebuilt_at", "rebuilt_by",
a per-field "sources" map and the original error under "original_error". Nothing outside summary["provenance"] changes:
the file's "results" list and every other summary key are hashed before and after, and must be identical.

  python3 tools/run/rebuild_provenance.py                      # dry run over every broken arm: a report per arm
  python3 tools/run/rebuild_provenance.py --validate ARM ...   # blind rebuild of arms WITH a true stamp, field by field
  python3 tools/run/rebuild_provenance.py --write              # apply (only to arms whose stamp is the broken one)
"""
from __future__ import annotations

import argparse
import ast
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))          # the tree this file is in (its results/ are the ones written)
TOOL = "tools/run/rebuild_provenance.py"


def _main_checkout(repo=REPO):
    """The checkout whose logs/ and HEAD reflog the arms were run from: the common dir's parent (a worktree shares it)."""
    try:
        common = subprocess.run(["git", "rev-parse", "--git-common-dir"], cwd=repo, capture_output=True, text=True,
                                timeout=10).stdout.strip()
        common = os.path.abspath(os.path.join(repo, common))
        return os.path.dirname(common)
    except Exception:
        return repo


# ============================================================================================ the broken stamp
def is_broken_stamp(prov):
    """True only for the stamp the failed import wrote: an error naming the missing module, nothing measured."""
    if not isinstance(prov, dict):
        return False
    if prov.get("stamped_at") != "start":
        return False
    err = str(prov.get("error") or "")
    if "ModuleNotFoundError" not in err or "provenance" not in err:
        return False
    return not any(k in prov for k in ("git_sha", "epoch", "config", "tier"))


def measurement_hash(doc):
    """Hash of everything but summary["provenance"]: the results list and every other summary key."""
    s = dict(doc.get("summary") or {})
    s.pop("provenance", None)
    rest = {k: v for k, v in doc.items() if k != "summary"}
    blob = json.dumps({"summary": s, "rest": rest}, sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(blob).hexdigest()


# ============================================================================================ times
def _ts(s):
    """'2026-12-05 22:37:30,966' -> epoch (local time)."""
    return time.mktime(time.strptime(s[:19], "%Y-%m-%d %H:%M:%S")) + int(s[20:23]) / 1000.0


def client_start(arm, logs, bank_epoch=None):
    """(t_loaded, t_wrote) of the client run that wrote results/.../<arm>.json, from logs/<arm>.out.

    A client log accumulates retries; the run that banked is the last "loaded" line before the "wrote <this file>" line.
    """
    path = os.path.join(logs, f"{arm}.out")
    if not os.path.exists(path):
        return None, None, f"no {path}"
    loaded = wrote = None
    for line in open(path, errors="replace"):
        if re.match(r"\d{4}-\d\d-\d\d \d\d:\d\d:\d\d,\d{3} INFO loaded ", line):
            loaded = line[:23]
        elif " INFO wrote " in line and line.rstrip().endswith(f"/{arm}.json") and loaded:
            wrote = line[:23]
            break
    if not (loaded and wrote):
        return None, None, f"{path}: no 'loaded' line followed by 'wrote .../{arm}.json'"
    tl, tw = _ts(loaded), _ts(wrote)
    if bank_epoch is not None and abs(tw - float(bank_epoch)) > 2.0:
        return None, None, f"{path}: the 'wrote' line ({tw:.1f}) is {tw - float(bank_epoch):+.1f} s from the file's bank_epoch"
    return tl, tw, f"logs/{arm}.out: 'loaded' line {loaded} (the run whose 'wrote' line is {wrote})"


# The lag from stamp() to the "loaded" line, measured on the arms with true stamps (VALIDATION in the docstring of
# tests/test_rebuild_provenance.py): 3.28 .. 3.87 s on 14 arms. The window below brackets it with margin.
LAG_MIN_S, LAG_MAX_S = 2.8, 4.5


# ============================================================================================ git
def reflog(main):
    out = []
    path = os.path.join(main, ".git", "logs", "HEAD")
    for line in open(path, errors="replace"):
        head, _, msg = line.rstrip("\n").partition("\t")
        p = head.split(" ")
        try:
            out.append((int(p[-2]), p[1], msg))
        except (ValueError, IndexError):
            continue
    return out


def git_sha_at(t_loaded, rl, abbrev=8):
    """HEAD at the stamp: the reflog entry in force at t_loaded - lag. None when an entry falls inside the window."""
    lo, hi = t_loaded - LAG_MAX_S - 1.0, t_loaded
    if any(lo <= ts <= hi for ts, _, _ in rl):
        return None, "a reflog entry falls inside the start's uncertainty window"
    best = None
    for ts, sha, msg in rl:
        if ts <= lo:
            best = (ts, sha, msg)
    if not best:
        return None, "no reflog entry before the start"
    when = time.strftime("%m-%d %H:%M:%S", time.localtime(best[0]))
    return best[1][:abbrev], f".git/logs/HEAD of the main checkout: '{best[2][:70]}' at {when}"


def first_parent_sha_at(t, repo):
    """The task's suggested cross-check: the newest first-parent commit on main dated before t (committer date)."""
    try:
        out = subprocess.run(["git", "log", "--first-parent", "main", "--format=%H %ct", f"--until={int(t)}", "-1"],
                             cwd=repo, capture_output=True, text=True, timeout=30).stdout.split()
        return out[0][:8] if out else None
    except Exception:
        return None


def git_show(repo, sha, path):
    try:
        r = subprocess.run(["git", "show", f"{sha}:{path}"], cwd=repo, capture_output=True, timeout=30)
        return r.stdout.decode("utf-8", "replace") if r.returncode == 0 else None
    except Exception:
        return None


def git_ls(repo, sha, prefix):
    try:
        r = subprocess.run(["git", "ls-tree", "-r", "--name-only", sha, prefix], cwd=repo, capture_output=True,
                           text=True, timeout=30)
        return [l for l in r.stdout.splitlines() if l]
    except Exception:
        return []


# ============================================================================================ git_dirty
def keeper_events(logs):
    path = os.path.join(logs, "arm_file_keeper.log")
    ev = []
    if not os.path.exists(path):
        return ev
    year = None
    for line in open(path, errors="replace"):
        m = re.match(r"(\d\d)-(\d\d) (\d\d:\d\d:\d\d) (.*)", line)
        if not m:
            continue
        mo, d, hms, rest = m.groups()
        yr = year or 2026
        t = time.mktime(time.strptime(f"{yr}-{mo}-{d} {hms}", "%Y-%m-%d %H:%M:%S"))
        kind = ("up" if "arm_file_keeper up" in rest else "dirty" if rest.startswith(("standing by", "holding"))
                or "COMMIT FAILED" in rest else "commit" if rest.startswith("committed") else "other")
        ev.append((t, kind, rest.strip()))
    return ev


def git_dirty_at(t_loaded, ev, window=90.0):
    """(value or None, source). The keeper logs a line at every 60 s check that finds the tree not clean."""
    t = t_loaded - (LAG_MIN_S + LAG_MAX_S) / 2
    ups = [e for e in ev if e[1] == "up" and e[0] <= t]
    after = [e for e in ev if e[0] > t + window]
    if not ups or not after:
        return None, "arm_file_keeper.log does not cover the start"
    if any(e[1] == "up" for e in ev if ups[-1][0] < e[0] <= after[0][0]):
        return None, "the keeper restarted around the start"
    before = [e for e in ev if e[1] == "dirty" and t - window <= e[0] <= t]
    behind = [e for e in ev if e[1] == "dirty" and t < e[0] <= t + window]
    up_at = time.strftime("%m-%d %H:%M", time.localtime(ups[-1][0]))
    if not before and not behind:
        return False, (f"logs/arm_file_keeper.log: no 'not clean' line within +-{window:.0f} s of the start (the keeper "
                       f"checks every 60 s; up since {up_at}, logging after the start)")
    if before and behind:
        return True, f"logs/arm_file_keeper.log: the tree was not clean on both sides of the start: {behind[0][2][:90]}"
    return None, "logs/arm_file_keeper.log: a 'not clean' line on one side of the start only"


# ============================================================================================ host / kernel / driver
def journal_scope(arm):
    """The user journal's entry for the engine scope of THIS arm: (hostname, boot_id, epoch) or None."""
    try:
        r = subprocess.run(["journalctl", "--user", "-o", "json", "--no-pager", "-g", f"Started rlkv-.*-{arm}\\.scope"],
                           capture_output=True, text=True, timeout=60)
    except Exception:
        return None
    hits = []
    for line in r.stdout.splitlines():
        try:
            d = json.loads(line)
        except ValueError:
            continue
        msg = d.get("MESSAGE")
        if isinstance(msg, str) and re.match(rf"Started rlkv-[a-z0-9]+-{re.escape(arm)}\.scope", msg):
            hits.append((d.get("_HOSTNAME"), d.get("_BOOT_ID"), int(d.get("__REALTIME_TIMESTAMP", 0)) / 1e6))
    return hits


_KERNEL_CACHE = {}


def boot_kernel_and_driver(boot_id):
    """(kernel release, [(epoch, nvidia version)]) from that boot's kernel log."""
    if boot_id in _KERNEL_CACHE:
        return _KERNEL_CACHE[boot_id]
    kernel, loads = None, []
    try:
        r = subprocess.run(["journalctl", "-k", "-b", boot_id, "-o", "json", "--no-pager",
                            "-g", "Linux version|NVRM: loading"], capture_output=True, text=True, timeout=120)
        for line in r.stdout.splitlines():
            try:
                d = json.loads(line)
            except ValueError:
                continue
            msg = d.get("MESSAGE") or ""
            if not isinstance(msg, str):
                continue
            m = re.search(r"Linux version (\S+)", msg)
            if m and kernel is None:
                kernel = m.group(1)
            m = re.search(r"NVRM: loading .*?Kernel Module(?: for \S+)?\s+(\d+\.\d+(?:\.\d+)?)", msg)
            if m:
                loads.append((int(d.get("__REALTIME_TIMESTAMP", 0)) / 1e6, m.group(1)))
    except Exception:
        pass
    _KERNEL_CACHE[boot_id] = (kernel, loads)
    return kernel, loads


def client_vllm(main, python_rel=".venv/bin/python3", t=None):
    """vllm's version as the client interpreter imports it, if its install predates t and is the only one."""
    venv = os.path.join(main, os.path.dirname(os.path.dirname(python_rel)))
    sp = [os.path.join(venv, "lib", d, "site-packages") for d in os.listdir(os.path.join(venv, "lib"))
          if d.startswith("python")] if os.path.isdir(os.path.join(venv, "lib")) else []
    infos = [os.path.join(p, d) for p in sp if os.path.isdir(p) for d in os.listdir(p)
             if re.match(r"vllm-[^/]+\.dist-info$", d)]
    if len(infos) != 1:
        return None, f"{len(infos)} vllm dist-info directories in {venv}"
    info = infos[0]
    pkg = os.path.join(os.path.dirname(info), "vllm")
    newest = max(os.stat(p).st_ctime for p in (info, pkg, os.path.join(pkg, "__init__.py")) if os.path.exists(p))
    if t is not None and newest >= t:
        return None, f"{info} changed after the arm started"
    ver = None
    for line in open(os.path.join(info, "METADATA"), errors="replace"):
        if line.startswith("Version:"):
            ver = line.split(":", 1)[1].strip()
            break
    when = time.strftime("%Y-%m-%d", time.localtime(newest))
    return ver, f"{os.path.relpath(info, main)} (installed {when}, untouched since; the client runs {python_rel})"


# ============================================================================================ tier
def temp_at(logs, device, t_loaded):
    """provenance._tier_temp_c at client init: the last row of logs/nvme_temp.csv at the stamp, column by device."""
    m = re.match(r"(nvme\d+)", os.path.basename(device or ""))
    if not m:
        return None, "no nvme device"
    base = m.group(1)
    path = os.path.join(logs, "nvme_temp.csv")
    lo, hi = t_loaded - LAG_MAX_S, t_loaded - LAG_MIN_S
    col = None
    cands = []
    last_before = None
    with open(path, errors="replace") as fh:
        head = fh.readline().strip().split(",")
        for i, name in enumerate(head):
            if name.startswith(base) and name.endswith("Composite"):
                col = i
        if col is None:
            return None, f"no {base} Composite column"
        # binary-ish skip: the file is append-only in time; read sequentially but only keep the neighbourhood
        for line in fh:
            if not line.strip():
                continue
            row = line.strip().split(",")
            try:
                ts = int(float(row[0]))
            except (ValueError, IndexError):
                continue
            if ts <= lo:
                last_before = row
            elif ts <= hi:
                cands.append(row)
            else:
                break
    rows = ([last_before] if last_before else []) + cands
    vals = {int(r[col]) for r in rows if len(r) > col and r[col].lstrip("-").isdigit()}
    if len(vals) != 1:
        return None, f"logs/nvme_temp.csv: {len(vals)} distinct values in the stamp's window"
    return vals.pop(), f"logs/nvme_temp.csv, column {head[col]}, the last row before the stamp ({len(rows)} candidate row(s) agree)"


def disk_identity(device):
    """(model, serial) of the disk under a device, as provenance._tier_identity reads them."""
    def run(cmd):
        try:
            return subprocess.run(cmd, capture_output=True, text=True, timeout=10).stdout.strip()
        except Exception:
            return ""
    model = None
    base = os.path.basename(device)
    for cand in (base, base.rstrip("0123456789").rstrip("p")):
        try:
            model = open(f"/sys/class/block/{cand}/device/model").read().strip()
        except OSError:
            model = run(["lsblk", "-ndo", "MODEL", device]) or None
        if model:
            break
    serial = run(["lsblk", "-ndo", "SERIAL", device]) or None
    return model, serial


def boot_mounts(boot_id):
    """[(epoch, device, verb)] of the boot's filesystem mount lines (EXT4/XFS), to prove a mount did not move."""
    out = []
    try:
        r = subprocess.run(["journalctl", "-k", "-b", boot_id, "-o", "json", "--no-pager", "-g",
                            r"(EXT4-fs|XFS) \(.*\): (mounted|re-mounted|unmounting|unmounted)"],
                           capture_output=True, text=True, timeout=120)
        for line in r.stdout.splitlines():
            try:
                d = json.loads(line)
            except ValueError:
                continue
            msg = d.get("MESSAGE") or ""
            m = re.search(r"\((\S+)\): (mounted|re-mounted|unmounting|unmounted)", msg if isinstance(msg, str) else "")
            if m:
                out.append((int(d.get("__REALTIME_TIMESTAMP", 0)) / 1e6, m.group(1), m.group(2)))
    except Exception:
        pass
    return out


def registry_drive(repo, sha, serial, model):
    """tools/drive/tier_ident.sh's answer against data/arm_substrate.json AT THAT COMMIT: serial first, then model."""
    txt = git_show(repo, sha, "data/arm_substrate.json")
    try:
        drives = json.loads(txt or "{}").get("drives") or {}
    except ValueError:
        return None
    if serial:
        for k, v in drives.items():
            if (v.get("serial") or "").strip().upper() == serial.strip().upper():
                return k
    if model:
        for k, v in drives.items():
            if (v.get("model") or "").strip().upper() == model.strip().upper():
                return k
    return None


# ============================================================================================ the runner, as a slice
# The arm's switches are the environment its runner handed the client. The runner is a bash program with side effects
# (it clears the tier, starts engines, kills processes), so it is NEVER executed. Instead bash's own pretty-printer
# (`declare -f` of the program wrapped in a function) normalises it to one statement a line, and only statements whose
# every command is side-effect free survive: assignments, tests, echo/printf, case/if/for, calls of functions built the
# same way, and a few text tools. The client launch becomes a print of its environment; `say` prints the line the
# runner would have logged (checked against the chain log); `exit` only reports. What is dropped and assigns a variable
# leaves the marker __UNRESOLVED_<NAME>__, so a value nobody could compute never passes for a real one.
SAFE_BUILTINS = {":", "true", "false", "[", "[[", "test", "echo", "printf", "return", "shift", "local", "export",
                 "declare", "typeset", "continue", "break", "read", "cd", "pwd", "let", "shopt", "exit", "unset"}
SAFE_TOOLS = {"dirname", "basename", "tr", "cut", "sed", "awk", "head", "tail", "sort", "uniq", "tac", "wc", "nproc",
              "seq", "grep", "comm", "paste", "fold", "rev", "expr"}
_NAME = r"[A-Za-z_][A-Za-z0-9_]*"
RS, US = "\x1e", "\x1f"


def normalize(text, bash="/bin/bash"):
    """bash's own normal form of a program: one statement a line, compound bodies indented by 4. Parses, never runs."""
    wrapped = "__rlkv_prog() {\n" + text + "\n}\ndeclare -f __rlkv_prog\n"
    with tempfile.TemporaryDirectory() as td:
        r = subprocess.run([bash, "--noprofile", "--norc", "-n", "-c", wrapped], cwd=td, capture_output=True,
                           text=True, timeout=30, env={"PATH": "/nonexistent"})
        if r.returncode != 0:
            raise ValueError(f"bash cannot parse the program: {r.stderr[:300]}")
        r = subprocess.run([bash, "--noprofile", "--norc", "-c", wrapped], cwd=td, capture_output=True, text=True,
                           timeout=30, env={"PATH": "/nonexistent"}, stdin=subprocess.DEVNULL)
    lines = r.stdout.split("\n")
    if not lines or not lines[0].startswith("__rlkv_prog"):
        raise ValueError("bash did not print the program back")
    body = lines[2:]
    while body and body[-1].strip() == "":
        body.pop()
    if body and body[-1].strip() == "}":
        body.pop()
    return [l[4:] if l.startswith("    ") else l for l in body]


def _indent(line):
    return len(line) - len(line.lstrip(" "))


def _scan_state(s, st=None):
    """Quote / nesting state after scanning s (st carries a multi-line string across lines)."""
    st = dict(st or {"q": None, "paren": 0})
    i, n = 0, len(s)
    while i < n:
        c = s[i]
        q = st["q"]
        if q == "'":
            if c == "'":
                st["q"] = None
        elif q == '"':
            if c == "\\":
                i += 1
            elif c == '"':
                st["q"] = None
        else:
            if c == "\\":
                i += 1
            elif c in "'\"":
                st["q"] = c
            elif c == "#" and (i == 0 or s[i - 1] in " \t;"):
                break
            elif c == "(":
                st["paren"] += 1
            elif c == ")":
                st["paren"] -= 1
        i += 1
    return st


def _heredoc_word(line):
    m = re.search(r"(?<!<)<<-?\s*(['\"]?)(\w+)\1(?!<)", line)
    if m and "<<<" not in line[max(0, m.start() - 1):m.end()]:
        return m.group(2)
    return None


def _is_closer(stripped):
    """A line that continues the statement above at its own indent (a WORD, not a prefix: `find` is not `fi`)."""
    return bool(re.match(r"(do|done|then|else|elif|fi|esac)(\s|;|$)", stripped)) or stripped.startswith(("}", "{"))


def group_statements(lines, indent):
    """Split a block (all lines at >= indent) into statements: a header line plus its deeper lines and closers."""
    out, i, n = [], 0, len(lines)
    while i < n:
        if lines[i].strip() == "":
            i += 1
            continue
        stmt = [lines[i]]
        st = _scan_state(lines[i])
        hd = _heredoc_word(lines[i])
        base_paren = st["paren"]
        j = i + 1
        while j < n:
            l = lines[j]
            if hd is not None:
                stmt.append(l)
                j += 1
                if l.strip() == hd:
                    hd = None
                continue
            if st["q"] is not None:
                stmt.append(l)
                st = _scan_state(l, st)
                j += 1
                continue
            ind = _indent(l)
            stripped = l.strip()
            if stripped == "" or ind > indent or (ind == indent and _is_closer(stripped)) or base_paren > 0:
                stmt.append(l)
                if ind == indent:
                    st2 = _scan_state(l)
                    base_paren += st2["paren"]
                    st = {"q": st2["q"], "paren": 0}
                else:
                    st = _scan_state(l, {"q": None, "paren": 0})
                hd = _heredoc_word(l)
                j += 1
                continue
            break
        out.append(stmt)
        i = j
    return out


def _words(s):
    """Split one command into words (quotes and $(...) kept inside words) and operator tokens."""
    toks, i, n = [], 0, len(s)
    ops = ("2>&1", ">&2", "1>&2", "&>>", "&>", "2>>", "2>", ">>", "<<<", "<(", ">(", "&&", "||", ";;", "|", ";", "&",
           ">", "<", "(", ")")
    while i < n:
        c = s[i]
        if c in " \t\n":
            i += 1
            continue
        if c == "#" and (i == 0 or s[i - 1] in " \t"):
            break
        op = next((o for o in ops if s.startswith(o, i)), None)
        if op and not (op in ("(",) and toks and toks[-1][0] == "W" and toks[-1][1].endswith("=")):
            if op in ("<(", ">("):
                j = _match_paren(s, i + 1)
                toks.append(("P", s[i:j + 1]))
                i = j + 1
                continue
            toks.append(("O", op))
            i += len(op)
            continue
        j = i
        while j < n and s[j] not in " \t\n;&|<>()":
            ch = s[j]
            if ch == "\\":
                j += 2
                continue
            if ch == "'":
                k = s.find("'", j + 1)
                j = n if k < 0 else k + 1
                continue
            if ch == '"':
                j = _end_dq(s, j)
                continue
            if ch == "$" and j + 1 < n and s[j + 1] in "({":
                j = _match_paren(s, j + 1) + 1
                continue
            if ch == "`":
                k = s.find("`", j + 1)
                j = n if k < 0 else k + 1
                continue
            j += 1
        if j < n and s[j] == "(" and s[i:j].endswith("="):          # NAME=( array )
            k = _match_paren(s, j)
            j = k + 1
        if j == i:                                                 # a lone operator char not in the list
            j = i + 1
        toks.append(("W", s[i:j]))
        i = j
    return toks


def _end_dq(s, j):
    """Index after the double-quoted string starting at s[j] == '"'."""
    n, k = len(s), j + 1
    while k < n:
        if s[k] == "\\":
            k += 2
            continue
        if s[k] == '"':
            return k + 1
        if s[k] == "$" and k + 1 < n and s[k + 1] in "({":
            k = _match_paren(s, k + 1) + 1
            continue
        k += 1
    return n


def _match_paren(s, j):
    """Index of the bracket closing s[j] ('(' or '{'), skipping quotes."""
    open_c = s[j]
    close_c = ")" if open_c == "(" else "}"
    depth, k, n = 0, j, len(s)
    while k < n:
        c = s[k]
        if c == "\\":
            k += 2
            continue
        if c == "'" and open_c == "(":
            q = s.find("'", k + 1)
            k = n if q < 0 else q + 1
            continue
        if c == '"':
            k = _end_dq(s, k)
            continue
        if c == "$" and k + 1 < n and s[k + 1] in "({" and k != j:
            k = _match_paren(s, k + 1) + 1
            continue
        if c == open_c:
            depth += 1
        elif c == close_c:
            depth -= 1
            if depth == 0:
                return k
        k += 1
    return n - 1


def _substitutions(word):
    """Every $(...) inside a word (not $((...)) arithmetic), outside single quotes; plus a flag for backticks."""
    subs, k, n, bad = [], 0, len(word), False
    while k < n:
        c = word[k]
        if c == "\\":
            k += 2
            continue
        if c == "'":
            # single quotes inside double quotes are literal: only skip when not inside "..."
            q = word.find("'", k + 1)
            if _inside_dq(word, k):
                k += 1
                continue
            k = n if q < 0 else q + 1
            continue
        if c == "`":
            bad = True
            k += 1
            continue
        if c == "$" and k + 1 < n and word[k + 1] == "(":
            end = _match_paren(word, k + 1)
            inner = word[k + 2:end]
            if inner.startswith("(") and inner.endswith(")"):
                subs.extend(_substitutions(inner[1:-1])[0])      # arithmetic: look inside for $(...)
            else:
                subs.append(inner)
            k = end + 1
            continue
        k += 1
    return subs, bad


def _strip_quoted(s):
    """s with the CONTENT of every quoted string removed (an assignment named inside a log line is not one)."""
    out, k, n = [], 0, len(s)
    while k < n:
        c = s[k]
        if c == "\\":
            out.append(s[k:k + 2])
            k += 2
            continue
        if c == "'":
            q = s.find("'", k + 1)
            out.append("''")
            k = n if q < 0 else q + 1
            continue
        if c == '"':
            e = _end_dq(s, k)
            out.append('""')
            k = e
            continue
        out.append(c)
        k += 1
    return "".join(out)


def _inside_dq(s, pos):
    inq, k = False, 0
    while k < pos:
        c = s[k]
        if c == "\\":
            k += 2
            continue
        if c == '"':
            inq = not inq
        elif c == "'" and not inq:
            q = s.find("'", k + 1)
            if q < 0 or q >= pos:
                return False
            k = q
        k += 1
    return inq


class Slicer:
    """Builds the side-effect-free slice of a runner and evaluates it in a sandbox."""

    def __init__(self, functions):
        self.functions = set(functions)       # every function the program defines (calls to them are allowed)
        self.dropped = []                     # (first line, reason) for the report
        self.sources = []                     # `. <(f)` placeholders: (index, function name)

    # -- one simple-command list (a header line without its compound parts)
    def commands_safe(self, s):
        toks = _words(s)
        cmd, ok = [], True
        expect_target = False
        for kind, val in toks + [("O", ";")]:
            if expect_target:
                if kind != "W":
                    return False, "a redirection without a target"
                if val not in ("/dev/null", '"/dev/null"') and expect_target != "<<<":
                    return False, f"a redirection to {val}"
                if expect_target == "<<<":
                    subs, bad = _substitutions(val)
                    if bad or not all(self.commands_safe(x)[0] for x in subs):
                        return False, "an unsafe here-string"
                expect_target = False
                continue
            if kind == "P":
                return False, "a process substitution"
            if kind == "O" and val in (">", ">>", "2>", "2>>", "&>", "&>>", "<", "<<<"):
                expect_target = val
                continue
            if kind == "O" and val in ("2>&1", ">&2", "1>&2"):
                continue
            if kind == "O" and val in ("(", ")"):
                return False, "a subshell"
            if kind == "O":
                if val == "&":
                    return False, "a background job"
                good, why = self.simple_safe(cmd)
                if not good:
                    return False, why
                cmd = []
                continue
            cmd.append(val)
        return ok, ""

    def simple_safe(self, words):
        if words and words[0] == "!":
            words = words[1:]
        if not words:
            return True, ""
        i = 0
        for w in words:                       # leading assignments
            if re.match(rf"{_NAME}(\[[^\]]*\])?\+?=", w):
                i += 1
            else:
                break
        for w in words:
            subs, bad = _substitutions(w)
            if bad:
                return False, "backticks"
            for inner in subs:
                good, why = self.commands_safe(inner)
                if not good:
                    return False, f"$({inner[:40]}): {why}"
        if i == len(words):
            return True, ""
        name = words[i]
        if name.startswith("((") or name == "((":
            return True, ""
        if name in ("set",):
            return (len(words) > i + 1 and words[i + 1] == "--"), "set other than set --"
        if name in SAFE_BUILTINS:
            if name == "declare" and any(w.startswith("-") and "f" in w and "F" not in w for w in words[i + 1:]):
                return False, "declare -f"
            return True, ""
        if name in self.functions:
            return True, ""
        if re.match(rf"^{_NAME}\$\{{?{_NAME}\}}?$", name) and any(f.startswith(name.split("$")[0]) for f in self.functions):
            return True, ""                   # phase_$PHASE: called through __rlkv_call (a defined function or nothing)
        if name in SAFE_TOOLS:
            args = words[i + 1:]
            if any(a.startswith("/") and a != "/dev/null" for a in args):
                return False, f"{name} reads an absolute path"
            raw = " ".join(args)
            if name == "sed" and re.search(r"(^|\s)-i", raw):
                return False, "sed -i"
            if name == "awk" and re.search(r"system\(|print[f]?[^;}]*>|getline", raw):
                return False, "awk with output or a command"
            return True, ""
        return False, f"command {name}"

    # -- names a dropped statement would have assigned
    @staticmethod
    def assigned_names(text):
        text = _strip_quoted(text)
        names = set(re.findall(rf"(?:^|[;&|{{(\s])(?:local\s+|export\s+)?({_NAME})(?:\[[^\]]*\])?\+?=", text, re.M))
        for m in re.finditer(r"\bread\s+(?:-\w+\s+)*((?:[A-Za-z_]\w*\s*)+)", text):
            names.update(x for x in m.group(1).split() if re.match(_NAME + "$", x))
        names.update(re.findall(rf"\bfor\s+({_NAME})\s+in\b", text))
        names.update(re.findall(rf"\blocal\s+((?:{_NAME}\s*)+)", text) and [] or [])
        return {n for n in names if n not in ("IFS",)}

    def _drop(self, stmt, why, ind):
        text = "\n".join(stmt)
        self.dropped.append((stmt[0].strip()[:100], why))
        pad = " " * ind
        return [f"{pad}{n}=__UNRESOLVED_{n}__;" for n in sorted(self.assigned_names(text))]

    # -- a block
    def filter_block(self, lines, ind):
        out = []
        for stmt in group_statements(lines, ind):
            out.extend(self.filter_stmt(stmt, ind))
        return out

    def filter_stmt(self, stmt, ind):
        head = stmt[0].strip()
        pad = " " * ind
        # function definitions: always emitted, with a filtered body (say is replaced by the log printer)
        m = re.match(rf"function ({_NAME}) \(\)\s*$", head)
        if m:
            name = m.group(1)
            body = [l for l in stmt[2:-1]] if len(stmt) >= 3 else []
            if name == "say":
                return [f"{pad}function say () {{ printf '{RS}__SAY__{US}%s\\n' \"$*\"; }};"]
            inner = self.filter_block(body, ind + 4)
            close = stmt[-1].strip()
            close = close if close in ("}", "};") else "};"
            return [f"{pad}function {name} () ", f"{pad}{{ "] + (inner or [f"{pad}    :;"]) + [f"{pad}{close}"]
        if head.startswith(("while ", "until ")):
            return self._drop(stmt, "a loop on a condition", ind)
        if head.startswith("( ") or head == "(":
            return self._drop(stmt, "a subshell", ind)
        if head.startswith("if "):
            return self._filter_if(stmt, ind)
        if head.startswith("for "):
            m = re.match(rf"for ({_NAME}) in (.*);$", head) or re.match(rf"for ({_NAME});?$", head)
            words = m.group(2) if m and m.lastindex >= 2 else ""
            good, why = self.commands_safe("echo " + words)
            if not m or not good:
                return self._drop(stmt, f"a for loop over {why or 'its words'}", ind)
            body = [l for l in stmt[1:] if _indent(l) > ind]
            return [stmt[0], f"{pad}do"] + (self.filter_block(body, ind + 4) or [f"{pad}    :;"]) + [stmt[-1]]
        if head.startswith("case "):
            m = re.match(r"case (.*) in\s*$", head)
            good, why = self.commands_safe("echo " + (m.group(1) if m else ""))
            if not m or not good:
                return self._drop(stmt, f"a case on {why}", ind)
            return self._filter_case(stmt, ind)
        src = re.match(rf"(?:\.|source) <\(({_NAME})\);?$", head)
        if src and len(stmt) == 1:
            self.sources.append(src.group(1))
            return [f"{pad}__RLKV_SOURCE_PROC__ {src.group(1)} {len(self.sources) - 1};"]
        # the client launch: env NAME=... $EXTRA <interpreter> bench_client.py ...
        if len(stmt) == 1 and re.search(r"\benv\b", head) and re.search(r"bench_client\.py|\$\{?B\}?ient\.py", head):
            return self._capture(stmt[0], ind)
        # a simple-command list, possibly with { } groups (and-or) spread over several lines
        segs, bodies, cur = [], [], []
        k = 0
        segs.append(stmt[0])
        k = 1
        while k < len(stmt):
            l = stmt[k]
            if _indent(l) == ind and l.strip().startswith("}"):
                bodies.append(cur)
                cur = []
                segs.append(l)
            else:
                cur.append(l)
            k += 1
        if cur:
            bodies.append(cur)
        text = " ".join(s.strip().rstrip("{").rstrip() for s in segs)
        text = re.sub(r"(^|\s)\}", " ", text)
        good, why = self.commands_safe(text)
        if not good:
            return self._drop(stmt, why, ind)
        if len(segs) == 1 and not bodies:
            return [self._neutral(stmt[0])]
        out = [self._neutral(segs[0])]
        for b, closer in zip(bodies, segs[1:] + [None]):
            out.extend(self.filter_block(b, ind + 4) or [f"{pad}    :;"])
            if closer is not None:
                out.append(self._neutral(closer))
        return out

    @staticmethod
    def _neutral(line):
        """A dynamic function name (phase_$PHASE) is called only if it names a defined function."""
        line = re.sub(rf"(^\s*|[;&|]\s*)({_NAME}\$\{{?{_NAME}\}}?)(?=[\s;]|$)", r"\1__rlkv_call \2", line)
        # A failure path is never what happened before a banked arm's client started (the arm ran): `return N` (N > 0)
        # only reports, as `exit` does, so a check whose input was dropped cannot stop the slice short of the launch.
        return re.sub(r"(^|[;&|{]\s*|\s)return\s+[1-9][0-9]*(?=[\s;}]|$)", r"\1__rlkv_ret", line)

    def _filter_if(self, stmt, ind):
        pad = " " * ind
        out, block = [], []
        conds = []
        for l in stmt:
            s = l.strip()
            if _indent(l) == ind and (s.startswith(("if ", "elif ")) or s in ("else", "fi", "fi;") or s.startswith("fi")):
                if block:
                    out.extend(self.filter_block(block, ind + 4) or [f"{pad}    :;"])
                    block = []
                if s.startswith(("if ", "elif ")):
                    m = re.match(r"(?:el)?if (.*); then\s*$", s)
                    if not m:
                        return self._drop(stmt, "an if header that does not parse", ind)
                    conds.append(m.group(1))
                out.append(l)
            else:
                block.append(l)
        for c in conds:
            good, why = self.commands_safe(c)
            if not good:
                return self._drop(stmt, f"an if on {why}", ind)
        return out

    def _filter_case(self, stmt, ind):
        out = [stmt[0]]
        body, k = stmt[1:-1], 0
        pat_ind = ind + 4
        cur = []
        for l in body:
            if _indent(l) == pat_ind and (l.strip().endswith(")") or l.strip() == ";;" or l.strip().startswith(";;")):
                if cur:
                    out.extend(self.filter_block(cur, ind + 8))
                    cur = []
                out.append(l)
            else:
                cur.append(l)
        if cur:
            out.extend(self.filter_block(cur, ind + 8))
        out.append(stmt[-1])
        # bash needs a command (or nothing) between ")" and ";;" -- an empty body is legal
        return out

    def _capture(self, line, ind):
        toks = [v for k, v in _words(line.strip()) if k == "W"]
        try:
            i = toks.index("env")
        except ValueError:
            return self._drop([line], "a client launch without env", ind)
        words, interp = [], None
        for w in toks[i + 1:]:
            if re.match(rf"{_NAME}=", w) or re.match(r"^\$\{?[A-Za-z_]\w*\}?$", w):
                words.append(w)
                continue
            interp = w
            break
        for w in words:
            subs, bad = _substitutions(w)
            if bad or not all(self.commands_safe(x)[0] for x in subs):
                return self._drop([line], "a client launch with an unsafe value", ind)
        pad = " " * ind
        return [f"{pad}__rlkv_capture {json.dumps(interp or '')} " + " ".join(words) + ";"]


PRELUDE = r"""
__rlkv_capture() {
  local __i=$1; shift
  printf '\x1e__CAPTURE__\x1f%s\x1f%s' "${ARM:-}" "$__i"
  local __w; for __w in "$@"; do printf '\x1f%s' "$__w"; done
  printf '\n'
  printf '\x1e__EXPORTS__\x1f%s\n' "$(export -p | tr '\n' '\036')"
}
__rlkv_ret() { printf '\x1e__RETURN__\x1f%s\n' "${FUNCNAME[1]:-}"; return 0; }
__rlkv_call() { declare -F "$1" > /dev/null && "$@"; }
function exit () { printf '\x1e__EXIT__\x1f%s\n' "${1:-0}"; return 0; }
function say () { printf '\x1e__SAY__\x1f%s\n' "$*"; }
"""


def _stub_path(td):
    d = os.path.join(td, ".rlkv_bin")
    os.makedirs(d, exist_ok=True)
    for t in sorted(SAFE_TOOLS):
        src = shutil.which(t)
        if src:
            os.symlink(src, os.path.join(d, t))
    return d


def slice_program(text, functions=None):
    lines = normalize(text)
    if functions is None:
        functions = set(re.findall(rf"^\s*function ({_NAME}) \(\)", "\n".join(lines), re.M))
    sl = Slicer(functions)
    return sl, sl.filter_block(lines, 0)


def run_slice(runner_text, runner_rel, files, args, env, timeout=120, max_depth=3, pins=None, inject=None):
    """Evaluate a runner's slice in a sandbox. files: {relative path: text} of the repo files at the arm's commit that
    the runner may read with a text tool (its own directory). Returns (records, sandbox_root_marker, slicer)."""
    td = tempfile.mkdtemp(prefix="rlkv_slice_")
    try:
        for rel, txt in files.items():
            p = os.path.join(td, rel)
            os.makedirs(os.path.dirname(p), exist_ok=True)
            with open(p, "w") as fh:
                fh.write(txt)
        stub = _stub_path(td)
        all_text = runner_text + "\n" + "\n".join(files.values())
        functions = set(re.findall(rf"^\s*(?:function\s+)?({_NAME})\s*\(\)\s*\{{?", all_text, re.M))
        sl, body = Slicer(functions), None
        body = sl.filter_block(normalize(runner_text), 0)
        # `. <(f)`: run the slice up to the placeholder, print f's output, slice that text and splice it in
        for depth in range(max_depth):
            idx = next((i for i, l in enumerate(body) if l.strip().startswith("__RLKV_SOURCE_PROC__")), None)
            if idx is None:
                break
            fname = body[idx].split()[1]
            prefix = PRELUDE + "\n".join(apply_pins(body[:idx], pins or {})) + f"\n{fname} > {td}/.rlkv_src.sh\nbuiltin exit 0\n"
            _bash(prefix, td, stub, runner_rel, args, env, timeout)
            src_text = open(os.path.join(td, ".rlkv_src.sh")).read() if os.path.exists(os.path.join(td, ".rlkv_src.sh")) else ""
            sub = sl.filter_block(normalize(src_text), 0) if src_text.strip() else [f"__SOURCE_FAILED_{fname}=1;"]
            body = body[:idx] + sub + body[idx + 1:]
        if inject:                       # (regex of a top-level line, text placed before its LAST occurrence)
            rx, text = inject
            idx = max((i for i, l in enumerate(body) if re.match(rx, l)), default=None)
            if idx is not None:
                body = body[:idx] + [text] + body[idx:]
        out = _bash(PRELUDE + "\n".join(apply_pins(body, pins or {})) + "\n", td, stub, runner_rel, args, env, timeout)
        recs = []
        for line in out.split("\n"):
            if line.startswith(RS):
                parts = line[1:].split(US)
                recs.append((parts[0].strip("_"), [x.replace(td, "\x00SB") for x in parts[1:]]))
        return recs, td, sl
    finally:
        shutil.rmtree(td, ignore_errors=True)


def _bash(script, td, stub, runner_rel, args, env, timeout):
    e = {"PATH": stub, "HOME": td, "LANG": "C.UTF-8", "LC_ALL": "C.UTF-8"}
    e.update(env or {})
    r = subprocess.run(["/bin/bash", "--noprofile", "--norc", "-c", script, os.path.join(td, runner_rel)] + list(args),
                       cwd=td, capture_output=True, text=True, timeout=timeout, env=e, stdin=subprocess.DEVNULL)
    return r.stdout


# ============================================================================================ which runner, which session
def stamp_keys(repo, sha):
    """The key tuple stamp() filtered os.environ by, AT THAT COMMIT (tools/ moved into subfolders on 12-04)."""
    for path in ("tools/run/provenance.py", "tools/provenance.py"):
        src = git_show(repo, sha, path)
        if not src:
            continue
        for node in ast.walk(ast.parse(src)):
            if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "keys" for t in node.targets):
                v = node.value
                left = v.left if isinstance(v, ast.BinOp) else v
                return tuple(ast.literal_eval(left)), path
    return None, None


def chain_logs_for(arm, logs):
    """Every chain log (and copy kept aside) with a START or cell line for this arm."""
    hits = []
    pat = re.compile(rf"(=== {re.escape(arm)} START|cell {re.escape(arm)}[: ])")
    for root, dirs, files in os.walk(logs):
        if root.count(os.sep) - logs.count(os.sep) > 1:
            continue
        for f in files:
            if "_chain.log" not in f:
                continue
            p = os.path.join(root, f)
            try:
                with open(p, errors="replace") as fh:
                    if any(pat.search(l) for l in fh):
                        hits.append(p)
            except OSError:
                continue
    return hits


def start_line(chain, arm):
    """(epoch from the nvme= field, the line) of the arm's last START line in a chain log, or (None, line)."""
    best = (None, None)
    for l in open(chain, errors="replace"):
        if f"=== {arm} START" in l:
            m = re.search(r"nvme=(\d{9,})", l)
            best = (int(m.group(1)) if m else None, l.rstrip("\n"))
    return best


def runner_for(repo, sha, arm, chain_names):
    """The runner at `sha` whose chain-log template names one of chain_names (or this arm's session), with args."""
    session = re.match(r"lm_([a-z]+\d)", arm).group(1)
    for path in git_ls(repo, sha, "experiments/") + git_ls(repo, sha, "scripts/"):
        if not re.search(r"/run_[a-z0-9_]+\.sh$|/t\d+[a-z0-9_]*\.sh$", path):
            continue
        txt = git_show(repo, sha, path) or ""
        for m in re.finditer(r"(?:^|[;\s])(?:NETLIB_)?LOG=logs/([A-Za-z0-9_.${}]+_chain\.log)", txt, re.M):
            tpl = m.group(1)
            if "$" not in tpl:
                continue
            rx = "^" + re.sub(r"\\\$\\\{?([A-Za-z_]\w*)\\\}?",
                              lambda mm: (f"(?P<SUFFIX>{re.escape(session)})" if mm.group(1) == "SUFFIX"
                                          else f"(?P<{mm.group(1)}>[a-z0-9]+?)"), re.escape(tpl)) + "$"
            try:
                crx = re.compile(rx)
            except re.error:
                continue
            for name in chain_names:
                mm = crx.match(name)
                if mm and mm.groupdict().get("SUFFIX") == session:
                    return path, txt, mm.groupdict(), name
    return None, None, None, None


def positional_args(normalized, values, defaults):
    """Positional arguments for the runner from its own `NAME=${N...}` lines."""
    pos = {}
    for l in normalized:
        m = re.match(rf"({_NAME})=\$\{{([1-9])(?::?[-?=+][^}}]*)?\}};?$", l)      # top level only (not a function's $1)
        if m:
            pos[int(m.group(2))] = m.group(1)
    if not pos:
        return []
    out = []
    for i in range(1, max(pos) + 1):
        name = pos.get(i)
        out.append(values.get(name) or defaults.get(name) or "")
    return out


def launch_settings(logs, session, t):
    """mode / arms the launcher passed for this session, from logs/t*_launch.log ('gate passed; mode M; sessions ...')."""
    best = None
    for p in sorted(os.listdir(logs)):
        if not re.match(r"t\d+_launch\.log$", p):
            continue
        for l in open(os.path.join(logs, p), errors="replace"):
            m = re.match(r"(\d\d)-(\d\d) (\d\d:\d\d:\d\d) \[t\d+\] gate passed; mode (\w+); sessions ([^;]*);(?: arms ([^;]*);)?", l)
            if not m:
                continue
            ts = time.mktime(time.strptime(f"2026-{m.group(1)}-{m.group(2)} {m.group(3)}", "%Y-%m-%d %H:%M:%S"))
            sess = [s.split() for s in m.group(5).split("|")]
            if ts <= t and any(session in s for s in sess):
                order = next((s[s.index(session) + 1] for s in sess if session in s and s.index(session) + 1 < len(s)), None)
                best = {"mode": m.group(4), "arms": (m.group(6) or "").strip() or None, "order": order,
                        "launch_log": f"logs/{p}: {l.strip()[:120]}"}
    return best


# ============================================================================================ pins from the chain log
def texts_for_loop(rtxt, files):
    """The runner and the library it sources: where the cell loop is."""
    return rtxt


def pins_from_chain(says, chain_lines):
    """Values of unresolved runner variables, read off chain-log lines that the same say() template printed."""
    pins, evid, conflict = {}, {}, set()
    body = [re.sub(r"^\d\d:\d\d:\d\d ", "", l.rstrip("\n")) for l in chain_lines]
    bodyset = set(body)
    for s in says:
        if "__UNRESOLVED_" not in s:
            continue
        parts = re.split(r"(__UNRESOLVED_[A-Za-z_0-9]+?__)", s)
        rx, names = "", []
        for p in parts:
            m = re.match(r"__UNRESOLVED_([A-Za-z_0-9]+?)__$", p)
            if m:
                g = f"g{len(names)}"
                names.append(m.group(1))
                rx += f"(?P<{g}>.+?)"
            else:
                rx += re.escape(p)
        crx = re.compile("^" + rx + "$")
        for b in body:
            mm = crx.match(b)
            if not mm:
                continue
            for i, n in enumerate(names):
                v = mm.group(f"g{i}")
                if n in pins and pins[n] != v:
                    conflict.add(n)
                pins.setdefault(n, v)
                evid.setdefault(n, b)
    for n in conflict:
        pins.pop(n, None)
    return pins, evid, conflict


def apply_pins(text_lines, pins):
    out = []
    for l in text_lines:
        m = re.match(rf"(\s*)({_NAME})=__UNRESOLVED_\2__;$", l)
        if m and m.group(2) in pins:
            out.append(f"{m.group(1)}{m.group(2)}={sh_quote(pins[m.group(2)])};")
        else:
            out.append(l)
    return out


def sh_quote(v):
    return "'" + v.replace("'", "'\\''") + "'"


# ============================================================================================ the engine's banners
# (variable, banner the hook prints when it reads it): the switch is set (and not "0") <=> the banner is in the arm's
# serve log. Checked on the 14 arms with true stamps before it is trusted on the broken ones (VALIDATION).
BANNERS = [
    ("RLKV_TERM_TIMERS", "RLKV: TERM TIMERS ACTIVE"), ("RLKV_SCHED_RULE", "RLKV: SCHED RULE ACTIVE"),
    ("RLKV_SCHED_FAST_SPLIT", "SCHED FAST SPLIT ACTIVE"), ("RLKV_LMCACHE_WAIT_FINISHED", "FINISHED-LOAD WAIT ACTIVE"),
    ("RLKV_SCHED_PROBE_S", "RLKV: SCHED PROBE ACTIVE"), ("RLKV_SCHED_DEVQ_NOPROBE", "SCHED NO PROBE ON A BUSY DRIVE ACTIVE"),
    ("RLKV_SCHED_DEVQ", "SCHED DEVICE QUIET PRICING ACTIVE"), ("RLKV_SCHED_RATE_NOW", "SCHED CURRENT RATE ACTIVE"),
    ("RLKV_SCHED_NET_TIER", "RLKV: SCHED NET TIER ACTIVE"), ("RLKV_PREFETCH_NET", "RLKV: PREFETCH NET ACTIVE"),
    ("RLKV_PREFETCH_NET_BATCH_LOOKUP", "PREFETCH NET BATCH LOOKUP ACTIVE"),
    ("RLKV_SCHED_NET_BATCH_LOOKUP", "SCHED NET BATCH LOOKUP ACTIVE"), ("RLKV_PREFETCH_NET_ROOM_WAIT", "PREFETCH NET ROOM WAIT ACTIVE"),
    ("RLKV_SCHED_NET_SELF_FLAG", "SCHED NET SELF FLAG ACTIVE"), ("RLKV_PREFETCH_WHOLE", "PREFETCH WHOLE HIT ACTIVE"),
    ("RLKV_PREFETCH_READ_BATCH", "PREFETCH READ BATCHES ACTIVE"), ("RLKV_PREFETCH_RR_DEVQ", "PREFETCH RATE RULE QUIET-DRIVE PAY ACTIVE"),
    ("RLKV_PREFETCH_RATE_RULE", "RLKV: PREFETCH RATE RULE ACTIVE"), ("RLKV_PREFETCH_PIN_ACCT", "PREFETCH PINNED MEMORY ACCOUNTING ACTIVE"),
    ("RLKV_PREFETCH_NET_TWIN_GATE", "PREFETCH NET TWIN GATE ACTIVE"), ("RLKV_PREFETCH_NET_FIT_TAIL", "PREFETCH NET FIT TAIL ACTIVE"),
    ("RLKV_SCHED_OFFLINE", "SCHED OFFLINE ESTIMATE ACTIVE"), ("RLKV_PREFETCH_NET_SELF_GATE", "PREFETCH NET SELF GATE ACTIVE"),
    ("RLKV_PREFETCH_JIT", "PREFETCH JUST IN TIME ACTIVE"), ("RLKV_SCHED_CPU_LIVE", "SCHED CPU LIVE ACTIVE"),
    ("RLKV_SCHED_CPU_LIVE_NOW", "SCHED CPU LIVE NOW ACTIVE"),
    ("RLKV_FUSED_COPY_FIX", "RLKV FUSED COPY FIX ACTIVE"), ("RLKV_PREFETCH_AT_ARRIVAL", "PREFETCH AT ARRIVAL ACTIVE"),
    ("RLKV_PREFETCH_LEVERS", "PREFETCH LEVERS ACTIVE"), ("RLKV_PREFETCH_CPU_ROOM", "PREFETCH CPU ROOM ACTIVE"),
    ("RLKV_SCHED_NET_TWIN_OWN", "SCHED NET TWIN AND OWN RATE ACTIVE"),
    ("RLKV_SCHED_NET_TWIN_OR_SELF", "SCHED NET TWIN OR OWN FLAG ACTIVE"),
]
# (variable, regex whose group 1 is the value the hook read)
VALUE_BANNERS = [
    ("RLKV_SCHED_PROBE_S", r"SCHED PROBE ACTIVE probe_s=(\S+)"),
    ("RLKV_SCHED_DEVQ_DEV", r"SCHED DEVICE QUIET PRICING ACTIVE dev=(\S+)"),
    ("RLKV_SCHED_DEVQ_LAT_MS", r"SCHED DEVICE QUIET PRICING ACTIVE dev=\S+ lat_ms=(\S+)"),
    ("RLKV_SCHED_DEVQ_RS_MBPS", r"SCHED DEVICE QUIET PRICING ACTIVE .*? rS_mbps=(\d+)"),
    ("RLKV_SCHED_DEVQ_WS_MS", r"SCHED DEVICE QUIET PRICING ACTIVE .*? wS_ms=(\d+)"),
    ("RLKV_PREFETCH_READ_BATCH", r"PREFETCH READ BATCHES ACTIVE k=(\d+)"),
    ("LMCACHE_MIN_RETRIEVE_TOKENS", r"'min_retrieve_tokens': (\d+)"),
]


def banner_check(env, serve_log):
    """[(variable, problem)] where the reconstructed environment and the engine's banners disagree."""
    if not os.path.exists(serve_log):
        return [("*", f"no {serve_log}")], {}
    txt = open(serve_log, errors="replace").read()
    bad, seen = [], {}
    for var, ban in BANNERS:
        on = env.get(var, "") not in ("", "0")
        has = ban in txt
        if on != has:
            bad.append((var, f"{'set' if on else 'unset'} in the runner's environment, banner '{ban}' {'absent' if on else 'present'}"))
    for var, rx in VALUE_BANNERS:
        vals = set(re.findall(rx, txt))
        if vals:
            seen[var] = vals
        if var in env and vals and len(vals) == 1 and env[var] not in vals and "__UNRESOLVED_" not in env[var]:
            if var == "LMCACHE_MIN_RETRIEVE_TOKENS" or var != "LMCACHE_MIN_RETRIEVE_TOKENS":
                bad.append((var, f"{env[var]} in the runner's environment, the engine read {sorted(vals)}"))
    return bad, seen


# ============================================================================================ one arm
class Context:
    def __init__(self, repo=REPO, main=None):
        self.repo = repo
        self.main = main or _main_checkout(repo)
        self.logs = os.path.join(self.main, "logs")
        self.reflog = reflog(self.main)
        self.keeper = keeper_events(self.logs)
        self.slices = {}
        self.chain_names = sorted({re.sub(r"(_chain\.log).*$", r"\1", f) for f in os.listdir(self.logs) if "_chain.log" in f})


def reconstruct_config(arm, sha, t, ctx):
    """(config or None, env, details) -- the runner's slice at `sha` for this arm."""
    det = {"problems": []}
    chains = chain_logs_for(arm, ctx.logs)
    names = sorted({re.sub(r"(_chain\.log).*$", r"\1", os.path.basename(c)) for c in chains}) or ctx.chain_names
    runner, rtxt, groups, cname = runner_for(ctx.repo, sha, arm, names)
    if not runner:
        det["problems"].append("no runner at this commit names a chain log of this session")
        return None, {}, det
    det["runner"] = f"{runner}@{sha}"
    session = re.match(r"lm_([a-z]+\d)", arm).group(1)
    launch = launch_settings(ctx.logs, session, t) or {}
    det["launch"] = launch.get("launch_log")
    values = dict(groups or {})
    values["SUFFIX"] = session
    if launch.get("order"):
        values["ORDER"] = launch["order"]
    norm = normalize(rtxt)
    args = positional_args(norm, values, {"ORDER": "forward"})
    env = {}
    for name in sorted(set(re.findall(r"RLKV_T\d+_MODE", rtxt))):
        if launch.get("mode") and re.search(rf"\$\{{{name}:-", rtxt):
            env[name] = launch["mode"]
    for name in sorted(set(re.findall(r"RLKV_T\d+_ARMS\b", rtxt))):
        if launch.get("arms") and re.search(rf"\$\{{{name}:-", rtxt):
            env[name] = launch["arms"]
    det["args"], det["session_env"] = args, dict(env)
    d = os.path.dirname(runner)
    files = {p: git_show(ctx.repo, sha, p) or "" for p in git_ls(ctx.repo, sha, d + "/") if p.endswith(".sh")}
    chain_lines = []
    for c in chains:
        chain_lines.extend(open(c, errors="replace").read().splitlines())
    pins, pin_evid = {}, {}
    # The session's own knobs (RLKV_T<task>_*) came from whoever started the launcher: not on file. Each one the runner
    # reads and neither the launcher nor the runner sets is first given a marker; a chain-log line printed by the same
    # say() template then gives its value (the quiet link's rate, the flows, the workload ...). A knob no line shows
    # stays unset (its default) -- the engine's banners check what that leaves.
    texts = rtxt + "\n" + "\n".join(files.values())
    knobs = sorted(set(re.findall(r"RLKV_T\d+_[A-Z0-9_]+", texts)) - set(env))
    knobs = [k for k in knobs if not re.search(rf"(^|[;\s]){k}=", texts, re.M)]
    if chain_lines and knobs:
        envm = dict(env, **{k: f"__UNRESOLVED_{k}__" for k in knobs})
        recs_m = run_slice(rtxt, runner, files, args, envm)[0]
        kp, kev, _kc = pins_from_chain([v[0] for k, v in recs_m if k == "SAY"], chain_lines)
        # a line the slice already prints verbatim with the knob UNSET (its default, e.g. "cells all seven") says
        # nothing about the knob: only a value the unset run cannot explain is taken
        recs_u = run_slice(rtxt, runner, files, args, env)[0]
        says_u = {v[0] for k, v in recs_u if k == "SAY"}
        found = {k: v for k, v in kp.items() if k in knobs and kev.get(k) not in says_u}
        for k in list(found):            # a value that changes nothing the runner prints is its default: left unset
            recs_k = run_slice(rtxt, runner, files, args, dict(env, **{k: found[k]}))[0]
            if {v[0] for kk, v in recs_k if kk == "SAY"} == says_u:
                found.pop(k)
        env.update(found)
        det["session_env_from_chain_log"] = {k: (v, (kev.get(k) or "")[:160]) for k, v in found.items()}
    det["session_env"] = dict(env)
    inject = None
    cap = exports = None
    says = []
    for _round in range(5):
        key = (runner, sha, tuple(args), tuple(sorted(env.items())), tuple(sorted(pins.items())), inject)
        if key not in ctx.slices:
            ctx.slices[key] = run_slice(rtxt, runner, files, args, env, pins=pins, inject=inject)[0::2]
        recs, sl = ctx.slices[key]
        says = [v[0] for k, v in recs if k == "SAY"]
        cap = exports = None
        for i, (k, v) in enumerate(recs):
            if k == "CAPTURE" and v and v[0] == arm:
                cap = v
                exports = next((vv for kk, vv in recs[i + 1:i + 2] if kk == "EXPORTS"), None)
                break
        new, evid, conflict = pins_from_chain(says, chain_lines)
        det.setdefault("pin_conflicts", set()).update(conflict)     # per-arm values (pids...): never pinned
        new = {k: v for k, v in new.items() if k not in pins}
        if not new and not cap and inject is None:
            # the arm is not in the cell list the slice built (a list knob of the session named it): run the runner's
            # own loop over this one cell, of the kind its chain log names -- arm_env / the case map give its switches
            kind = None
            for l in chain_lines:
                m = re.search(rf"cell {re.escape(arm)}: kind (\S+)$", l)
                if m:
                    kind = m.group(1)
            if kind and re.search(r"read -r ARM KIND <<< \"\$C\"", "\n".join(normalize(texts_for_loop(rtxt, files)))):
                inject = (r"^for C in \$LIST;$", f"LIST={sh_quote(arm + '|' + kind)};")
                det["injected_cell"] = f"{arm}|{kind} (the chain log's cell line)"
                continue
        if not new:
            break
        pins.update(new)
        pin_evid.update({k: evid[k] for k in new})
    det["pins"] = {k: (pins[k], (pin_evid.get(k) or "")[:160]) for k in pins}
    if not cap:
        det["problems"].append("the runner's slice never launched this arm's client")
        return None, {}, det
    det["interpreter"] = cap[1]
    # the client's environment: what the runner exported, overridden by the env words of the launch line
    full = {}
    if exports and exports[0]:
        for line in exports[0].split("\x1e"):
            m = re.match(rf"declare -x ({_NAME})=\"(.*)\"$", line)
            if m:
                full[m.group(1)] = m.group(2).replace('\\"', '"').replace("\\$", "$").replace("\\\\", "\\")
    for w in cap[2:]:
        if "=" in w:
            k, v = w.split("=", 1)
            if re.match(_NAME + "$", k):
                full[k] = v
    for k in list(full):
        full[k] = full[k].replace("\x00SB", ctx.main)
    for k in ("PATH", "HOME", "LANG", "LC_ALL", "PWD", "OLDPWD", "SHLVL", "_"):
        full.pop(k, None)
    for k in env:
        full.setdefault(k, env[k])
    # the runner's own log lines, re-rendered, against the chain log
    body = {re.sub(r"^\d\d:\d\d:\d\d ", "", l) for l in chain_lines}
    cell = [s for s in says if re.match(rf"cell {re.escape(arm)}[: ]", s)]
    det["cell_line"] = cell[0] if cell else None
    det["cell_line_in_chain_log"] = bool(cell and cell[0] in body) if chain_lines else None
    plain = [s for s in says if "__UNRESOLVED_" not in s and s.strip()]
    det["say_lines_matched"] = (sum(1 for s in plain if s in body), len(plain)) if chain_lines else None
    if chain_lines and cell and cell[0] not in body:
        det["problems"].append(f"the slice's cell line is not in the chain log: {cell[0][:120]}")
    keys, kpath = stamp_keys(ctx.repo, sha)
    det["keys_from"] = f"{kpath}@{sha}"
    serve = os.path.join(ctx.logs, f"serve_lmcache_{arm}.log")
    bad, seen = banner_check(full, serve)
    # a value nobody could compute: the engine's banner, if it prints exactly that variable
    unresolved = {k: v for k, v in full.items() if "__UNRESOLVED_" in v}
    for k in list(unresolved):
        rx = dict(VALUE_BANNERS).get(k)
        if rx and k in seen and len(seen[k]) == 1:
            full[k] = next(iter(seen[k]))
            det.setdefault("from_banner", {})[k] = full[k]
            unresolved.pop(k)
    bad, _ = banner_check(full, serve)
    det["banner_disagreements"] = bad
    cfg = {k: full[k] for k in keys if k in full}
    still = sorted(k for k, v in cfg.items() if "__UNRESOLVED_" in v)
    if still:
        det["problems"].append(f"unresolved stamped variable(s): {', '.join(still)}")
    if bad:
        det["problems"].append("the engine's banners disagree: " + "; ".join(f"{k}: {w}" for k, w in bad))
    if det["problems"]:
        return None, full, det
    return cfg, full, det


# ============================================================================================ tier
def _findmnt(args, target):
    try:
        return subprocess.run(["findmnt", "-no", args, "--target", target], capture_output=True, text=True,
                              timeout=10).stdout.strip()
    except Exception:
        return ""


def reconstruct_tier(t, full_env, ctx, sha, boot_id, chains):
    """provenance._tier_identity() for the client's RLKV_SSD_DIR as it resolved at the stamp. (tier, sources, unknown)."""
    src, unknown = {}, []
    d = full_env.get("RLKV_SSD_DIR") or "data/ssd_tier"
    dir_abs = d if os.path.isabs(d) else os.path.normpath(os.path.join(ctx.main, d))
    tier = {"dir": dir_abs}
    src["tier.dir"] = ("the client's RLKV_SSD_DIR (config)" if full_env.get("RLKV_SSD_DIR") else
                       "RLKV_SSD_DIR is not in the client's environment (the runner's launch line does not set it): "
                       "stamp() falls back to data/ssd_tier, resolved against the client's working directory (the main "
                       "checkout) -- the drive of the ROOT filesystem, which is what stamp() would have written; this "
                       "arm's KV store was remote (the cache server), not on that drive")
    probe = dir_abs
    while probe and not os.path.exists(probe):
        probe = os.path.dirname(probe)
    dev = _findmnt("SOURCE", probe)
    mnt = _findmnt("TARGET,OPTIONS", probe)
    cur_boot = open("/proc/sys/kernel/random/boot_id").read().strip().replace("-", "")
    if not dev or (boot_id or "").replace("-", "") != cur_boot:
        unknown += ["tier.device", "tier.model", "tier.serial", "tier.drive", "tier.mount", "tier.temp_c"]
        return tier, src, unknown, ["the arm ran in another boot than the current one: its mounts cannot be read now"]
    mounts = boot_mounts(boot_id)
    disk = os.path.basename(dev)
    boot_t0 = min((e[0] for e in mounts), default=None)
    moved = [e for e in mounts if e[1] == disk and boot_t0 is not None and e[0] > boot_t0 + 600]
    notes = []
    if moved:
        unknown += ["tier.device", "tier.mount"]
        notes.append(f"{disk} was mounted/unmounted after boot: {moved[:2]}")
    else:
        tier["device"] = dev
        tier_src = (f"findmnt now; the kernel log of boot {boot_id[:8]} (the arm's, the current one) shows {disk} mounted "
                    f"once at boot and never remounted or unmounted")
        sub = None
        for c in chains:
            for l in open(c, errors="replace"):
                m = re.search(r"substrate PRE-REGISTERED \([^)]*\):.* on (/dev/\S+) (\S+), \d+G free", l)
                if m:
                    sub = (m.group(1), m.group(2), os.path.basename(c))
        if sub and probe.startswith("/mnt/tier"):
            if sub[0] != dev or not mnt.endswith(" " + sub[1]):
                notes.append(f"the chain log's substrate line says {sub[0]} {sub[1]}, findmnt says {dev} / {mnt}")
                unknown += ["tier.device", "tier.mount"]
                tier.pop("device", None)
            else:
                tier_src += f"; agrees with the runner's substrate line in {sub[2]} ({sub[0]} {sub[1]})"
        src["tier.device"] = tier_src
        if "tier.mount" not in unknown and mnt:
            tier["mount"] = mnt
            src["tier.mount"] = "findmnt now (same boot, no remount: see tier.device)"
    if "device" in tier:
        model, serial = disk_identity(dev)
        if model:
            tier["model"] = model
        if serial:
            tier["serial"] = serial
        same = "/sys/class/block and lsblk now: the arm ran in the current boot and the kernel probed its NVMe controllers once, at boot"
        src["tier.model"] = same
        src["tier.serial"] = same if serial else (f"none: lsblk reports no serial for {dev} (a partition), so stamp() "
                                                  f"wrote none either")
        try:
            pk = subprocess.run(["lsblk", "-no", "PKNAME", dev], capture_output=True, text=True, timeout=10).stdout.split()
        except Exception:
            pk = []
        pdisk = "/dev/" + (pk[0] if pk else os.path.basename(dev))
        pmodel, pserial = disk_identity(pdisk)
        name = registry_drive(ctx.repo, sha, pserial, pmodel)
        if name:
            tier["drive"] = name
            src["tier.drive"] = f"tools/drive/tier_ident.sh's rule (serial {pserial} of {pdisk}) against data/arm_substrate.json@{sha}"
        else:
            unknown.append("tier.drive")
        # NOT WRITTEN: the temperature did not reproduce on the validated arms (8 of 14 agree, 2 differ by 1 and 3 C,
        # 4 ambiguous): the row stamp() read as "the last one" is not the row dated last before the stamp. temp_at() stays
        # for the report and the tests; stamp() writes temp_stamp only beside temp_c, so neither is written.
        unknown += ["tier.temp_c", "tier.temp_stamp"]
    return tier, src, unknown, notes


# ============================================================================================ the stamp
def rebuild(arm, ctx, doc=None):
    """(rebuilt provenance dict, report dict). The provenance dict carries only established fields."""
    path = os.path.join(ctx.repo, "results", "prefetch_ceiling", f"{arm}.json")
    doc = doc or json.load(open(path))
    old = (doc.get("summary") or {}).get("provenance") or {}
    rep = {"arm": arm, "problems": [], "notes": []}
    p, src, unknown = {}, {}, []
    tl, tw, why = client_start(arm, ctx.logs, old.get("bank_epoch"))
    if tl is None:
        rep["problems"].append(f"no start time: {why}")
        return None, rep
    ctx.t_loaded = tl
    p["wall_clock"] = time.strftime("%Y-%m-%dT%H:%M:%S%z", time.localtime(tl))
    p["epoch"] = tl
    src["epoch"] = src["wall_clock"] = (f"{why}; an upper bound: stamp() runs just before that line "
                                        f"({LAG_MIN_S}-{LAG_MAX_S} s window; 3.3-3.9 s on the validated arms)")
    scopes = journal_scope(arm) or []
    boot = None
    # the start must follow the arm's engine start (the journal) and its START line (the chain log's nvme= epoch)
    eng = [x[2] for x in scopes if x[2] <= tl]
    if scopes and not eng:
        rep["problems"].append("the client's start precedes every engine start of this arm in the journal")
    elif eng and tl - max(eng) > 1800:
        rep["notes"].append(f"the client started {tl - max(eng):.0f} s after the arm's last engine start")
    for c in chain_logs_for(arm, ctx.logs):
        e, _l = start_line(c, arm)
        if e and not (e - 5 <= tl <= e + 1800):
            rep["notes"].append(f"{os.path.basename(c)}: START at {e}, the client's start {tl - e:+.0f} s from it")
    if len(scopes) >= 1:
        host = {s[0] for s in scopes}
        boots = {s[1] for s in scopes}
        if len(host) == 1:
            p["host"] = host.pop()
            src["host"] = f"the user journal: _HOSTNAME of 'Started rlkv-*-{arm}.scope' (the arm's engine)"
        else:
            unknown.append("host")
        if len(boots) == 1:
            boot = boots.pop()
    else:
        unknown.append("host")
    sha, ssrc = git_sha_at(tl, ctx.reflog)
    if sha:
        p["git_sha"] = sha
        src["git_sha"] = ssrc
        fp = first_parent_sha_at(tl - LAG_MAX_S - 1, ctx.repo)
        if fp and fp != sha:
            rep["notes"].append(f"git_sha: the newest first-parent commit dated before the start is {fp}, the reflog says "
                                f"{sha} (a fast-forward merge brings in commits dated before it reached main)")
    else:
        unknown.append("git_sha")
        rep["notes"].append(f"git_sha: {ssrc}")
    dirty, dsrc = git_dirty_at(tl, ctx.keeper)
    if dirty is not None:
        p["git_dirty"] = dirty
        src["git_dirty"] = dsrc
    else:
        unknown.append("git_dirty")
        rep["notes"].append(f"git_dirty: {dsrc}")
    if boot:
        kernel, loads = boot_kernel_and_driver(boot)
        if kernel:
            p["kernel"] = kernel
            src["kernel"] = f"the kernel log of boot {boot[:8]} (the boot of the arm's engine scope): 'Linux version {kernel}'"
        else:
            unknown.append("kernel")
        before = [v for ts, v in loads if ts <= tl]
        if before and len(set(before)) == 1:
            p["nvidia_driver"] = before[-1]
            src["nvidia_driver"] = (f"the kernel log of boot {boot[:8]}: the NVIDIA module loaded {len(before)} time(s) before "
                                    f"the arm, version {before[-1]} (provenance._nvidia_driver reads the loaded module)")
        else:
            unknown.append("nvidia_driver")
    else:
        unknown += ["kernel", "nvidia_driver"]
    cfg, full, det = (None, {}, {"problems": ["no git_sha"]})
    if sha:
        try:
            cfg, full, det = reconstruct_config(arm, sha, tl, ctx)
        except Exception as e:                                   # a slice that cannot run is an unknown, not a crash
            cfg, full, det = None, {}, {"problems": [f"the slice failed: {e!r}"]}
    rep["config_detail"] = det
    interp = det.get("interpreter") or ".venv/bin/python3"
    ver, vsrc = client_vllm(ctx.main, interp, tl)
    if ver and det.get("interpreter"):
        p["vllm"] = ver
        src["vllm"] = vsrc
    else:
        unknown.append("vllm")
        rep["notes"].append(f"vllm: {vsrc if not ver else 'the client interpreter is not known'}")
    if cfg is not None:
        p["config"] = cfg
        src["config"] = (f"{det.get('runner')} as a side-effect-free slice (launch: {det.get('launch') or 'no launch log line'}; "
                         f"args {det.get('args')}; session env {det.get('session_env')}); keys of {det.get('keys_from')}; "
                         f"cell line in the chain log: {det.get('cell_line_in_chain_log')}; runner log lines re-rendered and "
                         f"found verbatim: {det.get('say_lines_matched')}; engine banners agree"
                         + (f"; read off the chain log: {sorted(det.get('pins', {}))}" if det.get("pins") else "")
                         + (f"; read off the engine banner: {det.get('from_banner')}" if det.get("from_banner") else ""))
    else:
        unknown.append("config")
        rep["problems"].extend(f"config: {x}" for x in det.get("problems", []))
    if cfg is not None:
        chains = chain_logs_for(arm, ctx.logs)
        tier, tsrc, tunk, tnotes = reconstruct_tier(tl, full, ctx, sha, boot, chains)
        p["tier"] = tier
        src.update(tsrc)
        unknown += tunk
        rep["notes"] += [f"tier: {n}" for n in tnotes]
    else:
        unknown.append("tier")
    return finish_stamp(p, src, unknown, old), rep


def finish_stamp(p, src, unknown, old, now=None):
    """Mark a rebuilt stamp as such: never mistakable for one stamp() wrote at the arm's start."""
    p = dict(p)
    p["stamped_at"] = "rebuilt"
    p["rebuilt_at"] = time.strftime("%Y-%m-%dT%H:%M:%S%z", time.localtime(now))
    p["rebuilt_by"] = TOOL
    p["sources"] = dict(src)
    p["unknown"] = sorted(set(unknown))
    if "bank_epoch" in old:
        p["bank_epoch"] = old["bank_epoch"]
    p["original_error"] = old.get("error")
    return p


# ============================================================================================ validation and writing
FIELDS = ["epoch", "wall_clock", "host", "git_sha", "git_dirty", "kernel", "nvidia_driver", "vllm", "config",
          "tier.dir", "tier.device", "tier.model", "tier.serial", "tier.drive", "tier.mount", "tier.temp_c", "tier.temp_stamp"]


def _get(p, f):
    if f.startswith("tier."):
        return (p.get("tier") or {}).get(f[5:])
    return p.get(f)


def compare(true, rebuilt):
    """{field: 'agree' | 'differs: ...' | 'not rebuilt'} for an arm with a true stamp."""
    out = {}
    for f in FIELDS:
        a, b = _get(true, f), _get(rebuilt, f)
        if b is None:
            out[f] = "not rebuilt"
        elif f == "epoch":
            d = float(b) - float(a)
            out[f] = f"agree (+{d:.2f} s, within the window)" if LAG_MIN_S <= d <= LAG_MAX_S else f"differs: {d:+.2f} s"
        elif f == "wall_clock":
            d = time.mktime(time.strptime(b[:19], "%Y-%m-%dT%H:%M:%S")) - time.mktime(time.strptime(a[:19], "%Y-%m-%dT%H:%M:%S"))
            out[f] = f"agree (+{d:.0f} s)" if 0 <= d <= LAG_MAX_S + 1 else f"differs: {d:+.0f} s"
        elif f == "config":
            if a == b and list(a) == list(b):
                out[f] = f"agree ({len(a)} keys, same order)"
            else:
                miss = sorted(set(a) - set(b))
                extra = sorted(set(b) - set(a))
                val = sorted(k for k in set(a) & set(b) if a[k] != b[k])
                out[f] = f"differs: missing {miss} extra {extra} values {[(k, a[k], b[k]) for k in val]}"
        else:
            out[f] = "agree" if a == b else f"differs: true {a!r} rebuilt {b!r}"
    return out


def write_one(path, prov):
    """Replace summary['provenance'] with the rebuilt stamp; refuse anything but the broken stamp; hash-guard."""
    with open(path) as fh:
        doc = json.load(fh)
    old = (doc.get("summary") or {}).get("provenance")
    if not is_broken_stamp(old):
        raise ValueError(f"{path}: its stamp is not the broken one -- refused")
    before = measurement_hash(doc)
    doc["summary"]["provenance"] = prov
    after = measurement_hash(doc)
    if before != after:
        raise ValueError(f"{path}: a measurement would change -- refused")
    tmp = path + ".rebuild.tmp"
    with open(tmp, "w") as fh:
        json.dump(doc, fh, indent=2)
    with open(tmp) as fh:
        check = json.load(fh)
    if measurement_hash(check) != before:
        os.unlink(tmp)
        raise ValueError(f"{path}: the written file's measurements differ -- refused")
    os.replace(tmp, path)
    return before


def broken_arms(repo=REPO):
    d = os.path.join(repo, "results", "prefetch_ceiling")
    out = []
    for f in sorted(os.listdir(d)):
        if not f.endswith(".json") or f.endswith(".partial.json"):
            continue
        try:
            prov = (json.load(open(os.path.join(d, f))).get("summary") or {}).get("provenance")
        except (OSError, ValueError):
            continue
        if is_broken_stamp(prov):
            out.append(f[:-5])
    return out


def _rebuild_worker(job, ctx=None):
    """One arm: (provenance, report). In --validate mode the arm's TRUE stamp is replaced by the broken one first, so
    nothing of it can leak into the rebuild."""
    arm, main_dir, validate = job
    ctx = ctx or Context(main=main_dir)
    path = os.path.join(ctx.repo, "results", "prefetch_ceiling", f"{arm}.json")
    with open(path) as fh:
        doc = json.load(fh)
    if validate:
        true = (doc.get("summary") or {}).get("provenance") or {}
        doc["summary"]["provenance"] = {"error": "ModuleNotFoundError(\"No module named 'provenance'\")",
                                        "stamped_at": "start", "bank_epoch": true.get("bank_epoch")}
    try:
        return rebuild(arm, ctx, doc)
    except Exception as e:                   # an arm that cannot be rebuilt is reported, never half-written
        return None, {"arm": arm, "problems": [f"rebuild failed: {e!r}"], "notes": [], "config_detail": {}}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("arms", nargs="*", help="arms (default: every arm whose stamp is the broken one)")
    ap.add_argument("--validate", action="store_true", help="the arms HAVE true stamps: rebuild blind and compare")
    ap.add_argument("--write", action="store_true", help="apply the rebuilt stamps (dry run otherwise)")
    ap.add_argument("--json", help="write the per-arm report here")
    ap.add_argument("--main", help="the checkout the arms ran from (logs/, .git/logs/HEAD); default: the common dir's parent")
    ap.add_argument("--jobs", type=int, default=1, help="arms rebuilt in parallel (each in its own sandbox)")
    a = ap.parse_args(argv)
    ctx = Context(main=a.main)
    arms = a.arms or ([] if a.validate else broken_arms(ctx.repo))
    reports = []
    done = {}
    if a.jobs > 1:
        from concurrent.futures import ProcessPoolExecutor
        with ProcessPoolExecutor(max_workers=a.jobs) as ex:
            for arm, res in zip(arms, ex.map(_rebuild_worker, [(arm, a.main, a.validate) for arm in arms])):
                done[arm] = res
    for arm in arms:
        path = os.path.join(ctx.repo, "results", "prefetch_ceiling", f"{arm}.json")
        with open(path) as fh:
            doc = json.load(fh)
        true = (doc.get("summary") or {}).get("provenance") or {}
        if a.validate:
            if is_broken_stamp(true) or not true.get("git_sha"):
                print(f"{arm}: has no true stamp to validate against -- skipped")
                continue
            prov, rep = done.get(arm) or _rebuild_worker((arm, a.main, True), ctx)
            rep["compare"] = compare(true, prov or {})
            print(f"== {arm}")
            for f, v in rep["compare"].items():
                print(f"   {f:16s} {v}")
            for x in rep["problems"] + rep["notes"]:
                print(f"   ! {x}")
            reports.append(rep)
            continue
        if not is_broken_stamp(true):
            print(f"{arm}: its stamp is not the broken one -- refused")
            reports.append({"arm": arm, "refused": True})
            continue
        prov, rep = done.get(arm) or rebuild(arm, ctx, doc)
        rep["provenance"] = prov
        print(f"== {arm}: rebuilt {sorted(k for k in (prov or {}) if k not in ('sources', 'unknown'))}")
        print(f"   unknown: {(prov or {}).get('unknown')}")
        for x in rep["problems"] + rep["notes"]:
            print(f"   ! {x}")
        if a.write and prov:
            h = write_one(path, prov)
            rep["measurement_sha256"] = h
            print(f"   written; measurements unchanged (sha256 {h[:16]})")
        reports.append(rep)
    if a.json:
        with open(a.json, "w") as fh:
            json.dump(reports, fh, indent=2, default=str)
    return 0


if __name__ == "__main__":
    sys.exit(main())
