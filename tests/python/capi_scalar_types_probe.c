/* Scalar types as a numeric package defines them: a float and a complex
 * below Python's own types, an integer that is no int, and a pair whose
 * comparison answers with a pair instead of a bool. */
#include <Python.h>

typedef struct {
    PyObject_HEAD
    long first;
    long second;
} PairObject;

static PyTypeObject Pair_Type;

static PyObject *pair_make(long first, long second)
{
    PairObject *made = PyObject_New(PairObject, &Pair_Type);
    if (made == NULL) {
        return NULL;
    }
    made->first = first;
    made->second = second;
    return (PyObject *)made;
}

static PyObject *pair_new(PyTypeObject *type, PyObject *args, PyObject *kwds)
{
    long first, second;
    (void)type;
    (void)kwds;
    if (!PyArg_ParseTuple(args, "ll", &first, &second)) {
        return NULL;
    }
    return pair_make(first, second);
}

static PyObject *pair_repr(PyObject *self)
{
    PairObject *pair = (PairObject *)self;
    return PyUnicode_FromFormat("Pair(%ld, %ld)", pair->first, pair->second);
}

static int compare(long left, long right, int op)
{
    switch (op) {
    case Py_LT: return left < right;
    case Py_LE: return left <= right;
    case Py_EQ: return left == right;
    case Py_NE: return left != right;
    case Py_GT: return left > right;
    default: return left >= right;
    }
}

static PyObject *pair_richcompare(PyObject *left, PyObject *right, int op)
{
    PairObject *a = (PairObject *)left, *b = (PairObject *)right;
    if (!Py_IS_TYPE(left, &Pair_Type) || !Py_IS_TYPE(right, &Pair_Type)) {
        Py_RETURN_NOTIMPLEMENTED;
    }
    return pair_make(compare(a->first, b->first, op), compare(a->second, b->second, op));
}

static int pair_bool(PyObject *self)
{
    if (((PairObject *)self)->first == ((PairObject *)self)->second) {
        return ((PairObject *)self)->first != 0;
    }
    PyErr_SetString(PyExc_ValueError, "the truth of a mixed pair is ambiguous");
    return -1;
}

static PyNumberMethods pair_number = {.nb_bool = pair_bool};

static PyTypeObject Pair_Type = {
    PyVarObject_HEAD_INIT(NULL, 0)
    .tp_name = "scalarprobe.Pair",
    .tp_basicsize = sizeof(PairObject),
    .tp_flags = Py_TPFLAGS_DEFAULT,
    .tp_new = pair_new,
    .tp_repr = pair_repr,
    .tp_richcompare = pair_richcompare,
    .tp_as_number = &pair_number,
};

/* An integer by __index__ only. */
typedef struct {
    PyObject_HEAD
    long value;
} WholeObject;

static PyObject *whole_new(PyTypeObject *type, PyObject *args, PyObject *kwds)
{
    long value;
    WholeObject *made;
    (void)kwds;
    if (!PyArg_ParseTuple(args, "l", &value)) {
        return NULL;
    }
    made = (WholeObject *)type->tp_alloc(type, 0);
    if (made != NULL) {
        made->value = value;
    }
    return (PyObject *)made;
}

static PyObject *whole_index(PyObject *self)
{
    return PyLong_FromLong(((WholeObject *)self)->value);
}

static PyObject *whole_round(PyObject *self, PyObject *args)
{
    PyObject *digits = NULL;
    if (!PyArg_ParseTuple(args, "|O", &digits)) {
        return NULL;
    }
    if (digits == NULL) {
        return PyUnicode_FromFormat("round(%ld)", ((WholeObject *)self)->value);
    }
    return PyUnicode_FromFormat("round(%ld, %R)", ((WholeObject *)self)->value, digits);
}

static int whole_getbuffer(PyObject *self, Py_buffer *view, int flags)
{
    return PyBuffer_FillInfo(view, self, &((WholeObject *)self)->value, 2, 1, flags);
}

