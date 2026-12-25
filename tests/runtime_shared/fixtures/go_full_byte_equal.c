/* Ordinary owned Go Equal callers, initialized live full owners only. */
#include "pcc_shared_managed.h"
#include <stdint.h>
extern int64_t pcc_gc_scheduler_root_count(void);
extern int32_t MAKE(int64_t,pcc_rt_managed_handle**,uint64_t*);
extern _Bool EQUAL(pcc_rt_managed_handle*,pcc_rt_managed_handle*);

#if PCC_EQUAL_MODE == 0
extern _Bool OBSERVE(int64_t,int64_t,int64_t,int64_t,uint8_t,uint8_t);
#elif PCC_EQUAL_MODE == 1 || PCC_EQUAL_MODE == 2
extern _Bool OBSERVE(int64_t,uint8_t);
#else
extern _Bool OBSERVE(void);
#endif

int main(void) {
    int64_t base=pcc_gc_scheduler_root_count();
#if PCC_EQUAL_MODE == 0
    if (!OBSERVE(0,0,-1,-1,0,0) || OBSERVE(0,1,-1,0,0,255) ||
        OBSERVE(1,0,0,-1,255,0) || OBSERVE(1,1,0,0,255,128) ||
        !OBSERVE(1,1,0,0,255,255) || OBSERVE(2,2,1,1,255,0) ||
        OBSERVE(1,2,0,0,42,42) || !OBSERVE(2,2,1,1,255,255)) return 1;
    if (pcc_gc_scheduler_root_count()!=base || !EQUAL(0,0)) return 2;
    int64_t sizes[]={1,7,8,16,63,64,257,4096};
    for (int k=0;k<8;k++) {
        int64_t n=sizes[k];
        pcc_rt_managed_handle *a=0,*b=0;
        uint64_t alen=0,blen=0;
        if (MAKE(n,&a,&alen)||MAKE(n,&b,&blen)||!a||!b||alen!=(uint64_t)n||blen!=(uint64_t)n||
            pcc_gc_scheduler_root_count()!=base+2) return 3;
        uint8_t *x=(uint8_t*)pcc_rt_managed_data(a),*y=(uint8_t*)pcc_rt_managed_data(b);
        for (int64_t i=0;i<n;i++) {x[i]=(uint8_t)(i*37);y[i]=x[i];}
        if (pcc_rt_managed_collect()<0 || !EQUAL(a,b) || EQUAL(0,b) || EQUAL(a,0)) return 4;
        int64_t indices[]={0,n/2,n-1};
        for (int i=0;i<3;i++) {
            int64_t j=indices[i];uint8_t saved=x[j];
            for (int v=0;v<256;v++) {
                y[j]=(uint8_t)v;
                if (EQUAL(a,b)!=(saved==y[j]) || EQUAL(b,a)!=(saved==y[j])) return 5;
                if (x[j]!=saved || y[j]!=(uint8_t)v || pcc_gc_scheduler_root_count()!=base+2) return 6;
            }
            y[j]=saved;
        }
        if (!EQUAL(a,b)) return 7;
        for (int64_t i=0;i<n;i++) if (x[i]!=(uint8_t)(i*37)||y[i]!=x[i]) return 8;
        pcc_rt_managed_drop(b);pcc_rt_managed_drop(a);
        if (pcc_rt_managed_collect()<0 || pcc_gc_scheduler_root_count()!=base) return 9;
    }
#elif PCC_EQUAL_MODE == 1 || PCC_EQUAL_MODE == 2
    if (!OBSERVE(0,0) || OBSERVE(1,255)) return 10;
#else
    if (!OBSERVE()) return 11;
#endif
    if (pcc_gc_scheduler_root_count()!=base) return 12;
    return 0;
}
