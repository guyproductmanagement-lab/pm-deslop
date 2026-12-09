# How it works

## What it does

pm-deslop lints and scores prose, fixes the word swaps that cannot change meaning, and checks the rewrite's facts. It learns from your corrections and forgets the rules that stop earning their place. As a Claude Code plugin, it can also refuse to let a text leave the session until that exact text has passed. It is one folder of Python with no dependencies, so it runs alone as a CLI too.

What sets it apart from a banlist:

- The receipt, in both directions: a cut may not drop or change a number or version (with its sign, direction, bound, rate, currency, unit and what it counts), date, id, name, link, path or quote, or flip a negation; a rewrite may not add a fact that no source holds, or pair a number with another noun ("4 hours" where the source says "4 minutes")
- Moved values, flagged for a human under "CHECK THESE BY HAND": values, names or dates that may have traded subjects, rows or dates, an order turned in "from X to Y", and a row whose label now holds another value. A flag never blocks the receipt
- A send gate: `check` writes a receipt keyed by a hash of the text, and a hook holds a send, a clipboard copy or the end of a turn until the text has one
- A learning loop that unlearns: unused rules expire and overridden rules retire, and a new rule that fires on your own writing never goes live

The fact checks compare tokens, not meaning. A sentence cut whole with no number, name, date, id, version, link, path or quote in it is not checked, and a claim restated in other words gets past them. Every refusal prints the `--allow-drop` flags that clear it. [docs/fact-checks.md](fact-checks.md) lists what each check reads, what blocks and what warns, the known false alarms and every known gap.

## The pipeline

1. `deslop.py fix` applies only swaps that cannot change what a sentence says: "in order to" becomes "to", and an em dash between two words becomes a comma, or a semicolon when a full clause follows it ("the delay; we know"), so the fix never makes a comma splice. A dash it cannot read is left to you. A fix that would drop a number or a capitalised word is skipped and left to you, so a sign-off sentence that also asks for "the 3 EU regions by Friday" stays.
2. `deslop.py lint` flags what needs a person or a fact (a vague count, a long sentence, a sales word) and never rewrites it; a tool that guessed the real count would be inventing it.
3. You, or Claude, tighten the text by hand.
4. `deslop.py verify before after` checks that the cut kept every fact it reads (see above for what it reads and misses). A dropped fact is reported as LOST, and an added negation ("not refunded") as ADDED. A value that may have moved to another subject, row or date is listed under CHECK THESE BY HAND for you to read; it does not fail the run. With a cut floor set (off by default), it also proves the prose shrank by that much.
5. `deslop.py facts rewrite source...` flags each fact it reads in the rewrite that none of the sources hold, and lists a source's value that may stand with another subject here under CHECK THESE BY HAND, without failing.
6. `deslop.py names` flags one thing called by two names, from name sets in your config, on the same line or on different lines. Only a name in brackets right after another, "BS (the Billing Service)", is a gloss and does not count.
7. The score spreads each finding's weight over the text's length; a text passes at the pass mark (80 by default) with no error-level finding. So a text with only warnings can pass: a pass means no blocker, not that no stock phrase is left.
8. `deslop.py check` runs all of the above and writes a receipt when everything passes.
9. With the plugin's `gate` option on, hooks hold a send or the end of a turn until the text has a receipt.
10. Your corrections become rules; your overrides retire them.

What is never checked or changed: fenced code, YAML front matter, inline code, link targets, URLs, `>` blockquote lines and the words inside double quotes. Quoted text is somebody's own words.

## Commands

| Command | What it does | Exit |
| --- | --- | --- |
| `deslop.py [lint] FILE...` | Findings, one per line. No file or `-` reads stdin | 0 clean, 1 findings |
| `deslop.py fix FILE...` | Apply the safe fixes in place (stdin to stdout), report the rest | 0 clean, 1 findings |
| `deslop.py score FILE [--pass-mark N]` | Findings plus the 0 to 100 score | 0 pass, 1 fail |
| `deslop.py verify BEFORE AFTER` | Checked facts survived, and the prose shrank by the floor when one is set; moved values listed to check by hand | 0 pass, 1 fact lost or changed, 2 cut under the floor |
| `deslop.py facts REWRITE SOURCE... [--names A,B] [--allow-drop TOKEN]` | Facts in the rewrite that no source holds; moved values listed to check by hand | 0 clean, 1 new facts |
| `deslop.py names FILE` | One thing called by two names | 0 clean, 1 mixed |
| `deslop.py check FILE` | Every check; a receipt when all pass | 0 receipt, 1 no receipt |
| `deslop.py receipt FILE` | Does this exact text have a receipt? | 0 yes, 1 no |
| `deslop.py rules [--json]` | Every rule that runs, with level, weight and whether it fixes | 0 |
| `deslop.py vale OUT_DIR [--style NAME] [--learned]` | Export the phrase rules as a Vale style | 0 |
| `deslop.py learn ...` | [The learning loop](learning.md) | |
| `deslop.py --version` | The plugin version, read from `plugin.json` | 0 |

Lint options: `--json`, `--fix`, `--score`, `--pass-mark N`, `--max-sentence N`, `--max-bullet N`, `--disable a,b`, `--lines 3,7-12`, `--format md|html`, `--rules FILE`, `--no-learned`, `--no-record`, `--store DIR`.

Check options:

- `--before FILE` runs verify and the added-fact check against the draft
- `--source FILE` adds a source for the added-fact check; repeat it for each file
- With neither, no fact check runs: check prints `facts: NOT RUN` and marks the receipt lint only. Set `require_facts` to refuse such a receipt
- `--allow-drop "<exact fact>"` lets one fact go on purpose and lists it. For a negation you changed on purpose, give the word (`--allow-drop support`): it clears that negation in both fact checks
- `--grew "<why>"` skips the floor when you asked for more content
- `--floor N` and `--pass-mark N` override the config. The floor is off (`0`) by default; set `"floor": 15` in `config.json` if every pass must shorten the text. With a floor on, a targeted edit you asked for (one phrase swapped) still passes with `--floor 0`; never cut text you were not asked to cut just to clear the floor

For CI or a pre-commit hook, `deslop.py score --pass-mark 85 docs/*.md` exits 1 when any file fails.
