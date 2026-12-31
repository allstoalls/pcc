"""Class suites run with normal Python name lookup and static typing guards.

https://docs.python.org/3.15/library/typing.html#typing.TYPE_CHECKING
https://docs.python.org/3.15/reference/executionmodel.html#resolution-of-names
"""

import pytest

from pcc.frontends.python.pipeline_closed_world import _closed_world_shallow_lift_module
from pcc.frontends.python.py_ast import Assign, ClassDef, FuncDef
from pcc.frontends.python.py_lift import lift_module, parse_and_lift
from pcc.frontends.python.py_parse import parse
from tests.python.owned_regression_support import assert_owned_program, explicit_owned_runtime


PROGRAM = """from __future__ import annotations
import collections
import typing as T
from typing import TYPE_CHECKING as checking

if T.TYPE_CHECKING:
    from for_checker_only import Parent
else:
    Parent = object

class Choice(Parent):
    if T.TYPE_CHECKING:
        def missing(self):
            raise AssertionError("unreachable")
    else:
        selected = "class"
    if checking:
        selected = "type"

class Enabled:
    TYPE_CHECKING = True

class Local:
    T = Enabled
    if T.TYPE_CHECKING:
        answer = "application"

def runtime(T):
    if T.TYPE_CHECKING:
        return 42
    return -1

def made(base):
    # The base is known only when the statement runs, so that every name of the body is looked up then.
    class Made(getattr(collections, base)):
        if T.TYPE_CHECKING:
            def missing(self):
                raise AssertionError("unreachable")
        else:
            selected = "made"
        if checking:
            selected = "type"
        for guard in (T.TYPE_CHECKING, checking):
            assert guard is False
    return Made

def nested(base):
    from typing import TYPE_CHECKING as inner
    import typing as T
    class Outer:
        def make(self, checking):
            class Made(getattr(collections, base)):
                # Here checking is the parameter of make, and T and inner belong to nested.
                selected = "parameter" if checking else "none"
                if T.TYPE_CHECKING or inner:
                    selected = "type"
            return Made
    return Outer().make(True)

def main():
    print(Choice.selected, hasattr(Choice, "missing"))
    print(Local.answer, runtime(Enabled))
    print(made("OrderedDict").selected, hasattr(made("OrderedDict"), "missing"))
    print(nested("OrderedDict").selected)

main()
"""


@pytest.mark.parametrize("guard", ["T.TYPE_CHECKING", "checking"])
@pytest.mark.parametrize("shallow", [True, False])
def test_class_exports_only_the_runtime_suite(guard, shallow):
    source = f"""import typing as T
from typing import TYPE_CHECKING as checking
class Shape:
    if {guard}:
        size: int = 3
        def mock(self): pass
    else:
        length: int = 42
        def read(self): return self.length
"""
    raw = parse(source, "shape.py")
    original = raw.body[-1].body[0]
    lift = _closed_world_shallow_lift_module if shallow else lift_module
    module = lift(raw, "shape.py", "shape")
    shape, = [node for node in module.body if isinstance(node, ClassDef)]
    fields = [item.targets[0].ident for item in shape.body if isinstance(item, Assign)]
    assert "length" in fields and "size" not in fields
    assert [item.name for item in shape.body if isinstance(item, FuncDef)] == ["read"]
    assert raw.body[-1].body[0] is original and len(original.body) == 2


@pytest.mark.parametrize("prefix, bases, local, suffix", [
    ("", "", "", "import typing as T"),
    ("from custom import T", "", "", ""),
    ("import typing as T\nT = custom", "", "", ""),
    ("import typing as T\nT.TYPE_CHECKING = True", "", "", ""),
    ("import typing as T\ndel T", "", "", ""),
    ("import typing as T\nfrom custom import *", "", "", ""),
    ("import typing as T", "", "    T = custom\n", ""),
    ("import typing as T", "(metaclass=Meta)", "", ""),
])
def test_unproved_class_flags_stay_runtime_conditions(prefix, bases, local, suffix):
    source = f"""{prefix}
class Shape{bases}:
{local}    if T.TYPE_CHECKING:
        answer = 42
{suffix}
"""
    module = parse_and_lift(source, "shape.py", "shape")
    shape, = [node for node in module.body if isinstance(node, ClassDef)]
    assert any(isinstance(node, FuncDef) and "__run" in node.name for node in shape.body)


def test_a_user_flag_cannot_hide_a_conditional_field():
    source = """from typing import NamedTuple
class Settings:
    TYPE_CHECKING = True
class Record(NamedTuple):
    first: int
    if Settings.TYPE_CHECKING:
        second: int
"""
    with pytest.raises(Exception, match="annotates a field that the class has only when it runs"):
        parse_and_lift(source, "record.py", "record")


@pytest.mark.integration
@pytest.mark.parametrize("python_program_compiler", ("pcc0", "pcc1"), indirect=True)
def test_class_typing_guards_match_cpython(
    python_program_compiler, request, explicit_owned_runtime, tmp_path, capfd,
):
    mode = request.node.callspec.params["python_program_compiler"]
    assert_owned_program(
        PROGRAM, "class False\napplication 42\nmade False\nparameter\n", tmp_path,
        python_program_compiler, mode, explicit_owned_runtime, capfd, provenance_probe="2",
    )
