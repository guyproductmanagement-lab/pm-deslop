"""Settings for deslop: defaults, the user's config file, and Claude Code plugin options.

Where things live:
  store     $DESLOP_HOME, else ~/.deslop. Holds config.json, rules.json, the learn files,
            receipts/ and accepted/.
  config    <store>/config.json, or the file named by $DESLOP_CONFIG.
  options   Claude Code passes a plugin's userConfig to its hooks as CLAUDE_PLUGIN_OPTION_<KEY>.

Precedence, lowest first: DEFAULTS, config.json, plugin options, command-line flags. An option
whose value equals its userConfig default in plugin.json is ignored, so config.json decides that
key: Claude Code may export every option, set by you or not, and a default must not undo your
config.json. To make an option win, give it a value other than its default.
"""
from __future__ import annotations

import copy
import json
import os
import pathlib
import sys
import time
from contextlib import contextmanager

SEND_TOOLS = r"(?i)^mcp__(?!(?:.*__)?(?:[a-z0-9]+[_-])?(?:get|list|read|search|fetch|find|query)[_-]).*(send|post|reply|publish|comment|message|forward|canvas)"

DEFAULTS = {
    # Scoring and lint limits.
    "pass_mark": 80,            # a text passes at this score or above, with no error-level finding
    "max_sentence": 30,         # words per prose sentence before long-sentence fires
    "max_bullet": 40,           # words per bullet before long-bullet fires
    "disable": [],              # rule names to skip everywhere
    "allow": {},                # {rule: [regex, ...]}: a hit whose matched text matches is cleared
    "rules_files": [],          # extra rule files on top of rules/default.json and <store>/rules.json
    # Rule presets shipped in rules/presets/<name>.json, loaded right after the defaults.
    # "strict" turns on the bullet-style rules and makes two em dashes an error.
    "presets": [],

    # Names: one thing, one name. Each set: {"canonical": "...", "aliases": [...],
    # "case_sensitive": false, "note": "where the name is decided"}.
    "names": [],
    # Names the fact checks treat as names even at the start of a sentence.
    "known_names": [],

    # Fact checks.
    # verify: percent of prose words a rewrite must cut. 0 (off) by default, so a targeted edit
    # gets a receipt; set 15 or so for a house style where every pass must shorten the text.
    "floor": 0,

    # The send gate (opt-in).
    "gate": False,
    # MCP tool names that send. The pre hook sees only Bash, PowerShell and mcp__ tools, so a
    # name outside those never fires. Read tools (get_, list_, read_, search_) are left out.
    "send_tools": SEND_TOOLS,
    # Globs over absolute paths: prose files Claude writes here need a receipt before the turn
    # ends. Empty, so the stop gate holds nothing until you name a folder, e.g. ["*/drafts/*"].
    "gate_paths": [],
    "min_words": 20,            # outbound text shorter than this is not gated
    "stop_blocks": 3,           # times the stop gate blocks in a row before it lets the turn end
    "require_facts": False,     # a receipt needs check --before or --source, not lint alone
    "receipt_days": 30,         # receipts older than this are removed when a new one is written

    # The lint hook (opt-in).
    "lint_hook": False,
    "extensions": [".md", ".markdown", ".txt"],

    # The learn loop.
    "learn": {
        "max_phrase_words": 4,      # longer phrases are content, not voice
        "expire_days": 90,          # a learned rule with no hit and no new correction this long expires
        "retire_overrides": 3,      # overrides before a rule can retire
        "retire_rate": 0.5,         # ... and overrides at least this share of its hits
        "retire_min_hits": 10,      # ... and it fired at least this often in the window
        "retire_min_days": 3,       # ... and the overrides fall on at least this many days
        "window_days": 90,          # hits and overrides counted over this window
        # Major rules never retire on their own: a default rule at one of these levels, or any
        # rule a rules file marks "major": true. They are proposed, and you say retire or keep.
        "major_levels": ["error"],
    },
    # Your own accepted writing: files or folders of .md and .txt. A new learned rule that fires
    # anywhere here is refused. <store>/accepted/ is always included.
    "accepted_paths": [],
}

LIST_KEYS = {"disable", "rules_files", "presets", "known_names", "gate_paths", "extensions", "accepted_paths"}
BOOL_KEYS = {"gate", "lint_hook", "require_facts"}
INT_KEYS = {"pass_mark", "max_sentence", "max_bullet", "floor", "min_words", "stop_blocks", "receipt_days"}
# userConfig keys that differ from the config.json key.
OPTION_ALIASES = {"max_sentence_words": "max_sentence", "max_bullet_words": "max_bullet"}


COMMON_WORDS_FILE = pathlib.Path(__file__).resolve().parent.parent / "rules" / "common-words.txt"
_COMMON = []


def common_words() -> frozenset:
    """Frequent English words (rules/common-words.txt), lower case. Empty if the file is missing."""
    if not _COMMON:
        try:
            text = COMMON_WORDS_FILE.read_text(encoding="utf-8")
        except OSError:
            text = ""
        _COMMON.append(frozenset(w for line in text.splitlines() if not line.startswith(";")
                                 for w in line.split()))
    return _COMMON[0]


def cli_command() -> str:
    """The full command that runs deslop.py from here, for a message a person reads in a hook's
    deny or notice: a plugin install has no clone, and the script sits in the plugin cache."""
    script = pathlib.Path(__file__).resolve().parent / "deslop.py"
    return f'"{sys.executable}" "{script}"'


