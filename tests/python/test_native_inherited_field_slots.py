"""Instance fields of a base class inside a subclass with another layout.

Python Language Reference 8.8 (class definitions) and 3.3.2 (customizing
attribute access): a method a class defines runs on instances of every
subclass, and ``self.x`` names the instance's attribute whatever class
defines the method. Native classes keep fields in slots laid out as the
first base's fields, then the next base's, then the class's own
(class_gen.ClassLowering). A base listed after another base with fields, or
after a mixin that writes its own attributes, therefore finds its fields at
other slots in the subclass (3.3.2.4 states the same limit for slotted
bases). Its methods used their own slot numbers on subclass instances and
read the wrong attribute; ``class Both(Left, Right)`` made
``Both().get_right()`` raise AttributeError.

The Java frontend hit both forms: the type of ``self`` in SourceAnalyzer's
methods was replaced by its only subclass ClassAnalyzer, whose mixins put
their fields first, while SourceProject also instantiates SourceAnalyzer
itself, so native pcc1 failed with "'SourceAnalyzer' object has no attribute
'program'". A field is now read by a fixed slot only when every subclass in
the closed world keeps it there, and otherwise by name, which the runtime
resolves against the instance's actual class. The subclass type replaces
``self`` only when the subclass layout extends the class's own. A module's
compile sees only its dependencies' exports, so the complete class graph
records these facts (and subclass method overrides) on each class export.
"""
from __future__ import annotations

import os
import subprocess
import sys
from types import SimpleNamespace

import pytest

from tests.ir_function_body import function_body

SINGLE_MODULE = r'''class Left:
    def __init__(self):
        self.left = "L"

    def get_left(self):
        return self.left


class Right:
    kind = "class attribute"

    def __init__(self):
        self.right = "R"
        self.kind = "instance"
        self.__hidden = "private"

    def get_right(self):
        return self.right

    def set_right(self, value):
        self.right = value

    def describe(self):
        return self.kind + "/" + self.__hidden


class Both(Left, Right):
    def __init__(self):
        Left.__init__(self)
        Right.__init__(self)


both = Both()
print(both.get_left(), both.get_right(), Right().get_right(), getattr(both, "right"), both.right)
both.set_right("X")
print(both.right, both.left, both.get_right(), both.describe(), Right().describe())
'''

PRIVATE_NAMES = r"""class Counter:
    __total = 0

    def __init__(self, label):
        self.__label = label
        Counter.__total += 1

    def __helper(self, suffix):
        return self.__label + suffix

    def show(self, other):
        bound = self.__helper
        return (self.__helper("!"), other.__label, bound("?"), Counter.__total, self.__total,
                getattr(self, "_Counter__label"), hasattr(self, "__label"))


class Child(Counter):
    def __init__(self, label):
        super().__init__(label)
        self.__label = "child-" + label

    def mine(self):
        return self.__label


class Slotted:
    __slots__ = ("value",)

    def __init__(self):
        self.value = 1


a = Counter("a")
c = Child("c")
print(a.show(c), c.show(a), c.mine(), sorted(k for k in vars(c)))
print(Counter._Counter__total, c._Counter__helper("."), c._Child__label)
s = Slotted()
try:
    s.missing += 1
except AttributeError as error:
    print("AttributeError", error)
"""

SEMA = '''class ScopeMixin:
    def depth(self):
        return len(self.scopes)


class Analyzer(ScopeMixin):
    def __init__(self, program, project=None):
        self.program = program
        self.project = project
        self.methods = {}
        self.scopes = [{}]

    def check(self):
        return "check:" + self.program

    def declare(self):
        if self.program == "java/lang/Object":
            raise ValueError("bootstrap")
        self.methods[self.program] = self.check()
        return sorted(self.methods.items()), self.depth()
'''

PROJECT = '''from .sema import Analyzer


class Project:
    def __init__(self, programs, *, analyzer_type=Analyzer):
        self.analyzers = {}
        for program in programs:
            analyzer = analyzer_type(program, self)
            self.analyzers[program] = analyzer.declare()
'''

