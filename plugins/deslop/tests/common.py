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


def run(args, stdin=None, env=None, store=None):
    e = dict(env or ENV)
    if store:
        e["DESLOP_HOME"] = str(store)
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
