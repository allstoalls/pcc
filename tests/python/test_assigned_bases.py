"""Classes whose ``__bases__`` a program assigns are compiled over values.

assigned_bases.py finds them; tests/fixtures/native/class_bases_assignment.py
and assigned_bases.py are programs that do it.
"""
import pytest

from pcc.frontends.python.assigned_bases import BASES, assigned_bases, lower_assigned_bases
from pcc.frontends.python.pipeline_closed_world import _closed_world_raw_module_attribute_writes
from pcc.frontends.python.py_lift import parse_and_lift
from pcc.frontends.python.py_parse import parse
from pcc.frontends.python.rebound_definitions import replaced_definitions


ROWS = [
    ("C.__bases__ = (A,)", "m.C"),
    ("def f():\n    C.__bases__ += (A,)", "m.C"),
    ("setattr(C, '__bases__', (A,))", "m.C"),
    ("type.__setattr__(C, '__bases__', (A,))", "m.C"),
    ("import base\nbase.Stream.__bases__ = (A,)", "base.Stream"),
    ("from base import Stream as S\nS.__bases__ = (A,)", "base.Stream"),
    ("def f(cls):\n    cls.__bases__ = (A,)", ""),
    ("type(value).__bases__, x = (A,), 1", ""),
    ("class M(type):\n    def f(self):\n        self.__bases__ = ()", ""),
]


@pytest.mark.parametrize("source, path", ROWS)
def test_an_assignment_to_bases_names_its_class(source, path):
    raw = parse("class A: pass\nclass C: pass\n" + source + "\n", filename="m.py")
    writes, _bodies, subclasses = _closed_world_raw_module_attribute_writes(raw, "m", False, False, source)
    assert (path, BASES) in writes
    # The new bases may be any classes, whose methods the class then has.
    assert ("m", "", [""], ["*"], ["*"]) in subclasses


@pytest.mark.parametrize("source", ("print(C.__bases__)", "getattr(C, '__bases__')", "setattr(C, name, (A,))"))
def test_reading_bases_leaves_the_classes_alone(source):
    raw = parse("class C: pass\n" + source + "\n", filename="m.py")
    writes, _bodies, subclasses = _closed_world_raw_module_attribute_writes(raw, "m", False, False, source)
    assert not writes and not subclasses


def test_an_unknown_class_is_any_class_of_the_program():
    definitions = {"m": ["C", BASES], "n": ["D", BASES], "library": ["E"]}
    assert assigned_bases([("m.C", BASES), ("library.E", BASES), ("m", "x")], definitions) == {
        "m": ["C." + BASES], "library": ["E." + BASES]}
    for path in ("", "m.C.Inner", "json.JSONEncoder"):
        assert assigned_bases([(path, BASES)], definitions) == {"m": [BASES], "n": [BASES]}
    assert replaced_definitions([("m", "C"), ("m.C", BASES)], definitions) == {"m": ["C." + BASES, "C"]}


def test_the_bases_become_values():
    source = (
        "class A: pass\n"
        "if A:\n"
        "    class C(A, m.B, metaclass=M): pass\n"
        "class D(A[int]): pass\n"
        "def f():\n"
        "    class E(A): pass\n")
    module = parse_and_lift(source, "p.py", "p")

    def bases(tree):
        return [[(type(base).__name__) for base in stmt.bases]
                for stmt in (tree.body[0], tree.body[1].body[0], tree.body[2], tree.body[3].body[0])]

    assert bases(module) == [[], ["Name", "Attr"], ["Subscript"], ["Name"]]
    assert lower_assigned_bases(module, ["C"]) is module
    assert bases(lower_assigned_bases(module, ["C." + BASES])) == [
        [], ["Subscript", "Subscript"], ["Subscript"], ["Name"]]
    everywhere = lower_assigned_bases(module, [BASES])
    assert bases(everywhere) == [["Subscript"], ["Subscript", "Subscript"], ["Subscript"], ["Subscript"]]
    assert everywhere.body[2] is module.body[2]
    value = everywhere.body[0].bases[0]
    assert (value.obj.elems[0].ident, value.idx.value) == ("object", 0)
