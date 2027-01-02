"""Bind completed new/recycled tracked-node owner/scratch/flag publication."""
import ast
import hashlib
from pathlib import Path
from pcc.proof import extract
from pcc.proof.extract_root_transfer import normalized,validate_bindings
from pcc.proof.extract_primary_side_index import function

ROOT=Path(extract.RUNTIME)
PINS={'_track_shared':'6a76bde430abdc59095c5aec6950325cb2731348f9dcd2756e5ec87a46a7b763',
      '_materialize_one':'a9dc8569e830830f381cc4511c56eb59f17579463c70766618c7b55c6609c5e2',
      '_untrack_shared':'66df55f9fe77218d2854d2aa2c51125be2760f99e474537f91d992067ea3c9d2'}


def translate(root=ROOT):
    tree=ast.parse((Path(root)/'freestanding_gc_tracking.py').read_text())
    validate_bindings(tree,{**{name:('function',name) for name in PINS},
        **{name:('pcc.unsafe',name) for name in ('store_ptr','store_i32','store_i64')},
        **{name:('other',name) for name in ('_NODE_OBJECT','_NODE_GC_REFS','_NODE_REACHABLE','py_gc_index_insert','py_gc_index_remove')}})
    for name,wanted in PINS.items():
        if hashlib.sha256(normalized(function(tree,name)).encode()).hexdigest()!=wanted:
            raise ValueError('changed tracked node weak reset source: '+name)
    for name,offset in (('_NODE_OBJECT',0),('_NODE_GC_REFS',8),('_NODE_REACHABLE',16)):
        expected=normalized(ast.parse(f'{name}: i64 = {offset}').body[0])
        if sum(normalized(node)==expected for node in tree.body)!=1:raise ValueError('changed tracked node layout')
    for text in ('py_gc_index_insert = extern("py_gc_index_insert", (c_ptr, c_ptr), c_int64)',
                 'py_gc_index_remove = extern("py_gc_index_remove", (c_ptr,), c_ptr)'):
        expected=normalized(ast.parse(text).body[0])
        if sum(normalized(node)==expected for node in tree.body)!=1:raise ValueError('changed tracked node index ABI')
    return SOURCE


SOURCE='''"""Exact actual successful track/materialize node initialization words.

On a completed successful new index publication under the source lease,
_track_shared and _materialize_one write object@0, scratch count@8=0,
and all node flags@16=0, even for recycled raw storage. The later query
is admitted after this complete publication, not between index insert
and owner/flag initialization. Untrack removes the old index before
recycling; whole incarnation history/lease admission is separate.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,nonneg
from pcc.proof.prelude import Unit
from pcc.proof.memory import Memory,At,Link,Count,State,Bits,Flags,Out,bind,store,put


def fresh_flags()->Flags:return Bits(False,False,False,False,False,False,False)


def initialize_track_words(m:Memory,n:Nat,v:Nat)->Out[Unit]:
    return bind(store(m,At(n,0),0,Link(At(v,0))),lambda image:lambda _:
        bind(store(image,At(n,0),8,Count(nonneg(0))),lambda after:lambda _:
            store(after,At(n,0),16,State(fresh_flags()))))


def initialized_track(m:Memory,n:Nat,v:Nat)->Memory:
    return put(put(put(m,At(n,0),0,Link(At(v,0))),At(n,0),8,Count(nonneg(0))),At(n,0),16,State(fresh_flags()))
'''


if __name__=='__main__':print(translate(),end='')
