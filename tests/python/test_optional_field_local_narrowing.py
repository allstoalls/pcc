"""``x is not None`` narrows a local bound once from a ``T | None`` field.

PEP 604 spells ``Optional[T]`` as ``T | None`` and PEP 484 type checkers
narrow such a name to ``T`` inside ``if x is not None:``.  PCC already trusts
the annotation for a parameter or local declared ``T | None`` (it lifts to
``T``).  A field the constructor sets to None on one path and to an object on
another is stored as ``dyn`` (``_class_fields_from_def``), so a local copied
from it lost ``T`` and every method call in the guarded block went through
``py_obj_call_loaded_method``.

Inside the guarded block the local is not None, and when it has exactly one
binding in its function, ``x = self.field``, its value is that field's value,
so it takes the field's declared payload ``T``.  A local bound more than once
(including through ``nonlocal`` in a nested function) and an attribute read
(which a call can reset) keep dynamic dispatch.
"""
from __future__ import annotations

import re

import pytest

from tests.python.owned_regression_support import (
    assert_owned_program,
    assert_reference_program,
    explicit_owned_runtime,
)


PROGRAM = r"""class Sem:
    def __init__(self) -> None:
        self.headers: list[int] = []

    def append_unproven(self) -> None:
        self.headers.append(0)

    def describe(self) -> str:
        return 'sem'


class Other:
    def describe(self) -> str:
        return 'other'


class Frag:
    def __init__(self, capture: bool) -> None:
        self.semantics: Sem | None = None
        if capture:
            self.semantics = Sem()

    def add(self, extra: bool) -> int:
        semantics = self.semantics
        if semantics is not None:
            semantics.append_unproven()
            return len(semantics.headers)
        try:
            if extra:
                raise ValueError('x')
        except ValueError:
            if semantics is not None and extra:
                semantics.headers.clear()
            return -2
        return -1

    def rebound(self, other: object) -> str:
        value = self.semantics
        if other is not None:
            value = other
        if value is not None:
            return value.describe()
        return 'none'

    def nested(self) -> str:
        value = self.semantics

        def swap() -> None:
            nonlocal value
            value = Other()

        swap()
        if value is not None:
            return value.describe()
        return 'none'

    def field_read(self) -> str:
        if self.semantics is not None:
            return self.semantics.describe()
        return 'none'


def main() -> None:
    on = Frag(True)
    off = Frag(False)
    print(on.add(False), on.add(False), off.add(False), off.add(True))
    print(on.rebound(None), on.rebound(Other()), off.rebound(None))
    print(on.nested(), off.nested(), on.field_read(), off.field_read())


main()
"""

EXPECTED = "1 2 -1 -2\nsem other none\nother other sem none\n"


def _function_body(text, name):
    body = re.search(
        r"^define [^\n]*@user_narrow_" + name + r"\([^\n]*\).*?^}", text, re.M | re.S,
    )
    assert body is not None, name
    return body.group(0)


def _emit(tmp_path, monkeypatch):
    from pcc.frontends.python.pipeline import compile_python

    monkeypatch.setenv("PCC_PYTHON_IR_PASSES", "off")
    source = tmp_path / "narrow.py"
    output = tmp_path / "narrow.ll"
    source.write_text(PROGRAM)
    compile_python(str(source), str(output), emit_llvm_only=True, backend="self",
                   ir_scaffold_mode="on")
    return output.read_text()


def test_optional_field_local_reference(tmp_path):
    assert_reference_program(PROGRAM, EXPECTED, tmp_path)


def test_not_none_guard_types_a_once_bound_field_local(tmp_path, monkeypatch):
    text = _emit(tmp_path, monkeypatch)
    add = _function_body(text, "Frag_add")
    # Both guards (the plain one and the one in an "and" chain) type the
    # payload: its method bodies are called once the live method matches.
    direct = add.count("@user_narrow_Sem_append_unproven(")
    assert direct > 0
    assert add.count("@py_obj_method_has_native_entry(") == direct
    # A second binding of the local, a nonlocal rebinding and an attribute
    # read keep dynamic dispatch.
    for name in ("Frag_rebound", "Frag_nested", "Frag_field_read"):
        body = _function_body(text, name)
        assert "@user_narrow_Sem_describe(" not in body, name


@pytest.mark.integration
def test_optional_field_local_native(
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


def test_field_read_binding_scan_does_not_clone_control_flow():
    from pcc.frontends.python.py_lift import parse_and_lift
    from pcc.frontends.python.type_infer import _field_read_locals

    # Mirrors the real c_codegen worker's non-parameter receiver inside a
    # For/If/Try body, plus a valid field read inside nested control flow.
    source = """def invalid(self, ext_nodes):
    for ext in ext_nodes:
        decl = None
        if ext is not None:
            decl = ext.decl
        if decl is None:
            continue
        try:
            pass
        except Exception as exc:
            continue

def valid(self, flag):
    if flag:
        value = self.field
        if value is not None:
            return value
    return None

def rebound(self, flag):
    value = self.field
    if flag:
        value = None
    return value

def nested(self):
    value = self.field
    def swap():
        nonlocal value
        value = None
    return value
"""
    module = parse_and_lift(source, "<binding-scan>", "binding_scan")
    by_name = {fn.name: fn for fn in module.body}
    assert _field_read_locals(by_name["invalid"]) == {}
    assert _field_read_locals(by_name["valid"]) == {"value": ("self", "field")}
    assert _field_read_locals(by_name["rebound"]) == {}
    assert _field_read_locals(by_name["nested"]) == {}
