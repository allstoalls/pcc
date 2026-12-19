"""Callable objects, exception predicates and bytearray copies in Cython C.

https://docs.python.org/3.15/c-api/structures.html#c.PyCFunction_NewEx
https://docs.python.org/3.15/c-api/bytearray.html#c.PyByteArray_FromStringAndSize
https://docs.python.org/3.15/c-api/exceptions.html#c.PyExceptionClass_Check
"""
import os

import pytest

from tests.python.capi_extension_probe import NO_SHARED_LINKER, run_native, run_reference

EXTENSION = r"""
#define Py_LIMITED_API 0x030e0000
#include <Python.h>

static PyObject *identity(PyObject *receiver, PyObject *args) {
    Py_INCREF(receiver);
    return receiver;
}
static PyMethodDef identity_def = {"identity", identity, METH_NOARGS, NULL};
static PyObject *make(PyObject *module, PyObject *args) {
    PyObject *receiver, *name;
    if (!PyArg_ParseTuple(args, "OO", &receiver, &name)) return NULL;
    PyObject *fn = name == Py_None ? PyCFunction_New(&identity_def, receiver)
                                  : PyCFunction_NewEx(&identity_def, receiver, name);
    if (!fn) return NULL;
    if (PyCFunction_GetFunction(fn) != identity || PyCFunction_GetSelf(fn) != receiver ||
        PyCFunction_GetFlags(fn) != METH_NOARGS) {
        Py_DECREF(fn);
        return PyErr_Format(PyExc_RuntimeError, "lost callback metadata");
    }
    return fn;
}
static PyObject *classify(PyObject *module, PyObject *obj) {
    if (!PyExceptionClass_Check(PyExc_TypeError) || PyExceptionInstance_Check(PyExc_TypeError))
        return PyErr_Format(PyExc_RuntimeError, "invalid exception token");
    if (PyExceptionClass_Check(obj) && !PyErr_GivenExceptionMatches(obj, PyExc_BaseException))
        return PyErr_Format(PyExc_RuntimeError, "lost exception class");
    if (!PyErr_GivenExceptionMatches(PyExc_TypeError, PyExc_Exception))
        return PyErr_Format(PyExc_RuntimeError, "lost builtin exception");
    return PyLong_FromLong(2 * PyExceptionClass_Check(obj) + PyExceptionInstance_Check(obj));
}
static PyObject *buffer(PyObject *module, PyObject *args) {
    char source[3] = {'x', 0, 'z'};
    PyObject *obj = PyByteArray_FromStringAndSize(source, 3);
    if (!obj) return NULL;
    source[0] = 'q';
    char *data = PyByteArray_AsString(obj);
    if (PyByteArray_Size(obj) != 3 || !data || data[0] != 'x' || data[3] != 0) {
        Py_DECREF(obj);
        return PyErr_Format(PyExc_RuntimeError, "bytearray copy");
    }
    data[2] = 'y';
    return obj;
}
static PyMethodDef methods[] = {
    {"make", make, METH_VARARGS, NULL}, {"classify", classify, METH_O, NULL},
    {"buffer", buffer, METH_NOARGS, NULL}, {NULL, NULL, 0, NULL}};
static PyModuleDef module = {PyModuleDef_HEAD_INIT, "cycb", NULL, -1, methods};
PyMODINIT_FUNC PyInit_cycb(void) { return PyModule_Create(&module); }
"""
PROGRAM = """
import cycb
import gc

class Error(Exception):
    pass

class Plain:
    pass

for item in (BaseException, Exception, Error, Error(), KeyError, KeyError("a"),
             Plain, Plain(), int, 42, None, "text"):
    print(cycb.classify(item))
for name in (None, "runtime"):
    receiver = []
    get = cycb.make(receiver, name)
    gc.collect()
    print(get() is receiver, get.__name__, get.__module__)
value = cycb.buffer()
print(type(value).__name__, len(value), value[0], value[1], value[2])
"""
EXPECTED = """2
2
2
1
2
1
0
0
0
0
0
0
True identity None
True identity runtime
bytearray 3 120 0 121
"""


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=None if os.name == "posix" else "requires a POSIX reference compiler")
def test_cpython_callback_objects(tmp_path):
    run_reference(tmp_path, "cycb", EXTENSION, PROGRAM, EXPECTED)


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=NO_SHARED_LINKER)
def test_native_callback_objects(tmp_path, pcc_runtime_archive, monkeypatch):
    run_native(tmp_path, "cycb", EXTENSION, PROGRAM, EXPECTED,
               {"_PyCFunction_New", "_PyCFunction_NewEx", "_PyByteArray_FromStringAndSize",
                "_PyExceptionClass_Check", "_PyExceptionInstance_Check"}, pcc_runtime_archive, monkeypatch)
