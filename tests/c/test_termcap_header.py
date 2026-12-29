"""Owned Linux termcap declarations; no terminal implementation or host fallback."""

from pathlib import Path
import subprocess

import pytest

from pcc.backend import elf_x86_64 as elf
from pcc.backend.owned_elf_link import link_inputs
from pcc.backend.owned_object_emit import emit_owned_object
from pcc.frontends.c.ast import c_ast
from pcc.frontends.c.evaluator.c_evaluator import _compile_preprocessed_translation_unit_artifact
from pcc.frontends.c.parse import make_c_parser
from pcc.frontends.c.preprocessor import preprocess


ROOT = Path(__file__).resolve().parents[2]
TARGETS = (("x86_64-unknown-linux-gnu", elf.EM_X86_64),
           ("aarch64-unknown-linux-gnu", elf.EM_AARCH64))
FUNCTIONS = {
    "tgetent": ("int", ("char*", "const char*")),
    "tgetflag": ("int", ("const char*",)),
    "tgetnum": ("int", ("const char*",)),
    "tgetstr": ("char*", ("const char*", "char**")),
    "tgoto": ("char*", ("const char*", "int", "int")),
    "tputs": ("int", ("const char*", "int", "int(*)(int)")),
}
GLOBALS = {"PC": "char", "UP": "char*", "BC": "char*", "ospeed": "short"}
BODY = """
int put_character(int c) { return c; }
int termcap_probe(void) {
    char buffer[64];
    char *area = buffer;
    int result = tgetent(buffer, "dumb") + tgetflag("am") + tgetnum("co");
    char *capability = tgetstr("cl", &area);
    char *expanded = tgoto(capability, 0, 0);
    result += tputs(expanded, 1, put_character);
    result += PC + ospeed + (UP != BC);
    return result;
}
"""


@pytest.fixture(autouse=True)
def no_external_tools(monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError("termcap header regression must use owned tools")
    monkeypatch.setattr(subprocess, "Popen", forbidden)


def _type(node):
    if isinstance(node, c_ast.PtrDecl):
        if isinstance(node.type, c_ast.FuncDecl):
            result, parameters = _signature(node.type)
            return result + "(*)(" + ",".join(parameters) + ")"
        return _type(node.type) + "*"
    assert isinstance(node, c_ast.TypeDecl)
    return " ".join(node.quals + node.type.names)


def _signature(node):
    assert isinstance(node, c_ast.FuncDecl)
    return _type(node.type), tuple(_type(arg.type) for arg in node.args.params)


def _assert_declarations(source):
    tree = make_c_parser().parse(source)
    for name, signature in FUNCTIONS.items():
        declarations = [node for node in tree.ext if isinstance(node, c_ast.Decl)
                        and node.name == name]
        assert len(declarations) == 1
        assert _signature(declarations[0].type) == signature
    for name, signature in GLOBALS.items():
        declarations = [node for node in tree.ext if isinstance(node, c_ast.Decl)
                        and node.name == name]
        assert len(declarations) == 1
        assert declarations[0].storage == ["extern"]
        assert declarations[0].init is None
        assert _type(declarations[0].type) == signature
    assert not any(isinstance(node, c_ast.FuncDef) and node.decl.name in FUNCTIONS
                   for node in tree.ext)


@pytest.mark.parametrize("target,machine", TARGETS)
def test_termcap_owned_exact_declarations_and_original_readline_include(target, machine):
    source = preprocess("""
#include <termcap.h>
#include <termcap.h>
#ifdef NCURSES_VERSION
#error owned declaration header must not pretend to supply a particular library version
#endif
""", target_triple=target)
    _assert_declarations(source)
    readline = ROOT / "projects/readline-8.2"
    actual = preprocess("""
#define HAVE_TERMCAP_H 1
#define SPEED_T_IN_SYS_TYPES 1
#include "tcap.h"
""", base_dir=str(readline), target_triple=target)
    _assert_declarations(actual)


@pytest.mark.parametrize("target,machine", TARGETS)
def test_termcap_object_requires_external_provider(target, machine, tmp_path):
    source = preprocess("#include <termcap.h>\n" + BODY, target_triple=target)
    compiled = _compile_preprocessed_translation_unit_artifact(
        "termcap_contract", source, target_triple=target)
    ir = compiled["ir_text"]
    assert "py_cpy_" not in ir
    obj = emit_owned_object(ir, target)
    parsed = elf.parse_relocatable(obj)
    assert parsed.machine == machine
    for name in FUNCTIONS.keys() | GLOBALS.keys():
        found = [symbol for symbol in parsed.symbols if symbol.name == name]
        assert len(found) == 1
        assert found[0].section_index == elf.SHN_UNDEF
    path = tmp_path / "termcap.o"
    path.write_bytes(obj)
    with pytest.raises(elf.ElfError, match="undefined static ELF symbols:") as exc:
        link_inputs(target=target, output=str(tmp_path / "unresolved"), objects=[str(path)], entry="termcap_probe")
    for name in FUNCTIONS.keys() | GLOBALS.keys():
        assert name in str(exc.value)


def test_darwin_has_the_same_declarations_and_states_its_version():
    source = preprocess("#include <termcap.h>\n#ifndef NCURSES_VERSION\n#error no version\n#endif\n",
                        target_triple="arm64-apple-darwin")
    _assert_declarations(source)


def test_termcap_does_not_claim_unsupported_target():
    with pytest.raises(RuntimeError, match="termcap.h: unsupported target ABI"):
        preprocess("#include <termcap.h>\n", target_triple="x86_64-pc-windows-msvc")
