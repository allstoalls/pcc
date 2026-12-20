"""Python @ and PyNumber_MatrixMultiply share the extension number slot.

https://docs.python.org/3.15/c-api/typeobj.html#c.PyNumberMethods.nb_matrix_multiply
"""

import os

import pytest

from tests.python.capi_extension_probe import NO_SHARED_LINKER, run_native, run_reference


EXTENSION = r"""
#include <Python.h>

static PyTypeObject Matrix;
static PyObject *product(PyObject *left, PyObject *right) {
    if (left == right) return PyLong_FromLong(20);
    if (right == Py_None) {
        PyErr_SetString(PyExc_ValueError, "missing matrix");
        return NULL;
    }
    if (Py_TYPE(left) == &Matrix && !PyLong_Check(right)) Py_RETURN_NOTIMPLEMENTED;
    if (Py_TYPE(left) == &Matrix) return PyLong_FromLong(21);
    return PyLong_FromLong(22);
}
static PyNumberMethods numbers = {.nb_matrix_multiply = product};
static PyTypeObject Matrix = {
    PyVarObject_HEAD_INIT(NULL, 0)
    .tp_name = "matrixslot.Matrix", .tp_basicsize = sizeof(PyObject),
    .tp_flags = Py_TPFLAGS_DEFAULT, .tp_new = PyType_GenericNew,
    .tp_as_number = &numbers,
};
static PyObject *square(PyObject *self, PyObject *arg) {
    return PyNumber_MatrixMultiply(arg, arg);
}
static PyMethodDef methods[] = {
    {"square", square, METH_O, NULL}, {NULL}
};
static PyModuleDef definition = {
    PyModuleDef_HEAD_INIT, "matrixslot", NULL, -1, methods
};
PyMODINIT_FUNC PyInit_matrixslot(void) {
    if (PyType_Ready(&Matrix) < 0) return NULL;
    PyObject *m = PyModule_Create(&definition);
    if (!m) return NULL;
    Py_INCREF(&Matrix);
    if (PyModule_AddObject(m, "Matrix", (PyObject *)&Matrix) < 0) {
        Py_DECREF(&Matrix);
        Py_DECREF(m);
        return NULL;
    }
    return m;
}
"""
PROGRAM = """import matrixslot
class Other:
    def __matmul__(self, other):
        return "python left"
    def __rmatmul__(self, other):
        return "python right"

class Guard:
    def __enter__(self):
        return self
    def __exit__(self, kind, exc, tb):
        print(kind is None)

def check(x):
    with Guard():
        try:
            x @ x
        except FloatingPointError:
            print("unexpected floating point error")
    print(x @ x, x @ 1, 1 @ x, matrixslot.square(x))
    print(Other() @ x, x @ Other())
    try:
        x @ None
    except ValueError as err:
        print(str(err))
check(matrixslot.Matrix())
"""
EXPECTED = "True\n20 21 22 20\npython left python right\nmissing matrix\n"


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=None if os.name == "posix" else "requires a POSIX reference compiler")
def test_cpython_matrix_multiply(tmp_path):
    run_reference(tmp_path, "matrixslot", EXTENSION, PROGRAM, EXPECTED)


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=NO_SHARED_LINKER)
def test_native_matrix_multiply(tmp_path, pcc_runtime_archive, monkeypatch):
    run_native(
        tmp_path, "matrixslot", EXTENSION, PROGRAM, EXPECTED,
        {"_PyType_Ready", "_PyNumber_MatrixMultiply"},
        pcc_runtime_archive, monkeypatch,
    )
