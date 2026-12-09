"""The learn loop. Run: python -I tests/test_learn.py"""
from __future__ import annotations

import datetime as dt
import json
import pathlib
import re
import shutil
import subprocess
import sys
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import common as T  # noqa: E402
import deslop_config as C  # noqa: E402
import deslop_lint as L  # noqa: E402
import deslop_learn as LL  # noqa: E402

DAY = "2026-01-05"


class Base(T.TempDir, unittest.TestCase):
    def learn(self, *args, today=DAY):
        return T.run(["learn", *args, "--today", today], store=self.store)

    def cfg(self):
        return C.load(str(self.store))

    def patterns(self):
        return {e["word"]: e for e in LL.load_patterns(LL.paths(str(self.store))["learned"])["patterns"]}

    def data(self):
        return LL.load_patterns(LL.paths(str(self.store))["learned"])

    def loose_bar(self):
        """Retire on overrides alone, for tests of what happens once the bar is met."""
        self.store.mkdir(parents=True, exist_ok=True)
        (self.store / "config.json").write_text(
            json.dumps({"learn": {"retire_min_hits": 0, "retire_min_days": 1}}), encoding="utf-8")


class LooseBar(Base):
    """Each test starts with the loose bar."""
    def setUp(self):
        super().setUp()
        self.loose_bar()


class Promote(Base):
    def test_one_correction_warns_a_second_makes_it_an_error(self):
        self.learn("add", "--phrase", "touch base", "--quote", "that phrase again?", "--say", "talk")
        self.assertEqual(self.patterns()["touch base"]["level"], "warning")
        self.learn("add", "--phrase", "touch base", "--quote", "still saying touch base")
        self.assertEqual(self.patterns()["touch base"]["level"], "error")

    def test_stated_rule_is_an_error_at_once(self):
        self.learn("add", "--phrase", "crisp", "--quote", "never write crisp")
        self.assertEqual(self.patterns()["crisp"]["level"], "error")
        self.learn("add", "--phrase", "tidy", "--rule")
        self.assertEqual(self.patterns()["tidy"]["level"], "error")

    def test_learned_pattern_is_linted_and_can_be_skipped(self):
        self.learn("add", "--phrase", "touch base", "--quote", "no", "--say", "talk")
        r = T.run(["-"], stdin="Our touch bases are set. See `touch base`.\n", store=self.store)
        self.assertEqual(r.returncode, 1)
        self.assertEqual(r.stdout.count("learned:touch-base"), 1)
        # The finding names the phrase once: "a phrase you corrected before: "touch bases"".
        self.assertIn('a phrase you corrected before: "touch base', r.stdout)
        self.assertEqual(r.stdout.count('"touch base'), 1, r.stdout)
        self.assertEqual(T.run(["--no-learned", "-"], stdin="Our touch base.\n", store=self.store).returncode, 0)

    def test_phrase_a_default_rule_catches_whole_is_not_added(self):
        r = self.learn("add", "--phrase", "utilize", "--quote", "q")
        self.assertIn("already caught by filler", r.stdout)
        self.assertNotIn("utilize", self.patterns())

    def test_a_phrase_naming_a_person_is_not_filed_as_already_caught(self):
        # The old bug: a names rule (or any rule matching one word inside the phrase) marked the
        # whole phrase "already caught", so it was never learned.
        self.store.mkdir(parents=True)
        (self.store / "config.json").write_text(json.dumps({"names": [
            {"canonical": "Maren Holt", "aliases": ["Maren"]}]}), encoding="utf-8")
        self.assertIsNone(LL.already_caught("ping Maren Holt"))
        self.assertIsNone(LL.already_caught("robust Maren plan"))
        self.assertEqual(LL.already_caught("seamless"), "ai-vocab")
        r = self.learn("add", "--phrase", "ping Maren Holt", "--quote", "say ask Maren")
        self.assertNotIn("already caught", r.stdout)
        self.assertIn("ping Maren Holt", self.patterns())

    def test_phrases_are_capped_at_four_words_and_stopword_heavy_ones_refused(self):
        self.assertEqual(self.learn("add", "--phrase", "one two three four five").returncode, 2)
        r = self.learn("add", "--phrase", "so you can")
        self.assertEqual(r.returncode, 2)
        self.assertIn("stopwords", r.stderr)
        self.assertEqual(self.learn("add", "--phrase", "x" * 61).returncode, 2)
        self.assertEqual(self.learn("add", "--phrase", "circle back").returncode, 0)

    def test_repeat_is_logged_once(self):
        self.learn("add", "--phrase", "crisp", "--quote", "q")
        self.learn("add", "--phrase", "crisp", "--quote", "q")
        self.assertEqual(len(LL.read_rows(LL.paths(str(self.store))["corrections"])), 1)

    def test_generated_cases_pass_and_guards_hold(self):
        pat = LL.pattern_for("touch base")
        self.assertEqual(LL.verify_cases(pat, LL.cases_for("touch base", pat, "")), [])
        rx = re.compile(pat, re.I)
        self.assertTrue(rx.search("two touch bases"))
        self.assertFalse(rx.search("see docs/north-star.md"))


