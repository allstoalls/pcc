"""A property of a class from another module is read by its own code after the live getter matches."""

from __future__ import annotations

import subprocess
import sys

import pytest

from pcc.frontends.python.pipeline import compile_python_multi
from tests.python.test_native_cross_module_class_annotation_dispatch import _body

OWNER = '''
class Kind:
    def __init__(self, name, width):
        self.name = name
        self.width = width

    @property
    def is_wide(self) -> bool:
        return self.width > 32

    @property
    def label(self) -> str:
        return self.name + str(self.width)

    @property
    def size(self) -> int:
        return self.width // 8

    @property
    def parts(self):
        return [self.name, self.width]

    @property
    def both(self):
        return self.name

    @both.setter
    def both(self, value):
        self.name = value


class Odd(Kind):
    @property
    def is_wide(self) -> bool:
        return self.name == "odd"

    label = "a class attribute"


class Other:
    is_wide = "yes"
    label = "other"
    size = 5

    def __getattr__(self, name):
        return "asked for " + name


class Broken(Kind):
    @property
    def size(self) -> int:
        raise ValueError("no size")
'''
USER = '''
from owner import Kind


def wide(kind: Kind) -> bool:
    if kind.is_wide:
        return True
    return False


def label(kind: Kind):
    return kind.label


def size(kind: Kind):
    return kind.size


def parts(kind: Kind):
    return kind.parts


def both(kind: Kind):
    return kind.both
'''
MAIN = '''
from owner import Broken, Kind, Odd, Other
from user import both, label, parts, size, wide


def read(kind):
    found = []
    for function in (wide, label, size, parts, both):
        try:
            found.append(function(kind))
        except (AttributeError, TypeError, ValueError) as error:
            found.append(type(error).__name__ + ": " + str(error))
    return found


kinds = [Kind("i", 64), Kind("f", 32), Odd("odd", 8), Odd("x", 64), Other(), Broken("b", 16)]
for turn in range(2):
    for kind in kinds:
        print(read(kind))
print(label(None) if False else "no None")
Kind.is_wide = property(lambda self: self.name == "f")
Kind.label = "now a plain attribute"
for kind in kinds:
    print(read(kind))
del Kind.parts
print(read(kinds[0]))
kinds[0].parts = "its own"
print(read(kinds[0]))
'''


@pytest.fixture
def program(tmp_path):
    for name, text in (("owner", OWNER), ("user", USER), ("main", MAIN)):
        (tmp_path / (name + ".py")).write_text(text, encoding="utf-8")
    return [str(tmp_path / (name + ".py")) for name in ("main", "user", "owner")]


def test_the_getter_is_called_only_after_the_live_one_matches(tmp_path, program):
    out = tmp_path / "combined.ll"
    compile_python_multi(program[1:], str(out), emit_llvm_only=True, entry_module="user", module_names=["user", "owner"])
    text = out.read_text(encoding="utf-8")
    for function, name in (("wide", "is_wide"), ("label", "label"), ("size", "size"), ("parts", "parts")):
        body = _body(text, "user_user_" + function)
        assert body.count("@user_owner_Kind_" + name + "(") == 1
        assert body.count("@py_obj_property_has_native_getter(") == 1
        assert "@user_owner_Kind_" + name + "_property_native_adapter" in body
        assert "@py_obj_getattr(" in body
    # Two definitions have this name, so the export names no single one.
    assert "@py_obj_property_has_native_getter(" not in _body(text, "user_user_both")


def test_every_kind_of_receiver_gives_what_cpython_gives(tmp_path, program, pcc_runtime_archive):
    expected = subprocess.run([sys.executable, program[0]], capture_output=True, text=True, timeout=60)
    assert expected.returncode == 0, expected.stderr
    native = tmp_path / "native"
    compile_python_multi(program, str(native), entry_module="main", module_names=["main", "user", "owner"], backend="self",
                         runtime_archive=str(pcc_runtime_archive))
    actual = subprocess.run([str(native)], capture_output=True, text=True, timeout=60)
    assert (actual.returncode, actual.stderr) == (0, "")
    assert actual.stdout == expected.stdout
