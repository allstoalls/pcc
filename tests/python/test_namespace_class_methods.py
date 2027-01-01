"""Implicit class and static methods of a class that the program makes at run time.

``__init_subclass__`` and ``__class_getitem__`` are class methods, ``__new__`` a
static one, also in a class whose bases are assigned later.
https://docs.python.org/3/reference/datamodel.html#object.__init_subclass__
"""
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
