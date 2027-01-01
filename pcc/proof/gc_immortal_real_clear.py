"""Relate the actual immortal no-op drop to the counted clear theorem.

The logical ledger may spend a positive ghost credit for the cleared
slot. Its real immortal header is not changed. The pointer word itself
is observed and cleared in both memories. No physical reference is
silently discarded from the source traversal.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Bool,Int,Fn,nonneg
from pcc.proof.prelude import Eq,And,Both,Tt,Refl,monus,trans
from pcc.proof.memory import Memory,World,At,Null,Link,Count,Out,Done,put
from pcc.proof.collector_disposal_source import pcc_gc_cycle_clear_slot,pcc_gc_cycle_is_unreachable
from pcc.proof.collector_clear import slot_goes,lets_live
from pcc.proof.gc_immortal_header_shadow import Mirror,Mirrored,visible,immortal_slot_clear
from pcc.proof.gc_immortal_shadow_source import clear_immortal_child,immortal_retain,immortal_release


def ghost_clear(m:Memory,b:Nat,o:Nat,q:Nat,n:Nat)->Memory:
    return put(put(m,At(b,o),0,Link(Null())),At(q,0),0,Count(nonneg(monus(n,1))))


def real_clear(w:World,immortal:Fn[Nat,Bool],real:Memory,ghost:Memory,b:Nat,o:Nat,q:Nat,n:Nat,tag:Int,
        mirror:Mirror[immortal,real,ghost],excluded:Eq[immortal(q),True],
        slot_visible:Eq[visible(immortal,b,o),True],word:Eq[ghost.heap(b)(o),Link(At(q,0))],
        outside:Eq[pcc_gc_cycle_is_unreachable(w,put(ghost,At(b,o),0,Link(Null())),At(q,0)),
                   Done(put(ghost,At(b,o),0,Link(Null())),nonneg(0))],
        kind:Eq[put(ghost,At(b,o),0,Link(Null())).heap(q)(8),Count(tag)],
        count:Eq[put(ghost,At(b,o),0,Link(Null())).heap(q)(0),Count(nonneg(n))],
        positive:Eq[0<n,True])->And[
            Eq[real.heap(b)(o),Link(At(q,0))],
            And[Eq[pcc_gc_cycle_clear_slot(w,ghost,At(b,o),nonneg(1),Null()),Done(ghost_clear(ghost,b,o,q,n),Tt())],
                Mirror[immortal,clear_immortal_child(real,b,o,q),ghost_clear(ghost,b,o,q,n)]]]:
    match mirror:
        case Mirrored(words,globals_,top):
            actual=trans(words(b)(o)(slot_visible),word)
            m=put(ghost,At(b,o),0,Link(Null()))
            dropped=lets_live(w,m,q,n,False,tag,outside,kind,Refl(),count,positive)
            abstract=slot_goes(w,ghost,b,o,nonneg(1),At(q,0),ghost_clear(ghost,b,o,q,n),Refl(),word,dropped)
            after=immortal_slot_clear(immortal,real,ghost,b,o,q,nonneg(monus(n,1)),mirror,excluded)
            return Both(actual,Both(abstract,after))
