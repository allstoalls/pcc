"""Raw MRO lookup, before the binding described by the descriptor protocol.

https://docs.python.org/3/reference/datamodel.html#invoking-descriptors
"""
import os

import pytest

from tests.python.capi_extension_probe import NO_EXTENSION_LOADER, run_native, run_reference


EXTENSION = r"""
#include <Python.h>
static PyObject *raw(PyObject *self, PyObject *args) {
    PyTypeObject *cls = (PyTypeObject *)PyTuple_GetItem(args, 0);
    PyObject *name = PyTuple_GetItem(args, 1);
    PyObject *expected = PyTuple_GetItem(args, 2);
    Py_ssize_t before = Py_REFCNT(expected);
    PyErr_SetString(PyExc_ValueError, "pending");
    PyObject *value = _PyType_Lookup(cls, name);
    if (!PyErr_ExceptionMatches(PyExc_ValueError)) {
        return PyErr_Format(PyExc_RuntimeError, "lost pending exception");
    }
    PyErr_Clear();
    if (Py_REFCNT(expected) != before) {
        return PyErr_Format(PyExc_RuntimeError, "lookup changed ownership");
    }
    if (value == NULL) Py_RETURN_NONE;
    return Py_NewRef(value);
}
static PyObject *wrap(PyObject *self, PyObject *fn) {
    return PyInstanceMethod_New(fn);
}
static PyMethodDef methods[] = {
    {"raw", raw, METH_VARARGS, NULL}, {"wrap", wrap, METH_O, NULL},
    {NULL, NULL, 0, NULL}
};
static PyModuleDef module = {PyModuleDef_HEAD_INIT, "lookupapi", NULL, -1, methods};
PyMODINIT_FUNC PyInit_lookupapi(void) { return PyModule_Create(&module); }
"""

PROGRAM = """import lookupapi as api
class Descriptor:
    def __get__(self, obj, owner):
        raise AssertionError("bound a descriptor")
marker = Descriptor()
method = api.wrap(len)
class Parent:
    field = marker
    size = method
    cls = Descriptor
class Child(Parent):
    pass
for _ in range(3):
    assert api.raw(Child, 'field', marker) is marker
    assert api.raw(Child, 'cls', Descriptor) is Descriptor
    assert api.raw(Child, 'size', method) is method
    assert api.raw(Child, 'missing', marker) is None
    assert api.raw(Child, 'field\\x00extra', marker) is None
Child.field = method
assert api.raw(Child, 'field', method) is method
assert api.raw(Parent, 'field', marker) is marker
print('lookup passed')
"""


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=None if os.name == "posix" else "requires a POSIX reference compiler")
def test_reference(tmp_path):
    run_reference(tmp_path, "lookupapi", EXTENSION, PROGRAM, "lookup passed\n")


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=NO_EXTENSION_LOADER)
def test_owned(tmp_path, pcc_runtime_archive, monkeypatch):
    run_native(tmp_path, "lookupapi", EXTENSION, PROGRAM, "lookup passed\n",
               {"__PyType_Lookup"}, pcc_runtime_archive, monkeypatch)
