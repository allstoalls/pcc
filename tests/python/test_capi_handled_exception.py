"""The caught exception is independent of the pending C error indicator."""
import os

import pytest

from tests.python.capi_extension_probe import NO_SHARED_LINKER, run_native, run_reference


EXTENSION = r"""
#define Py_LIMITED_API 0x030e0000
#include <Python.h>

static PyObject *inspect_handled(PyObject *module, PyObject *expected) {
    PyObject *cls = NULL, *value = NULL, *tb = NULL, *result = NULL;
    PyErr_SetString(PyExc_RuntimeError, "pending");
    PyObject *handled = PyErr_GetHandledException();
    PyErr_GetExcInfo(&cls, &value, &tb);
    int pending = PyErr_ExceptionMatches(PyExc_RuntimeError);
    PyErr_Clear();
    if (pending && handled == value && cls && tb &&
        (expected == Py_None ? !value : expected == value)) {
        result = PyTuple_Pack(3, cls, value ? value : Py_None, tb);
    } else {
        PyErr_SetString(PyExc_AssertionError, "handled or pending exception changed");
    }
    Py_XDECREF(handled);
    Py_XDECREF(cls);
    Py_XDECREF(value);
    Py_XDECREF(tb);
    return result;
}

static PyMethodDef methods[] = {
    {"inspect_handled", inspect_handled, METH_O, NULL},
    {NULL, NULL, 0, NULL}};
static PyModuleDef module = {PyModuleDef_HEAD_INIT, "caughtprobe", NULL, -1, methods};
PyMODINIT_FUNC PyInit_caughtprobe(void) { return PyModule_Create(&module); }
"""

PROGRAM = """
import caughtprobe
import sys

class Custom(Exception):
    pass

def check(exc):
    cls, value, tb = caughtprobe.inspect_handled(exc)
    print(cls is (None if exc is None else type(exc)), value is exc,
          tb is (None if exc is None else exc.__traceback__), sys.exception() is exc)

def main():
    check(None)
    try:
        raise ValueError("outer")
    except ValueError as outer:
        check(outer)
        try:
            raise Custom("inner")
        except Custom as inner:
            check(inner)
            inner.__traceback__ = None
            check(inner)
        check(outer)
    check(None)

main()
"""
EXPECTED = "True True True True\n" * 6


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=None if os.name == "posix" else "requires a POSIX reference compiler")
def test_cpython_handled_exception_reference(tmp_path):
    run_reference(tmp_path, "caughtprobe", EXTENSION, PROGRAM, EXPECTED)


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=NO_SHARED_LINKER)
def test_native_handled_exception_state(tmp_path, pcc_runtime_archive, monkeypatch):
    run_native(tmp_path, "caughtprobe", EXTENSION, PROGRAM, EXPECTED,
               {"_PyErr_GetHandledException", "_PyErr_GetExcInfo"}, pcc_runtime_archive, monkeypatch)
