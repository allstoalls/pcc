"""Exclusive private generic GC index preserves distinct key/value associations."""
import pytest
from tests.python.gc_proof_witness import NATIVE_PROOF_UNAVAILABLE,run_witness

SOURCE=r'''
#include "py_runtime.h"
#include <stdint.h>
#include <stdio.h>
extern void pcc_py_gc_minor_graph_lock(void);
extern void pcc_py_gc_minor_graph_unlock(void);
extern int64_t pcc_gc_index_py_hash_ptr(void *);
extern int64_t pcc_gc_index_py_insert(void **,int64_t *,int64_t *,int64_t *,void *,void *,int64_t,int64_t,int64_t);
extern void *pcc_gc_index_py_find(void **,int64_t *,void *,int64_t);
extern void *pcc_gc_index_py_remove(void **,int64_t *,int64_t *,int64_t *,void *,int64_t);
extern void pcc_gc_index_py_clear(void **,int64_t *,int64_t *,int64_t *);
extern void *pcc_gc_index_published_cell(void **);
static uint64_t keys[512], values[512];

int main(void) {
    py_gc_init();
    py_gc_disable();
    void *table=0;
    int64_t cap=0,count=0,used=0;
    void *k[12],*v[12];
    int found=0;
    for (int i=0;i<512 && found<12;i++) {
        if ((pcc_gc_index_py_hash_ptr(&keys[i]) & 7)==7) {
            k[found]=&keys[i];
            v[found]=&values[i];
            ++found;
        }
    }
    if (found<12) return 10;
    int status=0;
    pcc_py_gc_minor_graph_lock();
    if (pcc_gc_index_published_cell(&table)) { status=11; goto done; }
    for (int i=0;i<4;i++) {
        if (pcc_gc_index_py_insert(&table,&cap,&count,&used,k[i],v[i],1,1,8)!=1) {
            status=12; goto done;
        }
    }
    if (cap!=8 || count!=4 || used!=4) {status=13;goto done;}
    void **slots=(void **)table;
    for (int i=0;i<4;i++) {
        int index=(7+i)&7;
        if (slots[index*2]!=k[i] || slots[index*2+1]!=v[i]) {status=14;goto done;}
    }
    if (pcc_gc_index_py_remove(&table,&cap,&count,&used,k[0],1)!=v[0]) {status=15;goto done;}
    if (count!=3 || used!=3 || pcc_gc_index_py_find(&table,&cap,k[0],1)) {status=16;goto done;}
    slots=(void **)table;
    for (int i=1;i<4;i++) {
        int index=(6+i)&7;
        if (slots[index*2]!=k[i] || slots[index*2+1]!=v[i] ||
            pcc_gc_index_py_find(&table,&cap,k[i],1)!=v[i]) {status=17;goto done;}
    }
    if (slots[4] || slots[5]) {status=18;goto done;}
    for (int i=4;i<12;i++) {
        if (pcc_gc_index_py_insert(&table,&cap,&count,&used,k[i],v[i],1,1,8)!=1) {
            status=19;goto done;
        }
    }
    if (cap<=8 || count!=11 || used!=11) {status=20;goto done;}
    for (int i=1;i<12;i++) {
        if (pcc_gc_index_py_find(&table,&cap,k[i],1)!=v[i]) {status=21;goto done;}
    }
    for (int i=11;i>=1;i--) {
        if (pcc_gc_index_py_remove(&table,&cap,&count,&used,k[i],1)!=v[i]) {status=22;goto done;}
        for (int j=1;j<i;j++)
            if (pcc_gc_index_py_find(&table,&cap,k[j],1)!=v[j]) {status=23;goto done;}
    }
    if (count || used) {status=24;goto done;}
done:
    pcc_gc_index_py_clear(&table,&cap,&count,&used);
    pcc_py_gc_minor_graph_unlock();
    if (status) return status;
    if (table || cap || count || used) return 25;
    printf("generic-weak-index-pairs-ok\n");
    return 42;
}
'''

@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=NATIVE_PROOF_UNAVAILABLE)
def test_generic_weak_index_pairs(tmp_path,threaded_pcc_runtime_archive):
    assert run_witness(tmp_path,"generic-weak-index-pairs",SOURCE,threaded_pcc_runtime_archive)==b"generic-weak-index-pairs-ok\n"
