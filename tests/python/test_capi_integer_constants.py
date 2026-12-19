"""Consecutive base-32 integers in a generated Cython number table.

https://docs.python.org/3.15/c-api/long.html#c.PyLong_FromString
"""
import os

import pytest

from tests.python.capi_extension_probe import NO_SHARED_LINKER, run_native, run_reference


EXTENSION = r"""
#define Py_LIMITED_API 0x030e0000
#include <Python.h>

static PyObject *numbers(PyObject *self, PyObject *args) {
    const char *s = "g000000000000\0004u6tsrivqafgav7760c1eeri1l";
    PyObject *out = PyTuple_New(2);
    if (!out) return NULL;
    for (int i = 0; i < 2; ++i) {
        char *end = NULL;
        PyObject *value = PyLong_FromString(s, &end, 32);
        if (!value) { Py_DECREF(out); return NULL; }
        PyTuple_SetItem(out, i, value);
        if (end != s + (i ? 26 : 13) || *end) {
            Py_DECREF(out);
            return PyErr_Format(PyExc_RuntimeError, "invalid number table cursor");
        }
        s = end + 1;
    }
    return out;
}
static PyObject *parse(PyObject *self, PyObject *args) {
    const char *s;
    int base;
    if (!PyArg_ParseTuple(args, "si", &s, &base)) return NULL;
    return PyLong_FromString(s, NULL, base);
}
static PyObject *bad(PyObject *self, PyObject *args) {
    char *end = NULL;
    const char *s = " 0x_fc_!";
    PyObject *value = PyLong_FromString(s, &end, 0);
    if (value) return value;
    if (!PyErr_ExceptionMatches(PyExc_ValueError)) return NULL;
    PyErr_Clear();
    return PyLong_FromLong(end - s);
}
static PyMethodDef methods[] = {
    {"numbers", numbers, METH_NOARGS, NULL}, {"parse", parse, METH_VARARGS, NULL},
    {"bad", bad, METH_NOARGS, NULL}, {NULL, NULL, 0, NULL}};
static PyModuleDef module = {PyModuleDef_HEAD_INIT, "cyints", NULL, -1, methods};
PyMODINIT_FUNC PyInit_cyints(void) { return PyModule_Create(&module); }
"""
PROGRAM = """
import cyints
import gc

a, b = cyints.numbers()
gc.collect()
print(a, b)
print(cyints.bad())
for text, base in (("  -0x_FF  ", 0), ("1_000", 10), ("-92233720368547758080", 10),
                   ("Az", 36), (" 0x_0 ", 16), ("123a", 10), ("0_1", 0), ("42", 1)):
    try:
        print(cyints.parse(text, base))
    except ValueError as exc:
        print(type(exc).__name__, str(exc))
"""
EXPECTED = """18446744073709551616 210306068529402873165736369884012333109
6
-255
1000
-92233720368547758080
395
0
ValueError invalid literal for int() with base 10: '123a'
ValueError invalid literal for int() with base 0: '0_1'
ValueError int() arg 2 must be >= 2 and <= 36
"""


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=None if os.name == "posix" else "requires a POSIX reference compiler")
def test_cpython_integer_table(tmp_path):
    run_reference(tmp_path, "cyints", EXTENSION, PROGRAM, EXPECTED)


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=NO_SHARED_LINKER)
def test_native_integer_table(tmp_path, pcc_runtime_archive, monkeypatch):
    run_native(tmp_path, "cyints", EXTENSION, PROGRAM, EXPECTED, {"_PyLong_FromString"},
               pcc_runtime_archive, monkeypatch)
