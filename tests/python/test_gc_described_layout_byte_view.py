"""Existing described owner API, not Go slice lowering or a new GC mechanism.

The abstract owner liveness obligation is checked by
``tests/proof/test_described_owner_lifecycle.py``. This independent native
control exercises the corresponding allocation, copy, move and disposal
operations on the production API. It deliberately keeps byte offsets and
lengths as scalar C data and never retains a raw payload address across a
safepoint. It does not qualify a Go frontend or a moving collector.
"""
import os
import platform
import subprocess
import sys

import pytest


C_SOURCE = r'''
#include "py_runtime.h"
#include "pcc_described_layout.h"
#include <stdint.h>
extern int64_t pcc_gc_granule_is_object_start(void *);
extern int64_t pcc_gc_managed_pointer_index_contains(void *);
extern int64_t pcc_py_gc_managed_pointer_count;
extern int64_t pcc_gc_pointer_register_raw_into_root(PyObject *,PyObject **);
extern void pcc_gc_store_field_ptr(PyObject *,PyObject **,PyObject *);
extern void pcc_gc_young_request_set(int64_t);
extern int64_t pcc_gc_backend0_full_set_slice_us(int64_t);
extern int64_t pcc_gc_backend0_full_set_concurrent(int64_t);
extern int64_t pcc_gc_backend0_full_counter(int64_t);
extern int64_t pcc_gc_backend0_full_begin(void);
extern int64_t pcc_gc_backend0_full_step(void);
extern int pcc_gc_full_phase;
extern int pcc_gc_config_initialized;
extern int pcc_diagnostics_runtime_log_fast_state;
extern int pcc_gc_refcount_atomic;
extern int pcc_gc_refcount_fast;
extern int pcc_gc_refcount_provenance_probe;
extern int pcc_debug_runtime_enabled_cache;
extern int64_t pcc_diagnostics_runtime_log_enabled(const char *);
extern int64_t pcc_debug_runtime_enabled_py(void);
static const int64_t bytes_desc[] = {1,32,1,0,0};
/* The separate V2 counted-object layout is not a V1 constructor input. */
static const int64_t wrong_version_desc[] = {2,32,1,0,0};
static const int64_t cycle_desc[] = {1,48,0,1,0,40};

/* Test-only view data. The registered owner is always a base pointer;
   scalar offsets never enter a collector root or survive as raw addresses. */
typedef struct ByteView {
    PyObject *owner;
    int64_t offset, length, capacity;
} ByteView;

/* The source-bound proof covers only the actual configured/no-log fast path.
   Observe the production words rather than assuming which entry branch ran. */
static int in_proved_mode(void) {
    return pcc_gc_backend()==0&&pcc_gc_config_initialized==1&&pcc_diagnostics_runtime_log_fast_state==0;
}

/* The described-copy proof follows the checked tail, not the ordinary
   fast-tag retain. Confirm its actual threaded, no-probe premises and the
   pointer-free described base header before invoking the real copy. */
static int in_proved_copy_mode(ByteView *v) {
    if(!in_proved_mode() || !pcc_threads_enabled() || pcc_gc_refcount_atomic!=1 ||
       pcc_gc_refcount_fast!=0 || pcc_gc_refcount_provenance_probe!=0)return 0;
    pcc_thread_no_park_enter();
    PyObjectHeader *header=(PyObjectHeader *)v->owner;
    int valid=header && header->type_tag==PY_TYPE_DESCRIBED_LAYOUT && header->flags==0 &&
        header->refcount>0 && header->refcount<9223372036854775807LL;
    pcc_thread_no_park_exit();
    return valid;
}

/* Inspect the actual completed publication under a bounded no-park read:
   initial counted owner and descriptor geometry, including the last byte
   of both small and raw allocations, were initialized before returning. */
static int initial_metadata(ByteView *v, int64_t capacity) {
    pcc_thread_no_park_enter();
    PyObjectHeader *h=(PyObjectHeader *)v->owner;
    int valid=h && h->refcount==1 && h->type_tag==PY_TYPE_DESCRIBED_LAYOUT && h->flags==0 &&
        *(const int64_t **)((char*)h+16)==bytes_desc && *(int64_t *)((char*)h+24)==capacity;
    if(valid && capacity>0)valid=((unsigned char *)h)[32]==0 && ((unsigned char *)h)[31+capacity]==0;
    pcc_thread_no_park_exit();
    return valid;
}

/* Check the actual completed nonterminal root-drop proof premises: the
   store's own debug cache is known off, the shared checked-tail modes
   match, and the still-live backing's immutable words/count agree. */
static int in_proved_drop_state(ByteView *v, int64_t capacity, int64_t expected) {
    if(!in_proved_copy_mode(v)||pcc_debug_runtime_enabled_cache!=0)return 0;
    pcc_thread_no_park_enter();
    PyObjectHeader *h=(PyObjectHeader *)v->owner;
    int valid=h && h->refcount==expected && h->type_tag==PY_TYPE_DESCRIBED_LAYOUT && h->flags==0 &&
        *(const int64_t **)((char*)h+16)==bytes_desc && *(int64_t *)((char*)h+24)==capacity;
    pcc_thread_no_park_exit();
    return valid;
}

static int64_t count(ByteView *v) {
    pcc_thread_no_park_enter();
    int64_t result = ((PyObjectHeader *)v->owner)->refcount;
    pcc_thread_no_park_exit();
    return result;
}
static int read_byte(ByteView *v, int64_t index) {
    if(index<0 || index>=v->length)return -1;
    pcc_thread_no_park_enter();
    int result = ((unsigned char *)v->owner)[32+v->offset+index];
    pcc_thread_no_park_exit();
    return result;
}
static void write_byte(ByteView *v, int64_t index, unsigned char value) {
    if(index<0 || index>=v->length)return;
    pcc_thread_no_park_enter();
    ((unsigned char *)v->owner)[32+v->offset+index] = value;
    pcc_thread_no_park_exit();
}

/* Exercise both collector paths with an unrelated tracked cycle. The live
   byte owner has no pointer slots and must not be interpreted as a cycle. */
static int collect_cycle(PyObject **cycle) {
    py_gc_disable();
    if(!pcc_gc_described_alloc_into_root(cycle,cycle_desc,sizeof(cycle_desc),0))return 1;
    int64_t token=pcc_gc_foreign_lease_acquire(cycle);
    if(token<0)return 6;
    pcc_gc_store_field_ptr(*cycle,(PyObject **)((char *)*cycle+40),*cycle);
    if(pcc_gc_foreign_lease_release(cycle,token))return 7;
    uintptr_t address=(uintptr_t)*cycle;
    if(py_gc_collect()!=0)return 2;
    pcc_gc_store_root(cycle,0);
    py_gc_enable();
    pcc_gc_backend0_full_set_slice_us(0);
    pcc_gc_backend0_full_set_concurrent(0);
    int64_t completed=pcc_gc_backend0_full_counter(0),stops=pcc_gc_backend0_full_counter(1);
    if(!pcc_gc_backend0_full_begin())return 3;
    for(int i=0;i<10000&&pcc_gc_full_phase;i++)pcc_gc_backend0_full_step();
    if(pcc_gc_full_phase||pcc_gc_backend0_full_counter(0)!=completed+1||
       pcc_gc_backend0_full_counter(1)<=stops+1)return 4;
    pcc_gc_young_request_set(1);
    int64_t reclaimed=py_gc_collect();
    pcc_gc_young_request_set(0);
    py_gc_disable();
    return reclaimed==1 && pcc_gc_granule_is_object_start((void *)address)==-1 ? 0 : 5;
}

static int exercise(int64_t capacity) {
    ByteView producer={0,0,0,0},caller={0,0,0,0},alias={0,0,0,0},other={0,0,0,0};
    PyObject *cycle=0;
    void *handles[5];
    int64_t registered=pcc_gc_scheduler_root_count();
    int64_t leases=pcc_gc_foreign_lease_count_quiescent();
    handles[0]=pcc_gc_scheduler_root_register_handle(&producer.owner);
    handles[1]=pcc_gc_scheduler_root_register_handle(&caller.owner);
    handles[2]=pcc_gc_scheduler_root_register_handle(&alias.owner);
    handles[3]=pcc_gc_scheduler_root_register_handle(&other.owner);
    handles[4]=pcc_gc_scheduler_root_register_handle(&cycle);
    for(int i=0;i<5;i++)if(!handles[i])return 1;
    if(pcc_gc_scheduler_root_count()!=registered+5 || leases<0)return 2;
    int64_t keys=pcc_py_gc_managed_pointer_count,depth=pcc_thread_no_park_depth();
    if(pcc_gc_described_alloc_into_root(0,bytes_desc,sizeof(bytes_desc),capacity)||
       pcc_gc_described_alloc_into_root(&producer.owner,0,sizeof(bytes_desc),capacity)||producer.owner)return 37;
    if(pcc_gc_described_alloc_into_root(&producer.owner,wrong_version_desc,sizeof(wrong_version_desc),capacity)||producer.owner)return 38;
    if(pcc_gc_described_alloc_into_root(&producer.owner,bytes_desc,sizeof(bytes_desc),-1)||producer.owner)return 3;
    if(pcc_gc_described_alloc_into_root(&producer.owner,bytes_desc,sizeof(bytes_desc),9223372036854775776LL)||producer.owner)return 4;
    if(pcc_py_gc_managed_pointer_count!=keys||pcc_thread_no_park_depth()!=depth)return 33;
    if(!pcc_gc_described_alloc_into_root(&producer.owner,bytes_desc,sizeof(bytes_desc),capacity))return 5;
    producer.length=capacity?capacity-1:0;
    producer.capacity=capacity;
    uintptr_t address=(uintptr_t)producer.owner;
    if(!address||count(&producer)!=1||py_gc_is_tracked(producer.owner))return 6;
    if(!initial_metadata(&producer,capacity)||pcc_thread_no_park_depth()!=depth)return 34;
    if(capacity==20000) {
        if(pcc_gc_granule_is_object_start(producer.owner)!=-1||pcc_gc_managed_pointer_index_contains(producer.owner)!=1)return 7;
        /* Direct negative controls on the actual raw registration helper.
           An existing live indexed owner is deliberately presented again.
           No caller consumes a duplicate result or attempts to free it. */
        if(pcc_py_gc_managed_pointer_count!=keys+1||
           pcc_gc_pointer_register_raw_into_root(producer.owner,&caller.owner)!=0||caller.owner||
           pcc_gc_pointer_register_raw_into_root(producer.owner,&producer.owner)!=-1||
           pcc_gc_pointer_register_raw_into_root(0,&caller.owner)!=-1||
           pcc_gc_pointer_register_raw_into_root(producer.owner,0)!=-1||
           (uintptr_t)producer.owner!=address||count(&producer)!=1||
           pcc_py_gc_managed_pointer_count!=keys+1||pcc_thread_no_park_depth()!=depth)return 35;
    } else if(pcc_gc_granule_is_object_start(producer.owner)!=1||pcc_py_gc_managed_pointer_count!=keys)return 8;
    if(producer.length && read_byte(&producer,producer.length-1)!=0)return 9;
    if(producer.length)write_byte(&producer,producer.length-1,19);
    if(!in_proved_mode())return 29;
    /* Transfer into the caller's previously registered empty root. */
    if(pcc_gc_root_move(&caller.owner,&producer.owner)||producer.owner||
       (uintptr_t)caller.owner!=address||count(&caller)!=1)return 10;
    caller.length=producer.length;caller.capacity=producer.capacity;
    producer.length=producer.capacity=0;
    if(caller.length && read_byte(&caller,caller.length-1)!=19)return 11;
    if(!in_proved_copy_mode(&caller))return 31;
    /* Independent alias owns a reference but has separate scalar bounds. */
    if(pcc_gc_root_copy_local(&alias.owner,&caller.owner,0)||
       alias.owner!=caller.owner||count(&alias)!=2)return 12;
    if(!in_proved_copy_mode(&alias)||count(&caller)!=2)return 32;
    alias.offset=capacity?capacity-5:0;
    alias.length=capacity?2:0;alias.capacity=capacity?3:0;
    if(alias.length && read_byte(&alias,0)!=0)return 13;
    if(alias.length) {
        write_byte(&alias,0,71);
        if(read_byte(&caller,alias.offset)!=71 || read_byte(&alias,alias.length)!=-1)return 14;
    }
    /* A fresh allocation and every failed transaction keep the old owners. */
    if(!pcc_gc_described_alloc_into_root(&other.owner,bytes_desc,sizeof(bytes_desc),8)||
       (uintptr_t)other.owner==address||count(&other)!=1)return 15;
    uintptr_t other_address=(uintptr_t)other.owner;
    if(pcc_gc_root_move(&other.owner,&alias.owner)!=-4 ||
       pcc_gc_root_copy_local(&other.owner,&alias.owner,0)!=-4 ||
       pcc_gc_root_move(&alias.owner,&alias.owner)!=-1 ||
       pcc_gc_root_move(0,&alias.owner)!=-1 ||
       pcc_gc_root_move(&producer.owner,0)!=-1 ||
       pcc_gc_root_copy_local(&producer.owner,&alias.owner,2)!=-1 ||
       pcc_gc_root_copy_local(&alias.owner,&alias.owner,0)!=-1 ||
       pcc_gc_root_copy_local(0,&alias.owner,0)!=-1 ||
       pcc_gc_root_copy_local(&producer.owner,0,0)!=-1)return 16;
    if(pcc_gc_described_alloc_into_root(&other.owner,bytes_desc,sizeof(bytes_desc),1)||
       (uintptr_t)other.owner!=other_address||producer.owner||
       (uintptr_t)alias.owner!=address||count(&alias)!=2||count(&other)!=1)return 17;
    if(pcc_py_gc_managed_pointer_count!=keys+(capacity==20000?1:0)||pcc_thread_no_park_depth()!=depth)return 36;
    pcc_gc_store_root(&other.owner,0);
    if(other.owner||pcc_gc_granule_is_object_start((void *)other_address)!=-1)return 18;
    if(!in_proved_drop_state(&caller,capacity,2)||!in_proved_drop_state(&alias,capacity,2))return 39;
    pcc_gc_store_root(&caller.owner,0);
    if(caller.owner||alias.owner!=(PyObject *)address||!in_proved_drop_state(&alias,capacity,1)||
       pcc_thread_no_park_depth()!=depth||pcc_gc_foreign_lease_count_quiescent()!=leases)return 19;
    if(collect_cycle(&cycle))return 20;
    if((uintptr_t)alias.owner!=address||count(&alias)!=1||
       alias.offset!=(capacity?capacity-5:0)||alias.length!=(capacity?2:0)||alias.capacity!=(capacity?3:0))return 21;
    if(alias.length&&read_byte(&alias,0)!=71)return 22;
    if(!in_proved_mode())return 30;
    if(pcc_gc_root_move(&producer.owner,&alias.owner)||alias.owner||
       (uintptr_t)producer.owner!=address||count(&producer)!=1)return 23;
    producer.offset=alias.offset;producer.length=alias.length;producer.capacity=alias.capacity;
    if(producer.length&&read_byte(&producer,0)!=71)return 24;
    pcc_gc_store_root(&producer.owner,0);
    if(producer.owner||pcc_gc_foreign_lease_count_quiescent()!=leases)return 25;
    if(capacity==20000) {
        if(pcc_gc_managed_pointer_index_contains((void *)address))return 26;
    } else if(pcc_gc_granule_is_object_start((void *)address)!=-1)return 27;
    for(int i=0;i<5;i++)pcc_gc_scheduler_root_unregister_handle(handles[i]);
    if(pcc_gc_scheduler_root_count()!=registered)return 28;
    return 0;
}

int main(void) {
    py_gc_init();py_gc_disable();
    if(pcc_current_thread_id()<=0)return 1;
    /* Initialize the genuine runtime log configuration via its public query.
       Prior to that query the fast state may be the uninitialized -1. */
    if(pcc_diagnostics_runtime_log_enabled("gc")!=0)return 2;
    /* Debug mode is selected by variable presence, not its string value. */
    if(pcc_debug_runtime_enabled_py()!=0)return 3;
    int status=exercise(0);if(status)return status+50;
    status=exercise(73);if(status)return status+90;
    status=exercise(20000);if(status)return status+130;
    return 42;
}
'''


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=None if sys.platform == 'linux' and platform.machine().lower() in ('x86_64', 'amd64') else 'requires native Linux x86-64')
def test_described_byte_view_owners_native(tmp_path, pcc_runtime_archive):
    from tests.owned_runtime_c_fixture import link_c_harness_bounded
    source = tmp_path / 'described-byte-view.c'
    exe = tmp_path / 'described-byte-view'
    source.write_text(C_SOURCE)
    result = link_c_harness_bounded(source, exe, runtime_archive=pcc_runtime_archive)
    assert result.returncode == 0, (result.stdout, result.stderr)
    # No diagnostics logging: this is a real runtime configuration and the C
    # control asserts the resulting production branch words are exactly 1/0.
    env = dict(os.environ, PCC_LOG='', PCC_GC_REFCOUNT_PROVENANCE_PROBE='0')
    env.pop('PCC_DEBUG_RUNTIME', None)
    run = subprocess.run([str(exe)], capture_output=True, timeout=30, env=env)
    assert (run.returncode, run.stdout, run.stderr) == (42, b'', b''), (run.returncode, run.stdout, run.stderr)
    debug_run = subprocess.run([str(exe)], capture_output=True, timeout=30,
                               env=dict(env, PCC_DEBUG_RUNTIME='0'))
    assert (debug_run.returncode, debug_run.stdout, debug_run.stderr) == (3, b'', b''), (
        debug_run.returncode, debug_run.stdout, debug_run.stderr)


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=None if sys.platform == 'linux' and platform.machine().lower() in ('x86_64', 'amd64') else 'requires native Linux x86-64')
def test_described_byte_view_drop_wrong_owner_rejected_native(tmp_path, pcc_runtime_archive):
    from tests.owned_runtime_c_fixture import link_c_harness_bounded
    # Wrong-slot cleanup must not be counted as the proved caller drop. The
    # native witness returns before accessing the deliberately cleared alias.
    old = '    pcc_gc_store_root(&caller.owner,0);'
    assert C_SOURCE.count(old) == 1
    source = tmp_path / 'wrong-drop.c'
    exe = tmp_path / 'wrong-drop'
    source.write_text(C_SOURCE.replace(old, '    pcc_gc_store_root(&alias.owner,0);'))
    result = link_c_harness_bounded(source, exe, runtime_archive=pcc_runtime_archive)
    assert result.returncode == 0, (result.stdout, result.stderr)
    env = dict(os.environ, PCC_LOG='', PCC_GC_REFCOUNT_PROVENANCE_PROBE='0')
    env.pop('PCC_DEBUG_RUNTIME', None)
    run = subprocess.run([str(exe)], capture_output=True, timeout=30, env=env)
    assert (run.returncode, run.stdout, run.stderr) == (69, b'', b''), (run.returncode, run.stdout, run.stderr)
