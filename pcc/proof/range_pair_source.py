"""Immediate range pair transaction projection.

A live iterator with valid, sealed native state fields is held throughout.
The three observed words are checked as tagged before decoding and the
new words as representable before publishing either. Declining the gate
changes neither slot. Lock mode is the ordinary instance field mode:
0 sole-counts, 1 container stripe, 2 graph lease. The stripe and graph
operations provide exclusion and a no-park interval as separately bound.
This projection does not cover the fallback heap-int stepping protocol.
"""
from __future__ import annotations
from pcc.proof.runtime import Bool, Int, Nat

def lock_mode(alone:Bool,containers:Bool)->Nat:
    if alone:
        return 0
    if containers:
        return 1
    return 2

def stripe_enter(mode:Nat)->Nat:
    return 1 if mode==1 else 0

def stripe_leave(mode:Nat)->Nat:
    return 1 if mode==1 else 0

def graph_enter(mode:Nat)->Nat:
    return 1 if mode==2 else 0

def graph_leave(mode:Nat)->Nat:
    return 1 if mode==2 else 0

def small(a:Int)->Bool:
    if a<=4611686018427387903:
        return -4611686018427387904<=a
    return False

def eligible(at_tag:Bool,step_tag:Bool,left_tag:Bool,
             at:Int,step:Int,left:Int)->Bool:
    if at_tag and step_tag and left_tag:
        if 0<left:
            return small(at+step)
    return False

def resulting_at(take:Bool,at:Int,step:Int)->Int:
    return at+step if take else at

def resulting_left(take:Bool,left:Int)->Int:
    return left-1 if take else left

def stores(take:Bool)->Nat:
    return 2 if take else 0

def edge_changes(take:Bool)->Nat:
    return 0
