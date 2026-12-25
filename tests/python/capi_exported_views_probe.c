/* Objects that export memory of several shapes, for memoryview(). */
#include <Python.h>

typedef struct {
    PyObject_HEAD
    int kind;
    Py_ssize_t held;
    double grid[6];
    long numbers[4];
} Export;

static Py_ssize_t grid_shape[2] = {2, 3}, grid_strides[2] = {24, 8}, turned_strides[2] = {-24, 16};
static Py_ssize_t turned_shape[2] = {2, 2}, many[65], released;
static const char record[] = "T{l:first:l:second_member_with_a_long_name:}";

static int acquire(PyObject *self, Py_buffer *view, int flags) {
    Export *e = (Export *)self;
    if (e->kind == 6) {
        PyErr_SetString(PyExc_BufferError, "nothing to show");
        return -1;
    }
    if (e->kind != 1 && (flags & PyBUF_WRITABLE)) {
        PyErr_SetString(PyExc_BufferError, "read only");
        return -1;
    }
    memset(view, 0, sizeof *view);
    view->readonly = e->kind != 1;
    if (e->kind == 0) {          /* bytes without a shape and a format */
        view->buf = (void *)"plain text"; view->len = 10; view->itemsize = 1; view->ndim = 1;
    } else if (e->kind == 1) {   /* a writable grid in C order */
        view->buf = e->grid; view->len = sizeof e->grid; view->itemsize = 8; view->ndim = 2;
        view->format = "d"; view->shape = grid_shape; view->strides = grid_strides;
    } else if (e->kind == 2) {   /* two of its columns, the last row first */
        view->buf = e->grid + 3; view->len = 32; view->itemsize = 8; view->ndim = 2;
        view->format = "d"; view->shape = turned_shape; view->strides = turned_strides;
    } else if (e->kind == 3) {   /* one number */
        view->buf = e->numbers; view->len = sizeof(long); view->itemsize = sizeof(long); view->ndim = 0; view->format = "l";
    } else if (e->kind == 4) {   /* records, whose format is a long text */
        view->buf = e->numbers; view->len = sizeof e->numbers; view->itemsize = 2 * sizeof(long); view->ndim = 1;
        view->format = (char *)record;
    } else if (e->kind == 5) {   /* nothing, at no address */
        view->itemsize = 4; view->ndim = 1; view->format = "i";
    } else {
        view->buf = e->grid; view->len = 8; view->itemsize = 8; view->ndim = 65; view->shape = many; view->strides = many;
    }
    e->held++;
    Py_INCREF(self);
    view->obj = self;
    return 0;
}

static void give_back(PyObject *self, Py_buffer *view) {
    ((Export *)self)->held--;
    released++;
}

static PyObject *export_new(PyTypeObject *type, PyObject *args, PyObject *kwds) {
    int kind;
    if (!PyArg_ParseTuple(args, "i", &kind)) return NULL;
    Export *e = (Export *)type->tp_alloc(type, 0);
    if (!e) return NULL;
    e->kind = kind;
    for (int i = 0; i < 6; i++) e->grid[i] = i + 0.5;
    for (int i = 0; i < 4; i++) e->numbers[i] = 10 * i + 7;
    return (PyObject *)e;
}

static PyObject *get_held(PyObject *self, void *closure) { return PyLong_FromSsize_t(((Export *)self)->held); }
static PyGetSetDef getset[] = {{"held", get_held, NULL, NULL, NULL}, {NULL, NULL, NULL, NULL, NULL}};
static PyBufferProcs buffer = {acquire, give_back};
static PyTypeObject ExportType = {
    PyVarObject_HEAD_INIT(NULL, 0)
    .tp_name = "viewprobe.Export",
    .tp_basicsize = sizeof(Export),
    .tp_flags = Py_TPFLAGS_DEFAULT | Py_TPFLAGS_BASETYPE,
    .tp_new = export_new,
    .tp_getset = getset,
    .tp_as_buffer = &buffer,
};

/* What C code reads from a view: its own record, and a new request to it. */
static PyObject *describe(PyObject *module, PyObject *view) {
    if (!PyMemoryView_Check(view)) return PyErr_Format(PyExc_TypeError, "no view");
    Py_buffer *own = PyMemoryView_GET_BUFFER(view), taken;
    PyObject *base = PyMemoryView_GET_BASE(view);
    if (PyObject_GetBuffer(view, &taken, PyBUF_FULL_RO) != 0) return NULL;
    PyObject *result = Py_BuildValue("(sisnnOOO)", own->format, own->ndim, taken.format, taken.len, taken.itemsize,
        base == own->obj ? Py_True : Py_False, base, taken.obj == view ? Py_True : Py_False);
    PyBuffer_Release(&taken);
    return result;
}
static PyObject *from_c(PyObject *module, PyObject *obj) { return PyMemoryView_FromObject(obj); }
static PyObject *count(PyObject *module, PyObject *ignored) { return PyLong_FromSsize_t(released); }

static PyMethodDef methods[] = {
    {"describe", describe, METH_O, NULL}, {"from_c", from_c, METH_O, NULL}, {"released", count, METH_NOARGS, NULL},
    {NULL, NULL, 0, NULL}};
static PyModuleDef module = {PyModuleDef_HEAD_INIT, "viewprobe", NULL, -1, methods};
PyMODINIT_FUNC PyInit_viewprobe(void) {
    if (PyType_Ready(&ExportType) < 0) return NULL;
    PyObject *m = PyModule_Create(&module);
    if (m && PyModule_AddObjectRef(m, "Export", (PyObject *)&ExportType) < 0) return NULL;
    return m;
}
