# Contributing

Thanks for helping. Keep changes small and tested.

1. For a new rule or a behavior change, open an issue first
2. A new default rule needs a `why`, a bad example that fires and a good near miss that does not, in `rules/default.json`
3. Run it on a few human-written READMEs before you propose it; say how many times it fired
4. Bump `version` in `plugins/pm-deslop/.claude-plugin/plugin.json` once in each pull request that changes the plugin, or users keep the old copy
5. Before you open a pull request, run from the repo root:

   ```bash
   python3 -B -I plugins/pm-deslop/tests/run.py                       # macOS, Linux: about 15 s
   py -3 -B -I plugins/pm-deslop/tests/run.py                         # Windows
   DESLOP_FULL_TESTS=1 python3 -B -I plugins/pm-deslop/tests/run.py   # the full run CI does: about 40 s
   claude plugin validate --strict .
   claude plugin validate --strict plugins/pm-deslop
   ```

6. Use invented text in every test and example
7. Keep personal paths, names, customers and company vocabulary out of the rules and the examples
8. A rule that encodes one house style rather than a sign of AI text ships off by default: add it to `rules/presets/strict.json` and document the one line that turns it on

By contributing, you agree your work is released under the MIT License in `LICENSE`.
