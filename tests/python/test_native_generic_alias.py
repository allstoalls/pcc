"""Generic aliases and unions of types in native programs.

Library Reference, "Generic Alias Type" and "Union Type": subscripting
list, tuple, dict, set or type builds a ``types.GenericAlias`` with
``__origin__`` and ``__args__``; ``X | Y`` over types and None builds a
``types.UnionType`` (``typing.Union`` in 3.15), equal regardless of order,
collapsing duplicates, usable in isinstance and issubclass. A module-level
alias such as ``Path = tuple[Field | Index, ...]`` (pcc.analysis.ownership)
evaluates both. pcc/stdlib/types.py implements the two types; the runtime
builds them for builtin type subscripts and ``|`` between types, importing
the compiled ``types`` module on first use, and the dependency scan puts
that module in every program that subscripts a builtin generic type.
"""
from __future__ import annotations

import os
from itertools import product
from pathlib import Path
import runpy
import subprocess
import sys
import types

import pytest

PROGRAM = r'''from dataclasses import dataclass


@dataclass(frozen=True)
class Field:
    name: str


@dataclass(frozen=True)
class Index:
    value: int


Path = tuple[Field | Index, ...]
State = dict[str, set[Path]]
print(Path, State, Field | Index, int | None, None | int, (int | str) | float, int | int)
print(type(Path).__name__, Path.__origin__ is tuple, Path.__args__[1] is Ellipsis,
      list[int] == list[int], list[int] == list[str], hash(list[int]) == hash(list[int]))
print((int | str) == (str | int), type(int | str).__name__, isinstance(3, int | str),
      isinstance(3.0, int | str), issubclass(bool, int | None), list[int](["a"]))
print(repr(tuple[()]), repr(type[int]), list[int] | None)
try:
    int | 3
except TypeError as error:
    print("TypeError", error)
'''


USER_CLASS_UNION = '''class First:
    pass


class Second:
    pass


print(First | None, None | First, First | Second, type(First | None))
print(isinstance(First(), First | None), isinstance(3, First | Second), 1 | 2, {1} | {2})
'''


PARAMETERS = '''events = []

class Inspect:
    @property
    def __parameters__(self):
        events.append("inspect")
        return ()

class Variable:
    def __eq__(self, other):
        events.append("equal")
        return True

    def __typing_subst__(self, value):
        events.append("substitute")
        return value

probe = Inspect()
alias = list[probe]
print("created", events)
print("read", alias.__parameters__, alias.__parameters__, events)
first, second = Variable(), Variable()
template = dict[first, list[second]]
parameters = template.__parameters__
print(len(parameters), parameters[0] is first, parameters[1] is second)
print(template[int, str], events)
print(list[int] is list[int], (int | str) is (int | str))
'''


@pytest.fixture
def aliases(monkeypatch):
    """Execute the provider directly, recording its native registration."""
    registered = []
    extern = types.ModuleType("pcc.extern")
    extern.c_obj = extern.c_void = None

    def bind(name, args, result):
        assert name == "py_register_type_alias_constructors"
        return lambda *constructors: registered.append(constructors)

    extern.extern = bind
    monkeypatch.setitem(sys.modules, "pcc.extern", extern)
    source = Path(__file__).resolve().parents[2] / "pcc/stdlib/_pcc_type_alias.py"
    module = runpy.run_path(str(source))
    assert registered == [(module["GenericAlias"], module["_union"], module["Union"])]
    return types.SimpleNamespace(**module)


def test_alias_fields_and_weak_reference(aliases):
    import weakref

    assert aliases.GenericAlias.__slots__ == (
        "__origin__", "__args__", "_parameters", "__unpacked__", "__weakref__",
    )
    for ctor in (types.GenericAlias, aliases.GenericAlias):
        args = (list, list)
        alias = ctor(list, args)
        assert alias.__origin__ is list and alias.__args__ is args
        assert weakref.ref(alias)() is alias
        assert alias is not ctor(list, args)
        with pytest.raises(AttributeError):
            alias.extra = 3
        assert alias.__dict__["append"] is list.append


def test_alias_parameter_discovery_is_lazy_retriable_and_identity_based(aliases):
    class Argument:
        reads = 0

        @property
        def __parameters__(self):
            self.reads += 1
            if self.reads == 1:
                raise RuntimeError("first read")
            return ()

    for constructor in (types.GenericAlias, aliases.GenericAlias):
        item = Argument()
        inner = constructor(list, item)
        union = inner | str
        assert item.reads == 0
        with pytest.raises(RuntimeError, match="first read"):
            union.__parameters__
        assert union.__parameters__ == inner.__parameters__ == ()
        assert item.reads == 2

        class Variable:
            def __eq__(self, other):
                raise AssertionError("unexpected parameter comparison")

            def __typing_subst__(self, value):
                return value

        first, second = Variable(), Variable()
        pair = constructor(dict, (first, constructor(tuple, (second, first))))
        params = pair.__parameters__
        assert len(params) == 2 and params[0] is first and params[1] is second
        assert pair.__parameters__ is params
        key, value = pair[bytes, int].__args__
        assert key is bytes and value.__args__ == (int, bytes)


def test_nested_alias_observes_the_origins_current_substitution_hook(aliases):
    for constructor in (types.GenericAlias, aliases.GenericAlias):
        class Origin:
            pass

        inner = constructor(Origin, int)
        assert constructor(list, inner).__parameters__ == ()
        Origin.__typing_subst__ = staticmethod(lambda value: str)
        outer = constructor(list, inner)
        assert outer.__parameters__[0] is inner
        Origin.__typing_subst__ = staticmethod(lambda value: bytes)
        assert outer[int].__args__ == (bytes,)


