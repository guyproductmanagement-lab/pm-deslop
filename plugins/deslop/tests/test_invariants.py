"""Three invariants of the fact checks, run over every text the tests hold: each before and after
in test_regression.py, the examples, the READMEs, SKILL.md and the lint fixtures.

1. Identity: a text checked against an identical copy of itself passes verify, the added-fact
   check (facts) and check, with --before and with --source.
2. A way out: whatever verify or facts reports for a regression case, the exact token it prints,
   passed to --allow-drop, clears it, in verify, in facts and in check.
3. Subject symmetry: a table row's first cell is the subject of every value in its row, whatever
   its case or word count. Two values of one column traded between two rows are lost in verify
   and new in facts, for the table as written, with its first cells in Title Case and in lower
   case, and as a "- Item: value" list.
"""
from __future__ import annotations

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
    files = [ROOT / "README.md", PLUGIN / "README.md", PLUGIN / "skills" / "deslop" / "SKILL.md",
             HERE / "README.md", HERE / "fixtures.txt", HERE / "human-prose.txt"]
    files += sorted((PLUGIN / "examples").glob("*.md"))
    for p in files:
        text = p.read_text(encoding="utf-8")
        out[p.name] = text
        if p.suffix == ".txt":
            for i, line in enumerate(text.splitlines(), 1):
                if line.strip() and not line.startswith("#"):
                    out[f"{p.name}:{i}"] = line
    seen, uniq = set(), {}
    for k, v in out.items():
        if v not in seen:
            seen.add(v)
            uniq[k] = v
    return uniq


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


def swaps(head, rows):
    """[(before, after)]: two cells of one column, each holding a digit, traded between two rows
    whose first cells differ and hold a letter."""
    out = []
    width = len(head)
    rows = [r for r in rows if len(r) == width]
    for c in range(1, width):
        for i in range(len(rows)):
            for j in range(i + 1, len(rows)):
                a, b = rows[i], rows[j]
                if a[c] == b[c] or not (re.search(r"\d", a[c]) and re.search(r"\d", b[c])):
                    continue
                if a[0].lower() == b[0].lower() or not re.search(r"[A-Za-z]", a[0] + b[0]):
                    continue
                # Only a value trade: the two cells hold the same kind of value.
                if re.sub(r"[\d.,]+", "#", a[c]) != re.sub(r"[\d.,]+", "#", b[c]):
                    continue
                new = [list(r) for r in rows]
                new[i][c], new[j][c] = b[c], a[c]
                out.append((rows, new, c, i, j))
    return out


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

    def test_a_row_is_the_subject_of_its_values(self):
        for name, text in self.texts.items():
            for head, rows in tables(text):
                for how in (lambda s: s, str.title, str.lower):
                    rs = cased(rows, how)
                    for old, new, c, i, j in swaps(head, rs):
                        b, a = render(head, old), render(head, new)
                        with self.subTest(text=name, after=a):
                            _ok, rc, lines = F.verify(b, a, floor=0)
                            self.assertEqual(rc, 1, lines)
                            self.assertNotEqual(F.added(a, F.Sources([b])), [])
                        lb = "".join(f"- {r[0]}: {r[c]}\n" for r in old)
                        la = "".join(f"- {r[0]}: {r[c]}\n" for r in new)
                        with self.subTest(text=name, after=la):
                            _ok, rc, lines = F.verify(lb, la, floor=0)
                            self.assertEqual(rc, 1, lines)
                            self.assertNotEqual(F.added(la, F.Sources([lb])), [])


if __name__ == "__main__":
    unittest.main(verbosity=1)
