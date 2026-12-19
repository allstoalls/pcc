"""Exception handling state (Python/C API, Exception Handling, Python 3.15)."""
import os

import pytest

from tests.python.capi_extension_probe import NO_SHARED_LINKER, run_native, run_reference


EXTENSION = r"""
#define Py_LIMITED_API 0x030e0000
#include <Python.h>

static PyObject *replace(PyObject *module, PyObject *value) {
    PyErr_SetString(PyExc_RuntimeError, "pending");
    PyErr_SetHandledException(value);
    if (!PyErr_ExceptionMatches(PyExc_RuntimeError)) {
        PyErr_SetString(PyExc_AssertionError, "lost pending error");
        return NULL;
    }
    PyErr_Clear();
    Py_RETURN_NONE;
}

static PyObject *restore(PyObject *module, PyObject *value) {
    PyErr_SetString(PyExc_KeyError, "pending");
    if (value == Py_None) {
        PyErr_SetExcInfo(NULL, NULL, NULL);
    } else {
        PyErr_SetExcInfo(Py_NewRef(PyExc_IndexError), Py_NewRef(value), Py_NewRef(Py_None));
    }
    if (!PyErr_ExceptionMatches(PyExc_KeyError)) {
        PyErr_SetString(PyExc_AssertionError, "changed pending error");
        return NULL;
    }
    PyErr_Clear();
    Py_RETURN_NONE;
}

static PyMethodDef methods[] = {
    {"replace", replace, METH_O, NULL},
    {"restore", restore, METH_O, NULL},
    {NULL, NULL, 0, NULL}};
static PyModuleDef module = {PyModuleDef_HEAD_INIT, "setcaught", NULL, -1, methods};
PyMODINIT_FUNC PyInit_setcaught(void) { return PyModule_Create(&module); }
"""

PROGRAM = """
import setcaught
import sys

def reraises(value):
    try:
        raise
    except BaseException as caught:
        return caught is value

def child(outer, replacement):
    print("inherited", sys.exception() is outer)
    setcaught.restore(replacement)
    yield 1
    print("saved", sys.exception() is replacement)
    try:
        raise LookupError("inner")
    except LookupError:
        setcaught.replace(None)
        print("inherited again", sys.exception() is outer, reraises(outer))
        yield 2
        print("resumed", sys.exception() is outer)
    print("restored", sys.exception() is replacement)
    yield 3

def main():
    old = RuntimeError("before")
    setcaught.replace(old)
    print("outside", sys.exception() is old, reraises(old))
    try:
        raise ValueError("outer")
    except ValueError as outer:
        try:
            raise KeyError("inner")
        except KeyError as inner:
            setcaught.replace(None)
            print("cleared", sys.exception() is None)
            try:
                raise
            except RuntimeError as error:
                print(str(error))
            setcaught.restore(outer)
            print("changed", sys.exception() is outer, sys.exc_info()[0] is ValueError,
                  sys.exc_info()[2] is outer.__traceback__, inner is not outer)
            try:
                raise
            except ValueError as active:
                print("raised", active is outer)
        gen = child(outer, old)
        print(next(gen), sys.exception() is outer)
        print(next(gen), sys.exception() is outer)
        print(next(gen), sys.exception() is outer)
        gen.close()
    print("before", sys.exception() is old)
    try:
        try:
            raise ValueError("original")
        finally:
            setcaught.restore(KeyError("replacement"))
            print("finally", type(sys.exception()) is KeyError)
    except ValueError as error:
        print("propagated", str(error))
    setcaught.restore(None)
    print("empty", sys.exception() is None)

main()
"""
EXPECTED = """outside True True
cleared True
No active exception to reraise
changed True True True True
raised True
inherited True
1 True
saved True
inherited again True True
2 True
resumed True
restored True
3 True
before True
finally True
propagated original
empty True
"""


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=None if os.name == "posix" else "requires a POSIX reference compiler")
def test_cpython_set_handled_exception_reference(tmp_path):
    run_reference(tmp_path, "setcaught", EXTENSION, PROGRAM, EXPECTED)


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=NO_SHARED_LINKER)
def test_native_set_handled_exception_state(tmp_path, pcc_runtime_archive, monkeypatch):
    run_native(tmp_path, "setcaught", EXTENSION, PROGRAM, EXPECTED,
               {"_PyErr_SetHandledException", "_PyErr_SetExcInfo"}, pcc_runtime_archive, monkeypatch)
