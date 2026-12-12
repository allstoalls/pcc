/* Diagnostic-only raw allocation census. Not compiled into ordinary PCC. */
#include <stdint.h>
#include <stddef.h>

#define DENSE 65536u
#define SPARSE 2048u
#define NAME_CAP 1048576u
#define NAME_LIMIT 1024u
#define CLOSED (UINT64_C(1) << 62)
#define LIMIT (UINT64_C(0x7fffffffffffffff))
#define RETRIES 4096u
#define E_DROPPED 1u
#define E_OVERFLOW 2u
#define E_CAPACITY 4u
#define E_RECEIPT 8u
#define E_PHASE 16u
#define E_NAME 32u
#define E_CONTENTION 64u

typedef struct row { uint64_t attempt, requested, success, successful_bytes, failure; } row;
typedef struct sparse_row { uint64_t key; row counts; } sparse_row;
typedef struct snapshot { uint64_t id, rejected_ordinary, rejected_described, invalid; row dense[DENSE]; sparse_row sparse[SPARSE]; } snapshot;
static uint64_t gate, error_bits[7], rejected[2];
static uint64_t phase=1; /* Count from first managed allocation in diagnostic image. */
static row dense[DENSE];
static sparse_row sparse[SPARSE];
static uint64_t name_offset[DENSE], name_length[DENSE], name_used;
static unsigned char names[NAME_CAP];
static snapshot whole_snapshot;
#define SITE_CAP 8192u
typedef struct tuple_site {uint64_t pc,success,failure,sum_n,bytes,n2;} tuple_site;
static tuple_site sites[SITE_CAP],owned_root_sites[SITE_CAP];
typedef struct string_site {uint64_t pc,success,bytes;} string_site;
static string_site string_sites[2*SITE_CAP];
static uint64_t tuple_arity_success[66],tuple_arity_failure[66];

