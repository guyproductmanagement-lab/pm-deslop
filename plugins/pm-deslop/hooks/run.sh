#!/bin/bash
# deslop hooks: run.sh post|pre|stop|session, with Claude Code's hook JSON on stdin.
# post: lint the lines a write changed (lint_hook option) and note gated files (gate option).
# pre:  deny a send or clipboard copy whose text has no receipt (gate option).
# stop: block the end of a turn while a gated file has no receipt (gate option).
# session: once a session, tell Claude and the user that a major rule waits for a retire or keep.
#          Always on; it starts Python only when <store>/proposals.json exists.
# Both options are off by default. Each is on when its plugin option is true or config.json sets
# it on. When neither is on, this exits before starting Python, whether or not Claude Code passes
# the options, so an idle install costs nothing. A config.json that names an option at all sends
# the call to Python, which reads its value; so does any spelling this shell cannot read. The
# shell only ever lets more through than Python acts on; tests/test_gate.py holds it to that.
EVENT="$1"
WIN=""
# macOS ships bash 3.2, which has no ${x,,}, read -N or BASH_CMDS. Case is ignored with
# nocasematch, which bash 3.2 has, and no tool is looked up on PATH, which a hook may not have.
# B4 marks bash 4 or later; on bash 3.2 a read or a lookup takes a subshell instead.
B4=""
[ "${BASH_VERSINFO[0]:-0}" -ge 4 ] && B4=1
case "$OSTYPE" in msys*|cygwin*|win32*) WIN=1 ;; esac
# The store: $DESLOP_HOME, else <home>/.deslop, where home is the one Python's Path.home() reads:
# USERPROFILE, then HOMEDRIVE and HOMEPATH, on Windows; HOME elsewhere. Empty when that home is
# not set; then nothing below is skipped.
STORE=""
if [ -n "$DESLOP_HOME" ]; then
  STORE="$DESLOP_HOME"
elif [ -n "$WIN" ]; then
  if [ -n "${USERPROFILE+x}" ]; then
    [ -n "$USERPROFILE" ] && STORE="$USERPROFILE/.deslop"
  elif [ -n "$HOMEPATH" ]; then
    STORE="${HOMEDRIVE}${HOMEPATH}/.deslop"
  fi
elif [ -n "$HOME" ]; then
  STORE="$HOME/.deslop"
fi
CFG_FILE="$DESLOP_CONFIG"
[ -z "$CFG_FILE" ] && [ -n "$STORE" ] && CFG_FILE="$STORE/config.json"
[ -n "$WIN" ] && { STORE="${STORE//\\//}"; CFG_FILE="${CFG_FILE//\\//}"; }
if [ "$EVENT" = session ] && [ -n "$STORE" ] && [ ! -f "$STORE/proposals.json" ]; then
  exit 0
