"""Native revalidation of a candidate view, including roots and resurrection."""
import json
import os
from pathlib import Path
import subprocess

import pytest


PROBE = r'''
#include "py_runtime.h"
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
extern int64_t pcc_gc_backend0_collect_candidates(void *, int64_t);
extern int32_t pcc_gc_backend0_subset_active;
extern int64_t pcc_gc_backend0_subset_count;
extern void *pcc_gc_backend0_subset_pairs;
typedef struct PyInstanceObject PyInstanceObject;
extern PyClassObject *py_class_new(const char *, PyClassObject **, int32_t, const char **, int32_t);
extern void py_class_add_method(PyClassObject *, const char *, PyObject *);
extern PyObject *py_instance_new(PyClassObject *);
extern void py_instance_set_field(PyInstanceObject *, int32_t, PyObject *);
extern int64_t pcc_gc_tracked_materialize(void);
extern void pcc_gc_tracked_dematerialize(int64_t);
extern int32_t pcc_gc_tracking_materialized;
extern int32_t pcc_gc_tracking_flag_mode;
extern void *py_gc_index_find(PyObject *);
extern void pcc_gc_default_table_lock(void);
extern void pcc_gc_default_table_unlock(void);
typedef struct Candidate { void *node; PyObject *object; } Candidate;
static int view_active;
static int64_t view_owned;
static int fail(int code) { fprintf(stderr, "candidate-check=%d\n", code); return code; }
static Candidate record(PyObject *obj) {
    Candidate entry;
    /* Candidate identities borrow one explicitly retained stopped-world
     * table/view owner. A candidate collection never releases that owner. */
    if (!view_active) {
        if (pcc_stop_the_world() != 0) abort();
        pcc_gc_default_table_lock();
        view_owned = pcc_gc_tracking_flag_mode && !pcc_gc_tracking_materialized;
        if (pcc_gc_tracked_materialize() < 0) abort();
        view_active = 1;
    }
    entry.node = py_gc_index_find(obj);
    entry.object = obj;
    return entry;
}
static void release_view(void) {
    if (!view_active) return;
    pcc_gc_tracked_dematerialize(view_owned);
    pcc_gc_default_table_unlock();
    pcc_resume_world();
    view_active = 0;
}
static int clean_context(void) {
    return pcc_gc_backend0_subset_active == 0 && pcc_gc_backend0_subset_count == 0
           && pcc_gc_backend0_subset_pairs == 0;
}
static PyObject *saved;
static int finalized;
static PyObject *finalize(PyObject *self) {
    finalized++;
    if (finalized == 1) { py_incref(self); saved = self; }
    if (py_gc_collect() != 0) return 0;
    return py_None;
}

static int graph_case(int mask, int roots, int wide) {
    /* Each list owns itself, so no unrooted vertex can disappear by ordinary
     * decref before the candidate pass. Add edges after candidate discovery. */
    PyObject *nodes[69];
    uintptr_t identities[69];
    char retained[70];
    Candidate batch[69];
    void *handles[3] = {0, 0, 0};
    int size = wide ? 69 : 3;
    for (int i = 0; i < size; ++i) {
        nodes[i] = py_list_new(0);
        if (!nodes[i]) return fail(41);
        identities[i] = (uintptr_t)nodes[i];
        retained[i] = '0';
        py_list_append(nodes[i], nodes[i]);
    }
    retained[size] = 0;
    for (int i = 0; i < size; ++i)
        batch[size - 1 - i] = record(nodes[i]);
    if (wide) {
        /* Exceed the 64-item inline worklist. Its oldest child is the
         * only path to 67. The last vertex stays disconnected. */
        for (int j = 1; j <= 66; ++j) py_list_append(nodes[0], nodes[j]);
        py_list_append(nodes[1], nodes[67]);
    } else {
        int bit = 1;
        for (int i = 0; i < 3; ++i) {
            for (int j = 0; j < 3; ++j) {
                if (i == j) continue;
                if (mask & bit) {
                    py_list_append(nodes[i], nodes[j]);
                    py_list_append(nodes[i], nodes[j]);
                }
                bit <<= 1;
            }
        }
    }
    for (int i = 0; i < 3; ++i) {
        if (roots & (1 << i)) {
            handles[i] = pcc_gc_scheduler_root_register_handle(&nodes[i]);
            if (!handles[i]) return fail(42);
        }
    }
    for (int i = 0; i < size; ++i) py_decref(nodes[i]);
    int removed = (int)pcc_gc_backend0_collect_candidates(batch, size);
    if (!clean_context() || py_err_occurred()) return fail(43);
    /* Equal totals can hide the loss of one live vertex in exchange for
     * a dead one. Inspect owned snapshot entries under the same stop. Do
     * not dereference a freed vertex or compare an expired C pointer. */
    PyObject *live = py_gc_get_objects();
    if (!live) return fail(49);
    int64_t length = py_list_len(live);
    for (int64_t k = 0; k < length; ++k) {
        PyObject *obj = py_list_get(live, k);
        if (!obj || obj == live) return fail(50);
        for (int j = 0; j < size; ++j) {
            if ((uintptr_t)obj == identities[j]) {
                if (retained[j] != '0') return fail(51);
                retained[j] = '1';
            }
        }
        py_decref(obj);
    }
    py_decref(live);
    if (!clean_context() || py_err_occurred()) return fail(52);
    for (int i = 0; i < 3; ++i)
        if (handles[i]) pcc_gc_scheduler_root_unregister_handle(handles[i]);
    release_view();
    int rest = (int)py_gc_collect();
    if (!clean_context() || py_err_occurred()) return fail(44);
    printf("graph %d %d %d %d %d %s\n", size, mask, roots, removed, rest, retained);
    if (removed < 0 || rest < 0 || removed + rest != size) return fail(45);
    return 0;
}

int main(void) {
    if (pcc_threads_enabled() != 1) return fail(2);
    py_gc_disable();
    if (pcc_gc_backend0_collect_candidates(0, 0) != 0 || !clean_context()) return fail(3);
    /* A selection precedes current ownership. Change the number of owners
     * after recording each self-cycle. The stop and view stay owned here. */
    for (int internal = 1; internal <= 4; ++internal) {
        for (int external = 0; external <= 3; ++external) {
            for (int rooted = 0; rooted <= 1; ++rooted) {
                PyObject *item = py_list_new(0);
                if (!item) return fail(29);
                for (int i = 0; i < internal; ++i) py_list_append(item, item);
                Candidate candidate = record(item);
                for (int i = 0; i < external; ++i) py_incref(item);
                void *borrow = 0;
                if (rooted) {
                    borrow = pcc_gc_scheduler_root_register_handle(&item);
                    if (!borrow) return fail(30);
                }
                py_decref(item);
                int64_t removed = pcc_gc_backend0_collect_candidates(&candidate, 1);
                if (!clean_context() || removed != (external == 0 && !rooted)) return fail(31);
                printf("edges %d %d %d %d\n", internal, external, rooted, (int)removed);
                if (removed == 0) {
                    if (py_list_len(item) != internal) return fail(32);
                    if (borrow) pcc_gc_scheduler_root_unregister_handle(borrow);
                    for (int i = 0; i < external; ++i) py_decref(item);
                    candidate = record(item);
                    if (pcc_gc_backend0_collect_candidates(&candidate, 1) != 1) return fail(33);
                    if (!clean_context()) return fail(34);
                }
            }
        }
    }
    /* A reference from an excluded owner is external to the selected graph. */
    PyObject *child = py_list_new(0);
    PyObject *parent = py_list_new(0);
    if (child == 0 || parent == 0) return fail(4);
    py_list_append(child, child);
    py_list_append(parent, child);
    Candidate single = record(child);
    py_decref(child);
    if (pcc_gc_backend0_collect_candidates(&single, 1) != 0) return fail(5);
    if (py_list_len(child) != 1 || !clean_context()) return fail(6);
    py_decref(parent);
    single = record(child);
    if (pcc_gc_backend0_collect_candidates(&single, 1) != 1 || !clean_context()) return fail(7);
    /* A stale record cannot dereference a freed node or collect another object. */
    if (pcc_gc_backend0_collect_candidates(&single, 1) != 0 || !clean_context()) return fail(8);

    PyObject *left = py_list_new(0);
    PyObject *right = py_list_new(0);
    py_list_append(left, right);
    py_list_append(right, left);
    Candidate both[3] = { record(left), record(right), record(left) };
    py_decref(left); py_decref(right);
    if (pcc_gc_backend0_collect_candidates(both, 1) != 0) return fail(9);
    if (py_list_len(left) != 1 || py_list_len(right) != 1) return fail(10);
    both[0] = record(left); both[1] = record(right); both[2] = record(left);
    if (pcc_gc_backend0_collect_candidates(both, 3) != 2 || !clean_context()) return fail(11);

    /* A registered borrowed root protects a cycle without adding a count. */
    PyObject *rooted = py_list_new(0);
    py_list_append(rooted, rooted);
    Candidate root_record = record(rooted);
    void *handle = pcc_gc_scheduler_root_register_handle(&rooted);
    if (handle == 0) return fail(12);
    py_decref(rooted);
    if (pcc_gc_backend0_collect_candidates(&root_record, 1) != 0) return fail(13);
    pcc_gc_scheduler_root_unregister_handle(handle);
    root_record = record(rooted);
    if (pcc_gc_backend0_collect_candidates(&root_record, 1) != 1) return fail(14);

    /* A zero-count parent parked before untrack still owns its children. */
    parent = py_list_new(0); child = py_list_new(0);
    py_list_append(child, child); py_list_append(parent, child);
    Candidate pending[2] = { record(parent), record(child) };
    py_decref(child);
    __atomic_store_n(&((PyObjectHeader *)parent)->refcount, 0, __ATOMIC_RELEASE);
    __atomic_fetch_or(&((PyObjectHeader *)parent)->flags, 524288u, __ATOMIC_RELEASE);
    if (pcc_gc_backend0_collect_candidates(pending, 2) != 0) return fail(15);
    if (py_list_len(child) != 1) return fail(16);
    __atomic_store_n(&((PyObjectHeader *)parent)->refcount, 1, __ATOMIC_RELEASE);
    __atomic_fetch_and(&((PyObjectHeader *)parent)->flags, ~524288u, __ATOMIC_RELEASE);
    py_decref(parent);
    pending[1] = record(child);
    if (pcc_gc_backend0_collect_candidates(pending + 1, 1) != 1) return fail(17);

    /* As in CPython 3.15, an existing callback-free weakref survives
     * resurrection and clears on a subsequent death. */
    const char *fields[1] = { "self" };
    PyClassObject *cls = py_class_new("CandidateResurrection", 0, 0, fields, 1);
    if (cls == 0) return fail(18);
    /* No class has a finalizer yet. An ordinary dead instance must retire
     * its slab cell and give back exactly one class reference. The same
     * class gains a finalizer below, so the decision cannot be cached. */
    int64_t owners = ((PyObjectHeader *)cls)->refcount;
    for (int round = 0; round < 16; ++round) {
        PyObject *plain = py_instance_new(cls);
        if (!plain || pcc_gc_granule_is_object_start(plain) != 1) return fail(49);
        py_instance_set_field((PyInstanceObject *)plain, 0, plain);
        if (((PyObjectHeader *)cls)->refcount != owners + 1) return fail(50);
        Candidate cycle = record(plain);
        uintptr_t address = (uintptr_t)plain;
        py_decref(plain);
        if (pcc_gc_backend0_collect_candidates(&cycle, 1) != 1) return fail(51);
        if (pcc_gc_granule_is_object_start((void *)address) == 1) return fail(52);
        if (((PyObjectHeader *)cls)->refcount != owners || !clean_context()) return fail(53);
    }
    py_class_add_method(cls, "__del__", (PyObject *)(uintptr_t)finalize);
    PyObject *instance = py_instance_new(cls);
    if (instance == 0) return fail(19);
    py_instance_set_field((PyInstanceObject *)instance, 0, instance);
    PyObject *weak = py_weakref_new(instance, 0);
    if (weak == 0) return fail(20);
    Candidate resurrection = record(instance);
    py_decref(instance);
    if (pcc_gc_backend0_collect_candidates(&resurrection, 1) != 0) return fail(21);
    if (finalized != 1 || saved != instance || !clean_context()) return fail(22);
    PyObject *seen = py_weakref_call(weak);
    if (seen != instance) return fail(23);
    py_decref(seen);
    py_decref(saved); saved = 0;
    resurrection = record(instance);
    if (pcc_gc_backend0_collect_candidates(&resurrection, 1) != 1) return fail(24);
    seen = py_weakref_call(weak);
    if (seen != py_None || finalized != 1 || !clean_context()) return fail(25);
    py_decref(seen); py_decref(weak); py_decref((PyObject *)cls);
    if (py_err_occurred() != 0) return fail(26);
    release_view();
    if (pcc_gc_tracking_materialized || pcc_thread_owns_stopped_world()) return fail(28);
    /* The ordinary full-heap entry still collects objects outside any subset. */
    child = py_list_new(0); py_list_append(child, child); py_decref(child);
    if (py_gc_collect() < 1 || !clean_context()) return fail(27);
    for (int mask = 0; mask < 64; ++mask)
        for (int roots = 0; roots < 8; ++roots)
            if (graph_case(mask, roots, 0)) return fail(46);
    if (graph_case(0, 1, 1)) return fail(47);
    if (pcc_gc_tracking_materialized || pcc_thread_owns_stopped_world()) return fail(48);
    puts("GC0_CANDIDATE_REVALIDATION_OK");
    return 0;
}
'''


