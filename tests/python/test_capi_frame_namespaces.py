"""https://docs.python.org/3/c-api/reflection.html
https://docs.python.org/3/c-api/import.html#c.PyImport_ReloadModule
"""
import os

import pytest

from tests.python.capi_extension_probe import NO_EXTENSION_LOADER, run_native, run_reference


EXTENSION = r"""
#include <Python.h>
static PyObject *namespaces(PyObject *self, PyObject *unused) {
    PyObject *g = PyEval_GetFrameGlobals();
    PyObject *l = PyEval_GetFrameLocals();
    PyObject *b = PyEval_GetFrameBuiltins();
    PyObject *result = (g && l && b) ? PyTuple_Pack(3, g, l, b) : NULL;
    Py_XDECREF(g);
    Py_XDECREF(l);
    Py_XDECREF(b);
    return result;
}
static PyObject *varnames(PyObject *self, PyObject *code) {
    return PyCode_GetVarnames((PyCodeObject *)code);
}
static PyObject *again(PyObject *self, PyObject *module) {
    return PyImport_ReloadModule(module);
}
static PyMethodDef methods[] = {
    {"namespaces", namespaces, METH_NOARGS, NULL},
    {"varnames", varnames, METH_O, NULL},
    {"again", again, METH_O, NULL},
    {NULL, NULL, 0, NULL}
};
static PyModuleDef module = {PyModuleDef_HEAD_INIT, "frameapi", NULL, -1, methods};
PyMODINIT_FUNC PyInit_frameapi(void) { return PyModule_Create(&module); }
"""

PROGRAM = r"""import frameapi
marker = 42
g, l, b = frameapi.namespaces()
assert g is l and g['marker'] == marker
assert b['len']([1, 2, 3]) == 3
def pair(first, second):
    return first, second
assert frameapi.varnames(pair.__code__) == ('first', 'second')
override = {'frameapi': frameapi, '__builtins__': {'marker': marker}}
exec('def show(item): return frameapi.namespaces()\nresult = show(9)', override)
g, l, b = override['result']
assert g is override and l['item'] == 9 and b is override['__builtins__']
try:
    frameapi.again(42)
except TypeError:
    pass
else:
    raise AssertionError('reload accepted a number')
print('frames passed')
"""


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=None if os.name == "posix" else "requires a POSIX reference compiler")
def test_reference(tmp_path):
    run_reference(tmp_path, "frameapi", EXTENSION, PROGRAM, "frames passed\n")


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=NO_EXTENSION_LOADER)
def test_owned(tmp_path, pcc_runtime_archive, monkeypatch):
    run_native(tmp_path, "frameapi", EXTENSION, PROGRAM, "frames passed\n",
               {"_PyEval_GetFrameGlobals", "_PyEval_GetFrameLocals", "_PyEval_GetFrameBuiltins",
                "_PyCode_GetVarnames", "_PyImport_ReloadModule"}, pcc_runtime_archive, monkeypatch)
