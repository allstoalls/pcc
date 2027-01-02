"""Exact currently nonmoving weak target write/routing subset."""
import ast
import hashlib
from pathlib import Path
from pcc.proof import extract
from pcc.proof.extract_primary_side_index import function
from pcc.proof.extract_root_transfer import normalized,validate_bindings

ROOT=Path(extract.RUNTIME)
PINS={
 '_weakref_create':'c829d280a81b630ba470a72da40b933d014806f1d1a0d49b8edc69aea0655dfa',
 'py_weakref_call':'dab45fadcf837c8d8c87989f7eb473a6c3cbd7694abb40c2e9bc32534228edc7',
 '_retarget_weak':'24ec4bc8ee959edcd5848054f63d5aed553bccec9aa67978093efd8bc6e01278',
 '_link_main':'0d1b5c674334d948214131a3b9cb0753ed69c46fc7c325531e0864c740741938',
 '_link_main_raw':'25e8f4bceffdf7f7f51123dcb6b168b5e56b7cec3b69a14fea6f73ddc84c51a8',
 '_link_late':'b3633a91001166596c3b6eda179d225340fcf9447ce6acabfaa33dfe2571b548',
 '_link_late_raw':'3d33952ea69a6987a9ae52efc32ef08f5f99dd2bd8cb7b4c379b9c796e012e65',
 '_open_late_window':'9e2d30deba94cce06d8cd1cd5dfbd2b51ce9a759ddf218508b6ac21fd6530a74',
 '_close_late_window':'813628897ba5ad492ff475f23727f399bad4098ed60fbd6a5213af29836940f7',
 '_restore_late_refs':'1b018b6ce029f96e2a14e4231f7fa9b93deae303fab6405b63241464628e0ff4',
 'py_weakref_queue_gc0_candidates':'c41f8feae79f5fb66dfd78f6db2760f9e657db70631e925c7b94973ef4de0e07',
 'py_weakref_queue_gc0_batch':'2144ff10904b2f16ac20a699f3c12761bade480ae80b6c3342be82ae7ddd66ab',
 '_gc0_clear_target':'b1e111df42fc58f51f8522bbd670798f6fc2a9effb7d6022c34523db90496fe2',
 '_gc0_clear_entries':'84e2807e57ff5d072d16c3da5ae7df1b9fd98bfb60fe5e1439cab95bf8af1ab9',
 '_clear_gc0_late_targets':'b86f7bbec1ad2dce91508e4a523adbc1e72f528ae1602e105c9a2bef472a50aa',
}


def translate(root=ROOT):
    tree=ast.parse((Path(root)/'py_weakref.py').read_text())
    validate_bindings(tree,{**{name:('function',name) for name in PINS},
        **{name:('pcc.unsafe',name) for name in ('ptr_eq','store_ptr','load_ptr','load_i32','global_addr')}})
    for name,pin in PINS.items():
        if hashlib.sha256(normalized(function(tree,name)).encode()).hexdigest()!=pin:
            raise ValueError('changed weak window route: '+name)
    # The private retarget helper is not exported and the only call is
    # the identity comparison in the pinned actual py_weakref_call.
    refs=[n for n in ast.walk(tree) if isinstance(n,ast.Name) and n.id=='_retarget_weak' and isinstance(n.ctx,ast.Load)]
    if len(refs)!=1 or function(tree,'_retarget_weak').decorator_list:
        raise ValueError('changed retarget route ownership')
    pin=normalized(ast.parse('_WEAKREF_TARGET = 16').body[0])
    if sum(normalized(n)==pin for n in tree.body)!=1:
        raise ValueError('changed target word ABI')
    # Reject an additional direct target-word store within this module.
    # This is source route inventory, not permission for arbitrary raw
    # foreign writes or aliases to managed storage.
    writes=[]
    for f in tree.body:
        if not isinstance(f,ast.FunctionDef):continue
        for n in ast.walk(f):
            if isinstance(n,ast.Call) and isinstance(n.func,ast.Name) and n.func.id=='store_ptr' and len(n.args)==3:
                off=n.args[1]
                if (isinstance(off,ast.Name) and off.id=='_WEAKREF_TARGET') or (isinstance(off,ast.Constant) and off.value==16):
                    writes.append(f.name)
    expected=sorted(['_retarget_weak','_retarget_weak','_weakref_create','py_weakref_queue_gc0_candidates','_clear_gc0_late_targets','_gc0_clear_target','_gc0_clear_entries'])
    if sorted(writes)!=expected:
        raise ValueError('changed direct target write inventory: '+repr(writes))
    return SOURCE


SOURCE='''"""Selected actual successful weak creation in/out of the open window.

The real `_weakref_create` chooses `_link_late` on a nonzero window
counter, otherwise `_link_main`; both insert at their own list head.
The actual current `py_weakref_call` assigns `resolved = target` before
its only conditional call to `_retarget_weak`. Thus this currently
nonmoving path has no effective retarget. This does not model a future
moving remap or arbitrary foreign target writes. Raw allocation, list
geometry, all other field writes and callback ownership are separate.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Int,Bool,nonneg
from pcc.proof.memory import Ptr,Memory,same_ptr
from pcc.proof.late_weakref_source import late_scan
from pcc.proof.runtime import Fn


def early_target_scan(m:Memory,rows:list[Nat],hit:Fn[Nat,Bool])->Memory:
    # The admitted completed main/bucket target-clear stream has the
    # same actual target@16 NULL store as the late scan.
    return late_scan(m,rows,hit)


def new_main(rows:list[Nat],wr:Nat,windows:Int)->list[Nat]:
    return rows if not windows==nonneg(0) else [wr,*rows]


def new_late(rows:list[Nat],wr:Nat,windows:Int)->list[Nat]:
    return [wr,*rows] if not windows==nonneg(0) else rows


def call_retargets(target:Ptr)->Bool:return not same_ptr(target,target)
'''


if __name__=='__main__':print(translate(),end='')
