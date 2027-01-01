"""A type's deallocator frees its object once: a static type's through Py_TYPE(self)->tp_free
after PyType_Ready or the function that matches its allocation, and one over a Python class
through the tp_free of that class.

https://docs.python.org/3.15/c-api/typeobj.html#c.PyTypeObject.tp_free
"""

import os

import pytest

from tests.python.capi_extension_probe import NO_SHARED_LINKER, run_native, run_reference


EXTENSION = r"""
#include <Python.h>
#if !HAVE_PROTOTYPES || !STDC_HEADERS
#error "extensions require ANSI C prototypes and headers"
#endif

static long drops;
static long releases;

static void drop(PyObject *self) {
    ++drops;
    Py_TYPE(self)->tp_free(self);
}

static void release(void *obj) {
    ++releases;
    freefunc free_object = PyObject_Del;
    free_object(obj);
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

/* The object lives in memory from PyMem_RawMalloc. Freed twice, the block
   would answer both of the next two requests of its size. */
#define RAW_SIZE 3000

static void raw_drop(PyObject *self) {
    ++drops;
    PyMem_RawFree(self);
}

static PyTypeObject raw = {
    PyVarObject_HEAD_INIT(NULL, 0)
    .tp_name = "readyfree.Raw", .tp_basicsize = RAW_SIZE,
    .tp_flags = Py_TPFLAGS_DEFAULT, .tp_dealloc = raw_drop,
};

static PyObject *check_raw(PyObject *self, PyObject *unused) {
    long shared = 0;
    if (PyType_Ready(&raw) < 0) return NULL;
    drops = 0;
    for (int i = 0; i < 8; i++) {
        void *body = PyMem_RawMalloc(RAW_SIZE);
        if (!body) return PyErr_NoMemory();
        Py_DECREF(PyObject_Init(body, &raw));
        void *one = PyMem_RawMalloc(RAW_SIZE), *two = PyMem_RawMalloc(RAW_SIZE);
        shared += one == two;
        PyMem_RawFree(one);
        if (one != two) PyMem_RawFree(two);
    }
    return PyLong_FromLong(100 * drops + shared);
}

/* A type over a class of the program, which has no tp_free of its own. */
static void over_drop(PyObject *self) {
    PyTypeObject *own = Py_TYPE(self);
    freefunc end = (freefunc)PyType_GetSlot(own->tp_base, Py_tp_free);
    ++drops;
    if (end != NULL) {
        ++releases;
        end(self);
    }
    Py_DECREF(own);
}
static PyType_Slot over_slots[] = {{Py_tp_dealloc, over_drop}, {0, NULL}};
static PyType_Spec over_spec = {"readyfree.Over", 0, 0, Py_TPFLAGS_DEFAULT, over_slots};

static PyObject *check_class(PyObject *self, PyObject *base) {
    PyObject *over = PyType_FromSpecWithBases(&over_spec, base);
    if (over == NULL) return NULL;
    drops = releases = 0;
    for (int i = 0; i < 8; i++) {
        PyObject *one = PyObject_CallNoArgs(over);
        if (one == NULL) break;
        Py_DECREF(one);
    }
    Py_DECREF(over);
    return PyErr_Occurred() ? NULL : PyLong_FromLong(100 * drops + releases);
}

static PyMethodDef methods[] = {
    {"check", check, METH_NOARGS, NULL}, {"check_raw", check_raw, METH_NOARGS, NULL},
    {"check_class", check_class, METH_O, NULL},
    {NULL, NULL, 0, NULL}
};
static PyModuleDef definition = {
    PyModuleDef_HEAD_INIT, "readyfree", NULL, -1, methods
};
PyMODINIT_FUNC PyInit_readyfree(void) {
    return PyModule_Create(&definition);
}
"""
PROGRAM = """
import readyfree

class Plain:
    __slots__ = ()

class Later(Plain):
    __slots__ = ()

print(readyfree.check(), readyfree.check(), readyfree.check_raw())
print(readyfree.check_class(Plain), readyfree.check_class(Later))
"""
EXPECTED = "2416 2416 800\n808 808\n"


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=None if os.name == "posix" else "requires a POSIX reference compiler")
def test_cpython_static_free(tmp_path):
    run_reference(tmp_path, "readyfree", EXTENSION, PROGRAM, EXPECTED)


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=NO_SHARED_LINKER)
def test_native_static_free(tmp_path, pcc_runtime_archive, monkeypatch):
    run_native(
        tmp_path, "readyfree", EXTENSION, PROGRAM, EXPECTED,
        {"_PyType_Ready", "_PyType_GenericAlloc", "_PyObject_Free", "_PyMem_RawFree"},
        pcc_runtime_archive, monkeypatch,
    )
