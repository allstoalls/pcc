"""One logical close right across a native parent and its last lower layer.

Publication, detach and each wrapper's close claim are graph transactions.
Provisional allocations are closed with no stream; only successful
publication reads the CURRENT stream and closed word and transfers the
close right. A delegating close retains the lower object, publishes its
own closed state, and releases the lease before delegating or closing.
Detach revalidates the native open chain and exact owning lower edge;
the returned reference owns the layer independently. One claim of the
terminal right changes it to pending-close, then one actual close returns
it. A standard stream carries no fclose right. The model assumes a valid
native layer chain, caller object owners, graph exclusion and no foreign
recode replacement; concurrent I/O/decoder/storage borrowers, explicit
reconfiguration, complete GC graph and scheduling are separate obligations.
"""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.runtime import Bool,Nat,Data

class Ticket(Data): pass
@dataclass(frozen=True)
class Upper(Ticket): pass
@dataclass(frozen=True)
class Lower(Ticket): pass
@dataclass(frozen=True)
class Pending(Ticket): pass
@dataclass(frozen=True)
class Retired(Ticket): pass
@dataclass(frozen=True)
class Standard(Ticket): pass

class Custody(Data): pass
@dataclass(frozen=True)
class C(Custody):
    shut:Bool
    detached:Bool
    link:Bool
    lower_shut:Bool
    delegate:Bool
    external:Bool
    ticket:Ticket
    closes:Nat

def provisional()->Custody:
    return C(True,False,False,True,False,False,Standard(),0)

def opened()->Custody:
    return C(False,False,False,False,False,False,Upper(),0)

def transfer_layer(t:Ticket)->Ticket:
    match t:
        case Upper(): return Lower()
        case _: return t

def publish(s:Custody)->Custody:
    match s:
        case C(c,d,l,b,h,e,t,n):
            if d or l: return s
            if c: return C(c,d,True,True,h,e,t,n)
            return C(c,d,True,False,h,e,transfer_layer(t),n)

def claim_upper(t:Ticket)->Ticket:
    match t:
        case Upper(): return Pending()
        case _: return t

def claim_lower(t:Ticket)->Ticket:
    match t:
        case Lower(): return Pending()
        case _: return t

def close_upper(s:Custody)->Custody:
    match s:
        case C(c,d,l,b,h,e,t,n):
            if c or d: return s
            if l: return C(True,d,l,b,True,e,t,n)
            return C(True,d,l,b,h,e,claim_upper(t),n)

def close_lower(s:Custody)->Custody:
    match s:
        case C(c,d,l,b,h,e,t,n):
            if b or not (l or h or e): return s
            return C(c,d,l,True,h,e,claim_lower(t),n)

def settle_delegate(s:Custody)->Custody:
    match s:
        case C(c,d,l,b,h,e,t,n):
            if not h: return s
            match close_lower(s):
                case C(a,f,q,k,x,y,z,w): return C(a,f,q,k,False,y,z,w)

def detach(s:Custody)->Custody:
    match s:
        case C(c,d,l,b,h,e,t,n):
            if c or d or not l or b: return s
            return C(c,True,False,b,h,True,t,n)

def finish(s:Custody)->Custody:
    match s:
        case C(c,d,l,b,h,e,t,n):
            match t:
                case Pending(): return C(c,d,l,b,h,e,Retired(),n+1)
                case _: return s

def rights(t:Ticket)->Nat:
    match t:
        case Retired(): return 0
        case Standard(): return 0
        case _: return 1

def total(s:Custody)->Nat:
    match s:
        case C(c,d,l,b,h,e,t,n): return n+rights(t)


class Move(Data): pass
@dataclass(frozen=True)
class Publish(Move): pass
@dataclass(frozen=True)
class CloseUpper(Move): pass
@dataclass(frozen=True)
class CloseLower(Move): pass
@dataclass(frozen=True)
class Settle(Move): pass
@dataclass(frozen=True)
class Detach(Move): pass
@dataclass(frozen=True)
class Finish(Move): pass

def advance(s:Custody,m:Move)->Custody:
    match m:
        case Publish(): return publish(s)
        case CloseUpper(): return close_upper(s)
        case CloseLower(): return close_lower(s)
        case Settle(): return settle_delegate(s)
        case Detach(): return detach(s)
        case Finish(): return finish(s)

def run(s:Custody,moves:list[Move])->Custody:
    match moves:
        case []: return s
        case [m,*rest]: return run(advance(s,m),rest)

def completed(s:Custody)->Nat:
    match s:
        case C(c,d,l,b,h,e,t,n): return n
