---
name: deslop
description: Cut a draft hard and strip the AI voice, check its facts against the original and the sources, then write the receipt the send gate checks. The receipt proves every fact is still there and nothing new was invented; moved values are flagged for a human, best effort, with the known gaps listed. Use for /deslop, "deslop this", "de-slop", "tighten this", "make it shorter", "does this sound like AI", "check this before I send it", "was this checked?", and whenever the user corrects a word or phrase you wrote ("don't say X", "stop writing X", "say Y instead") or hands back an edited version of your draft.
---

# deslop

The tool is `${CLAUDE_PLUGIN_ROOT}/scripts/deslop.py` (Python 3.10+, standard library only). If that variable is empty, the script sits two folders up from this file, in `scripts/`. Run it with the first of `python3`, `python` or `py -3` that works. Below, `deslop.py` means that command.

## Cut a draft

1. Pick the target: the file the user named, the file you just wrote, or pasted text (write it to a file first).
2. Copy it to a before file, for example `draft.before.md`. The fact checks compare against it.
3. Run `deslop.py fix <file>`. It applies only swaps that cannot change meaning, and skips any fix that would drop a number or a name.
4. Run `deslop.py <file>` and fix every finding by hand:
   - Keep every fact, number, name, id, link and quote
   - Leave words inside double quotes and `>` blockquotes as they are
   - For `vague-quantifier`, `vague-subject` and `weasel`, get the real count or source. If you do not have it, write `[NEED SPECIFIC: what is missing]` and list it for the user. Never invent one
   - For `long-sentence` and `long-bullet`, split at the joint; do not cut content to get under the limit
5. Tighten: the fewest words that keep the meaning. Split, merge and drop restated subjects. Every line must make sense on its own to the reader.
6. Run the check, naming every file the facts come from:

   ```bash
   deslop.py check <file> --before draft.before.md --source <each source file>
   ```

   It fails on a lost fact, an added fact, a number paired with a new noun or a new currency or unit (`$5` and `5 cents`, `16GB` and `16MB`, `40 teams` and `40 seats`), a number whose sign, direction, bound or rate changed (`-2%` and `2%`, `up 5%` and `down 5%`, `iOS 17 and later` and `iOS 17`, `per month` and `per year`), a changed version (`v3`), a negation dropped or added on a claim the rewrite keeps ("not", "lacks", "without", "unsupported"), a negation moved from one subject to another, a yes/no table cell turned around ("No" to "Yes", or to prose that says yes), a yes/no answer to a question or a "Label: No" line turned around, a placeholder, an error-level finding, or a score under the pass mark. A negation said another way ("does not support" as "lacks support") passes. When a fact was cut or changed on their word, rerun with the `--allow-drop` flags check prints for it (every refusal prints them), and tell the user. Without `--before` or `--source` no fact check runs: check prints `facts: NOT RUN`, and the receipt is lint only. Tell the user so. The receipt proves every fact is still there and nothing new was invented; moved values are flagged for a human, best effort, with the known gaps listed. Moved values are listed under CHECK THESE BY HAND: values, names or dates that may have traded subjects (a quarter, year, version, percentile, tier, date or a table row's label), an order turned in `from 31% to 38%`, a row whose label now holds another value. They never block the receipt and need no `--allow-drop`; read each one, and fix it or tell the user it is right. A pass means no checked fact was lost or invented, not that the text is true: the check reads words, not meaning, and the README lists what it misses (a claim restated in other words, a changed verb).

   The cut floor is off unless the user's config sets `floor`. When it is on and blocks a receipt on a targeted edit the user asked for (one phrase swapped, one fix), rerun with `--floor 0` and tell the user; when they asked you to add content, pass `--grew "<their ask>"`. Never cut a sentence they did not ask you to cut just to clear the floor.
7. Fix what it lists and run check again until it writes a receipt. Then hand over or send that exact text. Any edit voids the receipt.

Never game the check to get a receipt. A receipt means the text passed, not that you found a version the checks cannot see:

- Never put back, move or reword slop you cut (a scene opener, a filler phrase, a flagged word) so that check stops seeing a lost fact or a finding. A sentence moved to where a rule no longer fires is still slop
- When check reports a LOST name or fact for a word that is no fact (cut slop such as "AI" in "In the age of AI", or an ordinary word capitalised for its place such as "Attendees"), keep the cut and rerun with `--allow-drop "<that word>"`, one word or name per flag, never a whole sentence. Tell the user each word you dropped and why
- A turned yes/no cell is cleared by its full row label as check prints it (`--allow-drop "custom domains"`), and that flag clears that row only: "Custom roles" turned too still refuses. A turned negated sentence is cleared by its verb and object as printed (`--allow-drop "support sso"`); pass one flag per claim the user asked to change. The bare verb clears nothing there: only the flags check printed clear their own claims. Pass only the flags for changes the user asked for
- A real fact the check reports as LOST goes back in. If you are unsure which it is, ask the user

When the gate is on, a send or a clipboard copy of text with no receipt is denied, and so is ending your turn while a file you wrote under the gated paths has none. A copy that runs the text through a filter (`sed`, `awk`, `head`, `-replace`) is denied even when the file has a receipt: copy the checked file itself. Run check; do not route around the gate.

## Learn from a correction

When the user corrects wording you wrote, log it before you go on:

```bash
deslop.py learn add --phrase "<the words they did not want>" --quote "<their words, verbatim>" --say "<what they want instead>"
```

- `--phrase` is the short wording, 4 words at most, not the whole sentence
- Add `--rule` when they state a standing rule ("never", "always", "stop using")
- The command says when it refuses a phrase (too long, only stopwords, a single short word, a common word in any form alone or with stopwords such as "we use", fires on their own accepted text, already caught) and why; for a common word, log the phrase it sat in. Filler words such as "actually" or "just" can be learned alone

When the user hands back an edited version of your draft:

```bash
deslop.py learn diff <your draft> <their version> --add
```

This logs their short voice edits and saves their version as accepted text. When they say a flagged phrase is fine, record it: `deslop.py learn override --rule <rule name>`. `deslop.py learn review` lists every learned rule on one line each; `deslop.py learn drop --phrase "<x>"` removes one for good. When deslop says it wants to turn off a major rule, ask the user retire or keep, and on their answer run `deslop.py learn retire --rule <name>` or `deslop.py learn keep --rule <name>`; never run either without their answer.
