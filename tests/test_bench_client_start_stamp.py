"""bench_client.py's start stamp must import (12-12): tools/ was split into subfolders on 12-04 and the client's `import provenance`
failed quietly from then on -- the arm files of 12-05..12-12 (96) stored only {"error": "ModuleNotFoundError ..."}: no commit, no
switches, no drive serial, and the pairing checks then filed them under the registry's default drive. The client catches any stamp
error on purpose (an arm must never be lost to a stamp), so the failure was silent; this test runs the client's own stamp block."""
import os
import re
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CLIENT = os.path.join(REPO, "bench_client.py")


class TheClientStampsItsStart(unittest.TestCase):
    def test_the_stamp_block_imports_provenance_and_stamps(self):
        src = open(CLIENT).read()
        m = re.search(r"\n    try:\n(        import sys as _sys, os as _os\n.*?start_provenance\[\"stamped_at\"\] = \"start\"\n)", src, re.S)
        self.assertIsNotNone(m, "the client's start-stamp block moved; point this test at it")
        body = "\n".join(l[8:] for l in m.group(1).splitlines())
        ns = {"__file__": CLIENT}
        exec(compile(body, CLIENT, "exec"), ns)       # raises (and fails the test) where the client would store {"error": ...}
        stamp = ns["start_provenance"]
        self.assertNotIn("error", stamp)
        self.assertEqual(stamp.get("stamped_at"), "start")
        self.assertGreater(len(stamp), 3, stamp)


if __name__ == "__main__":
    unittest.main()
