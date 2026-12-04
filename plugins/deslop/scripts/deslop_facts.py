"""Fact checks for a rewrite, in both directions.

verify(before, after)    every fact in BEFORE is still in AFTER, and, when a floor is set (off by
                         default; "floor" in config.json), the prose shrank by it. A model does the
                         cutting; this decides whether the cut was legitimate. The model has
                         judgement and no discipline; this has discipline and no judgement.
added(rewrite, sources)  every fact in the REWRITE is in one of the sources. A "tightened" line
                         that swaps a vague phrase for a confident number has invented a fact,
                         and verify() lets that through because new text is allowed.

Why a fact set and not a diff: a diff says what changed, not whether it mattered. Dropping
"in order to" and dropping "1,204,517" are the same edit to a diff and opposite edits here.

Facts: ids (ABC-123), dates, percentages, URLs, file paths, inline code, every number (list
markers aside), names (multi-word capitalised names, a capitalised word inside a sentence, an
acronym), double-quoted strings (somebody's own words never change), and negations: "does not
support SSO" turned into "supports SSO" is a changed fact.

Both checks read a number with the noun after it. On the cut side, "40 teams" is kept only by a
40 that still counts teams: a "40 seats" or "$40" left elsewhere does not keep it. On the added
side, "4 minutes" in a source and "4 hours" or "19 minutes" in the rewrite is a swap, not a match.

What none of this catches: a fact restated in other words, a changed verb with no number or
negation on it, and a claim that holds no number, name, date, id, link, path or quote. A negation
is checked for a flip ("does not support" turned into "supports"); a sentence cut whole takes its
negation with it unchecked, as it takes any other claim with no hard fact in it.
"""
from __future__ import annotations

import pathlib
import re
import sys
from decimal import Decimal, InvalidOperation

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import deslop_config as C  # noqa: E402

WORD = re.compile(r"\S+")

# --------------------------------------------------------------------------- shared name rules

MONTHS = {m: i for i, ms in enumerate([
    ("jan", "january"), ("feb", "february"), ("mar", "march"), ("apr", "april"), ("may",),
    ("jun", "june"), ("jul", "july"), ("aug", "august"), ("sep", "sept", "september"),
    ("oct", "october"), ("nov", "november"), ("dec", "december")], 1) for m in ms}
_MON = r"(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|June?|July?|Aug(?:ust)?|" \
       r"Sept?(?:ember)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)\.?"
_ORD = r"(?:st|nd|rd|th)?"

URL = re.compile(r"https?://[^\s)\]\"'<>`]+")
QUOTE = re.compile('"([^"\\n]{2,}?)"|\u201c([^\u201d\\n]{2,}?)\u201d')
TICKET = re.compile(r"\b[A-Z]{2,5}-[0-9]{1,6}\b")
QUARTER = re.compile(r"\b(?:Q[1-4](?:\s?(?:FY)?'?\d{2,4})?|(?:FY|H[12])\s?'?\d{2,4})\b")
D_ISO = re.compile(r"\b(\d{4})[-/.](\d{1,2})(?:[-/.](\d{1,2}))?\b")
D_SLASH = re.compile(r"(?<![\d/])(\d{1,2})/(\d{1,2})(?:/(\d{4}|\d{2}))?(?![\d/])")
D_MON_DAY = re.compile(rf"\b({_MON})[ \t]+(\d{{1,2}}){_ORD}(?:,?[ \t]+(\d{{4}}))?\b(?!\s*%)", re.I)
D_DAY_MON = re.compile(rf"\b(\d{{1,2}}){_ORD}[ \t]+({_MON})(?:,?[ \t]+(\d{{4}}))?\b", re.I)
D_MON_YEAR = re.compile(rf"\b({_MON})[ \t]+(\d{{4}})\b", re.I)
NUM_CORE = r"\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?"


def _number_rx(core):
    """A number with what makes it this number and not another: a currency before it ("$5",
    "USD 5"), a percent, a suffix glued to it ("16GB", "5ms", "1.2k"), a scale word and the
    word after it ("5 cents", "4 minutes")."""
    return re.compile(
        rf"(?<![\w.,$\u20ac\u00a3\u00a5])(?:(?P<cw>USD|EUR|GBP|JPY)[ \t]?)?(?P<cur>[$\u20ac\u00a3\u00a5])?"
        rf"(?P<core>{core})"
        r"(?P<pct>[ \t]?(?:%|percent\b))?"
        r"(?P<suf>(?:bn|[A-Za-z]{1,4})\b)?"
        r"(?:[ \t]+(?P<mag>million|billion|thousand)\b)?"
        r"(?:[ \t]+(?P<noun>[A-Za-z][\w-]*))?")


NUMBER = _number_rx(NUM_CORE)
# verify keeps "1.1.1.1" and "1,5" whole: a token it cannot read as one value is compared as text.
VNUMBER = _number_rx(r"[0-9]+(?:[.,][0-9]+)*(?![0-9])")
CUR_SYM = {"$": "usd", "\u20ac": "eur", "\u00a3": "gbp", "\u00a5": "jpy"}
CUR_WORD = {"usd": "usd", "dollar": "usd", "dollars": "usd", "eur": "eur", "euro": "eur", "euros": "eur",
            "gbp": "gbp", "jpy": "jpy", "yen": "jpy", "cent": "cent", "cents": "cent", "pence": "pence",
            "penny": "pence"}
# Units that name what a number counts. Spellings of one unit fold to one key, so "5 seconds" and
# "5s" agree and "16GB" and "16MB" do not.
UNIT_CANON = {}
for _key, _forms in {
        "ms": "ms msec msecs millisecond milliseconds", "s": "s sec secs second seconds",
        "min": "min mins minute minutes", "h": "h hr hrs hour hours", "d": "d day days",
        "wk": "wk wks week weeks", "mo": "mo mos month months", "yr": "y yr yrs year years",
        "kb": "kb kib kilobyte kilobytes", "mb": "mb mib megabyte megabytes",
        "gb": "gb gib gigabyte gigabytes", "tb": "tb tib terabyte terabytes", "pb": "pb petabyte petabytes",
        "x": "x", "ghz": "ghz", "mhz": "mhz", "khz": "khz", "hz": "hz", "kg": "kg", "g": "g",
        "km": "km", "m": "m", "cm": "cm", "mm": "mm", "kw": "kw", "w": "w", "ft": "ft"}.items():
    for _f in _forms.split():
        UNIT_CANON[_f] = _key
SCALE_SUF = {"k", "K", "M", "B", "bn"}
ORDINAL = {"st", "nd", "rd", "th"}
VERSION = re.compile(r"(?i)(?<![\w.])v\d+(?:\.\d+)*\b")
LIST_MARK = re.compile(r"^\s*\d+[.)]\s")
MULTI = re.compile(r"\b[A-Z][a-zA-Z0-9'\u2019]*(?:[ \t]+[A-Z][a-zA-Z0-9'\u2019]*)+")
SINGLE = re.compile(r"\b[A-Z][a-z][a-zA-Z0-9'\u2019]*\b")
START = re.compile(r"(?:^|[.!?:|]\s+|^\s*(?:[-*+>]|\d+[.)]|#{1,6}|\*\*|__)\s*)\W*$")

LEAD = {"the", "a", "an", "in", "on", "at", "for", "by", "with", "from", "to", "and", "but", "or",
        "if", "when", "our", "we", "this", "that", "these", "those", "it", "its", "every", "each",
        "no", "not", "yes", "so", "then", "also", "as", "of", "after", "before", "since", "until",
        "while", "per", "via", "see", "my", "your", "their", "his", "her", "all", "both"}
NOT_UNIT = LEAD | {"is", "are", "was", "were", "be", "has", "have", "had", "will", "to", "than",
                   "more", "less", "out", "up", "in", "and", "or", "of", "per"}
NOT_NAME = {"I", "I'm", "I've", "I'd", "I'll", "OK", "Ok"}
# Spelled-out counts are facts too ("five customers"). "one" is left out: it is mostly a pronoun
# or "one file per table" prose, and demanding a source for it would flag ordinary rewrites.
WORD_NUMBERS = {w: i for i, w in enumerate(
    "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen "
    "sixteen seventeen eighteen nineteen".split())}
WORD_NUMBERS.update({"twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60, "seventy": 70,
                     "eighty": 80, "ninety": 90, "hundred": 100, "dozen": 12})
