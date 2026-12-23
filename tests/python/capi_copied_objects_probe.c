/* Objects that copy and pickle rebuild, and the sequence operations C code
 * asks of builtin objects. */
#include <Python.h>

typedef struct {
    PyObject_HEAD
    PyObject *value;
    long restored;
} CellObject;

static PyObject *cell_new(PyTypeObject *type, PyObject *args, PyObject *kwargs)
{
    PyObject *value = Py_None;
    if (!PyArg_ParseTuple(args, "|O", &value))
        return NULL;
    CellObject *self = (CellObject *)type->tp_alloc(type, 0);
    if (self == NULL)
        return NULL;
    self->value = Py_NewRef(value);
    return (PyObject *)self;
}

static void cell_dealloc(CellObject *self)
{
    Py_XDECREF(self->value);
    Py_TYPE(self)->tp_free((PyObject *)self);
}

static PyObject *cell_reduce(CellObject *self, PyObject *ignored)
{
    return Py_BuildValue("(O(O)l)", Py_TYPE(self), self->value, self->restored + 1);
}

static PyObject *cell_setstate(CellObject *self, PyObject *state)
{
    self->restored = PyLong_AsLong(state);
    if (self->restored == -1 && PyErr_Occurred())
        return NULL;
    Py_RETURN_NONE;
}

static PyObject *cell_values(CellObject *self, PyObject *ignored)
{
    return Py_BuildValue("(Ol)", self->value, self->restored);
}

static PyMethodDef cell_methods[] = {
    {"__reduce__", (PyCFunction)cell_reduce, METH_NOARGS, NULL},
    {"__setstate__", (PyCFunction)cell_setstate, METH_O, NULL},
    {"values", (PyCFunction)cell_values, METH_NOARGS, NULL},
    {NULL, NULL, 0, NULL},
};

static PyTypeObject Cell_Type = {
    PyVarObject_HEAD_INIT(NULL, 0)
    .tp_name = "copyprobe.Cell",
    .tp_basicsize = sizeof(CellObject),
    .tp_dealloc = (destructor)cell_dealloc,
    .tp_flags = Py_TPFLAGS_DEFAULT | Py_TPFLAGS_BASETYPE,
    .tp_methods = cell_methods,
    .tp_new = cell_new,
};

/* The same object with its own copy hooks. */
static PyObject *hook_copy(PyObject *self, PyObject *ignored)
{
    return PyUnicode_FromString("copied");
}

static PyObject *hook_deepcopy(PyObject *self, PyObject *memo)
{
    return Py_BuildValue("(sO)", "deep", PyDict_Check(memo) ? Py_True : Py_False);
}

static PyMethodDef hook_methods[] = {
    {"__copy__", hook_copy, METH_NOARGS, NULL},
    {"__deepcopy__", hook_deepcopy, METH_O, NULL},
    {NULL, NULL, 0, NULL},
};

static PyTypeObject Hooked_Type = {
    PyVarObject_HEAD_INIT(NULL, 0)
    .tp_name = "copyprobe.Hooked",
    .tp_basicsize = sizeof(CellObject),
    .tp_base = &Cell_Type,
    .tp_flags = Py_TPFLAGS_DEFAULT,
    .tp_methods = hook_methods,
};

/* A type with a C member and no reduction cannot be copied. */
typedef struct {
    PyObject_HEAD
    long number;
} PlainObject;

static PyTypeObject Plain_Type = {
    PyVarObject_HEAD_INIT(NULL, 0)
    .tp_name = "copyprobe.Plain",
    .tp_basicsize = sizeof(PlainObject),
    .tp_flags = Py_TPFLAGS_DEFAULT,
    .tp_new = PyType_GenericNew,
};

static PyObject *repeat(PyObject *module, PyObject *args)
{
    PyObject *object;
    Py_ssize_t count;
    if (!PyArg_ParseTuple(args, "On", &object, &count))
        return NULL;
    return PySequence_Repeat(object, count);
}

static PyObject *concat(PyObject *module, PyObject *args)
{
    PyObject *left, *right;
    if (!PyArg_ParseTuple(args, "OO", &left, &right))
        return NULL;
    return PySequence_Concat(left, right);
}

static PyObject *slot_repeat(PyObject *module, PyObject *args)
{
    PyObject *object;
    Py_ssize_t count;
    if (!PyArg_ParseTuple(args, "On", &object, &count))
        return NULL;
    PySequenceMethods *methods = Py_TYPE(object)->tp_as_sequence;
    if (methods == NULL || methods->sq_repeat == NULL)
        Py_RETURN_NOTIMPLEMENTED;
    return methods->sq_repeat(object, count);
}

static PyObject *slot_concat(PyObject *module, PyObject *args)
{
    PyObject *left, *right;
    if (!PyArg_ParseTuple(args, "OO", &left, &right))
        return NULL;
    PySequenceMethods *methods = Py_TYPE(left)->tp_as_sequence;
    if (methods == NULL || methods->sq_concat == NULL)
        Py_RETURN_NOTIMPLEMENTED;
    return methods->sq_concat(left, right);
}

static PyMethodDef module_methods[] = {
    {"repeat", repeat, METH_VARARGS, NULL},
    {"concat", concat, METH_VARARGS, NULL},
    {"slot_repeat", slot_repeat, METH_VARARGS, NULL},
    {"slot_concat", slot_concat, METH_VARARGS, NULL},
    {NULL, NULL, 0, NULL},
};

static struct PyModuleDef module_def = {
    PyModuleDef_HEAD_INIT, "copyprobe", NULL, -1, module_methods,
};

PyMODINIT_FUNC PyInit_copyprobe(void)
{
    PyObject *module = PyModule_Create(&module_def);
    if (module == NULL || PyModule_AddType(module, &Cell_Type) < 0 ||
        PyModule_AddType(module, &Hooked_Type) < 0 || PyModule_AddType(module, &Plain_Type) < 0)
        return NULL;
    return module;
}