static PyMethodDef whole_methods[] = {
    {"__round__", whole_round, METH_VARARGS, NULL},
    {NULL, NULL, 0, NULL},
};

static PyNumberMethods whole_number = {.nb_index = whole_index};
static PyBufferProcs whole_buffer = {.bf_getbuffer = whole_getbuffer};

static PyTypeObject Whole_Type = {
    PyVarObject_HEAD_INIT(NULL, 0)
    .tp_name = "scalarprobe.Whole",
    .tp_basicsize = sizeof(WholeObject),
    .tp_flags = Py_TPFLAGS_DEFAULT,
    .tp_new = whole_new,
    .tp_methods = whole_methods,
    .tp_as_number = &whole_number,
    .tp_as_buffer = &whole_buffer,
};

/* A float whose own operators answer with text, so the type that answered
 * shows. */
static PyObject *double_add(PyObject *left, PyObject *right)
{
    return PyUnicode_FromFormat("Double.add(%s, %s)", Py_TYPE(left)->tp_name, Py_TYPE(right)->tp_name);
}

static PyNumberMethods double_number = {.nb_add = double_add};

static PyTypeObject Double_Type = {
    PyVarObject_HEAD_INIT(NULL, 0)
    .tp_name = "scalarprobe.Double",
    .tp_flags = Py_TPFLAGS_DEFAULT | Py_TPFLAGS_BASETYPE,
    .tp_as_number = &double_number,
};

static PyTypeObject Complex_Type = {
    PyVarObject_HEAD_INIT(NULL, 0)
    .tp_name = "scalarprobe.Complex",
    .tp_flags = Py_TPFLAGS_DEFAULT | Py_TPFLAGS_BASETYPE,
};

/* A type below str and one below bytes whose second base has numbers. Their
 * tables come from the first base alone, so they are no numbers themselves,
 * though they find the second base's methods by name. */
static PyObject *measure_float(PyObject *self)
{
    (void)self;
    return PyFloat_FromDouble(1.5);
}

static PyObject *measure_absolute(PyObject *self)
{
    return PyUnicode_FromFormat("abs(%s)", Py_TYPE(self)->tp_name);
}

static PyObject *measure_negative(PyObject *self)
{
    return PyUnicode_FromFormat("neg(%s)", Py_TYPE(self)->tp_name);
}

static PyObject *measure_positive(PyObject *self)
{
    return PyUnicode_FromFormat("pos(%s)", Py_TYPE(self)->tp_name);
}

static PyObject *measure_invert(PyObject *self)
{
    return PyUnicode_FromFormat("invert(%s)", Py_TYPE(self)->tp_name);
}

static PyObject *measure_add(PyObject *left, PyObject *right)
{
    return PyUnicode_FromFormat("Measure.add(%s, %s)", Py_TYPE(left)->tp_name, Py_TYPE(right)->tp_name);
}

static PyObject *measure_multiply(PyObject *left, PyObject *right)
{
    return PyUnicode_FromFormat("Measure.multiply(%s, %s)", Py_TYPE(left)->tp_name, Py_TYPE(right)->tp_name);
}

static PyNumberMethods measure_number = {
    .nb_float = measure_float, .nb_absolute = measure_absolute, .nb_negative = measure_negative,
    .nb_positive = measure_positive, .nb_invert = measure_invert, .nb_add = measure_add,
    .nb_multiply = measure_multiply,
};

static PyTypeObject Measure_Type = {
    PyVarObject_HEAD_INIT(NULL, 0)
    .tp_name = "scalarprobe.Measure",
    .tp_basicsize = sizeof(PyObject),
    .tp_flags = Py_TPFLAGS_DEFAULT | Py_TPFLAGS_BASETYPE,
    .tp_new = PyType_GenericNew,
    .tp_as_number = &measure_number,
};

