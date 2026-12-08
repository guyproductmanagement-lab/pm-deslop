# Tests

```bash
python3 -B -I plugins/pm-deslop/tests/run.py                       # macOS, Linux: about 15 s
py -3 -B -I plugins/pm-deslop/tests/run.py                         # Windows
DESLOP_FULL_TESTS=1 python3 -B -I plugins/pm-deslop/tests/run.py   # the full run CI does: about 40 s
claude plugin validate --strict .
claude plugin validate --strict plugins/pm-deslop
```

The default run keeps a sample of the heavy end-to-end checks; the full run does every one of them. Times are for an 8-core desktop. See [plugins/pm-deslop/tests/README.md](../plugins/pm-deslop/tests/README.md) for what they cover.
