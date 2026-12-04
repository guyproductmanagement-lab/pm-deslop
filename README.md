# deslop

[![CI](https://github.com/guyproductmanagement-lab/deslop/actions/workflows/ci.yml/badge.svg)](https://github.com/guyproductmanagement-lab/deslop/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

deslop cuts AI voice from text and checks the rewrite's facts. The receipt proves every fact is still there and nothing new was invented; moved values are flagged for a human, best effort, with the known gaps listed. A fact is a number with its sign, unit, bound and rate, or a name, date, id, version, link, path or quote. It reads words, not meaning; [What it does](#what-it-does) lists the known gaps. A send gate holds the text until that exact text has a receipt.

## Example

An invented draft, `before.md`, one line in the file, wrapped here to fit:

```text
Great question! In today's fast-paced world, every team needs reliable exports. The new nightly
export for Brightwater Labs is not just faster, it's a game-changer: it finishes in 4 minutes,
down from 19, and writes 12,400 rows per run. It is worth noting that several customers asked
for it, highlighting the importance of speed. Additionally, the export utilizes the v2 API
&mdash; see https://example.test/export-v2. I hope this helps!
```

`deslop.py score before.md` finds 12 problems and scores it 45 out of 100. Seven of the 12 lines, with the `; try: ...` suggestion cut from each:

```text
before.md:1:1: error chatbot-opener: chatbot preamble: "Great question"
before.md:1:17: error scene-opener: opens on the state of the world; start with the point
before.md:1:125: warning negative-parallelism: 'not X, it's Y' frame: state the Y plainly, without the X it is set against: "is not just faster, it's"
before.md:1:262: warning vague-subject: unnamed subject: "several customers"
before.md:1:292: warning significance-tail: an -ing tail that claims significance without showing it: ", highlighting"
before.md:1:377: warning em-dash: em dash used as a break; use a comma, colon or full stop: "&mdash;" (fixable)
before.md:1:421: error chatbot-closer: chatbot sign-off: "I hope this helps" (fixable)
...
before.md: 12 finding(s): 3 error(s), 9 warning(s), 5 fixable with fix
before.md: score 45/100, FAIL (3 error-level finding(s))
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

The support notes say three customers asked. With "Three customers asked for it." in place of the gap, check passes and writes the receipt. Write "Five customers" instead, and check refuses: `facts: NEW ... number "Five"`. The files are in [plugins/deslop/examples](plugins/deslop/examples).

## Quickstart

Install the Claude Code plugin (Claude Code 2.1.292 or later):

```bash
claude plugin install deslop --marketplace guyproductmanagement-lab/deslop
```

Or try the CLI with no install.

Clone the repo, then, with Python 3.10 or later (`python3` on macOS and Linux, `py -3` on Windows), score the sample draft that ships with it:

```bash
git clone https://github.com/guyproductmanagement-lab/deslop && cd deslop
python3 plugins/deslop/scripts/deslop.py score plugins/deslop/examples/before.md     # macOS, Linux
py -3 plugins/deslop/scripts/deslop.py score plugins/deslop/examples/before.md       # Windows
```

Then check the sample rewrite against the draft and the notes its facts come from:

```bash
cd plugins/deslop/examples
python3 ../scripts/deslop.py check after-final.md --before before.md --source ticket-notes.md     # macOS, Linux
py -3 ../scripts/deslop.py check after-final.md --before before.md --source ticket-notes.md       # Windows
```

On your own text, run the same commands with your file in place of `before.md`, and your original as `--before`.

`score` lists what reads as AI voice and gives a 0 to 100 score. `check --before` also checks the rewrite against the original. The receipt proves every fact is still there and nothing new was invented; moved values are flagged for a human, best effort, with the known gaps listed. The defaults stay quiet on ordinary writing; [Opt-in rules](#opt-in-rules-and-the-strict-preset) turn on a stricter house style.

## What it does

deslop cuts AI voice from text and checks the facts of the rewrite. It lints and scores prose, fixes the word swaps that cannot change meaning, and checks the rewrite's facts. The receipt proves every fact is still there and nothing new was invented; moved values are flagged for a human, best effort, with the known gaps listed. A fact is a number with its sign, unit, bound and rate, or a name, date, id, version, link, path or quote. It reads words, not meaning; the gaps it knows of are listed below. It learns from your corrections and forgets the rules that stop earning their place. As a Claude Code plugin, it can also refuse to let a text leave the session until that exact text has passed.

It is one folder of Python with no dependencies, so it runs alone as a CLI too.

What sets it apart from a banlist:

- The receipt, in both directions: a cut may not drop or change a number or version (with its sign, direction, bound, rate, currency, unit and what it counts), date (with its bound and its end of a span), id, name, link, path or quote, or flip a negation; a rewrite may not add a fact that no source holds, or pair a number or version with another noun ("4 hours" where the source says "4 minutes"), sign, direction, bound or rate
- Moved values, flagged for a human under "CHECK THESE BY HAND" in `verify`, `facts` and `check`: values, names or dates that may have traded subjects, rows or dates, an order turned in "from X to Y", and a row whose label now holds another value. Best effort, with the known gaps listed below; a flag never blocks the receipt and never needs `--allow-drop`
- A send gate: `check` writes a receipt keyed by a hash of the text
- A hook holds a send, a clipboard copy or the end of a turn until the text has that receipt
- A learning loop that unlearns: unused rules expire and overridden rules retire
- A new rule that fires on your own writing never goes live

The fact checks compare tokens, not meaning. They see:

- Numbers with their sign, direction, bound, rate, order, currency, unit, what they count and what they are said of (`-2%` is not `2%`, `up 5%` is not `down 5%`, `at least 5` is not `5`, `from 31% to 38%` is not `from 38% to 31%`, `$49 a month` is not `$49 a year`, `$5` is not `5 cents`, `16GB` is not `16MB`, `40 teams` is not `40 seats`, `3` is `three`, `25%` is `twenty-five percent`)
- Dates in any form (`March 3, 2026` is `2026-03-03`) with their bound and their end of a span (`before March 3` is not `after March 3`, `on or before March 3` is not `March 3`, `from March 3 to March 10` is not `from March 10 to March 3`; "by", "until", "through" and "since" are weak bounds that may go, as in "ships by March 3" for "ships March 3"; a quarter, half or year standing alone has its bound too: `before Q3` is not `in Q3`, `before 2024` is not `in 2024`)
- Ids with their end of a span (`from ENG-2041 to ENG-2056`)
- Versions, read as numbers labelled "version" with every part a number has (`version 6.4 or later` is not `version 6.4`, `at least v3.2` is not `v3.2`, `from version 6.3 to 6.4` is not `from 6.4 to 6.3`; `v3` is `Version 3`, `Release 7.2.0` is `7.2.0`, and a release number of three parts or more is a version without the word: `version 4.8.1` is `4.8.1`)
- Links, paths, quotes and names
- Negation ("not", "never", "no", "lacks", "without", "fails to", "unsupported"; "No EU launch" negates "launch", as "will not launch" does, and "No SAML login this quarter" keeps "We will not ship SAML login this quarter": a word the other side holds under a negation of the same claim is no flip)

"Nothing", "nobody", "no one" and "none" negate the rest of their clause, so "Nothing on your end caused the charge" matches "The charge was not caused by anything on your end". A negation is checked for a flip: "does not support SSO" turned into "supports SSO".

A sentence cut whole, with no number, name, date, id, version, link, path or quote in it, is not checked, and its negation goes with it: cutting "The export was not fast." passes. A claim restated in other words, or a changed verb with no number or negation on it, gets past them too.

Each number is one fact, matched one to one: "40 teams across 40 cities" needs two 40s, and a count said twice needs both copies. What a number counts is the noun after it ("40 teams", "3 of the bugs", "the 40-person team"; a time word such as "last month" counts nothing, though "this quarter" and "last quarter" are still two subjects; a verb counts nothing either: "$12K remains", "Deals over $75K need VP approval", "fell to 0.42% following the patch", "3.9 adds audit logs"; in "99.95% monthly uptime" the noun is "uptime" and "monthly" is the rate), or, with none, its label: a table row's whole first cell, digits and all ("Q1 2026", "Tier 1", "4.2", "p99"), with its column's header ("| Plan | Projects |" over "| Starter | 3 |" is "3 projects"), or the words before a colon, right before the number ("Teams: 40") or at the start of its line ("Deals closed: 14 in 2025, 31 in 2026").

A number right after a product name is its version: "iOS 15 support" is "support for iOS 15". The products are a fixed list of common ones (Android, Windows, Chrome, Safari, Firefox, Edge, IE, Internet Explorer, Opera, Python, Postgres and others) plus any camel-case name (`iOS`, `macOS`, `jQuery`); a number after any other product counts the word after it, so "Acme 11 support" cut to "Acme 11" is a lost count. A number right after "Tier", "Phase", "Step", "Sprint", "Wave", "Level", "Stage", "Milestone" or "Release" is part of that name and counts nothing: "Tier 2 includes Slack alerts" is "Slack alerts come with Tier 2"; "Release" before a dotted number makes it a version ("Release 7.2.0 adds audit logs" is "7.2.0 adds audit logs").

A number keeps a count of the same noun only, never one that merely stands near it, so "Three customers asked and two churned" turned into "Two customers asked and three churned" is two lost facts.

A "Label: N" line and a sentence holding the label's words say the same number ("Budget: $120,000" and "The budget is $120,000."), as do a table cell and a line whose label holds the cell's row and column header, other words allowed between them ("| Business | 99.9% |" under "| Plan | Uptime SLA |" and "Business plan uptime SLA: 99.9%").

A number with no noun, label, unit or rate that gains a noun keeps it when it is the only copy of that value on both sides ("from 22% to 35%" and "22% to 35% of teams"), and a number with no noun right after one with a noun in its sentence counts that noun, unsaid ("6 engineers in H1, 4 in H2" is "6 engineers in H1 and 4 engineers in H2").

A number also holds the words that change its meaning while its digits stay:

- Its sign (`-2%`, `+2%`, `±2%`, "minus 3"; a minus may become a down word, "down 2%")
- A direction when both sides state one ("down 2%" is not "up 2%"; up: "up", "rose", "grew", "gained", "increased", "climbed", "jumped", "raised", "boosted", "doubled", "tripled", "expanded"; down: "down", "fell", "dropped", "decreased", "declined", "shrank", "slid", "dipped", "reduced", "cut", "lowered", "halved", "slashed", "trimmed"; and "improved" is not "worsened", "regressed" or "degraded", though either may be said as up or down)
- A bound ("at least 5", "up to 5", "more than 40", "no more than 4", "a minimum of 3", "roughly 40", "4.2 or later", "iOS 17 and later", "prior to 2.0", "10+", "6.x or earlier", "start at $49" and a lone "from $49" (the lowest price); "about", "around", "over", "under", "above" and "below" count only against another bound, since they are often other words, as in "talked about 3 bugs", except before a percent, an amount or a version: "under 2%" is not "2%", "below version 4.1" is not "on version 4.1")
- A rate ("per seat per month"; "a month", "/month" and "monthly" are "per month"; a billing term after a comma is part of the rate, so "$29 per seat per month, billed annually" is not "..., billed monthly" or "$29 per seat per month", and "$348 per seat, billed annually" is "$348 per seat per year"; "when billed annually" and "if billed annually" are billing terms too, "each calendar month" is "per month", and a label with a period word gives an amount or percent its rate, so "Monthly burn: $1.1M" is "$1.1M per month")
- A comparison word ("lower", "less", "cheaper", "fewer", "smaller" are down; "higher", "more", "greater", "larger", "bigger" are up; "$5 lower per seat" is not "$5 higher")
- A direction noun after a percent ("6% growth" is up, "a 2% drop" is down, so "a 2% drop" may stand for "-2%")

That is all the receipt reads of a number.

What blocks the receipt:

- A number, version, date, id, name, link, path or quote the cut drops or changes, read as above
- A fact the rewrite adds that no source holds, or a number or version paired with another noun, sign, direction, bound or rate
- A flipped negation: a word stated on one side and negated on the other ("SSO is included" for "SSO is not included"); a negation traded between two subjects, each clause told apart by its own words ("SSO is not included in Team, audit logs are included" turned into "SSO is included in Team, audit logs are not"); and a yes/no cell turned around
- A yes/no cell: a cell that says "No", "Not included", "None", "Not available", "-" or a cross mark reads as its column header without its row label, and "Yes", "Included", "Available" or a check mark as with it, so "| SSO | No |" under "| Feature | Team |" turned into "| SSO | Yes |", or into the prose "Team includes SSO", is refused, while "Team includes SCIM but not SSO" passes
- A "- SSO: No" or "SSO: No" line reads the same way, and a negation traded between two such lines ("- Starter: no API access" and "- Pro: API access" turned around) is refused. A sentence turned into a "Yes" cell ("Team does not include SSO" into "| SSO | Yes |") is refused too
- "No longer fails" for a source's "Fixed a bug where ... would fail" is no added negation
- A short negation that leans on the clause before ("Admins can export reports; members cannot.", "Chrome is supported, Safari isn't.", "It does not cover macOS.") is read with that clause's verb and object, so the claim is "members can not export reports". Turned around ("Admins and members can export reports"), traded to another subject, or merged into a list ("The fix covers Windows. It does not cover macOS." into "The fix covers Windows and macOS.") it is refused; said another way ("covers Windows but not macOS", "works on Android, not iOS", "Only Pro includes SSO") it passes
- A "Label: No" line is read as a "- Label:" list line, labels that differ only by a short code included ("EU: Yes" and "US: No" turned around is refused), and several "Label: value" pieces on one line are read one by one, whatever stop sits between them (".", ";", ",", "!" or "?"): "Region: EU, Encryption: Yes, Backups: No" with the answers turned around is refused
- Each negated claim turned is a flip of its own, named by its verb and object: "does not support SSO", "does not support SCIM" and "does not support Okta groups" all turned print three flags, `--allow-drop "support sso"` clears that claim only; the verb alone (`--allow-drop "support"`) clears none of them, since the refusal did not print it. A flip the refusal names by one word is cleared by that word, and every flip cleared is listed under DROPPED ON PURPOSE
- "Stops this from happening", "prevents", "keeps ... from" and "blocks ... from" are negations of the verb after them ("stops this from happening again" is "will not happen again"), and "need no change" is "do not need to change"
- A yes/no answer turned around: a "Yes" or "No" after a question ("Do you store card numbers? No.", or "Q: ..." then "A: No") is a fact about the question's words, so "Yes" for "No", or the sentence "Card numbers are stored", is refused, while "We do not store card numbers" passes
- A verb negated in any of its forms: "The fix does not apply to Team" for "The fix applies to Team", and "did not run" for "ran": "applies", "applied" and "apply" are one word, and so are the common irregular forms ("ran" and "run", "sent" and "send", "went" and "go")

What warns, under "CHECK THESE BY HAND" (best effort; never blocks the receipt and needs no flag):

- An order of values turned in "from X to Y", "X to Y" or "X, down from Y" when both sides state one ("from 31% to 38%" turned into "from 38% to 31%"). A date span turned around ("from March 3 to March 10" into "from March 10 to March 3") is refused instead: each date's end of the span is part of the date
- Values traded between two subjects, whatever their unit ("5 business days" and "3 weeks" included): "Onboarding takes 14 days and security review takes 3 days" with the 14 and the 3 swapped, "EU revenue rose 5% and US revenue fell 5%" with the directions swapped
- Two names traded: "Priya owns billing and Marco owns search", two owners in a list, or names joined by "and" ("Smart Folders and Bulk Export ship in Q2; Audit Trail and Usage Caps ship in Q3" with Bulk Export and Usage Caps traded)
- Two dates traded between two list or table rows, numbers traded between two table rows ("| Q1 2026 | $3.1M |" and "| Q2 2026 | $3.6M |"), and values traded between two dates in one sentence ("10% of users on June 3 and 50% on June 10")
- A value with a label and no noun of its own ("Budget: $120,000", a table cell) that now stands with another label: the receipt keeps it by the same value anywhere
- A changed row: when a row's first cell or a "- Item: value" label (its case and spacing aside, "Q4 2026", "H1 FY28", "Sev 1" and "Variant A" kept whole) is on both sides with another value, cell by cell under its column header ("Usage Analytics: Q3 2027 (now Q4 2027)"; "Engineers, Q1: 4 (now 6)" when the table has more than one value column). A label in two tables ("Control" in a primary and a secondary metric table) is read per table; a table whose first column repeats (an owner per action item) is read by its second column; a running "#" column is no label, so renumbered rows are not flagged; "No" and "Not included", or "Unlimited" and "No limit", are one value. A short value of words alone swapped for one that shares none of its words warns too ("Status: Blocked" now "Status: On track"); a longer value reworded does not
- Values traded inside a row, each keeping the words of its piece of the cell and its column header: "- Churn: 2.1% in Q1, 1.7% in Q2" turned into "- Churn: 1.7% in Q1, 2.1% in Q2", in a table cell too, and "| Engineers | 3 | 5 |" under "| Role | Q1 | Q2 |" turned into "- Engineers: 5 in Q1, 3 in Q2"

A sample, from `verify`:

```text
CHECK THESE BY HAND (4): a value may have moved to another subject, row or date. Best effort, with known gaps; this does not block the receipt.
    line 1  number: 14 days (swapped with 3 days)
    line 1  number: 3 days (swapped with 14 days)
    line 5  row: Bulk Invite: Q1 2028 (now Q3 2028)
    line 6  row: Usage Caps: Q3 2028 (now Q1 2028)
PASSED: 0.0% out, every checked fact still present; 4 value(s) to check by hand, listed above.
```

The subject is the other words and facts of the clause each value sits in:

- a quarter, year, version, percentile, tier, date, id or time word included ("Q1", "2026", "4.2", "p99", "tier 1", "June 3", "PAY-412", "last quarter"); a percentile ("p95", "p99.9", p50 and up) is a fact of its own, so "p95 latency" turned into "p99 latency" is lost
- "Once", "twice" and "thrice" before a period or "as" are 1, 2 and 3 times ("twice a year" is "2 times a year")
- "Versus", "vs", "against" and "compared to" end a clause, as "and" does, and are never the noun a number counts ("up 18% compared to September" is "up 18% from September")
- For a table cell or a "- Item: value" line, its row's first cell, whatever its case or word count ("| Audit Logs | Q2 2027 |", "- may: 1,410")

For a date or a name, a whole table row is one clause, and a name's subject is its words, versions, years, quarters and tiers ("Version 3.1 adds SSO"), not a value or date moved with it, which is that fact's own loss.

A year is not one to one: "Bulk Invite ships in Q1 2028. Usage Caps also ships in Q1 2028." said as "Bulk Invite and Usage Caps ship in Q1 2028" keeps both. A short year in a quarter or fiscal year is the full one: "Q1 '28" is "Q1 2028", "FY28" is "FY2028" ("H1 25" stays a count).

In a sentence with more than three values, each value's subject is the sentence's words before it and the year said in its own piece, and a "from"/"to" value with none takes the year said in that place earlier in the sentence ("from $4.1M in 2026 to $6.0M in 2027, and customers from 210 to 330").

Known false alarms (each fails safe; every refusal prints the `--allow-drop` flags that clear it, in both checks, and you rerun with them and tell the reader; a turned cell is named by its full row label and a turned negated claim by its verb and object, and each flag clears what it names and nothing else; a flagged moved value needs no flag):

- A count reworded so its noun is gone ("down from 19" for "19 minutes", "fixed 9" for "fixed 9 bugs"): `--allow-drop "40"`. "All 40 of them" after "enterprise teams" passes, since its clause still says the noun, and so do "6 of the 8 said" after "8 admins" and "32 of them said"
- A count said twice and merged ("3 bugs each in March and April" for "3 bugs in March and 3 bugs in April", reported as 1 of 2 gone): `--allow-drop "3 bugs"`
- A label line for a number whose sentence holds more than three numbers in one clause
- An abbreviation cut from a label ("Business plan uptime: 99.9%" for a table headed "Uptime SLA"), a lost name by its shape: `--allow-drop "SLA"`
- A table cell "none" said as "none in Free tier" in a list, read by `check --source` as a negation no source holds: `--allow-drop none`

Known gaps:

- Ordinal words on the cut side ("we finished third") are not read, since "first" and "second" are mostly plain words (`3rd` is read, and "3rd" may become "third")
- Two values swapped with no words of their own next to them are not flagged ("Onboarding and review take 14 days and 3 days" turned into "... 3 days and 14 days")
- A direction is read only from one of the words listed above, right before the number or before "to" ("fell to 2.1%" is not "rose to 2.1%"; "Revenue moved 5% higher" has none)
- A plan or status that is an ordinary word ("Enterprise", "Done") is no name, so two of them traded in prose are not flagged unless you add them to `known_names` (reading every capitalised cell as a name would refuse an honest table turned into prose, "| Billing | Done |" as "billing is done"); in a table or list whose labels are on both sides, the row check flags the trade
- An order is read only from "from" or "to" right next to it: a span after "between" turned around ("between March 3 and March 10" as "from March 10 to March 3") is not flagged, nor is an id's order said by a verb ("ENG-2041 blocks ENG-2056" turned around) or by "before" or "after" (an id has no bound)
- A yes/no cell is read by its row and column words: a sentence that says the same claim in other words ("Team plans come with SAML login" for an "SSO" row) is not matched to it, so a turned cell said that way is not refused
- "Not only" is read as "not": "The export is not only for admins" turned into "The export is for admins" is not refused
- `check --source` alone looks only for what a rewrite adds, so a bound or a value it drops ("iOS 17 and later" turned into "iOS 17") needs `--before` (the skill always passes it)

How the cut side decides a capitalised word is a name:

- Inside a sentence, a capitalised word is a name ("we met Priya", "moved to Grafana")
- At a sentence start, it is a name unless it reads as an ordinary word: a frequent English word or a form of one (plan and key-result words included: "Increase", "Reduce", "Deliver", "Hire", "Headcount", "Churn"), a direction word, or a word with an ordinary noun or adjective ending ("Attendees", "Deployments", "Readiness", "Annual"), or a prefix before a hyphen ("Pre-2023", "Post-launch"). A word ending in -ly counts as ordinary only when it is an adverb made from an ordinary word ("Quickly", "Surprisingly"), so a product name such as "Ledgerly" stays a name
- A name that holds a number is one name, number and all: "SOC 2 Type II", "Office 365 E5", "Tier 2 Support", "Stripe Billing 2026-11 API"; a quarter or half ("Q2", "H1") is never part of a name, so "Audit Logs Q2 2027" is the name "Audit Logs" and the quarter
- A one-word name read only at sentence starts is an ordinary word when the other text keeps it in any case or form: "Exports are limited" and "Export limits", "Seat count rose" and "Seats grew"
- In a Title Case line (a heading, a `Title:` line, or a first line with no full stop), every word is capitalised for its place, so a word there is a name only with evidence: it is in `known_names`, has a name's shape (`GitHub`, `AI`), or reads as a name somewhere outside the titles
- In a table's header row (the row above `| --- |`), a column name is a label, so it is a name only with the same evidence
- A word the linter tells you to cut is never a lost name. A scene opener is cut as a whole clause, so "AI" in "In the age of AI," does not count
- A name in your `known_names` always counts, in a table cell too: add plan and tier names that are ordinary words ("Business", "Enterprise", "Starter") to have them checked

When verify still flags an ordinary word or flagged slop as a lost name, do not put it back to get a receipt: rerun with `--allow-drop "<that word>"` and say what you dropped. The rejection prints that command.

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
claude plugin install deslop --marketplace guyproductmanagement-lab/deslop
```

From a local clone or a fork, give the folder instead. Inside the clone, where the steps above leave you: `claude plugin install deslop --marketplace ./`. From anywhere else, the clone's path works too, relative or absolute.

Inside a session, `/plugin marketplace add guyproductmanagement-lab/deslop` and `/plugin install deslop@deslop` do the same. The plugin adds the `/deslop` skill and four hooks: `post`, `pre` and `stop` do nothing until you turn on `lint_hook` or `gate`, and `session` speaks only when a major rule waits for your answer (see Major rules).

Install may print "10 userConfig options not yet set". That is expected and safe to ignore: every option has a default, and the `post`, `pre` and `stop` hooks stay off until you turn them on. A hook that denies a send names the full path of `deslop.py` in the plugin folder, so you can run `check` without a clone.

### As a CLI

Clone the repo and run the script with Python 3.10 or later. It needs nothing else.

```bash
python3 plugins/deslop/scripts/deslop.py draft.md     # macOS, Linux
py -3 plugins/deslop/scripts/deslop.py draft.md       # Windows
```

On Windows, `python3` is often a Microsoft Store stub that prints "Python was not found"; `py -3` is the Python launcher that the python.org installer adds. Below, `deslop.py` means either command.

### Uninstall

```bash
claude plugin uninstall deslop@deslop
claude plugin marketplace remove deslop
```

deslop keeps its receipts, salt, corrections, learned rules and accepted text in `~/.deslop/` (or your `DESLOP_HOME`); delete that folder to remove them too. The CLI needs no uninstall: delete the clone.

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

The default rules are in [plugins/deslop/rules/default.json](plugins/deslop/rules/default.json), each with a reason and examples that the tests run. Most are traced to the categories on Wikipedia's [Signs of AI writing](https://en.wikipedia.org/wiki/Wikipedia:Signs_of_AI_writing) page. That page warns that these are tendencies, not proof, so most rules are warnings.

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
| `names` | warning, once you add name sets | | one thing called by two names (your name sets); `rules` lists it under its own heading until then |
| `learned:<phrase>` | either | | phrases you corrected |

Errors cost 10 points and warnings cost three. Four light rules cost one point: `intensifier`, `vague-quantifier`, `vague-subject` and, when on, `compound-bullet`. The cost is spread over the text, with 100 words as the floor: one error in a 100-word note costs 10 points, and in 1,000 words it costs 1.

An error blocks a send, so an error rule must not fire on ordinary human writing. Phrases people also write ("Let me know if you have any questions", "I'd be happy to review it", "As an AI researcher", "That was a great question from the CFO") are warnings or do not match. [tests/human-prose.txt](plugins/deslop/tests/human-prose.txt) holds 51 such sentences, and the tests fail if any raises an error.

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

The strict preset, [rules/presets/strict.json](plugins/deslop/rules/presets/strict.json), turns on the four bullet rules and the broad AI-tell rules. It flags each triple, "rather than", Title Case heading and rule line, not only repeated ones, and makes two em dashes an error. That also makes `em-dash` a major rule (see Major rules). To pick single rules instead, put one line per rule in `~/.deslop/rules.json`:

```json
{"rules": [{"name": "compound-bullet", "enabled": true}, {"name": "em-dash", "level": "error"}]}
```

`deslop.py rules` lists the rules that run, then the ones that are off by default.

### Your own rules

Put rules in `~/.deslop/rules.json`, or name more files in `rules_files` in the config, or pass `--rules FILE`. An entry with a new name adds a rule. An entry with an existing name changes it: fields replace, `terms` merge (a term set to `null` is removed), and `"enabled": false` switches it off. [examples/rules.json](plugins/deslop/examples/rules.json):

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

`~/.deslop/config.json` (move the folder with `DESLOP_HOME`, or point at another file with `DESLOP_CONFIG`). Every key is optional. [examples/config.json](plugins/deslop/examples/config.json) has a full one.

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

In Claude Code, set the plugin options in `/config` or under `pluginConfigs["deslop@deslop"].options` in `settings.json`.

How plugin options and `config.json` combine: Claude Code hands options to the hooks as `CLAUDE_PLUGIN_OPTION_<KEY>`. An option at its default never overrides `config.json`: deslop ignores an option whose value equals its default, and `config.json` decides that key. An option you set to anything else wins over `config.json`. To turn off what `config.json` turns on, change `config.json`.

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
  | CLAUDE_PLUGIN_OPTION_GATE=true bash plugins/deslop/hooks/run.sh pre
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
- A phrase whose only content word is a frequent English word ([rules/common-words.txt](plugins/deslop/rules/common-words.txt)), in any form, is refused: "use", "uses", "we use" or "the team"; give the phrase it sits in. Filler words people ban on purpose ("actually", "just", "honestly") are exempt, and two content words ("make sure", "moving forward") are specific enough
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

When a major rule meets the retirement bar, deslop records a proposal instead: the rule, its overrides and hits, the window and the date it was first proposed. A second proposal for the same rule updates the first. A rule that falls below the bar drops out.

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

- deslop reads the files you name, plus what a hook hands it: the file Claude just wrote, or the input of a send
- It writes only the files you pass to `fix` and its own folder, `~/.deslop/`; it writes no `__pycache__` beside its own scripts. A hook keeps compiled code in `~/.deslop/pycache/` (when that folder exists), so each hook skips compiling: its own scripts and the Python standard library modules it loads, since Python's cache folder setting covers the whole process; delete the folder at any time. On Windows, when only the `py` launcher finds Python, the hook keeps that Python's path in `python-path` in that folder (`~/.deslop/python-path`, or under `DESLOP_HOME`), once the folder exists, and later hooks run the Python that file names, so they skip the launcher. The hook runs that path only when it names a file called `python`, `python3` or `python3.N` (with `.exe` or not); any other path is not run, and the launcher is asked again
- The `pre` hook reads the tool call in bash first and starts Python only for a call that could be a send: a command that names a clipboard command, or a tool whose name holds a send word (any tool but Bash and PowerShell when you change `send_tools`). A call with a `\u` escape or a letter outside plain ASCII, or one over 16 MiB, always goes to Python
- The hook script reads the gate and lint options the way the Python code does: the same config file, the same home folder (`USERPROFILE` on Windows, `HOME` elsewhere) and any spelling of on (`true`, `"true"`, `1`, `"yes"`, `"on"`). When it cannot tell, it starts Python, which decides
- That folder holds receipts (salted hashes of each checked text and its lines, no plain text, removed after `receipt_days`), the salt, your accepted text, the corrections log, and counts with no text
- It makes no network calls; `plugin.json` declares an empty `network.hosts`. The Python code starts no other program. The hook script, `hooks/run.sh`, starts Python; on Windows, when only the launcher finds Python, it runs `py` once to learn that Python's path; and it runs `cat` to pass on a hook input over 16 MiB
- The hooks run with your user permissions and are not sandboxed
- Run `claude plugin validate` on the plugin folder to list them before you install

## Tests

```bash
python3 -B -I plugins/deslop/tests/run.py                       # macOS, Linux: about 15 s
py -3 -B -I plugins/deslop/tests/run.py                         # Windows
DESLOP_FULL_TESTS=1 python3 -B -I plugins/deslop/tests/run.py   # the full run CI does: about 40 s
claude plugin validate --strict .
claude plugin validate --strict plugins/deslop
```

The default run keeps a sample of the heavy end-to-end checks; the full run does every one of them. Times are for an 8-core desktop. See [plugins/deslop/tests/README.md](plugins/deslop/tests/README.md) for what they cover.

## Credits

- [Wikipedia: Signs of AI writing](https://en.wikipedia.org/wiki/Wikipedia:Signs_of_AI_writing): the taxonomy most rules trace to
- [Vale](https://github.com/vale-cli/vale): the style format deslop exports to
- [slop-guard](https://github.com/eric-tramel/slop-guard) and [Zero Slop](https://github.com/manavmishra/ZeroSlop): their 0 to 100 scores with a threshold set the bar this meets

## License

MIT. See [LICENSE](LICENSE).
