/* Actual ordinary Go Compare consumers and the source-bound read-only owner. */
#include "pcc_shared_managed.h"
#include <stdint.h>

extern int64_t pcc_gc_scheduler_root_count(void);
extern int64_t OBSERVE(int64_t,int64_t,int64_t,int64_t,uint8_t,uint8_t);
extern int64_t NIL_LEFT(int64_t,uint8_t);
extern int64_t NIL_RIGHT(int64_t,uint8_t);
extern int64_t NIL_BOTH(void);
extern int32_t MAKE(int64_t,pcc_rt_managed_handle**,uint64_t*);
extern int64_t COMPARE(pcc_rt_managed_handle*,pcc_rt_managed_handle*);

int main(int argc, char **argv) {
    if (argc>1) {
        if (argv[1][0]=='a') return (int)OBSERVE(-1,1,-1,-1,0,0);
        if (argv[1][0]=='b') return (int)OBSERVE(1,-1,-1,-1,0,0);
        if (argv[1][0]=='s') return (int)OBSERVE(1,1,1,-1,0,0);
        if (argv[1][0]=='t') return (int)OBSERVE(1,1,-1,1,0,0);
        return 99;
    }
    int64_t base=pcc_gc_scheduler_root_count();
    if (OBSERVE(0,0,-1,-1,0,0)!=0 || OBSERVE(0,1,-1,0,0,255)!=-1 ||
        OBSERVE(1,0,0,-1,255,0)!=1 || OBSERVE(1,1,0,0,255,128)!=1 ||
        OBSERVE(1,1,0,0,128,255)!=-1 || OBSERVE(1,1,0,0,255,255)!=0 ||
        OBSERVE(2,2,1,1,255,0)!=1 || OBSERVE(2,2,1,1,0,255)!=-1 ||
        OBSERVE(1,2,0,0,42,42)!=-1 || OBSERVE(2,1,0,0,42,42)!=1) return 1;
    if (pcc_gc_scheduler_root_count()!=base || NIL_LEFT(0,0)!=0 || NIL_LEFT(1,255)!=-1 ||
        NIL_RIGHT(0,0)!=0 || NIL_RIGHT(1,255)!=1 || NIL_BOTH()!=0 ||
        pcc_gc_scheduler_root_count()!=base) return 2;
    int64_t sizes[]={1,7,8,16,63,64,257,4096};
    for (int k=0;k<8;k++) {
        int64_t n=sizes[k];
        pcc_rt_managed_handle *a=0,*b=0;
        uint64_t alen=0,blen=0;
        if (MAKE(n,&a,&alen)||MAKE(n,&b,&blen)||!a||!b||alen!=(uint64_t)n||blen!=(uint64_t)n||
            pcc_gc_scheduler_root_count()!=base+2) return 3;
        uint8_t *x=(uint8_t*)pcc_rt_managed_data(a),*y=(uint8_t*)pcc_rt_managed_data(b);
        for (int64_t i=0;i<n;i++) { x[i]=(uint8_t)(i*37); y[i]=x[i]; }
        if (pcc_rt_managed_collect()<0) return 4;
        if (COMPARE(a,b)!=0 || COMPARE(0,b)!=-1 || COMPARE(a,0)!=1 || COMPARE(0,0)!=0 ||
            pcc_gc_scheduler_root_count()!=base+2) return 5;
        int64_t indexes[]={0,n/2,n-1};
        for (int i=0;i<3;i++) {
            int64_t j=indexes[i]; uint8_t old=x[j]; x[j]=0; y[j]=255;
            if (COMPARE(a,b)!=-1 || COMPARE(b,a)!=1 || x[j]!=0 || y[j]!=255 ||
                pcc_gc_scheduler_root_count()!=base+2) return 6;
            x[j]=old;y[j]=old;
        }
        if (pcc_rt_managed_collect()<0 || COMPARE(a,b)!=0) return 7;
        for (int64_t i=0;i<n;i++) if (x[i]!=(uint8_t)(i*37)||y[i]!=x[i]) return 8;
        pcc_rt_managed_drop(b);pcc_rt_managed_drop(a);
        if (pcc_rt_managed_collect()<0 || pcc_gc_scheduler_root_count()!=base) return 9;
    }
    return 0;
}
