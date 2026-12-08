# Example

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

The support notes say three customers asked. With "Three customers asked for it." in place of the gap, check passes and writes the receipt. Write "Five customers" instead, and check refuses: `facts: NEW ... number "Five"`. The files are in [plugins/pm-deslop/examples](../plugins/pm-deslop/examples).
