"""Stable tracked membership is a counted target, after complete publication.

This uses the admitted stopped cuts of immortal_admission, not the transient
flag-only state inside the no-park interval. Static immortal objects start
outside the tracked census. A callback that immortalizes an object removes
its tracking identity before the next exact cut.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Bool,Fn,Pi,impossible,rewrite
from pcc.proof.prelude import Eq,Refl,Inl,Inr
from pcc.proof.collector_refinement import look
from pcc.proof.immortal_admission_source import Flags,F,A,compare_track,node_track,untrack,complete_immortal
from pcc.proof.immortal_admission import complete_never_tracked


def stable(f:Flags)->Bool:
    match f:
        case F(i,t):return not (i and t)


def mortal(f:Flags)->Bool:
    match f:
        case F(i,_):return not i


def tracked(f:Flags)->Bool:
    match f:
        case F(_,t):return t


def regular_birth()->Eq[stable(F(False,False)),True]:
    return Refl()


def static_birth()->Eq[stable(F(True,False)),True]:
    return Refl()


def complete_publication(f:Flags)->Eq[stable(complete_immortal(f)),True]:
    match f:
        case F(i,t):return Refl()


def remove_tracking(f:Flags)->Eq[stable(untrack(f)),True]:
    match f:
        case F(True,_):return Refl()
        case F(False,_):return Refl()


def stable_member_mortal(f:Flags,valid:Eq[stable(f),True],member:Eq[tracked(f),True])->Eq[mortal(f),True]:
    match f:
        case F(False,_):return Refl()
        case F(True,True):return impossible(valid)
        case F(True,False):return impossible(member)


def stopped_batch_counted(flags:Fn[Nat,Flags],batch:Fn[Nat,Bool],
        exact:Pi[Nat,lambda q:Fn[Eq[batch(q),True],Eq[tracked(flags(q)),True]]],
        stable_flags:Pi[Nat,lambda q:Eq[stable(flags(q)),True]])->Pi[Nat,lambda q:Fn[Eq[batch(q),True],Eq[mortal(flags(q)),True]]]:
    return lambda q:lambda member:stable_member_mortal(flags(q),stable_flags(q),exact(q)(member))
