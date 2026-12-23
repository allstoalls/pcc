/* PyArg_Parse* format units, counts, keywords and messages. */
#define PY_SSIZE_T_CLEAN
#include <Python.h>
#include <stdarg.h>
#include <string.h>

static int converted_releases;

static int convert_even(PyObject *arg, void *address) {
    if (arg == NULL) {              /* cleanup after a later failure */
        converted_releases++;
        return 1;
    }
    long value = PyLong_AsLong(arg);
    if (value == -1 && PyErr_Occurred()) return 0;
    if (value % 2) return 0;
    *(long *)address = value;
    return value >= 100 ? Py_CLEANUP_SUPPORTED : 1;
}

static int via_va_list(PyObject *args, PyObject *kwargs, const char *format, char **names, ...) {
    va_list ap;
    va_start(ap, names);
    int ok = names ? PyArg_VaParseTupleAndKeywords(args, kwargs, format, names, ap)
                   : PyArg_VaParse(args, format, ap);
    va_end(ap);
    return ok;
}

/* one(unit, args): parse args with one format and describe the result */
static PyObject *one(PyObject *self, PyObject *all) {
    const char *unit;
    PyObject *args;
    if (!PyArg_ParseTuple(all, "sO!", &unit, &PyTuple_Type, &args)) return NULL;
#define IS(text) (strcmp(unit, text) == 0)
    if (IS("b") || IS("B")) {
        unsigned char v = 0;
        if (!PyArg_ParseTuple(args, unit, &v)) return NULL;
        return PyLong_FromLong(v);
    }
    if (IS("h")) { short v = 0; if (!PyArg_ParseTuple(args, unit, &v)) return NULL; return PyLong_FromLong(v); }
    if (IS("H")) { unsigned short v = 0; if (!PyArg_ParseTuple(args, unit, &v)) return NULL; return PyLong_FromLong(v); }
    if (IS("i")) { int v = 0; if (!PyArg_ParseTuple(args, unit, &v)) return NULL; return PyLong_FromLong(v); }
    if (IS("I")) { unsigned int v = 0; if (!PyArg_ParseTuple(args, unit, &v)) return NULL; return PyLong_FromUnsignedLong(v); }
    if (IS("l")) { long v = 0; if (!PyArg_ParseTuple(args, unit, &v)) return NULL; return PyLong_FromLong(v); }
    if (IS("k")) { unsigned long v = 0; if (!PyArg_ParseTuple(args, unit, &v)) return NULL; return PyLong_FromUnsignedLong(v); }
    if (IS("L")) { long long v = 0; if (!PyArg_ParseTuple(args, unit, &v)) return NULL; return PyLong_FromLongLong(v); }
    if (IS("K")) { unsigned long long v = 0; if (!PyArg_ParseTuple(args, unit, &v)) return NULL; return PyLong_FromUnsignedLongLong(v); }
    if (IS("n")) { Py_ssize_t v = 0; if (!PyArg_ParseTuple(args, unit, &v)) return NULL; return PyLong_FromSsize_t(v); }
    if (IS("f")) { float v = 0; if (!PyArg_ParseTuple(args, unit, &v)) return NULL; return PyFloat_FromDouble(v); }
    if (IS("d")) { double v = 0; if (!PyArg_ParseTuple(args, unit, &v)) return NULL; return PyFloat_FromDouble(v); }
    if (IS("D")) { Py_complex v = {0, 0}; if (!PyArg_ParseTuple(args, unit, &v)) return NULL; return PyComplex_FromDoubles(v.real, v.imag); }
    if (IS("c")) { char v = 0; if (!PyArg_ParseTuple(args, unit, &v)) return NULL; return PyLong_FromLong(v); }
    if (IS("C") || IS("p")) { int v = 0; if (!PyArg_ParseTuple(args, unit, &v)) return NULL; return PyLong_FromLong(v); }
    if (IS("U") || IS("S") || IS("Y") || IS("O")) {
        PyObject *v = NULL;
        if (!PyArg_ParseTuple(args, unit, &v)) return NULL;
        return Py_NewRef(v);
    }
    if (IS("O!")) { PyObject *v = NULL; if (!PyArg_ParseTuple(args, unit, &PyDict_Type, &v)) return NULL; return Py_NewRef(v); }
    if (IS("O&")) { long v = 0; if (!PyArg_ParseTuple(args, unit, convert_even, &v)) return NULL; return PyLong_FromLong(v); }
    if (IS("O&O&")) {
        long v = 0, w = 0;
        converted_releases = 0;
        int ok = PyArg_ParseTuple(args, unit, convert_even, &v, convert_even, &w);
        if (!ok) PyErr_Clear();
        return Py_BuildValue("iii", ok, converted_releases, (int)(v + w));
    }
    if (IS("s") || IS("z") || IS("y")) {
        const char *v = NULL;
        if (!PyArg_ParseTuple(args, unit, &v)) return NULL;
        return v ? PyBytes_FromString(v) : Py_NewRef(Py_None);
    }
    if (IS("s#") || IS("z#") || IS("y#")) {
        const char *v = NULL;
        Py_ssize_t length = -7;
        if (!PyArg_ParseTuple(args, unit, &v, &length)) return NULL;
        if (v == NULL) return Py_BuildValue("(On)", Py_None, length);
        return PyBytes_FromStringAndSize(v, length);
    }
    if (IS("s*") || IS("z*") || IS("y*") || IS("w*")) {
        Py_buffer view;
        memset(&view, 7, sizeof view);
        if (!PyArg_ParseTuple(args, unit, &view)) return NULL;
        PyObject *seen = view.buf ? PyBytes_FromStringAndSize(view.buf, view.len) : Py_NewRef(Py_None);
        PyObject *result = Py_BuildValue("(Nni)", seen, view.itemsize, view.readonly);
        PyBuffer_Release(&view);
        return result;
    }
    if (IS("es") || IS("et")) {
        char *v = NULL;
        if (!PyArg_ParseTuple(args, unit, "latin-1", &v)) return NULL;
        PyObject *result = PyBytes_FromString(v);
        PyMem_Free(v);
        return result;
    }
    if (IS("es#") || IS("et#")) {
        char room[6];
        char *v = room;
        Py_ssize_t length = sizeof room;
        if (!PyArg_ParseTuple(args, unit, NULL, &v, &length)) return NULL;
        return PyBytes_FromStringAndSize(v, length);
    }
    PyErr_SetString(PyExc_KeyError, unit);
    return NULL;
}

