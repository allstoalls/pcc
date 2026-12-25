"""Actual owned cached handle publication/inverse on an admitted runtime.

The theorem in scheduler_roster concerns completed private mutations under
stable thread and memory premises. This executes the real thread entry and
exit, not a fabricated TLS slot or substitute runtime. It checks an interior
node, so both linked-list prefix and suffix survive the cached operations.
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
extern int64_t pcc_thread_start(void **,void *(*)(void *),void *);
extern int64_t pcc_thread_join(void *,void **);
extern int64_t pcc_thread_exit_unregisters(void);
extern int64_t pcc_gc_slot_is_runtime_root(PyObject **);
extern void pcc_gc_scheduler_root_list_acquire(void);
extern void pcc_gc_scheduler_root_list_release(void);
extern void pcc_gc_scheduler_root_tls_cache_drain(void);
extern void pcc_gc_cycle_requested_store_release(int64_t);
extern int32_t pcc_gc_cycle_requested;
extern void *pcc_gc_scheduler_root_head;
extern int64_t pcc_gc_granule_is_object_start(void *);
extern void pcc_gc_store_field_ptr(PyObject *,PyObject **,PyObject *);
static const int64_t scalar[]={1,32,1,0,0};
static const int64_t cyclic[]={1,48,0,1,0,40};
static PyObject *left_slot,*slot_a,*slot_b,*right_slot;
static void *retired[3];

typedef struct Snapshot {void *slot,*next,*previous,*cache;} Snapshot;

/* Read only a node proven linked under the real list word, never a freed
   handle. No parks while reading raw node words. */
static int snapshot(void *wanted,Snapshot *out) {
    int found=0;
    pcc_thread_no_park_enter();
    pcc_gc_scheduler_root_list_acquire();
    void *node=pcc_gc_scheduler_root_head;
    for(int i=0;node && i<100000;i++){
        if(node==wanted){
            void **words=(void**)node;
            out->slot=words[0];out->next=words[1];out->previous=words[2];out->cache=words[3];
            found=1;break;
        }
        node=((void**)node)[1];
    }
    pcc_gc_scheduler_root_list_release();
    pcc_thread_no_park_exit();
    return found;
}
static int64_t rc(PyObject *p){
    pcc_thread_no_park_enter();
    int64_t value=((PyObjectHeader*)p)->refcount;
    pcc_thread_no_park_exit();
    return value;
}
static void *worker(void *unused){
    if(pcc_current_thread_id()<=0||pcc_thread_exit_unregisters()!=1)return (void*)1;
    /* Begin with the actual thread-local vacant pool drained, so three
       normal registrations establish a deterministic interior-list witness. */
    pcc_gc_scheduler_root_tls_cache_drain();
    int64_t baseline=pcc_gc_scheduler_root_count();
    if(pcc_gc_slot_is_runtime_root(&slot_a)||pcc_gc_slot_is_runtime_root(&slot_b))return (void*)2;
    if(pcc_gc_scheduler_root_register_handle(0))return (void*)3;
    void *right=pcc_gc_scheduler_root_register_handle(&right_slot);
    void *handle=pcc_gc_scheduler_root_register_handle(&slot_a);
    void *left=pcc_gc_scheduler_root_register_handle(&left_slot);
    if(!right||!handle||!left||right==handle||left==handle||right==left)return (void*)4;
    Snapshot before,empty,active;
    if(!snapshot(handle,&before)||before.slot!=&slot_a||before.next!=right||before.previous!=left||before.cache)return (void*)5;
    if(pcc_gc_scheduler_root_count()!=baseline+3||!pcc_gc_slot_is_runtime_root(&slot_a))return (void*)6;
    // A real cyclic described object survives while its registered root owns it,
    // then becomes collectable after the reference is explicitly cleared.
    py_gc_disable();
    if(!pcc_gc_described_alloc_into_root(&slot_a,cyclic,sizeof(cyclic),0))return (void*)7;
    int64_t lease=pcc_gc_foreign_lease_acquire(&slot_a);
    if(lease<0)return (void*)8;
    pcc_gc_store_field_ptr(slot_a,(PyObject**)((char*)slot_a+40),slot_a);
    if(pcc_gc_foreign_lease_release(&slot_a,lease)||rc(slot_a)!=2||py_gc_collect()!=0)return (void*)9;
    uintptr_t old=(uintptr_t)slot_a;
    pcc_gc_store_root(&slot_a,0);
    if(slot_a||py_gc_collect()!=1||pcc_gc_granule_is_object_start((void*)old)!=-1)return (void*)10;
    pcc_gc_cycle_requested_store_release(0);
    pcc_gc_scheduler_root_unregister_handle(handle);
    if(pcc_gc_cycle_requested!=1||!snapshot(handle,&empty)||empty.slot||empty.next!=before.next||empty.previous!=before.previous||
       pcc_gc_scheduler_root_count()!=baseline+2||pcc_gc_slot_is_runtime_root(&slot_a))return (void*)11;
    // A genuine cache reuse publishes the *other* private slot in the same
    // still-linked node; cached empty node was not a root.
    pcc_gc_cycle_requested_store_release(0);
    void *reused=pcc_gc_scheduler_root_register_handle(&slot_b);
    if(reused!=handle||pcc_gc_cycle_requested!=1||!snapshot(handle,&active)||active.slot!=&slot_b||active.next!=right||active.previous!=left||active.cache||
       pcc_gc_slot_is_runtime_root(&slot_a)||!pcc_gc_slot_is_runtime_root(&slot_b)||pcc_gc_scheduler_root_count()!=baseline+3){
        pcc_gc_scheduler_root_unregister_handle(reused);
        pcc_gc_scheduler_root_unregister_handle(left);
        pcc_gc_scheduler_root_unregister_handle(right);
        return (void*)12;
    }
    if(!pcc_gc_described_alloc_into_root(&slot_b,scalar,sizeof(scalar),73)||rc(slot_b)!=1)return (void*)13;
    pcc_gc_store_root(&slot_b,0);if(slot_b)return (void*)14;
    pcc_gc_scheduler_root_unregister_handle(reused);
    pcc_gc_scheduler_root_unregister_handle(left);
    pcc_gc_scheduler_root_unregister_handle(right);
    if(pcc_gc_scheduler_root_count()!=baseline||pcc_gc_slot_is_runtime_root(&slot_b)||pcc_gc_slot_is_runtime_root(&left_slot)||pcc_gc_slot_is_runtime_root(&right_slot))return (void*)15;
    if(!snapshot(handle,&empty)||empty.slot||!snapshot(left,&empty)||empty.slot||!snapshot(right,&empty)||empty.slot)return (void*)16;
    retired[0]=handle;retired[1]=left;retired[2]=right;
    return 0;
}
int main(void){
    py_gc_init();py_gc_disable();
    if(pcc_current_thread_id()<=0||pcc_thread_exit_unregisters()!=0)return 100;
    int64_t baseline=pcc_gc_scheduler_root_count();
    void *thread=0,*result=0;
    if(pcc_thread_start(&thread,worker,0)||!thread)return 101;
    if(pcc_thread_join(thread,&result))return 102;
    if(result)return 40+(int)(intptr_t)result;
    if(pcc_gc_scheduler_root_count()!=baseline||slot_a||slot_b||left_slot||right_slot)return 103;
    Snapshot after;
    // Actual thread-exit drain must unlink all three cached nodes; no address
    // of a dead thread's slot is left in the active list.
    for(int i=0;i<3;i++)if(!retired[i]||snapshot(retired[i],&after))return 104;
    if(pcc_gc_slot_is_runtime_root(&slot_a)||pcc_gc_slot_is_runtime_root(&slot_b)||pcc_gc_slot_is_runtime_root(&left_slot)||pcc_gc_slot_is_runtime_root(&right_slot))return 105;
    return 42;
}
'''


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=None if sys.platform == 'linux' and platform.machine().lower() in ('x86_64','amd64') else 'requires native Linux x86-64')
@pytest.mark.parametrize('wrong_slot', [False, True])
def test_cached_scheduler_roster_actual_thread(tmp_path, pcc_runtime_archive, wrong_slot):
    from tests.owned_runtime_c_fixture import link_c_harness_bounded
    source = tmp_path / 'cached-roster.c'
    exe = tmp_path / 'cached-roster'
    text = C_SOURCE
    expected = 42
    if wrong_slot:
        expected = 52
        original = 'void *reused=pcc_gc_scheduler_root_register_handle(&slot_b);'
        assert text.count(original) == 1
        text = text.replace(original, 'void *reused=pcc_gc_scheduler_root_register_handle(&slot_a);')
    source.write_text(text)
    built = link_c_harness_bounded(source, exe, runtime_archive=pcc_runtime_archive)
    assert built.returncode == 0, (built.stdout, built.stderr)
    env = dict(os.environ, PCC_LOG='', PCC_GC_REFCOUNT_PROVENANCE_PROBE='0')
    env.pop('PCC_DEBUG_RUNTIME', None)
    run = subprocess.run([str(exe)], capture_output=True, timeout=30, env=env)
    assert (run.returncode, run.stdout, run.stderr) == (expected, b'', b''), (run.returncode, run.stdout, run.stderr)
