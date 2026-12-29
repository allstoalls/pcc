/* The first counted-object preparation must finish the worker's actual
   handle ownership, even if two mutators prepare concurrently. */
#include "py_runtime.h"
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>

extern int64_t pcc_gc_backend0_full_begin(void);
extern int64_t pcc_gc_backend0_full_counter(int64_t);
extern int64_t pcc_gc_backend0_full_set_concurrent(int64_t);
extern int64_t pcc_gc_backend0_full_set_slice_us(int64_t);
extern void pcc_gc_backend0_full_worker_start(void);
extern void pcc_counted_objects_prepare(void);
extern void *pcc_rt_object_alloc(void *, int64_t);
extern void pcc_rt_object_free(void *);
extern int64_t pcc_thread_start(void **, void *(*)(void *), void *);
extern int64_t pcc_thread_join(void *, void **);
extern void *pcc_gc_full_worker_handle;
extern int32_t pcc_counted_objects_ready;

static int go, peer_ready;
static void *prepare_peer(void *ignored) {
    __atomic_store_n(&peer_ready, 1, __ATOMIC_RELEASE);
    while (!__atomic_load_n(&go, __ATOMIC_ACQUIRE)) pcc_thread_safepoint();
    pcc_counted_objects_prepare();
    return NULL;
}

int main(int argc, char **argv) {
    int simultaneous = argc > 1 ? atoi(argv[1]) : 0;
    py_gc_init(); py_gc_disable();
    PyObject *old = py_list_new(0);
    for (int i = 0; i < 32000; ++i) {
        PyObject *item = py_list_new(0);
        if (!item) return 2;
        py_list_append(old, item); py_decref(item);
    }
    if (py_gc_collect() != 0) return 3;
    pcc_gc_backend0_full_set_concurrent(1);
    pcc_gc_backend0_full_set_slice_us(0);
    py_gc_enable();
    if (!pcc_gc_backend0_full_begin()) return 4;
    while (!pcc_gc_backend0_full_counter(4)) pcc_thread_safepoint();
    if (!pcc_gc_full_worker_handle) return 5;
    void *peer = NULL;
    if (simultaneous) {
        if (pcc_thread_start(&peer, prepare_peer, NULL)) return 6;
        while (!__atomic_load_n(&peer_ready, __ATOMIC_ACQUIRE)) pcc_thread_safepoint();
        __atomic_store_n(&go, 1, __ATOMIC_RELEASE);
    }
    pcc_counted_objects_prepare();
    if (peer && pcc_thread_join(peer, NULL)) return 7;
    int ready = __atomic_load_n(&pcc_counted_objects_ready, __ATOMIC_ACQUIRE);
    int live = pcc_gc_backend0_full_counter(5) != 0;
    int handle = pcc_gc_full_worker_handle != NULL;
    printf("ready=%d worker=%d handle=%d\n", ready, live, handle);
    if (!ready || live || handle) return 8;
    /* A later caller cannot undo the permanent bar. */
    pcc_gc_backend0_full_set_concurrent(1);
    pcc_gc_backend0_full_worker_start();
    if (pcc_gc_backend0_full_counter(5) || pcc_gc_full_worker_handle) return 9;
    /* A genuine counted allocation, release, then original root check. */
    int64_t descriptor[] = {2, 32, 0, 0, 0, 0};
    void *made = pcc_rt_object_alloc(descriptor, 0);
    if (!made) return 10;
    pcc_rt_object_free(made);
    if (py_gc_collect() != 0 || py_list_len(old) != 32000) return 11;
    py_decref(old);
    puts("counted allocation and root intact");
    return 0;
}
