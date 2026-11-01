"""T102b (2026-09-20): ONE LATCH PER ENGINE, not per worker.

What happened. The first gated Llama-2 arm (lm_g1l_gated, TP=2) latched on rank 1 at 81 priced hits and NEVER on rank 0.
Each rank runs the hook in its own process and prices its own reads; their held service rates froze either side of the
break-even (rank 0: 882 MB/s, rank 1: 847, break-even 873), so rank 1 saw every hit lose and rank 0 saw none. Rank 0 went
on writing every block -- for chunks the engine can only serve when BOTH ranks hold them. Half the write stream, for nothing.

What is pinned here:
  * a rank that latches PUBLISHES a marker; a peer that never lost a hit ADOPTS it on its next offer or priced hit;
  * without a peer's marker an open gate is exactly what it was;
  * the marker is named for the ranks' common parent and that parent's start time, so a recycled pid inherits nothing;
  * markers of dead engines are swept at activation and a live engine's is not;
  * the peer check is rate-limited (one stat per period, not per offer) and a publish failure is counted, never raised;
  * the analysis reports a rank split as INCONCLUSIVE with its reason instead of reading max() as 'latched';
  * the preflight's probe and this file's own children never leave a marker in the real directory.
"""
import os
import shutil
import sys
import tempfile
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
sys.path.insert(0, os.path.join(REPO, "tests"))
import effect_gate  # noqa: E402
import t102_analysis as ta  # noqa: E402
import treatment_preflight as tp  # noqa: E402
from test_t102_gated_admission import BAN, GATED, G_, HIT, drive  # noqa: E402

ACTIVATE = "G._emit = lambda m: out.setdefault('msgs', []).append(m)\n"


def proc_start(pid):
    with open(f"/proc/{pid}/stat") as fh:
        return fh.read().rsplit(")", 1)[1].split()[19]


class SharedLatch(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="rlkv_shared_latch_")
        self.env = dict(GATED, RLKV_LMCACHE_ADMIT_GATE_LATCH_DIR=self.dir, RLKV_LMCACHE_ADMIT_GATE_PEER_PERIOD_S="0")

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def test_the_0920_arm_a_rank_that_never_lost_a_hit_adopts_its_peers_latch(self):
        a = drive(self.env, ACTIVATE + "rate(); lose(60)\n")
        self.assertTrue(a["latched"]); self.assertEqual(a["stats"]["admit_gate_published"], 1)
        self.assertEqual(len(os.listdir(self.dir)), 1, "rank A published exactly one marker")
        # rank B: same parent (this process) = same marker name, as two TP workers under one EngineCore. It never loses.
        b = drive(self.env, ACTIVATE + "rate(); win(90)\nout['first'] = G._admits('new-chunk'); out['second'] = G._admits('new-chunk')\n")
        self.assertTrue(b["latched"], "rank 0 on 09-20: 1 loss in 115 priced hits, never latched, wrote every block")
        self.assertEqual(b["stats"]["admit_gate_latched_by_peer"], 1)
        self.assertEqual(b["stats"]["admit_gate_lose"], 0, "adopted, not decided: this rank saw no losing hit")
        self.assertFalse(b["first"]); self.assertTrue(b["second"])
        self.assertTrue(any("LATCHED ON BY A PEER RANK" in m for m in b.get("msgs", [])))

    def test_an_offer_alone_adopts_the_latch_no_priced_hit_needed(self):
        drive(self.env, "rate(); lose(60)\n")
        b = drive(self.env, "out['first'] = G._admits('c1')\n")
        self.assertTrue(b["latched"]); self.assertFalse(b["first"])
        self.assertEqual(b["stats"]["admit_gate_passthrough"], 0)

    def test_without_a_peers_marker_the_open_gate_is_what_it_was(self):
        b = drive(self.env, "rate(); win(90)\nout['first'] = G._admits('c1')\n")
        self.assertFalse(b["latched"]); self.assertTrue(b["first"])
        self.assertEqual(b["stats"]["admit_gate_passthrough"], 1); self.assertEqual(b["stats"]["admit_gate_latched_by_peer"], 0)
        self.assertEqual(os.listdir(self.dir), [], "an open gate publishes nothing")

    def test_an_ungated_arm_never_looks_for_a_marker_and_never_writes_one(self):
        env = {k: v for k, v in self.env.items() if k != "RLKV_LMCACHE_ADMIT_GATED"}
        open(os.path.join(self.dir, "decoy"), "w").close()
        b = drive(env, "rate(); lose(60)\nout['first'] = G._admits('c1'); out['file'] = G._GATE_LATCH_FILE\n")
        self.assertFalse(b["latched"]); self.assertFalse(b["first"], "plain admission: offer 1 is declined, as in T54/T76")
        self.assertEqual(sorted(os.listdir(self.dir)), ["decoy"])

    def test_the_marker_is_named_for_the_parent_process_and_its_start_time(self):
        b = drive(self.env, "out['file'] = G._GATE_LATCH_FILE; out['ppid'] = os.getppid()\n")
        self.assertEqual(b["ppid"], os.getpid())
        self.assertEqual(b["file"], os.path.join(self.dir, f"rlkv_admit_gate.{os.getpid()}.{proc_start(os.getpid())}"))

    def test_stale_markers_are_swept_at_activation_and_a_live_engines_is_not(self):
        dead = 4194000
        while os.path.exists(f"/proc/{dead}"):
            dead += 1
        live = f"rlkv_admit_gate.{os.getpid()}.{proc_start(os.getpid())}"
        for name in (f"rlkv_admit_gate.{dead}.12345", "rlkv_admit_gate.1.1", live, "rlkv_admit_gate.not-ours", "unrelated"):
            open(os.path.join(self.dir, name), "w").close()
        b = drive(self.env, "out['swept'] = G._gate_sweep_stale()\n")
        self.assertEqual(b["swept"], 2, "the dead pid and the recycled pid (pid 1 with another start time)")
        self.assertEqual(sorted(os.listdir(self.dir)), sorted([live, "rlkv_admit_gate.not-ours", "unrelated"]))

    def test_the_peer_check_is_rate_limited(self):
        slow = dict(self.env, RLKV_LMCACHE_ADMIT_GATE_PEER_PERIOD_S="1000")
        body = ("out['a'] = G._admits('c1')\n"                               # first check: no marker yet
                "open(G._GATE_LATCH_FILE, 'w').close()\n"
                "out['b'] = G._admits('c2')\n")                              # inside the period: not looked at
        b = drive(slow, body)
        self.assertTrue(b["a"]); self.assertTrue(b["b"]); self.assertFalse(b["latched"])
        for f in os.listdir(self.dir):
            os.unlink(os.path.join(self.dir, f))                             # the first rank's marker: start the second case clean
        b = drive(self.env, body)                                            # period 0: adopted on the very next offer
        self.assertTrue(b["a"]); self.assertFalse(b["b"]); self.assertTrue(b["latched"])

    def test_a_publish_failure_is_counted_and_the_rank_is_latched_anyway(self):
        env = dict(self.env, RLKV_LMCACHE_ADMIT_GATE_LATCH_DIR=os.path.join(self.dir, "does", "not", "exist"))
        a = drive(env, "rate(); lose(60)\n")
        self.assertTrue(a["latched"]); self.assertEqual(a["stats"]["admit_gate_publish_failed"], 1)
        self.assertEqual(a["stats"]["admit_gate_published"], 0)


