"""Export the phrase rules as a Vale style (https://vale.sh), so editors that run Vale see them.

  deslop.py vale OUT_DIR [--style Deslop] [--learned]

Writes OUT_DIR/<style>/<rule>.yml, one existence rule per deslop rule. Term tables export as
tokens; patterns export as raw regex when Vale's regex engine (Go RE2) can run them. A pattern
with a lookaround or a backreference cannot, so it is skipped and listed. Learned phrases
export as tokens only with --learned, since a style folder is often committed to a repo.
Structural rules (sentence length, runs, bullets) are code and are skipped. Fixers do not
export: Vale reports, it does not rewrite.
"""
from __future__ import annotations

import pathlib
import re
import sys

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import deslop_lint as L  # noqa: E402

NOT_RE2 = re.compile(r"\(\?<[=!]|\(\?[=!]|\\[1-9]|\(\?>|[*+?}]\+")
LEVEL = {"error": "error", "warning": "warning"}


def _yaml_str(s):
    return "'" + str(s).replace("'", "''") + "'"


def _name(rule_name):
    return "".join(p.capitalize() for p in re.split(r"[^A-Za-z0-9]+", rule_name) if p) or "Rule"


def rule_yaml(rule):
    """The YAML text for one rule, or (None, why) when it cannot export."""
    head = [f"extends: existence", f"message: {_yaml_str(rule.message + ': %s')}",
            f"level: {LEVEL.get(rule.level, 'warning')}", "ignorecase: true"]
    spec = rule.spec or {}
    if "terms" in spec:
        toks = sorted(spec["terms"], key=len, reverse=True)
        return "\n".join(head + ["tokens:"] + [f"  - {_yaml_str(re.escape(t).replace(chr(92) + ' ', ' '))}"
                                              for t in toks]) + "\n", None
    if rule.source == "learned" and spec.get("word"):
        return "\n".join(head + ["tokens:", f"  - {_yaml_str(re.escape(spec['word']).replace(chr(92) + ' ', ' '))}"]) + "\n", None
    pat = spec.get("pattern")
    if not pat:
        return None, "structural rule (code)"
    if NOT_RE2.search(pat) or "\\x00" in pat:
        return None, "uses a lookaround or backreference, which Vale's RE2 engine cannot run"
    pat = re.sub(r"\(\?P<\w+>", "(?:", pat)
    head[3] = "ignorecase: " + ("true" if "i" in spec.get("flags", "") else "false")
    return "\n".join(head + ["nonword: true", "raw:", f"  - {_yaml_str(pat)}"]) + "\n", None


def export(out_dir, style="Deslop", rules=None):
    """Returns (written file names, [(rule, why skipped)])."""
    rules = L.builtin_rules() if rules is None else rules
    d = pathlib.Path(out_dir) / style
    d.mkdir(parents=True, exist_ok=True)
    written, skipped = [], []
    for r in rules:
        text, why = rule_yaml(r)
        if text is None:
            skipped.append((r.name, why))
            continue
        f = d / f"{_name(r.name)}.yml"
        f.write_text(text, encoding="utf-8")
        written.append(f.name)
    return written, skipped
