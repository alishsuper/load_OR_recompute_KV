"""T143 (2026-10-05): the Qwen coin with the tier's files evicted from the page cache -- its runner, launcher and reader.

Pinned, and why:
  * the runner is T137's (the Qwen coin) VERBATIM except its name, two lengths instead of four, and the evictor's lines: a
    self-test on the tier's directory before the session, the evictor started after the tier is cleared and before the engine,
    killed on every way out of the arm, checked by effect at the 300-request milestones, and an arm whose evictor did not
    evict is not banked -- on 10-05 T137's own counters showed the device had served 0-27 % of the SSD bytes its loads read;
  * the launcher waits on T142's marker and from the hold on is T142's launcher;
  * the reader judges the ANCHOR cells only (T137's deep-waiting intervals were +/- 800 to 1,550 ms: the power check T141
    lacked), on hits with SSD chunks, and an arm is valid only if the device read at least 80 % of the SSD bytes the coin
    loaded and the evictor evicted;
  * the evictor's fast page count equals the slow one.
"""
import json
import os
import random
import re
import subprocess
import sys
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
sys.path.insert(0, os.path.join(REPO, "tests"))
import t136_analysis as A  # noqa: E402
import t143_analysis as T  # noqa: E402
import pagecache_evictor as E  # noqa: E402
from test_t136_analysis import engine, make_root, write_arm  # noqa: E402

R, L, R137, L142 = ("scripts/t143_qwen_evicted_coin.sh", "scripts/gated_t143_launch.sh", "scripts/t137_qwen_coin_sweep.sh",
                    "scripts/gated_t142_launch.sh")
KV = 57344


def read(rel):
    with open(os.path.join(REPO, rel)) as fh:
        return fh.read()


def code(text):
    return [l for l in text.splitlines() if not l.startswith("#")]


