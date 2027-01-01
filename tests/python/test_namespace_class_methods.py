"""Classes that the program makes at run time: implicit class and static
methods, annotations that a metaclass reads, replaced builtins.

``__init_subclass__`` and ``__class_getitem__`` are class methods, ``__new__`` a
static one, also in a class whose bases are assigned later.
https://docs.python.org/3/reference/datamodel.html#object.__init_subclass__
"""
import pytest

from tests.python.program_comparison import assert_same_as_cpython


PROGRAM = '''
import inspect


class First:
    pass


class Second:
    def hello(self):
        return "second"


class Base(First):
    def __init_subclass__(cls, x: int = 4) -> None:
        cls.x = x

    def __class_getitem__(cls, item: int) -> str:
        return cls.__name__ + str(item)

    def __new__(cls, *args) -> "Base":
        return object.__new__(cls)


def rebase(cls, bases):
    cls.__bases__ = bases


for name in ("__init_subclass__", "__class_getitem__", "__new__"):
    print(type(Base.__dict__[name]).__name__, type(getattr(Base, name)).__name__, getattr(Base, name).__annotations__)
print(Base.__init_subclass__.__func__.__name__, inspect.signature(Base.__init_subclass__), inspect.signature(Base.__class_getitem__))


class Low(Base, x=3):
    pass


rebase(Base, (Second,))
print(Low.x, Low[4], Low(1, 2).hello())


def inner(count):
    class Local:
        def __init_subclass__(cls) -> None:
            cls.count = count

    class Below(Local):
        pass

    print(Local.__init_subclass__.__func__.__annotations__, Below.count)


inner(1)
inner(2)
'''


def test_the_methods_are_wrapped(tmp_path, pcc_runtime_archive, python_program_compiler):
    assert_same_as_cpython(tmp_path, {"main.py": PROGRAM}, python_program_compiler, pcc_runtime_archive)


# A metaclass can ask for the annotations before type.__new__ makes the class.
# https://docs.python.org/3/library/annotationlib.html#annotationlib.get_annotate_from_class_namespace
ANNOTATIONS = '''
from annotationlib import Format, call_annotate_function, get_annotate_from_class_namespace
from typing import ClassVar, Dict


class Meta(type):
    def __new__(mcs, name, bases, namespace):
        annotate = get_annotate_from_class_namespace(namespace)
        found = None
        if annotate:
            found = call_annotate_function(annotate, format=Format.FORWARDREF)
        print(name, found)
        namespace.pop("dropped", None)
        return super().__new__(mcs, name, bases, namespace)


FLAG = len("x") == 2


class Plain(metaclass=Meta):
    other: ClassVar[Dict[str, int]] = {}

    def __init__(self):
        super().__init__()


class Conditional(metaclass=Meta):
    if FLAG:
        fields: int
    else:
        names: str
    other: int

    def who(self):
        return __class__


class Names(metaclass=Meta):
    Inner = int
    dropped = str
    first: Inner
    for kind in (int, str):
        last: kind


def make(kind):
    class Local(metaclass=Meta):
        Own = kind
        if kind is int:
            number: Own
        value: kind

        def who(self):
            return __class__
    return Local


print(Plain.__annotations__, Conditional.__annotations__, Conditional().who(), Names.__annotations__)
for kind in (int, str):
    made = make(kind)
    print(made.__annotations__, made().who() is made)
'''

# A class body looks a name up in its namespace, then in the module, then in
# builtins. Here each read of BaseException asks the builtins module.
REPLACED = '''
import builtins


def replace(value):
    builtins.BaseException = value


class First(Exception):
    pass


class Second(First, OSError):
    """Two bases."""


class Third(Second):
    note = BaseException.add_note
    kind = BaseException

    def who(self):
        return BaseException


class Meta(type):
    @classmethod
    def __prepare__(cls, name, bases):
        return {"BaseException": 3} if name == "Named" else {}


class Plain(metaclass=Meta):
    kind = BaseException


class Named(metaclass=Meta):
    kind = BaseException
    try:
        other = nothing
    except NameError as error:
        text = str(error)


print(Third.kind, Third.note is BaseException.add_note, Third().who(), Plain.kind, Named.kind, Named.text)
kept = BaseException
replace(5)


class Later(metaclass=Meta):
    kind = BaseException


print(Later.kind)
replace(kept)
'''


@pytest.mark.parametrize("text", (ANNOTATIONS, REPLACED), ids=("annotations", "replaced"))
def test_class_bodies_read_their_names(tmp_path, pcc_runtime_archive, python_program_compiler, text):
    assert_same_as_cpython(tmp_path, {"main.py": text}, python_program_compiler, pcc_runtime_archive)