class CorpusGuard(Base):
    def test_a_rule_that_fires_on_your_accepted_text_is_refused(self):
        mine = self.write("mine.md", "We moved fast and kept the process lean.\n")
        r = self.learn("accept", mine)
        self.assertEqual(r.returncode, 0, r.stderr)
        r = self.learn("add", "--phrase", "process lean", "--quote", "too jargony")
        self.assertIn("fires on your accepted text", r.stdout)
        self.assertNotIn("process lean", self.patterns())
        self.learn("add", "--phrase", "circle back", "--quote", "no")
        self.assertIn("circle back", self.patterns())

    def test_accepted_paths_from_config_count(self):
        folder = self.tmp / "my-writing"
        folder.mkdir()
        (folder / "post.md").write_text("Let us circle back on Monday.\n", encoding="utf-8")
        self.store.mkdir(parents=True)
        (self.store / "config.json").write_text(json.dumps({"accepted_paths": [str(folder)]}), encoding="utf-8")
        r = self.learn("add", "--phrase", "circle back")
        self.assertIn("fires on your accepted text", r.stdout)


class Expiry(Base):
    def test_a_rule_with_no_hits_expires_and_a_new_correction_brings_it_back(self):
        self.learn("add", "--phrase", "crisp", "--quote", "that word again", today="2026-01-01")
        self.assertIn("crisp", self.patterns())
        r = self.learn("list", today="2026-03-01")
        self.assertIn("crisp", self.patterns())
        r = self.learn("list", today="2026-04-05")
        self.assertIn("expired 'crisp'", r.stderr)
        self.assertNotIn("crisp", self.patterns())
        self.assertEqual(self.data()["expired"][0]["word"], "crisp")
        self.learn("add", "--phrase", "crisp", "--quote", "crisp again", today="2026-04-06")
        self.assertEqual(self.patterns()["crisp"]["level"], "warning")

    def test_a_hit_keeps_a_rule_alive(self):
        self.learn("add", "--phrase", "crisp", "--quote", "that word again", today="2026-01-01")
        L.record_hits([{"rule": "learned:crisp", "level": "error"}], str(self.store), "2026-03-20")
        self.learn("list", today="2026-04-05")
        self.assertIn("crisp", self.patterns())
        self.learn("list", today="2026-06-25")
        self.assertNotIn("crisp", self.patterns())

    def test_a_stated_rule_does_not_expire(self):
        self.learn("add", "--phrase", "crisp", "--quote", "never write crisp", today="2026-01-01")
        self.learn("add", "--phrase", "tidy", "--rule", today="2026-01-01")
        self.learn("list", today="2027-01-01")
        self.assertIn("crisp", self.patterns())
        self.assertIn("tidy", self.patterns())


class Retirement(LooseBar):
    def test_a_learned_rule_you_keep_overriding_retires_and_stays_held(self):
        self.learn("add", "--phrase", "crisp", "--rule")
        for _ in range(3):
            self.learn("override", "--rule", "learned:crisp")
        r = self.learn("maintain")
        self.assertIn("retired learned:crisp", r.stderr)
        self.assertNotIn("crisp", self.patterns())
        r = self.learn("add", "--phrase", "crisp", "--quote", "again")
        self.assertIn("held", r.stdout)
        self.assertNotIn("crisp", self.patterns())

    def test_overrides_must_match_the_hit_rate(self):
        self.learn("add", "--phrase", "crisp", "--rule")
        L.record_hits([{"rule": "learned:crisp", "level": "error"}] * 20, str(self.store), DAY)
        for _ in range(3):
            self.learn("override", "--rule", "learned:crisp")
        self.learn("maintain")
        self.assertIn("crisp", self.patterns())

    def test_accepted_text_counts_overrides_and_a_default_rule_retires_and_restores(self):
        for i in range(3):
            self.learn("accept", self.write(f"m{i}.md", f"Note {i}: it is very quick and very small.\n"))
        r = self.learn("maintain")
        self.assertIn("retired intensifier", r.stderr)
        rules = {x.name for x in L.load_rules(self.cfg(), str(self.store))}
        self.assertNotIn("intensifier", rules)
        self.assertIn("retired intensifier", self.learn("review").stdout)
        self.assertEqual(self.learn("restore", "--rule", "intensifier").returncode, 0)
        self.assertIn("intensifier", {x.name for x in L.load_rules(self.cfg(), str(self.store))})