/* shape(format, args): several objects, with optional and nested ones */
static PyObject *shape(PyObject *self, PyObject *all) {
    const char *format;
    PyObject *args, *v[6] = {NULL, NULL, NULL, NULL, NULL, NULL};
    if (!PyArg_ParseTuple(all, "sO", &format, &args)) return NULL;
    if (!PyArg_ParseTuple(args, format, &v[0], &v[1], &v[2], &v[3], &v[4], &v[5])) return NULL;
    PyObject *result = PyList_New(0);
    for (int i = 0; i < 6; i++) PyList_Append(result, v[i] ? v[i] : Py_Ellipsis);
    return result;
}

static PyObject *mixed(PyObject *self, PyObject *args) {
    int a = -1, b = -2;
    long c = -3;
    const char *name = "none";
    double d = 0.5;
    if (!via_va_list(args, NULL, "i(ls)|di:mixed", NULL, &a, &c, &name, &d, &b)) return NULL;
    return Py_BuildValue("(ilsdi)", a, c, name, d, b);
}

static PyObject *single(PyObject *self, PyObject *arg) {
    int a = 0, b = 0;
    if (PyTuple_Check(arg)) {
        if (!PyArg_Parse(arg, "(ii);two ints please", &a, &b)) return NULL;
        return PyLong_FromLong(a * 100 + b);
    }
    if (!PyArg_Parse(arg, "i:single", &a)) return NULL;
    return PyLong_FromLong(a);
}

