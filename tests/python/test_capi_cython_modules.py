"""Cython's module construction and lookup using the interpreter module table.

https://docs.python.org/3.15/c-api/import.html
https://docs.python.org/3.15/c-api/module.html
"""
import os

import pytest

from tests.python.capi_extension_probe import NO_SHARED_LINKER, run_native, run_reference


EXTENSION = r"""
#define Py_LIMITED_API 0x030e0000
#include <Python.h>
#include <string.h>

static PyObject *make(PyObject *self, PyObject *name) {
    PyObject *obj = PyModule_NewObject(name);
    if (!obj) return NULL;
    const char *actual = PyModule_GetName(obj);
    const char *expected = PyUnicode_AsUTF8AndSize(name, NULL);
    if (!actual || !expected || strcmp(actual, expected) != 0) {
        Py_DECREF(obj);
        return PyErr_Format(PyExc_RuntimeError, "wrong module name");
    }
    return obj;
}
static PyObject *lookup(PyObject *self, PyObject *name) {
    PyObject *obj = PyImport_GetModule(name);
    if (!obj && !PyErr_Occurred()) Py_RETURN_NONE;
    return obj;
}
static PyObject *add(PyObject *self, PyObject *args) {
    PyObject *obj = PyImport_AddModuleRef("cy_helper");
    if (!obj) return NULL;
    if (PyImport_AddModule("cy_helper") != obj ||
        PyDict_GetItemString(PyImport_GetModuleDict(), "cy_helper") != obj) {
        Py_DECREF(obj);
        return PyErr_Format(PyExc_RuntimeError, "wrong module identity");
    }
    return obj;
}
static PyObject *load(PyObject *self, PyObject *args) {
    PyObject *name, *fromlist;
    if (!PyArg_ParseTuple(args, "OO", &name, &fromlist)) return NULL;
    return PyImport_ImportModuleLevelObject(name, NULL, NULL, fromlist, 0);
}
static PyObject *drop(PyObject *self, PyObject *args) {
    PyObject *obj, *name;
    if (!PyArg_ParseTuple(args, "OO", &obj, &name)) return NULL;
    if (PyObject_DelAttr(obj, name) < 0) return NULL;
    Py_RETURN_NONE;
}
static PyObject *drop_temp(PyObject *self, PyObject *obj) {
    if (PyObject_DelAttrString(obj, "temp") < 0) return NULL;
    Py_RETURN_NONE;
}
static PyObject *is_range(PyObject *self, PyObject *obj) {
    return PyLong_FromLong(PyRange_Check(obj));
}
static PyMethodDef methods[] = {
    {"drop", drop, METH_VARARGS, NULL}, {"drop_temp", drop_temp, METH_O, NULL},
    {"is_range", is_range, METH_O, NULL},
    {"make", make, METH_O, NULL}, {"lookup", lookup, METH_O, NULL},
    {"add", add, METH_NOARGS, NULL}, {"load", load, METH_VARARGS, NULL},
    {NULL, NULL, 0, NULL}};
static PyModuleDef module = {PyModuleDef_HEAD_INIT, "cymods", NULL, -1, methods};
PyMODINIT_FUNC PyInit_cymods(void) { return PyModule_Create(&module); }
"""
PROGRAM = """
import cymods
import sys
import gc

free = cymods.make("free_水")
print(free.__name__, free.__doc__, free.__package__, free.__loader__, free.__spec__)
print(cymods.lookup("free_水") is None)
a = cymods.add()
gc.collect()
print(a.__name__, a is cymods.add(), a is sys.modules["cy_helper"])
b = cymods.make("cy_helper.sub")
sys.modules["cy_helper.sub"] = b
print(cymods.lookup("cy_helper.sub") is b)
print(cymods.load("cy_helper.sub", ()) is a, cymods.load("cy_helper.sub", ("x",)) is b)
sys.modules["cy_helper"] = 23
print(cymods.lookup("cy_helper"))
c = cymods.add()
print(c is a, c.__name__, c is sys.modules["cy_helper"])
del sys.modules["cy_helper"]
print(cymods.lookup("cy_helper") is None)
c.saved = "hello"
c.temp = 4
cymods.drop(c, "saved")
cymods.drop_temp(c)
print(hasattr(c, "saved"), hasattr(c, "temp"))
try:
    cymods.drop(c, "saved")
except AttributeError:
    print("missing")
for value in (range(3), range(3, -4, -1), iter(range(3)), [1], (1,), None):
    print(cymods.is_range(value))
"""
EXPECTED = """free_水 None None None None
True
cy_helper True True
True
True True
23
False cy_helper True
True
False False
missing
1
1
0
0
0
0
"""


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=None if os.name == "posix" else "requires a POSIX reference compiler")
def test_cpython_module_helpers(tmp_path):
    run_reference(tmp_path, "cymods", EXTENSION, PROGRAM, EXPECTED)


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=NO_SHARED_LINKER)
def test_native_module_helpers(tmp_path, pcc_runtime_archive, monkeypatch):
    run_native(tmp_path, "cymods", EXTENSION, PROGRAM, EXPECTED,
               {"_PyModule_NewObject", "_PyModule_GetName", "_PyImport_GetModule",
                "_PyImport_AddModule", "_PyImport_AddModuleRef", "_PyImport_GetModuleDict",
                "_PyImport_ImportModuleLevelObject", "_PyObject_DelAttr", "_PyObject_DelAttrString",
                "_PyRange_Check"}, pcc_runtime_archive, monkeypatch)
