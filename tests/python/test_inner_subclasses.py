"""Subclasses that a module's exports do not name still override their bases.

A base class calls ``self.handle()``. The subclass that defines ``handle`` can
be in another module and in a function, a class body or an ``if`` block, or
come from ``type()``, a metaclass call or ``exec``.
"""
import re
import subprocess
import sys
import textwrap

import pytest

from pcc.frontends.python.inner_subclasses import needs_class_graph, publish_inner_subclasses
from pcc.frontends.python.pipeline_closed_world import _closed_world_raw_module_attribute_writes
from pcc.frontends.python.py_parse import parse


def rows(source, module="m", library=False):
    source = textwrap.dedent(source)
    raw = parse(source, filename=module + ".py")
    return _closed_world_raw_module_attribute_writes(raw, module, False, library, source)[2]


def test_rows_name_each_way_to_make_a_subclass():
    found = rows("""
        import base
        from base import Stream as S
        class Top(S):
            def top(self): pass
            class Inner(base.Stream):
                def inner(self): pass
        if S:
            class Conditional(S):
                value = 1
                def handle(self): self.ready = 1
        def make(given):
            class Local(given, S[int]):
                __hidden = 1
                @property
                def size(self): return 1
            return Local
        X = type("X", (S,), {"handle": print, "text": "t"})
        Y = type("Y", (S,), make(1))
        Z = Meta("Z", (S,), {"handle": print})
        """)
    by_name = {}
    for module, name, bases, names, shadows in found:
        assert module == "m"
        by_name.setdefault(name, []).append((bases, sorted(names), sorted(shadows)))
    assert by_name["Inner"] == [(["base.Stream"], ["inner"], [])]
    assert by_name["Conditional"] == [(["base.Stream"], ["handle", "ready", "value"], [])]
    assert by_name["Local"] == [(["given", "base.Stream"], ["_Local__hidden", "size"], ["size"])]
    assert sorted(by_name[""]) == [(["base.Stream"], ["*"], ["*"]),
                                   (["base.Stream"], ["handle", "text"], ["handle"])]
    assert by_name["?"] == [(["base.Stream"], ["handle"], ["handle"])]
    assert "Top" not in by_name


@pytest.mark.parametrize("source, opens", (
    ("exec(source)", True),
    ("exec(compile(text, 'f', 'exec'), names)", True),
    ("exec('class A(B): pass')", True),
    ("exec('import %s' % name)", False),
    ("run(exec, code)", True),
    ("eval(source)", False),
    ("import runpy\nrunpy.run_path(name)", True),
    ("import importlib\nimportlib.import_module(name)", True),
    ("import importlib\nimportlib.import_module('json')", False),
))
def test_source_known_at_run_time_opens_every_class(source, opens):
    assert (("m", "", [""], ["*"], ["*"]) in rows(source)) is opens


def test_a_changed_path_opens_the_classes_of_a_program_with_the_evaluator():
    row = ("m", ".", [""], ["*"], ["*"])
    assert rows("import sys\nsys.path.insert(0, folder)\nimport plugin") == [row]
    exports = {"base": {"Base": record("base", "Base", (), ("handle",))}}
    publish_inner_subclasses(exports, [row])
    assert "inner_subclass_names" not in exports["base"]["Base"]
    exports.update(_imp={}, _pcc_eval={})
    publish_inner_subclasses(exports, [row])
    assert exports["base"]["Base"]["inner_subclass_names"] == ("*",)


def test_the_import_system_and_timed_statements_open_no_class():
    assert rows("exec(code, names)", module="timeit", library=True) == []
    assert rows("def new_class(name, bases, ns): return type(name, bases, ns)", library=True) == []
    assert rows("def new_class(name, bases, ns): return type(name, bases, ns)") != []


def record(module, name, bases, methods=(), fields=()):
    return {"kind": "class", "class_name": name, "owning_module": module, "base_names": bases,
            "field_names": fields,
            "methods": tuple({"name": method, "kind": "instance"} for method in methods)}


def published(*found, compiler=False):
    prefix = "pcc.frontends." if compiler else ""
    exports = {
        prefix + "base": {
            "Base": record(prefix + "base", "Base", (), ("setup", "handle"), ("ready",)),
            "Stream": record(prefix + "base", "Stream", ("Base",), ("setup",), ("ready",)),
        },
        "other": {"Other": record("other", "Other", (), ("handle", "close"), ("name",))},
    }
    publish_inner_subclasses(exports, found)
    facts = {}
    for module in exports.values():
        for name, info in module.items():
            facts[name] = (info.get("inner_subclass_names", ()), info.get("inner_moved_fields", ()))
    return facts


def test_only_the_bases_of_a_subclass_are_overridden():
    facts = published(("m", "Local", ["base.Stream"], ["handle", "extra"], ["ready"]))
    # The export graph has Stream.setup too; here it is a method Local finds first.
    assert facts["Base"] == (("extra", "handle", "setup"), ("ready",))
    assert facts["Stream"] == (("extra", "handle"), ("ready",))
    assert facts["Other"] == ((), ())


