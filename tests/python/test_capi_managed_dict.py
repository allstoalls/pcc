"""https://docs.python.org/3/c-api/typeobj.html#c.Py_TPFLAGS_MANAGED_DICT

The extension owns the dictionary traversal. The collector needs its real
slot, and the extension must still see its C fields in its destructor.
"""
import os

import pytest

from tests.python.capi_extension_probe import NO_EXTENSION_LOADER, run_native, run_reference


EXTENSION = r"""
#include <Python.h>
typedef struct { PyObject_HEAD long marker; } Node;
static int ended;
static int traverse(PyObject *self, visitproc visit, void *arg) {
    int status = PyObject_VisitManagedDict(self, visit, arg);
    if (status) return status;
    Py_VISIT(Py_TYPE(self));
    return 0;
}
static int clear(PyObject *self) {
    PyObject_ClearManagedDict(self);
    return 0;
}
static void dealloc(PyObject *self) {
    PyTypeObject *type = Py_TYPE(self);
    PyObject_GC_UnTrack(self);
    clear(self);
    ended += ((Node *)self)->marker == 42 ? 1 : 1000;
    PyObject_GC_Del(self);
    Py_DECREF(type);
}
static int stop(PyObject *value, void *arg) { return 23; }
static PyObject *probe(PyObject *self, PyObject *ignored) {
    ((Node *)self)->marker = 42;
    return PyLong_FromLong(PyObject_VisitManagedDict(self, stop, NULL));
}
static PyObject *reset(PyObject *self, PyObject *ignored) {
    clear(self);
    clear(self);
    Py_RETURN_NONE;
}
static PyObject *count(PyObject *self, PyObject *ignored) { return PyLong_FromLong(ended); }
static PyObject *is_property(PyObject *self, PyObject *arg) {
    return PyBool_FromLong(Py_TYPE(arg) == &PyProperty_Type);
}
static PyObject *dictionary(PyObject *self, PyObject *arg) {
    PyObject **slot = _PyObject_GetDictPtr(arg);
    if (slot && *slot) return Py_NewRef(*slot);
    if (PyErr_Occurred()) return NULL;
    Py_RETURN_NONE;
}
static PyMethodDef methods[] = {
    {"probe", probe, METH_NOARGS, NULL}, {"reset", reset, METH_NOARGS, NULL},
    {NULL, NULL, 0, NULL}
};
static PyGetSetDef dictionary_access[] = {
    {"__dict__", PyObject_GenericGetDict, PyObject_GenericSetDict, NULL, NULL},
    {NULL, NULL, NULL, NULL, NULL}
};
static PyType_Slot slots[] = {
    {Py_tp_new, PyType_GenericNew}, {Py_tp_traverse, traverse}, {Py_tp_clear, clear},
    {Py_tp_dealloc, dealloc}, {Py_tp_methods, methods}, {Py_tp_getset, dictionary_access}, {0, NULL}
};
static PyType_Spec spec = {
    "managed.Node", sizeof(Node), 0,
    Py_TPFLAGS_DEFAULT | Py_TPFLAGS_HAVE_GC | Py_TPFLAGS_BASETYPE | Py_TPFLAGS_MANAGED_DICT, slots
};
static PyObject *class_get(PyObject *self, PyObject *obj, PyObject *cls) {
    return PyProperty_Type.tp_descr_get(self, cls, cls);
}
static int class_set(PyObject *self, PyObject *obj, PyObject *value) {
    return PyProperty_Type.tp_descr_set(self, (PyObject *)Py_TYPE(obj), value);
}
static PyType_Slot class_slots[] = {
    {Py_tp_descr_get, class_get}, {Py_tp_descr_set, class_set}, {0, NULL}
};
static PyType_Spec class_spec = {
    "managed.ClassProperty", 0, 0, Py_TPFLAGS_DEFAULT, class_slots
};
static PyMethodDef functions[] = {
    {"count", count, METH_NOARGS, NULL}, {"is_property", is_property, METH_O, NULL},
    {"dictionary", dictionary, METH_O, NULL},
    {NULL, NULL, 0, NULL}
};
static PyModuleDef module = {PyModuleDef_HEAD_INIT, "managed", NULL, 0, functions};
PyMODINIT_FUNC PyInit_managed(void) {
    if (!PyType_Type.tp_alloc || !PyType_Type.tp_free) {
        return PyErr_Format(PyExc_RuntimeError, "metatype allocation slots missing at import");
    }
    PyHeapTypeObject *heap = (PyHeapTypeObject *)PyType_Type.tp_alloc(&PyType_Type, 0);
    if (!heap) return NULL;
    PyTypeObject *direct = &heap->ht_type;
    heap->ht_name = PyUnicode_FromString("Direct");
    if (!heap->ht_name) { Py_DECREF(direct); return NULL; }
    heap->ht_qualname = Py_NewRef(heap->ht_name);
    direct->tp_name = "managed.Direct";
    direct->tp_flags = Py_TPFLAGS_DEFAULT | Py_TPFLAGS_HEAPTYPE | Py_TPFLAGS_BASETYPE;
    direct->tp_basicsize = sizeof(PyObject);
    direct->tp_base = (PyTypeObject *)Py_NewRef((PyObject *)&PyBaseObject_Type);
    if (PyType_Ready(direct) < 0) { Py_DECREF(direct); return NULL; }
    PyObject *m = PyModule_Create(&module);
    if (!m || PyModule_AddObject(m, "Direct", (PyObject *)direct) < 0) {
        Py_DECREF(direct);
        Py_XDECREF(m);
        return NULL;
    }
    PyObject *sub = PyType_FromSpecWithBases(&class_spec, (PyObject *)&PyProperty_Type);
    if (!sub || PyModule_AddObject(m, "ClassProperty", sub) < 0) {
        Py_XDECREF(sub);
        Py_DECREF(m);
        return NULL;
    }
    PyObject *type = PyType_FromModuleAndSpec(m, &spec, NULL);
    if (!type || PyModule_AddObject(m, "Node", type) < 0) {
        Py_XDECREF(type);
        Py_DECREF(m);
        return NULL;
    }
    return m;
}
"""

