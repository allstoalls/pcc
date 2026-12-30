"""Bind the actual weakref reciprocal pointer surgery."""
import ast
import hashlib
import sys
from pathlib import Path
from pcc.proof import extract
from pcc.proof.extract_primary_side_index import function
from pcc.proof.extract_root_transfer import normalized,validate_bindings
from pcc.proof.extract_generic_weak_index import translate as index_source

ROOT=Path(extract.RUNTIME)
PINS = {'_link_main_raw': '25e8f4bceffdf7f7f51123dcb6b168b5e56b7cec3b69a14fea6f73ddc84c51a8',
 '_link_late_raw': '3d33952ea69a6987a9ae52efc32ef08f5f99dd2bd8cb7b4c379b9c796e012e65',
 '_unlink_raw': '4112e0313b221af9e343724269123ce7987bcc772e08a776e511526795a7001b',
 '_defer_weakref': 'fe3919286b8591643ee41f1103df08fb72b3c7342be6b17f3db5352fe080a681',
 '_restore_late_refs': '1b018b6ce029f96e2a14e4231f7fa9b93deae303fab6405b63241464628e0ff4',
 '_target_directory_link_locked': '4569ee6c8a55135433815da52ef3cf503d197db4fbad04d28050ade20211e22d',
 '_target_directory_unlink_locked': '1db1f72e523d2caea1bdd3d9e654dc0070c199ac065bb15e177eaa953d733b65',
 '_target_directory_step_back_locked': '9c64551fcc3badf7c26beed49747b95c2eef2ab9871b48c71b8afcdba94e92bd',
 '_target_directory_drop_locked': '76e864628f5b662dd25075349590455e37256c078ef2511c2d62b8c99863d62f',
 '_link_main': '0d1b5c674334d948214131a3b9cb0753ed69c46fc7c325531e0864c740741938',
 '_link_late': 'b3633a91001166596c3b6eda179d225340fcf9447ce6acabfaa33dfe2571b548',
 '_unlink': '8d0b2c32dcc544fdcad3ffdfa88de179f31265b09e9ca0f4bdd292417e112413',
 '_open_late_window': '9e2d30deba94cce06d8cd1cd5dfbd2b51ce9a759ddf218508b6ac21fd6530a74',
 '_close_late_window': '813628897ba5ad492ff475f23727f399bad4098ed60fbd6a5213af29836940f7',
 'py_weakref_clear_gc0_candidates': '9528e30a66799e3734005d90f8289349212e1b21d4b95f9f06b75ceca7f338d6',
 '_clear_gc0_late_targets': 'b86f7bbec1ad2dce91508e4a523adbc1e72f528ae1602e105c9a2bef472a50aa'}

def translate(root=ROOT):
    index_source(root)
    substrate=ast.parse((Path(root)/"py_substrate.py").read_text())
    names={"py_weakref_head","py_weakref_late_head"}
    for name in names:
        definition=ast.parse(f'define_global_ptr_null("{name}")').body[0]
        if sum(normalized(n)==normalized(definition) for n in substrate.body)!=1:
            raise ValueError("unsupported weak list initialization: "+name)
    writers=set()
    for path in Path(root).glob("*.py"):
        for body in ast.parse(path.read_text()).body:
            if not isinstance(body,ast.FunctionDef):
                continue
            for n in ast.walk(body):
                if (isinstance(n,ast.Call) and isinstance(n.func,ast.Name)
                    and n.func.id=="global_store_ptr" and n.args and isinstance(n.args[0],ast.Constant)
                    and n.args[0].value in names):
                    writers.add((path.name,body.name,n.args[0].value))
    expected={("py_weakref.py",fn,name) for fn,name in
        (("_unlink_raw","py_weakref_head"),("_unlink_raw","py_weakref_late_head"),
         ("_link_main_raw","py_weakref_head"),("_link_late_raw","py_weakref_late_head"),
         ("_defer_weakref","py_weakref_late_head"),
         ("_restore_late_refs","py_weakref_head"),("_restore_late_refs","py_weakref_late_head"))}
    if writers!=expected:
        raise ValueError("unexpected direct weak list head writer")
    tree=ast.parse((Path(root)/"py_weakref.py").read_text())
    validate_bindings(tree,{name:("function",name) for name in PINS})
    for name,digest in PINS.items():
        if hashlib.sha256(normalized(function(tree,name)).encode()).hexdigest()!=digest:
            raise ValueError("unsupported weak reciprocal link source: "+name)
    return r'''
"""Oriented link maps for ordinary/late weakref and target-bucket lists.

A null forward predecessor denotes the real head pointer, not a node
at address zero. The reverse orientation has a virtual endpoint tail
witness; when a real next field is null there is no physical store to a
null node, and the virtual tail changes with the sequence. Every nonzero
entry/weakref denotes a distinct live record in an admitted graph/STW
scope. The map models one orientation of the real raw pointer words,
not arbitrary addresses.

Insertion splits one edge; unlink bypasses a node and clears its private
links; a directory unlink frees rather than writes the detached fields,
so the cleared detached row is just an inaccessible logical endpoint.
Relocation has three distinct write locations. Restoration splices the
old ordinary head after the last late entry while the global late head
becomes null. Exact endpoints, graph ownership, disjoint live identities
and correct reverse ownership are premises.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Fn,suc
from pcc.proof.allocator_rehash_source import word
from pcc.proof.prelude import List,Cons,Nil

def initial_head()->Nat:
    return 0

def bypass(old:Fn[Nat,Nat],pred:Nat,node:Nat,q:Nat)->Nat:
    return word(lambda i:word(old,pred,old(node),i),node,0,q)

def insert(old:Fn[Nat,Nat],pred:Nat,node:Nat,q:Nat)->Nat:
    return word(lambda i:word(old,node,old(pred),i),pred,node,q)

def direct_relocate(old:Fn[Nat,Nat],previous:Nat,node:Nat,following:Nat,q:Nat)->Nat:
    return word(lambda i:word(lambda j:word(old,previous,old(node),j),node,old(following),i),
                following,node,q)

def restore_forward(old:Fn[Nat,Nat],main:Nat,late:Nat,tail:Nat,q:Nat)->Nat:
    return word(lambda i:word(lambda j:word(old,tail,old(main),j),main,old(late),i),
                late,0,q)

def restore_backward(prev:Fn[Nat,Nat],old_head:Nat,tail:Nat,q:Nat)->Nat:
    return prev(q) if old_head==0 else word(prev,old_head,tail,q)

def linearize(items:List[Nat])->list[Nat]:
    match items:
        case Nil(): return []
        case Cons(x,rest): return [x,*linearize(rest)]

def chain_size(items:List[Nat])->Nat:
    match items:
        case Nil(): return 0
        case Cons(_,rest): return suc(chain_size(rest))

def walk(next:Fn[Nat,Nat],current:Nat,bound:Nat)->list[Nat]:
    match bound:
        case 0: return []
        case _:
            node=next(current)
            if node==0: return []
            return [node,*walk(next,node,bound-1)]

def walk_end(next:Fn[Nat,Nat],current:Nat,bound:Nat)->Nat:
    match bound:
        case 0: return next(current)
        case _:
            node=next(current)
            if node==0: return 0
            return walk_end(next,node,bound-1)
'''

if __name__=='__main__':
    sys.stdout.write(translate())
