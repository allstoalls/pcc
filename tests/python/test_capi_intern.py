"""Share equal, live exact strings across sys.intern and the stable Unicode ABI.

https://docs.python.org/3.15/c-api/unicode.html#c.PyUnicode_InternInPlace
"""
import os

import pytest

from tests.python.capi_extension_probe import NO_SHARED_LINKER, run_native, run_reference


EXTENSION = r"""
#define Py_LIMITED_API 0x030e0000
#include <Python.h>

static PyObject *in_place(PyObject *module, PyObject *arg) {
    PyObject *out = Py_NewRef(arg);
    PyErr_SetString(PyExc_ValueError, "pending");
    PyUnicode_InternInPlace(&out);
    if (!PyErr_ExceptionMatches(PyExc_ValueError)) {
        Py_DECREF(out);
        PyErr_SetString(PyExc_AssertionError, "lost pending error");
        return NULL;
    }
    PyErr_Clear();
    return out;
}
static PyObject *from_text(PyObject *module, PyObject *ignored) {
    return PyUnicode_InternFromString("shared-key-12345");
}
static PyObject *owners(PyObject *module, PyObject *ignored) {
    for (int i = 0; i < 128; i++) {
        PyObject *a = PyUnicode_FromString("two temporary owners!");
        PyObject *b = PyUnicode_FromString("two temporary owners!");
        if (!a || !b) {
            Py_XDECREF(a);
            Py_XDECREF(b);
            return NULL;
        }
        PyUnicode_InternInPlace(&a);
        PyUnicode_InternInPlace(&b);
        int pair = a == b && Py_REFCNT(a) == 2;
        Py_DECREF(b);
        int single = Py_REFCNT(a) == 1;
        Py_DECREF(a);
        if (!pair || !single) {
            PyErr_SetString(PyExc_AssertionError, "wrong number of string owners");
            return NULL;
        }
    }
    Py_RETURN_NONE;
}
static PyMethodDef methods[] = {
    {"in_place", in_place, METH_O, NULL},
    {"from_text", from_text, METH_NOARGS, NULL},
    {"owners", owners, METH_NOARGS, NULL},
    {NULL, NULL, 0, NULL}};
static PyModuleDef module = {PyModuleDef_HEAD_INIT, "internprobe", NULL, -1, methods};
PyMODINIT_FUNC PyInit_internprobe(void) { return PyModule_Create(&module); }
"""

PROGRAM = r"""
import gc
import sys
import internprobe

class Label(str):
    pass

def main():
    internprobe.owners()
    first = "".join(["shared-", "key-", "12345"])
    a = internprobe.in_place(first)
    b = internprobe.from_text()
    c = sys.intern("-".join(["shared", "key", "12345"]))
    print(a is b, b is c, a is first)
    gc.collect()
    print(internprobe.in_place("".join(["shared-", "key-12345"])) is a)
    left = sys.intern("".join(["λ", "\0", "left"]))
    right = internprobe.in_place("".join(["λ", "\0", "right"]))
    print(left is not right, left is internprobe.in_place("λ\0left"), right is sys.intern("λ\0right"))
    label = Label(a)
    print(internprobe.in_place(label) is label)
    for value in (label, 42, None):
        try:
            sys.intern(value)
        except TypeError as error:
            print(str(error))
    for index in range(5000):
        text = "ephemeral-" + str(index % 79)
        result = internprobe.in_place(text)
        assert result == text
        assert sys.intern("-".join(["ephemeral", str(index % 79)])) is result
    print(a is internprobe.from_text())

main()
"""
EXPECTED = """True True True
True
True True True
True
can't intern Label
intern() argument must be str, not int
intern() argument must be str, not None
True
"""


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=None if os.name == "posix" else "requires a POSIX reference compiler")
def test_cpython_intern_reference(tmp_path):
    run_reference(tmp_path, "internprobe", EXTENSION, PROGRAM, EXPECTED)


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=NO_SHARED_LINKER)
def test_native_intern(tmp_path, pcc_runtime_archive, monkeypatch):
    run_native(tmp_path, "internprobe", EXTENSION, PROGRAM, EXPECTED,
               {"_PyUnicode_InternInPlace", "_PyUnicode_InternFromString"},
               pcc_runtime_archive, monkeypatch)
