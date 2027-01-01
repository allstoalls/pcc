"""Admitted scan-stripe/alias events and post-lock route refinement.

The sticky flag is type-specific. An exposure publication cannot take
the stripe during the scanner visit. No raw address escapes before
publication. An admitted raw address is valid only while its owner is
live and respecting the C API thread attachment contract.
"""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.runtime import Bool,Nat,Data

class State(Data):pass

@dataclass(frozen=True)
class S(State):
    exposed:Bool
    escaped:Bool
    visiting:Bool

class Event(Data):pass

@dataclass(frozen=True)
class Publish(Event):pass

@dataclass(frozen=True)
class Escape(Event):pass

@dataclass(frozen=True)
class Scan(Event):pass

@dataclass(frozen=True)
class Finish(Event):pass

def step(s:State,event:Event)->State:
    match s:
        case S(p,a,v):
            match event:
                case Publish():return s if v else S(True,a,False)
                case Escape():return S(p,True,v) if p else s
                case Scan():return s if p else S(p,a,True)
                case Finish():return S(p,a,False)

def instance_tag(tag:Nat)->Bool:
    return tag==11 or (104<=tag and tag<65536)

def after_lock(old_route:Nat,tag:Nat,exposed:Bool)->Nat:
    return 5 if old_route==3 and instance_tag(tag) and exposed else old_route

def visits_alias(route:Nat)->Bool:
    return route==2 or route==3 or route==4

def stripe_alias(route:Nat)->Bool:
    return route==3 or route==5

def release_alias(route:Nat,held:Nat)->Nat:
    return 1 if (route==1 or route==2 or route==3 or route==5) and held==1 else 0

def requests_alias(route:Nat)->Bool:
    return route==1 or route==5
