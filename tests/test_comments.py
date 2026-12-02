"""Tests for tools/check_comments.py, in both directions: what it must reject and what it must let through."""
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import check_comments as cc


class TestCommentCheck(unittest.TestCase):
    def flagged(self, name, text):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / name
            p.write_text(text)
            return [line.split(": ", 1)[1] for line in cc.violations([p], Path(d))]

    def test_narration_is_rejected(self):
        self.assertEqual(self.flagged("a.py", "# load the data\nx = 1\n"), ["# load the data"])

    def test_trailing_comment_is_rejected(self):
        self.assertEqual(self.flagged("a.py", "x = 1  # one\n"), ["# one"])

    def test_commented_out_code_is_rejected(self):
        self.assertEqual(self.flagged("a.py", "# x = compute()\n"), ["# x = compute()"])

    def test_yaml_comment_is_rejected(self):
        self.assertEqual(self.flagged("a.yaml", "# section\nkey: 1  # trailing\n"),
                         ["# section", "# trailing"])

    def test_workflow_comment_is_rejected(self):
        self.assertEqual(self.flagged("ci.yml", "jobs:\n  # banner\n  a: 1\n"), ["# banner"])

    def test_directives_pass(self):
        text = ("#!/usr/bin/env python3\n# -*- coding: utf-8 -*-\n"
                "import os  # noqa: F401\nx = y  # type: ignore[name-defined]\n"
                "if x:  # pragma: no cover\n    pass\n# fmt: off\n# SPDX-License-Identifier: MIT\n")
        self.assertEqual(self.flagged("a.py", text), [])

    def test_narration_behind_a_directive_is_rejected(self):
        for comment in ("# type: ignore  # because the loader is untyped",
                        "# noqa: E501 because it is long", "# noqa-ish, this narrates",
                        "# pragma: we load the data here", "# mypy: loads the data",
                        "# fmt: off for now", "# ruff: noqa the lot",
                        "# SPDX-License-Identifier: MIT, says the header"):
            with self.subTest(comment=comment):
                self.assertEqual(self.flagged("a.py", f"x = 1  {comment}\n"), [comment])

    def test_chained_directives_pass(self):
        text = ("x = y  # type: ignore[name-defined]  # noqa: E501, F821\n"
                "# mypy: ignore-errors\n# pyright: basic, reportMissingImports=false\n"
                "# ruff: noqa: E402\nz = w  # pyright: ignore[reportUndefinedVariable]\n")
        self.assertEqual(self.flagged("a.py", text), [])

    def test_shebang_only_counts_on_line_one(self):
        self.assertEqual(self.flagged("a.py", "x = 1\n#!/bin/sh\n"), ["#!/bin/sh"])

    def test_bare_string_statement_is_rejected(self):
        text = ('"""Module docstring."""\n\n\nclass C:\n    """Class docstring."""\n\n'
                '    def f(self):\n        """Function docstring."""\n'
                '        "now transform it"\n        return 1\n')
        self.assertEqual(self.flagged("a.py", text), ["bare string: 'now transform it'"])

    def test_bare_string_in_else_finally_and_except_is_rejected(self):
        text = ("def f():\n    try:\n        pass\n    except ValueError:\n        'in except'\n"
                "    else:\n        'in else'\n    finally:\n        'in finally'\n"
                "    for x in ():\n        pass\n    else:\n        'in for-else'\n")
        self.assertEqual(self.flagged("a.py", text),
                         ["bare string: 'in except'", "bare string: 'in else'",
                          "bare string: 'in finally'", "bare string: 'in for-else'"])

    def test_unparseable_and_unreadable_files_are_reported(self):
        self.assertEqual(len(self.flagged("a.py", "def f(:\n")), 1)
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "b.py"
            p.write_bytes(b"x = '\xff'\n")
            [report] = cc.violations([p], Path(d))
            self.assertIn("unreadable", report)

    def test_gitignore_comment_is_rejected(self):
        self.assertEqual(self.flagged(".gitignore", "# caches\n__pycache__/\n"), ["# caches"])

    def test_why_passes_but_an_empty_why_does_not(self):
        self.assertEqual(self.flagged("a.py", "# why: the vendor API returns 200 on error\n"), [])
        self.assertEqual(self.flagged("a.py", "# why:\n"), ["# why:"])

    def test_hash_inside_a_string_is_not_a_comment(self):
        self.assertEqual(self.flagged("a.py", 'x = "# not a comment"\ny = f"{x}#1"\n'), [])
        self.assertEqual(self.flagged("a.yaml", 'a: "# no"\nb: \'# no\'\nc: x#y\nd: "a \\" # no"\n'), [])

    def test_apostrophe_in_a_plain_scalar_does_not_hide_a_comment(self):
        self.assertEqual(self.flagged("a.yaml", "why: the brief's premise  # hidden\n"), ["# hidden"])

    def test_yaml_block_scalar_is_not_checked(self):
        text = "run: |\n  # shell comment\n  echo hi\nnext: 1  # after\n"
        self.assertEqual(self.flagged("a.yml", text), ["# after"])

    def test_key_after_a_list_item_block_scalar_is_checked(self):
        text = "steps:\n  - run: |\n      # shell\n      echo hi\n    name: x  # after\n"
        self.assertEqual(self.flagged("ci.yml", text), ["# after"])

    def test_markdown_is_not_checked(self):
        self.assertEqual(self.flagged("a.md", "# Heading\n"), [])

    def test_cli_exits_nonzero_on_a_violation(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "a.py"
            p.write_text("# narration\n")
            r = subprocess.run([sys.executable, str(ROOT / "tools" / "check_comments.py"), str(p)],
                               capture_output=True, text=True)
            self.assertEqual(r.returncode, 1)
            self.assertIn("# narration", r.stdout)


if __name__ == "__main__":
    unittest.main()