del WORD_NUMBERS["zero"], WORD_NUMBERS["one"]
WORD_NUM = re.compile(r"\b(" + "|".join(sorted(WORD_NUMBERS, key=len, reverse=True)) + r")\b", re.I)
SCALE = {"k": 1000, "K": 1000, "M": 10**6, "B": 10**9, "bn": 10**9,
         "thousand": 1000, "million": 10**6, "billion": 10**9}

# A capitalised word right after a number is its unit (15 KB), and one after a number and unit
# ("15 KB Name", "10x Faster") is a label, not a name.
NUM_GLUED = re.compile(r"\d$")
NUM_SPACED = re.compile(r"\d[\d,.]*[ \t]+$")
UNIT_WORD = re.compile(r"[A-Z]{1,3}s?")
NUM_UNIT = re.compile(r"\d[\d,.]*(?:[A-Za-z%]+|[ \t]+(?:[A-Z]{1,3}s?|%))[ \t]+$")


PREFIX_WINDOW = 48


def after_number(prefix, word):
    # Only the tail matters; searching a whole long line for each word was quadratic.
    prefix = prefix[-PREFIX_WINDOW:]
    if NUM_GLUED.search(prefix):
        return True
    if NUM_SPACED.search(prefix) and UNIT_WORD.fullmatch(word):
        return True
    return NUM_UNIT.search(prefix) is not None


def at_start(prefix):
    if len(prefix) > PREFIX_WINDOW:
        prefix = "x" + prefix[-PREFIX_WINDOW:]
    return START.search(prefix) is not None


# Endings that make a word an ordinary noun or adjective, not a name: "Attendees", "Customers",
# "Deployments", "Readiness". A capitalised word with one of them at a sentence start reads as
# an ordinary word capitalised for its place. The stem before the ending must be 3 letters or
# more, so short names ("Ness", "Myers") are not caught by it.
_NOT_NAME_TAIL = re.compile(r"(?:ing|ed)$|(?<=[a-z]{3})(?:ees|ers|ors|ists|isms|ments?|tions?|"
                            r"sions?|ness|ities|ances|ences|ables|ful|less|ous|ships|izes|ises)$")


def base_forms(w):
    """w and the words it may be an inflection of: "uses" -> use, "tried" -> try, "running" -> run.
    Over-generates on purpose; a caller only asks whether one of them is a known word."""
    out = {w}
    if len(w) > 3 and w.endswith("ies"):
        out.add(w[:-3] + "y")
    if len(w) > 3 and w.endswith("es"):
        out.add(w[:-2])
    if len(w) > 2 and w.endswith("s") and not w.endswith("ss"):
        out.add(w[:-1])
    for suf in ("ed", "ing", "er", "est"):
        if len(w) > len(suf) + 2 and w.endswith(suf):
            stem = w[:-len(suf)]
            out |= {stem, stem + "e"}
            if len(stem) > 2 and stem[-1] == stem[-2]:
                out.add(stem[:-1])
            if stem.endswith("i"):
                out.add(stem[:-1] + "y")
    if len(w) > 3 and w.endswith("d"):
        out.add(w[:-1])
    return out


_RULE_WORDS = []


def rule_words():
    """Every word in a term of the default rules ("prior", "utilize", "delve"). deslop's own
    rules name them as English words to cut or swap, so they are never names: a fix that swaps
    "Prior to" for "Before" has not dropped a name."""
    if not _RULE_WORDS:
        words_ = set()
        try:
            import json  # noqa: PLC0415
            data = json.loads((HERE.parent / "rules" / "default.json").read_text(encoding="utf-8"))
            for r in data.get("rules", []):
                for t in (r.get("terms") or {}):
                    words_.update(w.lower() for w in re.findall(r"[A-Za-z][A-Za-z'-]*", t))
        except (OSError, ValueError):
            pass
        _RULE_WORDS.append(frozenset(words_))
    return _RULE_WORDS[0]


def is_common(word):
    """A frequent English word, or an inflection of one."""
    common = C.common_words()
    return any(f in common for f in base_forms(word.lower()))


# What is left of an adverb once -ly comes off: an adjective ending ("silent", "careful",
# "surprising") or a frequent word ("quick", "happy"). "Ledgerly" leaves "ledger", which is
# neither, so it stays a name, as product names ending in -ly often are.
_ADJ_TAIL = re.compile(r"(?<=[a-z]{2})(?:ful|ous|ive|ent|ant|al|ic|ate|ible|able|less|ar|ing|ed|est|ish)$")


# Ordinary -ly words the stem test misses: stance adverbs on a rare stem, and verbs or nouns
# that only look like adverbs. Without them "Frankly, it slipped." would read as a name.
_ORDINARY_LY = frozenset({
    "frankly", "candidly", "bluntly", "merely", "barely", "strictly", "solely", "wholly", "duly",
    "supply", "apply", "reply", "rely", "imply", "comply", "multiply", "ally", "assembly", "anomaly",
    "monopoly", "rally", "tally", "fly", "holy", "ugly", "silly", "jolly", "belly", "bully"})


def _adverb(w):
    """w ends in -ly and reads as an adverb made from an ordinary word."""
    if w in _ORDINARY_LY:
        return True
    if not w.endswith("ly") or len(w) < 5:
        return False
    stem = w[:-2]
    forms = {stem, stem + "le", stem + "e"}
    if stem.endswith("i"):
        forms.add(stem[:-1] + "y")
    return any(_ADJ_TAIL.search(f) or is_common(f) for f in forms)


def plain_word(word, lowers=frozenset()):
    """A capitalised word that reads as an ordinary word, not a name, when it opens a sentence: a
    frequent English word or an inflection of one, one ending in -ing or -ed, an adverb made from
    an ordinary word ("Quickly", "Surprisingly"), or one the same text writes in lower case
    elsewhere ("Deploy it." next to "the deploy")."""
    w = strip_poss(word).lower()
    return (w in LEAD or w in WORD_NUMBERS or w in lowers or _NOT_NAME_TAIL.search(w) is not None
            or is_common(w) or w in rule_words() or _adverb(w))


LOWER_WORD = re.compile(r"(?<![A-Za-z])[a-z][a-z'’]+")


def lower_words(text):
    return {strip_poss(w) for w in LOWER_WORD.findall(text)}


def not_a_name(start_prefix, num_prefix, word, names=frozenset()):
    """A capitalised word that is no evidence of a name: it opens a sentence or bullet and is not
    a known name, or it is a number's unit or follows one."""
    if after_number(num_prefix, word):
        return True
    return at_start(start_prefix) and re.sub(r"['\u2019]s$", "", word).lower() not in names


_TITLE_LABEL = re.compile(r"(?i)^\s*(?:#{1,6}\s+|(?:title|subject|headline|heading)\s*:\s*)")
_TITLE_SMALL = LEAD | {"into", "onto", "over", "under", "about", "than", "vs", "how", "why", "what",
                       "who", "is", "are", "be", "up", "out", "off", "near", "via", "with", "without"}
_TITLE_WORD = re.compile(r"[A-Za-z][A-Za-z'’-]*")


def title_lines(text):
    """0-based numbers of the lines written in Title Case, where every word is capitalised for
    its place and none is evidence of a name: a heading, a "Title:" or "Subject:" line, or the
    text's first line when it has no sentence stop at its end. Title Case means every word of 4
    letters or more, small words aside, starts with a capital, and there are 2 or more of them.
    A first line with no label needs no comma either: "Maren Holt, Priya Shah" is a list."""
    out = set()
    lines = text.split("\n")
    first = next((i for i, ln in enumerate(lines) if ln.strip()), None)
    for i, line in enumerate(lines):
        lab = _TITLE_LABEL.match(line)
        if not lab and i != first:
            continue
        body = line[lab.end():] if lab else line
        # A first line with a comma or a stop is a list or a sentence ("Maren Holt, Priya Shah").
        if not lab and (re.search(r"[.!?:;]\s*$", body) or "," in body):
            continue
        big = [w for w in _TITLE_WORD.findall(body) if len(w) >= 4 and w.lower() not in _TITLE_SMALL]
        if len(big) >= 2 and all(w[0].isupper() for w in big):
            out.add(i)
    return out


def _blank_lines(text, nos):
    """text with the given lines blanked to spaces, so every offset stays where it was."""
    if not nos:
        return text
    lines = text.split("\n")
    return "\n".join(" " * len(ln) if i in nos else ln for i, ln in enumerate(lines))


