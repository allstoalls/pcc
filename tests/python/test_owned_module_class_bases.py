"""Class bases bound to names of compiler-owned modules.

Class definitions (Python Language Reference 8.8) must keep the base
provided by the import. A compiled provider can supply an initializer
or reject a subclass at run time. A name with no class and no dedicated
lowering keeps its diagnostic (specs/features/python.json,
python.classes.owned-module-bases).
"""
import os
import subprocess
import sys
import textwrap

import pytest

from pcc.frontends.python import type_infer
from pcc.frontends.python.codegen.class_gen import ClassLoweringError
from pcc.frontends.python.codegen.layer1 import L1CodeGen
from pcc.frontends.python.pipeline import compile_python
from pcc.frontends.python.py_lift import parse_and_lift


def _generate(source):
    module = type_infer.infer_module(parse_and_lift(source, "owned_bases.py", "owned_bases"))
    codegen = L1CodeGen(module, ir_scaffold_mode="on")
    return str(codegen.generate(module))


@pytest.mark.parametrize("header,base,qualified", [
    ("import threading\n", "threading.get_ident", "threading.get_ident"),
    ("from typing import get_origin\n", "get_origin", "typing.get_origin"),
    ("import typing\n", "typing.get_origin", "typing.get_origin"),
    ("from typing import cast as Base\n", "Base", "typing.cast"),
])
def test_owned_module_name_without_a_native_class_is_rejected(header, base, qualified):
    source = header + "\n\nclass Derived(" + base + "):\n    a: int = 1\n"
    with pytest.raises(ClassLoweringError) as raised:
        _generate(source)
    message = str(raised.value)
    assert message.startswith("PCC-PY-OWNED-MODULE-BASE-UNIMPLEMENTED: ")
    assert "'Derived'" in message and qualified in message


@pytest.mark.parametrize("source", [
    "from enum import Enum, IntEnum\n\n\nclass C(Enum):\n    A = 1\n\n\nclass L(IntEnum):\n    A = 1\n",
    "import enum\n\n\nclass C(str, enum.Enum):\n    A = 'a'\n",
    "from typing import Generic, Protocol, TypeVar\n\nT = TypeVar('T')\n\n\nclass G(Generic[T]):\n    pass\n\n\n"
    "class P(Protocol):\n    def f(self) -> int: ...\n",
    "from abc import ABC\n\n\nclass A(ABC):\n    pass\n",
    "import abc\n\n\nclass A(abc.ABC):\n    pass\n",
    "import abc\n\n\nclass Meta(abc.ABCMeta):\n    pass\n",
    "from abc import ABCMeta as Base\n\n\nclass Meta(Base):\n    pass\n",
    "class Event:\n    pass\n\n\nclass W(Event):\n    pass\n",
    # The compiled threading provider defines Thread, Timer, local and the
    # classes of its events, conditions and semaphores.
    "from threading import Event\n\n\nclass W(Event):\n    pass\n",
    "import threading\n\n\nclass W(threading.Condition):\n    pass\n",
    "import threading\n\n\nclass W(threading.Thread):\n    pass\n",
    "from threading import Thread, local\n\n\nclass W(Thread):\n    pass\n\n\nclass L(local):\n    pass\n",
    "from typing import SupportsInt\nclass Derived(SupportsInt):\n    a: int = 1\n",
    "import typing\nclass Derived(typing.SupportsInt):\n    a: int = 1\n",
    "from typing import SupportsFloat as Base\nclass Derived(Base):\n    a: int = 1\n",
    "from typing import IO\nclass Derived(IO):\n    a: int = 1\n",
    "import typing\nclass Derived(typing.IO):\n    a: int = 1\n",
    "from typing import BinaryIO as Base\nclass Derived(Base):\n    a: int = 1\n",
    "from typing import Literal\nclass Derived(Literal):\n    a: int = 1\n",
    "import typing\nclass Derived(typing.Literal):\n    a: int = 1\n",
    "from typing import Final as Base\nclass Derived(Base):\n    a: int = 1\n",
    # A TypedDict class binds a typing form (typeddict_classes.py).
    "from typing import TypedDict\n\n\nclass D(TypedDict):\n    a: int\n\n\nclass E(D, total=False):\n    b: str\n",
    "import typing\n\n\nclass D(typing.TypedDict):\n    a: int\n",
])
def test_class_lowering_owned_names_and_user_classes_still_lower(source):
    _generate(source)


