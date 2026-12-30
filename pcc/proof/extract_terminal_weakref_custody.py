"""Bind terminal weakref callback custody and the concurrent graph reader."""
import ast
import hashlib
import sys
from pathlib import Path
from pcc.proof import extract
from pcc.proof.extract_primary_side_index import function
from pcc.proof.extract_root_transfer import normalized, validate_bindings
from pcc.proof.extract_lock_handoff import translate as lock_source
from pcc.frontends.python.codegen.freestanding_abi_constants import ABI_CONSTANTS

ROOT = Path(extract.RUNTIME)
PINS = {'py_weakref.py': {'_stands_for': '5472676139edaf78c13493c6c5899762792863571893c23b1a457d0cc272bcc0',
                   '_weakref_create': 'c829d280a81b630ba470a72da40b933d014806f1d1a0d49b8edc69aea0655dfa',
                   '_callback_can_run': '6dd067f9b9e0043a80bb21c92ec00817265b1f4e7672ad64fa86fb5029cf2419',
                   '_queue_callback_hold': 'c3aa1dbeefb78ee533d592356024622a3863a0c3aa884cf2720931f29766e2c2',
                   '_detach_terminal_callbacks': '450cf18243e7a34e2c94e1c64bb38faf1b6b6560e7bfab4c1b51480a3d7f8231',
                   '_weakref_run_callback': '012d70c8c84deb183ec92567c8d3017929b7f31f74224e3d15ae2f4360ad3c86',
                   '_run_callback_queue': '3b9734ab8ba4b09c33b78bf5a7e7c6e06e97b30974eae818e9983216e48d5081',
                   '_drop_callback_queue': '71ac8c1e0777e36f9859a91ef44750355aeaa56cb2d38b1a1baf28aae795ff17',
                   '_weakref_invalidate_gc0_target': 'f6c5add0bb36bb2bca23f6d8a068e0a75932ddee9da3ddb49a1dadcebfa81dc5',
                   'py_weakref_callback': 'dd6e64a9c4ad931d7fff2c93658f5845ec52ade8adae774e2417850a307dc508',
                   '_gc0_hold_target_callbacks': 'adc60448988a4d56e15c8e3e66946d4121d91cb44123e70a694a139c82545fa0',
                   '_gc0_hold_entry_callbacks': 'af9fe8f6b6f37663cbae8bb0b61bed92a06b9d0b293605ae504ee5a39a0fe667',
                   '_gc0_clear_target': 'b1e111df42fc58f51f8522bbd670798f6fc2a9effb7d6022c34523db90496fe2',
                   '_gc0_clear_entries': '84e2807e57ff5d072d16c3da5ae7df1b9fd98bfb60fe5e1439cab95bf8af1ab9'},
 'freestanding_gc_cycle_incremental.py': {'_concurrent_batch': 'b36a7193dcc00302fd72851956bc310fe27e586a5c3ab25dbebdc29b522795d2',
                                          '_advance': '350d4fc3c6efddf2d9553b2a20ac883fecce40764be27bf98235ec69b025c52f',
                                          '_scan': '5bf92a8d1f36f5df6e9205c9d17794205765650f13859addef21983237311304',
                                          '_scan_requires_stop': '4b99c3e4babbfe38f610d5f75577a08a3135be13de1a934384092938dba5857c',
                                          '_subtract_slot': '5d9e158f28e679247e3aea8f412d6b38dbd7c17ec361b3c5e7135eb356b3ca0c',
                                          '_mark_slot': '388451397075e0710c2167be4f15c1ffe1d85e261106da0ee34aba7f75b5f0fc',
                                          '_group_slot': '855ae6b5cc43f154208c369cb84fbcf8814dfaf401dd1afb9e16a5227e1c398f',
                                          '_subtract': 'cc280dde1ddb4f6c656cec693972113e184886c7688ec64e2d814c12273537af',
                                          '_mark': '0a1320775daf947ccfcea37f1b3f0edc64414f18c5f7b59e584ea82a1caf35a5',
                                          '_group': 'bb81ec4335dca018509b886c92cf3cb6442ea6cba46c550590b79eba0373dce4'},
 'freestanding_gc_object_slots.py': {'pcc_gc_visit_object_slots_slice': '3e44b6721a0d0343f9cb55d59aa913ef76207f81fa34f7d965a410507fd1267f'},
 'freestanding_gc_root_operations.py': {'pcc_gc_take_slot': '3fe3b0b0e8ed4bc8a3447f4746826b56cdaed67f511ee8124756b1ef3809ca29'},
 'py_obj.py': {'pcc_gc_load_ptr': 'b1761e545ba93cce39b8bf47cf1234fd5cbf8e67521da42678adbb16fb40ad27',
               'pcc_gc_store_ptr': '6acb125c44804a62ed807fc328596e7ed6545c92c005d666433e7db02fd5bb7b'},
 'freestanding_runtime_high_substrate.py': {'pcc_py_gc_minor_graph_lock': 'e9ad513627885e7b5f052cf08e4fb24c3c264d3b5281f4d7ae196175dec00fc8',
                                            'pcc_py_gc_minor_graph_unlock': '7982b49cd6b55ca67fe077ab5613f84103673fc73dc798a7f68ae028c5035f16'}}

