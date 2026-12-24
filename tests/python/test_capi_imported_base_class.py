"""Python classes over an extension type that reaches them under several names, against CPython."""
import os

import pytest

from tests.python.capi_extension_probe import NO_SHARED_LINKER, run_native, run_reference


EXTENSION = r"""#include <Python.h>

typedef struct { PyObject_HEAD long value; } BoxObject;

static int box_init(PyObject *self, PyObject *args, PyObject *kwargs) {
    long value = 0;
    if (!PyArg_ParseTuple(args, "|l", &value)) return -1;
    ((BoxObject *)self)->value = value;
    return 0;
}

static PyObject *box_get(PyObject *self, PyObject *ignored) {
    return PyLong_FromLong(((BoxObject *)self)->value);
}

static PyMethodDef box_methods[] = {
    {"get", box_get, METH_NOARGS, "the value"},
    {NULL, NULL, 0, NULL},
};

static PyTypeObject Box_Type = {
    PyVarObject_HEAD_INIT(NULL, 0)
    .tp_name = "basetype.Box",
    .tp_basicsize = sizeof(BoxObject),
    .tp_flags = Py_TPFLAGS_DEFAULT | Py_TPFLAGS_BASETYPE,
    .tp_init = box_init,
    .tp_new = PyType_GenericNew,
    .tp_methods = box_methods,
};

static PyObject *is_box_type(PyObject *self, PyObject *arg) {
    return PyBool_FromLong(PyType_Check(arg) && PyType_IsSubtype((PyTypeObject *)arg, &Box_Type));
}

static PyMethodDef module_methods[] = {
    {"is_box_type", is_box_type, METH_O, "whether the type derives from Box"},
    {NULL, NULL, 0, NULL},
};

static struct PyModuleDef module = {
    PyModuleDef_HEAD_INIT, "basetype", NULL, -1, module_methods, NULL, NULL, NULL, NULL,
};

PyMODINIT_FUNC PyInit_basetype(void) {
    PyObject *made;
    if (PyType_Ready(&Box_Type) < 0) return NULL;
    made = PyModule_Create(&module);
    if (made == NULL) return NULL;
    Py_INCREF(&Box_Type);
    if (PyModule_AddObject(made, "Box", (PyObject *)&Box_Type) < 0) return NULL;
    return made;
}
"""

FILES = {
    "basepkg/__init__.py": """from .core import Box, is_box_type
from . import core
""",
    "basepkg/core.py": """from basetype import *
""",
    "basepkg/named.py": """from basepkg import Box


class Named(Box):
    kind = "named"

    def __init__(self, value):
        super().__init__(value)
        self.extra = value * 2

    def total(self):
        return self.get() + self.extra
""",
    "basepkg/starred.py": """from .core import *


class Starred(Box):
    def twice(self):
        return self.get() * 2
""",
}

PROGRAM = """import types
from types import ModuleType

import basepkg
from basepkg import Box as Renamed
from basepkg import is_box_type
from basepkg.named import Named
from basepkg.starred import Starred


class Attribute(basepkg.Box):
    pass


class Alias(Renamed):
    def __init__(self):
        super().__init__(7)


class Deep(Named):
    def __init__(self, value):
        super().__init__(value + 1)
        self.more = [value]


class Star(Starred):
    pass


class Lazy(ModuleType):
    def label(self):
        return "lazy " + self.__name__


class Lazier(Lazy):
    pass


for cls in (Attribute, Alias, Named, Deep, Starred, Star):
    print(cls.__name__, [base.__name__ for base in cls.__mro__], is_box_type(cls), issubclass(cls, Renamed))
print(Attribute(3).get(), Alias().get(), Named(4).total(), Named(4).kind)
deep = Deep(5)
print(deep.get(), deep.extra, deep.more, deep.total(), sorted(vars(deep)))
print(Starred(6).twice(), Star(8).twice(), isinstance(Star(1), Renamed))
print(Lazier("m").label(), [base.__name__ for base in Lazier.__mro__], isinstance(Lazier("n"), types.ModuleType))
"""

OUTPUT = """Attribute ['Attribute', 'Box', 'object'] True True
Alias ['Alias', 'Box', 'object'] True True
Named ['Named', 'Box', 'object'] True True
Deep ['Deep', 'Named', 'Box', 'object'] True True
Starred ['Starred', 'Box', 'object'] True True
Star ['Star', 'Starred', 'Box', 'object'] True True
3 7 12 named
6 12 [5] 18 ['extra', 'more']
12 16 True
lazy m ['Lazier', 'Lazy', 'module', 'object'] True
"""