/* Each reason is an independent sticky idempotent store: no unbounded RMW retry. */
static void bad(uint64_t bit) {
    unsigned index=6;
    if(bit==E_DROPPED)index=0;else if(bit==E_OVERFLOW)index=1;
    else if(bit==E_CAPACITY)index=2;else if(bit==E_RECEIPT)index=3;
    else if(bit==E_PHASE)index=4;else if(bit==E_NAME)index=5;
    __atomic_store_n(&error_bits[index],1,__ATOMIC_RELEASE);
}
static uint64_t read_error(void) {
    uint64_t bits=0;
    for(unsigned i=0;i<7;i++) if(__atomic_load_n(&error_bits[i],__ATOMIC_ACQUIRE))bits|=UINT64_C(1)<<i;
    return bits;
}
static int add(uint64_t *p, uint64_t delta) {
    uint64_t old = __atomic_load_n(p, __ATOMIC_RELAXED);
    for (unsigned n=0;n<RETRIES;n++) {
        if (delta>LIMIT || old>LIMIT-delta) { bad(E_OVERFLOW); return 0; }
        if (__atomic_compare_exchange_n(p,&old,old+delta,0,__ATOMIC_RELAXED,__ATOMIC_RELAXED)) return 1;
    }
    bad(E_CONTENTION); return 0;
}
static int enter(void) {
    uint64_t old=__atomic_load_n(&gate,__ATOMIC_ACQUIRE);
    for (unsigned n=0;n<RETRIES;n++) {
        if (old&CLOSED) { bad(E_DROPPED); return 0; }
        if (old>=CLOSED-1) { bad(E_OVERFLOW); return 0; }
        if (__atomic_compare_exchange_n(&gate,&old,old+1,0,__ATOMIC_ACQ_REL,__ATOMIC_ACQUIRE)) return 1;
    }
    bad(E_CONTENTION); return 0;
}
static void leave(void) {
    uint64_t old=__atomic_load_n(&gate,__ATOMIC_ACQUIRE);
    for (unsigned n=0;n<RETRIES;n++) {
        if (!old || (old&CLOSED)) { bad(E_RECEIPT); return; }
        if (__atomic_compare_exchange_n(&gate,&old,old-1,0,__ATOMIC_ACQ_REL,__ATOMIC_ACQUIRE)) return;
    }
    bad(E_CONTENTION);
}
static int active(void) { uint64_t p=__atomic_load_n(&phase,__ATOMIC_ACQUIRE); return p>=1 && p<=3; }
static uint64_t tag_receipt(int32_t tag) {
    if (tag>=0 && (uint32_t)tag<DENSE) return (uint64_t)(uint32_t)tag+1;
    uint64_t key=(uint64_t)(uint32_t)tag+1;
    uint32_t start=(uint32_t)tag&(SPARSE-1);
    for (uint32_t n=0;n<SPARSE;n++) {
        uint32_t i=(start+n)&(SPARSE-1);
        uint64_t old=__atomic_load_n(&sparse[i].key,__ATOMIC_ACQUIRE);
        if (!old) {
            if (__atomic_compare_exchange_n(&sparse[i].key,&old,key,0,__ATOMIC_ACQ_REL,__ATOMIC_ACQUIRE)) return (uint64_t)DENSE+i+1;
        }
        if (old==key) return (uint64_t)DENSE+i+1;
    }
    bad(E_CAPACITY); return 0;
}
static row *receipt_row(uint64_t rec) {
    if (rec>0 && rec<=DENSE) return &dense[rec-1];
    if (rec>DENSE && rec<=DENSE+SPARSE && __atomic_load_n(&sparse[rec-DENSE-1].key,__ATOMIC_ACQUIRE)) return &sparse[rec-DENSE-1].counts;
    return 0;
}
int64_t pcc_perf_alloc_begin(int32_t tag,int64_t size) {
    if (!enter()) return 0;
    if (!active()) { leave(); return 0; }
    if (size<16) { bad(E_RECEIPT); leave(); return 0; }
    uint64_t rec=tag_receipt(tag); row *r=receipt_row(rec);
    if (!r || !add(&r->attempt,1) || !add(&r->requested,(uint64_t)size)) { leave(); return 0; }
    return (int64_t)rec; /* paired internal caller must end exactly once */
}
void pcc_perf_alloc_end(int64_t rec,int64_t size,int32_t success) {
    if (!rec) return;
    row *r=receipt_row((uint64_t)rec);
    if (!r || size<16 || (success!=0 && success!=1) || !active()) { bad(E_RECEIPT); return; }
    if (success) { (void)add(&r->success,1); (void)add(&r->successful_bytes,(uint64_t)size); }
    else (void)add(&r->failure,1);
    leave();
}
void pcc_perf_alloc_reject(int32_t kind) {
    if (!enter()) return;
    if (active()) {
        if (kind<0 || kind>1) bad(E_RECEIPT);
        else (void)add(&rejected[kind],1);
    }
    leave();
}
static uint64_t reserve_name(uint64_t n) {
    uint64_t old=__atomic_load_n(&name_used,__ATOMIC_RELAXED);
    for (unsigned i=0;i<RETRIES;i++) {
        if (n>NAME_CAP || old>NAME_CAP-n) { bad(E_CAPACITY);return UINT64_MAX; }
        if (__atomic_compare_exchange_n(&name_used,&old,old+n,0,__ATOMIC_RELAXED,__ATOMIC_RELAXED)) return old;
    }
    bad(E_CONTENTION);return UINT64_MAX;
}
void pcc_perf_alloc_class_bind(int32_t tag,const char *name) {
    if (!enter()) return;
    if (__atomic_load_n(&phase,__ATOMIC_ACQUIRE)>=4) { leave();return; }
    if (tag<104 || (uint32_t)tag>=DENSE || tag==200 || !name) { bad(E_NAME);leave();return; }
    uint64_t n=0; while(n<NAME_LIMIT && name[n]) n++;
    if (n==NAME_LIMIT) { bad(E_NAME);leave();return; }
    uint64_t old=0;
    if (!__atomic_compare_exchange_n(&name_offset[tag],&old,UINT64_MAX,0,__ATOMIC_ACQ_REL,__ATOMIC_ACQUIRE)) {
        if (old==UINT64_MAX || !old || old-1>NAME_CAP || name_length[tag]!=n || n>NAME_CAP-(old-1)) bad(E_NAME);
        else for (uint64_t i=0;i<n;i++) if(names[old-1+i]!=(unsigned char)name[i]) {bad(E_NAME);break;}
        leave();return;
    }
    uint64_t off=reserve_name(n+1);
    if (off==UINT64_MAX) { leave();return; }
    for(uint64_t i=0;i<n;i++) names[off+i]=(unsigned char)name[i];
    names[off+n]=0;name_length[tag]=n;
    __atomic_store_n(&name_offset[tag],off+1,__ATOMIC_RELEASE);
    leave();
}
static void copyrow(row *dst,const row *src) {
    dst->attempt=__atomic_load_n(&src->attempt,__ATOMIC_RELAXED);
    dst->requested=__atomic_load_n(&src->requested,__ATOMIC_RELAXED);
    dst->success=__atomic_load_n(&src->success,__ATOMIC_RELAXED);
    dst->successful_bytes=__atomic_load_n(&src->successful_bytes,__ATOMIC_RELAXED);
    dst->failure=__atomic_load_n(&src->failure,__ATOMIC_RELAXED);
}
static int validrow(const row *r) {
    return r->failure<=r->attempt && r->success==r->attempt-r->failure && r->successful_bytes<=r->requested;
}
/* Count canonical py_tuple_new only. Shared-managed tag7 remains residual. */
static void tuple_note(tuple_site *table,int64_t pc,int64_t n,int32_t success,int canonical) {
    if(!enter())return;
    if(!active()){leave();return;}
    if(pc<=0||n<0||n>134217728||(!canonical&&n==0)||(success!=0&&success!=1)){bad(E_RECEIPT);leave();return;}
    uint64_t key=(uint64_t)pc;uint32_t start=(uint32_t)(key>>4)&(SITE_CAP-1);tuple_site*site=0;
    for(uint32_t step=0;step<SITE_CAP;step++) {
        uint32_t i=(start+step)&(SITE_CAP-1);uint64_t old=__atomic_load_n(&table[i].pc,__ATOMIC_ACQUIRE);
        if(!old&&__atomic_compare_exchange_n(&table[i].pc,&old,key,0,__ATOMIC_ACQ_REL,__ATOMIC_ACQUIRE)){site=&table[i];break;}
        if(old==key){site=&table[i];break;}
    }
    if(!site){bad(E_CAPACITY);leave();return;}
    uint64_t bucket=(uint64_t)n;if(bucket>64)bucket=65;
    if(success){(void)add(&site->success,1);(void)add(&site->sum_n,(uint64_t)n);(void)add(&site->bytes,24+8*(uint64_t)n);if(n==2)(void)add(&site->n2,1);if(canonical)(void)add(&tuple_arity_success[bucket],1);}
    else{(void)add(&site->failure,1);if(canonical)(void)add(&tuple_arity_failure[bucket],1);}
    leave();
}
void pcc_perf_tuple_note(int64_t pc,int64_t n,int32_t success){tuple_note(sites,pc,n,success,1);}
void pcc_perf_tuple_owned_root_note(int64_t pc,int64_t n,int32_t success){tuple_note(owned_root_sites,pc,n,success,0);}
/* Both planes count only successful allocated strings: ordinary allocation
 * origin, and canonical py_str_new return PC. No heap or managed callbacks. */
