"""Projection of actual tuple membership and scan admission.

Inputs denote valid nonnull managed, non-tagged objects with valid
headers and nonnegative tuple lengths. A nonempty nested tuple is
conservatively an owner regardless of its contents; no capped recursion
or racing reads of its item words remain in the eligibility predicate.
A first eligible input registers the tuple; later stores retain the
tracked state. The actual ordinary tracking child's separate exclusive,
fresh-header and in-room log premises remain explicit in its proof.
This is a membership projection, not an arbitrary mutator alias proof.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Bool
from pcc.proof.memory import Done,Memory,Out,Ptr,World
from pcc.proof.ordinary_func_tracking_source import ordinary_positive_func_track
from pcc.proof.prelude import Tt,Unit

def tuple_child_eligible(tag:Nat,length:Nat)->Bool:
    return tag>=100 or tag==5 or tag==6 or tag==8 or tag==9 or tag==10 or tag==11 or tag==12 or tag==13 or tag==14 or tag==15 or tag==19 or tag==20 or tag==21 or tag==27 or tag==28 or tag==29 or tag==30 or tag==31 or tag==35 or (tag==7 and length>0)

def tuple_membership(prior:Bool,tag:Nat,length:Nat)->Bool:
    return prior or tuple_child_eligible(tag,length)

def tuple_registration(w:World,m:Memory,obj:Ptr,prior:Bool,tag:Nat,length:Nat)->Out[Unit]:
    return ordinary_positive_func_track(w,m,obj) if not prior and tuple_child_eligible(tag,length) else Done(m,Tt())

def nested_membership(depth:Nat)->Bool:
    match depth:
        case 0:
            return True
        case _:
            return tuple_membership(False,7,1) and nested_membership(depth-1)
