# Rules

The default rules are in [plugins/pm-deslop/rules/default.json](../plugins/pm-deslop/rules/default.json), each with a reason and examples that the tests run. Most are traced to the categories on Wikipedia's [Signs of AI writing](https://en.wikipedia.org/wiki/Wikipedia:Signs_of_AI_writing) page. That page warns that these are tendencies, not proof, so most rules are warnings.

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

An error blocks a send, so an error rule must not fire on ordinary human writing. Phrases people also write are warnings or do not match. Examples: "Let me know if you have any questions", "I'd be happy to review it", "As an AI researcher", "That was a great question from the CFO". [tests/human-prose.txt](../plugins/pm-deslop/tests/human-prose.txt) holds 51 such sentences, and the tests fail if any raises an error.

Rules match curly apostrophes as straight ones, so "Let’s delve" pasted from a chat window is caught like "Let's delve".

## Opt-in rules and the strict preset

The defaults flag what reads as AI voice and stay quiet on ordinary writing. A house style is opt-in:

- The four bullet rules (`long-bullet`, `compound-bullet`, `multi-sentence-bullet`, `bold-lead-ins`) are off. They encode one style of writing lists, not a sign of AI text
- `em-dash` is a warning at any count. Many writers use em dashes on purpose, so they never block a send by default
- The broad forms of the AI tells are off: bare words people also write (`ai-vocab-broad`), stock transitions (`stock-phrase`), arrows, emoji and bold spans inside a line, and each single triple, "rather than", Title Case heading and rule line. The defaults catch the narrow forms ("crucial role", two triples close together)

To turn all of that on, add one line to `~/.deslop/config.json`:

```json
{"presets": ["strict"]}
```

The strict preset, [rules/presets/strict.json](../plugins/pm-deslop/rules/presets/strict.json), turns on the four bullet rules and the broad AI-tell rules. It flags each triple, "rather than", Title Case heading and rule line, not only repeated ones, and makes two em dashes an error. That also makes `em-dash` a major rule (see [Major rules](learning.md#major-rules)). To pick single rules instead, put one line per rule in `~/.deslop/rules.json`:

```json
{"rules": [{"name": "compound-bullet", "enabled": true}, {"name": "em-dash", "level": "error"}]}
```

`deslop.py rules` lists the rules that run, then the ones that are off by default.

## Your own rules

Put rules in `~/.deslop/rules.json`, or name more files in `rules_files` in the config, or pass `--rules FILE`. An entry with a new name adds a rule. An entry with an existing name changes it: fields replace, `terms` merge (a term set to `null` is removed), and `"enabled": false` switches it off. [examples/rules.json](../plugins/pm-deslop/examples/rules.json):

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

A rule takes either `terms` (phrase: suggestion; a suggestion that starts with `=` is also the fix) or `pattern` (a Python regex, with `flags` from `imsx`). Optional fields:

- `level`, `weight`, `message`, `suggest`, `why`
- `replace`: a fixed replacement
- `allow`: regexes that clear a match
- `scan: "raw"`: also look inside URLs and quotes
- `error_from`: an error rule that is a warning until it fires this many times in one text
- `pairs_per_sentence`: for `error_from`, two hits in one sentence count once
- `error_only_alone`: an error only when the sentence holds nothing beyond the rule's `show` group, else a warning
- `fold_quotes: false`: match curly apostrophes as written, not folded to straight ones
- `major`: see [Major rules](learning.md#major-rules)
- `examples`: `bad`, `good` and `fix` lists

Whatever a rule's fix, `fix` never applies one that would drop a number or a capitalised word.

## Vale

`deslop.py vale styles/` writes a [Vale](https://vale.sh) style to `styles/Deslop/`, so editors that run Vale show the same phrase rules. Term tables export as tokens. Your learned phrases export too only with `--learned`, since a `styles/` folder is often committed to a repo. A pattern exports as raw regex when Vale's RE2 engine can run it. A pattern with a lookaround cannot, so it is skipped and listed, along with the structural rules. Then, in `.vale.ini`:

```ini
StylesPath = styles
[*.md]
BasedOnStyles = Deslop
```
