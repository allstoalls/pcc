#include "pcc_shared_managed.h"
extern int32_t bounded_byte_source(uint32_t, uint32_t, pcc_rt_managed_handle **, uint64_t *);
extern int64_t pcc_gc_scheduler_root_count(void);
extern int64_t write(int, const void *, uint64_t);

int main(void) {
    uint64_t guard[4] = {11, 22, 33, 44};
    pcc_rt_managed_handle *a = 0, *b = 0;
    uint64_t na = 99, nb = 99, i;
    int64_t roots = pcc_gc_scheduler_root_count();
    unsigned char expected[8] = {65, 0, 255, 195, 169, 90, 88, 77};
    /* Equality and partial overlap are rejected before either output is touched. */
    if (bounded_byte_source(0, 0, (pcc_rt_managed_handle **)&guard[1], &guard[1]) != PCC_RT_MANAGED_BAD_LAYOUT) return 1;
    if (bounded_byte_source(0, 0, (pcc_rt_managed_handle **)&guard[1], (uint64_t *)((char *)&guard[1]+4)) != PCC_RT_MANAGED_BAD_LAYOUT) return 2;
    if (bounded_byte_source(0, 0, (pcc_rt_managed_handle **)((char *)&guard[1]+4), &guard[1]) != PCC_RT_MANAGED_BAD_LAYOUT) return 3;
    if (bounded_byte_source(0, 0, 0, &na) != PCC_RT_MANAGED_BAD_LAYOUT || bounded_byte_source(0, 0, &a, 0) != PCC_RT_MANAGED_BAD_LAYOUT) return 4;
    if (guard[0]!=11||guard[1]!=22||guard[2]!=33||guard[3]!=44||na!=99||a||pcc_gc_scheduler_root_count()!=roots) return 5;
    if (bounded_byte_source(0xc3ff0041U,0x4d585aa9U,&a,&na) ||
        bounded_byte_source(0xc3ff0041U,0x4d585aa9U,&b,&nb)) return 6;
    if (!a||!b||na!=8||nb!=8||pcc_rt_managed_identity_equal(a,b)||pcc_gc_scheduler_root_count()!=roots+2) return 7;
    for (i=0;i<8;i++) {
        if (pcc_rt_managed_collect()<0) return 8;
        if (pcc_rt_managed_payload_size(a)!=8||pcc_rt_managed_element_count(b)!=8) return 9;
        const unsigned char *pa=pcc_rt_managed_data(a),*pb=pcc_rt_managed_data(b);
        uint64_t j;
        for (j=0;j<8;j++) if (pa[j]!=expected[j]||pb[j]!=expected[j]) return 10;
    }
    if(write(1,pcc_rt_managed_data(a),8)!=8) return 11;
    pcc_rt_managed_drop(a);pcc_rt_managed_drop(b);
    if (pcc_gc_scheduler_root_count()!=roots) return 12;
    return 0;
}
