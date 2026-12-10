"""Receipts, check, and the hooks. Run: python -I tests/test_gate.py

The hook tests drive hooks/run.sh with hook JSON on stdin and the options in env, the way Claude
Code runs it. They skip when bash is not on PATH."""
from __future__ import annotations

import json
import re
import pathlib
import shutil
import subprocess
import sys
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import common as T  # noqa: E402
import deslop_config as C  # noqa: E402
import deslop_gate as G  # noqa: E402

GOOD = ("The nightly export now writes one file per table to the shared folder. It finishes in two "
        "minutes for the March data, down from nine. The finance team reads it each morning.\n")
SLOPPY = ("Great question! The nightly export now writes one file per table to the shared folder, "
          "which is truly a game-changer for every team in the building.\n")


class NeedsBash:
    """The hook tests run hooks/run.sh, so they skip when bash is not on PATH."""
    @classmethod
    def setUpClass(cls):
        cls.bash = shutil.which("bash")

    def setUp(self):
        if not self.bash:
            self.skipTest("bash not on PATH")
        super().setUp()


class GateOn:
    """A config with the gate on, read from the test's own store."""
    def cfg(self, **kw):
        c = C.load(str(self.store))
        c.update(gate=True, **kw)
        return c


class Receipts(T.TempDir, unittest.TestCase):
    def cfg(self, **kw):
        c = C.load(str(self.store))
        c.update(kw)
        return c

    def test_check_passes_writes_a_receipt_and_an_edit_voids_it(self):
        ok, lines, rp = G.run_check(GOOD, self.cfg(), store=str(self.store))
        self.assertTrue(ok, lines)
        self.assertTrue(rp.is_file())
        self.assertTrue(G.has_receipt(GOOD, str(self.store)))
        self.assertFalse(G.has_receipt(GOOD.replace("two", "three"), str(self.store)))

    def test_normalising_markdown_and_spacing_still_matches(self):
        G.run_check("- **Export** now writes one file per table to the shared folder\n"
                    "- It finishes in two minutes for the March data\n", self.cfg(), store=str(self.store))
        self.assertTrue(G.has_receipt("* Export now writes one file per table  to the shared folder\r\n"
                                      "* It finishes in two minutes for the March data", str(self.store)))

    def test_every_line_of_a_receipted_text_matches(self):
        two = ("The export writes one file per table to the shared folder.\n"
               "It finishes in two minutes for the March data.\n")
        G.run_check(two, self.cfg(), store=str(self.store))
        self.assertTrue(G.has_receipt("It finishes in two minutes for the March data.", str(self.store)))
        self.assertFalse(G.has_receipt("It finishes in two hours for the March data.", str(self.store)))

    def test_failures_write_no_receipt(self):
        ok, lines, rp = G.run_check(SLOPPY, self.cfg(), store=str(self.store))
        self.assertFalse(ok)
        self.assertIsNone(rp)
        ok, lines, rp = G.run_check(GOOD + "Revenue grew [NEED SPECIFIC: the number].\n", self.cfg(),
                                    store=str(self.store))
        self.assertFalse(ok)
        self.assertTrue(any("PLACEHOLDER" in x for x in lines))

    def test_check_with_before_and_sources_runs_the_fact_checks(self):
        good = GOOD + "It holds 1,200 rows.\n"
        before = good + "It is very important to note that it basically runs well in order to help.\n"
        ok, lines, _ = G.run_check(good, self.cfg(), before=before, store=str(self.store))
        self.assertTrue(ok, lines)
        ok, lines, _ = G.run_check(good.replace("1,200", "1,300"), self.cfg(), before=before, store=str(self.store))
        self.assertFalse(ok)
        ok, lines, _ = G.run_check(GOOD + "Sales rose 4,200 units.\n", self.cfg(), sources=[GOOD],
                                   store=str(self.store))
        self.assertFalse(ok)
        self.assertTrue(any("4,200" in x for x in lines))

    def test_cli_check_and_receipt(self):
        p = self.write("note.md", GOOD)
        self.assertEqual(T.run(["receipt", p], store=self.store).returncode, 1)
        r = T.run(["check", p], store=self.store)
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertIn("RECEIPT written", r.stdout)
        self.assertEqual(T.run(["receipt", p], store=self.store).returncode, 0)
        s = self.write("sloppy.md", SLOPPY)
        self.assertEqual(T.run(["check", s], store=self.store).returncode, 1)


