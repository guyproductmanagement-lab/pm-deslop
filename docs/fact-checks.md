# What the fact checks read

pm-deslop's two fact checks, `verify` (the cut keeps every fact) and `facts` (the rewrite adds none), and `check`, which runs both, read the facts below. This page lists what they read, what blocks the receipt, what is only flagged for a human, the known false alarms and the known gaps. The [README](../README.md) has the short version.

The fact checks compare tokens, not meaning. They see:

- Numbers with their sign, direction, bound, rate, order, currency, unit, what they count and what they are said of (`-2%` is not `2%`, `up 5%` is not `down 5%`, `at least 5` is not `5`, `from 31% to 38%` is not `from 38% to 31%`, `$49 a month` is not `$49 a year`, `$5` is not `5 cents`, `16GB` is not `16MB`, `40 teams` is not `40 seats`, `3` is `three`, `25%` is `twenty-five percent`)
- Dates in any form (`March 3, 2026` is `2026-03-03`) with their bound and their end of a span (`before March 3` is not `after March 3`, `on or before March 3` is not `March 3`, `from March 3 to March 10` is not `from March 10 to March 3`; "by", "until", "through" and "since" are weak bounds that may go, as in "ships by March 3" for "ships March 3"; a quarter, half or year standing alone has its bound too: `before Q3` is not `in Q3`, `before 2024` is not `in 2024`)
- Ids with their end of a span (`from ENG-2041 to ENG-2056`)
- Versions, read as numbers labelled "version" with every part a number has (`version 6.4 or later` is not `version 6.4`, `at least v3.2` is not `v3.2`, `from version 6.3 to 6.4` is not `from 6.4 to 6.3`; `v3` is `Version 3`, `Release 7.2.0` is `7.2.0`, and a release number of three parts or more is a version without the word: `version 4.8.1` is `4.8.1`)
- Links, paths, quotes and names
- Negation ("not", "never", "no", "lacks", "without", "fails to", "has yet to", "unsupported"; "No EU launch" negates "launch", as "will not launch" does, and "No SAML login this quarter" keeps "We will not ship SAML login this quarter": a word the other side holds under a negation of the same claim is no flip)

"Nothing", "nobody", "no one" and "none" negate the rest of their clause, so "Nothing on your end caused the charge" matches "The charge was not caused by anything on your end". A negation is checked for a flip: "does not support SSO" turned into "supports SSO".

A sentence cut whole, with no number, name, date, id, version, link, path or quote in it, is not checked, and its negation goes with it: cutting "The export was not fast." passes. A claim restated in other words, or a changed verb with no number or negation on it, gets past them too.

Each number is one fact, matched one to one: "40 teams across 40 cities" needs two 40s, and a count said twice needs both copies. What a number counts is the noun after it: "40 teams", "3 of the bugs", "the 40-person team". In "99.95% monthly uptime" the noun is "uptime" and "monthly" is the rate. A time word such as "last month" counts nothing, though "this quarter" and "last quarter" are still two subjects. A verb counts nothing either: "$12K remains", "Deals over $75K need VP approval", "fell to 0.42% following the patch", "3.9 adds audit logs". With no noun, a number counts its label. In a table, that is the row's whole first cell, digits and all ("Q1 2026", "Tier 1", "4.2", "p99"), with its column's header. So "| Plan | Projects |" over "| Starter | 3 |" is "3 projects". Elsewhere it is the words before a colon, right before the number ("Teams: 40") or at the start of its line ("Deals closed: 14 in 2025, 31 in 2026").

A number right after a product name is its version: "iOS 15 support" is "support for iOS 15". The products are common ones (Android, Windows, Chrome, Safari, Firefox, Edge, IE, Internet Explorer, Opera, Python, Postgres and others) and any camel-case name (`iOS`, `macOS`, `jQuery`). After any other product, a number counts the word after it, so "Acme 11 support" cut to "Acme 11" is a lost count. Some words name the number after them: "Tier", "Phase", "Step", "Sprint", "Wave", "Level", "Stage", "Milestone" and "Release". A number right after one is part of that name and counts nothing. So "Tier 2 includes Slack alerts" is "Slack alerts come with Tier 2". "Release" before a dotted number makes it a version: "Release 7.2.0 adds audit logs" is "7.2.0 adds audit logs".

A number keeps a count of the same noun only, never one that merely stands near it, so "Three customers asked and two churned" turned into "Two customers asked and three churned" is two lost facts.

A "Label: N" line and a sentence holding the label's words say the same number, as in "Budget: $120,000" and "The budget is $120,000". So do a table cell and a line whose label holds the cell's row and column header. Other words may come between them: "| Business | 99.9% |" under "| Plan | Uptime SLA |" matches "Business plan uptime SLA: 99.9%".