def _strong_name(w):
    """A word whose shape is a name wherever it stands: a capital or a digit after its first
    letter ("GitHub", "Py3")."""
    return any(c.isupper() or c.isdigit() for c in w[1:])


def known_names(extra=()):
    return {n.strip().lower() for n in extra if str(n).strip()}


# --------------------------------------------------------------------------- verify: facts may not leave

FACTS = [
    ("id", TICKET),
    # ISO dates, and a month with its day ("March 3", "3 March", "Mar 3rd, 2026"): the month is
    # part of the date, never a name of its own. Capitalised months only, so "may 3" stays words.
    ("date", re.compile(r"\b[0-9]{4}-[0-9]{2}(?:-[0-9]{2})?\b"
                        r"|\b(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|June?|July?|Aug(?:ust)?"
                        r"|Sept?(?:ember)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)\.?[ \t]+[0-9]{1,2}(?:st|nd|rd|th)?"
                        r"(?:,?[ \t]+[0-9]{4})?\b"
                        r"|\b[0-9]{1,2}(?:st|nd|rd|th)?[ \t]+(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May"
                        r"|June?|July?|Aug(?:ust)?|Sept?(?:ember)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)"
                        r"(?:,?[ \t]+[0-9]{4})?\b")),
    # Every pattern here is anchored and bounded, so a 200 KB token cannot make it quadratic.
    ("pct", re.compile(r"(?<![\w.,])[0-9][0-9,]{0,30}(?:\.[0-9]{1,12})?[ \t]?%")),
    ("url", re.compile(r"(?<![\w/])https?://[^\s\)\"'<>]{1,2048}")),
    ("path", re.compile(r"(?<![\w./-])(?:\.{0,2}/)?(?:[\w.-]{1,255}/){1,32}[\w.-]{1,255}\.[A-Za-z0-9]{1,5}\b")),
    # Must hold a non-space, or the gap between two code spans in a table reads as an identifier.
    ("code", re.compile(r"`[ \t]*[^\s`][^`\n]*`")),
    ("version", VERSION),
    # Every number, with its currency and unit: "3 EU regions" is a fact as much as "12,400
    # rows", and "$5" is not "5 cents". A number glued after a letter ("v2") is a version or part
    # of a name or id. Ordered-list markers are blanked before this runs.
    ("number", VNUMBER),
    # Words join on spaces or tabs only: a name ending one line and another starting a later one
    # must not make one fake name.
    ("name", re.compile(r"\b(?:[A-Z][a-zA-Z0-9]+(?:[ \t]+[A-Z][a-zA-Z0-9]+)+)\b")),
    ("quote", re.compile('"[^"\\n]{2,}"|\u201c[^\u201d\\n]{2,}\u201d')),
]
NAME_RX = dict(FACTS)["name"]
BLOCKQUOTE = re.compile(r"(?m)^[ \t]*>.*$")
QUOTED = re.compile('"[^"\\n]*"|\u201c[^\u201d\\n]*\u201d')
# Punctuation the fix pass is supposed to rewrite, folded on both sides before comparing, so the
# verifier does not read the linter's own sanctioned edit as a deletion.
_FOLD = [
    (re.compile(r"\s*(?:\u2014|&mdash;|&#8212;)\s*"), ", "),
    (re.compile("[\u201c\u201d]"), '"'),
    (re.compile("[\u2018\u2019]"), "'"),
]


def words(t):
    return len(WORD.findall(t))


def prose_words(t):
    """Words outside > lines and double-quoted spans: the part a pass is allowed to cut."""
    return words(QUOTED.sub(" ", BLOCKQUOTE.sub(" ", t)))


ACRONYM = re.compile(r"\b[A-Z][A-Z0-9]{1,7}s?\b")
CAPWORD = re.compile(r"\b[A-Z][a-z][A-Za-z0-9]*\b")


def name_set(text, known=frozenset(), cut=frozenset()):
    """Multi-word capitalised names, minus a first word capitalised for its position; then single
    names: an acronym ("EU", "SSO"), a capitalised word inside a sentence ("by Friday", "in
    Berlin"), or one at a sentence start that is a known name or no ordinary word ("Acme
    approved it", "Dana signed off"). The same rule decides what extract() reads as a name, so a
    word that counts when it is added also counts when it is cut.

    cut: offsets of words the linter tells you to cut ("Furthermore,", "Studies show"); a word
    starting at one of them is never a name here. verify passes it for the before text only.

    A Title Case line (title_lines) capitalises every word, so a word there is a name only with
    evidence: a known name, a name shape ("GitHub"), an acronym, or the same word read as a name
    somewhere outside the titles. "Delving into Observability at Scale" names nothing. This is
    the cut side only: extract() still asks a source for a title word a rewrite brings in."""
    titles = title_lines(text)
    out = _name_set(_blank_lines(text, titles), known, cut)
    if not titles:
        return out
    seen = {w.lower() for n in out for w in n.split()}
    lines = text.split("\n")
    base = 0
    for i, line in enumerate(lines):
        if i in titles:
            for m in ACRONYM.finditer(line):
                if base + m.start() not in cut and m.group(0) not in NOT_NAME and m.group(0).lower() not in CUR_WORD:
                    out.add(m.group(0))
            for m in CAPWORD.finditer(line):
                w = strip_poss(m.group(0))
                if base + m.start() in cut or w in NOT_NAME:
                    continue
                if w.lower() in known or w.lower() in seen or _strong_name(w):
                    out.add(w)
        base += len(line) + 1
    return out


# "Don't", "Won't": the part before n't is a verb, not a name.
_CONTRACTION = re.compile(r"['’]t\b")


def _name_set(text, known=frozenset(), cut=frozenset()):
    out = set()
    lowers = lower_words(text)
    for m in NAME_RX.finditer(text):
        ls = text.rfind("\n", 0, m.start()) + 1
        a = max(ls, m.start() - PREFIX_WINDOW)
        prefix = ("x" if a > ls else "") + text[a:m.start()]
        run = m.group(0).strip()
        first = run.split()[0]
        if after_number(prefix, first) or (
                at_start(prefix) and strip_poss(first).lower() not in known and plain_word(first, lowers)):
            run = re.sub(r"^\S+\s+", "", run, count=1)
        if cut:
            keep = {w.group(0) for w in WORD.finditer(m.group(0)) if m.start() + w.start() not in cut}
            run = " ".join(w for w in run.split() if w in keep)
        if len(run.split()) >= 2:
            out.add(run)
    for m in ACRONYM.finditer(text):
        if m.start() in cut:
            continue
        # A currency code ("USD 5") belongs to its number, which keeps the currency.
        if m.group(0) not in NOT_NAME and m.group(0).lower() not in CUR_WORD:
            out.add(m.group(0))
    common = C.common_words()
    for m in CAPWORD.finditer(text):
        w = m.group(0)
        if w in NOT_NAME or m.start() in cut or _CONTRACTION.match(text, m.end()):
            continue
        ls = text.rfind("\n", 0, m.start()) + 1
        a = max(ls, m.start() - PREFIX_WINDOW)
        prefix = ("x" if a > ls else "") + text[a:m.start()]
        if after_number(prefix, w):
            continue
        if at_start(prefix):
            if strip_poss(w).lower() in known or not plain_word(w, lowers):
                out.add(strip_poss(w))
        elif w.lower() not in common:
            out.add(w)
    return out


def _norm(t):
    """Whitespace collapsed and punctuation folded, for comparison only. More permissive about
    form, never about content: a deleted digit does not come back by folding a dash."""
    t = re.sub(r"\s+", " ", t)
    for rx, repl in _FOLD:
        t = rx.sub(repl, t)
    return re.sub(r"\s+", " ", t)


LIST_MARKS = re.compile(r"(?m)^([ \t]*)(\d+[.)])(?=[ \t])")


def fact_set(text, known=frozenset(), cut=frozenset()):
    """{kind: {value, ...}}, each pattern read against the original text. Overlap is harmless:
    an id counted as both an id and a name just means both must survive."""
    out = {}
    text = LIST_MARKS.sub(lambda m: m.group(1) + " " * len(m.group(2)), text)
    for kind, rx in FACTS:
        if kind == "name":
            found = name_set(text, known, cut)
        elif kind in ("url", "path"):
            # A sentence-final stop or comma is not part of the link.
            found = {m.group(0).strip().rstrip(".,;:!?") for m in rx.finditer(text)}
        elif kind == "number":
            found = {_num_shown(m) for m in rx.finditer(text)}
            found |= {m.group(0) for m in WORD_NUM.finditer(text)}
        else:
            found = {m.group(0).strip() for m in rx.finditer(text)}
        if found:
            out[kind] = found
    return out


