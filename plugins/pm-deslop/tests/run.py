"""Run every test, spread over a few Python processes. From the repo root:

    python3 -B -I plugins/pm-deslop/tests/run.py                       # the default run
    DESLOP_FULL_TESTS=1 python3 -B -I plugins/pm-deslop/tests/run.py   # the full run, as CI does

The same tests as "python3 -B -I -m unittest discover -s plugins/pm-deslop/tests -t plugins/pm-deslop/tests",
which still works and runs them one after another. DESLOP_TEST_WORKERS sets how many processes
(default: 4, or half the CPUs if fewer). Names after the command run only those tests, for example
run.py test_lint test_facts.Speed.
"""
from __future__ import annotations

import multiprocessing
import os
import pathlib
import sys
import time
import traceback
import unittest

HERE = pathlib.Path(__file__).resolve().parent
# The slowest tests start first, so no process is left with one of them at the end.
FIRST = ("test_invariants.", "test_regression.", "test_facts.Speed", "test_facts.Swaps", "test_gate.Hooks",
         "test_gate.SameDecision", "test_lint.Speed")


def _ids(suite):
    for t in suite:
        if isinstance(t, unittest.TestSuite):
            yield from _ids(t)
        else:
            yield t.id()


def _init():
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(HERE))


def _one(test_id):
    """Run one test in this worker: (id, ran, [(kind, name, text)], skipped, seconds)."""
    t0 = time.perf_counter()
    result = unittest.TestResult()
    try:
        unittest.defaultTestLoader.loadTestsFromName(test_id).run(result)
    except Exception:  # noqa: BLE001
        return test_id, 1, [("ERROR", test_id, traceback.format_exc())], 0, time.perf_counter() - t0
    bad = [("FAIL", str(t), s) for t, s in result.failures] + [("ERROR", str(t), s) for t, s in result.errors]
    bad += [("UNEXPECTED SUCCESS", str(t), "") for t in result.unexpectedSuccesses]
    return test_id, result.testsRun, bad, len(result.skipped), time.perf_counter() - t0


def main(argv):
    _init()
    t0 = time.perf_counter()
    loader = unittest.defaultTestLoader
    suite = loader.loadTestsFromNames(argv) if argv else loader.discover(str(HERE), top_level_dir=str(HERE))
    ids = list(_ids(suite))
    ids.sort(key=lambda i: next((n for n, p in enumerate(FIRST) if i.startswith(p)), len(FIRST)))
    workers = int(os.environ.get("DESLOP_TEST_WORKERS") or min(4, max(1, (os.cpu_count() or 2) // 2)))
    ran = skipped = 0
    bad = []
    with multiprocessing.get_context("spawn").Pool(workers, initializer=_init) as pool:
        for _id, n, b, s, _sec in pool.imap_unordered(_one, ids):
            ran, skipped = ran + n, skipped + s
            bad += b
            sys.stderr.write("F" if b else ".")
            sys.stderr.flush()
    sys.stderr.write("\n")
    for kind, name, text in bad:
        sys.stderr.write("=" * 70 + f"\n{kind}: {name}\n" + "-" * 70 + f"\n{text}\n")
    full = " (full)" if os.environ.get("DESLOP_FULL_TESTS", "").strip().lower() in ("1", "true", "yes", "on") else ""
    sys.stderr.write("-" * 70 + f"\nRan {ran} tests in {time.perf_counter() - t0:.1f}s{full}, {workers} processes\n\n")
    sys.stderr.write((f"FAILED ({len(bad)} failing)" if bad else "OK") + (f" (skipped={skipped})" if skipped else "") + "\n")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