/* keywords(kind, args, kwargs) */
static PyObject *keywords(PyObject *self, PyObject *all) {
    int kind;
    PyObject *args, *kwargs, *v[4] = {NULL, NULL, NULL, NULL};
    static char *abc[] = {"a", "b", "c", NULL};
    static char *first_two[] = {"", "", "c", NULL};
    int ok = 0, number = 0;
    if (!PyArg_ParseTuple(all, "iOO", &kind, &args, &kwargs)) return NULL;
    if (kwargs == Py_None) kwargs = NULL;
    switch (kind) {
    case 0: ok = PyArg_ParseTupleAndKeywords(args, kwargs, "OOO:f", abc, &v[0], &v[1], &v[2]); break;
    case 1: ok = PyArg_ParseTupleAndKeywords(args, kwargs, "O|OO:f", abc, &v[0], &v[1], &v[2]); break;
    case 2: ok = PyArg_ParseTupleAndKeywords(args, kwargs, "O$OO:f", abc, &v[0], &v[1], &v[2]); break;
    case 3: ok = PyArg_ParseTupleAndKeywords(args, kwargs, "O|$OO:f", abc, &v[0], &v[1], &v[2]); break;
    case 4: ok = PyArg_ParseTupleAndKeywords(args, kwargs, "OO|O:g", first_two, &v[0], &v[1], &v[2]); break;
    case 5: ok = PyArg_ParseTupleAndKeywords(args, kwargs, "O|OO:g", first_two, &v[0], &v[1], &v[2]); break;
    case 6: ok = via_va_list(args, kwargs, "O|O!i", abc, &v[0], &PyList_Type, &v[1], &number); break;
    case 7: ok = PyArg_ParseTupleAndKeywords(args, kwargs, "OO", abc, &v[0], &v[1]); break;
    case 8: ok = PyArg_ParseTupleAndKeywords(args, kwargs, "OOOO", abc, &v[0], &v[1], &v[2], &v[3]); break;
    case 9: ok = PyArg_ParseTupleAndKeywords(args, kwargs, "O(OO)|O;use it properly", abc, &v[0], &v[1], &v[2], &v[3]); break;
    }
    if (!ok) return NULL;
    PyObject *result = PyList_New(0);
    for (int i = 0; i < 4; i++) PyList_Append(result, v[i] ? v[i] : Py_Ellipsis);
    PyObject *count = PyLong_FromLong(number);
    PyList_Append(result, count);
    Py_DECREF(count);
    return result;
}

static PyObject *unpack(PyObject *self, PyObject *all) {
    int least, most, named;
    PyObject *args, *v[3] = {NULL, NULL, NULL};
    if (!PyArg_ParseTuple(all, "iiiO", &named, &least, &most, &args)) return NULL;
    if (!PyArg_UnpackTuple(args, named ? "unpack" : NULL, least, most, &v[0], &v[1], &v[2])) return NULL;
    PyObject *result = PyList_New(0);
    for (int i = 0; i < 3; i++) PyList_Append(result, v[i] ? v[i] : Py_Ellipsis);
    return result;
}

static PyMethodDef methods[] = {
    {"one", one, METH_VARARGS, NULL}, {"shape", shape, METH_VARARGS, NULL}, {"mixed", mixed, METH_VARARGS, NULL},
    {"single", single, METH_O, NULL}, {"keywords", keywords, METH_VARARGS, NULL}, {"unpack", unpack, METH_VARARGS, NULL},
    {NULL, NULL, 0, NULL}};
static struct PyModuleDef module = {PyModuleDef_HEAD_INIT, "argparse_probe", NULL, -1, methods};
PyMODINIT_FUNC PyInit_argparse_probe(void) { return PyModule_Create(&module); }
