#include "py_runtime.h"
#include <stdint.h>

extern void *pcc_gc_young_log_chunks;
extern int32_t pcc_gc_young_log_lost;
extern void pcc_gc_young_request_set(int64_t);
extern int64_t pcc_thread_start(void **, void *(*)(void *), void *);
extern int64_t pcc_thread_join(void *, void **);

static int chunk_count(void) {
    int count = 0;
    for (void *chunk = pcc_gc_young_log_chunks; chunk; chunk = *(void **)chunk)
        count++;
    return count;
}

/* Each round frees the object logged RING rounds earlier, beyond the window
 * in which py_gc_untrack drops the hint of the object it untracks, so
 * every round leaves one dead hint while net tracked growth stays flat. */
#define RING 8

static int churn_beyond_forget_window(PyObject **ring, int rounds) {
    for (int i = 0; i < RING; i++) {
        ring[i] = py_list_new(0);
        if (!ring[i]) return 1;
    }
    for (int i = 0; i < rounds; i++) {
        py_decref(ring[i % RING]);
        ring[i % RING] = py_list_new(0);
        if (!ring[i % RING]) return 1;
    }
    for (int i = 0; i < RING; i++)
        py_decref(ring[i]);
    return 0;
}

/* Temporaries untracked soon after they were tracked leave no hint: one at
 * a time, two freed in allocation order, and a list freed with the list it
 * holds. No net growth requests a collection meanwhile, so dead hints would
 * otherwise fill the log to its cap. */
static int forgotten_temporaries(void) {
    py_gc_collect();
    /* The thread's first chunk comes with the first object it logs. */
    PyObject *primer = py_list_new(0);
    if (!primer) return 40;
    py_decref(primer);
    int initial = chunk_count();
    for (int i = 0; i < 100000; i++) {
        PyObject *item = py_list_new(0);
        if (!item) return 40;
        py_decref(item);
        PyObject *first = py_list_new(0);
        PyObject *second = py_list_new(0);
        if (!first || !second) return 40;
        py_decref(first);
        py_decref(second);
        PyObject *outer = py_list_new(0);
        PyObject *inner = py_list_new(0);
        if (!outer || !inner) return 40;
        py_list_append(outer, inner);
        py_decref(inner);
        py_decref(outer);
    }
    if (pcc_gc_young_log_lost != 0 || chunk_count() != initial) return 42;
    return 0;
}

static void *leave_young_cycle(void *unused) {
    PyObject *cycle = py_list_new(0);
    if (!cycle) return unused;
    py_list_append(cycle, cycle);
    py_decref(cycle);
    return 0;
}

static int retired_carriers(void) {
    py_gc_collect();
    int initial = chunk_count();
    for (int i = 0; i < 16; i++) {
        void *thread = 0;
        void *result = &thread;
        if (pcc_thread_start(&thread, leave_young_cycle, &thread) != 0 ||
            pcc_thread_join(thread, &result) != 0 || result != 0) return 20;
    }
    if (chunk_count() <= initial || py_gc_get_count(0) != 16) return 21;
    pcc_gc_young_request_set(1);
    int64_t collected = pcc_gc_collect(0);
    pcc_gc_young_request_set(0);
    if (collected != 16 || py_gc_get_count(0) != 0) return 22;
    if (chunk_count() != initial) return 23;
    return 0;
}

/* One thread logs more than the process-wide cap between collections, so
 * its chain holds every chunk. A young collection resets the log; a thread
 * started afterwards must still find a chunk, or the log stays incomplete
 * and every later young collection enumerates the whole heap. */
static int hoarded_chain(void) {
    py_gc_collect();
    PyObject *ring[RING];
    if (churn_beyond_forget_window(ring, 200000) != 0) return 30;
    if (pcc_gc_young_log_lost != 1 || chunk_count() != 128) return 31;
    pcc_gc_young_request_set(1);
    pcc_gc_collect(0);
    pcc_gc_young_request_set(0);
    if (pcc_gc_young_log_lost != 0) return 32;
    if (chunk_count() > 1) return 33;
    for (int i = 0; i < 4; i++) {
        void *thread = 0;
        void *result = &thread;
        if (pcc_thread_start(&thread, leave_young_cycle, &thread) != 0 ||
            pcc_thread_join(thread, &result) != 0 || result != 0) return 34;
    }
    if (pcc_gc_young_log_lost != 0) return 35;
    pcc_gc_young_request_set(1);
    int64_t collected = pcc_gc_collect(0);
    pcc_gc_young_request_set(0);
    if (collected != 4 || pcc_gc_young_log_lost != 0) return 36;
    return 0;
}

int main(int argc, char **argv) {
    py_gc_init();
    if (argc > 1 && argv[1][0] == 'f') return forgotten_temporaries();
    if (argc > 1 && argv[1][0] == 'h') return hoarded_chain();
    if (argc > 1) return retired_carriers();
    PyObject *old = py_list_new(0);
    if (!old) return 10;
    py_list_append(old, old);
    py_gc_collect();
    py_decref(old);

    int64_t before = pcc_gc_telemetry(PCC_GC_COUNTER_COLLECTION_STW_COUNT);
    int bound = 0;
    PyObject *ring[RING];
    for (int batch = 0; batch < 4; batch++) {
        if (churn_beyond_forget_window(ring, 100000) != 0) return 11;
        if (py_gc_get_count(0) != 1) return 12;
        if (pcc_gc_telemetry(PCC_GC_COUNTER_COLLECTION_STW_COUNT) != before) return 13;
        int chunks = chunk_count();
        if (chunks > 128) return 24;
        if (batch == 1) bound = chunks;
        if (batch >= 2 && chunks != bound) return 14;
    }
    if (pcc_gc_young_log_lost != 1) return 15;

    PyObject *young = py_list_new(0);
    if (!young) return 16;
    py_list_append(young, young);
    py_decref(young);
    pcc_gc_young_request_set(1);
    int64_t collected = pcc_gc_collect(0);
    pcc_gc_young_request_set(0);
    if (collected != 1 || py_gc_get_count(0) != 1) return 17;
    if (pcc_gc_young_log_lost != 0) return 18;
    if (py_gc_collect() != 1 || py_gc_get_count(0) != 0) return 19;
    return 0;
}
