"""Enumerate live GC objects by header flag, without tracked lists.

pcc_allocator_object_cells_enumerate walks the allocator's object slabs and
pcc_gc_managed_pointer_index_enumerate the per-object registrations of large
objects. Together they are the collection-time source of tracked candidates
that replaces per-object list maintenance (design: GC0-3 flag-only tracking).
The probe creates small and large containers, tracks, untracks and frees
some, and checks that the walk reports exactly the objects whose header
carries the tracked flag, each once, on every collector.
"""
from __future__ import annotations

import os
from pathlib import Path
import subprocess

import pytest

from tests.owned_c_execution import compile_owned_c_with_runtime
from tests.python.gc_proof_witness import NATIVE_PROOF_UNAVAILABLE, run_witness


C_PROGRAM = r"""
#include "py_runtime.h"
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>

extern void py_gc_track(PyObject *o);
extern void py_gc_untrack(PyObject *o);
extern int64_t pcc_allocator_object_cells_enumerate(PyObject **out, int64_t capacity, int64_t required_flags);
extern int64_t pcc_gc_managed_pointer_index_enumerate(PyObject **out, int64_t capacity, int64_t required_flags);
extern int64_t pcc_gc_managed_pointer_index_enumerate_slice(PyObject **out, int64_t capacity,
    int64_t required_flags, int64_t excluded_flags, int64_t *cursor, int64_t budget);

#define TRACKED 2

static int32_t flags_of(PyObject *o) { return *(int32_t *)((char *)o + 12); }

/* Count and fill without changing table storage while holding the stop and
 * the same table lock as the collector. Static storage avoids raw allocation
 * or hash resize between the count and the fill. */
extern void pcc_gc_default_table_lock(void);
extern void pcc_gc_default_table_unlock(void);
extern int64_t pcc_thread_world_stop_epoch_held(void);
extern int64_t pcc_gc_managed_pointer_rehash(int64_t capacity);
extern int64_t pcc_py_gc_managed_pointer_cap;
extern int64_t pcc_py_gc_managed_pointer_count;
extern PyObject **pcc_py_gc_managed_pointer_slots;
extern int64_t pcc_gc_managed_pointer_find_slot(void *slots, int64_t capacity, void *key);

#define LIMIT 8192
static PyObject *small_found[LIMIT + 1];
static PyObject *large_found[LIMIT + 1];
static PyObject *large_prior[LIMIT + 1];
#define POINTER_LIMIT 65536
static PyObject *pointer_prior[POINTER_LIMIT];

/* The authoritative table may contain untracked as well as tracked keys.
 * Read only its stable slot words, not the object bodies. */
static int64_t check_pointer_index(int save) {
    PyObject **slots = pcc_py_gc_managed_pointer_slots;
    int64_t cap = pcc_py_gc_managed_pointer_cap;
    int64_t count = 0;
    if (!slots || cap < 8 || cap > POINTER_LIMIT * 2 || (cap & (cap - 1))) return -1;
    for (int64_t i = 0; i < cap; ++i) {
        PyObject *key = slots[i];
        if (key) {
            if (pcc_gc_managed_pointer_find_slot(slots, cap, key) != i || count >= POINTER_LIMIT) return -2;
            if (save) pointer_prior[count] = key;
            count++;
        }
    }
    if (count != pcc_py_gc_managed_pointer_count || count > cap / 2) return -3;
    /* A stack address is not a registered managed pointer. No dereference
     * occurs in the probe; its returned vacancy must be physically empty. */
    int64_t absent = pcc_gc_managed_pointer_find_slot(slots, cap, &count);
    if (absent >= 0 || -absent - 1 >= cap || slots[-absent - 1]) return -4;
    if (!save) {
        for (int64_t i = 0; i < count; ++i) {
            int64_t found = pcc_gc_managed_pointer_find_slot(slots, cap, pointer_prior[i]);
            if (found < 0 || found >= cap || slots[found] != pointer_prior[i]) return -5;
            pointer_prior[i] = NULL;
        }
    }
    return count;
}

static int walk_stream(int64_t (*enumerate)(PyObject **, int64_t, int64_t),
                       PyObject **found, const uintptr_t *objects, int n, int *seen,
                       PyObject *canary) {
    int64_t count = enumerate(NULL, 0, TRACKED);
    if (count < 0 || count > LIMIT) return -1;
    found[count] = canary;
    if (enumerate(found, count, TRACKED) != count || found[count] != canary) return -2;
    PyObject *short_fill[2] = {canary, canary};
    if (enumerate(short_fill, 1, TRACKED) != count || short_fill[1] != canary) return -3;
    if (count > 0 && short_fill[0] != found[0]) return -4;
    if (count == 0 && short_fill[0] != canary) return -5;
    for (int i = 0; i < n; i++) seen[i] = 0;
    for (int64_t k = 0; k < count; k++) {
        if ((flags_of(found[k]) & TRACKED) == 0) return -6;
        for (int i = 0; i < n; i++) if ((uintptr_t)found[k] == objects[i]) seen[i]++;
        found[k] = NULL;
    }
    found[count] = NULL;
    return 0;
}

/* All reads stay in the same stopped-world epoch. Compare the actual
 * bounded scan with the stable full scan, including output canaries. */
static int walk_large_slices(PyObject *canary) {
    int64_t count = pcc_gc_managed_pointer_index_enumerate(large_found, LIMIT, TRACKED);
    if (count < 0 || count > LIMIT) return -11;
    for (int mode = 0; mode < 3; ++mode) {
        int64_t cursor[3] = {0, 0, 0};
        int64_t expected = 0;
        int64_t budget = mode == 0 ? 1 : (mode == 1 ? 7 : 512);
        int64_t capacity = mode == 0 ? 1 : 3;
        for (int step = 0; !cursor[2]; ++step) {
            if (step > 100000) return -12;
            PyObject *out[4] = {canary, canary, canary, canary};
            int64_t prior = cursor[1];
            int64_t n = pcc_gc_managed_pointer_index_enumerate_slice(
                out, capacity, TRACKED, 0, cursor, budget);
            if (n < 0 || n > capacity || cursor[1] < prior ||
                cursor[1] - prior > budget || (!cursor[2] && cursor[1] == prior)) return -13;
            for (int64_t k = 0; k < n; ++k) {
                if (expected >= count || out[k] != large_found[expected++]) return -14;
            }
            for (int64_t k = n; k < 4; ++k) if (out[k] != canary) return -15;
        }
        if (expected != count) return -16;
    }
    /* An incomplete cursor belongs to the old array. A real rehash in this
     * same stop must restart at physical slot zero, then cover the new
     * stream in order. Count only the new traversal, not the old prefix. */
    int64_t grown_cursor[3] = {0, 0, 0};
    PyObject *before[2] = {canary, canary};
    int64_t found = pcc_gc_managed_pointer_index_enumerate_slice(
        before, 1, TRACKED, TRACKED, grown_cursor, 7);
    if (found || before[0] != canary || before[1] != canary ||
        grown_cursor[1] != 7 || grown_cursor[2]) return -19;
    for (int64_t k = 0; k < count; ++k) large_prior[k] = large_found[k];
    int64_t old_table = grown_cursor[0], old_cap = pcc_py_gc_managed_pointer_cap;
    int64_t all_keys = check_pointer_index(1);
    if (all_keys <= 0) return -28;
    if (!old_table || old_cap < 256 || old_cap > 65536 ||
        pcc_gc_managed_pointer_rehash(old_cap * 2) != 0 ||
        pcc_py_gc_managed_pointer_cap != old_cap * 2) return -20;
    if (check_pointer_index(0) != all_keys) return -29;
    int64_t grown_count = pcc_gc_managed_pointer_index_enumerate(large_found, LIMIT, TRACKED);
    if (grown_count != count) return -21;
    for (int64_t k = 0; k < count; ++k) {
        int64_t same = 0;
        for (int64_t j = 0; j < grown_count; ++j)
            if (large_prior[k] == large_found[j]) same++;
        if (same != 1) return -27;
        large_prior[k] = NULL;
    }
    int64_t next = 0;
    for (int step = 0; !grown_cursor[2]; ++step) {
        if (step > 131072) return -22;
        PyObject *out[2] = {canary, canary};
        int64_t prior = grown_cursor[1];
        int64_t n = pcc_gc_managed_pointer_index_enumerate_slice(out, 1, TRACKED, 0, grown_cursor, 1);
        if (!grown_cursor[0] || grown_cursor[0] == old_table ||
            grown_cursor[1] != (step == 0 ? 1 : prior + 1) || n < 0 || n > 1 ||
            out[1] != canary) return -23;
        if (n) {
            if (next >= grown_count || out[0] != large_found[next++]) return -24;
        } else if (out[0] != canary) return -25;
    }
    if (next != grown_count) return -26;
    /* An excluded bit identical to the required bit admits no object. */
    int64_t cursor[3] = {0, 0, 0};
    for (int step = 0; !cursor[2]; ++step) {
        if (step > 100000) return -17;
        PyObject *out = canary;
        if (pcc_gc_managed_pointer_index_enumerate_slice(&out, 1, TRACKED, TRACKED, cursor, 7) ||
            out != canary) return -18;
    }
    for (int64_t k = 0; k < count; ++k) large_found[k] = NULL;
    return 0;
}

static int walk(const uintptr_t *objects, int n, int *seen, int *small_seen,
                int *large_seen, PyObject *canary) {
    if (pcc_stop_the_world() != 0) return -7;
    pcc_py_gc_minor_graph_lock();
    pcc_gc_default_table_lock();
    int64_t epoch = pcc_thread_world_stop_epoch_held();
    int status = -8;
    if (epoch >= 0 && pcc_thread_owns_stopped_world()) {
        status = walk_stream(pcc_allocator_object_cells_enumerate,
                             small_found, objects, n, small_seen, canary);
        if (status == 0)
            status = walk_stream(pcc_gc_managed_pointer_index_enumerate,
                                 large_found, objects, n, large_seen, canary);
        if (status == 0)
            status = walk_large_slices(canary);
        if (status == 0)
            for (int i = 0; i < n; i++) seen[i] = small_seen[i] + large_seen[i];
        if (pcc_thread_world_stop_epoch_held() != epoch) status = -9;
    }
    pcc_gc_default_table_unlock();
    pcc_py_gc_minor_graph_unlock();
    if (pcc_resume_world() != 0) return -10;
    return status;
}

int main(void) {
    py_gc_init();
    py_gc_disable();
    PyObject *list = py_list_new(0);
    PyObject *dict = py_dict_new();
    PyObject *small = py_tuple_new(3);
    PyObject *big = py_tuple_new(4096);          /* 32 KiB of items: no slab class */
    PyObject *text = py_str_new("leaf", 4);
    if (!list || !dict || !small || !big || !text) return 3;
    for (int i = 0; i < 3; i++) py_tuple_set_item(small, i, py_int_from_i64(i));
    for (int i = 0; i < 4096; i++) py_tuple_set_item(big, i, py_int_from_i64(i));
    py_gc_track(list);
    py_gc_track(dict);
    py_gc_track(big);
    py_gc_track(small);
    py_gc_untrack(small);
    PyObject *objects[5] = {list, dict, small, big, text};
    uintptr_t identities[5];
    for (int i = 0; i < 5; i++) identities[i] = (uintptr_t)objects[i];
    int seen[5], small_seen[5], large_seen[5];
    int status = walk(identities, 5, seen, small_seen, large_seen, text);
    if (status != 0) return 10 - status;
    /* Exactly the flagged objects, each once. Large objects are walked from
     * GC0's managed pointer set; tracing collectors index every object in
     * their own object index instead, outside this walk. */
    for (int i = 0; i < 5; i++) {
        int flagged = (flags_of(objects[i]) & TRACKED) != 0;
        if (seen[i] != flagged) return 20 + i;
    }
    if (small_seen[0] != 1 || small_seen[1] != 1 || small_seen[2] != 0 ||
        small_seen[3] != 0 || large_seen[0] != 0 || large_seen[1] != 0 ||
        large_seen[2] != 0 || large_seen[3] != 1) return 26;
    int big_seen = seen[3];
    printf("%d %d %d %d", seen[0], seen[1], seen[2], big_seen);
    /* A dead object leaves the walk with its cell. */
    py_decref(dict);
    status = walk(identities, 2, seen, small_seen, large_seen, text);
    if (status != 0) return 30 - status;
    if (seen[1] != 0) return 33;
    printf(" %d\n", seen[0]);
    py_decref(list);
    py_decref(small);
    py_decref(big);
    py_decref(text);
    py_gc_enable();
    return 0;
}
"""


