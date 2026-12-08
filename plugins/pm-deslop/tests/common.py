"""Shared test setup. Every test runs against a temp store: DESLOP_HOME, HOME and USERPROFILE
point at a temp folder for the whole run, so nothing in your home folder is read or written."""
from __future__ import annotations

import atexit
import os
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile

sys.dont_write_bytecode = True
HERE = pathlib.Path(__file__).resolve().parent
PLUGIN = HERE.parent
SCRIPTS = PLUGIN / "scripts"
sys.path.insert(0, str(SCRIPTS))
CLI = str(SCRIPTS / "deslop.py")

FAKE_HOME = tempfile.mkdtemp(prefix="deslop-home-")
atexit.register(shutil.rmtree, FAKE_HOME, True)


def home_env(home):
    return {"HOME": str(home), "USERPROFILE": str(home), "DESLOP_HOME": str(pathlib.Path(home) / ".deslop")}


for _k in [k for k in os.environ if k.startswith("CLAUDE_PLUGIN_OPTION_") or k in ("DESLOP_CONFIG", "DESLOP_GATE_OFF")]:
    del os.environ[_k]
os.environ.update(home_env(FAKE_HOME))
ENV = dict(os.environ, PYTHONDONTWRITEBYTECODE="1", PYTHONIOENCODING="utf-8")

ESC = re.compile(r"\\U([0-9a-fA-F]{8})|\\u([0-9a-fA-F]{4})")


def unescape(s):
    """Test text stays ASCII: an em dash is written \\u2014 and decoded here."""
    return ESC.sub(lambda m: chr(int(m.group(1) or m.group(2), 16)), s)


# DESLOP_FULL_TESTS=1 (CI runs it on every push) runs the heavy end-to-end checks in full: every
# CLI call in its own Python process, the shell parity of every spelling, the 200 KB speed shapes,
# real hook runs and receipts on every case. The default run keeps a sample of each.
FULL = os.environ.get("DESLOP_FULL_TESTS", "").strip().lower() in ("1", "true", "yes", "on")
SAMPLE_EVERY = 8     # the default run starts one CLI call in this many as its own process
_CALLS = [0]


def sample(items, keep=6):
    """All of items in the full run; else every len/keep-th one, the first and last always in."""
    items = list(items)
    if FULL or len(items) <= keep:
        return items
    if keep < 2:
        return items[:1]
    step = len(items) / (keep - 1)
    picks = sorted({min(len(items) - 1, round(i * step)) for i in range(keep)})
    return [items[i] for i in picks]


class _Done:
    def __init__(self, args, returncode, stdout, stderr):
        self.args, self.returncode, self.stdout, self.stderr = args, returncode, stdout, stderr


def _run_here(args, stdin, e):
    """deslop.py's main in this process, with the env, stdin and outputs a process would have:
    the same result as a process start, without its 150 ms."""
    import contextlib  # noqa: PLC0415
    import io  # noqa: PLC0415
    import traceback  # noqa: PLC0415
    import deslop  # noqa: PLC0415
    out, err = io.StringIO(), io.StringIO()
    old_env, old_in = dict(os.environ), sys.stdin
    os.environ.clear()
    os.environ.update(e)
    # A process reads its stdin in text mode, so line ends arrive as "\n" whatever was sent.
    sys.stdin = io.StringIO((stdin or "").replace("\r\n", "\n").replace("\r", "\n"))
    try:
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                rc = deslop.main(list(args))
            except SystemExit as x:
                rc = x.code
            except Exception:  # noqa: BLE001
                traceback.print_exc()
                rc = 1
    finally:
        sys.stdin = old_in
        os.environ.clear()
        os.environ.update(old_env)
    if rc is None:
        rc = 0
    elif not isinstance(rc, int):
        err.write(f"{rc}\n")
        rc = 1
    return _Done(args, rc, out.getvalue(), err.getvalue())


def run(args, stdin=None, env=None, store=None):
    e = dict(env or ENV)
    if store:
        e["DESLOP_HOME"] = str(store)
    _CALLS[0] += 1
    if not FULL and _CALLS[0] % SAMPLE_EVERY:
        return _run_here(args, stdin, e)
    return subprocess.run([sys.executable, "-I", CLI] + list(args), input=stdin, capture_output=True,
                          text=True, encoding="utf-8", env=e, timeout=120)


class TempDir:
    def setUp(self):
        self.tmp = pathlib.Path(tempfile.mkdtemp(prefix="deslop-test-"))
        self.store = self.tmp / "store"

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def write(self, name, text):
        p = self.tmp / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
        return str(p)
