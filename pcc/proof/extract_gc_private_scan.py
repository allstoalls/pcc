"""Bind private frame scan admission to actual construction and mutation."""
from pathlib import Path
import ast
import hashlib
import sys

from pcc.proof import extract
from pcc.proof.extract_root_transfer import normalized, validate_bindings
from pcc.proof.extract_primary_side_index import function
from pcc.proof import extract_gc_cext_stop_resume as resume

ROOT=Path(extract.RUNTIME)
PINS={'py_gen.py': {'_frame_list_raw': '6a0ed38f702f0ff855b5363a85e0205be75f0a0c364846e070841cc162902a22',
               'py_gen_frame_new': '987ba9e84c0a6d8f2b20e2851d4b5a0cd21b457988d7c0e9506404c1e4989419',
               'py_gen_frame_get': '9730fd9a5876960dab8a6f633a34b0e8a2d7a0c022bbc71be8d5fa4385194a16',
               'py_gen_frame_take': '7fc580b4b405be9d184dc8b73ec75afa0d5802fb2355af9cfddb8c04a2462c58',
               'py_gen_frame_set': '6a0ec3f303b6bad2c33cb36d72bb6637d7b307029117875fdcf9d0876aa06a2b',
               'py_gen_frame_save': 'e56df753204770652819525a3d29bc77958da16e618390450d628b295b182dde',
               'py_gen_frame_move': 'f022e63ad0de52a57cae20e7a411f16b54b254b6905efaabe58c78b3ab60562b',
               'py_gen_frame_take_group': '6f7178c4142d8a5b21ca71911b70dc751370731c4417e499e0c5f3ba9f0012c7',
               'py_gen_frame_clear_group': '53661f2961f3853f9d767dc9743674bae994398fe2a82007e97c041f196e3d99',
               '_set_send_value': '87329e49dae814ee2b512a0e2f96e5571765424679add6b5ba1c2ca47384a796'},
 'py_coroutine.py': {'py_continuation_set_slot': 'c9687b092c6cb57e00ebcf11d6e24d8ebf254f725563c8c876d9ea329410b59b',
                     'py_continuation_unmount': '22128d409505e471d1a48dca7973b4d2487d4d7bd9878a47811f9ed4fab57e11',
                     'py_coroutine_run': '78ffbdf89c103f888f4e6c1f1e07b1e27345cca74aaa3af6a2a16e8aa3e81b24',
                     'py_task_set_result': 'df22daf6717552649f3c7d0f2520799f90f928b7655c6324376e44e283c4afff',
                     'py_task_set_waiter': '6787fad8feae9223c83769370ee04d46a16388f107d6ea2115b06eb913dcd924'},
 'py_obj.py': {'pcc_gc_alloc': '2bdc192445d2677b70a9759a246a656b8d8e93667a00548c0e5f9f9fa54d19df',
               'pcc_gc_store_ptr': '6acb125c44804a62ed807fc328596e7ed6545c92c005d666433e7db02fd5bb7b'},
 'freestanding_allocator.py': {'pcc_allocator_alloc_live_alone': '2a9217189ef93714eec6f3560184b95fcb2686d562809db7aa74e2cbbc7e37d1'},
 'freestanding_gc_tracking.py': {'py_gc_track': 'af0b383ab220d734447e6593eb4cb8a38476ccd2ebcfb32299c755ea0a9f42a5',
                                 'py_gc_untrack': '7760cdb822d89c92ad1073737410585cfaf172cf43974e522f4b3f185e580fae',
                                 '_release_tracked_view': '5507b596046203f058eaa4c2a4dccfcc5a9b37ef19bef4622e4013f97da76605',
                                 'pcc_gc_tracking_enter_flag_mode': 'a8ba2868fe71d37cc938aaf268c2677f06a5042c855e48c806fb26d5a300b5fa'},
 'freestanding_gc_backend0_incremental.py': {'_scan_requires_stop': '2d2babf8182b4e255662a91c1ee2a829d1fa6f741191a8a853767a6cc401e655',
                                             '_scan': '6b58cc6d3913e7b25cf60f557663b96ee395d3503d28e1cd49c27c3f25c6da1b',
                                             '_stop': '8706f888b12ab68399054a32c662f3c5238760cd5f6c704b356f24f7ed4b720a',
                                             '_concurrent_batch': '977104aa55c4fd4a51cd7d471a40cdcb68b3db9e79b05dd6a1bf008545c6563b',
                                             '_demote': '2923cf54aa396d3cfc9f3f9bbd90c6b7c9c00680203d44b146e3d61e22ce4cab'},
 'freestanding_gc_object_slots.py': {'pcc_gc_visit_object_slots_slice': '35c78f6176c56301a2b662ea12d01184d478e322befd988a7bea96ef820d6296'}}

