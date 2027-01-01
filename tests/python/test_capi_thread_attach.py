"""PyGILState_Ensure/Release attach and detach a raw thread, and
PyEval_SaveThread/RestoreThread detach a thread around a blocking call.

Both pairs were no-ops. A raw thread that called PyGILState_Ensure stayed
outside the live set, and after its last Release it was not removed from it
when the runtime had registered it on its own. A thread blocked in
pthread_join between PyEval_SaveThread and PyEval_RestoreThread still
counted as running, so another thread's collection, which stops the world,
waited for it forever. CPython attaches a thread state in Ensure, deletes the
one Ensure created at the outermost Release, and detaches it in SaveThread.

A library that runs between SaveThread and RestoreThread may call back, and
the callback calls Ensure before it uses objects. The thread stayed detached
then, so a collection could run beside the callback. The proof of the stop
protocol (pcc/proof/world_runs.py) lets a detached thread write only after it
has come back, which is how this was found.
"""
from pathlib import Path
import os
import subprocess

import pytest

from _gc_substrate_common import _compile_runtime_probe


ATTACH_PROBE = r'''
#include "py_internal.h"
#include <pthread.h>
#include <stdatomic.h>
#include <stdint.h>
#include <stdio.h>
#include <unistd.h>

typedef int PyGILState_STATE;
extern PyGILState_STATE PyGILState_Ensure(void);
extern void PyGILState_Release(PyGILState_STATE state);
extern void *PyEval_SaveThread(void);
extern void PyEval_RestoreThread(void *state);
extern int64_t pcc_thread_registered(void);
extern void *PyThreadState_Get(void);
extern void *PyThreadState_GetUnchecked(void);
extern void *PyGILState_GetThisThreadState(void);
extern void *PyInterpreterState_Main(void);
extern PyObject *PyInterpreterState_GetDict(void *);

static PyObject *shared;
static void *main_state;
static PyObject *shared_dict;
static atomic_int main_waiting;

static void *worker(void *unused) {
    (void)unused;
    /* Not attached yet: wait until the main thread is in pthread_join. */
    while (atomic_load_explicit(&main_waiting, memory_order_acquire) == 0) {
        sched_yield();
    }
    usleep(20000);
    if (pcc_thread_registered() != 0) return (void *)1;
    if (PyThreadState_GetUnchecked() != NULL) return (void *)6;
    if (PyGILState_GetThisThreadState() != NULL) return (void *)10;
    PyGILState_STATE outer = PyGILState_Ensure();
    if (pcc_thread_registered() != 1) return (void *)2;
    void *state = PyThreadState_GetUnchecked();
    if (!state || state == main_state || state != PyThreadState_Get()) return (void *)7;
    if (*(void **)state != PyInterpreterState_Main() ||
        PyInterpreterState_GetDict(*(void **)state) != shared_dict) return (void *)8;
    PyGILState_STATE inner = PyGILState_Ensure();
    for (int64_t i = 0; i < 20000; i++) {
        py_list_append(shared, py_int_from_i64(i));
    }
    /* A collection stops the world. The main thread waits in pthread_join
     * inside PyEval_SaveThread, so it must not hold the stop up. */
    if (py_gc_collect() < 0) return (void *)3;
    PyGILState_Release(inner);
    if (pcc_thread_registered() != 1) return (void *)4;
    PyGILState_Release(outer);
    if (pcc_thread_registered() != 0) return (void *)5;
    if (PyThreadState_GetUnchecked() != NULL) return (void *)9;
    return 0;
}

int main(void) {
    if (pcc_current_thread_id() <= 0) return 2;
    main_state = PyThreadState_GetUnchecked();
    if (!main_state || main_state != PyThreadState_Get()) return 20;
    shared_dict = PyInterpreterState_GetDict(PyInterpreterState_Main());
    if (!shared_dict || PyInterpreterState_GetDict(NULL)) return 21;
    shared = py_list_new(0);
    if (shared == 0) return 3;
    pcc_gc_pin(shared);
    /* Ensure on an attached thread nests; its Release keeps it attached. */
    PyGILState_STATE state = PyGILState_Ensure();
    PyGILState_Release(state);
    if (pcc_thread_registered() != 1) return 4;
    pthread_t thread;
    if (pthread_create(&thread, 0, worker, 0) != 0) return 5;
    for (int64_t i = 0; i < 20000; i++) {
        PyObject *item = py_list_new(0);
        if (item == 0) return 6;
        py_list_append(shared, item);
        py_decref(item);
    }
    atomic_store_explicit(&main_waiting, 1, memory_order_release);
    void *saved = PyEval_SaveThread();
    if (PyThreadState_GetUnchecked() != NULL) return 22;
    if (PyGILState_GetThisThreadState() != main_state) return 24;
    /* A contended PyMutex in this region must leave the caller detached.
     * A second exit would replace its frame and count it twice. */
    int64_t nested = pcc_thread_blocking_enter(__builtin_frame_address(0));
    if (nested != 0) return 9;
    pcc_thread_blocking_leave(nested);
    void *result = 0;
    int joined = pthread_join(thread, &result);
    PyEval_RestoreThread(saved);
    if (PyThreadState_GetUnchecked() != main_state) return 23;
    if (joined != 0) return 7;
    if (result != 0) return 10 + (int)(intptr_t)result;
    if (py_list_len(shared) != 40000) return 8;
    printf("attach-ok\n");
    return 0;
}
'''


