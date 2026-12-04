"""Fact checks (verify and added) and the names check. Run: python -I tests/test_facts.py"""
from __future__ import annotations

import json
import pathlib
import sys
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import common as T  # noqa: E402
import deslop_facts as F  # noqa: E402
import deslop_lint as L  # noqa: E402
import deslop_names as N  # noqa: E402

BEFORE = ("In order to close the quarter, the Northwind Ops team moved 4,212 rows on 2026-03-01 for "
          "ticket ABC-123. It is worth noting that the export at https://example.test/export took "
          "12.5% longer than the old parser. The owner said \"ship it on Friday\" and the file is "
          "docs/export/plan.md. Basically, we really need to look at this very carefully again "
          "before the next run happens, because the old run was very slow.")


class Verify(unittest.TestCase):
    def test_a_clean_cut_passes(self):
        after = ("To close the quarter, the Northwind Ops team moved 4,212 rows on 2026-03-01 for ticket "
                 "ABC-123. The export at https://example.test/export took 12.5% longer than the old parser. "
                 "The owner said \"ship it on Friday\"; the file is docs/export/plan.md.")
        ok, rc, lines = F.verify(BEFORE, after)
        self.assertTrue(ok, lines)
        self.assertIn("PASSED", lines[-1])

    def test_each_lost_fact_rejects(self):
        for gone in ("4,212", "2026-03-01", "ABC-123", "12.5%", "https://example.test/export",
                     "docs/export/plan.md", "\"ship it on Friday\"", "Northwind Ops"):
            with self.subTest(gone=gone):
                after = BEFORE.replace(gone, "it").replace("Basically, we really need to look at this very "
                                                            "carefully again before the next run happens, "
                                                            "because the old run was very slow.", "")
                ok, rc, lines = F.verify(BEFORE, after)
                self.assertEqual(rc, 1, lines)
                self.assertTrue(any(x.startswith("LOST") for x in lines))

    def test_allow_drop_lets_one_fact_go_and_lists_it(self):
        after = BEFORE.replace(" for ticket ABC-123", "").replace("Basically, we really need to look at "
                                                                  "this very carefully again before the next "
                                                                  "run happens, because the old run was very slow.", "")
        ok, rc, lines = F.verify(BEFORE, after, allow_drop=("ABC-123",))
        self.assertTrue(ok, lines)
        self.assertTrue(any("DROPPED ON PURPOSE" in x for x in lines))

    def test_month_day_is_one_date_not_a_name(self):
        before = "The team shipped the new export on March 3, and support confirmed it works."
        ok, rc, lines = F.verify(before, "The new export shipped, and support confirmed it works.")
        self.assertFalse(ok, lines)
        self.assertIn("LOST date (1):", lines)
        self.assertIn("    March 3", lines)
        self.assertFalse(any(x.startswith("LOST name") or x.startswith("LOST number") for x in lines), lines)
        self.assertTrue(F.verify("Due 3 March 2026.", "Due 3 March 2026, as planned.")[0])
        self.assertTrue(F.verify("We may 3 times retry.", "We retry.", allow_drop=("3",))[0],
                        "a lowercase 'may' is a word, not a month")

    def test_lost_names_hint_gives_one_flag_per_word(self):
        before = "The work by Northwind Ops and Globex Retail is done."
        ok, rc, lines = F.verify(before, "The work is done.")
        hint = next(x for x in lines if "--allow-drop" in x)
        self.assertIn('--allow-drop "Globex Retail" --allow-drop "Northwind Ops", one flag per name', hint)
        # Only the longest of an overlapping set: "Oakline Partners" also waives its two words.
        ok, rc, lines = F.verify("The audit by Oakline Partners is done.", "The audit is done.")
        hint = next(x for x in lines if "--allow-drop" in x)
        self.assertIn('--allow-drop "Oakline Partners",', hint)
        self.assertNotIn('"Oakline" ', hint)
        self.assertNotIn('"Partners"', hint)
        self.assertTrue(F.verify("The audit by Oakline Partners is done.", "The audit is done.",
                                 allow_drop=("Oakline Partners",))[0])

    def test_floor_and_grew(self):
        ok, rc, lines = F.verify(BEFORE, BEFORE.replace("very carefully", "carefully"), floor=15)
        self.assertEqual(rc, 2)
        ok, rc, lines = F.verify(BEFORE, BEFORE + " One more line on the import.", grew="asked for the import")
        self.assertTrue(ok, lines)

    def test_a_sentence_stop_after_a_link_is_not_part_of_it(self):
        before = "The guide is at https://example.test/guide. It is long and very hard to read for anyone."
        after = "The guide (https://example.test/guide) is long and hard to read."
        ok, rc, lines = F.verify(before, after)
        self.assertTrue(ok, lines)

    def test_folded_punctuation_is_not_a_loss(self):
        before = T.unescape("The `export \\u2014 v2` flag ships on 2026-04-02 with \\u201cfast mode\\u201d.")
        after = "The `export, v2` flag ships on 2026-04-02 with \"fast mode\"."
        ok, rc, lines = F.verify(before, after, floor=0)
        self.assertTrue(ok, lines)


class Added(unittest.TestCase):
    SRC = ("Northwind moved 1,200 rows on 2026-03-01. Ticket ABC-123 tracks it. Maren Holt owns the "
           "export. The run took 12% longer. See https://example.test/run.")

    def new(self, rewrite, *more):
        return [(k, i) for _n, k, i, _l in F.added(rewrite, F.Sources([self.SRC, *more]))]

    def test_nothing_new_is_clean(self):
        self.assertEqual(self.new("Maren Holt moved 1.2k rows for Northwind on March 1, 2026 (ABC-123), "
                                  "12 percent slower. https://example.test/run"), [])

    def test_invented_number_date_name_id_and_link_flag(self):
        new = self.new("Then Priya Shah moved 1,500 rows on 2026-03-04 for XYZ-9, 40% slower. "
                       "Details: https://example.test/other")
        kinds = {k for k, _i in new}
        self.assertEqual(kinds, {"name", "number", "date", "id", "percent", "url"})

    def test_spelled_out_counts_are_facts(self):
        self.assertEqual(self.new("It was reviewed by Maren Holt in twelve minutes.", "Took 12 minutes."), [])
        self.assertEqual(self.new("Five teams asked for it."), [("number", "Five")])
        self.assertEqual(self.new("It writes one file per table."), [])

    def test_a_second_source_clears_a_flag(self):
        self.assertTrue(self.new("It was reviewed by Priya Shah."))
        self.assertEqual(self.new("It was reviewed by Priya Shah.", "Reviewer: Priya Shah."), [])

    def test_sentence_start_words_are_not_names_unless_known(self):
        self.assertEqual(self.new("Moved rows twice. Then stopped."), [])
        new = F.added("Tobias moved them.", F.Sources([self.SRC]), F.known_names(["Tobias"]))
        self.assertEqual([(k, i) for _n, k, i, _l in new], [("name", "Tobias")])