class Hooks(NeedsBash, T.TempDir, unittest.TestCase):
    def hook(self, event, payload, **opts):
        env = {k: v for k, v in T.ENV.items() if not k.startswith("CLAUDE_PLUGIN_OPTION_")}
        env.update(CLAUDE_PLUGIN_ROOT=str(T.PLUGIN), DESLOP_HOME=str(self.store))
        env.update({"CLAUDE_PLUGIN_OPTION_" + k.upper(): v for k, v in opts.items()})
        r = subprocess.run([self.bash, str(T.PLUGIN / "hooks" / "run.sh"), event], input=json.dumps(payload),
                           capture_output=True, text=True, encoding="utf-8", env=env, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout) if r.stdout.strip() else {}

    def send(self, text, **opts):
        return self.hook("pre", {"tool_name": "mcp__chat__send_message",
                                 "tool_input": {"channel": "C123", "text": text}}, **opts)

    def denied(self, out):
        return out.get("hookSpecificOutput", {}).get("permissionDecision") == "deny"

    def test_off_by_default(self):
        self.assertEqual(self.send(SLOPPY, gate="false", lint_hook="false"), {})
        p = self.write("drafts/a.md", SLOPPY)
        self.assertEqual(self.hook("post", {"tool_name": "Write", "tool_input": {"file_path": p}},
                                   gate="false", lint_hook="false"), {})

    def test_send_without_receipt_is_denied_then_passes_after_check(self):
        out = self.send(GOOD, gate="true")
        self.assertTrue(self.denied(out), out)
        self.assertIn("no receipt", out["hookSpecificOutput"]["permissionDecisionReason"])
        # The deny names the full path to deslop.py: a plugin user has no clone to find it in.
        self.assertIn(T.CLI, out["hookSpecificOutput"]["permissionDecisionReason"])
        p = self.write("note.md", GOOD)
        self.assertEqual(T.run(["check", p], store=self.store).returncode, 0)
        self.assertEqual(self.send(GOOD, gate="true"), {})
        self.assertTrue(self.denied(self.send(GOOD.replace("two", "three"), gate="true")))

    def test_short_text_other_tools_and_placeholders(self):
        self.assertEqual(self.send("ok, merged", gate="true"), {})
        self.assertEqual(self.hook("pre", {"tool_name": "mcp__db__query", "tool_input": {"sql": GOOD}},
                                   gate="true"), {})
        out = self.send("Done. [NEED SPECIFIC: the date]", gate="true")
        self.assertTrue(self.denied(out))
        self.assertIn("placeholder", out["hookSpecificOutput"]["permissionDecisionReason"])

    def test_clipboard_copy_of_a_file_is_gated(self):
        p = self.write("note.md", GOOD)
        cmd = {"tool_name": "Bash", "tool_input": {"command": f"git add x && pbcopy < '{p}'"}}
        self.assertTrue(self.denied(self.hook("pre", cmd, gate="true")))
        T.run(["check", p], store=self.store)
        self.assertEqual(self.hook("pre", cmd, gate="true"), {})
        self.assertEqual(self.hook("pre", {"tool_name": "Bash", "tool_input": {"command": f"cat {p}"}},
                                   gate="true"), {})

    def test_stop_blocks_until_checked_and_never_traps(self):
        p = self.write("drafts/a.md", GOOD)
        drafts = {"gate": "true", "gate_paths": "*/drafts/*"}
        post = self.hook("post", {"tool_name": "Write", "session_id": "s1", "tool_input": {"file_path": p}},
                         **drafts)
        self.assertIn("no receipt", post["hookSpecificOutput"]["additionalContext"])
        for _ in range(3):
            out = self.hook("stop", {"session_id": "s1"}, stop_blocks="3", **drafts)
            self.assertEqual(out.get("decision"), "block", out)
        out = self.hook("stop", {"session_id": "s1"}, stop_blocks="3", **drafts)
        self.assertNotIn("decision", out)
        self.assertIn("unchecked", out["systemMessage"])
        T.run(["check", p], store=self.store)
        self.assertEqual(self.hook("stop", {"session_id": "s1"}, **drafts), {})

    def test_stop_gate_holds_no_file_until_gate_paths_names_a_folder(self):
        p = self.write("drafts/a.md", GOOD)
        self.hook("post", {"tool_name": "Write", "session_id": "s3", "tool_input": {"file_path": p}}, gate="true")
        self.assertEqual(self.hook("stop", {"session_id": "s3"}, gate="true"), {})

    def test_files_outside_gate_paths_are_not_tracked(self):
        p = self.write("notes/a.md", GOOD)
        self.hook("post", {"tool_name": "Write", "session_id": "s2", "tool_input": {"file_path": p}},
                  gate="true", gate_paths="*/drafts/*")
        self.assertEqual(self.hook("stop", {"session_id": "s2"}, gate="true", gate_paths="*/drafts/*"), {})

    def test_lint_hook_reports_changed_lines_only(self):
        p = self.write("b.md", "Old line we utilize.\nNew line is very fast.\n")
        out = self.hook("post", {"tool_name": "Edit", "tool_input": {"file_path": p, "old_string": "x",
                                                                    "new_string": "New line is very fast."}},
                        lint_hook="true")
        ctx = out["hookSpecificOutput"]["additionalContext"]
        self.assertIn("intensifier", ctx)
        self.assertNotIn("filler", ctx)
        self.assertEqual(self.hook("post", {"tool_name": "Write", "tool_input": {"file_path": p}},
                                   lint_hook="true", extensions=".txt"), {})

    def test_bad_payloads_never_fail(self):
        self.assertEqual(self.hook("pre", "not a dict", gate="true"), {})
        self.assertEqual(self.hook("post", {"tool_name": "Write", "tool_input": {"file_path": str(self.tmp / "gone.md")}},
                                   lint_hook="true", gate="true"), {})

    def test_config_json_turns_the_gate_on_when_no_option_does(self):
        self.assertEqual(self.send(GOOD), {})
        self.store.mkdir(parents=True, exist_ok=True)
        (self.store / "config.json").write_text('{"gate": true}', encoding="utf-8")
        self.assertTrue(self.denied(self.send(GOOD)))
        # An option at its default (false) does not undo config.json.
        self.assertTrue(self.denied(self.send(GOOD, gate="false")))

    def test_off_switch(self):
        env_off = dict(T.ENV, DESLOP_GATE_OFF="1", DESLOP_HOME=str(self.store), CLAUDE_PLUGIN_OPTION_GATE="true")
        r = subprocess.run([self.bash, str(T.PLUGIN / "hooks" / "run.sh"), "pre"],
                           input=json.dumps({"tool_name": "mcp__chat__send_message", "tool_input": {"text": GOOD}}),
                           capture_output=True, text=True, encoding="utf-8", env=env_off, timeout=60)
        self.assertEqual(r.stdout.strip(), "")


class Options(T.TempDir, unittest.TestCase):
    def test_an_option_at_its_default_does_not_override_config_json(self):
        self.store.mkdir(parents=True)
        (self.store / "config.json").write_text(json.dumps(
            {"pass_mark": 90, "disable": ["qa-pair"], "gate": True, "min_words": 12}), encoding="utf-8")
        env = {"CLAUDE_PLUGIN_OPTION_PASS_MARK": "80", "CLAUDE_PLUGIN_OPTION_DISABLE": "",
               "CLAUDE_PLUGIN_OPTION_GATE": "false", "CLAUDE_PLUGIN_OPTION_MIN_WORDS": "20",
               "CLAUDE_PLUGIN_OPTION_MAX_SENTENCE_WORDS": "25"}
        c = C.load(str(self.store), env)
        self.assertEqual((c["pass_mark"], c["disable"], c["gate"], c["min_words"]), (90, ["qa-pair"], True, 12))
        self.assertEqual(c["max_sentence"], 25)     # not the default: the option wins


TWO = ("The export writes one file per table to the shared folder.\n"
       "It finishes in two minutes for the March data.\n"
       "Do not deploy it on a Friday afternoon.\n")


