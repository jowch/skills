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

Each directive must match its tool's own grammar to the end of the comment, so
``# type: ignore  # because ...`` fails. A bare string used as a statement,
anywhere but the first line of a module, class or function, counts as a
comment. Docstrings are not checked, and neither are comments inside YAML block
scalars, such as shell inside a workflow ``run: |`` step.
"""

from __future__ import annotations

import ast
import io
import re
import subprocess
import sys
import tokenize
from pathlib import Path

PYTHON_SUFFIXES = {".py"}
HASH_SUFFIXES = {".yml", ".yaml"}
HASH_NAMES = {".gitignore"}

CODES = r"[A-Z]+[0-9]+(,\s*[A-Z]+[0-9]+)*"
SETTINGS = r"[\w-]+(=[\w.-]+|\[[\w-]+(,\s*[\w-]+)*\])?(,\s*[\w-]+(=[\w.-]+)?)*"
DIRECTIVES = [
    re.compile(p + r"\s*$") for p in (
        rf"noqa(:\s*{CODES})?",
        r"type:\s*ignore(\[[\w-]+(,\s*[\w-]+)*\])?",
        r"pragma:\s*no\s+(cover|branch)",
        r"fmt:\s*(on|off|skip)",
        rf"ruff:\s*noqa(:\s*{CODES})?",
        rf"pyright:\s*{SETTINGS}",
        rf"mypy:\s*{SETTINGS}",
        r"SPDX-License-Identifier:\s*[\w.+-]+(\s+(AND|OR|WITH)\s+[\w.+-]+)*",
        r"yaml-language-server:\s*\$schema=\S+",
    )
]
SHEBANG = re.compile(r"#!\S.*$")
CODING = re.compile(r"#.*coding[:=]\s*[-\w.]+")
JUSTIFIED = re.compile(r"#\s*why:\s*\S")


def allowed(comment: str, lineno: int = 0) -> bool:
    if lineno == 1 and SHEBANG.fullmatch(comment):
        return True
    if lineno in (1, 2) and CODING.match(comment):
        return True
    if JUSTIFIED.match(comment):
        return True
    parts = [p.strip() for p in re.split(r"(?:^|\s)#", comment)][1:]
    return bool(parts) and all(any(d.fullmatch(p) for d in DIRECTIVES) for p in parts)


def python_comments(text: str) -> list[tuple[int, str]]:
    tokens = tokenize.generate_tokens(io.StringIO(text).readline)
    found = [(t.start[0], t.string) for t in tokens if t.type == tokenize.COMMENT]
    return sorted(found + bare_strings(ast.parse(text)))


def bare_strings(tree: ast.AST) -> list[tuple[int, str]]:
    found = []
    for node in ast.walk(tree):
        statements = [s for field in ("body", "orelse", "finalbody")
                      if isinstance(getattr(node, field, None), list)
                      for s in getattr(node, field)]
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            statements = statements[1:]
        for stmt in statements:
            if (isinstance(stmt, ast.Expr) and isinstance(stmt.value, ast.Constant)
                    and isinstance(stmt.value.value, str)):
                found.append((stmt.lineno, f"bare string: {stmt.value.value.strip()[:60]!r}"))
    return found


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
            item = re.match(r"(\s*-\s+)[^\s|>]", line)
            block_indent = len(item.group(1)) if item else indent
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
    try:
        text = path.read_text(encoding="utf-8")
    except UnicodeDecodeError as exc:
        return [(0, f"unreadable: {exc}")]
    if path.suffix in PYTHON_SUFFIXES:
        try:
            return python_comments(text)
        except (SyntaxError, tokenize.TokenError) as exc:
            return [(getattr(exc, "lineno", None) or 0, f"unparseable: {exc}")]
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
            if not allowed(comment, lineno):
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
