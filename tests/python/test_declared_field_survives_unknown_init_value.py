"""A class-level field declaration survives an untyped constructor write.

``reload_scalars: Arena`` in the class body declares the field's class
(PEP 526 instance variable annotations). The constructor may fill it from a
local the field schema cannot type, as ``PackedPlannedSafepoints`` does
through ``pending``. The closed-world export already keeps the declaration
(``pipeline_context``); the local schema used to replace it with ``dyn``, so
every ``p.reload_scalars.method()`` in the defining module went through
``py_obj_load_method``/``py_obj_call_loaded_method``.

The declaration applies only to ordinary classes, which share the object
pointer representation with ``dyn``. A constructor ``None`` keeps the field
``dyn``.
"""
from __future__ import annotations

import re

import pytest

from tests.python.owned_regression_support import (
    assert_owned_program,
    assert_reference_program,
    explicit_owned_runtime,
)


PROGRAM = r"""class Arena:
    def __init__(self, n: int) -> None:
        self.n = n

    def get3(self, i: int) -> int:
        return i + self.n


class Packed:
    reload_scalars: Arena
    spans: Arena

    __slots__ = ("reload_scalars", "spans")

    def __init__(self) -> None:
        allocated: list[Arena] = []
        pending: Arena | None = None
        try:
            pending = Arena(3)
            allocated.append(pending)
            self.spans = pending
            pending = None
            pending = Arena(10)
            allocated.append(pending)
            self.reload_scalars = pending
            pending = None
        except BaseException:
            allocated.clear()
            raise


class Reset:
    current: Arena

    def __init__(self, ready: bool) -> None:
        self.current = None
        if ready:
            self.current = Arena(1)


def use(p: Packed) -> int:
    return p.reload_scalars.get3(1) + p.spans.get3(2)


def reset(r: Reset) -> int:
    if r.current is None:
        return -1
    return r.current.get3(5)


def main() -> None:
    print(use(Packed()), reset(Reset(True)), reset(Reset(False)))


main()
"""

EXPECTED = "16 6 -1\n"


def _function_body(text, name):
    body = re.search(
        r"^define [^\n]*@user_declared_" + name + r"\([^\n]*\).*?^}", text, re.M | re.S,
    )
    assert body is not None, name
    return body.group(0)


def _emit(tmp_path, monkeypatch):
    from pcc.frontends.python.pipeline import compile_python

    monkeypatch.setenv("PCC_PYTHON_IR_PASSES", "off")
    source = tmp_path / "declared.py"
    output = tmp_path / "declared.ll"
    source.write_text(PROGRAM)
    compile_python(str(source), str(output), emit_llvm_only=True, backend="self",
                   ir_scaffold_mode="on")
    return output.read_text()


def test_declared_field_reference(tmp_path):
    assert_reference_program(PROGRAM, EXPECTED, tmp_path)


def test_declared_field_keeps_its_class_through_untyped_init(tmp_path, monkeypatch):
    text = _emit(tmp_path, monkeypatch)
    use = _function_body(text, "use")
    # The declared class admits the direct body, once the live method matches.
    assert use.count("@user_declared_Arena_get3(") == 2
    assert use.count("@py_obj_method_has_native_entry(") == 2
    # A constructor None keeps the field dyn: the read goes by name.
    reset = _function_body(text, "reset")
    assert "@user_declared_Arena_get3(" not in reset


@pytest.mark.integration
def test_declared_field_native(
    tmp_path,
    explicit_owned_runtime,
    python_program_compiler,
    request,
    capfd,
):
    assert_owned_program(
        PROGRAM,
        EXPECTED,
        tmp_path,
        python_program_compiler,
        request.node.callspec.params["python_program_compiler"],
        explicit_owned_runtime,
        capfd,
    )
