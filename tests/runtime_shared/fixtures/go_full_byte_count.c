/* Actual ordinary Go Count callers and the source-bound read-only owner. */
#include "pcc_shared_managed.h"
#include <stdint.h>
extern int64_t pcc_gc_scheduler_root_count(void);
extern int64_t OBSERVE(int64_t,uint8_t,uint8_t,uint8_t);
extern int64_t NIL_COUNT(uint8_t);
extern int64_t BAD_COUNT(int64_t,int64_t,uint8_t);
extern int32_t MAKE(int64_t,pcc_rt_managed_handle**,uint64_t*);
extern int64_t COUNT(pcc_rt_managed_handle*,uint8_t);

int main(int argc, char **argv) {
    if (argc>1) {
        if (argv[1][0]=='a') return (int)OBSERVE(-1,1,1,1);
        if (argv[1][0]=='b') return (int)BAD_COUNT(1,1,0);
        if (argv[1][0]=='c') return (int)BAD_COUNT(1,-1,0);
        return 99;
    }
    int64_t base=pcc_gc_scheduler_root_count();
    if (OBSERVE(0,1,2,0)!=0 || OBSERVE(1,255,0,255)!=1 ||
        OBSERVE(2,255,255,255)!=2 || OBSERVE(2,0,255,0)!=1 ||
        OBSERVE(2,128,255,0)!=0 || NIL_COUNT(255)!=0 ||
        pcc_gc_scheduler_root_count()!=base) return 1;
    int64_t sizes[]={0,1,7,8,16,63,64,257,4096};
    for (int k=0;k<9;k++) {
        int64_t n=sizes[k];
        pcc_rt_managed_handle *a=0;
        uint64_t length=0;
        if (MAKE(n,&a,&length)||!a||length!=(uint64_t)n||
            pcc_gc_scheduler_root_count()!=base+1) return 2;
        uint8_t *bytes=(uint8_t*)pcc_rt_managed_data(a);
        for (int64_t i=0;i<n;i++) bytes[i]=(uint8_t)(i*37);
        if (pcc_rt_managed_collect()<0) return 3;
        for (int j=0;j<256;j++) {
            int64_t expected=0;
            for (int64_t i=0;i<n;i++) if ((uint8_t)(i*37)==(uint8_t)j) expected++;
            if (COUNT(a,(uint8_t)j)!=expected || COUNT(0,(uint8_t)j)!=0 ||
                pcc_gc_scheduler_root_count()!=base+1) return 4;
        }
        for (int64_t i=0;i<n;i++) if (bytes[i]!=(uint8_t)(i*37)) return 5;
        pcc_rt_managed_drop(a);
        if (pcc_rt_managed_collect()<0 || pcc_gc_scheduler_root_count()!=base) return 6;
    }
    return 0;
}