MEMBERS = '''import basetype


class C(basetype.Box):
    """C doc"""
    count = 1

    def bare(self, extra=5):
        """bare doc"""
        return extra

    @staticmethod
    def fixed(value):
        """fixed doc"""
        return value

    @classmethod
    def made(cls, value):
        """made doc"""
        cls.count = value
        return cls(value)

    @property
    def shown(self):
        """shown doc"""
        return self.get()


class D(C):
    def bare(self, extra=6):
        return super().bare(extra)


def bare():
    pass


bare.__doc__ = C.bare.__doc__
print(bare.__doc__, C.fixed.__doc__, C.made.__doc__, C.shown.__doc__, D.bare.__doc__, D.fixed.__doc__, C.__doc__, D.__doc__)
print(C.bare.__name__, C.bare.__defaults__, C.fixed.__name__, C.fixed(4), D.fixed(5), C.bare(C(1)), D.bare(D(1)))
print(C.count, D.count, C.made(3).shown, C.count, D.count)
C.count = 7
D.other = "other"
C.bare.tag = "tag"
print(C.count, D.count, D.other, C.bare.tag, D(2).count, C(2).bare(9), D(2).bare())


def store(value):
    C.count = value
    D.count = value + 1
    C.extra = C.fixed
    return C.count, D.count, C.extra(value), D.made(8).get()


print(store(20), D.count, C.count, vars(C)["count"])
try:
    print(C.missing)
except AttributeError as error:
    print(error)
del C.extra
print(hasattr(C, "extra"), hasattr(D, "bare"))
'''

MEMBERS_OUTPUT = """bare doc fixed doc made doc shown doc None fixed doc C doc None
bare (5,) fixed 4 5 5 6
1 1 3 3 3
7 7 other tag 7 9 6
(20, 21, 20, 8) 8 20 20
type object 'C' has no attribute 'missing'
False True
"""

HOOKS = '''import basetype


class Field:
    def __init__(self, scale):
        self.scale = scale

    def __set_name__(self, owner, name):
        print("set", owner.__name__, name, issubclass(owner, basetype.Box))
        self.name = name

    def __get__(self, instance, owner):
        return self.name if instance is None else instance.get() * self.scale


class Recorded(basetype.Box):
    made = []
    triple = Field(3)

    def __init_subclass__(cls, label="plain", **others):
        super().__init_subclass__(**others)
        cls.label = label
        Recorded.made.append(cls.__name__)

    def owner(self):
        return __class__.__name__


class First(Recorded, label="first"):
    double = Field(2)

    def owner(self):
        return super().owner() + "/" + __class__.__name__


class Second(First):
    pass


class Plain:
    def plain(self):
        return "plain " + str(self.get())


class Mixed(Plain, basetype.Box):
    def plain(self):
        return super().plain() + "!"


print(Recorded.made, First.label, Second.label, First(5).triple, First(5).double, First.double)
print(Recorded(1).owner(), First(1).owner(), Second(1).owner(), "__classcell__" in vars(First))
print(Mixed(4).plain(), [base.__name__ for base in Mixed.__mro__])
Called = type("Called", (basetype.Box,), {"half": Field(0.5), "twice": lambda self: self.get() * 2})
print(Called.__name__, Called(8).twice(), Called(8).half, type(Called) is type, Called.__bases__ == (basetype.Box,))
Kept = type("Kept", (Recorded,), {}, label="kept")
print(Kept.label, Recorded.made)
for bases, keywords in (((basetype.Box,), {"label": 1}), ((basetype.Box, 3), {})):
    try:
        type("Refused", bases, {}, **keywords)
    except TypeError as error:
        print("TypeError", "keyword" in str(error))
'''

HOOKS_OUTPUT = """set Recorded triple True
set First double True
['First', 'Second'] first plain 15 10 double
Recorded Recorded/First Recorded/First False
plain 4! ['Mixed', 'Plain', 'Box', 'object']
set Called half True
Called 16 4.0 True True
kept ['First', 'Second', 'Kept']
TypeError True
TypeError False
"""


def write_package(tmp_path):
    (tmp_path / "basepkg").mkdir()
    for name, text in FILES.items():
        (tmp_path / name).write_text(text)


PROGRAMS = pytest.mark.parametrize(
    "program, output", [(PROGRAM, OUTPUT), (MEMBERS, MEMBERS_OUTPUT), (HOOKS, HOOKS_OUTPUT)], ids=["bases", "members", "hooks"])


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=None if os.name == "posix" else "requires a C compiler driver")
@PROGRAMS
def test_cpython_reference(tmp_path, program, output):
    write_package(tmp_path)
    run_reference(tmp_path, "basetype", EXTENSION, program, output)


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=NO_SHARED_LINKER)
@PROGRAMS
def test_owned_extension(tmp_path, program, output, pcc_runtime_archive, monkeypatch):
    write_package(tmp_path)
    run_native(tmp_path, "basetype", EXTENSION, program, output, {"_PyType_IsSubtype"},
               pcc_runtime_archive, monkeypatch)
