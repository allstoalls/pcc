"""Four real live containers have separate physical reference words."""
import pytest
from tests.python.gc_proof_witness import NATIVE_PROOF_UNAVAILABLE,run_witness
from tests.python.test_gc_core_slot_slices_native import PROGRAM


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=NATIVE_PROOF_UNAVAILABLE)
def test_distinct_owned_addresses_across_core_containers(tmp_path,pcc_runtime_archive):
    declaration="static PyObject *cycle(void) {"
    assert PROGRAM.count(declaration)==1
    program=PROGRAM.replace(declaration,r'''
static uintptr_t all_addresses[256];
static int address_count;
static int add_addresses(struct Trace *t) {
    for(int i=0;i<t->count;++i) {
        uintptr_t here=(uintptr_t)t->addr[i];
        if(!here || here>UINTPTR_MAX-7 || address_count>=256) return 0;
        for(int j=0;j<address_count;++j) {
            uintptr_t old=all_addresses[j];
            if((old>here?old-here:here-old)<8)return 0;
        }
        all_addresses[address_count++]=here;
    }
    return 1;
}
'''+declaration)
    for code in (3,4,5,6):
        marker=f"return {code};"
        assert program.count(marker)==1
        program=program.replace(marker,marker+f" if(!add_addresses(&t))return {20+code};")
    program=program.replace("    py_decref(a);py_decref(b);py_decref(c);py_decref(d);",
        "    if(address_count!=7)return 30;\n    py_decref(a);py_decref(b);py_decref(c);py_decref(d);")
    result=run_witness(tmp_path,"core-owned-addresses",program,pcc_runtime_archive)
    assert b"deleted cycle 1 then remaining 3" in result