PROGRAM = """import gc, managed, weakref
assert managed.__spec__.name == 'managed' and managed.__spec__.origin == managed.__file__
assert type(managed.Direct) is type
assert managed.Direct.__name__ == "Direct"
assert type(managed.Direct()) is managed.Direct
assert weakref.ref(managed.Direct)() is managed.Direct
assert weakref.ref(managed.Node)() is managed.Node
try:
    weakref.ref(None)
except TypeError:
    pass
else:
    raise AssertionError("None must not accept weak references")
assert managed.is_property(property(len)) and not managed.is_property(len)
def write(cls, value):
    cls.number = value
class Record:
    number = 12
    current = managed.ClassProperty(lambda cls: cls.number, write, None, "")
record = Record()
assert Record.current == record.current == 12
record.current = 42
assert Record.number == Record.current == 42
try:
    del record.current
except AttributeError:
    pass
else:
    raise AssertionError("missing property deleter accepted")
assert managed.dictionary(42) is None
class Plain:
    pass
obj = Plain()
obj.name = 42
assert managed.dictionary(obj)['name'] == 42
assert managed.dictionary(obj) is obj.__dict__
def exercise(cls):
    node = cls()
    node.probe()
    node.label = 3
    assert node.__dict__['label'] == 3 and node.probe() == 23
    replaced = {'label': 11}
    node.__dict__ = replaced
    assert node.label == 11 and node.__dict__ is replaced
    assert managed.dictionary(node) is replaced
    node.reset()
    assert node.__dict__ == {} and replaced == {'label': 11}
    node.cycle = node
class Derived(managed.Node):
    pass
exercise(managed.Node)
exercise(Derived)
gc.collect()
assert managed.count() == 2
print('managed passed')
"""


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=None if os.name == "posix" else "requires a POSIX reference compiler")
def test_reference(tmp_path):
    run_reference(tmp_path, "managed", EXTENSION, PROGRAM, "managed passed\n")


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=NO_EXTENSION_LOADER)
def test_owned(tmp_path, pcc_runtime_archive, monkeypatch):
    run_native(tmp_path, "managed", EXTENSION, PROGRAM, "managed passed\n",
               {"_PyObject_VisitManagedDict", "_PyObject_ClearManagedDict", "__PyProperty_TypeToken",
                "__PyObject_GetDictPtr"},
               pcc_runtime_archive, monkeypatch)
