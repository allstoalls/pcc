"""tp_dealloc of a heap type still finds its type after the cycle collector cleared the object.

https://docs.python.org/3.15/howto/isolating-extensions.html#garbage-collection-protocol: tp_traverse visits
Py_TYPE(self), and tp_dealloc reads it to free the object and to release the type.
"""
import pytest

from tests.python.capi_extension_probe import NO_SHARED_LINKER, run_native, run_reference


EXTENSION = r"""
#include <Python.h>

typedef struct { PyObject_HEAD PyObject *other; } Node;
static int ended, typed;

static int traverse(PyObject *self, visitproc visit, void *arg) {
    Py_VISIT(Py_TYPE(self));
    Py_VISIT(((Node *)self)->other);
    return 0;
}
static int clear(PyObject *self) { Py_CLEAR(((Node *)self)->other); return 0; }
static void dealloc(PyObject *self) {
    PyTypeObject *type = Py_TYPE(self);
    ended++;
    PyObject_GC_UnTrack(self);
    if (type && PyType_HasFeature(type, Py_TPFLAGS_HEAPTYPE) && PyType_IS_GC(type)) typed++;
    clear(self);
    PyObject_GC_Del(self);
    Py_XDECREF(type);
}
static PyObject *set_other(PyObject *self, PyObject *other) {
    Py_XSETREF(((Node *)self)->other, Py_NewRef(other));
    Py_RETURN_NONE;
}
static PyMethodDef methods[] = {{"link", set_other, METH_O, NULL}, {NULL, NULL, 0, NULL}};
static PyType_Slot slots[] = {
    {Py_tp_traverse, traverse}, {Py_tp_clear, clear}, {Py_tp_dealloc, dealloc}, {Py_tp_methods, methods}, {0, NULL}
};
static PyType_Spec spec = {
    "nodes.Node", sizeof(Node), 0, Py_TPFLAGS_DEFAULT | Py_TPFLAGS_HAVE_GC | Py_TPFLAGS_BASETYPE, slots
};
static PyObject *counts(PyObject *self, PyObject *ignored) {
    PyObject *result = Py_BuildValue("ii", ended, typed);
    ended = typed = 0;
    return result;
}
static PyMethodDef functions[] = {{"counts", counts, METH_NOARGS, NULL}, {NULL, NULL, 0, NULL}};
static PyModuleDef module = {PyModuleDef_HEAD_INIT, "nodes", NULL, 0, functions};
PyMODINIT_FUNC PyInit_nodes(void) {
    PyObject *m = PyModule_Create(&module);
    if (!m) return NULL;
    PyObject *type = PyType_FromModuleAndSpec(m, &spec, NULL);
    if (!type || PyModule_AddObject(m, "Node", type) < 0) { Py_XDECREF(type); Py_DECREF(m); return NULL; }
    return m;
}
"""
PROGRAM = """
import gc
from nodes import Node, counts

gc.disable()


def pairs(count):
    for _ in range(count):
        a = Node()
        b = Node()
        a.link(b)
        b.link(a)


def own(count):
    for _ in range(count):
        a = Node()
        a.link([a, {'self': a}])


print(counts())
for _ in range(3):
    pairs(50)
    print(counts(), end=' ')
    gc.collect()
    print(counts())
own(20)
gc.collect()
print(counts())
Node()
Node().link(None)
print(counts(), Node.__name__, type(Node()) is Node, isinstance(Node(), Node))
kept = Node()
kept.link(kept)
gc.collect()
print(counts(), kept.link([]), [type(one).__name__ for one in gc.get_referents(kept)])
kept.link(None)
del kept
print(counts())


class Named(Node):
    def __init__(self, name):
        self.name = name
        self.link(self)


for name in 'abc':
    Named(name)
gc.collect()
print(counts(), Named('d').name)
"""
EXPECTED = '''(0, 0)
(0, 0) (100, 100)
(0, 0) (100, 100)
(0, 0) (100, 100)
(20, 20)
(2, 2) Node True True
(2, 2) None ['type', 'list']
(1, 1)
(3, 3) d
'''


@pytest.mark.integration
def test_cpython_reference(tmp_path):
    run_reference(tmp_path, "nodes", EXTENSION, PROGRAM, EXPECTED)


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=NO_SHARED_LINKER)
def test_owned_extension(tmp_path, pcc_runtime_archive, monkeypatch):
    run_native(tmp_path, "nodes", EXTENSION, PROGRAM, EXPECTED,
               {"_PyType_FromModuleAndSpec", "_pcc_capi_visit_slot"}, pcc_runtime_archive, monkeypatch)