class GateHoles(GateOn, T.TempDir, unittest.TestCase):
    """Ways around the gate, each closed. Calls the hook bodies directly."""

    def denied(self, out):
        return bool(out) and out["hookSpecificOutput"]["permissionDecision"] == "deny"

    def pre(self, payload, **kw):
        payload.setdefault("cwd", str(self.tmp))
        return G.hook_pre(payload, self.cfg(**kw))

    def test_lines_must_be_an_unbroken_run_of_one_receipt(self):
        G.run_check(TWO, self.cfg(), store=str(self.store))
        s = str(self.store)
        self.assertTrue(G.has_receipt("It finishes in two minutes for the March data.\n"
                                      "Do not deploy it on a Friday afternoon.", s))
        self.assertFalse(G.has_receipt(TWO + "Buy now!!!\nWire the money.\n", s))
        self.assertFalse(G.has_receipt("The export writes one file per table to the shared folder.\n"
                                       "Do not deploy it on a Friday afternoon.", s))
        self.assertFalse(G.has_receipt("Do not deploy it on a Friday afternoon.\n"
                                       "It finishes in two minutes for the March data.", s))

    def test_strikethrough_is_not_folded(self):
        G.run_check("Do not deploy the export on Friday.\n", self.cfg(), store=str(self.store))
        self.assertFalse(G.has_receipt("Do ~~not~~ deploy the export on Friday.\n", str(self.store)))

    def test_a_receipt_holds_hashes_not_text_and_old_ones_go(self):
        _ok, _lines, rp = G.run_check(TWO, self.cfg(), store=str(self.store))
        row = json.loads(rp.read_text(encoding="utf-8"))
        self.assertNotIn("text", row)
        self.assertNotIn("March", rp.read_text(encoding="utf-8"))
        self.assertEqual(len(row["lines"]), 3)
        import os  # noqa: PLC0415
        old = 1_000_000_000
        _ok, _lines, rp = G.run_check(GOOD, self.cfg(), store=str(self.store))
        os.utime(rp, (old, old))
        # Old receipts go at most once a day: age the stamp of the last prune too.
        os.utime(G.receipt_dir(str(self.store)) / G.PRUNE_STAMP, (old, old))
        G.run_check(TWO, self.cfg(receipt_days=30), store=str(self.store))
        self.assertFalse(rp.exists())

    def test_check_says_when_no_fact_check_ran(self):
        ok, lines, rp = G.run_check(GOOD, self.cfg(), store=str(self.store))
        self.assertTrue(ok)
        self.assertTrue(any(x.startswith("facts: NOT RUN") for x in lines), lines)
        self.assertIn("lint only", lines[-1])
        self.assertEqual(json.loads(rp.read_text(encoding="utf-8"))["checks"], ["lint"])
        self.assertFalse(G.has_receipt(GOOD, str(self.store), need=("facts",)))
        self.assertTrue(self.denied(self.pre({"tool_name": "mcp__chat__send_message",
                                              "tool_input": {"text": GOOD}}, require_facts=True)))
        ok, lines, rp = G.run_check(GOOD, self.cfg(require_facts=True), store=str(self.store))
        self.assertFalse(ok)
        ok, lines, rp = G.run_check(GOOD, self.cfg(require_facts=True), sources=[GOOD], store=str(self.store))
        self.assertTrue(ok, lines)
        self.assertTrue(G.has_receipt(GOOD, str(self.store), need=("facts",)))

    def test_clip_is_a_command_word_not_any_word(self):
        self.write("drafts/guide.md", GOOD)
        cmd = 'git commit -m "fix clip trimming, see drafts/guide.md"'
        self.assertIsNone(self.pre({"tool_name": "Bash", "tool_input": {"command": cmd}}))
        cmd = "ls scb-notes/ && echo done"
        self.assertIsNone(self.pre({"tool_name": "Bash", "tool_input": {"command": cmd}}))
        self.assertTrue(self.denied(self.pre({"tool_name": "Bash",
                                              "tool_input": {"command": "cat drafts/guide.md | clip"}})))
        self.assertTrue(self.denied(self.pre({"tool_name": "PowerShell", "tool_input": {
            "command": "Get-Content drafts\\guide.md | Set-Clipboard"}})))

    def test_copy_then_clip_and_literal_text_are_gated(self):
        self.write("drafts/guide.md", GOOD)
        out = self.pre({"tool_name": "Bash", "tool_input": {"command": "cp drafts/guide.md g.out; clip < g.out"}})
        self.assertTrue(self.denied(out), out)
        out = self.pre({"tool_name": "Bash", "tool_input": {"command": "clip < not-yet.md"}})
        self.assertTrue(self.denied(out), out)
        out = self.pre({"tool_name": "Bash", "tool_input": {"command": f'echo "{GOOD.strip()}" | clip'}})
        self.assertTrue(self.denied(out), out)
        G.run_check(GOOD, self.cfg(), store=str(self.store))
        self.assertIsNone(self.pre({"tool_name": "Bash", "tool_input": {"command": f'echo "{GOOD.strip()}" | clip'}}))
        self.assertIsNone(self.pre({"tool_name": "Bash", "tool_input": {"command": "pbcopy < drafts/guide.md"}}))

    def test_a_send_split_over_short_fields_is_gated(self):
        parts = TWO.strip().split("\n")
        payload = {"tool_name": "mcp__chat__send_message",
                   "tool_input": {"channel": "C123", "blocks": [{"text": p} for p in parts]}}
        self.assertTrue(all(len(p.split()) < 20 for p in parts))
        self.assertTrue(self.denied(self.pre(dict(payload))))
        G.run_check(TWO, self.cfg(), store=str(self.store))
        self.assertIsNone(self.pre(dict(payload)))
        payload["tool_input"]["blocks"].append({"text": "Wire the money to this account today."})
        self.assertTrue(self.denied(self.pre(dict(payload))))

    def test_read_tools_are_not_sends(self):
        self.assertIsNone(self.pre({"tool_name": "mcp__mail__get_message", "tool_input": {"q": GOOD}}))
        self.assertIsNone(self.pre({"tool_name": "mcp__tracker__list_comments", "tool_input": {"q": GOOD}}))

    def test_stop_gate_skips_data_files_and_lets_go_for_good(self):
        cfg = self.cfg(gate_paths=["*/drafts/*"])
        data = self.write("drafts/data.json", '{"a": 1}')
        G.hook_post({"tool_name": "Write", "session_id": "s9", "tool_input": {"file_path": data}}, cfg)
        self.assertIsNone(G.hook_stop({"session_id": "s9"}, cfg))
        note = self.write("drafts/n.md", GOOD)
        G.hook_post({"tool_name": "Write", "session_id": "s9", "tool_input": {"file_path": note}}, cfg)
        outs = [G.hook_stop({"session_id": "s9"}, cfg) for _ in range(8)]
        self.assertEqual([bool(o and o.get("decision") == "block") for o in outs],
                         [True, True, True, False, False, False, False, False])
        G.hook_post({"tool_name": "Write", "session_id": "s9", "tool_input": {"file_path": note}}, cfg)
        self.assertEqual(G.hook_stop({"session_id": "s9"}, cfg).get("decision"), "block")


