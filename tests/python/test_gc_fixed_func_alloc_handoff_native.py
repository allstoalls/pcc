"""Actual ordinary fresh FUNC allocation into a pre-existing root roster.

Two independently rooted lists remain valid throughout the ordinary fresh
allocation and empty-root ownership transfer. The FUNC is untracked and
not yet a callable: observe initialized words and visitor slots, not
collector marking or completed constructor semantics. Normal release only.
"""
import os
import platform
import subprocess
import sys

import pytest


C_SOURCE = r'''
#include "py_runtime.h"
#include <stdint.h>
extern void pcc_gc_fix_backend(void);
extern int64_t pcc_gc_backend(void);
extern int64_t pcc_debug_runtime_enabled_py(void);
extern int64_t pcc_diagnostics_runtime_log_enabled(const char *);
extern int32_t pcc_gc_backend_frozen;
extern int32_t pcc_debug_runtime_enabled_cache;
extern int32_t pcc_diagnostics_runtime_log_fast_state;
extern void *pcc_py_gc_index_retired_tables;
extern int32_t pcc_gc_config_initialized;
extern int32_t pcc_gc_backend_selected;
extern int64_t pcc_gc_slot_is_runtime_root(PyObject **);
extern int64_t pcc_gc_granule_is_object_start(void *);
extern int64_t malloc_usable_size(void *);
extern int64_t pcc_gc_visit_object_slots(PyObject *,void (*)(void *,int64_t,void *),void *);

static PyObject *left,*owner,*right;
typedef struct Visit {
    PyObject *base;
    int64_t count;
    int64_t good;
} Visit;

static void inspect(void *field,int64_t role,void *context) {
    Visit *v=(Visit*)context;
    static const int64_t offsets[5]={24,32,64,80,88};
    if(v->count>=5 || role!=1 ||
       (char*)field!=(char*)v->base+offsets[v->count]) {
        v->good=0;
        return;
    }
    if(*(PyObject**)field!=0)v->good=0;
    v->count++;
}

int main(void) {
    py_gc_init();
    py_gc_disable();
    if(pcc_current_thread_id()<=0)return 10;
    pcc_gc_fix_backend();
    if(pcc_gc_backend()!=0 || !pcc_gc_backend_frozen ||
       pcc_gc_config_initialized!=1 || pcc_gc_backend_selected!=0 ||
       pcc_diagnostics_runtime_log_enabled("gc")!=0 ||
       pcc_debug_runtime_enabled_py()!=0 ||
       pcc_diagnostics_runtime_log_fast_state!=0 ||
       pcc_debug_runtime_enabled_cache!=0 ||
       pcc_py_gc_index_retired_tables!=0)return 11;
    int64_t baseline=pcc_gc_scheduler_root_count();
    void *r=pcc_gc_scheduler_root_register_handle(&right);
    void *handle=pcc_gc_scheduler_root_register_handle(&owner);
    void *l=pcc_gc_scheduler_root_register_handle(&left);
    if(!r || !handle || !l || left || owner || right)return 12;
    PyObject *a=py_list_new(0),*b=py_list_new(0);
    if(!a || !b)return 13;
    pcc_gc_store_root_take(&left,a);
    pcc_gc_store_root_take(&right,b);
    if(pcc_gc_scheduler_root_count()!=baseline+3 ||
       !pcc_gc_slot_is_runtime_root(&left) || !pcc_gc_slot_is_runtime_root(&owner) ||
       !pcc_gc_slot_is_runtime_root(&right) || owner || left!=a || right!=b)return 20;
    PyObject *fresh=pcc_gc_alloc(96,PY_TYPE_FUNC,0);
    if(!fresh || owner || left!=a || right!=b ||
       pcc_gc_scheduler_root_count()!=baseline+3)return 21;
    // The actual counted ABI transfers, rather than duplicates, the caller's
    // one owned reference into the empty registered root.
    pcc_gc_store_root_take(&owner,fresh);
    if(owner!=fresh || pcc_gc_granule_is_object_start(owner)!=1)return 14;
    fresh=0;
    if(left!=a || right!=b || py_list_len(left) || py_list_len(right) ||
       pcc_gc_scheduler_root_count()!=baseline+3 ||
       !pcc_gc_slot_is_runtime_root(&left) || !pcc_gc_slot_is_runtime_root(&owner) ||
       !pcc_gc_slot_is_runtime_root(&right))return 22;
    if(malloc_usable_size(owner)!=128 || py_gc_is_tracked(owner))return 15;
    pcc_thread_no_park_enter();
    PyObjectHeader *header=(PyObjectHeader*)owner;
    if(header->refcount!=1 || header->type_tag!=PY_TYPE_FUNC || header->flags!=0)return 16;
    if(((PyObjectHeader*)left)->refcount!=1 || ((PyObjectHeader*)right)->refcount!=1)return 23;
    for(int i=16;i<96;i++)if(((unsigned char*)owner)[i]!=0)return 17;
    Visit v={owner,0,1};
    if(pcc_gc_visit_object_slots(owner,inspect,&v)!=1 || v.count!=5 || !v.good)return 18;
    pcc_thread_no_park_exit();
    // Ordinary release of the zero-initialized payload; do not read the
    // owner after release or make a claim about terminal disposal proof.
    pcc_gc_publish_initialized(owner);
    pcc_gc_store_root(&owner,0);
    if(owner)return 19;
    a=0;
    b=0;
    pcc_gc_store_root(&left,0);
    pcc_gc_store_root(&right,0);
    if(left || right)return 24;
    pcc_gc_scheduler_root_unregister_handle(handle);
    pcc_gc_scheduler_root_unregister_handle(l);
    pcc_gc_scheduler_root_unregister_handle(r);
    if(pcc_gc_scheduler_root_count()!=baseline)return 25;
    return 42;
}
'''


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=None if sys.platform == 'linux' and platform.machine().lower() in ('x86_64','amd64') else 'requires native Linux x86-64')
def test_actual_func_allocation_preserves_root_roster_and_transfers_owner(tmp_path, pcc_runtime_archive):
    from tests.owned_runtime_c_fixture import link_c_harness_bounded
    source = tmp_path / 'fresh-func-handoff.c'
    binary = tmp_path / 'fresh-func-handoff'
    source.write_text(C_SOURCE)
    built = link_c_harness_bounded(source,binary,runtime_archive=pcc_runtime_archive)
    assert built.returncode == 0, (built.stdout,built.stderr)
    env = dict(os.environ,PCC_GC_BACKEND='0',PCC_LOG='',PCC_GC_REFCOUNT_PROVENANCE_PROBE='0')
    env.pop('PCC_DEBUG_RUNTIME',None)
    result = subprocess.run([str(binary)],env=env,capture_output=True,timeout=30)
    assert (result.returncode,result.stdout,result.stderr) == (42,b'',b''), (
        result.returncode,result.stdout,result.stderr)
