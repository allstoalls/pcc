/* Actual scalar Go caller and source-bound MakeNoZero object on the managed runtime. */
#include "pcc_shared_managed.h"
#include <stdint.h>

extern int64_t pcc_gc_scheduler_root_count(void);
extern int64_t OBSERVE(int64_t, int64_t, uint8_t);
extern int32_t MAKE(int64_t, pcc_rt_managed_handle **, uint64_t *);

int main(int argc, char **argv) {
    if (argc > 1) {
        if (argv[1][0] == 'n') return (int)OBSERVE(-1, -2, 0);
        if (argv[1][0] == 'x') return (int)OBSERVE(281474976710657LL, -2, 0);
        if (argv[1][0] == 'l') return (int)OBSERVE(1, -1, 7);
        if (argv[1][0] == 'h') return (int)OBSERVE(1, 1, 7);
        if (argv[1][0] == 'z') return (int)OBSERVE(0, 0, 7);
        return 99;
    }
    int64_t roots = pcc_gc_scheduler_root_count();
    int64_t sizes[] = {0, 1, 7, 8, 9, 63, 257, 4096};
    for (int repeat = 0; repeat < 2; ++repeat) {
        for (int k = 0; k < 8; ++k) {
            int64_t n = sizes[k];
            if (OBSERVE(n, -2, 0) != n || pcc_gc_scheduler_root_count() != roots) return 2;
            if (n) {
                int64_t indexes[] = {0, n/2, n-1};
                for (int j = 0; j < 3; ++j) {
                    int64_t i = indexes[j];
                    uint8_t value = (uint8_t)(i*17+n);
                    if (OBSERVE(n, i, value) != value ||
                        pcc_gc_scheduler_root_count() != roots) return 3;
                }
            }
            /* Independently inspect the true owning ABI, not a fake Go header.
               The real allocator zeroes the backing even when length is zero. */
            pcc_rt_managed_handle *owner = 0;
            uint64_t length = 91;
            if (MAKE(n, &owner, &length) || !owner || length != (uint64_t)n) return 4;
            if (pcc_rt_managed_payload_size(owner) != (uint64_t)n ||
                pcc_rt_managed_element_count(owner) != (uint64_t)n ||
                pcc_gc_scheduler_root_count() != roots+1) return 5;
            uint8_t *data = (uint8_t*)pcc_rt_managed_data(owner);
            for (int64_t i=0; i<n; ++i) {
                if (data[i] != 0) return 6;
                data[i] = (uint8_t)(i*17+n);
            }
            if (pcc_rt_managed_collect() < 0) return 7;
            data = (uint8_t*)pcc_rt_managed_data(owner);
            for (int64_t i=0; i<n; ++i)
                if (data[i] != (uint8_t)(i*17+n)) return 8;
            pcc_rt_managed_handle *unchanged = owner;
            uint64_t sentinel = 91;
            if (MAKE(-1, &unchanged, &sentinel) != PCC_RT_MANAGED_OVERFLOW ||
                unchanged != owner || sentinel != 91) return 9;
            if (MAKE(281474976710657LL, &unchanged, &sentinel) != PCC_RT_MANAGED_OVERFLOW ||
                unchanged != owner || sentinel != 91) return 15;
            if (MAKE(INT64_MAX, &unchanged, &sentinel) != PCC_RT_MANAGED_OVERFLOW ||
                unchanged != owner || sentinel != 91) return 10;
            if (MAKE(1, 0, &sentinel) != PCC_RT_MANAGED_BAD_LAYOUT || sentinel != 91) return 11;
            if (MAKE(1, &unchanged, 0) != PCC_RT_MANAGED_BAD_LAYOUT || unchanged != owner) return 12;
            if (MAKE(1, &unchanged, (uint64_t*)&unchanged) != PCC_RT_MANAGED_BAD_LAYOUT ||
                unchanged != owner || pcc_gc_scheduler_root_count() != roots+1) return 13;
            pcc_rt_managed_drop(owner);
            if (pcc_rt_managed_collect() < 0 || pcc_gc_scheduler_root_count() != roots) return 14;
        }
    }
    return 0;
}