# The qualified forms of the owned markers in a closed-world build. typing and
# abc are compile-time-only imports whose provider classes are never created
# at run time; binding ``typing.Protocol`` to the provider class made the
# class statement read a null base and crash.
MARKER_PROGRAM = textwrap.dedent(
    """
    import abc
    import typing


    class Sized(typing.Protocol):
        def size(self) -> int: ...


    class Shape(abc.ABC):
        def area(self) -> int:
            return 2


    class Box:
        def size(self) -> int:
            return 21


    def double(s: Sized) -> int:
        return s.size() * 2


    print(double(Box()), Shape().area())
    """
).lstrip()
MARKER_OUTPUT = "42 2\n"


def test_marker_program_reference_output():
    result = subprocess.run([sys.executable, "-c", MARKER_PROGRAM], capture_output=True, text=True, timeout=60)
    assert (result.returncode, result.stdout, result.stderr) == (0, MARKER_OUTPUT, "")


@pytest.mark.integration
def test_qualified_owned_markers_run_natively(tmp_path, pcc_runtime_archive):
    source = tmp_path / "markers.py"
    source.write_text(MARKER_PROGRAM)
    binary = tmp_path / "markers"
    compile_python(str(source), str(binary), backend="self", ir_scaffold_mode="on",
                   runtime_archive=str(pcc_runtime_archive))
    environment = dict(os.environ, PATH="", PCC_HOST_PYTHON="/usr/bin/false", PCC_HOST_PCC="/usr/bin/false")
    environment.pop("LC_ALL", None)
    result = subprocess.run([str(binary)], env=environment, capture_output=True, text=True, timeout=20)
    assert (result.returncode, result.stdout, result.stderr) == (0, MARKER_OUTPUT, "")


def _check_provider_program(tmp_path, pcc_runtime_archive, stem, program):
    from scripts.verify_nolibpython import check_native_linkage

    source = tmp_path / (stem + ".py")
    source.write_text(program)
    binary = tmp_path / stem
    expected = subprocess.run([sys.executable, "-I", str(source)], capture_output=True, timeout=20, check=True)
    compile_python(str(source), str(binary), backend="self", ir_scaffold_mode="on",
                   runtime_archive=str(pcc_runtime_archive))
    check_native_linkage(binary)
    result = subprocess.run([str(binary)], env=dict(os.environ, PATH=""), capture_output=True, timeout=20)
    assert (result.returncode, result.stdout, result.stderr) == (0, expected.stdout, expected.stderr)


@pytest.mark.integration
def test_threading_bases_keep_provider_initialization_and_rejection(tmp_path, pcc_runtime_archive):
    _check_provider_program(tmp_path, pcc_runtime_archive, "event_bases", '''import threading
from threading import Event as Ready

class Signal(Ready):
    def ready(self):
        return self.is_set()

class Other(threading.Event):
    pass

first = Signal()
second = Other()
print(Signal.__bases__ == Other.__bases__ == (Ready,), first.ready(), second.is_set())
first.set()
print(first.ready(), first.wait(0), second.is_set())
first.clear()
print(first.ready())
try:
    class Invalid(threading.Lock):
        pass
except TypeError as error:
    print(type(error).__name__, error)
''')


