"""tools/run/rebuild_provenance.py: the start stamps of the arms whose `import provenance` failed (12-05 .. 12-12),
rebuilt from the evidence the runs left -- tested on synthetic cases.

  * the reconstruction: a runner is evaluated as a side-effect-free SLICE (its commands with effects never run -- a
    sentinel file it tries to delete survives), the client's environment is captured at the launch line, a value the
    slice cannot compute stays an __UNRESOLVED_ marker until a chain-log line printed by the same say() template gives it;
  * the start time, the commit and the tree state from the client log, the reflog and the arm-file keeper's log, each
    refusing to answer when the evidence is ambiguous;
  * the measurement-hash invariant: writing changes summary["provenance"] and nothing else;
  * the marking: "stamped_at": "rebuilt", rebuilt_at / rebuilt_by / sources / unknown / original_error;
  * the refusal: a file whose stamp is not the broken one is never touched;
  * check_pairing, the consumer that compares stamps, says "rebuilt" and never reads a missing git_dirty as dirty.

VALIDATION (12-13, run blind on the 14 arms with true stamps: 10 banked 12-03/12-04 before the split -- tc2 n a e s,
tt1 s e, tt2 s, cl1 s u, cl2 u -- and the 4 of the just-in-time runner banked after the fix, jt1/jt2 h4 j4): see
tools/README.md; the fields that did not reproduce there are not written on the broken arms.
"""
import json
import os
import shutil
import sys
import tempfile
import time
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
import _paths  # noqa: E402,F401 -- every tools/* subfolder on sys.path
import rebuild_provenance as R  # noqa: E402

BROKEN = {"error": "ModuleNotFoundError(\"No module named 'provenance'\")", "stamped_at": "start",
          "bank_epoch": 1796483960.8187108}

RUNNER = r'''#!/bin/bash
SUFFIX=${1:?suffix}; ORDER=${2:-forward}
cd "$(dirname "$0")/../.." || exit 1
LMP=lm_$SUFFIX
LOG=logs/t999_synthetic_${SUFFIX}_chain.log
say() { echo "$(date +%H:%M:%S) $*" >> "$LOG"; }
rm -f "$SENTINEL"                               # a side effect: must never run
echo gone > "$SENTINEL"
find "$(dirname "$SENTINEL")" -name sentinel -delete
eval "rm -f $SENTINEL"
while true; do sleep 1; done                    # a loop on a condition: dropped, never spins
TIER_DEV=$(basename "$(findmnt -no SOURCE --target /mnt/tier)")
say "the tier's device is $TIER_DEV"
TIMERS_ENV="RLKV_TERM_TIMERS=1"
RULE_ENV="RLKV_SCHED_RULE=1 RLKV_SCHED_TIE_FRAC=0.10"
DEVQ_ENV="RLKV_SCHED_DEVQ=1 RLKV_SCHED_DEVQ_DEV=$TIER_DEV"
ENV_A="$TIMERS_ENV"
ENV_X="$TIMERS_ENV $RULE_ENV $DEVQ_ENV"
G_ENV="${ENV_X/RLKV_SCHED_TIE_FRAC=0.10/RLKV_SCHED_TIE_FRAC=0.20}"
lm_arm() {
  local ARM=$1 DISK=$2 EXTRA=${3:-} B='bench_cl'
  tools/run/cool_down.sh auto 1200 "$LOG"
  [ -s "results/$ARM.json" ] || { say "not there"; return 1; }
  env RLKV_SSD_DIR=/mnt/tier/lmcache_disk MAX_NUM_SEQS=4 RLKV_SCHED_KEY=$ARM $EXTRA \
    .venv/bin/python3 "${B}ient.py" --out "results/${ARM}.json" >> "logs/${ARM}.out" 2>&1
}
LIST="${LMP}va|A ${LMP}vx|X ${LMP}vg|G"
for C in $LIST; do
  IFS='|' read -r ARM KIND <<< "$C"
  case "$KIND" in A) E="$ENV_A";; X) E="$ENV_X";; G) E="$G_ENV";; esac
  say "cell $ARM: kind $KIND"
  lm_arm "$ARM" 1 "$E"
done
'''