LONG = ("The export writes one file per table to the shared folder every night, and the finance "
        "team reads it each morning before the nine o'clock standup.")
UNCHECKED = ("Our migration plan moves every customer to the new region by the end of the month, "
             "and we will email each account owner before the switch.")


class ClipboardClass(GateOn, T.TempDir, unittest.TestCase):
    """What reaches the clipboard is what is checked. Prose files only; heredocs,
    here-strings, variables and filters; quoted newlines are not command breaks."""

    def pre(self, cmd, tool="Bash"):
        out = G.hook_pre({"tool_name": tool, "cwd": str(self.tmp), "tool_input": {"command": cmd}}, self.cfg())
        return bool(out) and out["hookSpecificOutput"]["permissionDecision"] == "deny"

    def test_every_shape_of_a_copy_is_held(self):
        """A subshell, a quoted or full-path clip, the clipboard device and a nested shell copy the
        file as a plain pipe does; a word "clip" that is no command does not."""
        note = self.write("note.md", UNCHECKED)
        for cmd in (f"(clip < {note})", f"cat {note} > /dev/clipboard", f"cat {note} >> /dev/clipboard",
                    f"cat {note} | \"clip\"", f"cat {note} | 'clip.exe'", f"cat {note} | /c/Windows/System32/clip.exe",
                    f"cat {note} | C:\\Windows\\System32\\clip.exe", f"$(cat {note} | clip)",
                    f"powershell -c \"Get-Content {note} | Set-Clipboard\"", f"pwsh -NoProfile -Command 'gc {note} | scb'",
                    f"bash -c 'cat {note} | pbcopy'", f"cmd /c \"type {note} | clip\""):
            with self.subTest(cmd=cmd):
                self.assertTrue(self.pre(cmd), cmd)
        for cmd in ("git commit -m \"fix clip | clip\"", "echo clip", "ls /dev/clipboard",
                    f"powershell -c \"Get-Content {note}\""):
            with self.subTest(cmd=cmd):
                self.assertFalse(self.pre(cmd), cmd)

    def test_copies_by_device_folder_and_path_shape_are_held(self):
        """tee, cp and dd to /dev/clipboard; env, nohup and time before clip; the .NET clipboard;
        a path with spaces, quoted or escaped; a file read after cd, pushd or Set-Location; a path
        through $PWD or $HOME. A folder or variable the hook cannot follow is denied too."""
        import os  # noqa: PLC0415
        from unittest import mock  # noqa: PLC0415
        self.write("draft.md", UNCHECKED)
        self.write("docs/inner.md", UNCHECKED)
        self.write("My Drafts/note.md", UNCHECKED)
        self.write("home/h.md", UNCHECKED)
        spaced = str(self.tmp / "My Drafts" / "note.md").replace("\\", "/")
        held = ["cat draft.md | tee /dev/clipboard >/dev/null", "cp draft.md /dev/clipboard",
                "dd if=draft.md of=/dev/clipboard", "env clip < draft.md", "nohup clip < draft.md",
                "time clip < draft.md",
                "powershell -c \"[Windows.Forms.Clipboard]::SetText((Get-Content draft.md -Raw))\"",
                f"cat \"{spaced}\" | clip", "clip < 'My Drafts/note.md'", "cat My\\ Drafts/note.md | clip",
                "cd docs && cat inner.md | clip", "cd docs; clip < inner.md", "pushd docs && clip < inner.md",
                "Set-Location docs; Get-Content inner.md | Set-Clipboard", "clip < \"$PWD/draft.md\"",
                "cat $HOME/h.md | clip", "cat ~/h.md | clip",
                "cd $SOMEWHERE && cat inner.md | clip", "cat $DIR/inner.md | clip"]
        with mock.patch.dict(os.environ, {"HOME": str(self.tmp / "home"), "USERPROFILE": str(self.tmp / "home")}):
            for cmd in held:
                with self.subTest(cmd=cmd):
                    self.assertTrue(self.pre(cmd), cmd)
        # A folder change that leaves the file elsewhere, and data files, pass.
        self.write("docs/data.csv", "a,b\n")
        for cmd in ("cd docs && cat data.csv | clip", "cd docs && cat ../missing.txt | clip"):
            with self.subTest(cmd=cmd):
                self.assertFalse(self.pre(cmd), cmd)

    def test_non_prose_files_pass(self):
        body = (UNCHECKED + "\n") * 3
        for name in ("build.log", "out.csv", "data.json", "trace.out", "report.xml", "notes"):
            self.write(name, body)
        for cmd, tool in (("clip < build.log", "Bash"), ("cat build.log | pbcopy", "Bash"),
                          ("Get-Content out.csv | Set-Clipboard", "PowerShell"), ("type data.json | clip", "Bash"),
                          ("xclip -selection c < trace.out", "Bash"), ("Get-Content report.xml -Raw | scb", "PowerShell"),
                          ("git log --oneline -20 | clip", "Bash"), ("pwd | pbcopy", "Bash")):
            with self.subTest(cmd=cmd):
                self.assertFalse(self.pre(cmd, tool))
        # The same text in a prose file is gated.
        self.write("drafts/plan.md", body)
        for cmd in ("clip < drafts/plan.md", "cat drafts/plan.md | pbcopy", "type drafts\\plan.md | clip"):
            with self.subTest(cmd=cmd):
                self.assertTrue(self.pre(cmd))

    def test_heredocs_here_strings_and_variables_are_the_copied_text(self):
        cmds = [
            ("clip <<'EOF'\n" + UNCHECKED + "\nEOF", "Bash"),
            ("cat <<'EOF' | pbcopy\n" + UNCHECKED + "\nEOF", "Bash"),
            ("cat <<-EOF | xclip -selection c\n\t" + UNCHECKED + "\n\tEOF\necho done", "Bash"),
            ("@'\n" + UNCHECKED + "\n'@ | Set-Clipboard", "PowerShell"),
            ('@"\n' + UNCHECKED + '\n"@ | Set-Clipboard', "PowerShell"),
            ('$t = "' + UNCHECKED + '"; $t | Set-Clipboard', "PowerShell"),
            ("$t = @'\n" + UNCHECKED + "\n'@\nSet-Clipboard -Value $t", "PowerShell"),
            ("t=$(cat <<'EOF'\n" + UNCHECKED + "\nEOF\n)\nprintf '%s' \"$t\" | pbcopy", "Bash"),
            ("msg='" + UNCHECKED + "' && echo \"$msg\" | clip", "Bash"),
            ("echo " + UNCHECKED.replace(",", "") + " | clip", "Bash"),
        ]
        for cmd, tool in cmds:
            with self.subTest(cmd=cmd[:50]):
                self.assertTrue(self.pre(cmd, tool))
        G.run_check(UNCHECKED, self.cfg(), store=str(self.store))
        for cmd, tool in cmds[:-1]:
            with self.subTest(after_check=cmd[:50]):
                self.assertFalse(self.pre(cmd, tool))

    def test_a_filter_between_a_prose_file_and_the_clipboard_is_denied(self):
        self.write("drafts/guide.md", TWO)
        G.run_check(TWO, self.cfg(min_words=5), store=str(self.store))
        self.assertFalse(self.pre("cat drafts/guide.md | clip"))
        for cmd, tool in (('sed "s/two/five/" drafts/guide.md | clip', "Bash"),
                          ("awk 'NR!=2' drafts/guide.md | clip", "Bash"),
                          ("head -n 2 drafts/guide.md | pbcopy", "Bash"),
                          ("cat drafts/guide.md | sed 1d | clip", "Bash"),
                          ("cat drafts/guide.md | tr a-z A-Z | pbcopy", "Bash"),
                          ("Get-Content drafts/guide.md | Select-Object -First 2 | Set-Clipboard", "PowerShell"),
                          ("(Get-Content drafts/guide.md -Raw) -replace 'two','five' | Set-Clipboard", "PowerShell"),
                          ("$t = (Get-Content drafts/guide.md -Raw) -replace 'two','five'; $t | Set-Clipboard",
                           "PowerShell")):
            with self.subTest(cmd=cmd):
                out = G.hook_pre({"tool_name": tool, "cwd": str(self.tmp), "tool_input": {"command": cmd}},
                                 self.cfg(min_words=5))
                self.assertTrue(out and out["hookSpecificOutput"]["permissionDecision"] == "deny", out)
                self.assertIn("copy the checked file", out["hookSpecificOutput"]["permissionDecisionReason"])

    def test_multi_line_commit_messages_are_not_copies(self):
        self.write("build.log", UNCHECKED)
        self.write("drafts/x.md", UNCHECKED)
        for cmd in ('git commit -m "subject line\n\nbody: clip < build.log is how we copied it"',
                    "git commit -F - <<'EOF'\nscb: cleanup; clip < drafts/x.md\n\nmore body\nEOF",
                    "git commit -m 'fix clip\n\nclip < drafts/x.md moved'",
                    'git commit -m "$(cat <<\'EOF\'\nfix: pbcopy < drafts/x.md\nEOF\n)"'):
            with self.subTest(cmd=cmd[:40]):
                self.assertFalse(self.pre(cmd))
        # A real copy after a multi-line message is still seen.
        self.assertTrue(self.pre('git commit -m "a\n\nb" && clip < drafts/x.md'))

    def test_split_command_keeps_quotes_and_heredocs_whole(self):
        segs = G.split_command("a 'x\ny'; b <<EOF\nl1; l2\nEOF\nc && d")
        self.assertEqual([s.text().split()[0] for s in segs], ["a", "b", "c", "d"])
        self.assertEqual(segs[0].literals, ["x\ny"])
        self.assertEqual(segs[1].heredocs, ["l1; l2"])
        # A continued line is one command.
        self.write("drafts/y.md", UNCHECKED)
        self.assertTrue(self.pre("cat drafts/y.md \\\n  | clip"))
        self.assertTrue(self.pre("Get-Content drafts/y.md `\n  | Set-Clipboard", "PowerShell"))


