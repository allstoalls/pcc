"""Public C API types and descriptor slots used by Cython 3.2.

https://docs.python.org/3.15/c-api/type.html#c.PyType_GetSlot
https://docs.python.org/3.15/c-api/type.html#c.PyType_FromMetaclass
https://docs.python.org/3.15/c-api/type.html#c.PyType_GetFullyQualifiedName
https://docs.python.org/3.15/c-api/object.html#c.PyObject_GenericSetDict
https://docs.python.org/3.15/c-api/range.html#c.PyRange_Type
"""
import os

import pytest

from tests.python.capi_extension_probe import NO_SHARED_LINKER, run_native, run_reference

EXTENSION = r"""
#define Py_LIMITED_API 0x030e0000
#include <Python.h>
#include <compile.h>

static PyObject *get(PyObject *self, PyObject *obj, PyObject *cls) {
    Py_INCREF(obj);
    return obj;
}
static int set(PyObject *self, PyObject *obj, PyObject *value) {
    return PyObject_GenericSetDict(obj, value, NULL);
}
static int allocations;
static int legacy_calls;
static void legacy_delete(PyObject *self) {
    ++legacy_calls;
}
typedef PySendResult (*SendSlot)(PyObject *, PyObject *, PyObject **);
static PySendResult forward_value(PyObject *self, PyObject *value, PyObject **result) {
    Py_INCREF(value);
    *result = value;
    return PYGEN_NEXT;
}
static PyObject *allocate(PyTypeObject *type, Py_ssize_t count) {
    ++allocations;
    return PyType_GenericAlloc(type, count);
}
static PyType_Slot slots[] = {
    {Py_tp_alloc, (void *)allocate},
    {Py_tp_del, (void *)legacy_delete},
    {Py_am_send, (void *)forward_value},
    {Py_tp_doc, (void *)PyDoc_STR("descriptor")},
    {Py_tp_descr_get, (void *)get},
    {Py_tp_descr_set, (void *)set},
    {0, NULL}
};
static PyType_Spec spec = {
    "cytypes.Descriptor", sizeof(PyObject), 0, Py_TPFLAGS_DEFAULT, slots
};

static PyObject *check(PyObject *module, PyObject *args) {
    PySendResult sent = PYGEN_NEXT;
    PY_INT64_T version = Py_Version;
    PyCFunctionFast fast = NULL;
    PyCFunctionFastWithKeywords fast_kw = NULL;
    PyCMethod method = NULL;
    if (sent != 1 || PYGEN_ERROR != -1 || PYGEN_RETURN != 0 ||
        Py_eval_input != 258 || version != PY_VERSION_HEX || fast || fast_kw || method)
        return PyErr_Format(PyExc_RuntimeError, "header mismatch");
    PyObject *obj, *value;
    if (!PyArg_ParseTuple(args, "OO", &obj, &value)) return NULL;
    PyObject *type = PyType_FromSpec(&spec);
    if (!type) return NULL;
    descrgetfunc read = (descrgetfunc)PyType_GetSlot((PyTypeObject *)type, Py_tp_descr_get);
    descrsetfunc write = (descrsetfunc)PyType_GetSlot((PyTypeObject *)type, Py_tp_descr_set);
    const char *doc = (const char *)PyType_GetSlot((PyTypeObject *)type, Py_tp_doc);
    allocfunc slot = (allocfunc)PyType_GetSlot((PyTypeObject *)type, Py_tp_alloc);
    SendSlot forward = (SendSlot)PyType_GetSlot((PyTypeObject *)type, Py_am_send);
    destructor legacy = (destructor)PyType_GetSlot((PyTypeObject *)type, Py_tp_del);
    if (legacy != legacy_delete || forward != forward_value ||
        PyType_GetSlot((PyTypeObject *)type, Py_am_await) != NULL) {
        Py_DECREF(type);
        return PyErr_Format(PyExc_RuntimeError, "coroutine slots differ");
    }
    allocations = 0;
    legacy_calls = 0;
    PyObject *instance = PyType_GenericNew((PyTypeObject *)type, NULL, NULL);
    if (!instance) { Py_DECREF(type); return NULL; }
    PyObject *result = NULL;
    sent = forward(instance, value, &result);
    int forwarded = sent == PYGEN_NEXT && result == value;
    Py_XDECREF(result);
    Py_DECREF(instance);
    int valid = doc && doc[0] == 'd' && !PyType_IS_GC((PyTypeObject *)type);
    Py_DECREF(type);
    if (!forwarded || legacy_calls != 1)
        return PyErr_Format(PyExc_RuntimeError, "coroutine dispatch mismatch");
    if (slot != allocate || allocations != 1)
        return PyErr_Format(PyExc_RuntimeError, "allocation slot mismatch");
    if (!valid || read != get || write != set)
        return PyErr_Format(PyExc_RuntimeError, "descriptor slot mismatch");
    if (write(NULL, obj, value) < 0) return NULL;
    PyObject *target = read(NULL, obj, NULL);
    PyObject *dict = PyObject_GenericGetDict(target, NULL);
    Py_DECREF(target);
    return dict;
}

static PyObject *declared_name(PyObject *module, PyObject *args) {
    PyObject *type = PyType_FromMetaclass(&PyType_Type, module, &spec, NULL);
    if (!type) return NULL;
    if (PyType_GetModule((PyTypeObject *)type) != module) {
        Py_DECREF(type);
        return PyErr_Format(PyExc_RuntimeError, "type lost its module");
    }
    PyObject *result = PyType_GetFullyQualifiedName((PyTypeObject *)type);
    Py_DECREF(type);
    return result;
}
static PyObject *qualified(PyObject *module, PyObject *type) {
    return PyType_GetFullyQualifiedName((PyTypeObject *)type);
}

static PyObject *interval(PyObject *module, PyObject *args) {
    PyObject *values[3];
    if (!PyArg_ParseTuple(args, "OOO", &values[0], &values[1], &values[2])) return NULL;
    PyObject *obj = PyObject_Vectorcall((PyObject *)&PyRange_Type, values, 3, NULL);
    if (!obj) return NULL;
    if (Py_TYPE(obj) != &PyRange_Type || !PyRange_Check(obj) || PyRange_Check(args)) {
        Py_DECREF(obj);
        return PyErr_Format(PyExc_RuntimeError, "range type identity differs");
    }
    return obj;
}

static PyMethodDef methods[] = {
    {"interval", interval, METH_VARARGS, NULL},
    {"declared_name", declared_name, METH_NOARGS, NULL},
    {"qualified", qualified, METH_O, NULL},
    {"check", check, METH_VARARGS, NULL}, {NULL, NULL, 0, NULL}};
static PyModuleDef module = {PyModuleDef_HEAD_INIT, "cytypes", NULL, -1, methods};
PyMODINIT_FUNC PyInit_cytypes(void) { return PyModule_Create(&module); }
"""
PROGRAM = """
import cytypes
import gc
class Holder:
    pass
obj = Holder()
first = {"x": 42}
print(cytypes.check(obj, first) is first)
gc.collect()
print(obj.x, obj.__dict__ is first)
try:
    cytypes.check(obj, 3)
except TypeError as exc:
    print(type(exc).__name__, obj.x)
print(cytypes.check(obj, {"x": 7}) is obj.__dict__, obj.x)
print(cytypes.declared_name(), cytypes.qualified(int), cytypes.qualified(Holder))
Holder.__module__ = "example.sub"
print(cytypes.qualified(Holder))
interval = cytypes.interval(9, 1, -2)
gc.collect()
print(type(interval) is range, list(interval))
try:
    cytypes.interval(0, 4, 0)
except ValueError:
    print("invalid step")
"""
EXPECTED = """True
42 True
TypeError 42
True 7
cytypes.Descriptor int Holder
example.sub.Holder
True [9, 7, 5, 3]
invalid step
"""


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=None if os.name == "posix" else "requires a POSIX reference compiler")
def test_cpython_type_slots(tmp_path):
    run_reference(tmp_path, "cytypes", EXTENSION, PROGRAM, EXPECTED)


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=NO_SHARED_LINKER)
def test_native_type_slots(tmp_path, pcc_runtime_archive, monkeypatch):
    run_native(tmp_path, "cytypes", EXTENSION, PROGRAM, EXPECTED,
               {"_PyObject_GenericSetDict", "_PyObject_GenericGetDict", "_Py_Version",
                "_PyType_FromSpec", "_PyType_GetSlot", "_PyType_FromMetaclass",
                "_PyType_GenericNew", "_PyType_GenericAlloc",
                "_PyRange_Type", "_PyObject_Vectorcall",
                "_PyType_GetFullyQualifiedName", "_PyType_GetModule"}, pcc_runtime_archive, monkeypatch)
