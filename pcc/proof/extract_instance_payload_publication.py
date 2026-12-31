"""Bind tracked-instance payload publication to the actual field transaction."""
import ast
import hashlib
import sys
from pathlib import Path
from pcc.proof import extract
from pcc.proof.extract_primary_side_index import function
from pcc.proof.extract_root_transfer import normalized, validate_bindings
from pcc.proof.extract_gc_scan_boundary import translate as scan
from pcc.proof.extract_class_layout_seal import translate as layout
from pcc.proof.extract_counts_word import translate as counts

ROOT=Path(extract.RUNTIME)
PINS={
 "py_class.py":{
  "py_instance_copy_builtin_payload":"4d5ed8de0ab4a928780c7a01ad09ae8ca645d85e33d5f6a85134fc533469e560",
  "_frozenset_new":"0d1312c5cc53ea519d7fa601347ebd6331c9e67a76992d5994259a1bf6ceec6e",
  "py_instance_new":"46b5b6ad8d46bdc081f1da2133c0c1aa06ed69e7da1b1117a2d33888bd3e9eca",
  "_instance_builtin_payload_slot":"23f75f0d399c037b9c580803c113445170b30c9f1317142d559508d55be84599",
  "_instance_reserved_owner_slot":"32f8a8d4a1b2801251bccfb2d075cebea6fa24e81dcbff78884887c91b2c0021",
 },
 "py_class_builtin_types.py":{
  "_instance_with_payload":"fccc1114b3d0ae15796e573a4b24d6b099024fd2a2d2d3105227c265ba31c2b3",
  "_container_subclass_new":"c71d29bf3ed090f5700c4520505a6c85f7deec09f37f3f28dda0e24f9dbc8fe9",
  "_structseq_body":"13849ab10f364f0d7cd1b68022e471e1c78e5d5c9b509f058b268bf1e8a7304f",
  "_structseq_c_object":"74bf135fe1b5894a41d8f98296b717d3ad0784c6a5521d1544862c242b22da11",
  "_bytearray_new_entry":"3e2ba6c2a12825fd3bac1458ba41a722bb8887cd2af7dec70e96861950dcccbc",
  "_number_new_roots":"0e9771e1afa2f9cdd1d6f343092476c92d5ddf3777a257a291e557f0eb50bbbc",
  "_number_new":"19160e93697f03645b204fd999c75aa8845f944b49f03c7995fed3f32b2d4198",
 },
 "py_class_special.py":{
  "_tuple_new_is_plain":"63fa2713ef63a0af74c43d3515edcf2f97dfad1076d2151461bace916d1e2f22",
  "_tuple_new_plain":"a9959a39fcf6d63c2f4eb004797392eb6b69a612abbbd76ece986ff78203a477",
  "_str_new_body":"24148ebcdf94acdabb75312a119be30d67c584d79ada841698aa36ceebe883d2",
  "_tuple_new_body":"54a313aa2bedac61f5a1914d0e00e89419c1aa4e87778b0c9c800b1e8bb5cf36",
  "py_str_subclass_new":"16e995b5d9b5fcfa45b661181357614535905ca4792a1e93e08e2e5efbba7d9c",
  "py_tuple_subclass_new":"0725248f710addeee8f6950a7874f3aada429b214a198c3e1931f624f12f152e",
  "_special_adopt":"8d5c4f111071a5462fd15c1367ce90d9a2e175560749be82d5b5b0fa048dff14",
 },
 "py_weakref.py":{
  "py_weakref_new_held":"7c33d503c64234a8ba22f9e2cd0b3a476fbfdd425fd1ca7c4435933071923ae2",
  "_weakref_create":"c829d280a81b630ba470a72da40b933d014806f1d1a0d49b8edc69aea0655dfa",
 },
 "py_pickle_copy_runtime.py":{"_copy_instance":"1078846938aac6db1ded67486e445e0879fe3efc8834787898ea0f20ce538e78"},
 "py_obj.py":{
  "pcc_gc_store_field_ptr":"96dffc62aca59ec8499f702be81c03898055aeff2d1a675e3ecda70468046978",
  "_fields_lock_themselves":"94ebe0060e0fcf3b3fad1938ea3420b165fc1d7ddaefb15de57935bb010da020",
  "pcc_gc_counts_alone":"687c1a2456ebe8dbd93ab4f07a46b6d9cb975cd432d846a22db4d7d34f5b85f2",
  "pcc_gc_store_alone":"b08baad3450215b0e6b995cc94368b7687e0996cf7b2b3a7e57749165203e985",
  "_gc0_owner_fast_path":"a6d1a17c05edb6a3e80a0ea7c6c7bb321186d006227363b17d356e1b1d6df48f",
  "_pcc_gc_store_plan_commit_locked":"b0b44869f07ab62ff016a45231edeb5750a95e5a9b6df0d12ad977419cccc567",
  "_pcc_gc_store_plan_finish":"d3519bc9b2c44ad29acf1618c1f5435f9ff2ff74dd58e5df5fea17bff1d9f5e5",
  "pcc_gc_store_ptr_plan_commit_locked":"ad7964b88c187720bc4febfde20b2aefb2f8abf2be3a9a21a35f2384857dd086",
  "pcc_gc_store_ptr_plan_finish":"ebb86c721bac22ff1931966db6a7117deebed6de76a8be05501e30e881ce6426",
 },
 "freestanding_gc_cycle_incremental.py":{
  "_scan":"5cb39f74410fa69270a055aa8611f26d710dcbb0c930318dc62ae3851ac4fcc9",
  "_worker_start":"4471ecac0196676b235f295b76ce1546685a3ad97b0d1454b17909673c1ff6f0",
 },
 "py_class_create.py":{"py_instance_dealloc":"720cc3b05b1cd4269fbf7ee6f636511c844b504e3e321328d1a6fd7273debf1c"},
 "py_gc_backend.py":{"pcc_gc_fix_backend":"23ffec8446df8ad7f37174fc9b530348b9a217bed7e48c35a52c64ea8192a5c8"},
}

