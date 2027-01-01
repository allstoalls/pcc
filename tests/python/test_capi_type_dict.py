"""PyType_GetDict, which gives what a type itself defines, and Py_SIZE of a dict, which is the number of its items.

https://docs.python.org/3.15/c-api/type.html#c.PyType_GetDict
https://docs.python.org/3.15/c-api/structures.html#c.Py_SIZE
"""
import os

import pytest

from tests.python.capi_extension_probe import NO_SHARED_LINKER, run_native, run_reference

EXTENSION = r"""
#include <Python.h>

static PyObject *nothing(PyObject *self, PyObject *args) { Py_RETURN_NONE; }
static PyMethodDef c_methods[] = {{"c_method", nothing, METH_NOARGS, NULL}, {NULL}};
static PyType_Slot c_slots[] = {{Py_tp_methods, c_methods}, {0, NULL}};
static PyType_Spec c_spec = {"typedict.C", sizeof(PyObject), 0, Py_TPFLAGS_DEFAULT | Py_TPFLAGS_BASETYPE, c_slots};

static PyObject *find(PyObject *self, PyObject *args) {
    PyObject *type, *key;
    if (!PyArg_ParseTuple(args, "O!O", &PyType_Type, &type, &key)) return NULL;
    PyObject *dict = PyType_GetDict((PyTypeObject *)type);
    if (!dict) return NULL;
    if (!PyDict_Check(dict)) { Py_DECREF(dict); return PyErr_Format(PyExc_TypeError, "no dict"); }
    int found = PyDict_Contains(dict, key);
    PyObject *value = PyDict_GetItemWithError(dict, key);
    PyObject *result = found < 0 ? NULL : Py_BuildValue("iO", found, value && PyLong_Check(value) ? value : Py_None);
    Py_DECREF(dict);
    return result;
}
static PyObject *size(PyObject *self, PyObject *value) { return PyLong_FromSsize_t(Py_SIZE(value)); }
static PyMethodDef methods[] = {{"find", find, METH_VARARGS, NULL}, {"size", size, METH_O, NULL}, {NULL}};
static struct PyModuleDef definition = {PyModuleDef_HEAD_INIT, "typedict", NULL, -1, methods};
PyMODINIT_FUNC PyInit_typedict(void) {
    PyObject *module = PyModule_Create(&definition);
    PyObject *type = module ? PyType_FromSpec(&c_spec) : NULL;
    if (!type || PyModule_AddObject(module, "C", type) < 0) return NULL;
    return module;
}
"""
PROGRAM = """
import dataclasses
import typedict


class Plain:
    count = 3

    def method(self):
        return 1


class Child(Plain):
    __slots__ = ("x",)
    other = 4


class OverC(typedict.C):
    own = 5


@dataclasses.dataclass
class Data:
    a: int = 7


@dataclasses.dataclass
class Slotted:
    __slots__ = ("a",)
    a: int


names = ("count", "method", "other", "own", "a", "c_method", "__slots__", "__dataclass_fields__", "__module__", "bit_count")
for kind in (Plain, Child, typedict.C, OverC, Data, Slotted, int, ValueError):
    print(kind.__name__, [typedict.find(kind, name) for name in names])
Plain.count = 9
Plain.later = 10
del Plain.method
print([typedict.find(Plain, name) for name in ("count", "later", "method")])


class Table(dict):
    pass


table = {"a": 1, "b": 2, "c": 3}
del table["b"]
print([typedict.size(value) for value in ({}, table, Table(a=1), dict.fromkeys(range(100)))])
print(typedict.size(frozendict(a=1, b=2)), typedict.size(frozendict()))
"""
EXPECTED = """Plain [(1, 3), (1, None), (0, None), (0, None), (0, None), (0, None), (0, None), (0, None), (1, None), (0, None)]
Child [(0, None), (0, None), (1, 4), (0, None), (0, None), (0, None), (1, None), (0, None), (1, None), (0, None)]
C [(0, None), (0, None), (0, None), (0, None), (0, None), (1, None), (0, None), (0, None), (1, None), (0, None)]
OverC [(0, None), (0, None), (0, None), (1, 5), (0, None), (0, None), (0, None), (0, None), (1, None), (0, None)]
Data [(0, None), (0, None), (0, None), (0, None), (1, 7), (0, None), (0, None), (1, None), (1, None), (0, None)]
Slotted [(0, None), (0, None), (0, None), (0, None), (1, None), (0, None), (1, None), (1, None), (1, None), (0, None)]
int [(0, None), (0, None), (0, None), (0, None), (0, None), (0, None), (0, None), (0, None), (0, None), (1, None)]
ValueError [(0, None), (0, None), (0, None), (0, None), (0, None), (0, None), (0, None), (0, None), (0, None), (0, None)]
[(1, 9), (1, 10), (0, None)]
[0, 2, 1, 100]
2 0
"""


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=None if os.name == "posix" else "requires a POSIX reference compiler")
def test_cpython_type_dict(tmp_path):
    run_reference(tmp_path, "typedict", EXTENSION, PROGRAM, EXPECTED)


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=NO_SHARED_LINKER)
def test_native_type_dict(tmp_path, pcc_runtime_archive, monkeypatch):
    run_native(tmp_path, "typedict", EXTENSION, PROGRAM, EXPECTED, {"_PyType_GetDict"}, pcc_runtime_archive, monkeypatch)
