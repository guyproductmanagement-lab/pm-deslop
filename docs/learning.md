# The learning loop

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

The diff keeps only short voice edits. A change that touches a number, a name, an id or a path is content. So is any cut over four words. Two short edits a few words apart are both kept. An edit with changed words all around it is a rewrite and is skipped, and the skip line shows those words. `--add` also saves your version as accepted text.

How a correction becomes a rule:

- A phrase is 4 words at most
- It is not mostly stopwords: "so you can" is refused, since it would fire on ordinary writing
- A single word must be 4 letters or more
- A phrase whose only content word is a frequent English word ([rules/common-words.txt](../plugins/pm-deslop/rules/common-words.txt)), in any form, is refused: "use", "uses", "we use" or "the team"; give the phrase it sits in. Filler words people ban on purpose ("actually", "just", "honestly") are exempt, and two content words ("make sure", "moving forward") are specific enough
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

`learn review` prints one line per learned rule: hits, overrides, days to expiry (or "stated, does not expire" for a rule you stated) and the drop command. It also lists default rules with overrides and the bar they must meet; a major rule is proposed at that bar, not retired. It lists each phrase `learn diff` is still waiting on, and each one promote refused, with why. Upkeep runs once a day on its own: expiry, retirement, and moving old unused corrections to `corrections-archive-<YYYY>.jsonl`. A log line that does not parse moves, byte for byte, to `<file>.bad`, and a `learned.json` that does not parse is copied to `learned.json.bad-<hash>` before it is replaced. Writes take a lock file, `.lock`, so two runs at once do not lose a row. Nothing is deleted.

## Major rules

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
