"""PyThread locks, PyList_SetSlice and Py_FatalError in a real extension.

https://docs.python.org/3/c-api/init.html#c.Py_FatalError
https://docs.python.org/3/c-api/list.html#c.PyList_SetSlice
"""
import os

import pytest

from tests.python.capi_extension_probe import NO_SHARED_LINKER, run_native, run_reference


EXTENSION = r"""
#include <Python.h>
#include <pythread.h>
#include <pthread.h>
#include <unistd.h>

static PyThread_type_lock lock;
static int waiting, counter;

static void *release_later(void *unused) {
    while (!__atomic_load_n(&waiting, __ATOMIC_ACQUIRE)) usleep(100);
    usleep(20000);
    counter = 1;
    PyThread_release_lock(lock);  /* another thread acquired it */
    return NULL;
}

static void *add(void *unused) {
    for (int i = 0; i < 2000; i++) {
        PyThread_acquire_lock(lock, WAIT_LOCK);
        counter = counter + 1;
        PyThread_release_lock(lock);
    }
    return NULL;
}

static PyObject *locks(PyObject *self, PyObject *args) {
    pthread_t threads[3];
    int seen[7], n = 0;
    counter = waiting = 0;
    lock = PyThread_allocate_lock();
    if (!lock) return PyErr_NoMemory();
    seen[n++] = PyThread_acquire_lock(lock, NOWAIT_LOCK);
    seen[n++] = PyThread_acquire_lock(lock, NOWAIT_LOCK);
    seen[n++] = PyThread_acquire_lock_timed(lock, 0, 0);
    seen[n++] = PyThread_acquire_lock_timed(lock, 2000, 0);
    if (pthread_create(&threads[0], NULL, release_later, NULL)) return PyErr_NoMemory();
    Py_BEGIN_ALLOW_THREADS
    __atomic_store_n(&waiting, 1, __ATOMIC_RELEASE);
    seen[n++] = PyThread_acquire_lock(lock, WAIT_LOCK);
    pthread_join(threads[0], NULL);
    seen[n++] = counter;
    PyThread_release_lock(lock);
    counter = 0;
    for (int i = 0; i < 3; i++) pthread_create(&threads[i], NULL, add, NULL);
    for (int i = 0; i < 3; i++) pthread_join(threads[i], NULL);
    Py_END_ALLOW_THREADS
    seen[n++] = PyThread_acquire_lock_timed(lock, -1, 0);
    PyThread_release_lock(lock);
    PyThread_free_lock(lock);
    return Py_BuildValue("(iiiiiiii)", seen[0], seen[1], seen[2], seen[3], seen[4], seen[5], seen[6], counter);
}

static PyObject *slice(PyObject *self, PyObject *args) {
    PyObject *list, *items;
    Py_ssize_t low, high;
    if (!PyArg_ParseTuple(args, "OnnO", &list, &low, &high, &items)) return NULL;
    if (PyList_SetSlice(list, low, high, items == Py_None ? NULL : items) < 0) return NULL;
    Py_RETURN_NONE;
}

static PyObject *fatal(PyObject *self, PyObject *args) {
    Py_FatalError("stopped by the test");
    Py_RETURN_NONE;
}

static PyMethodDef methods[] = {
    {"locks", locks, METH_NOARGS, NULL}, {"slice", slice, METH_VARARGS, NULL},
    {"fatal", fatal, METH_NOARGS, NULL}, {NULL, NULL, 0, NULL}};
static PyModuleDef module = {PyModuleDef_HEAD_INIT, "lockprobe", NULL, -1, methods};
PyMODINIT_FUNC PyInit_lockprobe(void) { return PyModule_Create(&module); }
"""
PROGRAM = """
import lockprobe


class Named(list):
    pass


print(lockprobe.locks())
for low, high, items in ((1, 3, [7, 8, 9]), (-5, 2, []), (2, 1, (5,)), (9, 12, [6]), (0, 99, None), (1, -1, None),
                         (0, 0, 'ab')):
    values = [0, 1, 2, 3]
    lockprobe.slice(values, low, high, items)
    print(low, high, values)
named = Named([1, 2, 3])
lockprobe.slice(named, 1, 2, named)
print(type(named).__name__, named)
for bad in ((1, 2), 5):
    try:
        lockprobe.slice(bad, 0, 0, [])
    except SystemError:
        print('SystemError')
try:
    lockprobe.slice([1], 0, 1, 5)
except TypeError:
    print('TypeError')
"""
OUTPUT = """(1, 0, 0, 0, 1, 1, 1, 6000)
1 3 [0, 7, 8, 9, 3]
-5 2 [2, 3]
2 1 [0, 1, 5, 2, 3]
9 12 [0, 1, 2, 3, 6]
0 99 []
1 -1 [0, 1, 2, 3]
0 0 ['a', 'b', 0, 1, 2, 3]
Named [1, 1, 2, 3, 3]
SystemError
SystemError
TypeError
"""


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=None if os.name == "posix" else "requires pthreads")
def test_cpython_reference(tmp_path):
    run_reference(tmp_path, "lockprobe", EXTENSION, PROGRAM, OUTPUT)


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=NO_SHARED_LINKER)
def test_owned_extension(tmp_path, pcc_runtime_archive, monkeypatch):
    run_native(tmp_path, "lockprobe", EXTENSION, PROGRAM, OUTPUT,
               {"_PyThread_allocate_lock", "_PyThread_acquire_lock", "_PyList_SetSlice", "_Py_FatalError"},
               pcc_runtime_archive, monkeypatch)
