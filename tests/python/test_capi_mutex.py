"""PyMutex contention in a real extension, both attached and detached.

https://docs.python.org/3/c-api/init.html#c.PyMutex_Lock
"""
import os
import sys

import pytest

from tests.python.capi_extension_probe import NO_SHARED_LINKER, run_native, run_reference


EXTENSION = r"""
#include <Python.h>
#include <pthread.h>
#include <unistd.h>

/* Adjacent, independently held mutexes must not share a lock word. */
static struct {
    unsigned char before;
    PyMutex outer;
    PyMutex inner;
    unsigned char after;
} locks;
static int ready, waiting, finished;

static void *owner(void *unused) {
    PyMutex_Lock(&locks.inner);
    __atomic_store_n(&ready, 1, __ATOMIC_RELEASE);
    while (!__atomic_load_n(&waiting, __ATOMIC_ACQUIRE)) usleep(100);
    usleep(30000);
    __atomic_store_n(&finished, 1, __ATOMIC_RELAXED);
    PyMutex_Unlock(&locks.inner);
    return NULL;
}

static int contend(void) {
    pthread_t thread;
    ready = waiting = finished = 0;
    locks.before = 37;
    locks.after = 83;
    if (pthread_create(&thread, NULL, owner, NULL)) return -1;
    PyMutex_Lock(&locks.outer);
    while (!__atomic_load_n(&ready, __ATOMIC_ACQUIRE)) usleep(100);
    __atomic_store_n(&waiting, 1, __ATOMIC_RELEASE);
    PyMutex_Lock(&locks.inner);
    int observed = __atomic_load_n(&finished, __ATOMIC_RELAXED);
    PyMutex_Unlock(&locks.inner);
    PyMutex_Unlock(&locks.outer);
    if (pthread_join(thread, NULL)) return -2;
    if (sizeof(PyMutex) != 1 || locks.before != 37 || locks.after != 83) return -3;
    return observed;
}

static PyObject *check(PyObject *self, PyObject *args) {
    int attached = contend();
    int detached;
    Py_BEGIN_ALLOW_THREADS
    detached = contend();
    Py_END_ALLOW_THREADS
    return PyLong_FromLong(10 * attached + detached);
}

static PyMethodDef methods[] = {
    {"check", check, METH_NOARGS, NULL}, {NULL, NULL, 0, NULL}};
static PyModuleDef module = {PyModuleDef_HEAD_INIT, "mutexprobe", NULL, -1, methods};
PyMODINIT_FUNC PyInit_mutexprobe(void) { return PyModule_Create(&module); }
"""
PROGRAM = "import mutexprobe\nprint(mutexprobe.check())\nprint(mutexprobe.check())\n"


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=None if os.name == "posix" and sys.version_info >= (3, 13)
                      else "requires pthreads and CPython PyMutex")
def test_cpython_mutex_reference(tmp_path):
    run_reference(tmp_path, "mutexprobe", EXTENSION, PROGRAM, "11\n11\n")


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=NO_SHARED_LINKER)
def test_owned_mutex_extension(tmp_path, pcc_runtime_archive, monkeypatch):
    run_native(tmp_path, "mutexprobe", EXTENSION, PROGRAM, "11\n11\n",
               {"_PyMutex_Lock", "_PyMutex_Unlock"}, pcc_runtime_archive, monkeypatch)