class DropAndReview(Base):
    def test_drop_removes_and_holds(self):
        self.learn("add", "--phrase", "crisp", "--quote", "q")
        self.assertEqual(self.learn("drop", "--phrase", "crisp").returncode, 0)
        self.assertNotIn("crisp", self.patterns())
        r = self.learn("add", "--phrase", "crisp", "--quote", "another")
        self.assertIn("held", r.stdout)
        self.assertEqual(self.learn("drop", "--phrase", "never seen").returncode, 1)

    def test_review_is_one_line_per_rule(self):
        self.learn("add", "--phrase", "crisp", "--rule")
        self.learn("add", "--phrase", "touch base", "--quote", "q")
        out = self.learn("review").stdout.strip().splitlines()
        self.assertEqual(len(out), 2)
        self.assertTrue(all("learn drop" in x for x in out))

    def test_review_says_what_expire_and_retire_really_do(self):
        """The class: every review line matches the logic behind it. A stated rule never expires,
        so review gives it no countdown; an inferred one gets one; a major rule is proposed, not
        retired."""
        self.learn("add", "--phrase", "circle back", "--quote", "stop writing circle back")
        self.learn("add", "--phrase", "touch base", "--quote", "q")
        out = {ln.split("'")[1]: ln for ln in self.learn("review").stdout.splitlines() if "'" in ln}
        self.assertIn("stated, does not expire", out["circle back"])
        self.assertNotIn("expires in", out["circle back"])
        self.assertIn("expires in 90 day(s)", out["touch base"])
        # And the claim holds: past the window, maintain expires the inferred rule only.
        later = (dt.date.fromisoformat(DAY) + dt.timedelta(days=200)).isoformat()
        self.learn("maintain", today=later)
        self.assertIn("circle back", self.patterns())
        self.assertNotIn("touch base", self.patterns())
        cfg = self.cfg()
        for _ in range(3):
            LL.record_overrides("Certainly! Here is the plan.", cfg, DAY)
        rows = [ln for ln in self.learn("review").stdout.splitlines() if ln.startswith("default chatbot-opener")]
        self.assertTrue(rows and "proposed to you" in rows[0] and "retires at" not in rows[0], rows)


class RetirementBar(Base):
    """The default bar: one accepted file, or overrides with no hits, never retire or propose."""
    TODAY = dt.date.today()

    def day(self, n):
        return (self.TODAY + dt.timedelta(days=n)).isoformat()

    def test_one_accepted_file_proposes_and_retires_nothing(self):
        mine = self.write("mine.md", T.unescape(
            "I wrote this \\u2014 my way.\nAgain \\u2014 really.\nOnce more \\u2014 ok.\n\n"
            "As an AI, I note one.\n\nAs an AI, I note two.\n\n[insert a] [insert b] [insert c]\n"
            "It is very small and very quick and very nice.\n"))
        r = self.learn("accept", mine, today=self.day(0))
        self.assertIn("em-dash overridden x1", r.stdout)
        r = self.learn("maintain", today=self.day(1))
        self.assertNotIn("retired", r.stderr)
        self.assertEqual(LL.load_proposals(str(self.store)), {})
        self.assertEqual(self.data().get("retired_rules", []), [])

    def test_the_bar_needs_hits_and_separate_days(self):
        for i in range(3):
            self.learn("override", "--rule", "intensifier", "--n", "3", today=self.day(i))
        self.learn("maintain", today=self.day(3))
        self.assertEqual(self.data().get("retired_rules", []), [])          # no hits yet
        L.record_hits([{"rule": "intensifier", "level": "warning"}] * 12, str(self.store), self.day(3))
        self.learn("maintain", today=self.day(4))
        self.assertEqual([r["name"] for r in self.data()["retired_rules"]], ["intensifier"])

    def test_overrides_on_one_day_are_not_enough(self):
        L.record_hits([{"rule": "intensifier", "level": "warning"}] * 12, str(self.store), self.day(0))
        self.learn("override", "--rule", "intensifier", "--n", "9", today=self.day(0))
        self.learn("maintain", today=self.day(1))
        self.assertEqual(self.data().get("retired_rules", []), [])

    def test_diff_counts_overrides_on_changed_lines_only(self):
        b = self.write("b.md", "It is very fast.\nWe use it daily.\n")
        a = self.write("a.md", "It is very fast.\nWe use it every day, really.\n")
        r = self.learn("diff", b, a, "--add", today=self.day(0))
        self.assertIn("intensifier x1", r.stdout)
        rows = LL.read_rows(self.store / "overrides.jsonl")
        self.assertEqual([(x["rule"], x["n"]) for x in rows], [("intensifier", 1)])
        b2 = self.write("b2.md", "It is very fast.\nWe use it daily.\n")
        a2 = self.write("a2.md", "It is very fast.\nWe use it each day.\n")
        r = self.learn("diff", b2, a2, "--add", today=self.day(0))
        self.assertNotIn("overrides in your kept text", r.stdout)

    def test_restore_then_maintain_does_not_retire_again(self):
        self.loose_bar()
        self.learn("override", "--rule", "intensifier", "--n", "3", today=self.day(0))
        self.learn("maintain", today=self.day(0))
        self.assertEqual([r["name"] for r in self.data()["retired_rules"]], ["intensifier"])
        self.learn("restore", "--rule", "intensifier", today=self.day(0))
        self.learn("maintain", today=self.day(1))
        self.assertEqual(self.data().get("retired_rules", []), [])


