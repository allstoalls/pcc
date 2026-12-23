#define PY_SSIZE_T_CLEAN
#include <Python.h>
#include <structmember.h>

typedef struct { PyObject_HEAD long value; double extra; PyObject *link; } Num;
static PyTypeObject Base_Type;

static PyObject *describe(const char *name, PyObject *a, PyObject *b) {
    if (b == NULL) return Py_BuildValue("(sN)", name, PyObject_Repr(a));
    return Py_BuildValue("(sNN)", name, PyObject_Repr(a), PyObject_Repr(b));
}
#define BINARY(slot) static PyObject *base_##slot(PyObject *a, PyObject *b) { return describe(#slot, a, b); }
#define UNARY(slot) static PyObject *base_##slot(PyObject *a) { return describe(#slot, a, NULL); }
BINARY(nb_add) BINARY(nb_subtract) BINARY(nb_multiply) BINARY(nb_remainder) BINARY(nb_divmod)
BINARY(nb_lshift) BINARY(nb_rshift) BINARY(nb_and) BINARY(nb_xor) BINARY(nb_or)
BINARY(nb_floor_divide) BINARY(nb_true_divide) BINARY(nb_matrix_multiply)
BINARY(nb_inplace_add) BINARY(nb_inplace_subtract) BINARY(nb_inplace_multiply) BINARY(nb_inplace_remainder)
BINARY(nb_inplace_lshift) BINARY(nb_inplace_rshift) BINARY(nb_inplace_and) BINARY(nb_inplace_xor) BINARY(nb_inplace_or)
BINARY(nb_inplace_floor_divide) BINARY(nb_inplace_true_divide) BINARY(nb_inplace_matrix_multiply)
UNARY(nb_negative) UNARY(nb_positive) UNARY(nb_absolute) UNARY(nb_invert)
static PyObject *base_nb_power(PyObject *a, PyObject *b, PyObject *c) {
    return Py_BuildValue("(sNNN)", "nb_power", PyObject_Repr(a), PyObject_Repr(b), PyObject_Repr(c));
}
static PyObject *base_nb_inplace_power(PyObject *a, PyObject *b, PyObject *c) {
    return Py_BuildValue("(sNNN)", "nb_inplace_power", PyObject_Repr(a), PyObject_Repr(b), PyObject_Repr(c));
}
static int base_nb_bool(PyObject *a) { return ((Num *)a)->value != 0; }
static PyObject *base_nb_int(PyObject *a) { return PyLong_FromLong(((Num *)a)->value); }
static PyObject *base_nb_index(PyObject *a) { return PyLong_FromLong(((Num *)a)->value); }
static PyObject *base_nb_float(PyObject *a) { return PyFloat_FromDouble(((Num *)a)->value + 0.5); }
static PyNumberMethods base_number = {
    .nb_add = base_nb_add, .nb_subtract = base_nb_subtract, .nb_multiply = base_nb_multiply,
    .nb_remainder = base_nb_remainder, .nb_divmod = base_nb_divmod, .nb_power = base_nb_power,
    .nb_negative = base_nb_negative, .nb_positive = base_nb_positive, .nb_absolute = base_nb_absolute,
    .nb_bool = base_nb_bool, .nb_invert = base_nb_invert, .nb_lshift = base_nb_lshift, .nb_rshift = base_nb_rshift,
    .nb_and = base_nb_and, .nb_xor = base_nb_xor, .nb_or = base_nb_or, .nb_int = base_nb_int,
    .nb_float = base_nb_float, .nb_inplace_add = base_nb_inplace_add, .nb_inplace_subtract = base_nb_inplace_subtract,
    .nb_inplace_multiply = base_nb_inplace_multiply, .nb_inplace_remainder = base_nb_inplace_remainder,
    .nb_inplace_power = base_nb_inplace_power, .nb_inplace_lshift = base_nb_inplace_lshift,
    .nb_inplace_rshift = base_nb_inplace_rshift, .nb_inplace_and = base_nb_inplace_and,
    .nb_inplace_xor = base_nb_inplace_xor, .nb_inplace_or = base_nb_inplace_or,
    .nb_floor_divide = base_nb_floor_divide, .nb_true_divide = base_nb_true_divide,
    .nb_inplace_floor_divide = base_nb_inplace_floor_divide, .nb_inplace_true_divide = base_nb_inplace_true_divide,
    .nb_index = base_nb_index, .nb_matrix_multiply = base_nb_matrix_multiply,
    .nb_inplace_matrix_multiply = base_nb_inplace_matrix_multiply,
};
static Py_ssize_t base_length(PyObject *a) { return ((Num *)a)->value; }
static PyObject *base_item(PyObject *a, Py_ssize_t i) {
    if (i < 0 || i >= ((Num *)a)->value) { PyErr_SetString(PyExc_IndexError, "item"); return NULL; }
    return PyLong_FromSsize_t(i * 10);
}
static PyObject *base_subscript(PyObject *a, PyObject *key) {
    if (PyLong_Check(key)) return base_item(a, PyLong_AsSsize_t(key));
    return describe("mp_subscript", a, key);
}
static int base_ass_subscript(PyObject *a, PyObject *key, PyObject *value) {
    PyObject *old = ((Num *)a)->link;
    ((Num *)a)->link = value ? Py_BuildValue("(sOO)", "set", key, value) : Py_BuildValue("(sO)", "del", key);
    Py_XDECREF(old);
    return 0;
}
static int base_contains(PyObject *a, PyObject *item) { return PyLong_Check(item) && PyLong_AsLong(item) == ((Num *)a)->value; }
static PySequenceMethods base_sequence = { .sq_length = base_length, .sq_item = base_item, .sq_contains = base_contains };
static PyMappingMethods base_mapping = { .mp_length = base_length, .mp_subscript = base_subscript, .mp_ass_subscript = base_ass_subscript };

