"""T274 (2026-11-28): decision 1 sees each rank's chunks -- lmcache_hook/rlkv_sched_rule.py.

Why (T273's deep dive, results/notes/t273_result_2026-11-28.md, section 2.3): in the busy phases the largest stall was loads of the
"CPU part" that a rank read from the busy SSD while the rule had priced them at the link rate (~17 ms):
  (i)  the CPU chunks counted were ones vLLM's GPU prefix already held (lm_ab2 v request 1208: gpu = 13 chunks, hC 13, hS 13, cut to
       "cpu"; both ranks read the 13 chunks beyond the GPU from the SSD, 11.3 s at 19 MB/s). T194's switch for exactly this,
       RLKV_SCHED_CPU_BEYOND_GPU, was unset in every runner since T206 -- and, turned on, its log line DROPPED the devq / onset fields
       the readers count (a1: fixed here, pinned below);
  (ii) one rank did not hold the chunks in CPU memory (lm_ab1 s request 1204: decision 2 promoted 0 of 13 chunks on TP0, its 2 GB pin
       budget full, and 13 on TP1; TP0 read 5.94 s at 38 MB/s, TP1 0.02 s) -- read_split took ONE rank's counts. RLKV_SCHED_CPU_EVERY_RANK
       (a2, new) counts a chunk as in CPU memory only if every rank holds it there.
Pinned here: the pure split; the side channel with the switch on and off; T273's two requests through the real decision path, as
shipped and fixed; the decision line (one-rank counts kept, the every-rank and beyond-GPU counts beside, devq / onset kept); the effect
gate's checks (T194's no longer blind to decision 2's " pf=1"; T274's); the banner, the stamp, off by default.
"""
import os
import sys
import tempfile
import time
import types
import unittest
import contextlib
import io

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HOOK = os.path.join(REPO, "lmcache_hook")
sys.path.insert(0, HOOK)
sys.path.insert(0, os.path.join(REPO, "tools"))
import _paths  # noqa: E402,F401 -- every tools/* subfolder on sys.path (12-04)
os.environ.setdefault("RLKV_SCHED_DIR", tempfile.mkdtemp())
import rlkv_sched_rule as S  # noqa: E402
import effect_gate as E  # noqa: E402

CH = 256
BPC = 18.4e6          # Qwen3-8B: 144 KB a token x 256 tokens, half a chunk a rank (TP=2)


class TheSplit(unittest.TestCase):
    def test_off_by_default(self):
        self.assertFalse(S.CPU_EVERY_RANK)

    def test_a_chunk_counts_as_in_cpu_only_if_every_rank_holds_it(self):
        # lm_ab1 s 1204: TP0 promoted nothing (pin budget full), TP1 all 13 -> nothing is in CPU on both ranks
        self.assertEqual(S.every_rank_split([[3328, 0, 13], [3328, 13, 0]]), (3328, 0, 13))
        self.assertEqual(S.every_rank_split([[3328, 13, 0], [3328, 0, 13]]), (3328, 0, 13))        # the order does not matter
        # lm_ab2 v 1207: 22 chunks in CPU on one rank, 13 on the other -> 13 in CPU, the other 13 priced as on disk
        self.assertEqual(S.every_rank_split([[6656, 22, 4], [6656, 13, 13]]), (6656, 13, 13))
        # both ranks agree: unchanged
        self.assertEqual(S.every_rank_split([[6656, 13, 13], [6656, 13, 13]]), (6656, 13, 13))
        # one rank only: its own counts
        self.assertEqual(S.every_rank_split([[6656, 26, 0, 1.0]]), (6656, 26, 0))

    def test_the_hit_is_lmcaches_minimum_and_its_chunk_total_is_kept(self):
        # the smaller hit's rank sets the hit and the chunk total; the CPU count never exceeds that total
        self.assertEqual(S.every_rank_split([[6656, 26, 0], [6400, 25, 0]]), (6400, 25, 0))
        self.assertEqual(S.every_rank_split([[6400, 25, 0], [6656, 13, 13]]), (6400, 13, 12))
        hits, c, d = S.every_rank_split([[6400, 25, 0], [6656, 13, 13]])
        self.assertEqual(c + d, 25)
        self.assertEqual(S.every_rank_split([[512, None, None], [512, 2, 0]]), (512, 0, 0))
        self.assertIsNone(S.every_rank_split([]))


