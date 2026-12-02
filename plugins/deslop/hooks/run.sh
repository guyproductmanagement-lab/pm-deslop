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

HERE=$(cd "$(dirname "$0")" && pwd)
ROOT="${CLAUDE_PLUGIN_ROOT:-$HERE/..}"

# A Python 3.10+ that runs. On Windows, python3 and python are often Microsoft Store stubs that
# print "Python was not found", so probe each; py -3 is the Windows launcher.
PY=""
for c in python3 python "py -3"; do
  $c -c 'import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)' >/dev/null 2>&1 && { PY="$c"; break; }
done
if [ -z "$PY" ]; then
  echo "deslop: no Python 3.10+ on PATH; the hook did nothing" >&2
  exit 0
fi
PYTHONDONTWRITEBYTECODE=1 $PY -I "$ROOT/scripts/deslop.py" hook "$EVENT"
