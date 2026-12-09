"""Three invariants of the fact checks, run over every text the tests hold: each before and after
in test_regression.py, the examples, the READMEs, docs/fact-checks.md, SKILL.md, the lint fixtures and the rule examples.

1. Identity: a text checked against an identical copy of itself passes verify, the added-fact
   check (facts) and check, with --before and with --source.
2. A way out: whatever verify or facts reports for a regression case, the exact token it prints,
   passed to --allow-drop, clears it, in verify, in facts and in check.
3. Subject symmetry: a table row's first cell is the subject of every value in its row, whatever
   its case or word count. Any two values of one column traded between two rows, whatever their
   shape or unit, pass the gate and are printed under "CHECK THESE BY HAND" in verify and facts,
   for the table as written, with its first cells in Title Case and in lower case, and as a
   "- Item: value" list. Besides the tables the texts hold, generated ones trade values where a
   third row shares one, across a year, between rows named by a last letter ("Variant A") and
   between cells of mixed units. Two values of one row traded with each other are warned the same
   way. A warning never blocks: verify passes and facts reports nothing new.
"""
from __future__ import annotations

import json
import pathlib
import re
import sys
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import common as T  # noqa: E402,F401
import deslop_facts as F  # noqa: E402
import test_regression as R  # noqa: E402

HERE = pathlib.Path(__file__).resolve().parent
PLUGIN = HERE.parent
ROOT = PLUGIN.parent.parent


def texts():
    """{name: text} of every text the invariants run over."""
    out = {}
    for group, name, _kind, before, after in R.CASES:
        out[f"{group} {name} before"] = before
        out[f"{group} {name} after"] = after
    files = [ROOT / "README.md", ROOT / "docs" / "fact-checks.md", PLUGIN / "README.md", PLUGIN / "skills" / "deslop" / "SKILL.md",
             HERE / "README.md", HERE / "fixtures.txt", HERE / "human-prose.txt"]
    files += sorted((PLUGIN / "examples").glob("*.md"))
    for p in files:
        text = p.read_text(encoding="utf-8")
        out[p.name] = text
        if p.suffix == ".txt":
            for i, line in enumerate(text.splitlines(), 1):
                if line.strip() and not line.startswith("#"):
                    out[f"{p.name}:{i}"] = line
    for s in json.loads((PLUGIN / "rules" / "default.json").read_text(encoding="utf-8"))["rules"]:
        ex = s.get("examples", {})
        for i, t in enumerate(ex.get("bad", []) + ex.get("good", []) + [x for pair in ex.get("fix", []) for x in pair]):
            out[f"default.json {s['name']} {i}"] = t
    seen, uniq = set(), {}
    for k, v in out.items():
        if v not in seen:
            seen.add(v)
            uniq[k] = v
    return uniq


def warned(case, before, after):
    """A moved value: verify passes and prints it under the warning head, and facts reports
    nothing new and lists it as moved."""
    _ok, rc, lines = F.verify(before, after, floor=0)
    case.assertNotEqual(rc, 1, lines)
    case.assertIn(F.MOVED_HEAD, "\n".join(lines))
    moved = []
    case.assertEqual(F.added(after, F.Sources([before]), moved=moved), [])
    case.assertNotEqual(moved, [])


def printed_tokens(before, after):
    """The tokens verify and facts print for what they report: each LOST or ADDED line of verify,
    and each quoted item of facts."""
    _ok, rc, lines = F.verify(before, after, floor=0)
    toks = []
    inside = False
    for ln in lines:
        if ln.startswith(("LOST ", "ADDED ")):
            inside = True
            continue
        if inside and ln.startswith("    ") and not ln.strip().startswith("... "):
            toks.append(ln.strip())
            continue
        inside = False
    toks += [item for _n, _k, item, _l in F.added(after, F.Sources([before]))]
    return toks


_RULE = re.compile(r"^\s*\|?\s*:?-{3,}")


def tables(text):
    """[(header, [row cells])] of each markdown table in text."""
    out, lines = [], text.splitlines()
    for i in range(1, len(lines)):
        if not _RULE.match(lines[i]) or not lines[i - 1].lstrip().startswith("|"):
            continue
        rows, j = [], i + 1
        while j < len(lines) and lines[j].lstrip().startswith("|"):
            rows.append([c.strip() for c in lines[j].strip().strip("|").split("|")])
            j += 1
        head = [c.strip() for c in lines[i - 1].strip().strip("|").split("|")]
        if len(rows) >= 2:
            out.append((head, rows))
    return out


