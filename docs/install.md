# Install and uninstall

## Quickstart

Install the Claude Code plugin (Claude Code 2.1.292 or later):

```bash
claude plugin install pm-deslop --marketplace guyproductmanagement-lab/pm-deslop
```

Or try the CLI with no install.

Clone the repo, then, with Python 3.10 or later (`python3` on macOS and Linux, `py -3` on Windows), score the sample draft that ships with it:

```bash
git clone https://github.com/guyproductmanagement-lab/pm-deslop && cd pm-deslop
python3 plugins/pm-deslop/scripts/deslop.py score plugins/pm-deslop/examples/before.md     # macOS, Linux
py -3 plugins/pm-deslop/scripts/deslop.py score plugins/pm-deslop/examples/before.md       # Windows
```

Then check the sample rewrite against the draft and the notes its facts come from:

```bash
cd plugins/pm-deslop/examples
python3 ../scripts/deslop.py check after-final.md --before before.md --source ticket-notes.md     # macOS, Linux
py -3 ../scripts/deslop.py check after-final.md --before before.md --source ticket-notes.md       # Windows
```

On your own text, run the same commands with your file in place of `before.md`, and your original as `--before`.

`score` lists what reads as AI voice and gives a 0 to 100 score. `check --before` also checks the rewrite against the original. The defaults stay quiet on ordinary writing; [Opt-in rules](rules.md#opt-in-rules-and-the-strict-preset) turn on a stricter house style.

## Install

### As a Claude Code plugin

```bash
claude plugin install pm-deslop --marketplace guyproductmanagement-lab/pm-deslop
```

From a local clone or a fork, give the folder instead. Inside the clone, where the steps above leave you: `claude plugin install pm-deslop --marketplace ./`. From anywhere else, the clone's path works too, relative or absolute.

Inside a session, `/plugin marketplace add guyproductmanagement-lab/pm-deslop` and `/plugin install pm-deslop@pm-deslop` do the same. The plugin adds the `/deslop` skill and four hooks: `post`, `pre` and `stop` do nothing until you turn on `lint_hook` or `gate`, and `session` speaks only when a major rule waits for your answer (see [Major rules](learning.md#major-rules)).

Install may print "10 userConfig options not yet set". That is expected and safe to ignore: every option has a default, and the `post`, `pre` and `stop` hooks stay off until you turn them on. A hook that denies a send names the full path of `deslop.py` in the plugin folder, so you can run `check` without a clone.

### As a CLI

Clone the repo and run the script with Python 3.10 or later. It needs nothing else.

```bash
python3 plugins/pm-deslop/scripts/deslop.py draft.md     # macOS, Linux
py -3 plugins/pm-deslop/scripts/deslop.py draft.md       # Windows
```

On Windows, `python3` is often a Microsoft Store stub that prints "Python was not found"; `py -3` is the Python launcher that the python.org installer adds. Below, `deslop.py` means either command.

### Uninstall

```bash
claude plugin uninstall pm-deslop@pm-deslop
claude plugin marketplace remove pm-deslop
```

pm-deslop keeps its receipts, salt, corrections, learned rules and accepted text in `~/.deslop/` (or your `DESLOP_HOME`); delete that folder to remove them too. The CLI needs no uninstall: delete the clone.