def _num_shown(m):
    """A VNUMBER match as verify reports it: the number with its currency and unit, no plain noun."""
    end = m.end("core")
    for g in ("pct", "suf", "mag"):
        if m.group(g):
            end = m.end(g)
    noun = (m.group("noun") or "").lower()
    if noun and not m.group("suf") and (noun in UNIT_CANON or noun in CUR_WORD):
        end = m.end("noun")
    return m.string[m.start():end].strip()


_WORDS = re.compile(r"[A-Za-z]+")


def _near_unit(text, start, words=4):
    """A unit word among the first few words after a number: "3 business days" still counts its
    days, so dropping "2 weeks" is not hidden by a "2 engineers" left elsewhere. Only words in
    the number's own sentence count: "2 engineers. 3 weeks" gives the 2 no unit."""
    window = text[start:start + 60]
    stop = _SENT_END.search(window)
    for w in _WORDS.findall(window[:stop.start()] if stop else window)[:words]:
        u = UNIT_CANON.get(w.lower())
        if u:
            return u
    return None


# --------------------------------------------------------------------------- numbers with their nouns
#
# A count is a number and what it counts: "40 teams" is not kept by the "40" in "40 seats" or
# "$40". Each number carries its head (the word right after it, when that word names something),
# and the words around it in its sentence. Two numbers of one value are the same fact when the
# head of either is among the words around the other: "40 teams" and "40 engineering teams",
# "4,212 rows" and "rows moved: 4,212", "3 business days" and "3 days". A bare number ("costs
# 40.") is kept only by a bare one or one whose head was around it.

_SENT_END = re.compile(r"[.!?;|\n](?:\s|$)|\n")
NEAR_BEFORE, NEAR_AFTER = 3, 4


class Num:
    """One number as the fact check reads it: value, currency, unit, percent sign, head (the stem
    of what it counts, or None) and near (stems of the words around it in its sentence)."""
    __slots__ = ("val", "cur", "unit", "pct", "head", "near")

    def __init__(self, val, cur, unit, pct, head, near):
        self.val, self.cur, self.unit, self.pct = val, cur, unit, pct
        self.head, self.near = head, near


def _context(text, start, end):
    """Stems of the words around a number in its sentence: a few before it, a few after it."""
    left = text[max(0, start - 60):start]
    cut = None
    for cut in _SENT_END.finditer(left):
        pass
    if cut:
        left = left[cut.end():]
    right = text[end:end + 80]
    stop = _SENT_END.search(right)
    if stop:
        right = right[:stop.start()]
    words_ = _WORDS.findall(left)[-NEAR_BEFORE:] + _WORDS.findall(right)[:NEAR_AFTER]
    return frozenset(_stem(w) for w in words_ if len(w) > 1 or w.isupper())


def _head(word):
    """The stem of the word after a number when it may name what the number counts, else None."""
    if not word or not word[:1].isalpha():
        return None
    lw = word.lower()
    if lw in NOT_UNIT or lw in CUR_WORD or lw in NEG_SKIP or lw in NOT_COUNTED:
        return None
    return _stem(word)


# Words after a number that say nothing about what it counts: "3 more", "40 or so", "2 ago".
NOT_COUNTED = {"so", "too", "each", "apiece", "total", "later", "ago", "earlier", "now", "again",
               "plus", "minus", "over", "under", "about", "only", "just"}


def _num_end(m):
    end = m.end("core")
    for g in ("pct", "suf", "mag"):
        if m.group(g):
            end = m.end(g)
    return end


def number_occurrences(text, near_units=False):
    """[(shown, bare_shown, Num)] for every number in text, digits and words alike. shown is the
    number with its head ("40 teams", "Three customers"); bare_shown is the number alone ("40",
    "Three"), so --allow-drop "40" still waives "40 teams". near_units: a unit word among the
    next few words counts as the number's unit, as the after side reads it ("3 business days")."""
    out = []
    for m in VNUMBER.finditer(text):
        bare = _num_shown(m)
        unit = strong_unit(m)
        suf = m.group("suf")
        glued = suf and suf not in SCALE_SUF and suf.lower() not in ORDINAL
        head = unit if glued else _head(m.group("noun"))
        shown = m.string[m.start():m.end("noun")].strip() if head and not glued else bare
        if near_units and not unit:
            unit = _near_unit(text, m.start())
        out.append((shown, bare, Num(_vvalue(m), cur_of(m), unit, bool(m.group("pct")), head,
                                     _context(text, m.start(), _num_end(m)))))
    for m in WORD_NUM.finditer(text):
        nxt = re.match(r"[ \t]+([A-Za-z][\w-]*)", text[m.end():m.end() + 40])
        word = nxt.group(1) if nxt else None
        unit = UNIT_CANON.get(word.lower()) if word else None
        if near_units and not unit:
            unit = _near_unit(text, m.start())
        head = _head(word)
        cur = CUR_WORD.get(word.lower(), "") if word else ""
        bare = m.group(0)
        shown = f"{bare} {word}" if head else bare
        out.append((shown, bare, Num(str(WORD_NUMBERS[m.group(1).lower()]), cur, unit, False, head,
                                     _context(text, m.start(), m.end()))))
    return out


def _in(stem, near):
    return stem is not None and any(_same_unit(stem, n) for n in near)


def _num_match(b, a):
    """Is the after number a the same fact as the before number b? The same value, currency and
    percent sign; the same unit when b has one; else the same thing counted: the head of either
    is among the words around the other, or neither has a head."""
    if a.cur != b.cur or a.pct != b.pct:
        return False
    if b.unit:
        return a.unit == b.unit
    if b.head is None and a.head is None:
        return True
    return _in(b.head, a.near) or _in(a.head, b.near)


NAME_TOKENS = re.compile(r"[A-Za-z0-9]+(?: [A-Za-z0-9]+)*")


class AfterIndex:
    """The after text read once, so each fact is a set lookup. Searching the whole text once per
    fact was quadratic on a long table of numbers."""

    def __init__(self, after_n, longest_name=1):
        self.text = after_n
        self.nums = {}
        for _shown, _bare, num in number_occurrences(after_n, near_units=True):
            self.nums.setdefault(num.val, []).append(num)
        self.names, self.lower_names = set(), set()
        n = max(1, min(longest_name, 12))
        for run in NAME_TOKENS.finditer(after_n):
            toks = run.group(0).split(" ")
            for i in range(len(toks)):
                for j in range(i + 1, min(len(toks), i + n) + 1):
                    self.names.add(" ".join(toks[i:j]))
            self.lower_names.update(t.lower() for t in toks)
        self.tokens = {}
        for kind in ("id", "date", "version"):
            rx = dict(FACTS)[kind]
            self.tokens[kind] = {x.group(0).strip().lower() for x in rx.finditer(after_n)}

    def number_kept(self, num):
        """Does a number of the after text keep this before number? See _num_match."""
        return any(_num_match(num, a) for a in self.nums.get(num.val, ()))

    def present(self, kind, value):
        """Is this fact in the after text? A number (a Num) or a name must stand as its own
        token: "3" inside "2030" or "EU" inside "EUR" is not the same fact. A number needs the
        same currency ("$5" is not "5 cents"), the same unit ("16GB" is not "16MB"; "3 days" may
        become "3 business days") and the same thing counted ("40 teams" is not "40 seats"). A
        one-word name may change case: "Ship it" can become "we ship"."""
        if kind == "number":
            return self.number_kept(value)
        v = _norm(value)
        if kind == "name":
            if v in self.names:
                return True
            return " " not in v and not v.isupper() and v.lower() in self.lower_names
        if kind in self.tokens:
            if v.lower() in self.tokens[kind]:
                return True
            if kind != "date":          # "2026-03" still stands inside "2026-03-01"
                return False
        return v in self.text


# --------------------------------------------------------------------------- negation

NEGATORS = {"not", "no", "never", "unable", "nor", "neither", "cannot", "dont", "doesnt",
            "didnt", "isnt", "arent", "wasnt", "werent", "wont", "cant", "couldnt", "shouldnt",
            "wouldnt", "hasnt", "havent", "hadnt", "aint"}
