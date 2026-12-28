"""Subscripted class bases: ``class G(B[int])`` and ``class N(list[int])``.

A base expression that is not a class is replaced by its ``__mro_entries__``
result (Language Reference 3.3.3.1, "Resolving MRO entries"; PEP 560). The
alias that subscribing a typing generic class makes and a builtin's
types.GenericAlias both answer with their origin alone, so ``class G(B[int])``
has the bases of ``class G(B)``: G inherits B's methods and fields,
``G.__bases__ == (B,)`` and ``isinstance(G(...), B)``. ``Generic[T]`` and
``Protocol[T]`` contribute typing's run-time Generic and Protocol classes
(tests/python/test_typing_generic_runtime.py).

A subscription without a static generic origin is evaluated at the class
statement, including its key, a possible TypeError and any hook the class
has acquired (tests/python/test_computed_class_bases.py).

The program also reads ``__bases__``, which classes did not provide, and
instantiates an abstract generic subclass without ``__init__`` inside
``try``: object.__new__'s TypeError used to stay pending past the handler.
"""
import os
import re
import subprocess
import sys
import textwrap

import pytest

from pcc.frontends.python import type_infer
from pcc.frontends.python.codegen.layer1 import L1CodeGen
from pcc.frontends.python.pipeline import compile_python
from pcc.frontends.python.py_lift import parse_and_lift


PROGRAM = textwrap.dedent(
    """
    from abc import ABC, abstractmethod
    from typing import Generic, Protocol, TypeVar

    T = TypeVar("T")
    K = TypeVar("K")


    class Box(Generic[T]):
        def __init__(self, item: T) -> None:
            self.item = item

        def get(self) -> T:
            return self.item

        def describe(self) -> str:
            return "Box(" + repr(self.item) + ")"


    class IntBox(Box[int]):
        def double(self) -> int:
            return self.item * 2


    class Pair(Box[str]):
        def __init__(self, item: str, other: str) -> None:
            super().__init__(item)
            self.other = other

        def describe(self) -> str:
            return "Pair(" + self.item + "," + self.other + ") " + super().describe()


    class Keyed(Box[T], Generic[K, T]):
        def __init__(self, key: K, item: T) -> None:
            Box.__init__(self, item)
            self.key = key


    class Named(Keyed[str, int]):
        pass


    class Reader(Protocol[T]):
        def read(self) -> T: ...

        def twice(self) -> list:
            return [self.read(), self.read()]


    class Counter(Reader[int]):
        def __init__(self) -> None:
            self.n = 0

        def read(self) -> int:
            self.n += 1
            return self.n


    class Repo(ABC, Generic[T]):
        @abstractmethod
        def load(self) -> T: ...


    class IntRepo(Repo[int]):
        pass


    class Numbers(list[int]):
        def total(self) -> int:
            return sum(self)


    class Plain:
        pass


    class Shadow:
        __bases__ = 5


    def main() -> None:
        b = IntBox(21)
        print(b.get(), b.double(), b.describe())
        print(isinstance(b, Box), issubclass(IntBox, Box), IntBox.__bases__ == (Box,))
        print([c.__name__ for c in IntBox.__mro__[:2]])
        p = Pair("a", "b")
        print(p.describe(), p.get(), isinstance(p, Box))
        n = Named("k", 7)
        print(n.key, n.get(), n.describe(), Named.__mro__[1] is Keyed, Keyed.__mro__[1] is Box)
        c = Counter()
        print(c.twice(), c.read(), Counter.__mro__[1] is Reader)
        try:
            IntRepo()
        except TypeError as error:
            print(error)
        print(sorted(IntRepo.__abstractmethods__), isinstance(IntRepo, type))
        nums = Numbers([1, 2, 3])
        nums.append(4)
        print(nums.total(), len(nums), isinstance(nums, list), nums[1:])
        print(Plain.__bases__ == (object,), Shadow.__bases__ == (object,), Numbers.__bases__ == (list,))
        print(len(Pair.__bases__), Keyed.__bases__[0] is Box, Named.__bases__ == (Keyed,))


    main()
    """
).lstrip()
OUTPUT = (
    "21 42 Box(21)\n"
    "True True True\n"
    "['IntBox', 'Box']\n"
    "Pair(a,b) Box('a') a True\n"
    "k 7 Box(7) True True\n"
    "[1, 2] 3 True\n"
    "Can't instantiate abstract class IntRepo without an implementation for abstract method 'load'\n"
    "['load'] True\n"
    "10 4 True [2, 3, 4]\n"
    "True True True\n"
    "1 True True\n"
)

