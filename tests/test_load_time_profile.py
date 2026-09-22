"""T112 (2026-09-22): a banked arm may not be asked for a level split it cannot give.

`tools/load_time_profile.py` reads three things out of an already-banked arm: the TAIL of LMCache's whole-load time, the rule's
priced wait beside it, and which LEVEL served each load. The third is the one that can go wrong quietly, so most of what is
pinned here is the refusal: an arm whose build carries no finished-load counters must come back NO COUNTERS, a window whose
counter deltas do not add up must type nothing, and a window that moved two buckets must leave its loads untyped rather than
apportion them. The fails_if of the task is "a split inferred from timing alone and reported as measured" -- the last test in
Typing plants exactly that trap (a DRAM-speed load inside a disk window) and requires the tool to follow the counter.

Synthetic logs only; no arm, no engine, no drive."""
import io
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "tools"))
import load_time_profile as p  # noqa: E402
import wait_arm_trace as w  # noqa: E402

FIN = "wait_fin_on=1 wait_fin_samples={s} wait_fin_overlap={o} wait_fin_no_disk={nd}"


def stats(rank="Worker_TP0", *, decisions=0, defer=0, fetch=0, samples=None, no_disk=0, overlap=0, wait_ms=0, rec_ms=0,
          mbps=2000, c_us=300, mode="wait"):
    """One periodic 'gate stats:' line as the hook prints it; samples=None is a build from BEFORE T110 (no finished-load counters)."""
    fin = "" if samples is None else " " + FIN.format(s=samples, o=overlap, nd=no_disk)
    return (f"({rank} pid=1) [2026-09-22 01:00:00,000] LMCache WARNING: RLKV-LMCACHE gate stats: gate_deferred={defer} "
            f"gate_served=1 reads=1 read_bytes=1 gate_mode={mode} gate_cap_bytes=1 wait_decisions={decisions} wait_defer={defer} "
            f"wait_fetch={fetch} wait_cold_fetch=0 wait_svc_mbps={mbps} admit_min_touch=0 wait_last_wait_ms={wait_ms} "
            f"wait_last_recompute_ms={rec_ms} wait_c_us={c_us} mtds_decisions=0{fin}")


def load(tokens, gib, ms, rank="Worker_TP0"):
    return (f"({rank} pid=1) LMCache INFO: [req_id=x] Retrieved {tokens} out of {tokens} required tokens (from {tokens} total "
            f"tokens). size: {gib:.4f} gb, cost {ms:.4f} ms, throughput: 1.0 GB/s;")


ONE_DOC_GIB = 0.8125            # Llama-2 TP=2: 3,328 tokens, 256 KiB per token per rank


class Events(unittest.TestCase):
    def test_loads_and_stats_are_kept_in_log_order_per_rank(self):
        text = "\n".join([load(3328, ONE_DOC_GIB, 100.0, "Worker_TP0"), stats("Worker_TP0", samples=1),
                          load(6656, 1.625, 200.0, "Worker_TP1")])
        ev = p.events(text)
        self.assertEqual([e[0] for e in ev["Worker_TP0"]], ["load", "stats"])
        self.assertEqual(ev["Worker_TP0"][0][1:], (3328, ONE_DOC_GIB * w.GIB, 100.0))
        self.assertEqual([e[0] for e in ev["Worker_TP1"]], ["load"])

    def test_a_line_from_no_rank_is_dropped(self):                     # the API server imports the module and prints zeros
        api = stats("Worker_TP0", samples=1).replace("(Worker_TP0 pid=1)", "(APIServer pid=1)")
        self.assertEqual(p.events(api), {})

    def test_a_load_of_zero_tokens_is_kept_here_because_the_counter_counts_it(self):
        ev = p.events(load(0, 0.0, 0.4))                               # wait_arm_trace drops it; the window identity needs it
        self.assertEqual(ev["Worker_TP0"][0][1], 0)
        self.assertEqual(p.zero_token_loads(ev["Worker_TP0"]), 1)


class Windows(unittest.TestCase):
    def test_a_window_is_the_gap_between_two_stats_lines_and_the_ends_belong_to_none(self):
        seq = p.events("\n".join([load(3328, ONE_DOC_GIB, 1.0), stats(samples=0), load(3328, ONE_DOC_GIB, 2.0),
                                  stats(samples=1), load(3328, ONE_DOC_GIB, 3.0)]))["Worker_TP0"]
        wins = p.windows(seq)
        self.assertEqual(len(wins), 1)
        self.assertEqual([x[3] for x in wins[0][2]], [2.0])            # the first and the last load are outside every window

    def test_no_stats_line_means_no_window(self):
        self.assertEqual(p.windows(p.events(load(3328, ONE_DOC_GIB, 1.0))["Worker_TP0"]), [])