PLUGIN_JSON = pathlib.Path(__file__).resolve().parent.parent / ".claude-plugin" / "plugin.json"
_OPTION_DEFAULTS = []


def option_defaults() -> dict:
    """{config key: userConfig default} from plugin.json. Empty if it cannot be read."""
    if not _OPTION_DEFAULTS:
        out = {}
        try:
            uc = json.loads(PLUGIN_JSON.read_text(encoding="utf-8")).get("userConfig", {})
            for k, spec in uc.items():
                if isinstance(spec, dict) and "default" in spec:
                    out[OPTION_ALIASES.get(k, k)] = spec["default"]
        except (OSError, ValueError, AttributeError):
            pass
        _OPTION_DEFAULTS.append(out)
    return _OPTION_DEFAULTS[0]


def _is_default(key, value):
    d = option_defaults()
    if key not in d:
        return False
    try:
        return coerce(key, value) == coerce(key, d[key])
    except (TypeError, ValueError):
        return False


def store_dir(store=None) -> pathlib.Path:
    return pathlib.Path(store or os.environ.get("DESLOP_HOME") or pathlib.Path.home() / ".deslop")


LOCK_WAIT = 10.0
LOCK_STALE = 60.0
_LOCK_DEPTH = {}


def mend_tail(path) -> bool:
    """A file that ends mid-line (a write cut off) gets a newline before the next row is
    appended, so the new row is not glued to the torn one and lost with it. True when it wrote
    one."""
    try:
        with open(path, "rb+") as fh:
            fh.seek(0, 2)
            if fh.tell() == 0:
                return False
            fh.seek(-1, 2)
            if fh.read(1) == b"\n":
                return False
            fh.seek(0, 2)
            fh.write(b"\n")
            return True
    except OSError:
        return False


@contextmanager
def store_lock(store=None):
    """A lock file around a read-modify-write of the store, so two runs at once cannot lose a row.
    Re-entrant in one process. A lock older than LOCK_STALE seconds is taken over; after LOCK_WAIT
    seconds the work goes ahead without it rather than hang."""
    d = store_dir(store)
    key = str(d)
    if _LOCK_DEPTH.get(key):
        _LOCK_DEPTH[key] += 1
        try:
            yield
        finally:
            _LOCK_DEPTH[key] -= 1
        return
    lock = d / ".lock"
    held = False
    try:
        d.mkdir(parents=True, exist_ok=True)
        end = time.monotonic() + LOCK_WAIT
        while True:
            try:
                os.close(os.open(str(lock), os.O_CREAT | os.O_EXCL | os.O_WRONLY))
                held = True
                break
            except FileExistsError:
                try:
                    if time.time() - lock.stat().st_mtime > LOCK_STALE:
                        lock.unlink()
                        continue
                except OSError:
                    pass
                if time.monotonic() > end:
                    break
                time.sleep(0.05)
    except OSError:
        pass
    _LOCK_DEPTH[key] = 1
    try:
        yield
    finally:
        _LOCK_DEPTH[key] = 0
        if held:
            try:
                lock.unlink()
            except OSError:
                pass


def config_path(store=None) -> pathlib.Path:
    env = os.environ.get("DESLOP_CONFIG")
    return pathlib.Path(env) if env else store_dir(store) / "config.json"


def _truthy(v: str) -> bool:
    return str(v).strip().lower() in ("1", "true", "yes", "on")


def _split(v):
    if isinstance(v, list):
        return [str(x).strip() for x in v if str(x).strip()]
    return [x.strip() for x in str(v).split(",") if x.strip()]


def _merge(base: dict, over: dict) -> dict:
    for k, v in over.items():
        if isinstance(v, dict) and isinstance(base.get(k), dict):
            _merge(base[k], v)
        else:
            base[k] = v
    return base


def coerce(key, value):
    if key in LIST_KEYS:
        return _split(value)
    if key in BOOL_KEYS:
        return value if isinstance(value, bool) else _truthy(value)
    if key in INT_KEYS:
        return int(float(value))
    return value


def load(store=None, env=None) -> dict:
    """The merged settings. A config file that is missing adds nothing; one that does not parse
    is reported in cfg["_errors"] and adds nothing."""
    env = os.environ if env is None else env
    cfg = copy.deepcopy(DEFAULTS)
    cfg["_errors"] = []
    p = config_path(store)
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            _merge(cfg, data)
        else:
            cfg["_errors"].append(f"{p}: not a JSON object")
    except FileNotFoundError:
        pass
    except (OSError, ValueError) as e:
        cfg["_errors"].append(f"{p}: {e}")
    for k, v in env.items():
        if not k.startswith("CLAUDE_PLUGIN_OPTION_"):
            continue
        key = k[len("CLAUDE_PLUGIN_OPTION_"):].lower()
        key = OPTION_ALIASES.get(key, key)
        if key in DEFAULTS and not isinstance(DEFAULTS[key], dict):
            if (v == "" and key not in LIST_KEYS) or _is_default(key, v):
                continue
            try:
                cfg[key] = coerce(key, v)
            except ValueError:
                cfg["_errors"].append(f"plugin option {key}={v!r} is not valid")
    for key in LIST_KEYS | BOOL_KEYS | INT_KEYS:
        try:
            cfg[key] = coerce(key, cfg[key])
        except (TypeError, ValueError):
            cfg["_errors"].append(f"config {key}={cfg[key]!r} is not valid")
            cfg[key] = copy.deepcopy(DEFAULTS[key])
    cfg["_store"] = str(store_dir(store))
    return cfg
