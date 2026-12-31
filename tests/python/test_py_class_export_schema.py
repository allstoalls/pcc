from __future__ import annotations

import re
import textwrap


def test_class_method_registration_uses_stable_function_ref(tmp_path, monkeypatch):
    from pcc.frontends.python.pipeline import compile_python

    monkeypatch.setenv("PCC_PYTHON_IR_PASSES", "off")
    src = tmp_path / "method_ref.py"
    out = tmp_path / "method_ref.ll"
    src.write_text(
        textwrap.dedent(
            """
            class Box:
                def value(self):
                    return 1

            print(Box().value())
            """
        ).lstrip(),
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
    # Method registration must reference the method by a STABLE, named
    # function symbol derived from the method (so cross-module class schema
    # is deterministic), not an anonymous/inlined ref. The registration
    # passes the method's stable native adapter symbol to the function
    # constructor (py_func_new_named, then py_func_new_signature_slots, and
    # py_func_new_static_def for a static signature); the raw method symbol
    # is still emitted and called.
    adapter = "@user_method_ref_Box_value_method_native_adapter"
    assert re.search(
        r"@py_func_new_(?:named|static_def)\(ptr " + adapter
        + r"|@py_func_new_signature_slots\(ptr [^,]+, ptr [^,]+, ptr " + adapter,
        text,
    ), text
    assert "define external ptr @user_method_ref_Box_value(" in text, text
    # the original malformed-ref guard: the function ref must never be
    # serialized with the module header glued on.
    assert "bitcast ; ModuleID" not in text
