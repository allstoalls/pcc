"""Cython memoryview exporters use the Limited API's Py_bf_* type slots.

https://docs.python.org/3.15/c-api/buffer.html#c.PyObject_GetBuffer
https://docs.python.org/3.15/c-api/typeobj.html#c.PyBufferProcs
"""
import os

import pytest

from tests.python.capi_extension_probe import NO_SHARED_LINKER, run_native, run_reference

EXTENSION = r"""
#define Py_LIMITED_API 0x030e0000
#include <Python.h>
static char payload[] = "abcdef";
static int releases;
static int acquire(PyObject *obj, Py_buffer *view, int flags) {
    if (flags & PyBUF_WRITABLE) {
        PyErr_SetString(PyExc_BufferError, "read only");
        return -1;
    }
    view->buf = payload;
    view->len = 6;
    view->itemsize = 1;
    view->ndim = 1;
    view->readonly = 1;
    view->format = NULL;
    view->shape = NULL;
    view->strides = NULL;
    view->suboffsets = NULL;
    view->internal = &releases;
    Py_INCREF(obj);
    view->obj = obj;
    return 0;
}
static void release(PyObject *obj, Py_buffer *view) {
    if (view->obj == obj && view->internal == &releases) releases++;
}
static PyType_Slot slots[] = {
    {Py_bf_getbuffer, (void *)acquire},
    {Py_bf_releasebuffer, (void *)release},
    {0, NULL}
};
static PyType_Spec spec = {
    "bufslots.Export", sizeof(PyObject), 0, Py_TPFLAGS_DEFAULT | Py_TPFLAGS_BASETYPE, slots
};
static PyType_Slot empty[] = {{0, NULL}};
static PyType_Spec child = {
    "bufslots.Child", sizeof(PyObject), 0, Py_TPFLAGS_DEFAULT, empty
};
static PyObject *check(PyObject *module, PyObject *args) {
    PyObject *base = PyType_FromSpec(&spec);
    if (!base) return NULL;
    PyObject *type = PyType_FromSpecWithBases(&child, base);
    Py_DECREF(base);
    if (!type) return NULL;
    PyObject *obj = PyType_GenericNew((PyTypeObject *)type, NULL, NULL);
    Py_DECREF(type);
    if (!obj) return NULL;
    if (!PyObject_CheckBuffer(obj)) return PyErr_Format(PyExc_RuntimeError, "missing buffer");
    Py_buffer view;
    if (PyObject_GetBuffer(obj, &view, PyBUF_WRITABLE) != -1 ||
        !PyErr_ExceptionMatches(PyExc_BufferError))
        return PyErr_Format(PyExc_RuntimeError, "writable request succeeded");
    PyErr_Clear();
    if (PyObject_GetBuffer(obj, &view, PyBUF_SIMPLE) != 0) return NULL;
    if (view.len != 6 || ((char *)view.buf)[2] != 'c' || view.obj != obj)
        return PyErr_Format(PyExc_RuntimeError, "wrong view");
    Py_DECREF(obj);
    PyBuffer_Release(&view);
    if (view.obj != NULL) return PyErr_Format(PyExc_RuntimeError, "exporter still held");
    PyBuffer_Release(&view);
    return PyLong_FromLong(releases);
}

static PyMethodDef methods[] = {
    {"check", check, METH_NOARGS, NULL}, {NULL, NULL, 0, NULL}};
static PyModuleDef module = {PyModuleDef_HEAD_INIT, "bufslots", NULL, -1, methods};
PyMODINIT_FUNC PyInit_bufslots(void) { return PyModule_Create(&module); }
"""
PROGRAM = """import bufslots
import gc
print(bufslots.check())
gc.collect()
print(bufslots.check())
"""
EXPECTED = "1\n2\n"


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=None if os.name == "posix" else "requires a POSIX reference compiler")
def test_cpython_buffer_slots(tmp_path):
    run_reference(tmp_path, "bufslots", EXTENSION, PROGRAM, EXPECTED)


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=NO_SHARED_LINKER)
def test_native_buffer_slots(tmp_path, pcc_runtime_archive, monkeypatch):
    run_native(tmp_path, "bufslots", EXTENSION, PROGRAM, EXPECTED,
               {"_PyObject_GetBuffer", "_PyObject_CheckBuffer", "_PyBuffer_Release",
                "_PyType_FromSpecWithBases"}, pcc_runtime_archive, monkeypatch)
