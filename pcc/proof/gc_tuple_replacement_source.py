"""Actual GC0 tuple replacement event projection.

Assumes initialized backend0, a private live tuple and an ordinary
counted value that maps to itself at the C-API adapter. The replaced slot
may be empty, alias the incoming owner, or own another ordinary value.
Retaining new precedes publication, tracking precedes the displaced
owner's release, and the caller is consumed once; rejected calls consume
the supplied owner without a slot write. Tagged/NULL/immortal counts are
not modeled as ordinary owners. This projection does not establish the
full C extension lifetime or concurrent publication protocol.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Bool,Data,suc
from pcc.proof.prelude import monus,And,Both


def publish_new(count:Nat)->Nat:
    return suc(count)

def retire_old(count:Nat,occupied:Bool)->Nat:
    return monus(count,1) if occupied else count

def steal_caller(count:Nat)->Nat:
    return monus(count,1)

def replace_distinct(old:Nat,new:Nat)->And[Nat,Nat]:
    return Both(retire_old(old,True),steal_caller(publish_new(new)))

def replace_alias(count:Nat)->Nat:
    return steal_caller(retire_old(publish_new(count),True))

def fill_empty(new:Nat)->Nat:
    return steal_caller(retire_old(publish_new(new),False))

def reject(old:Nat,new:Nat)->And[Nat,Nat]:
    return Both(old,steal_caller(new))
