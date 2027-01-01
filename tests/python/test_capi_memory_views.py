"""A view of C memory shares it, and follows no copy of it.
https://docs.python.org/3/c-api/memoryview.html#c.PyMemoryView_FromMemory
"""
import os

import pytest

from tests.python.capi_extension_probe import NO_SHARED_LINKER, run_native, run_reference


EXTENSION = r"""
#define PY_SSIZE_T_CLEAN
#include <Python.h>
static char room[64];
static PyObject *view(PyObject *self, PyObject *arg) {
    Py_ssize_t n = PyLong_AsSsize_t(arg);
    return PyMemoryView_FromMemory(room, n, PyBUF_WRITE);
}
static PyObject *fill(PyObject *self, PyObject *arg) {
    char *p; Py_ssize_t n;
    if (PyBytes_AsStringAndSize(arg, &p, &n) < 0) return NULL;
    for (Py_ssize_t i = 0; i < n; ++i) room[i] = p[i];
    Py_RETURN_NONE;
}
static PyMethodDef methods[] = {{"view", view, METH_O, 0}, {"fill", fill, METH_O, 0}, {0}};
static struct PyModuleDef def = {PyModuleDef_HEAD_INIT, "mv", 0, -1, methods};
PyMODINIT_FUNC PyInit_mv(void) { return PyModule_Create(&def); }
"""
PROGRAM = """
import mv
import socket
import ssl
kept = mv.view(20)
mv.fill(b"hello world, a buffer")
print(bytes(kept), len(kept), kept.readonly, kept.nbytes)
bio = ssl.MemoryBIO()
print(bio.write(mv.view(5)), bio.pending, bio.read())
mv.fill(b"HELLO")
print(bio.write(kept[:7]), bio.read())
a, b = socket.socketpair()
a.send(b"0123456789")
print(b.recv_into(kept), bytes(kept))
print(bio.write(mv.view(12)), bio.read(3), bio.read(), bio.read())
kept[2:4] = b"xy"
print(bytes(mv.view(6)))
"""
OUTPUT = """\
b'hello world, a buffe' 20 False 20
5 5 b'hello'
7 b'HELLO w'
10 b'0123456789d, a buffe'
12 b'012' b'3456789d,' b''
b'01xy45'
"""


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=None if os.name == "posix" else "requires a C compiler driver")
def test_cpython_reference(tmp_path):
    run_reference(tmp_path, "mv", EXTENSION, PROGRAM, OUTPUT)


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=NO_SHARED_LINKER)
def test_owned_extension(tmp_path, pcc_runtime_archive, monkeypatch):
    run_native(tmp_path, "mv", EXTENSION, PROGRAM, OUTPUT, {"_PyMemoryView_FromMemory"},
               pcc_runtime_archive, monkeypatch)
