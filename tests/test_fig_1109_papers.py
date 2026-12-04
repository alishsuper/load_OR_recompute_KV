"""The 11-09 folder's papers section (11-05): the three papers Prof. Du shared. Pinned: every figure builds; every curly-quoted span on a
slide is a registered quotation, whole; every registered quotation is in pdftotext output of its PDF (memory: quotes-verified-at-source);
q() refuses an unregistered one; the section sits in the folder's FIGURES."""
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
import _paths  # noqa: E402,F401 -- every tools/* subfolder on sys.path (12-04)
import fig_1109_papers as P  # noqa: E402
import fig_1109 as F  # noqa: E402


def _norm(s):
    return re.sub(r"\s+", " ", s.replace("ﬁ", "fi").replace("ﬂ", "fl")).strip()


class Papers(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp()
        P.main(["x", cls.tmp])
        cls.svgs = {n: open(os.path.join(cls.tmp, "svg", n + ".svg")).read() for n, _ in P.PAPER_FIGURES}

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_the_section_is_in_the_folder(self):
        self.assertEqual([n for n, _ in P.PAPER_FIGURES], ["40_papers_prof_du_shared", "41_waferllm", "42_waferllm_and_our_work", "43_floodgate", "44_slackserve"])
        self.assertTrue(set(P.PAPER_FIGURES) <= set(F.FIGURES))

    def test_q_refuses_an_unregistered_quotation(self):
        with self.assertRaises(SystemExit):
            P.q("a sentence nobody verified in any PDF")

    def test_every_printed_quotation_is_registered(self):
        registered = {_norm(t) for v in P.QUOTES.values() for t in v}
        found = 0
        for name, svg in self.svgs.items():
            flat = _norm(re.sub(r"<[^>]+>", " ", svg).replace("&amp;", "&").replace("&quot;", '"').replace("&#x27;", "'"))
            for span in re.findall("“([^”]+)”", flat):
                if span == "Plummer":                                    # the paper's own pronunciation, a name, not a quotation
                    continue
                found += 1
                self.assertIn(_norm(span), registered, f"{name}: unregistered quotation {span!r}")
        self.assertGreaterEqual(found, 8)

    @unittest.skipUnless(shutil.which("pdftotext") and os.path.isdir(P.PDFS), "needs pdftotext and the gitignored reference_papers/profDushare shelf")
    def test_every_registered_quotation_is_in_the_pdf(self):
        for pdf, quotes in P.QUOTES.items():
            path = os.path.join(P.PDFS, pdf)
            self.assertTrue(os.path.exists(path), pdf)
            txt = _norm(subprocess.run(["pdftotext", path, "-"], capture_output=True, text=True).stdout)
            for t in quotes:
                self.assertIn(_norm(t), txt, f"{pdf}: {t!r}")


if __name__ == "__main__":
    unittest.main()
