/* Real shared managed ABI, same checked Java class and no external owner. */
#include "pcc_shared_managed.h"
extern int MIXED_RUN(void);
extern pcc_rt_managed_handle *MIXED_ROOT(void);
extern pcc_rt_managed_handle *MIXED_BASE(void);
extern pcc_rt_managed_handle *MIXED_FRESH(pcc_rt_managed_handle *);
extern int64_t pcc_gc_scheduler_root_count(void);

int main(void) {
    int i,j;
    int64_t roots;
    pcc_rt_managed_handle *root,*base,*fresh,*child,*data,*base_data;
    const pcc_rt_managed_descriptor_v1 *desc;
    if (MIXED_RUN()!=42) return 1;
    roots=pcc_gc_scheduler_root_count();
    for (i=0;i<5;i++) {
        root=MIXED_ROOT();base=MIXED_BASE();fresh=MIXED_FRESH(base);
        if(!root||!base||!fresh||pcc_rt_managed_identity_equal(root,fresh))return 2;
        desc=pcc_rt_managed_descriptor(fresh);
        if(!desc||desc->fixed_payload_bytes!=4||desc->fixed_reference_slots!=2)return 3;
        if(*(int*)pcc_rt_managed_data(fresh)!=30||pcc_gc_scheduler_root_count()!=roots+3)return 4;
        if(pcc_rt_managed_collect()<0)return 13; /* array has only the parent traced edge */
        child=0;data=0;base_data=0;
        if(pcc_rt_managed_ref_load(fresh,0,&child)||!child||!pcc_rt_managed_identity_equal(child,base))return 5;
        if(pcc_rt_managed_ref_load(fresh,1,&data)||!data||pcc_rt_managed_element_count(data)!=5)return 6;
        if(pcc_rt_managed_ref_load(base,1,&base_data)||!base_data||pcc_rt_managed_element_count(base_data)!=2)return 7;
        if(pcc_rt_managed_identity_equal(data,base_data))return 8;
        pcc_rt_managed_drop(fresh);
        if(pcc_rt_managed_collect()<0)return 9;
        if(!pcc_rt_managed_identity_equal(child,base)||pcc_rt_managed_payload_size(data)!=20)return 10;
        for(j=0;j<5;j++)if(((int*)pcc_rt_managed_data(data))[j]!=0)return 11;
        pcc_rt_managed_drop(base_data);pcc_rt_managed_drop(data);pcc_rt_managed_drop(child);
        pcc_rt_managed_drop(base);pcc_rt_managed_drop(root);
        if(pcc_rt_managed_collect()<0||pcc_gc_scheduler_root_count()!=roots||MIXED_RUN()!=42)return 12;

        /* A fresh nominal child (unlike BASE) now has no roots except the
         * parent's traced slot. Both parent edges must survive collection. */
        child=MIXED_FRESH(0);fresh=MIXED_FRESH(child);
        if(!child||!fresh||pcc_gc_scheduler_root_count()!=roots+2)return 14;
        pcc_rt_managed_drop(child);child=0;
        if(pcc_rt_managed_collect()<0||pcc_gc_scheduler_root_count()!=roots+1)return 15;
        data=0;base_data=0;
        if(pcc_rt_managed_ref_load(fresh,0,&child)||!child||*(int*)pcc_rt_managed_data(child)!=30)return 16;
        if(pcc_rt_managed_ref_load(fresh,1,&data)||!data||pcc_rt_managed_element_count(data)!=5)return 17;
        if(pcc_rt_managed_ref_load(child,1,&base_data)||!base_data||pcc_rt_managed_element_count(base_data)!=5)return 18;
        if(pcc_rt_managed_identity_equal(data,base_data))return 19;
        pcc_rt_managed_drop(fresh);
        if(pcc_rt_managed_collect()<0||*(int*)pcc_rt_managed_data(child)!=30)return 20;
        pcc_rt_managed_drop(base_data);pcc_rt_managed_drop(data);pcc_rt_managed_drop(child);
        if(pcc_rt_managed_collect()<0||pcc_gc_scheduler_root_count()!=roots)return 21;
    }
    return 0;
}
