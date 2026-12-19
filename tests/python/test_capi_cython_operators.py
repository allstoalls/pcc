"""Number and decoding calls in NumPy's Cython-generated random modules.

https://docs.python.org/3.15/c-api/number.html
https://docs.python.org/3.15/c-api/unicode.html#ascii-codecs
https://docs.python.org/3.15/c-api/unicode.html#latin-1-codecs
"""
import os

import pytest

from tests.python.capi_extension_probe import NO_SHARED_LINKER, run_native, run_reference


EXTENSION = r"""
#define Py_LIMITED_API 0x030e0000
#include <Python.h>

static PyObject *apply(PyObject *module, PyObject *args) {
    int op;
    PyObject *left, *right;
    if (!PyArg_ParseTuple(args, "iOO", &op, &left, &right)) return NULL;
    switch (op) {
    case 0: return PyNumber_InPlaceAdd(left, right);
    case 1: return PyNumber_InPlaceMultiply(left, right);
    case 2: return PyNumber_InPlaceTrueDivide(left, right);
    case 3: return PyNumber_InPlaceFloorDivide(left, right);
    case 4: return PyNumber_InPlaceRshift(left, right);
    case 6: return PyNumber_InPlaceSubtract(left, right);
    default: return PyNumber_MatrixMultiply(left, right);
    }
}
static PyObject *decode(PyObject *module, PyObject *args) {
    int op;
    static const char data[] = {'A', 0, (char)255, 'B'};
    if (!PyArg_ParseTuple(args, "i", &op)) return NULL;
    switch (op) {
    case 0: return PyUnicode_DecodeASCII(data, 2, NULL);
    case 1: return PyUnicode_DecodeLatin1(data, 4, NULL);
    case 2: return PyUnicode_DecodeASCII(data, 4, "ignore");
    case 3: return PyUnicode_DecodeASCII(data, 4, "replace");
    case 4: return PyUnicode_Decode(data, 4, "latin1", NULL);
    default: return PyUnicode_DecodeASCII(data, 4, NULL);
    }
}
static PyMethodDef methods[] = {
    {"apply", apply, METH_VARARGS, NULL}, {"decode", decode, METH_VARARGS, NULL},
    {NULL, NULL, 0, NULL}};
static PyModuleDef module = {PyModuleDef_HEAD_INIT, "cyops", NULL, -1, methods};
PyMODINIT_FUNC PyInit_cyops(void) { return PyModule_Create(&module); }
"""
PROGRAM = """
import cyops
import gc

class Left:
    def __iadd__(self, value):
        self.value = value
        return self

    def __imul__(self, value):
        return NotImplemented

    def __isub__(self, value):
        self.value -= value
        return self

    def __mul__(self, value):
        return value + 3

class Right:
    def __rmatmul__(self, value):
        return value + 1

    def __rsub__(self, value):
        return value - 3

a = [2]
print(cyops.apply(0, a, [4]) is a, cyops.apply(1, a, 2) is a, a)
left = Left()
print(cyops.apply(0, left, 8) is left, left.value, cyops.apply(1, left, 10))
print(cyops.apply(2, 11, 2), cyops.apply(3, -11, 2), cyops.apply(4, -9, 2))
print(cyops.apply(5, 14, Right()))
gc.collect()
print(a, left.value)
print(cyops.apply(6, 11, 15), cyops.apply(6, 7, Right()))
print(cyops.apply(6, left, 3) is left, left.value)
items = {1, 2, 3}
print(cyops.apply(6, items, {2, 3}) is items, items)
try:
    cyops.apply(6, "a", "b")
except TypeError:
    print("unsupported")
for op in range(6):
    try:
        print([ord(c) for c in cyops.decode(op)])
    except UnicodeDecodeError as exc:
        print(exc.encoding, exc.start, exc.end)
"""
EXPECTED = """True True [2, 4, 2, 4]
True 8 13
5.5 -6 -3
15
[2, 4, 2, 4] 8
-4 4
True 5
True {1}
unsupported
[65, 0]
[65, 0, 255, 66]
[65, 0, 66]
[65, 0, 65533, 66]
[65, 0, 255, 66]
ascii 2 3
"""


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=None if os.name == "posix" else "requires a POSIX reference compiler")
def test_cpython_operator_helpers(tmp_path):
    run_reference(tmp_path, "cyops", EXTENSION, PROGRAM, EXPECTED)


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=NO_SHARED_LINKER)
def test_native_operator_helpers(tmp_path, pcc_runtime_archive, monkeypatch):
    run_native(tmp_path, "cyops", EXTENSION, PROGRAM, EXPECTED,
               {"_PyNumber_InPlaceAdd", "_PyNumber_InPlaceSubtract", "_PyNumber_InPlaceMultiply",
                "_PyNumber_InPlaceTrueDivide",
                "_PyNumber_InPlaceFloorDivide", "_PyNumber_InPlaceRshift", "_PyNumber_MatrixMultiply",
                "_PyUnicode_DecodeASCII", "_PyUnicode_DecodeLatin1"}, pcc_runtime_archive, monkeypatch)