static PyObject *base_new(PyTypeObject *type, PyObject *args, PyObject *kwds) {
    static char *names[] = {"value", NULL};
    long value = 0;
    if (!PyArg_ParseTupleAndKeywords(args, kwds, "|l", names, &value)) return NULL;
    Num *self = (Num *)type->tp_alloc(type, 0);
    if (self) { self->value = value; self->extra = 1.5; self->link = NULL; }
    return (PyObject *)self;
}
static void base_dealloc(PyObject *self) { Py_XDECREF(((Num *)self)->link); Py_TYPE(self)->tp_free(self); }
static PyObject *base_repr(PyObject *self) { return PyUnicode_FromFormat("%s<%ld>", Py_TYPE(self)->tp_name, ((Num *)self)->value); }
static PyObject *base_str(PyObject *self) { return PyUnicode_FromFormat("str %ld", ((Num *)self)->value); }
static Py_hash_t base_hash(PyObject *self) { return 1000 + ((Num *)self)->value; }
static PyObject *base_richcompare(PyObject *a, PyObject *b, int op) {
    static const char *names[] = {"lt", "le", "eq", "ne", "gt", "ge"};
    if (!PyObject_TypeCheck(b, &Base_Type)) Py_RETURN_NOTIMPLEMENTED;
    if (op == Py_EQ) return PyBool_FromLong(((Num *)a)->value == ((Num *)b)->value);
    if (op == Py_NE) return PyBool_FromLong(((Num *)a)->value != ((Num *)b)->value);
    return describe(names[op], a, b);
}
static PyObject *base_call(PyObject *self, PyObject *args, PyObject *kwds) {
    return Py_BuildValue("(sNOO)", "tp_call", PyObject_Repr(self), args, kwds ? kwds : Py_None);
}
static PyObject *base_iter(PyObject *self) { return PySeqIter_New(self); }
static PyObject *get_twice(PyObject *self, void *closure) { return PyLong_FromLong(2 * ((Num *)self)->value); }
static int set_twice(PyObject *self, PyObject *value, void *closure) {
    if (!value) { PyErr_SetString(PyExc_TypeError, "cannot delete twice"); return -1; }
    long v = PyLong_AsLong(value);
    if (v == -1 && PyErr_Occurred()) return -1;
    ((Num *)self)->value = v / 2;
    return 0;
}
static PyObject *get_kind(PyObject *self, void *closure) { return PyUnicode_FromFormat("kind of %s", Py_TYPE(self)->tp_name); }
static PyGetSetDef base_getset[] = { {"twice", get_twice, set_twice, "twice the value", NULL}, {"kind", get_kind, NULL, NULL, NULL}, {NULL} };
static PyMemberDef base_members[] = {
    {"value", T_LONG, offsetof(Num, value), 0, "the value"},
    {"extra", T_DOUBLE, offsetof(Num, extra), 0, NULL},
    {"link", T_OBJECT, offsetof(Num, link), 0, NULL},
    {"fixed", T_LONG, offsetof(Num, value), READONLY, NULL},
    {NULL} };
