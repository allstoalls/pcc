"""Every PyLong_As* and PyFloat_AsDouble conversion and its errors, against CPython."""
import os
from pathlib import Path

import pytest

from tests.python.capi_extension_probe import NO_SHARED_LINKER, run_native, run_reference


EXTENSION = r"""
#include <Python.h>

#define SIGNED(name, type) \
    static PyObject *name(PyObject *self, PyObject *value) { \
        type result = PyLong_##name(value); \
        if (result == (type)-1 && PyErr_Occurred()) return NULL; \
        return PyLong_FromLongLong(result); \
    }
#define UNSIGNED(name, type) \
    static PyObject *name(PyObject *self, PyObject *value) { \
        type result = PyLong_##name(value); \
        if (result == (type)-1 && PyErr_Occurred()) return NULL; \
        return PyLong_FromUnsignedLongLong(result); \
    }
#define OVERFLOWS(name, type) \
    static PyObject *name(PyObject *self, PyObject *value) { \
        int overflow = 7; \
        type result = PyLong_##name(value, &overflow); \
        if (result == -1 && PyErr_Occurred()) return NULL; \
        return Py_BuildValue("Li", (long long)result, overflow); \
    }

SIGNED(AsInt, int)
SIGNED(AsLong, long)
SIGNED(AsLongLong, long long)
SIGNED(AsSsize_t, Py_ssize_t)
UNSIGNED(AsUnsignedLong, unsigned long)
UNSIGNED(AsUnsignedLongLong, unsigned long long)
UNSIGNED(AsSize_t, size_t)
UNSIGNED(AsUnsignedLongLongMask, unsigned long long)
OVERFLOWS(AsLongAndOverflow, long)
OVERFLOWS(AsLongLongAndOverflow, long long)

static PyObject *AsDouble(PyObject *self, PyObject *value) {
    double result = PyLong_AsDouble(value);
    if (result == -1.0 && PyErr_Occurred()) return NULL;
    return PyFloat_FromDouble(result);
}

static PyObject *FloatAsDouble(PyObject *self, PyObject *value) {
    double result = PyFloat_AsDouble(value);
    if (result == -1.0 && PyErr_Occurred()) return NULL;
    return PyFloat_FromDouble(result);
}

static PyObject *FromDouble(PyObject *self, PyObject *value) {
    return PyLong_FromDouble(PyFloat_AS_DOUBLE(value));
}

static PyObject *Index(PyObject *self, PyObject *value) {
    return PyNumber_Index(value);
}

static PyObject *Long(PyObject *self, PyObject *value) {
    return PyNumber_Long(value);
}

static PyObject *Float(PyObject *self, PyObject *value) {
    return PyNumber_Float(value);
}

static PyMethodDef methods[] = {
    {"AsInt", AsInt, METH_O, ""},
    {"AsLong", AsLong, METH_O, ""},
    {"AsLongLong", AsLongLong, METH_O, ""},
    {"AsSsize_t", AsSsize_t, METH_O, ""},
    {"AsUnsignedLong", AsUnsignedLong, METH_O, ""},
    {"AsUnsignedLongLong", AsUnsignedLongLong, METH_O, ""},
    {"AsSize_t", AsSize_t, METH_O, ""},
    {"AsUnsignedLongLongMask", AsUnsignedLongLongMask, METH_O, ""},
    {"AsLongAndOverflow", AsLongAndOverflow, METH_O, ""},
    {"AsLongLongAndOverflow", AsLongLongAndOverflow, METH_O, ""},
    {"AsDouble", AsDouble, METH_O, ""},
    {"FloatAsDouble", FloatAsDouble, METH_O, ""},
    {"FromDouble", FromDouble, METH_O, ""},
    {"Index", Index, METH_O, ""},
    {"Long", Long, METH_O, ""},
    {"Float", Float, METH_O, ""},
    {NULL, NULL, 0, NULL},
};
static struct PyModuleDef module = {PyModuleDef_HEAD_INIT, "numberprobe", "", -1, methods};
PyMODINIT_FUNC PyInit_numberprobe(void) { return PyModule_Create(&module); }
"""

PROGRAM = """
import numberprobe


class Seven:
    def __index__(self):
        return 7


class Bad:
    def __index__(self):
        return "x"

    def __float__(self):
        return "y"


class Failing:
    def __index__(self):
        raise KeyError("index")

    def __float__(self):
        raise KeyError("float")


class Half:
    def __float__(self):
        return 0.5


class Own(int):
    pass


class Real(float):
    pass


NAMES = ["AsInt", "AsLong", "AsLongLong", "AsSsize_t", "AsUnsignedLong", "AsUnsignedLongLong", "AsSize_t",
         "AsUnsignedLongLongMask", "AsLongAndOverflow", "AsLongLongAndOverflow", "AsDouble", "FloatAsDouble", "Index", "Long", "Float"]
VALUES = [0, -1, True, 5, -7, 2**31, -(2**31), 2**62, 2**63 - 1, 2**63, -(2**63), -(2**63) - 1, 2**64 - 1, 2**64, 2**70,
          -(2**70), 10**400, Own(9), Real(2.5), 1.5, 1e30, "a", " 12 ", "1e3", None, b"1", [1], Seven(), Bad(), Failing(), Half()]


def show(name, value):
    try:
        return repr(getattr(numberprobe, name)(value))
    except Exception as error:
        return type(error).__name__ + ": " + str(error)


for name in NAMES:
    for value in VALUES:
        print(name, type(value).__name__, show(name, value))
for number in (0.0, -2.9, 2.0**40 + 0.5, -(2.0**63), 2.0**63, 1e30, -1e300, float("inf"), float("-inf"), float("nan")):
    print(number, show("FromDouble", number))
"""


OUTPUT = (Path(__file__).parent / "capi_number_conversions.txt").read_text()


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=None if os.name == "posix" else "requires a C compiler driver")
def test_cpython_reference(tmp_path):
    run_reference(tmp_path, "numberprobe", EXTENSION, PROGRAM, OUTPUT)


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=NO_SHARED_LINKER)
def test_owned_extension(tmp_path, pcc_runtime_archive, monkeypatch):
    run_native(tmp_path, "numberprobe", EXTENSION, PROGRAM, OUTPUT, {"_PyLong_AsLong"}, pcc_runtime_archive, monkeypatch)
