"""The owned POSIX fnmatch declaration, not an implementation or Readline build."""
from pathlib import Path
import subprocess

import pytest

from pcc.frontends.c.ast import c_ast
from pcc.frontends.c.parse.c_parser import CParser
from pcc.frontends.c.preprocessor import preprocess


ROOT = Path(__file__).resolve().parents[2]
TARGETS = (
    ("x86_64-unknown-linux-gnu", 1, 2),
    ("aarch64-unknown-linux-gnu", 1, 2),
    ("arm64-apple-darwin", 2, 1),
)
READLINE_INCLUDE = "#if defined (HAVE_FNMATCH)\n#  include <fnmatch.h>\n#endif"
BODY = """
int match_constants[] = {FNM_PATHNAME, FNM_NOESCAPE, FNM_PERIOD, FNM_NOMATCH};
int match_history(const char *pattern, const char *line) {
    return fnmatch(pattern, line, 0);
}
"""


@pytest.fixture(scope="module")
def parser():
    return CParser()


@pytest.fixture(autouse=True)
def no_external_preprocessor(monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError("fnmatch header regression must use the owned preprocessor")
    monkeypatch.setattr(subprocess, "Popen", forbidden)


def _scalar(node, name):
    assert isinstance(node, c_ast.TypeDecl)
    assert isinstance(node.type, c_ast.IdentifierType)
    assert node.type.names == [name]


@pytest.mark.parametrize("target,pathname,noescape", TARGETS)
@pytest.mark.parametrize("readline", [False, True])
def test_fnmatch_header_has_target_abi_and_external_declaration(parser, target, pathname, noescape, readline):
    if readline:
        source = (ROOT / "projects/readline-8.2/histsearch.c").read_text(encoding="utf-8")
        assert source.count(READLINE_INCLUDE) == 1
        assert "fnmatch (string, line, 0)" in source
        includes = "#define HAVE_FNMATCH 1\n" + READLINE_INCLUDE + "\n"
    else:
        includes = "#include <fnmatch.h>\n"
    text = preprocess(includes + "#include <fnmatch.h>\n" + BODY, target_triple=target)
    tree = parser.parse(text, filename="fnmatch_contract.c")
    declarations = [node for node in tree.ext if isinstance(node, c_ast.Decl) and node.name == "fnmatch"]
    assert len(declarations) == 1
    decl = declarations[0]
    assert isinstance(decl.type, c_ast.FuncDecl)
    _scalar(decl.type.type, "int")
    params = decl.type.args.params
    assert len(params) == 3
    for param in params[:2]:
        assert isinstance(param.type, c_ast.PtrDecl)
        _scalar(param.type.type, "char")
        assert "const" in param.type.type.quals
    _scalar(params[2].type, "int")
    assert not any(isinstance(node, c_ast.FuncDef) and node.decl.name == "fnmatch" for node in tree.ext)
    values = next(node for node in tree.ext if isinstance(node, c_ast.Decl) and node.name == "match_constants")
    assert [int(node.value) for node in values.init.exprs] == [pathname, noescape, 4, 1]
    call = next(node for node in tree.ext if isinstance(node, c_ast.FuncDef) and node.decl.name == "match_history")
    result = call.body.block_items[0]
    assert isinstance(result, c_ast.Return)
    assert isinstance(result.expr, c_ast.FuncCall)
    assert result.expr.name.name == "fnmatch"
    assert result.expr.args.exprs[2].value == "0"
