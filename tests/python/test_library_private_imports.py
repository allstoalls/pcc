"""A library module that pcc wrote imports only names that its helper modules have.

A helper that moves between private modules leaves such an import behind, and
only a program that imports the module finds out.
"""

import ast
from pathlib import Path

_STDLIB = Path(__file__).resolve().parents[2] / "pcc" / "stdlib"


def _bound_names(path: Path):
    """The names that the module binds anywhere, or None when ``import *``
    brings in more."""
    names = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            names.add(node.name)
        elif isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store):
            names.add(node.id)
        elif isinstance(node, (ast.Import, ast.ImportFrom)):
            for alias in node.names:
                if alias.name == "*":
                    return None
                names.add((alias.asname or alias.name).split(".")[0])
    return names


def test_private_modules_import_names_that_exist():
    bound = {}
    missing = []
    for path in sorted(_STDLIB.glob("_*.py")):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if not isinstance(node, ast.ImportFrom) or node.level or not (node.module or "").startswith("_"):
                continue
            source = _STDLIB / (node.module + ".py")
            if not source.exists():
                continue
            if source not in bound:
                bound[source] = _bound_names(source)
            names = bound[source]
            if names is not None:
                missing += [f"{path.name}: {node.module}.{alias.name}" for alias in node.names
                            if alias.name != "*" and alias.name not in names]
    assert missing == []
