# pm-deslop

[![CI](https://github.com/guyproductmanagement-lab/pm-deslop/actions/workflows/ci.yml/badge.svg)](https://github.com/guyproductmanagement-lab/pm-deslop/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

pm-deslop strips the AI voice from your writing, learns from every edit what you'd never say, and catches hallucinations. Give it a draft and it flags the stock phrases, fixes the safe ones and checks the rewrite kept every fact and added none. It reads words, not meaning ([known gaps](docs/fact-checks.md)).

What it does for you:

- **Strips the AI voice.** Flags chatbot openers, filler and stock phrases, scores the text 0 to 100 and fixes the word swaps that cannot change meaning
- **Catches hallucinations.** Any number, name, date or link the rewrite dropped or made up stops it
- **Learns what you'd never say.** Your corrections and edits become rules, tested against your own writing first
- **Unlearns too.** Unused learned rules expire, and a rule you keep overriding retires or asks you first
- **Holds a message back.** With the send gate on, a send, a clipboard copy or the end of a turn waits until the text passes
- **Runs where you write.** A Claude Code plugin with a `/deslop` skill, or a CLI on its own: one folder of Python with no dependencies

## See it

```text
Before: Great question! In today's fast-paced world, every team needs reliable exports. The new nightly
        export for Brightwater Labs is not just faster, it's a game-changer: it finishes in 4 minutes ...
Score:  13 finding(s), score 42/100, FAIL
After:  The nightly export for Brightwater Labs now finishes in 4 minutes, down from 19.
Check:  every checked fact still present; "Five customers" where the notes say three is refused
```

Every command and its output: [docs/example.md](docs/example.md).

## Try it (5 minutes)

Needs Claude Code 2.1.292 or later for the plugin, or Python 3.10 or later and git for the CLI. Install the plugin:

```bash
claude plugin install pm-deslop --marketplace guyproductmanagement-lab/pm-deslop
```

Or score the sample draft with the CLI, no install (`py -3` in place of `python3` on Windows):

```bash
git clone https://github.com/guyproductmanagement-lab/pm-deslop && cd pm-deslop && python3 plugins/pm-deslop/scripts/deslop.py score plugins/pm-deslop/examples/before.md
```

In Claude Code, run `/deslop` on a draft; on its own, `deslop.py check draft.md --before original.md`.

Or let Claude do it: open Claude Code and say "install pm-deslop from https://github.com/guyproductmanagement-lab/pm-deslop using its docs/install.md".

## More

[Install](docs/install.md) · [How it works](docs/how-it-works.md) · [Example](docs/example.md) · [Rules](docs/rules.md) · [Config](docs/config.md) · [The gate](docs/gate.md) · [Learning](docs/learning.md) · [Fact checks](docs/fact-checks.md) · [Trust](docs/privacy.md) · [Tests](plugins/pm-deslop/tests/README.md) · [Credits](docs/credits.md)

MIT license, see [LICENSE](LICENSE). To add a rule or fix one, see [CONTRIBUTING.md](CONTRIBUTING.md).
