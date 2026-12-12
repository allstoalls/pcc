/* Native foreign owner observer: actual shared GC, actual pinned CPUID,
 * independently checked scalar/control results and no borrowed slice ABI. */
#include "pcc_shared_managed.h"

extern int64_t pcc_gc_scheduler_root_count(void);
extern int GROUP(uint32_t, uint32_t, pcc_rt_managed_handle **, uint64_t *);
extern int CACHE(pcc_rt_managed_handle **, uint64_t *);
typedef struct { uint32_t eax, ebx, ecx, edx; } CpuWords;
extern CpuWords CPUID(uint32_t, uint32_t);

static uint32_t bits(uint32_t value, int low, int high) {
    return (value >> low) & ((1U << (high-low+1)) - 1U);
}

/* An independent C reference of the pinned original Go data cache
 * calculations. It consumes the same real CPU, not fabricated CPUID bits.
 * The Python launcher constrains the child to one available CPU. */
static int cache_reference(uint64_t *output, uint64_t *size) {
    CpuWords base = CPUID(0, 0);
    uint64_t count = 0;
    uint32_t index;
    if (base.eax < 1) { *size=0; return 0; }
    if (base.ebx == 0x756E6547 && base.ecx == 0x6C65746E && base.edx == 0x49656E69) {
        if (base.eax < 4) { *size=0; return 0; }
        for (index=0; index<0xffff; index++) {
            CpuWords row = CPUID(4,index);
            uint32_t type = row.eax & 0xf;
            uint32_t level, line, partitions, ways;
            uint64_t sets;
            if (!type) break;
            if (type != 1 && type != 3) continue;
            level = (row.eax >> 5) & 7;
            if (count >= 7 || level != count+1) return 1;
            line = bits(row.ebx,0,11)+1;
            partitions = bits(row.ebx,12,21)+1;
            ways = bits(row.ebx,22,31)+1;
            sets = (uint64_t)row.ecx+1;
            output[count++] = (uint64_t)(ways*partitions*line)*sets;
        }
    } else if (base.ebx == 0x68747541 && base.ecx == 0x444D4163 && base.edx == 0x69746E65) {
        CpuWords max = CPUID(0x80000000U,0);
        if (max.eax >= 0x80000006U) {
            CpuWords l1 = CPUID(0x80000005U,0), other = CPUID(0x80000006U,0);
            output[count++] = (uint64_t)(bits(l1.ecx,24,31)<<10);
            if (bits(other.ecx,12,15)) {
                output[count++] = (uint64_t)(bits(other.ecx,16,31)<<10);
                if (bits(other.edx,12,15))
                    output[count++] = (uint64_t)(bits(other.edx,18,31)*(512U<<10));
            }
        }
    }
    *size = count;
    return 0;
}

int main(void) {
    pcc_rt_managed_handle *owner = 0;
    uint64_t length = 0, roots = pcc_gc_scheduler_root_count();
    uint64_t expected[7], expected_count = 0, index;
    uint32_t mode;
    int i;
    /* Output errors must not publish either field, even partially overlap. */
    owner=(pcc_rt_managed_handle *)(uint64_t)123; length=456;
    if (GROUP(5,1,0,&length)!=PCC_RT_MANAGED_BAD_LAYOUT || length!=456) return 1;
    if (GROUP(5,1,&owner,0)!=PCC_RT_MANAGED_BAD_LAYOUT || (uint64_t)owner!=123) return 2;
    if (GROUP(5,1,&owner,(uint64_t *)((unsigned char *)&owner+4))!=PCC_RT_MANAGED_BAD_LAYOUT
        || (uint64_t)owner!=123) return 3;
    if (GROUP(5,1,(pcc_rt_managed_handle **)&length,&length)!=PCC_RT_MANAGED_BAD_LAYOUT
        || length!=456) return 4;
    for (i=0; i<4; i++) {
        /* Nil early, nil after successful append/drop, then real forward. */
        for (mode=0;mode<4;mode++) {
            if (GROUP(64,mode,&owner,&length)) return 5;
            if (mode==0 || mode==2) {
                if (owner || length || pcc_gc_scheduler_root_count()!=roots) return 6;
                continue;
            }
            if (!owner || length!=(mode==1?64:1) || pcc_gc_scheduler_root_count()!=roots+1) return 7;
            if (pcc_rt_managed_collect()<0 || pcc_rt_managed_element_count(owner)<length) return 8;
            for (index=0;index<length;index++)
                if (((uint64_t *)pcc_rt_managed_data(owner))[index]!=(mode==1?index:64)) return 9;
            pcc_rt_managed_drop(owner); owner=0;
            if (pcc_gc_scheduler_root_count()!=roots) return 10;
        }
        if (GROUP(0,1,&owner,&length) || owner || length || pcc_gc_scheduler_root_count()!=roots) return 11;
    }
    if (cache_reference(expected,&expected_count)) return 12;
    for (i=0;i<4;i++) {
        if (CACHE(&owner,&length) || length!=expected_count || (owner==0)!=(length==0)) return 13;
        if (pcc_gc_scheduler_root_count()!=roots+(owner?1:0)) return 14;
        if (pcc_rt_managed_collect()<0) return 15;
        if (owner && pcc_rt_managed_element_count(owner)<length) return 16;
        for (index=0;index<length;index++)
            if (((uint64_t *)pcc_rt_managed_data(owner))[index]!=expected[index]) return 17;
        pcc_rt_managed_drop(owner);
        if (pcc_gc_scheduler_root_count()!=roots) return 18;
    }
    return 0;
}