# Words between a negator and the word it negates: "does not yet support", "is no longer".
NEG_SKIP = {"be", "been", "being", "is", "are", "was", "were", "am", "do", "does", "did", "have", "has",
            "had", "will", "would", "can", "could", "should", "may", "might", "must", "yet", "ever",
            "really", "always", "currently", "still", "also", "even", "the", "a", "an", "any", "to",
            "longer", "more", "fully", "officially", "actually", "get", "got"}
# "not only", "not just", "not all": a hedge or a contrast, not a flip of one fact.
NEG_CANCEL = {"only", "just", "merely", "necessarily", "quite", "exactly", "sure", "much", "as", "all",
              "every", "always", "one", "matter", "that", "too", "so", "least", "bad", "until"}
_NEG_WORD = re.compile(r"[A-Za-z][A-Za-z'’-]*")
_CLAUSE = re.compile(r"[.,;:!?()\[\]\n]|\s(?:but|and|or|while|whereas|although)\s")


def _stem(w):
    w = re.sub(r"['’]s$", "", w.lower())
    for suf in ("ing", "ed", "s"):
        if w.endswith(suf) and len(w) - len(suf) >= 3 and not w.endswith("ss"):
            w = w[:-len(suf)]
            break
    return w[:-1] if w.endswith("e") and len(w) > 3 else w


# Words that negate the thing named after them: "lacks SSO support" says what "does not support
# SSO" says. They negate the head of the run of content words after them ("support"), not each.
PRIVATIVE = {"lack", "lacks", "lacked", "lacking", "missing", "without", "absent", "minus"}
# "fails to sync", "failed to start": a negation when "to" follows.
FAIL_TO = {"fail", "fails", "failed", "failing"}
_UN_TAIL = re.compile(r"(?:ed|able|ible)$")


def _prefix_negated(lw):
    """The word an un- or non- form negates ("unsupported" -> "supported", "non-blocking" ->
    "blocking"), or None. un- only before a participle or an -able word of 5 letters or more,
    so "under", "unit" and "united" stay words."""
    if lw.startswith("non-") and len(lw) > 6:
        return lw[4:]
    if lw.startswith("un") and len(lw) >= 7 and _UN_TAIL.search(lw) and lw[2] not in "-'":
        return lw[2:]
    return None


# "Nothing on your end caused the charge", "nobody uses it", "none of the jobs failed", "no one
# replied": the negation sits on the subject, so the word it negates is the verb, which may come
# after a phrase ("on your end"). Rather than guess the verb, the rest of the clause is one negated
# claim: it matches a negation on any of its words in the other text ("was not caused by anything
# on your end"), and it is a flip only when the other text states its words with no negation.
SUBJECT_NEG = {"nothing", "nobody", "none", "noone"}


def _is_negator(w):
    w = w.lower().replace("’", "'")
    return w in NEGATORS or w.endswith("n't")


def polarity(text):
    """[(line_no, stem, word, negated)] for each content word; see _scan."""
    return _scan(text)[0]


def subject_negations(text):
    """[(line_no, key, phrase, {stem})]: each clause a subject negator ("nothing", "nobody",
    "none", "no one") opens, with the stems of the words after it; see _scan."""
    return _scan(text)[1]


def _scan(text):
    """(polarity, subject negations). Polarity: [(line_no, stem, word, negated)] for each content
    word. A negator ("not", "never", "fails to") negates the first content word after it in the
    same clause, within three words. A privative word ("lacks", "without", "missing") negates the
    last word of the run of content words after it: "lacks SSO support" negates "support", as
    "does not support SSO" does. An un- or non- form negates its own stem: "unsupported" is "not
    supported". A subject negator
    ("nothing", "nobody", "none", "no one") takes the rest of its clause out of the polarity list
    and into the subject negations, as one negated claim."""
    out, subj = [], []
    stop = LEAD | NOT_UNIT
    for no, line in enumerate(text.splitlines(), 1):
        for clause in _CLAUSE.split(line):
            toks = [m.group(0) for m in _NEG_WORD.finditer(clause)]
            pending, i = 0, 0
            while i < len(toks):
                w = toks[i]
                lw = w.lower()
                i += 1
                two = lw == "no" and i < len(toks) and toks[i].lower() == "one"
                if lw in SUBJECT_NEG or two:
                    rest = toks[i + 1:] if two else toks[i:]
                    stems = {_stem(x) for x in rest
                             if len(x) >= 3 and x.lower() not in stop and x.lower() not in NEG_SKIP
                             and not _is_negator(x)}
                    if stems:
                        word = "no one" if two else lw
                        subj.append((no, word, " ".join([word] + rest), stems))
                    break
                if _is_negator(w) or (lw in FAIL_TO and i < len(toks) and toks[i].lower() == "to"):
                    pending = 3
                    continue
                if lw in PRIVATIVE:
                    run = []
                    while i < len(toks) and toks[i].lower() in ("a", "an", "the", "any"):
                        i += 1
                    while i < len(toks) and len(run) < 4:
                        nw = toks[i].lower()
                        if nw in stop or nw in NEG_SKIP or nw in NEG_CANCEL or _is_negator(nw) or len(nw) < 3:
                            break
                        run.append(toks[i])
                        i += 1
                    for k, rw in enumerate(run):
                        out.append((no, _stem(rw), rw, k == len(run) - 1))
                    pending = 0
                    continue
                base = _prefix_negated(lw)
                if base:
                    out.append((no, _stem(base), w, not pending))
                    pending = 0
                    continue
                if pending:
                    if lw in NEG_CANCEL:
                        pending = 0
                        continue
                    if lw in NEG_SKIP or lw in stop:
                        pending -= 1
                        continue
                    out.append((no, _stem(w), w, True))
                    pending = 0
                    continue
                if len(lw) >= 3 and lw not in stop and lw not in NEG_SKIP:
                    out.append((no, _stem(w), w, False))
    return out, subj


def _polarity_counts(text, words=None, scanned=None):
    """{stem: [negated, stated]}; words, when given, gets each stem's first spelling."""
    counts = {}
    for _no, stem, w, neg in (scanned if scanned is not None else polarity(text)):
        c = counts.setdefault(stem, [0, 0])
        c[0 if neg else 1] += 1
        if words is not None and stem not in words:
            words[stem] = w.lower()
    return counts


def negation_flips(before, after, kinds=False):
    """[(stem, "not support -> support (...)"), ...]: a word negated in BEFORE that AFTER states
    instead, or the other way round. A word cut altogether is not a flip; the other facts catch
    that. kinds: each tuple also says "dropped" or "added"."""
    words = {}
    (scan_b, sb), (scan_a, sa) = _scan(before), _scan(after)
    b, a = _polarity_counts(before, words, scan_b), _polarity_counts(after, None, scan_a)
    out = []
    for stem, (nb, pb) in b.items():
        na, pa = a.get(stem, [0, 0])
        if nb > na and pa > pb:
            out.append((stem, f"not {words[stem]} -> {words[stem]} (the negation was dropped)", "dropped"))
        elif pb > pa and na > nb:
            out.append((stem, f"{words[stem]} -> not {words[stem]} (a negation was added)", "added"))
    # A subject negation is kept when the other text negates any word of its clause, and flipped
    # when the other text states one of its words more often, with none of them negated.
    neg_b, neg_a = _negated_stems(b, sb), _negated_stems(a, sa)
    for subjs, other_neg, this, that, kind in ((sb, neg_a, b, a, "dropped"), (sa, neg_b, a, b, "added")):
        for _no, word, phrase, stems in subjs:
            if stems & other_neg:
                continue
            if any(that.get(s, (0, 0))[1] > this.get(s, (0, 0))[1] for s in stems):
                msg = (f"{phrase} -> the negation \"{word}\" was dropped" if kind == "dropped"
                       else f"{phrase} (a negation was added)")
                out.append((_subject_key(word), msg, kind))
    return out if kinds else [(s, m) for s, m, _k in out]


def _subject_key(word):
    """The stem an --allow-drop token must match to waive a subject negation: "nothing" or
    "no one"."""
    return word if " " in word else _stem(word)


def _negated_stems(counts, subjs):
    """Every stem negated anywhere: by a negator, a privative or a subject negation."""
    return {s for s, (n, _p) in counts.items() if n} | {s for *_x, stems in subjs for s in stems}


