"""Change the excluded-header roster at an admitted immortality transition.

Making an object immortal weakens the representation; its physical count
must agree immediately before the transition but no longer has to agree
afterwards. A demotion is different: it can restore ordinary counted
representation only when the real and ghost header already agree. An
unpublished sole-owner cache candidate is such a cut, not a promise
that any immortality transition can be reversed.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Bool,Fn,Pi,rewrite
from pcc.proof.prelude import Eq,Refl,Inl,Inr,trans,cong,sym,subst,absurd
from pcc.proof.collection import clash
from pcc.proof.arithmetic import nat_eq_true
from pcc.proof.memory import Memory,Cell
from pcc.proof.collector_refinement import look
from pcc.proof.gc_immortal_header_shadow import Mirror,Mirrored,visible


def include(immortal:Fn[Nat,Bool],q:Nat)->Fn[Nat,Bool]:
    return lambda b: True if b==q else immortal(b)


def exclude(immortal:Fn[Nat,Bool],q:Nat)->Fn[Nat,Bool]:
    return lambda b: False if b==q else immortal(b)


def conflicting_visible(immortal:Fn[Nat,Bool],q:Nat,b:Nat,o:Nat,same:Eq[b==q,True],header:Eq[o==0,True],
        here:Eq[visible(include(immortal,q),b,o),True])->Eq[visible(immortal,b,o),True]:
    hidden:Eq[visible(include(immortal,q),b,o),False]=rewrite(same,rewrite(header,Refl()))
    return absurd(clash(visible(include(immortal,q),b,o),here,hidden))


def visible_before(immortal:Fn[Nat,Bool],q:Nat,b:Nat,o:Nat,here:Eq[visible(include(immortal,q),b,o),True])->Eq[visible(immortal,b,o),True]:
    match look(b==q):
        case Inr(no):
            equal:Eq[visible(include(immortal,q),b,o),visible(immortal,b,o)]=rewrite(no,Refl())
            return trans(sym(equal),here)
        case Inl(yes):
            match look(o==0):
                case Inr(nonheader):
                    match look(immortal(b)):
                        case Inl(old):return rewrite(old,rewrite(nonheader,Refl()))
                        case Inr(old):return rewrite(old,Refl())
                case Inl(header):
                    return conflicting_visible(immortal,q,b,o,yes,header,here)


def widen(immortal:Fn[Nat,Bool],real:Memory,ghost:Memory,q:Nat,prior:Mirror[immortal,real,ghost])->Mirror[
        include(immortal,q),real,ghost]:
    match prior:
        case Mirrored(words,globals_,top):
            return Mirrored(lambda b:lambda o:lambda here:words(b)(o)(visible_before(immortal,q,b,o,here)),globals_,top)


def restore_word(immortal:Fn[Nat,Bool],real:Memory,ghost:Memory,q:Nat,
        words:Pi[Nat,lambda b:Pi[Nat,lambda o:Fn[Eq[visible(immortal,b,o),True],Eq[real.heap(b)(o),ghost.heap(b)(o)]]]],
        counts:Eq[real.heap(q)(0),ghost.heap(q)(0)],b:Nat,o:Nat,
        here:Eq[visible(exclude(immortal,q),b,o),True])->Eq[real.heap(b)(o),ghost.heap(b)(o)]:
    match look(b==q):
        case Inr(other):
            equal:Eq[visible(exclude(immortal,q),b,o),visible(immortal,b,o)]=rewrite(other,Refl())
            return words(b)(o)(trans(sym(equal),here))
        case Inl(same):
            match look(o==0):
                case Inl(header):
                    return rewrite(nat_eq_true(b,q,same),rewrite(nat_eq_true(o,0,header),counts))
                case Inr(nonheader):
                    match look(immortal(b)):
                        case Inl(old):return words(b)(o)(rewrite(old,rewrite(nonheader,Refl())))
                        case Inr(old):return words(b)(o)(rewrite(old,Refl()))


def demote(immortal:Fn[Nat,Bool],real:Memory,ghost:Memory,q:Nat,prior:Mirror[immortal,real,ghost],
        counts:Eq[real.heap(q)(0),ghost.heap(q)(0)])->Mirror[exclude(immortal,q),real,ghost]:
    match prior:
        case Mirrored(words,globals_,top):
            return Mirrored(lambda b:lambda o:lambda here:restore_word(immortal,real,ghost,q,words,counts,b,o,here),globals_,top)
