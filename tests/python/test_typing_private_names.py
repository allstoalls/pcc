"""The private classes and values of typing that libraries use: _SpecialForm, _GenericAlias, _Final, _tp_cache, _type_check.

typing_extensions derives its forms from them. They are CPython's, Lib/typing.py; no reference documents them.
"""
import os
import subprocess
import sys
import typing

import pytest

from pcc.frontends.python.pipeline import compile_python
from pcc.frontends.python.typing_values import RUNTIME_BASES, STAR_NAMES, VALUE_MODULES

PROGRAM = '''\
"""private classes and values of typing"""
import typing
from typing import _GenericAlias, List, Optional, Any


class Form(typing._Final, _root=True):
    __slots__ = ("_name", "__doc__", "_getitem")

    def __init__(self, getitem):
        self._getitem = getitem
        self._name = getitem.__name__
        self.__doc__ = getitem.__doc__

    def __getattr__(self, item):
        if item in {"__name__", "__qualname__"}:
            return self._name
        raise AttributeError(item)

    def __repr__(self):
        return f"mine.{self._name}"

    @typing._tp_cache
    def __getitem__(self, parameters):
        print("made", parameters)
        return self._getitem(self, parameters)


class Named(typing._SpecialForm, _root=True):
    def __repr__(self):
        return "mine." + self._name


@Form
def Pair(self, parameters):
    """two"""
    return typing._GenericAlias(self, parameters)


@Named
def Only(self, parameters):
    """one"""
    item = typing._type_check(parameters, f"{self._name} accepts only a single type.")
    return typing._GenericAlias(self, (item,))


class Alias(typing._GenericAlias, _root=True):
    def copy_with(self, params):
        return Alias(self.__origin__, params)

    def __repr__(self):
        return "Alias" + super().__repr__()


def refused(call):
    try:
        call()
    except TypeError as error:
        print("TypeError", error)


def derive_final():
    class Bad(typing._Final):
        pass


def derive_alias():
    class Bad(_GenericAlias):
        pass


def derive_form():
    class Bad(Only):
        pass


print(Form.__mro__, Form.__bases__, Named.__mro__[1:4])
print(Pair, Pair.__name__, Pair.__doc__, Only, Only.__name__, Only.__doc__, Only.__module__, Named.__module__)
print(Pair[int, str], Pair[int, str] is Pair[int, str], Pair[[1], 2].__args__)
print(Only[int], Only[int].__args__, Only[int] == Only[int])
for call in (derive_final, derive_alias, derive_form, lambda: Only(), lambda: Only[1, 2], lambda: isinstance(1, Only)):
    refused(call)
print(isinstance(List[int], _GenericAlias), isinstance(List, _GenericAlias), isinstance(List, typing._BaseGenericAlias))
print(isinstance(Optional, typing._SpecialForm), isinstance(Pair, typing._SpecialForm), typing._type_check(None, "x"))
T = typing.TypeVar("T")
made = Alias(list, (T,))
print(made, made[int], type(made[int]) is Alias, typing.get_origin(made), typing.get_args(made[int]))
print(typing._type_repr(int), typing._ASSERT_NEVER_REPR_MAX_LENGTH, "__slots__" in typing.EXCLUDED_ATTRIBUTES)
print(typing._AnnotatedAlias.__name__, typing._LiteralGenericAlias.__name__, typing._TypedDictMeta.__name__,
      typing._ProtocolMeta.__name__, typing._ConcatenateGenericAlias.__name__, typing.NamedTupleMeta.__name__)
print(type(typing.Annotated[int, 1]) is typing._AnnotatedAlias, type(typing.Literal[1]) is typing._LiteralGenericAlias)
try:
    typing._overload_dummy()
except NotImplementedError as error:
    print(str(error)[:40])
print(typing.Protocol.__class__ is typing._ProtocolMeta, List.__name__, typing.get_origin(List), typing.Optional.__name__)
for item in (Optional, List, Pair, typing.Annotated[int, 1], typing.Callable[[int], str]):
    refused(lambda: iter(item))
'''
OUTPUT = """\
(<class '__main__.Form'>, <class 'typing._Final'>, <class 'object'>) (<class 'typing._Final'>,) (<class 'typing._SpecialForm'>, <class 'typing._Final'>, <class 'typing._NotIterable'>)
mine.Pair Pair two mine.Only Only one __main__ __main__
made (<class 'int'>, <class 'str'>)
made ([1], 2)
mine.Pair[int, str] True ([1], 2)
mine.Only[int] (<class 'int'>,) True
TypeError Cannot subclass special typing classes
TypeError Cannot subclass special typing classes
TypeError Cannot subclass mine.Only
TypeError Cannot instantiate mine.Only
TypeError Only accepts only a single type. Got (1, 2).
TypeError mine.Only cannot be used with isinstance()
True False True
True False <class 'NoneType'>
Aliaslist[~T] Aliaslist[int] True <class 'list'> (<class 'int'>,)
int 100 True
_AnnotatedAlias _LiteralGenericAlias _TypedDictMeta _ProtocolMeta _ConcatenateGenericAlias NamedTupleMeta
True True
You should not call an overloaded functi
True List <class 'list'> Optional
TypeError '_SpecialForm' object is not iterable
TypeError '_SpecialGenericAlias' object is not iterable
TypeError '_AnnotatedAlias' object is not iterable
TypeError '_CallableGenericAlias' object is not iterable
"""
STAR = """
from typing import *
from dataclasses import *


@dataclass
class Data:
    shared: ClassVar[int] = 3
    size: int
    given: InitVar[int]
    _: KW_ONLY
    items: List[int] = field(default_factory=list)

    def __post_init__(self, given):
        self.size += given


class Movie(TypedDict, total=False):
    name: Required[str]
    year: int


class Point(NamedTuple):
    x: int
    y: int = 2


print([name in globals() for name in ("_GenericAlias", "_Final", "_tp_cache")], List[int])
print(Movie(name="a"), Movie.__required_keys__, Movie.__total__, Point(1))
print(Data(1, 2, items=[5]), Data(1, 2).items, [item.name for item in fields(Data)], Data.shared)
print(Data.__doc__)
"""
STAR_OUTPUT = """\
[False, False, False] typing.List[int]
{'name': 'a'} frozenset({'name'}) False Point(x=1, y=2)
Data(size=3, items=[5]) [] ['size', 'items'] 3
Data(size: int, given: dataclasses.InitVar[int], *, items: List[int] = <factory>)
"""


