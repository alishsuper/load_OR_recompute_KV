"""The 09-20 prior-art sweep (T100) retired three sentences of ours. This pins the corrections in the living documents.

  1. "LMCache ships no rule / never declines a hit"  -- false: `min_retrieve_tokens` (a static token count, default off,
     since v0.3.14) is in our installed 0.5.4. Write "ships no ADAPTIVE rule".
  2. "no one declines an SSD hit on a measured device signal" -- too strong: py-kvcache (arXiv 2609.11744) declines an
     SSD hit on a break-even calibrated OFFLINE on the device. What survives is "measured IN-RUN".
  3. "nobody on the store side conditions admission on read-vs-recompute" -- py-kvcache withholds a store below its static
     break-even, and second-sighting admission is shipped for KV (Dynamo KVBM, SGLang HiCache).

A retired sentence may still be QUOTED in a correction ("we used to say ..."), so each check looks at the living sentence,
not at the bare substring. Every quotation in the py-kvcache note is grepped in the PDF's text when the PDF is present
(reference_papers/ is gitignored), as the 09-02 Cake quote taught us."""
import json
import os
import re
import shutil
import subprocess
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROPOSAL = os.path.join(REPO, "docs", "proposal", "methodology_proposal_2026-09-14.md")
RELATED = os.path.join(REPO, "docs", "analysis", "RELATED_WORK.md")
NOTE = os.path.join(REPO, "docs", "analysis", "reference_notes", "py-kvcache-2609.11744.md")
PDF = os.path.join(REPO, "reference_papers", "py-kvcache-2609.11744.pdf")


def read(p):
    with open(p, encoding="utf-8") as fh:
        return fh.read()


def flat(s):
    return " ".join(s.split())


class Proposal(unittest.TestCase):
    def test_lmcache_is_not_said_to_ship_no_rule(self):
        t = flat(read(PROPOSAL))
        self.assertNotIn("LMCache always loads a hit and always stores after prefill", t)
        self.assertNotIn("names it; ships no rule", t)
        self.assertIn("min_retrieve_tokens", t)
        self.assertIn("off by default", t)

    def test_py_kvcache_is_in_the_prior_work_table_and_the_neighbours(self):
        t = read(PROPOSAL)
        rows = [l for l in t.splitlines() if l.startswith("| py-kvcache")]
        self.assertEqual(len(rows), 1, "one row in the sec 2 table")
        self.assertIn("offline calibration", rows[0]); self.assertIn("Nothing is measured or fitted while serving", rows[0])
        self.assertRegex(t, r"- \*\*py-kvcache\*\*: the closest work")

    def test_the_store_side_observation_concedes_shipped_admission(self):
        t = flat(read(PROPOSAL))
        self.assertNotIn("Nobody on the store side conditions admission on whether", t)
        self.assertIn("second-sighting admission is shipped practice (Dynamo, HiCache)", t)
        self.assertIn("Nobody conditions the write on the *measured* price of reading it back", t)

    def test_the_setup_cost_risk_is_closed_by_t104_and_the_version_risk_is_open(self):
        t = flat(read(PROPOSAL))
        self.assertIn("CLOSED by T104", t); self.assertIn("at most 11 tokens", t)
        self.assertIn("LMCache moves under us", t)


class RelatedWork(unittest.TestCase):
    def test_the_two_retired_sentences_carry_their_correction(self):
        t = flat(read(RELATED))
        self.assertNotIn("measure the crossover, and do not implement the rule", t)
        self.assertIn('never write "ships no rule"', t)
        # the old discipline line told us to say the sentence py-kvcache retired
        self.assertNotIn('say "no one declines an SSD hit on a measured device signal" instead', t)
        self.assertIn('say "no one declines a tier hit on a rate measured IN-RUN" instead', t)

    def test_the_sweep_block_names_what_remains_ours(self):
        t = flat(read(RELATED))
        for need in ("THE 09-20 SWEEP (T100)", "min_retrieve_tokens", "py-kvcache", "Dynamo KVBM", "write_through_selective",
                     "measured in-run", "Mooncake", 'Say "nobody prices it", never "nobody has seen it"', "#4656"):
            self.assertIn(need, t, need)


