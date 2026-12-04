"""Lint, fix, score, rule files and the Vale export. Run: python -I tests/test_lint.py"""
from __future__ import annotations

import json
import pathlib
import re
import sys
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import common as T  # noqa: E402
import deslop_config as C  # noqa: E402
import deslop_lint as L  # noqa: E402
import deslop_vale as V  # noqa: E402


def load_fixtures():
    blocks, cur, body = [], None, []
    for raw in (T.HERE / "fixtures.txt").read_text(encoding="utf-8").split("\n"):
        if raw.startswith(";;"):
            continue
        if raw.startswith("[") and raw.rstrip().endswith("]"):
            if cur:
                blocks.append(cur + (T.unescape("\n".join(body)).strip("\n"),))
            parts = raw.strip()[1:-1].split()
            assert parts[0] in ("BAD", "GOOD", "FIX"), raw
            opts = dict(kv.split("=", 1) for kv in parts[2:] if "=" in kv)
            cur, body = (parts[0], parts[1], opts), []
            continue
        if cur is None:
            assert not raw.strip(), f"fixture text before any header: {raw}"
            continue
        body.append(raw)
    if cur:
        blocks.append(cur + (T.unescape("\n".join(body)).strip("\n"),))
    return blocks


FIXTURES = load_fixtures()
SPECS = json.loads(L.DEFAULT_RULES.read_text(encoding="utf-8"))["rules"]


def examples():
    """(verdict, rule, text) from fixtures.txt and from each rule's examples in default.json."""
    out = [(v, r, b) for v, r, o, b in FIXTURES if o.get("fmt", "md") == "md"]
    for s in SPECS:
        ex = s.get("examples", {})
        out += [("BAD", s["name"], t) for t in ex.get("bad", [])]
        out += [("GOOD", s["name"], t) for t in ex.get("good", [])]
        out += [("FIX", s["name"], a + "\n=>\n" + b) for a, b in ex.get("fix", [])]
    return out


def fired(text, fmt="md"):
    """Every default rule, the opt-in ones included: each still owes a BAD and a GOOD example."""
    return {f["rule"] for f in L.lint(text, fmt, rules=L.builtin_rules(optional=True))}


def strict_rules():
    return L.load_rules(dict(C.load(), presets=["strict"]), learned=False)


class Fixtures(unittest.TestCase):
    def test_bad_blocks_fire(self):
        for verdict, rule, opts, body in FIXTURES:
            if verdict == "BAD":
                with self.subTest(rule=rule, text=body[:60]):
                    self.assertIn(rule, fired(body, opts.get("fmt", "md")))
        for verdict, rule, text in examples():
            if verdict == "BAD":
                with self.subTest(rule=rule, text=text[:60]):
                    self.assertIn(rule, fired(text))

    def test_good_blocks_stay_quiet(self):
        for verdict, rule, text in examples():
            if verdict == "GOOD":
                with self.subTest(rule=rule, text=text[:60]):
                    self.assertNotIn(rule, fired(text))

    def test_fix_blocks(self):
        for verdict, rule, body in examples():
            if verdict != "FIX":
                continue
            before, _, after = body.partition("\n=>\n")
            with self.subTest(rule=rule, text=before[:60]):
                out, counts = L.fix(before)
                self.assertEqual(out.strip("\n"), after.strip("\n"))
                self.assertIn(rule, counts)

    def test_every_rule_has_a_bad_and_a_good_example(self):
        names = {r.name for r in L.builtin_rules(optional=True)}
        ex = examples()
        bad = {r for v, r, _b in ex if v == "BAD"}
        good = {r for v, r, _b in ex if v == "GOOD"}
        self.assertEqual({r for _v, r, _b in ex} - names, set(), "an example names a rule that does not exist")
        self.assertEqual(names - bad, set(), "rule with no BAD example")
        self.assertEqual(names - good, set(), "rule with no GOOD near miss")
        fixable = {r.name for r in L.builtin_rules() if r.fixable()}
        self.assertEqual(fixable - {r for v, r, _b in ex if v == "FIX"}, set(), "fixable rule with no FIX example")

    def test_every_default_rule_says_why(self):
        for s in SPECS:
            with self.subTest(rule=s["name"]):
                self.assertTrue(s.get("why"), "a default rule needs a one-line why for the README")

    def test_fix_is_idempotent(self):
        for verdict, _rule, text in examples():
            text = text.partition("\n=>\n")[0]
            once, _ = L.fix(text)
            twice, counts = L.fix(once)
            with self.subTest(text=text[:60]):
                self.assertEqual(once, twice)
                self.assertEqual(counts, {})

    def test_default_file_is_ascii(self):
        L.DEFAULT_RULES.read_bytes().decode("ascii")