fi
odd() {  # $1 holds a byte outside printable ASCII, or a \u escape: Python reads it, not this shell
  local LC_ALL=C
  case "$1" in *'\u'*|*[![:print:][:space:]]*) return 0 ;; esac
  return 1
}
on() {  # an option value Python reads as on: 1, true, yes or on, any case, spaces around
  odd "$1" && return 0
  local v="$1" r=1
  v="${v#"${v%%[![:space:]]*}"}"
  v="${v%"${v##*[![:space:]]}"}"
  shopt -s nocasematch
  case "$v" in true|1|yes|on) r=0 ;; esac
  shopt -u nocasematch
  return $r
}
CFG="" CFG_ODD="" CFG_READ=""
cfg_read() {  # config.json's text in CFG, once; CFG_ODD when this shell cannot read it as Python does
  [ -n "$CFG_READ" ] && return 0
  CFG_READ=1
  [ -n "$CFG_FILE" ] || { CFG_ODD=1; return 0; }
  [ -f "$CFG_FILE" ] || return 0
  if [ -n "$B4" ]; then IFS= read -r -N 16777216 CFG <"$CFG_FILE"; else CFG=$(<"$CFG_FILE"); fi
  [ ${#CFG} -ge 16777216 ] && CFG_ODD=1
  odd "$CFG" && CFG_ODD=1
  return 0
}
cfg_on() {  # config.json names "$1": Python reads its value and decides
  cfg_read
  [ -n "$CFG_ODD" ] || [[ "$CFG" == *"\"$1\""* ]]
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
SEND_TOOLS_DEFAULT='(?i)^mcp__(?!(?:.*__)?(?:[a-z0-9]+[_-])?(?:get|list|read|search|fetch|find|query)[_-]).*(send|post|reply|publish|comment|message|forward|canvas)'
if [ "$EVENT" = pre ]; then
  # The hook JSON, read once with a builtin that reads in blocks: "read -N" (a subshell such as
  # $(cat) costs about 15 ms on Git Bash, "read -d ''" reads a pipe a byte at a time, and
  # /dev/stdin is not there when Claude Code starts bash).
  # A payload that fills the read is sent to Python whole, the rest of stdin after it. One with a
  # \u escape or a byte outside printable ASCII goes to Python too: it decodes "clip" and
  # reads look-alike letters, which this test cannot.
  IN="" BIG=""
  if [ -n "$B4" ]; then IFS= read -r -N 16777216 IN || true; else IN=$(command -p cat); fi
  [ ${#IN} -ge 16777216 ] && BIG=1
  clip=""
  shopt -s nocasematch
  case "$IN" in *set-clipboard*|*scb*|*clip*|*pbcopy*|*xclip*|*xsel*|*wl-copy*) clip=1 ;; esac
  shopt -u nocasematch
  if [ -z "$BIG" ] && [ -z "$clip" ] && ! odd "$IN"; then
    custom=""
    [ -n "${CLAUDE_PLUGIN_OPTION_SEND_TOOLS}" ] && [ "${CLAUDE_PLUGIN_OPTION_SEND_TOOLS}" != "$SEND_TOOLS_DEFAULT" ] && custom=1
    if [ -z "$custom" ]; then
      cfg_read
      { [ -n "$CFG_ODD" ] || [[ "$CFG" == *'"send_tools"'* ]]; } && custom=1
    fi
    re_tool='"tool_name"[[:space:]]*:[[:space:]]*"([^"]*)"'
    rest="$IN" seen="" through=""
    while [[ "$rest" =~ $re_tool ]]; do
      seen=1
      name="${BASH_REMATCH[1]}"
      rest="${rest#*"${BASH_REMATCH[0]}"}"
      case "$name" in Bash|PowerShell) continue ;; *\\*) through=1; break ;; esac
      [ -n "$custom" ] || [ -z "$name" ] && { through=1; break; }
      shopt -s nocasematch
      case "$name" in *send*|*post*|*reply*|*publish*|*comment*|*message*|*forward*|*canvas*) through=1 ;; esac
      shopt -u nocasematch
      [ -n "$through" ] && break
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
  if [ -n "$B4" ]; then
    p="${BASH_CMDS[$c]}"     # the path, read without starting a subshell
  else
    p=$(type -P "$c")
  fi
  case "$p" in *[Ww]indows[Aa]pps*) continue ;; esac
  PY=("$p"); break
done
py_ok() {  # $1 is a file named python, python3 or python3.N, with .exe or not
  [ -n "$1" ] && [ -f "$1" ] || return 1
  local b="${1//\\//}" re='^[Pp][Yy][Tt][Hh][Oo][Nn](3(\.[0-9]+)?)?(\.[Ee][Xx][Ee])?$'
  b="${b##*/}"
  [[ "$b" =~ $re ]]
}
if [ ${#PY[@]} -eq 0 ] && command -v py >/dev/null 2>&1; then
  # The py launcher adds a start of its own (about 10 ms) to every hook, so the Python it picks is
  # asked for once and its path kept in <store>/python-path, when the store folder exists. The
  # kept path is run only when it names a Python executable that is there; else it is asked again.
  cache=""
  [ -n "$STORE" ] && [ -d "$STORE" ] && cache="$STORE/python-path"
  pyexe=""
  [ -n "$cache" ] && [ -f "$cache" ] && IFS= read -r pyexe <"$cache"
  if ! py_ok "$pyexe"; then
    pyexe=$(py -3 -c 'import sys; print(sys.executable)' 2>/dev/null)
    pyexe="${pyexe%$'\r'}"
    py_ok "$pyexe" && [ -n "$cache" ] && { printf '%s\n' "$pyexe" >"$cache"; } 2>/dev/null
  fi
  if py_ok "$pyexe"; then PY=("$pyexe"); else PY=(py -3); fi
fi
if [ ${#PY[@]} -eq 0 ]; then
  echo "deslop: no Python 3 on PATH; the hook did nothing" >&2
  exit 0
fi
# -S: deslop needs no site packages, and skipping them saves a few ms a start. pre hands on the
# payload it read (a full read, then the rest of stdin); the other events pass stdin through.
export PYTHONDONTWRITEBYTECODE=1
set -- "${PY[@]}" -I -S "$ROOT/scripts/deslop.py" hook "$EVENT"
[ -n "$BIG" ] && { { printf '%s' "$IN"; cat; } | "$@"; exit $?; }
[ "$EVENT" = pre ] && exec "$@" <<<"$IN"
exec "$@"
