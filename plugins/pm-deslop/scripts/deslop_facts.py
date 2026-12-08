"""Fact checks for a rewrite, in both directions. docs/fact-checks.md says what they read.

verify(before, after)    every fact it reads in BEFORE is still in AFTER, and, when a floor is
                         set (off by default; "floor" in config.json), the prose shrank by it.
                         A model does the cutting; this decides whether the cut was legitimate.
                         The model has judgement and no discipline; this has discipline and no
                         judgement.
added(rewrite, sources)  every fact it reads in the REWRITE is in one of the sources. A
                         "tightened" line that swaps a vague phrase for a confident number has
                         invented a fact, and verify() lets that through because new text is
                         allowed.

Why a fact set and not a diff: a diff says what changed, not whether it mattered. Dropping
"in order to" and dropping "1,204,517" are the same edit to a diff and opposite edits here.

Facts: ids (ABC-123), dates, percentages, percentiles (p95), URLs, file paths, inline code, every
number (list markers aside; "once", "twice" and "thrice" before a period), names (multi-word capitalised names, a capitalised word inside a sentence, an
acronym), double-quoted strings (somebody's own words never change), and negations: "does not
support SSO" turned into "supports SSO" is a changed fact. A table row or "- Item: value" line
whose label is on both sides now holding other values is flagged as moved (see row_changes).

Both checks read a number with the noun after it. On the cut side, "40 teams" is kept only by a
40 that still counts teams: a "40 seats" or "$40" left elsewhere does not keep it, and numbers
are matched one to one, so one 40 never keeps two facts (see lost_numbers). On the added
side, "4 minutes" in a source and "4 hours" or "19 minutes" in the rewrite is a swap, not a match.
A number also holds its sign, direction, bound and rate, on both sides: "-2%" is not "2%",
"at least 5" is not "5", "$49 per month" is not "$49 per year" (see _num_parts). A version is a
number labelled "version", so "version 6.4 or later" is not "version 6.4". A date holds its
bound and its end of a span ("before March 3", "from March 3 to March 10"). That is the gate.

Moved values (MOVED_HEAD) are a warning, never a block: two values, directions, names or dates
traded between two subjects (see _swaps), an order turned ("from 31% to 38%" as "from 38% to
31%"), an id's end of a span turned, a value under another label, and a row whose label now
holds another value. A subject is the words and facts of a clause, a quarter, year, version,
percentile, tier, date or id included, and a table row's first cell, digits and all. The gate
matching runs with solid=True, which ignores where a value stands.

This reads words, not meaning, so it does not prove a rewrite true. The known gaps are listed
in docs/fact-checks.md. What none of this catches: a fact restated in other words, a
changed verb with no number or negation on it, and a claim that holds no number, name, date,
id, link, path or quote. A negation
is checked for a flip ("does not support" turned into "supports"); a sentence cut whole takes its
negation with it unchecked, as it takes any other claim with no hard fact in it.
"""
from __future__ import annotations

import functools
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
def _once(fn):
    """fn read once per text (and arguments): a check reads the same before, after and source
    texts several times. The one cache of this module; each function keeps its last six texts.
    Only for functions whose callers never change what they get back."""
    cache = {}

    def wrapped(*args):
        got = cache.get(args)
        if got is None:
            got = fn(*args)
            if len(cache) >= 6:
                cache.clear()
            cache[args] = got
        return got
    wrapped.__doc__ = fn.__doc__
    wrapped.__name__ = fn.__name__
    return wrapped


QUARTER = re.compile(r"\b(?:Q[1-4](?:\s?(?:FY)?'?\d{2,4})?|(?:FY|H[12])\s?'?\d{2,4})\b")
D_ISO = re.compile(r"\b(\d{4})[-/.](\d{1,2})(?:[-/.](\d{1,2}))?\b")
D_SLASH = re.compile(r"(?<![\d/])(\d{1,2})/(\d{1,2})(?:/(\d{4}|\d{2}))?(?![\d/])")
D_MON_DAY = re.compile(rf"\b({_MON})[ \t]+(\d{{1,2}}){_ORD}(?:,?[ \t]+(\d{{4}}))?\b(?!\s*%)", re.I)
D_DAY_MON = re.compile(rf"\b(\d{{1,2}}){_ORD}[ \t]+({_MON})(?:,?[ \t]+(\d{{4}}))?\b", re.I)
D_MON_YEAR = re.compile(rf"\b({_MON})[ \t]+(\d{{4}})\b", re.I)
NUM_CORE = r"\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?"


def _number_rx(core):
    """A number with what makes it this number and not another: a sign glued to it ("-2%",
    "+$500", "\u00b12"), a currency before it ("$5", "USD 5"), a percent, a suffix glued to it
    ("16GB", "5ms", "1.2k"), a scale word and the word after it ("5 cents", "4 minutes"). A dash
    after a letter or digit is no sign: "3-5" is a range and "ABC-123" an id."""
    return re.compile(
        rf"(?<![\w.,$\u20ac\u00a3\u00a5])(?:(?P<cw>USD|EUR|GBP|JPY)[ \t]?)?"
        r"(?P<sign>[-+\u2212\u2013\u00b1](?=[$\u20ac\u00a3\u00a5]?\d))?"
        r"(?P<cur>[$\u20ac\u00a3\u00a5])?"
        rf"(?P<core>{core})"
        r"(?P<pct>[ \t]?(?:%|percent\b|per[ \t]cent\b))?"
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
        "x": "x times", "ghz": "ghz", "mhz": "mhz", "khz": "khz", "hz": "hz", "kg": "kg", "g": "g",
        "km": "km", "m": "m", "cm": "cm", "mm": "mm", "kw": "kw", "w": "w", "ft": "ft"}.items():
    for _f in _forms.split():
        UNIT_CANON[_f] = _key
SCALE_SUF = {"k", "K", "M", "B", "bn"}
ORDINAL = {"st", "nd", "rd", "th"}
VERSION = re.compile(r"(?i)(?<![\w.])v\d+(?:\.\d+)*\b")
LIST_MARK = re.compile(r"^\s*\d+[.)]\s")
# A quarter or half ("Q2", "H1", "FY26") is a date, never a word of a name: "Audit Logs Q2 2027"
# is the name "Audit Logs" and the quarter Q2 2027.
_NOT_NAME_WORD = r"(?!(?:Q[1-4]|H[12]|FY\d{0,4})\b)"
MULTI = re.compile(r"\b" + _NOT_NAME_WORD + r"[A-Z][a-zA-Z0-9'\u2019]*(?:[ \t]+" + _NOT_NAME_WORD +
                   r"[A-Z][a-zA-Z0-9'\u2019]*)+")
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
_TENS = ("twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety")
_ONES = {w: i for i, w in enumerate("one two three four five six seven eight nine".split(), 1)}
# "twenty-five" and "twenty five" are one number, 25, not 20 and 5.
WORD_NUM = re.compile(r"\b((?:" + "|".join(_TENS) + r")[- ](?:" + "|".join(_ONES) + r")|"
                      + "|".join(sorted(WORD_NUMBERS, key=len, reverse=True)) + r")\b", re.I)


# "twice a year" is "2 times a year", "twice as fast" is "2x as fast": read only before a period
# or "as", since "once the patch ships" and "asked for it twice." count nothing.
FREQ_WORD = re.compile(r"(?i)\b(?:(twice|thrice)|(once))(?=[ \t]+(?:a|an|per|every|each|as|daily|weekly|"
                       r"monthly|quarterly|yearly|annually)\b)")
FREQ_VALUE = {"once": "1", "twice": "2", "thrice": "3"}


def _freq_value(m):
    return FREQ_VALUE[(m.group(1) or m.group(2)).lower()]


def word_value(w):
    """The value of a WORD_NUM match: "twenty-five" is 25, "dozen" is 12."""
    parts = re.split(r"[- ]", w.lower())
    if len(parts) == 2:
        return WORD_NUMBERS[parts[0]] + _ONES[parts[1]]
    return WORD_NUMBERS[parts[0]]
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
# "Deployments", "Readiness", "Annual", "Critical". A capitalised word with one of them at a
# sentence start reads as an ordinary word capitalised for its place. The stem before the ending
# must be 3 letters or more, so short names ("Ness", "Myers") are not caught by it.
_NOT_NAME_TAIL = re.compile(r"(?:ing|ed)$|(?<=[a-z]{3})(?:ees|ers|ors|ists|isms|ments?|tions?|"
                            r"sions?|ness|ities|ances|ences|ables|ful|less|ous|ships|izes|ises|"
                            r"ual|ial|ical|ional)$")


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


@_once
def rule_words():
    """Every word in a term of the default rules ("prior", "utilize", "delve"). deslop's own
    rules name them as English words to cut or swap, so they are never names: a fix that swaps
    "Prior to" for "Before" has not dropped a name."""
    words_ = set()
    try:
        import json  # noqa: PLC0415
        data = json.loads((HERE.parent / "rules" / "default.json").read_text(encoding="utf-8"))
        for r in data.get("rules", []):
            for t in (r.get("terms") or {}):
                words_.update(w.lower() for w in re.findall(r"[A-Za-z][A-Za-z'-]*", t))
    except (OSError, ValueError):
        pass
    return frozenset(words_)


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


_WORD_ANY = re.compile(r"[A-Za-z][A-Za-z'\u2019]*")


def _starts_only(text, w):
    """Every place text writes w opens a sentence, a line, a list item or a label."""
    hits = list(re.finditer(r"(?<![A-Za-z0-9])" + re.escape(w) + r"(?![A-Za-z0-9])", text))
    return bool(hits) and all(at_start(text[max(0, m.start() - PREFIX_WINDOW):m.start()]) for m in hits)


def _opener_kept(w, before, after):
    """A one-word "name" read only where a sentence opens ("Exports are limited", "Seat count
    rose") is an ordinary word when the other text keeps it, in any case or inflection ("Export
    limits", "Seats grew", "every contract")."""
    if " " in w or not any(c.islower() for c in w) or not _starts_only(before, w):
        return False
    forms = base_forms(strip_poss(w).lower())
    words_ = {x.lower() for x in _WORD_ANY.findall(after)}
    return any(forms & base_forms(x) for x in words_)


# Prefixes written as a capitalised word before a hyphen: "Pre-2023 accounts", "Post-GA".
_PREFIX_WORDS = {"pre", "post", "mid", "non", "anti", "multi", "sub", "semi", "co", "re", "un"}


def plain_word(word, lowers=frozenset()):
    """A capitalised word that reads as an ordinary word, not a name, when it opens a sentence: a
    frequent English word or an inflection of one, one ending in -ing or -ed, an adverb made from
    an ordinary word ("Quickly", "Surprisingly"), a direction word ("Increase weekly active teams
    from 1,800 to 2,500", "Reduce churn"), or one the same text writes in lower case elsewhere
    ("Deploy it." next to "the deploy")."""
    w = strip_poss(word).lower()
    return (w in _PREFIX_WORDS or w in LEAD or w in WORD_NUMBERS or w in lowers or _NOT_NAME_TAIL.search(w) is not None
            or is_common(w) or w in rule_words() or _adverb(w) or w in _DIR_OF)


LOWER_WORD = re.compile(r"(?<![A-Za-z])[a-z][a-z'’]+")


def lower_words(text):
    return {strip_poss(w) for w in LOWER_WORD.findall(text)}


_TITLE_LABEL = re.compile(r"(?i)^\s*(?:#{1,6}\s+|(?:title|subject|headline|heading)\s*:\s*)")
_TITLE_SMALL = LEAD | {"into", "onto", "over", "under", "about", "than", "vs", "how", "why", "what",
                       "who", "is", "are", "be", "up", "out", "off", "near", "via", "with", "without"}
_TITLE_WORD = re.compile(r"[A-Za-z][A-Za-z'’-]*")


_BULLET = re.compile(r"\s*(?:[-*+]|\d+[.)])\s")


_LEAD_LABEL = re.compile(r"^[ 	#*_]*[A-Z][\w'’-]*(?:[ 	]+[\w'’-]+){0,3}[ 	*_]*:[ 	*_]*$")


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
        if _LEAD_LABEL.match(line):
            # "Limits:" on a line of its own leads the list under it: a label, not a name.
            out.add(i)
            continue
        if not lab and i != first:
            continue
        body = line[lab.end():] if lab else line
        # A first line with a comma or a stop is a list or a sentence ("Maren Holt, Priya Shah"),
        # and a bullet ("- Owner: Priya") is no title.
        if not lab and (re.search(r"[.!?:;]\s*$", body) or "," in body or _BULLET.match(body)):
            continue
        big = [w for w in _TITLE_WORD.findall(body) if len(w) >= 4 and w.lower() not in _TITLE_SMALL]
        if len(big) >= 2 and all(w[0].isupper() for w in big):
            out.add(i)
    return out | header_rows(text)


_TABLE_RULE = re.compile(r"^\s*\|?\s*:?-{3,}:?\s*(?:\|\s*:?-{3,}:?\s*)*\|?\s*$")


def header_rows(text):
    """0-based numbers of a table's header lines ("| Due | Owner | Workstream |" above "| --- |"):
    column names are labels, capitalised for their place, so a word there is no name without
    evidence."""
    lines = text.split("\n")
    return {i for i in range(len(lines) - 1)
            if lines[i].lstrip().startswith("|") and _TABLE_RULE.match(lines[i + 1])}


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


# A weekday and its short forms: one name.
WEEKDAYS = [("Monday", "Mon"), ("Tuesday", "Tue", "Tues"), ("Wednesday", "Wed"),
            ("Thursday", "Thu", "Thur", "Thurs"), ("Friday", "Fri"), ("Saturday", "Sat"), ("Sunday", "Sun")]
_WEEKDAY_OF = {w.lower(): i for i, ws in enumerate(WEEKDAYS) for w in ws}


def _weekday(word):
    return _WEEKDAY_OF.get(str(word).strip().rstrip(".").lower())


def known_names(extra=()):
    return {n.strip().lower() for n in extra if str(n).strip()}


# --------------------------------------------------------------------------- verify: facts may not leave

# A percentile names what a latency is of: "p95 latency" is not "p99 latency". p50 and up only:
# "P0" to "P4" are priorities.
PERCENTILE = re.compile(r"(?<![\w.])[pP](?:[5-9][0-9](?:\.[0-9]+)?|999?)(?!\w|\.\d)")

