"""Observe the actual hash census bindings for ordinary rooted objects."""
import pytest

from tests.python.gc_proof_witness import NATIVE_PROOF_UNAVAILABLE, run_witness
from tests.python.test_gc_primary_side_index_proof_native import SOURCE

CHECK = r'''
#include <string.h>
extern void *pcc_allocator_granule_table;
extern int64_t pcc_allocator_granule_count;
extern int64_t pcc_allocator_granule_find_slot(void *, int64_t, int64_t);
extern void *pcc_allocator_granule_exact_object_span(void *);

static int check_hash_pages(PyObject *obj) {
    void *span = pcc_allocator_granule_exact_object_span(obj);
    if (!span || !pcc_thread_owns_stopped_world()) return 0;
    int64_t kind = 0, cap = 0;
    void *base = 0;
    memcpy(&kind, span, sizeof(kind));
    memcpy(&base, (const char *)span+16, sizeof(base));
    void *table = pcc_allocator_granule_table;
    if (!table || kind != 1 || !base || ((uintptr_t)base & 4095)) return 0;
    memcpy(&cap, table, sizeof(cap));
    if (cap < 256 || cap > 1048576 || (cap & (cap-1))) return 0;
    const char *keys = (const char *)table+64;
    const char *spans = keys+cap*8;
    uint64_t first = (uintptr_t)base>>12;
    uint64_t objkey = (uintptr_t)obj>>12;
    if (!first || objkey < first || objkey-first >= 16) return 0;
    int seen[16] = {0};
    int64_t occupied = 0;
    for (int64_t i=0; i<cap; ++i) {
        int64_t key = 0;
        memcpy(&key, keys+i*8, 8);
        if (key != 0) occupied++;
        if (key <= 0 || (uint64_t)key < first || (uint64_t)key-first >= 16) continue;
        void *owner = 0;
        memcpy(&owner, spans+i*8, 8);
        if (owner != span || pcc_allocator_granule_find_slot((void *)keys,cap,key) != i)
            return 0;
        seen[(uint64_t)key-first]++;
    }
    if (occupied != pcc_allocator_granule_count || occupied >= cap) return 0;
    for (int i=0; i<16; ++i) if (seen[i] != 1) return 0;
    return pcc_allocator_granule_table == table;
}
'''


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=NATIVE_PROOF_UNAVAILABLE)
def test_hash_owns_each_actual_slab_page_once(tmp_path, pcc_runtime_archive):
    entry = "static PyObject *entry("
    release = "\nrelease_view:"
    assert SOURCE.count(entry)==SOURCE.count(release)==1
    program = SOURCE.replace(entry,CHECK+"\n"+entry).replace(
        release,'''
    if (!check_hash_pages(roots[0]) || !check_hash_pages(roots[1]) ||
        !check_hash_pages(roots[2]) ||
        /* py_tuple_new(0) is the immortal static empty tuple, not a slab. */
        pcc_allocator_granule_exact_object_span(roots[3])) {
        status = 26; goto release_view;
    }
'''+release).replace("side-index-materialized-ok","allocator-hash-pages-ok")
    assert run_witness(tmp_path,"allocator-hash-pages",program,pcc_runtime_archive)==b"allocator-hash-pages-ok\n"
