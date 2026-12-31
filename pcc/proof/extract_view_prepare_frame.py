"""Bind the scalar successful suffix of memoryview GC preparation.

The row roster is the actual selected views after the final mark/rearm.
Base and storage resolution are source-backed identity witnesses, not
invented graph slots. Only the reachable scalar stores are projected;
the stopped-world/no-active-export and positive-count guards are explicit.
"""
from pathlib import Path
import sys
from pcc.proof import extract_memoryview_retirement as retirement

ROOT=retirement.ROOT
PROJECTION='''"""Memoryview scalar preparation's successful write footprint."""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.runtime import Data,Nat,Int,nonneg
from pcc.proof.prelude import List,Cons,Nil,Tt,Unit
from pcc.proof.memory import Memory,Out,Done,Fault,At,Link,Null,Count,bind,store,load_i64

class PrepRow(Data): pass
@dataclass(frozen=True)
class NoBase(PrepRow):
    view:Nat
@dataclass(frozen=True)
class PlainView(PrepRow):
    view:Nat
@dataclass(frozen=True)
class StorageView(PrepRow):
    view:Nat
    storage:Nat
    prior:Nat

def prepare_one(m:Memory,row:PrepRow)->Out[Unit]:
    match row:
        case NoBase(_):return Done(m,Tt())
        case PlainView(view):return store(m,At(view,0),32,Link(Null()))
        case StorageView(view,storage,_):
            return bind(load_i64(m,At(storage,0),40),lambda m:lambda exports:
                bind(store(m,At(storage,0),40,Count(exports-nonneg(1))),
                    lambda next:lambda _:store(next,At(view,0),32,Link(Null())))
                if nonneg(0)<exports else Fault())

def prepare_rows(m:Memory,rows:List[PrepRow])->Out[Unit]:
    match rows:
        case Nil():return Done(m,Tt())
        case Cons(row,rest):
            return bind(prepare_one(m,row),lambda next:lambda _:prepare_rows(next,rest))
'''

def translate(root=ROOT):
    retirement.translate(Path(root))
    return PROJECTION

if __name__=="__main__":
    sys.stdout.write(translate())