def negation_waived(stem, allow):
    """The --allow-drop token that waives a negation on this stem: the word in any form
    ("support", "supported", "not support"), or the whole report line."""
    for tok in allow:
        t = re.sub(r"^not\s+", "", tok.strip().lower())
        if t == stem or (t and " " not in t and _stem(t) == stem):
            return tok
    return None


def _inside(small, big):
    """small stands as its own token inside big: "123" in "ABC-123", not "12" in "123"."""
    return small != big and re.search(r"(?<![A-Za-z0-9])" + re.escape(small) + r"(?![A-Za-z0-9])", big) is not None


def _inner_tokens(bigs, longest=64):
    """Every token-bounded piece of each string in bigs, up to longest characters: "123" and
    "ABC" from "ABC-123". One pass instead of one regex per lost fact per bigger fact."""
    import bisect  # noqa: PLC0415
    out = set()
    for b in bigs:
        n = len(b)
        starts = [i for i in range(n) if b[i].isalnum() and (i == 0 or not b[i - 1].isalnum())]
        ends = [i for i in range(1, n + 1) if b[i - 1].isalnum() and (i == n or not b[i].isalnum())]
        for st in starts:
            k = bisect.bisect_right(ends, st)
            while k < len(ends) and ends[k] - st <= longest:
                if not (st == 0 and ends[k] == n):
                    out.add(b[st:ends[k]])
                k += 1
    return out


def _allowed(value, allow):
    """The --allow-drop token that covers this lost fact: the fact itself, or a bigger fact it sits
    inside (dropping "ABC-123" also drops its "123")."""
    v = _norm(value).strip("`").strip()
    for tok in allow:
        t = _norm(tok).strip("`").strip()
        if v == t or _inside(v, t):
            return tok
    return None


def verify(before, after, floor=0.0, allow_drop=(), grew="", known=frozenset()):
    """(ok, rc, report lines). rc 0 passed, 1 a fact was lost, 2 it did not shrink enough.
    allow_drop: facts cut on purpose, listed, never silent. grew: the reason the text was allowed
    to grow (an ask to add content); the floor does not apply, the fact check does."""
    lines, dropped, used = [], [], set()
    wb, wa = words(before), words(after)
    tcut = (wb - wa) / wb * 100 if wb else 0.0
    pb, pa = prose_words(before), prose_words(after)
    lines.append(f"words {wb} -> {wa}, cut {tcut:.1f}% (all text)")
    if pb:
        cut = (pb - pa) / pb * 100
        lines.append(f"prose words {pb} -> {pa}, cut {cut:.1f}% (outside > lines and quotes; "
                     + (f"floor {floor:g}% applies here)" if floor > 0 else "no cut floor set)"))
    else:
        cut = tcut
    # A capitalised word the linter tells you to cut ("Furthermore,", "Studies show") is not a
    # name, so cutting it as advised is not a lost fact.
    import deslop_lint as L  # noqa: PLC0415
    fb = fact_set(before, known, L.cut_word_starts(before))
    # Numbers are read with what they count, one fact per number and noun: "40 teams" and
    # "40 seats" are two facts, and one does not keep the other.
    nums = {}
    for shown, bare, num in number_occurrences(LIST_MARKS.sub(lambda m: m.group(1) + " " * len(m.group(2)),
                                                              before)):
        if shown in nums:
            nums[shown][1].near = nums[shown][1].near | num.near
        else:
            nums[shown] = (bare, num)
    fb.pop("number", None)
    if nums:
        fb["number"] = set(nums)
    longest = max((len(n.split()) for n in fb.get("name", ())), default=1)
    idx = AfterIndex(_norm(after), longest)
    lost_total = 0
    found = negation_flips(before, after, kinds=True)
    flips = {msg: stem for stem, msg, _k in found}
    added_neg = {msg for _s, msg, k in found if k == "added"}
    if flips:
        fb["negation"] = set(flips)
    lost_by = {kind: sorted(fb[kind]) if kind == "negation" else
               sorted(v for v in fb[kind] if not idx.present(kind, nums[v][1] if kind == "number" else v))
               for kind in fb}
    # A number or name inside a lost id, date, link or quote ("123" in "ABC-123") is the same loss,
    # reported once, under the bigger fact.
    inner = _inner_tokens([v for k, vs in lost_by.items()
                           if k not in ("number", "name") and not k.startswith("negation") for v in vs])
    for kind in ("number", "name"):
        if kind in lost_by:
            lost_by[kind] = [v for v in lost_by[kind] if v not in inner
                             and not (kind == "number" and nums[v][0] in inner)]
    # A negation the rewrite added is no deletion: it is reported as ADDED, the rest as LOST.
    if "negation" in lost_by:
        neg = lost_by.pop("negation")
        lost_by["negation"] = [v for v in neg if v not in added_neg]
        lost_by["negation+"] = [v for v in neg if v in added_neg]
    lost_names, added_total = [], 0
    for kind in sorted(lost_by):
        lost = lost_by[kind]
        kept = []
        for v in lost:
            tok = negation_waived(flips[v], allow_drop) if kind.startswith("negation") else None
            tok = tok or _allowed(v, allow_drop)
            if tok is None and kind == "number":
                tok = _allowed(nums[v][0], allow_drop)
            if tok is None:
                kept.append(v)
            else:
                used.add(tok)
                dropped.append((kind.rstrip("+"), v))
        if kept:
            if kind == "negation+":
                added_total += len(kept)
                lines.append(f"ADDED negation ({len(kept)}):")
            else:
                lost_total += len(kept)
                lines.append(f"LOST {kind} ({len(kept)}):")
            if kind == "name":
                lost_names = kept
            lines += [f"    {v}" for v in kept[:12]]
            if len(kept) > 12:
                lines.append(f"    ... {len(kept) - 12} more")
    if dropped:
        lines.append(f"DROPPED ON PURPOSE (--allow-drop, {len(dropped)}):")
        lines += [f"    {k}: {v}" for k, v in dropped]
    for tok in allow_drop:
        if tok not in used:
            lines.append(f"note: --allow-drop {tok!r} matched no lost fact, so it did nothing")
    kept_note = (f"every other fact still present, {len(dropped)} dropped on purpose"
                 if dropped else "every fact still present")
    if lost_total or added_total:
        if lost_total:
            lines.append("REJECTED: the cut deleted a fact. Restore it and cut elsewhere.")
        else:
            lines.append("REJECTED: the cut changed a fact: it added a negation. Take it out, or "
                         "if the change is wanted, rerun with --allow-drop WORD and say so.")
        if lost_names:
            # A flag for "Oakline Partners" also waives "Oakline" and "Partners", so only the
            # longest name of an overlapping set gets one.
            outer = [v for v in lost_names if not any(_inside(v, o) for o in lost_names)]
            lines.append("If a LOST name is no fact (slop the linter flagged, or an ordinary word "
                         "capitalised for its place), do not put it back: rerun with "
                         + " ".join(f'--allow-drop "{v}"' for v in outer[:3]) + ", one flag per name, and "
                         "tell the reader what you dropped.")
        return False, 1, lines
    if grew:
        lines.append(f"PASSED: grew on request ({grew}), so no floor; {kept_note}.")
        return True, 0, lines
    if floor > 0 and cut < floor:
        lines.append(f"REJECTED: only {cut:.1f}% came out, floor is {floor:g}%. If another pass can "
                     f"still cut {floor:g}% without losing a fact, it was not tightened. For a "
                     f"targeted edit (a swap or fix the user asked for), rerun with --floor 0, or "
                     f"set \"floor\": 0 in config.json; never cut text the user did not ask to "
                     f"cut just to clear the floor.")
        return False, 2, lines
    lines.append(f"PASSED: {cut:.1f}% out, {kept_note}.")
    return True, 0, lines


# --------------------------------------------------------------------------- added: no fact may arrive

def fold(t):
    t = t.replace("\u2019", "'").replace("\u2018", "'").replace("\u201c", '"').replace("\u201d", '"')
    t = re.sub("[\u2013\u2014]", "-", t)
    t = re.sub(r"[*_`]", "", t)
    return re.sub(r"\s+", " ", t).strip().lower()


def num_value(s):
    try:
        d = Decimal(s.replace(",", ""))
    except InvalidOperation:
        return None
    return format(d.normalize(), "f")


def scaled(val, mag):
    if not mag or mag not in SCALE:
        return None
    return format((Decimal(val) * SCALE[mag]).normalize(), "f")


def strip_poss(name):
    return re.sub(r"['\u2019]s$", "", name)