@pytest.mark.integration
def test_typing_io_classes_keep_generic_bases_and_abstract_members(tmp_path, pcc_runtime_archive):
    # https://docs.python.org/3.15/library/typing.html#typing.IO
    _check_provider_program(tmp_path, pcc_runtime_archive, "io_bases", '''import typing
from typing import BinaryIO as ByteStream, IO

class File(IO[str]):
    def read(self, n=-1, /):
        return "read"[:n]

class Reader(ByteStream):
    def write(self, s, /):
        return len(s)

class Document(typing.TextIO):
    @property
    def encoding(self):
        return "utf-8"

print(File.__bases__ == (IO,), File.__orig_bases__[0] == IO[str], File().read(2))
print(Reader.__bases__ == (typing.BinaryIO,), Reader().write(b"abc"), issubclass(Reader, IO))
print(Document.__bases__ == (typing.TextIO,), Document().encoding, Document().read(), Document().name)
for cls in (IO, typing.BinaryIO, typing.TextIO):
    print(cls.__name__, cls.__slots__, type(cls) is type, hasattr(cls, "__abstractmethods__"))
    inst = cls()
    print(hasattr(inst, "__dict__"), inst.mode, inst.name, inst.closed)
    print(inst.read(), inst.readline(), inst.seek(0), inst.write(b"abc"), inst.__enter__())
    print(sorted(n for n, v in vars(cls).items() if getattr(v, "__isabstractmethod__", False)))
text = typing.TextIO()
print(text.buffer, text.encoding, text.errors, text.line_buffering, text.newlines)
try:
    text.read(n=1)
except TypeError as error:
    print(type(error).__name__)
''')


@pytest.mark.integration
def test_compile_time_only_provider_class_base_is_rejected(tmp_path, pcc_runtime_archive):
    source = tmp_path / "meta.py"
    source.write_text("import typing\n\n\nclass Meta(typing.get_origin):\n    pass\n\n\nprint(Meta)\n")
    with pytest.raises(Exception, match="PCC-PY-OWNED-MODULE-BASE-UNIMPLEMENTED: class 'Meta' subclasses typing.get_origin"):
        compile_python(str(source), str(tmp_path / "meta"), backend="self", ir_scaffold_mode="on",
                       runtime_archive=str(pcc_runtime_archive))


@pytest.mark.integration
def test_typing_special_forms_resolve_before_the_class_body(tmp_path, pcc_runtime_archive):
    _check_provider_program(tmp_path, pcc_runtime_archive, "special_bases", '''import typing
from typing import Annotated as Tag, Final as Base, Literal

events = []
def key():
    events.append("key")
    return 5

try:
    class Meta(typing.Literal):
        events.append("literal body")
except TypeError as exc:
    print(str(exc), events)
try:
    class Bad(Base):
        events.append("final body")
except TypeError as exc:
    print(str(exc), events)
try:
    class BadValue(Literal[key()]):
        events.append("value body")
except TypeError as exc:
    print(str(exc), events)

class Owner:
    def read(self):
        return 7
class Derived(Tag[Owner, "label"]):
    def read(self):
        return super().read() + 5
print(Derived.__bases__ == (Owner,), Derived().read(), Derived.__orig_bases__[0] == Tag[Owner, "label"])
''')


