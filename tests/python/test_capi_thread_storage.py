"""PEP 539 and the module state of a heap type created by an extension.

https://peps.python.org/pep-0539/
https://docs.python.org/3/c-api/type.html#c.PyType_GetModuleState
"""

import os

import pytest

from tests.python.capi_extension_probe import NO_SHARED_LINKER, run_native, run_reference


EXTENSION = r"""
#include <Python.h>
#include <pthread.h>

static Py_tss_t key = Py_tss_NEEDS_INIT;
static int parent, child, child_ok;

static void *worker(void *unused) {
    child_ok = PyThread_tss_get(&key) == NULL &&
               PyThread_tss_set(&key, &child) == 0 &&
               PyThread_tss_get(&key) == &child;
    return NULL;
}

static PyObject *exercise(PyObject *module, PyObject *unused) {
    Py_tss_t *other = PyThread_tss_alloc();
    pthread_t thread;
    if (!other) return PyErr_NoMemory();
    int ok = !PyThread_tss_is_created(other) && !PyThread_tss_is_created(&key) &&
             PyThread_tss_create(&key) == 0 && PyThread_tss_create(other) == 0 &&
             PyThread_tss_set(&key, &parent) == 0 && PyThread_tss_create(&key) == 0 &&
             PyThread_tss_get(&key) == &parent && PyThread_tss_get(other) == NULL;
    if (ok && pthread_create(&thread, NULL, worker, NULL) == 0) {
        ok = pthread_join(thread, NULL) == 0 && child_ok && PyThread_tss_get(&key) == &parent;
    } else {
        ok = 0;
    }
    PyThread_tss_delete(&key);
    PyThread_tss_delete(&key);
    ok = ok && !PyThread_tss_is_created(&key) && PyThread_tss_create(&key) == 0 &&
         PyThread_tss_get(&key) == NULL && PyThread_tss_set(&key, &parent) == 0 &&
         PyThread_tss_set(&key, NULL) == 0 && PyThread_tss_get(&key) == NULL;
    PyThread_tss_delete(&key);
    PyThread_tss_free(other);
    PyThread_tss_free(NULL);

    static PyType_Slot slots[] = {{0, NULL}};
    static PyType_Spec spec = {"storage.Item", sizeof(PyObject), 0, Py_TPFLAGS_DEFAULT, slots};
    PyObject *type = PyType_FromModuleAndSpec(module, &spec, NULL);
    if (!type) return NULL;
    void *state = PyType_GetModuleState((PyTypeObject *)type);
    Py_DECREF(type);
    if (!state) return NULL;
    ok = ok && state == PyModule_GetState(module);
    return PyLong_FromLong(ok);
}

static PyMethodDef methods[] = {
    {"exercise", exercise, METH_NOARGS, NULL}, {NULL, NULL, 0, NULL}
};
static PyModuleDef module = {PyModuleDef_HEAD_INIT, "storage", NULL, sizeof(int), methods};
PyMODINIT_FUNC PyInit_storage(void) { return PyModule_Create(&module); }
"""

PROGRAM = "import storage\nprint(storage.exercise(), storage.exercise())\n"


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=None if os.name == "posix" else "requires pthreads")
def test_cpython_reference(tmp_path):
    run_reference(tmp_path, "storage", EXTENSION, PROGRAM, "1 1\n")


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=NO_SHARED_LINKER)
def test_owned_extension(tmp_path, pcc_runtime_archive, monkeypatch):
    symbols = {"_PyThread_tss_" + name for name in ("alloc", "free", "create", "delete", "is_created", "get", "set")}
    run_native(tmp_path, "storage", EXTENSION, PROGRAM, "1 1\n", symbols | {"_PyType_GetModuleState"},
               pcc_runtime_archive, monkeypatch)