BINDINGS = {'py_weakref.py': {'_WEAKREF_CALLBACK': '4e1187173c0d2656fa4d925ad6fd0cad5b45f373d16a77c45c09bba346fbad50',
                   '_WEAKREF_TARGET': '76e928456ce665c63bd1c64016daff37e4b29f97ff33d1e27e6281847dad77de',
                   '_WEAKREF_OWNER': '0de17e9e2bfc09bca75e7a275d9015c1064a653127f62fea5069379f8d4e0fb3',
                   '_PENDING_WEAK_NEXT': '05e6fb60aa2ea26cf958eaddcfe14fb2e443c22e0dda911a546b79d958b9ca19',
                   '_PENDING_WEAK_ROOT': '0c70b32a58795c83198489c040486768d4d35db11365e0983aebbe07f1b77827',
                   '_PENDING_WEAK_REF': 'af48675253771d434dc6e25421b9c04f84b830ea74b25e66c3cd9d6cbfcb1406',
                   '_PENDING_WEAK_CALLBACK': '067ec7cc798c9d33c125a4556ebe0cd8bf4177f800255f0852c419d1df9e6019',
                   '_PENDING_WEAK_BYTES': '0e3b5cf7bc9bc40d1d4ad53a6d32be0871add1215158a4e42128d8f8dc537d64',
                   'pcc_gc_load_ptr': '64f4f9ba78ad3c513c40aa08559818e83d5ddddd95761fce8e616b803705dfcf',
                   'pcc_gc_take_slot': '07a03d8ff8e7894fcd9a4b5273005c3a7ceb63ebee638777bdd97ff8293670a6',
                   'pcc_py_gc_minor_graph_lock': 'e6c2a060bfaf7e125b8282f7bb03f6688b6aac34bf0fe260f53c4caa98819d23',
                   'pcc_py_gc_minor_graph_unlock': 'c621f2d98f7695cc64bf4426fdf010d39dc31b0ec908a4b507c700c44282ce55',
                   'py_incref': '3f162fbfec3e287f7c1897f0de51cf2d344879479ded193068cea8bac29e58db',
                   'py_decref': '1f3a1c967860f9173d02f4e40f5e5abade6bff4772addf955fbaa75758bff617'},
 'freestanding_gc_cycle_incremental.py': {'pcc_gc_load_ptr': '64f4f9ba78ad3c513c40aa08559818e83d5ddddd95761fce8e616b803705dfcf',
                                          'pcc_gc_visit_object_slots_slice': '730d624a1670a776e188bd0091b892caccd1b0429949e5cdb3f57243cf1624b1',
                                          'pcc_py_gc_minor_graph_lock': 'e6c2a060bfaf7e125b8282f7bb03f6688b6aac34bf0fe260f53c4caa98819d23',
                                          'pcc_py_gc_minor_graph_unlock': 'c621f2d98f7695cc64bf4426fdf010d39dc31b0ec908a4b507c700c44282ce55'},
 'freestanding_runtime_high_substrate.py': {'pcc_thread_graph_lock_acquire_for': '0f3c5e6e2a449fecba6dc611d425f300d2ccbeb4a4eb31dd8f72c22377140415',
                                            'pcc_thread_graph_lock_release': '7072fc0d3afbcf47328f2cada37fc52f1afd5c34e785b6697f2991f28b2f1a58'}}

