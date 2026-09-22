"""T111 (2026-09-22): the five-term model in the proposal, pinned.

The professors' 09-21 questions were all one question: the model names the SSD's time and treats the others as too small to write
down. The user's rule, relayed the same day: *"it doesn't matter if some of this are small, my professors think that under some gpu
load the value of some of those times might be huge so we need to consider that."*

So the phrasings that dismiss a term are not a style matter -- they are the defect. This pins, in
docs/proposal/methodology_proposal_2026-09-14.md:

  * the five terms exist by name, with the decision written as a choice of where to stop loading;
  * no term is called free, negligible or "approximately zero" OUTSIDE a sentence that is retiring that phrasing or quoting
    someone else's paper (a retired sentence may be quoted in its own correction -- the 09-20 sweep's lesson);
  * every symbol carries an estimator, and the load-time estimator is named as a recent average, not a worst case;
  * the decision time is a term with an argument, not a constant;
  * where and when the decision is taken is stated, and our rule is never called scheduling;
  * the Mooncake sentence we quote against is grepped in the PDF when the PDF is present.
"""
import os
import re
import shutil
import subprocess
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROPOSAL = os.path.join(REPO, "docs", "proposal", "methodology_proposal_2026-09-14.md")
MOONCAKE = os.path.join(REPO, "reference_papers", "mooncake-2407.00079.pdf")
MOONCAKE_QUOTE = "rendering the processing time negligible"


def read(p):
    with open(p, encoding="utf-8") as fh:
        return fh.read()


def section(text, head, nxt):
    return text[text.index(head):text.index(nxt)]


class TheFiveTerms(unittest.TestCase):
    def setUp(self):
        self.t = read(PROPOSAL)
        self.s3 = section(self.t, "## 3. System model", "## 4. Why a constant price")

    def test_all_five_terms_are_named_with_their_symbols(self):
        for sym in ("T_GPU", "T_CPU", "T_SSD", "T_rec", "t_dec"):
            self.assertIn(sym, self.s3, f"{sym} is not in the model")

    def test_the_decision_is_where_to_stop_loading_not_load_or_recompute(self):
        self.assertIn("TTFT(cut)", self.s3)
        self.assertRegex(self.s3, r"argmin over cut")
        self.assertIn("GPU only", self.s3)

    def test_every_term_carries_the_load_it_depends_on(self):
        """A term written without its argument is the bug: it reads as a constant."""
        for sym in ("T_GPU(h_G; g)", "T_CPU(h_C; g)", "T_rec(n; g)", "t_dec(g)"):
            self.assertIn(sym, self.s3, f"{sym} must carry g")
        self.assertIn("T_SSD(h_S; g, d)", self.s3, "the SSD term depends on the drive's load too")

    def test_no_term_is_dismissed_as_small(self):
        """'free' / 'negligible' / '~ 0' may appear only in a SENTENCE that retires the phrasing or quotes another paper.

        Sentences, not lines: the prose is hard-wrapped, so a line-based check reads half a sentence and fails on the very
        sentence that states the rule."""
        allowed = ("is not thereby negligible", "retired by this rule", "why it is not", "does **not** follow",
                   MOONCAKE_QUOTE, "decline to accept")
        flat = " ".join(self.s3.split())
        for sent in re.findall(r"[^.]*\.", flat):
            if not re.search(r"\bis free\b|\bnegligible\b|≈ 0\b|\bfar from break-even\b", sent):
                continue
            self.assertTrue(any(a in sent for a in allowed),
                            f"proposal sec 3 dismisses a term: {sent.strip()[:140]}")

    def test_the_estimator_column_exists_and_the_load_time_is_a_recent_average(self):
        est = section(self.s3, "### 3.6", "### 3.7")
        self.assertIn("estimator", est.lower())
        self.assertIn("a recent average", est)
        self.assertRegex(est, r"neither extreme")
        for sym in ("`R`", "`Q`", "`p`", "`t_dec`", "`W`"):
            self.assertIn(sym, est, f"{sym} has no estimator row")

    def test_the_tail_is_reported_beside_every_mean(self):
        est = section(self.s3, "### 3.6", "### 3.7")
        self.assertIn("P50 / P95 / P99", est)
        self.assertRegex(est, r"P95 \*\*−3,027")          # the banked replicate, not a promise

    def test_p_is_named_as_a_constant_today_and_as_the_gap(self):
        self.assertRegex(self.s3, r"`p` is not a constant of the machine|\*\*`p` is not a constant")
        est = section(self.s3, "### 3.6", "### 3.7")
        self.assertIn("a constant, measured offline", est)

    def test_where_and_when_is_stated_with_both_decision_points(self):
        w = " ".join(section(self.s3, "### 3.5 Where and when", "### 3.6").split())
        self.assertIn("get_num_new_matched_tokens", w)
        self.assertIn("before any byte moves", w)
        self.assertIn("batched_contains", w)
        self.assertIn("min_retrieve_tokens", w)

    def test_the_rule_is_never_called_scheduling(self):
        for m in re.finditer(r"[^.]*scheduling[^.]*\.", self.s3):
            sent = m.group(0)
            self.assertNotRegex(sent, r"\bour (rule|decision)\b.{0,40}scheduling",
                                f"our rule must never be called scheduling: {sent.strip()[:120]}")
        self.assertIn("Nothing in this is scheduling.", self.s3)

    def test_the_cpu_level_finding_is_a_measurement_not_an_assumption(self):
        """'why only the SSD?' is answered with banked counts, and the zero is explained, never assumed."""
        s32 = section(self.s3, "### 3.2", "### 3.3")
        self.assertIn("lm_k1l_cpuonly", s32)
        self.assertIn("lm_qn1_cpuonly", s32)
        self.assertRegex(s32, r"\*\*CPU: 0\*\*")
        self.assertIn("longer prefix than the level above", s32)

    def test_the_per_level_split_is_shown_to_exist_already(self):
        """A decision over `cut` needs h_G / h_C / h_S. The proposal must say the split is already computed by LMCache and
        merely not returned -- otherwise a reader assumes the model needs a second directory walk and charges t_dec for it."""
        s32 = section(self.s3, "### 3.2", "### 3.3")
        self.assertIn("block_mapping", s32)
        self.assertIn("lookup_pins", s32, "name where LMCache keeps it, so the claim is checkable in the source")
        self.assertIn("no new lookup and no second walk", s32)
        self.assertRegex(s32, r"have not yet carried|plumbing, not machinery",
                         "the limit must be stated: the system knows the split, our prototype does not")

    @unittest.skipUnless(os.path.exists(MOONCAKE) and shutil.which("pdftotext"), "mooncake pdf or pdftotext absent")
    def test_the_mooncake_sentence_we_quote_is_in_the_pdf(self):
        out = subprocess.run(["pdftotext", MOONCAKE, "-"], capture_output=True, text=True, timeout=120).stdout
        self.assertIn(MOONCAKE_QUOTE, " ".join(out.split()),
                      "the quotation is not in the source -- a summariser fabricated one in this project before")
        self.assertIn(MOONCAKE_QUOTE, " ".join(self.s3.split()))


if __name__ == "__main__":
    unittest.main()
