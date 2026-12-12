/* C observes only ordinary Go scalar results, never a slice handle. */
#include "pcc_shared_managed.h"

extern int64_t pcc_gc_scheduler_root_count(void);
extern uint64_t OBSERVE(uint32_t, int64_t);
extern uint64_t CACHE(int64_t);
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

int main(int argc, char **argv) {
    uint64_t roots=pcc_gc_scheduler_root_count(), expected[7], count=0, i;
    int repeat;
    if (argc>1) {
        if (argv[1][0]=='n') return (int)OBSERVE(1,-1); /* dynamic negative */
        if (argv[1][0]=='h') return (int)OBSERVE(1,1);  /* index == len */
        if (argv[1][0]=='z') return (int)OBSERVE(0,0);  /* nil */
        return 9;
    }
    if (cache_reference(expected,&count)) return 1;
    for (repeat=0;repeat<4;repeat++) {
        if (OBSERVE(0,-2)!=0 || OBSERVE(0,-3)!=0) return 2;
        if (OBSERVE(77,-2)!=77 || OBSERVE(77,-3)!=128 || OBSERVE(77,-4)!=212) return 3;
        for (i=0;i<77;i++) {
            if (OBSERVE(77,(int64_t)i)!=i+7 ||
                pcc_gc_scheduler_root_count()!=roots ||
                pcc_rt_managed_collect()<0) return 4;
        }
        if (CACHE(-2)!=count || CACHE(-3)<count) return 5;
        if (count && CACHE(-4)!=count+CACHE(-3)+expected[0]) return 8;
        for (i=0;i<count;i++) {
            if (CACHE((int64_t)i)!=expected[i] ||
                pcc_gc_scheduler_root_count()!=roots ||
                pcc_rt_managed_collect()<0) return 6;
        }
        if (pcc_gc_scheduler_root_count()!=roots) return 7;
    }
    return 0;
}