def translate(root=ROOT):
    lock_source(root)
    if ABI_CONSTANTS["object.type.weakref"] != 21 or ABI_CONSTANTS["object.header.type_tag_offset"] != 8:
        raise ValueError("changed weakref layout ABI")
    for file, hashes in PINS.items():
        tree=ast.parse((Path(root)/file).read_text())
        validate_bindings(tree,{name:("function",name) for name in hashes})
        for name,digest in BINDINGS.get(file,{}).items():
            found=[x for x in tree.body if
                (isinstance(x,ast.Assign) and any(isinstance(t,ast.Name) and t.id==name for t in x.targets))
                or (isinstance(x,ast.AnnAssign) and isinstance(x.target,ast.Name) and x.target.id==name)]
            if len(found)!=1 or hashlib.sha256(normalized(found[0]).encode()).hexdigest()!=digest:
                raise ValueError("unsupported weakref custody binding: "+name)
        for name,digest in hashes.items():
            if hashlib.sha256(normalized(function(tree,name)).encode()).hexdigest()!=digest:
                raise ValueError("unsupported weakref custody source: "+name)
    return r'''
"""Terminal callback ticket projection.

The actual terminal queue first allocates all rows and retains the weakref
(or its wrapper). Under the graph lock target clearing precedes transfer
of each distinct nonnull callback from the owning field to its fresh row.
The terminal branch invokes the callback without a second retain, keeps
the row until calls finish, then releases callback and weakref exactly
once. Normal callback code cannot access the private native row.
The concurrent batch holds the very same graph lock for slot reads. Live
distinct weakref identities, complete/disjoint directory rows, private
row storage, valid counts, and successful queue creation are premises.
Cyclic callbacks and arbitrary user effects on unrelated owners are not
modeled by these terminal transitions. Only the fresh Prepared -> Taken
-> Called -> Released sequence is projected; the total definitions on
other states do not specify an additional runtime detachment or call.
"""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.runtime import Data, Nat, Bool

class Ticket(Data):
    pass

@dataclass(frozen=True)
class Prepared(Ticket):
    pass

@dataclass(frozen=True)
class Taken(Ticket):
    pass

@dataclass(frozen=True)
class Called(Ticket):
    pass

@dataclass(frozen=True)
class Released(Ticket):
    pass

def detach(t:Ticket)->Ticket:
    match t:
        case Prepared(): return Taken()
        case _: return t

def invoke(t:Ticket)->Ticket:
    match t:
        case Taken(): return Called()
        case _: return t

def finish(t:Ticket)->Ticket:
    match t:
        case Called(): return Released()
        case _: return t

def field(t:Ticket)->Nat:
    match t:
        case Prepared(): return 1
        case _: return 0

def queue(t:Ticket)->Nat:
    match t:
        case Taken(): return 1
        case Called(): return 1
        case _: return 0

def debit(t:Ticket)->Nat:
    match t:
        case Released(): return 1
        case _: return 0

def total(t:Ticket)->Nat:
    return field(t)+queue(t)+debit(t)

def hold(t:Ticket)->Nat:
    match t:
        case Released(): return 0
        case _: return 1

def prepare(n:Nat)->list[Ticket]:
    match n:
        case 0: return []
        case _: return [Prepared(),*prepare(n-1)]

def detach_all(rows:list[Ticket])->list[Ticket]:
    match rows:
        case []: return []
        case [first,*rest]: return [detach(first),*detach_all(rest)]

def invoke_all(rows:list[Ticket])->list[Ticket]:
    match rows:
        case []: return []
        case [first,*rest]: return [invoke(first),*invoke_all(rest)]

def release_all(rows:list[Ticket])->list[Ticket]:
    match rows:
        case []: return []
        case [first,*rest]: return [finish(first),*release_all(rest)]

def fields(rows:list[Ticket])->Nat:
    match rows:
        case []: return 0
        case [first,*rest]: return field(first)+fields(rest)

def queues(rows:list[Ticket])->Nat:
    match rows:
        case []: return 0
        case [first,*rest]: return queue(first)+queues(rest)

def holds(rows:list[Ticket])->Nat:
    match rows:
        case []: return 0
        case [first,*rest]: return hold(first)+holds(rest)

def debits(rows:list[Ticket])->Nat:
    match rows:
        case []: return 0
        case [first,*rest]: return debit(first)+debits(rest)
'''

if __name__=='__main__':
    sys.stdout.write(translate())
