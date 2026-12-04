"""Receipts and the send gate.

check     runs every check on a text (score and pass mark, names, placeholders, and with a
          before text or sources the two fact checks). When all pass it writes a receipt: a
          JSON file under <store>/receipts/ named for the sha256 of the normalised text.
          The receipt proves every fact is still there and nothing new was invented; moved
          values are flagged for a human, best effort, with the known gaps listed. A flag
          (CHECK THESE BY HAND) never blocks the receipt.
receipt   any edit changes the hash, so an edited text has no receipt until it is checked again.

The hooks (Claude Code hook JSON on stdin):
  post    after Write, Edit or MultiEdit. Lints the changed lines when lint_hook is on, and
          when the gate is on remembers files under gate_paths for the stop gate.
  pre     before a send. A tool matching send_tools, or a clipboard copy in Bash or PowerShell,
          is denied when its text holds a placeholder, or when a text of min_words or more has
          no receipt. Text matches a receipt when it is the same text after normalising
          (markdown marks, list markers, curly quotes and spacing folded), or when its lines,
          every one of them, are an unbroken run of lines of one receipted text, in order.
          A clipboard copy's text is what reaches the clipboard: a prose file (extensions) it
          reads, a heredoc or here-string, a quoted or echoed string, or a variable set to one
          of these earlier in the command. A copy that passes prose through another command
          first (sed, awk, head, Select-Object, -replace) is denied: copy the checked file.
  stop    when Claude ends its turn. Blocks while a prose file (extensions) it wrote under
          gate_paths this session has no receipt. It blocks stop_blocks times in a row at most,
          then lets the turn end with a warning and stops tracking those files until they are
          written again, so a gate can never trap a session or charge every later turn.

A receipt holds hashes, no plain text: the hash of the whole normalised text and one per line,
each keyed with a random salt made once per store (<store>/salt), so a short line cannot be
guessed back from its hash. A receipt from an older version that held the text is rewritten as
hashes the first time it is read; an older receipt of unsalted hashes is not read, so that text
needs check again. Receipts older than receipt_days are removed when a new one is written.

The gate is a guard against mistakes, not a security boundary: a command that builds the text
some other way (a script's output piped to the clipboard) is not seen.

The gate is off unless the "gate" option is on. DESLOP_GATE_OFF=1 turns it off for a session.
"""
from __future__ import annotations

import datetime as dt
import fnmatch
import hashlib
import hmac
import json
import os
import pathlib
import re
import sys

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import deslop_config as C  # noqa: E402

PLACEHOLDER_RE = re.compile(r"\[NEEDS? SPECIFIC[^\]\n]{0,200}\]?", re.I)
TOKEN = re.compile(r"""[^\s"'`|<>;(),]+""")
# Files a command writes: "> f", ">> f", "tee f", "Out-File f", "Set-Content f".
WRITES = re.compile(r"""(?i)(?:>>?\s*|\btee\s+(?:-a\s+)?|\b(?:out-file|set-content|add-content)\s+(?:-(?:file)?path\s+)?)([^\s"'`|<>;&]+)""")
# "cp a f", "mv a f", "Copy-Item a f": the last argument is written.
COPY_CMD = re.compile(r"(?i)^\s*(?:cp|mv|copy|move|copy-item|move-item|install)\s(.*)$")
CODE_EXT = {".py", ".js", ".ts", ".sh", ".ps1", ".bat", ".cmd", ".exe", ".json", ".yaml", ".yml", ".toml"}
FIELD_WORDS = 2         # with a send split over fields, each field of this many words needs a receipt
RECEIPTS_SCANNED = 500
HOOK_LIST_MAX = 12


# --------------------------------------------------------------------------- normalising

# "~" is not folded: "Do ~~not~~ deploy" and "Do not deploy" are two texts.
_STRIP = re.compile(r"[*_`>#|]+")


def norm_line(s):
    s = re.sub(r"^\s*(?:[-*+\u2022]|\d+[.)])\s+", "", s)
    s = _STRIP.sub(" ", s)
    s = s.replace("\u2019", "'").replace("\u2018", "'").replace("\u201c", '"').replace("\u201d", '"')
    return re.sub(r"\s+", " ", s).strip().lower()


def norm_lines(text):
    return [n for n in (norm_line(x) for x in text.replace("\r\n", "\n").split("\n")) if n]


RECEIPT_VERSION = 2
_SALTS = {}


def salt(store=None):
    """The store's random salt, made on first use. Every receipt hash is keyed with it."""
    p = C.store_dir(store) / "salt"
    key = str(p)
    if key not in _SALTS:
        try:
            v = p.read_text(encoding="ascii").strip()
        except (OSError, UnicodeDecodeError):
            v = ""
        if not re.fullmatch(r"[0-9a-f]{32,}", v):
            v = os.urandom(16).hex()
            try:
                p.parent.mkdir(parents=True, exist_ok=True)
                with open(p, "x", encoding="ascii") as fh:
                    fh.write(v + "\n")
            except FileExistsError:
                v = p.read_text(encoding="ascii").strip() or v     # another process made it first
            except OSError:
                pass
        _SALTS[key] = v
    return _SALTS[key]


def _mac(s, store):
    return hmac.new(salt(store).encode("ascii"), s.encode("utf-8"), hashlib.sha256).hexdigest()


