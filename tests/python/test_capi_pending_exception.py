"""Capsules and integer conversions work while an exception is pending.

A deallocator can run during error handling. It reads its capsules there, and
it must neither lose the values nor the exception.
https://docs.python.org/3/c-api/typeobj.html#c.PyTypeObject.tp_dealloc
"""
import os

import pytest

from tests.python.capi_extension_probe import NO_SHARED_LINKER, run_native, run_reference


EXTENSION = r"""
#include <Python.h>

static int payload = 31, destroyed;

static PyObject *shared_integer(PyObject *self, PyObject *args) {
    PyObject *arg = PyTuple_GetItem(args, 0);
    if (!arg) return NULL;
    long n = PyLong_AsLong(arg);
    if (PyErr_Occurred()) return NULL;
    PyObject *a = PyLong_FromLong(n);
    PyObject *b = n < 0 ? PyLong_FromSsize_t(n) : PyLong_FromSize_t(n);
    if (!a || !b) {
        Py_XDECREF(a);
        Py_XDECREF(b);
        return NULL;
    }
    int valid = a == b && a == arg && ((uintptr_t)a & 1) == 0;
    if (n == 0) valid = valid && a == Py_GetConstantBorrowed(Py_CONSTANT_ZERO);
    Py_DECREF(b);
    if (!valid) {
        Py_DECREF(a);
        return PyErr_Format(PyExc_RuntimeError, "inconsistent C integer representation");
    }
    return a;
}

static void destroy(PyObject *capsule) {
    int *value = PyCapsule_GetPointer(capsule, "probe.payload");
    destroyed += value ? *value : -1000;
}

static PyObject *pending(PyObject *self, PyObject *args) {
    int seen[8], n = 0;
    PyObject *number = PyLong_FromLong(4096), *zero = PyLong_FromLong(0);
    PyObject *capsule = PyCapsule_New(&payload, "probe.payload", destroy);
    if (!number || !zero || !capsule) return NULL;
    destroyed = 0;
    PyErr_SetString(PyExc_KeyError, "kept");
    seen[n++] = PyCapsule_GetPointer(capsule, "probe.payload") == &payload;
    seen[n++] = PyCapsule_GetDestructor(capsule) == destroy;
    seen[n++] = PyCapsule_IsValid(capsule, "probe.payload");
    seen[n++] = PyLong_AsVoidPtr(number) == (void *)4096;
    seen[n++] = PyLong_AsInt(number);
    seen[n++] = PyLong_AsLong(zero);
    Py_DECREF(capsule);
    seen[n++] = destroyed;
    seen[n++] = PyErr_ExceptionMatches(PyExc_KeyError);
    PyErr_Clear();
    Py_DECREF(number);
    Py_DECREF(zero);
    return Py_BuildValue("(iiiiiiii)", seen[0], seen[1], seen[2], seen[3], seen[4], seen[5], seen[6], seen[7]);
}

static PyObject *wrong_name(PyObject *self, PyObject *args) {
    PyObject *capsule = PyCapsule_New(&payload, "probe.payload", NULL);
    if (!capsule) return NULL;
    void *value = PyCapsule_GetPointer(capsule, "probe.other");
    Py_DECREF(capsule);
    if (!value) return NULL;
    Py_RETURN_NONE;
}

static PyMethodDef methods[] = {
    {"shared_integer", shared_integer, METH_VARARGS, NULL},
    {"pending", pending, METH_NOARGS, NULL}, {"wrong_name", wrong_name, METH_NOARGS, NULL}, {NULL, NULL, 0, NULL}};
static PyModuleDef module = {PyModuleDef_HEAD_INIT, "pendingprobe", NULL, -1, methods};
PyMODINIT_FUNC PyInit_pendingprobe(void) { return PyModule_Create(&module); }
"""
PROGRAM = """
import pendingprobe

for n in (-5, -1, 0, 1, 42, 256, 1024):
    assert pendingprobe.shared_integer(n) is n
print(pendingprobe.pending())
try:
    pendingprobe.wrong_name()
except ValueError:
    print('ValueError')
print(pendingprobe.pending())
"""
OUTPUT = "(1, 1, 1, 1, 4096, 0, 31, 1)\nValueError\n(1, 1, 1, 1, 4096, 0, 31, 1)\n"


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=None if os.name == "posix" else "requires a C compiler driver")
def test_cpython_reference(tmp_path):
    run_reference(tmp_path, "pendingprobe", EXTENSION, PROGRAM, OUTPUT)


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=NO_SHARED_LINKER)
def test_owned_extension(tmp_path, pcc_runtime_archive, monkeypatch):
    run_native(tmp_path, "pendingprobe", EXTENSION, PROGRAM, OUTPUT,
               {"_PyCapsule_GetPointer", "_PyCapsule_GetDestructor", "_PyLong_AsVoidPtr"},
               pcc_runtime_archive, monkeypatch)
