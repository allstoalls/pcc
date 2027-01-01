"""Cached withdrawal of a nonempty borrowed registration keeps other aliases."""
import os
import platform
import subprocess
import sys

import pytest

C_SOURCE = r'''
#include "py_runtime.h"
#include "pcc_described_layout.h"
#include <stdint.h>
extern int64_t pcc_thread_start(void **,void *(*)(void *),void *);
extern int64_t pcc_thread_join(void *,void **);
extern int64_t pcc_thread_exit_unregisters(void);
extern int64_t pcc_gc_slot_is_runtime_root(PyObject **);
extern void pcc_gc_scheduler_root_tls_cache_drain(void);
extern int64_t pcc_gc_granule_is_object_start(void *);
extern void pcc_gc_store_field_ptr(PyObject *,PyObject **,PyObject *);
static const int64_t cyclic[]={1,48,0,1,0,40};
static int64_t rc(PyObject *p){
    pcc_thread_no_park_enter();
    int64_t value=((PyObjectHeader*)p)->refcount;
    pcc_thread_no_park_exit();
    return value;
}
static void *worker(void *unused){
    if(pcc_thread_exit_unregisters()!=1)return (void*)1;
    pcc_gc_scheduler_root_tls_cache_drain();
    int64_t baseline=pcc_gc_scheduler_root_count();
    void *previous_owner=0,*previous_borrow=0;
    for(int scenario=0;scenario<2;scenario++){
        PyObject *owned=0,*borrowed=0;
        void *owner_handle=pcc_gc_scheduler_root_register_handle(&owned);
        if(!owner_handle||!pcc_gc_described_alloc_into_root(&owned,cyclic,sizeof(cyclic),0))return (void*)2;
        int64_t lease=pcc_gc_foreign_lease_acquire(&owned);
        if(lease<0)return (void*)3;
        pcc_gc_store_field_ptr(owned,(PyObject**)((char*)owned+40),owned);
        if(pcc_gc_foreign_lease_release(&owned,lease)||rc(owned)!=2)return (void*)4;
        uintptr_t address=(uintptr_t)owned;
        // Register a borrowed private slot, not an additional counted owner.
        // It is initially protected by the existing owner and self edge.
        borrowed=owned;
        void *borrow_handle=pcc_gc_scheduler_root_register_handle(&borrowed);
        if(!borrow_handle||borrow_handle==owner_handle||rc(owned)!=2||
           pcc_gc_scheduler_root_count()!=baseline+2)return (void*)5;
        // The second borrowed registration is the actual cached-node path.
        if(scenario==1&&(owner_handle!=previous_owner||borrow_handle!=previous_borrow))return (void*)10;
        previous_owner=owner_handle;previous_borrow=borrow_handle;
        if(scenario==0){
            // Cached unregistration must not erase the pointed-to object or
            // the distinct registration for the same object.
            pcc_gc_scheduler_root_unregister_handle(borrow_handle);
            if(!borrowed||pcc_gc_slot_is_runtime_root(&borrowed)||
               !pcc_gc_slot_is_runtime_root(&owned)||rc(owned)!=2||
               pcc_gc_scheduler_root_count()!=baseline+1||py_gc_collect()!=0)return (void*)6;
            borrowed=0;
            pcc_gc_store_root(&owned,0);
        }else{
            // The last counted external owner goes away; the registered
            // borrowed alias still names the self-cycle during collection.
            pcc_gc_store_root(&owned,0);
            if(owned||rc(borrowed)!=1||!pcc_gc_slot_is_runtime_root(&borrowed)||
               py_gc_collect()!=0||rc(borrowed)!=1)return (void*)7;
            pcc_gc_scheduler_root_unregister_handle(borrow_handle);
            if(pcc_gc_slot_is_runtime_root(&borrowed)||
               pcc_gc_scheduler_root_count()!=baseline+1||rc(borrowed)!=1)return (void*)8;
            borrowed=0;
        }
        pcc_gc_scheduler_root_unregister_handle(owner_handle);
        if(pcc_gc_scheduler_root_count()!=baseline||py_gc_collect()!=1||
           pcc_gc_granule_is_object_start((void*)address)!=-1)return (void*)9;
    }
    return 0;
}
int main(void){
    py_gc_init();py_gc_disable();
    int64_t baseline=pcc_gc_scheduler_root_count();
    void *thread=0,*result=0;
    if(pcc_thread_start(&thread,worker,0)||!thread)return 100;
    if(pcc_thread_join(thread,&result))return 101;
    if(result)return 40+(int)(intptr_t)result;
    if(pcc_gc_scheduler_root_count()!=baseline)return 102;
    return 42;
}
'''


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=None if sys.platform == "linux" and platform.machine().lower() in ("x86_64", "amd64") else "requires native Linux x86-64")
@pytest.mark.parametrize("probe", ["0", "2"])
def test_cached_borrow_withdrawal_and_remaining_alias(tmp_path, pcc_runtime_archive, probe):
    from tests.owned_runtime_c_fixture import link_c_harness_bounded
    source = tmp_path / "cached-borrow-withdrawal.c"
    exe = tmp_path / "cached-borrow-withdrawal"
    source.write_text(C_SOURCE)
    built = link_c_harness_bounded(source, exe, runtime_archive=pcc_runtime_archive)
    assert built.returncode == 0, (built.stdout, built.stderr)
    env = dict(os.environ, PCC_LOG="", PCC_GC_REFCOUNT_PROVENANCE_PROBE=probe)
    env.pop("PCC_DEBUG_RUNTIME", None)
    for _ in range(10):
        run = subprocess.run([str(exe)], capture_output=True, timeout=30, env=env)
        assert (run.returncode, run.stdout, run.stderr) == (42, b"", b""), (run.returncode, run.stdout, run.stderr)
