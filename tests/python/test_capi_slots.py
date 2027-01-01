"""Modules and types described by PySlot arrays, and the tokens that find them.
https://docs.python.org/3.15/c-api/slots.html
"""
import os

import pytest

from tests.python.capi_extension_probe import NO_SHARED_LINKER, run_native, run_reference


EXTENSION = r"""
#include <Python.h>
#include <stddef.h>
#include <stdint.h>

typedef struct { long seen; PyTypeObject *box; } State;
typedef struct { double weight; long count; } Extra;

static char box_token, module_token;
PyABIInfo_VAR(abi_info);

static PyObject *box_get(PyObject *self, void *closure) {
    PyTypeObject *base = NULL;
    int found = PyType_GetBaseByToken(Py_TYPE(self), &box_token, &base);
    if (found != 1) return PyErr_Format(PyExc_TypeError, "no base with the token: %d", found);
    Extra *extra = PyObject_GetTypeData(self, base);
    Py_DECREF(base);
    return PyLong_FromLong(extra->count);
}
static int box_set(PyObject *self, PyObject *value, void *closure) {
    PyTypeObject *base = NULL;
    if (PyType_GetBaseByToken(Py_TYPE(self), &box_token, &base) != 1) return -1;
    Extra *extra = PyObject_GetTypeData(self, base);
    Py_DECREF(base);
    long count = PyLong_AsLong(value);
    if (count == -1 && PyErr_Occurred()) return -1;
    extra->count = count;
    return 0;
}
static PyObject *box_repr(PyObject *self) {
    PyObject *module = PyType_GetModuleByToken(Py_TYPE(self), &module_token);
    if (module == NULL) return NULL;
    State *state = PyModule_GetState(module);
    state->seen++;
    PyObject *text = PyUnicode_FromFormat("<box %ld>", state->seen);
    Py_DECREF(module);
    return text;
}
static PyGetSetDef box_getset[] = {{"count", box_get, box_set, "how many", NULL}, {NULL}};
static PyType_Slot box_old_slots[] = {{Py_tp_getset, box_getset}, {Py_tp_doc, "A box."}, {0, NULL}};

static PyObject *data_sizes(PyObject *module, PyObject *type) {
    return PyLong_FromSsize_t(PyType_GetTypeDataSize((PyTypeObject *)type));
}
static PyObject *module_facts(PyObject *module, PyObject *other) {
    Py_ssize_t size = -5; void *token = NULL;
    if (PyModule_GetStateSize(other, &size) < 0 || PyModule_GetToken(other, &token) < 0) return NULL;
    return Py_BuildValue("nsO", size, token == NULL ? "none" : token == &module_token ? "own" : "other",
                         PyModule_GetDef(other) == NULL ? Py_True : Py_False);
}
static PyObject *by_token(PyObject *module, PyObject *type) {
    PyTypeObject *base = (PyTypeObject *)&box_token;
    int found = PyType_GetBaseByToken((PyTypeObject *)type, &box_token, &base);
    if (found < 0) return NULL;
    PyObject *answer = Py_BuildValue("iO", found, base == NULL ? Py_None : (PyObject *)base);
    Py_XDECREF(base);
    return answer;
}
static PyObject *freeze(PyObject *module, PyObject *type) {
    if (PyType_Freeze((PyTypeObject *)type) < 0) return NULL;
    Py_RETURN_NONE;
}
static PyObject *constants(PyObject *module, PyObject *unused) {
    PyObject *all = PyList_New(0);
    for (unsigned n = 0; n < 10; n++) {
        PyObject *one = Py_GetConstant(n);
        if (one == NULL || PyList_Append(all, one) < 0 || Py_GetConstantBorrowed(n) != one) return NULL;
        Py_DECREF(one);
    }
    if (Py_GetConstant(99) != NULL) return NULL;
    PyObject *raised = PyErr_GetRaisedException();
    PyList_Append(all, (PyObject *)Py_TYPE(raised));
    Py_DECREF(raised);
    return all;
}
static PyObject *inner_hello(PyObject *module, PyObject *unused) { return PyUnicode_FromString("hello"); }
static PyMethodDef inner_methods[] = {{"hello", inner_hello, METH_NOARGS, NULL}, {NULL}};
static int inner_exec(PyObject *module) { return PyModule_AddIntConstant(module, "ran", 1); }
static PyModuleDef_Slot inner_old[] = {{1, NULL}, {0, NULL}};
static PyObject *inner_create(PyObject *spec, PyModuleDef *def) {
    if (def != NULL) { PyErr_SetString(PyExc_SystemError, "a definition"); return NULL; }
    PyObject *name = PyObject_GetAttrString(spec, "name");
    PyObject *module = PyModule_NewObject(name);
    Py_XDECREF(name);
    if (module != NULL) PyModule_AddIntConstant(module, "made", 7);
    return module;
}
static PyObject *inner(PyObject *module, PyObject *args) {
    PyObject *spec; int kind;
    if (!PyArg_ParseTuple(args, "Oi", &spec, &kind)) return NULL;
    PySlot common[] = {PySlot_DATA(Py_mod_doc, "Inner."), PySlot_STATIC_DATA(Py_mod_methods, inner_methods), PySlot_END};
    PySlot plain[] = {PySlot_STATIC_DATA(Py_mod_abi, &abi_info), PySlot_DATA(Py_slot_subslots, common), PySlot_FUNC(Py_mod_exec, inner_exec),
                      PySlot_SIZE(Py_mod_state_size, 24), PySlot_END};
    PySlot create[] = {PySlot_STATIC_DATA(Py_mod_abi, &abi_info), PySlot_FUNC(Py_mod_create, inner_create), PySlot_FUNC(Py_mod_exec, inner_exec), PySlot_END};
    PySlot unknown[] = {{.sl_id = 500, .sl_ptr = NULL}, PySlot_END};
    PySlot optional[] = {PySlot_STATIC_DATA(Py_mod_abi, &abi_info), {.sl_id = 500, .sl_flags = PySlot_OPTIONAL, .sl_ptr = NULL}, PySlot_END};
    PySlot bare[] = {PySlot_END};
    PySlot *all[] = {plain, create, unknown, optional, bare};
    PyObject *made = PyModule_FromSlotsAndSpec(all[kind], spec);
    if (made == NULL) return NULL;
    if (PyModule_Exec(made) < 0) { Py_DECREF(made); return NULL; }
    return made;
}
static PyObject *broken_type(PyObject *module, PyObject *kind) {
    PySlot nameless[] = {PySlot_UINT64(Py_tp_flags, Py_TPFLAGS_DEFAULT), PySlot_END};
    PySlot unknown[] = {PySlot_STATIC_DATA(Py_tp_name, "slotprobe.Broken"), {.sl_id = 500, .sl_ptr = NULL}, PySlot_END};
    PySlot both[] = {PySlot_STATIC_DATA(Py_tp_name, "slotprobe.Both"), PySlot_SIZE(Py_tp_basicsize, sizeof(PyObject)),
                     PySlot_SIZE(Py_tp_extra_basicsize, 8), PySlot_END};
    PySlot *all[] = {nameless, unknown, both};
    return PyType_FromSlots(all[PyLong_AsLong(kind)]);
}

static PyMethodDef probe_methods[] = {
    {"data_size", data_sizes, METH_O, NULL}, {"module_facts", module_facts, METH_O, NULL},
    {"by_token", by_token, METH_O, NULL}, {"freeze", freeze, METH_O, NULL},
    {"constants", constants, METH_NOARGS, NULL}, {"inner", inner, METH_VARARGS, NULL},
    {"broken_type", broken_type, METH_O, NULL}, {NULL}};

static int probe_exec(PyObject *module) {
    PyObject *spec = PyObject_GetAttrString(module, "__spec__");
    if (!spec) return -1;
    int rc = PyModule_AddObjectRef(module, "exec_spec", spec);
    Py_DECREF(spec);
    if (rc < 0) return -1;
    char name[24] = "slotprobe.Box";  /* The type keeps a copy. */
    PySlot slots[] = {
        PySlot_DATA(Py_tp_name, name), PySlot_SIZE(Py_tp_extra_basicsize, sizeof(Extra)),
        PySlot_UINT64(Py_tp_flags, Py_TPFLAGS_DEFAULT | Py_TPFLAGS_BASETYPE),
        PySlot_DATA(Py_tp_slots, box_old_slots), PySlot_FUNC(Py_tp_repr, box_repr),
        PySlot_DATA(Py_tp_module, module), PySlot_DATA(Py_tp_token, &box_token), PySlot_END};
    PyObject *type = PyType_FromSlots(slots);
    memset(name, 'x', sizeof(name) - 1);
    if (type == NULL) return -1;
    if (PyModule_AddType(module, (PyTypeObject *)type) < 0) return -1;
    Py_DECREF(type);
    return PyModule_AddIntConstant(module, "state_is_zero", ((State *)PyModule_GetState(module))->seen == 0);
}

static PySlot probe_slots[] = {
    PySlot_STATIC_DATA(Py_mod_abi, &abi_info), PySlot_STATIC_DATA(Py_mod_name, "slotprobe"),
    PySlot_STATIC_DATA(Py_mod_doc, "Slots."), PySlot_STATIC_DATA(Py_mod_methods, probe_methods),
    PySlot_FUNC(Py_mod_exec, probe_exec), PySlot_SIZE(Py_mod_state_size, sizeof(State)),
    PySlot_DATA(Py_mod_gil, Py_MOD_GIL_NOT_USED), PySlot_STATIC_DATA(Py_mod_token, &module_token), PySlot_END};

PyMODEXPORT_FUNC PyModExport_slotprobe(void) { return probe_slots; }
"""
PROGRAM = """
import types
import slotprobe
assert slotprobe.exec_spec is slotprobe.__spec__ and slotprobe.exec_spec.name == "slotprobe"
print(slotprobe.__name__, slotprobe.__doc__, slotprobe.state_is_zero, slotprobe.module_facts(slotprobe))
Box = slotprobe.Box
print(Box, Box.__name__, Box.__module__, Box.__doc__, slotprobe.data_size(Box))
box = Box()
print(box.count, box, repr(box))
box.count = 41
class Sub(Box):
    pass
sub = Sub()
sub.count = -3
print(box.count, sub.count, repr(sub), slotprobe.by_token(Sub), slotprobe.by_token(Box), slotprobe.by_token(int))
Box.extra = 1
slotprobe.freeze(Box)
try:
    Box.extra = 2
except TypeError as error:
    print(error)
print(slotprobe.constants())
spec = types.SimpleNamespace(name="inner")
for kind in range(5):
    try:
        inner = slotprobe.inner(spec, kind)
        print(inner.__name__, inner.__doc__, getattr(inner, "ran", None), getattr(inner, "made", None), hasattr(inner, "hello") and inner.hello(), slotprobe.module_facts(inner))
    except Exception as error:
        print(type(error).__name__, error)
for kind in range(3):
    try:
        print(slotprobe.broken_type(kind))
    except Exception as error:
        print(type(error).__name__, error)
"""
OUTPUT = """\
slotprobe Slots. 1 (16, 'own', True)
<class 'slotprobe.Box'> Box slotprobe A box. 16
0 <box 2> <box 1>
41 -3 <box 3> (1, <class 'slotprobe.Box'>) (1, <class 'slotprobe.Box'>) (0, None)
cannot set 'extra' attribute of immutable type 'slotprobe.Box'
[None, False, True, Ellipsis, NotImplemented, 0, 1, '', b'', (), <class 'SystemError'>]
inner Inner. 1 None hello (24, 'none', True)
inner None 1 7 False (0, 'none', True)
SystemError unknown module slot ID 500
inner None None None False (0, 'none', True)
SystemError module inner does not define Py_mod_abi, which is mandatory for modules defined from slots only.
SystemError Py_tp_name slot is required.
SystemError unknown type slot ID 500
SystemError type slotprobe.Both: Py_tp_basicsize and Py_tp_extra_basicsize are mutually exclusive
"""


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=None if os.name == "posix" else "requires a C compiler driver")
def test_cpython_reference(tmp_path):
    run_reference(tmp_path, "slotprobe", EXTENSION, PROGRAM, OUTPUT)


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=NO_SHARED_LINKER)
def test_owned_extension(tmp_path, pcc_runtime_archive, monkeypatch):
    run_native(tmp_path, "slotprobe", EXTENSION, PROGRAM, OUTPUT, {"_PyModule_FromSlotsAndSpec", "_PyType_FromSlots", "_PyType_GetBaseByToken", "_Py_GetConstant"},
               pcc_runtime_archive, monkeypatch)
