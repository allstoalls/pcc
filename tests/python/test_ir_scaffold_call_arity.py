"""Scaffold ``builder.call`` arities exist in ``pcc.ir.ir``.

``builder.call(fn, [a0, ..., aN-1])`` lowers to ``IRBuilder_call<N>``.
``py_func_new_static_def`` takes nine arguments, and ``pcc.ir.ir`` stopped
at ``IRBuilder_call8``: every host test passed (they compile user programs,
not the compiler), and Stage1 failed only when linking pcc1 on the undefined
``_user_pcc_ir_ir_IRBuilder_call9``. Each arity the lowering emits is now
defined, the compiler source never exceeds it, and a wider list fails at
compile time.
"""
import ast
from pathlib import Path
import re

import pytest

from pcc.frontends.python.codegen.ir_scaffold_lowering import ScaffoldUnsupportedError
from pcc.frontends.python.codegen.layer1 import L1CodeGen
from pcc.frontends.python.pipeline_context import build_closed_world_context
from pcc.frontends.python.type_infer import infer_module
from pcc1_gate import repo_root

_MAX = L1CodeGen._IR_SCAFFOLD_CALL_MAX_ARITY


def test_every_scaffold_call_arity_is_defined_by_pcc_ir():
    tree = ast.parse((repo_root() / "pcc/ir/ir.py").read_text(encoding="utf-8"))
    defined = {node.name: node for node in tree.body if isinstance(node, ast.FunctionDef)}
    for arity in range(_MAX + 1):
        node = defined.get(f"IRBuilder_call{arity}")
        assert node is not None, f"IRBuilder_call{arity}"
        params = [arg.arg for arg in node.args.args]
        assert params == ["builder", "fn"] + [f"arg{i}" for i in range(arity)] + ["name"]
        assert len(node.args.defaults) == 1


def test_compiler_source_literal_calls_fit_the_defined_arities():
    widest = []
    for path in sorted((repo_root() / "pcc").rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                    and node.func.attr == "call" and len(node.args) >= 2
                    and isinstance(node.args[1], (ast.List, ast.Tuple))
                    and len(node.args[1].elts) > _MAX
                    and not any(isinstance(e, ast.Starred) for e in node.args[1].elts)):
                widest.append(f"{path.relative_to(repo_root())}:{node.lineno}")
    assert widest == []


def test_compiler_source_names_each_operand_of_an_instruction():
    """The number of operands of a builder method is known where the compiler
    compiles itself: ``self.builder.store(*pair)`` stopped Stage1."""
    starred = []
    for path in sorted((repo_root() / "pcc/frontends/python").rglob("*.py")):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                    and isinstance(node.func.value, ast.Attribute) and node.func.value.attr == "builder"
                    and any(isinstance(value, ast.Starred) for value in node.args)):
                starred.append(f"{path.relative_to(repo_root())}:{node.lineno}")
    assert starred == []


def _source_ir(tmp_path, monkeypatch, code):
    monkeypatch.setenv("PCC_DIRECT_INDEXED_KERNEL_EMIT", "0")
    monkeypatch.setenv("PCC_DIRECT_INDEXED_KERNEL_CAPTURE", "0")
    source = tmp_path / "probe.py"
    source.write_text("from pcc.ir.compat import ir\n" + code)
    provider = repo_root() / "pcc/ir/ir.py"
    modules, exports, derived = build_closed_world_context(
        [str(provider), str(source)], ["pcc.ir.ir", "probe"])
    assert f"IRBuilder_call{_MAX}" in exports["pcc.ir.ir"]
    typed = infer_module(modules[-1], external_exports=exports, derived_class_map=derived)
    codegen = L1CodeGen(typed, emit_cpy_main_exitcode=False, ir_scaffold_mode="on")
    codegen._native_module_exports = exports
    return str(codegen.generate(typed))


def _scaffold_ir(tmp_path, monkeypatch, arity):
    operands = ", ".join(["operand"] * arity)
    return _source_ir(tmp_path, monkeypatch,
                      "def probe(fn, operand):\n    builder = ir.IRBuilder()\n"
                      "    return builder.call(fn, [" + operands + "])\n")