class Counters(unittest.TestCase):
    def test_a_build_without_the_finished_load_counters_is_named_not_guessed(self):
        seq = p.events("\n".join([stats(samples=None), load(3328, ONE_DOC_GIB, 1.0)]))["Worker_TP0"]
        self.assertFalse(p.has_level_counters(seq))
        self.assertIsNone(p.level_counts(seq))

    def test_the_counts_come_from_the_last_stats_line(self):
        seq = p.events("\n".join([stats(samples=1, no_disk=0), stats(samples=39, no_disk=5, overlap=2)]))["Worker_TP0"]
        self.assertEqual(p.level_counts(seq), {"disk": 39, "dram": 5, "overlap": 2})


class JoinTightness(unittest.TestCase):
    def test_a_window_is_tight_when_the_deltas_sum_to_its_loads(self):
        text = "\n".join([stats(samples=0), load(3328, ONE_DOC_GIB, 1.0), load(3328, ONE_DOC_GIB, 2.0), stats(samples=2)])
        self.assertEqual(p.join_is_tight(p.windows(p.events(text)["Worker_TP0"])), (1, 1))

    def test_a_load_counted_in_the_wrong_window_is_caught(self):       # the straddle the whole typing depends on not happening
        text = "\n".join([stats(samples=0), load(3328, ONE_DOC_GIB, 1.0), load(3328, ONE_DOC_GIB, 2.0), stats(samples=1)])
        self.assertEqual(p.join_is_tight(p.windows(p.events(text)["Worker_TP0"])), (1, 0))


class Typing(unittest.TestCase):
    def win(self, *lines):
        return p.windows(p.events("\n".join(lines))["Worker_TP0"])

    def test_a_window_that_moved_one_bucket_types_every_load_in_it(self):
        typed, untyped = p.typed_loads(self.win(stats(samples=0), load(3328, ONE_DOC_GIB, 400.0),
                                                load(3328, ONE_DOC_GIB, 600.0), stats(samples=2)))
        self.assertEqual([x[3] for x in typed["disk"]], [400.0, 600.0])
        self.assertEqual((typed["dram"], typed["overlap"], untyped), ([], [], []))

    def test_a_window_that_moved_two_buckets_types_nothing(self):      # which load was which is not in the log: do not apportion
        typed, untyped = p.typed_loads(self.win(stats(samples=0, no_disk=0), load(3328, ONE_DOC_GIB, 400.0),
                                                load(3328, ONE_DOC_GIB, 30.0), stats(samples=1, no_disk=1)))
        self.assertEqual(sum(len(v) for v in typed.values()), 0)
        self.assertEqual([x[3] for x in untyped], [400.0, 30.0])

    def test_a_window_whose_deltas_do_not_add_up_types_nothing(self):
        typed, untyped = p.typed_loads(self.win(stats(samples=0), load(3328, ONE_DOC_GIB, 400.0),
                                                load(3328, ONE_DOC_GIB, 600.0), stats(samples=1)))
        self.assertEqual(sum(len(v) for v in typed.values()), 0)
        self.assertEqual(len(untyped), 2)

    def test_the_counter_types_the_load_and_the_timing_never_does(self):
        """fails_if of T112: a split inferred from timing alone. A 26 GB/s load inside a window whose ONLY moving counter is
        wait_fin_samples is a disk load that hit the page cache -- the tool must follow the counter and say disk."""
        typed, _ = p.typed_loads(self.win(stats(samples=0), load(3328, ONE_DOC_GIB, 33.0), stats(samples=1)))
        self.assertEqual(len(typed["disk"]), 1)
        self.assertEqual(typed["dram"], [])
        slow, _ = p.typed_loads(self.win(stats(samples=0, no_disk=0), load(3328, ONE_DOC_GIB, 8000.0),
                                         stats(samples=0, no_disk=1)))
        self.assertEqual(len(slow["dram"]), 1)                         # ... and an 8 s load with no disk bytes is still no-disk