static PyObject *base_method(PyObject *self, PyObject *args) { return Py_BuildValue("(sNO)", "method", PyObject_Repr(self), args); }
static PyObject *base_class_method(PyObject *cls, PyObject *args) { return Py_BuildValue("(ssO)", "class", ((PyTypeObject *)cls)->tp_name, args); }
static PyObject *base_static_method(PyObject *ignored, PyObject *args) { return Py_BuildValue("(sO)", "static", args); }
static PyMethodDef base_methods[] = {
    {"method", base_method, METH_VARARGS, "a method"},
    {"make", base_class_method, METH_VARARGS | METH_CLASS, NULL},
    {"plain", base_static_method, METH_VARARGS | METH_STATIC, NULL},
    {NULL} };
static PyTypeObject Base_Type = {
    PyVarObject_HEAD_INIT(NULL, 0) .tp_name = "typeprobe.Base", .tp_basicsize = sizeof(Num),
    .tp_flags = Py_TPFLAGS_DEFAULT | Py_TPFLAGS_BASETYPE, .tp_new = base_new, .tp_dealloc = base_dealloc,
    .tp_repr = base_repr, .tp_str = base_str, .tp_hash = base_hash, .tp_richcompare = base_richcompare,
    .tp_call = base_call, .tp_iter = base_iter, .tp_as_number = &base_number, .tp_as_sequence = &base_sequence,
    .tp_as_mapping = &base_mapping, .tp_getset = base_getset, .tp_members = base_members, .tp_methods = base_methods,
    .tp_doc = "the base",
};
/* Inherits everything. */
static PyTypeObject Child_Type = { PyVarObject_HEAD_INIT(NULL, 0) .tp_name = "typeprobe.Child", .tp_flags = Py_TPFLAGS_DEFAULT | Py_TPFLAGS_BASETYPE };
/* Its own number table with one slot, its own tp_repr and tp_richcompare: no inherited tp_hash. */
static PyObject *partial_add(PyObject *a, PyObject *b) { return describe("partial add", a, b); }
static PyNumberMethods partial_number = { .nb_add = partial_add };
static PyMappingMethods partial_mapping = { NULL };
static PyObject *partial_repr(PyObject *self) { return PyUnicode_FromFormat("partial %ld", ((Num *)self)->value); }
static PyObject *partial_method(PyObject *self, PyObject *args) { return PyUnicode_FromString("partial method"); }
static PyMethodDef partial_methods[] = { {"method", partial_method, METH_VARARGS, NULL}, {NULL} };
static PyTypeObject Partial_Type = {
    PyVarObject_HEAD_INIT(NULL, 0) .tp_name = "typeprobe.Partial", .tp_flags = Py_TPFLAGS_DEFAULT | Py_TPFLAGS_BASETYPE,
    .tp_as_number = &partial_number, .tp_as_mapping = &partial_mapping, .tp_repr = partial_repr,
    .tp_richcompare = base_richcompare, .tp_methods = partial_methods };
/* Two bases, as NumPy's scalar types have. */
static PyObject *mixin_str(PyObject *self) { return PyUnicode_FromString("mixin str"); }
static PyObject *mixin_only(PyObject *self, PyObject *args) { return PyUnicode_FromFormat("mixin only %s", Py_TYPE(self)->tp_name); }
static PyObject *mixin_method(PyObject *self, PyObject *args) { return PyUnicode_FromString("mixin method"); }
static PyMethodDef mixin_methods[] = { {"only", mixin_only, METH_NOARGS, NULL}, {"method", mixin_method, METH_VARARGS, NULL}, {NULL} };
static PyTypeObject Mixin_Type = { PyVarObject_HEAD_INIT(NULL, 0) .tp_name = "typeprobe.Mixin", .tp_basicsize = sizeof(PyObject),
    .tp_flags = Py_TPFLAGS_DEFAULT | Py_TPFLAGS_BASETYPE, .tp_str = mixin_str, .tp_methods = mixin_methods };
