"""https://docs.python.org/3/c-api/method.html and the class and static descriptors."""
import os

import pytest

from tests.python.capi_extension_probe import NO_EXTENSION_LOADER, run_native, run_reference


EXTENSION = r"""
#include <Python.h>

static PyObject *wrap(PyObject *self, PyObject *fn) {
    return PyInstanceMethod_New(fn);
}
static PyObject *as_static(PyObject *self, PyObject *fn) {
    return PyStaticMethod_New(fn);
}
static PyObject *as_class(PyObject *self, PyObject *fn) {
    return PyClassMethod_New(fn);
}
static PyObject *parts(PyObject *self, PyObject *o) {
    if (PyInstanceMethod_Check(o)) {
        if (PyInstanceMethod_GET_FUNCTION(o) != PyInstanceMethod_Function(o)) {
            return PyErr_Format(PyExc_ValueError, "inconsistent instance method");
        }
        return Py_NewRef(PyInstanceMethod_Function(o));
    }
    if (PyMethod_Check(o)) {
        if (PyMethod_GET_FUNCTION(o) != PyMethod_Function(o) || PyMethod_GET_SELF(o) != PyMethod_Self(o)) {
            return PyErr_Format(PyExc_ValueError, "inconsistent method");
        }
        return PyTuple_Pack(2, PyMethod_Function(o), PyMethod_Self(o));
    }
    if (Py_TYPE(o) == &PyStaticMethod_Type) return PyLong_FromLong(1);
    if (Py_TYPE(o) == &PyClassMethod_Type) return PyLong_FromLong(2);
    Py_RETURN_NONE;
}
static PyObject *copy_bytes(PyObject *self, PyObject *o) {
    return PyByteArray_FromObject(o);
}
static PyMethodDef methods[] = {
    {"wrap", wrap, METH_O, NULL},
    {"parts", parts, METH_O, NULL},
    {"as_static", as_static, METH_O, NULL},
    {"as_class", as_class, METH_O, NULL},
    {"copy_bytes", copy_bytes, METH_O, NULL},
    {NULL, NULL, 0, NULL}
};
static PyModuleDef module = {PyModuleDef_HEAD_INIT, "methodapi", NULL, -1, methods};
PyMODINIT_FUNC PyInit_methodapi(void) { return PyModule_Create(&module); }
"""

PROGRAM = """import gc, methodapi as api
def pair(receiver, n=1):
    return receiver, n
wrapper = api.wrap(pair)
static = api.as_static(pair)
cls = api.as_class(pair)
assert api.parts(pair) is None and api.parts(1) is None
assert api.parts(wrapper) is pair and wrapper.__func__ is pair
assert api.parts(static) == 1 and api.parts(cls) == 2
class Holder:
    bound = wrapper
    same = static
    factory = cls
h = Holder()
assert Holder.bound is pair and h.same is pair
assert Holder.factory() == (Holder, 1)
assert wrapper(h, n=3) == (h, 3)
method = h.bound
assert method(n=7) == (h, 7)
for i in range(5):
    target, owner = api.parts(method)
    assert target is pair and owner is h
gc.collect()
assert method() == (h, 1)
class Other:
    size = api.wrap(len)
    def __len__(self):
        return 42
assert Other().size() == 42
data = bytearray(b"abc")
copy = api.copy_bytes(data)
assert type(copy) is bytearray and copy == data and copy is not data
assert api.copy_bytes([0, 255]) == bytearray([0, 255])
print("methods passed")
"""


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=None if os.name == "posix" else "requires a POSIX reference compiler")
def test_reference(tmp_path):
    run_reference(tmp_path, "methodapi", EXTENSION, PROGRAM, "methods passed\n")


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=NO_EXTENSION_LOADER)
def test_owned(tmp_path, pcc_runtime_archive, monkeypatch):
    run_native(tmp_path, "methodapi", EXTENSION, PROGRAM, "methods passed\n",
               {"_PyInstanceMethod_New", "_PyMethod_Function", "_PyMethod_Self"},
               pcc_runtime_archive, monkeypatch)
