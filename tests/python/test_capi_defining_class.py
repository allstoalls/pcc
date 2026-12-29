"""An inherited METH_METHOD receives its defining class and its module state.

https://peps.python.org/pep-0573/
"""

import os

import pytest

from tests.python.capi_extension_probe import NO_SHARED_LINKER, run_native, run_reference


EXTENSION = r"""
#include <Python.h>

static PyObject *check(PyObject *self, PyTypeObject *owner, PyObject *const *args,
                       Py_ssize_t nargs, PyObject *names) {
    int *state = PyType_GetModuleState(owner);
    if (!state) return NULL;
    if (*state != 73 || owner == Py_TYPE(self) || nargs != 1)
        return PyLong_FromLong(-1);
    if (!names) return Py_NewRef(args[0]);
    if (PyTuple_Size(names) != 1 ||
        PyUnicode_CompareWithASCIIString(PyTuple_GetItem(names, 0), "key") != 0)
        return PyLong_FromLong(-2);
    return Py_NewRef(args[1]);
}
static PyMethodDef methods[] = {
    {"check", (PyCFunction)(void (*)(void))check,
     METH_METHOD | METH_FASTCALL | METH_KEYWORDS, NULL},
    {NULL, NULL, 0, NULL}
};
static PyType_Slot slots[] = {{Py_tp_methods, methods}, {0, NULL}};
static PyType_Spec base = {
    "definer.Base", sizeof(PyObject), 0, Py_TPFLAGS_DEFAULT | Py_TPFLAGS_BASETYPE, slots
};
static PyType_Slot empty[] = {{0, NULL}};
static PyType_Spec child = {"definer.Child", sizeof(PyObject), 0, Py_TPFLAGS_DEFAULT, empty};
static PyModuleDef module = {PyModuleDef_HEAD_INIT, "definer", NULL, sizeof(int), NULL};
PyMODINIT_FUNC PyInit_definer(void) {
    PyObject *m = PyModule_Create(&module);
    if (!m) return NULL;
    *(int *)PyModule_GetState(m) = 73;
    PyObject *parent = PyType_FromModuleAndSpec(m, &base, NULL);
    if (!parent) { Py_DECREF(m); return NULL; }
    PyObject *derived = PyType_FromSpecWithBases(&child, parent);
    Py_DECREF(parent);
    if (!derived) { Py_DECREF(m); return NULL; }
    PyObject *instance = PyType_GenericNew((PyTypeObject *)derived, NULL, NULL);
    Py_DECREF(derived);
    if (!instance || PyModule_AddObject(m, "item", instance) < 0) {
        Py_XDECREF(instance);
        Py_DECREF(m);
        return NULL;
    }
    return m;
}
"""
PROGRAM = """
from definer import item
value = []
bound = item.check
print(bound(value) is value, bound(1, key=value) is value)
"""
EXPECTED = "True True\n"


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=None if os.name == "posix" else "requires a POSIX reference compiler")
def test_cpython_reference(tmp_path):
    run_reference(tmp_path, "definer", EXTENSION, PROGRAM, EXPECTED)


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=NO_SHARED_LINKER)
def test_owned_extension(tmp_path, pcc_runtime_archive, monkeypatch):
    run_native(tmp_path, "definer", EXTENSION, PROGRAM, EXPECTED,
               {"_PyType_GetModuleState", "_PyType_FromModuleAndSpec"},
               pcc_runtime_archive, monkeypatch)
