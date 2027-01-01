"""Physical block retirement preserves the immortal-header representation.

A counted/mortal block may be retired only if its actual storage was
present. Every other physical word agrees with the ghost execution;
all previously present immortal headers stay present.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Bool,Fn,Pi,rewrite
from pcc.proof.prelude import Eq,Refl,And,Both,Inl,Inr,trans,cong,sym,absurd
from pcc.proof.arithmetic import nat_eq_true,nat_eq_refl
from pcc.proof.collection import clash
from pcc.proof.collector_refinement import look
from pcc.proof.memory import Memory,Mem,At,Done,free,is_gone,cleared
from pcc.proof.prelude import Tt
from pcc.proof.gc_immortal_header_shadow import Mirror,Mirrored,visible


def retired(m:Memory,q:Nat)->Memory:
    return Mem(cleared(m.heap,q),m.globals,m.next)


def retire_word(immortal:Fn[Nat,Bool],real:Memory,ghost:Memory,q:Nat,
        words:Pi[Nat,lambda b:Pi[Nat,lambda o:Fn[Eq[visible(immortal,b,o),True],Eq[real.heap(b)(o),ghost.heap(b)(o)]]]],
        b:Nat,o:Nat,here:Eq[visible(immortal,b,o),True])->Eq[retired(real,q).heap(b)(o),retired(ghost,q).heap(b)(o)]:
    match look(b==q):
        case Inl(yes):return rewrite(yes,Refl())
        case Inr(no):return rewrite(no,words(b)(o)(here))


def retire_mirror(immortal:Fn[Nat,Bool],real:Memory,ghost:Memory,q:Nat,
        mirror:Mirror[immortal,real,ghost])->Mirror[immortal,retired(real,q),retired(ghost,q)]:
    match mirror:
        case Mirrored(words,globals_,top):
            return Mirrored(lambda b:lambda o:lambda here:retire_word(immortal,real,ghost,q,words,b,o,here),globals_,top)


def mortal_word_visible(immortal:Fn[Nat,Bool],q:Nat,mortal:Eq[immortal(q),False])->Eq[visible(immortal,q,0),True]:
    return rewrite(mortal,Refl())


def paired_free(immortal:Fn[Nat,Bool],real:Memory,ghost:Memory,q:Nat,
        mirror:Mirror[immortal,real,ghost],mortal:Eq[immortal(q),False],present:Eq[is_gone(real.heap(q)(0)),False])->And[
          Eq[free(real,At(q,0)),Done(retired(real,q),Tt())],
          And[Eq[free(ghost,At(q,0)),Done(retired(ghost,q),Tt())],Mirror[immortal,retired(real,q),retired(ghost,q)]]]:
    match mirror:
        case Mirrored(words,globals_,top):
            same=words(q)(0)(mortal_word_visible(immortal,q,mortal))
            ghost_present=trans(sym(cong(is_gone,same)),present)
            return Both(rewrite(present,Refl()),Both(rewrite(ghost_present,Refl()),retire_mirror(immortal,real,ghost,q,mirror)))


def excluded_survives(immortal:Fn[Nat,Bool],real:Memory,q:Nat,mortal:Eq[immortal(q),False],
        live:Pi[Nat,lambda b:Fn[Eq[immortal(b),True],Eq[is_gone(real.heap(b)(0)),False]]],
        b:Nat,excluded:Eq[immortal(b),True])->Eq[is_gone(retired(real,q).heap(b)(0)),False]:
    match look(b==q):
        case Inr(no):return rewrite(no,live(b)(excluded))
        case Inl(yes):
            same=trans(cong(immortal,nat_eq_true(b,q,yes)),mortal)
            return absurd(clash(immortal(b),excluded,same))
