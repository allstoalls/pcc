"""Exception state used by Cython's Limited API error helpers.

https://docs.python.org/3.15/c-api/exceptions.html#c.PyErr_GetRaisedException
https://docs.python.org/3.15/c-api/exceptions.html#c.PyException_SetTraceback
"""
import os

import pytest

from tests.python.capi_extension_probe import NO_SHARED_LINKER, run_native, run_reference

EXTENSION = r"""
#define Py_LIMITED_API 0x030e0000
#include <Python.h>
#include <compile.h>
#include <traceback.h>

static PyObject *exchange(PyObject *module, PyObject *args) {
    PyObject *exc, *tb;
    if (!PyArg_ParseTuple(args, "OO", &exc, &tb)) return NULL;
    if (PyException_SetTraceback(exc, tb) < 0) return NULL;
    PyObject *attached = PyException_GetTraceback(exc);
    if (attached && !PyTraceBack_Check(attached)) {
        Py_DECREF(attached);
        return PyErr_Format(PyExc_RuntimeError, "invalid traceback");
    }
    if (attached == NULL) {
        if (PyErr_Occurred()) return NULL;
        Py_RETURN_NONE;
    }
    return attached;
}

static PyObject *roundtrip(PyObject *module, PyObject *exc) {
    PyObject *cls, *value, *trace;
    Py_INCREF(exc);
    PyErr_SetRaisedException(exc);
    PyErr_Fetch(&cls, &value, &trace);
    if (PyErr_Occurred() || !cls || value != exc || !trace) {
        Py_XDECREF(cls);
        Py_XDECREF(value);
        Py_XDECREF(trace);
        return PyErr_Format(PyExc_RuntimeError, "lost state");
    }
    if (PyException_SetTraceback(value, Py_None) < 0) {
        Py_DECREF(cls);
        Py_DECREF(value);
        Py_DECREF(trace);
        return NULL;
    }
    PyErr_Restore(cls, value, trace);
    return PyErr_GetRaisedException();
}

static PyObject *replace(PyObject *module, PyObject *exc) {
    PyErr_SetString(PyExc_RuntimeError, "displaced");
    Py_INCREF(exc);
    PyErr_SetRaisedException(exc);
    PyObject *saved = PyErr_GetRaisedException();
    if (!saved || PyErr_Occurred()) return NULL;
    PyErr_SetString(PyExc_RuntimeError, "clear");
    PyErr_SetRaisedException(NULL);
    return saved;
}

static PyMethodDef methods[] = {
    {"exchange", exchange, METH_VARARGS, NULL},
    {"roundtrip", roundtrip, METH_O, NULL},
    {"replace", replace, METH_O, NULL},
    {NULL, NULL, 0, NULL}};
static PyModuleDef module = {PyModuleDef_HEAD_INIT, "tbprobe", NULL, -1, methods};
PyMODINIT_FUNC PyInit_tbprobe(void) { return PyModule_Create(&module); }
"""
PROGRAM = """
import tbprobe
def get_trace():
    try:
        raise KeyError("source")
    except KeyError as e:
        return e.__traceback__
tb = get_trace()
exc = ValueError("saved")
print(tbprobe.exchange(exc, tb) is tb, exc.__traceback__ is tb)
print(tbprobe.roundtrip(exc) is exc, exc.__traceback__ is tb)
try:
    tbprobe.exchange(exc, 17)
except TypeError as e:
    print(type(e).__name__, exc.__traceback__ is tb)
print(tbprobe.exchange(exc, None), exc.__traceback__)
class Custom(Exception):
    pass
other = Custom()
print(tbprobe.replace(other) is other, other.__context__ is None)
print(tbprobe.exchange(other, tb) is tb, tbprobe.roundtrip(other) is other)
print(other.__traceback__ is tb)
"""
EXPECTED = """True True
True True
TypeError True
None None
True True
True True
True
"""


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=None if os.name == "posix" else "requires a POSIX reference compiler")
def test_cpython_traceback_reference(tmp_path):
    run_reference(tmp_path, "tbprobe", EXTENSION, PROGRAM, EXPECTED)


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=NO_SHARED_LINKER)
def test_native_traceback_exchange(tmp_path, pcc_runtime_archive, monkeypatch):
    run_native(tmp_path, "tbprobe", EXTENSION, PROGRAM, EXPECTED,
               {"_PyException_GetTraceback", "_PyException_SetTraceback",
                "_PyErr_GetRaisedException", "_PyErr_SetRaisedException",
                "_PyErr_Fetch", "_PyErr_Restore", "_py_exc_is_traceback"},
               pcc_runtime_archive, monkeypatch)
