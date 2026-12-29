"""A C extension can cache a dead variable-sized body and reuse it.

https://docs.python.org/3/c-api/gcsupport.html#c.PyObject_GC_NewVar
https://docs.python.org/3/c-api/typeobj.html#c.PyTypeObject.tp_dealloc
"""

import os

import pytest

from tests.python.capi_extension_probe import NO_SHARED_LINKER, run_native, run_reference


EXTENSION = r"""
#include <Python.h>
#include <stddef.h>
typedef struct {
    PyObject_VAR_HEAD
    PyObject *next;
    long items[1];
} Node;
static Node *cached;
static int drops;

static int visit_node(Node *self, visitproc visit, void *arg) {
    Py_VISIT(self->next);
    return 0;
}

static void drop(PyObject *op) {
    Node *self = (Node *)op;
    PyObject_GC_UnTrack(op);
    Py_TRASHCAN_BEGIN(op, drop)
    Py_CLEAR(self->next);
    ++drops;
    if (Py_SIZE(op) == 2 && !cached) cached = self;
    else PyObject_GC_Del(self);
    Py_TRASHCAN_END
}

static PyTypeObject node_type = {
    PyVarObject_HEAD_INIT(NULL, 0)
    .tp_name = "variable.Node",
    .tp_basicsize = offsetof(Node, items),
    .tp_itemsize = sizeof(long),
    .tp_flags = Py_TPFLAGS_DEFAULT | Py_TPFLAGS_HAVE_GC,
    .tp_dealloc = drop, .tp_traverse = (traverseproc)visit_node,
};

static PyObject *exercise(PyObject *module, PyObject *unused) {
    if (PyType_Ready(&node_type) < 0) return NULL;
    drops = 0;
    PyObject *head = NULL;
    for (int i = 0; i < 200; ++i) {
        Node *node = PyObject_GC_NewVar(Node, &node_type, i == 199 ? 2 : 1);
        if (!node) return NULL;
        node->next = head;
        head = (PyObject *)node;
        if (PyObject_GC_IsTracked(head)) return PyLong_FromLong(-1);
        PyObject_GC_Track(head);
        if (!PyObject_GC_IsTracked(head)) return PyLong_FromLong(-2);
    }
    ((Node *)head)->items[1] = 63;
    Py_DECREF(head);
    if (drops != 200 || !cached) return PyLong_FromLong(-3);
    Node *saved = cached;
    cached = NULL;
    /* Reuse the same storage after another allocation of the same size. */
    Node *other = PyObject_GC_NewVar(Node, &node_type, 2);
    if (!other || other == saved) return PyLong_FromLong(-4);
    other->items[1] = 99;
    _Py_NewReference((PyObject *)saved);
    int ok = Py_REFCNT(saved) == 1 && Py_SIZE(saved) == 2 && saved->items[1] == 63 &&
             !PyObject_GC_IsTracked((PyObject *)saved);
    PyObject_GC_Track(saved);
    Py_DECREF(saved);
    PyObject_GC_Del(other);
    PyObject_GC_Del(cached);
    cached = NULL;
    return PyLong_FromLong(ok && drops == 201);
}

static PyMethodDef methods[] = {
    {"exercise", exercise, METH_NOARGS, NULL}, {NULL, NULL, 0, NULL}
};
static PyModuleDef mod = {PyModuleDef_HEAD_INIT, "variable", NULL, -1, methods};
PyMODINIT_FUNC PyInit_variable(void) { return PyModule_Create(&mod); }
"""
PROGRAM = "import variable\nprint(variable.exercise(), variable.exercise())\n"


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=None if os.name == "posix" else "requires a POSIX reference compiler")
def test_cpython_reference(tmp_path):
    run_reference(tmp_path, "variable", EXTENSION, PROGRAM, "1 1\n")


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=NO_SHARED_LINKER)
def test_owned_extension(tmp_path, pcc_runtime_archive, monkeypatch):
    run_native(tmp_path, "variable", EXTENSION, PROGRAM, "1 1\n",
               {"__PyObject_GC_NewVar", "__Py_NewReference", "_PyObject_GC_IsTracked", "__PyTrash_defer"},
               pcc_runtime_archive, monkeypatch)
