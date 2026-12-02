"""Fail when a tracked source file carries a comment that is not on the allowlist.

The rule follows pstack's comment-sicko agent: a comment that narrates what the
code does, labels a section, or keeps dead code around is deleted, and anything
surprising in our own code is fixed by renaming, extracting or typing rather
than explained. A script cannot tell an essential comment from narration, so
this check bans every comment except two kinds:

- tool directives (shebang, encoding, noqa, type: ignore, pragma, fmt, ruff,
  pyright, mypy, SPDX license identifiers), which are instructions to a program;
- comments that start with ``why:``, for a constraint the code cannot express,
  such as behaviour forced by an external tool, platform or protocol. Review
  judges whether each one earns its place.

Docstrings are not comments and are not checked. Comments inside YAML block
scalars, such as shell inside a workflow ``run: |`` step, are not checked.
"""

from __future__ import annotations

import io
import re
import subprocess
import sys
import tokenize
from pathlib import Path

PYTHON_SUFFIXES = {".py"}
HASH_SUFFIXES = {".yml", ".yaml", ".sh", ".toml", ".cfg"}
HASH_NAMES = {".gitignore"}

DIRECTIVE = re.compile(
    r"""^\#(
        !                                   |
        \s*-\*-.*coding[:=]                 |
        \s*(noqa|type:\s*ignore|pragma:|fmt:\s*(on|off|skip)|ruff:|pyright:|mypy:|
           SPDX-License-Identifier:|yaml-language-server:)
    )""",
    re.VERBOSE,
)
JUSTIFIED = re.compile(r"^#\s*why:\s*\S")
DIRECTIVE_ANYWHERE = re.compile(r"#\s*(noqa|type:\s*ignore|pragma:)")


def allowed(comment: str) -> bool:
    return bool(DIRECTIVE.match(comment) or JUSTIFIED.match(comment))


def python_comments(text: str) -> list[tuple[int, str]]:
    tokens = tokenize.generate_tokens(io.StringIO(text).readline)
    return [(t.start[0], t.string) for t in tokens if t.type == tokenize.COMMENT]


def hash_comments(text: str) -> list[tuple[int, str]]:
    found = []
    block_indent = None
    for lineno, line in enumerate(text.splitlines(), 1):
        stripped = line.lstrip()
        indent = len(line) - len(stripped)
        if block_indent is not None:
            if not stripped or indent > block_indent:
                continue
            block_indent = None
        start = comment_start(line)
        if start is not None:
            found.append((lineno, line[start:].rstrip()))
            line = line[:start]
        if re.search(r":\s*[|>][-+0-9]*\s*$", line) or re.match(r"\s*-\s*[|>][-+0-9]*\s*$", line):
            block_indent = indent
    return found


def comment_start(line: str) -> int | None:
    quote = None
    escaped = False
    for i, ch in enumerate(line):
        if quote:
            if escaped:
                escaped = False
            elif ch == "\\" and quote == '"':
                escaped = True
            elif ch == quote:
                quote = None
        elif ch in "'\"" and (i == 0 or line[i - 1].isspace() or line[i - 1] in "[{,:"):
            quote = ch
        elif ch == "#" and (i == 0 or line[i - 1].isspace()):
            return i
    return None


def comments_in(path: Path) -> list[tuple[int, str]]:
    text = path.read_text(encoding="utf-8")
    if path.suffix in PYTHON_SUFFIXES:
        return python_comments(text)
    if path.suffix in HASH_SUFFIXES or path.name in HASH_NAMES:
        return hash_comments(text)
    return []


def tracked_files(root: Path) -> list[Path]:
    out = subprocess.run(["git", "ls-files"], cwd=root, capture_output=True, text=True, check=True)
    return [root / name for name in out.stdout.splitlines()]


def violations(paths: list[Path], root: Path) -> list[str]:
    report = []
    for path in paths:
        if not path.is_file():
            continue
        for lineno, comment in comments_in(path):
            if not allowed(comment):
                shown = path.relative_to(root) if path.is_relative_to(root) else path
                report.append(f"{shown}:{lineno}: {comment}")
    return report


def main(argv: list[str]) -> int:
    root = Path(__file__).resolve().parent.parent
    paths = [Path(a).resolve() for a in argv] if argv else tracked_files(root)
    report = violations(paths, root)
    for line in report:
        print(line)
    if report:
        print(
            f"\n{len(report)} comment(s) not allowed. Delete them, or make the code say it. "
            "A constraint the code cannot express may stay as '# why: ...'.",
            file=sys.stderr,
        )
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
