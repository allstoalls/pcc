import sys
from pathlib import Path

import pytest

from pcc.frontends.c.parse.c_parser import (
    CParser,
    _DEFAULT_PLY_LEXTAB,
    _DEFAULT_PLY_YACCTAB,
    _default_ply_cache_dir,
)
from scripts import extract_c_parser_actions


def test_cparser_ignores_stale_yacctab_without_tabversion(tmp_path, monkeypatch):
    (tmp_path / "yacctab.py").write_text(
        "# stale parser table from another environment\n"
        "_lr_action = {}\n",
        encoding="utf-8",
    )

    monkeypatch.syspath_prepend(str(tmp_path))
    sys.modules.pop("yacctab", None)
    try:
        parser = CParser(
            lex_optimize=False,
            yacc_debug=False,
            yacc_optimize=False,
            yacctab="yacctab",
            taboutputdir=str(tmp_path),
        )
        ast = parser.parse("int value;")
        assert ast is not None
    finally:
        sys.modules.pop("yacctab", None)


def test_default_cparser_uses_stable_cache_and_does_not_dirty_cwd(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)

    parser = CParser()
    ast = parser.parse("int value;")

    assert ast is not None
    assert not (tmp_path / "yacctab.py").exists()
    assert not (tmp_path / "lextab.py").exists()
    assert not (tmp_path / "parser.out").exists()

    cache_dir = Path(_default_ply_cache_dir())
    assert (cache_dir / f"{_DEFAULT_PLY_YACCTAB}.py").exists()
    assert (cache_dir / f"{_DEFAULT_PLY_LEXTAB}.py").exists()



def test_default_cached_lexer_recognizes_c_nonnewline_whitespace():
    # Both the table builder and a subsequent cached parser must accept
    # form feed and vertical tab without treating them as newlines.
    for _ in range(2):
        ast = CParser().parse("int\fvalue;\n\vint next;")
        assert [decl.name for decl in ast.ext] == ["value", "next"]
        assert [decl.coord.line for decl in ast.ext] == [1, 2]


def test_the_grammar_actions_are_what_the_extractor_writes():
    # An edit of the generated file is lost at the next run of the script.
    assert extract_c_parser_actions.main(["--check"]) == 0


def test_the_extractor_names_an_import_that_its_header_lacks(tmp_path, monkeypatch):
    source = tmp_path / "c_parser.py"
    source.write_text("class CParser:\n    def p_one(self, p):\n        p[0] = elsewhere(c_ast.Break())\n")
    monkeypatch.setattr(extract_c_parser_actions, "SRC", source)
    with pytest.raises(SystemExit, match="does not import elsewhere$"):
        extract_c_parser_actions.render()