A bare number has no noun, label, unit or rate. One that gains a noun keeps it when it is the only copy of that value on both sides: "from 22% to 35%" and "22% to 35% of teams". A bare number right after one with a noun in its sentence counts that noun, unsaid: "6 engineers in H1, 4 in H2" is "6 engineers in H1 and 4 engineers in H2".

A number also holds the words that change its meaning while its digits stay:

- Its sign (`-2%`, `+2%`, `±2%`, "minus 3"; a minus may become a down word, "down 2%")
- A direction when both sides state one ("down 2%" is not "up 2%"; up: "up", "rose", "grew", "gained", "increased", "climbed", "jumped", "raised", "boosted", "doubled", "tripled", "expanded"; down: "down", "fell", "dropped", "decreased", "declined", "shrank", "slid", "dipped", "reduced", "cut", "lowered", "halved", "slashed", "trimmed"; and "improved" is not "worsened", "regressed" or "degraded", though either may be said as up or down)
- A bound ("at least 5", "up to 5", "more than 40", "no more than 4", "a minimum of 3", "roughly 40", "4.2 or later", "iOS 17 and later", "prior to 2.0", "10+", "6.x or earlier", "start at $49" and a lone "from $49" (the lowest price); "about", "around", "over", "under", "above" and "below" count only against another bound, since they are often other words, as in "talked about 3 bugs", except before a percent, an amount or a version: "under 2%" is not "2%", "below version 4.1" is not "on version 4.1")
- A rate ("per seat per month"; "a month", "/month" and "monthly" are "per month"; a billing term after a comma is part of the rate, so "$29 per seat per month, billed annually" is not "..., billed monthly" or "$29 per seat per month", and "$348 per seat, billed annually" is "$348 per seat per year"; "when billed annually" and "if billed annually" are billing terms too, "each calendar month" is "per month", and a label with a period word gives an amount or percent its rate, so "Monthly burn: $1.1M" is "$1.1M per month")
- A comparison word ("lower", "less", "cheaper", "fewer", "smaller" are down; "higher", "more", "greater", "larger", "bigger" are up; "$5 lower per seat" is not "$5 higher"), after the unit too ("40 ms lower", "2 days less", "120 KB smaller")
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

For a date or a name, a whole table row is one clause. A name's subject is its words, versions, years, quarters and tiers ("Version 3.1 adds SSO"). A value or date moved with the name is not part of it: that is the value's own loss.

A year is not one to one: "Bulk Invite ships in Q1 2028. Usage Caps also ships in Q1 2028." said as "Bulk Invite and Usage Caps ship in Q1 2028" keeps both. A short year in a quarter or fiscal year is the full one: "Q1 '28" is "Q1 2028", "FY28" is "FY2028" ("H1 25" stays a count).

In a sentence with more than three values, each value's subject is the sentence's words before it and the year said in its own piece. A "from"/"to" value with no year takes the year said in that place earlier in the sentence: "from $4.1M in 2026 to $6.0M in 2027, and customers from 210 to 330".

Each false alarm below fails safe. Every refusal, in both checks, prints the `--allow-drop` flags that clear it: rerun with them and tell the reader. A turned cell is named by its full row label, and a turned negated claim by its verb and object. Each flag clears what it names and nothing else, and a flagged moved value needs no flag. Known false alarms:

- A count reworded so its noun is gone ("down from 19" for "19 minutes", "fixed 9" for "fixed 9 bugs"): `--allow-drop "40"`. "All 40 of them" after "enterprise teams" passes, since its clause still says the noun, and so do "6 of the 8 said" after "8 admins" and "32 of them said"
- A count said twice and merged ("3 bugs each in March and April" for "3 bugs in March and 3 bugs in April", reported as 1 of 2 gone): `--allow-drop "3 bugs"`
- A label line for a number whose sentence holds more than three numbers in one clause
- An abbreviation cut from a label ("Business plan uptime: 99.9%" for a table headed "Uptime SLA"), a lost name by its shape: `--allow-drop "SLA"`
- A table cell "none" said as "none in Free tier" in a list, read by `check --source` as a negation no source holds: `--allow-drop none`
- A numbered label shortened ("Key result 1:" to "KR1:"), read as a lost number: `--allow-drop "1 (Objective)"`, as printed
- A negation said as its opposite word ("What did not go well" as "Went badly"), read as a dropped negation: `--allow-drop went`
- Two warnings on honest rewrites, never blocking: "3% compared to 5% in Q2" said as "3%, down from 5% in Q2", and a name and a date read as swapped when a sentence is reordered ("HubSpot (swapped with November)")

Known gaps:

- Ordinal words on the cut side ("we finished third") are not read, since "first" and "second" are mostly plain words (`3rd` is read, and "3rd" may become "third")
- Speed and length words ("faster", "slower", "longer", "shorter") are not read as a direction, since "12% longer" and "12% slower" often say the same thing: "3 minutes faster" turned into "3 minutes slower" is not refused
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