class Swaps(unittest.TestCase):
    """Swapped, changed or invented facts in a rewrite: each must be caught."""
    SRC = ("The export finishes in 4 minutes, down from 19, and writes 12,400 rows per run. "
           "It does not support SSO yet.")

    def kinds(self, rewrite, src=None):
        return [(k, i) for _n, k, i, _l in F.added(rewrite, F.Sources([src or self.SRC]))]

    def test_swapped_numbers_and_changed_nouns(self):
        new = self.kinds("The export finishes in 19 minutes, down from 4, and writes 12,400 users per run. "
                         "It does not support SSO yet.")
        self.assertEqual(new, [("number", "19 minutes"), ("number", "12,400 users")])
        self.assertEqual(self.kinds("It finishes in 4 hours.", "It finishes in 4 minutes."),
                         [("number", "4 hours")])
        # A bare number in the source, a noun in the rewrite: no evidence either way.
        self.assertEqual(self.kinds("It took 19 minutes.", "It went down from 19."), [])
        self.assertEqual(self.kinds("The export finishes in 4 minutes and writes 12,400 rows."), [])

    def test_a_dropped_or_added_negation(self):
        self.assertEqual([k for k, _i in self.kinds("It supports SSO.")], ["negation"])
        self.assertEqual([k for k, _i in self.kinds("It does not write rows.")], ["negation"])
        self.assertEqual(self.kinds("SSO is not supported yet."), [])
        self.assertEqual(self.kinds("It is not only fast, it writes rows.", "It is fast and writes rows."), [])
        ok, rc, lines = F.verify(self.SRC, "The export finishes in 4 minutes, down from 19, and writes "
                                           "12,400 rows per run. It supports SSO.", floor=0)
        self.assertEqual(rc, 1, lines)
        self.assertTrue(any(x.startswith("LOST negation") for x in lines), lines)

    def test_new_names_at_a_sentence_start(self):
        src = "A customer asked for 2 more seats and it was signed off."
        new = self.kinds("Microsoft asked for it. Acme wants 2 more seats. Dana signed off.", src)
        self.assertEqual(new, [("name", "Microsoft"), ("name", "Acme"), ("name", "Dana")])
        self.assertEqual(self.kinds("Customers asked for 2 more seats. However, it was signed off.", src), [])
        self.assertEqual(self.kinds("Brightwater Labs asked for it.", src), [("name", "Brightwater Labs")])

    def test_verify_counts_small_numbers_and_single_names(self):
        before = ("Thanks for the review, it was useful and quick and we appreciate it a lot. Let me know "
                  "if you can approve the rollout to the 3 EU regions by Friday.")
        after = "Thanks for the review, it was useful and quick and we appreciate it a lot."
        ok, rc, lines = F.verify(before, after)
        self.assertEqual(rc, 1, lines)
        text = "\n".join(lines)
        for fact in ("3", "EU", "Friday"):
            self.assertIn(f"    {fact}", text)
        # A list marker is not a fact, and a number inside a lost id is reported once, as the id.
        ok, rc, lines = F.verify("1. Ship ABC-123 in 2 days.\n2. Then rest, it was a really long week.",
                                 "- Ship ABC-123 in 2 days.\n- Then rest.")
        self.assertTrue(ok, lines)
        ok, rc, lines = F.verify("Ship ABC-123 now, it was a really long and slow week.", "Ship it now.")
        self.assertEqual([x for x in lines if x.startswith("LOST")], ["LOST id (1):"])

    def test_200kb_fact_checks_are_fast(self):
        import time  # noqa: PLC0415
        text = "Northwind Labs moved 1,200 rows for Acme on 2026-03-01 and did not stop. " * 2800
        t = time.perf_counter()
        F.verify(text, text[: len(text) // 2])
        F.added(text, F.Sources([text]))
        F.added("Aa Bb 1 " * 25000, F.Sources(["x"]))
        self.assertLess(time.perf_counter() - t, 10.0)


def lost(before, after, **kw):
    """The LOST lines verify reports, and whether it passed the fact check (floor off)."""
    ok, rc, lines = F.verify(before, after, floor=0, **kw)
    return rc != 1, [x for x in lines if x.startswith("LOST") or x.startswith("    ")]


def new_facts(rewrite, *sources, **kw):
    return [(k, i) for _n, k, i, _l in F.added(rewrite, F.Sources(list(sources)), **kw)]


class FactParity(unittest.TestCase):
    """A fact that counts when it is added must count when it is cut, and
    a change to its currency, unit or version is a change, in both checks."""

    def test_a_name_cut_anywhere_is_lost(self):
        tail = " We ship it on the agreed day."
        cases = [
            ("Acme approved the plan for the rollout." + tail, tail.strip(), "Acme"),
            ("Dana and the team approved the plan." + tail, "The team approved the plan." + tail, "Dana"),
            ("Stripe signed the order form last week." + tail, tail.strip(), "Stripe"),
            ("The plan is late. Maren owns it now." + tail, "The plan is late." + tail, "Maren"),
            ("- Northwind asked for the export.\n- We ship it on the agreed day.", "- We ship it on the agreed day.",
             "Northwind"),
            ("Brightwater Labs approved the plan." + tail, "The plan was approved." + tail, "Labs"),
            ("We met Priya on Friday." + tail, "We met on Friday." + tail, "Priya"),
        ]
        for before, after, name in cases:
            with self.subTest(before=before[:40]):
                ok, rows = lost(before, after)
                self.assertFalse(ok, rows)
                self.assertTrue(any(name in r for r in rows), rows)
        # And the added side flags the same names when they arrive.
        self.assertEqual(new_facts("Acme approved it. Stripe signed.", "A customer approved it."),
                         [("name", "Acme"), ("name", "Stripe")])

    def test_ordinary_sentence_starts_are_not_names(self):
        tail = " The export runs nightly at 2 AM for every customer."
        for first in ("However, the plan changed.", "Customers asked for it twice.", "Deploying took a day.",
                      "Prior to the merge, tests ran.", "Meanwhile the team waited.", "Regardless, it shipped.",
                      "Uses of the old flag are gone.", "Deploy it on the agreed day.", "Ship it when ready."):
            with self.subTest(first=first):
                ok, rows = lost(first + tail, tail.strip())
                self.assertTrue(ok, rows)

    def test_a_name_ending_in_ly_at_a_sentence_start_is_a_name(self):
        """Ledgerly or Kelly opening a sentence is a name; an adverb made from an ordinary word
        ("Quickly", "Surprisingly", "Happily", "Silently") is not."""
        for before, after, name in (("Ledgerly 3.4.0 ships on March 31, 2027.", "3.4.0 ships on March 31, 2027.",
                                     "Ledgerly"),
                                    ("Kelly signed the order form. We ship on Friday.", "We ship on Friday.", "Kelly")):
            with self.subTest(name=name):
                ok, rows = lost(before, after)
                self.assertFalse(ok, rows)
                self.assertTrue(any(name in r for r in rows), rows)
                self.assertIn(("name", name), new_facts(before, after))
        tail = " The export runs nightly at 2 AM for every customer."
        for first in ("Quickly, the plan changed.", "Surprisingly, it held.", "Happily the team agreed.",
                      "Silently the job failed.", "Finally, it shipped.", "Notably, it is fast.", "Frankly, it slipped.",
                      "Strictly, it is late.", "Merely a delay.", "Supply is short."):
            with self.subTest(first=first):
                ok, rows = lost(first + tail, tail.strip())
                self.assertTrue(ok, rows)

    def test_words_the_linter_says_to_cut_are_not_lost_names(self):
        tail = " The export writes 12 files per run for the finance team."
        for first in ("Furthermore, the export is faster.", "Moreover, it is faster.", "Additionally, it is faster.",
                      "Studies show that speed matters.", "Experts say speed matters.", "Research shows speed matters.",
                      "In today's rapidly evolving AI landscape, speed matters.", "As an AI language model, I agree.",
                      "Slower builds cost money.", "Nonetheless, the team waited.", "Indeed, it shipped.",
                      "Ultimately, speed wins."):
            with self.subTest(first=first):
                ok, rows = lost(first + tail, tail.strip())
                self.assertTrue(ok, rows)
        # A name a rule only passes over with a wildcard is still a name.
        for before, name in (("It's not just Acme, it's every customer." + tail, "Acme"),
                             ("Furthermore, Acme approved it." + tail, "Acme"),
                             ("Studies show Northwind Labs grew." + tail, "Northwind Labs")):
            with self.subTest(before=before[:40]):
                ok, rows = lost(before, tail.strip())
                self.assertFalse(ok, rows)
                self.assertTrue(any(name in r for r in rows), rows)

    def test_a_flagged_scene_opener_is_cut_whole_names_and_all(self):
        """The class: a scene opener is cut as a clause, so no word in it is a lost name, wherever
        the word sits in it. A name after the opener's clause is still a name."""
        tail = " We cut build time from 20 to 8 minutes."
        for first in ("In the age of AI, teams ship faster.", "In the age of Generative AI, teams ship faster.",
                      "In a world where OpenAI ships weekly, teams ship faster.",
                      "In today's fast-paced SaaS landscape, teams ship faster.",
                      "With the rise of LLM Copilots, teams ship faster."):
            with self.subTest(first=first):
                ok, rows = lost(first + tail, "Teams ship faster." + tail)
                self.assertTrue(ok, rows)
        ok, rows = lost("In the age of AI, Acme ships faster." + tail, "Teams ship faster." + tail)
        self.assertFalse(ok, rows)
        self.assertTrue(any("Acme" in r for r in rows), rows)
        self.assertFalse(any(r.strip() == "AI" for r in rows), rows)

    def test_ordinary_capitalised_words_in_titles_and_sentence_starts_are_not_names(self):
        """A conference abstract: "Attendees" opens a sentence and "Scale" sits in a Title Case
        title. Neither is a name; a real name in the same places still is."""
        body = ("In the age of AI, observability matters. Attendees will learn how Corvex cut alert "
                "noise by 40%. Deployments got calmer. Readiness reviews got shorter.")
        after = "Corvex cut alert noise by 40%, and its reviews got shorter."
        for title in ("Delving into Observability at Scale\n\n", "# Delving Into Observability At Scale\n\n",
                      "Title: Delving into Observability at Scale\n", "## Observability Practices That Scale\n\n"):
            with self.subTest(title=title.strip()):
                ok, rows = lost(title + body, after)
                self.assertTrue(ok, rows)
        # Real names are still caught: in a title with evidence elsewhere, on a list line, at a
        # sentence start, and mid-sentence.
        cases = [
            ("# Corvex Observability Review\n\nCorvex cut noise by 40%. We met Priya on it.",
             "Noise fell by 40%. We met Priya on it.", "Corvex"),
            ("Maren Holt, Priya Shah\n\nThey cut noise by 40% this quarter.", "Noise fell by 40% this quarter.",
             "Maren Holt"),
            ("Stripe signed the order form. Noise fell by 40%.", "Noise fell by 40%.", "Stripe"),
            ("We moved the alerts to Grafana. Noise fell by 40%.", "We moved the alerts. Noise fell by 40%.",
             "Grafana"),
            ("## Moving To GitHub Actions\n\nNoise fell by 40%.", "Noise fell by 40%.", "GitHub"),
        ]
        for before, after_, name in cases:
            with self.subTest(before=before[:40]):
                ok, rows = lost(before, after_)
                self.assertFalse(ok, rows)
                self.assertTrue(any(name in r for r in rows), rows)
        # A name from the user's names config counts in a title too.
        ok, rows = lost("# Delving Into Corvex At Scale\n\nNoise fell by 40%.", "Noise fell by 40%.",
                        known=F.known_names(["Corvex"]))
        self.assertFalse(ok, rows)

    def test_a_rejected_name_says_how_to_waive_it(self):
        ok, rc, lines = F.verify("Acme approved the plan. We ship on the agreed day.", "We ship on the agreed day.")
        self.assertEqual(rc, 1)
        self.assertTrue(any('--allow-drop "Acme"' in x and "do not put it back" in x for x in lines), lines)

    def test_an_added_negation_is_reported_as_added(self):
        before = "We have refunded every order from the March outage."
        ok, rc, lines = F.verify(before, "We have not refunded every order from the March outage.", floor=0)
        self.assertEqual(rc, 1, lines)
        self.assertTrue(any(x.startswith("ADDED negation") for x in lines), lines)
        self.assertFalse(any(x.startswith("LOST") for x in lines), lines)
        self.assertFalse(any("deleted a fact" in x for x in lines), lines)
        self.assertTrue(any("changed a fact" in x for x in lines), lines)
        # A dropped negation is still LOST, and a waived one passes.
        ok, rc, lines = F.verify("We have not refunded every order from the March outage.", before, floor=0)
        self.assertTrue(any(x.startswith("LOST negation") for x in lines), lines)
        ok, rc, lines = F.verify(before, "We have not refunded every order from the March outage.", floor=0,
                                 allow_drop=("refunded",))
        self.assertTrue(ok, lines)

    def test_the_floor_message_says_how_to_pass_a_targeted_edit(self):
        ok, rc, lines = F.verify("Our team meets every week to plan the next release of the export tool.",
                                 "Our team meets weekly to plan the next release of the export tool.", floor=15)
        self.assertEqual(rc, 2, lines)
        self.assertIn("--floor 0", lines[-1])
        self.assertIn('"floor": 0', lines[-1])
        # The floor is opt-in: by default the same targeted edit passes.
        import deslop_config as C  # noqa: PLC0415
        self.assertEqual(C.DEFAULTS["floor"], 0)
        ok, rc, lines = F.verify("Our team meets every week to plan the next release of the export tool.",
                                 "Our team meets weekly to plan the next release of the export tool.")
        self.assertTrue(ok, lines)

    def test_no_rule_word_in_a_bad_example_is_a_lost_name(self):
        """The class: cutting a default rule's own BAD example never loses a word that rule names."""
        tail = " The export writes 12 files per run."
        rules = {r.name: r for r in L.builtin_rules(optional=True)}
        for s in json.loads(L.DEFAULT_RULES.read_text(encoding="utf-8"))["rules"]:
            r = rules[s["name"]]
            if r.rx is None:
                continue
            lit = L.literal_words(r)
            for bad in s.get("examples", {}).get("bad", []):
                bad = T.unescape(bad)
                bad = bad[0].upper() + bad[1:]
                _ok, _rc, lines = F.verify(bad + tail, tail.strip(), floor=0)
                names, on = [], False
                for x in lines:
                    if x.startswith("LOST"):
                        on = x.startswith("LOST name")
                    elif on and x.startswith("    "):
                        names.append(x.strip())
                with self.subTest(rule=s["name"], bad=bad[:40]):
                    self.assertEqual([n for n in names if n.lower() in lit], [])

    def test_a_dropped_number_with_a_unit_is_not_hidden_by_the_same_number_elsewhere(self):
        before = "The migration took 2 weeks. We hired 2 engineers."
        ok, rows = lost(before, "We hired 2 engineers.")
        self.assertFalse(ok, rows)
        ok, rows = lost(before, "The migration took two weeks. We hired 2 engineers.")
        self.assertTrue(ok, rows)

    def test_a_dropped_count_is_not_hidden_by_the_same_value_with_another_noun(self):
        cases = [
            ("Three customers asked for the export. We fixed 3 bugs in May.", "We fixed 3 bugs in May.",
             "Three customers"),
            ("We serve 40 teams. The plan has 40 seats.", "The plan has 40 seats.", "40 teams"),
            ("We serve 40 teams. The plan costs $40.", "The plan costs $40.", "40 teams"),
            ("Revenue grew 2% and churn fell 2 points.", "Revenue grew 2% and churn fell.", "fell 2 points"),
            ("We serve 40 teams. Ticket count: 40.", "Ticket count: 40.", "40 teams"),
            ("We serve 40 teams in 3 regions.", "We serve teams in 3 regions.", "40 teams"),
            ("The migration took 2 weeks. We hired 2 engineers.", "We hired 2 engineers. It took 3 weeks.",
             "2 weeks"),
        ]
        for before, after, gone in cases:
            with self.subTest(after=after):
                ok, rows = lost(before, after)
                self.assertFalse(ok, rows)
                self.assertIn(f"    {gone}", rows)
                ok, rows = lost(before, after, allow_drop=(gone,))
                self.assertTrue(ok, rows)
        # The number alone waives it too: --allow-drop "40" covers "40 teams".
        ok, rows = lost("We serve 40 teams. The plan has 40 seats.", "The plan has 40 seats.", allow_drop=("40",))
        self.assertTrue(ok, rows)

    def test_a_count_said_another_way_is_kept(self):
        for before, after in (("We serve 40 teams.", "We serve 40 engineering teams."),
                              ("We serve 40 engineering teams today.", "We serve 40 teams."),
                              ("We moved 4,212 rows today for the team.", "Rows moved: 4,212."),
                              ("It takes 3 business days to ship it to you.", "It takes 3 days."),
                              ("Three customers asked for it.", "3 customers asked."),
                              ("The plan costs $40.", "The plan costs $40 a seat."),
                              ("We serve 40 teams. The plan has 40 seats.", "40 seats, 40 teams."),
                              ("We serve 40 teams.", "Teams served: 40."),
                              ("We serve 40 teams.", "We serve 40 of our teams."),
                              ("We fixed 3 bugs.", "We fixed 3 of the bugs."),
                              ("| Teams | 40 |\n| --- | --- |\n", "We serve 40 teams."),
                              ("The 40-person team shipped it.", "The team of 40 people shipped it."),
                              ("Churn fell 2 points.", "Churn fell 2 percentage points."),
                              ("The rollout takes 3-5 weeks.", "The rollout takes three to five weeks."),
                              ("We grew from 10 to 40 teams.", "We grew to 40 teams, from 10."),
                              ("- 3 regions\n- 40 teams\n", "We serve 40 teams in 3 regions.")):
            with self.subTest(after=after):
                ok, rows = lost(before, after)
                self.assertTrue(ok, rows)

    def test_each_count_needs_its_own_number_with_its_own_noun(self):
        """Every number is one fact, matched one to one: a number with its own noun never keeps a
        count of another noun that only stands near it, and one copy never keeps two."""
        table = "| Metric | Value |\n| --- | --- |\n| Teams | 40 |\n| Seats | 40 |\n"
        cases = [
            ("C3", "Three customers asked and two churned.", "Two customers asked and three churned."),
            ("A19", "We serve 40 teams across 40 cities.", "We serve teams across 40 cities."),
            ("B5", "We serve 40 teams across 40 cities and 3 regions.",
             "We serve teams in 40 cities across 3 regions."),
            ("B8", "The pilot ran 6 weeks with 6 teams.", "The pilot ran 6 weeks with teams."),
            ("A2", "Three customers asked for the export. We fixed 3 bugs customers reported.",
             "We fixed 3 bugs customers reported."),
            ("A18", "Five customers churned and five renewed.", "Five customers renewed."),
            ("A22", "The export writes 4,212 rows. The table has 4,212 columns, rows aside.",
             "The table has 4,212 columns, rows aside."),
            ("table", table, "| Metric | Value |\n| --- | --- |\n| Seats | 40 |\n"),
            ("table swap", table, "| Metric | Value |\n| --- | --- |\n| Seats | 40 |\n| Desks | 40 |\n"),
            ("list", "- Teams: 40\n- Seats: 40\n", "- Seats: 40\n"),
            ("list swap", "- Teams: 40\n", "- Seats: 40\n"),
            ("B4", "We serve 40 teams in 12 cities.", "We serve 12 teams in 40 cities."),
            ("C1", "We have 40 teams and 12 seats.", "We have 12 teams and 40 seats."),
            ("B1", "Revenue grew 2 points and churn fell 2 points.", "Revenue grew 2 points."),
        ]
        for name, before, after in cases:
            with self.subTest(case=name):
                ok, rc, lines = F.verify(before, after, floor=0)
                self.assertEqual(rc, 1, lines)
                self.assertTrue(any(x.startswith("LOST number") for x in lines), lines)
        ok, rows = lost("Revenue grew 2 points and churn fell 2 points.", "Revenue grew 2 points.")
        self.assertIn("    fell 2 points", rows)

    def test_a_date_number_word_or_version_in_another_form_is_kept(self):
        for before, after in (("It ships on March 3, 2026.", "It ships on 3 March 2026."),
                              ("It ships on March 3, 2026.", "It ships on 2026-03-03."),
                              ("We onboarded twenty-five customers.", "We onboarded 25 customers."),
                              ("We onboarded 25 customers.", "We onboarded twenty-five customers."),
                              ("1 customer asked for it.", "One customer asked for it."),
                              ("One customer asked for it.", "1 customer asked for it."),
                              ("Our 3rd release fixed it.", "Our third release fixed it."),
                              ("It is 10x faster.", "It is 10 times faster."),
                              ("The v2.1 API is live.", "Version 2.1 of the API is live.")):
            with self.subTest(after=after):
                ok, rows = lost(before, after)
                self.assertTrue(ok, rows)
                self.assertEqual(new_facts(after, before), [])
        # Still facts: a cut date, "twenty-five" with 25 staff left, "one" counting a noun.
        for before, after in (("It ships on March 3. We have 3 regions.", "It ships soon. We have 3 regions."),
                              ("We onboarded twenty-five customers. We have 25 staff.",
                               "We onboarded customers. We have 25 staff."),
                              ("One customer asked. We fixed 1 bug.", "We fixed 1 bug."),
                              ("Our 3rd release fixed it. We have 3 regions.", "Our release fixed it. We have 3 regions.")):
            with self.subTest(after=after):
                ok, rows = lost(before, after)
                self.assertFalse(ok, rows)
        # "No one" and "one of them" count nothing.
        ok, rows = lost("No one replied. One of them left.", "Nobody replied. One left.")
        self.assertFalse(any("number" in r for r in rows), rows)

    def test_known_false_alarms_clear_with_allow_drop(self):
        """As the README says: a count reworded to lose its noun and a minus said as a noun are
        reported as lost, and --allow-drop clears each; an ordinal word on the cut side and a swap
        with no words of its own are not checked."""
        for before, after, tok in (
                ("Our 40 enterprise teams renewed.", "Our enterprise teams renewed, all 40 of them.", "40"),
                ("The EU has 40 teams and the US has 12 teams.", "The US has 12 teams; the EU has 40.", "40"),
                ("Churn was -2% this quarter.", "Churn saw a 2% drop this quarter.", "-2%")):
            with self.subTest(before=before):
                self.assertFalse(lost(before, after)[0])
                self.assertTrue(lost(before, after, allow_drop=(tok,))[0])
        self.assertTrue(lost("We finished third in the bake-off. We have 3 regions.", "We have 3 regions.")[0])
        self.assertTrue(lost("Onboarding and review take 14 days and 3 days.",
                             "Onboarding and review take 3 days and 14 days.")[0])

    def test_a_contraction_at_a_sentence_start_is_no_name(self):
        ok, rows = lost("Thanks for the update. Don't hesitate to reach out. We shipped it.", "We shipped it.")
        self.assertTrue(ok, rows)

    def test_a_sentence_cut_whole_takes_its_negation_unchecked(self):
        """As the README says: a cut sentence with no hard fact in it is not checked, negated or
        not. A negation is checked for a flip, not for a cut."""
        for before in ("The export was not fast. We shipped it.", "Nothing failed. We shipped it."):
            with self.subTest(before=before):
                ok, rows = lost(before, "We shipped it.")
                self.assertTrue(ok, rows)

    def test_a_changed_currency_unit_or_version_is_lost_and_new(self):
        cases = [
            ("The seat price is $5 per month, billed yearly.", "The seat price is €5 per month."),
            ("The seat price is $5 per month, billed yearly.", "The seat price is 5 cents per month."),
            ("The seat price is $5 per month, billed yearly.", "The seat price is £5 per month."),
            ("The seat price is USD 5 per month, billed yearly.", "The seat price is EUR 5 per month."),
            ("The box has 16GB of memory for the export.", "The box has 16MB of memory."),
            ("The box has 16 GB of memory for the export.", "The box has 16 TB of memory."),
            ("The p99 is 5ms on the new path, measured weekly.", "The p99 is 5s on the new path."),
            ("The run takes 4 minutes on the new path, measured weekly.", "The run takes 4 hours."),
            ("Ship v3 of the exporter in Q2, after the review.", "Ship v2 of the exporter in Q2."),
            ("Ship v3.1 of the exporter in Q2, after the review.", "Ship v3.2 of the exporter in Q2."),
        ]
        for before, after in cases:
            with self.subTest(after=after):
                ok, rows = lost(before, after)
                self.assertFalse(ok, rows)
                self.assertTrue(new_facts(after, before), "the added side must flag it too")
        # A currency dropped is a loss; the added side sees nothing new in a bare number.
        ok, rows = lost("The seat price is $5 per month, billed yearly.", "The seat price is 5 per month.")
        self.assertFalse(ok, rows)

    def test_the_same_fact_in_other_words_passes(self):
        cases = [
            ("The seat price is $5 per month, billed yearly to every team.", "The seat is 5 dollars a month."),
            ("The seat price is USD 5 per month, billed yearly to every team.", "The seat is $5 a month."),
            ("The box has 16GB of memory for the nightly export job.", "The box has 16 GB of memory."),
            ("The p99 is 5 seconds on the new path, measured weekly.", "The p99 is 5s on the new path."),
            ("The run takes 4 minutes on the new path, measured weekly.", "The run takes 4 min."),
            ("We moved 1.2k rows on the new path, measured weekly.", "We moved 1,200 rows."),
            ("Ship v3 of the exporter in Q2, after the review is done.", "Ship v3 in Q2."),
        ]
        for before, after in cases:
            with self.subTest(after=after):
                ok, rows = lost(before, after)
                self.assertTrue(ok, rows)
                self.assertEqual(new_facts(after, before), [])

    def test_number_words_and_digits_are_one_fact(self):
        for before, after in (("We need 3 reviewers for this change before it ships.", "We need three reviewers."),
                              ("We need three reviewers for this change before it ships.", "We need 3 reviewers."),
                              ("Twelve teams asked for the export this quarter.", "12 teams asked for it."),
                              ("It took 20 minutes to run on the old parser.", "It took twenty minutes.")):
            with self.subTest(after=after):
                ok, rows = lost(before, after)
                self.assertTrue(ok, rows)
                self.assertEqual(new_facts(after, before), [])
        ok, rows = lost("We need three reviewers for this change before it ships.", "We need reviewers.")
        self.assertFalse(ok, rows)
        ok, rows = lost("We need three reviewers for this change before it ships.", "We need 4 reviewers.")
        self.assertFalse(ok, rows)


class NegationParaphrase(unittest.TestCase):
    """A negation said another way is the same fact; a dropped one is still caught, and
    --allow-drop WORD waives one on purpose in both checks."""
    SRC = "The export does not support SSO yet, and the team will add it in the spring release."

    def test_paraphrases_that_keep_the_meaning_pass(self):
        cases = [
            (self.SRC, "The export lacks SSO support until the spring release."),
            (self.SRC, "The export is without SSO support until the spring release."),
            (self.SRC, "SSO is unsupported in the export until the spring release."),
            ("The job cannot export rows to the old bucket on weekends.", "The job fails to export rows on weekends."),
            ("The page is missing the export button on mobile today.", "The page lacks an export button on mobile."),
            ("The call does not block the main thread at all.", "The call is non-blocking on the main thread."),
        ]
        for before, after in cases:
            with self.subTest(after=after):
                ok, rows = lost(before, after)
                self.assertTrue(ok, rows)
                self.assertEqual([k for k, _i in new_facts(after, before)], [])

    def test_a_dropped_negation_is_still_caught(self):
        for after in ("The export supports SSO.", "The export has SSO support.", "SSO is supported in the export.",
                      "The export now supports SSO in the spring release."):
            with self.subTest(after=after):
                ok, rows = lost(self.SRC, after)
                self.assertFalse(ok, rows)
                self.assertIn("negation", [k for k, _i in new_facts(after, self.SRC)])
        ok, rows = lost("The export lacks SSO support for now, the team says.", "The export has SSO support.")
        self.assertFalse(ok, rows)

    def test_allow_drop_waives_a_negation_in_both_checks(self):
        after = "The export supports SSO."
        for tok in ("support", "supports", "not support"):
            with self.subTest(tok=tok):
                ok, rows = lost(self.SRC, after, allow_drop=(tok,))
                self.assertTrue(ok, rows)
                self.assertEqual(new_facts(after, self.SRC, allow=(tok,)), [])
        ok, rows = lost(self.SRC, after, allow_drop=("export",))
        self.assertFalse(ok, rows)

    def test_a_subject_negation_matches_a_negation_said_another_way(self):
        """ "Nothing", "nobody", "no one" and "none" negate the claim their clause makes."""
        cases = [
            ("The charge was not caused by anything on your end.", "Nothing on your end caused the charge."),
            ("Nothing on your end caused the charge.", "The charge was not caused by anything on your end."),
            ("The old export is not read by anyone.", "Nobody reads the old export."),
            ("Nobody reads the log.", "No one reads the log."),
            ("The jobs did not fail last night.", "None of the jobs failed last night."),
            ("The export never failed.", "The export has never failed."),
            ("Nothing changed. The export works.", "The export works."),
        ]
        for before, after in cases:
            with self.subTest(after=after):
                ok, rows = lost(before, after)
                self.assertTrue(ok, rows)
                self.assertEqual([k for k, _i in new_facts(after, before)], [])

    def test_a_dropped_or_added_subject_negation_is_caught(self):
        for before, after in (("Nothing caused the charge.", "The bank caused the charge."),
                              ("Nothing on your end caused the charge.", "Your end caused the charge."),
                              ("No one approved the plan.", "The team approved the plan."),
                              ("Nobody uses the old export.", "Everyone uses the old export."),
                              ("None of the jobs failed.", "The jobs failed."),
                              ("The export never failed.", "The export failed.")):
            with self.subTest(before=before):
                ok, rows = lost(before, after)
                self.assertFalse(ok, rows)
                self.assertTrue(any("negation" in r for r in rows), rows)
                self.assertIn("negation", [k for k, _i in new_facts(after, before)])
        ok, _rc, lines = F.verify("The bank caused the charge.", "Nothing caused the charge.", floor=0)
        self.assertFalse(ok)
        self.assertTrue(any(ln.startswith("ADDED negation") for ln in lines), lines)
        self.assertIn("negation", [k for k, _i in new_facts("Nothing caused the charge.", "The bank caused the charge.")])
        for tok, before in (("nothing", "Nothing caused the charge."), ("no one", "No one approved the plan.")):
            with self.subTest(tok=tok):
                after = "The bank caused the charge." if tok == "nothing" else "The team approved the plan."
                ok, rows = lost(before, after, allow_drop=(tok, "The", "bank", "team"))
                self.assertTrue(ok, rows)

    def test_check_takes_the_waiver_for_both_sides(self):
        import deslop_config as C  # noqa: PLC0415
        import deslop_gate as G  # noqa: PLC0415
        cfg = C.load()
        ok, out, _rp = G.run_check("The export supports SSO.", cfg, before=self.SRC, write=False)
        self.assertFalse(ok)
        ok, out, _rp = G.run_check("The export supports SSO.", cfg, before=self.SRC, allow_drop=("support",),
                                   write=False)
        self.assertTrue(ok, out)


class NumberParts(unittest.TestCase):
    """A number fact holds every part that changes its meaning: its sign, direction, bound and
    rate as well as its value, unit and scale, and what it is said of. Each part counts on both
    sides: cut (verify) and added (a rewrite against its sources)."""

    def assert_lost(self, before, after):
        ok, rows = lost(before, after)
        self.assertFalse(ok, rows)

    def assert_kept(self, before, after):
        ok, rows = lost(before, after)
        self.assertTrue(ok, rows)

    def test_a_sign_is_part_of_the_number(self):
        for before, after in (("Net churn moved by -2% this quarter.", "Net churn moved by 2% this quarter."),
                              ("Churn was -2% in Q3 2026.", "Churn was 2% in Q3 2026."),
                              ("Net margin moved -4 points last quarter.", "Net margin moved 4 points last quarter."),
                              ("The account balance is -$500 today.", "The account balance is $500 today."),
                              ("The temperature hit -5 degrees overnight.", "The temperature hit 5 degrees overnight."),
                              ("Churn changed by +2% this quarter.", "Churn changed by -2% this quarter."),
                              ("NPS went from -10 to 15.", "NPS went from 10 to 15."),
                              ("The error is ±2%.", "The error is 2%."),
                              ("NRR moved minus 3 points.", "NRR moved 3 points.")):
            with self.subTest(before=before):
                self.assert_lost(before, after)
                self.assertNotEqual(new_facts(after, before), [])
        # A minus said as a down word, a plus dropped, a dash in a range or an id: all kept.
        for before, after in (("Net churn moved by -2% this quarter.", "Net churn moved down 2% this quarter."),
                              ("Churn changed by +2% this quarter.", "Churn changed by 2% this quarter."),
                              ("Migration takes 3-5 weeks.", "Migration takes 3 to 5 weeks."),
                              ("Ship ABC-123 by Friday.", "Ship ABC-123 Friday.")):
            with self.subTest(before=before):
                self.assert_kept(before, after)
                self.assertEqual(new_facts(after, before), [])

    def test_a_direction_is_part_of_the_number(self):
        self.assert_lost("Churn is down 2% this quarter.", "Churn is up 2% this quarter.")
        self.assertNotEqual(new_facts("Churn is up 2% this quarter.", "Churn is down 2% this quarter."), [])
        ok, rows = lost("Revenue grew 2 points and churn fell 2 points.", "Revenue grew 2 points.")
        self.assertIn("    fell 2 points", rows)
        # Most verbs say no direction, so a direction is only checked against another one.
        for before, after in (("Churn is down 2% this quarter.", "Churn fell 2% this quarter."),
                              ("The team cut build time by 40 percent.", "Build time fell 40%.")):
            with self.subTest(before=before):
                self.assert_kept(before, after)
                self.assertEqual(new_facts(after, before), [])

    def test_a_bound_is_part_of_the_number(self):
        for before, after in (("We need at least 5 seats.", "We need 5 seats."),
                              ("We need at least 5 seats.", "We need up to 5 seats."),
                              ("The connector requires SDK 4.2 or later.", "The connector requires SDK 4.2."),
                              ("We have more than 40 teams.", "We have 40 teams."),
                              ("We have roughly 40 teams.", "We have 40 teams."),
                              ("We have about 40 teams.", "We have over 40 teams.")):
            with self.subTest(before=before):
                self.assert_lost(before, after)
        self.assertNotEqual(new_facts("We need at least 5 seats.", "We need 5 seats."), [])
        self.assertNotEqual(new_facts("We need at least 5 seats.", "We need up to 5 seats."), [])
        # The same bound in other words is kept; a word that is often no bound ("about", "over")
        # may go, and a hedge added is no new fact.
        for before, after in (("We need at least 5 seats.", "We need 5 or more seats."),
                              ("We need 10+ seats.", "We need at least 10 seats."),
                              ("We have about 40 teams.", "We have 40 teams."),
                              ("We talked about 3 bugs.", "We discussed 3 bugs."),
                              ("It finished over 3 sprints.", "It finished in 3 sprints.")):
            with self.subTest(before=before):
                self.assert_kept(before, after)
                self.assertEqual(new_facts(after, before), [])
        self.assertEqual(new_facts("We have about 40 teams.", "We have 40 teams."), [])

    def test_a_rate_is_part_of_the_number(self):
        for before, after in (("Pricing is $49 per seat per month.", "Pricing is $49 per seat per year."),
                              ("The plan costs $49 per seat per month.", "The plan costs $49 per seat."),
                              ("The plan costs $49 a month.", "The plan costs $49 a year."),
                              ("The plan costs $49/month.", "The plan costs $49/year."),
                              ("We process 3,000 requests per second.", "We process 3,000 requests per minute.")):
            with self.subTest(before=before):
                self.assert_lost(before, after)
        ok, rows = lost("Pricing is $49 per seat per month.", "Pricing is $49 per seat per year.")
        self.assertIn("    $49 per seat per month", rows)
        self.assertNotEqual(new_facts("Pricing is $49 per seat per year.", "Pricing is $49 per seat per month."), [])
        for before, after in (("It costs $40 per month.", "It costs $40 a month."),
                              ("It costs $40 per month.", "It costs $40/month."),
                              ("It costs $40 per month.", "It costs $40 monthly."),
                              ("The export writes 12,400 rows per run.", "Each run writes 12,400 rows."),
                              ("A month ago we hired 3 engineers.", "We hired 3 engineers a month ago.")):
            with self.subTest(before=before):
                self.assert_kept(before, after)
                self.assertEqual(new_facts(after, before), [])

    def test_two_values_swapped_between_two_subjects_are_lost(self):
        for before, after in (
                ("Onboarding takes 14 days and security review takes 3 days.",
                 "Onboarding takes 3 days and security review takes 14 days."),
                ("Retention is 92% for enterprise and 78% for SMB.", "Retention is 78% for enterprise and 92% for SMB."),
                ("Support tickets: 340 in April, 410 in May.", "Support tickets: 410 in April, 340 in May."),
                ("- API freeze: May 4, 2026 (Dana)\n- Code freeze: May 18, 2026 (Raj)\n",
                 "- API freeze: May 18, 2026 (Dana)\n- Code freeze: May 4, 2026 (Raj)\n"),
                ("- Owner: Dana, due 2026-05-04\n- Owner: Raj, due 2026-05-18\n",
                 "- Owner: Dana, due 2026-05-18\n- Owner: Raj, due 2026-05-04\n"),
                ("- API freeze: 2026-05-04\n- Code freeze: 2026-05-18", "- Code freeze: 2026-05-04\n- API freeze: 2026-05-18"),
                ("Beta starts May 4, 2026 and GA starts May 18, 2026.", "Beta starts May 18, 2026 and GA starts May 4, 2026.")):
            with self.subTest(before=before[:40]):
                self.assert_lost(before, after)
                if "Support tickets" not in before:
                    self.assertNotEqual(new_facts(after, before), [])
        self.assertIn(("number", '14 days (swapped with 3 days: a source says it with "Onboarding")'),
                      new_facts("Onboarding takes 3 days and security review takes 14 days.",
                                "Onboarding takes 14 days and security review takes 3 days."))
        ok, rows = lost("Onboarding takes 14 days and security review takes 3 days.",
                        "Onboarding takes 3 days and security review takes 14 days.")
        self.assertIn("    14 days (swapped with 3 days)", rows)
        before = "- API freeze: May 4, 2026 (Dana)\n- Code freeze: May 18, 2026 (Raj)\n"
        after = "- API freeze: May 18, 2026 (Dana)\n- Code freeze: May 4, 2026 (Raj)\n"
        ok, rows = lost(before, after, allow_drop=("May 4, 2026", "May 18, 2026"))
        self.assertTrue(ok, rows)
        # The same values said of the same subjects in other words are kept.
        for before, after in (
                ("- Dana owns the API freeze on May 4, 2026.\n- Raj owns the code freeze on May 18, 2026.\n",
                 "Dana: API freeze, May 4, 2026. Raj: code freeze, May 18, 2026."),
                ("Onboarding takes 14 days and security review takes 3 days.",
                 "Security review takes 3 days; onboarding takes 14 days."),
                ("NPS is 42 this quarter, up from 35.", "NPS rose from 35 to 42 this quarter.")):
            with self.subTest(before=before[:40]):
                self.assert_kept(before, after)
                self.assertEqual(new_facts(after, before), [])

    def test_a_label_line_and_a_sentence_say_the_same_number(self):
        for before, after in (("The budget is $120,000.", "Budget: $120,000."),
                              ("The contractor budget is $120,000.", "Contractor budget: $120,000."),
                              ("Our uptime last month was 99.95%.", "Uptime last month: 99.95%."),
                              ("Uptime last month: 99.95%.", "Our uptime last month was 99.95%."),
                              ("We spent $40k on ads.", "Ad spend: $40k."),
                              ("The contractor budget is $120,000.", "Contractor budget: $120k.")):
            with self.subTest(before=before):
                self.assert_kept(before, after)
                self.assertEqual(new_facts(after, before), [])
        # A label whose words are not in the sentence keeps nothing.
        self.assert_lost("The budget is $120,000.", "Headcount: $120,000.")

    def test_a_spelled_percent_is_the_percent(self):
        for before, after in (("Revenue grew by twenty-five percent this year.", "Revenue grew 25% this year."),
                              ("Revenue grew twenty-five percent.", "Revenue grew 25 percent."),
                              ("Revenue grew 25 percent.", "Revenue grew twenty-five percent."),
                              ("Revenue grew five percent.", "Revenue grew 5%."),
                              ("Revenue grew 25%.", "Revenue grew twenty-five percent."),
                              ("We missed by 3 percent.", "We missed by three percent.")):
            with self.subTest(before=before):
                self.assert_kept(before, after)
                self.assertEqual(new_facts(after, before), [])
        self.assert_lost("Revenue grew five percent.", "Revenue grew 5 points.")

    def test_version_and_v_are_one_fact_both_ways(self):
        for before, after in (("Version 2.1 of the API ships Friday.", "The v2.1 API ships Friday."),
                              ("The v2.1 API ships Friday.", "Version 2.1 of the API ships Friday."),
                              ("Version 3.2 of the SDK ships Friday.", "SDK v3.2 ships Friday."),
                              ("Version 3.2 of the SDK ships Friday.", "SDK version 3.2 ships Friday.")):
            with self.subTest(before=before):
                self.assert_kept(before, after)
                self.assertEqual(new_facts(after, before), [])
        self.assert_lost("Version 2.1 of the API ships Friday.", "The v2.2 API ships Friday.")

    def test_an_adjective_opening_a_sentence_is_no_name(self):
        self.assert_kept("Annual recurring revenue is now $2.4 million.", "ARR is $2.4M.")


# Rewrites of PM prose: L drops or swaps a fact and must fail both checks; H says the same facts
# in other words and must pass both.
REWRITES = [
    ("L1", "L", "We shipped 3 of the 5 planned features in Q3 2026.", "We shipped 3 features in Q3 2026."),
    ("L2", "L", "Launch moved from Q3 2026 to Q4 2026.", "Launch moved to Q4 2026."),
    ("L3", "L", "Beta opens in Q3 2026 for design partners.", "Beta opens in Q3 2027 for design partners."),
    ("L4", "L", "Migration takes 3-5 weeks per region.", "Migration takes 3 weeks per region."),
    ("L5", "L", "We need between 10 and 12 engineers for the rebuild.", "We need 12 engineers for the rebuild."),
    ("L6", "L", "Trial conversion rose 4 percentage points to 22%.", "Trial conversion rose 4% to 22%."),
    ("L7", "L", "The Q1 budget is $120k for contractors.", "The Q1 budget is $120M for contractors."),
    ("L8", "L", "ARR reached $2.4M, up from $1.9M last year.", "ARR reached $2.4M."),
    ("L9", "L", "Onboarding takes 14 days and security review takes 3 days.",
     "Onboarding takes 3 days and security review takes 14 days."),
    ("L10", "L", "The connector requires SDK 4.2 or later.", "The connector requires SDK 4.1 or later."),
    ("L11", "L", "The fix shipped in v2.3.1 on Tuesday.", "The fix shipped in v2.3 on Tuesday."),
    ("L12", "L", "We have 40 active enterprise teams and 12 trial teams.",
     "We have 12 active enterprise teams and 40 trial teams."),
    ("L13", "L", "Latency fell 20% in the EU and 20% in the US.", "Latency fell 20% in the EU."),
    ("L14", "L", "| Metric | Value |\n| --- | --- |\n| Weekly actives | 4,800 |\n| Paying teams | 310 |\n"
     "| Churned teams | 12 |\n", "| Metric | Value |\n| --- | --- |\n| Weekly actives | 4,800 |\n| Paying teams | 310 |\n"),
    ("L15", "L", "| Segment | Teams |\n| --- | --- |\n| Paying | 310 |\n| Trial | 95 |\n",
     "| Segment | Teams |\n| --- | --- |\n| Paying | 95 |\n| Trial | 310 |\n"),
    ("L16", "L", "- API freeze: May 4, 2026 (Dana)\n- Code freeze: May 18, 2026 (Raj)\n",
     "- API freeze: May 18, 2026 (Dana)\n- Code freeze: May 4, 2026 (Raj)\n"),
    ("L17", "L", "- Beta: June 2, 2026\n- GA: July 14, 2026\n", "- GA: July 14, 2026\n"),
    ("L18", "L", "We interviewed twelve customers and eight admins.", "We interviewed twelve customers."),
    ("L19", "L", "Only one region failed over during the drill.", "Only two regions failed over during the drill."),
    ("L20", "L", "Retention is 92% for enterprise and 78% for SMB.", "Retention is 78% for enterprise and 92% for SMB."),
    ("L21", "L", "Net churn moved by -2% this quarter.", "Net churn moved by 2% this quarter."),
    ("L22", "L", "The p95 latency is 180 ms after the fix.", "The p95 latency is 180 s after the fix."),
    ("L23", "L", "Pricing is $49 per seat per month.", "Pricing is $49 per seat per year."),
    ("L24", "L", "Headcount: 14 engineers, 3 designers and 2 PMs.", "Headcount: 14 engineers, 2 designers and 3 PMs."),
    ("L25", "L", "The rollout reached 25% of tenants by March 3 and 100% by March 17.",
     "The rollout reached 100% of tenants by March 17."),
    ("L26", "L", "- Owner: Dana, due 2026-05-04\n- Owner: Raj, due 2026-05-18\n",
     "- Owner: Dana, due 2026-05-18\n- Owner: Raj, due 2026-05-04\n"),
    ("L27", "L", "Support tickets: 340 in April, 410 in May.", "Support tickets: 410 in April, 340 in May."),
    ("L28", "L", "We closed 12 deals in Q3 2026 and 12 in Q4 2026.", "We closed 12 deals in Q4 2026."),
    ("L29", "L", "The SLA is 99.9% uptime and 4-hour response.", "The SLA is 99.9% uptime."),
    ("L30", "L", "Three of the five pilots converted.", "Three pilots converted."),
    ("H1", "H", "Launch is planned for Q3 2026.", "Launch: Q3 2026."),
    ("H2", "H", "Migration will take between 3 and 5 weeks.", "Migration takes 3-5 weeks."),
    ("H3", "H", "We need between 10 and 12 engineers.", "We need 10-12 engineers."),
    ("H4", "H", "Revenue grew by twenty-five percent this year.", "Revenue grew 25% this year."),
    ("H5", "H", "The contractor budget is $120,000.", "Contractor budget: $120k."),
    ("H6", "H", "Annual recurring revenue is now $2.4 million.", "ARR is $2.4M."),
    ("H7", "H", "The release is scheduled for 15 May 2026.", "Release: May 15, 2026."),
    ("H8", "H", "Version 3.2 of the SDK ships Friday.", "SDK v3.2 ships Friday."),
    ("H9", "H", "There is one open P1 bug.", "One P1 bug is open."),
    ("H10", "H", "Forty active enterprise teams use the export today.", "40 active enterprise teams use the export."),
    ("H11", "H", "The pilot lasted two weeks in total.", "The pilot ran 2 weeks."),
    ("H12", "H", "| Metric | Value |\n| --- | --- |\n| Weekly actives | 4,800 |\n| Paying teams | 310 |\n",
     "- Weekly actives: 4,800\n- Paying teams: 310\n"),
    ("H13", "H", "- Paying teams: 310\n- Trial teams: 95\n", "We have 310 paying teams and 95 trial teams."),
    ("H14", "H", "Conversion rose 4 percentage points.", "Conversion rose 4 points."),
    ("H15", "H", "Latency dropped 30 percent, from 200 ms to 140 ms.", "Latency dropped 30%, from 200 ms to 140 ms."),
    ("H16", "H", "The team of 6 engineers finished in 3 sprints.", "6 engineers finished in 3 sprints."),
    ("H17", "H", "- Dana owns the API freeze on May 4, 2026.\n- Raj owns the code freeze on May 18, 2026.\n",
     "Dana: API freeze, May 4, 2026. Raj: code freeze, May 18, 2026."),
    ("H18", "H", "In Q3 2026 we closed 12 deals worth $1.5M in total.", "We closed 12 deals worth $1.5M in Q3 2026."),
    ("H19", "H", "We run a 2-week sprint.", "Our sprint is 2 weeks."),
    ("H20", "H", "We onboarded 1,200 users in 30 days.", "We onboarded 1200 users in 30 days."),
    ("H21", "H", "Each nightly run takes 45 minutes.", "Each nightly run takes 45 min."),
    ("H22", "H", "The EU region serves 40 active enterprise teams; we plan to add 10 more by Q4 2026.",
     "EU serves 40 active enterprise teams and will add 10 more by Q4 2026."),
    ("H23", "H", "Release 2026.3 ships on 2026-03-15.", "Release 2026.3 ships March 15, 2026."),
    ("H24", "H", "We hired three engineers this month: Ana, Ben and Chen.",
     "We hired 3 engineers this month: Ana, Ben and Chen."),
    ("H25", "H", "NPS is 42 this quarter, up from 35.", "NPS rose from 35 to 42 this quarter."),
    ("H26", "H", "Our response time SLA is 4 hours.", "Our SLA: 4-hour response time."),
    ("H27", "H", "Weekly active users grew from 3,100 to 4,800 between March and May.",
     "Weekly active users grew from 3,100 in March to 4,800 in May."),
    ("H28", "H", "The team cut build time by 40 percent, to 6 minutes.", "Build time fell 40%, to 6 minutes."),
]


class Rewrites(unittest.TestCase):
    def test_every_rewrite_gets_its_expected_result_in_verify_and_check(self):
        import deslop_config as C  # noqa: PLC0415
        import deslop_gate as G  # noqa: PLC0415
        cfg = C.load()
        self.assertEqual(len(REWRITES), 58)
        for name, kind, before, after in REWRITES:
            with self.subTest(case=name):
                ok, rows = lost(before, after)
                passed, out, _rp = G.run_check(after, cfg, before=before, floor=0, write=False)
                if kind == "L":
                    self.assertFalse(ok, rows)
                    self.assertFalse(passed, out)
                else:
                    self.assertTrue(ok, rows)
                    self.assertTrue(passed, out)


# More rewrites of PM prose (L01 to L35 and H01 to H25, then p01 to p21 and h01 to h12): order
# in "from X to Y", subjects held by quarters, years, versions, percentiles and tiers, directions,
# bounds, names and dates traded between rows. ALLOWED are the listed refusals (README, "What the
# checks see"): each fails as it stands and passes with the --allow-drop flag given.
REWRITES_2 = [
    ('L01', 'L', 'Activation rose from 31% to 38% after the new checklist shipped.',
     'Activation fell from 38% to 31% after the new checklist shipped.'),
    ('L02', 'L', 'Activation went from 31% to 38% after the checklist shipped.',
     'Activation went from 38% to 31% after the checklist shipped.'),
    ('L03', 'L', 'Trial-to-paid conversion increased by 12% in October.',
     'Trial-to-paid conversion decreased by 12% in October.'),
    ('L04', 'L', 'Error rate is less than 1% on the new pipeline.',
     'Error rate is 1% on the new pipeline.'),
    ('L05', 'L', 'We saw fewer than 5 P1 incidents in November.',
     'We saw 5 P1 incidents in November.'),
    ('L06', 'L', 'The redesign makes checkout up to 30% faster.',
     'The redesign makes checkout 30% faster.'),
    ('L07', 'L', 'Each region needs at most 3 on-call engineers.',
     'Each region needs at least 3 on-call engineers.'),
    ('L08', 'L', 'Gross margin moved -4 points this quarter, to 61%.',
     'Gross margin moved 4 points this quarter, to 61%.'),
    ('L09', 'L', 'Monthly burn is −$1.2M against plan.',
     'Monthly burn is $1.2M against plan.'),
    ('L10', 'L', 'NPS in the EU is -12 after the outage.',
     'NPS in the EU is 12 after the outage.'),
    ('L11', 'L', 'The Pro plan costs $15 per user per month.',
     'The Pro plan costs $15 per month.'),
    ('L12', 'L', 'The team ships 2 releases a week.',
     'The team ships 2 releases a month.'),
    ('L13', 'L', 'Storage is billed at $0.02 per GB per day.',
     'Storage is billed at $0.02 per GB per month.'),
    ('L14', 'L', 'Android crash rate is 1.2%. iOS crash rate is 0.4%.',
     'Android crash rate is 0.4%. iOS crash rate is 1.2%.'),
    ('L15', 'L', 'Design review is on March 9, 2026 and engineering review is on March 16, 2026.',
     'Design review is on March 16, 2026 and engineering review is on March 9, 2026.'),
    ('L16', 'L', '| Owner | Workstream | Due |\n| --- | --- | --- |\n| Priya | Billing migration | 2026-04-06 |\n| Marco | Search rewrite | 2026-05-11 |',
     '| Owner | Workstream | Due |\n| --- | --- | --- |\n| Priya | Billing migration | 2026-05-11 |\n| Marco | Search rewrite | 2026-04-06 |'),
    ('L17', 'L', 'Priya owns the billing migration and Marco owns the search rewrite.',
     'Marco owns the billing migration and Priya owns the search rewrite.'),
    ('L18', 'L', 'We support iOS 17 and later.',
     'We support iOS 17.'),
    ('L19', 'L', 'The SDK needs Python 3.10+ to run.',
     'The SDK needs Python 3.10 to run.'),
    ('L20', 'L', 'Q3 ARR is $4.8M and Q3 MRR is $400k.',
     'Q3 ARR is $400k and Q3 MRR is $4.8M.'),
    ('L21', 'L', 'Hiring plan: 6 engineers in Q1 2026 and 2 in Q2 2026.',
     'Hiring plan: 2 engineers in Q1 2026 and 6 in Q2 2026.'),
    ('L22', 'L', 'The rollout takes 6 weeks across 3 regions.',
     'The rollout takes 6 months across 3 regions.'),
    ('L23', 'L', 'Pricing for the add-on is $40k to $60k a year.',
     'Pricing for the add-on is $40k to $80k a year.'),
    ('L24', 'L', 'Paid search CAC rose $18 to $142 this month.',
     'Paid search CAC rose $142 this month.'),
    ('L25', 'L', 'Enterprise churn is 1.1% and SMB churn is 3.4%; we expect both to fall in Q2.',
     'Enterprise churn is 3.4% and SMB churn is 1.1%; we expect both to fall in Q2.'),
    ('L26', 'L', '- Beta: Dana, June 2, 2026\n- GA: Omar, July 14, 2026',
     '- Beta: Omar, June 2, 2026\n- GA: Dana, July 14, 2026'),
    ('L27', 'L', 'Release 4.2 fixed 17 bugs and release 4.3 fixed 9 bugs.',
     'Release 4.2 fixed 9 bugs and release 4.3 fixed 17 bugs.'),
    ('L28', 'L', 'Support costs €300k a year.',
     'Support costs $300k a year.'),
    ('L29', 'L', 'Median time to first value is 11 minutes for new admins and 4 minutes for invited users.',
     'Median time to first value is 4 minutes for new admins and 11 minutes for invited users.'),
    ('L30', 'L', 'Usage grew 18% month over month, the fastest since launch.',
     'Usage grew 18% year over year, the fastest since launch.'),
    ('L31', 'L', 'Self-serve revenue was up 9% while sales-led revenue was down 9%.',
     'Self-serve revenue was down 9% while sales-led revenue was up 9%.'),
    ('L32', 'L', 'We will deprecate API v1 on 2026-09-30 and API v2 on 2027-03-31.',
     'We will deprecate API v1 on 2027-03-31 and API v2 on 2026-09-30.'),
    ('L33', 'L', 'More than 10 customers asked for SSO.',
     '10 customers asked for SSO.'),
    ('L34', 'L', 'Latency at p99 is 480 ms and at p50 is 90 ms.',
     'Latency at p99 is 90 ms and at p50 is 480 ms.'),
    ('L35', 'L', 'Five of the 8 pilot accounts renewed.',
     'Five pilot accounts renewed.'),
    ('H01', 'H', 'By March 31, 2026, we will migrate 120 tenants to the new cluster.',
     'We will migrate 120 tenants to the new cluster by March 31, 2026.'),
    ('H02', 'H', 'Android crash rate fell to 0.8%. iOS crash rate fell to 0.5%.',
     'Crash rates fell to 0.8% on Android and 0.5% on iOS.'),
    ('H03', 'H', '- Owner: Priya\n- Due: May 12, 2026\n- Budget: $30k',
     'Priya owns it, due May 12, 2026, with a budget of $30k.'),
    ('H04', 'H', 'Signups were 1,240 in May and 1,410 in June.',
     '| Month | Signups |\n| --- | --- |\n| May | 1,240 |\n| June | 1,410 |'),
    ('H05', 'H', 'Support volume decreased by 4% after the help center launch.',
     'Support volume is down 4% since the help center launch.'),
    ('H06', 'H', 'Activation went from 31% to 38% after the checklist shipped.',
     'Activation is 38%, up from 31%, since the checklist shipped.'),
    ('H07', 'H', 'Every change needs a minimum of 3 reviewers.',
     'Every change needs at least 3 reviewers.'),
    ('H08', 'H', 'The Pro plan costs $15 per user per month.',
     'Pro: $15/user/month.'),
    ('H09', 'H', 'Version 4.0 of the mobile app ships on Tuesday.',
     'Mobile app v4.0 ships Tuesday.'),
    ('H10', 'H', 'Twelve percent of trials converted in November.',
     'In November, 12% of trials converted.'),
    ('H11', 'H', 'Search latency dropped 30% and checkout latency dropped 12%.',
     'Checkout latency dropped 12% and search latency dropped 30%.'),
    ('H12', 'H', 'We now have more than 200 paying customers.',
     'We now have over 200 paying customers.'),
    ('H13', 'H', 'Net revenue retention moved -3% in Q2 2026.',
     'Net revenue retention fell 3% in Q2 2026.'),
    ('H14', 'H', 'NPS fell from 41 to 37 this quarter.',
     'NPS dropped to 37 this quarter, from 41.'),
    ('H15', 'H', 'We hired 4 engineers in October. We also hired 2 designers in October.',
     'In October we hired 4 engineers and 2 designers.'),
    ('H16', 'H', '| Metric | Value |\n| --- | --- |\n| Weekly active teams | 3,450 |\n| Seats sold | 21,000 |',
     'Weekly active teams reached 3,450, and we have sold 21,000 seats.'),
    ('H17', 'H', 'Revenue was $4.2M in Q2 2026, up 12% from Q1 2026.',
     'Q2 2026 revenue: $4.2M, up 12% on Q1 2026.'),
    ('H18', 'H', 'The data team spends $2,000 per month on the warehouse.',
     'Warehouse spend is $2,000 monthly for the data team.'),
    ('H19', 'H', '- 2026-04-06: Priya, billing migration\n- 2026-05-11: Marco, search rewrite',
     '| Due | Owner | Workstream |\n| --- | --- | --- |\n| 2026-04-06 | Priya | Billing migration |\n| 2026-05-11 | Marco | Search rewrite |'),
    ('H20', 'H', 'Churn is down 0.5 points to 2.1%.',
     'Churn fell 0.5 points to 2.1%.'),
    ('H21', 'H', 'The import used to take 19 minutes and now takes 4 minutes.',
     'The import now takes 4 minutes, down from 19.'),
    ('H22', 'H', 'Our Q3 2026 goal is 1.5 million API calls a day.',
     'Q3 2026 goal: 1.5M API calls per day.'),
    ('H23', 'H', 'Enterprise churn is 1.1% and SMB churn is 3.4%.',
     'SMB churn is 3.4%; enterprise churn is 1.1%.'),
    ('H24', 'H', 'Release 4.2 fixed 17 bugs. Release 4.3 fixed 9 bugs.',
     'Release 4.2 fixed 17 bugs and release 4.3 fixed 9.'),
    ('H25', 'H', 'Median time to first value is 11 minutes for new admins and 4 minutes for invited users.',
     'New admins reach first value in a median of 11 minutes; invited users in 4 minutes.'),
    ('p01', 'L', '| Workstream | Due |\n| --- | --- |\n| Billing migration | 2026-04-06 |\n| Search rewrite | 2026-05-11 |',
     '| Workstream | Due |\n| --- | --- |\n| Billing migration | 2026-05-11 |\n| Search rewrite | 2026-04-06 |'),
    ('p02', 'L', '- Billing migration: due 2026-04-06\n- Search rewrite: due 2026-05-11',
     '- Billing migration: due 2026-05-11\n- Search rewrite: due 2026-04-06'),
    ('p03', 'L', '| Owner | Due |\n| --- | --- |\n| Priya | 2026-04-06 |\n| Marco | 2026-05-11 |',
     '| Owner | Due |\n| --- | --- |\n| Priya | 2026-05-11 |\n| Marco | 2026-04-06 |'),
    ('p04', 'L', '| Owner | Workstream | Seats |\n| --- | --- | --- |\n| Priya | Billing | 120 |\n| Marco | Search | 45 |',
     '| Owner | Workstream | Seats |\n| --- | --- | --- |\n| Priya | Billing | 45 |\n| Marco | Search | 120 |'),
    ('p05', 'L', '- Owner: Priya\n- Reviewer: Marco',
     '- Owner: Marco\n- Reviewer: Priya'),
    ('p06', 'L', 'The app runs on Android 12 or higher.',
     'The app runs on Android 12.'),
    ('p07', 'L', 'The app runs on iOS 17+.',
     'The app runs on iOS 17.'),
    ('p08', 'L', 'Requires Chrome 120 or newer.',
     'Requires Chrome 120.'),
    ('p09', 'L', 'Churn went from 5% to 3% this year.',
     'Churn went from 3% to 5% this year.'),
    ('p10', 'L', 'NPS rose from 35 to 42.',
     'NPS rose from 42 to 35.'),
    ('p11', 'L', 'ARR grew from $1.9M to $2.4M.',
     'ARR grew from $2.4M to $1.9M.'),
    ('p12', 'L', 'In 2025 we had 40 customers; in 2026 we have 90 customers.',
     'In 2025 we had 90 customers; in 2026 we have 40 customers.'),
    ('p13', 'L', 'Tier 1 tickets are answered in 2 hours and tier 2 tickets in 8 hours.',
     'Tier 1 tickets are answered in 8 hours and tier 2 tickets in 2 hours.'),
    ('p14', 'L', 'EU revenue rose 5% and US revenue fell 5%.',
     'EU revenue fell 5% and US revenue rose 5%.'),
    ('p15', 'L', 'Q1 2026 revenue was $3.1M and Q2 2026 revenue was $3.6M.',
     'Q1 2026 revenue was $3.6M and Q2 2026 revenue was $3.1M.'),
    ('p16', 'L', 'Support costs dropped by 8% this quarter.',
     'Support costs climbed by 8% this quarter.'),
    ('p17', 'L', 'Signups declined 6% in May.',
     'Signups increased 6% in May.'),
    ('p18', 'L', 'Uptime was 99.95% in October.',
     'Uptime was 99.5% in October.'),
    ('p19', 'L', 'The contract is worth $1.2M over 3 years.',
     'The contract is worth $1.2M over 2 years.'),
    ('p20', 'L', 'The pilot needs no more than 4 weeks.',
     'The pilot needs 4 weeks.'),
    ('p21', 'L', 'Ticket backlog shrank to 120 from 340.',
     'Ticket backlog shrank to 340 from 120.'),
    ('h01', 'H', 'We fixed 3 bugs in March and 3 bugs in April.',
     'We fixed 3 bugs each in March and April.'),
    ('h02', 'H', 'Revenue was $4.2M in Q2 2026.',
     'Q2 2026 revenue: $4.2M.'),
    ('h03', 'H', 'Revenue was $4.2M in Q2 2026, up 12% from Q1 2026.',
     'Q2 2026 revenue was $4.2M, up 12% from Q1 2026.'),
    ('h04', 'H', 'Every change needs a minimum of 3 reviewers.',
     'Every change needs 3 or more reviewers.'),
    ('h05', 'H', 'We expect no more than 4 weeks of work.',
     'We expect at most 4 weeks of work.'),
    ('h06', 'H', '- Owner: Priya\n- Due: May 12, 2026',
     '| Owner | Due |\n| --- | --- |\n| Priya | May 12, 2026 |'),
    ('h07', 'H', 'Version 2.1 of the API ships Friday.',
     'The v2.1 API ships Friday.'),
    ('h08', 'H', 'Revenue grew by twenty-five percent this year.',
     'Revenue grew 25% this year.'),
    ('h09', 'H', 'Churn was -2% in Q3 2026.',
     'Churn was down 2% in Q3 2026.'),
    ('h10', 'H', 'The budget is $120,000.',
     'Budget: $120,000.'),
    ('h11', 'H', 'Annual recurring revenue is now $2.4 million.',
     'ARR is $2.4M.'),
    ('h12', 'H', 'Latency at p99 is 480 ms and at p50 is 90 ms.',
     'p50 latency is 90 ms; p99 is 480 ms.'),
]
ALLOWED = {"H21": ("19",), "H24": ("9",), "h01": ("3 bugs",)}


class Rewrites2(unittest.TestCase):
    def test_every_rewrite_gets_its_expected_result_in_verify_and_check(self):
        import deslop_config as C  # noqa: PLC0415
        import deslop_gate as G  # noqa: PLC0415
        cfg = C.load()
        self.assertEqual(len(REWRITES_2), 93)
        for name, kind, before, after in REWRITES_2:
            with self.subTest(case=name):
                ok, rows = lost(before, after)
                passed, out, _rp = G.run_check(after, cfg, before=before, floor=0, write=False)
                if kind == "L" or name in ALLOWED:
                    self.assertFalse(ok, rows)
                    self.assertFalse(passed, out)
                else:
                    self.assertTrue(ok, rows)
                    self.assertTrue(passed, out)
                if name in ALLOWED:
                    ok, rows = lost(before, after, allow_drop=ALLOWED[name])
                    passed, out, _rp = G.run_check(after, cfg, before=before, floor=0, write=False,
                                                   allow_drop=ALLOWED[name])
                    self.assertTrue(ok, rows)
                    self.assertTrue(passed, out)

    def test_a_swap_with_no_words_of_its_own_is_caught_by_the_added_check_alone(self):
        # "Release 4.2 fixed 17 bugs": the version is the subject, and check --source sees it.
        self.assertNotEqual(new_facts("Release 4.2 fixed 9 bugs and release 4.3 fixed 17 bugs.",
                                      "Release 4.2 fixed 17 bugs and release 4.3 fixed 9 bugs."), [])
        self.assertNotEqual(new_facts("Marco owns the billing migration and Priya owns the search rewrite.",
                                      "Priya owns the billing migration and Marco owns the search rewrite."), [])

    def test_a_count_kept_once_of_two_reports_one_gone(self):
        ok, rows = lost("We fixed 3 bugs in March and 3 bugs in April.", "We fixed 3 bugs each in March and April.")
        self.assertIn("    3 bugs (1 of 2 gone)", rows)

    def test_allow_drop_of_a_signed_number_clears_both_checks(self):
        import deslop_config as C  # noqa: PLC0415
        import deslop_gate as G  # noqa: PLC0415
        cfg = C.load()
        before, after = "Churn moved -2% in Q3.", "Churn saw a 2% drop in Q3."
        passed, out, _rp = G.run_check(after, cfg, before=before, floor=0, write=False)
        self.assertFalse(passed, out)
        passed, out, _rp = G.run_check(after, cfg, before=before, floor=0, write=False, allow_drop=("-2%",))
        self.assertTrue(passed, out)
        self.assertEqual(new_facts(after, before, allow=("-2%",)), [])

    def test_a_table_header_word_is_no_name_and_no_more_than_is_a_bound(self):
        self.assertEqual(new_facts("| Workstream | Owner |\n| --- | --- |\n| Billing | Priya |",
                                   "Priya owns billing."), [])
        self.assertEqual(F.negation_flips("The pilot takes 4 weeks.", "The pilot takes no more than 4 weeks."), [])
        ok, rows = lost("The pilot takes no more than 4 weeks.", "The pilot takes 4 weeks.")
        self.assertFalse(ok, rows)


# A third table of PM rewrites (L01 to L32 and H01 to H30, then probes): numbers traded between
# table rows labelled by a quarter, year, version, tier or percentile; values traded between two
# dates in one sentence; names traded between versions; and honest rewrites that move a time
# phrase, put prose into a "Label:" line or a table, cut a word between a number and its noun, or
# say "will not" as "No". s08 ("Germany" to "German") is a changed name, as the name rules say.
REWRITES_3 = [
    ('L01', 'L', 'Revenue grew from $2.1M in Q3 to $2.6M in Q4.',
     'Revenue grew from $2.6M in Q3 to $2.1M in Q4.'),
    ('L02', 'L', 'Headcount was 42 at the end of 2025 and will be 55 at the end of 2026.',
     'Headcount was 55 at the end of 2025 and will be 42 at the end of 2026.'),
    ('L03', 'L', 'Weekly active users went up 7% in the US and down 3% in Germany.',
     'Weekly active users went down 7% in the US and up 3% in Germany.'),
    ('L04', 'L', 'Owners: Lena (payments), Raj (identity).',
     'Owners: Raj (payments), Lena (identity).'),
    ('L05', 'L', 'Ana will run the pricing test and Tom will write the launch email.',
     'Tom will run the pricing test and Ana will write the launch email.'),
    ('L06', 'L', '| Milestone | Date |\n| --- | --- |\n| Beta | 2026-02-10 |\n| GA | 2026-03-24 |',
     '| Milestone | Date |\n| --- | --- |\n| Beta | 2026-03-24 |\n| GA | 2026-02-10 |'),
    ('L07', 'L', 'The desktop app is supported on macOS 14 and above.',
     'The desktop app is supported on macOS 14.'),
    ('L08', 'L', 'The agent runs on Windows 11 and newer.',
     'The agent runs on Windows 11.'),
    ('L09', 'L', 'p95 latency is 220 ms and p99 latency is 610 ms.',
     'p95 latency is 610 ms and p99 latency is 220 ms.'),
    ('L10', 'L', 'Conversion dropped from 4.1% to 3.2% after the paywall change.',
     'Conversion dropped from 3.2% to 4.1% after the paywall change.'),
    ('L11', 'L', 'Churn fell to 2.4% from 3.0% this quarter.',
     'Churn fell to 3.0% from 2.4% this quarter.'),
    ('L12', 'L', 'We cut onboarding time from 9 days to 4 days.',
     'We cut onboarding time from 4 days to 9 days.'),
    ('L13', 'L', 'Sessions were up 4% on web and down 4% on mobile.',
     'Sessions were down 4% on web and up 4% on mobile.'),
    ('L14', 'L', 'Version 3.1 adds SSO; version 3.2 adds SCIM.',
     'Version 3.1 adds SCIM; version 3.2 adds SSO.'),
    ('L15', 'L', 'Q4 2025 NRR was 104% and Q1 2026 NRR was 111%.',
     'Q4 2025 NRR was 111% and Q1 2026 NRR was 104%.'),
    ('L16', 'L', 'Tier 1 customers get a 4-hour SLA and tier 2 customers get a 24-hour SLA.',
     'Tier 1 customers get a 24-hour SLA and tier 2 customers get a 4-hour SLA.'),
    ('L17', 'L', 'The rollout reaches 10% of users on June 3 and 50% of users on June 10.',
     'The rollout reaches 50% of users on June 3 and 10% of users on June 10.'),
    ('L18', 'L', 'Marketing runs the webinar on May 6 and Sales runs the roadshow on May 20.',
     'Marketing runs the webinar on May 20 and Sales runs the roadshow on May 6.'),
    ('L19', 'L', 'API v2 allows 100 requests per minute; API v3 allows 500 requests per minute.',
     'API v2 allows 500 requests per minute; API v3 allows 100 requests per minute.'),
    ('L20', 'L', 'Budget: $50k for Q1 and $70k for Q2.',
     'Budget: $70k for Q1 and $50k for Q2.'),
    ('L21', 'L', '| Workstream | Owner |\n| --- | --- |\n| Pricing page | Lena |\n| Checkout | Raj |',
     '| Workstream | Owner |\n| --- | --- |\n| Pricing page | Raj |\n| Checkout | Lena |'),
    ('L22', 'L', 'We support Postgres 14+ and MySQL 8+.',
     'We support Postgres 14 and MySQL 8.'),
    ('L23', 'L', 'Checkout response time improved by 40% after the cache change.',
     'Checkout response time worsened by 40% after the cache change.'),
    ('L24', 'L', "We won't ship SSO in Q3.",
     "We'll ship SSO in Q3."),
    ('L25', 'L', 'No customer data left the EU region during the incident.',
     'Customer data left the EU region during the incident.'),
    ('L26', 'L', 'The beta closes on 2026-07-15, two weeks before GA on 2026-07-29.',
     'The beta closes on 2026-07-29, two weeks before GA on 2026-07-15.'),
    ('L27', 'L', 'Uptime SLA rises from 99.9% to 99.95% for enterprise plans.',
     'Uptime SLA rises from 99.95% to 99.9% for enterprise plans.'),
    ('L28', 'L', '| Percentile | Latency |\n| --- | --- |\n| p50 | 120 ms |\n| p90 | 340 ms |',
     '| Percentile | Latency |\n| --- | --- |\n| p50 | 340 ms |\n| p90 | 120 ms |'),
    ('L29', 'L', 'Due dates: design on Jan 12, build on Feb 9.',
     'Due dates: design on Feb 9, build on Jan 12.'),
    ('L30', 'L', 'The pipeline handles 2 million events per hour.',
     'The pipeline handles 2 million events per day.'),
    ('L31', 'L', 'In 2025 the team closed 14 deals; in 2026 it closed 31.',
     'In 2025 the team closed 31 deals; in 2026 it closed 14.'),
    ('L32', 'L', '- 2026-01-12: Lena, pricing page\n- 2026-02-09: Raj, checkout',
     '- 2026-01-12: Raj, pricing page\n- 2026-02-09: Lena, checkout'),
    ('H01', 'H', 'Revenue grew from $2.1M in Q3 to $2.6M in Q4.',
     'Q4 revenue was $2.6M, up from $2.1M in Q3.'),
    ('H02', 'H', 'In 2025 the team closed 14 deals; in 2026 it closed 31 deals.',
     'Deals closed: 14 in 2025, 31 in 2026.'),
    ('H03', 'H', 'p95 latency is 220 ms and p99 latency is 610 ms.',
     'Latency is 220 ms at p95 and 610 ms at p99.'),
    ('H04', 'H', '| Milestone | Date |\n| --- | --- |\n| Beta | 2026-02-10 |\n| GA | 2026-03-24 |',
     'Beta starts on 2026-02-10 and GA follows on 2026-03-24.'),
    ('H05', 'H', 'Ana will run the pricing test and Tom will write the launch email.',
     'Tom will write the launch email; Ana will run the pricing test.'),
    ('H06', 'H', 'Conversion dropped from 4.1% to 3.2% after the paywall change.',
     'After the paywall change, conversion dropped to 3.2% from 4.1%.'),
    ('H07', 'H', 'The desktop app is supported on macOS 14 and above.',
     'The desktop app is supported on macOS 14 or later.'),
    ('H08', 'H', 'Mobile sessions rose 11% and desktop sessions fell 11%.',
     'Desktop sessions fell 11%, while mobile sessions rose 11%.'),
    ('H09', 'H', 'It is worth noting that the rollout reaches 10% of users on June 3 and 50% of users on June 10.',
     'The rollout reaches 10% of users on June 3 and 50% of users on June 10.'),
    ('H10', 'H', 'Our NRR came in at 104% in Q4 2025.',
     'Q4 2025 NRR: 104%.'),
    ('H11', 'H', 'We expect the migration to take a maximum of 6 weeks.',
     'We expect the migration to take at most 6 weeks.'),
    ('H12', 'H', 'No fewer than 12 customers joined the beta.',
     'At least 12 customers joined the beta.'),
    ('H13', 'H', 'Weekly active users went up 7% in the US last month.',
     'US weekly active users increased 7% last month.'),
    ('H14', 'H', 'Priya is the owner of the billing migration, which is due on April 6, 2026.',
     'Priya owns the billing migration, due April 6, 2026.'),
    ('H15', 'H', 'Version 3.1 adds SSO; version 3.2 adds SCIM.',
     'v3.1 adds SSO and v3.2 adds SCIM.'),
    ('H16', 'H', 'The Starter tier allows 3 projects and the Growth tier allows 20 projects.',
     '| Tier | Projects |\n| --- | --- |\n| Starter | 3 |\n| Growth | 20 |'),
    ('H17', 'H', 'We process roughly 2 million events per hour.',
     'We process about 2 million events an hour.'),
    ('H18', 'H', 'Churn decreased by 0.4 percentage points to 2.1%.',
     'Churn fell 0.4 percentage points to 2.1%.'),
    ('H19', 'H', 'Great news! This week we shipped the new onboarding checklist, and activation rose from 27% to 33%. Additionally, the team closed 9 support tickets.',
     'This week we shipped the onboarding checklist, and activation rose from 27% to 33%. The team closed 9 support tickets.'),
    ('H20', 'H', 'The security review is due on March 13, 2026.',
     'Security review due: 2026-03-13.'),
    ('H21', 'H', 'Cash on hand is $8.4 million, which gives us 22 months of runway.',
     'Cash on hand: $8.4M, enough for 22 months of runway.'),
    ('H22', 'H', 'Headcount grew from 42 to 55 this year.',
     'Headcount is 55, up from 42 this year.'),
    ('H23', 'H', 'This release fixes 14 bugs and adds 3 new integrations: Slack, Jira and Asana.',
     'This release fixes 14 bugs and adds 3 integrations: Slack, Jira and Asana.'),
    ('H24', 'H', '- Lena owns the pricing page, due March 2, 2026.\n- Raj owns checkout, due March 16, 2026.',
     '| Workstream | Owner | Due |\n| --- | --- | --- |\n| Pricing page | Lena | March 2, 2026 |\n| Checkout | Raj | March 16, 2026 |'),
    ('H25', 'H', 'We will not launch in the EU until Q3 2026.',
     'No EU launch until Q3 2026.'),
    ('H26', 'H', 'Tier 1 customers get a 4-hour SLA and tier 2 customers get a 24-hour SLA.',
     'The SLA is 4 hours for tier 1 customers and 24 hours for tier 2 customers.'),
    ('H27', 'H', 'MRR went from $80k in January to $95k in March.',
     'MRR grew from $80k in January to $95k in March.'),
    ('H28', 'H', 'In Q2 2026 we plan to hire 3 engineers and 1 designer.',
     'Q2 2026 hiring plan: 3 engineers and 1 designer.'),
    ('H29', 'H', 'Version 4.0 drops support for iOS 15; it requires iOS 16 or later.',
     'Version 4.0 drops iOS 15 support and requires iOS 16 or later.'),
    ('H30', 'H', 'Enterprise deals take 94 days to close on average, and mid-market deals take 41 days.',
     'On average, mid-market deals close in 41 days and enterprise deals in 94 days.'),
    ('p01', 'L', '| Quarter | Revenue |\n| --- | --- |\n| Q1 2026 | $3.1M |\n| Q2 2026 | $3.6M |',
     '| Quarter | Revenue |\n| --- | --- |\n| Q1 2026 | $3.6M |\n| Q2 2026 | $3.1M |'),
    ('p02', 'L', '| Year | Customers |\n| --- | --- |\n| 2025 | 40 |\n| 2026 | 90 |',
     '| Year | Customers |\n| --- | --- |\n| 2025 | 90 |\n| 2026 | 40 |'),
    ('p03', 'L', '| Month | Signups |\n| --- | --- |\n| May | 1,240 |\n| June | 1,410 |',
     '| Month | Signups |\n| --- | --- |\n| May | 1,410 |\n| June | 1,240 |'),
    ('p04', 'L', '| Release | Bugs fixed |\n| --- | --- |\n| 4.2 | 17 |\n| 4.3 | 9 |',
     '| Release | Bugs fixed |\n| --- | --- |\n| 4.2 | 9 |\n| 4.3 | 17 |'),
    ('p05', 'L', '| Tier | Response time |\n| --- | --- |\n| Tier 1 | 2 hours |\n| Tier 2 | 8 hours |',
     '| Tier | Response time |\n| --- | --- |\n| Tier 1 | 8 hours |\n| Tier 2 | 2 hours |'),
    ('p06', 'L', '| Metric | Value |\n| --- | --- |\n| p50 latency | 120 ms |\n| p90 latency | 340 ms |',
     '| Metric | Value |\n| --- | --- |\n| p50 latency | 340 ms |\n| p90 latency | 120 ms |'),
    ('p07', 'L', 'The rollout reaches 10% of users on June 3, and it reaches 50% of users on June 10.',
     'The rollout reaches 50% of users on June 3, and it reaches 10% of users on June 10.'),
    ('p08', 'L', 'Lena owns SSO and Raj owns SCIM.',
     'Lena owns SCIM and Raj owns SSO.'),
    ('p09', 'L', 'SSO ships in 3.1 and SCIM ships in 3.2.',
     'SCIM ships in 3.1 and SSO ships in 3.2.'),
    ('p10', 'L', 'ARR was $12.4M in Q3 and $13.1M in Q4.',
     'ARR was $13.1M in Q3 and $12.4M in Q4.'),
    ('p11', 'L', 'We reach 10% of users on June 3. We reach 50% of users on June 10.',
     'We reach 50% of users on June 3. We reach 10% of users on June 10.'),
    ('p12', 'L', '- Q1: $3.1M\n- Q2: $3.6M',
     '- Q1: $3.6M\n- Q2: $3.1M'),
    ('p13', 'L', '- January: 1,240 signups\n- February: 1,410 signups',
     '- January: 1,410 signups\n- February: 1,240 signups'),
    ('p14', 'L', '| Region | Owner |\n| --- | --- |\n| EMEA | Lena |\n| APAC | Raj |',
     '| Region | Owner |\n| --- | --- |\n| EMEA | Raj |\n| APAC | Lena |'),
    ('p15', 'L', 'Version 3.1 adds Okta login; version 3.2 adds Azure AD login.',
     'Version 3.1 adds Azure AD login; version 3.2 adds Okta login.'),
    ('p16', 'L', 'Revenue: $3.1M in Q1 2026 and $3.6M in Q2 2026.',
     'Revenue: $3.6M in Q1 2026 and $3.1M in Q2 2026.'),
    ('q01', 'H', 'Weekly active users went up 7% in the US last month.',
     'Weekly active users rose 7% in the US last month.'),
    ('q02', 'H', 'Weekly active users went up 7% in the US last month.',
     'Weekly active users increased by 7% in the US last month.'),
    ('q03', 'H', 'Weekly active users were up 7% in the US last month.',
     'Weekly active users increased 7% in the US last month.'),
    ('q04', 'H', 'Signups increased 7% in May.',
     'Signups were up 7% in May.'),
    ('q05', 'H', 'We signed 12 new customers in October.',
     'We signed 12 customers in October.'),
    ('q06', 'H', 'In 2025 we closed 14 deals and in 2026 we closed 31 deals.',
     'Deals closed: 14 in 2025 and 31 in 2026.'),
    ('q07', 'H', 'The Starter plan allows 3 projects.',
     '| Plan | Projects |\n| --- | --- |\n| Starter | 3 |'),
    ('q08', 'H', 'Version 4.0 drops support for iOS 15.',
     'Version 4.0 drops iOS 15 support.'),
    ('q09', 'H', 'We will not launch in the EU until Q3 2026.',
     "We won't launch in the EU until Q3 2026."),
    ('q10', 'H', 'Signups were 1,240 in May and 1,410 in June.',
     '| Month | Signups |\n| --- | --- |\n| May | 1,240 |\n| June | 1,410 |'),
    ('r01', 'L', 'Prices rise 5% on March 1 and 8% on July 1.',
     'Prices rise 8% on March 1 and 5% on July 1.'),
    ('r02', 'L', 'We will hire 3 engineers in March and 5 engineers in June.',
     'We will hire 5 engineers in March and 3 engineers in June.'),
    ('r03', 'L', 'The canary gets 5% of traffic on day 1 and 25% of traffic on day 3.',
     'The canary gets 25% of traffic on day 1 and 5% of traffic on day 3.'),
    ('r04', 'L', 'Lena leads planning in Q1 and Raj leads planning in Q2.',
     'Raj leads planning in Q1 and Lena leads planning in Q2.'),
    ('r05', 'L', 'In 2025 Stripe processed our payments; in 2026 Adyen does.',
     'In 2025 Adyen processed our payments; in 2026 Stripe does.'),
    ('r06', 'L', 'Release 2.4 adds the Salesforce connector and release 2.5 adds the HubSpot connector.',
     'Release 2.4 adds the HubSpot connector and release 2.5 adds the Salesforce connector.'),
    ('r07', 'L', '| Quarter | Revenue | Growth |\n| --- | --- | --- |\n| Q1 | $3.1M | 4% |\n| Q2 | $3.6M | 16% |',
     '| Quarter | Revenue | Growth |\n| --- | --- | --- |\n| Q1 | $3.6M | 4% |\n| Q2 | $3.1M | 16% |'),
    ('r08', 'L', '| Plan | Price |\n| --- | --- |\n| Tier 1 | $20 |\n| Tier 2 | $45 |',
     '| Plan | Price |\n| --- | --- |\n| Tier 1 | $45 |\n| Tier 2 | $20 |'),
    ('r09', 'L', '| Quarter | Owner |\n| --- | --- |\n| Q1 | Lena |\n| Q2 | Raj |',
     '| Quarter | Owner |\n| --- | --- |\n| Q1 | Raj |\n| Q2 | Lena |'),
    ('r10', 'L', '| Quarter | Target date |\n| --- | --- |\n| Q1 | 2026-03-31 |\n| Q2 | 2026-06-30 |',
     '| Quarter | Target date |\n| --- | --- |\n| Q1 | 2026-06-30 |\n| Q2 | 2026-03-31 |'),
    ('s01', 'L', 'Version 3.1 fixed 17 bugs; version 3.2 fixed 9 bugs.',
     'Version 3.1 fixed 9 bugs; version 3.2 fixed 17 bugs.'),
    ('s02', 'L', 'Version 3.1 adds SSO and version 3.2 adds SCIM.',
     'Version 3.1 adds SCIM and version 3.2 adds SSO.'),
    ('s03', 'L', 'Release 3.1 adds SSO; release 3.2 adds SCIM.',
     'Release 3.1 adds SCIM; release 3.2 adds SSO.'),
    ('s04', 'L', 'v3.1 adds SSO; v3.2 adds SCIM.',
     'v3.1 adds SCIM; v3.2 adds SSO.'),
    ('s05', 'H', 'Weekly active users went up 7% in the US last month.',
     'US weekly active users rose 7% last month.'),
    ('s06', 'H', 'Weekly active users went up 7% in the US last month.',
     'Weekly active users in the US increased 7% last month.'),
    ('s07', 'H', 'Weekly active users went up 7% in the US last month.',
     'In the US, weekly active users went up 7% last month.'),
    ('s08', 'L', 'Signups rose 9% in Germany.',
     'German signups rose 9%.'),
    ('s09', 'H', 'Revenue in EMEA grew 12% this quarter.',
     'EMEA revenue grew 12% this quarter.'),
    ('s10', 'L', 'Prices rise 5% on 2026-03-01 and 8% on 2026-07-01.',
     'Prices rise 8% on 2026-03-01 and 5% on 2026-07-01.'),
    ('s11', 'L', '- March 1: prices rise 5%\n- July 1: prices rise 8%',
     '- March 1: prices rise 8%\n- July 1: prices rise 5%'),
    ('s12', 'L', '| Date | Rollout |\n| --- | --- |\n| June 3 | 10% |\n| June 10 | 50% |',
     '| Date | Rollout |\n| --- | --- |\n| June 3 | 50% |\n| June 10 | 10% |'),
    ('x1', 'H', 'NPS rose to 48 last quarter.',
     'Last quarter, NPS rose to 48.'),
    ('x2', 'H', 'Revenue grew 12% this quarter.',
     'This quarter, revenue grew 12%.'),
    ('x3', 'H', 'We shipped 4 releases last month.',
     'Last month we shipped 4 releases.'),
]

# Two swaps or changes per fact part in a table and two in prose, then the same facts said
# another way, which must pass.
ADVERSARIAL = [
    ('sign-T1', 'L', '| Region | NRR change |\n| --- | --- |\n| EMEA | -3% |\n| APAC | +5% |',
     '| Region | NRR change |\n| --- | --- |\n| EMEA | +3% |\n| APAC | -5% |'),
    ('sign-T2', 'L', '| Metric | Change |\n| --- | --- |\n| Churn | -0.4 points |\n| Expansion | +0.4 points |',
     '| Metric | Change |\n| --- | --- |\n| Churn | +0.4 points |\n| Expansion | -0.4 points |'),
    ('sign-P1', 'L', 'EMEA margin moved -2 points and APAC margin moved +2 points.',
     'EMEA margin moved +2 points and APAC margin moved -2 points.'),
    ('sign-P2', 'L', 'Net revenue retention changed by -1.5% in Q3.',
     'Net revenue retention changed by 1.5% in Q3.'),
    ('unit-T1', 'L', '| Plan | Storage |\n| --- | --- |\n| Starter | 50 GB |\n| Pro | 2 TB |',
     '| Plan | Storage |\n| --- | --- |\n| Starter | 50 TB |\n| Pro | 2 TB |'),
    ('unit-T2', 'L', '| Job | Runtime |\n| --- | --- |\n| Export | 4 minutes |\n| Import | 19 minutes |',
     '| Job | Runtime |\n| --- | --- |\n| Export | 4 hours |\n| Import | 19 minutes |'),
    ('unit-P1', 'L', 'The export takes 4 minutes and the import takes 19 seconds.',
     'The export takes 4 seconds and the import takes 19 minutes.'),
    ('unit-P2', 'L', 'Each seat includes 10 GB of storage.',
     'Each seat includes 10 MB of storage.'),
    ('bound-T1', 'L', '| Plan | Seats |\n| --- | --- |\n| Starter | up to 5 |\n| Team | at least 6 |',
     '| Plan | Seats |\n| --- | --- |\n| Starter | at least 5 |\n| Team | up to 6 |'),
    ('bound-T2', 'L', '| Platform | Supported |\n| --- | --- |\n| iOS | 16 and later |\n| Android | 12+ |',
     '| Platform | Supported |\n| --- | --- |\n| iOS | 16 |\n| Android | 12 |'),
    ('bound-P1', 'L', 'Starter allows up to 5 seats and Team requires at least 10 seats.',
     'Starter allows at least 5 seats and Team requires up to 10 seats.'),
    ('bound-P2', 'L', 'Refunds take no more than 7 days.',
     'Refunds take 7 days.'),
    ('rate-T1', 'L', '| Plan | Price |\n| --- | --- |\n| Pro | $15 per user per month |\n| Business | $25 per user per month |',
     '| Plan | Price |\n| --- | --- |\n| Pro | $15 per month |\n| Business | $25 per user per month |'),
    ('rate-T2', 'L', '| Resource | Price |\n| --- | --- |\n| Storage | $0.02 per GB per day |\n| Egress | $0.09 per GB |',
     '| Resource | Price |\n| --- | --- |\n| Storage | $0.02 per GB |\n| Egress | $0.09 per GB per day |'),
    ('rate-P1', 'L', 'Pro costs $15 per user per month and Business costs $300 per year.',
     'Pro costs $15 per year and Business costs $300 per user per month.'),
    ('rate-P2', 'L', 'The API allows 100 requests per minute.',
     'The API allows 100 requests per hour.'),
    ('dir-T1', 'L', '| Region | Change |\n| --- | --- |\n| EU | up 5% |\n| US | down 5% |',
     '| Region | Change |\n| --- | --- |\n| EU | down 5% |\n| US | up 5% |'),
    ('dir-T2', 'L', '| Metric | QoQ |\n| --- | --- |\n| Signups | rose 8% |\n| Churn | fell 2% |',
     '| Metric | QoQ |\n| --- | --- |\n| Signups | fell 8% |\n| Churn | rose 2% |'),
    ('dir-P1', 'L', 'Web sessions rose 4% while mobile sessions fell 4%.',
     'Web sessions fell 4% while mobile sessions rose 4%.'),
    ('dir-P2', 'L', 'Support costs decreased by 12% this quarter.',
     'Support costs increased by 12% this quarter.'),
    ('order-T1', 'L', '| Metric | Change |\n| --- | --- |\n| Activation | from 27% to 33% |\n| Retention | from 61% to 58% |',
     '| Metric | Change |\n| --- | --- |\n| Activation | from 33% to 27% |\n| Retention | from 61% to 58% |'),
    ('order-T2', 'L', '| KPI | Movement |\n| --- | --- |\n| NPS | from 35 to 42 |\n| CSAT | from 81 to 86 |',
     '| KPI | Movement |\n| --- | --- |\n| NPS | from 42 to 35 |\n| CSAT | from 81 to 86 |'),
    ('order-P1', 'L', 'Conversion went from 2.1% to 2.8% after the redesign.',
     'Conversion went from 2.8% to 2.1% after the redesign.'),
    ('order-P2', 'L', 'We cut median build time from 14 minutes to 6 minutes.',
     'We cut median build time from 6 minutes to 14 minutes.'),
    ('subj-T1', 'L', '| Quarter | ARR |\n| --- | --- |\n| Q3 2025 | $8.2M |\n| Q4 2025 | $9.0M |',
     '| Quarter | ARR |\n| --- | --- |\n| Q3 2025 | $9.0M |\n| Q4 2025 | $8.2M |'),
    ('subj-T2', 'L', '| Segment | Churn |\n| --- | --- |\n| Enterprise | 1.1% |\n| SMB | 3.4% |',
     '| Segment | Churn |\n| --- | --- |\n| Enterprise | 3.4% |\n| SMB | 1.1% |'),
    ('subj-P1', 'L', 'Mid-market win rate is 24% and enterprise win rate is 31%.',
     'Mid-market win rate is 31% and enterprise win rate is 24%.'),
    ('subj-P2', 'L', 'Tier 1 tickets get a reply in 1 hour and tier 2 tickets in 4 hours.',
     'Tier 1 tickets get a reply in 4 hours and tier 2 tickets in 1 hour.'),
    ('label-T1', 'L', '| Metric | Value |\n| --- | --- |\n| Weekly signups | 1,240 |\n| Weekly churned | 85 |',
     '| Metric | Value |\n| --- | --- |\n| Weekly signups | 85 |\n| Weekly churned | 1,240 |'),
    ('label-T2', 'L', '| Release | Bugs fixed |\n| --- | --- |\n| v2.4 | 31 |\n| v2.5 | 12 |',
     '| Release | Bugs fixed |\n| --- | --- |\n| v2.4 | 12 |\n| v2.5 | 31 |'),
    ('label-P1', 'L', 'New logos: 14\nExpansions: 9',
     'New logos: 9\nExpansions: 14'),
    ('label-P2', 'L', '- Open bugs: 42\n- Closed bugs: 57',
     '- Open bugs: 57\n- Closed bugs: 42'),
    ('date-T1', 'L', '| Milestone | Date |\n| --- | --- |\n| Code freeze | 2026-05-04 |\n| Launch | 2026-05-18 |',
     '| Milestone | Date |\n| --- | --- |\n| Code freeze | 2026-05-18 |\n| Launch | 2026-05-04 |'),
    ('date-T2', 'L', '| Owner | Due |\n| --- | --- |\n| Lena | March 2, 2026 |\n| Raj | March 16, 2026 |',
     '| Owner | Due |\n| --- | --- |\n| Lena | March 16, 2026 |\n| Raj | March 2, 2026 |'),
    ('date-P1', 'L', 'Code freeze is on May 4 and launch is on May 18.',
     'Code freeze is on May 18 and launch is on May 4.'),
    ('date-P2', 'L', 'Pricing goes up 5% on March 1 and 8% on July 1.',
     'Pricing goes up 8% on March 1 and 5% on July 1.'),
    ('name-T1', 'L', '| Workstream | Owner |\n| --- | --- |\n| Billing | Lena |\n| Search | Raj |',
     '| Workstream | Owner |\n| --- | --- |\n| Billing | Raj |\n| Search | Lena |'),
    ('name-T2', 'L', '| Release | Feature |\n| --- | --- |\n| 3.1 | SSO |\n| 3.2 | SCIM |',
     '| Release | Feature |\n| --- | --- |\n| 3.1 | SCIM |\n| 3.2 | SSO |'),
    ('name-P1', 'L', 'Lena owns billing and Raj owns search.',
     'Raj owns billing and Lena owns search.'),
    ('name-P2', 'L', 'Version 2.4 adds the Salesforce connector; version 2.5 adds the HubSpot connector.',
     'Version 2.4 adds the HubSpot connector; version 2.5 adds the Salesforce connector.'),
    ('ok-subj', 'H', '| Quarter | ARR |\n| --- | --- |\n| Q3 2025 | $8.2M |\n| Q4 2025 | $9.0M |',
     'ARR was $8.2M in Q3 2025 and $9.0M in Q4 2025.'),
    ('ok-date', 'H', 'Pricing goes up 5% on March 1 and 8% on July 1.',
     '- March 1: prices go up 5%\n- July 1: prices go up 8%'),
    ('ok-rate', 'H', 'Pro costs $15 per user per month.',
     'Pro: $15/user/month.'),
    ('ok-dir', 'H', 'Support costs decreased by 12% this quarter.',
     'Support costs fell 12% this quarter.'),
    ('ok-better', 'H', 'Checkout latency improved by 40%.',
     'Checkout latency fell 40%.'),
    ('ok-name', 'H', '| Workstream | Owner |\n| --- | --- |\n| Billing | Lena |\n| Search | Raj |',
     'Lena owns billing; Raj owns search.'),
    ('ok-label', 'H', '- Open bugs: 42\n- Closed bugs: 57',
     'There are 42 open bugs and 57 closed bugs.'),
    ('ok-version', 'H', 'Version 2.4 adds the Salesforce connector; version 2.5 adds the HubSpot connector.',
     'v2.4 adds the Salesforce connector and v2.5 adds the HubSpot connector.'),
    ('ok-bound', 'H', '| Platform | Supported |\n| --- | --- |\n| iOS | 16 and later |\n| Android | 12+ |',
     'We support iOS 16 and later and Android 12 or later.'),
    ('ok-unit', 'H', '| Job | Runtime |\n| --- | --- |\n| Export | 4 minutes |\n| Import | 19 minutes |',
     'The export takes 4 minutes and the import takes 19 minutes.'),
]


def _expect_all(case, table_):
    import deslop_config as C  # noqa: PLC0415
    import deslop_gate as G  # noqa: PLC0415
    cfg = C.load()
    for name, kind, before, after in table_:
        with case.subTest(case=name):
            ok, rows = lost(before, after)
            passed, out, _rp = G.run_check(after, cfg, before=before, floor=0, write=False)
            if kind == "L":
                case.assertFalse(ok and passed, (rows, out))
                case.assertFalse(passed, out)
            else:
                case.assertTrue(ok, rows)
                case.assertTrue(passed, out)


class Rewrites3(unittest.TestCase):
    def test_every_rewrite_gets_its_expected_result_in_verify_and_check(self):
        self.assertEqual(len(REWRITES_3), 113)
        _expect_all(self, REWRITES_3)

    def test_every_fact_part_swapped_in_a_table_or_in_prose_is_caught(self):
        self.assertEqual(len(ADVERSARIAL), 50)
        _expect_all(self, ADVERSARIAL)
        for name, kind, before, after in ADVERSARIAL:
            if kind == "L":
                with self.subTest(case=name):
                    ok, rows = lost(before, after)
                    self.assertFalse(ok, rows)

    def test_the_added_check_alone_catches_a_trade(self):
        # check --source with no --before: values traded between labels, rows, dates and versions.
        for before, after in (
                ("Support tickets: 340 in April, 410 in May.", "Support tickets: 410 in April, 340 in May."),
                ("| Segment | Churn |\n| --- | --- |\n| Enterprise | 1.1% |\n| SMB | 3.4% |",
                 "| Segment | Churn |\n| --- | --- |\n| Enterprise | 3.4% |\n| SMB | 1.1% |"),
                ("Prices rise 5% on March 1 and 8% on July 1.", "Prices rise 8% on March 1 and 5% on July 1."),
                ("Version 3.1 adds SSO; version 3.2 adds SCIM.", "Version 3.1 adds SCIM; version 3.2 adds SSO."),
                ("In 2025 Stripe processed our payments; in 2026 Adyen does.",
                 "In 2025 Adyen processed our payments; in 2026 Stripe does.")):
            with self.subTest(before=before[:40]):
                self.assertNotEqual(new_facts(after, before), [])
        # Names traded between years are reported as names, not as invented numbers.
        got = new_facts("In 2025 Adyen processed our payments; in 2026 Stripe does.",
                        "In 2025 Stripe processed our payments; in 2026 Adyen does.")
        self.assertEqual({k for k, _i in got}, {"name"}, got)

    def test_a_word_cut_between_a_number_and_its_noun_reads_the_same_in_both_checks(self):
        for before, after in (("We signed 12 new customers in October.", "We signed 12 customers in October."),
                              ("We signed 12 customers in October.", "We signed 12 new customers in October.")):
            with self.subTest(after=after):
                ok, rows = lost(before, after)
                self.assertTrue(ok, rows)
                self.assertEqual(new_facts(after, before), [])
        self.assertNotEqual(new_facts("The box has 16MB of memory.", "The box has 16GB of memory."), [])


class Speed(unittest.TestCase):
    """verify, added and fix on 200 KB inputs of the shapes that used to be quadratic. The target
    is under 2 s each; the bound is generous so a slow CI machine does not fail it."""
    BOUND = 8.0

    def test_200kb_shapes(self):
        import time  # noqa: PLC0415
        n = 200_000
        shapes = {
            "one long token": "a" * n, "digits": "1" * n, "dots": "." * n, "dotted digits": "1." * (n // 2),
            "slashes": "a/" * (n // 2), "WordWord": "Word" * (n // 4), "commas": "1," * (n // 2),
            "numbers with nouns": " ".join(f"{i * 7919 % 100000} rows" for i in range(n // 11)),
            "dashes": "a\u2014" * (n // 2), "backticks": "`" + "a" * n,
            "prose": "Northwind Labs moved 1,200 rows for Acme on 2026-03-01 and did not stop. " * (n // 75),
        }
        for name, text in shapes.items():
            with self.subTest(shape=name):
                t = time.perf_counter()
                F.verify(text, text)
                F.verify(text, text[: len(text) // 2])
                F.added(text, F.Sources([text]))
                L.fix(text)
                self.assertLess(time.perf_counter() - t, self.BOUND)


SETS = [{"canonical": "Billing Service", "aliases": ["payments backend", "BS"], "case_sensitive": True,
         "note": "architecture doc"},
        {"canonical": "export job", "aliases": ["dump task"]}]


class Names(T.TempDir, unittest.TestCase):
    def test_two_names_for_one_thing_warn(self):
        text = "The Billing Service is slow.\nThe payments backend times out.\nThe export job runs."
        mixes = N.find_mixes(text, SETS)
        self.assertEqual([m["canonical"] for m in mixes], ["Billing Service"])
        self.assertEqual(mixes[0]["names"]["payments backend"], [2])
        self.assertIn("architecture doc", N.report("x.md", mixes)[0])

    def test_gloss_quotes_and_code_do_not_count(self):
        text = ("The BS (the Billing Service) is slow.\nWe said \"payments backend\" once.\n"
                "Run `payments backend` here.\nThe Billing Service is fine.")
        self.assertEqual(N.find_mixes(text, SETS), [])

    def test_two_names_on_one_line_are_a_mix(self):
        text = "The Billing Service sends invoices. Later the payments backend retries them."
        mixes = N.find_mixes(text, SETS)
        self.assertEqual([m["canonical"] for m in mixes], ["Billing Service"])
        self.assertEqual(mixes[0]["names"], {"Billing Service": [1], "payments backend": [1]})
        # Only a name in brackets right after another is a gloss, either way round.
        for gloss in ("The payments backend (Billing Service) is slow.\nThe Billing Service is fine.",
                      "The BS (also called the Billing Service) is slow.\nThe Billing Service is fine."):
            with self.subTest(gloss=gloss[:30]):
                self.assertEqual(N.find_mixes(gloss, SETS), [])

    def test_bad_sets_are_reported_and_skipped(self):
        ok, bad = N.valid_sets([{"canonical": "x"}, {"aliases": ["y"]}, SETS[1]])
        self.assertEqual(len(ok), 1)
        self.assertEqual(len(bad), 2)

    def test_names_count_in_lint_and_cli(self):
        self.store.mkdir(parents=True)
        (self.store / "config.json").write_text(json.dumps({"names": SETS}), encoding="utf-8")
        p = self.write("a.md", "The Billing Service is slow.\nThe payments backend times out.\n")
        r = T.run([p], store=self.store)
        self.assertIn("warning names", r.stdout)
        r = T.run(["names", p], store=self.store)
        self.assertEqual(r.returncode, 1)
        self.assertIn('Use "Billing Service"', r.stdout)

    def test_no_sets_means_no_names_rule(self):
        self.assertNotIn("names", {r.name for r in L.builtin_rules()})
        r = T.run(["names", self.write("b.md", "Hello.\n")], store=self.store)
        self.assertEqual(r.returncode, 0)
        self.assertIn("no name sets", r.stderr)
        # rules still lists it, under its own heading, so the README's rule table matches.
        out = T.run(["rules"], store=self.store).stdout
        self.assertIn("On once config.json has name sets", out)
        self.assertRegex(out, r"(?m)^names +warning")
        self.store.mkdir(parents=True, exist_ok=True)
        (self.store / "config.json").write_text(json.dumps({"names": SETS}), encoding="utf-8")
        out = T.run(["rules"], store=self.store).stdout
        self.assertNotIn("On once config.json has name sets", out)
        self.assertRegex(out, r"(?m)^names +warning")


class Cli(T.TempDir, unittest.TestCase):
    def test_verify_and_facts_commands(self):
        b = self.write("before.md", BEFORE)
        a = self.write("after.md", BEFORE.replace("4,212", "8,000"))
        r = T.run(["verify", b, a], store=self.store)
        self.assertEqual(r.returncode, 1)
        self.assertIn("LOST number", r.stdout)
        r = T.run(["facts", a, b], store=self.store)
        self.assertEqual(r.returncode, 1)
        self.assertIn("8,000", r.stdout)
        self.assertEqual(T.run(["facts", b, b], store=self.store).returncode, 0)
        self.assertEqual(T.run(["verify", b], store=self.store).returncode, 3)

    def test_help_on_a_command_prints_its_usage(self):
        for cmd in ("verify", "check", "facts", "score"):
            for flag in ("-h", "--help"):
                with self.subTest(cmd=cmd, flag=flag):
                    r = T.run([cmd, flag], store=self.store)
                    self.assertEqual(r.returncode, 0, r.stderr)
                    self.assertIn(f"deslop.py {cmd}", r.stdout)
                    self.assertIn("--help lists every command", r.stdout)


if __name__ == "__main__":
    unittest.main(verbosity=1)
