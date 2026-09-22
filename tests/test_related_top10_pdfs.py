"""The ten closest works keep their PDFs in reference_papers/top10/ (user proposal, 2026-09-02).

The folder is gitignored, so the tracked registry (data/related_top10.json)
is the index: every work names its `pdf` and a `title_key` that page 1 must
contain.  The title check is the point -- a wrong paper filed under the
right name is the failure that nearly happened when the Bayesian multi-tier
PDF was mistaken for PBKV.
"""
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "tools"))
import top10_pdfs  # noqa: E402

REG = json.loads((REPO / "data" / "related_top10.json").read_text())


class RegistryContract(unittest.TestCase):
    """Runs everywhere, PDFs or not."""

    def test_every_top10_work_declares_pdf_and_title_key(self):
        """Every PAPER row. A shipped row (09-22) has no paper and pins a commit instead; ShippedWorksPinACommit audits those,
        and test_shipped_rows_do_not_silently_leave_the_shelf_check stops a paper being relabelled to dodge this."""
        for w in REG["works"]:
            if w.get("source_kind") == "shipped":
                continue
            self.assertTrue(w.get("pdf"), f"#{w['rank']} {w['name']}: no pdf")
            self.assertTrue(w.get("title_key"), f"#{w['rank']} {w['name']}: no title_key")

    def test_pdfs_live_directly_in_the_folder_with_note_style_names(self):
        for w in REG["works"]:
            if w.get("source_kind") == "shipped":
                continue
            self.assertTrue(w["pdf"].startswith("reference_papers/top10/"), w["pdf"])
            name = Path(w["pdf"]).name
            self.assertNotIn("/", w["pdf"][len("reference_papers/top10/"):], w["pdf"])
            self.assertRegex(name, r"^[a-z0-9]+(-[a-z0-9]+)*-[a-z0-9.\-]+\.pdf$",
                             f"{name}: use <slug>-<id>.pdf like docs/analysis/reference_notes/")

    def test_pdf_paths_are_unique(self):
        paths = [e["pdf"] for e in top10_pdfs.entries(REG)]
        self.assertEqual(len(paths), len(set(paths)), paths)

    def test_registry_states_that_evicted_pdfs_stay(self):
        rule = REG.get("_pdfs", "")
        self.assertIn("STAYS", rule)
        self.assertIn("_displaced", rule)

    def test_readme_lists_every_entry(self):
        text = top10_pdfs.readme(REG)
        for e in top10_pdfs.entries(REG):
            self.assertIn(Path(e["pdf"]).name, text)


@unittest.skipUnless(top10_pdfs.FOLDER.is_dir(), "reference_papers/top10 is gitignored; absent in a fresh clone")
class ShelfMatchesRegistry(unittest.TestCase):

    def test_every_registered_pdf_is_present_and_is_the_right_paper(self):
        ps = top10_pdfs.problems(REG)
        self.assertEqual(ps, [], "\n".join(ps))


@unittest.skipUnless(shutil.which("pdftotext") and top10_pdfs.FOLDER.is_dir(), "needs pdftotext and the shelf")
class CheckerIsNotVacuous(unittest.TestCase):
    """Plant a wrong paper under a right name and make sure the checker names it."""

    def test_wrong_paper_under_right_name_is_reported(self):
        a, b = REG["works"][0], REG["works"][1]
        with tempfile.TemporaryDirectory() as td:
            shutil.copy(top10_pdfs.FOLDER / Path(a["pdf"]).name, Path(td) / Path(b["pdf"]).name)
            reg = {"works": [dict(b)], "_displaced": []}
            ps = top10_pdfs.problems(reg, folder=td)
        self.assertEqual(len(ps), 1, ps)
        self.assertIn("wrong paper", ps[0])
        self.assertIn(b["title_key"], ps[0])

    def test_missing_file_is_reported(self):
        with tempfile.TemporaryDirectory() as td:
            reg = {"works": [dict(REG["works"][0])], "_displaced": []}
            ps = top10_pdfs.problems(reg, folder=td)
        self.assertEqual(len(ps), 1, ps)
        self.assertIn("is missing", ps[0])


if __name__ == "__main__":
    unittest.main()


class EveryClosestWorkIsReadInFull(unittest.TestCase):
    """User, 2026-09-02: 'can we make sure we fully read all the top-10 related works?' — the registry's
    `read` field is the record. A work admitted to the ten must be read in full and its quotations
    verified before it appears in summary table 5; a section-depth read is how Cake was misquoted."""

    def test_read_field_says_full_text_for_all_ten(self):
        for w in REG["works"]:
            self.assertTrue(w.get("read", "").startswith("full text"),
                            f"#{w['rank']} {w['name']}: read={w.get('read')!r} — read it in full first")


class ShippedWorksPinACommit(unittest.TestCase):
    """09-22: the table was widened from 'published works' to 'closest works, published or shipped', because the closest
    competition for this contribution is now shipped code -- SGLang's HiCache stops a storage read on engine state, which no
    paper in the list does. A shipped row has no PDF, so the shelf check cannot audit it; what replaces the PDF is a PINNED
    COMMIT and the list of files read. Same discipline (a fixed artefact anyone can re-read), different artefact -- and without
    this the widening would have quietly removed the guard rather than extended it."""

    def test_the_registry_says_what_a_shipped_row_pins(self):
        self.assertIn("source_kind", REG.get("_pdfs", ""))
        self.assertIn("pinned_ref", REG.get("_pdfs", ""))

    def test_every_shipped_row_is_auditable(self):
        self.assertEqual(top10_pdfs.shipped_problems(REG), [])

    def test_a_branch_name_is_not_a_fixed_artefact(self):
        bad = {"works": [{"rank": 1, "name": "x", "source_kind": "shipped", "repo": "r", "pinned_ref": "main",
                          "read": "full text", "files_read": ["a.py"]}]}
        self.assertTrue(any("commit sha" in p for p in top10_pdfs.shipped_problems(bad)))

    def test_a_shipped_row_still_has_to_be_read_in_full(self):
        bad = {"works": [{"rank": 1, "name": "x", "source_kind": "shipped", "repo": "r", "pinned_ref": "abc1234",
                          "read": "skimmed the docs", "files_read": ["a.py"]}]}
        self.assertTrue(any("full text" in p for p in top10_pdfs.shipped_problems(bad)))

    def test_shipped_rows_do_not_silently_leave_the_shelf_check(self):
        """The failure this guards: marking a PAPER as shipped to dodge the PDF requirement."""
        shipped = [w for w in REG["works"] if w.get("source_kind") == "shipped"]
        for w in shipped:
            self.assertIsNone(w.get("pdf"), f"{w['name']} claims a PDF and shipped status at once")
            self.assertTrue(w.get("repo"), f"{w['name']} is shipped but names no repository")