class Hygiene(unittest.TestCase):
    def _markers(self):
        return {f for f in os.listdir("/dev/shm") if f.startswith("rlkv_admit_gate.")} if os.path.isdir("/dev/shm") else set()

    def test_neither_the_preflight_probe_nor_a_default_drive_leaves_a_marker_in_the_real_directory(self):
        before = self._markers()
        env_text = " ".join(f"{k}={v}" for k, v in GATED.items())
        _hdr, stats = tp.lmcache_probe(tp.parse_env(env_text))
        self.assertEqual(stats.get("admit_gate_latched"), 1, stats)
        a = drive(GATED, "rate(); lose(60)\n")
        self.assertTrue(a["latched"])
        self.assertEqual(self._markers(), before)


LINE = ("(%s pid=%d) LMCache WARNING: RLKV-LMCACHE gate stats: wait_decisions=%d wait_defer=%d admit_offers=%d "
        "admit_gate_latched=%d admit_gate_latched_at=%d\n")


class Analysis(unittest.TestCase):
    def test_a_rank_split_is_seen_where_max_said_latched(self):
        text = (LINE % ("Worker_TP1", 11, 81, 27, 4392, 1, 81) + LINE % ("Worker_TP0", 10, 115, 1, 5617, 0, 0)
                + LINE % ("EngineCore", 9, 0, 0, 0, 0, 0))
        self.assertEqual(ta.counters(text)["admit_gate_latched"], 1, "the maximum hides the rank that never latched")
        self.assertEqual(ta.rank_latches(text), {"Worker_TP1:11": True, "Worker_TP0:10": False})
        self.assertTrue(ta.ranks_disagree(text))
        v, d = ta.llama_verdict(+20, True, 640, 2232, ranks_split=True)
        self.assertEqual(v, "INCONCLUSIVE"); self.assertIn("SOME tensor-parallel ranks", d); self.assertIn("T102b", d)

    def test_the_last_line_of_each_rank_decides_and_processes_without_offers_are_ignored(self):
        text = (LINE % ("Worker_TP0", 10, 60, 1, 3000, 0, 0) + LINE % ("Worker_TP1", 11, 81, 30, 4392, 1, 81)
                + LINE % ("Worker_TP0", 10, 84, 1, 4400, 1, 84) + LINE % ("APIServer", 8, 0, 0, 0, 0, 0))
        self.assertFalse(ta.ranks_disagree(text)); self.assertEqual(set(ta.rank_latches(text).values()), {True})
        self.assertFalse(ta.ranks_disagree(LINE % ("EngineCore", 9, 600, 0, 9000, 0, 0)), "TP=1: one process, nothing to disagree with")
        self.assertEqual(ta.llama_verdict(+20, True, 640, 2232)[0], "PASS", "the default is the old signature")

    def test_on_the_real_log_of_0920_if_it_is_still_here(self):
        p = os.path.join(REPO, "logs", "serve_lmcache_lm_g1l_gated.log")
        if not os.path.exists(p):
            self.skipTest("logs/ is not versioned")
        text = open(p, errors="replace").read()
        if "admit_gate_latched_by_peer" in text:
            self.skipTest("the arm was re-run with the fix")
        self.assertTrue(ta.ranks_disagree(text), ta.rank_latches(text))