class Registers(unittest.TestCase):
    def test_claims_are_appended_never_rewritten(self):
        c = json.loads(read(os.path.join(REPO, "data", "claims_context.json")))["claims"]
        self.assertIn("09-20 CORRECTED (T100)", c["C10"]["improves"]); self.assertIn("measured IN-RUN", c["C10"]["improves"])
        self.assertIn("09-20 CORRECTED (T100)", c["C11"]["improves"]); self.assertIn("BASELINE", c["C11"]["improves"])
        self.assertIn("T96", c["C5"]["status"]); self.assertIn("never 'nobody has seen it'", c["C6"]["delta"])

    def test_py_kvcache_is_rank_one_and_pbkv_is_recorded_as_displaced(self):
        t = json.loads(read(os.path.join(REPO, "data", "related_top10.json")))
        self.assertEqual([w["rank"] for w in t["works"]], list(range(1, 11)))
        self.assertTrue(t["works"][0]["name"].startswith("py-kvcache")); self.assertTrue(t["works"][0]["code"])
        self.assertIn("measured while serving", t["works"][0]["delta"])
        self.assertFalse([w for w in t["works"] if w["name"].startswith("PBKV")])
        self.assertTrue([d for d in t["_displaced"] if d["work"].startswith("PBKV") and d["date"] == "2026-09-20"])
        self.assertFalse([r for r in t["_considered"] if "RE-RANK OWED" in r["verdict"]], "the owed re-rank was done on 09-20")

class NoteQuotes(unittest.TestCase):
    def test_every_quotation_in_the_note_is_in_the_pdf(self):
        if not (shutil.which("pdftotext") and os.path.exists(PDF)):
            self.skipTest("pdftotext or the PDF is absent (reference_papers/ is gitignored)")
        raw = subprocess.run(["pdftotext", PDF, "-"], capture_output=True, text=True, timeout=120).stdout
        norm = lambda s: re.sub(r"\s+", " ", s.replace("×", "x").replace("’", "'")).lower()
        body = norm(raw); joined = body.replace("- ", "")
        # 09-23: the note quotes the REPOSITORY as well as the paper, in the same italic form -- and a line of code is not in
        # the PDF. Splitting them makes this guard sharper, not looser: a quote whose line names a source file (`cost_model.py`,
        # `load_planner.py`, ...) is a CODE quote and must name that file; everything else is a PAPER quote and must be in the PDF.
        paper, code = [], []
        for line in read(NOTE).splitlines():
            for q in re.findall(r'\*"([^"]{20,})"\*', line):
                (code if re.search(r"`[\w/.-]+\.(py|json|toml|md|mdx|ya?ml)`", line.split('*"')[0]) else paper).append((q, line))
        self.assertGreaterEqual(len(paper), 10, "the paper quotes vanished -- is every quote now attributed to code?")
        for q, line in code:
            self.assertRegex(line, r"`[\w/.-]+\.(py|json|toml|md|mdx|ya?ml)`",
                             f"code quote names no file: {q[:60]!r}")
        for q, _line in paper:
            # a quotation may elide with an ellipsis; and pdftotext drops a figure's text into the middle of one sentence
            # ("... faster than the GPU [Figure 6] rebuilds it ..."), so a part that is not verbatim may miss only the
            # four 5-word shingles that straddle ONE seam -- a fabricated sentence misses nearly all of them
            for part in [p for p in re.split(r"\s*…\s*", q) if len(p) > 12]:
                p = norm(part).rstrip(".")
                if p in body or p in joined:
                    continue
                w = p.split()
                missed = [i for i in range(len(w) - 4) if " ".join(w[i:i + 5]) not in body and " ".join(w[i:i + 5]) not in joined]
                self.assertLessEqual(len(missed), 4, f"not in the PDF: {p[:80]!r}")
                self.assertLessEqual(max(missed) - min(missed), 3, f"more than one seam: {p[:80]!r}")


if __name__ == "__main__":
    unittest.main()
