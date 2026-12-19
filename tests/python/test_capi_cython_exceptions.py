"""Exception tokens used by generated Cython code.

https://docs.python.org/3.15/c-api/exceptions.html#c.PyErr_Format
https://docs.python.org/3.15/library/exceptions.html#UnboundLocalError
"""

import os

import pytest

from tests.python.capi_extension_probe import NO_SHARED_LINKER, run_native, run_reference


EXTENSION = r"""
#define Py_LIMITED_API 0x030e0000
#include <Python.h>

static PyObject *unbound(PyObject *self, PyObject *args) {
    const char *name;
    if (!PyArg_ParseTuple(args, "s", &name)) return NULL;
    if (PyExc_NameError == PyExc_UnboundLocalError ||
        !PyErr_GivenExceptionMatches(PyExc_UnboundLocalError, PyExc_NameError) ||
        PyErr_GivenExceptionMatches(PyExc_NameError, PyExc_UnboundLocalError)) {
        PyErr_SetString(PyExc_RuntimeError, "invalid exception hierarchy");
        return NULL;
    }
    return PyErr_Format(PyExc_UnboundLocalError,
                        "local variable '%s' referenced before assignment", name);
}

static PyObject *close_generator(PyObject *self, PyObject *value) {
    PyErr_SetObject(PyExc_GeneratorExit, value);
    if (!PyErr_ExceptionMatches(PyExc_GeneratorExit) ||
        !PyErr_ExceptionMatches(PyExc_BaseException) ||
        PyErr_ExceptionMatches(PyExc_Exception)) {
        PyErr_Clear();
        PyErr_SetString(PyExc_RuntimeError, "invalid generator exception hierarchy");
    }
    return NULL;
}

static PyMethodDef methods[] = {
    {"close_generator", close_generator, METH_O, NULL},
    {"unbound", unbound, METH_VARARGS, NULL}, {NULL, NULL, 0, NULL}};
static PyModuleDef module = {PyModuleDef_HEAD_INIT, "cyerrors", NULL, -1, methods};
PyMODINIT_FUNC PyInit_cyerrors(void) { return PyModule_Create(&module); }
"""

PROGRAM = """
import cyerrors
try:
    cyerrors.unbound("item")
except NameError as error:
    print(type(error) is UnboundLocalError, str(error))
try:
    cyerrors.close_generator("done")
except Exception:
    print("incorrect Exception parent")
except GeneratorExit as error:
    print(type(error) is GeneratorExit, error.args)
"""
EXPECTED = "True local variable 'item' referenced before assignment\nTrue ('done',)\n"


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=None if os.name == "posix" else "requires a POSIX reference compiler")
def test_cpython_unbound_local(tmp_path):
    run_reference(tmp_path, "cyerrors", EXTENSION, PROGRAM, EXPECTED)


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=NO_SHARED_LINKER)
def test_native_unbound_local(tmp_path, pcc_runtime_archive, monkeypatch):
    run_native(tmp_path, "cyerrors", EXTENSION, PROGRAM, EXPECTED,
               {"_PyExc_UnboundLocalError", "_PyExc_NameError", "_PyErr_Format",
                "_PyExc_GeneratorExit", "_PyErr_SetObject"},
               pcc_runtime_archive, monkeypatch)
