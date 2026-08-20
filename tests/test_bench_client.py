"""Tests for the load generator, focused on the closed-loop path.

Closed-loop exists to make a scheduler queue MEASURABLE (open-loop bursts
produce one with ~20x the TTFT variance). Two properties carry that:
requests must be issued in index order from a single cursor, so request i's
queue position is a property of the config rather than a race; and exactly
`concurrency` of them may be in flight, or the queue depth is not what the
config claims.
"""
from __future__ import annotations

import asyncio
import unittest
from types import SimpleNamespace
from unittest import mock

import bench_client
from bench_client import RequestResult, run_closed_loop


def make_args(concurrency, n_reqs=20):
    return SimpleNamespace(
        base="http://x", model="m", max_tokens=16, timeout=10.0,
        # out: required since the RLKV_CHECKPOINT_EVERY feature (bench_client
        # derives the checkpoint path from args.out at closed-loop startup).
        concurrency=concurrency, out=""), [{"prefix_key": str(i)} for i in range(n_reqs)]


class TestClosedLoop(unittest.IsolatedAsyncioTestCase):

    async def _run(self, concurrency, n_reqs=20, delay=0.001):
        args, reqs = make_args(concurrency, n_reqs)
        issued: list[int] = []
        inflight = 0
        peak = 0

        async def fake_request(session, base, model, req, index,
                               scheduled_at, t0, max_tokens, timeout):
            nonlocal inflight, peak
            issued.append(index)
            inflight += 1
            peak = max(peak, inflight)
            await asyncio.sleep(delay)
            inflight -= 1
            return RequestResult(index, req["prefix_key"], scheduled_at,
                                 scheduled_at, 0.1, 0.2, 16)

        with mock.patch.object(bench_client, "one_request", fake_request):
            out, duration = await run_closed_loop(None, args, reqs, 0.0)
        return out, issued, peak, duration

    async def test_every_request_issued_exactly_once(self):
        out, issued, _, _ = await self._run(4)
        self.assertEqual(sorted(issued), list(range(20)))
        self.assertEqual([r.index for r in out], list(range(20)))

    async def test_results_are_returned_in_index_order(self):
        """Workers finish out of order; downstream pairing reads by index, and
        anything positional would silently read the wrong request."""
        args, reqs = make_args(4, 8)

        async def fake_request(session, base, model, req, index,
                               scheduled_at, t0, max_tokens, timeout):
            # Later requests finish first, so completion order is reversed.
            await asyncio.sleep(0.01 * (8 - index))
            return RequestResult(index, req["prefix_key"], scheduled_at,
                                 scheduled_at, 0.1, 0.2, 16)

        with mock.patch.object(bench_client, "one_request", fake_request):
            out, _ = await run_closed_loop(None, args, reqs, 0.0)
        self.assertEqual([r.index for r in out], list(range(8)))

    async def test_concurrency_is_respected(self):
        _, _, peak, _ = await self._run(3, n_reqs=30)
        self.assertLessEqual(peak, 3)
        self.assertEqual(peak, 3, "never reached the configured concurrency")

    async def test_issue_order_follows_the_shared_cursor(self):
        """The property that makes pairing valid: request i is the i-th
        issued, every run. Workers may finish in any order, but the cursor
        hands them out in sequence."""
        _, issued, _, _ = await self._run(4, n_reqs=20, delay=0.002)
        self.assertEqual(issued[:4], [0, 1, 2, 3])
        self.assertEqual(issued, sorted(issued))

    async def test_more_workers_than_requests_is_safe(self):
        out, issued, _, _ = await self._run(16, n_reqs=3)
        self.assertEqual(len(out), 3)
        self.assertEqual(sorted(issued), [0, 1, 2])


if __name__ == "__main__":
    unittest.main()