void pcc_perf_string_note(int32_t kind,int64_t pc,int64_t size) {
    if(!enter())return;
    if(!active()){leave();return;}
    if(kind<0||kind>1||pc<=0||size<41){bad(E_RECEIPT);leave();return;}
    uint64_t key=(uint64_t)pc;uint32_t start=(uint32_t)(key>>4)&(SITE_CAP-1);string_site*site=0;
    for(uint32_t step=0;step<SITE_CAP;step++) {
        uint32_t i=(start+step)&(SITE_CAP-1);string_site*t=&string_sites[kind*SITE_CAP+i];
        uint64_t old=__atomic_load_n(&t->pc,__ATOMIC_ACQUIRE);
        if(!old&&__atomic_compare_exchange_n(&t->pc,&old,key,0,__ATOMIC_ACQ_REL,__ATOMIC_ACQUIRE)){site=t;break;}
        if(old==key){site=t;break;}
    }
    if(!site){bad(E_CAPACITY);leave();return;}
    (void)add(&site->success,1);(void)add(&site->bytes,(uint64_t)size);
    leave();
}
/* Physical allocator-return census, diagnostic sibling only. Indices are
 * requested managed-class lanes, not an inferred payload histogram. */
#define ROUTE_COUNT 4u
#define ROUTE_LANES 14u
typedef struct alloc_route_row {uint64_t success,requested,usable,physical;} alloc_route_row;
typedef struct alloc_pair {uint64_t count,requested;} alloc_pair;
static alloc_route_row route_rows[ROUTE_COUNT*ROUTE_LANES];
static alloc_pair route_fail[ROUTE_LANES],route_sub[3u*3u];
static const uint64_t route_classes[13]={16,32,48,64,80,128,256,512,1024,2048,4096,8192,16384};
void pcc_perf_alloc_route_note(int64_t size,int64_t origin,int64_t req,int64_t usable,int64_t success) {
    if(!enter())return;
    if(!active()){bad(E_PHASE);leave();return;}
    if(size<16||(success!=0&&success!=1)){bad(E_RECEIPT);leave();return;}
    uint64_t n=(uint64_t)size;unsigned lane=0;
    while(lane<13&&n>route_classes[lane])lane++;
    if(!success){
        if(origin||req||usable)bad(E_RECEIPT);
        else{(void)add(&route_fail[lane].count,1);(void)add(&route_fail[lane].requested,n);}
        leave();return;
    }
    if(req!=size||usable<size){bad(E_RECEIPT);leave();return;}
    unsigned route=0;uint64_t physical=0,u=(uint64_t)usable;
    if(lane==13){
        if(origin<=0||n>LIMIT-4159||u+48!=(uint64_t)origin||((n+63+4095)&~UINT64_C(4095))!=(uint64_t)origin){bad(E_RECEIPT);leave();return;}
        route=3;physical=(uint64_t)origin;
    }else{
        uint64_t expected=route_classes[lane],prefix=48;
        if(origin==-3){route=0;prefix=32;}
        else if(origin==-1)route=1;
        else if(origin==-2){route=2;if(expected==48)expected=64;else if(expected==80)expected=128;}
        else{bad(E_RECEIPT);leave();return;}
        if(u!=expected){bad(E_RECEIPT);leave();return;}
        physical=u+prefix;
    }
    alloc_route_row*r=&route_rows[route*ROUTE_LANES+lane];
    (void)add(&r->success,1);(void)add(&r->requested,n);(void)add(&r->usable,u);(void)add(&r->physical,physical);
    if(route<3&&lane==5){
        unsigned sub=n<=96?0u:(n<=112?1u:2u);
        alloc_pair*p=&route_sub[route*3u+sub];(void)add(&p->count,1);(void)add(&p->requested,n);
    }
    leave();
}
/* Exact allocator-return IR overlay, after the original metadata stores.
 * Only the verified return values enter here; null never dereferenced. */
