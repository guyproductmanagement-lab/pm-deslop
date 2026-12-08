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

## Example

An invented draft, `before.md`, one line in the file, wrapped here to fit:

```text
Great question! In today's fast-paced world, every team needs reliable exports. The new nightly
export for Brightwater Labs is not just faster, it's a game-changer: it finishes in 4 minutes,
down from 19, and writes 12,400 rows per run. It is worth noting that several customers asked
for it, highlighting the importance of speed. Additionally, the export utilizes the v2 API
&mdash; see https://example.test/export-v2. I hope this helps!
```

`deslop.py score before.md` finds 13 problems and scores it 42 out of 100. Eight of the 13 lines, with the `; try: ...` suggestion cut from each:

```text
before.md:1:1: error chatbot-opener: chatbot preamble: "Great question"
before.md:1:17: error scene-opener: opens on the state of the world; start with the point
before.md:1:125: warning negative-parallelism: 'not X, it's Y' frame: state the Y plainly, without the X it is set against: "is not just faster, it's"
before.md:1:262: warning vague-subject: unnamed subject: "several customers"
before.md:1:292: warning significance-tail: an -ing tail that claims significance without showing it: ", highlighting"
before.md:1:294: warning puffery: significance or legacy puffery: "highlighting the importance"
before.md:1:377: warning em-dash: em dash used as a break; use a comma, colon or full stop: "&mdash;" (fixable)
before.md:1:421: error chatbot-closer: chatbot sign-off: "I hope this helps" (fixable)
...
before.md: 13 finding(s): 3 error(s), 10 warning(s), 5 fixable with fix
before.md: score 42/100, FAIL (3 error-level finding(s))
```

An em dash is a warning at any count, so it never blocks a send on its own. The strict preset makes two or more in one text an error.

The rewrite, `after.md`. The count of customers is not in any source, so it is left as a gap:

```text
The nightly export for Brightwater Labs now finishes in 4 minutes, down from 19. It writes
12,400 rows per run through the v2 API (https://example.test/export-v2).
[NEED SPECIFIC: how many customers asked for it]
```

`deslop.py check after.md --before before.md --source ticket-notes.md` finds no checked fact lost or invented, but it refuses a receipt while the gap is open:

```text
PLACEHOLDER: a gap is still open: [NEED SPECIFIC: how many customers asked for it]
after.md:1:165: error placeholder: placeholder left in the text: "[NEED SPECIFIC: how many customers asked for it]"; try: fill it from a source, or cut the line
score 90/100 (1 finding(s), 34 words): FAIL, 1 error-level finding(s)
verify: words 68 -> 33, cut 51.5% (all text)
verify: prose words 68 -> 33, cut 51.5% (outside > lines and quotes; no cut floor set)
verify: PASSED: 51.5% out, every checked fact still present.
facts: CLEAN: every number, date, name, quote and id read in after.md is in one of the 2 source(s).
NO RECEIPT: fix what is listed above, then run check again.
```

The support notes say three customers asked. With "Three customers asked for it." in place of the gap, check passes and writes the receipt. Write "Five customers" instead, and check refuses: `facts: NEW ... number "Five"`. The files are in [plugins/pm-deslop/examples](plugins/pm-deslop/examples).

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