MODEL = '''from .sema import Analyzer
from .project import Project


class EdgeModel:
    def enter(self):
        self.current = "init"
        self.before_super = False
        return self.current


class Derived(EdgeModel, Analyzer):
    def __init__(self, program, project):
        super().__init__(program, project)
        self.edges = {}

    def check(self):
        return "derived:" + self.program + ":" + self.enter() + ":" + str(len(self.edges))


class ModelProject(Project):
    def __init__(self, programs):
        super().__init__(programs, analyzer_type=Derived)


def run_model(programs):
    return ModelProject(programs).analyzers
'''

ENTRIES = {
    # Only lay.model names Derived: SourceAnalyzer's only-subclass shape.
    "unique_subclass": '''from lay.project import Project
from lay.model import run_model

print(Project(["Main", "Other"]).analyzers)
print(run_model(["Model"]))
''',
    # The entry also binds Derived: no single subclass, plain base methods.
    "visible_subclass": '''from lay.project import Project
from lay.model import Derived, ModelProject
from lay.sema import Analyzer

print(Project(["Main"]).analyzers)
print(ModelProject(["Model"]).analyzers)
derived = Derived("Direct", None)
print(derived.declare(), derived.program, derived.current, isinstance(derived, Analyzer))
''',
}


def _run(executable):
    environment = dict(os.environ)
    environment.pop("LC_ALL", None)
    return subprocess.run([str(executable)], capture_output=True, text=True,
                          timeout=60, env=environment)


def _cpython(source, cwd):
    reference = subprocess.run([sys.executable, str(source)], capture_output=True,
                               text=True, timeout=60, cwd=str(cwd))
    assert reference.returncode == 0, reference.stderr
    return reference.stdout.splitlines()


def test_base_after_a_base_with_fields_matches_cpython(tmp_path):
    from pcc.frontends.python.pipeline import compile_python

    source = tmp_path / "multiple_bases.py"
    source.write_text(SINGLE_MODULE, encoding="utf-8")
    expected = _cpython(source, tmp_path)
    executable = tmp_path / "multiple_bases"
    compile_python(str(source), str(executable), ir_scaffold_mode="on", backend="self")
    result = _run(executable)
    assert (result.returncode, result.stderr) == (0, "")
    assert result.stdout.splitlines() == expected


def test_private_names_read_by_name_use_the_class_spelling(tmp_path):
    """6.2.1 name mangling on the by-name paths a moved field now takes.

    ``Counter.__total += 1`` read ``__total`` unmangled and passed the
    missing value on to ``+``, which replaced the AttributeError.
    """
    from pcc.frontends.python.pipeline import compile_python

    source = tmp_path / "private_names.py"
    source.write_text(PRIVATE_NAMES, encoding="utf-8")
    expected = _cpython(source, tmp_path)
    executable = tmp_path / "private_names"
    compile_python(str(source), str(executable), ir_scaffold_mode="on", backend="self")
    result = _run(executable)
    assert (result.returncode, result.stderr) == (0, "")
    assert result.stdout.splitlines() == expected


def test_only_moved_fields_leave_their_fixed_slot():
    from pcc.frontends.python.codegen.layer1 import L1CodeGen
    from pcc.frontends.python.py_lift import parse_and_lift
    from pcc.frontends.python.type_infer import infer_module

    module = infer_module(parse_and_lift(SINGLE_MODULE, "multiple_bases.py", "multiple_bases"))
    codegen = L1CodeGen(module, ir_scaffold_mode="on", emit_cpy_main_exitcode=False)
    text = str(codegen.generate(module))
    # Left is the first base: Both keeps ``left`` in Left's slot 0.
    assert "@py_instance_get_field" in function_body(text, "user_multiple_bases_Left_get_left")
    right = function_body(text, "user_multiple_bases_Right_get_right")
    assert "@py_instance_get_field" not in right and "@py_obj_getattr" in right
    store = function_body(text, "user_multiple_bases_Right_set_right")
    assert "@py_instance_set_field" not in store and "@py_instance_assign_field" not in store


