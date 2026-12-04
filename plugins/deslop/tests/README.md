# deslop tests

Plain `unittest`, standard library only. From the repo root:

```bash
python3 -B -I -m unittest discover -s plugins/deslop/tests -t plugins/deslop/tests   # macOS, Linux
py -3 -B -I -m unittest discover -s plugins/deslop/tests -t plugins/deslop/tests     # Windows
```

The full run takes about 90 seconds. `-B` keeps Python from writing `__pycache__` folders into the clone. Each file also runs alone, for example `python3 -B -I plugins/deslop/tests/test_learn.py` (`py -3 -B -I ...` on Windows).

Every test uses its own temp store: `DESLOP_HOME`, `HOME` and `USERPROFILE` point at a temp folder for the whole run, and any `CLAUDE_PLUGIN_OPTION_*` in your shell is cleared. Nothing in your home folder is read or written. All text in the tests and fixtures is invented.

## What they cover

- `test_lint.py`
  - Every rule has a bad example that fires and a good near miss that does not, from `fixtures.txt` and from each rule's `examples` in `rules/default.json`; a rule missing either fails the run
  - Every fixable rule has a fix example with the exact text it must produce, and a second fix changes nothing
  - Every term in a term table fires, and every exact swap fixes
  - Code, front matter, quotes, blockquotes, inline code and links are never flagged or changed; numbers, names and ids survive a fix; CRLF files keep their line endings
  - The score and the pass mark; user rule files that add, change, trim and switch off rules; allow lists; broken entries reported, not fatal
  - The CLI: exit codes, stdin, `--json`, `fix`, `--lines`, `--disable`, limits, refused code files; the hit log holds no text; `rules` lists the opt-in rules; no `__pycache__` is written beside the scripts
  - Defaults: the bullet-style rules are off; one rules-file line turns one on; the strict preset turns on all four and makes two em dashes an error; an unknown preset is reported; the project README raises no error and no opt-in rule
  - Stock AI phrases ("rapidly evolving data landscape", "We're thrilled to announce", "Thank you so much for reaching out", "It's a journey", "exciting updates") fire
  - The Vale export writes only patterns RE2 can run and lists the rest; learned phrases only with `--learned`
  - fix keeps every fact: on a set of fact-dense sentences, the fact set and every number are the same before and after; a sign-off that also asks for something stays; ranges stay ranges
  - Ordinary human writing ("In today's meeting", "As an AI researcher", "Let me know if you have any questions") raises no error; em dashes only warn by default; under the strict preset one em dash warns, and so does one pair around an aside, and two asides are an error
  - `human-prose.txt`: 51 ordinary sentences (meetings, markets, a CFO's question, "anything else I can do", "Hope this helps you ship", a pair of dashes around an aside, curly and straight apostrophes); none may raise an error, and the page must hold at least 40
  - A sign-off is an error only as its own sentence; "great question" only opens a sentence; a scene opener needs the world, not a market or a meeting
  - Stock AI text (comprehensive overview, frictionless, "It's not about X. It's about Y.") fails, and AI text with curly apostrophes fails the same way; each apostrophe rule fires on both forms
  - fix leaves a dash between two range words alone: quarters (`Q3`), months, weekdays, percents, prices and years
  - fix never makes a comma splice: a lone dash before a full clause becomes a semicolon, two dashes around an aside become commas, and a dash it cannot read is left alone
  - More stock AI phrasings ("Haulio is thrilled to announce", "which is a significant milestone", "Please don't hesitate to", "key takeaways from", "actionable insights", "Whether you are a startup or an enterprise", "We leverage") fire; `multi-sentence-bullet` counts two short sentences after a bold label
  - Support and announcement phrasings ("I completely understand your frustration", "Please note that", "If you have any other questions", "more important than ever", "a pivotal moment in our journey", "work smarter, not harder", ", enabling leaders to", "Rest assured", "Together, we can unlock new possibilities") fire, and near misses ("Note that", ", enabling faster reads") do not
  - Speed: 200 KB of spaces, tabs, letters, stops, em dashes, prose, "<" or "<!--" lints in under the bound
- `test_facts.py`
  - verify passes a clean cut and rejects each kind of lost fact; `--allow-drop`, the floor and `--grew`; the floor is off by default, and its rejection says how to pass a targeted edit (`--floor 0`)
  - An added negation is reported as ADDED, not as a lost fact; a rejected name prints the `--allow-drop` command for it
  - A scene opener is cut as a whole clause, so no word in it ("AI" in "In the age of AI") is a lost name, while a name after it still is; ordinary words at a sentence start ("Attendees") or in a Title Case title ("Scale") are not names, while a title name seen elsewhere, a list of people, a name with a name's shape (`GitHub`) and a `known_names` entry still are
  - The added-fact check flags an invented number, spelled-out count, date, name, id, percent and link, and a second source clears a flag
  - Swapped numbers, a changed noun after a number, a dropped or added negation, and a new name at a sentence start are flagged; verify counts small numbers and single names
  - One to one: each number is its own fact, so a count whose noun stands near another number of that value ("Three customers asked and two churned" swapped, "40 teams across 40 cities" with one 40 left), a labelled number in a table or a "Teams: 40" list, swaps between two nouns, and a count said twice with one copy left are all lost in verify alone; "Teams served: 40", "3 of the bugs", a table row to prose, "40-person" to "40 people" and "2 percentage points" pass
  - Other forms of one fact pass in both checks: a date in another format, "twenty-five" for 25, "One customer" for "1 customer", "third" for "3rd", "10 times" for "10x", "Version 2.1" for "v2.1" and back, "twenty-five percent" for "25%", "Budget: $120,000" for "The budget is $120,000."; the README's known false alarms ("all 40 of them", "a 2% drop" for "-2%") clear with `--allow-drop`, and an ordinal word on the cut side and a swap with no words of its own are not read
  - Number parts, in both checks: a sign ("-2%" to "2%", "+2%" to "-2%"), a direction ("down 2%" to "up 2%"), a bound ("at least 5", "up to 5", "4.2 or later") and a rate ("per month" to "per year", "per seat per month" to "per seat") changed or dropped is lost; the same part said another way ("down 2%" for "-2%", "5 or more" for "at least 5", "a month" or "monthly" for "per month", "Each run" for "per run") passes; a weak bound ("about 40", "talked about 3 bugs") may go
  - Swaps: two values or dates traded between two subjects ("Onboarding takes 14 days and security review takes 3 days", two list rows, two owners) are lost in verify and new in the added-fact check; the same values reworded with their subjects pass both
  - `deslop.py verify -h` and the other commands' `-h` print their usage
  - A time word ("this", "last", "next" quarter) counts nothing after a number but stays a subject word, so two values traded between this quarter and last quarter are lost
  - Counts: a number keeps what it counts, so "Three customers", "40 teams" or "2 points" cut is lost even when the same value stays with another noun ("3 bugs", "40 seats"), a currency ("$40") or a percent sign ("2%"); the same count said another way ("40 engineering teams", "rows moved: 4,212", "3 days" for "3 business days") passes; `--allow-drop "40"` waives "40 teams"
  - A sentence cut whole takes its negation unchecked ("The export was not fast." cut passes), as the README says; "Don't" at a sentence start is no name
  - Parity: a name cut anywhere is lost, a sentence start included ("Acme approved it"), and ordinary sentence starts ("However", "Customers", "Prior to") are not names; a name ending in -ly ("Ledgerly", "Kelly") at a sentence start is a name, an adverb ("Quickly", "Surprisingly") is not; a changed currency (`$`, `€`, `£`, cents, USD), glued unit (`16GB`, `5ms`) or version (`v3`) is lost in verify and new in the added-fact check; the same fact in other words (`5 dollars`, `16 GB`, `5s`, `1,200` for `1.2k`) passes; `3` and `three` are one fact
  - Negation: paraphrases that keep the meaning pass ("lacks SSO support", "is without", "unsupported", "fails to", "non-blocking"); a dropped one is still caught; `--allow-drop WORD` waives one in verify, in the added-fact check and in check
  - Subject negation: "Nothing on your end caused the charge" matches "was not caused by anything on your end", and "nobody", "no one" and "none" work the same way; dropping or adding one ("Nothing caused the charge" to "The bank caused the charge") is caught in verify and the added-fact check; `--allow-drop nothing` or `--allow-drop "no one"` waives it
  - Speed: verify, the added-fact check and fix on 200 KB of one long token, digits, dots, dotted digits, slashes, `WordWord`, commas, numbers with nouns, a letter and an em dash repeated, backticks, prose, and versions with bounds and date spans; it guards against a quadratic step, which takes minutes there, so each shape has a budget of 30 s, over seven times the slowest shape's 4 s on an idle desktop, and a loaded CI runner does not fail it
  - Words the linter tells you to cut ("Furthermore,", "Studies show", a scene opener) and common sentence openers ("Slower") are not lost names; a name a rule only passes over ("not just Acme") still is; no word a rule names in its own BAD example is ever a lost name
  - Name sets: two names warn, on one line or on two; a name in brackets after another (a gloss), quotes and code do not; bad sets are reported
- `test_regression.py`
  - Every rewrite case from every review so far, 1,204 of them, grouped by the review round that found them (round 2 to round 10, with each round's probes and its `check --source` alone pairs), each with its expected result: lost in verify and refused by check, passed by both, a listed gap that still passes, a listed false alarm that clears with its `--allow-drop` flag, or a `check --source` alone result. A change that flips any old case fails the suite
  - Rounds 2 and 3: PM rewrites that drop or swap a fact against ones that say the same facts in other words
  - Round 4: order in "from X to Y", subjects held by quarters, years, versions, percentiles and tiers, traded directions, names and table-row dates, and bounds ("and later", "a minimum of 3", "no more than 4") are lost; a year moved into a label, a table header word and the same facts reworded pass; the listed false alarms ("down from 19", "fixed 9", "3 bugs each") fail and clear with `--allow-drop`; `check --source` alone catches a swap whose subject is a version; `--allow-drop "-2%"` clears "a 2% drop" in both checks
  - Round 5: numbers traded between table rows labelled by a quarter, year, version, tier or percentile, values traded between two dates in one sentence, names traded between versions or years, and "improved" turned into "worsened" are lost; two changes per fact part (sign, unit, bound, rate, direction, order, subject, label, date, name) in a table and two in prose are each lost, and ten of them said another way pass; `check --source` alone catches a trade between labels, rows, dates, versions and years, and reports names traded between years as names
  - Round 6: time words that count nothing but name a subject, ids as row labels, one claim under "not" or "no"
  - Round 7: a value grid that changes one part (sign, bound, rate, direction, order, subject, label) of each kind of value (number, version, date, money, percent, id) and checks it is lost in verify and check, and new in `check --source` alone; versions with a bound ("version 6.4 or later", "at least v3.2", "Android 12+"), billing terms ("billed annually" to "billed monthly"), date bounds and spans ("on or before March 3", "until" to "from"), and an id's span end are lost; "Release 7.2.0" as "7.2.0", plan lines that open on "Increase", "Reduce" or "Headcount", a value that gains a noun, a noun left unsaid ("4 in H2"), "plan" in a label and "IE 11" pass
  - Round 8: quarter and half targets traded between Title Case rows ("Audit Logs", "Data Residency") in a table, a list, one sentence and with `check --source` alone; bounds said as "start at $49", "from $49", "before Q3", "before 2024", "below version 4.1" and "6.x or earlier" dropped are lost; names that hold a number ("SOC 2 Type II", "Office 365 E5", "Tier 2 Support") pass against themselves; a verb after a value ("$12K remains", "Deals over $75K need", "fell to 0.42% following"), a sentence opener the other text keeps ("Exports", "Seat count"), "3 days, down from 9" for "from 9 days to 3", "99.95% monthly uptime" for "per month", a range with its rate in a label line, "each key" for "per key" and "takes roughly an hour" after a version pass
  - Round 9: a row label on both sides with another value (a shared value, a year change such as "Q4 2026" to "Q1 2027", mixed units, "Variant A" and "Team A" rows, an "Us" pricing row, plan words in cells) is lost; values with different units traded between two subjects in prose are lost; percentiles, "twice a year", "when billed annually", "each calendar month", "Monthly burn:", weekday short forms ("Thu"), names holding a year-month, "Pre-2023" and "lower per seat" are read; ten whole documents pass against themselves
  - Round 10: two values traded with each other inside one "- Item: value" line ("- Churn: 2.1% in Q1, 1.7% in Q2"), inside one table cell, and in a table turned into such a list are lost; the same rows said honestly pass
- `test_invariants.py`
  - Runs over every text in `test_regression.py`, the README examples, `fixtures.txt`, `human-prose.txt` (whole and line by line) and `examples/`
  - Identity: each text against an identical copy of itself passes verify, the added-fact check, and check with `--before` and with `--source`
  - Every refusal has a way out: each token verify or the added-fact check prints (number, name, date, id, negation, swap), passed back as `--allow-drop`, clears it
  - A row is the subject of its values: for each table with distinct first cells, any two value cells of one column traded between rows, whatever their shape, are lost in verify and new in the added-fact check, with the first cells as written, in Title Case and in lower case, and as a "- Item: value" list when the labels hold a letter; besides the tables in the texts above, it runs over 16 generated tables with repeated values, year changes ("Q4 2026" to "Q1 2027", "H2 FY27" to "H1 FY28"), one-letter labels ("Variant A", "Team B"), priorities, due dates and mixed units
  - Two values of one row traded with each other are lost: for each row with two one-number value cells, in a "- Item: X in Q1, Y in Q2" line, in one table cell, and in a table turned into that list (65 trades over the texts above and the generated tables, which include quarter, half, month and year columns); the generated rows said honestly in each form pass
- `test_gate.py`
  - check writes a receipt only when every check passes; an edit voids it; normalised and line-by-line matching
  - The hooks, driven through `hooks/run.sh` the way Claude Code runs them; these skip when `bash` is not on `PATH`
  - Off by default; a send denied until checked, with the full path of `deslop.py` in the deny; short text and other tools pass; placeholders always denied; clipboard copies gated
  - Clipboard: a log, CSV, JSON or other non-prose file passes; a heredoc, here-string, echoed text or a variable set to one is the copied text; `sed`, `awk`, `head`, `tr`, `Select-Object` or `-replace` between a prose file and the clipboard is denied even with a receipt; a multi-line commit message that mentions `clip` is not a copy; a continued line is one command
  - Short fields next to a receipted field need a receipt; receipts are salted per store and hold no text; a legacy receipt that held text is rewritten as hashes on first read and keeps its age; an unsalted one is not read
  - The stop gate blocks and then lets go; the lint hook reports only changed lines; bad payloads never fail; the off switch works
  - Ways around the gate are closed: appended, dropped or reordered lines; "~~not~~"; "clip" in a commit message; copy then clip; quoted text piped to the clipboard; a send split over short fields; read tools; data files and a stop gate that blocked every turn
  - Receipts hold hashes, not text, and old ones are removed; check says when no fact check ran, and `require_facts` refuses such a receipt
  - An option at its default does not override `config.json`; `config.json` alone turns the gate on
- `test_learn.py`
  - One correction warns, a second or a stated rule makes an error; a learned pattern lints
  - A phrase a default rule catches as a whole is skipped, and a phrase that names a person is not filed as already caught
  - Phrases over 4 words, mostly stopwords, or a single short word, are refused; so is a frequent word in any form, alone or with stopwords ("uses", "we use", "the team"); filler words ("actually", "just") and two-word phrases can be learned
  - A new rule that fires on your accepted text is refused
  - Expiry, a hit that keeps a rule alive, and a stated rule that never expires; retirement by overrides, for learned and default rules; restore; drop; review
  - Review says what expire and retire really do: a stated rule shows no countdown, a major rule is "proposed", not "retires"; a phrase promote refused is listed as refused, never as waiting
  - `learn diff`: two kept texts make a warning, a third makes an error
  - The retirement bar: one accepted file proposes and retires nothing; hits and separate days are needed; diff counts only changed lines; restore does not retire again
  - Major rules: error-level defaults and rules marked `"major": true` are proposed, not retired; one proposal per rule, dropped below the bar; the notice line on `lint` and `check`; `learn retire` and `learn keep`, and keep resetting the count
  - The SessionStart hook, through `hooks/run.sh`: silent with no proposal, once per session, gone after keep
  - `learn diff` keeps voice edits, two of them a few words apart included, skips content, long cuts and rewrites (showing the changed words), needs two texts, and saves the kept text
  - `learn` with no command lists the commands
  - The ledger archive and hit-log rotation; bad lines kept in `.bad`, a broken `learned.json` backed up, the lock released
  - A torn last line in `corrections.jsonl` or `hits.jsonl` does not swallow the next row
