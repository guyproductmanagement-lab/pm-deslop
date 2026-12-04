"""The learn loop: turn your wording corrections into rules, and drop the rules that stop earning
their place.

  deslop.py learn add --phrase P [--quote Q] [--say S] [--rule] [--no-promote]
        Log one correction: P is the wording you did not want (4 words at most), Q your words when
        you said so, S what to write instead. Promotes at once unless --no-promote.
  deslop.py learn diff BEFORE AFTER [--add]
        Word diff of a draft against the version you kept. Short voice cuts and swaps are listed;
        numbers, names, ids, paths and long rewrites are content and skipped. --add logs them,
        and saves AFTER as your accepted text.
  deslop.py learn accept FILE...
        Save your own writing as accepted text. New rules are tested against it before they go
        live, and every rule that fires on it is counted as one override per file.
  deslop.py learn override --rule NAME [--n N]
        Record that you kept text a rule flagged.
  deslop.py learn promote          turn logged corrections into patterns now
  deslop.py learn maintain         expire, retire and archive now (also runs once a day by itself)
  deslop.py learn review           one line per learned rule and per rule near retirement
  deslop.py learn list [--json]
  deslop.py learn drop --phrase P [--why W]     remove a learned pattern for good
  deslop.py learn restore --rule NAME           bring back a retired rule
  deslop.py learn retire --rule NAME            turn a rule off now (your yes to a proposal)
  deslop.py learn keep --rule NAME              keep a proposed rule and reset its overrides

  Every command takes --store DIR (default $DESLOP_HOME, else ~/.deslop) and --today YYYY-MM-DD.

How a correction becomes a rule:
  - A phrase is 4 words at most and not mostly stopwords ("so you can" is refused): longer or
    emptier text is content, not voice. A single word must be 4 letters or more. A phrase whose
    only content word is one of the frequent English words in rules/common-words.txt, in any
    inflection, is refused ("use", "uses", "we use", "the team"): it would fire on every text.
    Filler words people ban on purpose ("actually", "just", "honestly") are exempt, and a
    phrase of two content words ("make sure", "moving forward") is specific enough.
  - One correction makes a warning. A second correction with different words, or one that states
    a rule ("never", "always", "stop using", --rule), makes it an error.
  - A cut found by diff counts only once two separate kept texts cut the same phrase: two make a
    warning, a third makes it an error.
  - A phrase a default rule already catches, matched as the whole phrase, is not added twice. A
    rule that only matches part of the phrase does not count.
  - Each pattern must hit its test cases and miss the near misses (inline code, inside a longer
    word), and must not fire anywhere in your accepted text. Otherwise it is refused, with why.

How a rule leaves:
  - Expiry: a learned rule with no hit and no new correction for expire_days (90) expires. A new
    correction brings it back as a fresh warning. A stated rule ("never", "always", --rule) does
    not expire: it is quiet because it works.
  - Retirement: a rule, learned or default, is retired when, in window_days (90), it fired
    retire_min_hits times (10) or more, you overrode it retire_overrides times (3) or more and at
    least retire_rate (half) as often as it fired, on retire_min_days separate days (3) or more.
    One accepted file counts once per rule, and learn diff --add counts only the lines you
    changed. A retired learned phrase is held; a retired default rule comes back with learn
    restore.
  - A major rule never retires on its own. Major means a default rule at a level in
    learn.major_levels (["error"]), or any rule a rules file marks "major": true ("major": false
    takes a default rule out). When one meets the bar it is proposed instead: learn review and
    learn maintain list it first, every lint and check prints one line about it on stderr, and the
    plugin's SessionStart hook tells Claude to ask you once a session. learn retire turns it off;
    learn keep keeps it and resets its override count. A proposal whose rule drops below the bar
    goes away.
  - learn drop removes a learned phrase and holds it.

The corrections log is a ledger: once a day, rows older than 90 days that no live or held rule
uses move, byte for byte, to corrections-archive-<YYYY>.jsonl beside it. A line that does not
parse is moved, byte for byte, to <file>.bad when the file is next rewritten, and a learned.json
that does not parse is copied to learned.json.bad-<hash> before it is replaced. Writes take a lock
file, <store>/.lock. Nothing is deleted.
"""
from __future__ import annotations

import argparse
import datetime as dt
import difflib
import hashlib
import json
import os
import pathlib
import re
import sys

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import deslop_config as C  # noqa: E402
import deslop_facts as F  # noqa: E402
import deslop_lint as L  # noqa: E402

EDIT = "edit"
EDIT_MIN = 2
ERROR_SIGHTINGS = 2
MAX_PHRASE_CHARS = 60
MIN_WORD_CHARS = 4
CONTEXT_WORDS = 3
LEDGER_DAYS = 90
HITS_DAYS = 365
STAMP = ".maintain-last-run"
NOTICE_STAMP = ".notice-session"
PROPOSALS = "proposals.json"
ONE_SIGHTING = "one sighting"
RULE_STATEMENT = re.compile(
    r"\b(?:never|always|stop\s+(?:using|adding|saying|writing|calling)|no\s+more|ban(?:ned)?|"
    r"(?:don'?t|dont|do\s+not)\s+(?:ever\s+)?(?:use|write|say|call))\b", re.I)
STOPWORDS = set("""a an the and or but if of to in on at by for with from as is are was were be
been being it its this that these those there here we you they he she i our your their his her
my me us them so then than too very just not no do does did has have had will would can could
should may might must also""".split())
# Filler words people ban on purpose. They are frequent, and some are stopwords, but a rule on one
# of them is the point of a voice rule, so the frequency test does not refuse them.
VOICE_WORDS = set("""actually really basically just very quite literally simply truly honestly totally
pretty rather definitely certainly clearly obviously essentially absolutely seriously frankly
genuinely incredibly extremely hopefully arguably ultimately kinda sorta""".split())


# --------------------------------------------------------------------------- store

def paths(store=None):
    d = C.store_dir(store)
    return {"corrections": d / "corrections.jsonl", "learned": d / "learned.json",
            "overrides": d / "overrides.jsonl", "hits": d / "hits.jsonl", "accepted": d / "accepted",
            "stamp": d / STAMP, "proposals": d / PROPOSALS, "notice": d / NOTICE_STAMP}


def _today(s=None):
    return dt.date.fromisoformat(s) if s else dt.date.today()


def _slug(s):
    return re.sub(r"[^a-z0-9]+", "-", s.casefold()).strip("-") or "phrase"


def _write(path, text):
    path = pathlib.Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    with open(tmp, "w", encoding="utf-8", newline="") as fh:
        fh.write(text)
    os.replace(tmp, path)


store_lock = C.store_lock



