"""PyOS_BeforeFork and its two partners, and fork() called by an extension.

uvloop starts a process with libuv, which calls fork() itself, and runs Python
code in the new process from a pthread_atfork handler. The runtime therefore
has handlers of its own, which run next to the fork.
https://docs.python.org/3.15/c-api/sys.html#c.PyOS_BeforeFork
"""
import pytest

from tests.python.capi_extension_probe import NO_SHARED_LINKER, run_native, run_reference

EXTENSION = r"""
#include <Python.h>
#include <errno.h>
#include <pthread.h>
#include <stdlib.h>
#include <sys/wait.h>
#include <unistd.h>

static PyObject *in_child;
static int told;

static int status_of(PyObject *function) {
    PyObject *value = PyObject_CallNoArgs(function);
    long status = value == NULL ? 100 : PyLong_AsLong(value);
    Py_XDECREF(value);
    PyErr_Clear();
    return (int)status;
}

/* A handler of a library: it allocates, and the child calls Python. */
static void library_prepare(void) { free(malloc(100)); }
static void library_parent(void) { free(malloc(100000)); }
static void library_child(void) {
    if (in_child == NULL) return;
    PyGILState_STATE state = PyGILState_Ensure();
    if (told) PyOS_AfterFork_Child();
    int status = status_of(in_child);
    PyGILState_Release(state);
    _exit(status);
}

static PyObject *collect(pid_t child) {
    int status = -1;
    while (child > 0 && waitpid(child, &status, 0) < 0 && errno == EINTR) {}
    return PyLong_FromLong(WIFEXITED(status) ? WEXITSTATUS(status) : -1 - status);
}

/* told(function): as uvloop starts a process. */
static PyObject *start(PyObject *self, PyObject *function) {
    PyOS_BeforeFork();
    in_child = function;
    told = 1;
    pid_t child = fork();
    in_child = NULL;
    PyOS_AfterFork_Parent();
    return collect(child);
}

/* A fork the interpreter hears nothing about, in or out of the "GIL". */
static PyObject *plain(PyObject *self, PyObject *function) {
    in_child = function;
    told = 0;
    pid_t child = fork();
    in_child = NULL;
    return collect(child);
}

static PyObject *released(PyObject *self, PyObject *function) {
    pid_t child;
    in_child = function;
    told = 0;
    Py_BEGIN_ALLOW_THREADS
    child = fork();
    Py_END_ALLOW_THREADS
    in_child = NULL;
    return collect(child);
}

static void *fork_only(void *result) {
    pid_t child = fork();
    if (child == 0) { free(malloc(5000)); _exit(7); }
    *(pid_t *)result = child;
    return NULL;
}

/* A thread that the interpreter does not know forks. */
static PyObject *foreign(PyObject *self, PyObject *unused) {
    pthread_t thread;
    pid_t child = -1;
    Py_BEGIN_ALLOW_THREADS
    pthread_create(&thread, NULL, fork_only, &child);
    pthread_join(thread, NULL);
    Py_END_ALLOW_THREADS
    return collect(child);
}

static PyMethodDef methods[] = {
    {"start", start, METH_O, NULL}, {"plain", plain, METH_O, NULL},
    {"released", released, METH_O, NULL}, {"foreign", foreign, METH_NOARGS, NULL}, {NULL, NULL, 0, NULL}
};
static PyModuleDef definition = {PyModuleDef_HEAD_INIT, "capifork", NULL, -1, methods};
PyMODINIT_FUNC PyInit_capifork(void) {
    pthread_atfork(library_prepare, library_parent, library_child);
    return PyModule_Create(&definition);
}
"""
PROGRAM = '''import gc
import os
import subprocess
import sys
import threading

import capifork as c

log = []
os.register_at_fork(before=lambda: log.append("before"), after_in_parent=lambda: log.append("parent"),
                    after_in_child=lambda: log.append("child"))


def work():
    # The new process allocates, collects, and starts and joins a thread.
    values = [str(n) * 3 for n in range(2000)]
    loop = []
    loop.append(loop)
    del loop
    gc.collect()
    done = []
    thread = threading.Thread(target=done.append, args=(len(values),))
    thread.start()
    thread.join()
    return 40 + len(log) if done == [2000] else 1


print(c.start(work), log)
log.clear()
print(c.plain(work), c.released(work), c.foreign(), log)

# Other threads allocate all the time.
stop = threading.Event()


def churn():
    kept = []
    while not stop.is_set():
        kept.append([object() for _ in range(20)])
        if len(kept) > 50:
            kept.clear()


threads = [threading.Thread(target=churn) for _ in range(3)]
for thread in threads:
    thread.start()
print({c.start(lambda: len(str(list(range(50)))) % 100) for _ in range(20)})
print({c.foreign() for _ in range(20)})
print({subprocess.run(["/bin/echo", "x"], capture_output=True).stdout for _ in range(5)})
stop.set()
for thread in threads:
    thread.join()

# os.fork() runs the library's handlers too.
sys.stdout.flush()
log.clear()
child = os.fork()
if child == 0:
    os._exit(work())
print(os.waitstatus_to_exitcode(os.waitpid(child, 0)[1]), log)
'''
EXPECTED = """42 ['before', 'parent']
40 40 7 []
{90}
{7}
{b'x\\n'}
42 ['before', 'parent']
"""
SYMBOLS = {"_PyOS_BeforeFork", "_PyOS_AfterFork_Parent", "_PyOS_AfterFork_Child"}


def test_capi_fork_reference(tmp_path):
    run_reference(tmp_path, "capifork", EXTENSION, PROGRAM, EXPECTED)


@pytest.mark.integration
@pytest.mark.skipif(NO_SHARED_LINKER is not None, reason=str(NO_SHARED_LINKER))
def test_capi_fork_pcc(tmp_path, pcc_runtime_archive, monkeypatch):
    run_native(tmp_path, "capifork", EXTENSION, PROGRAM, EXPECTED, SYMBOLS, pcc_runtime_archive, monkeypatch)