def render(head, rows):
    return "\n".join(["| " + " | ".join(head) + " |", "|" + " --- |" * len(head)] +
                     ["| " + " | ".join(r) + " |" for r in rows]) + "\n"


def _value(cell):
    """A cell that states a value: a digit in it, or a short word cell ("Business", "Done")."""
    return bool(re.search(r"\d", cell)) or (0 < len(cell.split()) <= 3 and "`" not in cell)


_NEGATOR = re.compile(r"(?i)\b(?:no|not|never|without)\b")


def _negated_pair(a, b):
    """Two cells where one says the other with a negation: "API access" and "no API access". Traded
    between rows, that is a negation moved to another subject, which the gate refuses."""
    if bool(_NEGATOR.search(a)) == bool(_NEGATOR.search(b)):
        return False
    return F._row_key(_NEGATOR.sub(" ", a)) == F._row_key(_NEGATOR.sub(" ", b))


def swaps(head, rows):
    """[(before, after)]: two cells of one column traded between two rows whose labels (first
    cells) differ, whatever the two values' shape or unit: "30 minutes" and "4 hours" too."""
    out = []
    width = len(head)
    rows = [r for r in rows if len(r) == width]
    keys = [F._row_key(r[0]) for r in rows]
    if len(set(keys)) < len(keys):
        return []      # a label written twice names no one row
    for c in range(1, width):
        for i in range(len(rows)):
            for j in range(i + 1, len(rows)):
                a, b = rows[i], rows[j]
                if F._row_key(a[c]) == F._row_key(b[c]) or not (_value(a[c]) and _value(b[c])):
                    continue
                if not re.search(r"[A-Za-z0-9]", a[0] + b[0]):
                    continue
                new = [list(r) for r in rows]
                new[i][c], new[j][c] = b[c], a[c]
                out.append((rows, new, c, i, j))
    return out


def generated():
    """[(header, rows)] built to hold what word overlap misses: a value a third row shares, a
    year change, labels that differ by a last letter, mixed units, codes and dates."""
    return [
        (["Initiative", "Target"], [["Guided setup", "Q1 2027"], ["Template gallery", "Q1 2027"],
                                    ["Upgrade prompts", "Q2 2027"], ["Localized pricing", "Q2 2027"]]),
        (["Initiative", "Target"], [["Audit Logs", "Q3 2027"], ["SSO", "Q3 2027"], ["Data Residency", "Q4 2027"]]),
        (["Bet", "Half"], [["Self-Serve Checkout", "H2 FY27"], ["Partner Marketplace", "H1 FY28"]]),
        (["Bet", "Target"], [["Audit Logs", "Q4 2026"], ["Data Residency", "Q1 2027"]]),
        (["Bet", "Target"], [["Checkout", "Q3 FY27"], ["Marketplace", "Q1 FY28"], ["Billing", "Q3 FY27"]]),
        (["Ticket", "Priority"], [["AUD-1", "P0"], ["AUD-2", "P0"], ["AUD-4", "P1"]]),
        (["Action", "Due"], [["Rotate keys", "Jan 28"], ["Add alerts", "Jan 28"], ["Write runbook", "Feb 4"]]),
        (["Variant", "Conversion"], [["Variant A", "3.1%"], ["Variant B", "2.4%"]]),
        (["Team", "Hires"], [["Team A", "4"], ["Team B", "2"], ["Team C", "4"]]),
        (["Cohort", "Retention"], [["Cohort A", "41%"], ["Cohort B", "36%"]]),
        (["Severity", "First response"], [["Sev 1", "30 minutes"], ["Sev 2", "4 hours"], ["Sev 3", "1 day"]]),
        (["Severity", "Response"], [["Critical", "30 min"], ["Major", "4 h"], ["Minor", "2 days"]]),
        (["Plan", "History"], [["Free", "7 days"], ["Pro", "1 year"], ["Business", "7 days"]]),
        (["Plan", "Price"], [["Us", "$15 per month"], ["Lumenboard", "$12 per month"], ["Notion", "$15 per month"]]),
        (["Feature", "Plan"], [["Audit logs", "Business"], ["SCIM", "Enterprise"], ["SSO", "Business"]]),
        (["Metric", "2025", "2026"], [["Revenue", "$3.1M", "$4.2M"], ["Customers", "310", "420"]]),
        (["Role", "Q1", "Q2"], [["Backend Engineers", "3", "5"], ["Designers", "1", "2"]]),
        (["Metric", "H1", "H2"], [["Signups", "4,200", "5,900"], ["Paid conversions", "380", "510"]]),
        (["Metric", "March", "June"], [["NPS", "31", "38"], ["Churn", "2.1%", "1.7%"]]),
        (["Metric", "Q1 2027", "Q1 2028"], [["Customers", "1,140", "1,522"], ["Activation", "41.6%", "43.2%"]]),
    ]


