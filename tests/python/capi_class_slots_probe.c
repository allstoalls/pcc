#define PY_SSIZE_T_CLEAN
#include <Python.h>
static PyObject *walk(PyObject *self, PyObject *value) {
    PyObject *it = PyObject_GetIter(value), *out, *item;
    if (!it) return NULL;
    PyTypeObject *t = Py_TYPE(it);
    if (!t->tp_iternext || !t->tp_iter) {
        out = Py_BuildValue("(sOO)", t->tp_name, t->tp_iternext ? Py_True : Py_False, t->tp_iter ? Py_True : Py_False);
        Py_DECREF(it);
        return out;
    }
    out = PyList_New(0);
    int same = 1;
    PyObject *again = t->tp_iter(it);
    if (again != it) same = 0;
    Py_XDECREF(again);
    while (PyList_GET_SIZE(out) < 5 && (item = t->tp_iternext(it))) { PyList_Append(out, item); Py_DECREF(item); }
    int checked = PyIter_Check(it);
    Py_DECREF(it);
    if (PyErr_Occurred()) {
        if (!PyErr_ExceptionMatches(PyExc_StopIteration)) { Py_DECREF(out); return NULL; }
        PyErr_Clear();
    }
    return Py_BuildValue("(NOO)", out, same ? Py_True : Py_False, checked ? Py_True : Py_False);
}
#define SET(table, slot) (t->table && t->table->slot ? Py_True : Py_False)
static PyObject *slots(PyObject *self, PyObject *value) {
    PyTypeObject *t = Py_TYPE(value);
    return Py_BuildValue("{sOsOsOsOsOsOsOsOsOsOsOsisisisi}", "len", SET(tp_as_mapping, mp_length),
        "item", SET(tp_as_mapping, mp_subscript), "store", SET(tp_as_mapping, mp_ass_subscript),
        "contains", SET(tp_as_sequence, sq_contains), "add", SET(tp_as_number, nb_add),
        "index", SET(tp_as_number, nb_index), "float", SET(tp_as_number, nb_float), "bool", SET(tp_as_number, nb_bool),
        "call", t->tp_call ? Py_True : Py_False, "iter", t->tp_iter ? Py_True : Py_False,
        "get", t->tp_descr_get ? Py_True : Py_False, "number", PyNumber_Check(value), "sequence", PySequence_Check(value),
        "callable", PyCallable_Check(value), "hashable", t->tp_hash != PyObject_HashNotImplemented);
}
static PyObject *use(PyObject *self, PyObject *value) {
    PyTypeObject *t = Py_TYPE(value);
    PyObject *key = PyLong_FromLong(1), *none = Py_None;
    PyObject *text = t->tp_str(value), *repr = t->tp_repr(value);
    PyObject *same = t->tp_richcompare(value, value, Py_EQ);
    PyObject *name = PyUnicode_FromString("label"), *got = t->tp_getattro(value, name);
    if (!got) { PyErr_Clear(); got = Py_NewRef(none); }
    long hash = (long)t->tp_hash(value);
    if (hash == -1 && PyErr_Occurred()) { PyErr_Clear(); hash = 0; } else hash = hash == (long)PyObject_Hash(value);
    PyObject *sum = Py_NewRef(none), *item = Py_NewRef(none), *called = Py_NewRef(none);
    if (t->tp_as_number && t->tp_as_number->nb_add) sum = t->tp_as_number->nb_add(value, key);
    if (t->tp_as_mapping && t->tp_as_mapping->mp_subscript) item = t->tp_as_mapping->mp_subscript(value, key);
    if (t->tp_call) { PyObject *a = PyTuple_Pack(1, key); called = t->tp_call(value, a, NULL); Py_DECREF(a); }
    if (PyErr_Occurred()) return NULL;
    return Py_BuildValue("(NNNNlNNN)", text, repr, same, got, hash, sum, item, called);
}
static PyMethodDef methods[] = {{"walk", walk, METH_O, NULL}, {"slots", slots, METH_O, NULL}, {"use", use, METH_O, NULL}, {NULL}};
static struct PyModuleDef module = {PyModuleDef_HEAD_INIT, "iterprobe", NULL, -1, methods};
PyMODINIT_FUNC PyInit_iterprobe(void) { return PyModule_Create(&module); }