static PyTypeObject Both_Type = { PyVarObject_HEAD_INIT(NULL, 0) .tp_name = "typeprobe.Both", .tp_flags = Py_TPFLAGS_DEFAULT | Py_TPFLAGS_BASETYPE };
static PyTypeObject Front_Type = { PyVarObject_HEAD_INIT(NULL, 0) .tp_name = "typeprobe.Front", .tp_flags = Py_TPFLAGS_DEFAULT | Py_TPFLAGS_BASETYPE };
/* No repr, str, hash or comparison of its own anywhere. */
static PyTypeObject Bare_Type = { PyVarObject_HEAD_INIT(NULL, 0) .tp_name = "typeprobe.Bare", .tp_basicsize = sizeof(PyObject),
    .tp_flags = Py_TPFLAGS_DEFAULT | Py_TPFLAGS_BASETYPE, .tp_new = PyType_GenericNew };

static PyObject *slots(PyObject *self, PyObject *type) {
    PyTypeObject *t = (PyTypeObject *)type;
    return Py_BuildValue("{sisisisisisisisisisisi}", "repr", t->tp_repr == base_repr, "str", t->tp_str == base_str,
        "hash", t->tp_hash == base_hash, "call", t->tp_call == base_call, "new", t->tp_new == base_new,
        "dealloc", t->tp_dealloc == base_dealloc, "iter", t->tp_iter == base_iter,
        "number", t->tp_as_number == &base_number, "add", t->tp_as_number && t->tp_as_number->nb_add == base_nb_add,
        "power", t->tp_as_number && t->tp_as_number->nb_power == base_nb_power,
        "length", t->tp_as_mapping && t->tp_as_mapping->mp_length == base_length);
}
static PyObject *is_token(PyObject *self, PyObject *type) {
    PyTypeObject *tokens[] = {&PyLong_Type, &PyFloat_Type, &PyBool_Type, &PyUnicode_Type, &PyBytes_Type, &PyComplex_Type,
        &PyTuple_Type, &PyList_Type, &PyDict_Type, &PyBaseObject_Type, &PyType_Type, &PySlice_Type, &PyMemoryView_Type};
    for (size_t i = 0; i < sizeof tokens / sizeof *tokens; i++)
        if ((PyTypeObject *)type == tokens[i]) return Py_BuildValue("(isi)", (int)i, tokens[i]->tp_name, PyType_Check(type));
    return Py_BuildValue("(s)", "not a builtin type");
}
static PyObject *mro_names(PyObject *self, PyObject *type) {
    PyObject *mro = ((PyTypeObject *)type)->tp_mro, *out = PyList_New(0);
    for (Py_ssize_t i = 0; i < PyTuple_Size(mro); i++) {
        PyObject *name = PyUnicode_FromString(((PyTypeObject *)PyTuple_GetItem(mro, i))->tp_name);
        PyList_Append(out, name);
        Py_DECREF(name);
    }
    return out;
}
static PyMethodDef functions[] = { {"slots", slots, METH_O, NULL}, {"is_token", is_token, METH_O, NULL}, {"mro_names", mro_names, METH_O, NULL}, {NULL} };
static struct PyModuleDef definition = { PyModuleDef_HEAD_INIT, "typeprobe", NULL, -1, functions };
PyMODINIT_FUNC PyInit_typeprobe(void) {
    Child_Type.tp_base = &Base_Type;
    Partial_Type.tp_base = &Base_Type;
    Both_Type.tp_base = &Base_Type;
    Both_Type.tp_bases = Py_BuildValue("(OO)", &Base_Type, &Mixin_Type);
    Front_Type.tp_base = &Child_Type;
    Front_Type.tp_bases = Py_BuildValue("(OO)", &Mixin_Type, &Child_Type);
    PyTypeObject *types[] = {&Base_Type, &Child_Type, &Partial_Type, &Mixin_Type, &Both_Type, &Front_Type, &Bare_Type};
    const char *names[] = {"Base", "Child", "Partial", "Mixin", "Both", "Front", "Bare"};
    PyObject *module = PyModule_Create(&definition);
    for (size_t i = 0; i < sizeof types / sizeof *types; i++) {
        if (PyType_Ready(types[i]) < 0) return NULL;
        Py_INCREF(types[i]);
        PyModule_AddObject(module, names[i], (PyObject *)types[i]);
    }
    return module;
}