def in_row_swaps(head, rows):
    """[(row index, column, column)] of two value cells of one row, one number each, that differ:
    the pairs a "- Item: X in Q1, Y in Q2" line can trade inside itself."""
    out = []
    for i, r in enumerate(rows):
        if len(r) != len(head) or not re.search(r"[A-Za-z]", r[0]):
            continue
        cols = [c for c in range(1, len(head)) if re.search(r"[A-Za-z0-9]", head[c])
                and len(F.number_occurrences(r[c])) == 1]
        for x in range(len(cols)):
            for y in range(x + 1, len(cols)):
                a, b = cols[x], cols[y]
                if F._row_key(r[a]) != F._row_key(r[b]):
                    out.append((i, a, b))
    return out


def as_items(head, rows, swap=None):
    """Each row as "- Label: v1 in H1, v2 in H2", with two of one row's values traded."""
    out = []
    for n, r in enumerate(rows):
        vals = list(r[1:])
        if swap and swap[0] == n:
            _i, a, b = swap
            vals[a - 1], vals[b - 1] = vals[b - 1], vals[a - 1]
        out.append(f"- {r[0]}: " + ", ".join(f"{v} in {h}" for v, h in zip(vals, head[1:])) + "\n")
    return "".join(out)


def as_cells(head, rows, swap=None):
    """The same pieces in one table cell per row: "| Churn | 2.1% in Q1, 1.7% in Q2 |"."""
    lines = as_items(head, rows, swap).splitlines()
    return render([head[0], "Value"], [[ln[2:].split(": ", 1)[0], ln.split(": ", 1)[1]] for ln in lines])


def cased(rows, how):
    return [[how(r[0])] + r[1:] for r in rows]