@pytest.mark.integration
def test_abcmeta_subclass_keeps_its_base_and_abstract_class_semantics(tmp_path, pcc_runtime_archive):
    source = tmp_path / "derived_meta.py"
    source.write_text('''import abc

class Meta(abc.ABCMeta):
    pass

class Abstract(metaclass=Meta):
    @abc.abstractmethod
    def method(self):
        pass

class Concrete(Abstract):
    def method(self):
        return 42

print(Meta.__bases__ == (abc.ABCMeta,), issubclass(Meta, type))
print(type(Abstract) is Meta, type(Concrete) is Meta, isinstance(Concrete, abc.ABCMeta))
print(sorted(Abstract.__abstractmethods__), sorted(Concrete.__abstractmethods__))
print(Concrete().method(), type(type("Child", (Abstract,), {})) is Meta)
try:
    Abstract()
except TypeError as error:
    print(error)
''')
    binary = tmp_path / "derived_meta"
    expected = subprocess.run([sys.executable, str(source)], text=True, capture_output=True,
                              timeout=20, check=True)
    compile_python(str(source), str(binary), backend="self", ir_scaffold_mode="on",
                   runtime_archive=str(pcc_runtime_archive))
    result = subprocess.run([str(binary)], env=dict(os.environ, PATH=""), capture_output=True,
                            text=True, timeout=20)
    assert (result.returncode, result.stdout, result.stderr) == (0, expected.stdout, "")


# protobuf's containers.py: typing aliases of collections.abc classes as
# bases.  typing.Sequence[T].__mro_entries__ gives collections.abc.Sequence,
# so the mixin methods (append, extend, index, update, get...) come from it.
ABC_ALIAS_PROGRAM = textwrap.dedent(
    """
    import collections.abc
    import typing
    from typing import MutableMapping, MutableSequence, Sequence, TypeVar

    _T = TypeVar("_T")
    _K = TypeVar("_K")
    _V = TypeVar("_V")


    class Base(Sequence[_T]):
        def __init__(self, items):
            self._values = list(items)

        def __getitem__(self, i):
            return self._values[i]

        def __len__(self):
            return len(self._values)


    collections.abc.MutableSequence.register(Base)


    class Rep(Base[_T], MutableSequence[_T]):
        def __setitem__(self, i, v):
            self._values[i] = v

        def __delitem__(self, i):
            del self._values[i]

        def insert(self, i, v):
            self._values.insert(i, v)


    class Table(typing.MutableMapping):
        def __init__(self):
            self._d = {}

        def __getitem__(self, k):
            return self._d[k]

        def __setitem__(self, k, v):
            self._d[k] = v

        def __delitem__(self, k):
            del self._d[k]

        def __iter__(self):
            return iter(self._d)

        def __len__(self):
            return len(self._d)


    r = Rep([3, 1, 2])
    r.append(5)
    r.extend([7])
    print(list(r), 2 in r, r.index(2), len(r), r.count(1))
    print(isinstance(r, collections.abc.MutableSequence), isinstance(r, collections.abc.Sequence))
    t = Table()
    t["a"] = 1
    t.update(b=2)
    print(sorted(t.items()), t.get("z", 0), "a" in t, isinstance(t, collections.abc.Mapping))
    """
).lstrip()
ABC_ALIAS_OUTPUT = "[3, 1, 2, 5, 7] True 2 5 1\nTrue True\n[('a', 1), ('b', 2)] 0 True True\n"


def test_abc_alias_program_reference_output():
    result = subprocess.run([sys.executable, "-c", ABC_ALIAS_PROGRAM], capture_output=True, text=True, timeout=60)
    assert (result.returncode, result.stdout, result.stderr) == (0, ABC_ALIAS_OUTPUT, "")


@pytest.mark.integration
def test_typing_collections_abc_alias_bases_run_natively(tmp_path, pcc_runtime_archive):
    source = tmp_path / "abc_alias.py"
    source.write_text(ABC_ALIAS_PROGRAM)
    binary = tmp_path / "abc_alias"
    compile_python(str(source), str(binary), backend="self", ir_scaffold_mode="on",
                   runtime_archive=str(pcc_runtime_archive))
    environment = dict(os.environ, PATH="", PCC_HOST_PYTHON="/usr/bin/false", PCC_HOST_PCC="/usr/bin/false")
    environment.pop("LC_ALL", None)
    result = subprocess.run([str(binary)], env=environment, capture_output=True, text=True, timeout=20)
    assert (result.returncode, result.stdout, result.stderr) == (0, ABC_ALIAS_OUTPUT, "")
