"""The annotation of a result does not change what a function returns.

https://docs.python.org/3.15/reference/compound_stmts.html#function-definitions
"""
import pytest

from pcc.frontends.python.py_lift import parse_and_lift
from pcc.frontends.python.type_infer import infer_module
from pcc.frontends.python.types import PyFrontendError
from tests.python.program_comparison import assert_same_as_cpython
from tests.python.return_hint_support import hinted_functions

PROGRAM = '''import contextlib


class Item:
    def __init__(self): self.name = "item"; self.count = 1


class Other:
    def __init__(self): self.extra = 1; self.name = "other"; self.count = 2.5
    def hello(self): return "hello"


def text() -> str: return 3


def moved() -> str:
    value = b"raw"
    return value


def number() -> int: return "a"


def either(flag) -> int:
    if flag: return 1
    return "two"


def mapping() -> dict: return Other()
def sequence() -> list: return {1: 2}
def fixed() -> tuple: return [1, 2]
def group() -> set: return {1: 2}
def instance() -> Item: return Other()
def class_object() -> Item: return Other
def string() -> Item: return "text"
def function() -> Item: return lambda: 5
def pair() -> dict: return 1, 2
def whole() -> float: return 3


def nested() -> Other:
    try:
        for x in range(3):
            with contextlib.nullcontext():
                while x:
                    return Item()
    finally:
        print("finally")


def steps() -> str:
    yield 1
    return 5


def recursive(n) -> str:
    if n == 0: return 0
    return recursive(n - 1) + 1


def parsed(x) -> str:
    try: return int(x)
    except ValueError as err: return err


def smallest(seen) -> str:
    family = [int(x) for x in seen]
    return min(family)


class Methods:
    def myself(self) -> str: return self
    @property
    def size(self) -> str: return 7
    @classmethod
    def kind(cls) -> str: return cls
    @staticmethod
    def letters() -> list: return "q"


print(text() + 1, moved(), number() + "b", either(True) + 1, either(False) + "!")
print(mapping().extra, sequence()[1], fixed()[0], group() | {3: 4}, whole() == 3)
print(instance().name, instance().count, instance().hello(), class_object().__name__, string().upper(), function()())
print(nested().count)


def run():
    print("returned", (yield from steps()))


print(list(run()), recursive(4), parsed("5") + 1, type(parsed("x")).__name__, smallest("312") + 1)
a, b = pair()
x = Methods()
print(a, b, x.myself() is x, x.size + 1, Methods.kind() is Methods, Methods.letters().upper(), x.letters()[0])
print(text.__annotations__, instance.__annotations__)
value = number(); value += "z"
print(value, isinstance(text(), str), isinstance(number(), int), type(fixed()), str(text()), f"{either(False)}")
print({text(): 1}, text() == 3, text() == "3", number() in "abc", len(sequence()), bool(mapping()), not fixed())
'''


@pytest.mark.integration
@pytest.mark.parametrize("python_program_compiler", ("pcc0", "pcc1"), indirect=True)
def test_a_result_of_another_type_is_returned_as_it_is(python_program_compiler, pcc_runtime_archive, tmp_path):
    assert_same_as_cpython(tmp_path, {"main.py": PROGRAM}, python_program_compiler, pcc_runtime_archive)


def _inferred(source):
    return infer_module(parse_and_lift(source, "app.py", "app"))


def test_only_the_returns_of_another_type_are_changed():
    module = _inferred(
        "def a() -> str:\n    return 'a'\n"
        "def b() -> str:\n    def c() -> str:\n        return 3\n    return c()\n"
        "class D:\n    def e(self) -> list:\n        return ()\n"
        "def f() -> str:\n    yield 1\n    return 2\n")
    assert hinted_functions(module) == ["c", "e"]


@pytest.mark.parametrize("source", [
    "from pcc.extern import c_abi_export\n@c_abi_export('f')\ndef f() -> float:\n    return 'a'\n",
    "from pcc import i64\ndef f() -> i64:\n    return 'a'\n",
    "__pcc_runtime_port__ = True\ndef f() -> str:\n    return 3\n",
    "import pcc\n@pcc.valueclass\nclass Point:\n    x: int\ndef f() -> Point:\n    return 'a'\n",
])
def test_a_result_with_a_machine_layout_must_have_its_type(source):
    with pytest.raises(PyFrontendError, match="return type mismatch"):
        _inferred(source)