class PricedSamples(unittest.TestCase):
    def test_a_window_that_only_fetched_labels_its_snapshot_fetch(self):
        seq = p.events("\n".join([stats(decisions=4, fetch=4, defer=0, samples=0),
                                  stats(decisions=5, fetch=5, defer=0, wait_ms=330, rec_ms=998, samples=0)]))["Worker_TP0"]
        self.assertEqual(p.priced_samples(p.windows(seq)), [(330, 998, "fetch")])

    def test_a_window_that_only_declined_labels_it_decline_and_a_mixed_one_mixed(self):
        dec = p.events("\n".join([stats(decisions=4, fetch=1, defer=3, samples=0),
                                  stats(decisions=5, fetch=1, defer=4, wait_ms=3500, rec_ms=998, samples=0)]))["Worker_TP0"]
        self.assertEqual(p.priced_samples(p.windows(dec))[0][2], "decline")
        mix = p.events("\n".join([stats(decisions=4, fetch=1, defer=3, samples=0),
                                  stats(decisions=6, fetch=2, defer=4, wait_ms=900, rec_ms=998, samples=0)]))["Worker_TP0"]
        self.assertEqual(p.priced_samples(p.windows(mix))[0][2], "mixed")

    def test_a_window_in_which_nothing_was_decided_is_not_a_sample(self):
        seq = p.events("\n".join([stats(decisions=4, fetch=4, wait_ms=330, samples=0),
                                  stats(decisions=4, fetch=4, wait_ms=330, samples=0)]))["Worker_TP0"]
        self.assertEqual(p.priced_samples(p.windows(seq)), [])


class Alignment(unittest.TestCase):
    def test_it_reports_both_attributions_and_asserts_neither(self):
        """The per-decision join would need the snapshot to name the load's tokens. The function only COUNTS the matches on
        each side; the report calls it 'NOT validated' and the caller decides. 998 ms = 3,328 tokens x 300 us."""
        seq = p.events("\n".join([stats(decisions=1, fetch=1, rec_ms=998, samples=0), load(3328, ONE_DOC_GIB, 400.0),
                                  stats(decisions=2, fetch=2, rec_ms=1996, samples=1)]))["Worker_TP0"]
        self.assertEqual(p.alignment_evidence(p.windows(seq), 300), (1, 1, 0))

    def test_a_window_with_more_than_one_load_is_not_evidence_either_way(self):
        seq = p.events("\n".join([stats(decisions=1, rec_ms=998, samples=0), load(3328, ONE_DOC_GIB, 1.0),
                                  load(3328, ONE_DOC_GIB, 2.0), stats(decisions=2, rec_ms=998, samples=2)]))["Worker_TP0"]
        self.assertEqual(p.alignment_evidence(p.windows(seq), 300), (0, 0, 0))


class Verdict(unittest.TestCase):
    def test_an_arm_with_no_counters_at_all_is_not_recoverable(self):
        v, why = p.split_verdict({"Worker_TP0": None, "Worker_TP1": None})
        self.assertEqual(v, "NO COUNTERS")
        self.assertIn("cannot be recovered", why)

    def test_a_loose_join_forbids_typing_even_though_the_counts_stand(self):
        v, why = p.split_verdict({"Worker_TP0": {"checked": 10, "tight": 9, "typed": {"disk": [1]}, "untyped": []}})
        self.assertEqual(v, "COUNTS ONLY")
        self.assertIn("no individual load may be typed", why)

    def test_typing_a_minority_of_loads_is_still_only_a_count_split(self):
        v, _ = p.split_verdict({"E": {"checked": 86, "tight": 86, "typed": {"disk": [1] * 77}, "untyped": [1] * 688}})
        self.assertEqual(v, "COUNTS ONLY")
        v, _ = p.split_verdict({"E": {"checked": 86, "tight": 86, "typed": {"disk": [1] * 80}, "untyped": [1] * 8}})
        self.assertEqual(v, "COUNTS + TIMES")


class Report(unittest.TestCase):
    def test_a_control_arm_gets_its_tail_and_an_explicit_refusal_on_the_level(self):
        text = "\n".join([load(6656, 1.625, float(3000 + 10 * i)) for i in range(w.MIN_LOADS)])
        out = io.StringIO()
        self.assertEqual(p.report(p.profile("lm_f2l_minret", text, c_us=300), out), "NO COUNTERS")
        got = out.getvalue()
        self.assertIn("loads of  6656 tok", got)
        self.assertIn("P99", got)
        self.assertIn("recompute  2.00 s", got)
        self.assertIn("NO COUNTERS", got)

    def test_a_rule_arm_prints_the_priced_wait_beside_the_load_and_says_it_is_not_per_request(self):
        lines = [stats(decisions=1, fetch=1, samples=0)]
        for i in range(w.MIN_LOADS):
            lines += [load(3328, ONE_DOC_GIB, 400.0 + i),
                      stats(decisions=2 + i, fetch=2 + i, wait_ms=330, rec_ms=998, samples=i + 1)]
        out = io.StringIO()
        self.assertEqual(p.report(p.profile("lm_f2l_fin", "\n".join(lines), c_us=300), out, show_align=True), "COUNTS + TIMES")
        got = out.getvalue()
        self.assertIn("NOT joinable to a request", got)
        self.assertIn("window fetch", got)
        self.assertIn("NOT validated", got)
        self.assertIn("typed disk", got)


if __name__ == "__main__":
    unittest.main()
