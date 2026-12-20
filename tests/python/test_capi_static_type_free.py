"""A static type's deallocator can call Py_TYPE(self)->tp_free after PyType_Ready.

https://docs.python.org/3.15/c-api/typeobj.html#c.PyTypeObject.tp_free
"""

import os

import pytest

from tests.python.capi_extension_probe import NO_SHARED_LINKER, run_native, run_reference


EXTENSION = r"""
#include <Python.h>

static long drops;
static long releases;

static void drop(PyObject *self) {
    ++drops;
    Py_TYPE(self)->tp_free(self);
}

static void release(void *obj) {
    ++releases;
    PyObject_Free(obj);
}

static PyTypeObject ordinary = {
    PyVarObject_HEAD_INIT(NULL, 0)
    .tp_name = "readyfree.Ordinary", .tp_basicsize = sizeof(PyObject),
    .tp_flags = Py_TPFLAGS_DEFAULT, .tp_dealloc = drop,
};
static PyTypeObject parent = {
    PyVarObject_HEAD_INIT(NULL, 0)
    .tp_name = "readyfree.Base", .tp_basicsize = sizeof(PyObject),
    .tp_flags = Py_TPFLAGS_DEFAULT | Py_TPFLAGS_BASETYPE, .tp_dealloc = drop,
    .tp_free = release,
};
static PyTypeObject child = {
    PyVarObject_HEAD_INIT(NULL, 0)
    .tp_name = "readyfree.Child", .tp_basicsize = sizeof(PyObject),
    .tp_flags = Py_TPFLAGS_DEFAULT, .tp_dealloc = drop, .tp_base = &parent,
};

static PyObject *check(PyObject *self, PyObject *unused) {
    if (PyType_Ready(&ordinary) < 0 || PyType_Ready(&parent) < 0
            || PyType_Ready(&child) < 0) return NULL;
    if (ordinary.tp_free == NULL) return PyLong_FromLong(-1);
    if (parent.tp_free != release || child.tp_free != release)
        return PyLong_FromLong(-2);
    drops = releases = 0;
    for (int i = 0; i < 8; i++) {
        PyObject *a = PyType_GenericAlloc(&ordinary, 0);
        PyObject *b = PyType_GenericAlloc(&parent, 0);
        PyObject *c = PyType_GenericAlloc(&child, 0);
        if (!a || !b || !c) {
            Py_XDECREF(a);
            Py_XDECREF(b);
            Py_XDECREF(c);
            return NULL;
        }
        Py_DECREF(a);
        Py_DECREF(b);
        Py_DECREF(c);
    }
    return PyLong_FromLong(100 * drops + releases);
}

static PyMethodDef methods[] = {
    {"check", check, METH_NOARGS, NULL}, {NULL, NULL, 0, NULL}
};
static PyModuleDef definition = {
    PyModuleDef_HEAD_INIT, "readyfree", NULL, -1, methods
};
PyMODINIT_FUNC PyInit_readyfree(void) {
    return PyModule_Create(&definition);
}
"""
PROGRAM = "import readyfree\nprint(readyfree.check(), readyfree.check())\n"
EXPECTED = "2416 2416\n"


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=None if os.name == "posix" else "requires a POSIX reference compiler")
def test_cpython_static_free(tmp_path):
    run_reference(tmp_path, "readyfree", EXTENSION, PROGRAM, EXPECTED)


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=NO_SHARED_LINKER)
def test_native_static_free(tmp_path, pcc_runtime_archive, monkeypatch):
    run_native(
        tmp_path, "readyfree", EXTENSION, PROGRAM, EXPECTED,
        {"_PyType_Ready", "_PyType_GenericAlloc", "_PyObject_Free"},
        pcc_runtime_archive, monkeypatch,
    )
