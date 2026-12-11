"""Maintainability figures computed with `ast`, without any dependency (SPEC 4.6).

Lines of code leave out blank lines and full-line comments. Cyclomatic complexity is per function:
1 + its `if` (statements and expressions), `for`, `while`, `except`, boolean operators (one per
extra operand) and comprehensions, nested functions and classes counted on their own.
"""

from __future__ import annotations

import ast
from collections.abc import Iterable, Iterator
from pathlib import Path
from typing import Any

SKIPPED_DIRS = {".venv", "node_modules", "__pycache__", "dist", ".mypy_cache", ".ruff_cache"}
_BRANCHES = (
    ast.If,
    ast.IfExp,
    ast.For,
    ast.AsyncFor,
    ast.While,
    ast.ExceptHandler,
    ast.comprehension,
)
_SCOPES = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)


def files_under(root: Path, suffixes: tuple[str, ...]) -> list[Path]:
    found = []
    for path in sorted(root.rglob("*")):
        skipped = SKIPPED_DIRS.intersection(path.relative_to(root).parts)
        if path.is_file() and path.name.endswith(suffixes) and not skipped:
            found.append(path)
    return found


def code_lines(text: str, comment_prefixes: tuple[str, ...]) -> int:
    return sum(
        1
        for line in text.splitlines()
        if line.strip() and not line.strip().startswith(comment_prefixes)
    )


def _own_nodes(function: ast.AST) -> Iterator[ast.AST]:
    """The nodes of a function body, without entering nested functions or classes."""
    stack = list(ast.iter_child_nodes(function))
    while stack:
        node = stack.pop()
        yield node
        if not isinstance(node, _SCOPES):
            stack.extend(ast.iter_child_nodes(node))


def complexity(function: ast.AST) -> int:
    score = 1
    for node in _own_nodes(function):
        if isinstance(node, _BRANCHES):
            score += 1
        elif isinstance(node, ast.BoolOp):
            score += len(node.values) - 1
    return score


def functions_of(tree: ast.AST) -> list[ast.AST]:
    return [n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef | ast.AsyncFunctionDef)]


def python_size(paths: Iterable[Path]) -> dict[str, int]:
    files = loc = 0
    scores: list[int] = []
    for path in paths:
        text = path.read_text(encoding="utf-8")
        files += 1
        loc += code_lines(text, ("#",))
        scores += [complexity(f) for f in functions_of(ast.parse(text))]
    return {
        "files": files,
        "loc": loc,
        "functions": len(scores),
        "complexity_sum": sum(scores),
        "complexity_max": max(scores, default=0),
    }


def frontend_size(root: Path) -> dict[str, int]:
    paths = files_under(root, (".ts", ".tsx"))
    prefixes = ("//", "/*", "*", "*/")
    return {
        "files": len(paths),
        "loc": sum(code_lines(p.read_text(encoding="utf-8"), prefixes) for p in paths),
    }


def _is_test_file(path: Path) -> bool:
    return path.name.startswith("test_") or path.name.endswith("_test.py")


def test_counts(repo: Path) -> dict[str, int]:
    backend = [p for p in files_under(repo / "backend" / "tests", (".py",)) if _is_test_file(p)]
    tests = sum(
        1
        for path in backend
        for node in functions_of(ast.parse(path.read_text(encoding="utf-8")))
        if getattr(node, "name", "").startswith("test")
    )
    frontend = files_under(repo / "frontend" / "src", (".test.ts", ".test.tsx"))
    return {"backend_files": len(backend), "backend_tests": tests, "frontend_files": len(frontend)}


def section(repo: Path, verify_seconds: float | None) -> dict[str, Any]:
    """The `maintainability` section of a measure file."""
    src = repo / "backend" / "src"
    return {
        "engine": python_size(files_under(src / "clashpilot" / "planning", (".py",))),
        "backend": python_size(files_under(src, (".py",))),
        "frontend": frontend_size(repo / "frontend" / "src"),
        "tests": test_counts(repo),
        "verify_seconds": verify_seconds,
    }