class CommonWords(Base):
    def test_a_single_common_or_short_word_is_never_learned(self):
        for phrase in ("use", "make", "team", "ok"):
            with self.subTest(phrase=phrase):
                r = self.learn("add", "--phrase", phrase, "--quote", f"never write {phrase}")
                self.assertEqual(r.returncode, 2, r.stdout)
                self.assertNotIn(phrase, self.patterns())
        r = T.run(["-"], stdin="We use Postgres and we use Redis.\n", store=self.store)
        self.assertNotIn("learned:", r.stdout)
        self.learn("add", "--phrase", "synergize", "--rule")
        self.assertEqual(self.patterns()["synergize"]["level"], "error")
        self.learn("add", "--phrase", "make sure", "--quote", "q")
        self.assertIn("make sure", self.patterns())

    def test_an_inflection_or_a_common_word_with_stopwords_is_never_learned(self):
        for phrase in ("uses", "used", "using", "we use", "it uses", "the team", "our teams", "made",
                       "makes it", "is working", "they said", "Uses"):
            with self.subTest(phrase=phrase):
                r = self.learn("add", "--phrase", phrase, "--quote", f"never write {phrase}")
                self.assertEqual(r.returncode, 2, r.stdout)
                self.assertIn("frequent English word", r.stderr)
                self.assertNotIn(phrase, self.patterns())
        r = T.run(["score", "-"], stdin="We use Postgres for the ledger and we use Redis for the queue. "
                                        "The service uses both.\n", store=self.store)
        self.assertNotIn("learned:", r.stdout)
        self.assertIn("pass", r.stdout)

    def test_filler_words_people_ban_can_be_learned(self):
        # No default rule covers "actually" or "just": refusing them as frequent left no way to
        # ban them.
        for phrase in ("actually", "just", "honestly", "pretty much"):
            with self.subTest(phrase=phrase):
                r = self.learn("add", "--phrase", phrase, "--quote", f"never write {phrase}")
                self.assertEqual(r.returncode, 0, r.stderr)
                self.assertIn(phrase, self.patterns())
        self.assertEqual(self.patterns()["actually"]["level"], "error")
        r = T.run(["-"], stdin="It actually works.\n", store=self.store)
        self.assertIn("learned:actually", r.stdout)
        for phrase in ("moving forward", "circle back", "deep dive"):
            with self.subTest(phrase=phrase):
                self.assertEqual(self.learn("add", "--phrase", phrase, "--quote", "q").returncode, 0)