@pytest.mark.integration
def test_native_candidate_revalidation_preserves_current_roots_and_resurrection(tmp_path, pcc_runtime_archive):
    from pcc.proof.candidate_revalidation import retain
    from tests.owned_c_execution import compile_owned_c_with_runtime
    from tests.proof.reachability_support import replay_graph

    source = tmp_path / 'candidate_revalidation.c'
    source.write_text(PROBE)
    binary = tmp_path / 'candidate_revalidation'
    compile_owned_c_with_runtime(source, binary, runtime_archive=pcc_runtime_archive)
    run = subprocess.run([str(binary)], capture_output=True, text=True, timeout=30,
                         env=dict(os.environ, PATH='/nonexistent'))
    (tmp_path / 'native.stdout').write_text(run.stdout)
    (tmp_path / 'native.stderr').write_text(run.stderr)
    (tmp_path / 'candidate-revalidation.json').write_text(json.dumps({
        'returncode': run.returncode, 'stdout': run.stdout, 'stderr': run.stderr,
    }) + '\n')
    expected = []
    for internal in range(1, 5):
        for external in range(4):
            for rooted in (0, 1):
                kept = retain(True, internal + external, internal, False, bool(rooted), False)
                expected.append(f"edges {internal} {external} {rooted} {int(not kept)}\n")
    for edges in range(64):
        for roots in range(8):
            live = replay_graph(edges, roots)
            bitmap = ''.join('1' if i in live else '0' for i in range(3))
            expected.append(f"graph 3 {edges} {roots} {3 - len(live)} {len(live)} {bitmap}\n")
    expected.append('graph 69 0 1 1 68 ' + '1' * 68 + '0\n')
    expected.append('GC0_CANDIDATE_REVALIDATION_OK\n')
    assert (run.returncode, run.stdout, run.stderr) == (0, ''.join(expected), '')
