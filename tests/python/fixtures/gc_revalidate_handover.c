/* Compare serial and background discovery followed by a changed young graph. */
#include "py_runtime.h"
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>

typedef struct PyInstanceObject PyInstanceObject;
extern PyClassObject *py_class_new(const char *, PyClassObject **, int32_t, const char **, int32_t);
extern PyObject *py_instance_new(PyClassObject *);
extern void py_instance_set_field(PyInstanceObject *, int32_t, PyObject *);
extern int64_t pcc_gc_backend0_full_begin(void);
extern int64_t pcc_gc_backend0_full_step(void);
extern int64_t pcc_gc_backend0_full_counter(int64_t);
extern int64_t pcc_gc_backend0_full_set_concurrent(int64_t);
extern int64_t pcc_gc_backend0_full_set_slice_us(int64_t);
extern void pcc_gc_young_request_set(int64_t);

enum { COMPLETED = 0, DEMOTED = 2, PHASE = 3, WORKER_BATCHES = 4, WORKER = 5 };
enum { NO_ROOT = 0, OWNED = 1, BORROWED = 2, COUNT = 4 };

int main(int argc, char **argv) {
    if (argc != 3 || !pcc_threads_enabled()) return 1;
    int background = atoi(argv[1]);
    int mode = atoi(argv[2]);
    const char *fields[2] = {"self", "next"};
    PyObject *nodes[COUNT], *weak[COUNT];
    uintptr_t original[COUNT];
    py_gc_init();
    py_gc_disable();
    PyClassObject *cls = py_class_new("Handover", 0, 0, fields, 2);
    if (!cls) return 2;
    for (int i = 0; i < COUNT; ++i) {
        nodes[i] = py_instance_new(cls);
        if (!nodes[i]) return 3;
        original[i] = (uintptr_t)nodes[i];
        py_instance_set_field((PyInstanceObject *)nodes[i], 0, nodes[i]);
        weak[i] = py_weakref_new(nodes[i], 0);
        if (!weak[i]) return 4;
    }
    /* Promote all four while owned, then leave only the self edges. */
    if (py_gc_collect() != 0) return 5;
    for (int i = 0; i < COUNT; ++i) {
        py_decref(nodes[i]);
        nodes[i] = 0;
    }
    py_gc_enable();
    pcc_gc_backend0_full_set_concurrent(background);
    pcc_gc_backend0_full_set_slice_us(0);
    if (!pcc_gc_backend0_full_begin()) return 6;
    if (background) {
        /* Acquire the worker's release before reading its non-atomic results. */
        while (pcc_gc_backend0_full_counter(WORKER)) pcc_thread_safepoint();
    } else {
        while (pcc_gc_backend0_full_counter(PHASE)) pcc_gc_backend0_full_step();
    }
    if (pcc_gc_backend0_full_counter(PHASE) || pcc_gc_backend0_full_counter(COMPLETED) != 1 ||
        pcc_gc_backend0_full_counter(DEMOTED) != COUNT) return 7;
    if ((pcc_gc_backend0_full_counter(WORKER_BATCHES) > 0) != background) return 8;

    /* Reacquire from weakrefs after handover. No stale address is dereferenced. */
    for (int i = 0; i < COUNT; ++i) {
        nodes[i] = py_weakref_call(weak[i]);
        if ((uintptr_t)nodes[i] != original[i]) return 9;
    }
    py_instance_set_field((PyInstanceObject *)nodes[0], 1, nodes[1]);
    py_instance_set_field((PyInstanceObject *)nodes[1], 1, nodes[2]);
    PyObject *root = nodes[0];
    void *handle = 0;
    if (mode == BORROWED) {
        handle = pcc_gc_scheduler_root_register_handle(&root);
        if (!handle) return 10;
    }
    if (mode == NO_ROOT) root = 0;
    for (int i = 0; i < COUNT; ++i) {
        if (i != 0 || mode != OWNED) py_decref(nodes[i]);
        nodes[i] = 0;
    }
    pcc_gc_young_request_set(1);
    int64_t collected = pcc_gc_collect(0);
    pcc_gc_young_request_set(0);
    char bitmap[COUNT + 1];
    for (int i = 0; i < COUNT; ++i) {
        PyObject *seen = py_weakref_call(weak[i]);
        if (seen != py_None && (uintptr_t)seen != original[i]) return 11;
        bitmap[i] = seen == py_None ? '0' : '1';
        py_decref(seen);
    }
    bitmap[COUNT] = 0;
    if (handle) pcc_gc_scheduler_root_unregister_handle(handle);
    if (mode == OWNED) py_decref(root);
    root = 0;
    int64_t released = py_gc_collect();
    for (int i = 0; i < COUNT; ++i) {
        PyObject *seen = py_weakref_call(weak[i]);
        if (seen != py_None) return 12;
        py_decref(seen);
        py_decref(weak[i]);
    }
    py_decref((PyObject *)cls);
    if (py_err_occurred() || pcc_thread_owns_stopped_world()) return 13;
    printf("%d %d %lld %s %lld\n", background, mode,
           (long long)collected, bitmap, (long long)released);
    return 0;
}