def translate(root=ROOT):
    root=Path(root)
    for file,pins in PINS.items():
        tree=ast.parse((root/file).read_text())
        validate_bindings(tree,{n:("function",n) for n in pins})
        for n,digest in pins.items():
            if hashlib.sha256(normalized(function(tree,n)).encode()).hexdigest()!=digest:
                raise ValueError("unsupported instance payload publication: "+n)
    for file in ("py_class.py","py_class_builtin_types.py","py_class_special.py","py_weakref.py"):
        tree=ast.parse((root/file).read_text())
        wanted=normalized(ast.parse('pcc_gc_store_field_ptr = extern("pcc_gc_store_field_ptr", (c_ptr, c_ptr, c_ptr), c_void)').body[0])
        if sum(normalized(n)==wanted for n in tree.body)!=1:
            raise ValueError("unsupported payload field-store ABI")
    # The mode word is monotonic: boot zero and exactly one named store of
    # one under the frozen-policy graph lease. No named reset is admitted.
    mode_writes=[]
    for path in root.glob("*.py"):
        source=path.read_text()
        if "pcc_gc_list_container_mode" not in source:
            continue
        for node in ast.walk(ast.parse(source)):
            if not isinstance(node,ast.Call) or not isinstance(node.func,ast.Name):
                continue
            if node.func.id not in ("define_global_i32","store_i32","atomic_store_i32","atomic_rmw_i32","atomic_cas_i32"):
                continue
            if any(isinstance(n,ast.Constant) and n.value=="pcc_gc_list_container_mode" for n in ast.walk(node)):
                mode_writes.append((path.name,ast.unparse(node)))
    if sorted(mode_writes)!=sorted([
        ("freestanding_gc_state.py","define_global_i32('pcc_gc_list_container_mode', 0)"),
        ("py_gc_backend.py","store_i32(global_addr('pcc_gc_list_container_mode'), 0, 1)"),
    ]):
        raise ValueError("unaccounted field container mode writer")
    # The scan certificate owns the stripe selection and the layout seal
    # certificate the physical field identities. The counts-word certificate
    # owns disabling the sole-thread bypass before a thread can run.
    for filename,translator in (
        ("gc_scan_boundary_source.py",scan),
        ("class_layout_seal_source.py",layout),
        ("counts_word_source.py",counts),
    ):
        expected=(Path(__file__).parent/filename).read_text()
        if translator(root)!=expected:
            raise ValueError("stale payload publication dependency: "+filename)
    return '''"""Completed payload-owner publication at a valid tracked instance slot.

The actual field store's sole-thread success branch is possible only
before another thread can run. A concurrent collector is admitted only
in threaded atomic container mode. A valid user-instance scan holds
the same object stripe; the writer's fast and store-plan branches both
use it. The state projection accounts for an ordinary successful retain
of the new edge, its publication under the lock, and the one displaced
owner's release (terminal/user-code finish after unlocking). Counts of
other owners, object/slot identity, and platform lock exclusion are
premises; arbitrary third-party references and invalid layouts are not
claimed here. The source-bound writer routines cover creation/copy
of builtin payloads; not every instance writer or reader.
"""
from __future__ import annotations
from pcc.proof.runtime import Bool, Nat

def mode_after(frozen:Bool,probe:Bool,mode:Bool)->Bool:
    if frozen:
        return mode
    return mode if probe else True

def writer_route(alone:Bool, shortcut:Bool, containers:Bool, fast:Bool)->Nat:
    if alone and shortcut:
        return 1
    if containers:
        return 2
    return 3

def uses_stripe(r:Nat)->Bool:
    return r==2

def units(present:Bool)->Nat:
    return 1 if present else 0

def total(outside:Nat,slot:Bool,temporary:Bool)->Nat:
    return outside+units(slot)+units(temporary)

def prepared_new(outside:Nat,new:Bool)->Nat:
    return total(outside,False,new)

def published_new(outside:Nat,new:Bool)->Nat:
    return total(outside,new,False)

def before_old(outside:Nat,old:Bool)->Nat:
    return total(outside,old,False)

def displaced_old(outside:Nat,old:Bool)->Nat:
    return total(outside,False,old)

def finished_old(outside:Nat)->Nat:
    return total(outside,False,False)

def prepared_alias(outside:Nat)->Nat:
    return total(outside,True,True)

def finished_alias(outside:Nat)->Nat:
    return total(outside,True,False)
'''
if __name__=="__main__":
    sys.stdout.write(translate())
