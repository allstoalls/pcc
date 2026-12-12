/* Diagnostic-only whole frontend worker exporter, after successful main return. */
#include <stdint.h>
#include <stddef.h>
#define DENSE 65536u
#define SPARSE 2048u
#define SITE_CAP 8192u
#define LIMIT UINT64_C(0x7fffffffffffffff)
extern int32_t pcc_world_init_state_py,pcc_thread_stop_requested,pcc_thread_world_stop_py;
extern int64_t pcc_thread_registered(void),pcc_thread_is_running(void),pcc_thread_no_park_depth(void),pcc_thread_live_count(void),pcc_gc_metric_allocation_count(void);
extern const char*pcc_platform_getenv(const char*);
extern int64_t pcc_platform_write(int64_t,const void*,int64_t);
extern int32_t pcc_perf_alloc_whole_snapshot(void);
extern const void*pcc_perf_alloc_whole_view(void),*pcc_perf_alloc_name_offsets(void),*pcc_perf_alloc_name_lengths(void),*pcc_perf_alloc_names(void),*pcc_perf_tuple_sites(void),*pcc_perf_tuple_arity_success(void),*pcc_perf_tuple_arity_failure(void);
extern uint64_t pcc_perf_alloc_snapshot_size(void),pcc_perf_alloc_error(void),pcc_perf_alloc_names_size(void),pcc_perf_tuple_sites_size(void);
typedef struct row {uint64_t attempt,requested,success,successful_bytes,failure;} row;
typedef struct sparse_row {uint64_t key;row counts;} sparse_row;
typedef struct snapshot {uint64_t id,rejected_ordinary,rejected_described,invalid;row dense[DENSE];sparse_row sparse[SPARSE];} snapshot;
typedef struct tuple_site {uint64_t pc,success,failure,sum_n,bytes,n2;} tuple_site;
typedef struct string_site {uint64_t pc,success,bytes;} string_site;
extern const void*pcc_perf_string_sites(void);
extern uint64_t pcc_perf_string_sites_size(void);
typedef struct alloc_route_row {uint64_t success,requested,usable,physical;} alloc_route_row;
typedef struct alloc_pair {uint64_t count,requested;} alloc_pair;
#define ROUTE_BYTES 2160u
extern const void*pcc_perf_alloc_routes(void),*pcc_perf_alloc_route_failures(void),*pcc_perf_alloc_route_subbins(void);
extern uint64_t pcc_perf_alloc_route_size(void);
extern const void*pcc_perf_tuple_owned_root_sites(void);
extern uint64_t pcc_perf_tuple_owned_root_sites_size(void);
static int admitted(void){const char*m=pcc_platform_getenv("PCC_PERF_ALLOC_WHOLE_FD");const char*expected="91:class_gen";if(!m)return 0;for(uint32_t i=0;i<13;i++)if(m[i]!=expected[i])return 0;return 1;}
static int ready(void){return __atomic_load_n(&pcc_world_init_state_py,__ATOMIC_ACQUIRE)==2&&__atomic_load_n(&pcc_thread_stop_requested,__ATOMIC_ACQUIRE)==0&&__atomic_load_n(&pcc_thread_world_stop_py,__ATOMIC_ACQUIRE)==0&&pcc_thread_registered()==1&&pcc_thread_is_running()==1&&pcc_thread_no_park_depth()==0&&pcc_thread_live_count()==1;}
static int plus(uint64_t*a,uint64_t b){if(b>LIMIT||*a>LIMIT-b)return 0;*a+=b;return 1;}
static int write_all(const void*p,uint64_t n){const unsigned char*b=(const unsigned char*)p;uint64_t done=0;for(uint64_t i=0;done<n&&i<65536;i++){int64_t r=pcc_platform_write(91,b+done,(int64_t)(n-done));if(r<=0||(uint64_t)r>n-done)return 0;done+=(uint64_t)r;}return done==n;}
static int in_bounds(uint64_t count,uint64_t bytes,uint64_t lo,uint64_t hi){
    return lo&&hi>=lo&&count<=LIMIT/hi&&bytes<=LIMIT&&bytes>=count*lo&&bytes<=count*hi;
}
static int valid_routes(const alloc_route_row*rows,const alloc_pair*fail,const alloc_pair*sub,uint64_t managed_n,uint64_t managed_bytes){
    static const uint64_t classes[13]={16,32,48,64,80,128,256,512,1024,2048,4096,8192,16384};
    static const uint64_t sublo[3]={81,97,113},subhi[3]={96,112,128};
    uint64_t count=0,requested=0;
    if(!rows||!fail||!sub)return 0;
    for(unsigned route=0;route<4;route++)for(unsigned lane=0;lane<14;lane++){
        const alloc_route_row*r=&rows[route*14+lane];uint64_t n=r->success,b=r->requested,u=r->usable,p=r->physical;
        if(!n){if(b||u||p)return 0;continue;}
        if((route==3)!=(lane==13)||n>LIMIT||b>LIMIT||u>LIMIT||p>LIMIT||b>u||u>p)return 0;
        if(route==3){
            if(!in_bounds(n,b,16385,LIMIT/n)||n>LIMIT/48||p-u!=48*n||(p&4095)||!in_bounds(n,p-b,63,4158))return 0;
        }else{
            uint64_t expected=classes[lane],prefix=route==0?32:48,lo=lane?classes[lane-1]+1:16;
            if(!in_bounds(n,b,lo,expected))return 0;
            if(route==2){if(expected==48)expected=64;else if(expected==80)expected=128;}
            if(n>LIMIT/(expected+prefix)||u!=n*expected||p!=n*(expected+prefix))return 0;
        }
        if(!plus(&count,n)||!plus(&requested,b))return 0;
    }
    for(unsigned lane=0;lane<14;lane++)if(fail[lane].count||fail[lane].requested)return 0;
    for(unsigned route=0;route<3;route++){
        uint64_t sn=0,sb=0;
        for(unsigned i=0;i<3;i++){
            const alloc_pair*q=&sub[route*3+i];
            if(!in_bounds(q->count,q->requested,sublo[i],subhi[i])||!plus(&sn,q->count)||!plus(&sb,q->requested))return 0;
        }
        const alloc_route_row*r=&rows[route*14+5];
        if(sn!=r->success||sb!=r->requested)return 0;
    }
    return count==managed_n&&requested==managed_bytes;
}
void pcc_perf_alloc_whole_finish(void){
    if(!admitted()||!ready())return;
    int64_t metric=pcc_gc_metric_allocation_count();if(metric<0||!pcc_perf_alloc_whole_snapshot())return;
    if(!ready()||pcc_gc_metric_allocation_count()!=metric||pcc_perf_alloc_error()||pcc_perf_alloc_snapshot_size()!=sizeof(snapshot)||pcc_perf_tuple_sites_size()!=SITE_CAP*sizeof(tuple_site))return;
    const snapshot*s=(const snapshot*)pcc_perf_alloc_whole_view();if(!s||s->invalid)return;
    uint64_t success=0,failed=0,bytes=0;
    for(uint32_t i=0;i<DENSE;i++)if(!plus(&success,s->dense[i].success)||!plus(&failed,s->dense[i].failure)||!plus(&bytes,s->dense[i].successful_bytes))return;
    for(uint32_t i=0;i<SPARSE;i++)if(!plus(&success,s->sparse[i].counts.success)||!plus(&failed,s->sparse[i].counts.failure)||!plus(&bytes,s->sparse[i].counts.successful_bytes))return;
    if(failed||success!=(uint64_t)metric)return;
    const tuple_site*sites=(const tuple_site*)pcc_perf_tuple_sites();const uint64_t*arity=(const uint64_t*)pcc_perf_tuple_arity_success();const uint64_t*arity_fail=(const uint64_t*)pcc_perf_tuple_arity_failure();if(!sites||!arity||!arity_fail)return;
    uint64_t canonical=0,canonical_bytes=0,arity_total=0;
    for(uint32_t i=0;i<SITE_CAP;i++){
        const tuple_site*t=&sites[i];if(!t->pc){if(t->success||t->failure||t->sum_n||t->bytes||t->n2)return;continue;}
        if(t->failure||t->n2>t->success||t->success>LIMIT/24||t->sum_n>LIMIT/8||t->success*24>LIMIT-t->sum_n*8||t->bytes!=t->success*24+t->sum_n*8)return;
        if(!plus(&canonical,t->success)||!plus(&canonical_bytes,t->bytes))return;
    }
    for(uint32_t i=0;i<66;i++)if(arity_fail[i]||!plus(&arity_total,arity[i]))return;
    if(arity_total!=canonical||canonical>s->dense[7].success||canonical_bytes>s->dense[7].successful_bytes)return;
    const string_site*string_sites=(const string_site*)pcc_perf_string_sites();
    if(!string_sites||pcc_perf_string_sites_size()!=2*SITE_CAP*sizeof(string_site))return;
    uint64_t string_n[2]={0,0},string_bytes[2]={0,0};
    for(uint32_t kind=0;kind<2;kind++)for(uint32_t i=0;i<SITE_CAP;i++) {
        const string_site*t=&string_sites[kind*SITE_CAP+i];
        if(!t->pc){if(t->success||t->bytes)return;continue;}
        if(!t->success||t->success>LIMIT/41||t->bytes<t->success*41||!plus(&string_n[kind],t->success)||!plus(&string_bytes[kind],t->bytes))return;
    }
    if(string_n[0]!=s->dense[4].success||string_bytes[0]!=s->dense[4].successful_bytes||string_n[1]>string_n[0]||string_bytes[1]>string_bytes[0])return;
    uint64_t residual_n=string_n[0]-string_n[1],residual_bytes=string_bytes[0]-string_bytes[1];
    if(residual_n>LIMIT/41||residual_bytes<41*residual_n||(!residual_n&&residual_bytes))return;
    uint64_t names_n=pcc_perf_alloc_names_size();const void*off=pcc_perf_alloc_name_offsets(),*len=pcc_perf_alloc_name_lengths(),*names=pcc_perf_alloc_names();if(names_n>1048576u||!off||!len||!names)return;
    const alloc_route_row*routes=(const alloc_route_row*)pcc_perf_alloc_routes();
    const alloc_pair*route_fail=(const alloc_pair*)pcc_perf_alloc_route_failures();
    const alloc_pair*route_sub=(const alloc_pair*)pcc_perf_alloc_route_subbins();
    if(pcc_perf_alloc_route_size()!=ROUTE_BYTES||!valid_routes(routes,route_fail,route_sub,success,bytes))return;
    const tuple_site*parents=(const tuple_site*)pcc_perf_tuple_owned_root_sites();
    if(!parents||pcc_perf_tuple_owned_root_sites_size()!=SITE_CAP*sizeof(tuple_site))return;
    uint64_t parent_n=0,parent_bytes=0;
    for(uint32_t i=0;i<SITE_CAP;i++){
        const tuple_site*t=&parents[i];
        if(!t->pc){if(t->success||t->failure||t->sum_n||t->bytes||t->n2)return;continue;}
        if(!t->success||t->failure||t->sum_n<t->success||t->n2>t->success||t->success>LIMIT/24||t->sum_n>LIMIT/8||t->success*24>LIMIT-t->sum_n*8||t->bytes!=t->success*24+t->sum_n*8)return;
        if(!plus(&parent_n,t->success)||!plus(&parent_bytes,t->bytes))return;
    }
    if(parent_n>canonical||parent_bytes>canonical_bytes)return;
    /* V4 adds a disjoint parent-callsite plane for owned-root tuple construction. */
    uint64_t h[16]={UINT64_C(0x314c4f48454c4f57),4,1,sizeof(snapshot),DENSE*8u,names_n,SITE_CAP*sizeof(tuple_site),66,success,bytes,canonical,canonical_bytes,s->dense[7].success-canonical,s->dense[7].successful_bytes-canonical_bytes,2*SITE_CAP*sizeof(string_site),ROUTE_BYTES+SITE_CAP*sizeof(tuple_site)};
    if(!write_all(h,sizeof(h))||!write_all(s,sizeof(snapshot))||!write_all(off,DENSE*8u)||!write_all(len,DENSE*8u)||!write_all(names,names_n)||!write_all(sites,SITE_CAP*sizeof(tuple_site))||!write_all(arity,66*8u)||!write_all(arity_fail,66*8u)||!write_all(string_sites,2*SITE_CAP*sizeof(string_site))||!write_all(routes,56*sizeof(alloc_route_row))||!write_all(route_fail,14*sizeof(alloc_pair))||!write_all(route_sub,9*sizeof(alloc_pair))||!write_all(parents,SITE_CAP*sizeof(tuple_site)))return;
    if(pcc_perf_alloc_error()||!ready()||pcc_gc_metric_allocation_count()!=metric)return;
    uint64_t terminal=UINT64_C(0x3154454c504d4f43);(void)write_all(&terminal,sizeof(terminal));
}
