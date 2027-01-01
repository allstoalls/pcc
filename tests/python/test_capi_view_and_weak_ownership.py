"""Borrowed storage in PyMemoryView_FromBuffer and promotion with PyWeakref_GetRef."""
import os

import pytest

from tests.python.capi_extension_probe import NO_EXTENSION_LOADER, run_native, run_reference


EXTENSION = r"""
#include <Python.h>

static unsigned char values[] = {1, 2, 3, 4, 5, 6};
static PyObject *view(PyObject *self, PyObject *owner) {
    Py_ssize_t shape[] = {2, 2}, strides[] = {3, 1};
    Py_buffer info = {values, owner, 4, 1, 0, 2, "B", shape, strides, NULL, NULL};
    PyObject *m = PyMemoryView_FromBuffer(&info);
    if (!m) return NULL;
    shape[0] = 0;
    strides[1] = 0;
    if (PyMemoryView_GET_BASE(m) || info.obj != owner) {
        Py_DECREF(m);
        return PyErr_Format(PyExc_ValueError, "wrong buffer ownership");
    }
    return m;
}
static PyObject *weak(PyObject *self, PyObject *value) {
    return PyWeakref_NewRef(value, NULL);
}
static PyObject *get(PyObject *self, PyObject *value) {
    PyObject *obj = NULL;
    if (!PyWeakref_Check(value)) return PyErr_Format(PyExc_TypeError, "expected a reference");
    int status = PyWeakref_GetRef(value, &obj);
    if (status < 0) return NULL;
    if (status == 0 && obj == NULL) Py_RETURN_NONE;
    return obj;
}
static PyMethodDef methods[] = {
    {"view", view, METH_O, NULL},
    {"weak", weak, METH_O, NULL},
    {"get", get, METH_O, NULL},
    {NULL, NULL, 0, NULL}
};
static PyModuleDef module = {PyModuleDef_HEAD_INIT, "viewapi", NULL, -1, methods};
PyMODINIT_FUNC PyInit_viewapi(void) { return PyModule_Create(&module); }
"""
PROGRAM = """import viewapi, gc
class Owner:
    pass
owner = Owner()
ref = viewapi.weak(owner)
assert viewapi.get(ref) is owner and ref is viewapi.weak(owner)
v = viewapi.view(owner)
del owner
gc.collect()
assert viewapi.get(ref) is None
assert v.shape == (2, 2) and v.strides == (3, 1)
assert v.tolist() == [[1, 2], [4, 5]]
v[1, 1] = 8
assert v[1, 1] == 8
v.release()
print("released")
"""


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=None if os.name == "posix" else "requires a POSIX reference compiler")
def test_reference(tmp_path):
    run_reference(tmp_path, "viewapi", EXTENSION, PROGRAM, "released\n")


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=NO_EXTENSION_LOADER)
def test_owned(tmp_path, pcc_runtime_archive, monkeypatch):
    run_native(tmp_path, "viewapi", EXTENSION, PROGRAM, "released\n",
               {"_PyWeakref_NewRef", "_PyWeakref_GetRef", "_PyMemoryView_FromBuffer"},
               pcc_runtime_archive, monkeypatch)