class TornLines(Base):
    """A row cut off mid-write must not swallow the row appended after it."""

    def test_a_torn_last_line_does_not_swallow_the_next_correction(self):
        log = self.store / "corrections.jsonl"
        for torn in ('{"date": "2026-12-01", "phrase": "ha', '{"date"', "x"):
            with self.subTest(torn=torn):
                self.store.mkdir(parents=True, exist_ok=True)
                log.write_bytes(torn.encode("utf-8"))
                phrase = "synergy talk " + str(len(torn))
                self.assertEqual(self.learn("add", "--phrase", phrase, "--rule").returncode, 0)
                self.assertIn(phrase, self.patterns())
                rows = LL.read_rows(log)
                self.assertTrue(any(r.get("phrase") == phrase for r in rows), rows)
                self.assertTrue(log.read_bytes().endswith(b"\n"))
                (self.store / "learned.json").unlink()

    def test_a_torn_hit_log_keeps_the_next_row(self):
        import deslop_lint as L  # noqa: PLC0415
        self.store.mkdir(parents=True)
        hits = self.store / "hits.jsonl"
        hits.write_bytes(b'{"date": "2026-12-01", "ru')
        L.record_hits([{"rule": "filler"}], str(self.store), "2026-12-02")
        self.assertEqual([r.get("rule") for r in LL.read_rows(hits)], ["filler"])


class BadRows(Base):
    def test_unparseable_lines_are_kept_aside_not_dropped(self):
        self.learn("add", "--phrase", "crisp", "--quote", "a")
        self.learn("add", "--phrase", "touch base", "--quote", "b")
        log = self.store / "corrections.jsonl"
        with open(log, "ab") as fh:
            fh.write(b'{"date": "2026-01-05", "phrase": "half writ\n')
            fh.write(b'\xff\xfe not utf-8\n')
        self.assertEqual(self.learn("drop", "--phrase", "crisp").returncode, 0)
        bad = (self.store / "corrections.jsonl.bad").read_bytes()
        self.assertIn(b'"phrase": "half writ', bad)
        self.assertIn(b"\xff\xfe not utf-8", bad)
        self.assertEqual(len(LL.read_rows(log)), 2)

    def test_a_broken_learned_json_is_backed_up_before_it_is_replaced(self):
        self.learn("add", "--phrase", "crisp", "--rule")
        lj = self.store / "learned.json"
        lj.write_text('{"patterns": [], "retired_rules": [{"name": "x"}]', encoding="utf-8")
        self.learn("add", "--phrase", "touch base", "--rule")
        baks = list(self.store.glob("learned.json.bad-*"))
        self.assertEqual(len(baks), 1)
        self.assertIn('"retired_rules"', baks[0].read_text(encoding="utf-8"))

    def test_the_lock_is_released(self):
        with LL.store_lock(str(self.store)):
            with LL.store_lock(str(self.store)):
                self.assertTrue((self.store / ".lock").exists())
        self.assertFalse((self.store / ".lock").exists())


class Diff(Base):
    def test_diff_finds_voice_cuts_and_skips_content(self):
        edits, skipped = LL.voice_edits(
            "We shipped a crisp and tidy update on 2026-03-01 for Northwind today.",
            "We shipped a tidy update on 2026-03-02 for Contoso today.")
        self.assertEqual([e["phrase"] for e in edits], ["crisp and"])
        self.assertTrue(any("content" in why for _p, why in skipped))

    def test_two_edits_a_few_words_apart_are_both_kept(self):
        edits, skipped = LL.voice_edits("We are excited to share the beta. Going forward, it is weekly.",
                                        "We ship the beta. It is weekly.")
        self.assertEqual([e["phrase"] for e in edits], ["are excited to share", "Going forward"], skipped)
        # A real rewrite still skips, and the skip line shows the words around it.
        edits, skipped = LL.voice_edits("We are so very happy with it now.", "They were glad of it then.")
        self.assertEqual(edits, [])
        self.assertTrue(any("became" in why for _p, why in skipped if "around it" in why), skipped)

    def test_learn_with_no_command_lists_the_commands(self):
        r = T.run(["learn"], store=self.store)
        self.assertEqual(r.returncode, 2)
        for name in ("add", "diff", "review", "drop", "keep"):
            self.assertIn(f"  {name} ", r.stderr)

    def test_long_cuts_are_content(self):
        edits, skipped = LL.voice_edits("We shipped it with a lot of care and attention to detail today.",
                                        "We shipped it today.")
        self.assertEqual(edits, [])

    def test_diff_edit_needs_two_separate_texts_and_accepts_the_kept_text(self):
        b1, a1 = self.write("b1.md", "We shipped the crisp update to the export page."), \
            self.write("a1.md", "We shipped the update to the export page.")
        b2, a2 = self.write("b2.md", "The team wrote a crisp summary of the import."), \
            self.write("a2.md", "The team wrote a summary of the import.")
        r = self.learn("diff", b1, a1, "--add")
        self.assertIn("waiting", r.stdout)
        self.assertNotIn("crisp", self.patterns())
        self.learn("diff", b2, a2, "--add")
        # Two kept texts make a warning, so diff edits alone never block a send at once.
        self.assertEqual(self.patterns()["crisp"]["level"], "warning")
        self.assertEqual(len(list((self.store / "accepted").glob("*.txt"))), 2)
        b3, a3 = self.write("b3.md", "Write a crisp note on the import."), self.write("a3.md", "Write a note on the import.")
        self.learn("diff", b3, a3, "--add")
        self.assertEqual(self.patterns()["crisp"]["level"], "error")

    def test_review_drops_a_phrase_promote_refused_from_waiting(self):
        """A phrase promote will never learn is listed as refused, with why, not as waiting."""
        b1, a1 = self.write("b1.md", "The team leverages the cache for the export page."), \
            self.write("a1.md", "The team uses the cache for the export page.")
        b2, a2 = self.write("b2.md", "The new parser leverages the old index well."), \
            self.write("a2.md", "The new parser uses the old index well.")
        r = self.learn("diff", b1, a1, "--add")
        self.assertIn("not promoted: 'leverages': already caught", r.stdout)
        self.assertNotIn("waiting:", r.stdout)
        self.learn("diff", b2, a2, "--add")
        out = self.learn("review").stdout
        self.assertNotIn("waiting 'leverages'", out)
        self.assertIn("refused 'leverages': already caught", out)