class TheRunner(unittest.TestCase):
    t = read(R)
    as137 = read(R137).replace("t137_qwen_coin_sweep", "t143_qwen_evicted_coin").replace("T137", "T143").replace("t137", "t143")

    def test_it_is_t137s_runner_except_the_named_lines(self):
        mine, theirs = code(self.t), code(self.as137)
        added = [l for l in mine if l not in theirs]
        dropped = [l for l in theirs if l not in mine]
        self.assertEqual(len(added), 23, "\n".join(added))
        self.assertEqual(len(dropped), 10, "\n".join(dropped))
        joined = "\n".join(added)
        for must in ("pagecache_evictor.py", "EV_PID", "for LEN in s:hiloc4800QS l:hiloc4800; do", "for W in hiloc4800QS hiloc4800; do",
                     "tools/t143_analysis.py", "SUFFIX=${1:?suffix, e.g. k1}"):
            self.assertIn(must, joined)
        self.assertTrue(all("pagecache" in l or "EV_PID" in l or "evictor" in l.lower() or "SELF" in l or "hiloc4800" in l
                            or "t143_analysis" in l or "e.g. k1" in l or "mkdir -p" in l for l in added), "\n".join(added))
        self.assertIn("--unit=rlkv-t143-${ARM}", self.t)

    def test_the_evictor_is_proved_on_the_tier_before_the_session(self):
        t = self.t
        self.assertIn('SELF=$(.venv/bin/python3 tools/pagecache_evictor.py "$LM_DISK_DIR" --selftest 2>&1 | tail -1)', t)
        self.assertIn('case "$SELF" in "PAGECACHE SELFTEST OK"*) say "$SELF";; *) say "ABORT: the evictor cannot get a file out of the page cache', t)
        self.assertLess(t.index("--selftest 2>&1 | tail -1)"), t.index("waiting for 5 quiet minutes"))
        self.assertLess(t.index('mkdir -p "$LM_DISK_DIR"\nSELF='), t.index("--selftest 2>&1 | tail -1)"))

    def test_it_runs_for_the_whole_arm_and_is_killed_on_every_way_out(self):
        t = self.t
        arm = t[t.index("lm_arm() {"):t.index("lm_run() {")]
        start = arm.index('nice -n 10 .venv/bin/python3 tools/pagecache_evictor.py "$LM_DISK_DIR" --period 1 --settle 1.5 --log "logs/pagecache_evictor_${ARM}.log" > /dev/null 2>&1 &\n  EV_PID=$!')
        self.assertLess(arm.index('find "${LM_DISK_DIR:?}" -mindepth 1 -delete'), start, "after the tier is cleared")
        self.assertLess(start, arm.index('say "=== $ARM START'), "before the engine")
        self.assertIn('"logs/pagecache_evictor_${ARM}.log"\n  # T143', arm, "a retry starts with a clean evictor log")
        self.assertIn('return 7; }', arm); self.assertIn('kill "$EV_PID" 2>/dev/null; EV_PID=""; return 7; }', arm)
        end = arm.index('--verify 2>&1 | tail -1); evictor: $(tail -1 "logs/pagecache_evictor_${ARM}.log" 2>/dev/null)"\n  kill "$EV_PID" 2>/dev/null; EV_PID=""')
        self.assertLess(arm.index("client exit"), end); self.assertLess(end, arm.index("kill $WD 2>/dev/null; kill -TERM $SRV"))
        self.assertIn('''EV_PID=""\ntrap 'restore_profile; [ -n "$EV_PID" ] && kill "$EV_PID" 2>/dev/null; rmdir "$LOCK" 2>/dev/null' EXIT''', t)
        self.assertNotIn("local EV_PID", t, "the trap must see it")
        self.assertNotRegex(t, r"pkill[^\n]*pagecache", "killed by pid, never by pattern")

    def test_it_is_verified_by_effect_and_an_arm_without_it_is_not_banked(self):
        arm = self.t[self.t.index("lm_arm() {"):self.t.index("lm_run() {")]
        gate = arm.index('tools/effect_gate.py "$ARM" --at "$EDONE"')
        check = arm.index('grep -qE "total_files=[1-9]" "logs/pagecache_evictor_${ARM}.log" 2>/dev/null || { say "  EVICTOR NOT EVICTING on $ARM at $EDONE requests')
        self.assertLess(gate, check); self.assertLess(check, arm.index("WEDGED"), "inside the milestone block")
        bank = arm.index('the page-cache evictor did not evict -- its loads may be memory copies; not banked"; touch "logs/.effect_fail_${ARM}"; }')
        self.assertLess(arm.index("EFFECT GATE FAILED on $ARM at the end"), bank)
        self.assertLess(bank, arm.index('[ -s "results/prefetch_ceiling/${ARM}.json" ]\n}'))
        self.assertIn('lm_arm "$@" && [ ! -f "logs/.effect_fail_$1" ] && { say "  BANKED $1"', self.t)

    def test_the_bank_condition_fails_without_the_banner_or_without_an_eviction(self):
        t = self.t
        cond = t[t.index('  grep -q "PAGECACHE EVICTOR ACTIVE"'):t.index('  [ -s "results/prefetch_ceiling/${ARM}.json" ]\n}')]
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            os.makedirs(os.path.join(d, "logs"))
            for body, want in (("PAGECACHE EVICTOR ACTIVE on /x\n21:00:00 evicted=3 waiting=0 stuck=0 bytes=9 total_files=3 total_gib=0.01\n", ""),
                               ("PAGECACHE EVICTOR ACTIVE on /x\n", "refused"), ("", "refused"),
                               ("21:00:00 evicted=3 waiting=0 stuck=0 bytes=9 total_files=3 total_gib=0.01\n", "refused"),
                               ("PAGECACHE EVICTOR ACTIVE on /x\n21:00:00 evicted=0 waiting=4 stuck=1 bytes=0 total_files=0 total_gib=0.00\n", "refused")):
                with open(os.path.join(d, "logs", "pagecache_evictor_a.log"), "w") as fh:
                    fh.write(body)
                script = 'ARM=a; say() { echo refused; }\n' + cond
                r = subprocess.run(["bash", "-c", script], cwd=d, capture_output=True, text=True, timeout=30)
                self.assertEqual(r.stdout.strip(), want, body)
                self.assertEqual(os.path.exists(os.path.join(d, "logs", ".effect_fail_a")), want == "refused")
                if want:
                    os.remove(os.path.join(d, "logs", ".effect_fail_a"))

    def test_the_cells_are_t137s_names_for_two_lengths(self):
        t = self.t
        block = t[t.index('LIST=""\nfor LEN in'):t.index('ARMS=""\nfor C in $LIST')]
        for order in ("forward", "reverse"):
            script = f"LMP=lm_k1; ORDER={order}; TIMERS_ENV=; MEASURE_ENV_Q=; RULE_ENV=; COIN_ENV=\nsay() {{ :; }}\n" + block + '\nfor C in $LIST; do echo "$C"; done\n'
            r = subprocess.run(["bash", "-c", script], capture_output=True, text=True, timeout=30)
            got = [l.split("|") for l in r.stdout.split()]
            want = [[c[0], str(c[4]), "stoch_a" if c[3] == "s8" else "stoch_a_w32", c[2]] for c in T.cells("lm_k1")]
            self.assertEqual(got, want if order == "forward" else want[::-1])
        self.assertEqual([c[0] for c in T.cells("lm_k1")],
                         ["lm_k1qs_s8b4", "lm_k1qs_s8b8", "lm_k1qs_s32b4", "lm_k1qs_s32b8", "lm_k1ql_s8b4", "lm_k1ql_s8b8", "lm_k1ql_s32b4", "lm_k1ql_s32b8"])
        self.assertEqual({c[2] for c in T.cells("lm_k1")}, {"hiloc4800QS", "hiloc4800"})


