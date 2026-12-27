"""Observe ordinary rooted tuple allocation across actual slab reservation."""
import pytest

from tests.python.gc_proof_witness import NATIVE_PROOF_UNAVAILABLE, run_witness

SOURCE = r'''
#include "py_runtime.h"
#include <stdint.h>
#include <stdio.h>
#include <string.h>
extern void *pcc_allocator_granule_table;
extern int64_t pcc_allocator_granule_count;
extern void pcc_allocator_lock_acquire(void);
extern void pcc_allocator_lock_release(void);
extern void *pcc_allocator_granule_exact_object_span(void *);

static int observe(int64_t *cap_out,int64_t *count_out) {
    pcc_allocator_lock_acquire();
    void *table=pcc_allocator_granule_table;
    int64_t cap=256, count=pcc_allocator_granule_count,occupied=0;
    if (table) memcpy(&cap,table,8);
    int ok=cap>=256 && cap<=16384 && !(cap&(cap-1));
    if (table && ok) {
        const char *keys=(const char *)table+64;
        for (int64_t i=0;i<cap;i++) {
            int64_t key=0;
            memcpy(&key,keys+i*8,8);
            if (key!=0) occupied++;
        }
    }
    ok=ok && occupied==count && count<=cap/2;
    *cap_out=cap; *count_out=count;
    pcc_allocator_lock_release();
    return ok;
}

#define ROOTS 97
int main(void) {
    py_gc_init();
    py_gc_disable();
    int32_t map=ROOTS;
    PyObject *roots[ROOTS]={0};
    pcc_gc_frame_enter(&map,roots);
    pcc_gc_store_root_take(&roots[0],py_int_from_i64(42));
    if (!roots[0]) return 10;
    int64_t cap=0,count=0;
    if (!observe(&cap,&count)) return 11;
    int64_t first_cap=cap,first_count=count,grows=0,changes=0;
    for (int i=1;i<ROOTS;i++) {
        pcc_gc_store_root_take(&roots[i],py_tuple_new(1024));
        if (!roots[i] || py_err_occurred()) return 12;
        for (int j=0;j<1024;j++) py_tuple_set_item(roots[i],j,roots[0]);
        if (py_err_occurred()) return 13;
        int64_t next_cap=0,next_count=0;
        if (!observe(&next_cap,&next_count)) return 14;
        if (next_cap!=cap) {
            if (next_cap!=2*cap || count+16<=cap/2) return 15;
            grows++;
        } else if (next_count<count || next_count>count+16) return 16;
        if (next_count!=count) changes++;
        cap=next_cap; count=next_count;
    }
    if (!grows || !changes) return 17;
    for (int i=1;i<ROOTS;i++) {
        if (!pcc_allocator_granule_exact_object_span(roots[i])) return 18;
        PyObject *value=py_tuple_get(roots[i],1023);
        if (!value || py_err_occurred()) return 19;
        int overflow=0;
        int64_t got=py_int_to_i64(value,&overflow);
        py_decref(value);
        if (overflow || got!=42) return 20;
    }
    for (int i=0;i<ROOTS;i++) pcc_gc_store_root(&roots[i],0);
    pcc_gc_frame_leave(roots);
    printf("allocator-reserve-batch-ok %lld %lld %lld %lld %lld %lld\n",
      (long long)first_cap,(long long)first_count,(long long)cap,(long long)count,
      (long long)grows,(long long)changes);
    return 42;
}
'''


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=NATIVE_PROOF_UNAVAILABLE)
def test_ordinary_tuple_batch_reservation(tmp_path,pcc_runtime_archive):
    result=run_witness(tmp_path,"allocator-reserve-batch",SOURCE,pcc_runtime_archive)
    marker,*nums=result.decode().strip().split()
    first,old_count,last,count,grows,changes=map(int,nums)
    assert marker=="allocator-reserve-batch-ok"
    assert last==first*2**grows and grows>0 and changes>0
    assert old_count<=first//2 and count<=last//2
    print(result.decode().strip())