class Ledger(Base):
    TODAY = "2026-11-29"

    def test_old_unused_rows_move_verbatim_once_a_day(self):
        self.store.mkdir(parents=True)
        log = self.store / "corrections.jsonl"
        lines = [
            '{"date": "2025-03-01", "phrase": "old unused",  "quote": "x", "say": "", "source": "chat"}\n',
            '{"date": "2026-01-10", "phrase": "older unused", "quote": "y", "say": "", "source": "edit"}\n',
            '{"date": "2025-02-02", "phrase": "held one", "quote": "", "say": "", "source": "chat", "hold": "x"}\n',
            '{"date": "2026-10-01", "phrase": "recent", "quote": "", "say": "", "source": "edit"}\n',
            'not json at all\n',
        ]
        log.write_text("".join(lines), encoding="utf-8")
        r = self.learn("list", today=self.TODAY)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("moved 2", r.stderr)
        self.assertEqual(log.read_text(encoding="utf-8"), "".join(lines[2:]))
        self.assertEqual((self.store / "corrections-archive-2025.jsonl").read_text(encoding="utf-8"), lines[0])
        with open(log, "a", encoding="utf-8") as fh:
            fh.write('{"date": "2024-01-01", "phrase": "late", "quote": "", "say": "", "source": "chat"}\n')
        self.learn("list", today=self.TODAY)
        self.assertIn('"late"', log.read_text(encoding="utf-8"))
        self.learn("list", today="2026-11-30")
        self.assertNotIn('"late"', log.read_text(encoding="utf-8"))

    def test_hits_rotate_after_a_year(self):
        L.record_hits([{"rule": "filler", "level": "warning"}], str(self.store), "2025-01-01")
        L.record_hits([{"rule": "filler", "level": "warning"}], str(self.store), "2026-11-01")
        LL.maintain(self.cfg(), self.TODAY, force=True)
        rows = LL.read_rows(self.store / "hits.jsonl")
        self.assertEqual([r["date"] for r in rows], ["2026-11-01"])


