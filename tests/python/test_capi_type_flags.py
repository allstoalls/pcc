"""Extension type.__flags__ agrees with PyType_GetFlags.

https://docs.python.org/3.15/c-api/type.html#c.PyType_GetFlags
https://docs.python.org/3.15/c-api/typeobj.html#c.PyTypeObject.tp_flags
"""

import os

import pytest

from tests.python.capi_extension_probe import NO_SHARED_LINKER, run_native, run_reference


EXTENSION = r"""
#include <Python.h>

static PyTypeObject fixed = {
    PyVarObject_HEAD_INIT(NULL, 0)
    .tp_name = "flagdemo.Fixed", .tp_basicsize = sizeof(PyObject),
    .tp_flags = Py_TPFLAGS_DEFAULT | Py_TPFLAGS_BASETYPE,
};
static PyType_Slot slots[] = {{0, NULL}};
static PyType_Spec spec = {
    "flagdemo.Heap", sizeof(PyObject), 0, Py_TPFLAGS_DEFAULT, slots
};
static PyObject *flags(PyObject *self, PyObject *cls) {
    return PyLong_FromUnsignedLong(PyType_GetFlags((PyTypeObject *)cls));
}
static PyMethodDef methods[] = {
    {"flags", flags, METH_O, NULL}, {NULL, NULL, 0, NULL}
};
static PyModuleDef definition = {
    PyModuleDef_HEAD_INIT, "flagdemo", NULL, -1, methods
};
PyMODINIT_FUNC PyInit_flagdemo(void) {
    if (PyType_Ready(&fixed) < 0) return NULL;
    PyObject *m = PyModule_Create(&definition);
    if (!m) return NULL;
    Py_INCREF(&fixed);
    if (PyModule_AddObject(m, "Fixed", (PyObject *)&fixed) < 0) {
        Py_DECREF(&fixed);
        Py_DECREF(m);
        return NULL;
    }
    PyObject *heap = PyType_FromSpec(&spec);
    if (!heap || PyModule_AddObject(m, "Heap", heap) < 0) {
        Py_XDECREF(heap);
        Py_DECREF(m);
        return NULL;
    }
    return m;
}
"""
PROGRAM = """import flagdemo
def show(cls):
    print(isinstance(cls, type), cls.__flags__ == flagdemo.flags(cls))
    print(bool(cls.__flags__ & (1 << 9)), bool(getattr(cls, "__flags__") & (1 << 10)))
show(flagdemo.Fixed)
show(flagdemo.Heap)
try:
    flagdemo.Heap.__flags__ = 0
except AttributeError:
    print("readonly")
try:
    flagdemo.Fixed.__flags__ = 0
except TypeError:
    print("immutable")
"""
EXPECTED = "True True\nFalse True\nTrue True\nTrue False\nreadonly\nimmutable\n"


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=None if os.name == "posix" else "requires a POSIX reference compiler")
def test_cpython_type_flags(tmp_path):
    run_reference(tmp_path, "flagdemo", EXTENSION, PROGRAM, EXPECTED)


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=NO_SHARED_LINKER)
def test_native_type_flags(tmp_path, pcc_runtime_archive, monkeypatch):
    run_native(
        tmp_path, "flagdemo", EXTENSION, PROGRAM, EXPECTED,
        {"_PyType_GetFlags", "_PyType_FromSpec", "_PyType_Ready"},
        pcc_runtime_archive, monkeypatch,
    )