def test_gilstate_attaches_and_save_thread_detaches(
    tmp_path: Path
):
    executable = _compile_runtime_probe(
        tmp_path, kind="pcc_python", threaded=True,
        stem="capi_thread_attach", source_text=ATTACH_PROBE,
    )
    env = {**os.environ}
    for _ in range(3):
        run = subprocess.run([str(executable)], env=env, capture_output=True,
                             text=True, timeout=60)
        assert run.returncode == 0, f"{run.returncode} {run.stderr[-2000:]}"
        assert run.stdout == "attach-ok\n"


CALLBACK_PROBE = r'''
#include "py_internal.h"
#include <pthread.h>
#include <stdatomic.h>
#include <stdint.h>
#include <stdio.h>
#include <unistd.h>

typedef int PyGILState_STATE;
extern PyGILState_STATE PyGILState_Ensure(void);
extern void PyGILState_Release(PyGILState_STATE state);
extern int PyGILState_Check(void);
extern void *PyEval_SaveThread(void);
extern void PyEval_RestoreThread(void *state);
extern int64_t pcc_thread_is_running(void);

static atomic_int detached, stopped, resumed, in_callback;

static void *stopper(void *unused) {
    (void)unused;
    if (pcc_current_thread_id() <= 0) return (void *)1;
    while (atomic_load(&detached) == 0) sched_yield();
    /* The detached thread does not hold this stop up. */
    if (pcc_stop_the_world() != 0) return (void *)2;
    atomic_store(&stopped, 1);
    usleep(100000);
    /* Its callback may not start while the world is stopped. */
    if (atomic_load(&in_callback) != 0) return (void *)3;
    atomic_store(&resumed, 1);
    if (pcc_resume_world() != 0) return (void *)4;
    pcc_thread_unregister_current();
    return 0;
}

static int inner(int depth) {
    PyGILState_STATE state = PyGILState_Ensure();
    if (state != 1 || pcc_thread_is_running() != 1 || PyGILState_Check() != 1) return 20;
    atomic_store(&in_callback, 1);
    if (atomic_load(&resumed) == 0) return 21;
    PyGILState_STATE same = PyGILState_Ensure();
    if (same != 0) return 22;
    PyObject *list = py_list_new(0);
    for (int64_t i = 0; i < 1000; i++) py_list_append(list, py_int_from_i64(i));
    py_decref(list);
    if (py_gc_collect() < 0) return 23;
    PyGILState_Release(same);
    if (pcc_thread_is_running() != 1) return 24;
    if (depth > 0) {
        void *saved = PyEval_SaveThread();
        if (pcc_thread_is_running() != 0 || PyGILState_Check() != 0) return 25;
        int bad = inner(depth - 1);
        if (bad != 0) return bad;
        if (pcc_thread_is_running() != 0) return 26;
        PyEval_RestoreThread(saved);
        if (pcc_thread_is_running() != 1) return 27;
    }
    PyGILState_Release(state);
    return 0;
}

int main(void) {
    if (pcc_current_thread_id() <= 0) return 2;
    py_gc_init();
    pthread_t thread;
    if (pthread_create(&thread, 0, stopper, 0) != 0) return 3;
    void *saved = PyEval_SaveThread();
    if (PyGILState_Check() != 0) return 4;
    atomic_store(&detached, 1);
    while (atomic_load(&stopped) == 0) sched_yield();
    int bad = inner(3);
    if (bad != 0) return bad;
    if (pcc_thread_is_running() != 0) return 5;
    void *result = 0;
    int joined = pthread_join(thread, &result);
    PyEval_RestoreThread(saved);
    if (joined != 0 || pcc_thread_is_running() != 1) return 6;
    if (result != 0) return 10 + (int)(intptr_t)result;
    printf("callback-ok\n");
    return 0;
}
'''


def test_a_callback_in_a_detached_region_runs_attached(tmp_path: Path):
    executable = _compile_runtime_probe(
        tmp_path, kind="pcc_python", threaded=True, stem="capi_callback_attach", source_text=CALLBACK_PROBE,
    )
    run = subprocess.run([str(executable)], capture_output=True, text=True, timeout=60)
    assert (run.returncode, run.stdout) == (0, "callback-ok\n"), run.stderr[-2000:]