class MajorRules(LooseBar):
    """Major rules are proposed, never retired on their own. Dates are today's, because lint and
    check run the daily upkeep with the real date."""
    TODAY = dt.date.today().isoformat()
    NOTICE = ("deslop: wants to turn off major rule chatbot-opener (overridden 3 times in 90 days). "
              "Run: deslop.py learn retire --rule chatbot-opener, or learn keep --rule chatbot-opener")

    def learn(self, *args, today=None):
        return super().learn(*args, today=today or self.TODAY)

    def override(self, rule, n=3, today=None):
        self.learn("override", "--rule", rule, "--n", str(n), today=today)

    def proposals(self):
        return LL.load_proposals(str(self.store))

    def live(self):
        return {x.name for x in L.load_rules(self.cfg(), str(self.store))}

    def later(self, days):
        return (dt.date.today() + dt.timedelta(days=days)).isoformat()

    def test_major_set_is_error_defaults_plus_marked_rules(self):
        major = LL.major_rules(self.cfg())
        self.assertIn("chatbot-opener", major)
        self.assertIn("scene-opener", major)
        self.assertNotIn("intensifier", major)
        self.store.mkdir(parents=True, exist_ok=True)
        (self.store / "rules.json").write_text(json.dumps({"rules": [
            {"name": "intensifier", "major": True}, {"name": "chatbot-opener", "major": False}]}), encoding="utf-8")
        major = LL.major_rules(self.cfg())
        self.assertIn("intensifier", major)
        self.assertNotIn("chatbot-opener", major)
        (self.store / "rules.json").unlink()
        (self.store / "config.json").write_text(json.dumps({"learn": {"major_levels": []}}), encoding="utf-8")
        self.assertNotIn("chatbot-opener", LL.major_rules(self.cfg()))

    def test_a_minor_rule_still_retires_on_its_own(self):
        self.override("intensifier")
        r = self.learn("maintain")
        self.assertIn("retired intensifier", r.stderr)
        self.assertNotIn("intensifier", self.live())
        self.assertEqual(self.proposals(), {})
        self.assertFalse((self.store / "proposals.json").exists())

    def test_a_major_rule_is_proposed_not_retired(self):
        self.override("chatbot-opener")
        r = self.learn("maintain")
        self.assertNotIn("retired chatbot-opener", r.stderr)
        self.assertIn("chatbot-opener is a major rule you keep overriding", r.stderr)
        self.assertIn("chatbot-opener", self.live())
        self.assertEqual(self.data().get("retired_rules", []), [])
        p = self.proposals()["chatbot-opener"]
        self.assertEqual((p["overrides"], p["hits"], p["window_days"], p["proposed"]), (3, 0, 90, self.TODAY))
        self.assertTrue(r.stdout.startswith("proposed chatbot-opener (major): overridden 3 times"))
        self.assertTrue(self.learn("review").stdout.startswith("proposed chatbot-opener (major)"))

    def test_proposing_again_does_not_duplicate_and_a_rule_below_the_bar_drops_out(self):
        self.override("chatbot-opener")
        self.learn("maintain")
        self.override("chatbot-opener", 2, today=self.later(1))
        self.learn("maintain", today=self.later(1))
        rows = json.loads((self.store / "proposals.json").read_text(encoding="utf-8"))["proposals"]
        self.assertEqual(len(rows), 1)
        self.assertEqual((rows[0]["overrides"], rows[0]["proposed"]), (5, self.TODAY))
        L.record_hits([{"rule": "chatbot-opener", "level": "error"}] * 30, str(self.store), self.later(2))
        self.learn("maintain", today=self.later(2))
        self.assertEqual(self.proposals(), {})
        self.assertFalse((self.store / "proposals.json").exists())

    def test_a_learned_rule_marked_major_is_proposed(self):
        self.learn("add", "--phrase", "crisp", "--rule")
        self.store.mkdir(parents=True, exist_ok=True)
        (self.store / "rules.json").write_text(json.dumps({"rules": [{"name": "learned:crisp", "major": True}]}),
                                               encoding="utf-8")
        self.override("learned:crisp")
        self.learn("maintain")
        self.assertIn("learned:crisp", self.proposals())
        self.assertIn("crisp", self.patterns())
        r = T.run(["-"], stdin="A crisp plan.\n", store=self.store)
        self.assertIn("learned:crisp", r.stdout)
        self.assertNotIn("needs terms", r.stderr)

    def test_check_and_lint_print_one_notice_line(self):
        f = self.write("note.md", "The export ran at 09:00 and returned 412 rows.\n")
        self.assertNotIn("wants to turn off", T.run(["check", f], store=self.store).stderr)
        self.override("chatbot-opener")
        self.learn("maintain")
        for args in (["check", f], [f], ["-"]):
            r = T.run(args, stdin="Plain text here.\n", store=self.store)
            lines = [x for x in r.stderr.splitlines() if "wants to turn off" in x]
            self.assertEqual(lines, [self.NOTICE], args)
        self.override("ai-leak", today=self.later(1))
        self.learn("maintain", today=self.later(1))
        r = T.run([f], store=self.store)
        lines = [x for x in r.stderr.splitlines() if "wants to turn off" in x]
        self.assertEqual(len(lines), 1)
        self.assertIn("2 major rules (ai-leak, chatbot-opener)", lines[0])

    def test_retire_turns_it_off_and_restore_brings_it_back(self):
        self.override("chatbot-opener")
        self.learn("maintain")
        r = self.learn("retire", "--rule", "chatbot-opener")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertNotIn("chatbot-opener", self.live())
        self.assertEqual(self.proposals(), {})
        self.assertIn("on your word", self.data()["retired_rules"][0]["why"])
        self.assertEqual(self.learn("retire", "--rule", "no-such-rule").returncode, 1)
        self.assertEqual(self.learn("restore", "--rule", "chatbot-opener").returncode, 0)
        self.assertIn("chatbot-opener", self.live())
        LL.maintain(self.cfg(), self.later(1), force=True)
        self.assertEqual(self.proposals(), {})

    def test_retire_and_restore_a_learned_major_rule(self):
        self.learn("add", "--phrase", "crisp", "--rule")
        self.assertEqual(self.learn("retire", "--rule", "learned:crisp").returncode, 0)
        self.assertNotIn("crisp", self.patterns())
        self.assertIn("held", self.learn("add", "--phrase", "crisp", "--quote", "again").stdout)
        self.assertEqual(self.learn("restore", "--rule", "learned:crisp").returncode, 0)
        self.assertIn("crisp", self.patterns())
        self.assertIn("learned:crisp", T.run(["-"], stdin="A crisp plan.\n", store=self.store).stdout)

    def test_keep_resets_the_count_until_fresh_overrides_cross_the_bar(self):
        self.override("chatbot-opener")
        self.learn("maintain")
        r = self.learn("keep", "--rule", "chatbot-opener")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("3 override(s) reset", r.stdout)
        self.assertEqual(self.proposals(), {})
        self.assertIn("chatbot-opener", self.live())
        self.assertTrue(all(x.get("kept") for x in LL.read_rows(self.store / "overrides.jsonl")))
        self.override("chatbot-opener", 2, today=self.later(1))
        self.learn("maintain", today=self.later(1))
        self.assertEqual(self.proposals(), {})
        self.override("chatbot-opener", 1, today=self.later(2))
        self.learn("maintain", today=self.later(2))
        self.assertEqual(self.proposals()["chatbot-opener"]["overrides"], 3)
        self.assertEqual(self.learn("keep", "--rule", "filler").returncode, 1)


