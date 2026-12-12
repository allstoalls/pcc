/* Exercise the public C ABI: borrowed reads leave ownership with the container. */
#include "Python.h"
#include <stdint.h>
#include <stdio.h>

static PyObject *lookup(char kind, PyObject *owner, PyObject *key) {
    if (kind == 'l') return PyList_GetItem(owner, 0);
    if (kind == 't') return PyTuple_GetItem(owner, 0);
    if (kind == 'd') return PyDict_GetItem(owner, key);
    if (kind == 'e') return PyDict_GetItemWithError(owner, key);
    return PyDict_GetItemString(owner, "item");
}

static PyObject *equivalent_list(void) {
    PyObject *o = PyList_New(0);
    if (o == 0 || PyList_Append(o, (PyObject *)(uintptr_t)85) != 0) return 0;
    return o;
}

int main(int argc, char **argv) {
    if (argc != 2) return 1;
    char kind = argv[1][0];
    PyObject *child = equivalent_list();
    PyObject *key = PyUnicode_FromString("item");
    PyObject *owner = kind == 'l' ? PyList_New(0) : kind == 't' ? PyTuple_New(1) : PyDict_New();
    if (!child || !key || !owner) return 2;
    if (kind == 'l') {
        if (PyList_Append(owner, child)) return 3;
    } else if (kind == 't') {
        Py_INCREF(child);
        if (PyTuple_SetItem(owner, 0, child)) return 4;
    } else if (PyDict_SetItem(owner, key, child)) return 5;
    Py_ssize_t before = Py_REFCNT(child);
    if (before != 2) return 6;
    for (int i = 0; i < 2; i++) {
        PyObject *borrowed = lookup(kind, owner, key);
        if (borrowed != child || PyList_Size(borrowed) != 1 || Py_REFCNT(child) != before) return 7;
    }
    Py_DECREF(owner);
    if (Py_REFCNT(child) != 1 || PyErr_Occurred()) return 8;
    Py_DECREF(key);
    Py_DECREF(child);
    puts("BORROW_OK");
    return 0;
}
