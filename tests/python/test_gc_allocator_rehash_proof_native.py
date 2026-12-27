"""Observe an isolated real private hash-table growth with live object slabs."""
import pytest
from tests.python.gc_proof_witness import NATIVE_PROOF_UNAVAILABLE, run_witness
from tests.python.test_gc_primary_side_index_proof_native import SOURCE
from tests.python.test_gc_allocator_hash_probe_proof_native import CHECK

GROW = r'''
extern void pcc_allocator_lock_acquire(void);
extern void pcc_allocator_lock_release(void);
extern int64_t pcc_allocator_granule_grow(int64_t);

#define MAX_OLD 8192
static int64_t old_keys[MAX_OLD];
static void *old_spans[MAX_OLD];
static int64_t predicted_keys[2*MAX_OLD];
static int64_t old_capacity, new_capacity, live_pairs, old_tombstones;

static int check_rehash_locked(void) {
    if (!pcc_thread_owns_stopped_world()) return 0;
    void *old = pcc_allocator_granule_table;
    int64_t cap = 0;
    if (!old) return 0;
    memcpy(&cap,old,8);
    if (cap < 256 || cap > MAX_OLD || (cap & (cap-1))) return 0;
    const char *keys = (const char *)old+64;
    const char *spans = keys+cap*8;
    int64_t live = 0, occupied = 0;
    for (int64_t i=0; i<cap; ++i) {
        int64_t key = 0;
        memcpy(&key,keys+i*8,8);
        if (key != 0) occupied++;
        if (key <= 0) continue;
        void *span = 0;
        memcpy(&span,spans+i*8,8);
        if (!span || pcc_allocator_granule_find_slot((void *)keys,cap,key)!=i) return 0;
        old_keys[live] = key;
        old_spans[live] = span;
        live++;
    }
    if (!live || occupied != pcc_allocator_granule_count || occupied >= cap) return 0;
    /* A sufficient isolated grow under its actual lock: no registration
       occurs between the two snapshots. No stale storage is dereferenced. */
    if (pcc_allocator_granule_grow(cap*2) != 0) return 0;
    void *fresh = pcc_allocator_granule_table;
    int64_t newcap = 0;
    if (!fresh || fresh == old) return 0;
    memcpy(&newcap,fresh,8);
    if (newcap != cap*2 || pcc_allocator_granule_count != live) return 0;
    keys = (const char *)fresh+64;
    spans = keys+newcap*8;
    int64_t found = 0;
    for (int64_t i=0; i<newcap; ++i) {
        int64_t key = 0;
        memcpy(&key,keys+i*8,8);
        if (key < 0) return 0;
        if (key > 0) found++;
    }
    if (found != live) return 0;
    /* Reconstruct placement on a separate zeroed, sufficiently sized key
       array with the actual probe owner, in the observed old physical order.
       Every next key must select a fresh empty destination. Compare against
       the final production table (never change production storage). */
    for (int64_t i=0; i<newcap; ++i) predicted_keys[i]=0;
    for (int64_t j=0; j<live; ++j) {
        int64_t next=pcc_allocator_granule_find_slot(predicted_keys,newcap,old_keys[j]);
        if (next>=0 || next < -newcap) return 0;
        int64_t expected_slot=-next-1;
        if (predicted_keys[expected_slot]!=0) return 0;
        predicted_keys[expected_slot]=old_keys[j];
        int64_t slot=pcc_allocator_granule_find_slot((void *)keys,newcap,old_keys[j]);
        if (slot != expected_slot || slot < 0 || slot >= newcap) return 0;
        int64_t key = 0;
        void *owner = 0;
        memcpy(&key,keys+slot*8,8);
        memcpy(&owner,spans+slot*8,8);
        if (key != old_keys[j] || owner != old_spans[j]) return 0;
        old_spans[j]=NULL;
    }
    for (int64_t i=0; i<newcap; ++i) {
        int64_t key=0;
        memcpy(&key,keys+i*8,8);
        if (key!=predicted_keys[i]) return 0;
    }
    /* Only successful real growth is reported; native tombstone purging is
       not claimed unless the original snapshot actually contained one. */
    old_capacity=cap; new_capacity=newcap; live_pairs=live;
    old_tombstones=occupied-live;
    return pcc_allocator_granule_table == fresh;
}

static int check_rehash(void) {
    pcc_allocator_lock_acquire();
    int ok = check_rehash_locked();
    pcc_allocator_lock_release();
    return ok;
}
'''


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=NATIVE_PROOF_UNAVAILABLE)
def test_isolated_actual_growth_preserves_all_live_pairs(tmp_path, pcc_runtime_archive):
    entry, release = "static PyObject *entry(", "\nrelease_view:"
    assert SOURCE.count(entry)==SOURCE.count(release)==1
    program = SOURCE.replace(entry,CHECK+GROW+"\n"+entry).replace(
        release,'''
    if (!check_hash_pages(roots[0]) || !check_hash_pages(roots[1]) ||
        !check_hash_pages(roots[2]) || !check_rehash() ||
        !check_hash_pages(roots[0]) || !check_hash_pages(roots[1]) ||
        !check_hash_pages(roots[2])) { status = 26; goto release_view; }
'''+release).replace('printf("side-index-materialized-ok\\n");',
        'printf("allocator-rehash-live-pairs-ok %lld %lld %lld %lld\\n",'
        ' (long long)old_capacity,(long long)new_capacity,(long long)live_pairs,(long long)old_tombstones);')
    result = run_witness(tmp_path,"allocator-rehash-live-pairs",program,pcc_runtime_archive)
    marker, old, new, live, tombstones = result.decode().strip().split()
    assert marker == "allocator-rehash-live-pairs-ok"
    old, new, live, tombstones = map(int,(old,new,live,tombstones))
    assert new == 2*old and 0 < live <= old and 0 <= tombstones < old-live
    print(result.decode().strip())
