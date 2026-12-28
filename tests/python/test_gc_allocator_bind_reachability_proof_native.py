"""Observe resident probe chains before and after ordinary tuple registration."""
import pytest

from tests.python.gc_proof_witness import NATIVE_PROOF_UNAVAILABLE, run_witness
from tests.python.test_gc_allocator_reserve_proof_native import SOURCE


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=NATIVE_PROOF_UNAVAILABLE)
def test_same_table_registration_preserves_resident_lookup_slots(tmp_path, pcc_runtime_archive):
    declaration = "extern int64_t pcc_allocator_granule_count;"
    observe = "            if (key!=0) occupied++;"
    finish = "    ok=ok && occupied==count && count<=cap/2;"
    output = '    printf("allocator-reserve-batch-ok'
    for fragment in (declaration, observe, finish, output):
        assert SOURCE.count(fragment) == 1
    # Snapshot only the current locked allocator table. Compare physical slots
    # only when capacity is unchanged; no old table pointer is retained.
    program = SOURCE.replace(declaration, declaration + """
extern int64_t pcc_allocator_granule_find_slot(void *, int64_t, int64_t);
static int64_t prior_cap, prior_count, stable_growth, resident_checks;
static int64_t prior_keys[16384];""").replace(observe, observe + """
            if (key>0 && pcc_allocator_granule_find_slot((void *)keys,cap,key)!=i) ok=0;
            if (prior_cap==cap && prior_keys[i]>0) {
                if (key!=prior_keys[i]) ok=0;
                resident_checks++;
            }
            prior_keys[i]=key;""").replace(finish, finish + """
    if (table && ok) {
        if (prior_cap==cap && count>prior_count) stable_growth++;
        prior_cap=cap; prior_count=count;
    }""").replace(output, '''    if (!stable_growth || !resident_checks) return 21;
    printf("allocator-bind-reachability %lld %lld\\n", (long long)stable_growth, (long long)resident_checks);
''' + output)
    result = run_witness(tmp_path, "allocator-bind-reachability", program, pcc_runtime_archive)
    reach, reserve = result.decode().strip().splitlines()
    marker, stable, residents = reach.split()
    assert marker == "allocator-bind-reachability"
    assert int(stable) > 0 and int(residents) > 0
    marker, first, old_count, last, count, grows, changes = reserve.split()
    assert marker == "allocator-reserve-batch-ok"
    assert int(last) == int(first) * 2**int(grows)
    assert int(count) >= int(old_count)+16 and int(changes)>0
    print(result.decode().strip())
