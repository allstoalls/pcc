"""C descriptors keep their native types. https://docs.python.org/3.15/c-api/descriptor.html"""

import os

import pytest

from tests.python.capi_extension_probe import NO_SHARED_LINKER, run_native, run_reference


EXTENSION = r"""
#include <Python.h>
#include <structmember.h>

typedef struct { PyObject_HEAD int index; } Position;
static PyObject *origin(PyObject *self, PyObject *args) {
    return PyLong_FromLong(12);
}
static PyObject *count(PyObject *self, PyObject *args) {
    return PyLong_FromLong(PyTuple_Size(args));
}
static PyObject *compare(PyObject *a, PyObject *b, int op) {
    return PyBool_FromLong(a == b);
}
static PyObject *start(PyObject *self, void *closure) {
    return PyLong_FromLong(0);
}
static PyMethodDef methods[] = {
    {"origin", origin, METH_NOARGS, "method documentation"},
    {"count", count, METH_VARARGS, NULL}, {NULL}
};
static PyMemberDef members[] = {
    {"index", T_INT, offsetof(Position, index), 0, "member documentation"}, {NULL}
};
static PyGetSetDef attrs[] = {
    {"start", start, NULL, "getset documentation", NULL}, {NULL}
};
static PyTypeObject position = {
    PyVarObject_HEAD_INIT(NULL, 0)
    .tp_name = "desckinds.Position", .tp_basicsize = sizeof(Position),
    .tp_flags = Py_TPFLAGS_DEFAULT, .tp_new = PyType_GenericNew,
    .tp_methods = methods, .tp_members = members, .tp_getset = attrs,
    .tp_richcompare = compare,
};
static PyObject *describe(PyObject *self, PyObject *arg) {
    return PyUnicode_FromString(Py_TYPE(arg)->tp_name);
}
static PyObject *definition(PyObject *self, PyObject *arg) {
    if (Py_TYPE(arg) == &PyMethodDescr_Type)
        return PyBool_FromLong(((PyMethodDescrObject *)arg)->d_method == methods);
    if (Py_TYPE(arg) == &PyMemberDescr_Type)
        return PyBool_FromLong(((PyMemberDescrObject *)arg)->d_member == members);
    if (Py_TYPE(arg) == &PyGetSetDescr_Type)
        return PyBool_FromLong(((PyGetSetDescrObject *)arg)->d_getset == attrs);
    return PyBool_FromLong(0);
}
static PyMethodDef exported[] = {
    {"describe", describe, METH_O, NULL},
    {"definition", definition, METH_O, NULL}, {NULL}
};
static PyModuleDef module_def = {
    PyModuleDef_HEAD_INIT, "desckinds", NULL, -1, exported
};
PyMODINIT_FUNC PyInit_desckinds(void) {
    if (PyType_Ready(&position) < 0) return NULL;
    PyObject *m = PyModule_Create(&module_def);
    if (!m) return NULL;
    Py_INCREF(&position);
    if (PyModule_AddObject(m, "Position", (PyObject *)&position) < 0) {
        Py_DECREF(&position);
        Py_DECREF(m);
        return NULL;
    }
    return m;
}
"""
PROGRAM = """import desckinds
import gc
import types
cls = desckinds.Position
def show(obj):
    print(type(obj).__name__, desckinds.describe(obj), callable(obj))
    print(isinstance(obj, type(obj)), isinstance(obj, (types.FunctionType, types.MethodType, property)))

show(cls.origin)
show(cls.index)
show(cls.start)
show(cls.__lt__)
gc.collect()
for field in [cls.origin, cls.index, cls.start]:
    print(desckinds.definition(field), field.__name__, field.__objclass__ is cls, field.__doc__)
p = cls()
print(cls.origin is cls.origin, cls.start is cls.start, cls.index is cls.index)
print(cls.origin(p), cls.count(p, 1, 2), p.index, p.start)
"""
EXPECTED = """method_descriptor method_descriptor True
True False
member_descriptor member_descriptor False
True False
getset_descriptor getset_descriptor False
True False
wrapper_descriptor wrapper_descriptor True
True False
True origin True method documentation
True index True member documentation
True start True getset documentation
True True True
12 2 0 0
"""


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=None if os.name == "posix" else "requires a POSIX reference compiler")
def test_cpython_descriptor_kinds(tmp_path):
    run_reference(tmp_path, "desckinds", EXTENSION, PROGRAM, EXPECTED)


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=NO_SHARED_LINKER)
def test_native_descriptor_kinds(tmp_path, pcc_runtime_archive, monkeypatch):
    run_native(
        tmp_path, "desckinds", EXTENSION, PROGRAM, EXPECTED,
        {"_PyType_Ready", "_PyType_GenericNew", "_PyTuple_Size",
         "_PyMemberDescr_Type", "_PyGetSetDescr_Type", "_PyMethodDescr_Type"},
        pcc_runtime_archive, monkeypatch,
    )
