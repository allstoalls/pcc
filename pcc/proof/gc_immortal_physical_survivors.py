"""Transfer the model's no-dangling result to physical storage.

The full graph remains the graph of physical owned slots; only immortal
header counts are ghosted. The maintained object identity and immortal
storage witnesses make the ghost heap's live objects real live objects.
A final Retired theorem with this representation therefore protects
physical references, counted owners and borrowed roots alike.
"""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.runtime import Nat,Bool,Fn,Pi,Data
from pcc.proof.prelude import Eq,And,Both,Inl,Inr,sym,trans,cong
from pcc.proof.arithmetic import band_right,not_true
from pcc.proof.collection import Edge,Ref,Member
from pcc.proof.collector_refinement import look
from pcc.proof.memory import Memory,Out,Flags,is_gone
from pcc.proof.heap_safety import Heap,Sound
from pcc.proof.gc_raw_live_identity import ObjectLive
from pcc.proof.gc_immortal_header_shadow import Mirror,Mirrored
from pcc.proof.gc_immortal_shadow_storage import mortal_word_visible
from pcc.proof.collector_dispose import Job,Retired
from pcc.proof.prelude import List,Maybe,Unit


def real_live(immortal:Fn[Nat,Bool],real:Memory,ghost:Memory,h:Heap,objects:Fn[Nat,Bool],
        mirror:Mirror[immortal,real,ghost],identity:ObjectLive(h,ghost,objects),
        permanent:Pi[Nat,lambda q:Fn[Eq[immortal(q),True],Eq[is_gone(real.heap(q)(0)),False]]],
        q:Nat,live:Eq[h.live(q),True])->Eq[is_gone(real.heap(q)(0)),False]:
    match look(immortal(q)):
        case Inl(yes):return permanent(q)(yes)
        case Inr(no):
            abstract=not_true(is_gone(ghost.heap(q)(0)),band_right(objects(q),not is_gone(ghost.heap(q)(0)),trans(sym(identity(q)),live)))
            match mirror:
                case Mirrored(words,_,_):
                    return trans(cong(is_gone,words(q)(0)(mortal_word_visible(immortal,q,no))),abstract)


class Survives[h:Heap,real:Memory](Data):pass


@dataclass(frozen=True)
class Protected[h:Heap,real:Memory](Survives[h,real]):
    targets:Pi[Nat,lambda s:Pi[Nat,lambda v:Fn[Member[Ref(s,v),h.edges],Eq[is_gone(real.heap(v)(0)),False]]]]
    sources:Pi[Nat,lambda s:Pi[Nat,lambda v:Fn[Member[Ref(s,v),h.edges],Eq[is_gone(real.heap(s)(0)),False]]]]
    owned:Pi[Nat,lambda v:Fn[Eq[1<=h.owners(v),True],Eq[is_gone(real.heap(v)(0)),False]]]
    rooted:Pi[Nat,lambda v:Fn[Eq[h.rooted(v),True],Eq[is_gone(real.heap(v)(0)),False]]]


def physical_survivors(immortal:Fn[Nat,Bool],real:Memory,ghost:Memory,h:Heap,objects:Fn[Nat,Bool],
        mirror:Mirror[immortal,real,ghost],identity:ObjectLive(h,ghost,objects),good:Sound[h],
        permanent:Pi[Nat,lambda q:Fn[Eq[immortal(q),True],Eq[is_gone(real.heap(q)(0)),False]]])->Survives[h,real]:
    return Protected(lambda s:lambda v:lambda edge:real_live(immortal,real,ghost,h,objects,mirror,identity,permanent,v,good.targets(s)(v)(edge)),
        lambda s:lambda v:lambda edge:real_live(immortal,real,ghost,h,objects,mirror,identity,permanent,s,good.sources(s)(v)(edge)),
        lambda v:lambda owner:real_live(immortal,real,ghost,h,objects,mirror,identity,permanent,v,good.owned(v)(owner)),
        lambda v:lambda root:real_live(immortal,real,ghost,h,objects,mirror,identity,permanent,v,good.borrowed(v)(root)))


def retired_survivors(immortal:Fn[Nat,Bool],real:Memory,j:Job,g:Fn[Nat,Flags],items:List[Maybe[Nat]],h:Heap,out:Out[Unit],
        retired:Retired[j,g,items,h,out],objects:Fn[Nat,Bool],
        mirror:Mirror[immortal,real,retired.after],identity:ObjectLive(h,retired.after,objects),
        permanent:Pi[Nat,lambda q:Fn[Eq[immortal(q),True],Eq[is_gone(real.heap(q)(0)),False]]])->Survives[h,real]:
    return physical_survivors(immortal,real,retired.after,h,objects,mirror,identity,retired.sound,permanent)