def _read(path):
    with open(path) as fh:
        return fh.read()


class TestSlice(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.mkdtemp()
        self.sentinel = os.path.join(self.td, "sentinel")
        with open(self.sentinel, "w") as fh:
            fh.write("keep")

    def tearDown(self):
        shutil.rmtree(self.td, ignore_errors=True)

    def _run(self, pins=None):
        rel = "experiments/synthetic/run_synthetic.sh"
        recs, _td, sl = R.run_slice(RUNNER, rel, {rel: RUNNER}, ["sy1"], {"SENTINEL": self.sentinel}, pins=pins, timeout=60)
        return recs, sl

    def test_side_effects_never_run(self):
        recs, sl = self._run()
        self.assertEqual(_read(self.sentinel), "keep", "the slice deleted or wrote the sentinel")
        dropped = " ".join(d[0] for d in sl.dropped)
        for cmd in ("rm -f", "find ", "eval ", "while true", "tools/run/cool_down.sh"):
            self.assertIn(cmd, dropped)
        self.assertNotIn("findmnt", " ".join(v[0] for k, v in recs if k == "SAY"))

    def test_the_client_environment_is_captured_per_arm(self):
        recs, _ = self._run(pins={"TIER_DEV": "nvme1n1"})
        caps = {v[0]: v for k, v in recs if k == "CAPTURE"}
        self.assertEqual(set(caps), {"lm_sy1va", "lm_sy1vx", "lm_sy1vg"})
        x = dict(w.split("=", 1) for w in caps["lm_sy1vx"][2:])
        self.assertEqual(caps["lm_sy1vx"][1], ".venv/bin/python3")
        self.assertEqual(x["RLKV_SCHED_DEVQ_DEV"], "nvme1n1")
        self.assertEqual(x["RLKV_SCHED_KEY"], "lm_sy1vx")
        self.assertEqual(x["RLKV_SCHED_TIE_FRAC"], "0.10")
        g = dict(w.split("=", 1) for w in caps["lm_sy1vg"][2:])
        self.assertEqual(g["RLKV_SCHED_TIE_FRAC"], "0.20", "bash's own ${X/a/b} must be what computes the value")
        a = dict(w.split("=", 1) for w in caps["lm_sy1va"][2:])
        self.assertNotIn("RLKV_SCHED_RULE", a)

    def test_an_uncomputable_value_stays_marked_until_the_chain_log_gives_it(self):
        recs, _ = self._run()
        caps = {v[0]: v for k, v in recs if k == "CAPTURE"}
        x = dict(w.split("=", 1) for w in caps["lm_sy1vx"][2:])
        self.assertEqual(x["RLKV_SCHED_DEVQ_DEV"], "__UNRESOLVED_TIER_DEV__")
        says = [v[0] for k, v in recs if k == "SAY"]
        chain = ["10:00:00 the tier's device is nvme1n1", "10:00:01 cell lm_sy1va: kind A"]
        pins, evid, conflict = R.pins_from_chain(says, chain)
        self.assertEqual(pins, {"TIER_DEV": "nvme1n1"})
        self.assertFalse(conflict)
        # two values for one variable (a per-arm pid, say) are never pinned
        pins, _, conflict = R.pins_from_chain(says, chain + ["10:00:02 the tier's device is nvme0n1"])
        self.assertNotIn("TIER_DEV", pins)
        self.assertIn("TIER_DEV", conflict)

    def test_a_knob_value_may_hold_spaces(self):
        pins, _, _ = R.pins_from_chain(["on/off __UNRESOLVED_RLKV_T280_ONOFF__ s, __UNRESOLVED_RLKV_T280_FLOWS__ flows"],
                                       ["12:00:00 on/off 20 20 s, 8 flows"])
        self.assertEqual(pins, {"RLKV_T280_ONOFF": "20 20", "RLKV_T280_FLOWS": "8"})

    def test_positional_arguments_come_from_the_top_level_only(self):
        norm = ["PHASE=${1:?llama31};", "SUFFIX=${2:?suffix, e.g. b1};", "ORDER=${3:-forward};",
                "function run_cell () ", "{ ", "    LM_CPU_GB=${8:?the tier};", "};"]
        self.assertEqual(R.positional_args(norm, {"PHASE": "llama31", "SUFFIX": "jt1"}, {"ORDER": "forward"}),
                         ["llama31", "jt1", "forward"])

    def test_a_closer_is_a_word_not_a_prefix(self):
        for line in ("do", "done;", "done ) & CS_PID=$!;", "fi;", "else", "elif [ x ]; then", "esac;", "};", "{ "):
            self.assertTrue(R._is_closer(line), line)
        for line in ("find . -delete;", "file=x;", "dones=1;", "doit;", "esacx;"):
            self.assertFalse(R._is_closer(line), line)

    def test_the_cell_lines_are_re_rendered(self):
        recs, _ = self._run()
        says = [v[0] for k, v in recs if k == "SAY"]
        self.assertIn("cell lm_sy1vx: kind X", says)


class TestEvidence(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.td, ignore_errors=True)

    def test_client_start_takes_the_run_that_banked(self):
        arm = "lm_sy1vx_s16b4"
        with open(os.path.join(self.td, f"{arm}.out"), "w") as fh:
            fh.write("2026-12-05 20:00:00,000 INFO loaded 2000 requests; rate=0.10 req/s (Poisson)\n"
                     "Traceback: an attempt that died\n"
                     "2026-12-05 21:00:00,500 INFO loaded 2000 requests; rate=0.10 req/s (Poisson)\n"
                     f"2026-12-05 21:40:00,250 INFO wrote /x/results/prefetch_ceiling/{arm}.json\n")
        wrote = R._ts("2026-12-05 21:40:00,250")
        tl, tw, why = R.client_start(arm, self.td, bank_epoch=wrote + 0.03)
        self.assertAlmostEqual(tl, R._ts("2026-12-05 21:00:00,500"))
        self.assertIn("21:00:00", why)
        tl, _, why = R.client_start(arm, self.td, bank_epoch=wrote + 600)       # the log is not this file's run
        self.assertIsNone(tl)

    def test_git_sha_from_the_reflog_and_its_refusal(self):
        rl = [(1000, "a" * 40, "commit: one"), (2000, "b" * 40, "commit: two"), (3000, "c" * 40, "merge x: Fast-forward")]
        self.assertEqual(R.git_sha_at(2500, rl)[0], "b" * 8)
        self.assertEqual(R.git_sha_at(3100, rl)[0], "c" * 8)
        self.assertIsNone(R.git_sha_at(3003, rl)[0], "an entry inside the start's window must refuse")

    def test_git_dirty_from_the_keeper(self):
        ev = [(0, "up", "arm_file_keeper up"), (10_000, "commit", "committed: x")]
        self.assertIs(R.git_dirty_at(5000, ev)[0], False)
        dirty = ev + [(4940, "dirty", "standing by: ..."), (5000, "dirty", "standing by: ...")]
        self.assertIs(R.git_dirty_at(5000, sorted(dirty))[0], True)
        one_side = ev + [(5030, "dirty", "standing by: ...")]
        self.assertIsNone(R.git_dirty_at(5000, sorted(one_side))[0])
        restarted = ev + [(5010, "up", "arm_file_keeper up")]
        self.assertIsNone(R.git_dirty_at(5000, sorted(restarted))[0])
        self.assertIsNone(R.git_dirty_at(5000, [(0, "up", "x")])[0], "no keeper line after the start: not covered")

    def test_temperature_needs_one_value_in_the_window(self):
        with open(os.path.join(self.td, "nvme_temp.csv"), "w") as fh:
            fh.write("t,nvme0_Composite,nvme0_Sensor_2,nvme1_Composite,nvme1_Sensor_1\n"
                     "990,40,50,47,47\n996,40,50,48,48\n1001,40,50,49,49\n")
        # stamp() ran 2.8 .. 4.5 s before the client's line: at t=1006 that is 1001.5 .. 1003.2, the row in force is 1001
        self.assertEqual(R.temp_at(self.td, "/dev/nvme1n1", 1006.0)[0], 49)
        # at t=1004 (999.5 .. 1001.2) the row 996 (48) or the row 1001 (49) was the last one: not known
        self.assertIsNone(R.temp_at(self.td, "/dev/nvme1n1", 1004.0)[0])
        self.assertEqual(R.temp_at(self.td, "/dev/nvme0n1p2", 1004.0)[0], 40, "the same window, one value: known")


class TestWriting(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.mkdtemp()
        self.path = os.path.join(self.td, "lm_sy1vx_s16b4.json")
        self.doc = {"summary": {"label": "lmcache", "n_ok": 2000, "ttft_mean": 13.137, "provenance": dict(BROKEN)},
                    "results": [{"index": i, "ttft": 1.0 + i, "error": None} for i in range(5)]}
        with open(self.path, "w") as fh:
            json.dump(self.doc, fh, indent=2)

    def tearDown(self):
        shutil.rmtree(self.td, ignore_errors=True)

    def _prov(self):
        return R.finish_stamp({"git_sha": "45ae0a75", "epoch": 1796480250.966, "git_dirty": False},
                              {"git_sha": ".git/logs/HEAD", "epoch": "logs/x.out"}, ["config", "tier"], BROKEN, now=0)

    def test_marking(self):
        p = self._prov()
        self.assertEqual(p["stamped_at"], "rebuilt")
        self.assertEqual(p["rebuilt_by"], "tools/run/rebuild_provenance.py")
        self.assertIn("rebuilt_at", p)
        self.assertEqual(p["original_error"], BROKEN["error"])
        self.assertEqual(p["bank_epoch"], BROKEN["bank_epoch"])
        self.assertEqual(p["unknown"], ["config", "tier"])
        self.assertEqual(set(p["sources"]), {"git_sha", "epoch"})

    def test_measurements_are_untouched(self):
        before = R.measurement_hash(json.loads(_read(self.path)))
        R.write_one(self.path, self._prov())
        after_doc = json.loads(_read(self.path))
        self.assertEqual(R.measurement_hash(after_doc), before)
        self.assertEqual(after_doc["results"], self.doc["results"])
        self.assertEqual({k: v for k, v in after_doc["summary"].items() if k != "provenance"},
                         {k: v for k, v in self.doc["summary"].items() if k != "provenance"})
        self.assertEqual(after_doc["summary"]["provenance"]["stamped_at"], "rebuilt")

    def test_the_hash_sees_a_changed_measurement(self):
        d = json.loads(json.dumps(self.doc))
        d["results"][0]["ttft"] = 9.9
        self.assertNotEqual(R.measurement_hash(d), R.measurement_hash(self.doc))
        d = json.loads(json.dumps(self.doc))
        d["summary"]["n_ok"] = 1999
        self.assertNotEqual(R.measurement_hash(d), R.measurement_hash(self.doc))
        d = json.loads(json.dumps(self.doc))
        d["summary"]["provenance"] = {"anything": 1}
        self.assertEqual(R.measurement_hash(d), R.measurement_hash(self.doc), "provenance is the one key it ignores")

    def test_refuses_a_stamp_that_is_not_the_broken_one(self):
        R.write_one(self.path, self._prov())
        with self.assertRaises(ValueError):                    # already rebuilt: never written twice
            R.write_one(self.path, self._prov())
        for prov in ({"git_sha": "8a045d38", "epoch": 1.0, "stamped_at": "start"},          # a true stamp
                     {"error": "OSError('disk')", "stamped_at": "start"},                    # another failure
                     {"error": BROKEN["error"], "stamped_at": "start", "git_sha": "x"},     # not only the error
                     None, {}):
            self.assertFalse(R.is_broken_stamp(prov), prov)
            d = json.loads(json.dumps(self.doc))
            d["summary"]["provenance"] = prov
            with open(self.path, "w") as fh:
                json.dump(d, fh)
            raw = _read(self.path)
            with self.assertRaises(ValueError):
                R.write_one(self.path, self._prov())
            self.assertEqual(_read(self.path), raw, "a refused file must not change")
        self.assertTrue(R.is_broken_stamp(dict(BROKEN)))

    def test_compare_reads_agreement(self):
        true = {"git_sha": "a", "epoch": 100.0, "wall_clock": "2026-12-04T12:17:57+0800", "config": {"A": "1", "B": "2"}}
        good = {"git_sha": "a", "epoch": 103.7, "wall_clock": "2026-12-04T12:18:01+0800", "config": {"A": "1", "B": "2"}}
        c = R.compare(true, good)
        self.assertTrue(c["git_sha"].startswith("agree"))
        self.assertTrue(c["epoch"].startswith("agree"))
        self.assertTrue(c["config"].startswith("agree"))
        bad = dict(good, config={"B": "2", "A": "1"}, git_sha="b")
        c = R.compare(true, bad)
        self.assertTrue(c["config"].startswith("differs"), "the key ORDER is part of the stamp")
        self.assertTrue(c["git_sha"].startswith("differs"))
        self.assertEqual(R.compare(true, {})["host"], "not rebuilt")


class TestCheckPairingReadsRebuilt(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.td, ignore_errors=True)

    def _arm(self, name, prov):
        p = os.path.join(self.td, f"{name}.json")
        with open(p, "w") as fh:
            json.dump({"summary": {"n_requests": 2, "provenance": prov}, "results": []}, fh)
        return p

    def _flags(self, pa, pb):
        import check_pairing
        out = {}
        check_pairing.check_comparability(pa, pb, lambda k, lvl, msg: out.__setitem__(k, (lvl, msg)))
        return out

    def test_rebuilt_is_named_and_a_missing_dirty_flag_is_not_dirty(self):
        cfg = {"RLKV_SCHED_RULE": "1"}
        a = self._arm("a", {"epoch": 1000.0, "git_sha": "45ae0a75", "config": cfg, "stamped_at": "rebuilt"})
        b = self._arm("b", {"epoch": 1100.0, "git_sha": "45ae0a75", "git_dirty": False, "config": cfg, "stamped_at": "start"})
        f = self._flags(a, b)
        self.assertIn("rebuilt", f["age_gap"][1])
        self.assertEqual(f["code_version"][0], "NOTE", f["code_version"])
        self.assertIn("rebuilt", f["code_version"][1])
        a2 = self._arm("a2", {"epoch": 1000.0, "git_sha": "45ae0a75", "git_dirty": False, "config": cfg, "stamped_at": "rebuilt"})
        f = self._flags(a2, b)
        self.assertEqual(f["code_version"][0], "PASS")
        self.assertIn("(rebuilt stamp)", f["code_version"][1])

    def test_true_stamps_read_as_before(self):
        cfg = {"RLKV_SCHED_RULE": "1"}
        a = self._arm("a", {"epoch": 1000.0, "git_sha": "x1", "git_dirty": True, "config": cfg, "stamped_at": "start"})
        b = self._arm("b", {"epoch": 1100.0, "git_sha": "x1", "git_dirty": False, "config": cfg, "stamped_at": "start"})
        f = self._flags(a, b)
        self.assertEqual(f["code_version"][0], "WARN")
        self.assertIn("(stamped)", f["age_gap"][1])
        self.assertNotIn("rebuilt", f["code_version"][1])


if __name__ == "__main__":
    unittest.main()
