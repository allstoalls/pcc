"""An instance receiver reads a declared field before a same-named class value.

Python Language Reference 3.3.2.1 (customizing attribute access) and the
descriptor HOWTO give the lookup order for ``obj.name``: a data descriptor
on the type, then the instance's own value, then a non-data descriptor or
plain class attribute. A dataclass default (``size: int = 0``) and an
ordinary class value (``limit = 5``) are plain class attributes, so an
instance whose field slot is set must read the slot. An unset slot falls
back to the class through ``py_instance_get_field``.

The class receiver ``Box.size`` still reads the live class namespace, and a
data descriptor still wins over the instance field.
"""
from __future__ import annotations

import re

import pytest

from tests.python.owned_regression_support import (
    assert_owned_program,
    assert_reference_program,
    explicit_owned_runtime,
)


PROGRAM = r"""from dataclasses import dataclass


class Foo:
    def __init__(self) -> None:
        self.n = 1


@dataclass
class Box:
    size: int = 0
    foo: Foo | None = None
    err: ValueError | None = None

    def ready(self) -> bool:
        current = self
        if current.err is not None:
            return False
        if current.foo is None:
            return False
        if current.size > 2:
            return True
        return False

    def read(self) -> int:
        current = self
        if current.err is None:
            assert current.foo is not None
            return current.foo.n + current.size
        return -1


class Plain:
    limit = 5

    def raise_limit(self) -> None:
        self.limit = 7


class Fixed:
    def __get__(self, obj, owner=None):
        return 'descriptor'

    def __set__(self, obj, value):
        obj.__dict__['stored'] = value


class Guarded:
    value = Fixed()

    def __init__(self) -> None:
        self.value = 'instance'


def probe(box: Box, plain: Plain) -> list:
    ready = box.ready()
    if plain.limit > 6:
        return [ready, box.read(), 'raised', Box.size, Plain.limit]
    return [ready, box.read(), 'class', Box.size, Plain.limit]


def main() -> None:
    box = Box(3)
    box.foo = Foo()
    plain = Plain()
    before = probe(box, plain)
    plain.raise_limit()
    box.size = 9
    after = probe(box, plain)
    box.err = ValueError('x')
    guarded = Guarded()
    print(before, after, box.read(), guarded.value, box.ready())


main()
"""

EXPECTED = "[True, 4, 'class', 0, 5] [True, 10, 'raised', 0, 5] -1 descriptor False\n"


def _function_body(text, name):
    body = re.search(
        r"^define [^\n]*@user_shadow_" + name + r"\([^\n]*\).*?^}", text, re.M | re.S,
    )
    assert body is not None, name
    return body.group(0)


def _emit(tmp_path, monkeypatch):
    from pcc.frontends.python.pipeline import compile_python

    monkeypatch.setenv("PCC_PYTHON_IR_PASSES", "off")
    source = tmp_path / "shadow.py"
    output = tmp_path / "shadow.ll"
    source.write_text(PROGRAM)
    compile_python(str(source), str(output), emit_llvm_only=True, backend="self",
                   ir_scaffold_mode="on")
    return output.read_text()


def test_instance_field_shadow_reference(tmp_path):
    assert_reference_program(PROGRAM, EXPECTED, tmp_path)


def test_instance_receivers_read_declared_fields(tmp_path, monkeypatch):
    text = _emit(tmp_path, monkeypatch)
    ready = _function_body(text, "Box_ready")
    # size, foo and err are declared instance fields with class defaults;
    # conditions read the fields, not the live class namespace.
    for name in ("size", "foo", "err"):
        assert re.search(r"@py_obj_get_declared_field\([^\n]*@\.pyattr\." + name + ",", ready), name
    assert ready.count("@py_obj_get_declared_field(") == 3
    assert "@py_obj_getattr(" not in ready
    assert "class.attribute.value" not in ready
    probe = _function_body(text, "probe")
    # plain.limit reads its field; Box.size and Plain.limit read the live
    # namespace of the class receiver.
    assert probe.count("@py_obj_get_declared_field(") == 1
    assert set(re.findall(r"@py_obj_getattr\(ptr %cls\.(\w+)\.", probe)) == {"Box", "Plain"}
    # A data descriptor still wins over Guarded's instance field.
    main = _function_body(text, "main")
    assert "@.pyattr.value," in main


@pytest.mark.integration
def test_instance_field_shadow_native(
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
