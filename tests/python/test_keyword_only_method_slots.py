"""A bare * has no argument slot in a compiled method call.

https://docs.python.org/3.15/reference/expressions.html#calls
"""

import pytest

from pcc.backend.owned_object_emit import emit_owned_object
from pcc.frontends.python.codegen.method_call_lowering import _method_formals
from pcc.frontends.python.py_lift import parse_and_lift
from tests.python.owned_regression_support import assert_owned_program, explicit_owned_runtime
from tests.python.test_shared_call_binding import _emit, _function


PROGRAM = """class Parent:
    def __init__(self, ident: str, *, title: str, active: bool = False):
        self.parts = (ident, title, active)

class Child(Parent):
    def __init__(self, ident: str, *, title: str, active: bool = False):
        Parent.__init__(self, ident, title=title, active=active)

class Builder:
    @staticmethod
    def make(*, title: str, active: bool, tier: float):
        return title, active, tier

    @staticmethod
    def collect(*items, active: bool, **extra):
        return items, active, extra["marker"]

    @classmethod
    def label(cls, *, title: str, active: bool):
        return cls is Builder, title, active

def mark(events, name, value):
    events.append(name)
    return value

def main():
    print(Child("one", title="alpha", active=True).parts)
    print(Child("two", title="beta").parts)
    print(Builder.make(title="three", active=True, tier=2.5))
    print(Builder.label(title="four", active=False))
    print(Builder.collect(4, 5, active=True, marker=6))
    events = []
    print(Builder.make(active=mark(events, "active", False),
                       title=mark(events, "title", "five"), tier=1.0))
    print(events)
    try:
        Builder.make("six", active=True, tier=1.0)
    except TypeError:
        print("positional rejected")
    try:
        Builder.make(title="six", tier=1.0)
    except TypeError:
        print("missing rejected")

main()
"""

EXPECTED = """('one', 'alpha', True)
('two', 'beta', False)
('three', True, 2.5)
(True, 'four', False)
((4, 5), True, 6)
('five', False, 1.0)
['active', 'title']
positional rejected
missing rejected
"""


@pytest.mark.parametrize("signature,offset,slots", [
    ("receiver, x, *, y, z", 0, ("receiver", "x", "y", "z")),
    ("receiver, x, *, y, z", 1, ("x", "y", "z")),
    ("*, flag", 0, ("flag",)),
    ("other, *items, flag, **extras", 1, ("items", "flag", "extras")),
    ("value, /, **extras", 0, ("value", "extras")),
])
def test_method_formals_retain_only_runtime_slots(signature, offset, slots):
    source = "def method(" + signature + "):\n    pass\n"
    method = parse_and_lift(source, "call.py", "call").body[0]
    assert tuple(item.name for item in _method_formals(method, offset)) == slots


@pytest.mark.parametrize("target", [
    "arm64-apple-darwin", "x86_64-unknown-linux-gnu",
    "aarch64-unknown-linux-gnu", "x86_64-pc-windows-msvc",
])
def test_keyword_only_scalars_reach_typed_call_slots(target):
    ir = _emit(PROGRAM, target)
    # A bool stays the object it is: its annotation does not say that it is no int.
    parent = "call ptr (ptr, ptr, ptr, ptr) @user_binding_Parent___init__("
    static = "call ptr (ptr, ptr, double) @user_binding_Builder_make("
    # Check the callers, independently of their published callable adapters.
    assert _function(ir, "user_binding_Child___init__").count(parent) == 1
    main = _function(ir, "user_binding_main")
    assert main.count(static) == 1
    # The variadic, reordered and two invalid calls still use the binder.
    assert main.count("@py_obj_call_keywords_borrowed_roots(") == 4
    assert emit_owned_object(ir, target)


@pytest.mark.integration
@pytest.mark.parametrize("python_program_compiler", ("pcc0", "pcc1"), indirect=True)
def test_keyword_only_methods_match_cpython(
    python_program_compiler, request, explicit_owned_runtime, tmp_path, capfd,
):
    mode = request.node.callspec.params["python_program_compiler"]
    assert_owned_program(
        PROGRAM, EXPECTED, tmp_path, python_program_compiler, mode, explicit_owned_runtime,
        capfd, provenance_probe="2",
    )
