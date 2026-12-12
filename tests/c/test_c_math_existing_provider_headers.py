"""Existing owned binary64 runtime declarations, not new math implementations."""
import ast
import hashlib
from pathlib import Path
import re
import subprocess

import pytest

from pcc.backend.elf_x86_64 import parse_relocatable
from pcc.backend.owned_object_emit import emit_owned_object
from pcc.frontends.c.evaluator.c_evaluator import _compile_preprocessed_translation_unit_artifact
from pcc.frontends.c.preprocessor import preprocess

ROOT = Path(__file__).resolve().parents[2]
TARGET = "x86_64-unknown-linux-gnu"
UNARY = ("sin","cos","tan","fabs","floor","ceil","sqrt","log10","log","exp","rint","log2","erf","erfc")
BINARY = ("fmod","pow","hypot","atan2")
FUNCTIONS = {name: 1 for name in UNARY} | {name: 2 for name in BINARY}


def test_declared_math_functions_match_existing_runtime_source_abi():
    text = (ROOT/"pcc/runtime/py/freestanding_libc_numeric.py").read_text()
    owners = {}
    for node in ast.parse(text).body:
        if not isinstance(node, ast.FunctionDef):
            continue
        for dec in node.decorator_list:
            if (isinstance(dec, ast.Call) and isinstance(dec.func, ast.Name)
                    and dec.func.id == "c_abi_export" and len(dec.args) == 1
                    and isinstance(dec.args[0], ast.Constant)
                    and dec.args[0].value in FUNCTIONS):
                assert dec.args[0].value not in owners
                owners[dec.args[0].value] = node
    assert set(owners) == set(FUNCTIONS)
    for name,arity in FUNCTIONS.items():
        node = owners[name]
        assert len(node.args.args) == arity
        assert all(isinstance(arg.annotation, ast.Name) and arg.annotation.id=="float"
                   for arg in node.args.args)
        assert isinstance(node.returns, ast.Name) and node.returns.id=="float"


def _compile(source, unit):
    text = preprocess(source, target_triple=TARGET)
    artifact = _compile_preprocessed_translation_unit_artifact(unit,text,target_triple=TARGET)
    return artifact["ir_text"],emit_owned_object(artifact["ir_text"],TARGET)


def test_public_c_math_calls_do_not_use_implicit_int(monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("owned math header probe invoked an external compiler")
    monkeypatch.setattr(subprocess,"Popen",forbidden)
    source="#include <math.h>\n"
    for name,arity in FUNCTIONS.items():
        args="x" if arity==1 else "x,y"
        source+=f"double probe_{name}(double x,double y){{return {name}({args});}}\n"
    text,payload=_compile(source,"math_existing_providers")
    for name,arity in FUNCTIONS.items():
        params=", ".join(["double"]*arity)
        assert re.search(r"declare(?: [^\n@]+)* double @"+name+r"\("+params+r"\)",text) is not None, name
    symbols={s.name for s in parse_relocatable(payload).symbols if s.name and not s.section_index}
    assert symbols==set(FUNCTIONS)


def _stock_meson_prototype_probe():
    path=ROOT/"projects/numpy-2.4.4/vendored-meson/meson/mesonbuild/compilers/mixins/clike.py"
    raw=path.read_bytes()
    assert hashlib.sha256(raw).hexdigest()=="98edd10882878b80fc1ee2430be5d7dcac014771de2cf86e1cdfcf2d87164748"
    tree=ast.parse(raw)
    selected={}
    for function_name,names in (("_have_prototype_templ",("head","main")),
                                ("has_function",("stubs_fail",))):
        functions=[node for node in ast.walk(tree) if isinstance(node,ast.FunctionDef)
                   and node.name==function_name]
        assert len(functions)==1
        assignments={node.targets[0].id:node.value.value for node in functions[0].body
                     if isinstance(node,ast.Assign) and len(node.targets)==1
                     and isinstance(node.targets[0],ast.Name)
                     and isinstance(node.value,ast.Constant)
                     and isinstance(node.value.value,str)}
        for key in names:selected[key]=assignments[key]
    return selected["head"]+selected["stubs_fail"]+selected["main"]


@pytest.mark.parametrize("name", FUNCTIONS)
def test_exact_stock_meson_math_prototype_produces_owned_unresolved_symbol(name,monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("owned stock math object probe invoked an external compiler")
    monkeypatch.setattr(subprocess,"Popen",forbidden)
    source=_stock_meson_prototype_probe().format(prefix="#include <math.h>",func=name)
    _,payload=_compile(source,"stock_math_"+name)
    symbols={s.name for s in parse_relocatable(payload).symbols if s.name and not s.section_index}
    assert symbols=={name}
    # Object-only: the actual runtime link probe is a separate qualification.
