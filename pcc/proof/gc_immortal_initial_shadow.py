"""Construct, rather than assume, the immortal-header representation.

Ghost counts are supplied by the abstract ownership ledger. All other
physical words are copied verbatim from the observed memory. For a mortal
object the physical count remains the original one.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Bool,Fn,Pi,nonneg,rewrite
from pcc.proof.prelude import Eq,Refl
from pcc.proof.arithmetic import not_true
from pcc.proof.memory import Memory,Mem,Count
from pcc.proof.gc_immortal_header_shadow import Mirror,Mirrored,visible


def shadow(real:Memory,immortal:Fn[Nat,Bool],credits:Fn[Nat,Nat])->Memory:
    return Mem(lambda b:lambda o:Count(nonneg(credits(b))) if immortal(b) and o==0 else real.heap(b)(o),real.globals,real.next)


def unchanged(real:Memory,immortal:Fn[Nat,Bool],credits:Fn[Nat,Nat],b:Nat,o:Nat,
        here:Eq[visible(immortal,b,o),True])->Eq[real.heap(b)(o),shadow(real,immortal,credits).heap(b)(o)]:
    return rewrite(not_true(immortal(b) and o==0,here),Refl())


def initial_mirror(real:Memory,immortal:Fn[Nat,Bool],credits:Fn[Nat,Nat])->Mirror[
        immortal,real,shadow(real,immortal,credits)]:
    return Mirrored(lambda b:lambda o:lambda here:unchanged(real,immortal,credits,b,o,here),Refl(),Refl())


def shadow_count(real:Memory,immortal:Fn[Nat,Bool],credits:Fn[Nat,Nat],q:Nat,excluded:Eq[immortal(q),True])->Eq[
        shadow(real,immortal,credits).heap(q)(0),Count(nonneg(credits(q))) ]:
    return rewrite(excluded,Refl())
