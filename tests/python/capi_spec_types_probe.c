/* A function type made from a spec: its dict, weak references and vectorcall
   entry sit where the spec's members say. */
#define PY_SSIZE_T_CLEAN
#include <Python.h>
#include <stddef.h>
#include <structmember.h>

typedef struct {
    PyObject_HEAD
    PyObject *function;
    PyObject *dict;
    PyObject *weak;
    vectorcallfunc call;
} Wrapper;

static PyObject *wrapper_call(PyObject *self, PyObject *const *args, size_t count, PyObject *names) {
    return PyObject_Vectorcall(((Wrapper *)self)->function, args, count, names);
}

static PyObject *wrapper_get(PyObject *self, PyObject *owner, PyObject *type) {
    if (owner == NULL || owner == Py_None) return Py_NewRef(self);
    return PyMethod_New(self, owner);
}

static int wrapper_traverse(PyObject *self, visitproc visit, void *arg) {
    Py_VISIT(((Wrapper *)self)->function);
    Py_VISIT(((Wrapper *)self)->dict);
    Py_VISIT(Py_TYPE(self));
    return 0;
}

static int wrapper_clear(PyObject *self) {
    Py_CLEAR(((Wrapper *)self)->function);
    Py_CLEAR(((Wrapper *)self)->dict);
    return 0;
}

static void wrapper_dealloc(PyObject *self) {
    PyTypeObject *type = Py_TYPE(self);
    PyObject_GC_UnTrack(self);
    if (((Wrapper *)self)->weak != NULL) PyObject_ClearWeakRefs(self);
    wrapper_clear(self);
    PyObject_GC_Del(self);
    Py_DECREF(type);
}

static PyMemberDef wrapper_members[] = {
    {"function", T_OBJECT, offsetof(Wrapper, function), READONLY, NULL},
    {"__dictoffset__", T_PYSSIZET, offsetof(Wrapper, dict), READONLY, NULL},
    {"__weaklistoffset__", T_PYSSIZET, offsetof(Wrapper, weak), READONLY, NULL},
    {"__vectorcalloffset__", T_PYSSIZET, offsetof(Wrapper, call), READONLY, NULL},
    {NULL},
};

static PyGetSetDef wrapper_getset[] = {
    {"__dict__", PyObject_GenericGetDict, PyObject_GenericSetDict, NULL, NULL},
    {NULL},
};

static PyType_Slot wrapper_slots[] = {
    {Py_tp_dealloc, wrapper_dealloc},
    {Py_tp_traverse, wrapper_traverse},
    {Py_tp_clear, wrapper_clear},
    {Py_tp_call, PyVectorcall_Call},
    {Py_tp_descr_get, wrapper_get},
    {Py_tp_members, wrapper_members},
    {Py_tp_getset, wrapper_getset},
    {0, NULL},
};

static PyType_Spec wrapper_spec = {
    "specprobe.wrapper", sizeof(Wrapper), 0,
    Py_TPFLAGS_DEFAULT | Py_TPFLAGS_HAVE_GC | Py_TPFLAGS_HAVE_VECTORCALL | Py_TPFLAGS_METHOD_DESCRIPTOR
        | Py_TPFLAGS_DISALLOW_INSTANTIATION | Py_TPFLAGS_IMMUTABLETYPE,
    wrapper_slots,
};

static PyObject *wrapper_type;

static PyObject *wrap(PyObject *module, PyObject *function) {
    Wrapper *self = PyObject_GC_New(Wrapper, (PyTypeObject *)wrapper_type);
    if (self == NULL) return NULL;
    self->function = Py_NewRef(function);
    self->dict = NULL;
    self->weak = NULL;
    self->call = wrapper_call;
    PyObject_GC_Track(self);
    return (PyObject *)self;
}

/* (type.__dictoffset__, the slots a caller reads back) */
static PyObject *facts(PyObject *module, PyObject *type) {
    PyTypeObject *cls = (PyTypeObject *)type;
    PyObject *offset = PyObject_GetAttrString((PyObject *)&PyType_Type, "__dictoffset__");
    PyObject *bases = PyType_GetSlot(cls, Py_tp_bases);
    if (offset == NULL || bases == NULL) return NULL;
    int has_offset = PyLong_AsLong(offset) > 0;
    Py_DECREF(offset);
    return Py_BuildValue("iOii", has_offset, bases,
                         PyType_GetSlot(cls, Py_tp_base) == (void *)&PyBaseObject_Type,
                         PyType_GetSlot(cls, Py_tp_descr_get) == (void *)wrapper_get);
}

static PyMethodDef functions[] = {
    {"wrap", wrap, METH_O, NULL},
    {"facts", facts, METH_O, NULL},
    {NULL},
};

static int probe_exec(PyObject *module) {
    wrapper_type = PyType_FromSpec(&wrapper_spec);
    return wrapper_type == NULL ? -1 : PyModule_AddObjectRef(module, "wrapper", wrapper_type);
}

static PyModuleDef_Slot probe_slots[] = {{Py_mod_exec, probe_exec}, {0, NULL}};
static struct PyModuleDef probe = {PyModuleDef_HEAD_INIT, "specprobe", NULL, 0, functions, probe_slots};
PyMODINIT_FUNC PyInit_specprobe(void) { return PyModuleDef_Init(&probe); }