def text_key(text, store=None):
    return _mac("\n".join(norm_lines(text)), store)


def line_key(line, store=None):
    return _mac(line, store)[:20]


def line_keys(text, store=None):
    return [line_key(n, store) for n in norm_lines(text)]


def norm_path(p):
    """Forward slashes; Git Bash /c/x read as C:/x on Windows. For matching, not for opening."""
    p = str(p).replace("\\", "/")
    m = re.match(r"^/([A-Za-z])(/.*)?$", p)
    if os.name == "nt" and m:
        p = f"{m.group(1).upper()}:{m.group(2) or '/'}"
    return p


def resolve(p, cwd=""):
    q = pathlib.Path(norm_path(os.path.expanduser(p)))
    if not q.is_absolute() and cwd:
        q = pathlib.Path(norm_path(cwd)) / q
    try:
        return q.resolve()
    except OSError:
        return q


# --------------------------------------------------------------------------- receipts

def receipt_dir(store=None):
    return C.store_dir(store) / "receipts"


def write_receipt(text, store=None, keep_days=None, **fields):
    """A receipt: the text's hash, one hash per normalised line, and which checks ran. No text."""
    d = receipt_dir(store)
    d.mkdir(parents=True, exist_ok=True)
    k = text_key(text, store)
    row = {"v": RECEIPT_VERSION, "sha256": k,
           "created": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
           **{a: b for a, b in fields.items() if b not in (None, "")}, "lines": line_keys(text, store)}
    p = d / f"{k}.json"
    p.write_text(json.dumps(row, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    _index_put(store, k, row, p)
    if keep_days and _prune_due(store):
        prune_receipts(store, keep_days)
    return p


PRUNE_STAMP = ".pruned"


def _prune_due(store=None):
    """True at most once a day: a write prunes old receipts then, not on every write, which
    globbed the whole folder each time. The stamp file holds no data, only its time."""
    stamp = receipt_dir(store) / PRUNE_STAMP
    try:
        if dt.datetime.now().timestamp() - stamp.stat().st_mtime < 86400:
            return False
    except OSError:
        pass
    try:
        stamp.touch()
    except OSError:
        pass
    return True


def prune_receipts(store=None, keep_days=30):
    """Remove receipts older than keep_days. Returns how many went."""
    cutoff = dt.datetime.now().timestamp() - float(keep_days) * 86400
    gone = []
    for f in receipt_dir(store).glob("*.json"):
        try:
            if f.stat().st_mtime < cutoff:
                f.unlink()
                gone.append(f.stem)
        except OSError:
            continue
    if gone:
        idx = _index_load(store)
        if idx is not None:
            for k in gone:
                _index_drop(idx, k)
            _index_save(store, idx)
    return len(gone)


# --------------------------------------------------------------------------- receipt index
# <store>/receipts/index: which receipts hold each line hash, with each receipt's checks and age,
# kept in step on every write, prune and migration. A text that is a run of a checked text's lines
# then needs only the receipts holding its first line read, not up to RECEIPTS_SCANNED of them.
# It holds hashes only, as the receipts do. When it is missing, unreadable or names other files
# than the folder holds (another version wrote a receipt, or one was copied in by hand), has_receipt
# scans the folder as before and writes the index again.
INDEX_NAME = "index"


def _index_path(store=None):
    return receipt_dir(store) / INDEX_NAME


def _index_load(store=None):
    try:
        idx = json.loads(_index_path(store).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(idx, dict) or idx.get("v") != RECEIPT_VERSION or not isinstance(idx.get("r"), dict) \
            or not isinstance(idx.get("l"), dict):
        return None
    return idx


def _index_save(store, idx):
    p = _index_path(store)
    tmp = p.with_name(f"{INDEX_NAME}.{os.getpid()}.tmp")
    try:
        tmp.write_text(json.dumps(idx, separators=(",", ":")), encoding="utf-8")
        os.replace(tmp, p)
    except OSError:
        try:
            tmp.unlink()
        except OSError:
            pass


def _index_drop(idx, k):
    old = idx["r"].pop(k, None)
    for lk in (old or {}).get("lines") or ():
        ks = idx["l"].get(lk)
        if ks and k in ks:
            ks.remove(k)
            if not ks:
                del idx["l"][lk]


def _index_add(idx, k, row, mtime):
    _index_drop(idx, k)
    lines = row.get("lines") if isinstance(row, dict) and isinstance(row.get("lines"), list) else []
    ok = isinstance(row, dict) and row.get("v") == RECEIPT_VERSION
    idx["r"][k] = {"t": mtime, "ok": ok, "checks": (row.get("checks") if ok else None), "lines": sorted(set(lines))}
    for lk in set(lines):
        idx["l"].setdefault(lk, []).append(k)


def _index_build(store=None):
    """The index of every receipt in the folder, or None while one still holds its text (the
    scan moves it to hashes first)."""
    idx = {"v": RECEIPT_VERSION, "r": {}, "l": {}}
    d = receipt_dir(store)
    if not d.is_dir():
        return idx
    for f in d.glob("*.json"):
        try:
            row = json.loads(f.read_text(encoding="utf-8"))
            mtime = f.stat().st_mtime
        except (OSError, ValueError):
            row, mtime = None, 0.0
        if isinstance(row, dict) and isinstance(row.get("text"), str):
            return None
        _index_add(idx, f.stem, row, mtime)
    return idx


# The index this process last wrote, by path, with the file's size and time then: a run of writes
# adds to it in memory instead of reading the whole index back each time. Any other change to the
# file (another process) shows in its size or time, and it is read again.
_INDEX_WRITTEN = {}


def _index_stat(path):
    try:
        s = path.stat()
        return s.st_mtime_ns, s.st_size
    except OSError:
        return None


def _index_put(store, k, row, p):
    path = _index_path(store)
    memo = _INDEX_WRITTEN.pop(str(path), None)
    idx = memo[1] if memo and memo[0] == _index_stat(path) else _index_load(store)
    if idx is None:
        idx = _index_build(store)
        if idx is None:
            return
    try:
        mtime = p.stat().st_mtime
    except OSError:
        mtime = 0.0
    _index_add(idx, k, row, mtime)
    _index_save(store, idx)
    st = _index_stat(path)
    if st is not None:
        _INDEX_WRITTEN[str(path)] = (st, idx)


def _listed(store=None):
    try:
        return {n[:-5] for n in os.listdir(receipt_dir(store)) if n.endswith(".json")}
    except OSError:
        return set()


def _receipts(store=None):
    d = receipt_dir(store)
    if not d.is_dir():
        return []
    files = sorted(d.glob("*.json"), key=lambda f: f.stat().st_mtime, reverse=True)
    return files[:RECEIPTS_SCANNED]


def _migrate(f, row, store):
    """A receipt that still holds its text, from before receipts held hashes: write it again as
    salted hashes under its new name, with its age kept, and remove the copy that held the text.
    Returns the new row."""
    text = row.pop("text")
    new = {k: v for k, v in row.items() if k not in ("sha256", "lines", "v")}
    new = {"v": RECEIPT_VERSION, "sha256": text_key(text, store), **new, "lines": line_keys(text, store)}
    f = pathlib.Path(f)
    dst = f.with_name(f"{new['sha256']}.json")
    try:
        mtime = f.stat().st_mtime
        dst.write_text(json.dumps(new, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        os.utime(dst, (mtime, mtime))
        if dst != f:
            f.unlink()
        idx = _index_load(store)
        if idx is not None:
            _index_drop(idx, f.stem)
            _index_add(idx, dst.stem, new, mtime)
            _index_save(store, idx)
    except OSError:
        pass
    return new


def _read_receipt(f, store=None):
    try:
        row = json.loads(pathlib.Path(f).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(row, dict):
        return None
    if isinstance(row.get("text"), str):
        return _migrate(f, row, store)
    if row.get("v") != RECEIPT_VERSION:
        return None     # unsalted hashes from an older version: check the text again
    return row


def _run_of(mine, theirs):
    """mine is an unbroken run of theirs, in order."""
    n = len(mine)
    return any(theirs[i:i + n] == mine for i in range(len(theirs) - n + 1))


def has_receipt(text, store=None, need=()):
    """True when this text was checked and passed, or when its lines are an unbroken run of the
    lines of one checked text, in order: a section of a checked draft passes; a line added to it,
    a line taken out of its middle or a reordering does not. need: checks the receipt must have
    run ("facts")."""
    def enough(row):
        return row is not None and set(need) <= set(row.get("checks") or ["lint"])
    exact = receipt_dir(store) / f"{text_key(text, store)}.json"
    if exact.is_file() and enough(_read_receipt(exact, store)):
        return True
    mine = line_keys(text, store)
    if not mine:
        return False
    idx = _index_load(store)
    if idx is not None and set(idx["r"]) == _listed(store):
        # The same receipts the scan reads (the newest RECEIPTS_SCANNED), but only those that
        # hold this text's first line, newest first.
        newest = sorted(idx["r"], key=lambda k: idx["r"][k].get("t") or 0, reverse=True)[:RECEIPTS_SCANNED]
        holds = set(idx["l"].get(mine[0]) or ())
        cands = [k for k in newest if k in holds]
        d = receipt_dir(store)
        for k in cands:
            row = _read_receipt(d / f"{k}.json", store)
            if enough(row) and isinstance(row.get("lines"), list) and _run_of(mine, row["lines"]):
                return True
        return False
    found = False
    for f in _receipts(store):
        row = _read_receipt(f, store)
        if enough(row) and isinstance(row.get("lines"), list) and _run_of(mine, row["lines"]):
            found = True
            break
    if receipt_dir(store).is_dir():
        built = _index_build(store)
        if built is not None:
            _index_save(store, built)
    return found


def need_checks(cfg):
    return ("facts",) if cfg.get("require_facts") else ()


def placeholders(text):
    out = []
    for m in PLACEHOLDER_RE.finditer(text):
        if m.group(0) not in out:
            out.append(m.group(0))
    return out


# --------------------------------------------------------------------------- check

def run_check(text, cfg, label="<text>", before=None, sources=(), floor=None, allow_drop=(), grew="",
              pass_mark=None, store=None, write=True, today=None):
    """Every check on one text. Returns (passed, report lines, receipt path or None)."""
    import deslop_facts as F  # noqa: PLC0415
    import deslop_lint as L  # noqa: PLC0415
    store = store or cfg.get("_store")
    pass_mark = cfg["pass_mark"] if pass_mark is None else pass_mark
    out, ok = [], True
    ph = placeholders(text)
    if ph:
        ok = False
        out.append("PLACEHOLDER: a gap is still open: " + "; ".join(ph[:5]))
    errors = []
    rules = L.load_rules(cfg, store, errors=errors)
    out += [f"rules: {e}" for e in errors]
    findings = L.lint(text, L.detect_format(label), rules, cfg)
    L.record_hits(findings, store, today)
    n = L.words(L.mask(text))
    s, passed, why = L.verdict(findings, n, pass_mark)
    for f in findings[:30]:
        sug = f"; try: {f['suggestion']}" if f["suggestion"] else ""
        out.append(f"{label}:{f['line']}:{f['col']}: {f['level']} {f['rule']}: {f['message']}{sug}")
    if len(findings) > 30:
        out.append(f"... {len(findings) - 30} more")
    out.append(f"score {s}/100 ({len(findings)} finding(s), {n} words): {'pass' if passed else 'FAIL'}, {why}")
    ok = ok and passed
    known = F.known_names(cfg.get("known_names", []))
    facts_ran = before is not None or bool(sources)
    if not facts_ran:
        out.append("facts: NOT RUN: no --before and no --source, so nothing checked that a fact "
                   "survived or that none was invented.")
        if cfg.get("require_facts"):
            ok = False
            out.append("facts: require_facts is on: pass --before <draft> and/or --source <file>.")
    if before is not None:
        fl = cfg["floor"] if floor is None else floor
        vok, _rc, lines = F.verify(before, text, fl, tuple(allow_drop), grew, known)
        out += ["verify: " + x for x in lines]
        ok = ok and vok
    if before is not None or sources:
        texts = ([before] if before is not None else []) + list(sources)
        srcs = F.Sources(texts)
        moved = []
        new = F.added(text, srcs, known, tuple(allow_drop), moved)
        # A moved value is a warning for a human: it never blocks the receipt.
        out += ["facts: " + x for x in F.added_report(new, label, len(texts), srcs, moved)]
        ok = ok and not new
    rp = None
    if ok and write:
        checks = ["lint"] + (["verify"] if before is not None else []) + \
                 (["facts"] if (before is not None or sources) else [])
        rp = write_receipt(text, store, keep_days=cfg.get("receipt_days"), path=label, score=s,
                           pass_mark=pass_mark, checks=checks, grew=grew, allow_drop="; ".join(allow_drop))
        scope = "" if facts_ran else " (lint only: no fact check ran)"
        out.append(f"RECEIPT written for this exact text{scope} ({rp.stem[:12]}). Any edit voids it.")
    elif not ok:
        out.append("NO RECEIPT: fix what is listed above, then run check again.")
    return ok, out, rp


# --------------------------------------------------------------------------- hook helpers

def _strings(obj):
    if isinstance(obj, str):
        yield obj
    elif isinstance(obj, dict):
        for v in obj.values():
            yield from _strings(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from _strings(v)


def _deny(reason):
    return {"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                   "permissionDecisionReason": reason}}


def _matches(path, globs):
    p = norm_path(str(path))
    return any(fnmatch.fnmatch(p, g) or fnmatch.fnmatch(p.lower(), g.lower()) for g in globs)


def _session_file(store, session_id):
    sid = re.sub(r"[^A-Za-z0-9_-]", "", str(session_id or "default"))[:80] or "default"
    return C.store_dir(store) / "sessions" / f"{sid}.json"


def _session(store, session_id):
    try:
        return json.loads(_session_file(store, session_id).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"paths": [], "blocks": 0}


def _save_session(store, session_id, data):
    p = _session_file(store, session_id)
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(data), encoding="utf-8")
    except OSError:
        pass


def _read_text(p):
    with open(p, encoding="utf-8", newline="") as fh:
        return fh.read().replace("\r\n", "\n")


def gate_how():
    """How to get a receipt, with the full path to deslop.py: the person reading a deny may have
    no clone and no skill to find the script."""
    return (f"Run `{C.cli_command()} check <file>` on the exact text (add `--before <draft>` after a "
            "rewrite, and `--source <file>` for each file the facts come from), fix what it lists until "
            "it writes a receipt, then send that text unchanged.")


# --------------------------------------------------------------------------- hooks

def changed_lines(text, tool, tool_input):
    """Lines this write changed: the lines each new_string landed on; a Write is every line."""
    news = []
    if tool == "Edit":
        news = [tool_input.get("new_string") or ""]
    elif tool == "MultiEdit":
        news = [e.get("new_string") or "" for e in tool_input.get("edits") or []]
    if not news:
        return None
    out = set()
    for s in news:
        if not s.strip():
            continue
        i = text.find(s)
        if i < 0:
            return None
        first = text.count("\n", 0, i) + 1
        out.update(range(first, first + s.count("\n") + 1))
    return out


def hook_post(payload, cfg):
    """Returns the hook JSON to print, or None."""
    import deslop_lint as L  # noqa: PLC0415
    tool = payload.get("tool_name", "")
    ti = payload.get("tool_input") or {}
    fp = ti.get("file_path") or ti.get("path") or ""
    if tool not in ("Write", "Edit", "MultiEdit") or not fp:
        return None
    path = resolve(fp, str(payload.get("cwd") or ""))
    store = cfg.get("_store")
    notes = []
    exts = {e.lower() if e.startswith(".") else "." + e.lower() for e in cfg["extensions"]}
    # Only prose files are gated: a data or code file under gate_paths never gets a receipt.
    gated = (cfg["gate"] and not os.environ.get("DESLOP_GATE_OFF") and path.suffix.lower() in exts
             and _matches(path, cfg["gate_paths"]))
    if gated:
        s = _session(store, payload.get("session_id"))
        if str(path) not in s["paths"]:
            s["paths"].append(str(path))
        _save_session(store, payload.get("session_id"), s)
    try:
        text = _read_text(path)
    except (OSError, UnicodeDecodeError):
        return None
    if cfg["lint_hook"] and path.suffix.lower() in exts:
        lines = changed_lines(text, tool, ti)
        rules = L.load_rules(cfg, store)
        findings = L.lint(text, L.detect_format(path), rules, cfg, (), lines)
        L.record_hits(findings, store)
        if findings:
            rows = []
            for f in findings[:HOOK_LIST_MAX]:
                sug = f"; try: {f['suggestion']}" if f["suggestion"] else ""
                tag = " (fixable)" if f["fixable"] else ""
                rows.append(f"{path.name}:{f['line']}:{f['col']}: {f['level']} {f['rule']}: {f['message']}{sug}{tag}")
            more = len(findings) - HOOK_LIST_MAX
            notes.append(f"deslop: {len(findings)} finding(s) on the lines this write changed in {path}.\n"
                         + "\n".join(rows) + (f"\n... {more} more" if more > 0 else "")
                         + "\nFix them this turn, keeping every fact, number and name. Fixable ones: "
                           f"`{C.cli_command()} fix <file>`. If one is a false positive, leave it and say why.")
    if gated and not has_receipt(text, store, need_checks(cfg)):
        notes.append(f"deslop gate: {path} is gated and has no receipt for its current text. "
                     "Before you end the turn or send it: " + gate_how())
    if not notes:
        return None
    return {"hookSpecificOutput": {"hookEventName": "PostToolUse", "additionalContext": "\n\n".join(notes)}}


def hook_pre(payload, cfg):
    if not cfg["gate"] or os.environ.get("DESLOP_GATE_OFF"):
        return None
    tool = str(payload.get("tool_name") or "")
    ti = payload.get("tool_input") or {}
    cwd = str(payload.get("cwd") or "")
    store = cfg.get("_store")
    need = need_checks(cfg)
    if tool in ("Bash", "PowerShell"):
        cmd = str(ti.get("command") or "")
        found = clip_texts(cmd, cwd, cfg["extensions"], cfg["min_words"])
        if found is None:
            return None
        texts, blocked = found     # (label, text) pairs that leave the session
        ph = [x for _label, t in texts for x in placeholders(t)]
        if blocked and not ph:
            return _deny("deslop gate: " + blocked + " " + gate_how())
        missing = [label for label, t in texts
                   if len(t.split()) >= cfg["min_words"] and not has_receipt(t, store, need)]
    else:
        try:
            send = re.compile(cfg["send_tools"])
        except re.error:
            return _deny(f"deslop gate: send_tools {cfg['send_tools']!r} is not a valid regex; fix the option.")
        if not send.search(tool):
            return None
        fields = [s for s in _strings(ti) if s.strip()]
        texts = [("the text in " + tool, s) for s in fields]
        ph = []
        # One long field needs a receipt. A send split over several fields is judged as a whole:
        # when its fields of two words or more add up to min_words, each of them needs one, so
        # "Wire money now" next to a receipted field is caught.
        total = sum(len(s.split()) for s in fields if len(s.split()) > 1)
        missing = [label for label, t in texts
                   if (len(t.split()) >= cfg["min_words"]
                       or (total >= cfg["min_words"] and len(t.split()) >= FIELD_WORDS))
                   and not has_receipt(t, store, need)]
    for label, t in texts:
        ph += placeholders(t)
    if ph:
        return _deny("deslop gate: this text still holds a placeholder, a gap left where a fact is "
                     "missing: " + "; ".join(dict.fromkeys(ph))[:400] + ". Fill it from a source or "
                     "cut the line, then check and send again.")
    if missing:
        return _deny("deslop gate: no receipt for " + ", ".join(dict.fromkeys(missing))[:300] + ". " + gate_how())
    return None


def hook_stop(payload, cfg):
    if not cfg["gate"] or os.environ.get("DESLOP_GATE_OFF"):
        return None
    store = cfg.get("_store")
    sid = payload.get("session_id")
    s = _session(store, sid)
    open_ = []
    for p in s.get("paths", []):
        try:
            text = _read_text(p)
        except (OSError, UnicodeDecodeError):
            continue
        if not has_receipt(text, store, need_checks(cfg)):
            open_.append(p)
    if not open_:
        if s.get("blocks"):
            s["blocks"] = 0
            _save_session(store, sid, s)
        return None
    s["blocks"] = int(s.get("blocks", 0)) + 1
    _save_session(store, sid, s)
    if s["blocks"] > cfg["stop_blocks"]:
        # Let go, and stop tracking these files: blocking again on every later turn would charge
        # a model turn per block for the rest of the session. Writing one again tracks it again.
        s["blocks"] = 0
        s["paths"] = [p for p in s.get("paths", []) if p not in open_]
        s["waived"] = sorted(set(s.get("waived", [])) | set(open_))
        _save_session(store, sid, s)
        return {"systemMessage": f"deslop gate: ending the turn with {len(open_)} unchecked file(s) "
                                 f"after {cfg['stop_blocks']} blocks; not tracked again until written "
                                 "again: " + ", ".join(open_)}
    return {"decision": "block",
            "reason": "deslop gate: these files were written this session and have no receipt for "
                      "their current text: " + ", ".join(open_) + ". " + gate_how()}


# --------------------------------------------------------------------------- reading a command

class Segment:
    """One command of a command line: the pipeline between && || ; and newlines that are outside
    quotes and heredoc bodies. bare is the raw text with every quoted string and heredoc body
    blanked, so a word inside a message is never read as a command."""

    def __init__(self):
        self.raw, self.bare, self.literals, self.heredocs = [], [], [], []

    def text(self):
        return "".join(self.bare)

    def rawtext(self):
        return "".join(self.raw)


HEREDOC = re.compile(r"""<<(-?)[ \t]*(['"]?)([A-Za-z_][\w.-]*)\2""")


def split_command(cmd):
    """[Segment] for a Bash or PowerShell command line. Reads single and double quotes,
    PowerShell here-strings (@' ... '@) and heredocs (<<EOF ... EOF, <<-'EOF'), so a newline in a
    commit message or a heredoc body does not start a new command."""
    segs, cur = [], Segment()
    pending = []          # heredocs opened on this line: (strip_tabs, delimiter, segment)
    i, n = 0, len(cmd)

    def close():
        nonlocal cur
        if cur.raw:
            segs.append(cur)
        cur = Segment()

    while i < n:
        c = cmd[i]
        if c in "'\"" or (c == "@" and cmd[i + 1:i + 2] in ("'", '"') and cmd[i + 2:i + 3] in ("\n", "\r")):
            here = c == "@"
            q = cmd[i + 1] if here else c
            j = i + (2 if here else 1)
            if here:
                m = re.compile(r"\r?\n" + re.escape(q) + "@").search(cmd, j)
                stop = m.start() if m else n
                body = cmd[j:stop].lstrip("\r\n")
                k = m.end() if m else n
            else:
                k = j
                while k < n and cmd[k] != q:
                    if q == '"' and cmd[k] in "\\`" and k + 1 < n:
                        k += 1
                    k += 1
                body = cmd[j:k]
                k = min(k + 1, n)
            cur.raw.append(cmd[i:k])
            cur.bare.append(" " * (k - i))
            cur.literals.append(body)
            i = k
            continue
        if c == "<" and cmd.startswith("<<", i) and not cmd.startswith("<<<", i):
            m = HEREDOC.match(cmd, i)
            if m:
                pending.append((m.group(1) == "-", m.group(3), cur))
                cur.raw.append(m.group(0))
                cur.bare.append(m.group(0))
                i = m.end()
                continue
        if c in "\\`" and cmd[i + 1:i + 2] == "\n" and not pending:
            cur.raw.append("  ")        # a continued line: Bash "\", PowerShell "`"
            cur.bare.append("  ")
            i += 2
            continue
        if c == "\n":
            cur.raw.append(c)
            for strip_tabs, delim, seg in pending:
                lines, j = [], i + 1
                while j < n:
                    e = cmd.find("\n", j)
                    e = n if e < 0 else e
                    line = cmd[j:e].rstrip("\r")
                    if (line.lstrip("\t") if strip_tabs else line) == delim:
                        j = e + 1
                        break
                    lines.append(line)
                    j = e + 1
                seg.heredocs.append("\n".join(lines))
                i = j - 1
            pending = []
            close()
            i += 1
            continue
        two = cmd[i:i + 2]
        if two in ("&&", "||"):
            close()
            i += 2
            continue
        if c == ";":
            close()
            i += 1
            continue
        cur.raw.append(c)
        cur.bare.append(c)
        i += 1
    close()
    return segs


# A clipboard command as a command word: the start of a pipeline stage, in a subshell or not
# ("(clip < draft.md)"), by its path or not ("/c/Windows/System32/clip.exe"), quoted or not
# ("| 'clip'"), after a command that runs the next one ("env clip", "nohup clip", "time clip").
# "clip" or "scb" inside a commit message or as an argument is not a copy.
CLIP_STAGE = re.compile(r"(?i)^\s*(?:[({]\s*|\$\(\s*|&\s*|(?:env|command|nohup|time|exec|sudo|builtin)\s+)*"
                        r"['\"]?(?:[\w.:~-]*[/\\])*"
                        r"(?:set-clipboard|scb|clip(?:\.exe)?|pbcopy|xclip|xsel|wl-copy)['\"]?(?![\w.-])")
# Output sent to the clipboard device of Cygwin and Git Bash ("cat draft.md > /dev/clipboard",
# "| tee /dev/clipboard", "cp draft.md /dev/clipboard", "dd of=/dev/clipboard"), or the .NET
# clipboard ("[Windows.Forms.Clipboard]::SetText(...)").
CLIP_DEVICE = re.compile(r"(?i)(?:>>?|\btee\b(?:\s+-\w+)*|\b(?:cp|copy|copy-item|install)\b[^|;&]*?|\bof=)"
                         r"\s*['\"]?/dev/clipboard\b|\[(?:system\.)?windows\.forms\.clipboard\]::settext")
# A command that changes the folder the next commands run in: "cd docs", "pushd docs",
# "Set-Location docs".
CHDIR = re.compile(r"(?i)^\s*(?:cd|pushd|chdir|set-location|sl|push-location)(?:\s+(?:-path\s+|-literalpath\s+)?(.*?))?\s*$")
# A shell started with a command string: "powershell -c 'Get-Content d.md | Set-Clipboard'".
NESTED_SHELL = re.compile(r"(?i)^\s*&?\s*['\"]?(?:[\w.:~-]*[/\\])*(?:powershell|pwsh|cmd|bash|sh|zsh)(?:\.exe)?['\"]?"
                          r"\s+(?:-\w+\s+)*?(?:-c|-command|/c|/k)\b")
# Commands that pass text through unchanged on its way to the clipboard.
PASS = {"cat", "type", "gc", "get-content", "echo", "printf", "write-output", "write", "out-string",
        "more", "less", "tee", "tee-object", "print"}
ECHO = {"echo", "printf", "write-output", "write", "print"}
VAR_REF = re.compile(r"\$(?:env:)?\{?([A-Za-z_]\w*)\}?")
ASSIGN = re.compile(r"^\s*(?:\$(?:env:)?)?([A-Za-z_]\w*)[ \t]*=(?!=)[ \t]*")


def _stages(bare):
    """The stages of a pipeline (split on | outside quotes)."""
    return bare.split("|")


def _copies(seg):
    """The segment sends output to the clipboard: a stage whose command word is a clipboard
    command (quoted or not), or a redirect to /dev/clipboard."""
    bare, raw = seg.text(), seg.rawtext()
    if CLIP_DEVICE.search(raw):
        return True
    at = 0
    for st in _stages(bare):
        # The stage as written, quotes kept, at the same place (bare is raw with quoted text
        # blanked, so the two line up).
        if CLIP_STAGE.match(st) or CLIP_STAGE.match(raw[at:at + len(st)]):
            return True
        at += len(st) + 1
    return False


def _first_word(stage):
    m = re.match(r"\s*(?:[$@]?\()*\s*&?\s*([^\s()]+)", stage)
    return m.group(1).lower() if m else ""


def _transforms(stages):
    """A stage that changes the text on its way: anything but a pass-through reader, a variable
    or a clipboard command, and any PowerShell -replace or -split."""
    for st in stages:
        if not st.strip() or CLIP_STAGE.match(st):
            continue
        w = _first_word(st)
        if re.search(r"(?i)\s-(?:replace|split|join)\b", st):
            return True
        if w and w not in PASS and not w.startswith("$") and not w.startswith("<"):
            return True
    return False


# A quoted path with spaces: "My Drafts/note.md", "C:/Users/me/My Drafts/note.md".
QUOTED_PATH = re.compile(r"^[^\n<>|*?\"]{1,260}\.[A-Za-z0-9]{1,9}$")
HOME_VAR = re.compile(r"(?i)^(?:~|\$\{?home\}?|\$env:(?:home|userprofile))(?=[/\\]|$)")
PWD_VAR = re.compile(r"(?i)^(?:\$\{?pwd\}?|\$pwd)(?=[/\\]|$)")


def _expand(tok, cwd):
    """(path, sure): tok with $HOME, ~ and $PWD expanded. Not sure when another variable stays in
    it, or when it is relative and the folder the command runs in is not known (cwd None)."""
    m = HOME_VAR.match(tok)
    if m:
        tok = os.path.expanduser("~") + tok[m.end():]
    m = PWD_VAR.match(tok)
    if m:
        if cwd is None:
            return tok, False
        tok = (cwd or os.getcwd()) + tok[m.end():]
    if "$" in tok or "`" in tok or "%" in tok:
        return tok, False
    if cwd is None and not pathlib.PurePath(norm_path(tok)).is_absolute() and not re.match(r"^[A-Za-z]:", tok):
        return tok, False
    return tok, True


def _chdir(seg, cwd):
    """The folder the next commands run in after seg, None when it cannot be known, or cwd when
    seg changes no folder."""
    m = CHDIR.match(seg.rawtext())
    if not m:
        if re.match(r"(?i)^\s*(?:popd|pop-location)\b", seg.rawtext()):
            return None
        return cwd
    arg = (m.group(1) or "").strip().strip("'\"")
    if not arg or arg == "~":
        return os.path.expanduser("~")
    arg, sure = _expand(arg, cwd)
    if not sure or arg == "-":
        return None
    return str(resolve(arg, cwd or ""))


def _inputs(seg, cwd, exts, written, variables):
    """([(label, text)], transformed, why denied or "") for what one segment hands on: files it
    reads (prose extensions only), heredocs, quoted and echoed strings, and variables."""
    bare, texts = seg.text(), []
    m = ASSIGN.match(bare)
    if m:
        bare = " " * m.end() + bare[m.end():]
    stages = _stages(bare)
    transformed = _transforms(stages)
    for body in seg.heredocs:
        texts.append(("the heredoc copied to the clipboard", body))
    for lit in seg.literals:
        if len(lit.split()) >= 2:
            texts.append(("the text copied to the clipboard", lit))
    for st in stages:
        if _first_word(st) in ECHO:
            words = [w for w in TOKEN.findall(st)[1:] if not w.startswith("-") and not w.startswith("$")]
            if len(words) >= 2:
                texts.append(("the text copied to the clipboard", " ".join(words)))
    for name in VAR_REF.findall(re.sub(r"'[^']*'", " ", seg.rawtext()) if not m else seg.rawtext()[m.end():]):
        if name in variables:
            texts += variables[name][0]
            transformed = transformed or variables[name][1]
    # Quoted paths, spaces and all ("My Drafts/note.md"), and paths with escaped spaces
    # (My\ Drafts/note.md) are paths too.
    quoted = [q.strip() for q in seg.literals if q.strip() and (len(q.split()) == 1 or QUOTED_PATH.match(q.strip()))]
    toks = [re.sub(r"^(?:if|of)=", "", x.replace("\0", " ")) for x in TOKEN.findall(re.sub(r"\\ ", "\0", bare))]
    for tok in toks + quoted:
        if tok.startswith("-") or not re.search(r"[/\\.]", tok):
            continue
        tok, sure = _expand(tok, cwd)
        if tok is None:
            continue
        if not sure:
            if pathlib.PurePath(tok).suffix.lower() in exts:
                return texts, transformed, (f"the hook cannot tell which file {tok} is (a variable or a "
                                            "change of folder it cannot follow), so the copied text "
                                            "cannot be checked; copy the file by its full path.")
            continue
        p = resolve(tok, cwd or "")
        if str(p) in written:
            return texts, transformed, (f"this command writes {tok} and copies it in one go, so the copied "
                                        "text cannot be checked; check that file, then copy it on its own.")
        if p.suffix.lower() not in exts:
            continue
        if not p.exists():
            if re.search(r"<\s*['\"]?" + re.escape(tok), seg.rawtext()):
                return texts, transformed, f"{tok} does not exist yet, so the copied text cannot be checked."
            continue
        if p.is_file():
            try:
                texts.append((str(p), _read_text(p)))
            except (OSError, UnicodeDecodeError):
                continue
    return texts, transformed, ""


def clip_texts(cmd, cwd="", extensions=(".md", ".markdown", ".txt"), min_words=20):
    """None when the command copies nothing to the clipboard. Otherwise ([(label, text)], why it
    is denied or ""). The text is what reaches the clipboard: every prose file (extensions) a
    clipboard command reads, a heredoc or here-string, a quoted or echoed string, and a variable
    set to one of these earlier in the command. Denied: a copy of a file this command writes
    first or that does not exist yet (the hook cannot see what will be copied), and a copy that
    passes min_words or more of prose through another command (sed, awk, head, -replace) first."""
    segs = split_command(cmd)
    nested, here = [], cwd
    for s in segs:
        if NESTED_SHELL.match(s.rawtext()):
            # The command string a nested shell runs is read as a command line of its own.
            for lit in s.literals:
                got = clip_texts(lit, here, extensions, min_words)
                if got is not None:
                    nested.append(got)
        here = _chdir(s, here)
    clips = [s for s in segs if _copies(s)]
    if nested:
        # A nested shell's copy is judged as its own command line, and that judgement stands.
        texts = [x for got, _why in nested for x in got]
        why = next((why for _got, why in nested if why), "")
        if why or not clips:
            return texts, why
    if not clips:
        return None
    exts = {e.lower() if e.startswith(".") else "." + e.lower() for e in extensions}
    written, variables = set(), {}
    texts = [x for got, _why in nested for x in got]
    for seg in segs:
        bare = seg.text()
        if seg in clips:
            got, transformed, why = _inputs(seg, cwd, exts, written, variables)
            texts += got
            if why:
                return texts, why
            if transformed and any(len(t.split()) >= min_words for _label, t in got):
                return texts, ("this command changes the text on its way to the clipboard (a filter "
                               "such as sed, awk, head or -replace), so what is copied is not what "
                               "was checked; copy the checked file directly.")
        else:
            m = ASSIGN.match(bare)
            if m:
                got, transformed, _why = _inputs(seg, cwd, exts, written, variables)
                variables[m.group(1)] = (got, transformed)
        for t in WRITES.findall(bare):
            written.add(str(resolve(t, cwd or "")))
        tgt = _copy_target(bare)
        if tgt:
            written.add(str(resolve(tgt, cwd or "")))
        # "cd docs && cat note.md | clip" reads docs/note.md.
        cwd = _chdir(seg, cwd)
    return texts, ""


def _copy_target(seg):
    m = COPY_CMD.match(seg)
    if not m:
        return None
    args = [a for a in TOKEN.findall(m.group(1)) if not a.startswith("-")]
    return args[-1] if len(args) >= 2 else None


def run_hook(event, stdin, cfg):
    """(exit code, JSON to print or None). A broken payload never fails the hook."""
    try:
        payload = json.loads(stdin or "{}")
    except ValueError:
        return 0, None
    if not isinstance(payload, dict):
        return 0, None
    if event == "session":
        import deslop_learn as LL  # noqa: PLC0415
        return 0, LL.hook_session(payload, cfg)
    fn = {"post": hook_post, "pre": hook_pre, "stop": hook_stop}.get(event)
    if fn is None:
        return 3, None
    return 0, fn(payload, cfg)