/* A sequence of 0, 10, 20 without a __reversed__. */
static Py_ssize_t row_length(PyObject *self)
{
    (void)self;
    return 3;
}

static PyObject *row_item(PyObject *self, Py_ssize_t index)
{
    (void)self;
    if (index < 0 || index >= 3) {
        PyErr_SetString(PyExc_IndexError, "row index out of range");
        return NULL;
    }
    return PyLong_FromSsize_t(index * 10);
}

static PySequenceMethods row_sequence = {.sq_length = row_length, .sq_item = row_item};

static PyTypeObject Row_Type = {
    PyVarObject_HEAD_INIT(NULL, 0)
    .tp_name = "scalarprobe.Row",
    .tp_basicsize = sizeof(PyObject),
    .tp_flags = Py_TPFLAGS_DEFAULT,
    .tp_new = PyType_GenericNew,
    .tp_as_sequence = &row_sequence,
};

static PyTypeObject Letters_Type = {
    PyVarObject_HEAD_INIT(NULL, 0)
    .tp_name = "scalarprobe.Letters",
    .tp_flags = Py_TPFLAGS_DEFAULT | Py_TPFLAGS_BASETYPE,
};

static PyTypeObject Octets_Type = {
    PyVarObject_HEAD_INIT(NULL, 0)
    .tp_name = "scalarprobe.Octets",
    .tp_flags = Py_TPFLAGS_DEFAULT | Py_TPFLAGS_BASETYPE,
};

static PyObject *rich_compare(PyObject *self, PyObject *args)
{
    PyObject *left, *right;
    int op;
    (void)self;
    if (!PyArg_ParseTuple(args, "OOi", &left, &right, &op)) {
        return NULL;
    }
    return PyObject_RichCompare(left, right, op);
}

static PyObject *rich_compare_bool(PyObject *self, PyObject *args)
{
    PyObject *left, *right;
    int op, answer;
    (void)self;
    if (!PyArg_ParseTuple(args, "OOi", &left, &right, &op)) {
        return NULL;
    }
    answer = PyObject_RichCompareBool(left, right, op);
    if (answer < 0) {
        return NULL;
    }
    return PyLong_FromLong(answer);
}

static PyMethodDef module_methods[] = {
    {"rich_compare", rich_compare, METH_VARARGS, NULL},
    {"rich_compare_bool", rich_compare_bool, METH_VARARGS, NULL},
    {NULL, NULL, 0, NULL},
};

static struct PyModuleDef module = {
    PyModuleDef_HEAD_INIT, "scalarprobe", NULL, -1, module_methods, NULL, NULL, NULL, NULL,
};

PyMODINIT_FUNC PyInit_scalarprobe(void)
{
    PyObject *made = PyModule_Create(&module);
    if (made == NULL) {
        return NULL;
    }
    Double_Type.tp_base = &PyFloat_Type;
    Complex_Type.tp_base = &PyComplex_Type;
    if (PyModule_AddType(made, &Pair_Type) < 0 || PyModule_AddType(made, &Whole_Type) < 0
        || PyModule_AddType(made, &Double_Type) < 0 || PyModule_AddType(made, &Complex_Type) < 0
        || PyModule_AddType(made, &Measure_Type) < 0 || PyModule_AddType(made, &Row_Type) < 0) {
        Py_DECREF(made);
        return NULL;
    }
    Letters_Type.tp_base = &PyUnicode_Type;
    Letters_Type.tp_bases = PyTuple_Pack(2, &PyUnicode_Type, &Measure_Type);
    Octets_Type.tp_base = &PyBytes_Type;
    Octets_Type.tp_bases = PyTuple_Pack(2, &PyBytes_Type, &Measure_Type);
    if (Letters_Type.tp_bases == NULL || PyModule_AddType(made, &Letters_Type) < 0
        || Octets_Type.tp_bases == NULL || PyModule_AddType(made, &Octets_Type) < 0) {
        Py_DECREF(made);
        return NULL;
    }
    return made;
}