class Tables(unittest.TestCase):
    def test_each_term_fires_and_each_swap_fixes(self):
        for s in SPECS:
            for term, sug in s.get("terms", {}).items():
                with self.subTest(rule=s["name"], term=term):
                    self.assertIn(s["name"], fired(f"Then {term} the plan."))
                    if sug.startswith("="):
                        self.assertEqual(L.fix(f"Then {term} the plan.")[0], f"Then {sug[1:]} the plan.")


class Masking(unittest.TestCase):
    def test_code_quotes_and_front_matter_are_never_flagged_or_changed(self):
        text = T.unescape("---\ntitle: in order to \\u2014 utilize\n---\n"
                          "He said \"we utilize it in order to win\" and left.\n"
                          "> I hope this helps, in order to utilize it.\n"
                          "Run `utilize --in-order-to` then see [the guide](https://x.test/delve-in-order-to).\n"
                          "```\nutilize \\u2014 in order to\n```\n")
        self.assertEqual(L.lint(text), [])
        self.assertEqual(L.fix(text)[0], text)

    def test_raw_rules_see_urls_but_not_inline_code(self):
        self.assertIn("ai-leak", fired("Read [this](https://x.test/a?utm_source=chatgpt.com)."))
        self.assertEqual(fired("The rule catches `utm_source=chatgpt.com` and `[NEED SPECIFIC: x]` gaps."), set())

    def test_a_sentence_ending_in_code_or_a_link_still_ends(self):
        self.assertEqual(len(L.split_sentences(L.mask("Run `make test`. Then push it."))), 2)
        self.assertIn("chatbot-closer", fired("See https://x.test/guide. I hope this helps."))

    def test_fix_keeps_numbers_names_and_ids(self):
        text = T.unescape("Ticket ABC-123 moved 4,212 rows for Northwind in order to close the gap \\u2014 on 2026-03-01.")
        out, _ = L.fix(text)
        for keep in ("ABC-123", "4,212", "Northwind", "2026-03-01"):
            self.assertIn(keep, out)
        self.assertNotIn("\u2014", out)

    def test_html_is_report_only_and_skips_markdown_rules(self):
        html = "<ul><li>a, and b</li></ul><script>var s = 'a lot of utilize';</script><p>Very good.</p>"
        rules = fired(html, "html")
        self.assertIn("intensifier", rules)
        self.assertNotIn("compound-bullet", rules)
        self.assertNotIn("filler", rules)
        self.assertTrue(all(not f["fixable"] for f in L.lint(html, "html")))

    def test_sentence_split(self):
        self.assertEqual(L.split_sentences("It runs (on Python 3.9). Then it stops. See e.g. the docs."),
                         ["It runs (on Python 3.9).", "Then it stops.", "See e.g. the docs."])
        self.assertEqual(len(L.split_sentences("Version 3. A note.")), 1)
        self.assertEqual(len(L.split_sentences("It went down from 19. It writes more.")), 2)

    def test_line_and_column_point_at_the_match(self):
        f = [x for x in L.lint("Fine line.\nWe will utilize it.") if x["rule"] == "filler"][0]
        self.assertEqual((f["line"], f["col"]), (2, 9))
        # same-start points at the first sentence of the run, on its own line.
        for text, at in (("We moved the printer on Monday. The cable was new. The jack was dead. The ticket is open.",
                          (1, 33)),
                         ("Intro line here.\nWe moved it. The cable was new.\nThe jack was dead. The ticket is open.",
                          (2, 14))):
            with self.subTest(text=text[:30]):
                f = [x for x in L.lint(text) if x["rule"] == "same-start"][0]
                self.assertEqual((f["line"], f["col"]), at)


class Score(unittest.TestCase):
    def test_score_scales_with_length(self):
        one_error = [{"level": "error", "weight": 10}]
        self.assertEqual(L.score([], 50), 100)
        self.assertEqual(L.score(one_error, 50), 90)
        self.assertEqual(L.score(one_error, 1000), 99)
        self.assertEqual(L.score(one_error * 20, 100), 0)

    def test_verdict_needs_the_mark_and_no_error(self):
        warn = [{"level": "warning", "weight": 3}]
        self.assertTrue(L.verdict(warn * 2, 100, 80)[1])
        self.assertFalse(L.verdict(warn * 8, 100, 80)[1])
        self.assertFalse(L.verdict([{"level": "error", "weight": 10}], 1000, 80)[1])

    def test_cli_score_and_pass_mark(self):
        tmp = T.TempDir()
        tmp.setUp()
        try:
            p = tmp.write("a.md", "It is very fast and very small.\n")
            r = T.run(["score", p], store=tmp.store)
            self.assertEqual(r.returncode, 0, r.stdout)
            self.assertIn("score 98/100, pass", r.stdout)
            self.assertEqual(T.run(["score", "--pass-mark", "99", p], store=tmp.store).returncode, 1)
            data = json.loads(T.run(["--json", "--score", p], store=tmp.store).stdout)
            self.assertEqual(data["files"][0]["score"], 98)
        finally:
            tmp.tearDown()