def test_expansion_uses_the_dynamic_provider_only_for_the_outer_display(tmp_path, monkeypatch):
    """PEP 448. A star in a display is not a single IR operand."""
    text = _source_ir(tmp_path, monkeypatch, """
def probe(fn, table, lhs, flag: bool):
    builder = ir.IRBuilder()
    builder.call(fn, [*table, lhs], name="membership")
    builder.call(fn, (lhs, *table, *table))
    builder.gep(lhs, [*table], inbounds=True)
    ir.FunctionType(lhs, (lhs, *table), var_arg=flag)
    ir.LiteralStructType([*table, lhs])
    ir.LiteralStructType((*table,), packed=True)
    return builder.call(fn, [builder.call(fn, [*table])])
""")
    actual = re.findall(r"\bcall ptr [^\n]*?@user_pcc_ir_ir_([A-Za-z_0-9]+)\(", text)
    assert [name for name in actual if name.startswith((
        "IRBuilder_call", "IRBuilder_gep", "FunctionType___init__", "LiteralStructType_",
    ))] == [
        "IRBuilder_call_dyn", "IRBuilder_call_dyn", "IRBuilder_gep_dyn_inbounds",
        "FunctionType___init___dyn", "LiteralStructType_dyn", "LiteralStructType_dyn_packed",
        "IRBuilder_call_dyn", "IRBuilder_call1",
    ]
    assert not re.search(r"\b(?:call|invoke)\b[^\n]*@py_cpy_", text)


def test_widest_literal_call_lowers_to_the_defined_variant(tmp_path, monkeypatch):
    text = _scaffold_ir(tmp_path, monkeypatch, _MAX)
    assert re.search(r"call ptr [^\n]*@user_pcc_ir_ir_IRBuilder_call%d\(" % _MAX, text)


def test_unpacked_display_can_exceed_the_last_fixed_provider(tmp_path, monkeypatch):
    operands = ", ".join(["operand"] * _MAX + ["*values"])
    text = _source_ir(tmp_path, monkeypatch,
                      "def probe(fn, operand, values):\n    builder = ir.IRBuilder()\n"
                      "    return builder.call(fn, [" + operands + "])\n")
    assert re.search(r"call ptr [^\n]*@user_pcc_ir_ir_IRBuilder_call_dyn\(", text)


def test_wider_literal_call_fails_at_compile_time(tmp_path, monkeypatch):
    with pytest.raises(ScaffoldUnsupportedError, match="IRBuilder_call0..IRBuilder_call%d" % _MAX):
        _scaffold_ir(tmp_path, monkeypatch, _MAX + 1)


_FUNCTION_TYPES = """
def probe(table, lhs, flag: bool):
    ir.FunctionType(lhs, table, %s)
    ir.FunctionType(lhs, [lhs, lhs], %s)
    ir.FunctionType(lhs, [lhs], %s)
    return ir.FunctionType(lhs, (lhs, *table), %s)
"""


def test_a_positional_var_arg_means_what_the_keyword_means(tmp_path, monkeypatch):
    """``pcc.ir.managed`` wrote ``ir.FunctionType(result, arguments, var_arg)``
    and Stage1 stopped on it: every host test passed, because none of them
    compiles the compiler."""
    def providers(*flags):
        text = _source_ir(tmp_path, monkeypatch, _FUNCTION_TYPES % flags)
        return re.findall(r"\bcall ptr [^\n]*?@user_pcc_ir_ir_(FunctionType_[A-Za-z_0-9]+)(\([^\n]*)", text)

    positional = providers("flag", "True", "flag", "flag")
    assert [name for name, _operands in positional] == [
        "FunctionType___init___dyn", "FunctionType___init__2_varargs",
        "FunctionType___init__1_dyn_va", "FunctionType___init___dyn",
    ]
    assert positional == providers("var_arg=flag", "var_arg=True", "var_arg=flag", "var_arg=flag")


@pytest.mark.parametrize("arguments", ["lhs, table, flag, var_arg=flag", "lhs, table, flag, flag", "lhs"])
def test_a_function_type_with_other_arguments_fails_at_compile_time(tmp_path, monkeypatch, arguments):
    with pytest.raises(ScaffoldUnsupportedError, match="var_arg given once"):
        _source_ir(tmp_path, monkeypatch,
                   "def probe(table, lhs, flag: bool):\n    return ir.FunctionType(" + arguments + ")\n")


def test_compiler_source_gives_a_function_type_what_the_scaffold_takes():
    wrong = []
    for path in sorted((repo_root() / "pcc").rglob("*.py")):
        if "stdlib" in path.parts:
            continue
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                    and node.func.attr == "FunctionType" and isinstance(node.func.value, ast.Name)
                    and node.func.value.id == "ir"):
                named = [keyword.arg for keyword in node.keywords]
                if (not 2 <= len(node.args) + named.count("var_arg") <= 3 or len(node.args) < 2
                        or set(named) - {"var_arg", "name"}):
                    wrong.append(f"{path.relative_to(repo_root())}:{node.lineno}")
    assert wrong == []
