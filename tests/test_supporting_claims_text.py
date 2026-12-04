"""T157 (2026-10-12, the user's go): the supporting claims' gaps closed IN TEXT, no new run.

docs/paper/supporting_claims_text_2026-10-12.md carries, per claim (C5, C4, C3, C9, C1, then C10's decision-time point), "The gap",
"Text for the paper" and "Sources". WHAT IS PINNED, mirroring tests/test_fig_1019.py's number check (the quotes-verified rule):

  * every numeric token in a section's "Text for the paper" appears in at least one of THAT section's listed Sources, as a whole
    number: commas are dropped on both sides (4,710 == 4710) and a leading sign is ignored (-2,388 matches "+2,388" or "−2,388"),
    but "47" does not match inside "4710" or "47.4" (digit boundaries on both sides). Ranges count as their two ends.
    NOT checked, by design: the digits of identifiers (claim and task ids such as C5, T44, T49c11; model names such as Llama-2,
    Qwen2.5, A100; percentiles written p25), ISO dates (2026-10-11) and clock times (18:32), and anything inside backticks
    (test-file paths in the C9 table). Years written alone (NeurIPS 2025) ARE checked;
  * every listed source exists -- in the tree, or, for a banked note committed on a branch not yet merged (T152's note sits on
    deck1019), in the repository's object store;
  * the C9 table names a test file in every row and each exists in tests/;
  * the words the user ruled out never appear ("falsifier", "scheduling", "backlog", "deep waiting", "beats PCR"), there is no
    em-dash, and no header is deeper than ###;
  * the one quotation from a paper (LPC's limitation sentence) is verbatim in the PDF, when the PDF and pdftotext are present;
  * data/claims_context.json: C5, C4, C3, C9 and C1 read "CLOSED IN TEXT (10-12, T157): ..." and name this file, and each one's
    former OPEN text sits at the end of its gap_history.
"""
import json
import os
import re
import shutil
import subprocess
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DOC = "docs/paper/supporting_claims_text_2026-10-12.md"
CLAIMS = ["C5", "C4", "C3", "C9", "C1", "C10"]
CLOSED = ["C5", "C4", "C3", "C9", "C1"]
FORBIDDEN = ("falsifier", "scheduling", "backlog", "deep waiting", "beats pcr")
LPC_PDF = "reference_papers/lpc-learned-prefix-caching-neurips25.pdf"

NUMBER = re.compile(r"(?<![A-Za-z_\d.])-?\d[\d,]*(?:\.\d+)*")
ISO_DATE = re.compile(r"\b\d{4}-\d{2}-\d{2}\b")
CLOCK = re.compile(r"\b\d{1,2}:\d{2}(?::\d{2})?\b")
TICKED = re.compile(r"`[^`]*`")
NAME_WITH_DIGITS = re.compile(r"\b[A-Za-z][\w.']*(?:-[\w.']+)+")     # Llama-2, Llama-2-7B, A100-PCIE: identifiers, not numbers


def _clean_env():
    """The pre-commit hook exports GIT_DIR / GIT_INDEX_FILE; a git call here must not inherit them."""
    return {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}


def read_source(rel):
    """The source's text from the tree, else from the newest commit on any ref that carries it; None if neither."""
    path = os.path.join(REPO, rel)
    if not os.path.exists(path) and os.path.exists(os.path.join(REPO, "outdated_code", rel)):   # 11-01: the work before T108 moved under outdated_code/
        path = os.path.join(REPO, "outdated_code", rel)
    if rel.endswith(".pdf"):                 # a paper: its existence is checked here, its quotation by the PDF test below
        return "" if os.path.exists(path) else None
    if os.path.exists(path):
        with open(path, encoding="utf-8") as fh:
            return fh.read()
    try:
        sha = subprocess.run(["git", "log", "--all", "-1", "--format=%H", "--", rel], cwd=REPO, env=_clean_env(),
                             capture_output=True, text=True, timeout=60).stdout.strip()
        if not sha:
            return None
        out = subprocess.run(["git", "show", f"{sha}:{rel}"], cwd=REPO, env=_clean_env(), capture_output=True, text=True,
                             timeout=60)
        return out.stdout if out.returncode == 0 else None
    except (OSError, subprocess.SubprocessError):
        return None


def sections(text):
    """{claim id: body} for every '## C<n>' heading."""
    out, cur = {}, None
    for line in text.splitlines():
        m = re.match(r"^## (C\d+)\b", line)
        if m:
            cur = m.group(1)
            out[cur] = []
            continue
        if line.startswith("## "):
            cur = None
        if cur:
            out[cur].append(line)
    return {k: "\n".join(v) for k, v in out.items()}


def part(body, name):
    m = re.search(rf"^### {re.escape(name)}\s*$(.*?)(?=^### |\Z)", body, re.M | re.S)
    return m.group(1) if m else ""


def listed_sources(body):
    return re.findall(r"`([^`]+)`", part(body, "Sources"))


def numbers_in(text):
    def drop_named(m):
        return " " if re.search(r"\d", m.group(0)) else m.group(0)
    t = TICKED.sub(" ", text)
    t = ISO_DATE.sub(" ", t)
    t = CLOCK.sub(" ", t)
    t = NAME_WITH_DIGITS.sub(drop_named, t)
    return [tok for tok in NUMBER.findall(t)]


def bare(tok):
    return tok.replace(",", "").lstrip("-").rstrip(".")


def found_in(b, sources_text):
    return re.search(r"(?<![\d.])" + re.escape(b) + r"(?!\.?\d)", sources_text) is not None


