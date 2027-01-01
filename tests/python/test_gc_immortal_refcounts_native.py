"""GC clears physical singleton references without altering immortal counts."""
import os
import pytest
from tests.python.capi_extension_probe import NO_EXTENSION_LOADER, run_native, run_reference

EXTENSION = r"""
#include <Python.h>
static PyObject *counts(PyObject *self, PyObject *unused) {
    return Py_BuildValue("(nnnnn)", Py_REFCNT(Py_None), Py_REFCNT(Py_True),
                        Py_REFCNT(Py_False), Py_REFCNT(Py_Ellipsis),
                        Py_REFCNT(Py_NotImplemented));
}
static PyMethodDef methods[] = {
    {"counts", counts, METH_NOARGS, NULL}, {NULL, NULL, 0, NULL}
};
static PyModuleDef module = {PyModuleDef_HEAD_INIT, "gcimmortal", NULL, -1, methods};
PyMODINIT_FUNC PyInit_gcimmortal(void) { return PyModule_Create(&module); }
"""

PROGRAM = r"""import gc, weakref, gcimmortal
class Node:
    pass
gc.collect()
before = gcimmortal.counts()
refs = []
for i in range(64):
    node = Node()
    node.ring = node
    node.values = [None, True, False, Ellipsis, NotImplemented] * 16
    refs.append(weakref.ref(node))
del node
gc.collect()
assert all(ref() is None for ref in refs)
assert gcimmortal.counts() == before
print('immortal slot clearing passed')
"""

@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=None if os.name == "posix" else "requires a POSIX reference compiler")
def test_reference(tmp_path):
    run_reference(tmp_path, "gcimmortal", EXTENSION, PROGRAM, "immortal slot clearing passed\n")

@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=NO_EXTENSION_LOADER)
def test_owned(tmp_path, pcc_runtime_archive, monkeypatch):
    run_native(tmp_path, "gcimmortal", EXTENSION, PROGRAM, "immortal slot clearing passed\n",
               {"_Py_BuildValue"}, pcc_runtime_archive, monkeypatch)
