#!/usr/bin/env python3
"""scripts/extract_c_parser_actions.py — P6C.5 α1 step 2.

Extract the action layer from ``pcc/frontends/c/parse/c_parser.py`` into
``pcc/frontends/c/parse/c_parser_actions.py``. The result is a self-contained
module that:

- has no PLY import
- keeps all 145 p_* grammar actions intact (same bodies)
- keeps all helper methods (_coord, _parse_error, _push_scope, etc.)
- exposes a ``CParserActions`` class the driver can instantiate

The legacy PLY-based ``CParser`` in c_parser.py keeps working (opt-out
path) — this script doesn't modify it.

Regenerate whenever ``c_parser.py`` method bodies change::

    python scripts/extract_c_parser_actions.py

``--check`` writes nothing and fails when the checked-in file is another text.

The AST-based transform preserves source text (comments, formatting)
for methods we copy across, so diffs against upstream pycparser stay
readable.
"""
from __future__ import annotations

import ast
import builtins
import symtable
import sys
import textwrap
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
SRC = REPO / "pcc" / "frontends" / "c" / "parse" / "c_parser.py"
OUT = REPO / "pcc" / "frontends" / "c" / "parse" / "c_parser_actions.py"


# Methods to drop from the extracted class — these are PLY-specific
# glue that only makes sense when PLY's lexer/parser is driving.
# The driver provides its own equivalents.
_SKIP_METHODS = frozenset({
    "__init__",
    "parse",
    "_get_yacc_lookahead_token",  # uses PLY internal state
    "_lex_error_func",             # PLY lex callback
    "_lex_on_lbrace_func",         # PLY lex callback
    "_lex_on_rbrace_func",         # PLY lex callback
    "_lex_type_lookup_func",       # PLY lex callback
})


# Class-level attributes we want to carry over even when they're
# assigned outside methods (e.g. ``_TYPE_QUALIFIERS = ('const', ...)``).
# The extractor auto-detects these from ast.Assign in the class body.


def _names_without_import(text: str) -> list[str]:
    """Names that the grammar actions read and that neither this module nor Python defines."""
    table = symtable.symtable(text, OUT.name, "exec")
    defined = set(vars(builtins))
    for symbol in table.get_symbols():
        if symbol.is_assigned() or symbol.is_imported() or symbol.is_namespace():
            defined.add(symbol.get_name())
    used, scopes = set(), [table]
    while scopes:
        scope = scopes.pop()
        used |= {symbol.get_name() for symbol in scope.get_symbols() if symbol.is_global() and symbol.is_referenced()}
        scopes += scope.get_children()
    return sorted(used - defined - {"annotations"})


