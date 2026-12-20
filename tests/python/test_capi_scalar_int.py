"""Extension scalar conversions prefer the requested slot before nb_index.

https://docs.python.org/3.15/c-api/number.html#c.PyNumber_Long
https://docs.python.org/3.15/c-api/number.html#c.PyNumber_Float
"""

import os

import pytest

from tests.python.capi_extension_probe import NO_SHARED_LINKER, run_native, run_reference


EXTENSION = r"""
#include <Python.h>

static PyObject *wide(PyObject *self) {
    return PyLong_FromString("1208925819614629174706177", NULL, 10);
}
static PyObject *index_value(PyObject *self) {
    return PyLong_FromLong(23);
}
static PyObject *real_value(PyObject *self) {
    return PyFloat_FromDouble(-1.25);
}
static PyObject *broken(PyObject *self) {
    PyErr_SetString(PyExc_ValueError, "bad scalar");
    return NULL;
}
static PyObject *wrong(PyObject *self) {
    return PyUnicode_FromString("not an integer");
}
static PyNumberMethods slots[] = {
    {.nb_int = wide, .nb_float = real_value, .nb_index = index_value},
    {.nb_index = index_value},
    {.nb_int = broken, .nb_float = broken, .nb_index = index_value},
    {.nb_int = wrong, .nb_float = wrong},
};
static PyTypeObject types[4] = {
    {PyVarObject_HEAD_INIT(NULL, 0) .tp_name = "scalars.Wide"},
    {PyVarObject_HEAD_INIT(NULL, 0) .tp_name = "scalars.Index"},
    {PyVarObject_HEAD_INIT(NULL, 0) .tp_name = "scalars.Broken"},
    {PyVarObject_HEAD_INIT(NULL, 0) .tp_name = "scalars.Wrong"},
};
static PyObject *as_double(PyObject *self, PyObject *arg) {
    double result = PyFloat_AsDouble(arg);
    if (PyErr_Occurred()) return NULL;
    return PyFloat_FromDouble(result);
}
static PyMethodDef methods[] = {
    {"as_double", as_double, METH_O, NULL}, {NULL}
};
static PyModuleDef module_def = {
    PyModuleDef_HEAD_INIT, "scalars", NULL, -1, methods
};
PyMODINIT_FUNC PyInit_scalars(void) {
    PyObject *m = PyModule_Create(&module_def);
    if (!m) return NULL;
    for (int i = 0; i < 4; ++i) {
        PyTypeObject *t = &types[i];
        t->tp_basicsize = sizeof(PyObject);
        t->tp_flags = Py_TPFLAGS_DEFAULT;
        t->tp_as_number = &slots[i];
        if (PyType_Ready(t) < 0) {
            Py_DECREF(m);
            return NULL;
        }
        PyObject *obj = PyType_GenericAlloc(t, 0);
        if (!obj || PyModule_AddObject(m, t->tp_name + 8, obj) < 0) {
            Py_XDECREF(obj);
            Py_DECREF(m);
            return NULL;
        }
    }
    return m;
}
"""
PROGRAM = """import scalars
print(float(scalars.Wide), float(scalars.Index), scalars.as_double(scalars.Wide))
print([int(x) for x in [scalars.Wide, scalars.Index, scalars.Wide]])
try:
    int(scalars.Broken)
except ValueError as exc:
    print(str(exc))
try:
    int(scalars.Wrong)
except TypeError as exc:
    print(str(exc))
try:
    float(scalars.Broken)
except ValueError as exc:
    print(str(exc))
try:
    float(scalars.Wrong)
except TypeError as exc:
    print(str(exc))
"""
EXPECTED = """-1.25 23.0 -1.25
[1208925819614629174706177, 23, 1208925819614629174706177]
bad scalar
scalars.Wrong.__int__() must return an int, not str
bad scalar
scalars.Wrong.__float__() must return a float, not str
"""


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=None if os.name == "posix" else "requires a POSIX reference compiler")
def test_cpython_scalar_int(tmp_path):
    run_reference(tmp_path, "scalars", EXTENSION, PROGRAM, EXPECTED)


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=NO_SHARED_LINKER)
def test_native_scalar_int(tmp_path, pcc_runtime_archive, monkeypatch):
    run_native(
        tmp_path, "scalars", EXTENSION, PROGRAM, EXPECTED,
        {"_PyType_Ready", "_PyType_GenericAlloc", "_PyLong_FromString", "_PyFloat_AsDouble"},
        pcc_runtime_archive, monkeypatch,
    )
