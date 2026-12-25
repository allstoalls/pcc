/* Types that C code makes generic: __class_getitem__, and a metatype's own subscript and `|`. */
#include <Python.h>

static PyObject *class_getitem(PyObject *cls, PyObject *key) {
    if (PyTuple_Check(key) && PyTuple_Size(key) > 2)
        return PyErr_Format(PyExc_TypeError, "Too many arguments for %s", ((PyTypeObject *)cls)->tp_name);
    return Py_GenericAlias(cls, key);
}
static PyMethodDef generic_methods[] = {{"__class_getitem__", class_getitem, METH_CLASS | METH_O, NULL}, {NULL}};

static PyObject *meta_subscript(PyObject *cls, PyObject *key) {
    return Py_BuildValue("(sO)", ((PyTypeObject *)cls)->tp_name, key);
}
static PyMappingMethods meta_mapping = {.mp_subscript = meta_subscript};
static PyObject *meta_or(PyObject *left, PyObject *right) {
    return Py_BuildValue("(sNN)", "or", PyObject_Repr(left), PyObject_Repr(right));
}
static PyNumberMethods meta_number = {.nb_or = meta_or};

#define TYPE(NAME, METATYPE, ...) \
    static PyTypeObject NAME##_Type = {PyVarObject_HEAD_INIT(METATYPE, 0) .tp_name = "genericprobe." #NAME, \
                                       .tp_flags = Py_TPFLAGS_DEFAULT | Py_TPFLAGS_BASETYPE, __VA_ARGS__}
TYPE(Meta, NULL, .tp_basicsize = 0);
TYPE(Keyed, NULL, .tp_basicsize = 0, .tp_as_mapping = &meta_mapping, .tp_as_number = &meta_number);
TYPE(Typed, NULL, .tp_basicsize = sizeof(PyObject), .tp_new = PyType_GenericNew, .tp_methods = generic_methods);
TYPE(Described, &Meta_Type, .tp_basicsize = sizeof(PyObject), .tp_new = PyType_GenericNew, .tp_methods = generic_methods);
TYPE(Table, &Keyed_Type, .tp_basicsize = sizeof(PyObject), .tp_new = PyType_GenericNew, .tp_methods = generic_methods);
TYPE(Plain, NULL, .tp_basicsize = sizeof(PyObject), .tp_new = PyType_GenericNew);
TYPE(Bare, &Meta_Type, .tp_basicsize = sizeof(PyObject), .tp_new = PyType_GenericNew);

static PyObject *item(PyObject *self, PyObject *args) {
    PyObject *object, *key;
    return PyArg_ParseTuple(args, "OO", &object, &key) ? PyObject_GetItem(object, key) : NULL;
}
static PyObject *alias(PyObject *self, PyObject *args) {
    PyObject *origin, *arguments;
    return PyArg_ParseTuple(args, "OO", &origin, &arguments) ? Py_GenericAlias(origin, arguments) : NULL;
}
static PyMethodDef functions[] = {{"item", item, METH_VARARGS, NULL}, {"alias", alias, METH_VARARGS, NULL}, {NULL}};
static struct PyModuleDef definition = {PyModuleDef_HEAD_INIT, "genericprobe", NULL, -1, functions};

PyMODINIT_FUNC PyInit_genericprobe(void) {
    PyTypeObject *types[] = {&Meta_Type, &Keyed_Type, &Typed_Type, &Described_Type, &Table_Type, &Plain_Type, &Bare_Type};
    PyObject *made = PyModule_Create(&definition);
    Meta_Type.tp_base = Keyed_Type.tp_base = &PyType_Type;
    for (size_t i = 0; made != NULL && i < sizeof types / sizeof *types; i++)
        if (PyModule_AddType(made, types[i]) < 0)
            return NULL;
    return made;
}
