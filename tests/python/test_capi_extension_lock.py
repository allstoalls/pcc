"""One thread at a time runs the code of an extension that relies on a GIL.

The lock is given up where CPython gives up the GIL, so that another thread
gets in while the extension waits.
https://docs.python.org/3/c-api/threads.html#releasing-the-gil-from-extension-code
"""
import os

import pytest

from tests.python.capi_extension_probe import NO_SHARED_LINKER, run_native, run_reference


EXTENSION = r"""
#include <Python.h>
#include <pthread.h>
#include <unistd.h>

/* A free list and a counter with no guard but the GIL. */
typedef struct Node { struct Node *next; long used; } Node;
static Node nodes[4], *free_nodes;
static volatile long counter, inside, met;

static PyObject *turn(PyObject *module, PyObject *count) {
    long clashes = 0;
    for (long at = PyLong_AsLong(count); at > 0; at--) {
        Node *node = free_nodes;
        if (node == NULL) return PyErr_Format(PyExc_RuntimeError, "the free list is empty");
        free_nodes = node->next;
        clashes += node->used++ != 0;
        counter = counter + 1;
        node->used--;
        node->next = free_nodes;
        free_nodes = node;
    }
    return PyLong_FromLong(clashes);
}
static PyObject *total(PyObject *module, PyObject *unused) { return PyLong_FromLong(counter); }

/* Two threads can be here together only while neither holds the lock. */
static PyObject *meet(PyObject *module, PyObject *unused) {
    long seen = 0;
    Py_BEGIN_ALLOW_THREADS
    __atomic_add_fetch(&inside, 1, __ATOMIC_SEQ_CST);
    for (int at = 0; at < 10000 && seen < 2; at++) {
        seen = __atomic_load_n(&inside, __ATOMIC_SEQ_CST);
        usleep(1000);
    }
    Py_END_ALLOW_THREADS
    met += seen;
    return PyLong_FromLong(seen);
}
/* A call back into Python lets another thread in while it waits there. */
static PyObject *call(PyObject *module, PyObject *function) { return PyObject_CallNoArgs(function); }

static void *foreign(void *function) {
    PyGILState_STATE state = PyGILState_Ensure();
    for (int at = 0; at < 1000; at++) counter = counter + 1;
    PyObject *made = PyObject_CallNoArgs(function);
    if (made == NULL) PyErr_Print();
    Py_XDECREF(made);
    PyGILState_Release(state);
    return NULL;
}
static PyObject *from_threads(PyObject *module, PyObject *function) {
    pthread_t threads[4];
    for (int at = 0; at < 4; at++) pthread_create(&threads[at], NULL, foreign, function);
    Py_BEGIN_ALLOW_THREADS
    for (int at = 0; at < 4; at++) pthread_join(threads[at], NULL);
    Py_END_ALLOW_THREADS
    Py_RETURN_NONE;
}
static PyMethodDef methods[] = {
    {"turn", turn, METH_O, NULL}, {"total", total, METH_NOARGS, NULL}, {"meet", meet, METH_NOARGS, NULL},
    {"call", call, METH_O, NULL}, {"from_threads", from_threads, METH_O, NULL}, {NULL}};
static PyModuleDef module = {PyModuleDef_HEAD_INIT, "gilguard", NULL, -1, methods};
PyMODINIT_FUNC PyInit_gilguard(void) {
    for (int at = 0; at < 4; at++) { nodes[at].next = free_nodes; free_nodes = &nodes[at]; }
    return PyModule_Create(&module);
}
"""
PROGRAM = """
import threading
import gilguard

clashes = []


def together(function, count):
    threads = [threading.Thread(target=function) for _ in range(count)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()


def work():
    for _ in range(300):
        clashes.append(gilguard.turn(1000))


together(work, 4)
print(gilguard.total(), sum(clashes))

seen = []
together(lambda: seen.append(gilguard.meet()), 2)
print(seen)

first, second = threading.Event(), threading.Event()


def one():
    first.set()
    return second.wait(20)


def other():
    first.wait(20)
    gilguard.turn(1)
    second.set()


answers = []
helper = threading.Thread(target=other)
helper.start()
answers.append(gilguard.call(one))
helper.join()
print(answers)

calls = []
gilguard.from_threads(lambda: calls.append(gilguard.turn(10)))
print(len(calls), gilguard.total())
"""
OUTPUT = """\
1200000 0
[2, 2]
[True]
4 1204041
"""


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=None if os.name == "posix" else "requires a C compiler driver")
def test_cpython_reference(tmp_path):
    run_reference(tmp_path, "gilguard", EXTENSION, PROGRAM, OUTPUT)


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=NO_SHARED_LINKER)
def test_owned_extension(tmp_path, pcc_runtime_archive, monkeypatch):
    run_native(tmp_path, "gilguard", EXTENSION, PROGRAM, OUTPUT, {"_PyEval_SaveThread", "_PyGILState_Ensure"},
               pcc_runtime_archive, monkeypatch)
