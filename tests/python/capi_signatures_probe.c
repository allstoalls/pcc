#include <Python.h>

static PyObject *nothing(PyObject *self, PyObject *args) { Py_RETURN_NONE; }
static PyObject *keywords(PyObject *self, PyObject *args, PyObject *kwds) { Py_RETURN_NONE; }

#define SIGNED(name, text) name text "\n--\n\nThe rest."

static PyMethodDef methods[] = {
    {"signed_all", (PyCFunction)(void (*)(void))keywords, METH_VARARGS | METH_KEYWORDS,
     SIGNED("signed_all", "(first, /, second=None, third=-1, *, name='it\\'s', flag=True, ratio=1.5e3, pair=(1, 2), data=b'x')")},
    {"signed_rest", (PyCFunction)(void (*)(void))keywords, METH_VARARGS | METH_KEYWORDS, SIGNED("signed_rest", "(*args, **kwargs)")},
    {"signed_module", nothing, METH_VARARGS, SIGNED("signed_module", "($module, value, /)")},
    {"signed_lines", nothing, METH_VARARGS, SIGNED("signed_lines", "(\n    object,\n    dtype=None,\n    *,\n    order='K',\n)")},
    {"broken", nothing, METH_VARARGS, SIGNED("broken", "(a=<no value>)")},
    {"plain_doc", nothing, METH_VARARGS, "plain_doc(a, b)\n\nNo marker here."},
    {"no_doc", nothing, METH_VARARGS, NULL},
    {"no_arguments", nothing, METH_NOARGS, "Takes nothing."},
    {"one_argument", nothing, METH_O, NULL},
    {"other_name", nothing, METH_VARARGS, SIGNED("different", "(a)")},
    {NULL, NULL, 0, NULL},
};

static PyMethodDef thing_methods[] = {
    {"signed_method", nothing, METH_VARARGS, SIGNED("signed_method", "($self, value, /, count=3)")},
    {"class_method", nothing, METH_VARARGS | METH_CLASS, SIGNED("class_method", "($type, value, /)")},
    {"static_method", nothing, METH_VARARGS | METH_STATIC, SIGNED("static_method", "(value, /)")},
    {"no_arguments", nothing, METH_NOARGS, "Takes nothing."},
    {"one_argument", nothing, METH_O, "Takes one."},
    {"class_no_arguments", nothing, METH_NOARGS | METH_CLASS, "Takes nothing."},
    {"static_one", nothing, METH_O | METH_STATIC, "Takes one."},
    {"unsigned", nothing, METH_VARARGS, "Anything."},
    {NULL, NULL, 0, NULL},
};

static PyObject *thing_call(PyObject *self, PyObject *args, PyObject *kwds) { Py_RETURN_NONE; }

static PyTypeObject Thing = {
    PyVarObject_HEAD_INIT(NULL, 0)
    .tp_name = "sigprobe.Thing",
    .tp_basicsize = sizeof(PyObject),
    .tp_flags = Py_TPFLAGS_DEFAULT | Py_TPFLAGS_BASETYPE,
    .tp_doc = SIGNED("Thing", "(size=4, *, name=None)"),
    .tp_methods = thing_methods,
    .tp_call = thing_call,
    .tp_new = PyType_GenericNew,
};
static PyTypeObject Bare = {
    PyVarObject_HEAD_INIT(NULL, 0)
    .tp_name = "sigprobe.Bare",
    .tp_basicsize = sizeof(PyObject),
    .tp_flags = Py_TPFLAGS_DEFAULT | Py_TPFLAGS_BASETYPE,
    .tp_new = PyType_GenericNew,
};

static struct PyModuleDef definition = {PyModuleDef_HEAD_INIT, "sigprobe", NULL, -1, methods};

PyMODINIT_FUNC PyInit_sigprobe(void)
{
    PyObject *module = PyModule_Create(&definition);
    if (module == NULL || PyModule_AddType(module, &Thing) < 0 || PyModule_AddType(module, &Bare) < 0) return NULL;
    return module;
}