class RuleFiles(T.TempDir, unittest.TestCase):
    def rules(self, user=None, cfg=None):
        if user is not None:
            self.store.mkdir(parents=True, exist_ok=True)
            (self.store / "rules.json").write_text(json.dumps(user), encoding="utf-8")
        c = C.load(str(self.store))
        c.update(cfg or {})
        errors = []
        rules = L.load_rules(c, str(self.store), errors=errors)
        return rules, errors

    def test_user_file_adds_changes_and_switches_off(self):
        rules, errors = self.rules({"rules": [
            {"name": "house-words", "level": "error", "terms": {"synergize": "=work together", "ping": "ask"}},
            {"name": "intensifier", "terms": {"very": None}},
            {"name": "promo", "enabled": False},
            {"name": "long-sentence", "level": "error"},
        ]})
        self.assertEqual(errors, [])
        by = {r.name: r for r in rules}
        self.assertNotIn("promo", by)
        self.assertEqual(by["long-sentence"].level, "error")
        hits = {f["rule"] for f in L.lint("We synergize. It is very fast. It is truly fast.", rules=rules)}
        self.assertIn("house-words", hits)
        self.assertIn("intensifier", hits)                       # "truly" still fires
        self.assertEqual(L.fix("We synergize.", rules)[0], "We work together.")
        self.assertEqual([f for f in L.lint("It is very fast.", rules=rules) if f["rule"] == "intensifier"], [])

    def test_allow_list_clears_one_match(self):
        rules, _ = self.rules(cfg={"allow": {"ai-vocab": ["^robust$"]}})
        hits = [f["match"] for f in L.lint("A robust and seamless build.", rules=rules) if f["rule"] == "ai-vocab"]
        self.assertEqual(hits, ["seamless"])

    def test_broken_entries_are_reported_not_fatal(self):
        rules, errors = self.rules({"rules": [{"name": "bad", "pattern": "("}, {"level": "error"}]})
        self.assertEqual(len(errors), 2)
        self.assertIn("filler", {r.name for r in rules})

    def test_the_example_files_load_cleanly(self):
        ex = T.PLUGIN / "examples"
        self.store.mkdir(parents=True)
        (self.store / "config.json").write_text((ex / "config.json").read_text(encoding="utf-8"), encoding="utf-8")
        rules, errors = self.rules(cfg={"rules_files": [str(ex / "rules.json")]})
        self.assertEqual(errors, [])
        self.assertEqual(C.load(str(self.store))["_errors"], [])
        by = {r.name for r in rules}
        self.assertIn("house-words", by)
        self.assertIn("names", by)
        self.assertNotIn("qa-pair", by)
        self.assertNotIn("intensifier", by)      # the example config disables it

    def test_disable_from_config(self):
        rules, _ = self.rules(cfg={"disable": ["filler"]})
        self.assertNotIn("filler", {r.name for r in rules})