@pytest.mark.integration
def test_tracked_object_walk_reports_exactly_flagged_live_objects(tmp_path, pcc_runtime_archive):
    source = tmp_path / "gc_object_walk.c"
    source.write_text(C_PROGRAM, encoding="utf-8")
    binary = tmp_path / "gc_object_walk"
    compile_owned_c_with_runtime(source, binary, runtime_archive=Path(pcc_runtime_archive))
    ran = subprocess.run([str(binary)], capture_output=True, text=True, timeout=60,
                         env=dict(os.environ, PATH="/nonexistent"))
    assert (ran.returncode, ran.stdout, ran.stderr) == (0, "1 1 0 1 1\n", "")


INSERT_PROGRAM = r"""
#include "py_runtime.h"
#include <stdint.h>
#include <stdio.h>

extern int64_t pcc_py_gc_managed_pointer_cap;
extern int64_t pcc_py_gc_managed_pointer_count;
extern PyObject **pcc_py_gc_managed_pointer_slots;
extern void *pcc_py_gc_managed_pointer_published;
extern void *pcc_py_gc_index_retired_tables;
extern int64_t pcc_gc_managed_pointer_index_seen(void *);
extern int64_t pcc_gc_managed_pointer_index_contains(void *);
extern int64_t pcc_gc_managed_pointer_index_insert(void *);
extern int64_t pcc_gc_managed_pointer_rehash(int64_t);
extern int64_t pcc_gc_managed_pointer_find_slot(void *, int64_t, void *);

static PyObject *old_residents[65536];

int main(void) {
    py_gc_init();
    py_gc_disable();
    int32_t map=3;
    PyObject *roots[3]={NULL,NULL,NULL};
    pcc_gc_frame_enter(&map,roots);
    int64_t before=pcc_py_gc_managed_pointer_count;
    pcc_gc_store_root_take(&roots[0],py_tuple_new(4096));
    if(!roots[0] || py_err_occurred() || pcc_py_gc_managed_pointer_count!=before+1) return 10;
    pcc_gc_store_root_take(&roots[1],py_tuple_new(4096));
    if(!roots[1] || py_err_occurred() || roots[0]==roots[1] || pcc_py_gc_managed_pointer_count!=before+2) return 11;
    if(pcc_stop_the_world()!=0) return 12;
    pcc_py_gc_minor_graph_lock();
    int64_t cap=pcc_py_gc_managed_pointer_cap;
    PyObject **table=pcc_py_gc_managed_pointer_slots;
    struct Published { PyObject **slots; int64_t cap; };
    struct Retired { struct Retired *next; void *block; };
    struct Published *old_record=(struct Published *)pcc_py_gc_managed_pointer_published;
    if(!old_record || old_record->slots!=table || old_record->cap!=cap) return 31;
    int64_t slot=pcc_gc_managed_pointer_find_slot(table,cap,roots[0]);
    if(slot<0 || slot>=cap || table[slot]!=roots[0]) return 13;
    if(pcc_gc_managed_pointer_index_insert(roots[0])!=0 ||
       pcc_gc_managed_pointer_index_insert(NULL)!=-1 ||
       pcc_gc_managed_pointer_index_insert((void *)(uintptr_t)3)!=-1 ||
       pcc_py_gc_managed_pointer_slots!=table || pcc_py_gc_managed_pointer_count!=before+2 ||
       pcc_gc_managed_pointer_find_slot(table,cap,roots[0])!=slot) return 14;
    if(cap<8 || cap>65536) return 22;
    int64_t residents=0;
    for(int64_t i=0;i<cap;++i) {
        if(!table[i]) continue;
        if(pcc_gc_managed_pointer_find_slot(table,cap,table[i])!=i) return 23;
        old_residents[residents++]=table[i];
    }
    if(residents!=before+2 || pcc_gc_managed_pointer_rehash(cap*2)!=0 ||
       pcc_py_gc_managed_pointer_cap!=cap*2 || pcc_py_gc_managed_pointer_slots==table ||
       pcc_py_gc_managed_pointer_count!=before+2 ||
       !pcc_gc_managed_pointer_index_contains(roots[0]) ||
       !pcc_gc_managed_pointer_index_contains(roots[1])) return 15;
    /* Validate the fully copied table before a subsequent insertion. Every
       new resident has its own canonical probe slot, and every old resident
       remains present. Equality of counts excludes invented residents. */
    PyObject **copied=pcc_py_gc_managed_pointer_slots;
    int64_t copied_cap=pcc_py_gc_managed_pointer_cap;
    struct Published *fresh=(struct Published *)pcc_py_gc_managed_pointer_published;
    if(!fresh || fresh==old_record || fresh->slots!=copied || fresh->cap!=copied_cap) return 32;
    int found_record=0,found_table=0;
    for(struct Retired *r=(struct Retired *)pcc_py_gc_index_retired_tables;r;r=r->next) {
        if(r->block==(void *)old_record) found_record=1;
        if(r->block==(void *)table) found_table=1;
    }
    if(!found_record || !found_table || old_record->slots!=table || old_record->cap!=cap) return 33;
    if(pcc_gc_managed_pointer_index_seen(roots[0])!=1 || pcc_gc_managed_pointer_index_seen(roots[1])!=1) return 34;
    int64_t copied_count=0;
    for(int64_t i=0;i<copied_cap;++i) {
        if(!copied[i]) continue;
        if(pcc_gc_managed_pointer_find_slot(copied,copied_cap,copied[i])!=i) return 28;
        ++copied_count;
    }
    if(copied_count!=residents) return 29;
    for(int64_t i=0;i<residents;++i) {
        int64_t found=pcc_gc_managed_pointer_find_slot(copied,copied_cap,old_residents[i]);
        if(found<0 || found>=copied_cap || copied[found]!=old_residents[i]) return 30;
    }
    pcc_py_gc_minor_graph_unlock();
    if(pcc_resume_world()!=0) return 16;
    pcc_gc_store_root_take(&roots[2],py_tuple_new(4096));
    if(!roots[2] || py_err_occurred() || pcc_py_gc_managed_pointer_count!=before+3) return 17;
    if(pcc_stop_the_world()!=0) return 18;
    pcc_py_gc_minor_graph_lock();
    for(int i=0;i<3;++i) {
        int64_t found=pcc_gc_managed_pointer_find_slot(pcc_py_gc_managed_pointer_slots,
                      pcc_py_gc_managed_pointer_cap,roots[i]);
        if(found<0 || found>=pcc_py_gc_managed_pointer_cap ||
           pcc_py_gc_managed_pointer_slots[found]!=roots[i]) return 19;
    }
    if(pcc_gc_managed_pointer_index_insert(roots[2])!=0 || pcc_py_gc_managed_pointer_count!=before+3) return 20;
    table=pcc_py_gc_managed_pointer_slots;
    int64_t new_cap=pcc_py_gc_managed_pointer_cap;
    int64_t new_residents=0;
    for(int64_t i=0;i<new_cap;++i) {
        if(!table[i]) continue;
        if(pcc_gc_managed_pointer_find_slot(table,new_cap,table[i])!=i) return 24;
        ++new_residents;
    }
    if(new_residents!=residents+1 || new_residents!=pcc_py_gc_managed_pointer_count) return 25;
    for(int64_t i=0;i<residents;++i) {
        if(old_residents[i]==roots[2]) return 26;
        int64_t found=pcc_gc_managed_pointer_find_slot(table,new_cap,old_residents[i]);
        if(found<0 || found>=new_cap || table[found]!=old_residents[i]) return 27;
    }
    pcc_py_gc_minor_graph_unlock();
    if(pcc_resume_world()!=0) return 21;
    for(int i=0;i<3;++i) pcc_gc_store_root(&roots[i],NULL);
    pcc_gc_frame_leave(roots);
    printf("managed insert %lld %lld\n", (long long)cap, (long long)(before+3));
    return 42;
}
"""


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=NATIVE_PROOF_UNAVAILABLE)
def test_actual_managed_pointer_insert_and_duplicate_after_growth(tmp_path,pcc_runtime_archive):
    result=run_witness(tmp_path,"managed-insert",INSERT_PROGRAM,pcc_runtime_archive)
    fields=result.split()
    assert fields[:2]==[b"managed",b"insert"] and len(fields)==4
    assert int(fields[2])>=8 and int(fields[3])>=3
    print(result.decode().strip())


