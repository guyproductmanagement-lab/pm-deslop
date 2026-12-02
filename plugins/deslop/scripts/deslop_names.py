"""Names check: flag a text that calls one thing by two names.

The name sets come from your config (config.json, key "names"); deslop ships none. Each set:

  {"canonical": "Billing Service", "aliases": ["payments backend", "BS"],
   "case_sensitive": false, "note": "where this name was decided"}

A text warns when it uses two or more names from one set. One alias alone is not a mix.
Skipped: fenced code, inline code, quoted text, blockquotes, links and bare URLs. A name in
brackets right after another name from its set is a gloss ("BS (the Billing Service)") and does not
count. Two names from one set on the same line, outside that form, are a mix like any other.
"""
from __future__ import annotations

import re
import sys
import pathlib

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

FENCE = re.compile(r"^\s*(```|~~~)")
MASKS = [
    re.compile(r"`[^`\n]*`"),
    re.compile(r"!?\[[^\]\n]*\]\([^)\n]*\)"),
    re.compile(r"<https?://[^>\s]+>|https?://\S+"),
    re.compile(r'"[^"\n]*"'),
    re.compile("“[^”\n]*”"),
]
HTML_SKIP = re.compile(r"<(pre|code|blockquote|q|a|script|style)\b[^>]*>.*?</\1\s*>", re.S | re.I)
HTML_TAG = re.compile(r"<[^>\n]*>")


def valid_sets(sets):
    """(sets that can run, [problems]). A set needs a canonical name and a list of aliases."""
    ok, bad = [], []
    for i, s in enumerate(sets or []):
        if not isinstance(s, dict) or not str(s.get("canonical", "")).strip():
            bad.append(f"names set {i + 1}: needs a canonical name")
            continue
        aliases = [a for a in s.get("aliases", []) if str(a).strip()]
        if not aliases:
            bad.append(f"names set {i + 1} ({s['canonical']}): needs at least one alias")
            continue
        ok.append(dict(s, aliases=aliases, id=s.get("id") or s["canonical"]))
    return ok, bad


def _blank(m):
    return re.sub(r"[^\n]", " ", m.group(0))


def visible_lines(text, html=False):
    """Lines with every skipped span blanked out, so line numbers still match the file."""
    if html:
        text = HTML_SKIP.sub(_blank, text)
        text = HTML_TAG.sub(_blank, text)
    out, inside = [], False
    for line in text.split("\n"):
        if FENCE.match(line):
            inside = not inside
            out.append("")
            continue
        if inside or line.lstrip().startswith(">"):
            out.append("")
            continue
        for rx in MASKS:
            line = rx.sub(_blank, line)
        out.append(line)
    return out


def _name_rx(name, case_sensitive):
    ws = r"[\s-]+".join(re.escape(w) for w in re.split(r"[\s-]+", name.strip()))
    return re.compile(r"(?<![\w-])" + ws + r"s?(?![\w-])", 0 if case_sensitive else re.I)


GLOSS_GAP = re.compile(r"\s*\(\s*(?:(?:the|a|an|aka|or|also called|i\.e\.,?)\s+){0,2}", re.I)


def _is_gloss(line, prev, start, set_index):
    """The name at start sits in brackets right after a name from the same set: "BS (the Billing
    Service)". Only that form is a gloss; "the Billing Service sends it, later the payments
    backend retries" on one line is two names."""
    _p_start, p_end, p_set, _name = prev
    return p_set == set_index and GLOSS_GAP.fullmatch(line[p_end:start]) is not None


def find_mixes(text, sets, html=False):
    """[{set, canonical, note, names: {name: [line numbers]}}] for every set with two or more
    names in use."""
    sets, _ = valid_sets(sets)
    lines = visible_lines(text, html)
    # Longest name first across every set, and a matched span is blanked, so a long name never
    # also counts as a shorter one inside it.
    rxs = sorted(((len(n), i, n, _name_rx(n, s.get("case_sensitive", False)))
                  for i, s in enumerate(sets) for n in [s["canonical"], *s["aliases"]]),
                 key=lambda t: -t[0])
    hits = [{} for _ in sets]
    for n_line, line in enumerate(lines, 1):
        found = []  # (start, end, set index, name)
        for _, i, name, rx in rxs:
            for m in rx.finditer(line):
                found.append((m.start(), m.end(), i, name))
            line = rx.sub(_blank, line)
        found.sort()
        glossed = set()  # a gloss pair counts once: as the canonical name when it holds it
        for k, (s, _e, i, name) in enumerate(found):
            if k and _is_gloss(line, found[k - 1], s, i):
                glossed.add(k - 1 if name == sets[i]["canonical"] else k)
        for k, (_s, _e, i, name) in enumerate(found):
            if k not in glossed:
                lines_ = hits[i].setdefault(name, [])
                if not lines_ or lines_[-1] != n_line:
                    lines_.append(n_line)
    return [{"set": s["id"], "canonical": s["canonical"], "note": s.get("note", ""), "names": h}
            for s, h in zip(sets, hits) if len(h) > 1]


def _lines(ls):
    return ("line " if len(ls) == 1 else "lines ") + ", ".join(map(str, ls))


def report(label, mixes):
    out = []
    for m in mixes:
        aliases = [f'"{n}" {_lines(ls)}' for n, ls in m["names"].items() if n != m["canonical"]]
        canon = m["names"].get(m["canonical"])
        where = f" ({_lines(canon)})" if canon else " (not used)"
        note = f" Decided in: {m['note']}" if m.get("note") else ""
        out.append(f'{label}: two names for one thing. Use "{m["canonical"]}"{where}; '
                   f'also called {"; ".join(aliases)}.{note}')
    return out


class _NamesFinder:
    def __init__(self, sets):
        self.sets = sets

    def __call__(self, text, masked, opts):
        for m in find_mixes(text, self.sets):
            for name, ls in m["names"].items():
                if name == m["canonical"]:
                    continue
                for n in ls:
                    yield n, 1, f'"{name}" is also called "{m["canonical"]}" in this text; use one name'


def names_rule(sets):
    """The names check as a lint rule, so it counts toward the score like any warning."""
    import deslop_lint as L  # noqa: PLC0415
    return L.Rule("names", "names", "warning", "one thing, two names", finder=_NamesFinder(sets))