@pytest.mark.parametrize("entry", sorted(ENTRIES))
def test_cross_module_subclass_layouts_match_cpython(tmp_path, entry):
    from pcc.frontends.python.pipeline import compile_python

    package = tmp_path / "lay"
    package.mkdir()
    (package / "__init__.py").write_text("", encoding="utf-8")
    (package / "sema.py").write_text(SEMA, encoding="utf-8")
    (package / "project.py").write_text(PROJECT, encoding="utf-8")
    (package / "model.py").write_text(MODEL, encoding="utf-8")
    source = tmp_path / "main.py"
    source.write_text(ENTRIES[entry], encoding="utf-8")
    expected = _cpython(source, tmp_path)
    executable = tmp_path / "main"
    compile_python(str(source), str(executable), ir_scaffold_mode="on", backend="self")
    result = _run(executable)
    assert (result.returncode, result.stderr) == (0, "")
    assert result.stdout.splitlines() == expected


def _class(owner, bases, fields, methods=()):
    return {"kind": "class", "owning_module": owner, "base_names": tuple(bases),
            "field_names": tuple(fields),
            "methods": tuple({"name": name} for name in methods)}


def _graph():
    return {
        "sema": {"Analyzer": _class("sema", (), ("program", "project"), ("check",))},
        "model": {
            "Analyzer": _class("sema", (), ("program", "project"), ("check",)),
            "Edge": _class("model", (), ("current",)),
            "Derived": _class("model", ("Edge", "Analyzer"),
                              ("current", "program", "project"), ("check", "enter")),
            "Tail": _class("model", ("Analyzer",), ("program", "project", "tail")),
        },
    }


def test_complete_graph_facts_reach_the_base_module_view():
    from pcc.frontends.python.codegen.class_override_index import (
        DESCENDANT_METHODS,
        DESCENDANT_MOVED_FIELDS,
        HAS_DESCENDANT,
        annotate_descendant_class_facts,
        build_export_method_overrides,
        build_export_moved_fields,
        own_class_descendant_facts,
    )

    exports = _graph()
    assert build_export_moved_fields(exports) == {"sema.Analyzer": {"program", "project"}}
    annotate_descendant_class_facts(exports)
    record = exports["sema"]["Analyzer"]
    assert record[DESCENDANT_MOVED_FIELDS] == ("program", "project")
    assert record[DESCENDANT_METHODS] == ("check", "enter")
    assert record[HAS_DESCENDANT] is True
    assert exports["model"]["Tail"][HAS_DESCENDANT] is False
    assert own_class_descendant_facts(exports["sema"]) == {"Analyzer": record}
    # A dependency view without the subclass module still answers.
    view = {"sema": exports["sema"]}
    assert build_export_moved_fields(view) == {"sema.Analyzer": {"program", "project"}}
    assert build_export_method_overrides(view)["sema.Analyzer"] >= {"check", "enter"}


def test_subclass_self_type_requires_an_extending_layout():
    from pcc.frontends.python.py_ast import ClassType
    from pcc.frontends.python.type_infer import _derived_layout_extends

    ctx = SimpleNamespace(external_exports=_graph(), module_name="sema")
    analyzer = ClassType(name="Analyzer", module="sema")
    assert not _derived_layout_extends(ctx, "Analyzer", analyzer, "model", "Derived", None)
    assert _derived_layout_extends(ctx, "Analyzer", analyzer, "model", "Tail", None)
    # A class without fields (a mixin) is extended by any layout.
    assert _derived_layout_extends(ctx, "Edge", None, "model", "Derived", None)


