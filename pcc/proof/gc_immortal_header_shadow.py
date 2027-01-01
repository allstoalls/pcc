"""A counted proof may use ghost counts for immortal physical targets.

The real header is unchanged by retain/drop on an immortal object. The
abstract proof may nevertheless count the owning slots as a ledger:
those fictitious counts are never used for a stopped batch member.
Keep all pointer slots, mortal headers, globals and allocation top equal.
Only the immortal header-count word is outside the representation.
"""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.runtime import Nat,Bool,Int,Fn,Pi,Data,Type,rewrite,impossible,nonneg
from pcc.proof.prelude import Eq,Refl,Inl,Inr,trans,sym,cong,absurd
from pcc.proof.arithmetic import nat_eq_true,band_left,band_right
from pcc.proof.collection import clash
from pcc.proof.memory import Memory,At,Cell,Count,Link,Null,put,same_ptr
from pcc.proof.collector_refinement import look
from pcc.proof.root_transfer import put_here,put_away


def visible(immortal:Fn[Nat,Bool],b:Nat,o:Nat)->Bool:
    return not (immortal(b) and o==0)


class Mirror[immortal:Fn[Nat,Bool],real:Memory,ghost:Memory](Data):pass


@dataclass(frozen=True)
class Mirrored[immortal:Fn[Nat,Bool],real:Memory,ghost:Memory](Mirror[immortal,real,ghost]):
    words:Pi[Nat,lambda b:Pi[Nat,lambda o:Fn[Eq[visible(immortal,b,o),True],Eq[real.heap(b)(o),ghost.heap(b)(o)]]]]
    globals:Eq[real.globals,ghost.globals]
    top:Eq[real.next,ghost.next]


def shadow_apart(immortal:Fn[Nat,Bool],q:Nat,b:Nat,o:Nat,excluded:Eq[immortal(q),True],
        here:Eq[visible(immortal,b,o),True])->Eq[same_ptr(At(b,o),At(q,0)),False]:
    match look(same_ptr(At(b,o),At(q,0))):
        case Inr(no):return no
        case Inl(same):
            offset=band_left(o==0,b==q,same)
            equal=nat_eq_true(b,q,band_right(o==0,b==q,same))
            is_immortal=trans(cong(immortal,equal),excluded)
            hidden:Eq[visible(immortal,b,o),False]=rewrite(is_immortal,rewrite(offset,Refl()))
            return absurd(clash(visible(immortal,b,o),here,hidden))


def shadow_update(immortal:Fn[Nat,Bool],real:Memory,ghost:Memory,q:Nat,n:Int,
        prior:Mirror[immortal,real,ghost],excluded:Eq[immortal(q),True])->Mirror[
        immortal,real,put(ghost,At(q,0),0,Count(n))]:
    match prior:
        case Mirrored(words,globals_,top):
            return Mirrored(lambda b:lambda o:lambda here:trans(words(b)(o)(here),
                sym(put_away(ghost,q,0,Count(n),b,o,shadow_apart(immortal,q,b,o,excluded,here)))),
                globals_,top)


def same_update_word(immortal:Fn[Nat,Bool],real:Memory,ghost:Memory,b:Nat,o:Nat,new:Cell,
        words:Pi[Nat,lambda q:Pi[Nat,lambda p:Fn[Eq[visible(immortal,q,p),True],Eq[real.heap(q)(p),ghost.heap(q)(p)]]]],
        q:Nat,p:Nat,here:Eq[visible(immortal,q,p),True])->Eq[
        put(real,At(b,o),0,new).heap(q)(p),put(ghost,At(b,o),0,new).heap(q)(p)]:
    match look(same_ptr(At(q,p),At(b,o))):
        case Inr(no):return trans(put_away(real,b,o,new,q,p,no),trans(words(q)(p)(here),sym(put_away(ghost,b,o,new,q,p,no))))
        case Inl(yes):
            offset=nat_eq_true(p,o,band_left(p==o,q==b,yes))
            block=nat_eq_true(q,b,band_right(p==o,q==b,yes))
            return rewrite(offset,rewrite(block,trans(put_here(real,b,o,new),sym(put_here(ghost,b,o,new)))))


def same_update(immortal:Fn[Nat,Bool],real:Memory,ghost:Memory,b:Nat,o:Nat,new:Cell,
        prior:Mirror[immortal,real,ghost])->Mirror[immortal,put(real,At(b,o),0,new),put(ghost,At(b,o),0,new)]:
    match prior:
        case Mirrored(words,globals_,top):
            return Mirrored(lambda q:lambda p:lambda here:same_update_word(immortal,real,ghost,b,o,new,words,q,p,here),globals_,top)


def immortal_slot_clear(immortal:Fn[Nat,Bool],real:Memory,ghost:Memory,b:Nat,o:Nat,q:Nat,n:Int,
        prior:Mirror[immortal,real,ghost],excluded:Eq[immortal(q),True])->Mirror[
        immortal,put(real,At(b,o),0,Link(Null())),
        put(put(ghost,At(b,o),0,Link(Null())),At(q,0),0,Count(n))]:
    return shadow_update(immortal,put(real,At(b,o),0,Link(Null())),put(ghost,At(b,o),0,Link(Null())),q,n,
        same_update(immortal,real,ghost,b,o,Link(Null()),prior),excluded)