FACTS = [
    ("id", TICKET),
    ("percentile", PERCENTILE),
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
    ("name", re.compile(r"\b(?:" + _NOT_NAME_WORD + r"[A-Z][a-zA-Z0-9]+(?:[ \t]+" + _NOT_NAME_WORD +
                        r"[A-Z][a-zA-Z0-9]+)+)\b")),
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


_MID_LABEL_END = re.compile(r"[ \t]*:[ \t]")
_MID_LABEL_PRE = re.compile(r"[,;][ \t]+$")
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
        # A label after a comma on a label line ("Owner: Priya Nair, Reviewer: Omar Haddad") is
        # capitalised for its place, so, as in a title, it is a name only with evidence: a known
        # name, a name's shape, or the word said again elsewhere in the text.
        if _MID_LABEL_END.match(text, m.end()) and _MID_LABEL_PRE.search(prefix):
            if strip_poss(w).lower() in known or _strong_name(w) or len(re.findall(
                    r"(?<![A-Za-z])" + re.escape(w) + r"(?![A-Za-z])", text)) > 1:
                out.add(strip_poss(w))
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
        if kind == "version":
            # "Version 2.1" is the version v2.1, in either form.
            found |= {m.group(0) for m in _VERSION_WORD.finditer(text)}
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
# Each number in the before text is one fact: its value, its currency, unit, percent or ordinal
# sign, and what it counts. What it counts is its head, the words right after it ("40 teams",
# "3 of the bugs", "the 40-person team"), or, for a number with no head, its label: a table
# row's first cell ("| Teams | 40 |") or the words before a colon ("Teams: 40"). Facts are
# matched one to one against the numbers of the after text, so "40 teams across 40 cities" needs
# two 40s and "2 points ... 2 points" needs two. An after number keeps a before fact when the
# first word of either one's head or label is among the other's words: "40 engineering teams"
# and "40 teams", "4,212 rows moved" and "Rows moved: 4,212". A number with neither keeps only
# another with neither; it never borrows a noun that merely stands nearby.

_SENT_END = re.compile(r"[.!?;|\n](?:\s|$)|\n")
HEAD_WORDS = 3
# Words after a number that say nothing about what it counts: "3 more", "40 or so", "all 40 of
# them".
NOT_COUNTED = {"so", "too", "each", "apiece", "total", "later", "ago", "earlier", "now", "again",
               "last", "next", "past", "this", "previous", "prior", "current",
               "plus", "minus", "over", "under", "about", "only", "just", "them", "us", "you", "which",
               "who", "whom", "across", "into", "onto", "between", "among", "within", "without",
               "around", "through", "during"}
# Spellings of one thing counted.
SAME_COUNT = {"people": "person", "persons": "person", "percentag": "point"}
# "of us-east-1 traffic", "of eu-west traffic": a region or code between "of" and the noun.
_OF_CODE = re.compile(r"[ \t]*(?:(?:the|our|their|its|your)[ \t]+)?[a-z]{2,}(?:-[a-z0-9]+)+(?=[ \t]+[A-Za-z])")
_DIR_PAST = {"rose", "risen", "grew", "grown", "fell", "fallen", "shrank", "shrunk", "slid", "cut"}


def _dir_verb(w):
    """A direction verb said after a value counts nothing: "$35 increased conversion"."""
    return w in _DIR_VERB and (w.endswith("ed") or w in _DIR_PAST)
_OF_DET = {"the", "our", "their", "its", "your", "my", "his", "her", "these", "those", "all"}
_HEAD_RUN = re.compile(r"[ \t]+([A-Za-z][A-Za-z'’ \t-]*)")
_HYPHEN_HEAD = re.compile(r"-([A-Za-z]{2,})\b")
_HEAD_TIME = re.compile(r"[ \t]+(?:Q[1-4]|H[12])(?:[ \t]+(?:FY)?'?\d{2,4})?(?=[ \t]+[A-Za-z])")
_OF_NUM = re.compile(r"(?i)[ \t]+of(?:[ \t]+(?:the|our|their|its|your|these|those))?[ \t]+"
                     r"(?:\d[\d,.]*|(?:twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety)(?:[- ][a-z]+)?|"
                     r"one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|thirteen|fourteen|"
                     r"fifteen|sixteen|seventeen|eighteen|nineteen|hundred|dozen)(?=[ \t]+[A-Za-z])")
_LABEL = re.compile(r"([A-Za-z][A-Za-z'’ \t-]*):[ \t]*$")
# Ordinal words, read on the after side only, so "3rd release" may become "third release". On the
# cut side they are left out: "first" and "second" are far more often plain words.
ORDINAL_WORDS = {w: i for i, w in enumerate(
    "first second third fourth fifth sixth seventh eighth ninth tenth eleventh twelfth thirteenth "
    "fourteenth fifteenth sixteenth seventeenth eighteenth nineteenth twentieth".split(), 1)}
ORDINAL_WORD = re.compile(r"\b(" + "|".join(ORDINAL_WORDS) + r")\b", re.I)
# "One customer" counts one customer; "no one", "the one" and "one of them" count nothing.
ONE = re.compile(r"\b(one)\b", re.I)
_ONE_OF = re.compile(r"(?i)[ \t]+of[ \t]+(?:the|our|their|its|your|my|his|her|these|those)[ \t]+[A-Za-z]")
_ONE_NOT = {"no", "any", "some", "every", "each", "the", "this", "that", "which", "anyone", "someone"}


def _count_stem(w):
    lw = w.lower()
    return SAME_COUNT.get(lw) or _stem(lw)


def _stop_word(lw):
    """A word that is no noun a number counts: a function word, a currency word, a negator, or a
    word in NOT_COUNTED ("3 more", "$14.2M this quarter"). For what a value is said of, see
    ctx_key: a time word counts nothing but is a subject ("this quarter" is not "last quarter")."""
    return (lw in NOT_UNIT or lw in CUR_WORD or lw in NEG_SKIP or lw in NOT_COUNTED or lw in LEAD
            or _is_negator(lw))


# Words that count nothing after a number yet say which period a value is of: "$14.2M this
# quarter, up from $12.9M last quarter". _stop_word drops them from a count; ctx_key keeps them
# as subject words.
TIME_SUBJECT = {"last", "next", "past", "this", "previous", "prior", "current", "ago", "later",
                "earlier", "now", "today", "yesterday", "tomorrow"}


# Verbs and verb-made prepositions that follow a value as its sentence's verb, never as what it
# counts: "$12K remains", "Deals over $75K need VP approval", "fell to 0.42% following the patch",
# "3.9 adds audit log export".
VERB_AFTER = {"need", "needs", "needed", "require", "requires", "required", "remain", "remains",
              "remained", "following", "follows", "followed", "add", "adds", "added", "include",
              "includes", "included", "mean", "means", "meant", "apply", "applies", "applied",
              "qualify", "qualifies", "qualified", "trigger", "triggers", "triggered", "get", "gets",
              "got", "go", "goes", "went", "become", "becomes", "became", "stay", "stays", "stayed",
              "cover", "covers", "covered", "introduce", "introduces", "introduced", "unlock",
              "unlocks", "unlocked", "should", "must", "may", "might", "can", "could", "would",
              "shall", "after", "before", "since", "until", "because", "despite", "during", "via",
              "versus", "vs", "compared", "comparing", "relative", "contrasted"}
# Verbs that are also nouns a count can take ("5 ships", "3 runs"): read as verbs only after a
# sum or a percent ("Orders above $500 ship free").
VERB_AFTER_VALUE = {"ship", "ships", "shipped", "run", "runs", "pay", "pays", "paid", "sell",
                    "sells", "sold", "cost", "costs", "count", "counts", "drop", "drops", "fall",
                    "falls", "rise", "rises", "grow", "grows", "move", "moves", "renew", "renews",
                    "expire", "expires", "need", "work", "works", "return", "returns", "change",
                    "changes", "start", "starts", "end", "ends", "close", "closes", "open", "opens",
                    # "70% complete" is "70% done" is "70%": how far along, not a count.
                    "complete", "completed", "done", "finished"}
_MONEY_END = re.compile(r"(?:%|[$\u20ac\u00a3\u00a5][\d.,]+\s*(?:[kKmMbB]|bn|BN)?)$")


def _head_words(text, pos):
    """Stems of what the number ending at pos counts: up to three words after it, up to the first
    word that counts nothing ("teams across" gives "team"); "of the" is passed over ("3 of the
    bugs"); a hyphened noun counts ("40-person"); a verb ends it ("$12K remains"); a period word
    before a noun is the rate, not the noun ("99.95% monthly uptime"). () when there is none."""
    money = bool(_MONEY_END.search(text, max(0, pos - 24), pos))
    hy = _HYPHEN_HEAD.match(text, pos, pos + 40)
    if hy:
        return (_count_stem(hy.group(1)),)
    q = _HEAD_TIME.match(text, pos, pos + 40)
    if q:
        # "1 Q2 hire" counts hires; Q2 is when (see QUARTER).
        pos = q.end()
    of = _OF_NUM.match(text, pos, pos + 80)
    if of:
        # "3 of the 5 pilot customers": the 5 is its own number; both count pilot customers.
        pos = of.end()
    run = _HEAD_RUN.match(text, pos, pos + 120)
    if not run:
        return ()
    toks = run.group(1).split()
    if toks and toks[0].lower() == "of":
        toks = toks[1:]
        code = _OF_CODE.match(text, run.start(1) + 2)
        if code:
            # "5% of us-east-1 traffic": the region is where; the noun is "traffic".
            nxt = _HEAD_RUN.match(text, code.end(), code.end() + 120)
            toks = nxt.group(1).split() if nxt else []
        if toks and toks[0].lower() in ("them", "us", "those", "these"):
            return ()      # "32 of them said": the noun is the one said before
        while toks and toks[0].lower() in _OF_DET:
            toks = toks[1:]
    if toks and toks[0].lower() in _PAST_VERB:
        return ()          # "6 said", "of the 8 said": a verb, no noun
    out = []
    for i, t in enumerate(toks):
        t = t.strip("-'’")
        lt = t.lower()
        if not t or _stop_word(lt) or len(out) >= HEAD_WORDS or lt in VERB_AFTER or lt in _CMP_DOWN or \
                lt in _CMP_UP or _dir_verb(lt) or \
                (money and (lt in VERB_AFTER_VALUE or (lt in _DIR_NOUN and text[pos - 1:pos] == "%"))):
            break
        # "$49 monthly" counts no "monthly": it is the rate (see _rate); in "99.95% monthly uptime"
        # the noun is "uptime".
        if lt in _PERIOD_ADV:
            if i + 1 == len(toks) or _stop_word(toks[i + 1].lower()):
                break
            continue
        out.append(_count_stem(t))
    return tuple(out)


LINE_WINDOW = 4096


def _line_before(text, start):
    """(line start, text of its line before start, whole): the search looks back at most
    LINE_WINDOW characters, so a 200 KB line with a number every few words stays linear; whole
    is False when the line starts further back."""
    ls = text.rfind("\n", max(0, start - LINE_WINDOW), start) + 1
    if ls == 0 and start > LINE_WINDOW:
        return start - LINE_WINDOW, text[start - LINE_WINDOW:start], False
    return ls, text[ls:start], True


def _label_words(text, start):
    """(keys, as written) of a headless number's label: its table row's first cell, whole, digits
    and all ("Q1 2026", "Tier 1", "4.2", "p99"), then its column's header ("| Quarter | Revenue |"
    gives "revenue"); or the words before a colon right before it ("Teams: 40"), or at the start
    of its line ("Deals closed: 14 in 2025, 31 in 2026"). ((), "") when there is none."""
    ls, before, whole = _line_before(text, start)
    head = ""
    if whole and before.lstrip().startswith("|"):
        cells = before.split("|")
        lab = cells[1] if len(cells) >= 3 else ""
        if lab:
            head = _column_header(text, ls, len(cells) - 1)
    else:
        m = _LABEL.search(before[-80:]) or (_LINE_LABEL.match(before) if whole else None)
        lab = m.group(1) if m else ""
    st = _subject_toks(lab, row=True)[-HEAD_WORDS:]
    keys = [k for k, _w in st]
    hw = [k for k, _w in _subject_toks(head)][-HEAD_WORDS:]
    return tuple(keys + [k for k in hw if k not in keys]), " ".join(w for _k, w in st)


def _date_key(cands):
    """A date as a subject word: its month and day ("June 3" and "2026-06-03" are one)."""
    y, mo, d = cands[0]
    return f"date:{mo}-{d}" if d else f"date:{y}-{mo}"


def _subject_toks(s, row=False):
    """[(key, word)] of the subject words in s, in order: an id ("PAY-412") and a date ("June 3")
    whole, then every other word as ctx_key reads it."""
    out, spans = [], []
    for m in TICKET.finditer(s):
        out.append((m.start(), m.group(0).lower(), m.group(0)))
        spans.append((m.start(), m.end()))
    for a, b, raw, cands in date_hits(s):
        out.append((a, _date_key(cands), raw))
        spans.append((a, b))
    rest = _blank_spans(s, spans) if spans else s
    for m in _CTX_TOK.finditer(rest):
        k = ctx_key(m.group(0))
        if not k and row and m.group(0).lower() in MONTHS:
            k = m.group(0).lower()
        if k:
            out.append((m.start(), k, m.group(0)))
    return [(k, w) for _p, k, w in sorted(out)]


_LINE_LABEL = re.compile(r"[ \t]*(?:[-*+][ \t]+)?([A-Za-z][A-Za-z'’ \t-]*):[ \t]")


@_once
def _header_map(text):
    """{line start: header line} for every table row of text: the line above the "| --- |" rule
    of the table the row sits in, read once for the whole text. A row more than 200 lines below
    its rule, or in a table with no header line, maps to ""."""
    out = {}
    if "|" in text:
        lines = text.split("\n")
        pos, rule, hdr = 0, None, ""
        for r, line in enumerate(lines):
            if rule is not None and r - rule <= 200:
                out[pos] = hdr
            if not line.lstrip().startswith("|"):
                rule = None
            elif _TABLE_RULE.match(line):
                rule = r
                prev = lines[r - 1] if r > 0 else ""
                hdr = prev if r > 0 and prev.lstrip().startswith("|") else ""
            pos += len(line) + 1
    return out


def _column_header(text, line_start, col):
    """The header cell of column col of the table whose row starts at line_start: the line above
    the table's "| --- |" rule, or "" when the table has none."""
    hdr = _header_map(text).get(line_start, "")
    cells = hdr.split("|")
    return cells[col] if hdr and col < len(cells) else ""


# The rest of a number fact: what changes its meaning while its digits stay put.
#   sign       "-2%" is not "2%": a minus, plus or plus-minus glued to it, or "minus" before it.
#   direction  "down 2%" is not "up 2%": an up or down word right before it ("by" passed over).
#              A minus is kept by a down word ("-2%" and "down 2%"); two directions conflict
#              only when both are stated and differ, since most verbs say none.
#   bound      "at least 5" is not "5" or "up to 5": a comparison word before it, or a trailer
#              after it ("5 or more", "4.2 or later", "10+"). A word that often means something
#              else ("about", "over", "under", "around", "above", "below") counts only against
#              another bound; dropping it is no lost fact ("talked about 3 bugs").
#   rate       "$49 per month" is not "$49 per year": every "per X", "every X", "/X" after it,
#              and "a X" for a time unit ("$49 a month").
#   order      "from 31% to 38%" is not "from 38% to 31%": "from" or "to" right before it, or "to"
#              right after it ("$40k to $60k"). Two orders conflict only when both are stated.
# Unit and scale ("k", "M", "%", "points") are read with the number itself; see Num.
SIGNS = {"-": "-", "−": "-", "–": "-", "+": "+", "±": "±"}
SIGN_WORDS = {"minus": "-", "negative": "-", "plus": "+"}
DIR_UP = {"up", "rose", "risen", "rise", "rises", "grew", "grown", "grow", "grows", "gained", "increased",
          "increase", "increases", "climbed", "climb", "climbs", "jumped", "jump", "jumps", "raised",
          "boosted", "doubled", "tripled", "expanded", "gain", "gains"}
DIR_DOWN = {"down", "fell", "fallen", "fall", "falls", "dropped", "drop", "drops", "decreased", "decrease",
            "decreases", "declined", "decline", "declines", "shrank", "shrunk", "slid", "dipped", "dip",
            "reduced", "cut", "lowered", "halved", "slashed", "trimmed"}
# "improved by 40%" is not "worsened by 40%", but either may be "fell 40%" (latency): a second
# pair of directions, checked only against each other.
DIR_BETTER = {"improved", "improves", "improve", "better"}
_DIR_VERB = DIR_UP | DIR_DOWN
DIR_WORSE = {"worsened", "worsens", "worsen", "regressed", "degraded", "worse"}
_CMP3 = {("no", "more", "than"): "le", ("not", "more", "than"): "le", ("no", "less", "than"): "ge",
         ("no", "fewer", "than"): "ge"}
_CMP2 = {("at", "least"): "ge", ("up", "to"): "le", ("at", "most"): "le", ("more", "than"): "gt",
         ("greater", "than"): "gt", ("upwards", "of"): "gt", ("less", "than"): "lt", ("fewer", "than"): "lt",
         ("close", "to"): "approx", ("minimum", "of"): "ge", ("maximum", "of"): "le", ("max", "of"): "le",
         ("min", "of"): "ge", ("prior", "to"): "lt", ("earlier", "than"): "lt", ("older", "than"): "lt",
         ("later", "than"): "gt", ("newer", "than"): "gt"}
_CMP1 = {"approximately": "approx", "roughly": "approx", "nearly": "approx", "almost": "approx",
         "approx": "approx", "circa": "approx", "exceeding": "gt", "minimum": "ge", "maximum": "le"}
# Bounds that are often another word: "talked about", "over 3 sprints", "under 2 rules".
_CMP_WEAK = {"about": "approx", "around": "approx", "over": "gt", "above": "gt", "under": "lt",
             "below": "lt"}
_CMP_TRAIL = re.compile(r"\+(?![\w$])|[ \t]+(?:or|and)[ \t]+(?:(more|later|above|higher|newer|greater|over|up)|"
                        r"(less|fewer|earlier|below|lower|older|under))\b", re.I)
# "from 31% to 38%": the low end of "X to Y" is its "from".
_TO_NEXT = re.compile(r"[ \t]+to[ \t]+(?:(?i:version|ver\.?|release)[ \t]+|[vV](?=\d))?"
                      r"[-+\u2212$\u20ac\u00a3\u00a5]?\d")
_VERSION_WORDS = {"version", "versions", "ver", "v", "release"}
# Speed and length words are left out: "12% longer" and "12 percent slower" say the same thing.
_CMP_DOWN = {"lower", "less", "cheaper", "fewer", "smaller"}
_CMP_UP = {"higher", "more", "greater", "pricier", "larger", "bigger"}
# A change said as a noun after a percent: "6% growth" is "up 6%", "a 2% drop" is "down 2%".
_DIR_NOUN = {"growth": "up", "increase": "up", "gain": "up", "rise": "up", "jump": "up", "uplift": "up",
             "lift": "up", "drop": "down", "decline": "down", "decrease": "down", "fall": "down",
             "dip": "down", "reduction": "down", "cut": "down", "loss": "down"}
_DIR_NOUN_AFTER = re.compile(r"[ \t]+(" + "|".join(sorted(_DIR_NOUN)) + r")\b", re.I)
# The comparison word may follow the number's unit: "40 ms lower", "2 days less", "120 KB smaller".
_CMP_AFTER = re.compile(r"[ \t]+(?:(?!(?:or|and|to|than|nor)\b)[A-Za-z]{1,12}[ \t]+)?("
                        + "|".join(sorted(_CMP_DOWN | _CMP_UP)) + r")\b(?![ \t]+(?:than[ \t]+)?(?:\d|\$))", re.I)
_WILD = re.compile(r"(?:\.[xX*])+(?![\w])")
_PRICE_FLOOR = {("start", "at"), ("starts", "at"), ("starting", "at"), ("started", "at"), ("begin", "at"),
                ("begins", "at"), ("beginning", "at"), ("starting", "from"), ("start", "from"),
                ("starts", "from")}
# "4 minutes, down from 19", "12% up from 9%": the number before "from" is the "to" end.
_FROM_NEXT = re.compile(r"(?:[ \t]+[A-Za-z][A-Za-z'-]*){0,3}(?:,[ \t]*(?:(?:up|down)[ \t]+)?|[ \t]+(?:up|down)[ \t]+)"
                        r"from[ \t]+[-+\u2212$\u20ac\u00a3\u00a5]?\d", re.I)
_PREV_TOK = re.compile(r"[A-Za-z]+|~")
_PREV_STOP = re.compile(r"[.!?;:|\n(]")
_RATE_TOK = re.compile(r"/|\d[\d.,]*|[A-Za-z][A-Za-z'’-]*")
_RATE_STOP = re.compile(r"[.!?;:|,()\n]")
_PERIODS = {"d", "wk", "mo", "yr", "h", "min", "s", "ms"}
_RATE_HINT = re.compile(r"/|\b(?i:per|every|each|an?|hourly|daily|weekly|monthly|quarterly|yearly|annually)\b")
_PERIOD_WORDS = {"quarter": "qtr", "annum": "yr", "sprint": "sprint"}
_NOT_RATE_AFTER = {"ago", "later", "earlier", "before", "after", "from", "since", "back", "or"}
# "$49 monthly" is "$49 a month"; "4,800 monthly active users" is no rate, a noun follows it.
_PERIOD_ADV = {"hourly": "h", "daily": "d", "weekly": "wk", "monthly": "mo", "quarterly": "qtr",
               "yearly": "yr", "annually": "yr"}


def _period(w):
    w = w.lower()
    u = UNIT_CANON.get(w)
    if u in _PERIODS:
        return u
    return _PERIOD_WORDS.get(w)


def _lone_from(text, start):
    """The "from" before start opens its sentence's only value, with no change said before it:
    "Pricing: from $49 per month", not "rose to $2.6M from $2.1M"."""
    pre = text[max(0, start - 120):start]
    cut = max(pre.rfind("\n"), max((m.end() for m in _SENT_END.finditer(pre)), default=-1))
    pre = pre[cut + 1:] if cut >= 0 else pre
    if re.search(r"\d", pre):
        return False
    post = text[start:start + 120]
    stop = _SENT_END.search(post)
    post = post[:stop.start()] if stop else post
    if re.search(r"(?i)\b(?:to|through|until|till)[ \t]+[$\u20ac\u00a3\u00a5]?\d", post.split("\n")[0]):
        return False
    return not any(w.lower() in _DIR_OF for w in re.findall(r"[A-Za-z]+", pre))


def _num_parts(text, start, end, sign="", rate_at=None, span=False):
    """(sign, direction, bound, weak bound, rate, role) of the number at text[start:end]; see
    above.
    rate_at: where its rate is read, past the high end of a range ("3-5 weeks per region").
    span: also return where the words that set them start ("fell 2 points", "at least 5")."""
    base = max(0, start - 32)
    seg = text[base:start]
    cut = None
    for cut in _PREV_STOP.finditer(seg):
        pass
    off = base + (cut.end() if cut else 0)
    toks = list(_PREV_TOK.finditer(text, off, start))
    # "at least version 3.2", "from v6.3": the version word is part of the number.
    versioned = (start > 0 and text[start - 1] in "vV")
    while toks and toks[-1].group(0).lower() in _VERSION_WORDS and \
            (toks[-1].group(0).lower() != "release" or "." in text[start:end]):
        toks.pop()
        versioned = True
    prev = [m.group(0).lower() for m in toks]
    used = 0
    sign = SIGNS.get(sign or "", "")
    if not sign and prev and prev[-1] in SIGN_WORDS:
        sign, used = SIGN_WORDS[prev[-1]], 1
    cmp_, weak = "", False
    if prev and prev[-1] == "~":
        cmp_, used = "approx", 1
    elif tuple(prev[-3:]) in _CMP3:
        cmp_, used = _CMP3[tuple(prev[-3:])], 3
    elif tuple(prev[-2:]) in _CMP2:
        cmp_, used = _CMP2[tuple(prev[-2:])], 2
    elif prev and prev[-1] in _CMP1:
        cmp_, used = _CMP1[prev[-1]], 1
    elif prev and prev[-1] in _CMP_WEAK:
        cmp_, weak, used = _CMP_WEAK[prev[-1]], True, 1
        # "under 2%", "over $50K": before a percent or an amount it is a bound, not another word.
        # "below version 4.1": before a version too.
        if cmp_ != "approx" and (versioned or re.search(r"[%$\u20ac\u00a3\u00a5]", text[start:end])):
            weak = False
    # "6.x or earlier": a version family's wildcard sits between the number and its bound.
    wild = _WILD.match(text, end)
    tr = _CMP_TRAIL.match(text, wild.end() if wild else end)
    if tr and not cmp_:
        cmp_ = "le" if tr.group(2) else "ge"
        weak = False
    price_floor = False
    if not cmp_ and re.search(r"[$\u20ac\u00a3\u00a5]", text[start:end]) and (
            tuple(prev[-2:]) in _PRICE_FLOOR or (prev and prev[-1] == "from" and not _TO_NEXT.match(text, end)
                                                 and not _FROM_NEXT.match(text, end) and _lone_from(text, start))):
        # "Plans start at $49", "Pricing: from $49 per month": the lowest price, not the price.
        cmp_, used, price_floor = "ge", (2 if tuple(prev[-2:]) in _PRICE_FLOOR else 1), True
    direction = ""
    cw = _CMP_AFTER.match(text, end)
    if cw and not cmp_:
        # "$3 lower per seat", "$3 less than Asana": the comparison word says which way.
        direction = "down" if cw.group(1).lower() in _CMP_DOWN else "up"
    if not direction and re.search(r"%|percent", text[start:end + 9]):
        dn = _DIR_NOUN_AFTER.match(text, end)
        if dn:
            direction = _DIR_NOUN[dn.group(1).lower()]
    if not direction and (not cmp_ or weak):
        n = len(prev) - 1
        if n >= 0 and prev[n] in ("by", "to"):
            n -= 1
        if n >= 0 and prev[n] in _DIR_OF:
            direction = _DIR_OF[prev[n]]
            used = max(used, len(prev) - n)
    role = ""
    if price_floor:
        pass
    elif prev and prev[-1] == "from":
        role = "from"
    elif prev and prev[-1] == "to" and not cmp_:
        role = "to"
    elif _TO_NEXT.match(text, end):
        role = "from"
    elif _FROM_NEXT.match(text, end):
        role = "to"
    parts = (sign, direction, cmp_, weak, _rate(text, end if rate_at is None else rate_at), role)
    if span:
        return parts, (toks[-used].start() if used else start)
    return parts


_BILLED = re.compile(r",[ \t]*(?:billed|paid|charged|invoiced|renewed)[ \t]+"
                     r"([a-z]+ly|(?:per|every|each|a|an)[ \t]+[a-z]+)\b", re.I)
_BILLED_WHEN = re.compile(r"[ \t]+(?:(?:when|if)[ \t]+)?(?:billed|paid|charged|invoiced|renewed)[ \t]+"
                          r"([a-z]+ly|(?:per|every|each|a|an)[ \t]+[a-z]+)\b", re.I)


# Verbs of duration that open a clause after a value: "v6.0 takes about an hour".
_RATE_VERBS = {"take", "takes", "took", "taking", "last", "lasts", "lasted", "lasting", "is", "are",
               "was", "were", "runs", "ran"}


def _rate(text, end, span=False):
    """frozenset of what the number is per: "$49 per seat per month" gives {"seat", "mo"},
    "$49/month" and "$49 a month" give {"mo"}. The number's own noun ("requests") is passed over;
    "a month ago" is no rate. A billing term after a comma is part of the rate, as "bill:" and its
    period: "$29 per seat per month, billed annually" gives {"seat", "mo", "bill:yr"} (see
    _rate_forms). span: also return where the rate ends."""
    seg = text[end:end + 80]
    stop = _RATE_STOP.search(seg)
    billed = _BILLED.match(seg, stop.start()) if stop else None
    if stop:
        seg = seg[:stop.start()]
    if not billed:
        # "$12 per user per month when billed annually", "if paid yearly": the same term.
        billed = _BILLED_WHEN.search(seg)
        if billed:
            seg = seg[:billed.start()]
    # "$960, billed annually", "$29 per seat, billed annually": the billing term after a comma.
    bp = None
    if billed:
        w = billed.group(1).lower().split()
        bp = _PERIOD_ADV.get(w[0]) or (_period(w[-1]) if len(w) > 1 else None)
    bill = frozenset({"bill:" + bp}) if bp else frozenset()
    bill_end = end + billed.end() if bp else end
    none = (bill, bill_end) if span else bill
    if not _RATE_HINT.search(seg):
        return none
    toks = list(_RATE_TOK.finditer(seg))
    out, i, skipped, last = set(), 0, 0, 0
    while i < len(toks):
        t = toks[i].group(0).lower()
        nxt = toks[i + 1].group(0) if i + 1 < len(toks) else ""
        after = toks[i + 2].group(0).lower() if i + 2 < len(toks) else ""
        if t in _CMP_DOWN or t in _CMP_UP:
            # "$3 less per seat per month": the comparison word sits between the value and its rate.
            i += 1
            continue
        if t in ("per", "every", "each", "a", "an") and nxt.lower() == "calendar" and _period(after):
            # "99.9% uptime each calendar month" is per month.
            out.add(_period(after))
            last = toks[i + 2].end()
            i += 3
            continue
        if t in ("per", "every", "each", "/") and nxt[:1].isalpha() and \
                (t == "/" or not _stop_word(nxt.lower())):
            if nxt.lower() == "cent":
                break
            out.add(_period(nxt) or _count_stem(nxt))
        elif t in ("a", "an") and _period(nxt) and after not in _NOT_RATE_AFTER:
            out.add(_period(nxt))
        elif t in _PERIOD_ADV and not out:
            # "$49 monthly", "99.95% monthly uptime": per month.
            out.add(_PERIOD_ADV[t])
            last = toks[i].end()
            i += 1
            continue
        elif t in CUR_WORD:
            # "5 dollars a month" is "$5 a month".
            i += 1
            continue
        else:
            if t == "of" and nxt.lower() in ("every", "each") and not out:
                # "the 1st of every month"
                i += 1
                continue
            # A verb or an adverb ends the noun: "v6.0 takes roughly an hour" is no rate of v6.0.
            if out or skipped >= HEAD_WORDS or not t[:1].isalpha() or _stop_word(t) or t in VERB_AFTER                     or t in _RATE_VERBS or (len(t) > 4 and t.endswith("ly")):
                break
            skipped += 1
            i += 1
            continue
        last = toks[i + 1].end()
        i += 2
    if not out:
        return none
    out = frozenset(out) | bill
    return (out, max(end + last, bill_end)) if span else out


def _rate_forms(rate):
    """The ways of writing rate that say the same: a billing term with no period of its own is
    that period ("$348 per seat, billed annually" is "$348 per seat per year"), and one that
    repeats its period adds nothing ("$960 per year, billed annually")."""
    forms = [rate]
    periods = {r for r in rate if r in _PERIODS or r in _PERIOD_WORDS.values()}
    for r in rate:
        if r.startswith("bill:"):
            p = r[5:]
            if not periods:
                forms.append(rate - {r} | {p})
            elif periods == {p}:
                forms.append(rate - {r})
    return forms


def _rates_agree(x, y):
    """Two rates that say the same (see _rate_forms)."""
    return any(fx == fy for fx in _rate_forms(x) for fy in _rate_forms(y))


class Parts:
    """A number's sign, direction, bound, rate and order, as _num_parts reads them."""
    __slots__ = ("sign", "dir", "cmp", "weak", "rate", "role")

    def __init__(self, sign, dir_, cmp_, weak, rate, role=""):
        self.sign, self.dir, self.cmp, self.weak, self.rate, self.role = sign, dir_, cmp_, weak, rate, role


def _effective_dir(x):
    if x.sign == "-" or x.dir == "down":
        return "down"
    if x.sign == "+" or x.dir == "up":
        return "up"
    return x.dir or ""


_DIR_FAMILY = {"up": 0, "down": 0, "better": 1, "worse": 1}
_DIR_OF = {**{w: "up" for w in DIR_UP}, **{w: "down" for w in DIR_DOWN},
           **{w: "better" for w in DIR_BETTER}, **{w: "worse" for w in DIR_WORSE}}


def _sign_ok(b, a):
    """b's sign and direction are kept by a's: equal signs, or a minus kept by a down word."""
    if "±" in (b.sign, a.sign):
        return b.sign == a.sign
    db, da = _effective_dir(b), _effective_dir(a)
    if db and da and db != da and _DIR_FAMILY[db] == _DIR_FAMILY[da]:
        return False
    if b.sign == "-" and da != "down":
        return False
    return not (a.sign == "-" and db != "down")


# The gate reads only what is solid: each fact of the original still there, and none that no
# source holds. Where a value stands (its row, label, subject or place in "from X to Y") is read
# for a warning only: see MOVED in verify and added. The gate passes solid=True.
def _role_ok(b, a, solid=False):
    """b's place in "from X to Y" is kept by a's: the same, or one of them not stated. For the
    gate (solid) any place keeps it: a turned order is a moved value, a warning."""
    if solid:
        return True
    return not (b.role and a.role and b.role != a.role)


def _cmp_ok(b, a):
    """b's bound is kept by a's: the same bound, or a weak bound ("about", "over") against none."""
    if b.cmp == a.cmp:
        return True
    if b.cmp and a.cmp:
        return False
    return (b.weak if b.cmp else a.weak)


class Num:
    """One number as the fact check reads it. ctx: {stem: word} of the other words in its clause,
    for telling two subjects apart (see _swaps)."""
    __slots__ = ("val", "cur", "unit", "pct", "ord", "words", "label", "shown", "bare",
                 "sign", "dir", "cmp", "weak", "rate", "role", "ctx", "pos", "soft", "part")

    def __init__(self, val, cur, unit, pct, ord_, words, label, shown, bare,
                 parts=("", "", "", False, frozenset(), ""), ctx=None):
        self.val, self.cur, self.unit, self.pct, self.ord = val, cur, unit, pct, ord_
        self.words, self.label, self.shown, self.bare = words, label, shown, bare
        self.sign, self.dir, self.cmp, self.weak, self.rate, self.role = parts
        self.ctx = ctx or {}
        self.pos = 0
        self.soft = False       # its noun is the one before it, unsaid: "6 engineers in H1, 4 in H2"
        self.part = False       # one side of "6 of 8": a part and its whole, never a trade

    def key(self):
        return (self.val, self.cur, self.unit, self.pct, self.ord, self.words, self.label,
                self.sign, self.dir, self.cmp, self.weak, self.rate, self.role, self.soft)


def _num_end(m):
    end = m.end("core")
    for g in ("pct", "suf", "mag"):
        if m.group(g):
            end = m.end(g)
    return end


def _fact_spans_blanked(text):
    """text with every date and id blanked to spaces: each is its own fact ("ABC-123" is no count
    of 123), and a date is compared by value."""
    blank = lambda m: " " * len(m.group(0))  # noqa: E731
    return TICKET.sub(blank, dict(FACTS)["date"].sub(blank, text))


def _blanked_facts(text):
    """[(pos, key, word)] for each date and id in text, as a clause word: a date by its month and
    day ("June 3" and "2026-06-03" are one), an id as written. A value said of a date ("10% on
    June 3") has that date for its subject, though the date itself is blanked as its own fact."""
    out = [(m.start(), m.group(0).lower(), m.group(0)) for m in TICKET.finditer(text)]
    for a, _b, raw, cands in date_hits(text):
        out.append((a, _date_key(cands), raw))
    return out


# A clause, for what a number, date or name is said of: "Onboarding takes 14 days and review takes
# 3 days" is two clauses. For a number a table cell is its own clause (its row's first cell is its
# label); for a date or a name the whole row is. A comma splits a clause only between two facts:
# "Tickets: 340 in April, 410 in May" is two, "Owner: Dana, due May 4" is one. The words of a
# clause include its other facts as written ("Q1", "2026", "p99", "v1", "4.2", "tier 1"), since
# they often say what a value is about.
# A colon before a new clause ("need no change: the SDK already paginates") ends one too.
_CLAUSE_END = re.compile(r"[.!?;](?=\s|$)|:(?=[ \t]+(?:the|a|an|it|we|they|this|that|these|those|our|your)\s)|"
                         r"[\n|]|\b(?:and|but|while|whereas|versus|vs\.?|against|"
                         r"compared (?:to|with))(?=\W|$)", re.I)
_ROW_END = re.compile(r"[.!?;](?=\s|$)|:(?=[ \t]+(?:the|a|an|it|we|they|this|that|these|those|our|your)\s)|"
                      r"\n|\b(?:and|but|while|whereas|versus|vs\.?|against|"
                      r"compared (?:to|with))(?=\W|$)", re.I)
_CTX_TOK = re.compile(r"[A-Za-z][A-Za-z0-9]*(?:\.\d+)*|\d+(?:[.,]\d+)*")
_SOFT_END = re.compile(r",(?=\s)")
# A clause holding more facts than this is a list, not a subject with its value.
CTX_FACTS = 3


_NAME_ONLY = re.compile(r"^[A-Z][\w'\u2019-]*(?:[ \t]+[A-Z][\w'\u2019-]*)*$")


class _Clauses:
    """The clauses of a text around the facts at positions, and the words of each, read once."""

    def __init__(self, text, positions, rows=False, extras=(), join_names=False):
        import bisect  # noqa: PLC0415
        self._bisect = bisect
        self.text = text
        # (pos, key, word) of facts blanked out of text that still say what a clause is about:
        # "10% of users on June 3".
        self._extras = sorted(extras)
        sorted_pos = sorted(positions)
        # "and" after a piece with no fact joins two subjects of one clause: "Guided setup and
        # template gallery ship in Q1"; after a fact it ends the clause: "Q1 for A and Q2 for B".
        bounds = sorted([(m.start(), m.end(), "word" if m.group(0)[:1].isalpha() else True)
                         for m in (_ROW_END if rows else _CLAUSE_END).finditer(text)]
                        + [(m.start(), m.end(), False) for m in _SOFT_END.finditer(text)])
        pieces, s = [], 0
        for a, b, hard in bounds:
            if a < s:
                continue
            if hard == "word":
                if join_names and _NAME_ONLY.match(text[s:a].strip()) and \
                        text[a:b].strip().lower() == "and":
                    # "Smart Folders and Bulk Export ship in Q2": two names of one clause.
                    pieces.append((s, a, "join"))
                    s = b
                    continue
                hard = bisect.bisect_left(sorted_pos, a) > bisect.bisect_left(sorted_pos, s) or not \
                    (b < len(text) and bisect.bisect_left(sorted_pos, b) < len(sorted_pos))
            pieces.append((s, a, hard))
            s = b
        pieces.append((s, len(text), True))
        starts = [p[0] for p in pieces]
        nfacts = [0] * len(pieces)
        for pos in positions:
            nfacts[bisect.bisect_right(starts, pos) - 1] += 1
        # A piece with no fact joins the next piece with one, or the last one before a hard end.
        self.groups, self._group_of, self._words = [], [0] * len(pieces), {}
        pend, last = [], None
        for i, (ps, pe, hard) in enumerate(pieces):
            pend.append(i)
            if hard == "join":
                continue
            if nfacts[i]:
                self.groups.append([pieces[pend[0]][0], pe, sum(nfacts[j] for j in pend)])
                last = len(self.groups) - 1
                for j in pend:
                    self._group_of[j] = last
                pend = []
            if hard:
                if pend:
                    if last is None:
                        self.groups.append([pieces[pend[0]][0], pe, 0])
                        last = len(self.groups) - 1
                    else:
                        self.groups[last][1] = pe
                    for j in pend:
                        self._group_of[j] = last
                    pend = []
                last = None
        self._starts = starts

    def group(self, pos):
        """The clause at pos, as an index."""
        return self._group_of[self._bisect.bisect_right(self._starts, pos) - 1]

    def words(self, pos, own=()):
        """{key: word} of the clause at pos, less one copy of each key in own (the fact's own
        words), or {} when the clause holds more than CTX_FACTS facts."""
        g = self._group_of[self._bisect.bisect_right(self._starts, pos) - 1]
        start, end, count = self.groups[g]
        if count > CTX_FACTS:
            return {}
        got = self._words.get(g)
        if got is None:
            got = []
            prev = None
            for m in _CTX_TOK.finditer(self.text, start, end):
                w = m.group(0)
                k = ctx_key(w)
                if not k and len(w) == 1 and w.isupper() and prev and prev.group(0)[:1].isupper() \
                        and self.text[prev.end():m.start()] == " ":
                    # "Team A" and "Team B", "Plan B": a letter that names its subject.
                    k = prev.group(0).lower() + " " + w.lower()
                if k:
                    got.append((k, w))
                prev = m
            lo = self._bisect.bisect_left(self._extras, (start,))
            hi = self._bisect.bisect_left(self._extras, (end,))
            got += [(k, w) for _p, k, w in self._extras[lo:hi]]
            self._words[g] = got
        left = {}
        for k, _w in got:
            left[k] = left.get(k, 0) + 1
        for k in own:
            if k in left:
                left[k] -= 1
        out = {}
        for k, w in got:
            if left[k] > 0:
                out.setdefault(k, w)
        return out


@functools.lru_cache(maxsize=65536)
def ctx_key(w):
    """The key a clause word counts under, or None for a word that says nothing of a subject: a
    stop word, a number word, a sign, bound or direction word. A token with a digit ("Q1",
    "p99", "2026", "4.2") is kept as written, lower case."""
    lw = w.lower()
    if any(c.isdigit() for c in lw):
        return lw.replace(",", "")
    if len(w) >= 2 and w.isupper():
        return lw          # "US", "EU", "GA": a subject even when it spells a small word
    if w[:1].isupper() and lw in MONTHS:
        return lw          # "May", a month, not the verb
    if lw in TIME_SUBJECT:
        return lw          # "this quarter" and "last quarter" are two subjects
    if len(lw) < 2 or _stop_word(lw) or lw in WORD_NUMBERS or lw == "one" or lw in SIGN_WORDS \
            or lw in _CMP1 or lw in _CMP_WEAK or lw in _DIR_OF:
        return None
    return _count_stem(lw)


# A version, read as a number with every part a number has ("version 6.4 or later", "at least
# v3.2", "from version 6.3 to 6.4"): the word "version" or "ver." before it, a "v" glued to it, or
# "release" before a dotted number ("Release 7.2.0"; "Release 7" is a named release, see
# _NAMED_NUM). Its label is "version", which keeps a bare number, a product's number ("iOS 17")
# or another version.
_VERSION_BEFORE = re.compile(r"(?i)(?<![A-Za-z])(?:versions?|ver\.?)[ \t]+$")
_RELEASE_BEFORE = re.compile(r"(?i)(?<![A-Za-z])release[ \t]+$")
_V_GLUED = re.compile(r"(?<![\w.])[vV](\d+(?:\.\d+)*)\b")
VERSION_LABEL = ("version",)
# A product whose number is its version: "iOS 15", "macOS 14", "Android 13", "Python 3.10",
# "IE 11". A fixed list of common products, plus any camel-case name ("iOS", "macOS", "jQuery").
_PLATFORM = re.compile(r"(?<![A-Za-z])([a-z]+[A-Z][A-Za-z]*|Internet[ \t]+Explorer|Samsung[ \t]+Internet|"
                       r"Windows[ \t]+Server|SQL[ \t]+Server|IE|Android|Windows|Python|Java|Node|Chrome|"
                       r"Chromium|Firefox|Safari|Edge|Opera|Outlook|Postgres|PostgreSQL|MySQL|MongoDB|Mongo|"
                       r"Oracle|Ubuntu|Debian|Fedora|CentOS|RHEL|Linux|Kotlin|Swift|Xcode|Ruby|Rails|Rust|"
                       r"Scala|Elixir|Dart|Flutter|Electron|Unity|TypeScript|JavaScript|Kubernetes|Docker|"
                       r"Terraform|Jenkins|Gradle|Maven|Spring|Laravel|Symfony|Bootstrap|Webpack|React|"
                       r"Angular|Vue|Django|Excel|Office|PowerPoint|Go|PHP|Perl|Redis|Kafka|Spark|Hadoop|"
                       r"Cassandra|Elasticsearch|Nginx|Tomcat|Slack|Zoom|Jira|Confluence)[ \t]+$")


# A number that names its subject with the word before it: "Tier 2 includes Slack alerts" is
# tier 2, not 2 includes; "Phase 2", "Step 3", "Sprint 14", "Wave 1".
_NAMED_NUM = re.compile(r"(?i)(?<![A-Za-z])(tier|phase|step|sprint|wave|level|stage|milestone|release|sev|severity)"
                        r"[ \t]+$")


def _row_label(text, start):
    """The first cell of the table row holding the number at start, when it is in a later cell;
    "" otherwise."""
    _ls, before, whole = _line_before(text, start)
    if not whole or not before.lstrip().startswith("|"):
        return ""
    cells = before.split("|")
    return cells[1] if len(cells) >= 3 else ""


def _num_copy(n):
    c = object.__new__(Num)
    for k in Num.__slots__:
        setattr(c, k, getattr(n, k))
    c.ctx = dict(n.ctx)
    return c


def number_occurrences(text, after=False):
    """[Num] for each number fact of text, read once per text: one check reads the same text up
    to six times (lost and moved values, swaps). Each call gets its own copies, since callers
    add to a value's subject words."""
    return [_num_copy(n) for n in _number_occurrences_once(text, bool(after))]


def _number_occurrences(text, after=False):
    """[Num] for every number in text: digits, number words ("twenty-five"), and "one" when it
    counts a noun. after: the side being searched, which also reads a unit word among the next
    few words ("three to five weeks") and ordinal words ("third"). A version ("version 6.4",
    "v6.4", "Release 7.2.0") is a number too, labelled "version", with its bound and order."""
    text = LIST_MARKS.sub(lambda m: m.group(1) + " " * len(m.group(2)), text)
    extras = _blanked_facts(text)
    orig = text
    text = _fact_spans_blanked(text)
    found = _number_spans(text, after)
    clauses = _Clauses(text, [f[0] for f in found], extras=extras)
    out = []
    for start, end, val, cur, unit, pct, ord_, bare, sign in sorted(found, key=lambda f: f[0]):
        rate_at = head_at = end
        version = (start > 0 and text[start - 1] in "vV" and bare[:1] in "vV") or \
            bool(_VERSION_BEFORE.search(text, max(0, start - 12), start)) or \
            ("." in bare and bool(_RELEASE_BEFORE.search(text, max(0, start - 12), start)))
        platform = None if version else (_PLATFORM.search(text, max(0, start - 24), start) or
                                         _NAMED_NUM.search(text, max(0, start - 24), start))
        if not cur and not pct and _OF_BACK.search(text, max(0, start - 12), start) and any(
                q.val == val and q.words for q in out):
            # "Interviewed 8 admins. 6 of the 8 said": the 8 is the 8 admins again.
            continue
        words_ = () if platform or version else _head_words(text, end)
        if not words_ and not platform and not version:
            ofm = _OF_NUM.match(text, end)
            ref = re.search(r"\d[\d,.]*|[A-Za-z]+(?:-[a-z]+)?$", ofm.group(0).strip()) if ofm else None
            if ref:
                rv = num_value(ref.group(0)) if ref.group(0)[0].isdigit() else str(word_value(ref.group(0)))
                q = next((q for q in reversed(out) if q.val == rv and q.words), None)
                if q:
                    # "6 of the 8 said", after "8 admins": the 6 counts admins.
                    words_ = q.words
        trail = _CMP_TRAIL.match(text, end)
        if not words_ and trail and not platform and not version:
            # "5 or more seats", "10+ seats": the noun comes after the bound.
            head_at = trail.end()
            words_ = _head_words(text, head_at)
        if version:
            label, label_text = VERSION_LABEL, "version"
        elif platform:
            # "iOS 15", "Android 13": a version of the product named, never a count of the next
            # word ("drops iOS 15 support" is "drops support for iOS 15").
            label, label_text = (ctx_key(platform.group(1)) or platform.group(1).lower(),), platform.group(1)
        else:
            label, label_text = ((), "") if words_ else _label_words(orig, start)
        if not words_ and not version and not platform:
            # "3-5 weeks", "between 3 and 5 weeks", "Signups: 2,300 to 3,100 per month": the low end
            # takes the high end's unit and rate, with a label or without.
            rng = _RANGE_LOW.match(text, end)
            hi = VNUMBER.match(text, rng.start("hi")) if rng else None
            if hi:
                # Its unit, not its noun: "from 10 to 40 teams" may become "to 40 teams, from 10".
                unit = unit or strong_unit(hi)
                rate_at = _num_end(hi)
                if not pct and not cur and re.match(r"[0-9.,]*[ \t]*(?:%|percent\b|per[ \t]cent\b)",
                                                    text[rng.start("hi"):rng.start("hi") + 24], re.I):
                    # "from 8 to 11 percent" is "from 8% to 11%".
                    pct = True
        own_unit = unit
        if after and not unit and not _YEAR.fullmatch(bare) and not platform and not version:
            unit = _near_unit(text, start)
        if words_:
            run = _HYPHEN_HEAD.match(text, head_at) or _HEAD_RUN.match(text, head_at)
            # Shown with the word it counts, whole: "5% of workspaces", "6 Sev1 incidents".
            first = ""
            if run:
                for m_ in re.finditer(r"\S+", text[run.start(1):run.start(1) + 120]):
                    tok = m_.group(0).strip(".,;:!?()\"'’")
                    if _count_stem(re.sub(r"[^A-Za-z'’-].*$", "", tok) or tok) == words_[0]:
                        first = text[run.start(1):run.start(1) + m_.start()] + tok
                        break
                if not first and run.group(1).split():
                    first = run.group(1).split()[0]
                nxt = re.match(r"[ \t]+([A-Za-z]+)", text[run.start(1) + len(first):run.start(1) + len(first) + 20]) \
                    if first.lower() in _DAY_KIND else None
                if nxt and nxt.group(1).lower() in UNIT_CANON:
                    # "5 business days", not "5 business".
                    first += nxt.group(0)
            shown = (text[start:head_at] + ("-" if text[head_at:head_at + 1] == "-" else " ") + first
                     if first else bare)
        elif version:
            shown = bare if bare[:1] in "vV" else f"version {bare}"
        elif label:
            shown = f"{bare} ({label_text})"
        else:
            shown = bare
        parts, qstart = _num_parts(text, start, end, sign, rate_at, span=True)
        if parts[4]:
            # "$49 per seat per month" is shown whole: the rate is what changed.
            shown = text[start:_rate(text, rate_at, span=True)[1]]
        if qstart < start:
            # "fell 2 points", "at least 5 seats": the words that make it this fact.
            shown = text[qstart:start] + shown
        glued = start - 1 if version and bare[:1] in "vV" else start
        own = [ctx_key(w) for w in _CTX_TOK.findall(text[glued:end]) if any(c.isdigit() for c in w)]
        ctx = clauses.words(start, own)
        if label and not version and not platform:
            # A label names its value's subject, whatever its case: "- may: 1,410".
            ctx = dict(ctx)
            for k in label:
                ctx.setdefault(k, k)
        row = _row_label(orig, start)
        if row:
            # A table cell's subject is its row: "| Q1 2026 | $3.1M |", "| PAY-412 | 3 days |",
            # "| may | 1,410 |": every word of the first cell, a month in any case.
            ctx = dict(ctx)
            for k, w in _subject_toks(row, row=True):
                ctx.setdefault(k, w)
        soft = False
        line_label = bool(label) and not _row_label(orig, start) and bool(out) and \
            orig.rfind("\n", 0, start) < out[-1].pos and bool(out[-1].words)
        if not words_ and (not label or line_label) and not own_unit and not ord_ and not version and not platform and out:
            # "6 engineers in H1, 4 in H2": the noun of the number before it in its sentence,
            # unsaid. It counts as that noun against a number with one, and as none against a
            # number with none.
            q = out[-1]
            if q.words and q.words[0] not in TIME_SUBJECT and (q.cur, q.pct) == (cur, pct) and \
                    not _SENT_END.search(text, q.pos + len(q.bare), start):
                words_, soft = q.words, True
                if line_label:
                    label = ()
        out.append(Num(val, cur, unit, pct, ord_, words_, label, shown.strip(), bare, parts, ctx))
        out[-1].pos, out[-1].soft = start, soft
        out[-1].part = bool(_OF_NUM.match(text, end)) or bool(_OF_BEFORE.search(text, max(0, start - 12), start))
        if label and not out[-1].rate and (cur or pct):
            # "Monthly burn: $1.1M" is $1.1M per month ("Weekly active teams: 1,800" counts teams).
            per = {_PERIOD_ADV[w] for w in label_text.lower().split() if w in _PERIOD_ADV}
            if per:
                out[-1].rate = frozenset(per)
    _drop_companions(out, clauses)
    _long_sentence_ctx(text, out)
    return out


def _number_spans(text, after):
    """[(start, end, value, currency, unit, percent, ordinal, shown, sign)] for each number of text:
    digits, a version, a number word, "one", a frequency word and, on the after side, an
    ordinal word."""
    found = []

    def add(start, end, val, cur, unit, pct, ord_, bare, sign=""):
        found.append((start, end, val, cur, unit, pct, ord_, bare, sign))

    for m in VNUMBER.finditer(text):
        suf = m.group("suf")
        ord_ = bool(suf and suf.lower() in ORDINAL)
        add(m.start(), _num_end(m), _vvalue(m), cur_of(m), strong_unit(m), bool(m.group("pct")), ord_,
            text[m.start():_num_end(m)].strip(), m.group("sign"))
    for m in _V_GLUED.finditer(text):
        core = m.group(1)
        val = num_value(core) if re.fullmatch(NUM_CORE, core) else core
        add(m.start(1), m.end(), val, "", None, False, False, m.group(0))
    for m in WORD_NUM.finditer(text):
        nxt = re.match(r"[ \t]+([A-Za-z]+)", text[m.end():m.end() + 40])
        word = nxt.group(1).lower() if nxt else ""
        # "twenty-five percent" is 25%, as "25 percent" is.
        pc = re.match(r"[ \t]*(?:%|percent\b|per[ \t]cent\b)", text[m.end():m.end() + 12], re.I)
        end = m.end() + (pc.end() if pc else 0)
        add(m.start(), end, str(word_value(m.group(1))), CUR_WORD.get(word, ""),
            None if pc else UNIT_CANON.get(word), bool(pc), False, text[m.start():end])
    for m in ONE.finditer(text):
        prev = _WORDS.findall(text[max(0, m.start() - 20):m.start()])
        if prev and prev[-1].lower() in _ONE_NOT:
            continue
        if _ONE_OF.match(text, m.end()):
            continue    # "one of our identity servers" is "an identity server": no count
        if not _head_words(text, m.end()):
            continue
        add(m.start(), m.end(), "1", "", None, False, False, m.group(0))
    for m in FREQ_WORD.finditer(text):
        add(m.start(), m.end(), _freq_value(m), "", "x", False, False, m.group(0))
    if after:
        for m in ORDINAL_WORD.finditer(text):
            add(m.start(), m.end(), str(ORDINAL_WORDS[m.group(1).lower()]), "", None, False, True, m.group(0))
    return found



def _drop_companions(out, clauses):
    # A value's companion of its own kind in its clause is no subject: in "Activation: from 61% to
    # 58%" the 58% moves with the 61% when the row is traded, so it cannot tell the rows apart. A
    # year or a named number ("Tier 2", "Q1 2026") still can.
    comp = {}
    for n in out:
        if (n.words or n.cur or n.pct or n.role) and not _is_year(n) and n.label != VERSION_LABEL:
            g = clauses.group(n.pos)
            for w in _CTX_TOK.findall(n.bare):
                if _has_digit(w):
                    comp.setdefault((g, n.cur, n.pct), set()).add(ctx_key(w))
    for n in out:
        if not n.ctx:
            continue
        # Intersect from the small side: one clause may hold thousands of values.
        group = comp.get((clauses.group(n.pos), n.cur, n.pct))
        drop = {k for k in n.ctx if k in group} if group else set()
        if drop:
            drop -= {ctx_key(w) for w in _CTX_TOK.findall(n.bare) if _has_digit(w)}
        if drop:
            n.ctx = {k: w for k, w in n.ctx.items() if k not in drop}



_number_occurrences_once = _once(_number_occurrences)


_SENT_MAX = 400


def _long_sentence_ctx(text, out):
    """A sentence with too many values for its clause to name their subjects: "Revenue grew from
    $4.1M in 2026 to $6.0M in 2027, and customers from 210 to 330". Each value with no subject
    takes the sentence's words before it and the digits of its own piece (up to the next value
    that is not a year); a from/to value whose piece names no year takes the year of the value
    said in that place before it in the sentence."""
    import bisect  # noqa: PLC0415
    plain = sorted(n.pos for n in out if not _is_year(n))
    last_year = {}
    for n in out:
        if _is_year(n) or n.label == VERSION_LABEL:
            continue
        # A sentence, read only when it is of a sentence's length: a text with no stops is no one
        # sentence, and reading it whole for each value would take time in the square of its size.
        lo, hi = max(0, n.pos - _SENT_MAX), min(len(text), n.pos + _SENT_MAX)
        s = max(text.rfind("\n", lo, n.pos), text.rfind(". ", lo, n.pos), text.rfind("; ", lo, n.pos))
        e = min((k for k in (text.find(stop, n.pos, hi) for stop in ("\n", ". ", "; ")) if k >= 0), default=-1)
        if (s < 0 and lo > 0) or e < 0 and hi < len(text):
            continue
        s, e = s + 1, (e if e >= 0 else len(text))
        i = bisect.bisect_right(plain, n.pos)
        piece_end = min(e, plain[i]) if i < len(plain) else e
        piece = text[n.pos + len(n.bare):piece_end]
        years = {ctx_key(w): w for w in _CTX_TOK.findall(piece) if _YEAR.fullmatch(w)}
        key = (s, n.role)
        if years:
            last_year[key] = years
        elif n.role in ("from", "to") and key in last_year:
            years = last_year[key]
        if n.ctx:
            if years and not any(_YEAR.fullmatch(k or "") for k in n.ctx):
                n.ctx = {**n.ctx, **years}
            continue
        ctx = {ctx_key(w): w for w in _CTX_TOK.findall(text[s:n.pos])
               if not _has_digit(w) and not _stop_word(w.lower()) and ctx_key(w)}
        ctx.update(years)
        if ctx:
            n.ctx = ctx


# The low end of a range: "3-5", "3 to 5", "3 and 5" after "between".
_OF_BACK = re.compile(r"(?i)\bof[ \t]+the[ \t]+$")
_OF_BEFORE = re.compile(r"(?i)\bof[ \t]+(?:the[ \t]+)?$")
_RANGE_LOW = re.compile(r"[ \t]*(?:[-–]|to|and)[ \t]*(?P<hi>[$€£¥]?\d[\d,.]*)", re.I)


# A date's or an id's own parts: a bound ("before March 3", "on or before March 3", "March 3 or
# later", "no later than March 3") and its end of a span ("from March 3 to March 10", "from
# ENG-2041 to ENG-2056"). "by", "until", "through" and "since" are weak bounds: "ships by March
# 3" may become "ships March 3", but not "ships after March 3".
_MARK3 = {("on", "or", "before"): "le", ("on", "or", "after"): "ge", ("no", "later", "than"): "le",
          ("no", "earlier", "than"): "ge", ("not", "later", "than"): "le", ("not", "earlier", "than"): "ge"}
_MARK2 = {("prior", "to"): "lt", ("earlier", "than"): "lt", ("later", "than"): "gt", ("up", "to"): "le",
          ("starting", "from"): "ge"}
_MARK1 = {"before": ("lt", False), "after": ("gt", False), "by": ("le", True), "until": ("le", True),
          "till": ("le", True), "through": ("le", True), "thru": ("le", True), "since": ("ge", True)}
_MARK_TRAIL = re.compile(r"[ \t]+(?:or|and)[ \t]+(?:(earlier|before|sooner|prior)|(later|after|beyond))\b|"
                         r"[ \t]+(onwards?)\b", re.I)
_MARK_TO = re.compile(r"[ \t]*(?:to|through|thru|until|till|[-\u2013])[ \t]*", re.I)


def _mark_parts(text, start, end, starts, bounds=True):
    """((sign, dir, bound, weak, rate, role), shown start, shown end) of the date or id at
    text[start:end]; starts: where the other dates or ids of text start, for "from X to Y"."""
    off = max(0, start - 32)
    seg = text[off:start]
    cut = None
    for cut in _PREV_STOP.finditer(seg):
        pass
    toks = list(_PREV_TOK.finditer(text, off + (cut.end() if cut else 0), start))
    prev = [m.group(0).lower() for m in toks]
    cmp_, weak, used, tail = "", False, 0, end
    if bounds:
        if tuple(prev[-3:]) in _MARK3:
            cmp_, used = _MARK3[tuple(prev[-3:])], 3
        elif tuple(prev[-2:]) in _MARK2:
            cmp_, used = _MARK2[tuple(prev[-2:])], 2
        elif prev and prev[-1] in _MARK1:
            (cmp_, weak), used = _MARK1[prev[-1]], 1
        tr = _MARK_TRAIL.match(text, end)
        if tr and (not cmp_ or weak):
            cmp_, weak, tail = ("le" if tr.group(1) else "ge"), False, tr.end()
    role = ""
    if prev and prev[-1] == "from" and not cmp_:
        role, used = "from", max(used, 1)
    elif prev and prev[-1] == "to" and not cmp_:
        role, used = "to", max(used, 1)
    else:
        to = _MARK_TO.match(text, end)
        if to and to.end() in starts:
            role = "from"
    return ("", "", cmp_, weak, frozenset(), role), (toks[-used].start() if used else start), tail


def _mark_side(x):
    if x.cmp in ("lt", "le"):
        return "up"
    if x.cmp in ("gt", "ge"):
        return "low"
    return {"from": "low", "to": "up"}.get(x.role, "")


def _mark_ok(b, a, dropped=True):
    """a keeps the bound and span end of the date or id b: no side turned ("before" to "after",
    "from" to "until"), and no strong bound gone or new, unless the other side has a weak one.
    dropped=False lets a drop a bound (the added check: a dropped bound adds no fact)."""
    sb, sa = _mark_side(b), _mark_side(a)
    if sb and sa and sb != sa:
        return False
    if b.role and a.role and b.role != a.role:
        return False
    pairs = ((b, a), (a, b)) if dropped else ((a, b),)
    for x, y in pairs:
        if x.cmp and not x.weak and x.cmp != y.cmp and not (y.cmp and y.weak):
            return False
    return True


def date_occurrences(text):
    """[Num-like] for every date in text: val is its candidate (y, m, d) values, ctx the words of
    its clause, for telling apart two dates swapped between two subjects; its parts its bound and
    span end (see _mark_parts)."""
    blanked = text
    hits = date_hits(text)
    if hits:
        blanked = _blank_spans(text, [(a, b) for a, b, _r, _c in hits])
    clauses = _Clauses(blanked, [h[0] for h in hits] + [m.start() for m in VNUMBER.finditer(blanked)],
                       rows=True)
    out = []
    starts = {h[0] for h in hits}
    for a, b, raw, cands in hits:
        parts, qs, qe = _mark_parts(text, a, b, starts)
        n = Num(tuple(cands), "", None, False, False, (), (), text[qs:qe], raw, parts)
        n.ctx, n.pos = clauses.words(a), a
        out.append(n)
    return out


_BARE_YEAR = re.compile(r"(?<![\w$\u20ac\u00a3\u00a5.,-])(?:19|20)\d\d(?![\w%.,]|-\d)")


def period_occurrences(text):
    """[Num-like] for every quarter, half or year standing alone ("Q3", "Q3 2027", "H1", "2024"),
    with its bound: "before Q3" is not "in Q3", "before 2024" is not "in 2024". A full date is
    read by date_occurrences."""
    hits = [(m.start(), m.end(), m.group(0)) for m in QUARTER.finditer(text)]
    spans = [(a, b) for a, b, _r in hits] + [(a, b) for a, b, _r, _c in date_hits(text)]
    blanked = _blank_spans(text, spans) if spans else text
    hits += [(m.start(), m.end(), m.group(0)) for m in _BARE_YEAR.finditer(blanked)]
    starts = {h[0] for h in hits}
    out = []
    for a, b, raw in sorted(hits):
        parts, qs, qe = _mark_parts(text, a, b, starts)
        val = re.sub(r"[\s']", "", raw).upper()
        n = Num(val, "", None, False, False, (), (), text[qs:qe], raw, parts)
        n.pos = a
        out.append(n)
    return out


def id_occurrences(text):
    """[Num-like] for every id in text ("ENG-2041"), with its span end: "from ENG-2041 to
    ENG-2056". An id has no bound: "after ENG-2041" is an order of work, said in words."""
    hits = list(TICKET.finditer(text))
    starts = {m.start() for m in hits}
    out = []
    for m in hits:
        parts, qs, qe = _mark_parts(text, m.start(), m.end(), starts, bounds=False)
        n = Num(m.group(0), "", None, False, False, (), (), text[qs:qe], m.group(0), parts)
        n.pos = m.start()
        out.append(n)
    return out


def _mark_changes(bocc, aocc, same, keys=lambda o: (o.val,)):
    """[(shown, raw)] for each date or id of bocc whose value aocc keeps but none with its bound
    and span end: "on or before March 3" cut to "on March 3", "from March 3 to March 10" turned
    into "from March 10 to March 3". keys(o): values two occurrences that are the same must
    share (a date's months), so each one is compared only with those, not with every other."""
    out, seen = [], set()
    # One of each value and parts: a long list of one date stays linear.
    aocc = list(_mark_uniq(aocc).values())
    index = {}
    for i, a in enumerate(aocc):
        for k in keys(a):
            index.setdefault(k, []).append(i)
    for b in _mark_uniq(bocc).values():
        near = sorted({i for k in keys(b) for i in index.get(k, ())})
        cands = [aocc[i] for i in near if same(b, aocc[i])]
        if not (b.cmp or b.role) and not any(a.cmp or a.role for a in cands):
            continue
        if cands and not any(_mark_ok(b, a) for a in cands) and b.shown not in seen:
            seen.add(b.shown)
            to = next((a.shown for a in cands if a.shown != a.bare), cands[0].shown)
            out.append((f"{b.shown} (now {to})", b.bare))
    return out


def _mark_uniq(occ):
    """{(value, bound, weak, span end): first occurrence} of the dates or ids in occ."""
    out = {}
    for o in occ:
        out.setdefault((o.val, o.cmp, o.weak, o.role), o)
    return out


_ALNUM_RUN = re.compile(r"[A-Za-z0-9]+")


def _word_hits(text, names):
    """[(start, name)] for each place a name of names stands in text as whole words. One pass
    over the text's words, not one search of the whole text per name: a long table holds a name
    per row, and a search per name made that quadratic."""
    starts = {}
    for m in _ALNUM_RUN.finditer(text):
        starts.setdefault(m.group(0), []).append(m.start())
    hits = []
    for nm in names:
        first = _ALNUM_RUN.match(nm)
        if not first:
            hits += [(m.start(), nm) for m in
                     re.finditer(r"(?<![A-Za-z0-9])" + re.escape(nm) + r"(?![A-Za-z0-9])", text)]
            continue
        tail = len(nm)
        for p in starts.get(first.group(0), ()):
            if text.startswith(nm, p) and not (p + tail < len(text) and text[p + tail].isascii()
                                               and text[p + tail].isalnum()):
                hits.append((p, nm))
    return hits


_LISTED = re.compile(r"[ \t]*(?:,[ \t]*(?:and[ \t]+|or[ \t]+)?|and[ \t]+|or[ \t]+|&[ \t]*|/[ \t]*)")


def name_occurrences(text, names):
    """[Num-like] for each place a name of names stands in text: val is the name, ctx the words of
    its clause (a table row is one), for telling apart two names traded between two subjects:
    "Priya owns billing and Marco owns search" with the two owners traded."""
    hits = _word_hits(text, names)
    if not hits or len(hits) > 2000:
        return []
    # A name inside a longer one is that name, not a fact of its own: "Audit Logs" in a row is
    # one fact, not three ("Audit", "Logs"), so the row still has few enough facts to read its
    # subject.
    hits.sort(key=lambda h: (h[0], -len(h[1])))
    kept, reach = [], -1
    for p, nm in hits:
        if p + len(nm) <= reach:
            continue
        kept.append((p, nm))
        reach = max(reach, p + len(nm))
    hits = kept
    # An id is one subject word, "CORE-77", not a name "CORE" and a number 77.
    ids = [(m.start(), m.end(), m.group(0)) for m in TICKET.finditer(text)]
    if ids:
        hits = [(p, nm) for p, nm in hits if not any(a <= p < b for a, b, _i in ids)]
        if not hits:
            return []
    dh = date_hits(text)
    blanked = _blank_spans(text, [(a, b) for a, b, _r, _c in dh] + [(a, b) for a, b, _i in ids])
    clauses = _Clauses(blanked, [p for p, _n in hits], rows=True,
                       extras=[(a, i.lower(), i) for a, _b, i in ids], join_names=True)
    subj = {ctx_key(m.group(1)) for m in _SUBJECT_NUM.finditer(blanked)}
    # Names listed together ("Lucia and Dev own billing") share a subject; neither is the
    # other's, so one that moves does not make the one that stayed read as moved.
    listed = {}
    for (p1, n1), (p2, n2) in zip(hits, hits[1:]):
        if _LISTED.fullmatch(text, p1 + len(n1), p2):
            listed.setdefault(p1, set()).update(ctx_key(w) for w in _CTX_TOK.findall(n2))
            listed.setdefault(p2, set()).update(ctx_key(w) for w in _CTX_TOK.findall(n1))
    out = []
    for p, nm in hits:
        n = Num(nm, "", None, False, False, (), (), nm, nm)
        # Its subject is said in words, a version, year, quarter or tier included ("Version 3.1
        # adds SSO"); a date or a value moved with it is that fact's own loss.
        ctx = clauses.words(p, [ctx_key(w) for w in _CTX_TOK.findall(nm)])
        for k in listed.get(p, ()):
            ctx.pop(k, None)
        row = {k for k, _w in _subject_toks(_row_label(text, p))}
        n.ctx, n.pos = {k: w for k, w in ctx.items() if not any(c.isdigit() for c in k) or k in subj
                        or k in row or any(c.isalpha() for c in k) or _YEAR.fullmatch(k)}, p
        out.append(n)
    return out


# A number that names a subject rather than counts one: "version 3.1", "release 2.4", "tier 1".
_SUBJECT_NUM = re.compile(r"(?i)\b(?:version|release|tier|phase|stage|level|wave|sprint|milestone|step|round|sev|severity|"
                          r"day|week|plan|api|v)[ \t]*(\d+(?:\.\d+)*)\b")


_PERIOD_NAME = re.compile(r"Q[1-4]|H[12]|FY\d{0,4}")


def name_swaps(before, after, names):
    """[(b, q)] for each name of BEFORE traded with another name between two subjects."""
    if before == after:
        return []     # the same text holds every fact in its place
    bn = _off_rows(name_occurrences(before, names), _shared_rows(before, after))
    if not bn:
        return []
    an = name_occurrences(after, {n.val for n in bn})
    by = {}
    for a in an:
        by.setdefault(a.val, []).append(a)
    # A quarter or half ("Q2") trades with a quarter, not with a product name; and when two
    # names traded between quarters, the quarters are not reported as traded too.
    out = _swaps(bn, lambda b: by.get(b.val, ()), lambda b, a: a.val == b.val,
                 lambda b, q: b.val != q.val and b.val not in q.val and q.val not in b.val
                 and bool(_PERIOD_NAME.fullmatch(b.val)) == bool(_PERIOD_NAME.fullmatch(q.val)))
    named = [x for x in out if not _PERIOD_NAME.fullmatch(x[0].val)]
    return named or out


def _in(stem, words_):
    return any(_same_unit(stem, w) for w in words_)


def _word_in(stem, ctx):
    """stem, or its plural or singular, is among the words of ctx: "ad" and "ads"."""
    return any(_same_unit(stem, w) or w.rstrip("s") == stem.rstrip("s") for w in ctx)


def _rate_ok(b, a):
    """b's rate is kept by a's: the same periods ("per month"), and each other rate either in the
    other's rate or among its clause's words ("12,400 rows per run" and "Each run writes 12,400
    rows")."""
    return any(_rate_forms_ok(fb, b.ctx, fa, a.ctx) for fb in _rate_forms(b.rate) for fa in _rate_forms(a.rate))


def _rate_forms_ok(rb, cb, ra, ca):
    for x, y, cy in ((rb, ra, ca), (ra, rb, cb)):
        for r in x - y:
            if r in _PERIODS or r in _PERIOD_WORDS.values() or r.startswith("bill:") or not _word_in(r, cy):
                return False
    return True


_YEAR = re.compile(r"(?:19|20)\d\d")


def _is_year(n):
    return (_YEAR.fullmatch(n.bare or "") is not None and not (n.cur or n.pct or n.unit or n.ord or n.sign))


def _num_match(b, a, value=True, parts=True, noun=True, solid=False):
    """Can the after number a keep the before fact b? The same value, currency, percent, ordinal,
    sign, direction, bound, rate and order; the same unit when b has one; else the same thing
    counted (see the section note). A year keeps a year whatever words follow it ("in Q2 2026"
    and "Q2 2026 revenue"). value=False asks the same of two numbers whatever their values,
    parts=False whatever their sign, direction, bound and order, noun=False whatever they count."""
    if value and a.val != b.val:
        return False
    if (a.cur, a.pct, a.ord) != (b.cur, b.pct, b.ord) or not _rate_ok(b, a):
        return False
    if parts and (not _sign_ok(b, a) or not _cmp_ok(b, a) or not _role_ok(b, a, solid)):
        return False
    if b.unit:
        # "3 days, down from 9": the 9 counts the days it does not repeat.
        return a.unit == b.unit or (a.soft and not a.unit and a.words == b.words)
    if solid and not b.words:
        # The gate: a value read with a label or no noun is kept by the same value anywhere. Its
        # label says where it stands, which the warnings check.
        return True
    if not noun or (_is_year(b) and _is_year(a)):
        return True
    bw, aw = b.words or b.label, a.words or a.label
    if not bw and not aw:
        return True
    if (b.soft and not a.words) or (a.soft and not b.words):
        return True
    if VERSION_LABEL in (b.label, a.label):
        # "version 6.4" keeps "6.4", "v6.4", "iOS 6.4" and "6.4 adds": a version counts nothing,
        # so the words after the other number are no noun it lost. Its subject is its clause's.
        ver, other = (b, a) if b.label == VERSION_LABEL else (a, b)
        if ver.words or other.unit:
            return False
        return other.words or not other.label or other.label == VERSION_LABEL or (
            len(other.label) == 1 and not _has_digit(other.label[0]))
    if not bw or not aw:
        # A "Label: N" line and a sentence with no noun after N: "Budget: $120,000" keeps "The
        # budget is $120,000." when the label's words are in the sentence; a label's digits
        # ("Q1 2026") must all be there.
        lab, other = (b, a) if b.label and not b.words else (a, b)
        if lab.label and not lab.words and not other.words and not other.label:
            digits = [w for w in lab.label if _has_digit(w)]
            letters = [w for w in lab.label if not _has_digit(w)]
            if not all(w in other.ctx for w in digits):
                return False
            # "Rollout: 5% of workspaces on Dec 8, 25% on Dec 15": the 25% shares its own clause's
            # subject ("Dec 15") with the sentence's 25%, if not the label's word.
            return (not letters or bool(digits) or any(_word_in(w, other.ctx) for w in letters)
                    or bool(set(lab.ctx) & set(other.ctx)))
        if lab.label and not lab.words and other.words:
            # A table cell under a column header that names its noun: "| Starter | 3 |" under
            # "| Tier | Projects |" keeps "3 projects".
            return _in(other.words[0], lab.label) and all(
                w in other.ctx for w in lab.label if _has_digit(w))
        # "burn rate of $1.1M per month" and "$1.1M monthly burn": the noun one side puts after
        # the number, the other says in the number's own clause.
        for x, y in ((b, a), (a, b)):
            if not x.words and not x.label and y.words and _word_in(y.words[0], x.ctx):
                return True
        return False
    db, da = {w for w in bw if _has_digit(w)}, {w for w in aw if _has_digit(w)}
    if db and da and db != da:
        return False
    if _in(aw[0], bw) or _in(bw[0], aw):
        return True
    if b.label and a.label and not b.words and not a.words:
        # A table row with its header, "| Business | 99.9% |" under "| Plan | Uptime SLA |", and
        # a line "Business plan uptime SLA: 99.9%": every word of one label is in the other's
        # label or clause, other words allowed between them.
        return any(all(_word_in(w, set(y.label) | set(y.ctx)) for w in x.label if not _has_digit(w))
                   for x, y in ((b, a), (a, b)))
    return False


def _has_digit(w):
    return any(c.isdigit() for c in w)


def _shared_rows(before, after):
    """[(start, end)] of the lines of before whose row label after also holds: their values are
    checked by row_changes, cell by cell, not by word overlap."""
    if "|" not in before and ":" not in before:
        return []
    br = labelled_rows(before)
    if not br:
        return []
    ar = labelled_rows(after)
    out = []
    for k, (_l, _c, at, _h) in br.items():
        if k in ar:
            e = before.find("\n", at)
            out.append((at, len(before) if e < 0 else e))
    return sorted(out)


def _off_rows(occ, spans):
    if not spans:
        return occ
    import bisect  # noqa: PLC0415
    starts = [a for a, _b in spans]

    def inside(p):
        i = bisect.bisect_right(starts, p) - 1
        return i >= 0 and p < spans[i][1]
    return [o for o in occ if not inside(o.pos)]


def _swaps(bocc, cands, same, comparable, kind=lambda b: None):
    """[(b, q)] for each before fact b swapped with another before fact q of the same kind: every
    after fact that keeps b sits with q's own words and none of b's, and every one that keeps q
    sits with b's and none of q's. "Onboarding takes 14 days and review takes 3 days" turned into
    "Onboarding takes 3 days and review takes 14 days". A fact whose clause holds no word of its
    own (a table cell, a long list) is never called swapped. kind(b): facts comparable() can only
    pair when they share it (a number's currency, percent and ordinal), so only those are tried."""
    uniq = {}
    for b in bocc:
        if b.ctx:
            uniq.setdefault((b.key(), frozenset(b.ctx)), b)
    items = list(uniq.values())
    if len(items) < 2 or len(items) > 400:
        return []
    keepers = [[a for a in cands(b) if same(b, a)] for b in items]
    groups = {}
    for j, q in enumerate(items):
        groups.setdefault(kind(q), []).append(j)
    out = []
    for i, b in enumerate(items):
        if not keepers[i]:
            continue
        for j in groups[kind(b)]:
            q = items[j]
            if i == j or not keepers[j] or not comparable(b, q):
                continue
            dbq, dqb = b.ctx.keys() - q.ctx.keys(), q.ctx.keys() - b.ctx.keys()
            if not dbq or not dqb:
                continue
            # Each keeper sits with a word only the other had and has lost one only its own had:
            # "Guided setup and template gallery ship in Q1; upgrade prompts ship in Q2" with
            # guided setup moved to Q2 is a trade, though "template gallery" stays with Q1.
            if all(a.ctx.keys() & dqb and not dbq <= a.ctx.keys() for a in keepers[i]) and \
                    all(a.ctx.keys() & dbq and not dqb <= a.ctx.keys() for a in keepers[j]):
                out.append((b, q))
                break
    return out


def _max_match(bcls, acls, solid=False):
    """How many of each before class [rep, count] the after classes keep, one to one: a max flow
    from the before classes to the after classes they can match. Equal numbers form one class, so
    the graph stays small even on a long table. The flow starts from each class kept as it was
    (the same key on both sides), and only what is left is searched, by augmenting paths; a
    class's matches are read only when a path reaches it, so a long table with one value
    repeated in every row (a quarter and year column) stays linear, not quadratic."""
    import collections  # noqa: PLC0415
    left = [n for _rep, n in bcls]        # what each before class still needs
    right = [m for _rep, m in acls]       # what each after class can still give
    users = {}                            # after class -> {before class: units it gives it}
    by_key = {}
    for j, (arep, _m) in enumerate(acls):
        by_key.setdefault(arep.key(), []).append(j)
    for i, (rep, _n) in enumerate(bcls):
        for j in by_key.get(rep.key(), ()):
            if left[i] and right[j] and _num_match(rep, acls[j][0], solid=solid):
                f = min(left[i], right[j])
                left[i] -= f
                right[j] -= f
                users.setdefault(j, {})[i] = users.get(j, {}).get(i, 0) + f
    nbrs = {}

    def matches(i):
        if i not in nbrs:
            nbrs[i] = [j for j, (arep, _m) in enumerate(acls) if _num_match(bcls[i][0], arep, solid=solid)]
        return nbrs[i]

    while True:
        starts = [i for i in range(len(bcls)) if left[i] > 0]
        if not starts:
            break
        prev_b = {i: None for i in starts}
        prev_a, end = {}, None
        queue = collections.deque(starts)
        while queue and end is None:
            i = queue.popleft()
            for j in matches(i):
                if j in prev_a:
                    continue
                prev_a[j] = i
                if right[j] > 0:
                    end = j
                    break
                for i2, f in users.get(j, {}).items():
                    if f > 0 and i2 not in prev_b:
                        prev_b[i2] = j
                        queue.append(i2)
        if end is None:
            break
        # Walk the path back: forward edges i -> j, and reverse edges (i takes back units it gave j).
        steps, j = [], end
        while True:
            i = prev_a[j]
            steps.append((i, j, 1))
            back = prev_b[i]
            if back is None:
                first = i
                break
            steps.append((i, back, -1))
            j = back
        amount = min([left[first], right[end]] + [users[jj][ii] for ii, jj, s in steps if s < 0])
        for ii, jj, s in steps:
            users.setdefault(jj, {})[ii] = users.get(jj, {}).get(ii, 0) + s * amount
        left[first] -= amount
        right[end] -= amount
    return [n - left[i] for i, (_rep, n) in enumerate(bcls)]


def _class_add(classes, n):
    """Add n to its class [rep, count]; the rep carries the words of every member's clause."""
    c = classes.get(n.key())
    if c is None:
        rep = Num(n.val, n.cur, n.unit, n.pct, n.ord, n.words, n.label, n.shown, n.bare,
                  (n.sign, n.dir, n.cmp, n.weak, n.rate, n.role), dict(n.ctx))
        rep.soft = n.soft
        classes[n.key()] = [rep, 1]
        return
    c[0].ctx.update(n.ctx)
    c[1] += 1


def _bare(n):
    """A number that says nothing of what it counts: no noun, label, unit or rate."""
    return not (n.words or n.label or n.unit or n.rate)


def _swap_keeps(b, a):
    """An after number that keeps b for the swap check: its value, sign, bound, rate, order and
    unit; what it counts may be reworded, its clause tells its subject."""
    return _num_match(b, a, noun=False)


_DAY_KIND = {"business", "working", "calendar", "work"}


def _time_unit(n):
    """A number's unit, with "5 business days" and "3 working days" read as days: a trade between
    them and "2 weeks" moves the values whatever the units."""
    if n.unit:
        return n.unit
    if len(n.words) >= 2 and n.words[0] in _DAY_KIND:
        return UNIT_CANON.get(n.words[1]) or UNIT_CANON.get(n.words[1] + "s")
    return None


def _num_kind(n):
    """What two numbers must share for _swap_pair to call them one kind."""
    return n.cur, n.pct, n.ord


def _swap_pair(b, q):
    """Two before numbers that may be traded: of one kind, with another value or direction
    ("up 9%" and "down 9%"). Of one kind means the same currency, percent and unit, and, when
    both count a noun, the same noun; a row label is a subject, not a kind ("| Enterprise | 1.1% |"
    and "| SMB | 3.4% |" may be traded)."""
    if b.key() == q.key() or (b.val == q.val and _effective_dir(b) == _effective_dir(q)):
        return False
    if b.part or q.part:
        # "6 of the 8": a part and its whole, said in any order.
        return False
    bu, qu = _time_unit(b), _time_unit(q)
    if bu and qu and (bu, b.words) != (qu, q.words) and (b.cur, b.pct, b.ord) == (q.cur, q.pct, q.ord):
        # "Onboarding takes 2 weeks and review takes 3 days": a trade whatever the units, each
        # value moving with its own unit.
        return True
    if not _num_match(b, q, value=False, parts=False, noun=False):
        return False
    if b.words and q.words:
        return _in(b.words[0], q.words) or _in(q.words[0], b.words)
    # One with a noun and one without: "10% of users on June 3 and 50% on June 10".
    return True


def lost_numbers(before, after, swaps=True, solid=False):
    """[(shown, bare)] for each number fact of BEFORE that no number of AFTER keeps, matched one to
    one, and for each one swapped with another between two subjects. A fact said n times that
    AFTER keeps fewer times is shown with how many went."""
    if before == after:
        return []     # the same text holds every fact in its place
    bnums, anums = number_occurrences(before), number_occurrences(after, after=True)
    bclasses, aclasses = {}, {}
    for n in bnums:
        _class_add(bclasses, n)
    for n in anums:
        _class_add(aclasses.setdefault(n.val, {}), n)
    by_val = {}
    for k, c in bclasses.items():
        by_val.setdefault(k[0], []).append(c)
    out, lost = [], set()
    for val, bcls in by_val.items():
        acls = list(aclasses.get(val, {}).values())
        kept = _max_match(bcls, acls, solid) if acls else [0] * len(bcls)
        if len(bcls) == 1 and kept[0] < bcls[0][1] and _bare(bcls[0][0]):
            # "from 22% to 35%" written "22% to 35% of teams": a value with no noun or label that
            # gains one is kept, when it is the only copy of that value in play on both sides.
            spare = [a for a, m in acls for _i in range(m) if not a.label and _num_match(bcls[0][0], a, noun=False, solid=solid)]
            if len(spare) == sum(m for _a, m in acls) and len(spare) >= bcls[0][1]:
                kept = [bcls[0][1]]
        if _YEAR.fullmatch(val) and acls:
            # A year is not one to one: "A ships in Q1 2028. B also ships in Q1 2028." said as
            # "A and B ship in Q1 2028" keeps the date of both; each name is checked on its own.
            kept = [n if not (rep.words or rep.unit or rep.cur or rep.pct) else k
                    for (rep, n), k in zip(bcls, kept)]
        for (rep, n), k in zip(bcls, kept):
            if k < n:
                lost.add(rep.key())
                out.append((rep.shown if n == 1 else f"{rep.shown} ({n - k} of {n} gone)", rep.bare))
    by_aval = {}
    for a in anums:
        by_aval.setdefault(a.val, []).append(a)
    swapped = _swaps(_off_rows([b for b in bnums if b.key() not in lost], _shared_rows(before, after)),
                     lambda b: by_aval.get(b.val, ()), _swap_keeps, _swap_pair, _num_kind) if swaps else []
    for b, q in swapped:
        out.append((f"{b.shown} (swapped with {q.shown})", b.bare))
    return out


def swap_keepers(before, after, names=frozenset()):
    """[(kind, a, b, q)]: each number, date or name a of AFTER that keeps a fact b of BEFORE which
    AFTER swapped with q (see _swaps). The added-fact check reads the sources as BEFORE."""
    if before == after:
        return []     # the same text holds every fact in its place
    out = []
    rows = _shared_rows(before, after)
    bn, an = _off_rows(number_occurrences(before), rows), number_occurrences(after, after=True)
    by_val = {}
    for a in an:
        by_val.setdefault(a.val, []).append(a)
    for b, q in _swaps(bn, lambda b: by_val.get(b.val, ()), _swap_keeps, _swap_pair, _num_kind):
        out += [("number", a, b, q) for a in by_val.get(b.val, ()) if _swap_keeps(b, a)]
    if names:
        an = name_occurrences(after, names)
        for b, q in name_swaps(before, after, names):
            out += [("name", a, b, q) for a in an if a.val == b.val]
    bd, ad = _off_rows(date_occurrences(before), rows), date_occurrences(after)
    for b, q in _swaps(bd, lambda b: ad, lambda b, a: date_ok(b.val, a.val),
                       lambda b, q: not date_ok(b.val, q.val)):
        out += [("date", a, b, q) for a in ad if date_ok(b.val, a.val)]
    return out


def lost_dates(before, after):
    """[(shown, raw)] for each date of BEFORE swapped with another between two subjects:
    "API freeze: May 4" and "Code freeze: May 18" with the two dates traded. A date gone or
    changed is caught by the date facts themselves."""
    if before == after:
        return []     # the same text holds every fact in its place
    bd, ad = date_occurrences(before), date_occurrences(after)
    swapped = _swaps(_off_rows(bd, _shared_rows(before, after)), lambda b: ad, lambda b, a: date_ok(b.val, a.val),
                     lambda b, q: not date_ok(b.val, q.val))
    return [(f"{b.bare} (swapped with {q.bare})", b.bare) for b, q in swapped] + \
        _mark_changes(bd, ad, lambda b, a: date_ok(b.val, a.val), lambda o: {m for _y, m, _d in o.val}) + \
        _mark_changes(period_occurrences(before), period_occurrences(after), lambda b, a: a.val == b.val)


def lost_id_parts(before, after):
    """[(shown, raw)] for each id of BEFORE whose place in a "from X to Y" span AFTER turned."""
    if before == after:
        return []     # the same text holds every fact in its place
    return _mark_changes(id_occurrences(before), id_occurrences(after), lambda b, a: a.val == b.val)


NAME_TOKENS = re.compile(r"[A-Za-z0-9]+(?: [A-Za-z0-9]+)*")
_VERSION_WORD = re.compile(r"(?i)\bversion[ \t]+(\d+(?:\.\d+)*)\b")
_DOTTED = re.compile(r"(?<![\w.])v?(\d+\.\d+\.\d+(?:\.\d+)*)(?![\w]|\.\d)")


class AfterIndex:
    """The after text read once, so each fact is a set lookup. Searching the whole text once per
    fact was quadratic on a long table of numbers."""

    def __init__(self, after_n, longest_name=1):
        self.text = after_n
        self.names, self.lower_names = set(), set()
        n = max(1, min(longest_name, 12))
        for run in NAME_TOKENS.finditer(after_n):
            toks = run.group(0).split(" ")
            for i in range(len(toks)):
                for j in range(i + 1, min(len(toks), i + n) + 1):
                    self.names.add(" ".join(toks[i:j]))
            self.lower_names.update(t.lower() for t in toks)
        self.tokens = {}
        for kind in ("id", "date", "version", "percentile"):
            rx = dict(FACTS)[kind]
            self.tokens[kind] = {x.group(0).strip().lower() for x in rx.finditer(after_n)}
        # "Version 2.1" keeps "v2.1".
        self.tokens["version"] |= {"v" + x.group(1) for x in _VERSION_WORD.finditer(after_n)}
        # A release number of three parts or more is a version without the word: "4.8.1".
        self.tokens["version"] |= {"v" + x.group(1) for x in _DOTTED.finditer(after_n)}
        # Dates by value, as the added-fact check reads them: "3 March 2026" and "2026-03-03"
        # keep "March 3, 2026".
        self.dates = set()
        for h in date_hits(after_n):
            self.dates.update(h[3])

    def present(self, kind, value):
        if kind == "name" and _weekday(value) is None and str(value).lower().endswith("s") \
                and _weekday(str(value)[:-1]) is not None:
            # "on Fridays" and "Friday deploys": one weekday, said as a plural.
            value = str(value)[:-1]
        if kind == "name" and _weekday(value) is not None:
            # "Thursday" kept as "Thu", "Monday through Friday" as "Mon to Fri".
            return any(re.search(r"(?i)(?<![A-Za-z])" + re.escape(w) + r"s?\.?(?![A-Za-z])", self.text)
                       for w in WEEKDAYS[_weekday(value)])
        return self._present(kind, value)

    def _present(self, kind, value):
        """Is this fact in the after text? A name must stand as its own token: "EU" inside "EUR"
        is not the same fact. A one-word name may change case: "Ship it" can become "we ship". A
        date may change its form. Numbers are matched one to one by lost_numbers()."""
        v = _norm(value)
        if kind == "version":
            vw = _VERSION_WORD.fullmatch(v)
            v = "v" + vw.group(1) if vw else v
        if kind == "date":
            hits = date_hits(v)
            if hits and date_ok(hits[0][3], self.dates):
                return True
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
_CLAUSE_KEEP = re.compile(r"([.,;:!?()\[\]\n]|\s(?:but|and|or|nor|while|whereas|although)\s)")


# Past forms that no ending rule reads back to their verb: "did not send" and "sent" are one
# claim. Only verbs a negation flip is likely to turn on.
_IRREGULAR = {
    "ran": "run", "sent": "send", "built": "build", "made": "make", "took": "take", "taken": "take",
    "kept": "keep", "left": "leave", "went": "go", "gone": "go", "goes": "go", "using": "use", "aging": "age", "owing": "owe", "came": "come", "got": "get",
    "gotten": "get", "gave": "give", "given": "give", "held": "hold", "met": "meet", "paid": "pay",
    "said": "say", "sold": "sell", "told": "tell", "found": "find", "brought": "bring",
    "bought": "buy", "thought": "think", "wrote": "write", "written": "write", "broke": "break",
    "broken": "break", "chose": "choose", "chosen": "choose", "began": "begin", "begun": "begin",
    "shown": "show", "known": "know", "knew": "know", "saw": "see", "seen": "see", "spent": "spend",
    "lost": "lose", "won": "win", "hid": "hide", "hidden": "hide", "fell": "fall", "fallen": "fall",
    "grew": "grow", "grown": "grow", "drove": "drive", "driven": "drive", "led": "lead",
    "meant": "mean", "felt": "feel", "stood": "stand", "understood": "understand", "rose": "rise",
    "risen": "rise", "froze": "freeze", "frozen": "freeze", "forgot": "forget",
    "forgotten": "forget", "drew": "draw", "drawn": "draw", "flew": "fly", "flown": "fly",
    "threw": "throw", "thrown": "throw", "caught": "catch", "taught": "teach",
    "sought": "seek", "fought": "fight", "dealt": "deal", "rebuilt": "rebuild", "undid": "undo",
    "redid": "redo", "overrode": "override", "overridden": "override", "withdrew": "withdraw",
    "withdrawn": "withdraw", "upheld": "uphold", "spoke": "speak", "spoken": "speak",
    "wore": "wear", "worn": "wear", "ate": "eat", "eaten": "eat", "did": "do", "done": "do",
}
# A last consonant doubled before -ed or -ing ("shipped", "planning") is one letter in the verb.
# Every form drops it, the bare verb too ("add", "added" -> "ad"), so all forms agree; l, s and f
# stay doubled ("fill", "pass", "staff").
_DOUBLED = re.compile(r"([bdgkmnprtvz])\1$")


@functools.lru_cache(maxsize=65536)
def _stem(w):
    """One key for a word's inflections: "apply", "applies", "applied" and "applying" are one;
    "ship", "ships", "shipped" and "shipping"; "include", "includes", "included"; "send" and
    "sent". A word's stem is its own stem, so a stem printed as an --allow-drop token waives it."""
    w = re.sub(r"['’]s$", "", w.lower())
    w = _IRREGULAR.get(w, w)
    if len(w) > 4 and w.endswith(("ies", "ied")):
        # "applies", "applied" -> "apply": the y the ending turned into i.
        return w[:-3] + "y"
    if len(w) == 4 and w.endswith("ed") and not w.endswith("eed"):
        # "used", "owed", "aged": the d after a verb's own final e.
        w = w[:-1]
    for suf in ("ing", "ed", "s"):
        # "focus", "status", "basis": an s that ends the word, not a plural.
        if w.endswith(suf) and len(w) - len(suf) >= 3 and not w.endswith(("ss", "us", "is")):
            w = w[:-len(suf)]
            break
    if w.endswith("e") and len(w) > 3:
        w = w[:-1]
    return _DOUBLED.sub(r"\1", w)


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


@functools.lru_cache(maxsize=65536)
def _is_negator(w):
    w = w.lower().replace("’", "'")
    return w in NEGATORS or w.endswith("n't")


_BOUND_MORE = {"more", "less", "fewer", "greater", "longer", "later", "earlier"}
# After "no", words that are no noun ("no longer", "no one", "no more") and verbs that end a
# noun run ("no customer data left the EU").
_NO_NOT_NOUN = _BOUND_MORE | {"one", "matter", "doubt", "way", "need", "sooner"}
_PAST_VERB = {"left", "went", "came", "got", "made", "took", "saw", "ran", "met", "hit", "kept", "said",
              "sent", "set", "was", "were", "is", "are", "has", "had", "will", "can", "may", "goes", "gets",
              "runs", "ships", "leaves", "reached", "reaches", "needs", "needed"}


@_once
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
                if _is_negator(w) and i + 1 < len(toks) and toks[i].lower() in _BOUND_MORE \
                        and toks[i + 1].lower() == "than":
                    # "no more than 4 weeks", "not less than 3": a bound on a number (see
                    # _num_parts), not a negation.
                    i += 2
                    continue
                if lw == "no" and i < len(toks) and toks[i].lower() not in _NO_NOT_NOUN:
                    # "No EU launch until Q3", "no customer data left": "no" negates its noun,
                    # the last word of the run after it, as "will not launch" negates "launch".
                    j, run = i, []
                    while j < len(toks) and toks[j].lower() in ("a", "an", "the", "any"):
                        j += 1
                    while j < len(toks) and len(run) < 3:
                        nw = toks[j].lower()
                        if nw in stop or nw in NEG_SKIP or nw in NEG_CANCEL or _is_negator(nw) or len(nw) < 2 \
                                or (run and (nw in _PAST_VERB or (nw.endswith("ed") and len(nw) > 4))):
                            break
                        run.append(toks[j])
                        j += 1
                    if run:
                        for k, rw in enumerate(run):
                            out.append((no, _stem(rw), rw, k == len(run) - 1))
                        i, pending = j, 0
                        continue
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
                    if lw in NEG_SKIP or (lw in stop and not _lead_verb(w)):
                        pending -= 1
                        continue
                    out.append((no, _stem(w), w, True))
                    pending = 0
                    continue
                if len(lw) >= 3 and (lw not in stop or _lead_verb(w)) and lw not in NEG_SKIP:
                    out.append((no, _stem(w), w, False))
    return out, subj


def _lead_verb(w):
    """A LEAD word that is a verb in a claim: "can't see private channels", not "See INC-12"."""
    return w == "see"


def _polarity_counts(text, words=None, scanned=None):
    """{stem: [negated, stated]}; words, when given, gets each stem's first spelling."""
    counts = {}
    for _no, stem, w, neg in (scanned if scanned is not None else _scan(text)[0]):
        c = counts.setdefault(stem, [0, 0])
        c[0 if neg else 1] += 1
        if words is not None and stem not in words:
            words[stem] = w.lower()
    return counts


NEG_SCOPE = 5


def _neg_scope(text):
    """Stems of the content words a negator governs: the first NEG_SCOPE content words after a
    negator ("not", "no", "never") in its clause. "We will not ship SAML login" puts "ship",
    "saml" and "login" in scope, and "No SAML login" puts "saml" and "login": one claim, negated,
    whichever word each side reads the negation on."""
    out = set()
    stop = LEAD | NOT_UNIT
    for line in text.splitlines():
        parts = _CLAUSE_KEEP.split(line)
        left = 0
        for ci in range(0, len(parts), 2):
            clause = parts[ci]
            sep = parts[ci - 1].strip().lower() if ci else ""
            if sep not in ("or", "nor"):
                # "does not include custom domains or audit log": the negation goes on past "or".
                left = 0
            toks = [m.group(0) for m in _NEG_WORD.finditer(clause)]
            neg_at = next((n for n, w in enumerate(toks) if _is_negator(w)), None)
            if neg_at is not None and not any(
                    len(w) >= 3 and w.lower() not in stop and w.lower() not in NEG_SKIP
                    for w in toks[neg_at + 1:]):
                # "SSO is not.", "Free does not.": the claim is said before the negator, or in
                # the clause before ("Pro includes SSO, Free does not").
                out |= {_stem(w) for w in _NEG_WORD.findall(line)
                        if len(w) >= 3 and w.lower() not in stop and w.lower() not in NEG_SKIP
                        and not _is_negator(w)}
            for n, w in enumerate(toks):
                lw = w.lower()
                nxt = toks[n + 1].lower() if n + 1 < len(toks) else ""
                if lw in FAIL_TO and (not nxt or nxt in stop or nxt in NEG_SKIP or nxt.endswith("ly")
                                      or nxt in ("when", "because", "unless", "whenever")):
                    # "Exports fail when ...": what fails is the claim, said before the verb as
                    # well as after it ("A sheet ... fails to export"). Not "failed uploads".
                    out |= {_stem(x) for x in toks if len(x) >= 3 and x.lower() not in stop
                            and x.lower() not in NEG_SKIP and x.lower() not in FAIL_TO}
                    continue
                if _is_negator(lw) or lw in ("no", "only"):
                    # "only" limits a claim to its subject, so it says "not" of every other one:
                    # "Only admins can change billing" is "users without admin rights cannot".
                    left = NEG_SCOPE
                    continue
                if left and len(lw) >= 3 and (lw not in stop or _lead_verb(w)) and lw not in NEG_SKIP:
                    out.add(_stem(w))
                    left -= 1
    return out



# Yes/no cells: "| SSO | No |" under "| Feature | Team |" says "Team: not SSO", as the prose "Team
# includes SCIM but not SSO" does. Each such cell is read as a clause of its column header and its
# row label, negated for a No; the negation checks then compare it like any other claim.
_CELL_NO = {"no", "not included", "none", "not available", "unavailable", "not supported", "unsupported",
            "\u2717", "\u2718", "\u274c", "\u2013", "\u2014", "-", "\u2716"}
_CELL_YES = {"yes", "included", "available", "supported", "\u2713", "\u2714", "\u2705", "y"}


def _yes_no(cell):
    """True for a No cell, False for a Yes cell, None for any other."""
    t = re.sub(r"[*_`.]", "", cell).strip().casefold()
    if t in _CELL_NO:
        return True
    if t in _CELL_YES:
        return False
    return None


def _pol_text(text):
    """text, line for line, as the negation counts read it (see _pol_read)."""
    return _pol_read(text)[0]


def _pol_claims(text):
    """The yes/no answers of text, as claims (see _pol_read)."""
    return _pol_read(text)[1]


# A yes/no answer is a claim: the words it answers, said or negated. A table cell answers its row
# label and its column header ("| SSO | No |" under "| Feature | Team |": Team has no SSO); a "Yes"
# or "No" after a question answers the question ("Do you support SCIM? No."). Which of a cell's
# two words is the subject is not known ("| Team | No |" under "| Plan | SSO |" says the same),
# so a claim is checked against the other text by words, not by where its negation stands: the
# clauses of the other text that hold all its words must say it the same way (see _claim_flips).
# Header words that only say a column holds yes/no answers ("Status", "Supported") need not be
# in the other text.
_CLAIM_WORD = re.compile(r"[A-Za-z0-9]+")
_CLAIM_GENERIC = {"status", "supported", "support", "available", "availability", "included", "include",
                  "includes", "certified", "certification", "enabled", "place", "done", "compliant",
                  "value", "answer", "offered", "required", "present", "live", "allowed", "state",
                  "feature", "features", "capability", "capabilities", "yes", "no", "notes", "note"}
_PRONOUNS = {"you", "we", "it", "they", "i", "he", "she", "us", "your", "our", "its", "their", "there",
             "this", "that", "these", "those", "anyone", "someone"}
_Q_AUX = {"do", "does", "did", "is", "are", "was", "were", "can", "could", "will", "would", "should",
          "has", "have", "had", "may", "must", "shall"}
_CLAIM_STOP = LEAD | NOT_UNIT | NEG_SKIP | _PRONOUNS | _Q_AUX
# A question answered yes or no: "Do you support SSO? No." and "Q: Do you support SSO?\nA: Yes."
_QA = re.compile(r"(?im)(?P<q>(?<![^\s])(?:(?:q|question)[ \t]*[:.)][ \t]*)?(?P<body>(?:do|does|did|is|are|was|"
                 r"were|can|could|will|would|should|has|have|had|may|must|shall)\b[^.?!\n|]{2,240})\?)"
                 r"(?P<gap>[ \t]*(?:\n[ \t]*)?(?:(?:a|answer)[ \t]*[:.)][ \t]*)?)(?P<ans>yes|no)\b"
                 r"(?P<tail>[^.!?\n|]{0,80}[.!]?)")
# "Mitigation: none yet.", "Customer-managed keys: No." on a line of their own or after a stop.
_LABEL_YN = re.compile(r"(?m)(?P<pre>^[ \t]*|[.!?;,][ \t]+)(?P<label>[A-Za-z][\w'’-]*(?:[ \t]+[A-Za-z][\w'’-]*){0,4})"
                       r"[ \t]*:[ \t]*(?P<val>[^.;,!?\n|:]{1,24}?)(?P<yet>[ \t]+(?:yet|so far|for now))?"
                       r"[ \t]*(?=[.;,!]|$)")


_NT_FORM = re.compile(r"(?i)\b(?:(ca)|(wo)|(\w+?))n['\u2019]t\b")


def _claim_words(text):
    # "doesn't" is "does not", so neither half is a word of the claim.
    text = _NT_FORM.sub(lambda m: "can not" if m.group(1) else "will not" if m.group(2) else m.group(3) + " not", text)
    # A short code in capitals ("US", "IT") is a name, not the pronoun it spells; "see" is a verb
    # of a claim here ("cannot see payroll"), not a pointer to a reference.
    return {_stem(w) for w in _CLAIM_WORD.findall(text)
            if len(w) >= 2 and (w.lower() not in _CLAIM_STOP or (w.isupper() and w.lower() in _PRONOUNS)
                                or w.lower() == "see")
            and not _is_negator(w)}


def _claim_key(label):
    """The --allow-drop token that waives a claim: its whole row label, folded ("custom
    domains"), so the flag names the one row it clears and no other row that shares a word."""
    return _row_key(label) or label.lower()


_KEEP_FROM = re.compile(r"(?i)(\b(?:stops?|stopped|stopping|prevents?|prevented|preventing|keeps?|kept|"
                        r"keeping|blocks?|blocked|blocking)\b(?:[ \t]+[\w'\u2019-]+){0,4}?[ \t]+from[ \t]+)"
                        r"([A-Za-z]+ing\b)")
# "has yet to confirm" is "has not confirmed": the thing has not happened.
_YET_TO = re.compile(r"(?i)\b(has|have|had|is|are|was|were|am)[ \t]+yet[ \t]+to[ \t]+")
_NEED_NO = re.compile(r"(?i)\b(needs?|needed|requires?|required)[ \t]+no[ \t]+")
# "exclude" is "not include": "Prices exclude VAT" turned into "Prices include VAT" is a flip.
_EXCLUDE = re.compile(r"(?i)\bexclud(e|es|ed|ing)\b")


@_once
def _pol_read(text):
    """(count text, claims). The count text is text, line for line, as the negation counts read
    it: a yes/no table cell and a question with its yes/no answer are taken out (they are claims),
    a "- Item: No" or "Item: No" line is said "not Item", and each piece of a "- Item: value" line
    is said with its item ("- Starter: no API access" is "Starter no API access"), so a negation
    traded between two list lines is read by its subject. Claims: [(line_no, need, neg, key,
    shown)], need the stems the claim's words must be found by in the other text. A verb that
    keeps a thing from happening says "not" of it ("stops this from recurring" is "this does
    not recur"), "has yet to confirm" is "has not confirm", and "need no change" is "do not
    need to change"."""
    text = _KEEP_FROM.sub(lambda m: m.group(1) + "not " + m.group(2), text)
    text = _YET_TO.sub(lambda m: m.group(1) + " not ", text)
    text = _NEED_NO.sub(lambda m: "do not " + m.group(1) + " any ", text)
    text = _EXCLUDE.sub(lambda m: "not includ" + m.group(1), text)
    claims = []
    if "|" not in text and ":" not in text and "?" not in text:
        return text, claims
    if "?" in text:
        src = text

        def qa(m):
            body = m.group("body")
            words = [w for w in _CLAIM_WORD.findall(body)
                     if len(w) >= 2 and w.lower() not in _CLAIM_STOP and not _is_negator(w)]
            if words:
                no = src.count("\n", 0, m.start("ans")) + 1
                claims.append((no, frozenset(_stem(w) for w in words), m.group("ans").lower() == "no",
                               _stem(words[-1]), f"{body.strip()}? {m.group('ans')}"))
            # The question and its answer leave the count text, newlines kept; its claim checks
            # it. A "No" leaves its words said both ways, so the counts take neither side: a
            # rewrite that says "You cannot downgrade" next to the answer's own "Downgrades take
            # effect at renewal" adds no negation, and "Admins cannot" drops none.
            said = (f" {_MARK}not " + " ".join(words) + f" . {_MARK}" + " ".join(words) + " ."
                    if words and m.group("ans").lower() == "no" else "")
            return said + "\n" * m.group(0).count("\n")
        text = _QA.sub(qa, text)
    lines = text.split("\n")
    out = list(lines)
    i = 0
    while i < len(lines):
        if "|" in lines[i] and i + 1 < len(lines) and _TABLE_SEP.match(lines[i + 1]):
            head = _cells(lines[i])
            j = i + 2
            while j < len(lines) and "|" in lines[j] and lines[j].strip():
                j += 1
            body = [_cells(lines[k]) for k in range(i + 2, j)]
            # A column with a yes/no cell in it: its other filled cells say yes ("| Free tier |"
            # over "| none |" and "| 3 users |": the 3 users row has a free tier).
            yn_cols = {n for c in body for n, cell in enumerate(c[1:], 1) if _yes_no(cell) is not None}
            if yn_cols:
                # The header names the columns; what each says is in its claims. Left in, "| Add-on |
                # Basic | Plus |" would say "Basic" against a rewrite's "not Basic".
                out[i] = ""
            for k, c in zip(range(i + 2, j), body):
                rest, said = [], False
                for n, cell in enumerate(c[1:], 1):
                    yn = _yes_no(cell)
                    if yn is None and n in yn_cols and cell.strip() and c[0]:
                        rest.append(cell)
                        yn = False
                    elif yn is None or not c[0]:
                        rest.append(cell)
                        continue
                    h = head[n] if n < len(head) else ""
                    need = _claim_words(c[0]) | {w for w in _claim_words(h) if w not in _CLAIM_GENERIC_STEMS}
                    if need:
                        claims.append((k + 1, frozenset(need), yn, _claim_key(c[0]),
                                       f"{c[0]}, {h}: {cell}" if h else f"{c[0]}: {cell}"))
                    said = True
                if said:
                    out[k] = " | ".join(rest)
            i = j
            continue
        m = _LIST_ROW.match(lines[i])
        if m:
            yn = _yes_no(m.group("val"))
            label = m.group("label")
            if yn is not None:
                out[i] = f"{_MARK}{'not ' if yn else ''}{label} ;"
            else:
                pieces = [p for p in re.split(r"\s*[;,]\s+", m.group("val")) if p.strip()]
                out[i] = " ; ".join(f"{_MARK}{label} {p}" for p in pieces) + " ;"
        elif ":" in lines[i]:
            out[i] = _LABEL_YN.sub(_label_yn, lines[i])
        i += 1
    return "\n".join(out), claims


_CLAIM_GENERIC_STEMS = frozenset(_stem(w) for w in _CLAIM_GENERIC)
# Marks a clause the count text says for a list line, a label line or a question's answer: their
# claims are read as cells and answers, never again as prose negations.
_MARK = "\u2063"


def _label_yn(m):
    """A "Label: No" or "Label: none yet" said as "not Label", "Label: Yes" as "Label"."""
    yn = _yes_no(m.group("val"))
    if yn is None:
        if m.group("val").strip().casefold() in ("none", "n/a", "nil"):
            yn = True
        else:
            return m.group(0)
    return f"{m.group('pre')}{_MARK}{'not ' if yn else ''}{m.group('label')}"


_SEG_SENT = re.compile(r"[.!?](?=\s|$)|\n|\|")
# "yet" joins two clauses ("cheap, yet slow") but not after a negation ("has not yet shipped").
_SEG_SPLIT = re.compile(r"\s*(,(?!\d)|;|:|\s(?:and|or|nor|but|while|whereas|although|though|however)\s|"
                        r"(?<!\bnot)(?<!n't)(?<!n’t)(?<!\bnever)(?<!\bno)\syet\s)\s*", re.I)
_SEG_JOIN = {",", "and", "or", "nor"}


def _seg_neg(seg):
    """The segment says something is not so: a negator ("not", "no", "never", "n't"), a
    privative ("lacks", "without"), an un- or non- word, "fails to", or a subject negator."""
    scanned, subj = _scan(seg)
    if subj or any(neg for *_x, neg in scanned):
        return True
    if any(w.lower() in FAIL_TO for w in _CLAIM_WORD.findall(seg)):
        # "Exports fail when ..." says the export does not work, as "fails to export" does.
        return True
    toks = [t.lower() for t in _NEG_WORD.findall(seg)]
    for n, t in enumerate(toks):
        if _is_negator(t):
            nxt = toks[n + 1] if n + 1 < len(toks) else ""
            if nxt not in _BOUND_MORE and nxt not in NEG_CANCEL:
                return True
    return False


@_once
def _segments(text):
    """[(own stems, stems with the sentence's first clause, negated, text)] for each clause of
    text's count text, and one for each claim. A clause holds its sentence's subject too ("Team
    includes SCIM but not SSO": "not SSO" is said of Team). A short clause after "and", "or" or a
    comma with no negation of its own says what the clause before it said ("does not include
    custom domains or audit log")."""
    count, claims = _pol_read(text)
    out = []
    prev = ""
    for no, sent in ((no, s) for no, line in enumerate(count.split("\n"), 1) for s in _SEG_SENT.split(line)):
        parts = _SEG_SPLIT.split(sent)
        first, prev_neg = None, False
        for n in range(0, len(parts), 2):
            seg = parts[n].strip()
            sep = parts[n - 1].strip().lower() if n else ""
            if not seg:
                continue
            own = _claim_words(seg)
            neg = _seg_neg(seg)
            said = neg
            if not neg and sep in _SEG_JOIN and len(own) <= 3 and prev_neg:
                neg = True
            # "iOS does not.": the verb and object are the clause before's ("Android supports
            # offline mode"), so the claim is "iOS supports offline mode", negated.
            carried = _ellipsis_carry(prev, seg) if said and prev else set()
            if first is None:
                first = own
            only = re.search(r"(?i)\bonly\b", seg) is not None
            out.append((frozenset(own), frozenset(own | (carried or first)), neg, seg, no, only,
                        frozenset(own | carried) if said else None))
            prev_neg = neg
            prev = seg
    for no, need, neg, _key, shown in claims:
        out.append((need, need, neg, shown, no, False, None))
    return out


_AUX_NEG = {"doesn't": "does", "don't": "do", "didn't": "did", "isn't": "is", "aren't": "are",
            "wasn't": "was", "weren't": "were", "can't": "can", "cannot": "can", "couldn't": "could",
            "won't": "will", "wouldn't": "would", "shouldn't": "should", "hasn't": "has",
            "haven't": "have", "hadn't": "had", "mustn't": "must"}
_BE = {"is", "are", "was", "were", "be", "been"}
_ELL_TOK = re.compile(r"[A-Za-z0-9]+(?:['\u2019][A-Za-z]+)?")


def _ellipsis_carry(prev, seg):
    """The stems an elliptic negation takes from the clause before it: "members cannot" after
    "Admins can export reports" takes "export" and "reports"; "iOS does not" after "Android
    supports offline mode" takes "supports offline mode". Empty when seg says its own verb or
    object after the negator ("iOS does not support it" is its own claim)."""
    toks = [w.replace("\u2019", "'") for w in _ELL_TOK.findall(seg)]
    low = [w.lower() for w in toks]
    at = next((i for i, w in enumerate(low) if w in _AUX_NEG or (w in ("not", "never") and i)), None)
    if at is None:
        return set()
    if _claim_words(" ".join(toks[at + 1:])) - {"too", "either", "yet"}:
        return set()
    if low[at] in _AUX_NEG:
        aux, subj = _AUX_NEG[low[at]], toks[:at]
    else:
        aux, subj = low[at - 1], toks[:at - 1]
    if not _claim_words(" ".join(subj)):
        return set()
    ptoks = [w.replace("\u2019", "'") for w in _ELL_TOK.findall(prev)]
    plow = [w.lower() for w in ptoks]
    j = next((i for i, w in enumerate(plow) if w == aux or (aux in _BE and w in _BE)), None)
    pred = ptoks[j + 1:] if j is not None and aux not in ("do", "does", "did") else ptoks[len(subj):]
    return _claim_words(" ".join(pred))


_NEGATOR_TOK = re.compile(r"(?i)^(?:not|never|no|cannot|without|lacks?|lacked)$|n['’]t$")


def _verb_object(seg, full):
    """(key, subject) of a negated clause: the key is its verb and object, the words after the
    negator ("The app does not support SSO" is "support sso"), or for an elliptic one the words it
    takes from the clause before ("members cannot" after "Admins can export reports" is "export
    report"). The --allow-drop flag that clears the claim is this key."""
    toks = [w.replace("’", "'") for w in _ELL_TOK.findall(seg)]
    at = next((i for i, w in enumerate(toks) if _NEGATOR_TOK.search(w)), None)
    if at is None:
        return _row_key(seg), ""
    subj = " ".join(w for w in toks[:at] if _claim_words(w))
    pred = [w for w in toks[at + 1:] if _claim_words(w)]
    if not pred:
        pred = sorted(full - _claim_words(" ".join(toks[:at])))
    return (_row_key(" ".join(pred)) or _row_key(seg)), _row_key(subj)


def _neg_claims(text):
    """[(line_no, need, True, key, shown)] for each clause of text that says a negation of its
    own: its words with the verb and object an elliptic one takes from the clause before. A claim
    of one word says too little to match, and "only" says yes of one subject, so neither counts."""
    found, subjs = [], {}
    for own, _eff, _neg, seg, no, only, full in _segments(text):
        if full is None or only or len(full) < 2 or len(own) < 1 or _MARK in seg:
            continue
        if re.search(r"(?i)\bno longer\b|\banymore\b", seg):
            # A change of state ("no longer time out" for a fixed bug) is read by the word counts.
            continue
        key, subj = _verb_object(seg, full)
        subjs.setdefault(key, set()).add(subj)
        found.append((own, seg, no, full, key, subj))
    out = []
    for own, seg, no, full, key, subj in found:
        if len(subjs[key]) > 1:
            # Two subjects with one verb and object ("Free does not include SSO", "Team does not
            # include SSO"): each claim is named with its subject too.
            key = _row_key(subj + " " + key)
        out.append((no, full, True, key, seg, set(own)))
    return out


def _claim_flips(before, after, need=None):
    """See _claim_flips_read; read once per pair, as verify and added both ask for it."""
    flips, needs = _claim_flips_once(before, after)
    if need is not None:
        for k, v in needs.items():
            need.setdefault(k, set()).update(v)
    return list(flips)


def _claim_flips_read(before, after):
    """[(key, line_no in after, message, kind)] for each yes/no answer one text gives that the
    other says the other way: every clause of the other text that holds the claim's words (one
    of them its own) says it turned, and none says it as the claim does. need, a dict, gets the
    words of each negated claim of the two texts by its key: the claims negation_waived and
    _neg_token read, from this pair alone. Returns (flips, needs)."""
    needs = {}
    if before == after:
        return (), needs
    cb, ca = _pol_claims(before), _pol_claims(after)
    nb, na = _neg_claims(before), _neg_claims(after)
    subjects = {}
    for no, full, neg, key, seg, own in nb + na:
        needs.setdefault(key, set()).update(full)
        subjects[(key, seg)] = own
    nb, na = [c[:5] for c in nb], [c[:5] for c in na]
    if not (cb or ca or nb or na):
        return (), needs
    out, seen = [], set()
    for claims, other, side in ((cb, after, "before"), (ca, before, "after"), (nb, after, "before"),
                                (na, before, "after")):
        what = "a negation turned" if claims is nb or claims is na else "a yes/no answer turned"
        segs = _segments(other)
        by_word = {}
        for i, s in enumerate(segs):
            for w in s[1]:
                by_word.setdefault(w, []).append(i)
        for no, need, neg, key, shown in claims:
            # Only the clauses that hold the claim's rarest word are read, not every clause.
            pool = min((by_word.get(w, ()) for w in need), key=len) if need else range(len(segs))
            # A negated claim is found by its own subject ("Imports do not" by "imports"), not by a
            # word it took from the clause before.
            subj = subjects.get((key, shown), need)
            hits = [segs[i] for i in pool if need <= segs[i][1] and subj & segs[i][0]]
            # "only Pro includes SSO" says yes of Pro and no of every other plan.
            said_neg = [s[2] if not s[5] else (s[2] if need <= s[0] else not s[2]) for s in hits]
            if not hits or neg in said_neg:
                continue
            said = hits[0][3]
            said = said if len(said) <= 60 else said[:57] + "..."
            if side == "before":
                kind = "dropped" if neg else "added"
                msg = f'{shown} -> "{said}" ({what})'
                no = hits[0][4]
            else:
                kind = "added" if neg else "dropped"
                msg = f'"{said}" -> {shown} ({what})'
            if (key, kind) in seen:
                continue
            seen.add((key, kind))
            out.append((key, no, msg, kind))
    return tuple(out), needs


_claim_flips_once = _once(_claim_flips_read)


def _negated_cell(cell, other):
    """cell says "not" of what other says: "not audited" against "SOC 2 audited"."""
    m = re.match(r"(?i)\s*(?:not|no|never|without)\s+(.+)", cell)
    if not m or re.match(r"(?i)\s*(?:not|no|never|without)\b", other):
        return False
    rest = _claim_words(m.group(1))
    return bool(rest) and rest <= _claim_words(other)


def _cell_flips(before, after):
    """[(stem, start in after, message, kind)] for each row and column both sides hold whose cell
    turned from no to yes or back: "| SCIM | No |" now "| SCIM | Yes |", or "| Us | 3 users |"
    under "Free tier" now "| Us | none |". A cell with a value says yes against a "No"."""
    if before == after:
        return []     # the same text holds every fact in its place
    if "|" not in before and ":" not in before:
        return []
    br = labelled_rows(before)
    if not br:
        return []
    ar = labelled_rows(after)
    out = []
    for k, (name, bcols, _bs, heads) in br.items():
        if k not in ar:
            continue
        _al, acols, astart, _ah = ar[k]
        adict = dict(acols)
        for col, bv in bcols:
            if col not in adict:
                continue
            yb, ya = _yes_no(bv), _yes_no(adict[col])
            if yb is None and ya is None:
                # "not audited" against "SOC 2 audited": the same words with and without a negator.
                yb, ya = _negated_cell(bv, adict[col]), _negated_cell(adict[col], bv)
                if not (yb or ya):
                    continue
            if yb == ya:
                continue
            if (yb is None and not bv.strip()) or (ya is None and not adict[col].strip()):
                continue
            yb, ya = bool(yb), bool(ya)
            if yb == ya:
                continue
            head = heads.get(col, "")
            where = f"{name}, {head}" if head else name
            stem = _claim_key(name)
            kind = "dropped" if yb else "added"
            out.append((stem, astart, f"{where}: {bv} -> {adict[col]} (a yes/no cell turned)", kind))
    return out


@_once
def _clause_pol(text):
    """[(line_no, {stem: negated}, {stem: word})] for each clause of text, as _scan reads it.
    Read once per text; callers only read it."""
    out = []
    for no, line in enumerate(text.splitlines(), 1):
        for clause in _CLAUSE.split(line):
            sc, _sj = _scan(clause)
            if not sc:
                continue
            pol, words = {}, {}
            for _n, st, w, neg in sc:
                pol[st] = pol.get(st, False) or neg
                words.setdefault(st, w)
            out.append((no, pol, words))
    return out


def _negation_trades(before, after):
    """[(stem, line_no in after, message, kind)]: a word stated in one clause and negated in
    another, whose negation the other text moves to the other clause: "SSO is not included in
    Team, audit logs are included" turned into "SSO is included, audit logs are not". Each clause
    is told apart by its own words (those no other clause with that word holds); a clause of the
    other text that holds the own words of two of them says nothing."""
    if before == after:
        return []     # the same text holds every fact in its place
    cb, ca = _clause_pol(before), _clause_pol(after)
    out, done = [], set()
    by_stem, a_by_stem = {}, {}
    for _n, pol, words in cb:
        for st in pol:
            by_stem.setdefault(st, []).append((pol, words))
    for no, pol, words in ca:
        for st in pol:
            a_by_stem.setdefault(st, []).append((no, pol, words))
    for st, clauses in by_stem.items():
        if st not in a_by_stem:
            continue
        bs = [(pol[st], set(pol) - {st}, words) for pol, words in clauses]
        if not (any(n for n, _x, _w in bs) and any(not n for n, _x, _w in bs)):
            continue
        # A clause's own words: those no other clause with this stem holds. Counted once, not
        # by a union of the others per clause, which was quadratic on a long table.
        seen_in = {}
        for _n, ws, _w in bs:
            for w in ws:
                seen_in[w] = seen_in.get(w, 0) + 1
        own = [{w for w in ws if seen_in[w] == 1} for _n, ws, _w in bs]
        owner = {w: i for i, o in enumerate(own) for w in o}
        for no, pol, words in a_by_stem[st]:
            hits = {owner[w] for w in pol if w in owner}
            if len(hits) != 1:
                continue
            hits = sorted(hits)
            i = hits[0]
            bneg = bs[i][0]
            if pol[st] == bneg or (st, i) in done:
                continue
            done.add((st, i))
            w = bs[i][2].get(st, st)
            subj = sorted(own[i] & set(pol))[0]
            subj_w = bs[i][2].get(subj, subj)
            if bneg:
                out.append((st, no, f'not {w} -> {w} (the negation moved off "{subj_w}")', "dropped"))
            else:
                out.append((st, no, f'{w} -> not {w} (a negation moved onto "{subj_w}")', "added"))
    return out


_NO_LONGER = re.compile(r"(?i)\bno[ \t]+longer[ \t]+((?:[A-Za-z]+[ \t]+){0,2}?)([A-Za-z]{3,})")
_FIX_WORDS = re.compile(r"(?i)\b(?:fix|fixed|fixes|resolved|resolves|previously|used[ \t]+to|would)\b")


def _no_longer_ok(before, after):
    """Stems a "no longer X" in after says where before tells of a fix or a past X: "Fixed a crash
    when ..." and "The app no longer crashes when ..." say one thing."""
    nl = {_stem(m.group(2)) for m in _NO_LONGER.finditer(after)}
    if not nl:
        return set()
    fixed = set()
    for sent in re.split(r"(?<=[.!?])\s+|\n", before):
        if _FIX_WORDS.search(sent):
            fixed |= {_stem(w) for w in _NEG_WORD.findall(sent)}
    return nl & fixed


def negation_flips(before, after, kinds=False, need=None):
    if before == after:
        return []
    return _negation_flips(before, after, kinds, {} if need is None else need)


def _negation_flips(before, after, kinds=False, need=None):
    """[(stem, "not support -> support (...)"), ...]: a word negated in BEFORE that AFTER states
    instead, or the other way round. A word cut altogether is not a flip; the other facts catch
    that. kinds: each tuple also says "dropped" or "added"."""
    words = {}
    raw_b, raw_a = before, after
    before, after = _pol_text(before), _pol_text(after)
    (scan_b, sb), (scan_a, sa) = _scan(before), _scan(after)
    fixed = _no_longer_ok(raw_b, after)
    b, a = _polarity_counts(before, words, scan_b), _polarity_counts(after, None, scan_a)
    out = []
    # A word the other side keeps under a negation of the same claim is no flip: "There will not
    # be a pricing update" and "No pricing update" negate "pricing" and "update" by turns.
    scope_b, scope_a = _neg_scope(before), _neg_scope(after)
    for stem, (nb, pb) in b.items():
        na, pa = a.get(stem, [0, 0])
        if nb > na and pa > pb and stem not in scope_a:
            out.append((stem, f"not {words[stem]} -> {words[stem]} (the negation was dropped)", "dropped"))
        elif pb > pa and na > nb and stem not in scope_b and stem not in fixed:
            out.append((stem, f"{words[stem]} -> not {words[stem]} (a negation was added)", "added"))
    # A word flip that negated claims turned explain is reported claim by claim, by verb and
    # object: "does not support SSO" and "does not support SCIM" turned are two flips, each with
    # its own flag, not one "support".
    need = {} if need is None else need
    claims = _claim_flips(raw_b, raw_a, need)
    covered = set().union(*(need[c[0]] for c in claims if c[0] in need)) if claims else set()
    out = [x for x in out if x[0] not in covered]
    # A negation traded between two clauses keeps every count: read each clause by its subject.
    flagged = {x[0] for x in out}
    for stem, _at, msg, kind in _cell_flips(raw_b, raw_a):
        if stem not in flagged:
            out.append((stem, msg, kind))
            flagged.add(stem)
    # A yes/no answer (a cell, a question's "No") the other text says the other way.
    for stem, _no, msg, kind in claims:
        if stem not in flagged and not need.get(stem, set()) & flagged:
            out.append((stem, msg, kind))
            flagged.add(stem)
    for stem, _no, msg, kind in _negation_trades(before, after):
        if stem not in flagged and stem not in covered:
            out.append((stem, msg, kind))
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


def _stems_of(text):
    return " ".join(_stem(w) for w in _row_key(re.sub(r"^\s*not\s+", "", text, flags=re.I)).split())


def negation_waived(stem, allow, need=()):
    """The --allow-drop token that waives a negation on this stem: the word in any form
    ("support", "supported", "not support"), or the whole report line. need: the negated claims
    of the pair checked (see _claim_flips); a claim's key is waived only by its own flag."""
    for tok in allow:
        t = re.sub(r"^not\s+", "", tok.strip().lower())
        if t == stem or (t and " " not in t and _stem(t) == stem):
            return tok
        if stem in need and _stems_of(tok) and _stems_of(tok) == _stems_of(stem):
            # A negated claim is cleared by the flag its refusal printed, its verb and object
            # ("support sso"), and by nothing else: not the bare verb, which would clear every
            # claim of that verb, nor a word of its subject or of another claim.
            return tok
    return None


def _neg_token(stem, msg, need=()):
    """The shortest --allow-drop token that waives a negation reported as msg: a word of the
    report that negation_waived reads as its stem ("apply" for "not apply -> applies"), else the
    stem itself. A negated claim's token is its verb and object ("support sso"), so each claim
    turned prints a flag of its own."""
    if stem in need and " " in stem:
        return stem
    for w in _NEG_WORD.findall(msg):
        for c in (w.lower(), re.sub(r"[^a-z]", "", w.lower())):
            if c and c != "not" and negation_waived(stem, (c,), need):
                return c
    return stem if negation_waived(stem, (stem,), need) else msg


def _flag(tok):
    """tok as an --allow-drop flag a shell takes whole."""
    q = "'" if '"' in tok else '"'
    return f"--allow-drop {q}{tok}{q}"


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


MOVED_HEAD = "CHECK THESE BY HAND"


def _line_of(text, item):
    """The line of text where a reported value stands, by its label or its value; None if neither
    is there."""
    low = text.lower()
    for t in (item.split(":")[0] if ": " in item else "", item.split(" (")[0], item.split(" ")[0]):
        t = t.strip().lower()
        if t:
            i = low.find(t)
            if i >= 0:
                return text.count("\n", 0, i) + 1
    return None


def moved_lines(moved, text):
    """The warning block for values that may have moved between subjects, rows or dates. It is
    best effort and never blocks a receipt."""
    if not moved:
        return []
    out = [f"{MOVED_HEAD} ({len(moved)}): a value may have moved to another subject, row or date. "
           "Best effort, with known gaps; this does not block the receipt."]
    for kind, v, *at in moved[:20]:
        # A row's line is where its label stands in the text, not the first line holding a word
        # of it ("Feature 15" is not "Feature 1").
        no = at[0] if at else _line_of(text, v)
        out.append(f"    {'line ' + str(no) if no else 'line ?'}  {kind}: {v}")
    if len(moved) > 20:
        out.append(f"    ... {len(moved) - 20} more")
    return out


_SHORT_YEAR = re.compile(r"\b((?:Q[1-4]|H[12])[ \t]?(?:FY[ \t]?'?|')|FY[ \t]?'?)(\d\d)\b(?![\d,.]\d)")


def year_forms(text):
    """text with each two-digit year of a quarter, half or fiscal year written in full: "Q1 '28",
    "Q1 FY28" and "FY'28" become "Q1 2028", "Q1 FY2028" and "FY2028". "H1 25" stays: it may be a
    count. Both sides are read this way, so "FY28" and "FY2028" are one fact."""
    if "'" not in text and "FY" not in text:
        return text

    def full(m):
        pre = m.group(1)
        pre = pre.rstrip("'").rstrip() + (" " if pre.startswith(("Q", "H")) and not pre.rstrip("'").rstrip().endswith("FY") else "")
        return f"{pre}20{m.group(2)}"
    return _SHORT_YEAR.sub(full, text)


def verify(before, after, floor=0.0, allow_drop=(), grew="", known=frozenset()):
    """(ok, rc, report lines). rc 0 passed, 1 a fact was lost, 2 it did not shrink enough.
    allow_drop: facts cut on purpose, listed, never silent. grew: the reason the text was allowed
    to grow (an ask to add content); the floor does not apply, the fact check does."""
    before, after = year_forms(before), year_forms(after)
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
    # The same text on both sides keeps every fact in its place: nothing to read.
    fb = {} if before == after else fact_set(before, known, L.cut_word_starts(before))
    # Numbers are read with what they count and matched one to one: "40 teams" and "40 seats"
    # are two facts, and one does not keep the other.
    # A percent is a number with its percent sign, read there too ("25%" and "twenty-five percent").
    fb.pop("number", None)
    fb.pop("pct", None)
    # A version is read as a number too ("version 6.4 or later" with its bound), so it is matched
    # there, one to one.
    fb.pop("version", None)
    # The gate: each number still there with its sign, unit, bound and rate. A value that only
    # stands elsewhere (another row, label, subject or place) is MOVED, a warning.
    lost_full = dict(lost_numbers(before, after))
    lost_nums = dict(lost_numbers(before, after, swaps=False, solid=True))
    gate_raw = set(lost_nums.values())
    moved = [("number", v if "(swapped with" in v else f"{v} (still there, with another label, subject or order)")
             for v, raw in lost_full.items() if "(swapped with" in v or raw not in gate_raw]
    longest = max((len(n.split()) for n in fb.get("name", ())), default=1)
    idx = AfterIndex(_norm(after), longest)
    need = {}
    found = negation_flips(before, after, kinds=True, need=need)
    flips = {msg: stem for stem, msg, _k in found}
    added_neg = {msg for _s, msg, k in found if k == "added"}
    if flips:
        fb["negation"] = set(flips)
    lost_by = {kind: sorted(fb[kind]) if kind == "negation" else
               sorted(v for v in fb[kind] if not idx.present(kind, v)) for kind in fb}
    if lost_nums:
        lost_by["number"] = list(lost_nums)
    # A number or name inside a lost id, date, link or quote ("123" in "ABC-123") is the same loss,
    # reported once, under the bigger fact.
    inner = _inner_tokens([v for k, vs in lost_by.items()
                           if k not in ("number", "name") and not k.startswith("negation") for v in vs])
    # A month is part of its date, kept or lost with it: "March 3, 2026" written "2026-03-03"
    # has not lost a name "March".
    months = _inner_tokens(fb.get("date", ()))
    for kind in ("number", "name"):
        if kind in lost_by:
            lost_by[kind] = [v for v in lost_by[kind] if v not in inner
                             and not (kind == "name" and (v in months or _opener_kept(v, before, after)))
                             and not (kind == "number" and lost_nums[v] in inner)]
    # Two dates traded between two subjects ("API freeze: May 4", "Code freeze: May 18").
    swapped_dates = dict(lost_dates(before, after))
    moved += [("date", v) for v in swapped_dates if "(swapped with" in v]
    swapped_dates = {v: r for v, r in swapped_dates.items() if "(swapped with" not in v}
    if swapped_dates:
        gone = set(lost_by.get("date", ()))
        lost_by.setdefault("date", []).extend(v for v, raw in swapped_dates.items() if raw not in gone)
    # An id's place in a span turned: "from ENG-2041 to ENG-2056" into "from ENG-2056 to ENG-2041".
    # An id's place in a span turned is a moved value: an id has no bound of its own.
    moved += [("id", v) for v, _r in lost_id_parts(before, after)]
    # Two names traded between two subjects ("Priya owns billing and Marco owns search").
    gone = set(lost_by.get("name", ()))
    moved += [("name", f"{b.val} (swapped with {q.val})")
              for b, q in name_swaps(before, after, set(fb.get("name", ())) - gone)]
    # A row whose label stands on both sides with another value in it.
    moved += [("row", f"{label}: {bv} (now {av})", after.count(chr(10), 0, at) + 1)
              for label, bv, av, at in row_changes(before, after)]
    return _verdict(lines, lost_by, flips, need, added_neg, lost_nums, swapped_dates, moved, after,
                    allow_drop, used, dropped, cut, floor, grew)


def _verdict(lines, lost_by, flips, need, added_neg, lost_nums, swapped_dates, moved, after,
             allow_drop, used, dropped, cut, floor, grew):
    """verify's (ok, rc, lines) from what it found lost, added and moved: each fact waived by
    --allow-drop is listed as dropped on purpose, the rest refuse with the flag that clears
    them; then the cut floor."""
    lost_total = 0
    # A negation the rewrite added is no deletion: it is reported as ADDED, the rest as LOST.
    if "negation" in lost_by:
        neg = lost_by.pop("negation")
        lost_by["negation"] = [v for v in neg if v not in added_neg]
        lost_by["negation+"] = [v for v in neg if v in added_neg]
    lost_names, added_total, ways = [], 0, []
    for kind in sorted(lost_by):
        lost = lost_by[kind]
        kept = []
        for v in lost:
            tok = negation_waived(flips[v], allow_drop, need) if kind.startswith("negation") else None
            tok = tok or _allowed(v, allow_drop)
            if tok is None and kind == "number":
                tok = _allowed(lost_nums[v], allow_drop)
            if tok is None and kind == "date" and v in swapped_dates:
                tok = _allowed(swapped_dates[v], allow_drop)
            if tok is None:
                kept.append(v)
            else:
                used.add(tok)
                dropped.append((kind.rstrip("+"), v))
        if kept:
            # The token that waives each, as --allow-drop takes it: a negation by its word.
            ways += [_neg_token(flips[v], v, need) if kind.startswith("negation") else v
                     for v in kept if kind != "name"]
            if kind == "negation+":
                added_total += len(kept)
                lines.append(f"ADDED negation ({len(kept)}):")
            else:
                lost_total += len(kept)
                lines.append(f"LOST {kind} ({len(kept)}):")
            if kind == "name":
                lost_names = list(kept)
            lines += [f"    {v}" for v in kept[:12]]
            if len(kept) > 12:
                lines.append(f"    ... {len(kept) - 12} more")
    if dropped:
        lines.append(f"DROPPED ON PURPOSE (--allow-drop, {len(dropped)}):")
        lines += [f"    {k}: {v}" for k, v in dropped]
    for tok in allow_drop:
        if tok not in used:
            lines.append(f"note: --allow-drop {tok!r} matched no lost fact, so it did nothing")
    lines += moved_lines(moved, after)
    kept_note = (f"every other fact still present, {len(dropped)} dropped on purpose"
                 if dropped else "every checked fact still present")
    if moved:
        kept_note += f"; {len(moved)} value(s) to check by hand, listed above"
    if lost_total or added_total:
        if lost_total:
            lines.append("REJECTED: the cut deleted a fact. Restore it and cut elsewhere.")
        else:
            lines.append("REJECTED: the cut changed a fact: it added a negation. Take it out, or "
                         "if the change is wanted, rerun with the --allow-drop flag below and say so.")
        if lost_names:
            # A flag for "Oakline Partners" also waives "Oakline" and "Partners", so only the
            # longest name of an overlapping set gets one.
            outer = [v for v in lost_names if not any(_inside(v, o) for o in lost_names)]
            lines.append("If a LOST name is no fact (slop the linter flagged, or an ordinary word "
                         "capitalised for its place), do not put it back: rerun with "
                         + " ".join(f'--allow-drop "{v}"' for v in outer[:3]) + ", one flag per name, and "
                         "tell the reader what you dropped.")
        if ways:
            lines.append("If the change was asked for (the user wants it), rerun with "
                         + " ".join(_flag(w) for w in dict.fromkeys(ways)) + " and tell the reader.")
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


# --------------------------------------------------------------------------- rows: a label holds its values
# A table row or a "- Item: value" line is read by its structure, not by word overlap: when its
# label (the first cell or the item) stands on both sides, the values in its row must be the same
# values, cell by cell (by column header when both tables have one). A label on both sides with
# another value is a changed fact, whatever the other rows hold: "| Audit Logs | Q3 2027 |" turned
# into "| Audit Logs | Q4 2027 |" while another row still says Q3 2027. Rows on one side only, and
# prose turned into a table or back, keep the other checks.

_TABLE_SEP = re.compile(r"^[ \t]*\|?[ \t]*:?-{3,}:?[ \t]*(?:\|[ \t]*:?-{3,}:?[ \t]*)*\|?[ \t]*$")
_LIST_ROW = re.compile(r"^[ \t]*(?:[-*+]|\d+[.)])[ \t]+(?:\[[ xX]\][ \t]+)?(?P<label>[^:|()\n]{1,60}?)"
                       r"[ \t]*:[ \t]+(?P<val>\S[^\n]*?)[ \t]*$")
# "Data residency in EU: Yes" on a line of its own reads as the "- " list line does.
_LABEL_LINE = re.compile(r"^[ \t]*(?P<label>[A-Za-z][^:|()\n.!?]{0,59}?)[ \t]*:[ \t]+(?P<val>[^\s:][^\n:]*?)[ \t]*$")
# Any stop that can sit between two "Label: value" pieces on one line: ".", ";", ",", "!", "?".
_LABEL_PIECE = re.compile(r"(?<=[.;,!?])(?=[ \t]+[A-Za-z][^:|()\n.!?]{0,59}:[ \t])")
# A token with letters then a digit names a value of its own: "P0", "Sev3", "p95", "E5", "v2".
_CODE_TOK = re.compile(r"(?<![A-Za-z0-9])[A-Za-z]{1,6}[0-9][A-Za-z0-9.]*(?![A-Za-z0-9])")


def _row_key(label):
    """A row label as both sides are matched on: case, spaces and emphasis do not count; every
    word does, a last one-letter word ("Variant A") and digits ("Q4 2026", "Sev 1") included."""
    t = re.sub(r"[*_`]", "", label).replace("\u2019", "'")
    return re.sub(r"\s+", " ", t).strip().strip(":").strip().casefold()


def _cells(line):
    t = line.strip()
    if t.startswith("|"):
        t = t[1:]
    if t.endswith("|"):
        t = t[:-1]
    return [c.strip() for c in t.split("|")]


@_once
def labelled_rows(text):
    """{label key: (label as written, [(column key, cell)], start, heads)} for every table row and
    every "- Item: value" line of text. The column key is the header, folded, or "#n" for a table
    with no header text. A table whose first column repeats a value ("| Rafaela | Rotate keys |",
    "| Rafaela | Add alerts |") takes its second column as the label when that one does not. A
    label said in two tables ("Control" in a primary and a secondary metric table) is keyed with
    its table's header; one said twice in one table or list names no one row and is dropped."""
    entries = []
    lines = text.split("\n")
    starts, pos = [], 0
    for ln in lines:
        starts.append(pos)
        pos += len(ln) + 1
    i = 0
    while i < len(lines):
        if "|" in lines[i] and i + 1 < len(lines) and _TABLE_SEP.match(lines[i + 1]):
            head = _cells(lines[i])
            body = []
            j = i + 2
            while j < len(lines) and "|" in lines[j] and lines[j].strip():
                c = _cells(lines[j])
                if len(c) > 1:
                    body.append((c, starts[j]))
                j += 1
            lc, skip = 0, set()
            firsts = [_row_key(c[0]) for c, _at in body]
            if len(head) > 2 and body and (_row_key(head[0]) in ("#", "no", "no.", "n", "rank", "")
                                           and all(re.fullmatch(r"\d{1,3}\.?", f or "") for f in firsts)):
                # "| # | Risk | Owner |": a running number, not the row's subject; a rewrite may
                # renumber the rows.
                seconds = [_row_key(c[1]) for c, _at in body]
                if all(seconds) and len(set(seconds)) == len(seconds):
                    lc, skip = 1, {0}
            elif len(set(firsts)) < len(firsts) and len(head) > 2:
                seconds = [_row_key(c[1]) for c, _at in body]
                if all(seconds) and len(set(seconds)) == len(seconds):
                    lc = 1
            sig = " | ".join(_row_key(h) for h in head)
            heads = {_row_key(h): h for h in head if _row_key(h)}
            for c, at in body:
                if not c[lc]:
                    continue
                cols = [(_row_key(head[n]) if n < len(head) and _row_key(head[n]) else f"#{n}", cell)
                        for n, cell in enumerate(c) if n != lc and n not in skip and cell]
                if cols and _row_key(c[lc]):
                    entries.append((_row_key(c[lc]), sig, c[lc].strip(), cols, at, heads))
            i = j
            continue
        m = _LIST_ROW.match(lines[i])
        pieces = _LABEL_PIECE.split(lines[i]) if ":" in lines[i] else []
        if m and _row_key(m.group("label")) and len(pieces) < 2:
            entries.append((_row_key(m.group("label")), "", m.group("label").strip(), [("", m.group("val"))],
                            starts[i], {}))
        elif pieces:
            # "Data residency in EU: Yes", "Cloud: SOC 2 audited. Self-hosted: not audited.", or
            # "- SSO: Yes, SCIM: No": each "Label: value" piece of a line, after any stop, reads as a
            # "- Label: value" line does.
            off = 0
            if m:
                pieces[0] = " " * (m.start("label")) + pieces[0][m.start("label"):]
            for piece in pieces:
                m = _LABEL_LINE.match(piece.rstrip(" \t.;,!?"))
                if m and _row_key(m.group("label")):
                    entries.append((_row_key(m.group("label")), "", m.group("label").strip(),
                                    [("", m.group("val"))], starts[i] + off, {}))
                off += len(piece)
        i += 1
    by = {}
    for e in entries:
        by.setdefault(e[0], []).append(e)
    rows = {}
    for k, es in by.items():
        if len(es) == 1:
            rows[k] = es[0][2:]
        elif len({e[1] for e in es}) == len(es) and all(e[1] for e in es):
            for e in es:
                rows[f"{k} @ {e[1]}"] = e[2:]
    return rows


@functools.lru_cache(maxsize=8192)
def _cell_facts(cell):
    """((kind, key), ...) of the values one cell holds: numbers by value, currency, percent and
    unit; quarters, halves and years; dates; ids; codes ("P0", "Sev3"); names. Read once per
    cell for the whole check: both sides of a table hold the same cells."""
    out = []
    spans = []
    for m in QUARTER.finditer(cell):
        out.append(("time", "q:" + re.sub(r"[\s']", "", m.group(0)).upper()))
        spans.append((m.start(), m.end()))
    for a, b, _raw, cands in date_hits(cell):
        out.append(("time", "d:" + repr(sorted(cands))))
        spans.append((a, b))
    for m in TICKET.finditer(cell):
        out.append(("id", m.group(0)))
        spans.append((m.start(), m.end()))
    work = _blank_spans(cell, spans)
    spans = []
    for m in _CODE_TOK.finditer(work):
        out.append(("code", m.group(0).lower()))
        spans.append((m.start(), m.end()))
    work = _blank_spans(work, spans)
    for n in number_occurrences(work):
        # A minus is part of the value ("-0.4 points" is not "+0.4 points"); a plus is not.
        out.append(("num", (n.val, n.cur, n.pct, n.unit, "-" if _effective_dir(n) == "down" else "")))
    for nm in name_set(work):
        if " " not in nm or all(w[:1].isupper() for w in nm.split()):
            out.append(("name", nm.lower()))
    return tuple(out)



def _facts_differ(bf, af):
    """The values of bf that af does not keep, when af holds another value of that kind in their
    place: [(kind, key)]. A value dropped with nothing in its place is left to the other checks,
    and a number with no unit matches one with a unit ("30" in a column headed "minutes")."""
    left = list(af)
    gone = []
    for f in bf:
        if f in left:
            left.remove(f)
            continue
        if f[0] == "num":
            v = next((g for g in left if g[0] == "num" and g[1][:3] == f[1][:3] and g[1][4] == f[1][4]
                      and not (g[1][3] and f[1][3])), None)
            if v is not None:
                left.remove(v)
                continue
        gone.append(f)
    kinds = {g[0] for g in left}
    return [f for f in gone if f[0] in kinds]


_PIECE_SPLIT = re.compile(r"\s*[;,]\s+|\s+(?:and|vs\.?|versus)\s+|\s+/\s+")
_PIECE_STOP = {"in", "at", "on", "of", "the", "for", "by", "a", "an", "to", "from", "was", "is", "were",
               "are", "during", "per", "as", "and", "with"}


@functools.lru_cache(maxsize=8192)
def _piece_numbers(piece):
    """The numbers of one piece of a cell, read once for the whole check: a table holds the
    same pieces on both sides. Callers only read them."""
    return tuple(_number_occurrences(piece, False))


def _value_pieces(cols, heads):
    """[(value key, subject words)] of a row: each value with the words of its own piece of the
    cell ("2.1% in Q1" is 2.1% with "q1") and its column header ("| Q1 |" over "| 3 |"). A piece
    with no value, or more than one, says nothing here."""
    out = []
    for c, cell in cols:
        hw = set(_row_key(heads.get(c, "")).split()) if c and not c.startswith("#") else set()
        for piece in _PIECE_SPLIT.split(cell):
            nums = _piece_numbers(piece)
            # A bare year next to a value is its subject: "14 in 2025".
            vals = [n for n in nums if not (len(nums) > 1 and not n.cur and not n.pct
                                            and re.fullmatch(r"(?:19|20)\d\d", n.val))]
            if len(vals) != 1:
                if not nums:
                    # A date or a name: "design on Jan 12", "Lena (payments)".
                    facts = [f for f in _cell_facts(piece) if f[0] in ("time", "name", "id", "code")]
                    if len(facts) == 1:
                        drop = set(str(facts[0][1]).lower().split()) | set(MONTHS) | set(_WEEKDAY_OF)
                        words = {w for w in re.findall(r"[a-z]+", piece.lower())
                                 if w not in _PIECE_STOP and w not in drop}
                        out.append((facts[0], words | hw))
                continue
            n = vals[0]
            rest = piece.replace(n.shown, " ", 1) if n.shown and n.shown in piece else piece
            words = {w for w in re.findall(r"[a-z0-9]+", rest.lower()) if w not in _PIECE_STOP}
            words.discard(n.val)
            out.append(((n.val, n.cur, n.pct, "-" if _effective_dir(n) == "down" else ""), words | hw))
    return out


def _traded_in_row(bcols, acols, bheads, aheads):
    """True when a row's values changed places between their own subjects, inside one cell or
    between cells: "- Churn: 2.1% in Q1, 1.7% in Q2" now "1.7% in Q1, 2.1% in Q2", or a table
    row "| Engineers | 3 | 5 |" under "Q1 | Q2" now "- Engineers: 5 in Q1, 3 in Q2"."""
    bp, ap = _value_pieces(bcols, bheads), _value_pieces(acols, aheads)
    if len(bp) < 2 or len(ap) < 2 or not all(w for _v, w in bp) or not all(w for _v, w in ap):
        return False
    bvals = [v for v, _w in bp]
    avals = [v for v, _w in ap]
    for v, w in bp:
        score = [len(w & aw) for _av, aw in ap]
        best = max(score)
        if best == 0 or score.count(best) > 1:
            continue
        av = ap[score.index(best)][0]
        # The value moved: the piece with its subject now holds another of the row's values, and
        # its own value stands under another subject.
        if av != v and av in bvals and v in avals:
            return True
    return False


_CELL_ANY = {"unlimited", "no limit", "no cap", "uncapped", "no maximum", "\u221e"}


def _same_cell(bv, av):
    """Two cells that say one thing: the same words, "No" and "Not included", "Yes" and a check
    mark, "Unlimited" and "No limit"."""
    if _row_key(bv) == _row_key(av):
        return True
    yb, ya = _yes_no(bv), _yes_no(av)
    if yb is not None and yb == ya:
        return True
    fb, fa = re.sub(r"[*_`.]", "", bv).strip().casefold(), re.sub(r"[*_`.]", "", av).strip().casefold()
    return fb in _CELL_ANY and fa in _CELL_ANY


@_once
def row_changes(before, after):
    """[(label, before cell, after cell, start in after)] for each row whose label stands on both
    sides with another value in it (see the section note)."""
    if before == after:
        return []     # the same text holds every fact in its place
    if "|" not in before and ":" not in before:
        return []
    br = labelled_rows(before)
    if not br:
        return []
    ar = labelled_rows(after)
    out = []
    # Each column's values as the before rows hold them: a cell that now holds another row's
    # value took that value from it.
    held = {}
    for k, (_n, bcols, _bs, _h) in br.items():
        for c, v in bcols:
            held.setdefault(c, {}).setdefault(_row_key(v), set()).add(k)
    for k, (name, bcols, _bs, heads) in br.items():
        if k not in ar:
            continue
        _al, acols, astart, _ah = ar[k]
        akeys = {c for c, _v in acols}
        pairs = []
        shared = [c for c, _v in bcols if c in akeys and not c.startswith("#") and c]
        if shared or all(c.startswith("#") for c, _v in bcols + acols):
            adict = dict(acols)
            pairs = [(c, bv, adict[c]) for c, bv in bcols if c in adict]
        else:
            pairs = [("", " ; ".join(v for _c, v in bcols), " ; ".join(v for _c, v in acols))]
        hit = False
        for col, bv, av in pairs:
            if _same_cell(bv, av) or (_yes_no(bv) is not None and _yes_no(av) is not None):
                continue    # a yes/no cell turned around is a negation the gate refuses
            # With more than one value column, the column names the value: "Engineers, Q1".
            label = name if not (len(bcols) > 1 and col in heads) else f"{name}, {heads[col]}"
            # Another value of a kind the cell held, or the very value another row held in this
            # column ("| Free | $0 |" now "| Free | Custom |", Enterprise's): a changed fact. A
            # cell reworded in place, its values kept, is not.
            if held.get(col, {}).get(_row_key(av), set()) - {k} or _facts_differ(_cell_facts(bv), _cell_facts(av)) \
                    or _short_value_changed(bv, av):
                out.append((label, bv, av, astart))
                hit = True
        if not hit:
            # The same values, traded between their subjects in the row.
            if _traded_in_row(bcols, acols, heads, _ah):
                out.append((name, " ; ".join(v for _c, v in bcols), " ; ".join(v for _c, v in acols), astart))
    return out


def _short_value_changed(bv, av):
    """A short value of words alone, a status or a state ("Status: Blocked" now "Status: On
    track"), swapped for one that shares none of its words. A longer cell reworded is not."""
    bw, aw = re.findall(r"[A-Za-z]+", bv.lower()), re.findall(r"[A-Za-z]+", av.lower())
    if not bw or not aw or len(bw) > 3 or len(aw) > 3 or re.search(r"\d", bv + av):
        return False
    return not ({_stem(w) for w in bw} & {_stem(w) for w in aw})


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


@functools.lru_cache(maxsize=65536)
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


_LOWER_RUN = re.compile(r"[a-z0-9]+")
_LOWER_ALNUM = frozenset("abcdefghijklmnopqrstuvwxyz0123456789")


class Sources:
    def __init__(self, texts):
        raw = year_forms("\n".join(texts))
        self.raw = raw
        self._names = None
        self.hay = fold(raw)
        self.numbers = set()
        self.units = {}       # value -> {unit}: "4 minutes" gives 4 -> {"min"}
        self.unit_values = {}  # unit -> {value}
        self.currencies = {}  # value -> {currency or ""}: "$5" gives 5 -> {"usd"}
        self.parts = {}       # value -> [Parts]: "-2%" gives 2 -> [a minus sign]
        self._same_cache = {}
        self._text_cache = {}
        self._runs = None
        self._line_ctx = {}
        last = None     # (unit, heads, end, currency, percent) of the number before
        for m in NUMBER.finditer(raw):
            vals = num_keys(m)
            if vals is None:
                continue
            self.numbers |= vals
            cur = cur_of(m)
            parts = Parts(*_num_parts(raw, m.start(), _num_end(m), m.group("sign")))
            for x in vals:
                self.currencies.setdefault(x, set()).add(cur)
                self.parts.setdefault(x, []).append(parts)
            u = unit_of(m)
            if not u and last and last[0] and (last[3], last[4]) == (cur, bool(m.group("pct"))) and \
                    not _SENT_END.search(raw, last[2], m.start()) and not _head_words(raw, _num_end(m)):
                # "6 engineers in H1, 4 in H2": the 4 counts engineers, unsaid (see Num.soft).
                for x in vals:
                    self.units.setdefault(x, set()).update({last[0], *last[1]})
                    self.unit_values.setdefault(last[0], set()).add(x)
            last = (u, () if not u or strong_unit(m) else _head_words(raw, _num_end(m)), _num_end(m),
                    cur, bool(m.group("pct")))
            if u:
                for x in vals:
                    self.units.setdefault(x, set()).add(u)
                    self.unit_values.setdefault(u, set()).add(x)
                # Every word of what it counts: "12 new customers" counts customers too.
                for h in () if strong_unit(m) else _head_words(raw, _num_end(m)):
                    for x in vals:
                        self.units[x].add(h)
        self.pol_raw = _pol_text(raw)
        scanned, self.subject_neg = _scan(self.pol_raw)
        self.neg_scope = _neg_scope(self.pol_raw)
        self.polarity = _polarity_counts(raw, None, scanned)
        self.negated = _negated_stems(self.polarity, self.subject_neg)
        for m in re.finditer(r"\d+(?:\.\d+)?", raw):
            v = num_value(m.group(0))
            if v is not None:
                self.numbers.add(v)
        # "One customer" in a source backs "1 customer" in a rewrite.
        ones = [m for m in ONE.finditer(raw) if _head_words(raw, m.end())]
        for m in list(WORD_NUM.finditer(raw)) + ones:
            v = "1" if m in ones else str(word_value(m.group(1)))
            self.numbers.add(v)
            self.parts.setdefault(v, []).append(Parts(*_num_parts(raw, m.start(), m.end())))
            u = _word_unit(raw, m.end())
            if u:
                self.units.setdefault(v, set()).add(u)
                self.unit_values.setdefault(u, set()).add(v)
        for m in FREQ_WORD.finditer(raw):
            v = _freq_value(m)
            self.numbers.add(v)
            self.parts.setdefault(v, []).append(Parts(*_num_parts(raw, m.start(), m.end())))
            self.units.setdefault(v, set()).add("x")
            self.unit_values.setdefault("x", set()).add(v)
        for m in _V_GLUED.finditer(raw):
            v = num_value(m.group(1)) if re.fullmatch(NUM_CORE, m.group(1)) else m.group(1)
            self.parts.setdefault(v, []).append(Parts(*_num_parts(raw, m.start(1), m.end())))
        self.dates = set()
        for ln in raw.splitlines():
            for h in date_hits(ln):
                self.dates.update(h[3])

    def names(self, known=frozenset()):
        """The names the sources hold, read once, for the swap check."""
        if self._names is None:
            self._names = name_set(self.raw, known)
        return self._names

    def has_text(self, s):
        s = fold(s).strip(" .,;:")
        if not s:
            return True
        hit = self._text_cache.get(s)
        if hit is None:
            first = _LOWER_RUN.match(s)
            if first:
                # Only where a word of the sources starts with s's first word: one look per such
                # place, not a search of the whole text per string (quadratic on a long table).
                if self._runs is None:
                    self._runs = {}
                    for m in _LOWER_RUN.finditer(self.hay):
                        self._runs.setdefault(m.group(0), []).append(m.start())
                end = len(s)
                hit = any(self.hay.startswith(s, p) and not (p + end < len(self.hay)
                                                             and self.hay[p + end] in _LOWER_ALNUM)
                          for p in self._runs.get(first.group(0), ()))
            else:
                hit = re.search(r"(?<![a-z0-9])" + re.escape(s) + r"(?![a-z0-9])", self.hay) is not None
            self._text_cache[s] = hit
        return hit

    def parts_ok(self, keys, parts, line="", solid=False):
        """A number with a sign, a bound or a rate is backed only by a source number that says
        the same: "-2%" by "-2%" or "down 2%", "at least 5" by "at least 5" or "5 or more",
        "$49 per year" by "$49 per year". A source number with no rate says nothing either way,
        and a hedge ("about 40") or a dropped bound adds no fact. A rate the line says in other
        words agrees, as verify reads it: "600 requests per minute per key" backs "Each key gets
        600 requests a minute"."""
        r = Parts(*parts)
        occ = [o for k in keys for o in self.parts.get(k, ())]
        if not occ:
            return True
        def in_words(o):
            # Read the line's words only when two rates disagree, once per line.
            if not line:
                return False
            ctx = self._line_ctx.get(line)
            if ctx is None:
                ctx = self._line_ctx[line] = {k for k in map(ctx_key, _CTX_TOK.findall(line)) if k}
            return any(_rate_forms_ok(fo, ctx, fr, ctx) for fo in _rate_forms(o.rate)
                       for fr in _rate_forms(r.rate))
        return any(_sign_ok(o, r) and _role_ok(o, r, solid)
                   and (not r.cmp or r.weak or r.cmp == "approx" or o.cmp == r.cmp)
                   and (not r.rate or not o.rate or _rates_agree(o.rate, r.rate) or in_words(o))
                   for o in occ)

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

    def head_ok(self, keys, heads):
        """A word of what the rewrite's number counts is one the sources count with it."""
        return any(_same_unit(h, u) for k in keys for u in self.units.get(k, ()) for h in heads)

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


def _word_unit(text, end):
    """The unit of a number word, as unit_of() reads one after digits: "two weeks" gives "wk",
    "two customers" gives "custom", "two of them" gives None."""
    nxt = re.match(r"[ \t]+([A-Za-z][\w-]*)", text[end:end + 40])
    if not nxt:
        return None
    w = nxt.group(1).lower()
    if w in UNIT_CANON:
        return UNIT_CANON[w]
    if w in NOT_UNIT or w in CUR_WORD or w in _PAST_VERB or _dir_verb(w):
        return None
    return _stem(w)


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
    if not nxt or m.group("suf") or _stop_word(nxt.lower()) or nxt.lower() in CUR_WORD \
            or not nxt[:1].isalpha() or nxt.lower() in VERB_AFTER or nxt.lower() in _PAST_VERB \
            or _dir_verb(nxt.lower()):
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
    """Stems that name one unit: equal, one a prefix of the other ("min" and "minut"), or two
    names for one thing ("people" and "person", "percentage points" and "points")."""
    a, b = SAME_COUNT.get(a, a), SAME_COUNT.get(b, b)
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
    heads = header_rows(text)
    for no, line in enumerate(text.splitlines(), 1):
        _extract_line(items, no, line, names, lowers, no - 1 in heads)
    return items


def _extract_line(items, no, line, names, lowers, header=False):
    """The facts on one line of extract(), appended to items. header: a table's header row, whose
    column names are no names without a name's shape ("GitHub") or a known name."""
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
    take(PERCENTILE, "percentile", lambda m: m.group(0).lower())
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
        if nxt and not _stop_word(nxt.lower()) and nxt.lower() not in VERB_AFTER:
            show_end = m.end("noun")
        shown = work[m.start():show_end].strip()
        parts = _num_parts(work, m.start(), _num_end(m), m.group("sign"))
        unit = unit_of(m)
        if _YEAR.fullmatch(m.group("core") or "") and not (pct or suf or cur_of(m)):
            # "In 2025 Stripe processed": a year counts nothing after it.
            unit, shown = None, m.group(0).strip().split()[0]
        pre = work[max(0, m.start() - 24):m.start()]
        if _PLATFORM.search(pre) or _NAMED_NUM.search(pre):
            # "Tier 2 includes", "iOS 15 support": a name with a number, counting nothing.
            unit, shown = None, work[m.start():m.end("core")].strip()
        heads = () if unit is None or strong_unit(m) else _head_words(work, _num_end(m))
        items.append((no, "percent" if pct else "number", shown, (keys, cur_of(m), parts, heads), orig, unit))
        spans.append((m.start(), m.end("core") + len(pct or "") + len(suf or "")))
    work = _blank_spans(work, spans)
    spans = []
    for m in WORD_NUM.finditer(work):
        key = ({str(word_value(m.group(1)))}, "", _num_parts(work, m.start(), m.end()), _head_words(work, m.end()))
        items.append((no, "number", m.group(0), key, orig,
                      _word_unit(work, m.end())))
        spans.append((m.start(), m.end()))
    for m in FREQ_WORD.finditer(work):
        key = ({_freq_value(m)}, "", _num_parts(work, m.start(), m.end()), ())
        items.append((no, "number", m.group(0), key, orig, "x"))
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
            # "SOC 2 Type II", "Office 365 E5", "Tier 2 Support": a number blanked inside the
            # name stays in it, so the name is the one the source writes.
            whole = orig[m.start():m.end()].split()
            dropped = len(m.group(0).split()) - len(parts)
            if len(whole) > len(parts) and all(re.fullmatch(r"[A-Za-z][A-Za-z0-9'\u2019]*|\d+(?:[.-]\d+)*", w)
                                               for w in whole):
                nm = strip_poss(" ".join(whole[dropped:]))
            if not header or nm.lower() in names or any(_strong_name(p) for p in parts):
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
        if header and w.lower() not in names and not _strong_name(w):
            continue
        items.append((no, "name", w, w, orig, None))


def _number_waived(item, allow):
    """An --allow-drop token that names this number, sign aside: "-2%" waives the rewrite's
    "2% drop", as it waives the lost "-2%" in verify."""
    for tok in allow:
        tv = _norm(tok).strip().lstrip("-+\u2212\u00b1")
        if tv and any(c.isdigit() for c in tv) and (item == tv or item.startswith(tv + " ")):
            return True
    return False


class _NegItem(str):
    """A reported negation's text, carrying the --allow-drop token that waives it."""
    token = None


def _neg_new(new, no, msg, line, stem, need=()):
    """Report a negation with the token that waives it, for the report's way out."""
    item = _NegItem(msg)
    item.token = _neg_token(stem, msg, need)
    new.append((no, "negation", item, line))


def _joined_name(item, raw):
    """A product name joined from words one source sentence says apart: "Android SDK" from "The
    SDK has not been released for Android". It needs an all-caps word (SDK, API, CLI), so two
    people's names in one sentence never make a third."""
    words = item.split()
    if len(words) < 2 or not any(len(w) >= 2 and w.isupper() and w.isalpha() for w in words):
        return False
    return any(all(re.search(r"(?<![\w-])" + re.escape(w) + r"(?![\w-])", sent) for w in words)
               for sent in re.split(r"(?<=[.!?])\s+|\n", raw))


def added(rewrite, srcs, names=frozenset(), allow=(), moved=None):
    """[(line_no, kind, item, line_text)] for every fact in the rewrite that no source holds:
    a number, date, name, quote, id or link no source has; a number whose noun the sources pair
    with another number ("19 minutes" where they say "4 minutes"); a negation flipped against
    every source. moved: a list that gets the values a source holds that may have moved to
    another subject, row or place (a warning, never a block)."""
    new = []
    mv = moved if moved is not None else []
    rewrite = year_forms(rewrite)
    if rewrite == srcs.raw:
        return new     # the sources' own text, whole: every fact is theirs, in its place
    new += _added_values(rewrite, srcs, names, allow, mv)
    lines = rewrite.splitlines()
    _added_places(rewrite, srcs, names, lines, new, mv)
    _added_negations(rewrite, srcs, lines, allow, new)
    if allow:
        # Every report has a way out: the token as printed, passed to --allow-drop, clears it.
        new = [x for x in new if _allowed(x[2], allow) is None and not _number_waived(x[2], allow)
               and not (x[1] == "row" and any(_norm(t).strip() and _norm(t).strip() in _norm(x[2]) for t in allow))]
    return new


def _added_values(rewrite, srcs, names, allow, mv):
    """The added() rows for each number, date, name, quote, id, link or version of the rewrite
    that no source holds; a value a source holds in another place goes to mv."""
    new = []
    for (no, kind, item, key, line, unit) in extract(rewrite, names):
        if kind == "date" and isinstance(key, list):
            ok = date_ok(key, srcs.dates) or srcs.has_text(item)
        elif kind in ("number", "percent") and isinstance(key, tuple):
            keys, cur, parts, heads = key
            # What a number counts is read as verify reads it: "12 new customers" and "12
            # customers" count customers, whichever of them is the source.
            ok = (bool(keys & srcs.numbers) and srcs.currency_ok(keys, cur)
                  and (srcs.unit_ok(keys, unit) or srcs.head_ok(keys, heads))
                  and srcs.parts_ok(keys, parts, line))
            if not ok and bool(keys & srcs.numbers) and srcs.currency_ok(keys, cur) and (
                    srcs.unit_ok(keys, unit) or srcs.head_ok(keys, heads)):
                turned = srcs.parts_ok(keys, parts, line, solid=True)
                if turned:
                    # Its place in "from X to Y" turned: a moved value.
                    mv.append((no, kind, f"{item} (a source gives it another place in from/to)", line))
                    continue
            if not ok and bool(keys & srcs.numbers) and srcs.currency_ok(keys, cur) and \
                    srcs.parts_ok(keys, parts, line) and not any(srcs.units.get(k) for k in keys):
                # "2 engineers" where a source says "6 engineers ... and 2": the value is the
                # source's, said there with no noun; its noun goes with another value. A moved
                # value, not a new one.
                mv.append((no, kind, f"{item} (a source says it with no noun of its own)", line))
                continue
        elif kind == "number":
            ok = bool(key & srcs.numbers)
        elif kind == "version":
            # "v2.1" is backed by a source's "Version 2.1".
            ok = srcs.has_text(key) or srcs.has_text("version " + key[1:])
        elif kind == "name" and " " not in key:
            # "Ad spend: $40k" from "We spent $40k on ads": one word, singular or plural; "Thu"
            # from "Thursday", as "Mar" from "March".
            forms = (key, key + "s", key + "es", key[:-1] if key.endswith("s") else key)
            ok = any(srcs.has_text(k) for k in forms) or (
                _weekday(key) is not None and any(srcs.has_text(w) for w in WEEKDAYS[_weekday(key)]))
        else:
            ok = srcs.has_text(key)
            if not ok and kind == "name" and _joined_name(item, srcs.raw):
                ok = True
        if not ok and kind in ("number", "percent") and _number_waived(item, allow):
            ok = True
        if not ok:
            new.append((no, kind, item, line))
    return new



def _added_places(rewrite, srcs, names, lines, new, mv):
    """Bounds, span ends and versions no source gives a value (to new), and values, dates and
    rows the sources say of another subject (to mv)."""
    # A date or id the sources hold, with a bound or span end none of them gives it: "until
    # March 3" turned into "from March 3", "before March 3" where a source says "on March 3".
    for kind, occ, same in (("date", date_occurrences, lambda r, o: date_ok(r.val, o.val)),
                            ("date", period_occurrences, lambda r, o: r.val == o.val),
                            ("id", id_occurrences, lambda r, o: r.val == o.val)):
        so = None
        for r in _mark_uniq(occ(rewrite)).values():
            if not (r.cmp or r.role):
                continue
            so = list(_mark_uniq(occ(srcs.raw)).values()) if so is None else so
            cands = [o for o in so if same(r, o)]
            if cands and not any(_mark_ok(o, r, dropped=False) for o in cands):
                no = rewrite.count("\n", 0, r.pos) + 1
                (mv if kind == "id" else new).append((no, kind, f"{r.shown} (a source says {cands[0].shown})",
                            lines[no - 1] if no <= len(lines) else ""))
    # A version with a bound or span end no source gives it: "at least v6.4" where a source says
    # "v6.4" (a version after the word "version" is read with the numbers).
    for m in _V_GLUED.finditer(rewrite):
        parts = _num_parts(rewrite, m.start(1), m.end())
        val = num_value(m.group(1)) if re.fullmatch(NUM_CORE, m.group(1)) else m.group(1)
        if (parts[2] or parts[5]) and not srcs.parts_ok({val}, parts):
            no = rewrite.count("\n", 0, m.start()) + 1
            turned = srcs.parts_ok({val}, parts, solid=True)
            # Its place in "from X to Y" turned is a moved value; another bound is a new fact.
            (mv if turned else new).append(
                (no, "version", m.group(0) + (" (a source gives it another place in from/to)" if turned else ""),
                 lines[no - 1] if no <= len(lines) else ""))
    # A number or date the sources say of one subject, put with another: "Onboarding takes 14 days
    # and review takes 3 days" in a source, the 14 and the 3 traded in the rewrite.
    for kind, a, b, q in swap_keepers(srcs.raw, rewrite, srcs.names(names)):
        no = rewrite.count("\n", 0, a.pos) + 1
        own = [(k, w) for k, w in b.ctx.items() if k not in q.ctx and k not in a.ctx] or \
            [(k, w) for k, w in b.ctx.items() if k not in q.ctx]
        mv.append((no, kind, f'{a.shown} (swapped with {q.shown}: a source says it with '
                              f'"{_subject_word(own, srcs.raw, b.pos)}")',
                    lines[no - 1] if no <= len(lines) else ""))
    # A row whose label a source gives with another value in it.
    for label, bv, av, at in row_changes(srcs.raw, rewrite):
        no = rewrite.count("\n", 0, at) + 1
        mv.append((no, "row", f"{label}: {av} (a source says {bv})", lines[no - 1] if no <= len(lines) else ""))



def _added_negations(rewrite, srcs, lines, allow, new):
    """The added() rows for each negation the rewrite turned against its sources: yes/no cells
    and answers, negated claims, subject negations and word flips, one flag each."""
    seen = set()
    raw_rewrite, rewrite = rewrite, _pol_text(rewrite)
    # The negated claims of this pair, by key: what negation_waived and _neg_token read.
    need = {}
    claim_flips = _claim_flips(srcs.raw, raw_rewrite, need)
    fixed = _no_longer_ok(srcs.raw, rewrite)
    scanned, subjs = _scan(rewrite)
    counts = _polarity_counts(rewrite, None, scanned)
    # A yes/no cell a source gives a row, turned around in the same row here.
    for stem, at, msg, _kind in _cell_flips(srcs.raw, raw_rewrite):
        if not negation_waived(stem, allow, need):
            no = raw_rewrite.count("\n", 0, at) + 1
            _neg_new(new, no, msg, lines[no - 1] if no <= len(lines) else "", stem, need)
            seen.add(stem)
    # A yes/no answer a source gives that the rewrite says the other way, or back.
    neg_claims, answered = [], set()
    for stem, no, msg, _kind in claim_flips:
        if stem in need:
            neg_claims.append((stem, no, msg))
            continue
        # A yes/no answer turned: the negated sentence that turned it is that same flip, waived
        # or not, and is not reported again.
        answered.add(stem)
        if stem not in seen and not negation_waived(stem, allow, need):
            _neg_new(new, no, msg, lines[no - 1] if 0 < no <= len(lines) else "", stem, need)
            seen.add(stem)
    # A word whose flip turned negated claims explain is reported claim by claim, at the end.
    covered = set().union(*(need[s] for s, _no, _m in neg_claims)) if neg_claims else set()
    # A negation the sources say of one subject, moved to another (see _negation_trades).
    for stem, no, msg, _kind in _negation_trades(srcs.pol_raw, rewrite):
        if stem not in covered and not negation_waived(stem, allow, need):
            _neg_new(new, no, msg, lines[no - 1] if no <= len(lines) else "", stem, need)
            seen.add(stem)
    rneg = _negated_stems(counts, subjs)
    # A subject negation in the rewrite that no source holds: no source negates any of its words,
    # and a source states one.
    for no, word, phrase, stems in subjs:
        if negation_waived(_subject_key(word), allow, need):
            continue
        if not stems & srcs.negated and any(srcs.polarity.get(s, (0, 0))[1] for s in stems):
            _neg_new(new, no, f"{phrase} (no source negates it)", lines[no - 1], _subject_key(word), need)
    # A source's subject negation the rewrite states as true: the rewrite states one of its words
    # that no source states, and negates none of them.
    for _sno, sword, phrase, stems in srcs.subject_neg:
        if stems & rneg or negation_waived(_subject_key(sword), allow, need):
            continue
        for (no, stem, w, neg) in scanned:
            if (not neg and stem in stems and stem not in seen and not srcs.polarity.get(stem, (0, 0))[1]
                    and not negation_waived(stem, allow, need)):
                _neg_new(new, no, f'{w} (a source negates it: "{phrase}")', lines[no - 1], _subject_key(sword), need)
                seen |= stems       # one flag per negated claim, not one per word of it
                break
    rscope = _neg_scope(rewrite)
    for (no, stem, w, neg) in scanned:
        sn, sp = srcs.polarity.get(stem, [0, 0])
        if stem in seen or stem in covered or negation_waived(stem, allow, need) or \
                (stem in rscope if not neg else stem in srcs.neg_scope):
            continue
        if not neg and sn and not sp:
            _neg_new(new, no, f"{w} (every source negates it)", lines[no - 1], stem, need)
            seen.add(stem)
        elif neg and sp and not sn and stem not in fixed:
            _neg_new(new, no, f"not {w} (no source negates it)", lines[no - 1], stem, need)
            seen.add(stem)
    # A negated claim turned, which no word count shows ("iOS does not" traded to Android, or
    # "It does not cover macOS" merged into "covers Windows and macOS"): one flag per claim, and
    # none where a word of it is flagged above already.
    for stem, no, msg in neg_claims:
        if not need[stem] & (seen | answered) and not negation_waived(stem, allow, need):
            _neg_new(new, no, msg, lines[no - 1] if 0 < no <= len(lines) else "", stem, need)
            seen.add(stem)



def _subject_word(own, raw, pos):
    """The word of own [(key, word)] that best names a subject, for a report line: a date, id,
    digit token first, then a time word with the word after it ("last quarter"), then the other
    word nearest the value ("10,000 rows on Free" names "Free", not the sentence's "Exports"); a
    one-letter word takes the word before it ("Team A")."""
    lo = max(0, pos - 160)
    near_txt = raw[lo:pos + 160]

    def dist(w):
        hits = [lo + m.start() for m in re.finditer(r"(?<![A-Za-z0-9])" + re.escape(w) + r"(?![A-Za-z0-9])",
                                                    near_txt)]
        return min((abs(h - pos) for h in hits), default=10 ** 6)

    def lead(w):
        # Capitalised for its place: the first word of a line or sentence, or a "Status:" label.
        return bool(re.search(r"(?:^|\n|[.!?][ \t]+)[ \t#*_-]*" + re.escape(w) + r"(?![A-Za-z0-9])", near_txt)
                    or re.search(r"(?<![A-Za-z0-9])" + re.escape(w) + r"(?:[ \t]+\w+){0,3}[ \t]*:", near_txt))

    def rank(kw):
        k, w = kw
        if k.startswith("date:") or _has_digit(k):
            return (0, False, dist(w))
        return (1 if k in TIME_SUBJECT else 2, not w[:1].isupper() or lead(w), dist(w))
    k, w = min(own, key=rank)
    if len(w) == 1 and w.isalpha():
        prev = re.search(r"([A-Z][A-Za-z]+)[ \t]+" + re.escape(w) + r"(?![A-Za-z0-9])", near_txt)
        if prev:
            w = prev.group(0)
    if k in TIME_SUBJECT:
        near = [m for m in re.finditer(r"\b" + re.escape(w) + r"[ \t]+([A-Za-z]+)", raw[max(0, pos - 80):pos + 80])]
        if near:
            m = min(near, key=lambda m: abs(m.start() + max(0, pos - 80) - pos))
            w = m.group(0)
    return w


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


def _source_value(item, srcs):
    """The sources hold the value of this reported number ("12 customers" when a source says
    "12 new customers")."""
    m = NUMBER.search(item)
    if m and num_keys(m) and num_keys(m) & srcs.numbers:
        return True
    w = WORD_NUM.search(item)
    return bool(w and str(word_value(w.group(1))) in srcs.numbers)


def added_report(new, label, n_sources, srcs=None, moved=()):
    out = _added_lines(new, label, n_sources, srcs)
    if moved:
        out += [f"{MOVED_HEAD} ({len(moved)}): a value a source holds may stand with another subject, row "
                "or date here. Best effort, with known gaps; this does not block the receipt."]
        for (no, kind, item, line) in list(moved)[:20]:
            out.append(f"  line {no}  {kind}  \"{item}\"")
            out.append(f"      | {context(line, item)}")
        if len(moved) > 20:
            out.append(f"  ... {len(moved) - 20} more")
    return out


def _added_lines(new, label, n_sources, srcs=None):
    if not new:
        return [f"CLEAN: every number, date, name, quote and id read in {label} is in one of the "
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
    # Every report has a way out, printed as the exact flag that clears it. A value a source
    # holds with other words is told apart from one no source holds, which wants a source.
    nums = [item for (_n, kind, item, _l, _m) in rows if kind in ("number", "percent")
            and "(swapped with" not in item and srcs is not None and _source_value(item, srcs)]
    negs = [getattr(item, "token", None) or item for (_n, kind, item, _l, _m) in rows if kind == "negation"]
    rest = [item for (_n, kind, item, _l, _m) in rows if kind != "negation" and item not in nums]
    if negs:
        out.append("If a negation change was asked for (the user wants it), rerun with "
                   + " ".join(_flag(w) for w in dict.fromkeys(negs)) + " and tell the reader.")
    if nums:
        out.append("If a number is the source's own, reworded on purpose (\"12 customers\" for \"12 new "
                   "customers\"), rerun with " + " ".join(_flag(v) for v in dict.fromkeys(nums))
                   + " and tell the reader.")
    if rest:
        out.append("If a fact is right and no source file holds it (the user said it), pass the file "
                   "that does, or rerun with " + " ".join(_flag(v) for v in dict.fromkeys(rest))
                   + " and tell the reader.")
    return out