class TheLauncher(unittest.TestCase):
    t = read(L)

    def test_it_waits_on_t142_and_runs_two_sessions(self):
        t = self.t
        self.assertIn('until grep -q "=== T142 FINISHED" logs/t142_launch.log 2>/dev/null; do', t)
        self.assertIn('if grep -qE "=== T142 NOT RUN" logs/t142_launch.log 2>/dev/null; then', t)
        self.assertIn('for SESSION in "k1 149 forward" "k2 150 reverse"; do', t)
        self.assertIn("RUNNER=scripts/t143_qwen_evicted_coin.sh", t); self.assertIn("LOG=$MAIN/logs/t143_launch.log", t)
        self.assertIn('echo "=== T143 FINISHED (worst runner exit $RC_ALL) ===" >> "$LOG"', t)
        self.assertNotIn("git merge", t)

    def test_from_the_hold_on_it_is_t142s_launcher(self):
        mine = self.t[self.t.index("HELD=0"):]
        theirs = read(L142); theirs = theirs[theirs.index("HELD=0"):]
        theirs = (theirs.replace("t142_llama3_coin", "t143_qwen_evicted_coin").replace("T142", "T143").replace("t142", "t143")
                  .replace("the llama-3 coin cells: j1 (seed 143, forward) then j2 (seed 144, reversed)",
                           "the Qwen coin with the page cache evicted: k1 (seed 149, forward) then k2 (seed 150, reversed)")
                  .replace("t143 llama-3 coin cells (j1 seed 143, j2 seed 144)", "t143 qwen evicted coin (k1 seed 149, k2 seed 150)")
                  .replace('"j1 143 forward" "j2 144 reverse"', '"k1 149 forward" "k2 150 reverse"').replace("lm_j1 lm_j2", "lm_k1 lm_k2"))
        self.assertEqual(mine, theirs)


