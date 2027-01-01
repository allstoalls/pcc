"""An owned evaluator-frame locals snapshot protects a tracked local after exit."""
import os
import pytest
from tests.python.capi_extension_probe import NO_EXTENSION_LOADER, run_native, run_reference

EXTENSION = r"""
#include <Python.h>
static PyObject *snapshot(PyObject *self, PyObject *unused) {
    return PyEval_GetFrameLocals();
}
static PyMethodDef methods[] = {
    {"snapshot", snapshot, METH_NOARGS, NULL}, {NULL, NULL, 0, NULL}
};
static PyModuleDef module = {PyModuleDef_HEAD_INIT, "gclocals", NULL, -1, methods};
PyMODINIT_FUNC PyInit_gclocals(void) { return PyModule_Create(&module); }
"""

# The evaluator implements a live optimized-locals namespace, unlike the
# compiled ordinary-function frame representation in the covered revision.
EVALUATED = r"""import gc, weakref, gclocals
class Node:
    pass
scope = {'Node': Node, 'weakref': weakref, 'gclocals': gclocals}
exec("def capture():\n    node = Node()\n    node.loop = node\n    ref = weakref.ref(node)\n    return gclocals.snapshot(), ref\nresult = capture()", scope)
snapshot, ref = scope.pop('result')
gc.collect()
assert ref() is snapshot['node']
assert snapshot['node'].loop is snapshot['node']
del snapshot
gc.collect()
assert ref() is None
print('frame locals lifetime passed')
"""

@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=None if os.name == "posix" else "requires a POSIX reference compiler")
def test_evaluated_reference(tmp_path):
    run_reference(tmp_path, "gclocals", EXTENSION, EVALUATED, "frame locals lifetime passed\n")

@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=NO_EXTENSION_LOADER)
def test_evaluated_owned(tmp_path, pcc_runtime_archive, monkeypatch):
    run_native(tmp_path, "gclocals", EXTENSION, EVALUATED, "frame locals lifetime passed\n",
               {"_PyEval_GetFrameLocals"}, pcc_runtime_archive, monkeypatch)