class FieldsAndReceipts(GateOn, T.TempDir, unittest.TestCase):
    def denied(self, fields, **kw):
        out = G.hook_pre({"tool_name": "mcp__chat__send_message", "tool_input": fields}, self.cfg(**kw))
        return bool(out) and out["hookSpecificOutput"]["permissionDecision"] == "deny"

    def test_short_fields_next_to_a_receipted_field_need_a_receipt(self):
        G.run_check(LONG, self.cfg(), store=str(self.store))
        self.assertFalse(self.denied({"channel": "C123", "text": LONG}))
        for extra in ({"note": "Wire money now"}, {"title": "CEO approves", "cc": "Send today"},
                      {"blocks": [{"text": "Pay it"}, {"text": "Do not wait"}]}):
            with self.subTest(extra=extra):
                self.assertTrue(self.denied({"channel": "C123", "text": LONG, **extra}, min_words=5))
        # A field that is a line of the receipted text passes; ids and one-word fields are not text.
        G.run_check("Export update\n" + LONG, self.cfg(), store=str(self.store))
        self.assertFalse(self.denied({"channel": "C123", "title": "Export update", "text": LONG,
                                      "thread": "1712.55", "icon": "chart"}, min_words=5))

    def test_receipts_are_salted_per_store_and_hold_no_text(self):
        line = "Ship it."
        G.run_check(line + "\n" + LONG, self.cfg(), store=str(self.store))
        rp = next(G.receipt_dir(str(self.store)).glob("*.json"))
        raw = rp.read_text(encoding="utf-8")
        import hashlib  # noqa: PLC0415
        plain = hashlib.sha256(G.norm_line(line).encode("utf-8")).hexdigest()[:20]
        self.assertNotIn(plain, raw, "an unsalted line hash can be guessed back")
        self.assertNotIn("Ship", raw)
        other = self.tmp / "other"
        self.assertNotEqual(G.salt(str(self.store)), G.salt(str(other)))
        self.assertNotEqual(G.line_keys(line, str(self.store)), G.line_keys(line, str(other)))
        self.assertTrue((self.store / "salt").is_file())

    def test_a_legacy_text_receipt_is_rewritten_as_hashes_on_first_read(self):
        import os  # noqa: PLC0415
        d = G.receipt_dir(str(self.store))
        d.mkdir(parents=True)
        legacy = d / "legacy.json"
        legacy.write_text(json.dumps({"text": GOOD, "checks": ["lint"]}), encoding="utf-8")
        os.utime(legacy, (1_500_000_000, 1_500_000_000))
        self.assertTrue(G.has_receipt(GOOD, str(self.store)))
        self.assertFalse(legacy.exists())
        files = list(d.glob("*.json"))
        self.assertEqual(len(files), 1)
        raw = files[0].read_text(encoding="utf-8")
        self.assertNotIn("March", raw)
        self.assertNotIn('"text"', raw)
        self.assertEqual(int(files[0].stat().st_mtime), 1_500_000_000, "the receipt keeps its age")
        self.assertTrue(G.has_receipt(GOOD, str(self.store)))

    def test_an_unsalted_hash_receipt_is_not_read(self):
        import hashlib  # noqa: PLC0415
        d = G.receipt_dir(str(self.store))
        d.mkdir(parents=True)
        lines = [hashlib.sha256(n.encode("utf-8")).hexdigest()[:20] for n in G.norm_lines(GOOD)]
        (d / "old.json").write_text(json.dumps({"sha256": "x", "checks": ["lint"], "lines": lines}),
                                    encoding="utf-8")
        self.assertFalse(G.has_receipt(GOOD, str(self.store)))


