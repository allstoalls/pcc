"""``__class_getitem__`` and ``__sizeof__`` of the builtin types as attributes.

Data model 3.3.5: a generic class has the classmethod ``__class_getitem__``;
a class derived from it inherits it and may call it through ``super()``.
"""
import pytest

from tests.python.program_comparison import assert_same_as_cpython

pytestmark = pytest.mark.integration

PROGRAM = '''
import types


def same(value):
    return value


GENERIC = [list, dict, tuple, set, frozenset, slice, enumerate, memoryview, staticmethod, classmethod,
           BaseExceptionGroup, types.GeneratorType, types.CoroutineType]
for entry in GENERIC:
    hook = getattr(same(entry), "__class_getitem__")
    print(entry.__name__, callable(hook), "__class_getitem__" in dir(entry), hook(int), hook((int, str)))
for entry in (str, int, float, bool, type, object, OSError, property, range):
    print(entry.__name__, hasattr(same(entry), "__class_getitem__"))
print(list.__class_getitem__(int) == list[int], dict.__class_getitem__((str, int)) == dict[str, int])
for entry in (list, dict, set, frozenset):
    print("__class_getitem__" in vars(same(entry)))
for call in (lambda: list.__class_getitem__(), lambda: dict.__class_getitem__(int, str)):
    try:
        call()
    except TypeError as error:
        print(error)


class Names(list):
    pass


class Table(dict):
    def __class_getitem__(cls, key):
        return ["table", super().__class_getitem__(key)]


class Row(tuple):
    pass


class Members(set):
    pass


print(Names[int], Names.__class_getitem__(int), getattr(Names(), "__class_getitem__")(str))
print(Table[int], Row[int], Row.__class_getitem__(str), Members[int], Members.__class_getitem__(int))

for value in ("text", 12, 1.5, [1, 2], {1: 2}, (1,), {1}, frozenset((1,)), b"x", bytearray(b"y"), Names((1, 2))):
    size = value.__sizeof__()
    print(type(value).__name__, type(size) is int and size > 0, type(value).__sizeof__(value) == size)

# What a library does that wraps every special method of some types.
missing = [(entry.__name__, name) for entry in (str, int, list, dict, tuple) for name in dir(entry)
           if name.startswith("__") and not callable(getattr(entry, name)) and name not in ("__doc__", "__hash__")]
print(missing)
'''

# The special methods of a display, which the compiler knows the type of.
CALLS = '''
def show(call):
    try:
        print(call())
    except Exception as error:
        print(type(error).__name__, error)


show(lambda: [].__class_getitem__(int))
show(lambda: {}.__class_getitem__((str, int)))
show(lambda: ().__class_getitem__(int))
show(lambda: [1, 2].__sizeof__() > 0)
show(lambda: {1: 2}.__sizeof__() > 0)
show(lambda: (1, 2).__sizeof__() > 0)
show(lambda: (1, 2).__getnewargs__())
show(lambda: [3, 1].__len__())
show(lambda: [3, 1].__getitem__(0))
show(lambda: [3, 1].__getitem__(slice(0, 1)))
show(lambda: [3, 1].__contains__(3))
show(lambda: [3, 1].__eq__([3, 1]))
show(lambda: [3, 1].__ne__([3, 1]))
show(lambda: [3, 1].__lt__([3, 2]))
show(lambda: [3, 1].__eq__(4))
show(lambda: [3, 1].__add__([4]))
show(lambda: [3, 1].__mul__(2))
show(lambda: [3, 1].__rmul__(2))
show(lambda: [3, 1].__repr__())
show(lambda: [3, 1].__str__())
show(lambda: list([3, 1].__iter__()))
show(lambda: list([3, 1].__reversed__()))
show(lambda: {"a": 1}.__getitem__("a"))
show(lambda: {"a": 1}.__getitem__("b"))
show(lambda: {"a": 1}.__contains__("a"))
show(lambda: {"a": 1}.__or__({"b": 2}))
show(lambda: {"a": 1}.__eq__({"a": 1}))
show(lambda: {"a": 1}.__repr__())
show(lambda: list({"a": 1}.__iter__()))
show(lambda: (1, 2).__hash__() == hash((1, 2)))
show(lambda: (1, 2).__add__((3,)))
show(lambda: (1, 2).__add__(3))
show(lambda: (1, 2).__len__())
show(lambda: (1, 2).__getitem__(5))
show(lambda: (1, 2).__format__(""))
show(lambda: [1].__format__("x"))
show(lambda: [1].__unknown__())
show(lambda: {}.__unknown__(1))
show(lambda: [1].__hash__())
show(lambda: sorted([].__dir__())[:3])
show(lambda: [1, 2].__reduce_ex__(2)[0].__name__)
show(lambda: [1].__init_subclass__())
show(lambda: [1].__subclasshook__(int))


def change():
    values = [1, 2, 3]
    values.__setitem__(0, 9)
    values.__delitem__(1)
    values.__iadd__([7])
    table = {"a": 1}
    table.__setitem__("b", 2)
    table.__delitem__("a")
    table.__ior__({"c": 3})
    values.__init__([5, 6])
    return values, table


show(change)
'''


@pytest.mark.parametrize("program", (PROGRAM, CALLS), ids=("attributes", "calls"))
def test_builtin_types_have_their_generic_members(tmp_path, python_program_compiler, pcc_runtime_archive, program):
    assert_same_as_cpython(tmp_path, {"main.py": program}, python_program_compiler, pcc_runtime_archive)
