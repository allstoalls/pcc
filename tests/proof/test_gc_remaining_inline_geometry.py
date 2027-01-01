"""Compare the actual bounded visitor against every remaining inline formula."""
from pathlib import Path
import subprocess
import sys
import pytest
from pcc.proof import extract_core_slot_slices
from pcc.frontends.python.codegen.freestanding_abi_constants import ABI_CONSTANTS as ABI
from tests.python.runtime_body_model import load_functions

PROOF=Path(extract_core_slot_slices.__file__).parent
SOURCE=Path(extract_core_slot_slices.SOURCE)

CASES=[
    ("func",0,0,[24,32,64,80,88]),
    ("iter",0,0,[16]),
    ("iter",ABI["object.iter.watching_flags"],0,[16,32]),
    ("gen",0,32,[24,48]),
    ("gen",ABI["object.gen.inline_frame_flag"],0,[24,48]),
    ("gen",ABI["object.gen.inline_frame_flag"],17,[24,48]+[72+8*i for i in range(17)]),
    ("coroutine",0,0,[32,40,48]),
    ("task",0,0,[16,24,32]),
    ("virtual_thread",0,0,[16,24,72,112,136,144,168]),
    ("exc",0,0,[16,24,32,40,64,72,80]),
    ("property",0,0,[16,24,32,40]),
    ("classmethod",0,0,[16]),
    ("staticmethod",0,0,[16]),
    ("memoryview",0,0,[16]),
    ("managed_buffer",0,0,[16]),
    ("file",0,0,[56,64,72]),
    ("thread",0,0,[24,32,40]),
]


@pytest.mark.parametrize("type_name,flags,length,expected",CASES)
def test_actual_inline_ordinal_geometry(type_name,flags,length,expected):
    owner=1000;state=2000;visitor=3000
    words={(owner,ABI["object.header.type_tag_offset"]):ABI[f"object.type.{type_name}"],
           (owner,ABI["object.header.flags_offset"]):flags,
           (owner,ABI["object.gen.inline_length_offset"]):length}
    actual=[]
    env=dict(abi_constant=ABI.__getitem__,ptr_is_null=lambda p:int(p==0),is_tagged_int=lambda p:0,
             load_i32=lambda p,o:words.get((p,o),0),load_i64=lambda p,o:words.get((p,o),0),
             store_i64=lambda p,o,v:words.__setitem__((p,o),v),
             _has_no_pointer_slots=lambda o:0,pcc_capi_is_cext_type_tag=lambda tag:0,
             _visit_slot=lambda b,o,r,v,c:actual.append((b,o,r)))
    load_functions(SOURCE,{"pcc_gc_visit_object_slots_slice"},env,local_helpers=False)
    for width in (1,2,3,128):
        actual.clear()
        cursor=0
        while cursor>=0:
            assert env["pcc_gc_visit_object_slots_slice"](owner,cursor,width,visitor,0,state)==1
            cursor=words[state,0]
        assert actual==[(owner,off,1) for off in expected]
        assert len(set(actual))==len(expected)


def test_remaining_inline_source_projection():
    assert extract_core_slot_slices.translate()==(PROOF/"core_slot_slices_source.py").read_text()
    for name,val in {
        "object.gen.inline_items_offset":72,"object.virtual_thread.channel_owner_a_offset":136,
        "object.virtual_thread.channel_owner_b_offset":144,"object.virtual_thread.channel_value_offset":168,
        "object.property.fget_offset":16,"object.property.fset_offset":24,"object.property.fdel_offset":32,
        "object.property.doc_offset":40,"object.classmethod.func_offset":16,"object.staticmethod.func_offset":16,
    }.items():
        assert ABI[name]==val


def test_independent_remaining_inline_geometry(tmp_path):
    cert=tmp_path/"remaining-inline-geometry.cert"
    for command in (["-m","pcc.proof","export",str(cert),str(PROOF/"gc_remaining_inline_geometry.py")],
                    ["-m","pcc.proof.recheck",str(cert)]):
        result=subprocess.run([sys.executable,*command],capture_output=True,text=True,timeout=1200)
        assert result.returncode==0,(result.stdout,result.stderr)