def test_ordinary_unions_have_fresh_ordered_arguments(aliases):
    atoms = (int, str, bool, None, type(None))
    for a, b, c in product(atoms, repeat=3):
        x, y, z = (type(None) if t is None else t for t in (a, b, c))
        pair = aliases._union(a, b)
        result = aliases._union(pair, c)
        expected = x | y | z
        if isinstance(expected, type):
            assert result is expected
        else:
            assert result.__args__ == expected.__args__
            assert result == aliases._union(aliases._union(c, a), b)
            assert result != aliases._union(a, bytes)
            if isinstance(pair, aliases.Union):
                assert result is not pair and result.__args__ is not pair.__args__


def test_unions_still_consult_a_metaclass(aliases):
    calls = []

    class Meta(type):
        def __eq__(self, other):
            calls.append((self, other))
            return self is other

        def __hash__(self):
            calls.append(self)
            return id(self)

    class A(metaclass=Meta):
        pass

    class B(metaclass=Meta):
        pass

    first = aliases._union(A, B)
    assert calls and calls[0][0] is A and calls[0][1] is B
    other = aliases._union(B, A)
    calls.clear()
    assert first == other
    assert any(value is A for value in calls)
    assert aliases._union(int, 1) is NotImplemented


ORDERED = '''from typing import TypeVar

T = TypeVar("T")
U = TypeVar("U")
pair = str | int
for value in (str, int, bool, None):
    result = pair | value
    print(result, result is pair, result.__args__ is pair.__args__)
    print(result == (int | str), result == (int | None | str))
print(int | int, None | bool, bool | None)
for origin in (list, tuple, dict, set, frozenset, type):
    template = dict[T, origin[U]]
    applied = template[str, int]
    print(applied, template.__parameters__ == (T, U), applied.__args__[1].__origin__ is origin)
print(dict[T, list[T]][int])
'''


@pytest.mark.parametrize("program", (PROGRAM, USER_CLASS_UNION, PARAMETERS, ORDERED),
                         ids=("aliases", "user_class_union", "parameters", "ordered"))
def test_generic_alias_program_matches_cpython(tmp_path, program):
    from pcc.frontends.python.pipeline import compile_python

    source = tmp_path / "generic_alias.py"
    source.write_text(program, encoding="utf-8")
    reference = subprocess.run([sys.executable, str(source)], capture_output=True,
                               text=True, timeout=60)
    assert reference.returncode == 0, reference.stderr
    executable = tmp_path / "generic_alias"
    compile_python(str(source), str(executable), ir_scaffold_mode="on", backend="self")
    environment = dict(os.environ)
    environment.pop("LC_ALL", None)
    result = subprocess.run([str(executable)], capture_output=True, text=True,
                            timeout=60, env=environment)
    assert (result.returncode, result.stderr) == (0, "")
    assert result.stdout.splitlines() == reference.stdout.splitlines()


def test_builtin_generic_subscript_brings_in_its_class():
    from pcc.frontends.python.pipeline_import_scan import _iter_source_import_specs

    assert "_pcc_type_alias" in _iter_source_import_specs("Path = tuple[int, ...]\n", top_level_only=True)
    assert "_pcc_type_alias" not in _iter_source_import_specs(
        "value = items[0]\nx = mylist[1]\n", top_level_only=True)


@pytest.mark.parametrize("line, needed", [
    ("x = First | None", True), ("print(int | Second)", True), ("def f(a: int | None): pass", False),
    ("def f(a: int = 1, b: int | None = None): pass", False), ("def f(a) -> int | None: pass", False),
    ("def f(a=int | None): pass", True), ("forms = {'a': int | None}", True), ("x: Alias = int | None", True),
    ("flags = O_RDWR | O_CREAT", False), ("total = left | right", False),
])
def test_a_union_of_types_brings_in_its_class(line, needed):
    from pcc.frontends.python.pipeline_import_scan import _iter_source_import_specs

    assert ("_pcc_type_alias" in _iter_source_import_specs(line + "\n", top_level_only=True)) is needed


def test_subscripted_base_keeps_live_alias(tmp_path, pcc_runtime_archive, python_program_compiler):
    source = tmp_path / "base_alias.py"
    source.write_text('''import weakref

def check():
    args = (list, list)
    alias = tuple[args]
    link = weakref.ref(alias)
    class Batch(alias):
        pass
    print(link() is alias, Batch.__orig_bases__[0] is alias, Batch.__bases__[0] is tuple)
    print(alias.__args__ is args, alias.__origin__ is tuple, alias == tuple[list, list])
    print(alias is not tuple[args], alias.__unpacked__, next(iter(alias)).__unpacked__)
    print(list[list].__args__[0] is list)
    for n in range(3):
        class Row(list[int]):
            pass
        row = Row([n])
        row.append(n + 2)
        print(Row.__bases__[0] is list, Row.__orig_bases__[0] == list[int], row[1])
    print((int | str) == (str | int))

check()
''')
    binary = tmp_path / "base_alias"
    expected = subprocess.run([sys.executable, "-I", str(source)], check=True,
                              capture_output=True, timeout=15)
    python_program_compiler(str(source), str(binary), backend="self",
                            runtime_archive=str(pcc_runtime_archive))
    actual = subprocess.run([str(binary)], capture_output=True, timeout=20,
                            env={**os.environ, "PATH": "/nonexistent"})
    assert (actual.returncode, actual.stdout, actual.stderr) == (0, expected.stdout, expected.stderr)