class SideChannel(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.saved = (S.DIR, S.KEY, S.STALE_S, S.CPU_EVERY_RANK, dict(S._rates), dict(S._lookups), S._split_names.copy())
        S.DIR, S.KEY, S.STALE_S = self.tmp.name, "t274", 60.0
        S._split_names.update({"t": None, "names": None})
        S._lookups.clear(); S._rates.update({"C": 20e9, "S": 1.2e9, "bytes_per_chunk": BPC})

    def tearDown(self):
        S.DIR, S.KEY, S.STALE_S, S.CPU_EVERY_RANK, rates, look, names = self.saved
        S._rates.update(rates); S._lookups.clear(); S._lookups.update(look); S._split_names.update(names)

    def two_ranks(self, lid, r0, r1):
        S._lookups[lid] = list(r0) + [time.time()]; S.publish("0")
        S._lookups[lid] = list(r1) + [time.time()]; S.publish("1")

    def test_as_shipped_one_ranks_counts(self):
        S.CPU_EVERY_RANK = False
        self.two_ranks("q1", (3584, 0, 14), (3328, 13, 0))         # the smaller hit's rank (TP1) is the one read
        got = S.read_split("q1")
        self.assertEqual(got[:3], (3328, 13, 0))
        self.assertNotIn("one_rank_split", got[3])

    def test_on_every_ranks_counts_and_the_one_rank_kept_for_the_line(self):
        S.CPU_EVERY_RANK = True
        self.two_ranks("q2", (3584, 0, 14), (3328, 13, 0))
        hits, c, d, rates = S.read_split("q2")
        self.assertEqual((hits, c, d), (3328, 0, 13))
        self.assertEqual(tuple(rates["one_rank_split"]), (13, 0, 2))
        self.assertAlmostEqual(rates["r_s_bps"], 1.2e9)               # the rates: the same rank as before

    def test_on_with_one_rank_published(self):
        S.CPU_EVERY_RANK = True
        S._lookups["q3"] = [3328, 13, 0, time.time()]; S.publish("0")
        hits, c, d, rates = S.read_split("q3")
        self.assertEqual((hits, c, d), (3328, 13, 0)); self.assertEqual(tuple(rates["one_rank_split"]), (13, 0, 1))


class FakeClient:
    def __init__(self, hits):
        self.hits = hits; self.reqs_status = {}

    def lookup(self, token_ids, lookup_id, request_configs=None):
        return self.hits


class TheDecisionPath(SideChannel):
    """T273's two requests through _decide_at_lookup, as shipped and with the fix."""

    def setUp(self):
        super().setUp()
        self.saved2 = (S.CPU_BEYOND_GPU, S.DEVQ, S.DEVQ_DEV, dict(S._devq), dict(S._p), S._gate_wait_s, S._pf_note, dict(S._stash),
                       dict(S.stats), dict(S._rates_ts))
        S._gate_wait_s = lambda: 0.0
        S._pf_note = None
        S._p["ema_us"] = 308.0                                        # T273's p on Qwen3, us a token
        S._rates_ts["S"] = time.time()

    def tearDown(self):
        (S.CPU_BEYOND_GPU, S.DEVQ, S.DEVQ_DEV, devq, p, S._gate_wait_s, S._pf_note, stash, stats, rts) = self.saved2
        S._devq.clear(); S._devq.update(devq); S._p.clear(); S._p.update(p); S._stash.clear(); S._stash.update(stash)
        S.stats.clear(); S.stats.update(stats); S._rates_ts.clear(); S._rates_ts.update(rts)
        super().tearDown()

    def decide(self, lid, hits, num_computed, busy_flag=True):
        S._stash["adapter"] = types.SimpleNamespace(config=types.SimpleNamespace(min_retrieve_tokens=0))
        S._stash["num_computed"] = num_computed; S._stash["arrival"] = None
        S.DEVQ, S.DEVQ_DEV = True, "nvme1n1"                         # the drive flag on, its sampler not started: busy (devq=0)
        S._devq.update({"started": True, "quiet": not busy_flag})
        client = FakeClient(hits)
        with contextlib.redirect_stdout(io.StringIO()) as out:
            ret = S._decide_at_lookup(client, client.lookup, list(range(hits + 107)), lid)
        line = [l for l in out.getvalue().splitlines() if l.startswith("RLKV-DEC ")][0]
        return ret, line

    def test_1204_one_rank_without_the_chunks_in_cpu(self):
        """lm_ab1 s 1204 (busy SSD, 38 MB/s a worker): as shipped, TP1's 13 CPU chunks price a 'CPU part' at ~18 ms and it is cut to
        CPU -- TP0 then read them from the SSD for 5.94 s. Counted on every rank, nothing is in CPU on both: recompute (~1 s)."""
        S._rates["S"] = 38e6
        S.CPU_EVERY_RANK = False
        self.two_ranks("rlkv001204", (3584, 0, 14), (3328, 13, 0))
        _, line = self.decide("rlkv001204", 3328, 0)
        self.assertIn("class=cpu", line); self.assertIn(" hC=13 hS=0 ", line); self.assertNotIn(" hCe=", line)
        S.CPU_EVERY_RANK = True
        self.two_ranks("rlkv011204", (3584, 0, 14), (3328, 13, 0))
        ret, line = self.decide("rlkv011204", 3328, 0)
        self.assertIn("class=recompute", line)
        self.assertIn(" hC=13 hS=0 ", line)                           # the one rank's raw counts stay where every reader reads them
        self.assertIn(" devq=0 hCe=0 hSe=13 ranks=2", line)            # the every-rank counts beside, after the drive flag
        self.assertEqual((S.stats["sched_every_rank"], S.stats["sched_every_rank_cpu_chunks"]), (1, 13))

    def test_1208_the_cpu_chunks_were_the_gpus(self):
        """lm_ab2 v 1208 (busy SSD, 19 MB/s): vLLM held 13 chunks, LMCache counted 13 in CPU (those same chunks) and 13 on disk. As
        shipped the 'CPU part' beyond the GPU is priced at ~17 ms and cut to CPU; both ranks read it from the SSD for 11.3 s. With
        T194's switch: no CPU part beyond the GPU -> recompute. And the line keeps the drive flag (a1)."""
        S._rates["S"] = 19e6
        S.CPU_BEYOND_GPU = False
        self.two_ranks("rlkv001208", (6656, 13, 13), (6656, 13, 13))
        _, line = self.decide("rlkv001208", 6656, 3376)
        self.assertIn("class=cpu", line)
        S.CPU_BEYOND_GPU = True
        self.two_ranks("rlkv011208", (6656, 13, 13), (6656, 13, 13))
        _, line = self.decide("rlkv011208", 6656, 3376)
        self.assertIn("class=recompute", line)
        self.assertIn(" hC=13 hS=13 ", line)
        self.assertIn(" devq=0 hCb=0 hSb=13", line)                    # a1: the drive flag is no longer replaced by hCb / hSb

    def test_both_switches_together(self):
        S._rates["S"] = 19e6
        S.CPU_BEYOND_GPU = True; S.CPU_EVERY_RANK = True
        self.two_ranks("rlkv021207", (6656, 22, 4), (6656, 13, 13))   # lm_ab2 v 1207's shape, the GPU holding nothing
        _, line = self.decide("rlkv021207", 6656, 0)
        self.assertRegex(line, r" hC=(22|13) hS=(4|13) ")             # whichever rank was listed first (the hits tie)
        self.assertIn(" devq=0 hCe=13 hSe=13 ranks=2 hCb=13 hSb=13", line)   # T194 applied on top of the every-rank counts
        self.assertIn("class=cpu", line)                              # the 13 chunks both ranks hold are still a real CPU part

    def test_the_onset_field_survives_t194(self):
        """T273's onset mark rides on the same suffix as the drive flag; T194 on must not drop it (the T273 reader counts it)."""
        S._rates["S"] = 19e6
        saved = (S.DEVQ_ONSET,)
        try:
            S.DEVQ_ONSET = True; S.CPU_BEYOND_GPU = True
            S._devq["busy_since"] = time.time() + 3600                # a spell that began after every rate the rank holds
            self.two_ranks("rlkv031208", (6656, 13, 13), (6656, 13, 13))
            _, line = self.decide("rlkv031208", 6656, 3376)
            self.assertIn(" devq=0", line); self.assertIn(" onset=1", line); self.assertIn(" hCb=0 hSb=13", line)
        finally:
            (S.DEVQ_ONSET,) = saved


def gate_text(lines, banner):
    """A rule arm's serve log at 300 requests (tests/test_sched_rule.py's TheEffectGate form) with the switch's banner and its lines."""
    stats = dict(sched_decisions=280, sched_recompute=90, sched_cut_cpu=20, sched_load_all=170, sched_tie=5, sched_split_missing=3,
                 sched_p_us=380, sched_rule_us_max=900, sched_rtt_us_max=3000, sched_every_rank_cpu_chunks=13, sched_beyond_gpu_cpu_chunks=13)
    return ("RLKV: TERM TIMERS ACTIVE\nRLKV: SCHED RULE ACTIVE -- x\nRLKV: LMCACHE MEASURE MODE ACTIVE (x)\nRLKV: %s -- x\n" % banner
            + "\n".join(lines) + "\nRLKV-SCHED " + " ".join(f"{k}={v}" for k, v in stats.items()) + "\n")


def dec(i, gpu=3376, hc=13, hs=13, extra=""):
    return (f"RLKV-DEC req=cmpl-rlkv{i:06d}-0-x L=6763 gpu={gpu} hits=6656 hC={hc} hS={hs} p_us=308 rC_mbps=0 rS_mbps=19 waitS_ms=0 "
            f"cut=0 class=recompute tie=0 t_load_ms=0 t_rec_ms=1010 rtt_us=2000 rule_us=200 devq=0{extra} pf=1 admit_ms=100")


class TheEffectGate(unittest.TestCase):
    def gate(self, text):
        _v, lines = E.judge("arm", text, 300, lmcache=True)
        return "\n".join(lines)

    def test_dec_fields_reads_a_field_anywhere_on_the_line(self):
        t = dec(1, extra=" hCe=13 hSe=13 ranks=2 hCb=0 hSb=13")
        self.assertEqual(E.dec_fields(t, "hCb", "hSb"), [("3376", "13", "13", "0", "13")])
        self.assertEqual(E.dec_fields(t, "hCe", "hSe", "ranks"), [("3376", "13", "13", "13", "13", "2")])
        self.assertEqual(E.dec_fields(dec(1), "hCb", "hSb"), [("3376", "13", "13", "", "")])
        self.assertEqual(E.dec_fields(t, "hC"), [("3376", "13", "13", "13")])   # "hC=" is never read out of "hCe=" / "hCb="

    def test_t194s_check_passes_with_decision_2s_note_after_its_fields(self):
        """Before 11-28 the pattern wanted hCb / hSb right before admit_ms: with decision 2's " pf=1" between them it read 0 lines
        carrying them and would have FAILED a full-system arm with T194 on."""
        txt = gate_text([dec(i, extra=" hCb=0 hSb=13") for i in range(25)], "SCHED CPU PART COUNTED BEYOND THE GPU PREFIX")
        self.assertRegex(self.gate(txt), r"PASS\s+the CPU part is counted beyond the GPU prefix: 25 of 25 decision lines carry hCb / hSb; 25 of 25")

    def test_t274s_check_passes_and_fails(self):
        B = "SCHED CPU PART COUNTED ON EVERY RANK"
        good = gate_text([dec(i, hc=13, hs=0, extra=" hCe=0 hSe=13 ranks=2") for i in range(25)], B)
        out = self.gate(good)
        self.assertRegex(out, r"PASS\s+the CPU part is counted on every rank: 25 of 25 decision lines carry hCe / hSe, 25 of them from two")
        self.assertIn("another rank lowered the CPU count on 25 of 25 decision lines", out)
        self.assertRegex(self.gate(gate_text([dec(i, extra=" hCe=13 hSe=13 ranks=1") for i in range(25)], B)),
                         r"FAIL\s+the CPU part is counted on every rank: 25 of 25 decision lines carry hCe / hSe, 0 of them")
        self.assertRegex(self.gate(gate_text([dec(i) for i in range(25)], B)), r"FAIL\s+the CPU part is counted on every rank: 0 of 25")
        self.assertRegex(self.gate(gate_text([dec(i, hc=0, hs=26, extra=" hCe=13 hSe=13 ranks=2") for i in range(25)], B)),
                         r"FAIL\s+the CPU part is counted on every rank: .* 25 with more CPU chunks")
        self.assertIn("judged from 20", self.gate(gate_text([dec(i, extra=" hCe=13 hSe=13 ranks=2") for i in range(5)], B)))


class TheWiring(unittest.TestCase):
    def test_the_banner_the_stamp_and_the_stats(self):
        with open(os.path.join(HOOK, "rlkv_sched_rule.py")) as fh:
            src = fh.read()
        with open(os.path.join(REPO, "tools", "run", "provenance.py")) as fh:
            prov = fh.read()
        self.assertIn('CPU_EVERY_RANK = os.environ.get("RLKV_SCHED_CPU_EVERY_RANK", "0") == "1"', src)
        self.assertIn("RLKV: SCHED CPU PART COUNTED ON EVERY RANK", src); self.assertIn("if wrapped and CPU_EVERY_RANK:", src)
        self.assertIn('"RLKV_SCHED_CPU_EVERY_RANK"', prov)
        for k in ("sched_every_rank", "sched_every_rank_cpu_chunks"):
            self.assertIn(k, S.stats)
        # the one-rank counts stay the line's hC / hS; the every-rank split comes before T194 and both before the cuts are priced
        self.assertIn("% (lookup_id, L, num_computed, hits, h_c_raw, h_s_raw, p_us,", src)
        self.assertLess(src.index('bg += " hCe=%d hSe=%d ranks=%d"'), src.index('bg += " hCb=%d hSb=%d"'))
        self.assertLess(src.index('bg += " hCb=%d hSb=%d"'), src.index("cut, cls, tie, t_load, t_rec = decide(hits_beyond, h_c, h_s, CHUNK"))
        self.assertNotIn('bg = " hCb=', src)                          # a1: never replaces the drive flag's fields again


if __name__ == "__main__":
    unittest.main()