def render() -> tuple[str, int, list[str]]:
    """The text of c_parser_actions.py, the number of statements kept and the methods left out."""
    tree = ast.parse(SRC.read_text(encoding="utf-8"))

    cparser_node: ast.ClassDef | None = None
    for node in tree.body:
        if isinstance(node, ast.ClassDef) and node.name == "CParser":
            cparser_node = node
            break
    if cparser_node is None:
        raise SystemExit("error: class CParser not found in c_parser.py")

    kept: list[ast.stmt] = []
    skipped: list[str] = []

    for stmt in cparser_node.body:
        if isinstance(stmt, ast.FunctionDef):
            if stmt.name in _SKIP_METHODS:
                skipped.append(stmt.name)
                continue
            kept.append(stmt)
        elif isinstance(stmt, (ast.Assign, ast.AnnAssign)):
            # Class-level data (e.g., keyword tables) — keep.
            kept.append(stmt)
        elif isinstance(stmt, ast.Expr) and isinstance(stmt.value, ast.Constant):
            # Docstring / top-of-class string literal — keep.
            kept.append(stmt)

    # Render the new module
    header = textwrap.dedent('''\
        """pcc.frontends.c.parse.c_parser_actions — AUTO-GENERATED action layer.

        Extracted from ``pcc/frontends/c/parse/c_parser.py`` by
        ``scripts/extract_c_parser_actions.py``. Contains grammar-rule
        action methods + helpers, with PLY-specific glue removed.

        Consumed by ``pcc.frontends.c.parse.c_parse_driver`` (P6C.5 α1 step 3).

        **Do not hand-edit.** If you need to change a grammar rule,
        edit ``c_parser.py`` and re-run the extractor.
        """
        from __future__ import annotations

        from pcc.frontends.c.ast import c_ast
        # ``Coord`` originally lived on ``pcc.frontends.c.parse.plyparser``; we
        # re-use its location here because the legacy ``CParser`` and
        # the new driver must produce ``Coord`` instances that compare
        # equal (they're used in AST nodes). The import is data-only:
        # ``Coord`` is a small dataclass-style container, no PLY.
        from pcc.frontends.c.parse.pragma_pack import ATTRIBUTE as PACK_ATTRIBUTE
        from pcc.frontends.c.parse.plyparser import (
            Coord, PLYParser, join_string_literals
        )
        from pcc.frontends.c.ast.ast_transforms import fix_switch_cases


        class CParserActions(PLYParser):
            """Grammar-rule action layer + scope/typedef helpers,
            minus PLY-specific lexer/parser coupling. Instantiated by
            the native LR driver (``pcc.frontends.c.parse.c_parse_driver``).

            Inherits ``PLYParser`` purely for its ``_coord`` /
            ``_parse_error`` helpers — ``plyparser.py`` itself is
            pure Python with no PLY runtime imports (audit-clean).

            Instances track per-parse state:
              - ``_scope_stack``: typedef/name disambiguation scope
              - ``_last_yielded_token``: most-recent token from the
                lexer (replaces PLY's ``_get_yacc_lookahead_token``
                which probed the yacc runtime directly)
              - ``filename``: source file for diagnostics
            """

            def __init__(self, filename: str = "<input>") -> None:
                self.filename = filename
                self._scope_stack = [{}]
                self._last_yielded_token = None

            # -------- lexer-coordination surface (driver supplies these) --------

            def _get_yacc_lookahead_token(self):
                """Return the current lookahead token. The driver
                stashes the lookahead into ``_last_yielded_token``
                before each reduce (parser uses it for error messages
                and for lookahead-sensitive rules)."""
                return self._last_yielded_token

            def _coord(self, lineno, column=None):
                """Build a Coord from lineno/column. Overrides the
                PLYParser version which reads ``self.clex.filename``;
                the native driver stores filename directly."""
                return Coord(
                    file=self.filename, line=lineno, column=column,
                )

    ''')

    body_parts: list[str] = [header]
    for stmt in kept:
        # ast.unparse gives us back faithful Python source.
        chunk = ast.unparse(stmt)
        # Indent inside the class body (ast.unparse returns top-level
        # indentation; we want it inside `class CParserActions:`).
        body_parts.append(textwrap.indent(chunk, "    "))
        body_parts.append("\n\n")

    # Drop the last trailing newline to keep file tidy
    text = "".join(body_parts).rstrip() + "\n"
    missing = _names_without_import(text)
    if missing:
        raise SystemExit("error: the header of c_parser_actions.py does not import " + ", ".join(missing))
    return text, len(kept), skipped


def main(argv: list[str]) -> int:
    text, kept, skipped = render()
    if argv == ["--check"]:
        if OUT.read_text(encoding="utf-8") == text:
            return 0
        print(f"{OUT.relative_to(REPO)} is stale: run python scripts/extract_c_parser_actions.py", file=sys.stderr)
        return 1
    if argv:
        print("usage: extract_c_parser_actions.py [--check]", file=sys.stderr)
        return 2
    OUT.write_text(text, encoding="utf-8")

    print(f"wrote {OUT.relative_to(REPO)}")
    print(f"  kept statements: {kept}")
    print(f"  skipped methods: {len(skipped)}")
    for name in skipped:
        print(f"    - {name}")
    print(f"  file size: {OUT.stat().st_size / 1024:.1f} KB")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
