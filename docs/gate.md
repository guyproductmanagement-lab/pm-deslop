# The gate

With `gate` on, a send needs a receipt:

- Before an MCP tool that matches `send_tools` runs, every string in its input of `min_words` or more needs a receipt. The hook sees only Bash, PowerShell and `mcp__` tools, so `send_tools` cannot name any other tool
- A send split over several fields is judged as a whole: when its fields add up to `min_words`, each field of two words or more needs a receipt, so "Wire money now" next to a checked text is denied
- A clipboard copy in Bash or PowerShell (`pbcopy`, `clip`, `xclip`, `xsel`, `wl-copy`, `scb`, `Set-Clipboard` as a command, not as a word in a message) is held to the same test
  - So is a copy in a subshell (`(clip < draft.md)`), by a quoted or full path (`"clip"`, `/c/Windows/System32/clip.exe`), to `/dev/clipboard`, or inside a shell started with a command string (`powershell -c "Get-Content d.md | Set-Clipboard"`, `bash -c '...'`); so are `tee`, `cp` and `dd of=` to `/dev/clipboard`, `env`, `command`, `nohup` or `time` before the clipboard command, and `[Windows.Forms.Clipboard]::SetText`
  - A path may have spaces, quoted or escaped (`"My Drafts/note.md"`, `My\ Drafts/note.md`), start with `$PWD`, `$HOME` or `~`, or be read after a `cd`, `pushd` or `Set-Location` earlier in the command; a path through another variable, or after a folder change the hook cannot follow (`cd $DIR`, `popd`), is denied, since the hook cannot tell which file it is
  - The text is what reaches the clipboard: every prose file (`extensions`) the copy reads, a heredoc or here-string, a quoted or echoed text, and a variable set to one of these earlier in the command. A copy of a log, CSV or JSON file is not gated
- The command is read outside quotes and heredoc bodies, so a multi-line commit message that mentions `clip` is not a copy
- A copy that passes prose through another command first (`sed`, `awk`, `head`, `Select-Object`, `-replace`) is denied, since what is copied is not what was checked: copy the checked file directly
- A copy of a file the same command writes first (`cp a.md b.txt; clip < b.txt`), or of one that does not exist yet, is denied, since the hook cannot see what will be copied
- Text that still holds a `[NEED SPECIFIC` gap is always denied

The end of a turn can need one too. When Claude stops, every prose file (`extensions`) it wrote this session under `gate_paths` needs a receipt for its current text. `gate_paths` is empty by default, so this stop gate holds nothing until you name a folder. If you keep drafts in a `drafts/` folder, `"gate_paths": ["*/drafts/*"]` in `config.json` holds every one until it passes. The stop gate blocks at most 3 times in a row. Then it lets the turn end with a warning and stops tracking those files until Claude writes them again, so it can never trap a session or block every later turn.

A text matches a receipt when it is the same after markdown marks, list markers, curly quotes and spacing are folded. It also matches when its lines, all of them, are an unbroken run of one receipted text in the same order: a section of a checked draft passes, but a line added, a line taken from the middle or a reordering does not.

The gate is a guard against mistakes, not a security boundary. Text built another way, such as a script's output piped to the clipboard, is not seen, and neither are these rarer copies: a brace group (`{ clip; } < f`), a file descriptor opened on the device (`exec 3>/dev/clipboard`), a clipboard command spelled in pieces (`c''lip`, `cl\ip`) or held in a variable (`$CL < f`), and a copy from another language (`python -c "import pyperclip; ..."`).

`DESLOP_GATE_OFF=1` turns the gate off for a session. A hook that hits an error lets the action through and says so on stderr.

## Try a hook outside a session

The hooks read Claude Code's hook JSON on stdin. To see the gate work, feed `hooks/run.sh` a sample payload from the repo root, in bash (Git Bash on Windows):

```bash
echo '{"tool_name": "mcp__chat__send_message", "tool_input": {"text": "The nightly export now writes one file per table to the shared folder, and the finance team reads it each morning."}}' \
  | CLAUDE_PLUGIN_OPTION_GATE=true bash plugins/pm-deslop/hooks/run.sh pre
```

It prints a `"permissionDecision": "deny"` JSON line: the text has no receipt. Save the same text to `msg.md`, run `deslop.py check msg.md`, and run the command again: it prints nothing, which allows the send. The other events take `post` (a `Write` payload with `tool_input.file_path`), `stop` (a payload with `session_id`) and `session`. Set `DESLOP_HOME` to a scratch folder to keep the receipts out of `~/.deslop`.