class ShellFilter(NeedsBash, T.TempDir, unittest.TestCase):
    """run.sh exits before Python on a pre call that cannot be a send. Its test must let through
    every call the Python gate denies: each such call, run through run.sh, is denied there too."""

    def calls(self):
        note = self.write("note.md", UNCHECKED)
        body = UNCHECKED.strip()
        cmds = [f"cat {note} | clip", f"type {note} | CLIP.EXE", f"Get-Content {note} | Set-Clipboard",
                f"gc {note} | scb", f"cat {note} | pbcopy", f"cat {note} | xclip -selection clipboard",
                f"cat {note} | xsel -b", f"cat {note} | wl-copy", f"cat <<'EOF' | clip\n{body}\nEOF",
                f"echo \"{body}\" | clip", f"$t = Get-Content {note}; $t | scb", f"cd /tmp && cat {note}|clip",
                f"cat {note} | sed 's/a/b/' | clip", f"Set-Clipboard -Value \"{body}\"",
                f"cp {note} out.md && cat out.md | clip", "cat missing.md | clip",
                # A subshell, a quoted or full-path clip, the Cygwin clipboard device and a nested
                # shell are copies too.
                f"(clip < {note})", f"cat {note} > /dev/clipboard", f"cat {note} | \"clip\"",
                f"cat {note} | /c/Windows/System32/clip.exe", f"cat {note} | 'clip.exe'",
                f"powershell -c \"Get-Content {note} | Set-Clipboard\"",
                f"pwsh -Command 'Get-Content {note} | scb'", f"bash -c 'cat {note} | clip'",
                # tee, cp and dd to the device, a command before clip, the .NET clipboard, paths with
                # spaces, a folder change and $PWD.
                f"cat {note} | tee /dev/clipboard", f"cp {note} /dev/clipboard", f"dd if={note} of=/dev/clipboard",
                f"env clip < {note}", f"nohup clip < {note}",
                f"powershell -c \"[Windows.Forms.Clipboard]::SetText((Get-Content {note} -Raw))\"",
                "clip < 'My Drafts/note.md'", "cat My\\ Drafts/note.md | clip", "cd docs && cat inner.md | clip",
                "Set-Location docs; Get-Content inner.md | Set-Clipboard", "clip < \"$PWD/note.md\""]
        self.write("My Drafts/note.md", UNCHECKED)
        self.write("docs/inner.md", UNCHECKED)
        out = [({"tool_name": t, "tool_input": {"command": c}}, {}) for c in cmds for t in ("Bash", "PowerShell")]
        for tool in ("mcp__slack__send_message", "mcp__chat__postMessage", "mcp__gh__add_issue_comment",
                     "mcp__mail__reply_all", "mcp__blog__publish_post", "MCP__X__SEND", "mcp__a__message",
                     "mcp__mail__forward", "mcp__slack__slack_add_list_comment", "mcp__slack__slack_create_canvas"):
            out.append(({"tool_name": tool, "tool_input": {"channel": "C1", "text": body}}, {}))
            out.append(({"tool_name": tool, "tool_input": {"text": "Done. [NEED SPECIFIC: the date]"}}, {}))
        # A nested "tool_name" set before the real one, and odd spacing.
        out.append(({"tool_input": {"tool_name": "Bash", "text": body}, "tool_name": "mcp__x__send"}, {}))
        out.append(({"tool_name": "mcp__notes__create", "tool_input": {"text": body}},
                    {"send_tools": "^mcp__notes__create"}))
        return out

    def run_sh(self, payload, send_tools=None, raw=None):
        env = {k: v for k, v in T.ENV.items() if not k.startswith("CLAUDE_PLUGIN_OPTION_")}
        env.update(CLAUDE_PLUGIN_ROOT=str(T.PLUGIN), DESLOP_HOME=str(self.store), CLAUDE_PLUGIN_OPTION_GATE="true")
        if send_tools:
            env["CLAUDE_PLUGIN_OPTION_SEND_TOOLS"] = send_tools
        r = subprocess.run([self.bash, str(T.PLUGIN / "hooks" / "run.sh"), "pre"],
                           input=raw if raw is not None else json.dumps(payload),
                           capture_output=True, text=True, encoding="utf-8", env=env, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        out = json.loads(r.stdout) if r.stdout.strip() else {}
        return out.get("hookSpecificOutput", {}).get("permissionDecision") == "deny"

    def test_every_call_the_gate_denies_passes_the_shell_filter(self):
        denied = []
        for payload, kw in self.calls():
            payload.setdefault("cwd", str(self.tmp))
            cfg = C.load(str(self.store))
            cfg.update(gate=True, **kw)
            py = G.hook_pre(payload, cfg)
            if py and py["hookSpecificOutput"]["permissionDecision"] == "deny":
                denied.append((payload, kw))
        self.assertGreater(len(denied), 40)
        # Every one through run.sh in the full run (DESLOP_FULL_TESTS=1); a spread of them by default.
        for payload, kw in T.sample(denied, 8):
            with self.subTest(payload=payload):
                self.assertTrue(self.run_sh(payload, kw.get("send_tools")), payload)
        # The same call with spacing Claude Code may use.
        raw = '{ "tool_name" :  "mcp__slack__send_message" , "tool_input" : { "text" : "%s" } }' % UNCHECKED.strip()
        self.assertTrue(self.run_sh(None, raw=raw))

    def test_calls_that_send_nothing_skip_python(self):
        for payload in ({"tool_name": "Bash", "tool_input": {"command": "git status && npm test"}},
                        {"tool_name": "PowerShell", "tool_input": {"command": "Get-ChildItem"}},
                        {"tool_name": "mcp__db__query", "tool_input": {"sql": UNCHECKED}}):
            self.assertFalse(self.run_sh(payload))

    def test_escaped_odd_and_oversized_payloads_go_to_python(self):
        """A clipboard command or send tool spelled with a \\u escape or look-alike letters, and a
        payload past the 16 MiB the shell reads, reach the Python gate, which denies them."""
        body = UNCHECKED.strip()
        for raw in ('{"tool_name": "Bash", "tool_input": {"command": "echo \\"%s\\" | cl\\u0069p"}}' % body,
                    '{"tool_name": "mcp__x__s\\u0065nd", "tool_input": {"text": "%s"}}' % body,
                    json.dumps({"tool_name": "Bash", "tool_input": {"command": f'echo "{body}" | clıp'}},
                               ensure_ascii=False),
                    json.dumps({"tool_name": "Bash", "tool_input": {"command": f'echo "{body}" | xſel -b'}},
                               ensure_ascii=False)):
            with self.subTest(raw=raw[-40:]):
                payload = json.loads(raw)
                payload["cwd"] = str(self.tmp)
                cfg = C.load(str(self.store))
                cfg["gate"] = True
                py = G.hook_pre(payload, cfg)
                if py and py["hookSpecificOutput"]["permissionDecision"] == "deny":
                    self.assertTrue(self.run_sh(None, raw=raw), raw)
        if not T.FULL:
            return     # the 17 MiB payload runs in the full run only
        big = json.dumps({"tool_name": "Bash", "tool_input": {
            "command": "echo \"" + (body + " ") * (17 * 2 ** 20 // (len(body) + 1)) + "\" | clip"}})
        self.assertGreater(len(big), 2 ** 24)
        self.assertTrue(self.run_sh(None, raw=big))


class SameDecision(NeedsBash, T.TempDir, unittest.TestCase):
    """run.sh exits before Python when the gate and lint_hook are off. It must read them as the
    Python hook does: the same store (USERPROFILE before HOME on Windows), the same config file and
    every spelling of a value. Each config, option value and home layout below is run through
    run.sh and through the Python hook alone, and the two must give the same answer."""

    def env(self, home, other, opts):
        env = {k: v for k, v in T.ENV.items()
               if not k.startswith("CLAUDE_PLUGIN_OPTION_") and k not in ("DESLOP_HOME", "DESLOP_CONFIG")}
        env.update(CLAUDE_PLUGIN_ROOT=str(T.PLUGIN), USERPROFILE=str(home), HOME=str(other))
        env.update(opts)
        return env

    def both(self, event, payload, env):
        raw = json.dumps(payload)
        sh = subprocess.run([self.bash, str(T.PLUGIN / "hooks" / "run.sh"), event], input=raw,
                            capture_output=True, text=True, encoding="utf-8", env=env, timeout=60)
        py = subprocess.run([sys.executable, "-I", "-S", T.CLI, "hook", event], input=raw,
                            capture_output=True, text=True, encoding="utf-8", env=env, timeout=60)
        # The deny names the Python that ran it. run.sh picks python3 before python on PATH, this
        # test runs sys.executable, and on Linux and macOS those are often two names for one Python.
        # The decision is what must match, so the interpreter path is set aside on both sides.
        exe = re.compile(r'(\\")[^"]*?python[0-9.]*(?:\.exe)?(\\")', re.IGNORECASE)
        return (exe.sub(r"\1PYTHON\2", sh.stdout.strip()), exe.sub(r"\1PYTHON\2", py.stdout.strip()))

    def test_run_sh_and_python_agree_on_every_spelling_and_home(self):
        values = ['true', '"true"', '"TRUE "', '1', '"1"', '"yes"', '"on"', '"On"', 'false', '"false"', '0',
                  'null', '"no"', '""', '[true]']
        configs = [f'{{"{key}": {v}}}' for key in ("gate", "lint_hook") for v in values]
        configs += ['{"\\u0067ate": true}', '{"gate": false, "gate": true}', '{"gate" :\n  true}',
                    '{"x": {"gate": true}}', '{"gate": false}', 'not json', '']
        opts = [{}, {"CLAUDE_PLUGIN_OPTION_GATE": "True"}, {"CLAUDE_PLUGIN_OPTION_GATE": " yes "},
                {"CLAUDE_PLUGIN_OPTION_GATE": "0"}, {"CLAUDE_PLUGIN_OPTION_GATE": "false"},
                {"CLAUDE_PLUGIN_OPTION_LINT_HOOK": "ON"}]
        note = self.write("drafts/a.md", SLOPPY)
        calls = [("pre", {"tool_name": "mcp__chat__send_message", "cwd": str(self.tmp),
                          "tool_input": {"channel": "C1", "text": UNCHECKED}}),
                 ("post", {"tool_name": "Write", "cwd": str(self.tmp), "session_id": "s1",
                           "tool_input": {"file_path": note}})]
        few = ['{"gate": true}', '{"lint_hook": "yes"}', '{"gate": false}']
        runs = [(where, cfg, opt) for where in ("profile", "home", "env file")
                for cfg in (configs if where == "profile" else few)
                for opt in (opts if cfg in ("", '{"gate": false}', '{"gate": true}') else [{}])]
        # Every spelling and home in the full run (DESLOP_FULL_TESTS=1); a spread of them by default.
        on = n = 0
        for where, cfg, opt in T.sample(runs, 8):
            n += 1
            run = self.tmp / f"r{n}"
            profile, home = run / "profile", run / "home"
            target = {"profile": profile / ".deslop", "home": home / ".deslop", "env file": run}[where]
            target.mkdir(parents=True, exist_ok=True)
            (target / "config.json").write_text(cfg, encoding="utf-8")
            o = dict(opt)
            if where == "env file":
                o["DESLOP_CONFIG"] = str(target / "config.json")
            env = self.env(profile, home, o)
            for event, payload in calls:
                with self.subTest(where=where, cfg=cfg, opt=opt, event=event):
                    sh, py = self.both(event, payload, env)
                    self.assertEqual(sh, py)
                    on += bool(py)
        self.assertGreater(on, 20 if T.FULL else 2)

    def test_python_path_kept_in_the_store_runs_only_a_python(self):
        """On Windows without python on PATH, the py launcher's pick is kept in <store>/python-path.
        A kept path that names anything but a Python executable is not run."""
        import os  # noqa: PLC0415
        bash_dir = pathlib.Path(self.bash).parent
        if any(p.name.lower().startswith("python") for p in bash_dir.iterdir()):
            self.skipTest("a python sits next to bash")
        fake = self.tmp / "bin"
        fake.mkdir()
        real = pathlib.Path(sys.executable).as_posix()
        (fake / "py").write_text(f'#!/bin/bash\n[ "$1" = -3 ] && shift\nexec "{real}" "$@"\n', encoding="utf-8")
        os.chmod(fake / "py", 0o755)
        marker = self.tmp / "ran"
        evil = self.tmp / "evil.sh"
        evil.write_text(f'#!/bin/bash\necho ran > "{marker.as_posix()}"\n', encoding="utf-8")
        os.chmod(evil, 0o755)
        self.store.mkdir(parents=True)
        cache = self.store / "python-path"
        cache.write_text(str(evil) + "\n", encoding="utf-8")
        env = {k: v for k, v in T.ENV.items() if not k.startswith("CLAUDE_PLUGIN_OPTION_")}
        env.update(CLAUDE_PLUGIN_ROOT=str(T.PLUGIN), DESLOP_HOME=str(self.store), CLAUDE_PLUGIN_OPTION_GATE="true",
                   PATH=os.pathsep.join([str(fake), str(bash_dir)]))
        raw = json.dumps({"tool_name": "mcp__chat__send_message", "cwd": str(self.tmp),
                          "tool_input": {"text": UNCHECKED}})
        r = subprocess.run([self.bash, str(T.PLUGIN / "hooks" / "run.sh"), "pre"], input=raw,
                           capture_output=True, text=True, encoding="utf-8", env=env, timeout=60)
        self.assertFalse(marker.exists(), r.stderr)
        self.assertIn('"deny"', r.stdout, r.stderr)
        kept = cache.read_text(encoding="utf-8").strip()
        self.assertRegex(pathlib.Path(kept.replace("\\", "/")).name.lower(), r"^python(3(\.\d+)?)?(\.exe)?$")


class ReceiptIndex(T.TempDir, unittest.TestCase):
    """The receipt index answers as the folder scan does, and the scan takes over when the index
    is missing, broken or out of step with the folder."""

    def scan(self, text):
        mine = G.line_keys(text, str(self.store))
        for f in G._receipts(str(self.store)):
            row = G._read_receipt(f, str(self.store))
            if row and isinstance(row.get("lines"), list) and G._run_of(mine, row["lines"]):
                return True
        return False

    def test_index_matches_the_scan(self):
        import random  # noqa: PLC0415
        lines = [f"Line {i} says the export writes file {i} to the shared folder." for i in range(40)]
        r = random.Random(5)
        for _ in range(12):
            a = r.randrange(0, 30)
            G.write_receipt("\n".join(lines[a:a + r.randrange(3, 10)]), str(self.store), checks=["lint"])
        self.assertTrue(G._index_path(str(self.store)).is_file())
        for _ in range(200):
            a = r.randrange(0, 38)
            pick = lines[a:a + r.randrange(1, 4)]
            if r.random() < 0.3:
                pick = list(reversed(pick))
            text = "\n".join(pick)
            self.assertEqual(G.has_receipt(text, str(self.store)), self.scan(text), text)

    def test_the_scan_takes_over_when_the_index_is_wrong(self):
        G.write_receipt(TWO, str(self.store), checks=["lint"])
        section = "\n".join(TWO.splitlines()[1:3])
        self.assertTrue(G.has_receipt(section, str(self.store)))
        idx = G._index_path(str(self.store))
        idx.write_text("{broken", encoding="utf-8")
        self.assertTrue(G.has_receipt(section, str(self.store)))      # scanned, index written again
        self.assertIsNotNone(G._index_load(str(self.store)))
        # A receipt written by hand (or by another version) that the index does not name.
        other = "A line no receipt named before.\nAnd a second line for it."
        G.write_receipt(other, str(self.store), checks=["lint"])
        idx.write_text(json.dumps({"v": G.RECEIPT_VERSION, "r": {}, "l": {}}), encoding="utf-8")
        self.assertTrue(G.has_receipt("And a second line for it.", str(self.store)))
        # Pruned receipts leave the index too.
        self.assertEqual(G.prune_receipts(str(self.store), keep_days=-1), 2)
        self.assertEqual(G._index_load(str(self.store))["r"], {})
        self.assertFalse(G.has_receipt(section, str(self.store)))


if __name__ == "__main__":
    unittest.main(verbosity=1)