def translate(root=ROOT):
    root=Path(root)
    for file, pins in PINS.items():
        tree=ast.parse((root/file).read_text())
        validate_bindings(tree,{name:("function",name) for name in pins})
        for name,wanted in pins.items():
            if hashlib.sha256(normalized(function(tree,name)).encode()).hexdigest()!=wanted:
                raise ValueError("unsupported private scan source: "+name)
    flag=ast.parse((root/"py_abi_constants.py").read_text())
    expected={"PY_FLAG_LIST_GENERATOR_FRAME":4194304,"PY_TYPE_LIST":5,
              "PY_TYPE_GEN":15,"PY_TYPE_COROUTINE":20,"PY_TYPE_TASK":28,
              "PY_TYPE_CONTINUATION":29}
    for name,value in expected.items():
        wanted=normalized(ast.parse(f"{name} = {value}").body[0])
        if sum(normalized(node)==wanted for node in flag.body)!=1:
            raise ValueError("unsupported private scan flag/type: "+name)
    # The generated ABI is part of the same source binding. The compiler
    # uses the generated mapping for _scan_requires_stop.
    from pcc.frontends.python.codegen.freestanding_abi_constants import ABI_CONSTANTS
    if ABI_CONSTANTS["object.list.generator_frame_flag"]!=4194304:
        raise ValueError("unsupported private scan ABI flag")
    for name,value in (("list",5),("gen",15),("coroutine",20),("task",28),("continuation",29)):
        if ABI_CONSTANTS["object.type."+name]!=value:
            raise ValueError("unsupported private scan ABI tag")
    resume.translate(root/"freestanding_gc_backend0_incremental.py")
    return '''"""Completed private-slot admission and cursor projection.

A successful retained concurrent scan still is not ownership of the
mutable slot. The classified families return the existing stopped sentinel.
The LIST flag is type-specific and set by the private frame constructor;
unmarked lists use the ordinary synchronized list entry. Object/flag
identity, a successful stop and the existing exact disposition proof are
premises. The Done value below is only the absence of a request in this
projection, not a completed physical visit. No statement about other
object families is made here.
"""
from __future__ import annotations
from pcc.proof.runtime import Bool, Nat
from pcc.proof.gc_cext_stop_resume_source import NeedStop, Done, ScanResult

def private_list(tag: Nat, flag: Bool) -> Bool:
    return tag == 5 and flag

def requires_stop(tag: Nat, flag: Bool, cext: Bool) -> Bool:
    return cext or tag == 15 or tag == 20 or tag == 28 or tag == 29 or private_list(tag, flag)

def stopped_request(tag:Nat,flag:Bool,cext:Bool,concurrent:Bool,live:Bool)->Bool:
    return concurrent and live and requires_stop(tag,flag,cext)

def request_projection(tag:Nat,flag:Bool,cext:Bool,concurrent:Bool,live:Bool)->ScanResult:
    return NeedStop() if stopped_request(tag,flag,cext,concurrent,live) else Done()
'''

if __name__=="__main__":
    sys.stdout.write(translate())