def _year(y):
    if not y:
        return None
    y = int(y)
    return y + 2000 if y < 100 else y


def date_hits(line):
    """(start, end, raw, [candidate (y, m, d)]). Slash dates are ambiguous, so they carry both
    orders; any candidate matching a source date counts."""
    out = []
    for m in D_ISO.finditer(line):
        y, mo, d = int(m.group(1)), int(m.group(2)), m.group(3)
        if 1 <= mo <= 12 and 1900 < y < 2100:
            out.append((m.start(), m.end(), m.group(0), [(y, mo, int(d) if d else None)]))
    for m in D_SLASH.finditer(line):
        a, b, y = int(m.group(1)), int(m.group(2)), _year(m.group(3))
        cands = [c for c in [(y, a, b), (y, b, a)] if 1 <= c[1] <= 12 and 1 <= c[2] <= 31]
        if cands:
            out.append((m.start(), m.end(), m.group(0), cands))
    for m in D_MON_DAY.finditer(line):
        mo = MONTHS[m.group(1).rstrip(".").lower()]
        out.append((m.start(), m.end(), m.group(0), [(_year(m.group(3)), mo, int(m.group(2)))]))
    for m in D_DAY_MON.finditer(line):
        mo = MONTHS[m.group(2).rstrip(".").lower()]
        out.append((m.start(), m.end(), m.group(0), [(_year(m.group(3)), mo, int(m.group(1)))]))
    for m in D_MON_YEAR.finditer(line):
        mo = MONTHS[m.group(1).rstrip(".").lower()]
        out.append((m.start(), m.end(), m.group(0), [(int(m.group(2)), mo, None)]))
    out.sort(key=lambda h: (h[0], -(h[1] - h[0])))
    kept, end = [], -1
    for h in out:
        if h[0] >= end:
            kept.append(h)
            end = h[1]
    return kept


def date_ok(cands, src_dates):
    for (y, m, d) in cands:
        for (Y, M, D) in src_dates:
            if m != M or (d is not None and d != D) or (y is not None and Y is not None and y != Y):
                continue
            return True
    return False


class Sources:
    def __init__(self, texts):
        raw = "\n".join(texts)
        self.hay = fold(raw)
        self.numbers = set()
        self.units = {}       # value -> {unit}: "4 minutes" gives 4 -> {"min"}
        self.unit_values = {}  # unit -> {value}
        self.currencies = {}  # value -> {currency or ""}: "$5" gives 5 -> {"usd"}
        self._same_cache = {}
        self._text_cache = {}
        for m in NUMBER.finditer(raw):
            vals = num_keys(m)
            if vals is None:
                continue
            self.numbers |= vals
            cur = cur_of(m)
            for x in vals:
                self.currencies.setdefault(x, set()).add(cur)
            u = unit_of(m)
            if u:
                for x in vals:
                    self.units.setdefault(x, set()).add(u)
                    self.unit_values.setdefault(u, set()).add(x)
        scanned, self.subject_neg = _scan(raw)
        self.polarity = _polarity_counts(raw, None, scanned)
        self.negated = _negated_stems(self.polarity, self.subject_neg)
        for m in re.finditer(r"\d+(?:\.\d+)?", raw):
            v = num_value(m.group(0))
            if v is not None:
                self.numbers.add(v)
        for m in WORD_NUM.finditer(raw):
            self.numbers.add(str(WORD_NUMBERS[m.group(1).lower()]))
        self.dates = set()
        for ln in raw.splitlines():
            for h in date_hits(ln):
                self.dates.update(h[3])

    def has_text(self, s):
        s = fold(s).strip(" .,;:")
        if not s:
            return True
        hit = self._text_cache.get(s)
        if hit is None:
            hit = re.search(r"(?<![a-z0-9])" + re.escape(s) + r"(?![a-z0-9])", self.hay) is not None
            self._text_cache[s] = hit
        return hit

    def currency_ok(self, keys, cur):
        """A number with a currency is backed only by the same number in the same currency: "$5"
        and "5 cents" are two prices."""
        if not cur:
            return True
        return any(cur in self.currencies.get(k, ()) for k in keys)

    def _values_with(self, unit):
        """Every source value paired with this unit or one of its spellings. Cached: a long
        table asks for the same unit thousands of times."""
        got = self._same_cache.get(unit)
        if got is None:
            got = set()
            for u, v in self.unit_values.items():
                if _same_unit(unit, u):
                    got |= v
            self._same_cache[unit] = got
        return got

    def unit_ok(self, keys, unit):
        """A number with this unit is backed by the sources: the sources pair the number with
        the same unit, or say nothing either way. "19 minutes" against a source with "4 minutes"
        and a bare "19" is a swap; against a source with only a bare "19" it is not evidence."""
        if not unit:
            return True
        seen_with_value = set()
        for k in keys:
            seen_with_value |= self.units.get(k, set())
        if any(_same_unit(unit, u) for u in seen_with_value):
            return True
        others = self._values_with(unit)
        # No other value goes with this unit: keys holds at most two values, so test the size
        # first instead of building a set difference over a long table's values.
        return not seen_with_value and len(others) <= len(keys) and others <= set(keys)


def cur_of(m):
    """The currency of a NUMBER match ("usd", "eur", "cent"), or ""."""
    if m.group("cur"):
        return CUR_SYM[m.group("cur")]
    if m.group("cw"):
        return m.group("cw").lower()
    noun = (m.group("noun") or "").lower()
    if noun in CUR_WORD and not m.group("suf"):
        return CUR_WORD[noun]
    return ""


def strong_unit(m):
    """A unit glued to the number or a unit word after it, folded ("16GB" and "16 gigabytes" give
    "gb"), or None. A scale (k, M), an ordinal or a percent is not a unit."""
    suf = m.group("suf")
    if suf and suf not in SCALE_SUF and suf.lower() not in ORDINAL:
        return UNIT_CANON.get(suf.lower(), suf.lower())
    noun = m.group("noun")
    if not suf and noun and noun.lower() in UNIT_CANON:
        return UNIT_CANON[noun.lower()]
    return None


def unit_of(m):
    """The unit of a NUMBER match: a folded unit, or the noun after it as a stem, or None.
    Percentages and currencies carry none (a currency is checked on its own)."""
    if m.group("pct"):
        return None
    u = strong_unit(m)
    if u:
        return u
    nxt = m.group("noun")
    if not nxt or m.group("suf") or nxt.lower() in NOT_UNIT or nxt.lower() in CUR_WORD \
            or not nxt[:1].isalpha():
        return None
    return _stem(nxt)


def num_keys(m, core=None):
    """The values a NUMBER match stands for: the number, and the scaled number when a scale goes
    with it ("1.2k" is 1.2 and 1200). None when the core is no plain number."""
    v = num_value(core if core is not None else m.group("core"))
    if v is None:
        return None
    keys = {v}
    for mag in (m.group("suf"), m.group("mag")):
        s = scaled(v, mag)
        if s:
            keys.add(s)
    return keys


def _vvalue(m):
    """verify's value for a VNUMBER match: the scaled value when a scale goes with it, else the
    value, else the text itself ("1.1.1.1")."""
    core = m.group("core")
    if not re.fullmatch(NUM_CORE, core):
        return core
    v = num_value(core.replace(",", ""))
    for mag in (m.group("suf"), m.group("mag")):
        s = scaled(v, mag)
        if s:
            return s
    return v


def _same_unit(a, b):
    """Stems that name one unit: equal, or one a prefix of the other ("min" and "minut")."""
    if a == b:
        return True
    short, long_ = sorted((a, b), key=len)
    return len(short) >= 3 and long_.startswith(short)


def read_sources(paths):
    texts = []
    for p in paths:
        p = pathlib.Path(p)
        if p.is_dir():
            for f in sorted(p.rglob("*")):
                if f.suffix.lower() in (".md", ".txt") and f.is_file():
                    texts.append(f.read_text(encoding="utf-8", errors="replace"))
        else:
            texts.append(p.read_text(encoding="utf-8", errors="replace"))
    return texts


def _blank_spans(line, spans):
    """Blank every (start, end) span in one pass. Blanking one match at a time copied the line
    once per match, which was quadratic on a long line full of numbers."""
    if not spans:
        return line
    out, last = [], 0
    for a, b in sorted(spans):
        if a < last:
            a = last
        if b <= a:
            continue
        out.append(line[last:a])
        out.append(" " * (b - a))
        last = b
    out.append(line[last:])
    return "".join(out)


