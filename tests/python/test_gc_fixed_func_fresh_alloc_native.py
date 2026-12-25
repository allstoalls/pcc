"""Actual ordinary fresh FUNC allocation, before the constructor fills it.

No invalid-layout objects, concurrency, stale-pointer or deallocation
diagnostics.  A registered root takes the returned owned reference; the
test visits only the valid fresh allocation and releases it normally.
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
extern int64_t pcc_gc_granule_is_object_start(void *);
extern int64_t malloc_usable_size(void *);
extern int64_t pcc_gc_visit_object_slots(PyObject *,void (*)(void *,int64_t,void *),void *);

static PyObject *owner;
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
       pcc_diagnostics_runtime_log_enabled("gc")!=0 ||
       pcc_debug_runtime_enabled_py()!=0 ||
       pcc_diagnostics_runtime_log_fast_state!=0 ||
       pcc_debug_runtime_enabled_cache!=0 ||
       pcc_py_gc_index_retired_tables!=0)return 11;
    void *handle=pcc_gc_scheduler_root_register_handle(&owner);
    if(!handle || owner)return 12;
    PyObject *fresh=pcc_gc_alloc(96,PY_TYPE_FUNC,0);
    if(!fresh)return 13;
    // The actual counted ABI transfers, rather than duplicates, the caller's
    // one owned reference into the empty registered root.
    pcc_gc_store_root_take(&owner,fresh);
    if(owner!=fresh || pcc_gc_granule_is_object_start(owner)!=1)return 14;
    if(malloc_usable_size(owner)!=128 || py_gc_is_tracked(owner))return 15;
    pcc_thread_no_park_enter();
    PyObjectHeader *header=(PyObjectHeader*)owner;
    if(header->refcount!=1 || header->type_tag!=PY_TYPE_FUNC || header->flags!=0)return 16;
    for(int i=16;i<96;i++)if(((unsigned char*)owner)[i]!=0)return 17;
    Visit v={owner,0,1};
    if(pcc_gc_visit_object_slots(owner,inspect,&v)!=1 || v.count!=5 || !v.good)return 18;
    pcc_thread_no_park_exit();
    // Ordinary release of the zero-initialized payload; do not read the
    // owner after release or make a claim about terminal disposal proof.
    pcc_gc_publish_initialized(owner);
    pcc_gc_store_root(&owner,0);
    if(owner)return 19;
    pcc_gc_scheduler_root_unregister_handle(handle);
    return 42;
}
'''


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=None if sys.platform == 'linux' and platform.machine().lower() in ('x86_64','amd64') else 'requires native Linux x86-64')
def test_actual_func_fresh_allocation_and_visitor(tmp_path, pcc_runtime_archive):
    from tests.owned_runtime_c_fixture import link_c_harness_bounded
    source = tmp_path / 'fresh-func.c'
    binary = tmp_path / 'fresh-func'
    source.write_text(C_SOURCE)
    built = link_c_harness_bounded(source,binary,runtime_archive=pcc_runtime_archive)
    assert built.returncode == 0, (built.stdout,built.stderr)
    env = dict(os.environ,PCC_GC_BACKEND='0',PCC_LOG='',PCC_GC_REFCOUNT_PROVENANCE_PROBE='0')
    env.pop('PCC_DEBUG_RUNTIME',None)
    result = subprocess.run([str(binary)],env=env,capture_output=True,timeout=30)
    assert (result.returncode,result.stdout,result.stderr) == (42,b'',b''), (
        result.returncode,result.stdout,result.stderr)
