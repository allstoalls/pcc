"""Changing the type of an ordinary heap instance (Data Model, __slots__)."""

import subprocess
import sys

import pytest

from pcc.frontends.python.py_lift import parse_and_lift
from tests.python.owned_regression_support import assert_owned_program, explicit_owned_runtime
from tests.python.test_shared_call_binding import _emit, _function


SOURCE = '''import gc
import weakref

class Base:
    def __init__(self, token):
        self.token = token

class Target(Base):
    label = "new"
    def identify(self):
        return "target"
    def check(self):
        self.after = self.token
        return self.extra is self.after

class Source(Base):
    label = "old"
    def identify(self):
        return "source"
    def change(self):
        self.extra = self.token
        self.__class__ = Target
        return self.check(), self.identify(), self.label

class Incompatible:
    __slots__ = ("token",)

def probe(value):
    return value.change()

def main():
    token = object()
    value = Source(token)
    ref = weakref.ref(value)
    saved = value.identify
    print(probe(value))
    gc.collect()
    print(type(value) is Target, value.__class__ is Target, isinstance(value, Source))
    print(saved(), value.identify(), value.label)
    print(ref() is value, value.token is token, value.extra is token, value.after is token)
    d = value.__dict__
    print(sorted(d))
    setattr(value, "__class__", Source)
    gc.collect()
    print(value.__dict__ is d, type(value) is Source, value.identify())
    print(value.change(), value.__dict__ is d, value.after is token)
    for wrong in (Incompatible, int, None):
        try:
            setattr(value, "__class__", wrong)
        except TypeError:
            print("refused", type(value) is Target, ref() is value)
        else:
            raise AssertionError("invalid class accepted")
    try:
        delattr(value, "__class__")
    except TypeError:
        print("still", value.__class__ is Target)
    else:
        raise AssertionError("deleted class")

main()
'''


FINALIZER_SOURCE = '''import gc
import weakref

events = []
saved = []
class Old:
    def promote(self):
        self.link = self
        self.__class__ = New
    def __del__(self):
        events.append("old")

class New:
    def __del__(self):
        events.append("new")
        saved.append(self)

def create():
    item = Old()
    item.promote()
    return weakref.ref(item)

ref = create()
gc.collect()
print(events, ref() is None, type(saved[0]) is New, saved[0].link is saved[0])
saved.clear()
gc.collect()
print(events, len(saved))
'''


def test_class_write_uses_runtime_binding():
    text = _emit('''class First:
    def promote(self):
        self.__class__ = Second
class Second:
    pass
def probe():
    x = First()
    x.__class__ = Second
    return x
''')
    assert "@py_obj_setattr(" in _function(text)
    assert "@py_instance_set_field(" not in _function(text)
    assert "@py_instance_assign_field(" not in _function(text)


def test_reassignment_fields_follow_both_directions_across_control_flow():
    from pcc.frontends.python.pipeline_exports import class_reassignment_fields

    module = parse_and_lift(SOURCE, "reassign.py", "reassign")
    groups = class_reassignment_fields(module.body)
    assert groups == {"Source": ("after", "extra"), "Target": ("after", "extra")}
    assert "__class__" not in groups["Source"]


@pytest.mark.parametrize("lift_indices", ([], None))
def test_sharded_exports_preserve_reassignment_layout(tmp_path, lift_indices):
    from pcc.frontends.python.pipeline_context import build_closed_world_context

    src = tmp_path / "reassign.py"
    src.write_text(SOURCE, encoding="utf-8")
    _, exports, _ = build_closed_world_context([str(src)], ["reassign"], lift_indices=lift_indices)
    for name in ("Source", "Target"):
        assert exports["reassign"][name]["field_names"] == ("token", "after", "extra")


def test_declared_slots_do_not_acquire_inferred_fields():
    from pcc.frontends.python.pipeline_exports import class_reassignment_fields

    module = parse_and_lift('''class Slotted:
    __slots__ = ("x",)
class Plain:
    def change(self):
        self.y = 42
        self.__class__ = Slotted
''', "slots.py", "slots")
    assert class_reassignment_fields(module.body) == {}


@pytest.mark.integration
@pytest.mark.parametrize("source", (SOURCE, FINALIZER_SOURCE), ids=("live", "resurrection"))
@pytest.mark.parametrize("python_program_compiler", ("pcc0", "pcc1"), indirect=True)
def test_class_reassignment_matches_cpython(
    python_program_compiler, request, explicit_owned_runtime, tmp_path, capfd, source,
):
    reference = subprocess.run([sys.executable, "-I", "-c", source],
                               text=True, capture_output=True, check=True, timeout=10)
    assert reference.stderr == ""
    mode = request.node.callspec.params["python_program_compiler"]
    assert_owned_program(source, reference.stdout, tmp_path, python_program_compiler,
                         mode, explicit_owned_runtime, capfd, provenance_probe="2")