def _pre(s, i):
    """The few characters before offset i, enough for at_start and after_number. A cut prefix
    starts with "x" so a ^ anchor cannot fire on it."""
    a = max(0, i - PREFIX_WINDOW)
    return ("x" if a else "") + s[a:i]


def extract(text, names=frozenset()):
    """[(line_no, kind, item, match_key, line_text, unit)] for every fact in the rewrite. unit is
    the noun after a number, as a stem, or None."""
    items = []
    lowers = lower_words(text)
    # A Title Case line is read like any other line here: a word a rewrite brings into its title
    # still needs a source, and a title word the source holds in any case passes. Only the cut
    # side (name_set) asks a title word for evidence, since there the question is whether a word
    # the source capitalised for its place was a name at all.
    for no, line in enumerate(text.splitlines(), 1):
        _extract_line(items, no, line, names, lowers)
    return items


def _extract_line(items, no, line, names, lowers):
    """The facts on one line of extract(), appended to items."""
    orig, work = line, line
    if LIST_MARK.match(work):
        work = LIST_MARK.sub(lambda m: " " * len(m.group(0)), work, 1)

    def take(rx, kind, key=lambda m: m.group(0)):
        nonlocal work
        spans = []
        for m in rx.finditer(work):
            items.append((no, kind, m.group(0), key(m), orig, None))
            spans.append((m.start(), m.end()))
        work = _blank_spans(work, spans)

    take(URL, "url", lambda m: m.group(0).rstrip(".,;:"))
    take(QUOTE, "quote", lambda m: m.group(1) or m.group(2))
    take(TICKET, "id")
    take(QUARTER, "date")
    take(VERSION, "version", lambda m: m.group(0).lower())
    hits = date_hits(work)
    for (a, b, raw, cands) in hits:
        items.append((no, "date", raw, cands, orig, None))
    work = _blank_spans(work, [(a, b) for (a, b, _r, _c) in hits])
    spans = []
    for m in NUMBER.finditer(work):
        keys = num_keys(m)
        if keys is None:
            continue
        pct, suf, nxt = m.group("pct"), m.group("suf"), m.group("noun")
        show_end = m.end("mag") if m.group("mag") else (
            m.end("suf") if suf else (m.end("pct") if pct else m.end("core")))
        if nxt and nxt.lower() not in NOT_UNIT:
            show_end = m.end("noun")
        shown = work[m.start():show_end].strip()
        items.append((no, "percent" if pct else "number", shown, (keys, cur_of(m)), orig, unit_of(m)))
        spans.append((m.start(), m.end("core") + len(pct or "") + len(suf or "")))
    work = _blank_spans(work, spans)
    spans = []
    for m in WORD_NUM.finditer(work):
        items.append((no, "number", m.group(0), {str(WORD_NUMBERS[m.group(1).lower()])}, orig, None))
        spans.append((m.start(), m.end()))
    work = _blank_spans(work, spans)
    spans = []
    for m in MULTI.finditer(work):
        parts = m.group(0).split()
        lead = False
        while parts and parts[0].lower() in LEAD:
            parts.pop(0)
            lead = True
        if parts and not lead:
            first = strip_poss(parts[0])
            # A unit after a number, or an ordinary word capitalised because it opens the
            # sentence ("However Dana", "Moved Northwind"), is not part of the name. A word
            # that is no ordinary word stays: "Brightwater Labs" at a sentence start is a name.
            if after_number(_pre(orig, m.start()), parts[0]) or (
                    at_start(_pre(work, m.start())) and first.lower() not in names and plain_word(first, lowers)):
                parts.pop(0)
        if len(parts) >= 2:
            nm = strip_poss(" ".join(parts))
            items.append((no, "name", nm, nm, orig, None))
            spans.append((m.start(), m.end()))
    work = _blank_spans(work, spans)
    for m in SINGLE.finditer(work):
        w = strip_poss(m.group(0))
        if w in NOT_NAME or w.lower() in LEAD:
            continue
        if after_number(_pre(orig, m.start()), w):
            continue
        # At a sentence start, an ordinary word is capitalised for its place; any other word
        # is read as a name, so "Acme wants 2 seats" needs a source that names Acme.
        if at_start(_pre(work, m.start())) and w.lower() not in names and plain_word(w, lowers):
            continue
        items.append((no, "name", w, w, orig, None))


def added(rewrite, srcs, names=frozenset(), allow=()):
    """[(line_no, kind, item, line_text)] for every fact in the rewrite that no source holds:
    a number, date, name, quote, id or link no source has; a number whose noun the sources pair
    with another number ("19 minutes" where they say "4 minutes"); a negation flipped against
    every source."""
    new = []
    for (no, kind, item, key, line, unit) in extract(rewrite, names):
        if kind == "date" and isinstance(key, list):
            ok = date_ok(key, srcs.dates) or srcs.has_text(item)
        elif kind in ("number", "percent") and isinstance(key, tuple):
            keys, cur = key
            ok = bool(keys & srcs.numbers) and srcs.currency_ok(keys, cur) and srcs.unit_ok(keys, unit)
        elif kind == "number":
            ok = bool(key & srcs.numbers)
        else:
            ok = srcs.has_text(key)
        if not ok:
            new.append((no, kind, item, line))
    lines = rewrite.splitlines()
    seen = set()
    scanned, subjs = _scan(rewrite)
    counts = _polarity_counts(rewrite, None, scanned)
    rneg = _negated_stems(counts, subjs)
    # A subject negation in the rewrite that no source holds: no source negates any of its words,
    # and a source states one.
    for no, word, phrase, stems in subjs:
        if negation_waived(_subject_key(word), allow):
            continue
        if not stems & srcs.negated and any(srcs.polarity.get(s, (0, 0))[1] for s in stems):
            new.append((no, "negation", f"{phrase} (no source negates it)", lines[no - 1]))
    # A source's subject negation the rewrite states as true: the rewrite states one of its words
    # that no source states, and negates none of them.
    for _sno, _word, phrase, stems in srcs.subject_neg:
        if stems & rneg:
            continue
        for (no, stem, w, neg) in scanned:
            if (not neg and stem in stems and stem not in seen and not srcs.polarity.get(stem, (0, 0))[1]
                    and not negation_waived(stem, allow)):
                new.append((no, "negation", f'{w} (a source negates it: "{phrase}")', lines[no - 1]))
                seen |= stems       # one flag per negated claim, not one per word of it
                break
    for (no, stem, w, neg) in scanned:
        sn, sp = srcs.polarity.get(stem, [0, 0])
        if stem in seen or negation_waived(stem, allow):
            continue
        if not neg and sn and not sp:
            new.append((no, "negation", f"{w} (every source negates it)", lines[no - 1]))
            seen.add(stem)
        elif neg and sp and not sn:
            new.append((no, "negation", f"not {w} (no source negates it)", lines[no - 1]))
            seen.add(stem)
    return new


CONTEXT_CHARS = 160


def context(line, item, width=CONTEXT_CHARS):
    """The line around the flagged item, at most width characters, centred on the item so a long
    line never cuts it off. "..." marks a cut end."""
    line = line.strip()
    if len(line) <= width:
        return line
    i = line.find(item)
    if i < 0:
        i = line.lower().find(item.split(" (")[0].lower())
    i = max(i, 0)
    a = max(0, min(i + len(item) // 2 - width // 2, len(line) - width))
    return ("..." if a else "") + line[a:a + width] + ("..." if a + width < len(line) else "")


def added_report(new, label, n_sources):
    if not new:
        return [f"CLEAN: every number, date, name, quote and id in {label} is in one of the "
                f"{n_sources} source(s)."]
    seen, rows = {}, []
    for (no, kind, item, line) in new:
        k = (kind, fold(item))
        if k in seen:
            seen[k].append(no)
            continue
        seen[k] = []
        rows.append((no, kind, item, line, seen[k]))
    out = [f"NEW in {label}, found in none of the {n_sources} source(s) ({len(rows)}):"]
    for (no, kind, item, line, more) in rows:
        also = f" (also line {', '.join(map(str, more))})" if more else ""
        out.append(f"  line {no}{also}  {kind}  \"{item}\"")
        out.append(f"      | {context(line, item)}")
    out.append("Fix each: cut or correct it, or pass the source that holds it, or write "
               "[NEED SPECIFIC: what is missing]. Then rerun.")
    return out
