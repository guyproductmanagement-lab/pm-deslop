# deslop (plugin)

The Claude Code plugin for deslop: the `/deslop` skill, the `deslop.py` CLI, three opt-in hooks (`post`, `pre`, `stop`) and a fourth, `session`, that speaks only when a major rule waits for your answer.

```bash
claude plugin install deslop --marketplace guyproductmanagement-lab/deslop
```

The full guide is the [repo README](../../README.md): what it does, the pipeline, install, config, the gate and the learning loop.

| Path | What it holds |
| --- | --- |
| `scripts/deslop.py` | The CLI. Every command starts here |
| `scripts/deslop_lint.py` | The rule engine: masking, lint, fix, score |
| `scripts/deslop_facts.py` | verify and the added-fact check. The receipt proves every fact is still there and nothing new was invented; moved values are flagged for a human, best effort, with the known gaps listed. |
| `scripts/deslop_names.py` | One thing, one name |
| `scripts/deslop_gate.py` | check, receipts and the hook bodies |
| `scripts/deslop_learn.py` | The learning loop |
| `scripts/deslop_vale.py` | The Vale export |
| `scripts/deslop_config.py` | Defaults, config.json and plugin options |
| `rules/default.json` | The default rules, with a reason and examples for each |
| `rules/presets/strict.json` | The opt-in strict preset: bullet-style rules on, two em dashes an error. Turn it on with `"presets": ["strict"]` in `config.json` |
| `rules/common-words.txt` | Frequent English words: never a name at a sentence start, never a learned rule alone |
| `hooks/` | `hooks.json` and `run.sh` |
| `skills/deslop/SKILL.md` | The `/deslop` skill |
| `examples/` | The README's before and after texts, a config and a rules file |
| `tests/` | The tests |
