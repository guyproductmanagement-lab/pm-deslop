#!/bin/bash
# deslop hooks: run.sh post|pre|stop|session, with Claude Code's hook JSON on stdin.
# post: lint the lines a write changed (lint_hook option) and note gated files (gate option).
# pre:  deny a send or clipboard copy whose text has no receipt (gate option).
# stop: block the end of a turn while a gated file has no receipt (gate option).
# session: once a session, tell Claude and the user that a major rule waits for a retire or keep.
#          Always on; it starts Python only when <store>/proposals.json exists.
# Both options are off by default. Each is on when its plugin option is true or config.json sets
# it to true. When neither is on, this exits before starting Python, whether or not Claude Code
# passes the options, so an idle install costs nothing.
EVENT="$1"
store_file() {  # the first <store>/$1 that exists; $DESLOP_HOME alone when it is set
  for d in "$DESLOP_HOME" "${HOME:+$HOME/.deslop}" "${USERPROFILE:+$USERPROFILE/.deslop}"; do
    [ -n "$d" ] && [ -f "$d/$1" ] && { echo "$d/$1"; return 0; }
    [ -n "$DESLOP_HOME" ] && break
  done
  return 1
}
if [ "$EVENT" = session ]; then
  store_file proposals.json >/dev/null || exit 0
fi
on() {
  case "$1" in true|True|TRUE|1|yes|Yes|YES|on|On|ON) return 0 ;; esac
  return 1
}
cfg_on() {  # config.json sets "$1": true
  f="${DESLOP_CONFIG:-$(store_file config.json)}"
  [ -n "$f" ] && [ -f "$f" ] && grep -Eq "\"$1\"[[:space:]]*:[[:space:]]*true" "$f"
}
gate_on() { on "${CLAUDE_PLUGIN_OPTION_GATE}" || cfg_on gate; }
case "$EVENT" in
  pre|stop) gate_on || exit 0 ;;
  post) gate_on || on "${CLAUDE_PLUGIN_OPTION_LINT_HOOK}" || cfg_on lint_hook || exit 0 ;;
esac
case "$EVENT" in pre|stop) [ -n "$DESLOP_GATE_OFF" ] && exit 0 ;; esac


# pre runs on every Bash, PowerShell and mcp__ call, and most of them send nothing. Python is
# started only when the call could be one the gate judges: the payload names a clipboard command
# anywhere (the gate looks for one at the start of a pipeline stage), or a tool name in it other
# than Bash and PowerShell holds a send word (the default send_tools needs one). With send_tools
# changed from its default, any tool but Bash and PowerShell goes to Python, and so does a payload
# with no tool name to read. Every "tool_name" in the payload is read, so a nested one cannot hide
# the real one. This test only ever lets more through than the gate denies; tests/test_gate.py
# holds it to that.
SEND_TOOLS_DEFAULT='(?i)^mcp__(?!.*(?:^|_)(?:get|list|read|search|fetch|find|query)_).*(send|post|reply|publish|comment|message)'
if [ "$EVENT" = pre ]; then
  # The hook JSON, read once with a builtin that reads in blocks: "read -N" (a subshell such as
  # $(cat) costs about 15 ms on Git Bash, "read -d ''" reads a pipe a byte at a time, and
  # /dev/stdin is not there when Claude Code starts bash).
  IN=""
  IFS= read -r -N 16777216 IN || true
  re_clip='set-clipboard|scb|clip|pbcopy|xclip|xsel|wl-copy'
  low="${IN,,}"
  if ! [[ "$low" =~ $re_clip ]]; then
    custom=""
    [ -n "${CLAUDE_PLUGIN_OPTION_SEND_TOOLS}" ] && [ "${CLAUDE_PLUGIN_OPTION_SEND_TOOLS}" != "$SEND_TOOLS_DEFAULT" ] && custom=1
    if [ -z "$custom" ]; then
      f="${DESLOP_CONFIG:-$(store_file config.json)}"
      [ -n "$f" ] && [ -f "$f" ] && grep -q '"send_tools"' "$f" && custom=1
    fi
    re_tool='"tool_name"[[:space:]]*:[[:space:]]*"([^"]*)"'
    re_send='send|post|reply|publish|comment|message'
    rest="$IN" seen="" through=""
    while [[ "$rest" =~ $re_tool ]]; do
      seen=1
      name="${BASH_REMATCH[1]}"
      rest="${rest#*"${BASH_REMATCH[0]}"}"
      case "$name" in Bash|PowerShell) continue ;; esac
      lname="${name,,}"
      if [ -n "$custom" ] || [ -z "$name" ] || [[ "$lname" =~ $re_send ]]; then through=1; break; fi
    done
    [ -z "$seen" ] && through=1
    [ -n "$through" ] || exit 0
  fi
fi

# The folder of this script, by either slash, without a subshell.
SELF="${0//\\//}"
HERE="${SELF%/*}"
[ "$HERE" = "$SELF" ] && HERE=.
ROOT="${CLAUDE_PLUGIN_ROOT:-$HERE/..}"

# A Python 3. On Windows, python3 and python on PATH are often Microsoft Store placeholders under
# WindowsApps that print "Python was not found" after a slow start, so those are skipped and the
# py launcher is used. deslop.py itself says so when the Python is older than 3.10.
PY=()
for c in python3 python; do
  hash "$c" 2>/dev/null || continue
  p="${BASH_CMDS[$c]}"     # the path, read without starting a subshell
  case "$p" in *[Ww]indows[Aa]pps*) continue ;; esac
  PY=("$p"); break
done
if [ ${#PY[@]} -eq 0 ] && command -v py >/dev/null 2>&1; then
  # The py launcher adds a start of its own (about 10 ms) to every hook, so the Python it picks is
  # asked for once and kept in the temp folder (per user on Windows, where only this path runs).
  # A kept path that is gone is asked for again.
  cache="${TMP:-${TEMP:-/tmp}}/deslop-python-path"
  pyexe=""
  [ -f "$cache" ] && IFS= read -r pyexe <"$cache"
  if [ -z "$pyexe" ] || [ ! -f "$pyexe" ]; then
    pyexe=$(py -3 -c 'import sys; print(sys.executable)' 2>/dev/null)
    pyexe="${pyexe%$'\r'}"
    [ -n "$pyexe" ] && [ -f "$pyexe" ] && { printf '%s\n' "$pyexe" >"$cache"; } 2>/dev/null
  fi
  if [ -n "$pyexe" ] && [ -f "$pyexe" ]; then PY=("$pyexe"); else PY=(py -3); fi
fi
if [ ${#PY[@]} -eq 0 ]; then
  echo "deslop: no Python 3 on PATH; the hook did nothing" >&2
  exit 0
fi
# -S: deslop needs no site packages, and skipping them saves a few ms a start.
if [ "$EVENT" = pre ]; then
  PYTHONDONTWRITEBYTECODE=1 exec "${PY[@]}" -I -S "$ROOT/scripts/deslop.py" hook "$EVENT" <<<"$IN"
fi
PYTHONDONTWRITEBYTECODE=1 exec "${PY[@]}" -I -S "$ROOT/scripts/deslop.py" hook "$EVENT"
