"""C API calls that store an object they own release their own reference.

A tuple, a dict slot or an argument list takes a reference of its own. The
same extension runs under CPython and pcc: each probe passes one list through
a call, drops the result and reports the references left on the list (1 is
the probe's own). Py_BuildValue's "N" takes over the caller's reference even
when another item makes the call fail.
https://docs.python.org/3.15/c-api/arg.html#building-values
"""

import os

import pytest

from tests.python.capi_extension_probe import NO_SHARED_LINKER, run_native, run_reference


EXTENSION = r"""
#include <Python.h>
#include <stddef.h>

typedef struct { PyObject_HEAD PyObject *dict; } Holder;

static PyObject *seen_name, *named_result;

static void holder_dealloc(PyObject *self) {
    Py_CLEAR(((Holder *)self)->dict);
    Py_TYPE(self)->tp_free(self);
}
static PyObject *holder_count(PyObject *self, PyObject *args) {
    return PyLong_FromSsize_t(PyTuple_Size(args));
}
static PyMethodDef holder_methods[] = {
    {"count", holder_count, METH_VARARGS, NULL}, {NULL, NULL, 0, NULL}
};
static PyTypeObject holder_type = {
    PyVarObject_HEAD_INIT(NULL, 0)
    .tp_name = "ownedref.Holder", .tp_basicsize = sizeof(Holder),
    .tp_flags = Py_TPFLAGS_DEFAULT, .tp_dealloc = holder_dealloc,
    .tp_methods = holder_methods, .tp_dictoffset = offsetof(Holder, dict),
};

/* Keeps the name that a lookup passes. A generic lookup could cache the name. */
static PyObject *named_getattro(PyObject *self, PyObject *name) {
    Py_XDECREF(seen_name);
    Py_INCREF(name);
    seen_name = name;
    Py_INCREF(named_result);
    return named_result;
}
static PyTypeObject named_type = {
    PyVarObject_HEAD_INIT(NULL, 0)
    .tp_name = "ownedref.Named", .tp_basicsize = sizeof(Holder),
    .tp_flags = Py_TPFLAGS_DEFAULT, .tp_dealloc = holder_dealloc,
    .tp_getattro = named_getattro,
};

static PyObject *retain(void *item) {
    Py_INCREF((PyObject *)item);
    return (PyObject *)item;
}

/* -1: the call failed; -2: it succeeded where it must fail. */
static long drop(PyObject *result, PyObject *item) {
    if (result == NULL) return -1;
    Py_DECREF(result);
    return (long)Py_REFCNT(item);
}
static long failed(PyObject *result, PyObject *item) {
    if (result != NULL || !PyErr_ExceptionMatches(PyExc_KeyError)) return -2;
    PyErr_Clear();
    return (long)Py_REFCNT(item);
}

static PyObject *format(PyObject *self, PyObject *which) {
    long left = -3;
    PyObject *a = PyList_New(0);
    if (a == NULL) return NULL;
    switch (PyLong_AsLong(which)) {
    case 0: left = drop(Py_BuildValue("O", a), a); break;
    case 1: left = drop(Py_BuildValue("(O)", a), a); break;
    case 2: left = drop(Py_BuildValue("iOO", 1, a, a), a); break;
    case 3: left = drop(Py_BuildValue("[OO]", a, a), a); break;
    case 4: left = drop(Py_BuildValue("{s:O,s:O}", "x", a, "y", a), a); break;
    case 5: left = drop(Py_BuildValue("((O[O])O)", a, a, a), a); break;
    case 6: left = drop(Py_BuildValue("(NO)", retain(a), a), a); break;
    case 7: left = drop(Py_BuildValue("(O&i)", retain, a, 1), a); break;
    }
    Py_DECREF(a);
    return PyLong_FromLong(left);
}

static PyObject *failure(PyObject *self, PyObject *which) {
    long left = -3;
    PyObject *a = PyList_New(0), *none = NULL;
    if (a == NULL) return NULL;
    PyErr_SetString(PyExc_KeyError, "first");
    switch (PyLong_AsLong(which)) {
    case 0: left = failed(Py_BuildValue("(ONN)", a, none, retain(a)), a); break;
    case 1: left = failed(Py_BuildValue("(N(NN)N)", retain(a), none, retain(a), retain(a)), a); break;
    case 2: left = failed(Py_BuildValue("[NN]", none, retain(a)), a); break;
    case 3: left = failed(Py_BuildValue("{s:N,s:N}", "x", none, "y", retain(a)), a); break;
    case 4: left = failed(Py_BuildValue("{N:N,s:N}", none, retain(a), "y", retain(a)), a); break;
    }
    Py_DECREF(a);
    return PyLong_FromLong(left);
}

static PyObject *call(PyObject *self, PyObject *args) {
    long left = -3;
    PyObject *function = PyTuple_GetItem(args, 1), *other = NULL, *method = NULL;
    PyObject *a = PyList_New(0);
    if (a == NULL) return NULL;
    switch (PyLong_AsLong(PyTuple_GetItem(args, 0))) {
    case 0: left = drop(PyObject_CallFunction(function, "O", a), a); break;
    case 1: left = drop(PyObject_CallFunction(function, "(O)", a), a); break;
    case 2: left = drop(PyObject_CallFunction(function, "Oi", a, 1), a); break;
    case 3:
    case 4:
        other = PyType_GenericAlloc(&holder_type, 0);
        if (other == NULL) break;
        left = PyLong_AsLong(PyTuple_GetItem(args, 0)) == 3
            ? drop(PyObject_CallMethod(other, "count", "OO", a, a), a)
            : drop(PyObject_CallMethod(other, "count", "(O)", a), a);
        break;
    case 5:  /* the method taken from the type */
        other = PyType_GenericAlloc(&holder_type, 0);
        method = PyObject_GetAttrString((PyObject *)&holder_type, "count");
        if (other == NULL || method == NULL) break;
        left = drop(PyObject_CallFunctionObjArgs(method, other, a, a, NULL), a);
        break;
    case 6:
        other = PyTuple_Pack(2, a, a);
        if (other != NULL) left = drop(PyTuple_GetSlice(other, 0, 1), a) - 2;
        break;
    case 7:  /* the first attribute creates the dictionary */
        other = PyType_GenericAlloc(&holder_type, 0);
        method = PyUnicode_FromString("item");
        if (other == NULL || method == NULL || PyObject_GenericSetAttr(other, method, a) < 0) break;
        Py_CLEAR(other);
        left = (long)Py_REFCNT(a);
        break;
    case 8:  /* the name that CallMethod makes; ours is the last reference */
        named_result = function;
        other = PyType_GenericAlloc(&named_type, 0);
        if (other == NULL || drop(PyObject_CallMethod(other, "count", "O", a), a) != 1) break;
        left = (long)Py_REFCNT(seen_name);
        Py_CLEAR(seen_name);
        break;
    }
    Py_XDECREF(other);
    Py_XDECREF(method);
    Py_DECREF(a);
    if (PyErr_Occurred()) return NULL;
    return PyLong_FromLong(left);
}

static PyMethodDef methods[] = {
    {"format", format, METH_O, NULL}, {"failure", failure, METH_O, NULL},
    {"call", call, METH_VARARGS, NULL}, {NULL, NULL, 0, NULL}
};
static PyModuleDef definition = {
    PyModuleDef_HEAD_INIT, "ownedref", NULL, -1, methods
};
PyMODINIT_FUNC PyInit_ownedref(void) {
    if (PyType_Ready(&holder_type) < 0 || PyType_Ready(&named_type) < 0) return NULL;
    return PyModule_Create(&definition);
}
"""
PROGRAM = """import ownedref


def count(*args):
    return len(args)


print("format", [ownedref.format(i) for i in range(8)])
print("failure", [ownedref.failure(i) for i in range(5)])
print("call", [ownedref.call(i, count) for i in range(9)])
"""
EXPECTED = f"format {[1] * 8}\nfailure {[1] * 5}\ncall {[1] * 9}\n"


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=None if os.name == "posix" else "requires a POSIX reference compiler")
def test_cpython_releases_owned_items(tmp_path):
    run_reference(tmp_path, "ownedref", EXTENSION, PROGRAM, EXPECTED)


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=NO_SHARED_LINKER)
def test_native_releases_owned_items(tmp_path, pcc_runtime_archive, monkeypatch):
    run_native(
        tmp_path, "ownedref", EXTENSION, PROGRAM, EXPECTED,
        {"_Py_BuildValue", "_PyObject_CallFunction", "_PyObject_CallMethod", "_PyTuple_GetSlice",
         "_PyObject_GenericSetAttr"},
        pcc_runtime_archive, monkeypatch,
    )
