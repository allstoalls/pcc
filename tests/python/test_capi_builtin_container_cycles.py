"""The cycle collector finds cycles through objects the C API itself creates.

PySlice_New, PySeqIter_New and PyContextVar_New return objects that own
references, so their types carry Py_TPFLAGS_HAVE_GC as in CPython. The same
extension runs under CPython and pcc: it puts such an object and a witness
into the list that the object refers to, and counts the witness's deallocations.
ContextVar.reset must release the value it takes out: a reference that nobody
owns would keep the value from the collector as well.
https://docs.python.org/3.15/c-api/gcsupport.html
"""

import os

import pytest

from tests.python.capi_extension_probe import NO_SHARED_LINKER, run_native, run_reference


EXTENSION = r"""
#include <Python.h>

static long drops;
static PyObject *kept;

static void drop(PyObject *self) {
    ++drops;
    Py_TYPE(self)->tp_free(self);
}

static PyTypeObject witness_type = {
    PyVarObject_HEAD_INIT(NULL, 0)
    .tp_name = "apicycle.Witness", .tp_basicsize = sizeof(PyObject),
    .tp_flags = Py_TPFLAGS_DEFAULT, .tp_dealloc = drop,
};

/* A new container that refers to a list with a witness in it. */
static PyObject *build(long kind, int cycle) {
    PyObject *container = NULL;
    PyObject *list = PyList_New(0);
    PyObject *witness = PyType_GenericAlloc(&witness_type, 0);
    if (list == NULL || witness == NULL || PyList_Append(list, witness) < 0) goto done;
    if (kind == 0) container = PySlice_New(list, NULL, NULL);
    else if (kind == 1) container = PySlice_New(NULL, list, NULL);
    else if (kind == 2) container = PySlice_New(NULL, NULL, list);
    else if (kind == 3) container = PySeqIter_New(list);
    else container = PyContextVar_New("probe", list);
    if (container != NULL && cycle && PyList_Append(list, container) < 0) Py_CLEAR(container);
done:
    Py_XDECREF(witness);
    Py_XDECREF(list);
    return container;
}

static PyObject *make(PyObject *self, PyObject *args) {
    long kind = PyLong_AsLong(PyTuple_GetItem(args, 0));
    long cycle = PyLong_AsLong(PyTuple_GetItem(args, 1));
    drops = 0;
    kept = build(kind, (int)cycle);
    if (kept == NULL) return NULL;
    return PyLong_FromLong(PyType_IS_GC(Py_TYPE(kept)) != 0);
}

static PyObject *release(PyObject *self, PyObject *unused) {
    Py_CLEAR(kept);
    return PyLong_FromLong(drops);
}

static PyObject *dropped(PyObject *self, PyObject *unused) {
    return PyLong_FromLong(drops);
}

/* Set two witnesses, then undo both; the variable stays alive throughout. */
static PyObject *reset(PyObject *self, PyObject *unused) {
    PyObject *tokens[2] = {NULL, NULL}, *answer = NULL;
    PyObject *var = PyContextVar_New("probe", NULL);
    PyObject *name = PyUnicode_FromString("reset");
    long after[2] = {-1, -1};
    drops = 0;
    if (var == NULL || name == NULL) goto done;
    for (int i = 0; i < 2; i++) {
        PyObject *witness = PyType_GenericAlloc(&witness_type, 0);
        if (witness == NULL) goto done;
        tokens[i] = PyContextVar_Set(var, witness);
        Py_DECREF(witness);
        if (tokens[i] == NULL) goto done;
    }
    for (int i = 1; i >= 0; i--) {
        PyObject *result = PyObject_CallMethodOneArg(var, name, tokens[i]);
        if (result == NULL) goto done;
        Py_DECREF(result);
        Py_CLEAR(tokens[i]);
        after[i] = drops;
    }
    answer = PyLong_FromLong(10 * after[1] + after[0]);
done:
    Py_XDECREF(tokens[0]);
    Py_XDECREF(tokens[1]);
    Py_XDECREF(name);
    Py_XDECREF(var);
    return answer;
}

static PyMethodDef methods[] = {
    {"make", make, METH_VARARGS, NULL}, {"release", release, METH_NOARGS, NULL},
    {"dropped", dropped, METH_NOARGS, NULL}, {"reset", reset, METH_NOARGS, NULL}, {NULL, NULL, 0, NULL}
};
static PyModuleDef definition = {
    PyModuleDef_HEAD_INIT, "apicycle", NULL, -1, methods
};
PyMODINIT_FUNC PyInit_apicycle(void) {
    if (PyType_Ready(&witness_type) < 0) return NULL;
    return PyModule_Create(&definition);
}
"""
PROGRAM = """import gc
import apicycle


def main() -> None:
    for kind in range(5):
        is_gc = apicycle.make(kind, 0)
        gc.collect()
        held = apicycle.dropped()
        plain = apicycle.release()
        apicycle.make(kind, 1)
        gc.collect()
        gc.collect()
        held_cycle = apicycle.dropped()
        unreachable = apicycle.release()
        gc.collect()
        print(kind, is_gc, held, plain, held_cycle, unreachable, apicycle.dropped())
    print("reset", apicycle.reset())


main()
"""
# kind, a GC type, then witnesses freed: while held, on release, while the
# cycle is held, on its release, and by the collector.
EXPECTED = "".join(f"{kind} 1 0 1 0 0 1\n" for kind in range(5)) + "reset 12\n"


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=None if os.name == "posix" else "requires a POSIX reference compiler")
def test_cpython_collects_cycles_through_c_api_containers(tmp_path):
    run_reference(tmp_path, "apicycle", EXTENSION, PROGRAM, EXPECTED)


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=NO_SHARED_LINKER)
def test_native_collects_cycles_through_c_api_containers(tmp_path, pcc_runtime_archive, monkeypatch):
    run_native(
        tmp_path, "apicycle", EXTENSION, PROGRAM, EXPECTED,
        {"_PySlice_New", "_PySeqIter_New", "_PyContextVar_New"},
        pcc_runtime_archive, monkeypatch,
    )