REMOVE_PROGRAM = r"""
#include "py_runtime.h"
#include <stdint.h>
#include <stdio.h>

extern int64_t pcc_py_gc_managed_pointer_cap;
extern int64_t pcc_py_gc_managed_pointer_count;
extern PyObject **pcc_py_gc_managed_pointer_slots;
extern int64_t pcc_gc_managed_pointer_index_remove(void *);
extern int64_t pcc_gc_managed_pointer_index_insert(void *);
extern int64_t pcc_gc_managed_pointer_find_slot(void *, int64_t, void *);
extern int64_t pcc_gc_index_py_hash_ptr(void *);
#define ROOTS 256
#define MAX_CAP 131072
static PyObject *prior[MAX_CAP];
static PyObject *expected[MAX_CAP];

/* Observe the physical search path, independently of find_slot's result.
 * A resident's home-to-slot prefix must contain no empty slot. */
static int path_reaches(PyObject **table, int64_t cap, int64_t slot, int64_t hole) {
    int64_t mask=cap-1;
    int64_t q=pcc_gc_index_py_hash_ptr(table[slot])&mask;
    int seen=hole<0;
    for(int64_t n=0;n<cap;n++) {
        if(!table[q]) return 0;
        if(q==hole) seen=1;
        if(q==slot) return seen;
        q=(q+1)&mask;
    }
    return 0;
}

/* Future physical probes are untouched by previous writes to older holes.
 * Choose a real cluster containing a selected and an unselected key. */
static int has_stay(PyObject **table, int64_t cap, int64_t origin) {
    int64_t mask=cap-1, hole=origin;
    for(int64_t d=1;d<cap;d++) {
        int64_t q=(origin+d)&mask;
        PyObject *key=table[q];
        if(!key) return 0;
        int64_t home=pcc_gc_index_py_hash_ptr(key)&mask;
        if(((q-home)&mask)>=((q-hole)&mask)) hole=q;
        else return 1;
    }
    return 0;
}

int main(void) {
    py_gc_init();
    py_gc_disable();
    int32_t map=ROOTS;
    PyObject *roots[ROOTS]={NULL};
    pcc_gc_frame_enter(&map,roots);
    for(int i=0;i<ROOTS;i++){
        pcc_gc_store_root_take(&roots[i],py_tuple_new(4096));
        if(!roots[i] || py_err_occurred()) return 10;
    }
    if(pcc_stop_the_world()!=0) return 11;
    pcc_py_gc_minor_graph_lock();
    int64_t cap=pcc_py_gc_managed_pointer_cap;
    int64_t count=pcc_py_gc_managed_pointer_count;
    PyObject **table=pcc_py_gc_managed_pointer_slots;
    if(cap<8 || cap>MAX_CAP || count>cap/2) return 12;
    int64_t mask=cap-1;
    int64_t target=-1;
    int64_t hole=-1;
    PyObject *moved=NULL;
    for(int i=0;i<ROOTS;i++){
        int64_t where=pcc_gc_managed_pointer_find_slot(table,cap,roots[i]);
        if(where<0 || where>=cap || table[where]!=roots[i]) return 13;
        int64_t next=(where+1)&mask;
        PyObject *key=table[next];
        if(key && ((next-(pcc_gc_index_py_hash_ptr(key)&mask))&mask)>=1 && has_stay(table,cap,where)) {
            target=i;hole=where;moved=key;break;
        }
    }
    PyObject *removed=NULL;
    if(target>=0) removed=roots[target];
    /* Large allocator runs can give the rooted tuples distinct homes.
     * Fall back to an existing registered collision in the same locked
     * snapshot; no dereference or lifetime mutation is needed. */
    if(!removed) {
        for(int64_t j=0;j<cap;j++) {
            int64_t next=(j+1)&mask;
            PyObject *key=table[next];
            if(table[j] && key && ((next-(pcc_gc_index_py_hash_ptr(key)&mask))&mask)>=1 && has_stay(table,cap,j)) {
                removed=table[j];hole=j;moved=key;break;
            }
        }
    }
    if(!removed || !moved) return 14;
    if(!path_reaches(table,cap,(hole+1)&mask,hole)) return 24;
    int64_t live=0;
    for(int64_t j=0;j<cap;j++) {
        prior[j]=table[j]; expected[j]=table[j];
        if(prior[j]){
            if(pcc_gc_managed_pointer_find_slot(table,cap,prior[j])!=j) return 15;
            if(!path_reaches(table,cap,j,-1)) return 25;
            live++;
        }
    }
    if(live!=count) return 16;
    /* Reconstruct the exact physical scan from its initial snapshot. At
     * each unselected slot, clear only the private copy's logical hole,
     * then require the real native lookup to keep the original hit. */
    int64_t current=hole, stays=0, other_hits=0, physical_hits=0;
    int64_t zero_distance=1, settled_hits=0, beyond_hits=0;
    while(zero_distance<cap && prior[(hole+zero_distance)&mask]) zero_distance++;
    if(zero_distance==cap) return 33;
    int64_t anchor=(hole+zero_distance)&mask;
    /* With the first hole cleared, keys beyond the first original empty
     * slot still hit their original position. Restore the physical copy
     * before reconstructing the real scan. */
    expected[hole]=NULL;
    for(int64_t j=0;j<cap;j++) {
        PyObject *other=expected[j];
        if(other && ((j-hole)&mask)>zero_distance &&
           pcc_gc_managed_pointer_find_slot(expected,cap,other)!=j) return 39;
    }
    expected[hole]=removed;
    for(int64_t d=1;d<cap;d++) {
        int64_t q=(hole+d)&mask;
        PyObject *key=expected[q];
        if(!key) break;
        int64_t home=pcc_gc_index_py_hash_ptr(key)&mask;
        if(pcc_gc_managed_pointer_find_slot(expected,cap,key)!=q) return 27;
        if(d>=zero_distance || expected[anchor]) return 34;
        /* Derive the later-hole distance from actual residents and the
         * unchanged first empty slot, not from a supplied path assumption. */
        for(int64_t j=0;j<cap;j++) {
            PyObject *other=expected[j];
            if(!other || j==current) continue;
            int64_t offset=(j-hole)&mask;
            if(offset>=d && offset<=zero_distance) continue;
            int64_t base=pcc_gc_index_py_hash_ptr(other)&mask;
            if(pcc_gc_managed_pointer_find_slot(expected,cap,other)!=j ||
               ((j-base)&mask)>=((anchor-base)&mask) ||
               ((j-base)&mask)>=((q-base)&mask)) return 35;
            PyObject *saved=expected[current];
            expected[current]=NULL;
            if(pcc_gc_managed_pointer_find_slot(expected,cap,other)!=j) return 40;
            expected[current]=saved;
            if(offset<d) settled_hits++;
            else beyond_hits++;
        }
        if(((q-home)&mask)>=((q-current)&mask)) {
            /* Every other reachable key whose search path ends before the
             * new hole must remain reachable. Check the precise premise
             * and result with the real native lookup on the private copy. */
            for(int64_t j=0;j<cap;j++) {
                PyObject *other=expected[j];
                if(!other || j==current || other==key) continue;
                int64_t base=pcc_gc_index_py_hash_ptr(other)&mask;
                if(((j-base)&mask)>=((q-base)&mask)) continue;
                if(pcc_gc_managed_pointer_find_slot(expected,cap,other)!=j) return 31;
            }
            expected[current]=key;
            expected[q]=NULL;
            if(pcc_gc_managed_pointer_find_slot(expected,cap,key)!=current) return 36;
            for(int64_t j=0;j<cap;j++) {
                PyObject *other=expected[j];
                if(!other || j==current || other==key) continue;
                int64_t base=pcc_gc_index_py_hash_ptr(other)&mask;
                if(((j-base)&mask)>=((q-base)&mask)) continue;
                if(pcc_gc_managed_pointer_find_slot(expected,cap,other)!=j ||
                   !path_reaches(expected,cap,j,-1)) return 32;
                other_hits++;
            }
            expected[q]=key;
            if(pcc_gc_managed_pointer_find_slot(expected,cap,key)!=current) return 37;
            physical_hits++;
            for(int64_t j=0;j<cap;j++) {
                PyObject *other=expected[j];
                if(!other || j==current || other==key) continue;
                /* All other residents retain their physical hit, including
                 * not-yet-scanned keys that cannot yet survive a logical clear. */
                if(pcc_gc_managed_pointer_find_slot(expected,cap,other)!=j) return 38;
                physical_hits++;
            }
            current=q;
        } else {
            PyObject *saved=expected[current];
            expected[current]=NULL;
            if(pcc_gc_managed_pointer_find_slot(expected,cap,key)!=q ||
               !path_reaches(expected,cap,q,-1)) return 28;
            expected[current]=saved;
            stays++;
        }
    }
    if(!stays || !other_hits || !settled_hits || !beyond_hits || physical_hits<=other_hits) return 29;
    expected[current]=NULL;
    if(pcc_gc_managed_pointer_index_remove(removed)!=1 || pcc_py_gc_managed_pointer_count!=count-1 ||
       pcc_py_gc_managed_pointer_slots!=table || table[hole]!=moved) return 17;
    /* Independently locate the first empty slot in the removed key's own
     * cyclic lookup roster. A removed-key lookup must return that exact
     * negative vacancy encoding before the repeated no-write removal. */
    int64_t removed_home=pcc_gc_index_py_hash_ptr(removed)&mask;
    int64_t vacancy_offset=0;
    while(vacancy_offset<cap && expected[(removed_home+vacancy_offset)&mask]) vacancy_offset++;
    if(vacancy_offset==cap) return 43;
    int64_t vacancy=(removed_home+vacancy_offset)&mask;
    if(pcc_gc_managed_pointer_find_slot(table,cap,removed)!=-vacancy-1 ||
       pcc_gc_managed_pointer_index_remove(removed)!=0 ||
       pcc_gc_managed_pointer_index_remove(NULL)!=0 ||
       pcc_gc_managed_pointer_index_remove((void *)(uintptr_t)3)!=0 ||
       pcc_py_gc_managed_pointer_count!=count-1) return 18;
    live=0;
    int64_t last_moved=-1;
    int64_t moved_count=0;
    for(int64_t j=0;j<cap;j++) {
        if(table[j]!=expected[j]) return 30;
        if(table[j]==moved) { last_moved=j; moved_count++; }
        if(table[j]){
            if(table[j]==removed || pcc_gc_managed_pointer_find_slot(table,cap,table[j])!=j) return 19;
            if(!path_reaches(table,cap,j,-1)) return 26;
            live++;
        }
        if(prior[j] && prior[j]!=removed){
            int64_t found=pcc_gc_managed_pointer_find_slot(table,cap,prior[j]);
            if(found<0 || found>=cap || table[found]!=prior[j]) return 20;
        }
    }
    if(live!=count-1) return 21;
    if(moved_count!=1 || last_moved!=hole ||
       pcc_gc_managed_pointer_find_slot(table,cap,moved)!=last_moved) return 41;
    /* Restore the registration before releasing the owning lock/epoch. */
    if(pcc_gc_managed_pointer_index_insert(removed)!=1 || pcc_py_gc_managed_pointer_count!=count ||
       pcc_gc_managed_pointer_find_slot(table,cap,removed)<0) return 22;
    for(int64_t j=0;j<cap;j++) { prior[j]=NULL; expected[j]=NULL; }
    pcc_py_gc_minor_graph_unlock();
    if(pcc_resume_world()!=0) return 23;
    for(int i=0;i<ROOTS;i++) pcc_gc_store_root(&roots[i],NULL);
    pcc_gc_frame_leave(roots);
    printf("managed backshift %lld %lld %lld %lld %lld %lld %lld\n",(long long)count,(long long)hole,(long long)stays,(long long)other_hits,(long long)settled_hits,(long long)beyond_hits,(long long)physical_hits);
    return 42;
}
"""


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=NATIVE_PROOF_UNAVAILABLE)
def test_actual_managed_pointer_remove_moves_live_key_and_preserves_every_other_identity(tmp_path,pcc_runtime_archive):
    result=run_witness(tmp_path,"managed-backshift",REMOVE_PROGRAM,pcc_runtime_archive)
    fields=result.split()
    assert fields[:2]==[b"managed",b"backshift"] and len(fields)==9
    assert int(fields[2])>=256 and int(fields[3])>=0 and all(int(x)>0 for x in fields[4:])
    print(result.decode().strip())
