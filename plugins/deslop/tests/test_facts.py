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
            ("Revenue grew 2% and churn fell 2 points.", "Revenue grew 2% and churn fell.", "2 points"),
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
        self.assertIn("    2 points (1 of 2 gone)", rows)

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
        """As the README says: a count reworded to lose its noun, or an ordinal word on the cut
        side, is not read; --allow-drop clears the first, the second is not checked."""
        before, after = "Our 40 enterprise teams renewed.", "Our enterprise teams renewed, all 40 of them."
        self.assertFalse(lost(before, after)[0])
        self.assertTrue(lost(before, after, allow_drop=("40",))[0])
        self.assertTrue(lost("We finished third in the bake-off. We have 3 regions.", "We have 3 regions.")[0])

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


if __name__ == "__main__":
    unittest.main(verbosity=1)