def test_a_later_base_has_its_fields_moved():
    facts = published(("m", "Local", ["other.Other", "base.Base"], [], []))
    # Local finds Other's handle before Base's.
    assert facts["Base"] == (("handle",), ("*",))
    assert facts["Other"] == (("handle",), ())


def test_a_base_that_is_a_value_can_be_any_class():
    facts = published(("m", "Local", ["given"], ["handle", "extra"], []))
    assert facts["Base"][0] == facts["Stream"][0] == facts["Other"][0] == ("handle",)


@pytest.mark.parametrize("paths", (["given", "taken"], ["other.Other", "given"], ["*"]))
def test_two_bases_that_are_values_can_be_any_two_classes(paths):
    facts = published(("m", "Local", paths, [], []))
    # Of the names both have; the later base keeps its fields after the first's.
    assert facts["Base"] == ((".", "handle"), ())
    assert set(facts["Other"][0]) >= {".", "handle"}
    assert facts["Stream"] == ((".", "handle"), ())
    source = "def join(first, *rest):\n    class Joined(first, *rest): pass\n    return type('J', rest, {})"
    assert [row[2] for row in rows(source)] == [["first", "*"], ["*"]]


def test_a_base_defined_inside_the_same_module_is_followed():
    facts = published(("m", "Middle", ["base.Base"], ["setup"], []),
                      ("m", "Leaf", ["Middle"], ["handle"], []))
    assert facts["Base"][0] == ("handle", "setup")
    assert facts["Stream"][0] == ()


def test_a_call_that_may_make_a_class_needs_a_known_base():
    assert published(("m", "?", ["given"], ["handle"], ["handle"]))["Other"] == ((), ())
    assert published(("m", "?", ["other.Other"], ["handle"], []))["Other"] == (("handle",), ())


@pytest.mark.parametrize("source, needed", (
    ("class A: pass\ndef f(base):\n    class B(base): pass", True),
    ("class A: pass\nB = type('B', (A,), {'f': print})", True),
    ("class A: pass\ndef f():\n    class B(A): pass\n    class C(Exception): pass", False),
    ("class A: pass\nprint(type(A()))", False),
    ("class A: pass\nclass B(A: pass", False),
    ("def f(base): return type('B', (base,), {})", False),
))
def test_one_module_takes_the_class_graph_for_an_unnamed_base(tmp_path, source, needed):
    from pcc.frontends.python import pipeline
    path = tmp_path / "one.py"
    path.write_text(source)
    assert needs_class_graph(str(path)) is needed
    found = pipeline._prepare_single_source_compile_closure(
        str(path), "one", emit_llvm_only=False, ir_scaffold_mode="on", recursive_stdlib=False,
        python_library=False)
    assert found[2] is needed


@pytest.mark.parametrize("bases, guarded", (("first, second", True), ("second", False)))
def test_methods_find_the_fields_that_a_joined_class_moved(tmp_path, bases, guarded):
    from pcc.frontends.python.pipeline import compile_python
    source = tmp_path / "fields.py"
    source.write_text(textwrap.dedent(f"""
        class Right:
            def __init__(self, right):
                self.right = right
                self.count = 0
            def show(self):
                self.count += 1
                return str(self.right) + str(len(self.right))
        def joined(first, second):
            class Joined({bases}): pass
            return Joined
        print(joined(object, Right)("r").show())
        """))
    target = tmp_path / "fields.ll"
    compile_python(str(source), str(target), emit_llvm_only=True, recursive_stdlib=True)
    called = set(re.findall(r"call[^@\n]*@(py_instance_\w+_field\w*|py_class_mark_open_fields)\(", target.read_text()))
    if guarded:
        assert called == {"py_instance_get_field_named", "py_instance_assign_field_named",
                          "py_class_mark_open_fields"}
    else:
        assert called == {"py_instance_get_field_named", "py_instance_assign_field_named"}


def test_source_known_at_run_time_leaves_the_compiler_closed():
    everything = ("m", "", [""], ["*"], ["*"])
    assert published(everything)["Base"][0] == ("*",)
    assert published(everything, compiler=True)["Base"] == ((), ())
    assert published(everything, compiler=True)["Other"][0] == ("*",)


_BASES = """
class Base:
    def __init__(self):
        self.setup()
        self.handle()
    def setup(self): self.ready = 1
    def handle(self): print("base handle")
class Stream(Base):
    def setup(self): self.ready = 2
class Shape:
    def value(self): return 1
    def total(self): return self.value() + self.value()
    def name(self): return "shape"
    def show(self): return "<" + self.name() + ">"
    def flag(self): return True
    def check(self):
        if self.flag(): return "yes"
        return "no"
def total(s: Shape): return s.value() + s.value()
class Left:
    def __init__(self, left): self.left = left
    def show_left(self): return self.left
class Right:
    def __init__(self, right): self.right = right
    def show_right(self): return self.right
    def set(self, value): self.right = value
"""

