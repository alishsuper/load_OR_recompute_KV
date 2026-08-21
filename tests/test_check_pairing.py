import json, os, sys, tempfile, unittest
sys.path.insert(0, "tools")
from check_pairing import check_pair  # noqa: E402


def _write(rows):
    f = tempfile.NamedTemporaryFile("w", suffix=".json", delete=False)
    json.dump({"results": rows}, f); f.close()
    return f.name


def _mk(n, t0=0.0, step=2.0, err_at=(), key="k"):
    rows = []
    t = t0
    for i in range(n):
        r = {"index": i, "prefix_key": f"{key}{i}", "started_at": t,
             "ttft": 1.0, "e2el": 2.0, "output_tokens": 1, "error": None,
             "scheduled_at": t}
        if i in err_at:
            r["error"] = "TimeoutError"; r["ttft"] = None
        rows.append(r); t += step
    return rows


class TestPairingGate(unittest.TestCase):
    def test_clean_pair_passes(self):
        a = _write(_mk(200)); b = _write(_mk(200))
        self.assertEqual(check_pair(a, b)["verdict"], "PASS")

    def test_traversal_divergence_fails(self):
        a = _write(_mk(200, step=2.0))
        b = _write(_mk(200, step=22.0))   # ~66min behind by the end
        res = check_pair(a, b, max_div_min=30.0)
        self.assertEqual(res["verdict"], "FAIL")
        self.assertEqual(res["checks"]["traversal"]["level"], "FAIL")

    def test_stalls_warn(self):
        rows = _mk(200)
        for r in rows[100:]:
            r["started_at"] += 700.0; r["scheduled_at"] += 700.0  # one 700s stall
        a = _write(rows); b = _write(_mk(200))
        res = check_pair(a, b, max_div_min=1e9)  # isolate the stall check
        self.assertEqual(res["checks"]["stalls_A"]["level"], "WARN")

    def test_key_mismatch_fails(self):
        a = _write(_mk(50, key="x")); b = _write(_mk(50, key="y"))
        self.assertEqual(check_pair(a, b)["verdict"], "FAIL")


if __name__ == "__main__":
    unittest.main()