class SessionHook(T.TempDir, unittest.TestCase):
    """The SessionStart hook, driven through hooks/run.sh the way Claude Code runs it."""

    def setUp(self):
        self.bash = shutil.which("bash")
        if not self.bash:
            self.skipTest("bash not on PATH")
        super().setUp()

    def hook(self, payload, **env_extra):
        env = {k: v for k, v in T.ENV.items() if not k.startswith("CLAUDE_PLUGIN_OPTION_")}
        env.update(CLAUDE_PLUGIN_ROOT=str(T.PLUGIN), DESLOP_HOME=str(self.store),
                   CLAUDE_PLUGIN_OPTION_GATE="false", CLAUDE_PLUGIN_OPTION_LINT_HOOK="false", **env_extra)
        r = subprocess.run([self.bash, str(T.PLUGIN / "hooks" / "run.sh"), "session"], input=json.dumps(payload),
                           capture_output=True, text=True, encoding="utf-8", env=env, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout) if r.stdout.strip() else {}

    def test_silent_with_no_proposal(self):
        self.assertEqual(self.hook({"session_id": "s1", "hook_event_name": "SessionStart"}), {})

    def test_tells_claude_and_the_user_once_a_session(self):
        today = dt.date.today().isoformat()
        self.store.mkdir(parents=True, exist_ok=True)
        (self.store / "config.json").write_text(
            json.dumps({"learn": {"retire_min_hits": 0, "retire_min_days": 1}}), encoding="utf-8")
        T.run(["learn", "override", "--rule", "chatbot-opener", "--n", "3", "--today", today], store=self.store)
        T.run(["learn", "maintain", "--today", today], store=self.store)
        out = self.hook({"session_id": "s1", "hook_event_name": "SessionStart"}, DESLOP_GATE_OFF="1")
        self.assertIn("chatbot-opener", out["systemMessage"])
        ctx = out["hookSpecificOutput"]
        self.assertEqual(ctx["hookEventName"], "SessionStart")
        self.assertIn("chatbot-opener (overridden 3 times in 90 days)", ctx["additionalContext"])
        self.assertIn("learn keep --rule NAME", ctx["additionalContext"])
        self.assertEqual(self.hook({"session_id": "s1"}), {})
        self.assertIn("systemMessage", self.hook({"session_id": "s2"}))
        T.run(["learn", "keep", "--rule", "chatbot-opener", "--today", today], store=self.store)
        self.assertEqual(self.hook({"session_id": "s3"}), {})

    def test_bad_payload_never_fails(self):
        self.store.mkdir(parents=True)
        (self.store / "proposals.json").write_text("not json", encoding="utf-8")
        self.assertEqual(self.hook({"session_id": "s1"}), {})


if __name__ == "__main__":
    unittest.main(verbosity=1)
