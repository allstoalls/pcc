"""Observe actual sentinel release on a valid borrowed young tracked view."""
import re

import pytest

from tests.python.gc_proof_witness import NATIVE_PROOF_UNAVAILABLE, run_witness

SOURCE = r'''
#include "py_runtime.h"
#include <stdint.h>
#include <stdio.h>
extern void pcc_gc_default_table_lock(void);
extern void pcc_gc_default_table_unlock(void);
extern void pcc_gc_young_request_set(int64_t);
extern int64_t pcc_gc_tracked_materialize(void);
extern int64_t pcc_gc_materialize_one(PyObject *);
extern int64_t pcc_gc_young_log_collect(void *, int64_t, int64_t);
extern void pcc_gc_release_tracked_view(int64_t, void *, int64_t);
extern void pcc_gc_tracked_dematerialize(int64_t);
extern void *py_gc_index_find(PyObject *);
extern void *pcc_allocator_object_side_slot(void *, int64_t);
extern void *py_gc_head;
extern int32_t pcc_gc_tracking_materialized, pcc_gc_tracking_young_view;
extern int32_t pcc_gc_tracking_young_bit, pcc_gc_young_log_lost;
extern int64_t pcc_gc_young_log_chunks;
extern int32_t pcc_gc_young_log_chunk_count;

static PyObject *entry(PyObject *captures, PyObject *args) {
    (void)args;
    return py_tuple_get(captures, 0);
}

static int32_t flags(PyObject *obj) {
    return *(int32_t *)((char *)obj + 12);
}

static void *word(void *node, int64_t offset) {
    return *(void **)((char *)node + offset);
}

int main(void) {
    py_gc_init();
    py_gc_disable();
    int32_t map = 6;
    PyObject *roots[6] = {0,0,0,0,0,0};
    pcc_gc_frame_enter(&map, roots);
    pcc_gc_store_root_take(&roots[0], py_tuple_new(1));
    if (!roots[0]) return 10;
    PyObject *value = py_int_from_i64(42);
    if (!value) return 11;
    py_tuple_set_item(roots[0], 0, value);
    py_decref(value);
    pcc_gc_store_root_take(&roots[1], py_func_new_named((void *)entry, roots[0], "old1"));
    pcc_gc_store_root_take(&roots[2], py_func_new_named((void *)entry, roots[0], "old2"));
    if (!roots[1] || !roots[2] || py_err_occurred()) return 12;
    py_gc_collect(); /* Real promotion, not edited object flags. */
    int32_t young = pcc_gc_tracking_young_bit;
    if (!young || (flags(roots[1]) & young) || (flags(roots[2]) & young)) return 13;
    pcc_gc_store_root_take(&roots[3], py_func_new_named((void *)entry, roots[0], "young1"));
    pcc_gc_store_root_take(&roots[4], py_func_new_named((void *)entry, roots[0], "young2"));
    pcc_gc_store_root_take(&roots[5], py_tuple_new(0));
    if (!roots[3] || !roots[4] || !roots[5] ||
        !(flags(roots[3]) & young) || !(flags(roots[4]) & young)) return 14;
    /* The view for a handed over piece has every young object. The one for a
       request of 1 leaves out what has a reference from outside. */
    pcc_gc_young_request_set(3);
    if (pcc_stop_the_world() != 0) return 15;
    pcc_gc_default_table_lock();
    int status = 0, acquired = 0;
    int64_t tracked = py_gc_get_count(0);
    if (!pcc_thread_owns_stopped_world() || pcc_gc_tracking_materialized) {
        status = 16; goto finish;
    }
    int64_t outer_count = pcc_gc_tracked_materialize();
    if (outer_count < 0) { status = 17; goto finish; }
    acquired = 1;
    if (outer_count < 2 || outer_count > 64) { status = 27; goto finish; }
    pcc_gc_young_request_set(0);
    void *outer = py_gc_head;
    void *outer_next = outer ? word(outer, 32) : 0;
    void *young1 = py_gc_index_find(roots[3]), *young2 = py_gc_index_find(roots[4]);
    if (!pcc_gc_tracking_young_view || !outer || !outer_next ||
        !young1 || !young2 || young1 == young2 ||
        py_gc_index_find(roots[1]) || py_gc_index_find(roots[2])) {
        status = 18; goto finish;
    }
    void *outer_nodes[64];
    PyObject *outer_objects[64];
    void *cursor = outer, *prior = 0;
    for (int64_t i = 0; i < outer_count; ++i) {
        if (!cursor || word(cursor, 24) != prior) { status = 28; goto finish; }
        outer_nodes[i] = cursor;
        outer_objects[i] = (PyObject *)word(cursor, 0);
        if (!outer_objects[i] || py_gc_index_find(outer_objects[i]) != cursor) {
            status = 29; goto finish;
        }
        prior = cursor;
        cursor = word(cursor, 32);
    }
    if (cursor) { status = 30; goto finish; }
    int32_t before[5];
    for (int i = 0; i < 5; ++i) before[i] = flags(roots[i]);
    int64_t logged = pcc_gc_young_log_collect(0, 0, 2 | young);
    if (logged < 2) { status = 26; goto finish; }
    int64_t log = pcc_gc_young_log_chunks;
    int32_t log_count = pcc_gc_young_log_chunk_count, lost = pcc_gc_young_log_lost;
    /* Legitimately publish two old roots into the already materialized view,
       as the full-view widening loop does. Invoke the release continuation
       with the saved sentinel; no allocator fault or corrupted state. */
    if (pcc_gc_materialize_one(roots[1]) != 1 ||
        pcc_gc_materialize_one(roots[2]) != 1) { status = 19; goto finish; }
    void *side1 = pcc_allocator_object_side_slot(roots[1], 0);
    void *side2 = pcc_allocator_object_side_slot(roots[2], 0);
    void *old1 = py_gc_index_find(roots[1]), *old2 = py_gc_index_find(roots[2]);
    if (!side1 || !side2 || !old1 || !old2 || side1 == side2 ||
        py_gc_head != old2 || word(old2, 32) != old1 ||
        word(old1, 32) != outer || word(outer, 24) != old1) {
        status = 20; goto finish;
    }
    pcc_gc_release_tracked_view(0, outer, 1);
    /* Only observe live roots, their side slots, and the still-owned outer
       nodes. Never dereference the now recycled prefix nodes. */
    if (py_gc_head != outer || word(outer, 24) || word(outer, 32) != outer_next ||
        word(outer_next, 24) != outer ||
        py_gc_index_find(roots[3]) != young1 || py_gc_index_find(roots[4]) != young2 ||
        py_gc_index_find(roots[1]) || py_gc_index_find(roots[2]) ||
        word(side1, 0) || word(side2, 0) ||
        !pcc_gc_tracking_materialized || !pcc_gc_tracking_young_view ||
        py_gc_get_count(0) != tracked ||
        pcc_gc_young_log_chunks != log || pcc_gc_young_log_chunk_count != log_count ||
        pcc_gc_young_log_lost != lost ||
        pcc_gc_young_log_collect(0, 0, 2 | young) != logged) { status = 21; goto finish; }
    for (int i = 0; i < 5; ++i)
        if (flags(roots[i]) != before[i]) { status = 22; goto finish; }
    cursor = py_gc_head;
    prior = 0;
    for (int64_t i = 0; i < outer_count; ++i) {
        if (cursor != outer_nodes[i] || word(cursor, 24) != prior ||
            word(cursor, 0) != outer_objects[i] ||
            py_gc_index_find(outer_objects[i]) != cursor) { status = 31; goto finish; }
        prior = cursor;
        cursor = word(cursor, 32);
    }
    if (cursor) { status = 32; goto finish; }
    /* Actual full enumeration retries over the preserved borrowed view. */
    if (pcc_gc_tracked_materialize() < 2 || pcc_gc_tracking_young_view ||
        py_gc_index_find(roots[3]) != young1 || py_gc_index_find(roots[4]) != young2 ||
        !py_gc_index_find(roots[1]) || !py_gc_index_find(roots[2]) ||
        py_gc_get_count(0) != tracked) { status = 23; goto finish; }
    for (int64_t i = 0; i < outer_count; ++i)
        if (py_gc_index_find(outer_objects[i]) != outer_nodes[i]) {
            status = 33; goto finish;
        }
    printf("preserved-%lld-nodes-%lld-log-entries\n", (long long)outer_count, (long long)logged);
finish:
    pcc_gc_young_request_set(0);
    pcc_gc_tracked_dematerialize(acquired);
    pcc_gc_default_table_unlock();
    pcc_resume_world();
    if (!status) {
        for (int i = 1; i <= 4; ++i) {
            PyObject *answer = py_func_call(roots[i], roots[5]);
            if (!answer || py_err_occurred()) { status = 24; break; }
            int overflow = 0;
            int64_t got = py_int_to_i64(answer, &overflow);
            py_decref(answer);
            if (overflow || got != 42) { status = 25; break; }
        }
    }
    for (int i = 0; i < 6; ++i) pcc_gc_store_root(&roots[i], 0);
    pcc_gc_frame_leave(roots);
    if (status) return status;
    puts("borrowed-prefix-release-ok");
    return 42;
}
'''


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=NATIVE_PROOF_UNAVAILABLE)
def test_real_borrowed_prefix_release_and_retry(tmp_path, pcc_runtime_archive):
    observed = run_witness(tmp_path, "borrowed-prefix-release", SOURCE, pcc_runtime_archive)
    match = re.fullmatch(rb"preserved-(\d+)-nodes-(\d+)-log-entries\nborrowed-prefix-release-ok\n", observed)
    assert match is not None and 2 <= int(match[1]) <= 64 and int(match[2]) >= 2
    print(observed.decode(), end="")
