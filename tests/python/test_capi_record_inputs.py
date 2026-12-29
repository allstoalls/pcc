"""Tuple slots, recursive repr and Unicode writing as used by recordobj.c.

https://docs.python.org/3/c-api/tuple.html
https://docs.python.org/3/c-api/unicode.html#unicode-writer
"""

import os

import pytest

from tests.python.capi_extension_probe import NO_SHARED_LINKER, run_native, run_reference


EXTENSION = r"""
#include <Python.h>
static PyObject *render(PyObject *self, PyObject *args) {
    int i = 0;
    PyObject *const *slots = &PyTuple_GET_ITEM(args, i++);
    if (i != 1 || slots[1] != PyTuple_GetItem(args, 1)) return PyLong_FromLong(-1);
    if (Py_ReprEnter(args) != 0) return NULL;
    if (Py_ReprEnter(args) != 1) return PyLong_FromLong(-2);
    Py_ReprLeave(args);
    if (Py_ReprEnter(args) != 0) return PyLong_FromLong(-3);
    Py_ReprLeave(args);
    PyUnicodeWriter *writer = PyUnicodeWriter_Create(1);
    if (!writer) return NULL;
    if (PyUnicodeWriter_Format(writer, "<%s ", PyUnicode_AsUTF8(slots[0])) < 0 ||
        PyUnicodeWriter_WriteRepr(writer, slots[1]) < 0 ||
        PyUnicodeWriter_WriteChar(writer, '>') < 0) {
        PyUnicodeWriter_Discard(writer);
        return NULL;
    }
    return PyUnicodeWriter_Finish(writer);
}
static PyMethodDef methods[] = {
    {"render", render, METH_VARARGS, NULL}, {NULL, NULL, 0, NULL}
};
static PyModuleDef module = {PyModuleDef_HEAD_INIT, "fields", NULL, -1, methods};
PyMODINIT_FUNC PyInit_fields(void) { return PyModule_Create(&module); }
"""
PROGRAM = """
import fields
print(fields.render('Record', 'value'))
name = 'x' * 4096
print(fields.render(name, 15) == '<' + name + ' 15>')
"""
OUTPUT = "<Record 'value'>\nTrue\n"


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=None if os.name == "posix" else "requires a POSIX reference compiler")
def test_cpython_reference(tmp_path):
    run_reference(tmp_path, "fields", EXTENSION, PROGRAM, OUTPUT)


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=NO_SHARED_LINKER)
def test_owned_extension(tmp_path, pcc_runtime_archive, monkeypatch):
    run_native(tmp_path, "fields", EXTENSION, PROGRAM, OUTPUT,
               {"__PyTuple_Items", "_Py_ReprEnter", "_Py_ReprLeave",
                "_PyUnicodeWriter_Format", "_PyUnicodeWriter_WriteRepr"},
               pcc_runtime_archive, monkeypatch)
