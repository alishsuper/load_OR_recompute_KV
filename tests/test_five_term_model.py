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


class TheThreeContributions(unittest.TestCase):
    """Section 5 after 09-22. The sweep of that day killed three sentences; a proposal is a living document and the easiest way
    to lose a week is to let one of them grow back while nobody is reading."""

    def setUp(self):
        t = read(PROPOSAL)
        self.s5 = section(t, "## 5. The method", "## 6. How this differs")
        self.flat = " ".join(self.s5.split())

    def test_two_are_proposed_and_the_write_side_is_reported_not_pitched(self):
        """09-23 (user): go with two. Three claims of unequal weight is a worse meeting than two of equal weight, and the
        write-side rule is a different axis. The section must still CARRY the third -- dropping it would hide evidence -- but
        it may not be numbered as a contribution alongside the other two."""
        for head in ("Contribution 1", "Contribution 2"):
            self.assertIn(head, self.s5)
        self.assertNotIn("Contribution 3", self.s5, "the write side is reported, not pitched")
        self.assertIn("Reported, not pitched", self.s5)
        self.assertIn("priced from BOTH resources", self.s5)
        self.assertIn("WHERE TO STOP LOADING", self.s5)

    def test_second_sighting_admission_is_never_claimed_as_ours(self):
        """It is classical in flash caching AND shipped for KV -- NVIDIA Dynamo KVBM has had it on by default since
        2025-10-10. Only the CONDITION (the measured read-vs-recompute sign) is ours."""
        s53 = section(self.s5, "### 5.3", "### 5.4")
        self.assertIn("Dynamo", s53)
        self.assertIn("default since 2025-10-10", s53)
        self.assertRegex(s53, r"is not ours and must never be written as ours")

    def test_the_dead_sentences_cannot_grow_back(self):
        for dead in ("first to consider GPU load",
                     "nobody uses the GPU's state",
                     "no one uses the GPU's state",
                     "minimum over the four times"):
            # they may be QUOTED in the list of what is never written; they may not be asserted
            for m in re.finditer(re.escape(dead), self.flat):
                window = self.flat[max(0, m.start() - 220):m.start()]
                self.assertRegex(window, r"never writes|must NOT write|we do not say|never write",
                                 f"{dead!r} appears outside the do-not-say list")

    def test_the_sweep_is_cited_so_the_reader_can_check_the_concession(self):
        self.assertIn("sweep_0922_gpu_load_prior_art", self.s5)
        for system in ("HiCache", "py-kvcache", "Mooncake"):
            self.assertIn(system, self.s5, f"{system} puts GPU state on the load path and must be conceded by name")

    def test_contribution_1_says_what_actually_changes(self):
        """The widening is `p` measured, not a new inequality. If the text stops saying that, the contribution reads as a
        restatement of the rule we already had."""
        c1 = section(self.s5, "### 5.1", "### 5.2")
        self.assertIn("opposite directions", c1)
        self.assertRegex(c1, r"260 to 343|\+31 %", "the measured rise in p is what makes the change non-cosmetic")
        self.assertIn("instead of from a constant", c1)

    def test_contribution_2_says_it_needs_no_second_walk(self):
        c2 = section(self.s5, "### 5.2", "### 5.3")
        self.assertIn("block_mapping", c2)
        self.assertRegex(c2, r"does not grow|no extra walk|not new machinery|plumbing")
        self.assertIn("7.8 ms", c2, "the CPU level's measured distance from break-even is the answer to 'why only the SSD?'")

    def test_one_vocabulary_from_section_5_onward(self):
        """09-22: the write-side rule was renumbered from 'novelty 2' to 'contribution 3', and two references to 'novelty 1'
        survived inside it. Mixed vocabulary in a document the professors read closely invites the question of whether
        something was renamed for presentation; worse, 'novelty 2' now points at a heading that does not exist."""
        t = read(PROPOSAL)
        after = t[t.index("## 5. The method"):]
        stray = [l.strip()[:110] for l in after.splitlines() if re.search(r"\bnovelt(y|ies) [0-9]", l, re.I)]
        self.assertEqual(stray, [], f"numbered 'novelty' references after section 5: {stray}")

    def test_the_lmcache_line_cannot_contradict_the_retired_sentence(self):
        """Section 6 used to say LMCache 'asks for the rule', which reads as the retired 'ships no rule' one paragraph from
        a section that concedes the opposite."""
        t = read(PROPOSAL)
        s6 = section(t, "## 6. How this differs", "## 7.")
        lm = [l for l in s6.splitlines() if l.startswith("- **LMCache**")]
        self.assertTrue(lm, "the LMCache row is gone")
        self.assertIn("min_retrieve_tokens", lm[0] + s6[s6.index(lm[0]):s6.index(lm[0]) + 600])

    def test_the_older_inequality_is_disclosed_before_any_claim(self):
        """CachedAttention (ATC'24) already writes a load time against a prefill time: `Tload*Lhist > Tpref*Lnew`. Found on
        09-23, two years older than anything the 09-22 sweep had. If §5 ever stops disclosing it, the section claims novelty
        for an inequality that predates the project."""
        for who in ("CachedAttention", "Cache-Craft"):
            self.assertIn(who, self.s5, f"{who} compares the two times and must be conceded by name")
        self.assertIn("older than this project", self.flat)
        self.assertLess(self.flat.index("older than this project"), self.flat.index("Contribution 1"),
                        "the concession comes before the contributions, not after")

    def test_contribution_2_credits_imns_for_the_observation(self):
        """The hardest finding of 09-23: contribution 2's founding observation is published, on our exact stack, by rank 9 of
        our own list, three weeks before we made it. We claim the mechanism; the observation is cited."""
        c2 = section(self.s5, "### 5.2", "### 5.3")
        self.assertIn("IMNS", c2)
        self.assertIn("6.7", c2, "their number, not a paraphrase")
        self.assertIn("We do not propose a new serving engine", c2, "their own limit is what leaves us the mechanism")
        self.assertRegex(c2, r"claim the mechanism, not the observation")
        self.assertRegex(c2, r"IMPRESS.{0,120}Cache-Craft|Cache-Craft.{0,120}IMPRESS",
                         "'prior work decides one hop' is false as a blanket and both counterexamples must be named")

    def test_the_retired_no_constant_framing_cannot_return_as_a_claim(self):
        """'A rule with no constant' was the headline until 09-23. It is retired because every competitor can say it, and
        because §5.1's own p IS a constant in the prototype — the sentence contradicted the paragraph two below it. It may
        appear only where the text is retiring it."""
        for m in re.finditer(r"[^.]*no constant[^.]*\.", self.flat):
            self.assertRegex(m.group(0), r"retired|Earlier drafts",
                             f"the retired framing is asserted again: {m.group(0).strip()[:120]}")

    def test_the_two_sections_agree_where_the_decision_lives(self):
        """§5.1 described the rule as living at LMCache's lookup while §3.5 and §5.2 move it to the scheduler side. A reader
        who notices asks which is true; the answer must be in one place, not two."""
        c1 = section(self.s5, "### 5.1", "### 5.2")
        self.assertIn("decision point of §3.5", c1)
        self.assertIn("scheduler side", c1)