BASE_SHAPES = '''from typing import Generic, TypeVar

T = TypeVar("T")


class Named(Generic[T]):
    def step(self):
        return "base"

    def run(self):
        return self.step()


class Qualified(Generic[T]):
    def step(self):
        return "base"

    def run(self):
        return self.step()


class Aliased:
    def step(self):
        return "base"

    def run(self):
        return self.step()


class Called:
    def step(self):
        return "base"

    def run(self):
        return self.step()


class Sized:
    def size(self):
        return 0

    def run(self):
        return self.size()


class Measured:
    def size(self):
        return 3
'''
BASE_SHAPES_MAIN = '''import shapes
from shapes import Measured, Named, Sized


class A(Named[int]):
    def step(self):
        return "subscripted name"


class B(shapes.Qualified[int]):
    def step(self):
        return "subscripted attribute"


Alias = shapes.Aliased


class C(Alias):
    def step(self):
        return "assigned name"


def pick():
    return shapes.Called


class D(pick()):
    def step(self):
        return "call"


class E(Measured, Sized):
    pass


print(A().run())
print(B().run())
print(C().run())
print(D().run())
print(E().run())
'''


def test_every_base_spelling_overrides_the_method_its_base_calls(tmp_path):
    """3.3.3.1 and 8.8: a base class is whatever its expression evaluates to.

    ``shapes`` is compiled without the subclasses in sight. Each ``run`` called
    the base's own method directly, because the classes deriving through a
    subscript, an assigned name or a call were not counted as subclasses, and
    ``E`` takes ``size`` from a class that ``Sized`` does not know.
    """
    from pcc.frontends.python.pipeline import compile_python

    (tmp_path / "shapes.py").write_text(BASE_SHAPES, encoding="utf-8")
    source = tmp_path / "main.py"
    source.write_text(BASE_SHAPES_MAIN, encoding="utf-8")
    expected = _cpython(source, tmp_path)
    assert expected == ["subscripted name", "subscripted attribute", "assigned name", "call", "3"]
    executable = tmp_path / "main"
    compile_python(str(source), str(executable), ir_scaffold_mode="on", backend="self")
    result = _run(executable)
    assert (result.returncode, result.stderr) == (0, "")
    assert result.stdout.splitlines() == expected


def test_overrides_reach_bases_named_by_a_subscript_another_branch_or_at_run_time():
    from pcc.frontends.python.codegen.class_override_index import (
        SUBSCRIPTED_BASE_NAMES,
        build_export_method_overrides,
    )

    def record(owner, bases, methods, subscripted=(), run_time=False):
        return {"kind": "class", "owning_module": owner, "base_names": tuple(bases),
                SUBSCRIPTED_BASE_NAMES: tuple(subscripted), "runtime_layout": run_time,
                "methods": tuple({"name": name} for name in methods)}

    exports = {
        "abc": {
            "Sized": record("abc", (), ("__len__",)),
            "Sequence": record("abc", ("Sized",), ("index",)),
            "MutableSequence": record("abc", ("Sequence",), ("insert", "append")),
            "MutableMapping": record("abc", (), ("update", "__getitem__")),
        },
        "m": {
            "Base": record("m", (), ("__len__", "__getitem__"), subscripted=("Sequence",)),
            "Rep": record("m", (), ("insert",), subscripted=("Base", "MutableSequence")),
            # typing.MutableMapping is no class of typing.
            "Table": record("m", ("typing.MutableMapping",), ("__getitem__",)),
            "Plain": record("m", (), ("helper",)),
            "Open": record("m", (), ("update", "helper", "other"), run_time=True),
        },
    }
    overrides = build_export_method_overrides(exports)
    # Rep defines insert and takes __len__ from Base, ahead of MutableSequence.
    assert overrides["abc.MutableSequence"] == {"insert", "__len__"}
    assert overrides["abc.Sequence"] == {"insert", "append", "__len__", "__getitem__"}
    assert overrides["m.Base"] == {"insert"}
    # Open may derive from any class; only names a class resolves matter to it.
    assert overrides["abc.MutableMapping"] == {"__getitem__", "update"}
    assert overrides["m.Plain"] == {"helper"}
    assert "other" not in overrides.get("abc.Sized", ())