def add_device(root, arm, share=0.95, evictor=True, evicted=True):
    """Give a synthetic coin arm what T143's reader needs: LMCache's retrieve line per loaded hit, the block layer's count, the evictor's log."""
    log = os.path.join(root, "logs", f"serve_lmcache_{arm}.log")
    with open(log) as fh:
        lines = fh.read().splitlines()
    extra, total = [], 0
    for l in lines:
        m = re.search(r"RLKV-DEC req=cmpl-(rlkv\d+)-0 .* hits=(\d+) .*class=coin_load", l)
        if m:
            n = int(m.group(2)); total += n * KV
            extra.append(f"(EngineCore pid=7) [2026-10-06 08:00:00,000] LMCache INFO: [req_id=cmpl-{m.group(1)}-0-abc] Retrieved {n} out of {n} "
                         f"required tokens (from {n} total tokens). size: {n * KV / 2 ** 30:.4f} gb, cost {n * 0.012:.4f} ms, throughput: 4.5 GB/s;")
    with open(log, "w") as fh:
        fh.write("\n".join(lines + extra) + "\n")
    with open(os.path.join(root, "logs", f"device_reads_{arm}.json"), "w") as fh:
        json.dump({"arm": arm, "bytes_read": int(share * total)}, fh)
    if evictor:
        with open(os.path.join(root, "logs", f"pagecache_evictor_{arm}.log"), "w") as fh:
            fh.write("PAGECACHE EVICTOR ACTIVE on /mnt/tier/lmcache_disk (period 1.0s, settle 1.5s)\n"
                     + ("08:01:00 evicted=9 waiting=2 stuck=0 bytes=132120576 total_files=9 total_gib=0.12\n" if evicted else ""))


def write_session(root, prefix, ttft, seed=1, **device):
    for c in T.cells(prefix):
        write_arm(root, c[0], c[2], ttft, seed=seed)
        add_device(root, c[0], **device)


LOAD_WINS = engine(0.30, 100.0, 0.02)       # recompute 300 us/token; a load waits 100 ms and costs 20 us/token
LOAD_LOSES = engine(0.30, 900.0, 0.50)