class Cli(T.TempDir, unittest.TestCase):
    def test_findings_exit_1_clean_exit_0(self):
        bad = self.write("bad.md", "We utilize it in order to win.\n")
        good = self.write("good.md", "We use it to win.\n")
        r = T.run([bad], store=self.store)
        self.assertEqual(r.returncode, 1, r.stderr)
        self.assertIn("bad.md:1:4: warning filler", r.stdout)
        self.assertEqual(T.run([good], store=self.store).returncode, 0)

    def test_stdin_and_json(self):
        r = T.run(["--json"], stdin="Great question! It is very fast.\n", store=self.store)
        self.assertEqual(r.returncode, 1)
        data = json.loads(r.stdout)
        self.assertEqual({f["rule"] for f in data["files"][0]["findings"]}, {"chatbot-opener", "intensifier"})
        self.assertEqual(data["summary"]["errors"], 1)
        manifest = json.loads((T.PLUGIN / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8"))
        self.assertEqual(data["version"], manifest["version"])

    def test_fix_stdin_and_file(self):
        r = T.run(["fix", "-"], stdin="We utilize it in order to win.\n", store=self.store)
        self.assertEqual(r.stdout, "We use it to win.\n")
        self.assertIn("fixed 2", r.stderr)
        p = self.write("f.md", "")
        pathlib.Path(p).write_bytes(b"We utilize it.\r\nSecond line.\r\n")
        self.assertEqual(T.run(["fix", p], store=self.store).returncode, 0)
        self.assertEqual(pathlib.Path(p).read_bytes(), b"We use it.\r\nSecond line.\r\n")

    def test_code_files_refused_and_bad_options(self):
        self.assertEqual(T.run([self.write("x.py", "# utilize\n")], store=self.store).returncode, 2)
        self.assertEqual(T.run(["--nope"], store=self.store).returncode, 2)
        self.assertEqual(T.run(["--max-sentence"], store=self.store).returncode, 2)

    def test_lines_disable_and_limits(self):
        p = self.write("o.md", "We utilize it.\nIt is very fast.\n")
        self.assertNotIn("filler", T.run(["--lines", "2", p], store=self.store).stdout)
        self.assertNotIn("intensifier", T.run(["--disable", "intensifier", p], store=self.store).stdout)
        q = self.write("s.md", "One two three four five six seven eight nine ten eleven twelve.\n")
        self.assertIn("long-sentence", T.run(["--max-sentence", "10", q], store=self.store).stdout)
        self.assertEqual(T.run([q], store=self.store).returncode, 0)

    def test_hits_are_logged_without_text(self):
        p = self.write("private-plan.md", "We utilize it. Great question!\n")
        T.run([p], store=self.store)
        raw = (self.store / "hits.jsonl").read_text(encoding="utf-8")
        self.assertEqual({json.loads(x)["rule"] for x in raw.splitlines()}, {"filler", "chatbot-opener"})
        for leak in ("utilize", "Great", "private-plan"):
            self.assertNotIn(leak, raw)
        T.run(["--no-record", p], store=self.tmp / "other")
        self.assertFalse((self.tmp / "other" / "hits.jsonl").exists())

    def test_rules_listing(self):
        out = T.run(["rules"], store=self.store).stdout
        for r in L.builtin_rules(optional=True):
            self.assertIn(r.name, out)
        self.assertIn("Off by default", out)

    def test_the_cli_writes_no_bytecode_beside_the_scripts(self):
        env = dict(T.ENV)
        env.pop("PYTHONDONTWRITEBYTECODE", None)
        cache = T.SCRIPTS / "__pycache__"
        before = set(cache.glob("*")) if cache.exists() else set()
        r = T.run(["-"], stdin="Plain text.\n", env=env, store=self.store)
        self.assertEqual(r.returncode, 0, r.stderr)
        after = set(cache.glob("*")) if cache.exists() else set()
        self.assertEqual(after - before, set())


class Defaults(T.TempDir, unittest.TestCase):
    """Defaults for a new user: house-style rules are opt-in, one line away."""

    BULLETS = ("- Install the CLI, and log in with your team account.\n"
               "- The export runs every night at two in the morning. It writes one file per table to the folder.\n"
               "- **Speed:** quicker\n- **Size:** smaller\n- **Cost:** lower\n")
    OPT_IN = {"long-bullet", "compound-bullet", "multi-sentence-bullet", "bold-lead-ins"}

    def test_bullet_style_rules_are_off_by_default(self):
        self.assertEqual({f["rule"] for f in L.lint(self.BULLETS)} & self.OPT_IN, set())
        self.assertEqual({r.name for r in L.load_rules(C.load(str(self.store)))} & self.OPT_IN, set())

    def test_one_rules_file_line_turns_one_on(self):
        self.store.mkdir(parents=True)
        (self.store / "rules.json").write_text(json.dumps({"rules": [{"name": "compound-bullet", "enabled": True}]}),
                                               encoding="utf-8")
        rules = L.load_rules(C.load(str(self.store)), str(self.store))
        self.assertEqual({f["rule"] for f in L.lint(self.BULLETS, rules=rules)} & self.OPT_IN, {"compound-bullet"})

    def test_strict_preset_turns_on_the_house_style(self):
        self.store.mkdir(parents=True)
        (self.store / "config.json").write_text(json.dumps({"presets": ["strict"]}), encoding="utf-8")
        long = "- " + " ".join(["word"] * 45) + "\n"
        p = self.write("b.md", self.BULLETS + long + "\nThe parser — old — runs. The export — new — waits.\n")
        out = T.run([p], store=self.store).stdout
        for rule in self.OPT_IN:
            self.assertIn(rule, out)
        self.assertIn("error em-dash", out)
        self.assertNotIn("error em-dash", T.run([p], store=self.tmp / "plain").stdout)

    def test_an_unknown_preset_is_reported(self):
        errors = []
        L.load_rules(dict(C.load(str(self.store)), presets=["nope"]), str(self.store), errors=errors)
        self.assertTrue(any("no preset 'nope'" in e and "strict" in e for e in errors), errors)

    def test_common_stock_ai_phrases_fire(self):
        for text, rule in (("In today's rapidly evolving data landscape, teams need exports.", "scene-opener"),
                           ("We're thrilled to announce the new export.", "stock-opener"),
                           ("Thank you so much for reaching out about the export.", "stock-opener"),
                           ("It's a journey, and the export is one step.", "upbeat-closer"),
                           ("We have exciting updates on the export.", "promo")):
            with self.subTest(text=text):
                self.assertIn(rule, fired(text))

    def test_stock_support_and_announcement_phrases_fire(self):
        for text, rule in (("I completely understand your frustration.", "stock-opener"),
                           ("I have gone ahead and issued the refund.", "stock-opener"),
                           ("I'm excited to share that the export is live.", "stock-opener"),
                           ("Please note that it takes 5 days.", "throat-clearing"),
                           ("It's worth mentioning that the rollout takes 2 days.", "throat-clearing"),
                           ("If you have any other questions, we are always here to help!", "sign-off"),
                           ("Should you have any questions or concerns, write to us.", "sign-off"),
                           ("In an era where collaboration is more important than ever, we ship.", "puffery"),
                           ("This represents a pivotal moment in our journey.", "puffery"),
                           ("Release 3.4.0, a significant milestone in our journey, ships today.", "puffery"),
                           ("It helps you work smarter, not harder.", "promo"),
                           ("It fosters meaningful collaboration.", "ai-vocab"),
                           ("We stay with you, with unwavering care.", "ai-vocab"),
                           ("The dashboard went live, enabling leaders to make informed decisions.", "significance-tail"),
                           ("Rest assured, the export is safe.", "filler"),
                           ("We support you every step of the way.", "filler"),
                           ("Together, we can unlock new possibilities!", "upbeat-closer")):
            with self.subTest(text=text):
                self.assertIn(rule, fired(text))
        for text in ("We cached the table, enabling faster reads.",
                     "Note that the cache resets at midnight.",
                     "Together we fixed the export on Monday."):
            with self.subTest(text=text):
                self.assertEqual(fired(text), set())

    def test_ordinary_docs_raise_no_error_and_little_noise(self):
        readme = (T.PLUGIN.parent.parent / "README.md").read_text(encoding="utf-8")
        found = L.lint(readme)
        self.assertEqual([f for f in found if f["level"] == "error"
                          and f["rule"] not in ("chatbot-opener", "chatbot-closer", "scene-opener", "placeholder")], [])
        self.assertEqual({f["rule"] for f in found} & self.OPT_IN, set())


class Vale(T.TempDir, unittest.TestCase):
    def test_export_writes_valid_looking_styles_and_lists_skips(self):
        written, skipped = V.export(self.tmp / "styles")
        self.assertIn("Filler.yml", written)
        self.assertIn("Placeholder.yml", written)
        names = {n for n, _w in skipped}
        self.assertIn("long-sentence", names)
        self.assertIn("chatbot-closer", names)      # lookbehind: RE2 cannot run it
        for f in (self.tmp / "styles" / "Deslop").glob("*.yml"):
            text = f.read_text(encoding="utf-8")
            self.assertTrue(text.startswith("extends: existence\n"), f.name)
            self.assertIsNone(re.search(r"\(\?<[=!]|\(\?[=!]", text), f.name)

    def test_learned_phrases_export_only_on_request(self):
        T.run(["learn", "add", "--phrase", "touch base", "--rule"], store=self.store)
        out = self.tmp / "v1"
        self.assertEqual(T.run(["vale", str(out)], store=self.store).returncode, 0)
        self.assertFalse((out / "Deslop" / "LearnedTouchBase.yml").exists())
        self.assertEqual(T.run(["vale", str(out), "--learned"], store=self.store).returncode, 0)
        self.assertTrue((out / "Deslop" / "LearnedTouchBase.yml").exists())


FACT_DENSE = [
    "Thanks for the review. Let me know if you can approve the rollout to the 3 EU regions by Friday.",
    "I hope this helps the team in Berlin hit its 99.9% SLA.",
    "Open 9 \\u2013 17 on weekdays, and the 2019 \\u2014 2023 data is in the folder.",
    "In order to ship v2.1 on 2026-04-02, Dana utilizes the old parser prior to the merge.",
    "It is worth noting that 4 of 12 jobs failed at 03:15 UTC \\u2014 the rest ran.",
    "Additionally, ABC-123 moved 1,200 rows for Northwind Labs. I hope this helps!",
    "The fund leverages its equity at 3.5x, up from 2.",
    "Prior to March 3, we could potentially save $4.2M \\u2014 the CFO agreed. Hope this helps.",
    "I hope this helps with the 2 open tickets. Is there anything else I can do for Maren?",
]


class FixKeepsFacts(unittest.TestCase):
    """fix may cut words, never a fact: the fact set before and after a fix is the same."""

    def test_fix_then_verify_keeps_every_fact(self):
        import deslop_facts as F  # noqa: PLC0415
        for raw in FACT_DENSE:
            text = T.unescape(raw)
            out, _ = L.fix(text)
            with self.subTest(text=text[:60]):
                self.assertEqual(F.fact_set(text), F.fact_set(out), out)
                self.assertEqual(sorted(re.findall(r"\d+(?:[.,]\d+)*", text)),
                                 sorted(re.findall(r"\d+(?:[.,]\d+)*", out)), out)

    def test_a_request_is_not_a_sign_off(self):
        text = ("Thanks for the review, it was useful. Let me know if you can approve the rollout "
                "to the 3 EU regions by Friday.")
        self.assertEqual(L.fix(text)[0], text)
        self.assertEqual(L.fix("I hope this helps the team in Berlin hit its 99.9% SLA.")[0],
                         "I hope this helps the team in Berlin hit its 99.9% SLA.")

    def test_ranges_stay_ranges_and_leverage_is_not_swapped(self):
        for t in ("Open 9 – 17 on weekdays", "The 2019 — 2023 data", "Paris – London",
                  "The fund leverages its equity", "Q3 \u2014 Q4 was flat.", "Jan \u2014 Mar was flat.",
                  "Prices run 5% \u2014 10% higher.", "Monday \u2014 Friday, 9 to 5.", "From v2 \u2014 v3 the API held.",
                  "$5 \u2014 $10 a seat.", "March \u2014 May was slow.", "FY24 \u2014 FY25 plan."):
            with self.subTest(text=t):
                self.assertEqual(L.fix(t)[0], t)
        self.assertNotIn("em-dash", fired("Open 9 – 17 on weekdays"))
        # A dash between two plain words is still a break, and fix still mends it.
        self.assertEqual(L.fix("The parser is old \u2014 but it works.")[0], "The parser is old, but it works.")

    def test_an_em_dash_fix_never_makes_a_comma_splice(self):
        """The class: a lone dash before a full clause becomes a semicolon, an aside between two
        dashes becomes commas, and a dash fix cannot read is left alone, never a comma splice."""
        cases = [
            ("Sorry for the inconvenience caused by the delay \u2014 we truly understand how frustrating it is.",
             "Sorry for the inconvenience caused by the delay; we truly understand how frustrating it is."),
            ("The export is partial \u2014 two columns are empty.", "The export is partial; two columns are empty."),
            ("Ask in March \u2014 the team is out.", "Ask in March; the team is out."),
            ("It shipped late \u2014 it was a long week.", "It shipped late; it was a long week."),
            ("We shipped the release \u2014 the one with the fix \u2014 on Friday.",
             "We shipped the release, the one with the fix, on Friday."),
            ("The parser is old \u2014 but it works.", "The parser is old, but it works."),
            ("We ship Friday \u2014 maybe.", "We ship Friday, maybe."),
        ]
        for before, after in cases:
            with self.subTest(text=before[:40]):
                self.assertEqual(L.fix(before)[0], after)
        for t in ("The export is partial \u2014 two columns come back empty.", "We met the buyer \u2014 Acme signed."):
            with self.subTest(text=t):
                self.assertEqual(L.fix(t)[0], t)

    def test_a_fix_that_would_drop_a_name_is_not_marked_fixable(self):
        f = [x for x in L.lint("I hope this helps the team in Berlin.") if x["rule"] == "chatbot-closer"]
        self.assertEqual(len(f), 1)
        self.assertFalse(f[0]["fixable"])


HUMAN = """In today's meeting we agreed to move the launch to Thursday.

As an AI researcher, I spent ten years on ranking models.

As teams move to the new office, desks will be reassigned.

Is there anything else we need before launch? Of course, the numbers are preliminary.

I'd be happy to review the draft tomorrow, and I cleaned my training data before the run.

The model's knowledge cutoff is listed in the docs. The parser is old — but it works.

Happy to help with the migration next week. Let me know if you have any questions about the migration plan.
"""


class HumanProse(unittest.TestCase):
    def test_ordinary_human_writing_has_no_error(self):
        errors = [(f["rule"], f["match"]) for f in L.lint(HUMAN) if f["level"] == "error"]
        self.assertEqual(errors, [])

    def test_em_dashes_only_warn_by_default(self):
        for text in ("The parser — the old one — runs. The export — the new one — waits.",
                     "One — two — three — four.", "A — b.\nC — d."):
            with self.subTest(text=text):
                self.assertEqual({f["level"] for f in L.lint(text) if f["rule"] == "em-dash"}, {"warning"})
        self.assertEqual([f["weight"] for f in L.lint("A — b. C — d.") if f["rule"] == "em-dash"], [3, 3])

    def test_strict_preset_two_em_dashes_make_an_error(self):
        def levels(text, **kw):
            return [f["level"] for f in L.lint(text, rules=strict_rules(), **kw) if f["rule"] == "em-dash"]
        one = [f for f in L.lint("The parser is old — but it works.", rules=strict_rules()) if f["rule"] == "em-dash"]
        self.assertEqual([(f["level"], f["weight"]) for f in one], [("warning", 3)])
        # A pair around one aside in one sentence is one aside, so it warns too.
        for text in ("The parser \u2014 the old one \u2014 runs.", "We hit our SLA \u2014 barely \u2014 and the team knows why.",
                     "Revenue \u2014 mostly from the EU \u2014 grew 12%."):
            with self.subTest(text=text):
                self.assertEqual(set(levels(text)), {"warning"})
        # Two asides, or two dashes in two sentences, are an error.
        for text in ("The parser \u2014 the old one \u2014 runs. The export \u2014 the new one \u2014 waits.",
                     "The parser is old \u2014 but it works. The export is new \u2014 and it waits.",
                     "One \u2014 two \u2014 three \u2014 four."):
            with self.subTest(text=text):
                self.assertEqual(set(levels(text)), {"error"})
        # Counted over the whole text, even when only one changed line is reported.
        self.assertEqual(levels("A \u2014 b.\nC \u2014 d.", lines={2}), ["error"])

    def test_scene_opener_needs_the_world(self):
        self.assertIn("scene-opener", fired("In today's fast-paced world, teams need reports."))
        self.assertIn("scene-opener", fired("In the age of AI, every team needs reports."))
        for text in ("In today's meeting we agreed on Thursday.", "In today's market copper rose 4%.",
                     "In today's economy a raise does not cover rent.", "In the age of the old system, it was slow."):
            with self.subTest(text=text):
                self.assertNotIn("scene-opener", fired(text))

    def test_a_sign_off_is_an_error_only_as_its_own_sentence(self):
        def level(text):
            return [f["level"] for f in L.lint(text) if f["rule"] == "chatbot-closer"]
        for text in ("The export runs nightly. I hope this helps!", "Hope this helps.",
                     "Is there anything else I can help with?", "I hope this helps ’em!"):
            with self.subTest(text=text):
                self.assertEqual(level(text), ["error"])
        for text in ("Hope this helps you ship by Friday.", "I hope this helps the team in Berlin.",
                     "Is there anything else I can do to speed this up? The build takes 40 minutes.",
                     "Is there anything else I can do before the 3 PM demo?"):
            with self.subTest(text=text):
                self.assertEqual(level(text), ["warning"])

    def test_great_question_is_an_opener_only_at_a_sentence_start(self):
        for text in ("Great question! The export runs nightly.", "Thanks. Great question, and here it is.",
                     "great question. we ship it friday."):
            with self.subTest(text=text):
                self.assertIn("chatbot-opener", fired(text))
        for text in ("That was a great question from the CFO.", "The CFO asked a great question about churn.",
                     "Great question from Dana in the review: why?"):
            with self.subTest(text=text):
                self.assertNotIn("chatbot-opener", fired(text))


def human_corpus():
    lines = (T.HERE / "human-prose.txt").read_text(encoding="utf-8").split("\n")
    return [T.unescape(x) for x in lines if x.strip() and not x.startswith("#")]


class HumanCorpus(unittest.TestCase):
    """tests/human-prose.txt: ordinary sentences people write (meetings, markets, a CFO's
    question, "anything else I can do", "Hope this helps you ship", a pair of dashes around an
    aside, curly and straight apostrophes). None may raise an error-level finding."""

    def test_the_corpus_is_big_enough(self):
        self.assertGreaterEqual(len(human_corpus()), 40)

    def test_no_line_raises_an_error(self):
        for line in human_corpus():
            with self.subTest(line=line[:70]):
                self.assertEqual([(f["rule"], f["match"]) for f in L.lint(line) if f["level"] == "error"], [])


SLOP_CURLY = T.unescape(
    "Great question! Let\\u2019s delve into the data.\n\n"
    "It\\u2019s not about features. It\\u2019s about outcomes. Here\\u2019s the thing: the export was never "
    "tested.\n\nThis isn\\u2019t about speed. It\\u2019s about trust.\n\n"
    "Don\\u2019t hesitate to reach out. I hope this helps!\n")


class CurlyApostrophes(unittest.TestCase):
    """AI text pasted from a chat window has curly apostrophes. Every rule written with a straight
    one must still fire on it, and the text must still fail."""

    def test_each_rule_fires_on_curly_and_straight(self):
        cases = {"negative-parallelism": "It\\u2019s not about features. It\\u2019s about outcomes.",
                 "setup-phrase": "Here\\u2019s the thing: the export was never tested.",
                 "chatbot-opener": "Let\\u2019s delve into the data.",
                 "sign-off": "Don\\u2019t hesitate to reach out.",
                 "stock-opener": "I\\u2019d be happy to help with that.",
                 "sycophancy": "You\\u2019re absolutely right about the export."}
        for rule, text in cases.items():
            for variant in (T.unescape(text), T.unescape(text).replace("’", "'")):
                with self.subTest(rule=rule, text=variant):
                    self.assertIn(rule, fired(variant))

    def test_curly_ai_text_fails(self):
        found = L.lint(SLOP_CURLY)
        self.assertIn("error", {f["level"] for f in found})
        s, passed, _why = L.verdict(found, L.words(L.mask(SLOP_CURLY)), 80)
        self.assertFalse(passed, s)

    def test_the_curly_quote_rule_still_sees_curly_quotes(self):
        self.assertIn("curly-quote", fired(T.unescape("It\\u2019s the owner\\u2019s call.")))
        self.assertEqual(L.fix(T.unescape("It\\u2019s the owner\\u2019s call."))[0], "It's the owner's call.")


SLOP2 = """Certainly. Here is a comprehensive overview of the release.

Our new dashboard will streamline the user journey and drive meaningful engagement with cutting edge insights. The flow is frictionless, it resonates with buyers, and it scales effortlessly.

It's not about features. It's about outcomes.

Key takeaways: enhanced efficiency across the board, and an important step forward in our ongoing commitment to excellence.
"""


class AiText(unittest.TestCase):
    def test_stock_ai_text_fails(self):
        found = L.lint(SLOP2)
        rules = {f["rule"] for f in found}
        for r in ("stock-opener", "ai-vocab", "negative-parallelism", "setup-phrase", "puffery"):
            self.assertIn(r, rules)
        self.assertGreaterEqual(len(found), 10)
        s, passed, _why = L.verdict(found, L.words(L.mask(SLOP2)), 80)
        self.assertFalse(passed, s)


class Speed(unittest.TestCase):
    """A 200 KB input must lint in well under 2 seconds. Each pattern here used to be quadratic.
    The bound is generous so a slow CI machine does not fail it; a quadratic regex takes minutes."""
    BOUND = 6.0

    def test_200kb_inputs_lint_and_fix_fast(self):
        import time  # noqa: PLC0415
        n = 200_000
        cases = {"spaces": " " * n, "tabs": "\t" * n, "letters": "a" * n, "words": "word " * (n // 5),
                 "stops": "A. " * (n // 3), "em dashes": "—" * n, "lines": "\n" * n,
                 "prose": ("The export runs nightly and writes 12,400 rows. " * (n // 48))}
        for name, text in cases.items():
            with self.subTest(input=name):
                t = time.perf_counter()
                L.lint(text)
                L.fix(text)
                self.assertLess(time.perf_counter() - t, self.BOUND)
        for name, text in {"tags": "<" * n, "comments": "<!--" * (n // 4)}.items():
            with self.subTest(input=name):
                t = time.perf_counter()
                L.lint(text, "html")
                self.assertLess(time.perf_counter() - t, self.BOUND)


class NotXItsY(unittest.TestCase):
    """The 'not X, it's Y' frame in every shape is a negative-parallelism warning; a factual
    contrast a PM writes is not."""

    HITS = ["It's not a tool, it's a mindset.", "This isn't about speed. It's about trust.",
            "It's not just a feature, it's a platform.", "We don't sell software; we sell outcomes.",
            "Not a bug. A feature.", "The problem isn't the price. The problem is the onboarding.",
            "It wasn't luck, it was preparation.", "This is not a dashboard. This is a command center.",
            "They weren't customers \u2014 they were partners.", "Less talk, more action.", "Outcomes, not features."]
    CONTROLS = ["We don't support SAML; we support SCIM.", "Free doesn't include SSO; Pro does.",
                "It's not available in EU, only in US.", "We don't ship on Fridays; we ship on Tuesdays.",
                "It isn't in the Q3 plan, it is in Q4.", "This is not the 2.1 release. This is 2.2.",
                "Not a problem. The fix ships Monday.", "Uses less memory, more CPU.",
                "The export is not ready. The import is ready.", "We didn't miss the deadline; we moved it to May 3."]

    def test_every_shape_warns_and_factual_contrasts_do_not(self):
        for line in self.HITS:
            with self.subTest(line=line):
                self.assertIn("negative-parallelism", fired(line))
        for line in self.CONTROLS:
            with self.subTest(line=line):
                self.assertNotIn("negative-parallelism", fired(line))


if __name__ == "__main__":
    unittest.main(verbosity=1)