class TheTextFile(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with open(os.path.join(REPO, DOC), encoding="utf-8") as fh:
            cls.text = fh.read()
        cls.sec = sections(cls.text)

    def test_every_claim_has_its_section_and_its_three_parts(self):
        self.assertEqual([k for k in self.sec], CLAIMS, "sections in the order C5, C4, C3, C9, C1, C10")
        for cid in CLAIMS:
            for name in ("The gap", "Text for the paper", "Sources"):
                self.assertTrue(part(self.sec[cid], name).strip(), f"{cid}: '{name}' is empty")

    def test_the_header_says_what_the_file_is(self):
        head = self.text.split("\n## ", 1)[0]
        self.assertIn("T157", head)
        self.assertIn("10-12", head)

    def test_every_listed_source_exists(self):
        for cid in CLAIMS:
            srcs = listed_sources(self.sec[cid])
            self.assertTrue(srcs, cid)
            for rel in srcs:
                self.assertIsNotNone(read_source(rel), f"{cid}: source {rel} is neither in the tree nor in any commit")

    def test_every_number_in_the_text_is_in_that_sections_sources(self):
        for cid in CLAIMS:
            srcs = " ".join((read_source(r) or "") for r in listed_sources(self.sec[cid])).replace(",", "")
            for tok in numbers_in(part(self.sec[cid], "Text for the paper")):
                self.assertTrue(found_in(bare(tok), srcs), f"{cid}: {tok!r} is in none of {listed_sources(self.sec[cid])}")

    def test_the_c9_table_names_an_existing_test_in_every_row(self):
        rows = [l for l in part(self.sec["C9"], "Text for the paper").splitlines()
                if l.startswith("|") and not re.match(r"^\|[\s:|-]+\|$", l)]
        body = rows[1:]                                           # the header row out
        self.assertGreaterEqual(len(body), 3, "the curated list keeps at least the three original traps")
        for row in body:
            tests = re.findall(r"`(tests/test_[\w]+\.py)`", row)
            self.assertTrue(tests, f"a C9 row names no test file: {row[:80]}")
            for t in tests:
                self.assertTrue(os.path.exists(os.path.join(REPO, t)) or os.path.exists(os.path.join(REPO, "outdated_code", t)), t)   # 11-01

    def test_the_words_the_user_ruled_out_and_the_dashes(self):
        low = self.text.lower()
        for w in FORBIDDEN:
            self.assertNotIn(w, low, w)
        self.assertNotIn("—", self.text, "an em-dash")
        self.assertFalse(re.search(r"^####", self.text, re.M), "a header deeper than ###")

    def test_the_number_check_catches_a_planted_number(self):
        """The check itself: a number absent from the sources fails, digit boundaries hold, identifiers and dates are skipped."""
        self.assertEqual(numbers_in("T44 on Llama-2 and Qwen2.5 at p25, 2026-10-11 18:32, `tests/test_t74_lru_model.py`"), [])
        self.assertEqual([bare(t) for t in numbers_in("+4,710 +/- 127 ms, 43-47 %, 2.64-2.68x")],
                         ["4710", "127", "43", "47", "2.64", "2.68"])
        self.assertTrue(found_in("4710", "+4710 +/- 127"))
        self.assertFalse(found_in("47", "4710 and 47.4"))
        self.assertTrue(found_in("2388", "−2388 ± 60"))

    @unittest.skipUnless(os.path.exists(os.path.join(REPO, LPC_PDF)) and shutil.which("pdftotext"), "the LPC PDF or pdftotext")
    def test_the_lpc_quotation_is_verbatim_in_the_paper(self):
        quotes = re.findall(r'"([^"]{20,})"', part(self.sec["C3"], "Text for the paper"))
        self.assertTrue(quotes, "C3 quotes LPC's own limitation sentence")
        pdf = subprocess.run(["pdftotext", os.path.join(REPO, LPC_PDF), "-"], capture_output=True, text=True, timeout=120).stdout
        flat = re.sub(r"\s+", " ", pdf)
        for q in quotes:
            self.assertIn(re.sub(r"\s+", " ", q), flat, q)


class TheRegisterSaysClosedInText(unittest.TestCase):
    C = json.load(open(os.path.join(REPO, "data", "claims_context.json")))["claims"]

    def test_the_five_supporting_gaps_read_closed_in_text_and_name_the_file(self):
        for cid in CLOSED:
            gap = self.C[cid]["gap"]
            self.assertTrue(gap.startswith("CLOSED IN TEXT (10-12, T157): "), cid)
            self.assertIn(DOC, gap, cid)
            self.assertNotIn("mitigation (T157", gap, cid)

    def test_the_former_open_text_ends_each_history(self):
        for cid in CLOSED:
            hist = self.C[cid].get("gap_history", "")
            last = hist.rsplit(" | ", 1)[-1]
            self.assertTrue(last.startswith("OPEN (10-12)"), f"{cid}: the 10-12 OPEN text is not the last history entry")
            self.assertIn("mitigation (T157", last, cid)

    def test_c10_is_closed_by_experiments_since(self):
        """10-13: C10's three open points were closed by T155 (the tie), T156 and T158 (the terms under load) and T157 (the text);
        its 10-12 OPEN text ends its history. 10-14: T159 re-read the busy GPU hit after the wait; no cell reads negative."""
        gap = self.C["C10"]["gap"]
        self.assertTrue(gap.startswith("CLOSED (10-13): (1)"))
        for t in ("T155", "T156", "T158", "T157", "T159"):          # 10-14: T159 re-read the busy GPU hit (slide 4's negative cell)
            self.assertIn(t, gap)
        self.assertIn("none negative", gap)
        self.assertTrue(self.C["C10"]["gap_history"].rsplit(" | ", 1)[-1].startswith("OPEN (10-12): (1)"))


if __name__ == "__main__":
    unittest.main()
