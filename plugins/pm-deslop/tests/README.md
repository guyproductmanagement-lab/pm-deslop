# pm-deslop tests

Plain `unittest`, standard library only. From the repo root:

```bash
python3 -B -I plugins/pm-deslop/tests/run.py                       # macOS, Linux: about 15 s
py -3 -B -I plugins/pm-deslop/tests/run.py                         # Windows
DESLOP_FULL_TESTS=1 python3 -B -I plugins/pm-deslop/tests/run.py   # the full run CI does: about 40 s
claude plugin validate --strict .
claude plugin validate --strict plugins/pm-deslop
```

`run.py` spreads the tests over four Python processes. The default run takes about 15 s on an 8-core desktop: it checks every regression case and every assertion, and keeps a sample of the heavy end-to-end checks (run.sh against Python on every config spelling and home, the 200 KB speed shapes, the 17 MiB hook payload, receipts on every case, every CLI call in its own process). `DESLOP_FULL_TESTS=1` runs all of them, about 40 s; CI runs it on every push to main and every pull request. `python3 -B -I -m unittest discover -s plugins/pm-deslop/tests -t plugins/pm-deslop/tests` runs the same tests in one process, about 55 s. `-B` keeps Python from writing `__pycache__` folders into the clone. Each file also runs alone, for example `python3 -B -I plugins/pm-deslop/tests/test_learn.py` (`py -3 -B -I ...` on Windows).

Every test uses its own temp store: `DESLOP_HOME`, `HOME` and `USERPROFILE` point at a temp folder for the whole run, and any `CLAUDE_PLUGIN_OPTION_*` in your shell is cleared. Nothing in your home folder is read or written. All text in the tests and fixtures is invented.

## What they cover

- `test_lint.py`: every rule fires on its bad example and not on its near miss, every fix gives its exact text and keeps every fact, the score, user rule files, the strict preset, the AI tells, the CLI, ordinary human writing (`human-prose.txt`) raising no error, and 200 KB inputs linting fast
- `test_facts.py`: verify and the added-fact check, each kind of fact and fact part lost, added or kept in other words, swaps, negation, names, `--allow-drop`, the floor, name sets, and 200 KB inputs checked fast
- `test_regression.py`: all 1,900 rewrite cases, each with its expected result in `verify` and `check`, and no warning ever blocking a receipt
- `test_invariants.py`: over every text the tests and docs hold, a text checked against itself passes, every refusal prints the flag that clears it, and values traded between or inside table rows are warned, never refused
- `test_gate.py`: receipts, the send, clipboard and stop gates through `hooks/run.sh`, the ways around the gate, and `run.sh` giving the same answer as the Python hook
- `test_learn.py`: the learn loop, from a correction to an error, expiry, retirement, major rules, `learn diff`, the SessionStart hook and the ledger files
- `common.py`: the temp store, the in-process CLI runner and `DESLOP_FULL_TESTS`; `run.py`: the parallel runner