_STATEMENTS = """
import types
import inner_bases
from inner_bases import Left, Right, Shape, Stream

def local(text):
    class Local(Stream):
        def handle(self): print(text, self.ready)
    class Leaf(Local):
        pass
    return Local, Leaf
for made in local("local handle"):
    made()

class Outer:
    class Inner(Stream):
        def handle(self): print("inner handle", self.ready)
Outer.Inner()
if made:
    class Conditional(Stream):
        def handle(self): print("conditional handle", self.ready)
    Conditional()

def handle(self): print("dynamic handle", self.ready)
type("Dynamic", (Stream,), {"handle": handle})()
class Meta(type): pass
Meta("Called", (Stream,), {"handle": handle})()
def fill(ns): ns["handle"] = lambda self: print("filled handle", self.ready)
types.new_class("Filled", (Stream,), {}, fill)()

def shape():
    class Inner(Shape):
        def value(self): return "ab"
        def name(self): return "inner"
        def flag(self): return []
    return Inner
s = shape()()
print(s.total(), s.show(), s.check(), inner_bases.total(s))
def over(base):
    class Derived(base):
        def value(self): return 2.5
        def __getattribute__(self, name):
            if name == "extra": return "hook"
            return super().__getattribute__(name)
    return Derived
v = over(Shape)()
print(v.total(), v.extra, inner_bases.total(v))

def both():
    class Both(Left, Right):
        def __init__(self):
            Left.__init__(self, "l")
            Right.__init__(self, "r")
    return Both
b = both()()
print(b.show_left(), b.show_right())
b.set("new")
print(b.left, b.right, b.show_left(), b.show_right())
def described():
    class Described(Right):
        @property
        def right(self): return "property"
        @right.setter
        def right(self, value): print("set", value)
    return Described
p = described()("x")
print(p.show_right())
p.set(3)
"""

_JOINED = """
from inner_bases import Left, Right, Shape

class First:
    def __init__(self):
        self.zero = 0
    def value(self): return self.zero + 5
def joined(first, second, *more):
    class Joined(first, second, *more): pass
    return Joined
def typed(name, *bases):
    return type(name, bases, {})
for made in joined(Left, Right), typed("Typed", Left, Right), joined(Left, Shape, Right):
    b = made("l")
    Right.__init__(b, "r")
    print(b.show_left(), b.show_right(), sorted(vars(b).items()))
    b.set("new")
    print(b.left, b.right, b.show_left(), b.show_right())
for made in joined(First, Shape), joined(Shape, First), typed("Again", joined(First, Left), Shape):
    s = made()
    First.__init__(s)
    print(s.value(), s.total(), s.show(), s.zero)
"""

_SOURCES = """
from html.parser import HTMLParser
from inner_bases import Right, Shape, Stream, total
import json
names = {"Right": Right, "Shape": Shape, "Stream": Stream, "HTMLParser": HTMLParser, "json": json}
exec('''
class Evaluated(Stream):
    def handle(self): print("evaluated handle", self.ready)
Evaluated()
class Encoder(json.JSONEncoder):
    def default(self, o): return "encoded"
print(json.dumps([object()], cls=Encoder))
class Tags(HTMLParser):
    def handle_starttag(self, tag, attrs): print("start", tag)
    def handle_data(self, data): print("data", data)
Tags().feed("<p>text</p>")
class Valued(Shape):
    def value(self): return "v"
class Described(Right):
    @property
    def right(self): return "property"
    @right.setter
    def right(self, value): print("set", value)
class Hooked(Right):
    def __getattribute__(self, name):
        if name == "right": return "hooked"
        return super().__getattribute__(name)
''', names)
v = names["Valued"]()
print(v.total(), total(v), Shape().total(), total(Shape()))
for name in "Described", "Hooked":
    made = names[name]("x")
    print(made.show_right())
    made.set(3)
    print(made.show_right(), made.right)
print(Right("plain").show_right())
"""


@pytest.mark.integration
@pytest.mark.parametrize("program", ("statements", "sources", "joined"))
def test_inner_subclasses_match_cpython(tmp_path, threaded_pcc_runtime_archive, program):
    from pcc.frontends.python.pipeline import compile_python
    (tmp_path / "inner_bases.py").write_text(_BASES)
    source = tmp_path / (program + ".py")
    source.write_text({"statements": _STATEMENTS, "sources": _SOURCES, "joined": _JOINED}[program])
    expected = subprocess.run([sys.executable, str(source)], capture_output=True, text=True, timeout=60)
    assert expected.returncode == 0, expected.stderr
    binary = tmp_path / (program + ".bin")
    compile_python(str(source), str(binary), backend="self",
                   runtime_archive=str(threaded_pcc_runtime_archive))
    actual = subprocess.run([str(binary)], capture_output=True, text=True, timeout=60)
    assert (actual.returncode, actual.stdout) == (0, expected.stdout), actual.stderr