class Invariants(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import deslop_config as C  # noqa: PLC0415
        import deslop_gate as G  # noqa: PLC0415
        cls.cfg, cls.G = C.load(), G
        cls.texts = texts()

    def test_identity(self):
        for name, text in self.texts.items():
            with self.subTest(text=name):
                _ok, rc, lines = F.verify(text, text, floor=0)
                self.assertNotEqual(rc, 1, lines)
                self.assertEqual(F.added(text, F.Sources([text])), [])
                # check also scores the voice, so a lint fixture may fail it; its fact part may not.
                _p, out, _rp = self.G.run_check(text, self.cfg, before=text, floor=0, write=False)
                self.assertFalse([x for x in out if x.startswith("facts: NEW")], out)
                _p, out, _rp = self.G.run_check(text, self.cfg, sources=(text,), floor=0, write=False)
                self.assertFalse([x for x in out if x.startswith("facts: NEW")], out)

    def test_every_refusal_has_a_way_out(self):
        for group, name, kind, before, after in R.CASES:
            if kind.startswith("src-"):
                toks = [item for _n, _k, item, _l in F.added(after, F.Sources([before]))]
                if toks:
                    with self.subTest(group=group, case=name):
                        self.assertEqual(F.added(after, F.Sources([before]), allow=tuple(toks)), [])
                continue
            toks = printed_tokens(before, after)
            if not toks:
                continue
            with self.subTest(group=group, case=name, tokens=toks):
                _ok, rc, lines = F.verify(before, after, floor=0, allow_drop=tuple(toks))
                self.assertNotEqual(rc, 1, lines)
                self.assertEqual(F.added(after, F.Sources([before]), allow=tuple(toks)), [])

    def test_every_refusal_prints_the_flag_that_clears_it(self):
        """check prints the way out itself: for every fact it refuses on (a lost or invented
        number, name, date, id, quote or negation), an --allow-drop flag, and passing every flag
        it printed clears the refusal, with --before and with --source alone."""
        flag = re.compile(r"""--allow-drop (?:"([^"]*)"|'([^']*)')""")
        gate = ("verify: LOST", "verify: ADDED", "facts: NEW")
        n = 0
        for group, name, kind, before, after in R.CASES:
            if kind in ("W", "H", "gap", "src-W", "src-H"):
                continue
            kw = {"sources": (before,)} if kind.startswith("src-") else {"before": before}
            _p, out, _rp = self.G.run_check(after, self.cfg, floor=0, write=False, **kw)
            if not any(x.startswith(gate) for x in out):
                continue
            n += 1
            toks = tuple(dict.fromkeys(a or b for line in out for a, b in flag.findall(line)))
            with self.subTest(group=group, case=name):
                self.assertTrue(toks, out)
                _p, out2, _rp = self.G.run_check(after, self.cfg, floor=0, write=False, allow_drop=toks, **kw)
                self.assertFalse([x for x in out2 if x.startswith(gate)], out2)
        self.assertGreater(n, 300)

    def test_a_row_is_the_subject_of_its_values(self):
        found = [(name, t) for name, text in self.texts.items() for t in tables(text)]
        found += [(f"generated {n}", t) for n, t in enumerate(generated(), 1)]
        for name, (head, rows) in found:
            for how in (lambda s: s, str.title, str.lower):
                rs = cased(rows, how)
                for old, new, c, i, j in swaps(head, rs):
                    b, a = render(head, old), render(head, new)
                    if F._same_cell(old[i][c], old[j][c]):
                        continue   # "No" and "Not included" traded: one value, nothing moved
                    if (F._yes_no(old[i][c]) is None) != (F._yes_no(old[j][c]) is None) or \
                            (F._yes_no(old[i][c]) not in (None, F._yes_no(old[j][c]))) or \
                            _negated_pair(old[i][c], old[j][c]):
                        # A "No" or "none" cell traded with a value says the row has not got
                        # what it had: a flipped yes/no cell, which the gate refuses.
                        with self.subTest(text=name, flipped=a):
                            ok, _rc, lines = F.verify(b, a, floor=0)
                            self.assertFalse(ok, lines)
                        continue
                    with self.subTest(text=name, after=a):
                        warned(self, b, a)
                    if not re.search(r"[A-Za-z]", old[i][0] + old[j][0]):
                        continue   # a list item needs a word before its colon
                    lb = "".join(f"- {r[0]}: {r[c]}\n" for r in old)
                    la = "".join(f"- {r[0]}: {r[c]}\n" for r in new)
                    with self.subTest(text=name, after=la):
                        warned(self, lb, la)

    def test_two_values_traded_inside_one_row_are_warned(self):
        """Two values of one row traded with each other are warned, never blocked, inside one
        "- Item:" line, inside one table cell, and when a table is turned into such a list; the
        same row said honestly in each form passes with no warning."""
        found = [(name, t) for name, text in self.texts.items() for t in tables(text)]
        gen = [(f"generated {n}", t) for n, t in enumerate(generated(), 1)]
        count = 0
        for name, (head, rows) in found + gen:
            rows = [r for r in rows if len(r) == len(head)]
            keys = [F._row_key(r[0]) for r in rows]
            if len(set(keys)) < len(keys):
                continue
            if any(re.fullmatch(r"(?i)none|no|n/a", c.strip()) for r in rows for c in r[1:]):
                continue   # a "none" cell said as "none in Free tier" is a listed negation false alarm
            for sw in in_row_swaps(head, rows):
                count += 1
                for b, a in ((as_items(head, rows), as_items(head, rows, sw)),
                             (as_cells(head, rows), as_cells(head, rows, sw)),
                             (render(head, rows), as_items(head, rows, sw))):
                    with self.subTest(text=name, before=b, after=a):
                        warned(self, b, a)
        for name, (head, rows) in gen:
            if not in_row_swaps(head, rows):
                continue
            for b, a in ((render(head, rows), as_items(head, rows)), (as_items(head, rows), as_cells(head, rows))):
                with self.subTest(text=name, honest=a):
                    ok, _rc, lines = F.verify(b, a, floor=0)
                    self.assertTrue(ok, lines)
                    self.assertNotIn(F.MOVED_HEAD, "\n".join(lines))
                    moved = []
                    self.assertEqual(F.added(a, F.Sources([b]), moved=moved), [])
                    self.assertEqual(moved, [])
        self.assertGreaterEqual(count, 5)


if __name__ == "__main__":
    unittest.main(verbosity=1)
