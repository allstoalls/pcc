from __future__ import annotations

import re
import textwrap
from pathlib import Path

REPO_ROOT = Path(__file__).absolute().parents[2]


def test_class_instance_is_owned_across_init(tmp_path):
    from pcc.frontends.python.pipeline import compile_python

    src = tmp_path / "constructor_root.py"
    out = tmp_path / "constructor_root.ll"
    src.write_text(
        textwrap.dedent("""
            class Holder:
                def __init__(self, value: str):
                    self.value = value

            def make(value: str) -> Holder:
                return Holder(value)
            """).lstrip(),
        encoding="utf-8",
    )

    compile_python(
        str(src),
        str(out),
        emit_llvm_only=True,
        ir_scaffold_mode="on",
        backend="self",
    )

    text = out.read_text(encoding="utf-8")
    body = text.split("define external ptr @user_constructor_root_make", 1)[1]
    body = body.split("\n}", 1)[0]
    # The new instance is an owned (counted) reference across __init__:
    # __init__ borrows it, a raising __init__ releases it, and a returning
    # one publishes it to the return root.
    new = re.search(r"(%[\w.]+) = call ptr \(ptr\) @py_instance_new\(", body)
    assert new is not None, body
    instance = re.escape(new.group(1))
    init = re.search(r"@user_constructor_root_Holder___init__\(ptr " + instance + r"[,)]", body)
    assert init is not None and new.end() < init.start(), body
    assert re.search(r"@pcc_gc_release\(ptr " + instance + r"\)", body), body
    assert re.search(r"@pcc_gc_store_return_root\(ptr [^,]+, ptr " + instance + r"\)", body), body


def test_classgen_typed_null_bool_literal_arg_uses_bool_fallback():
    from pcc.ir.compat import ir
    from pcc.frontends.python.codegen import class_gen
    from pcc.frontends.python.py_ast import BoolLit, BoolType

    class Parent:
        def _emit_expr(self, _expr):
            return ir.Value(ir.IntType(1), "null")

    expr = BoolLit(span=None, ty=BoolType(name="bool"), value=False)

    value = class_gen._classgen_emit_arg_expr(
        Parent(),
        expr,
        BoolType(name="bool"),
    )

    assert str(value.type) == "i1"
    assert class_gen._classgen_value_ref_text(value) == "false"


def test_classgen_bool_literal_ref_text_uses_i1_constant_text():
    from pcc.ir.compat import ir
    from pcc.frontends.python.codegen import class_gen
    from pcc.frontends.python.py_ast import BoolLit, BoolType

    expr = BoolLit(span=None, ty=BoolType(name="bool"), value=False)

    assert class_gen._classgen_bool_literal_ref_text(expr, ir.IntType(1)) == "false"


def test_classgen_typed_null_i1_ref_text_is_false():
    from pcc.ir.compat import ir
    from pcc.frontends.python.codegen import class_gen

    value = ir.Value(ir.IntType(1), "null")

    assert class_gen._classgen_value_ref_text(value) == "false"


def test_dataclass_constructor_attr_args_do_not_lower_to_null(tmp_path, monkeypatch):
    from pcc.frontends.python.pipeline import compile_python_multi

    monkeypatch.setenv("PCC_PYTHON_IR_PASSES", "off")
    out = tmp_path / "py_parse.ll"
    frontend = REPO_ROOT / "pcc" / "frontends" / "python"

    # py_parse imports the compiled py_lex; the closure must hold both.
    compile_python_multi(
        [str(frontend / "py_parse.py"), str(frontend / "py_lex.py")],
        str(out),
        module_names=["pcc.frontends.python.py_parse", "pcc.frontends.python.py_lex"],
        entry_module="pcc.frontends.python.py_parse",
        emit_llvm_only=True,
        ir_scaffold_mode="on",
        backend="self",
    )

    text = out.read_text(encoding="utf-8")
    calls = re.findall(r"\bcall\b[^\n]*@user_pcc_frontends_python_py_parse__Name___init__\(([^)]*)\)", text)
    assert calls, "Name's constructor is never called"
    for arguments in calls:
        # Every field argument after the instance is a real value.
        assert "null" not in arguments.split(",", 1)[1], arguments