class TheReader(unittest.TestCase):
    def run_sessions(self, root, prefixes):
        lines, sessions, words = [], [], []
        for p in prefixes:
            word, anchor = T.session(p, root, out=lines.append, with_t137=False)
            words.append(word); sessions.append(anchor)
        return words, sessions, lines

    def test_loading_faster_from_the_device_in_both_sessions_confirms(self):
        root = make_root()
        write_session(root, "lm_k1", LOAD_WINS, seed=1); write_session(root, "lm_k2", LOAD_WINS, seed=2)
        words, sessions, lines = self.run_sessions(root, ("lm_k1", "lm_k2"))
        self.assertEqual(words, ["VALID", "VALID"], lines)
        self.assertTrue(all(set(s) == {("s", 4), ("s", 8), ("l", 4), ("l", 8)} for s in sessions), "the four anchor cells, and only them")
        v, _ = T.verdict(sessions)
        self.assertTrue(v.startswith("CONFIRMS"), v)
        self.assertEqual(sum("[deep waiting: not judged]" in l for l in lines), 8)
        self.assertTrue(any("device share 0.95" in l for l in lines), lines)

    def test_loading_slower_from_the_device_in_both_sessions_refutes(self):
        root = make_root()
        write_session(root, "lm_k1", LOAD_LOSES, seed=1); write_session(root, "lm_k2", LOAD_LOSES, seed=2)
        words, sessions, _ = self.run_sessions(root, ("lm_k1", "lm_k2"))
        self.assertEqual(words, ["VALID", "VALID"])
        self.assertTrue(T.verdict(sessions)[0].startswith("REFUTES"))

    def test_one_session_each_way_is_inconclusive(self):
        root = make_root()
        write_session(root, "lm_k1", LOAD_WINS, seed=1); write_session(root, "lm_k2", LOAD_LOSES, seed=2)
        _, sessions, _ = self.run_sessions(root, ("lm_k1", "lm_k2"))
        self.assertEqual(T.verdict(sessions)[0], "INCONCLUSIVE")

    def test_the_verdict_rule_is_the_registrations(self):
        four = lambda *v: dict(zip((("s", 4), ("s", 8), ("l", 4), ("l", 8)), v))        # noqa: E731
        self.assertTrue(T.verdict([four("below", "below", "below", "open"), four("below", "below", "below", "below")])[0].startswith("CONFIRMS"))
        self.assertEqual(T.verdict([four("below", "below", "open", "open"), four("below", "below", "below", "below")])[0], "INCONCLUSIVE")
        self.assertEqual(T.verdict([four("below", "below", "below", "above"), four("below", "below", "below", "below")])[0], "INCONCLUSIVE")
        self.assertTrue(T.verdict([four("above", "above", "open", "below"), four("above", "open", "above", "open")])[0].startswith("REFUTES"))
        self.assertEqual(T.verdict([four("above", "open", "open", "open"), four("above", "above", "above", "above")])[0], "INCONCLUSIVE")
        self.assertEqual(T.verdict([{("s", 4): "below"}])[0], "INCONCLUSIVE")

    def test_an_arm_the_page_cache_served_is_invalid(self):
        """T137's own arms: device share 0.00-0.27. Such an arm must not enter T143's verdict."""
        root = make_root()
        write_session(root, "lm_k1", LOAD_WINS, share=0.27)
        words, _, lines = self.run_sessions(root, ("lm_k1",))
        self.assertEqual(words, ["INVALID"])
        self.assertTrue(any("(0.27 < 0.8) -- the page cache served the rest" in l for l in lines), lines)

    def test_an_arm_whose_evictor_did_not_evict_is_invalid(self):
        for kw in ({"evictor": False}, {"evicted": False}):
            root = make_root()
            write_session(root, "lm_k1", LOAD_WINS, **kw)
            words, _, lines = self.run_sessions(root, ("lm_k1",))
            self.assertEqual(words, ["INVALID"], kw)
            self.assertTrue(any("the page-cache evictor did not run or evicted nothing" in l for l in lines))

    def test_an_arm_without_device_counters_is_invalid_not_assumed(self):
        root = make_root()
        write_session(root, "lm_k1", LOAD_WINS)
        os.remove(os.path.join(root, "logs", "device_reads_lm_k1qs_s8b4.json"))
        words, _, lines = self.run_sessions(root, ("lm_k1",))
        self.assertEqual(words, ["INVALID"]); self.assertTrue(any("the device share is unknown" in l for l in lines))

    def test_one_session_is_pending_and_the_registration_is_printed_first(self):
        root = make_root()
        write_session(root, "lm_k1", LOAD_WINS)
        r = subprocess.run([sys.executable, os.path.join(REPO, "tools", "t143_analysis.py"), "lm_k1", "--root", root], capture_output=True, text=True, timeout=120)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue(r.stdout.startswith("(T143) REGISTERED 2026-10-05, before any arm ran"))
        self.assertIn("VERDICT: PENDING (one session; the verdict needs both)", r.stdout)

    def test_the_registered_constants(self):
        self.assertEqual((T.MIN_SSD, T.DEVICE_SHARE_FLOOR, T.LENGTHS, T.ANCHOR), (15, 0.8, ("s", "l"), "s8"))
        for phrase in ("at least 3 of the 4 anchor-load", "at least 2 of the 4 anchor-load", "NOT judged", "THE LOADS WERE THE DEVICE'S",
                       "0.0 GB", "20-27 %"):
            self.assertIn(phrase, T.REGISTRATION)
        self.assertIn("T143", read("docs/notes/t143_qwen_evicted_coin_2026-10-05.md"))


class TheEvictorsCount(unittest.TestCase):
    def test_the_fast_count_of_resident_pages_is_the_slow_one(self):
        """10-05: the lab's tier is thousands of files per pass; the count moved from a Python loop to one translate + count.
        mincore defines only each byte's low bit, so bytes with other bits set must count by that bit alone."""
        rng = random.Random(143)
        for n in (0, 1, 4096, 16385):
            raw = bytes(rng.randrange(256) for _ in range(n))
            self.assertEqual(raw.translate(E._LSB).count(1), sum(v & 1 for v in raw))
        self.assertEqual(len(E._LSB), 256)
        src = read("tools/pagecache_evictor.py")
        self.assertIn("bytes(vec).translate(_LSB).count(1) * page", src); self.assertNotIn("sum(v & 1 for v in vec)", src)


if __name__ == "__main__":
    unittest.main()
