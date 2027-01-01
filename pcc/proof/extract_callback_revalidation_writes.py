"""Bind the exact metadata writes after callback identity revalidation."""
from pathlib import Path
import sys
from pcc.proof.extract_callback_hold_ownership import SOURCE,translate as check_source

def translate(source=SOURCE):
    check_source(source)
    return '''"""Writes of the pinned callback revalidation source on an admitted row.

The actual fresh index lookup, saved node, owner and held flag decide
validity; that source read observation is a premise of this projection.
Missing or rejected rows are nulled. Rejected captured records receive
the dropped state; accepted zero-finalizer records set only the node's
finalized-zero bit. No object refcount is modified by these writes.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Bool,nonneg
from pcc.proof.memory import Memory,Flags,At,Null,Link,Count,State,Bits,flags_or,put
from pcc.proof.callback_hold_ownership_source import Record,EmptyRecord,Captured,valid
from pcc.proof.callback_record_state_source import record_state

def blank(m:Memory,desk:Nat,start:Nat,i:Nat)->Memory:
    return put(m,At(desk,start+i*8),0,Link(Null()))

def dropped(m:Memory,desk:Nat,start:Nat,b:Nat,i:Nat)->Memory:
    return record_state(blank(m,desk,start,i),b,i,2)

def finalized_zero(m:Memory,node:Nat,f:Flags)->Memory:
    return put(m,At(node,16),0,State(flags_or(f,Bits(False,False,False,True,False,False,False))))

def revalidate_write(m:Memory,desk:Nat,start:Nat,b:Nat,i:Nat,r:Record,zero:Bool,f:Flags)->Memory:
    match r:
        case EmptyRecord():return blank(m,desk,start,i)
        case Captured(_,_,node,_,_,_):
            if valid(r):
                return finalized_zero(m,node,f) if zero else m
            return dropped(m,desk,start,b,i)
'''

if __name__=="__main__":
    sys.stdout.write(translate(Path(sys.argv[1])) if len(sys.argv)>1 else translate())