PACKAGE = {
    "base.py": textwrap.dedent(
        """
        from typing import Generic, TypeVar

        T = TypeVar("T")


        class Box(Generic[T]):
            def __init__(self, item: T) -> None:
                self.item = item

            def get(self) -> T:
                return self.item
        """
    ).lstrip(),
    "mid.py": textwrap.dedent(
        """
        import base
        from base import Box


        class IntBox(Box[int]):
            def double(self) -> int:
                return self.item * 2


        class StrBox(base.Box[str]):
            def shout(self) -> str:
                return self.item.upper()
        """
    ).lstrip(),
    "main.py": textwrap.dedent(
        """
        from base import Box
        from mid import IntBox, StrBox


        def main() -> None:
            i = IntBox(4)
            s = StrBox("hey")
            print(i.get(), i.double(), s.get(), s.shout())
            print(isinstance(i, Box), isinstance(s, Box), IntBox.__bases__ == (Box,), StrBox.__bases__[0] is Box)
            print([c.__name__ for c in StrBox.__mro__[:2]])


        main()
        """
    ).lstrip(),
}
PACKAGE_OUTPUT = "4 8 hey HEY\nTrue True True True\n['StrBox', 'Box']\n"


def _generate(source):
    module = type_infer.infer_module(parse_and_lift(source, "generic_bases.py", "generic_bases"))
    codegen = L1CodeGen(module, ir_scaffold_mode="on")
    return str(codegen.generate(module))


def _class_base_count(text, class_name):
    match = re.search(
        r"@py_class_new\(ptr %[^,]+, ptr (?:null|%[^,]+), i32 (\d+), ptr null, i32 0\)",
        "\n".join(line for line in text.splitlines() if "%class." + class_name + "." in line),
    )
    assert match is not None, class_name
    return int(match.group(1))


GENERIC_HEADER = "from typing import Generic, TypeVar\n\nT = TypeVar('T')\n\n\nclass Box(Generic[T]):\n    pass\n\n\n"


@pytest.mark.parametrize("base", ["Box[int]", "Box[T]", "Box[list[int]]"])
def test_user_generic_base_joins_the_native_class(base):
    text = _generate(GENERIC_HEADER + "class Sub(" + base + "):\n    pass\n")
    # Box's base is typing.Generic; Box[...] contributes Box alone.
    assert _class_base_count(text, "Box") == 1
    assert _class_base_count(text, "Sub") == 1


@pytest.mark.parametrize("subscripted,bare,count", [
    ("list[int]", "list", 1),
    ("tuple[int, ...]", "tuple", 1),
    ("set[str]", "set", 1),
    # dict is an entry of its subclasses' MRO, like list and set.
    ("dict[str, int]", "dict", 1),
])
def test_builtin_generic_alias_base_lowers_as_its_origin(subscripted, bare, count):
    # types.GenericAlias.__mro_entries__ is (origin,): the subscripted base
    # and its bare origin build the same class.
    for base in (subscripted, bare):
        assert _class_base_count(_generate("class Sub(" + base + "):\n    pass\n"), "Sub") == count


@pytest.mark.parametrize("base", ["Box[int]", "int[str]"])
def test_non_generic_subscriptions_reach_runtime_base_resolution(base):
    text = _generate("class Box:\n    pass\n\nclass Sub(" + base + "):\n    pass\n")
    assert re.search(r"call [^\n]*@py_class_resolve_bases\(", text)


