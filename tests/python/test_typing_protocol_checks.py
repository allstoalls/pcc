"""isinstance() and issubclass() with a protocol compare members (PEP 544)."""
import os
import subprocess
import sys


from pcc.frontends.python.pipeline import compile_python

PROGRAM = '''
import typing
from abc import abstractmethod
from collections.abc import Sized
from typing import Generic, Protocol, TypeVar, get_protocol_members, is_protocol, runtime_checkable

T = TypeVar("T")


def refused(call):
    try:
        call()
    except TypeError as error:
        print("TypeError:", error)
    else:
        print("accepted")


@runtime_checkable
class Closable(Protocol):
    def close(self): ...


class File:
    def close(self):
        return 1


class Other:
    pass


class NoneClose:
    close = None


class Late:
    def __init__(self):
        self.close = lambda: 2


print(isinstance(File(), Closable), isinstance(Other(), Closable), isinstance(NoneClose(), Closable))
print(isinstance(Late(), Closable), issubclass(Late, Closable))
print(issubclass(File, Closable), issubclass(Other, Closable), issubclass(NoneClose, Closable))
print(type(Closable), type(Closable) is type(Protocol), type(File))


class Plain(Protocol):
    def m(self) -> int: ...


refused(lambda: isinstance(3, Plain))
refused(lambda: issubclass(int, Plain))
refused(lambda: Plain())


class Concrete(Plain):
    def m(self):
        return 4


class WithInit(Plain):
    def __init__(self, x):
        self.x = x

    def m(self):
        return self.x


class BelowInit(WithInit):
    pass


print(Concrete().m(), Concrete().m(), WithInit(5).m(), BelowInit(6).m())
print(Concrete._is_protocol, Plain._is_protocol, isinstance(Concrete(), Concrete))
refused(lambda: Concrete(1))


@runtime_checkable
class HasX(Protocol):
    x: int

    def go(self): ...


class A:
    def __init__(self):
        self.x = 1

    def go(self):
        pass


class B:
    def go(self):
        pass


print(isinstance(A(), HasX), isinstance(B(), HasX))
refused(lambda: issubclass(A, HasX))
refused(lambda: issubclass(3, HasX))
print(sorted(HasX.__protocol_attrs__), sorted(HasX.__non_callable_proto_members__))


class Wider(HasX, Protocol):
    y: str


class Impl(HasX):
    pass


print(is_protocol(HasX), is_protocol(int), is_protocol(Impl), is_protocol(Wider), is_protocol(Protocol))
print(sorted(get_protocol_members(HasX)), sorted(get_protocol_members(Wider)))
refused(lambda: get_protocol_members(Impl))


def decorate_plain():
    @runtime_checkable
    class C:
        pass


def derive_from_int():
    class C(int, Protocol):
        pass


refused(decorate_plain)
refused(derive_from_int)


@typing.runtime_checkable
class Box(Protocol[T]):
    def get(self) -> T: ...


class One:
    def get(self):
        return 1


def use(box: Box[int]) -> int:
    return box.get()


print(isinstance(One(), Box), isinstance(3, Box), Box[int], Box.__parameters__, use(One()))


class Must(Protocol):
    @abstractmethod
    def a(self): ...

    def b(self):
        return "b"


class Lacks(Must):
    pass


class Has(Must):
    def a(self):
        return super().b()


refused(lambda: Lacks())
print(Has().a())


# A check with an ABC above a protocol does not need @runtime_checkable.
class SizedToo(Sized, Protocol):
    def extra(self): ...


print(isinstance([], Sized), isinstance(3, Sized))


@runtime_checkable
class Appends(Protocol):
    def append(self, item): ...

    def __len__(self): ...


@runtime_checkable
class Reads(Protocol):
    def read(self, size=-1): ...


with open("/dev/null") as stream:
    print(isinstance([], Appends), isinstance((), Appends), isinstance(stream, Reads), isinstance([], Reads))
print(isinstance(3, typing.SupportsInt), isinstance("3", typing.SupportsInt), isinstance(3, typing.SupportsIndex))


# The predefined protocols are abstract bases as well as structural checks.
from typing import SupportsFloat as RealBase


class AbstractInteger(typing.SupportsInt):
    pass


class Integer(AbstractInteger):
    def __int__(self):
        return 7


class Real(RealBase):
    def __float__(self):
        return 2.5


class Magnitude(typing.SupportsAbs[int]):
    def __abs__(self):
        return 9


for base in (typing.SupportsAbs, typing.SupportsBytes, typing.SupportsComplex, typing.SupportsFloat,
             typing.SupportsIndex, typing.SupportsInt, typing.SupportsRound):
    print(base.__name__, base.__slots__, sorted(base.__abstractmethods__), sorted(get_protocol_members(base)))
refused(lambda: AbstractInteger())
print(int(Integer()), float(Real()), abs(Magnitude()))
print(AbstractInteger.__bases__[0] is typing.SupportsInt, Real.__bases__[0] is RealBase)
print(Magnitude.__bases__[0] is typing.SupportsAbs, Magnitude.__orig_bases__[0] == typing.SupportsAbs[int])
print(isinstance(Integer(), typing.SupportsInt), issubclass(Real, RealBase), is_protocol(AbstractInteger))


# A class whose metaclass defines a name that object has as well.
class Meta(type):
    def __init__(cls, name, bases, namespace):
        super().__init__(name, bases, namespace)

    def __repr__(cls):
        return "made " + cls.__name__

    def only_here(cls):
        return cls.__name__


class Made(metaclass=Meta):
    pass


print(Made, Made.__init__ is object.__init__, Made.__repr__ is object.__repr__, Made.only_here())
print("append" in list.__dict__, "keys" in dict.__dict__, "add" in vars(set), "__init__" in object.__dict__)
'''

LIBRARY = '''
from typing import Protocol, runtime_checkable


@runtime_checkable
class Named(Protocol):
    name: str

    def rename(self, name: str) -> None: ...


class Base(Protocol):
    def size(self) -> int:
        return 1
'''

USER = '''
import protocol_library
from protocol_library import Base, Named


class Item:
    def __init__(self, name):
        self.name = name

    def rename(self, name):
        self.name = name


class Sized(Base):
    pass


print(isinstance(Item("a"), Named), isinstance(3, Named), sorted(Named.__protocol_attrs__))
print(Sized().size(), isinstance(Sized(), protocol_library.Base) if False else "")
try:
    Base()
except TypeError as error:
    print(error)
'''


def _reference(path, cwd):
    result = subprocess.run([sys.executable, str(path)], cwd=cwd, capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stderr
    return result.stdout


def test_protocol_checks_match_cpython(tmp_path):
    source = tmp_path / "program.py"
    source.write_text(PROGRAM)
    executable = tmp_path / "program"
    compile_python(str(source), str(executable))
    result = subprocess.run([str(executable)], cwd=tmp_path, capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stderr
    assert result.stdout == _reference(source, tmp_path)


def test_a_protocol_of_another_module_keeps_its_members(tmp_path):
    (tmp_path / "protocol_library.py").write_text(LIBRARY)
    source = tmp_path / "program.py"
    source.write_text(USER)
    executable = tmp_path / "program"
    compile_python(str(source), str(executable))
    result = subprocess.run([str(executable)], cwd=tmp_path, capture_output=True, text=True, timeout=30,
                            env=dict(os.environ))
    assert result.returncode == 0, result.stderr
    assert result.stdout == _reference(source, tmp_path)