def rank_line(who, pid, hhmmss, **kv):
    base = dict(gate_calls=1500, wait_decisions=120, wait_defer=60, wait_fetch=60, wait_svc_mbps=850, admit_offers=6000,
                admit_declined=900, admit_stored=5100, admit_gate_shadow=81, admit_gate_lose=30, admit_gate_latched=1,
                admit_gate_latched_at=81, admit_gate_shadow_after=40, admit_gate_lose_after=2)
    base.update(kv)
    return (f"({who} pid={pid}) [2026-09-20 {hhmmss},000] LMCache WARNING: RLKV-LMCACHE gate stats: "
            + " ".join(f"{k}={v}" for k, v in base.items()) + "\n")


OPEN = dict(admit_gate_latched=0, admit_gate_latched_at=0, admit_declined=0, admit_gate_shadow=115, admit_gate_lose=1,
            admit_gate_shadow_after=0, admit_gate_lose_after=0)


class EffectGate(unittest.TestCase):
    def test_a_rank_still_open_a_minute_after_its_peer_latched_fails_the_arm(self):
        text = G_ + BAN + HIT + rank_line("Worker_TP1", 11, "14:34:55") + rank_line("Worker_TP0", 10, "14:36:45", **OPEN)
        self.assertEqual(effect_gate.rank_latch_split(text), ["Worker_TP0:10"])
        v, lines = effect_gate.judge("lm_g1l_gated", text, 600, lmcache=True)
        self.assertEqual(v, "FAIL"); self.assertTrue(any("still open 60 s after a peer latched" in l for l in lines), lines)

    def test_inside_the_stats_period_a_lagging_line_is_not_a_split_and_an_adopted_latch_passes(self):
        lag = G_ + BAN + HIT + rank_line("Worker_TP1", 11, "14:34:55") + rank_line("Worker_TP0", 10, "14:35:15", **OPEN)
        self.assertEqual(effect_gate.rank_latch_split(lag), [])
        both = lag + rank_line("Worker_TP0", 10, "14:36:45", admit_gate_latched_by_peer=1)
        self.assertEqual(effect_gate.rank_latch_split(both), [])
        v, lines = effect_gate.judge("lm_g1l_gated", both, 600, lmcache=True)
        self.assertEqual(v, "PASS", lines); self.assertTrue(any("every rank that sees store offers is latched" in l for l in lines))

    def test_processes_without_offers_and_an_open_gate_everywhere_are_not_a_split(self):
        quiet = rank_line("EngineCore", 9, "14:40:00", admit_offers=0, **{k: v for k, v in OPEN.items() if k != "admit_declined"})
        self.assertEqual(effect_gate.rank_latch_split(rank_line("Worker_TP1", 11, "14:34:55") + quiet), [])
        self.assertEqual(effect_gate.rank_latch_split(rank_line("Worker_TP0", 10, "14:36:45", **OPEN)), [], "nobody latched: Qwen")

    def test_a_rule_that_still_declines_everything_after_the_latch_is_not_called_a_footprint(self):
        """09-20: 183 of 183 priced hits lost AFTER the latch and the note called it 'the fall' -- the held rate was frozen."""
        text = (G_ + BAN + HIT + rank_line("Worker_TP1", 11, "14:34:55", admit_gate_shadow_after=183, admit_gate_lose_after=183)
                + rank_line("Worker_TP0", 10, "14:34:56", admit_gate_shadow_after=183, admit_gate_lose_after=183))
        _v, lines = effect_gate.judge("lm_g1l_gated", text, 900, lmcache=True)
        joined = " ".join(lines)
        self.assertIn("STILL lose (100%)", joined); self.assertIn("stops measuring", joined); self.assertNotIn("the fall is admission", joined)


if __name__ == "__main__":
    unittest.main()
