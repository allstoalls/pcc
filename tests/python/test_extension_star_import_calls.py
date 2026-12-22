"""Names that a star import takes from an extension module are read as new references.

A call of such a name may be the callable of another call, and the name may be
an argument, without a borrowed or lost reference.
"""
import os

import pytest

from tests.python.capi_extension_probe import NO_SHARED_LINKER, run_native, run_reference


EXTENSION = r"""
#include <Python.h>

static PyObject *same(PyObject *self, PyObject *value) {
    Py_INCREF(value);
    return value;
}

static PyObject *total(PyObject *self, PyObject *args) {
    long sum = 0;
    for (Py_ssize_t i = 0; i < PyTuple_Size(args); i++) {
        long item = PyLong_AsLong(PyTuple_GetItem(args, i));
        if (item == -1 && PyErr_Occurred()) return NULL;
        sum += item;
    }
    return PyLong_FromLong(sum);
}

static PyObject *references(PyObject *self, PyObject *value) {
    return PyLong_FromSsize_t(Py_REFCNT(value));
}

static PyMethodDef methods[] = {
    {"same", same, METH_O, ""},
    {"total", total, METH_VARARGS, ""},
    {"references", references, METH_O, ""},
    {NULL, NULL, 0, NULL},
};
static struct PyModuleDef module = {PyModuleDef_HEAD_INIT, "starprobe", "", -1, methods};
PyMODINIT_FUNC PyInit_starprobe(void) {
    PyObject *result = PyModule_Create(&module);
    PyObject *value = PyList_New(0);
    if (!result || !value || PyModule_AddObject(result, "shared", value) < 0) return NULL;
    return result;
}
"""

PROGRAM = """
from starprobe import *


def add(a, b):
    return a + b


def run():
    print(same(total)(1, 2, 3), same(same)(same)("x"))
    print(same(add)(4, 5), total(*[1, 2], 3))
    before = references(shared)
    for _ in range(50):
        same(shared)
        same(same)(shared)
        [shared, shared]
    print(references(shared) - before)
    try:
        same(total)("x")
    except TypeError:
        print("TypeError")
    try:
        missing(1)
    except NameError as error:
        print(error)


run()
"""

OUTPUT = "6 x\n9 6\n0\nTypeError\nname 'missing' is not defined\n"


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=None if os.name == "posix" else "requires a C compiler driver")
def test_cpython_reference(tmp_path):
    run_reference(tmp_path, "starprobe", EXTENSION, PROGRAM, OUTPUT)


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=NO_SHARED_LINKER)
def test_owned_extension(tmp_path, pcc_runtime_archive, monkeypatch):
    run_native(tmp_path, "starprobe", EXTENSION, PROGRAM, OUTPUT, {"_PyModule_Create2"}, pcc_runtime_archive, monkeypatch)