void pcc_perf_alloc_route_note_pointer(int64_t size,const void *ptr) {
    if(!ptr){pcc_perf_alloc_route_note(size,0,0,0,0);return;}
    const int64_t *words=(const int64_t *)ptr;
    pcc_perf_alloc_route_note(size,words[-4],words[-3],words[-2],1);
}
int32_t pcc_perf_alloc_whole_snapshot(void) {
    uint64_t expect=0;
    if(!__atomic_compare_exchange_n(&gate,&expect,CLOSED,0,__ATOMIC_ACQ_REL,__ATOMIC_ACQUIRE)){bad(E_PHASE);return 0;}
    int ok=0;
    if(__atomic_load_n(&phase,__ATOMIC_ACQUIRE)!=1)bad(E_PHASE);
    else {
        snapshot*s=&whole_snapshot;s->id=0; /* whole worker only; not phase id */
        s->rejected_ordinary=__atomic_load_n(&rejected[0],__ATOMIC_RELAXED);s->rejected_described=__atomic_load_n(&rejected[1],__ATOMIC_RELAXED);
        for(uint32_t i=0;i<DENSE;i++){copyrow(&s->dense[i],&dense[i]);if(!validrow(&s->dense[i]))bad(E_RECEIPT);}
        for(uint32_t i=0;i<SPARSE;i++){s->sparse[i].key=__atomic_load_n(&sparse[i].key,__ATOMIC_ACQUIRE);copyrow(&s->sparse[i].counts,&sparse[i].counts);if(!validrow(&s->sparse[i].counts)||(!s->sparse[i].key&&s->sparse[i].counts.attempt))bad(E_RECEIPT);}
        s->invalid=read_error();__atomic_store_n(&phase,4,__ATOMIC_RELEASE);ok=!s->invalid;
    }
    __atomic_store_n(&gate,0,__ATOMIC_RELEASE);return ok&&!read_error();
}
const void*pcc_perf_alloc_whole_view(void){if(__atomic_load_n(&phase,__ATOMIC_ACQUIRE)!=4||read_error())return 0;return &whole_snapshot;}
uint64_t pcc_perf_alloc_snapshot_size(void){return sizeof(snapshot);}
uint64_t pcc_perf_alloc_error(void){return read_error();}
const void*pcc_perf_alloc_name_offsets(void){return pcc_perf_alloc_whole_view()?name_offset:0;}
const void*pcc_perf_alloc_name_lengths(void){return pcc_perf_alloc_whole_view()?name_length:0;}
const void*pcc_perf_alloc_names(void){return pcc_perf_alloc_whole_view()?names:0;}
uint64_t pcc_perf_alloc_names_size(void){return pcc_perf_alloc_whole_view()?__atomic_load_n(&name_used,__ATOMIC_ACQUIRE):0;}
const void*pcc_perf_tuple_sites(void){return pcc_perf_alloc_whole_view()?sites:0;}
uint64_t pcc_perf_tuple_sites_size(void){return sizeof(sites);}
const void*pcc_perf_tuple_arity_success(void){return pcc_perf_alloc_whole_view()?tuple_arity_success:0;}
const void*pcc_perf_tuple_arity_failure(void){return pcc_perf_alloc_whole_view()?tuple_arity_failure:0;}

const void*pcc_perf_string_sites(void){return pcc_perf_alloc_whole_view()?string_sites:0;}
uint64_t pcc_perf_string_sites_size(void){return sizeof(string_sites);}

const void*pcc_perf_alloc_routes(void){return pcc_perf_alloc_whole_view()?route_rows:0;}
const void*pcc_perf_alloc_route_failures(void){return pcc_perf_alloc_whole_view()?route_fail:0;}
const void*pcc_perf_alloc_route_subbins(void){return pcc_perf_alloc_whole_view()?route_sub:0;}
uint64_t pcc_perf_alloc_route_size(void){return sizeof(route_rows)+sizeof(route_fail)+sizeof(route_sub);}

const void*pcc_perf_tuple_owned_root_sites(void){return pcc_perf_alloc_whole_view()?owned_root_sites:0;}
uint64_t pcc_perf_tuple_owned_root_sites_size(void){return sizeof(owned_root_sites);}