`score` lists what reads as AI voice and gives a 0 to 100 score. `check --before` also checks the rewrite against the original. The defaults stay quiet on ordinary writing; [Opt-in rules](#opt-in-rules-and-the-strict-preset) turn on a stricter house style.

## What it does

pm-deslop lints and scores prose, fixes the word swaps that cannot change meaning, and checks the rewrite's facts. It learns from your corrections and forgets the rules that stop earning their place. As a Claude Code plugin, it can also refuse to let a text leave the session until that exact text has passed. It is one folder of Python with no dependencies, so it runs alone as a CLI too.

What sets it apart from a banlist:

- The receipt, in both directions: a cut may not drop or change a number or version (with its sign, direction, bound, rate, currency, unit and what it counts), date, id, name, link, path or quote, or flip a negation; a rewrite may not add a fact that no source holds, or pair a number with another noun ("4 hours" where the source says "4 minutes")
- Moved values, flagged for a human under "CHECK THESE BY HAND": values, names or dates that may have traded subjects, rows or dates, an order turned in "from X to Y", and a row whose label now holds another value. A flag never blocks the receipt
- A send gate: `check` writes a receipt keyed by a hash of the text, and a hook holds a send, a clipboard copy or the end of a turn until the text has one
- A learning loop that unlearns: unused rules expire and overridden rules retire, and a new rule that fires on your own writing never goes live

The fact checks compare tokens, not meaning. A sentence cut whole with no number, name, date, id, version, link, path or quote in it is not checked, and a claim restated in other words gets past them. Every refusal prints the `--allow-drop` flags that clear it. [docs/fact-checks.md](docs/fact-checks.md) lists what each check reads, what blocks and what warns, the known false alarms and every known gap.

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

## Install

### As a Claude Code plugin

```bash
claude plugin install pm-deslop --marketplace guyproductmanagement-lab/pm-deslop
```

From a local clone or a fork, give the folder instead. Inside the clone, where the steps above leave you: `claude plugin install pm-deslop --marketplace ./`. From anywhere else, the clone's path works too, relative or absolute.

Inside a session, `/plugin marketplace add guyproductmanagement-lab/pm-deslop` and `/plugin install pm-deslop@pm-deslop` do the same. The plugin adds the `/deslop` skill and four hooks: `post`, `pre` and `stop` do nothing until you turn on `lint_hook` or `gate`, and `session` speaks only when a major rule waits for your answer (see Major rules).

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
| `deslop.py vale OUT_DIR [--learned]` | Export the phrase rules as a Vale style | 0 |
| `deslop.py learn ...` | The learning loop, below | |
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

## Rules

The default rules are in [plugins/pm-deslop/rules/default.json](plugins/pm-deslop/rules/default.json), each with a reason and examples that the tests run. Most are traced to the categories on Wikipedia's [Signs of AI writing](https://en.wikipedia.org/wiki/Wikipedia:Signs_of_AI_writing) page. That page warns that these are tendencies, not proof, so most rules are warnings.

| Rule | Level | Fixes | Catches |
| --- | --- | --- | --- |
| `em-dash` | warning; with the strict preset, error from 2 in one text, and a pair around one aside in one sentence counts as 1 | yes, between two words: a comma, or a semicolon before a full clause; not between range words (`Q3`, `5%`, `Jan`), and not where it cannot tell | em dashes and spaced en dashes used as a break; a spaced en dash after a number is a range and is not flagged |
| `chatbot-closer` | error when the sentence is only the sign-off, else warning | yes, deletes the sentence when it holds nothing else | "I hope this helps!", "Is there anything else I can help with?"; not "Hope this helps you ship by Friday" |
| `chatbot-opener` | error | | "Great question!" opening a sentence, "As an AI,", "As an AI language model", "As a large language model", "Let's delve" |
| `offer-menu` | error | | a closing offer of more work: "Would you like me to draft the email?", "Want me to add a chart?", "If you want, I can add a chart."; not "Would you like me to book the room?" |
| `refusal` | error | | "I'm sorry, but I can't help with that"; not "I'm sorry, but I can't refund an order older than 90 days" |
| `cutoff-disclaimer` | error | | "As of my last update", "my knowledge cutoff", "Up to my last training update" |
| `source-gap` | warning | | "While specific details are limited", "Based on available information", "not widely documented" |
| `ai-leak` | error | | `utm_source=chatgpt.com`, `oaicite` citation markers, even inside URLs |
| `placeholder` | error | | `[NEED SPECIFIC: ...]`, `[insert ...]`, `lorem ipsum` |
| `scene-opener` | error | | a paragraph that opens on the state of the world: "In today's fast-paced world", "In today's rapidly evolving data landscape", "In the age of AI", not "In today's meeting" or "In today's market the price of copper rose" |
| `sign-off` | warning | | "let me know if you", "feel free to reach out", "happy to help", "don't hesitate to contact" |
| `stock-opener` | warning | | "I'd be happy to", "Let's dive in", "Certainly.", "Sure! Here's", "I hope this email finds you well", "We're thrilled to announce", "Haulio is thrilled to announce", "We can't wait to show you", "Thank you so much for reaching out" |
| `filler` | warning | yes, where the swap is exact | "in order to", "due to the fact that", "utilize", "we leverage", "can leverage" |
| `throat-clearing` | warning | yes, when the lead-in ends in "that" | "It is worth noting that", "It's important to remember", "It is crucial to note that" |
| `signposting` | warning | yes, for three of them | "Additionally,", "Furthermore,", "Moreover,", "In other words,", "Simply put,", "That being said," at a sentence start |
| `hedge` | warning | yes, for "may potentially" | "arguably", "it seems that", "to some extent" |
| `curly-quote` | warning | yes | curly quotes pasted from a chat window |
| `summary-closer` | warning | | "In conclusion", "At the end of the day", "Overall," opening a sentence in the last paragraph |
| `ai-vocab` | warning | | "delve", "tapestry", "seamless", "frictionless", "plays a crucial role", "actionable insights", "unlock the full potential", "committed to ensuring", "delved", "garnered", "intricacies", "interplay", "bolstered", "showcased", "unveiling", "game changer", "evolving landscape", "serves as the", "aligns with our goals", "quietly shipped"; bare words people also write ("crucial", "key", "leverage") are in `ai-vocab-broad` |
| `intensifier` | warning | | "very", "really", "truly" |
| `sycophancy` | warning | | "You're absolutely right" |
| `negative-parallelism` | warning | | The "not X, it's Y" frame in any tense, with a comma, semicolon, full stop or dash between the halves: "It's not just X, it's Y", "It wasn't luck, it was preparation", "We don't sell software; we sell outcomes", "The problem isn't the price. The problem is the onboarding", "Not a bug. A feature.", "Less talk, more action.", "Outcomes, not features." A factual contrast with a name, code or number in it ("We don't support SAML; we support SCIM", "Free doesn't include SSO; Pro does") does not fire |
| `setup-phrase` | warning | | "The truth is", "Here's the thing", "The best part:", "Key takeaways:", "key takeaways from", "The catch:", "Let that sink in", "Here's the kicker", "Let's take a closer look", "Another important factor to consider" |
| `stacked-negation` | warning | | "No setup, no config, just results.", "No setup. No config." |
| `mic-drop` | warning | | "This matters.", "Full stop." as a sentence of their own |
| `rather-than` | warning; with the strict preset, each one | | two "Y rather than X" reframes within about 150 words |
| `rule-of-three` | warning; with the strict preset, each "X, Y, and Z" | | two "is X, Y, and Z" adjective triples within about 150 words; a list of things ("billing, exports, and SSO") does not fire |
| `qa-pair` | warning | | "The result? Faster triage." |
| `significance-tail` | warning | | ", highlighting its commitment to", ", ensuring every", ", contributing to", ", symbolizing" |
| `puffery` | warning | | "marks a significant milestone", "which is a significant milestone", "lasting legacy", "an important step forward", "plays a key role", "highlights the importance of", "paves the way", "setting the stage for", "an active social media presence" |
| `despite-challenges` | warning | | "Despite these challenges,", "faces several challenges" |
| `promo` | warning | | "groundbreaking", "world-class", "state-of-the-art", "exciting updates" |
| `upbeat-closer` | warning | | "The future looks bright", "Stay tuned", "It's a journey" |
| `false-range` | warning | | "everything from startups to enterprises", "Whether you are a startup or an enterprise" |
| `weasel` | warning | | "experts say", "studies show", "experts argue", "It is believed that" |
| `vague-quantifier` | warning | | "a number of", "numerous" |
| `vague-subject` | warning | | "several customers", "many teams" |
| `long-sentence` | warning | | prose sentences over 30 words |
| `long-bullet` | off (opt-in), warning | | bullets over 40 words |
| `compound-bullet` | off (opt-in), warning | | a bullet joined with ", and", ", so", ", which" |
| `multi-sentence-bullet` | off (opt-in), warning | | two full sentences (5 words or more each) in one bullet; a **bold label** is not counted as part of one |
| `bold-lead-ins` | off (opt-in), warning | | three or more lines that open with a **bold label** |
| `emoji-bullet` | warning | | a line that opens with an emoji |
| `emoji-heading` | warning | | an emoji in a heading |
| `template-heading` | warning | | "## Conclusion", "## Future Outlook", "## Challenges and Legacy" |
| `title-case-heading` | warning; with the strict preset, any Title Case heading of 4 words or more | | "## How We Built The New Export Flow", small words capitalised too |
| `section-rule` | warning; with the strict preset, any rule line in prose | | a `---` rule before two or more headings |
| `ai-vocab-broad` | off (opt-in), warning | | bare "crucial", "vital", "key", "leverage", "navigate", "landscape", "ensure", "insights", "journey", "deep dive", "notably" |
| `stock-phrase` | off (opt-in), warning | | "Firstly,", "At its core,", "Make no mistake,", "moreover", "elephant in the room" |
| `arrows` | off (opt-in), warning | | "Login → Settings → Export", box-drawing characters |
| `emoji-mid-line` | off (opt-in), warning | | an emoji inside a line of prose |
| `bold-spans` | off (opt-in), warning | | two or more **bold** spans in one sentence |
| `spaced-hyphen` | warning | | " - " standing in for a dash |
| `same-start` | warning | | three sentences in a row that open on one word |
| `even-length` | warning | | five or more sentences of nearly one length |
| `comment-template` | warning | | a reply of 150 words or fewer with three of: praise for one detail to open, a percent or "3x", "one thing I'm missing", a closing question; the swap test: would it fit under anyone's post? |
| `thin-text` | warning | | 120 words or more carrying fewer than 2 facts (numbers, names, dates, ids) per 100 words: the reader works harder than the writer did |
| `names` | warning, once you add name sets | | one thing called by two names (your name sets); `rules` lists it under its own heading until then |
| `learned:<phrase>` | either | | phrases you corrected |

Errors cost 10 points and warnings cost three. Four light rules cost one point: `intensifier`, `vague-quantifier`, `vague-subject` and, when on, `compound-bullet`. The cost is spread over the text, with 100 words as the floor: one error in a 100-word note costs 10 points, and in 1,000 words it costs 1.

An error blocks a send, so an error rule must not fire on ordinary human writing. Phrases people also write ("Let me know if you have any questions", "I'd be happy to review it", "As an AI researcher", "That was a great question from the CFO") are warnings or do not match. [tests/human-prose.txt](plugins/pm-deslop/tests/human-prose.txt) holds 51 such sentences, and the tests fail if any raises an error.

Rules match curly apostrophes as straight ones, so "Let’s delve" pasted from a chat window is caught like "Let's delve".

### Opt-in rules and the strict preset

The defaults flag what reads as AI voice and stay quiet on ordinary writing. A house style is opt-in:

- The four bullet rules (`long-bullet`, `compound-bullet`, `multi-sentence-bullet`, `bold-lead-ins`) are off. They encode one style of writing lists, not a sign of AI text
- `em-dash` is a warning at any count. Many writers use em dashes on purpose, so they never block a send by default
- The broad forms of the AI tells are off: bare words people also write (`ai-vocab-broad`), stock transitions (`stock-phrase`), arrows, emoji and bold spans inside a line, and each single triple, "rather than", Title Case heading and rule line. The defaults catch the narrow forms ("crucial role", two triples close together)

To turn all of that on, add one line to `~/.deslop/config.json`:

```json
{"presets": ["strict"]}
```

The strict preset, [rules/presets/strict.json](plugins/pm-deslop/rules/presets/strict.json), turns on the four bullet rules and the broad AI-tell rules. It flags each triple, "rather than", Title Case heading and rule line, not only repeated ones, and makes two em dashes an error. That also makes `em-dash` a major rule (see Major rules). To pick single rules instead, put one line per rule in `~/.deslop/rules.json`:

```json
{"rules": [{"name": "compound-bullet", "enabled": true}, {"name": "em-dash", "level": "error"}]}
```

`deslop.py rules` lists the rules that run, then the ones that are off by default.

### Your own rules

Put rules in `~/.deslop/rules.json`, or name more files in `rules_files` in the config, or pass `--rules FILE`. An entry with a new name adds a rule. An entry with an existing name changes it: fields replace, `terms` merge (a term set to `null` is removed), and `"enabled": false` switches it off. [examples/rules.json](plugins/pm-deslop/examples/rules.json):

```json
{
  "rules": [
    {"name": "house-words", "level": "warning", "message": "word our style guide bans",
     "terms": {"synergize": "=work together", "circle back": "follow up"}},
    {"name": "no-exclamation", "level": "warning", "message": "exclamation mark in a status update",
     "pattern": "(?<=\\w)!(?=\\s|$)", "flags": "m", "suggest": "a full stop"},
    {"name": "intensifier", "terms": {"really": null}},
    {"name": "long-sentence", "level": "error", "weight": 5},
    {"name": "qa-pair", "enabled": false}
  ]
}
```

A rule takes either `terms` (phrase: suggestion; a suggestion that starts with `=` is also the fix) or `pattern` (a Python regex, with `flags` from `imsx`). Optional fields: `level`, `weight`, `message`, `suggest`, `replace` (a fixed replacement), `allow` (regexes that clear a match), `scan: "raw"` (also look inside URLs and quotes), `error_from` (an error rule that is a warning until it fires this many times in one text), `pairs_per_sentence` (for `error_from`, two hits in one sentence count once), `error_only_alone` (an error only when the sentence holds nothing beyond the rule's `show` group, else a warning), `fold_quotes: false` (match curly apostrophes as written, not folded to straight ones), `major` (see Major rules), `why`, and `examples` with `bad`, `good` and `fix` lists. Whatever a rule's fix, `fix` never applies one that would drop a number or a capitalised word.

## Config

`~/.deslop/config.json` (move the folder with `DESLOP_HOME`, or point at another file with `DESLOP_CONFIG`). Every key is optional. [examples/config.json](plugins/pm-deslop/examples/config.json) has a full one.

| Key | Default | Meaning |
| --- | --- | --- |
| `pass_mark` | `80` | Score a text needs, with no error-level finding, to pass |
| `max_sentence`, `max_bullet` | `30`, `40` | Word limits |
| `disable` | `[]` | Rules to skip |
| `allow` | `{}` | `{"rule": ["regex"]}`: a match whose text matches is cleared |
| `rules_files` | `[]` | More rule files |
| `presets` | `[]` | Rule presets shipped in `rules/presets/`: `["strict"]` turns on the bullet rules and the broad AI-tell rules, and makes two em dashes an error |
| `names` | `[]` | Name sets: `{"canonical": "...", "aliases": ["..."], "case_sensitive": false, "note": "..."}` |
| `known_names` | `[]` | Names the fact checks count even at the start of a sentence |
| `floor` | `0` (off) | Percent of prose words a rewrite must cut. Set `15` for a house style where every pass must shorten the text; a targeted edit then needs `--floor 0` |
| `accepted_paths` | `[]` | Files or folders of your own writing, for the learning loop |
| `learn` | see below | `max_phrase_words` 4, `expire_days` 90, `retire_overrides` 3, `retire_rate` 0.5, `retire_min_hits` 10, `retire_min_days` 3, `window_days` 90, `major_levels` `["error"]` |
| `require_facts` | `false` | `check` writes a receipt only when a fact check ran (`--before` or `--source`), and the gate accepts only such receipts |
| `receipt_days` | `30` | Receipts older than this are removed when a new one is written, at most once a day |
| `gate`, `lint_hook`, `send_tools`, `gate_paths`, `min_words`, `stop_blocks`, `extensions` | | Hook settings, below |

In Claude Code, set the plugin options in `/config` or under `pluginConfigs["pm-deslop@pm-deslop"].options` in `settings.json`.

How plugin options and `config.json` combine: Claude Code hands options to the hooks as `CLAUDE_PLUGIN_OPTION_<KEY>`. An option at its default never overrides `config.json`: pm-deslop ignores an option whose value equals its default, and `config.json` decides that key. An option you set to anything else wins over `config.json`. To turn off what `config.json` turns on, change `config.json`.

| Option | Default | Meaning |
| --- | --- | --- |
| `lint_hook` | `false` | After each Write or Edit of a prose file, hand the findings on the changed lines to Claude. Never blocks |
| `gate` | `false` | Turn on the send gate and the stop gate |
| `send_tools` | `(?i)^mcp__(?!(?:.*__)?(?:[a-z0-9]+[_-])?(?:get\|list\|read\|search\|fetch\|find\|query)[_-]).*(send\|post\|reply\|publish\|comment\|message\|forward\|canvas)` | MCP tool names the gate treats as a send (send, post, reply, publish, comment, message, forward, canvas); a tool whose name opens on a read verb (get, list, read, search, fetch, find, query), after its service's name or not, is left out |
| `gate_paths` | empty | Prose files Claude writes here need a receipt before the turn ends. Empty, the stop gate holds no file; set `*/drafts/*` to hold every file under a `drafts/` folder |
| `min_words` | `20` | Shorter outbound text is not gated |
| `pass_mark`, `max_sentence_words`, `max_bullet_words`, `disable`, `extensions` | | As above. The option `max_sentence_words` sets the config key `max_sentence`, and `max_bullet_words` sets `max_bullet` |

## The gate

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

### Try a hook outside a session

The hooks read Claude Code's hook JSON on stdin. To see the gate work, feed `hooks/run.sh` a sample payload from the repo root, in bash (Git Bash on Windows):

```bash
echo '{"tool_name": "mcp__chat__send_message", "tool_input": {"text": "The nightly export now writes one file per table to the shared folder, and the finance team reads it each morning."}}' \
  | CLAUDE_PLUGIN_OPTION_GATE=true bash plugins/pm-deslop/hooks/run.sh pre
```

It prints a `"permissionDecision": "deny"` JSON line: the text has no receipt. Save the same text to `msg.md`, run `deslop.py check msg.md`, and run the command again: it prints nothing, which allows the send. The other events take `post` (a `Write` payload with `tool_input.file_path`), `stop` (a payload with `session_id`) and `session`. Set `DESLOP_HOME` to a scratch folder to keep the receipts out of `~/.deslop`.

## The learning loop

Everything lives in `~/.deslop/`:

- `corrections.jsonl`: what you corrected
- `learned.json`: the live rules
- `hits.jsonl` and `overrides.jsonl`: counts only, no text
- `proposals.json`: major rules waiting for your answer; absent when none waits
- `accepted/`: your own writing
- `receipts/`: one file per checked text, holding salted hashes and which checks ran, no plain text
- `salt`: a random key made once per store; every receipt hash is keyed with it, so a short line cannot be guessed back from its hash. A receipt from an older version that held the text is rewritten as hashes the first time it is read; one of unsalted hashes is not read, so that text needs check again

To learn from a correction you state: say Claude wrote "Let's touch base on Monday" and you replied "say talk instead of touch base". The skill then runs:

```bash
deslop.py learn add --phrase "touch base" --quote "say talk instead of touch base" --say "talk"
```

From then on, "touch base" in a draft is flagged, with "talk" as the word to use. That is one correction, so it makes a warning. Had you said "stop writing touch base", the quote states a rule, and the same command makes an error at once (see the list below).

To learn from an edit you make, compare Claude's draft with the version you kept:

```bash
deslop.py learn diff draft.md kept.md --add
```

The diff keeps only short voice edits. A change that touches a number, a name, an id or a path is content. So is any cut over four words. Two short edits a few words apart are both kept; an edit with changed words all around it is a rewrite and is skipped, and the skip line shows those words. `--add` also saves your version as accepted text.

How a correction becomes a rule:

- A phrase is 4 words at most
- It is not mostly stopwords: "so you can" is refused, since it would fire on ordinary writing
- A single word must be 4 letters or more
- A phrase whose only content word is a frequent English word ([rules/common-words.txt](plugins/pm-deslop/rules/common-words.txt)), in any form, is refused: "use", "uses", "we use" or "the team"; give the phrase it sits in. Filler words people ban on purpose ("actually", "just", "honestly") are exempt, and two content words ("make sure", "moving forward") are specific enough
- One correction makes a warning; a second with different words makes it an error
- A correction that states a rule is an error at once: `--rule`, or a quote with "never", "always", "stop using", "stop writing", "no more", "don't use" or "banned"
- A cut found by `learn diff` counts once two separate kept texts make it: two make a warning, and a third makes it an error. One kept text alone never makes a rule
- A phrase a default rule already catches as a whole is not added again; a rule that matches only one word of it, such as a name, does not count
- The new pattern must hit its test cases and miss the near misses (inline code, inside a longer word)
- It must not fire anywhere in your accepted text (`~/.deslop/accepted/` plus `accepted_paths`); if it does, it is refused with the file and line

How a rule leaves:

- Expiry: a learned rule with no hit and no new correction for 90 days expires; correct the phrase again and it comes back as a warning. A rule you stated ("never", "always", `--rule`) does not expire: it is quiet because it works
- Retirement: in 90 days, the rule fired 10 times or more, and you overrode it 3 or more times, at least half as often as it fired, on 3 or more separate days. Then it retires; a major rule is proposed instead, below
- An override is a rule firing on your accepted text, counted once per file however often it fires there, or one you record with `learn override --rule NAME`. With `learn diff --add`, only the lines you changed count
- So a new install, or one accepted essay full of em dashes, never retires or proposes anything
- Retirement applies to default rules too; `learn restore --rule NAME` brings one back and resets its overrides
- Drop: `learn drop --phrase "touch base"` removes a learned rule and holds it for good

`learn review` prints one line per learned rule: hits, overrides, days to expiry (or "stated, does not expire" for a rule you stated) and the drop command. It also lists default rules with overrides and the bar they must meet (a major rule is proposed at that bar, not retired), each phrase `learn diff` is still waiting on, and each one promote refused with why. Upkeep runs once a day on its own: expiry, retirement, and moving old unused corrections to `corrections-archive-<YYYY>.jsonl`. A log line that does not parse moves, byte for byte, to `<file>.bad`, and a `learned.json` that does not parse is copied to `learned.json.bad-<hash>` before it is replaced. Writes take a lock file, `.lock`, so two runs at once do not lose a row. Nothing is deleted.

### Major rules

A major rule never retires on its own. Major means:

- A default rule at a level in `learn.major_levels`, `["error"]` by default: `ai-leak`, `placeholder`, `chatbot-opener` and the other error rules, and `em-dash` under the strict preset
- Any rule, default or learned, that a rules file marks `"major": true`, such as `{"name": "learned:touch-base", "major": true}`
- `"major": false` in a rules file takes a default rule out

When a major rule meets the retirement bar, pm-deslop records a proposal instead: the rule, its overrides and hits, the window and the date it was first proposed. A second proposal for the same rule updates the first. A rule that falls below the bar drops out.

While a proposal waits, you hear about it:

- `learn review` and `learn maintain` list it first
- Every `lint` and `check` prints one line on stderr: `deslop: wants to turn off major rule chatbot-opener (overridden 5 times in 90 days). Run: deslop.py learn retire --rule chatbot-opener, or learn keep --rule chatbot-opener`
- In Claude Code, a SessionStart hook shows it once a session and tells Claude to ask you

Your answer:

- `learn retire --rule NAME` turns it off; `learn restore --rule NAME` brings it back
- `learn keep --rule NAME` keeps it and resets its override count, so it comes back only when new overrides meet the bar again

## Vale

`deslop.py vale styles/` writes a [Vale](https://vale.sh) style to `styles/Deslop/`, so editors that run Vale show the same phrase rules. Term tables export as tokens. Your learned phrases export too only with `--learned`, since a `styles/` folder is often committed to a repo. A pattern exports as raw regex when Vale's RE2 engine can run it. A pattern with a lookaround cannot, so it is skipped and listed, along with the structural rules. Then, in `.vale.ini`:

```ini
StylesPath = styles
[*.md]
BasedOnStyles = Deslop
```

## Trust

- pm-deslop reads the files you name, plus what a hook hands it: the file Claude just wrote, or the input of a send
- It writes only the files you pass to `fix` and its own folder, `~/.deslop/`; it writes no `__pycache__` beside its own scripts. A hook keeps compiled code in `~/.deslop/pycache/` (when that folder exists), so each hook skips compiling: its own scripts and the Python standard library modules it loads, since Python's cache folder setting covers the whole process; delete the folder at any time. On Windows, when only the `py` launcher finds Python, the hook keeps that Python's path in `python-path` in that folder (`~/.deslop/python-path`, or under `DESLOP_HOME`), once the folder exists, and later hooks run the Python that file names, so they skip the launcher. The hook runs that path only when it names a file called `python`, `python3` or `python3.N` (with `.exe` or not); any other path is not run, and the launcher is asked again
- The `pre` hook reads the tool call in bash first and starts Python only for a call that could be a send: a command that names a clipboard command, or a tool whose name holds a send word (any tool but Bash and PowerShell when you change `send_tools`). A call with a `\u` escape or a letter outside plain ASCII, or one over 16 MiB, always goes to Python
- The hook script reads the gate and lint options the way the Python code does: the same config file, the same home folder (`USERPROFILE` on Windows, `HOME` elsewhere) and any spelling of on (`true`, `"true"`, `1`, `"yes"`, `"on"`). When it cannot tell, it starts Python, which decides
- That folder holds receipts (salted hashes of each checked text and its lines, no plain text, removed after `receipt_days`), the salt, your accepted text, the corrections log, and counts with no text
- It makes no network calls; `plugin.json` declares an empty `network.hosts`. The Python code starts no other program. The hook script, `hooks/run.sh`, starts Python; on Windows, when only the launcher finds Python, it runs `py` once to learn that Python's path; and it runs `cat` to pass on a hook input over 16 MiB
- The hooks run with your user permissions and are not sandboxed
- Run `claude plugin validate` on the plugin folder to list them before you install

## Tests

```bash
python3 -B -I plugins/pm-deslop/tests/run.py                       # macOS, Linux: about 15 s
py -3 -B -I plugins/pm-deslop/tests/run.py                         # Windows
DESLOP_FULL_TESTS=1 python3 -B -I plugins/pm-deslop/tests/run.py   # the full run CI does: about 40 s
claude plugin validate --strict .
claude plugin validate --strict plugins/pm-deslop
```

The default run keeps a sample of the heavy end-to-end checks; the full run does every one of them. Times are for an 8-core desktop. See [plugins/pm-deslop/tests/README.md](plugins/pm-deslop/tests/README.md) for what they cover.

## Credits

- [Wikipedia: Signs of AI writing](https://en.wikipedia.org/wiki/Wikipedia:Signs_of_AI_writing): the taxonomy most rules trace to
- [Vale](https://github.com/vale-cli/vale): the style format pm-deslop exports to
- [slop-guard](https://github.com/eric-tramel/slop-guard) and [Zero Slop](https://github.com/manavmishra/ZeroSlop): their 0 to 100 scores with a threshold set the bar this meets

## License

MIT. See [LICENSE](LICENSE).
