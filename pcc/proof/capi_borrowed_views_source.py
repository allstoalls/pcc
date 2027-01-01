"""Source ownership cuts for caller-owned Py_buffer and GetRef.

The private copied record starts with neither exporter credit nor
internal lease. The base stores the record's empty exporter word; null
owner causes lease adoption and PyBuffer_Release to return. The caller
keeps the memory and its lease. A successful GetRef publishes its
already promoted counted reference; error/expired leave output null.
The legacy borrowed result requires a caller lifetime, not that credit.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Int,nonneg,Data
from pcc.proof.prelude import Maybe,Just,Nothing
from pcc.proof.memory import Memory,At,Link,Null,put
from dataclasses import dataclass

def caller_record(m:Memory,b:Nat)->Memory:
    return put(put(m,At(b,8),0,Link(Null())),At(b,72),0,Link(Null()))

def caller_base(m:Memory,b:Nat)->Memory:
    return put(m,At(b,16),0,Link(Null()))

class Promotion(Data):pass

@dataclass(frozen=True)
class Error(Promotion):pass

@dataclass(frozen=True)
class Expired(Promotion):pass

@dataclass(frozen=True)
class Promoted(Promotion):
    value:Nat

def status(p:Promotion)->Int:
    match p:
        case Error():return nonneg(0)-nonneg(1)
        case Expired():return nonneg(0)
        case Promoted(_):return nonneg(1)

def output(p:Promotion)->Maybe[Nat]:
    match p:
        case Promoted(v):return Just(v)
        case _:return Nothing()