SUBSCRIPTIONS = """
events = []


def key(name):
    events.append(name)
    return int


class Plain:
    pass


class Parent:
    pass


if False:
    class Skipped(int[key("unreached")]):
        pass


try:
    class Bad(Plain[key("plain")]):
        events.append("body")
except TypeError as error:
    print(str(error))


try:
    class AlsoBad(int[key("builtin")]):
        pass
except TypeError as error:
    print(str(error))


def route(cls, arg):
    events.append("hook")
    print(cls is Plain, arg is int)
    return Parent


Plain.__class_getitem__ = classmethod(route)


class Good(Plain[key("patched")]):
    pass


print(events, Good.__bases__ == (Parent,), isinstance(Good(), Parent))
print("Bad" in globals(), "AlsoBad" in globals(), "Skipped" in globals())
"""


def test_subscriptions_observe_runtime_errors_and_hooks(tmp_path, python_program_compiler, pcc_runtime_archive):
    path = tmp_path / "subscriptions.py"
    out = tmp_path / "subscriptions.out"
    path.write_text(SUBSCRIPTIONS, encoding="utf-8")
    ref = subprocess.run([sys.executable, "-I", "-S", str(path)], capture_output=True,
                         timeout=15, check=True)
    python_program_compiler(str(path), str(out), backend="self", runtime_archive=str(pcc_runtime_archive))
    actual = subprocess.run([str(out)], capture_output=True, timeout=15)
    assert (actual.returncode, actual.stdout, actual.stderr) == (0, ref.stdout, ref.stderr)


def test_typing_generic_and_protocol_are_class_bases():
    text = _generate(
        GENERIC_HEADER
        + "from typing import Protocol\n\n\nclass P(Protocol[T]):\n    def f(self) -> int: ...\n"
    )
    # Generic[T] contributes typing.Generic, Protocol[T] typing.Protocol.
    assert _class_base_count(text, "Box") == 1
    assert _class_base_count(text, "P") == 1


def test_abstract_class_without_init_checks_object_new():
    # object.__new__ refuses an abstract class with NULL; the constructor
    # takes the exception edge on that NULL although no __init__ runs.
    text = _generate(
        "from abc import ABC, abstractmethod\n\n\nclass R(ABC):\n    @abstractmethod\n"
        "    def load(self): ...\n\n\ndef make():\n    return R()\n"
    )
    make = [chunk for chunk in text.split("\ndefine ")
            if chunk.split("\n", 1)[0].startswith("external ptr @user_generic_bases_make()")]
    assert len(make) == 1
    instance = re.search(r"(%inst\.R\.[0-9.]+) = call ptr \(ptr\) @py_instance_new", make[0])
    assert instance is not None
    assert re.search(r"= icmp eq ptr " + re.escape(instance.group(1)) + r", null\b", make[0])


def test_reference_output(tmp_path):
    result = subprocess.run([sys.executable, "-c", PROGRAM], capture_output=True, text=True, timeout=60)
    assert (result.returncode, result.stdout, result.stderr) == (0, OUTPUT, "")
    result = subprocess.run([sys.executable, str(_write_package(tmp_path))], capture_output=True,
                            text=True, timeout=60)
    assert (result.returncode, result.stdout, result.stderr) == (0, PACKAGE_OUTPUT, "")


def _write_package(tmp_path):
    for name, text in PACKAGE.items():
        (tmp_path / name).write_text(text)
    return tmp_path / "main.py"


def _run_native(source, pcc_runtime_archive):
    binary = source.with_suffix("")
    compile_python(str(source), str(binary), backend="self", ir_scaffold_mode="on",
                   runtime_archive=str(pcc_runtime_archive))
    environment = dict(os.environ, PATH="", PCC_HOST_PYTHON="/usr/bin/false", PCC_HOST_PCC="/usr/bin/false")
    environment.pop("LC_ALL", None)
    result = subprocess.run([str(binary)], env=environment, capture_output=True, text=True, timeout=20)
    return result.returncode, result.stdout, result.stderr


@pytest.mark.integration
def test_native_program_matches_cpython(tmp_path, pcc_runtime_archive):
    source = tmp_path / "generic_bases.py"
    source.write_text(PROGRAM)
    assert _run_native(source, pcc_runtime_archive) == (0, OUTPUT, "")


@pytest.mark.integration
def test_native_package_matches_cpython(tmp_path, pcc_runtime_archive):
    assert _run_native(_write_package(tmp_path), pcc_runtime_archive) == (0, PACKAGE_OUTPUT, "")
