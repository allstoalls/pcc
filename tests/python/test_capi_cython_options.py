"""Cython's module initialization and keyword argument helpers.

https://docs.python.org/3.15/c-api/dict.html#c.PyDict_Update
https://docs.python.org/3.15/c-api/arg.html#c.PyArg_ValidateKeywordArguments
https://docs.python.org/3.15/c-api/interp.html#c.PyInterpreterState_GetID
"""
import os

import pytest

from tests.python.capi_extension_probe import NO_SHARED_LINKER, run_native, run_reference

EXTENSION = r"""
#define Py_LIMITED_API 0x030e0000
#include <Python.h>

static PyObject *identity(PyObject *module, PyObject *args) {
    PyInterpreterState *first = PyInterpreterState_Get();
    PY_INT64_T identity = PyInterpreterState_GetID(first);
    if (identity < 0) return NULL;
    return PyLong_FromLong(first == PyInterpreterState_Get() &&
        identity == PyInterpreterState_GetID(PyInterpreterState_Get()));
}
static PyObject *update(PyObject *module, PyObject *args) {
    PyObject *target, *source;
    if (!PyArg_ParseTuple(args, "OO", &target, &source)) return NULL;
    if (PyDict_Update(target, source) < 0) return NULL;
    if (!PyArg_ValidateKeywordArguments(target)) return NULL;
    Py_INCREF(target);
    return target;
}
static PyMethodDef methods[] = {
    {"identity", identity, METH_NOARGS, NULL},
    {"update", update, METH_VARARGS, NULL},
    {NULL, NULL, 0, NULL}};
static PyModuleDef module = {PyModuleDef_HEAD_INIT, "cyoptions", NULL, -1, methods};
PyMODINIT_FUNC PyInit_cyoptions(void) { return PyModule_Create(&module); }
"""
PROGRAM = """
import cyoptions
import gc

class Mapping:
    def keys(self):
        gc.collect()
        return ["one", "two"]

    def __getitem__(self, key):
        gc.collect()
        return len(key)

class Broken:
    def keys(self):
        raise ValueError("keys")

class Word(str):
    pass

result = {"one": 0}
print(cyoptions.identity(), cyoptions.update(result, {"one": 1}) is result, result["one"])
print(cyoptions.update(result, Mapping()) is result, result["one"], result["two"])
print(cyoptions.update({}, {Word("name"): 42})["name"])
class Displaced:
    def __del__(self):
        options["later"] = 99

options = {"first": 1, "later": 2}
target = {"first": Displaced()}
print(cyoptions.update(target, options)["later"])

for value in ([("key", 1)], Broken(), {4: "bad"}):
    try:
        cyoptions.update({}, value)
    except Exception as error:
        print(type(error).__name__, str(error))
"""
EXPECTED = """1 True 1
True 3 3
42
99
AttributeError 'list' object has no attribute 'keys'
ValueError keys
TypeError keywords must be strings
"""


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=None if os.name == "posix" else "requires a POSIX reference compiler")
def test_cpython_option_helpers(tmp_path):
    run_reference(tmp_path, "cyoptions", EXTENSION, PROGRAM, EXPECTED)


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=NO_SHARED_LINKER)
def test_native_option_helpers(tmp_path, pcc_runtime_archive, monkeypatch):
    run_native(tmp_path, "cyoptions", EXTENSION, PROGRAM, EXPECTED,
               {"_PyDict_Update", "_PyArg_ValidateKeywordArguments",
                "_PyInterpreterState_Get", "_PyInterpreterState_GetID"},
               pcc_runtime_archive, monkeypatch)