def run(command):
    result = subprocess.run(command, capture_output=True, text=True, timeout=30, env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1"))
    return result.returncode, result.stdout, result.stderr


PROGRAMS = pytest.mark.parametrize("program,expected", ((PROGRAM, OUTPUT), (STAR, STAR_OUTPUT)), ids=("private", "star"))


@PROGRAMS
def test_cpython_reference(tmp_path, program, expected):
    source = tmp_path / "main.py"
    source.write_text(program)
    assert run([sys.executable, str(source)]) == (0, expected, "")


@pytest.mark.integration
@PROGRAMS
def test_native_program(tmp_path, program, expected, pcc_runtime_archive):
    source, binary = tmp_path / "main.py", tmp_path / "main"
    source.write_text(program)
    compile_python(str(source), str(binary), backend="self", runtime_archive=str(pcc_runtime_archive))
    assert run([str(binary)]) == (0, expected, "")


def test_the_names_are_cpythons():
    private = {name for name in VALUE_MODULES if name.startswith("_")}
    assert {"_Final", "_GenericAlias", "_SpecialForm", "_tp_cache", "_type_check"} <= private
    assert all(hasattr(typing, name) for name in private)
    assert not private & set(STAR_NAMES)
    assert {name for name in private if isinstance(getattr(typing, name), type)} <= set(RUNTIME_BASES)
