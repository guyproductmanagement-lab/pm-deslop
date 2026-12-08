# Config

`~/.deslop/config.json` (move the folder with `DESLOP_HOME`, or point at another file with `DESLOP_CONFIG`). Every key is optional. [examples/config.json](../plugins/pm-deslop/examples/config.json) has a full one.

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