def _raw_lines(p):
    """(parsed rows, unparseable raw lines) of a jsonl file, read as bytes so a bad byte never
    stops the read and a bad line can be kept exactly as it was."""
    rows, bad = [], []
    try:
        data = pathlib.Path(p).read_bytes()
    except OSError:
        return rows, bad
    for raw in data.splitlines(keepends=True):
        if not raw.strip():
            continue
        try:
            row = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, ValueError):
            bad.append(raw if raw.endswith(b"\n") else raw + b"\n")
            continue
        if isinstance(row, dict):
            rows.append(row)
        else:
            bad.append(raw if raw.endswith(b"\n") else raw + b"\n")
    return rows, bad


def read_rows(path):
    return _raw_lines(path)[0]


def write_rows(path, rows):
    """Rewrite a jsonl file from rows. Lines in it that do not parse are not dropped: they move,
    byte for byte, to <file>.bad first."""
    p = pathlib.Path(path)
    with store_lock(p.parent):
        _rows, bad = _raw_lines(p)
        if bad:
            with open(p.with_name(p.name + ".bad"), "ab") as fh:
                fh.write(b"".join(bad))
        _write(p, "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows))


def _append(path, row):
    p = pathlib.Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    with store_lock(p.parent):
        C.mend_tail(p)
        with open(p, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")


def load_patterns(path):
    """learned.json. One that does not parse is copied to learned.json.bad-<hash> first, so the
    history in it (retired, expired, upgraded) survives the next save."""
    p = pathlib.Path(path)
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise ValueError("not a JSON object")
        data.setdefault("patterns", [])
        return data
    except FileNotFoundError:
        pass
    except (OSError, ValueError):
        try:
            raw = p.read_bytes()
            bak = p.with_name(f"{p.name}.bad-{hashlib.sha256(raw).hexdigest()[:12]}")
            if not bak.exists():
                bak.write_bytes(raw)
        except OSError:
            pass
    return {"about": "Patterns learned from your corrections. deslop loads them as rules named "
                     "learned:<slug>. Change them with deslop.py learn, not by hand.",
            "patterns": [], "expired": [], "retired": [], "retired_rules": []}


def save_patterns(path, data):
    _write(path, json.dumps(data, ensure_ascii=False, indent=2) + "\n")


def _date(row):
    try:
        return dt.date.fromisoformat(str(row.get("date", ""))[:10])
    except ValueError:
        return None


# --------------------------------------------------------------------------- patterns

_NP = r"(?<![\w/.`\[#-])"
_NA = r"(?![\w/`\]-]|\.\w)"


def pattern_for(phrase):
    """A literal phrase as a guarded pattern: no match inside a path, slug, code span or longer
    word. Whitespace runs match any whitespace; a trailing letter may take a plural s."""
    ws = phrase.split()
    body = r"\s+".join(re.escape(w) for w in ws)
    if ws and ws[-1][-1:].isalpha():
        body += "s?"
    return _NP + body + _NA


def check_pattern(pattern):
    try:
        re.compile(pattern, re.I)
    except re.error as e:
        return f"does not compile: {e}"
    return None


def cases_for(phrase, pattern, quote):
    rx = re.compile(pattern, re.I)
    hit = [f"We use {phrase} here."]
    if quote and rx.search(L.mask(quote)):
        hit.append(quote)
    miss = [f"See `{phrase}` in the code.", f"The pre{phrase.replace(' ', '')}x value."]
    return {"hit": hit, "miss": miss}


def verify_cases(pattern, cases):
    rx = re.compile(pattern, re.I)
    out = []
    for t in cases.get("hit", []):
        if not rx.search(L.mask(t)):
            out.append(f"hit case does not hit: {t!r}")
    for t in cases.get("miss", []):
        m = rx.search(L.mask(t))
        if m and L.MASK not in m.group(0):
            out.append(f"near miss hits: {t!r}")
    return out


def _fold(s):
    return " ".join(s.casefold().replace("’", "'").split())


def already_caught(phrase, rules=None):
    """The default rule that already flags this whole phrase, or None.

    Only a match that covers the whole phrase counts. A rule that matches one word inside it, or
    a names check that fires on a person in it, does not: the phrase is still unlearned."""
    target = _fold(phrase)
    rules = [r for r in L.phrase_rules(rules) if r.source != "learned"]
    for f in L.lint(f"We use {phrase} here.", rules=rules):
        if target in _fold(f.get("match", "")):
            return f["rule"]
    return None


def phrase_problem(phrase, max_words):
    """Why this phrase cannot be learned, or None."""
    if not phrase:
        return "--phrase is required: the wording you did not want"
    if "\n" in phrase:
        return "the phrase is one line"
    if len(phrase) > MAX_PHRASE_CHARS:
        return f"the phrase is over {MAX_PHRASE_CHARS} characters; give the word or short phrase"
    ws = phrase.split()
    if len(ws) > max_words:
        return f"the phrase is over {max_words} words; a longer cut is content, not voice"
    clean = [w.casefold().strip(".,;:!?'\"") for w in ws]
    content = [w for w in clean if w not in STOPWORDS or w in VOICE_WORDS]
    if not content:
        return "the phrase is only stopwords; it would fire on ordinary writing"
    if len(content) == 1 and content[0] not in VOICE_WORDS:
        # One content word, alone or with stopwords ("use", "uses", "we use"), is that word.
        w = content[0]
        if len(ws) == 1 and len(w) < MIN_WORD_CHARS:
            return f"a single word under {MIN_WORD_CHARS} letters would fire on ordinary writing"
        if F.is_common(w):
            return (f"\"{w}\" is a frequent English word (in some form), and the phrase has no other "
                    "content word, so it would fire on ordinary writing; give the phrase it sits in")
    if len(ws) >= 3 and len(content) * 2 < len(ws):
        return "the phrase is mostly stopwords; it would fire on ordinary writing"
    return None


# --------------------------------------------------------------------------- accepted text

def accepted_files(cfg):
    out = []
    for p in [paths(cfg.get("_store"))["accepted"]] + [pathlib.Path(os.path.expanduser(x))
                                                        for x in cfg.get("accepted_paths", [])]:
        if p.is_dir():
            out += sorted(f for f in p.rglob("*") if f.is_file() and f.suffix.lower() in (".md", ".txt"))
        elif p.is_file():
            out.append(p)
    return out


def corpus_hit(pattern, cfg):
    """(file, line, text) of the first place the pattern fires in your accepted text, or None."""
    rx = re.compile(pattern, re.I)
    for f in accepted_files(cfg):
        try:
            text = f.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        masked = L.mask(text)
        for m in rx.finditer(masked):
            if L.MASK in m.group(0):
                continue
            n = masked.count("\n", 0, m.start()) + 1
            return f, n, text.split("\n")[n - 1].strip()[:100]
    return None


def record_overrides(text, cfg, today=None, source="accepted", lines=None):
    """A rule that fires on your own accepted text was overridden by you: one override per rule
    per text, however often it fires there, so one long file cannot retire a rule on its own.
    lines: count only rules that fire on these lines (the lines you changed). Returns {rule: 1}."""
    rules = L.load_rules(cfg, cfg.get("_store"))
    counts = {}
    for f in L.lint(text, rules=rules, opts=cfg, lines=lines):
        counts[f["rule"]] = 1
    day = _today(today).isoformat()
    for r, n in sorted(counts.items()):
        _append(paths(cfg.get("_store"))["overrides"], {"date": day, "rule": r, "n": n, "source": source})
    return counts


def changed_lines(before, after):
    """1-based line numbers of AFTER that differ from BEFORE."""
    a, b = before.splitlines(), after.splitlines()
    out = set()
    for op, _i1, _i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if op in ("replace", "insert"):
            out.update(range(j1 + 1, j2 + 1))
    return out


def accept(texts, cfg, today=None, lines=None):
    """Save each (name, text) as accepted text and count the overrides in it. lines: only these
    lines count as overrides (learn diff passes the lines you changed)."""
    d = paths(cfg.get("_store"))["accepted"]
    d.mkdir(parents=True, exist_ok=True)
    total = {}
    for name, text in texts:
        k = hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]
        f = d / f"{k}.txt"
        if f.exists():
            continue
        f.write_text(text, encoding="utf-8")
        for r, n in record_overrides(text, cfg, today, lines=lines).items():
            total[r] = total.get(r, 0) + n
    return total


# --------------------------------------------------------------------------- add, promote

def add(cfg, phrase, quote="", say="", rule=False, source="chat", today=None, extra=None):
    """(rc, message). Appends one row; a repeat of the same phrase and words is skipped."""
    phrase, quote, say = (phrase or "").strip(), (quote or "").strip(), (say or "").strip()
    why = phrase_problem(phrase, cfg["learn"]["max_phrase_words"])
    if why:
        return 2, f"add: {why}"
    if "\n" in say:
        return 2, "add: --say is one line"
    p = paths(cfg.get("_store"))["corrections"]
    row = {"date": _today(today).isoformat(), "phrase": phrase, "quote": quote, "say": say, "source": source}
    if rule:
        row["rule"] = True
    row.update(extra or {})
    rows = read_rows(p)
    key = (lambda r: r.get("where") == row.get("where")) if source == EDIT else \
        (lambda r: r.get("quote", "") == quote)
    if any(r.get("phrase", "").casefold() == phrase.casefold() and key(r) and not r.get("expired")
           for r in rows):
        return 0, f"add: already logged: {phrase!r}"
    _append(p, row)
    return 0, f"add: logged {phrase!r} ({row['date']}, {source})"


def _sightings(rows):
    keys = set()
    for i, r in enumerate(rows):
        q = " ".join(str(r.get("quote") or "").split()).casefold()
        keys.add(q or f"row-{i}-{r.get('date', '')}")
    stated_rule = any(r.get("rule") or RULE_STATEMENT.search(str(r.get("quote") or "")) for r in rows)
    return ("error" if len(keys) >= ERROR_SIGHTINGS or stated_rule else "warning"), len(keys)


def _edit_level(rows):
    """The level learn diff edits earn: EDIT_MIN separate kept texts make a warning, one more makes
    it an error, so diff edits alone never block a send at the first rule they make."""
    edits = {r.get("where") or r.get("after") for r in rows if r.get("source") == EDIT}
    if len(edits) > EDIT_MIN:
        return "error"
    return "warning" if len(edits) >= EDIT_MIN else None


def promote(cfg, today=None):
    """Returns {"promoted", "upgraded", "skipped", "waiting"}. Writes learned.json only."""
    P = paths(cfg.get("_store"))
    today = _today(today).isoformat()
    rows = [r for r in read_rows(P["corrections"]) if not r.get("expired")]
    data = load_patterns(P["learned"])
    known = {e["word"].casefold() for e in data["patterns"]}
    held = {r.get("phrase", "").casefold() for r in rows if r.get("hold")}
    promoted, upgraded, skipped, waiting = [], [], [], []
    groups = {}
    for r in rows:
        p = (r.get("phrase") or "").strip()
        if p:
            groups.setdefault(p.casefold(), []).append(r)

    for e in data["patterns"]:
        mine = groups.get(e["word"].casefold(), [])
        dates = [r.get("date", "") for r in mine if r.get("date")]
        if dates:
            e["last_correction"] = max(dates + [e.get("last_correction", "")])
        if e.get("level") != "warning" or not str(e.get("level_source", "")).startswith(ONE_SIGHTING):
            continue
        level, n = _sightings([r for r in mine if r.get("source") != EDIT])
        if _edit_level(mine) == "error":
            level = "error"
        e["sightings"] = max(n, e.get("sightings", 0))
        if level == "error":
            e.update(level="error", upgraded=today)
            e.pop("level_source", None)
            upgraded.append(e)

    defaults = L.builtin_rules()

    def refusal(phrase):
        # Checked before a phrase is told it is waiting, so nothing waits for a promote that
        # will never come.
        why = phrase_problem(phrase, cfg["learn"]["max_phrase_words"])
        caught = "" if why else already_caught(phrase, defaults)
        return why or (f"already caught by {caught}" if caught else "")

    for key, rs in groups.items():
        if key in known:
            continue
        phrase = rs[0]["phrase"].strip()
        if key in held:
            skipped.append((phrase, "held: dropped or retired"))
            continue
        stated = [r for r in rs if r.get("source") != EDIT]
        if stated:
            level, n = _sightings(stated)
            first = stated[0]
            quote = "; ".join(dict.fromkeys(r["quote"] for r in stated if r.get("quote")))
            say = next((r["say"] for r in stated if r.get("say")), "")
        else:
            edits = {r.get("where") or r.get("after") for r in rs}
            if len(edits) < EDIT_MIN and not refusal(phrase):
                waiting.append(phrase)
                continue
            level, n, first = _edit_level(rs), len(edits), rs[-1]
            quote = "; ".join(dict.fromkeys(f"\"{r.get('before', '')}\" became \"{r.get('after', '')}\"" for r in rs))
            say = next((r["say"] for r in rs if r.get("say")), "")
        why = refusal(phrase)
        if why:
            skipped.append((phrase, why))
            continue
        pattern = pattern_for(phrase)
        cases = cases_for(phrase, pattern, quote)
        fails = [check_pattern(pattern)] if check_pattern(pattern) else verify_cases(pattern, cases)
        if fails:
            skipped.append((phrase, "; ".join(fails)))
            continue
        hit = corpus_hit(pattern, cfg)
        if hit:
            f, n_line, line = hit
            skipped.append((phrase, f"fires on your accepted text ({f.name}:{n_line}: {line!r})"))
            continue
        entry = {"word": phrase, "slug": _slug(phrase), "pattern": pattern, "say": say or "the plain word",
                 "level": level, "added": today, "corrected": first.get("date", ""),
                 "last_correction": max(r.get("date", "") for r in rs), "quote": quote,
                 "source": first.get("source", "chat"), "sightings": n, "cases": cases}
        if any(r.get("rule") or RULE_STATEMENT.search(str(r.get("quote") or "")) for r in stated):
            entry["stated"] = True
        if level == "warning":
            entry["level_source"] = ONE_SIGHTING + (": an error once a second correction names it" if stated else
                                                    f": an error once {EDIT_MIN + 1} kept texts cut it")
        data["patterns"].append(entry)
        known.add(key)
        promoted.append(entry)
    save_patterns(P["learned"], data)
    return {"promoted": promoted, "upgraded": upgraded, "skipped": skipped, "waiting": waiting}


def print_promote(s):
    for e in s["promoted"]:
        print(f"promoted ({e['level']}): {e['word']!r} -> {e['say']}")
    for e in s["upgraded"]:
        print(f"warning to error (second correction): {e['word']!r}")
    for p, why in s["skipped"]:
        print(f"not promoted: {p!r}: {why}")
    for p in s["waiting"]:
        print(f"waiting: {p!r} needs {EDIT_MIN} separate edits")
    print(f"promote: {len(s['promoted'])} new, {len(s['upgraded'])} upgraded, "
          f"{len(s['skipped'])} not promoted, {len(s['waiting'])} waiting")


def _hold(cfg, phrase, why):
    p = paths(cfg.get("_store"))["corrections"]
    with store_lock(cfg.get("_store")):
        rows = read_rows(p)
        hit = False
        for r in rows:
            if r.get("phrase", "").casefold() == phrase.casefold() and not r.get("hold"):
                r["hold"] = why
                hit = True
        if hit:
            write_rows(p, rows)
    return hit


def drop(cfg, phrase, why="", today=None):
    P = paths(cfg.get("_store"))
    data = load_patterns(P["learned"])
    before = len(data["patterns"])
    data["patterns"] = [e for e in data["patterns"] if e["word"].casefold() != phrase.casefold()]
    if len(data["patterns"]) != before:
        save_patterns(P["learned"], data)
    held = _hold(cfg, phrase, f"dropped {_today(today).isoformat()}" + (f": {why}" if why else ""))
    if not held and len(data["patterns"]) == before:
        return 0, False
    if not held:
        _append(P["corrections"], {"date": _today(today).isoformat(), "phrase": phrase, "quote": "",
                                   "say": "", "source": "drop", "hold": f"dropped {_today(today).isoformat()}"})
    return before - len(data["patterns"]), True


def restore(cfg, name, today=None):
    """Bring back a retired default rule, or a learned rule retired with its entry kept (learn
    retire keeps it). Its old overrides are reset so it does not retire again at once."""
    P = paths(cfg.get("_store"))
    data = load_patterns(P["learned"])
    if name.startswith("learned:"):
        slug = name[len("learned:"):]
        back = [r for r in data.get("retired", []) if r.get("slug") == slug and isinstance(r.get("entry"), dict)]
        if not back:
            return False
        data["retired"] = [r for r in data["retired"] if r not in back]
        data["patterns"].append(dict(back[-1]["entry"], restored=_today(today).isoformat()))
        with store_lock(cfg.get("_store")):
            rows = read_rows(P["corrections"])
            for r in rows:
                if r.get("phrase", "").casefold() == back[-1]["word"].casefold() and \
                        str(r.get("hold", "")).startswith("retired"):
                    r.pop("hold")
            write_rows(P["corrections"], rows)
    else:
        before = len(data.get("retired_rules", []))
        data["retired_rules"] = [r for r in data.get("retired_rules", []) if r.get("name") != name]
        if len(data["retired_rules"]) == before:
            return False
    data.setdefault("restored", []).append({"name": name, "date": _today(today).isoformat()})
    save_patterns(P["learned"], data)
    reset_overrides(cfg, name, today)
    return True


# --------------------------------------------------------------------------- expire, retire, archive

def _counts(path, since):
    out = {}
    for r in read_rows(path):
        d = _date(r)
        if d is None or d < since or r.get("kept"):
            continue
        out[r.get("rule", "")] = out.get(r.get("rule", ""), 0) + int(r.get("n", 1) or 1)
    return out


def _last_hit(path):
    out = {}
    for r in read_rows(path):
        d = str(r.get("date", ""))[:10]
        rule = r.get("rule", "")
        if d > out.get(rule, ""):
            out[rule] = d
    return out


def is_stated(e):
    """A learned rule you stated ("never ...", "always ...", --rule), not one inferred."""
    return bool(e.get("stated")) or RULE_STATEMENT.search(str(e.get("quote") or "")) is not None


def expire(cfg, today=None):
    """Learned rules with no hit and no new correction in expire_days. Returns the words."""
    P = paths(cfg.get("_store"))
    day = _today(today)
    data = load_patterns(P["learned"])
    last_hit = _last_hit(P["hits"])
    keep, gone = [], []
    for e in data["patterns"]:
        if is_stated(e):
            keep.append(e)      # a stated rule is quiet because it works; it does not expire
            continue
        last = max(x for x in (e.get("added", ""), e.get("upgraded", ""), e.get("last_correction", ""),
                               e.get("restored", ""), last_hit.get("learned:" + e.get("slug", ""), ""))
                   if x is not None)
        try:
            age = (day - dt.date.fromisoformat(last[:10])).days
        except ValueError:
            age = 0
        if age > cfg["learn"]["expire_days"]:
            gone.append(dict(word=e["word"], slug=e.get("slug"), expired=day.isoformat(), last_seen=last[:10]))
        else:
            keep.append(e)
    if gone:
        data["patterns"] = keep
        data.setdefault("expired", []).extend(gone)
        save_patterns(P["learned"], data)
        words = {g["word"].casefold() for g in gone}
        with store_lock(cfg.get("_store")):
            rows = read_rows(P["corrections"])
            for r in rows:
                if r.get("phrase", "").casefold() in words and not r.get("expired"):
                    r["expired"] = day.isoformat()
            write_rows(P["corrections"], rows)
    return [g["word"] for g in gone]


def _override_days(path, since):
    out = {}
    for r in read_rows(path):
        d = _date(r)
        if d is None or d < since or r.get("kept"):
            continue
        out.setdefault(r.get("rule", ""), set()).add(d)
    return out


def retire_candidates(cfg, today=None):
    """[(rule, overrides, hits)] for every rule overridden often enough to retire: in the window
    it fired retire_min_hits times or more, and you overrode it retire_overrides times or more, at
    least retire_rate as often as it fired, on retire_min_days separate days or more. A new user
    with no hits, or one accepted file, never meets the bar."""
    P = paths(cfg.get("_store"))
    lc = cfg["learn"]
    since = _today(today) - dt.timedelta(days=lc["window_days"])
    ov, hits = _counts(P["overrides"], since), _counts(P["hits"], since)
    days = _override_days(P["overrides"], since)
    out = []
    for rule, n in sorted(ov.items()):
        h = hits.get(rule, 0)
        if (n >= lc["retire_overrides"] and n >= lc["retire_rate"] * h
                and h >= lc.get("retire_min_hits", 0) and len(days.get(rule, ())) >= lc.get("retire_min_days", 1)):
            out.append((rule, n, h))
    return out


def major_rules(cfg):
    """The names of the major rules: a default rule whose level is in learn.major_levels, plus
    any rule a rules file or learned.json marks "major": true, minus any marked "major": false."""
    store = cfg.get("_store")
    levels = set(cfg["learn"].get("major_levels", ["error"]))
    out = {r.name for r in L.builtin_rules() if r.level in levels}
    for e in load_patterns(paths(store)["learned"])["patterns"]:
        if e.get("major") is True:
            out.add("learned:" + e.get("slug", ""))
    for name, spec in L.load_specs(L.rule_files(cfg, store)).items():
        if spec.get("major") is True:
            out.add(name)
        elif spec.get("major") is False:
            out.discard(name)
    return out


def load_proposals(store=None):
    """{rule: proposal} for every major rule waiting for your retire or keep."""
    try:
        data = json.loads(paths(store)["proposals"].read_text(encoding="utf-8"))
        return {p["rule"]: p for p in data.get("proposals", []) if isinstance(p, dict) and p.get("rule")}
    except (OSError, ValueError, AttributeError):
        return {}


def save_proposals(store, props):
    """Write the proposals, or remove the file when none is left: the hook checks only that the
    file exists, so an idle install starts no Python."""
    p = paths(store)["proposals"]
    if not props:
        try:
            p.unlink()
        except OSError:
            pass
        return
    _write(p, json.dumps({"about": "Major rules deslop wants to turn off. Answer with deslop.py learn "
                                   "retire --rule NAME or learn keep --rule NAME.",
                          "proposals": [props[k] for k in sorted(props)]}, ensure_ascii=False, indent=2) + "\n")


def _is_live(data, rule):
    if rule.startswith("learned:"):
        return any(e.get("slug") == rule[len("learned:"):] for e in data["patterns"])
    return rule not in {r.get("name") for r in data.get("retired_rules", [])}


def _retire_one(cfg, data, rule, why):
    """Turn one rule off. A learned rule's entry is kept so learn restore can bring it back.
    Returns False when it was not live."""
    P = paths(cfg.get("_store"))
    if not _is_live(data, rule):
        return False
    if rule.startswith("learned:"):
        slug = rule[len("learned:"):]
        entry = next(e for e in data["patterns"] if e.get("slug") == slug)
        data["patterns"] = [e for e in data["patterns"] if e.get("slug") != slug]
        data.setdefault("retired", []).append({"word": entry["word"], "slug": slug, "why": why, "entry": entry})
        save_patterns(P["learned"], data)
        _hold(cfg, entry["word"], why)
    else:
        data.setdefault("retired_rules", []).append({"name": rule, "why": why})
        save_patterns(P["learned"], data)
    return True


def retire(cfg, today=None):
    """Retire every minor rule that meets the bar; propose every major one instead. A proposal
    whose rule no longer meets the bar, or is already off, is dropped. Returns the retired names."""
    P = paths(cfg.get("_store"))
    day = _today(today).isoformat()
    data = load_patterns(P["learned"])
    major = major_rules(cfg)
    old = load_proposals(cfg.get("_store"))
    props, done = {}, []
    for rule, n, h in retire_candidates(cfg, today):
        if rule in major:
            if _is_live(data, rule):
                props[rule] = {"rule": rule, "overrides": n, "hits": h, "window_days": cfg["learn"]["window_days"],
                               "proposed": old.get(rule, {}).get("proposed", day), "updated": day}
            continue
        if _retire_one(cfg, data, rule, f"retired {day}: overridden {n} times, fired {h} times"):
            done.append(rule)
    if props or old:
        save_proposals(cfg.get("_store"), props)
    return done


def retire_now(cfg, rule, today=None):
    """learn retire: your yes. (ok, message)."""
    P = paths(cfg.get("_store"))
    day = _today(today).isoformat()
    data = load_patterns(P["learned"])
    known = rule.startswith("learned:") or rule in {r.name for r in L.load_rules(cfg, cfg.get("_store"),
                                                                                learned=False)} \
        or rule in {r.get("name") for r in data.get("retired_rules", [])}
    if not known:
        return False, f"retire: no rule named {rule}"
    since = _today(today) - dt.timedelta(days=cfg["learn"]["window_days"])
    n = _counts(P["overrides"], since).get(rule, 0)
    h = _counts(P["hits"], since).get(rule, 0)
    ok = _retire_one(cfg, data, rule, f"retired {day} on your word: overridden {n} times, fired {h} times")
    props = load_proposals(cfg.get("_store"))
    if props.pop(rule, None) is not None:
        save_proposals(cfg.get("_store"), props)
    if not ok:
        return False, f"retire: {rule} is not live"
    return True, f"retire: {rule} is off; deslop.py learn restore --rule {rule} brings it back"


def reset_overrides(cfg, rule, today=None):
    """Mark every counted override of a rule as kept, so it no longer counts. Returns the count."""
    p = paths(cfg.get("_store"))["overrides"]
    with store_lock(cfg.get("_store")):
        rows, n = read_rows(p), 0
        for r in rows:
            if r.get("rule") == rule and not r.get("kept"):
                r["kept"] = _today(today).isoformat()
                n += int(r.get("n", 1) or 1)
        if n:
            write_rows(p, rows)
    return n


def keep(cfg, rule, today=None):
    """learn keep: your no. Drops the proposal and resets the overrides. (ok, message)."""
    props = load_proposals(cfg.get("_store"))
    was = props.pop(rule, None)
    if was is not None:
        save_proposals(cfg.get("_store"), props)
    n = reset_overrides(cfg, rule, today)
    if was is None and not n:
        return False, f"keep: {rule} has no proposal and no override to reset"
    return True, (f"keep: {rule} stays on; {n} override(s) reset, so it is proposed again only after "
                  f"{cfg['learn']['retire_overrides']} new ones")


def notice_line(cfg):
    """The one stderr line lint and check print while a major rule waits for you, or None."""
    props = load_proposals(cfg.get("_store"))
    if not props:
        return None
    if len(props) == 1:
        p = next(iter(props.values()))
        r = p["rule"]
        return (f"deslop: wants to turn off major rule {r} (overridden {p['overrides']} times in "
                f"{p['window_days']} days). Run: deslop.py learn retire --rule {r}, or learn keep --rule {r}")
    return (f"deslop: wants to turn off {len(props)} major rules ({', '.join(sorted(props))}). "
            f"Run: deslop.py learn review")


def proposal_lines(cfg):
    """One line per proposal, for the top of learn review and learn maintain."""
    out = []
    for r, p in sorted(load_proposals(cfg.get("_store")).items()):
        out.append(f"proposed {r} (major): overridden {p['overrides']} times, fired {p['hits']} times in "
                   f"{p['window_days']} days, since {p['proposed']}; not retired until you say  "
                   f"[deslop.py learn retire --rule {r} | deslop.py learn keep --rule {r}]")
    return out


def hook_session(payload, cfg):
    """SessionStart: while a major rule waits, tell the user (systemMessage) and Claude
    (additionalContext) once per session."""
    props = load_proposals(cfg.get("_store"))
    if not props:
        return None
    P = paths(cfg.get("_store"))
    sid = str(payload.get("session_id") or "")
    if sid:
        try:
            if P["notice"].read_text(encoding="utf-8").strip() == sid:
                return None
        except OSError:
            pass
        try:
            _write(P["notice"], sid + "\n")
        except OSError:
            pass
    rules = ", ".join(sorted(props))
    cmd = C.cli_command()
    ctx = ("deslop wants to turn off major rule(s) the user keeps overriding: "
           + "; ".join(f"{r} (overridden {p['overrides']} times in {p['window_days']} days)"
                       for r, p in sorted(props.items()))
           + ". It will not do so without the user. Tell the user in your first reply and ask, per rule, "
             f"retire or keep. On their answer run {cmd} learn retire --rule NAME or {cmd} learn "
             "keep --rule NAME. Do not run either without their answer.")
    return {"systemMessage": f"deslop wants to turn off major rule(s): {rules}. "
                             f"Run {cmd} learn review to decide.",
            "hookSpecificOutput": {"hookEventName": "SessionStart", "additionalContext": ctx}}


def archive_path(ledger, year):
    ledger = pathlib.Path(ledger)
    return ledger.with_name(f"{ledger.stem}-archive-{year}{ledger.suffix}")


def archive(cfg, today=None):
    """Move corrections older than LEDGER_DAYS that no live or held rule uses to the yearly
    archive, byte for byte. Returns the number of rows moved."""
    P = paths(cfg.get("_store"))
    ledger = P["corrections"]
    if not ledger.exists():
        return 0
    day = _today(today)
    in_use = {e.get("word", "").casefold() for e in load_patterns(P["learned"])["patterns"]}
    with store_lock(cfg.get("_store")):
        return _archive(ledger, day, in_use)


def _archive(ledger, day, in_use):
    cutoff = day - dt.timedelta(days=LEDGER_DAYS)
    with open(ledger, encoding="utf-8", newline="", errors="surrogateescape") as fh:
        lines = fh.read().splitlines(keepends=True)
    live, old = [], {}
    for line in lines:
        try:
            row = json.loads(line)
            when = dt.date.fromisoformat(str(row.get("date", ""))[:10])
        except (ValueError, AttributeError):
            live.append(line)
            continue
        used = row.get("hold") or str(row.get("phrase", "")).strip().casefold() in in_use
        if when >= cutoff or used:
            live.append(line)
        else:
            old.setdefault(when.year, []).append(line if line.endswith("\n") else line + "\n")
    for year, rows in sorted(old.items()):
        C.mend_tail(archive_path(ledger, year))
        with open(archive_path(ledger, year), "a", encoding="utf-8", newline="", errors="surrogateescape") as fh:
            fh.write("".join(rows))
    if old:
        with open(ledger, "w", encoding="utf-8", newline="", errors="surrogateescape") as fh:
            fh.write("".join(live))
    return sum(len(r) for r in old.values())


def rotate_hits(cfg, today=None):
    P = paths(cfg.get("_store"))
    cutoff = _today(today) - dt.timedelta(days=HITS_DAYS)
    for key in ("hits", "overrides"):
        with store_lock(cfg.get("_store")):
            rows = read_rows(P[key])
            kept = [r for r in rows if (_date(r) or cutoff) >= cutoff]
            if len(kept) != len(rows):
                write_rows(P[key], kept)


def maintain(cfg, today=None, force=False):
    """Expire, retire, archive and rotate, at most once a day unless force. Returns a summary
    dict, or None when it already ran today."""
    P = paths(cfg.get("_store"))
    day = _today(today).isoformat()
    if not force:
        try:
            if P["stamp"].read_text(encoding="utf-8").strip() == day:
                return None
        except OSError:
            pass
    before = set(load_proposals(cfg.get("_store")))
    out = {"expired": expire(cfg, today), "retired": retire(cfg, today), "archived": archive(cfg, today)}
    out["proposed"] = sorted(set(load_proposals(cfg.get("_store"))) - before)
    rotate_hits(cfg, today)
    try:
        _write(P["stamp"], day + "\n")
    except OSError:
        pass
    return out


def print_maintain(s, out=None):
    if not s:
        return
    out = out or sys.stderr     # read at the call, so a redirected stderr gets it
    for w in s["expired"]:
        print(f"learn: expired {w!r}: no hit and no correction in the expiry window", file=out)
    for r in s["retired"]:
        print(f"learn: retired {r}: you overrode it more often than it was worth", file=out)
    for r in s.get("proposed", []):
        print(f"learn: {r} is a major rule you keep overriding; not retired, waiting for you: "
              f"deslop.py learn retire --rule {r}, or learn keep --rule {r}", file=out)
    if s["archived"]:
        print(f"learn: moved {s['archived']} old unused correction(s) to the yearly archive", file=out)


def review(cfg, today=None):
    """One line per learned rule and per rule near retirement."""
    P = paths(cfg.get("_store"))
    lc = cfg["learn"]
    day = _today(today)
    since = day - dt.timedelta(days=lc["window_days"])
    ov, hits, last_hit = _counts(P["overrides"], since), _counts(P["hits"], since), _last_hit(P["hits"])
    data = load_patterns(P["learned"])
    out = []
    for e in data["patterns"]:
        r = "learned:" + e.get("slug", "")
        last = max(e.get("added", ""), e.get("upgraded", ""), e.get("last_correction", ""),
                   e.get("restored", ""), last_hit.get(r, ""))
        # The same test expire() runs: a stated rule never expires, so it gets no countdown.
        if is_stated(e):
            life = "stated, does not expire"
        else:
            try:
                left = lc["expire_days"] - (day - dt.date.fromisoformat(last[:10])).days
            except ValueError:
                left = lc["expire_days"]
            life = f"expires in {max(left, 0)} day(s) with no hit or correction"
        out.append(f"{e['level']:7} {e['word']!r} -> {e.get('say', '')}; {hits.get(r, 0)} hit(s), "
                   f"{ov.get(r, 0)} override(s), {life}  "
                   f"[deslop.py learn drop --phrase {json.dumps(e['word'])}]")
    major = major_rules(cfg)
    for rule, n in sorted(ov.items()):
        if rule.startswith("learned:"):
            continue
        # The same bar retire_candidates() applies; a major rule is proposed to you, never retired.
        verb = "is proposed to you (a major rule never retires on its own)" if rule in major else "retires"
        out.append(f"default {rule}: {n} override(s), {hits.get(rule, 0)} hit(s); {verb} at "
                   f"{lc['retire_overrides']} overrides and {lc['retire_rate']:.0%} of hits, with "
                   f"{lc.get('retire_min_hits', 0)} hits or more, on {lc.get('retire_min_days', 1)} days "
                   f"or more, in {lc['window_days']} days")
    for r in data.get("retired_rules", []):
        out.append(f"retired {r['name']}: {r.get('why', '')}  [deslop.py learn restore --rule {r['name']}]")
    out += waiting_lines(cfg, data, read_rows(P["corrections"]))
    return out


def waiting_lines(cfg, data, rows):
    """One line per phrase learn diff has seen that is not a rule yet, with what promote would
    really do with it: wait for more kept texts, or refuse it (and why). Same checks as promote."""
    live = {e["word"].casefold() for e in data["patterns"]}
    groups = {}
    for r in rows:
        p = (r.get("phrase") or "").strip()
        if p and not r.get("expired"):
            groups.setdefault(p.casefold(), []).append(r)
    defaults, out = None, []
    for key in sorted(groups):
        rs = groups[key]
        if key in live or any(r.get("hold") for r in rs) or any(r.get("source") != EDIT for r in rs):
            continue
        phrase = rs[0]["phrase"].strip()
        why = phrase_problem(phrase, cfg["learn"]["max_phrase_words"])
        if not why:
            defaults = defaults if defaults is not None else L.builtin_rules()
            caught = already_caught(phrase, defaults)
            why = f"already caught by {caught}" if caught else ""
        if why:
            out.append(f"refused {phrase!r}: {why}; never promoted")
            continue
        n = len({r.get("where") or r.get("after") for r in rs})
        if n < EDIT_MIN:
            out.append(f"waiting {phrase!r}: {n} kept text(s) cut it; {EDIT_MIN} make it a warning")
    return out


# --------------------------------------------------------------------------- diff

_WORD_RX = re.compile(r"[A-Za-z0-9@#][A-Za-z0-9'@#._/-]*[A-Za-z0-9]|[A-Za-z0-9]")
_SENT_START = re.compile(r"(^|[.!?:;\n]\s*|^\s*[-*>]\s*|\n\s*[-*>#]+\s*)$")
_SPLIT_TAILS = {"t", "s", "re", "ve", "ll", "d", "m"}


def normalise(text):
    text = text.translate({0x2018: "'", 0x2019: "'", 0x201C: '"', 0x201D: '"'})
    text = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", text)
    text = re.sub(r"https?://\S+", " ", text)
    return re.sub(r"[*_`~]+", "", text)


def word_list(text):
    t = normalise(text)
    return [(m.group(0).rstrip("."), bool(_SENT_START.search(t[:m.start()]))) for m in _WORD_RX.finditer(t)]


def _is_content(tok):
    word, start = tok
    return (any(c.isdigit() for c in word)
            or (word[:1].isupper() and not start)
            or (len(word) > 1 and word.isupper())
            or word[:1] in "@#" or "/" in word or "." in word)


def _anchored(run, n, at_edge):
    """The unchanged words beside an edit hold it in place: n of them, the edge of the text, or
    two or more with a content word among them ("the beta" between two edits)."""
    return len(run) >= n or at_edge or (len(run) >= 2 and any(w not in STOPWORDS for w in run))


def lines_up(al, bl, i1, i2, j1, j2, n=CONTEXT_WORDS):
    """The edit sits between unchanged words on both sides, so it is a cut or a swap, not part of
    a rewrite. A second short edit a few words away does not undo that."""
    left = 0
    while left < n and i1 - left > 0 and j1 - left > 0 and al[i1 - left - 1] == bl[j1 - left - 1]:
        left += 1
    right = 0
    while right < n and i2 + right < len(al) and j2 + right < len(bl) and al[i2 + right] == bl[j2 + right]:
        right += 1
    return (_anchored(al[i1 - left:i1], n, i1 - left == 0 or j1 - left == 0)
            and _anchored(al[i2:i2 + right], n, i2 + right == len(al) or j2 + right == len(bl)))


def copy_artifact(cut, put):
    pw = [w.lower() for w, _ in put]
    cw = {w.lower() for w, _ in cut}
    if any(w in _SPLIT_TAILS for w in pw) or any(x == y for x, y in zip(pw, pw[1:])):
        return True
    for w in pw:
        if w in STOPWORDS or w in cw:
            continue
        for k in range(1, len(w)):
            if (w[:k] in STOPWORDS and w[k:] in cw) or (w[:k] in cw and w[k:] in STOPWORDS):
                return True
    return False


def voice_edits(before, after, max_words=4):
    """([{"phrase", "say", "before", "after"}], [(phrase, why skipped)]) between two texts."""
    a, b = word_list(before), word_list(after)
    al, bl = [w.lower() for w, _ in a], [w.lower() for w, _ in b]
    kept = set(bl)
    edits, skipped = [], []
    sm = difflib.SequenceMatcher(None, al, bl, autojunk=False)
    for op, i1, i2, j1, j2 in sm.get_opcodes():
        if op in ("equal", "insert"):
            continue
        cut, put = a[i1:i2], b[j1:j2]
        phrase, say = " ".join(w for w, _ in cut), " ".join(w for w, _ in put)
        cut_words = {w.lower() for w, _ in cut} - STOPWORDS
        put_words = {w.lower() for w, _ in put} - STOPWORDS
        ctx = lambda toks, x1, x2: " ".join(w for w, _ in toks[max(0, x1 - CONTEXT_WORDS):x2 + CONTEXT_WORDS])  # noqa: E731
        if i2 - i1 > max_words:
            skipped.append((phrase, f"a cut of more than {max_words} words is content"))
        elif j2 - j1 > max_words + 2:
            skipped.append((phrase, "the new text is long: content"))
        elif any(_is_content(t) for t in cut + put):
            skipped.append((phrase, "touches a number, name or id: content"))
        elif all(w.lower() in STOPWORDS for w, _ in cut):
            skipped.append((phrase, "only stopwords"))
        elif phrase.lower() == say.lower():
            skipped.append((phrase, "case only"))
        elif all(w.lower() in kept for w, _ in cut):
            skipped.append((phrase, "the words are still in the kept text: moved, not cut"))
        elif not lines_up(al, bl, i1, i2, j1, j2):
            skipped.append((phrase, f"the words around it changed too ({ctx(a, i1, i2)!r} became "
                                    f"{ctx(b, j1, j2)!r}): a rewrite, not a cut"))
        elif len(cut) >= 3 and len(put) >= 3 and not (cut_words & put_words):
            skipped.append((phrase, "a swap of whole phrases with no word in common: a rewrite"))
        elif copy_artifact(cut, put):
            skipped.append((phrase, "a mangled copy of the words, not an edit"))
        else:
            edits.append({"phrase": phrase, "say": say, "before": ctx(a, i1, i2), "after": ctx(b, j1, j2)})
    return edits, skipped


# --------------------------------------------------------------------------- cli

def main(argv=None):
    ap = argparse.ArgumentParser(prog="deslop.py learn", description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)

    def common(p):
        p.add_argument("--store", default=None, help="the store folder (default $DESLOP_HOME or ~/.deslop)")
        p.add_argument("--today", default=None, help="YYYY-MM-DD, for tests")
        return p

    p = common(sub.add_parser("add", help="log one wording correction"))
    p.add_argument("--phrase", required=True)
    p.add_argument("--quote", default="")
    p.add_argument("--say", default="")
    p.add_argument("--rule", action="store_true", help="a standing rule: an error from the first sighting")
    p.add_argument("--no-promote", action="store_true")
    p = common(sub.add_parser("diff", help="find voice edits between a draft and the kept text"))
    p.add_argument("before")
    p.add_argument("after")
    p.add_argument("--add", action="store_true", help="log every voice edit and accept the kept text")
    p = common(sub.add_parser("accept", help="save your own writing as accepted text"))
    p.add_argument("files", nargs="+")
    p = common(sub.add_parser("override", help="record that you kept text a rule flagged"))
    p.add_argument("--rule", required=True)
    p.add_argument("--n", type=int, default=1)
    common(sub.add_parser("promote", help="turn corrections into patterns"))
    common(sub.add_parser("maintain", help="expire, retire and archive now"))
    common(sub.add_parser("review", help="one line per learned rule"))
    p = common(sub.add_parser("list", help="show learned patterns"))
    p.add_argument("--json", action="store_true")
    p = common(sub.add_parser("drop", help="remove a learned pattern and never promote it again"))
    p.add_argument("--phrase", required=True)
    p.add_argument("--why", default="")
    p = common(sub.add_parser("restore", help="bring back a retired rule"))
    p.add_argument("--rule", required=True)
    p = common(sub.add_parser("retire", help="turn a rule off now: your yes to a proposal"))
    p.add_argument("--rule", required=True)
    p = common(sub.add_parser("keep", help="keep a proposed rule and reset its overrides"))
    p.add_argument("--rule", required=True)

    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv:
        print("deslop.py learn needs a command:", file=sys.stderr)
        for name, sp in sub.choices.items():
            print(f"  {name:9} {next((c.help for c in sub._choices_actions if c.dest == name), '')}",
                  file=sys.stderr)
        print("Run deslop.py learn COMMAND --help for its options.", file=sys.stderr)
        return 2
    a = ap.parse_args(argv)
    if a.today:
        try:
            _today(a.today)
        except ValueError:
            print(f"learn: --today {a.today!r} is not YYYY-MM-DD", file=sys.stderr)
            return 2
    cfg = C.load(a.store)
    try:
        print_maintain(maintain(cfg, a.today, force=a.cmd == "maintain"))
    except Exception as e:  # noqa: BLE001  upkeep never stops a learn command
        print(f"learn: maintenance skipped: {e}", file=sys.stderr)
    P = paths(cfg["_store"])

    if a.cmd == "add":
        rc, msg = add(cfg, a.phrase, a.quote, a.say, a.rule, today=a.today)
        print(msg, file=sys.stderr if rc else sys.stdout)
        if rc == 0 and not a.no_promote:
            print_promote(promote(cfg, a.today))
        return rc
    if a.cmd == "diff":
        try:
            before = pathlib.Path(a.before).read_text(encoding="utf-8")
            after = pathlib.Path(a.after).read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as e:
            print(f"learn diff: {e}", file=sys.stderr)
            return 2
        edits, skipped = voice_edits(before, after, cfg["learn"]["max_phrase_words"])
        for e in edits:
            print(f"edit: {e['phrase']!r} -> {e['say'] or '(cut)'!r}   ({e['before']!r} / {e['after']!r})")
        for ph, why in skipped:
            print(f"skip: {ph!r}: {why}")
        print(f"diff: {len(edits)} voice edit(s), {len(skipped)} skipped")
        if a.add:
            ov = accept([(a.after, after)], cfg, a.today, lines=changed_lines(before, after))
            if ov:
                print("overrides in your kept text: " + ", ".join(f"{r} x{n}" for r, n in sorted(ov.items())))
            where = hashlib.sha256(after.encode("utf-8")).hexdigest()[:12]
            for e in edits:
                _rc, msg = add(cfg, e["phrase"], f"\"{e['before']}\" became \"{e['after']}\"", e["say"],
                               source=EDIT, today=a.today,
                               extra={"before": e["before"], "after": e["after"], "where": where})
                print(msg)
            print_promote(promote(cfg, a.today))
        return 0
    if a.cmd == "accept":
        texts = []
        for f in a.files:
            try:
                texts.append((f, pathlib.Path(f).read_text(encoding="utf-8")))
            except (OSError, UnicodeDecodeError) as e:
                print(f"learn accept: {e}", file=sys.stderr)
                return 2
        ov = accept(texts, cfg, a.today)
        print(f"accept: {len(texts)} file(s) saved as accepted text; "
              + (", ".join(f"{r} overridden x{n}" for r, n in sorted(ov.items())) or "no rule fired"))
        return 0
    if a.cmd == "override":
        _append(P["overrides"], {"date": _today(a.today).isoformat(), "rule": a.rule, "n": max(a.n, 1),
                                 "source": "stated"})
        print(f"override: {a.rule} x{a.n} recorded")
        return 0
    if a.cmd == "promote":
        print_promote(promote(cfg, a.today))
        return 0
    if a.cmd == "maintain":
        for line in proposal_lines(cfg):
            print(line)
        print("maintain: done")
        return 0
    if a.cmd == "review":
        rows = proposal_lines(cfg) + review(cfg, a.today)
        print("\n".join(rows) if rows else "review: nothing learned yet")
        return 0
    if a.cmd in ("retire", "keep"):
        ok, msg = (retire_now if a.cmd == "retire" else keep)(cfg, a.rule, a.today)
        print(msg, file=sys.stdout if ok else sys.stderr)
        return 0 if ok else 1
    if a.cmd == "list":
        data = load_patterns(P["learned"])
        if a.json:
            print(json.dumps(data["patterns"], indent=1, ensure_ascii=False))
            return 0
        for e in data["patterns"]:
            print(f"{e['level']:8} {e['word']!r} -> {e['say']}   (added {e['added']}, "
                  f"{e.get('sightings', 1)} sighting(s))")
        print(f"learned: {len(data['patterns'])} pattern(s) in {P['learned']}")
        return 0
    if a.cmd == "drop":
        n, held = drop(cfg, a.phrase, a.why, a.today)
        print(f"drop: removed {n} pattern(s); {'held' if held else 'nothing logged for'} {a.phrase!r}")
        return 0 if (n or held) else 1
    if a.cmd == "restore":
        ok = restore(cfg, a.rule, a.today)
        print(f"restore: {a.rule} {'is back' if ok else 'was not retired'}")
        return 0 if ok else 1
    return 2
